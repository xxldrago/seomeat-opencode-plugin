from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path


SKILL_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL_ROOT / "scripts" / "runtime"))

from super_uk_content.release_validation import (  # noqa: E402
    SUPPORTED_BUNDLE_SCHEMA,
    SUPPORTED_PAYLOAD_ALGORITHM,
    SUPPORTED_TREE_ALGORITHM,
    file_sha256,
    full_skill_payload_sha256,
    hash_tree,
    validate_installation,
)


class InstallationFixture:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.installation_root = root / "personal-skills"
        self.owner_root = self.installation_root / "skill-owner"
        self.verifier_root = self.installation_root / "skill-verifier"
        self.system_root = self.owner_root / "references" / "system"
        self.runtime_root = self.owner_root / "scripts" / "runtime"

    def build(self) -> None:
        self.installation_root.mkdir(parents=True)
        self.system_root.joinpath("registry").mkdir(parents=True)
        self.runtime_root.mkdir(parents=True)
        manifest_fixture = SKILL_ROOT / "tests" / "fixtures" / "release-manifest.minimal.yaml"
        shutil.copyfile(
            manifest_fixture,
            self.system_root / "registry" / "release-manifest.yaml",
        )
        self.system_root.joinpath("core.txt").write_text("canonical core\n", encoding="utf-8")
        self.runtime_root.joinpath("runtime.py").write_text("VALUE = 1\n", encoding="utf-8")
        self._write_skill(self.owner_root, "fixture-owner", "owner", embedded=True)
        self._write_skill(self.verifier_root, "fixture-verifier", "verifier", embedded=True)
        shutil.copytree(
            self.system_root,
            self.verifier_root / "references" / "system",
            dirs_exist_ok=True,
        )
        shutil.copytree(
            self.runtime_root,
            self.verifier_root / "scripts" / "runtime",
            dirs_exist_ok=True,
        )
        self.seal()

    def _write_skill(self, root: Path, name: str, role: str, *, embedded: bool) -> None:
        root.mkdir(parents=True, exist_ok=True)
        root.joinpath("SKILL.md").write_text(
            "---\n"
            f"name: {name}\n"
            f"description: Test {role} skill.\n"
            "---\n\n"
            f"# {name}\n\nRun the test workflow.\n",
            encoding="utf-8",
        )
        root.joinpath("agents").mkdir(exist_ok=True)
        root.joinpath("agents", "openai.yaml").write_text(
            "interface:\n"
            f"  display_name: {name}\n"
            f"  short_description: Test {role}\n"
            f"  default_prompt: Use ${name} for the fixture.\n"
            "policy:\n"
            "  allow_implicit_invocation: false\n",
            encoding="utf-8",
        )
        if embedded:
            root.joinpath("scripts").mkdir(exist_ok=True)
            root.joinpath("scripts", "launcher.py").write_text(
                "# test launcher\n", encoding="utf-8"
            )

    def seal(self) -> None:
        system_hash = hash_tree(self.system_root)
        runtime_hash = hash_tree(self.runtime_root)
        for root, name, role in (
            (self.owner_root, "fixture-owner", "owner"),
            (self.verifier_root, "fixture-verifier", "verifier"),
        ):
            bundle = {
                "schema_version": SUPPORTED_BUNDLE_SCHEMA,
                "system_version": "1.1.0.dev5-test",
                "bundle_payload_algorithm": SUPPORTED_PAYLOAD_ALGORITHM,
                "tree_hash_algorithm": SUPPORTED_TREE_ALGORITHM,
                "skill_name": name,
                "release_role": role,
                "implicit_invocation": False,
                "system_tree_sha256": system_hash,
                "runtime_tree_sha256": runtime_hash,
                "skill_instruction_sha256": file_sha256(root / "SKILL.md"),
                "openai_metadata_sha256": file_sha256(
                    root / "agents" / "openai.yaml"
                ),
                "bundle_payload_sha256": full_skill_payload_sha256(root),
            }
            root.joinpath("BUNDLE.json").write_text(
                json.dumps(bundle, indent=2) + "\n", encoding="utf-8"
            )

    def validate(self) -> dict:
        return validate_installation(self.installation_root, self.system_root)


class ReleaseValidationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.fixture = InstallationFixture(Path(self.temporary.name))
        self.fixture.build()

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def test_aligned_owner_and_verifier_pass(self) -> None:
        result = self.fixture.validate()
        self.assertEqual(result["status"], "pass", result["blockers"])
        self.assertEqual(result["required_skill_count"], 2)
        self.assertEqual(result["required_role_counts"], {"owner": 1, "verifier": 1})

    def test_mixed_release_versions_fail(self) -> None:
        bundle_path = self.fixture.verifier_root / "BUNDLE.json"
        bundle = json.loads(bundle_path.read_text(encoding="utf-8"))
        bundle["system_version"] = "1.1.0.dev4"
        bundle_path.write_text(json.dumps(bundle, indent=2) + "\n", encoding="utf-8")
        result = self.fixture.validate()
        self.assertEqual(result["status"], "fail")
        self.assertTrue(
            any(value.startswith("mixed_system_versions:") for value in result["blockers"])
        )
        self.assertIn(
            "skill:fixture-verifier:system_version_mismatch", result["blockers"]
        )

    def test_missing_verifier_and_role_dependency_fail(self) -> None:
        shutil.rmtree(self.fixture.verifier_root)
        result = self.fixture.validate()
        self.assertEqual(result["status"], "fail")
        self.assertIn("required_skill_missing:fixture-verifier", result["blockers"])
        self.assertIn(
            "role_dependency_missing:fixture-owner:fixture-verifier",
            result["blockers"],
        )

    def test_full_skill_payload_tamper_fails(self) -> None:
        self.fixture.verifier_root.joinpath("unexpected.txt").write_text(
            "changed after sealing\n", encoding="utf-8"
        )
        result = self.fixture.validate()
        self.assertIn(
            "skill:fixture-verifier:bundle_payload_hash_mismatch",
            result["blockers"],
        )

    def test_instruction_hash_pinpoints_changed_skill_file(self) -> None:
        instruction_path = self.fixture.verifier_root / "SKILL.md"
        instruction_path.write_text(
            instruction_path.read_text(encoding="utf-8") + "\nChanged instruction.\n",
            encoding="utf-8",
        )
        bundle_path = self.fixture.verifier_root / "BUNDLE.json"
        bundle = json.loads(bundle_path.read_text(encoding="utf-8"))
        bundle["bundle_payload_sha256"] = full_skill_payload_sha256(
            self.fixture.verifier_root
        )
        bundle_path.write_text(json.dumps(bundle, indent=2) + "\n", encoding="utf-8")
        result = self.fixture.validate()
        self.assertIn(
            "skill:fixture-verifier:skill_instruction_hash_mismatch",
            result["blockers"],
        )

    def test_embedded_tree_drift_fails_even_when_payload_is_resealed(self) -> None:
        self.fixture.system_root.joinpath("drift.txt").write_text(
            "different core\n", encoding="utf-8"
        )
        bundle_path = self.fixture.owner_root / "BUNDLE.json"
        bundle = json.loads(bundle_path.read_text(encoding="utf-8"))
        bundle["bundle_payload_sha256"] = full_skill_payload_sha256(
            self.fixture.owner_root
        )
        bundle_path.write_text(json.dumps(bundle, indent=2) + "\n", encoding="utf-8")
        result = self.fixture.validate()
        self.assertIn(
            "skill:fixture-owner:embedded_system_tree_hash_mismatch",
            result["blockers"],
        )

    def test_openai_metadata_is_part_of_installation_gate(self) -> None:
        metadata_path = self.fixture.verifier_root / "agents" / "openai.yaml"
        metadata_path.write_text(
            "interface:\n  display_name: Broken\npolicy:\n  allow_implicit_invocation: false\n",
            encoding="utf-8",
        )
        bundle_path = self.fixture.verifier_root / "BUNDLE.json"
        bundle = json.loads(bundle_path.read_text(encoding="utf-8"))
        bundle["openai_metadata_sha256"] = file_sha256(metadata_path)
        bundle["bundle_payload_sha256"] = full_skill_payload_sha256(
            self.fixture.verifier_root
        )
        bundle_path.write_text(json.dumps(bundle, indent=2) + "\n", encoding="utf-8")
        result = self.fixture.validate()
        self.assertIn(
            "skill:fixture-verifier:openai_interface_field_missing:default_prompt",
            result["blockers"],
        )
        self.assertIn(
            "skill:fixture-verifier:openai_default_prompt_skill_missing",
            result["blockers"],
        )


if __name__ == "__main__":
    unittest.main()

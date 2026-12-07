from __future__ import annotations

from copy import deepcopy
import os
from pathlib import Path
import tempfile
import unittest


SKILL_ROOT = Path(__file__).resolve().parents[3]
SYSTEM_ROOT = SKILL_ROOT / "references" / "system"
os.environ.setdefault("SUPER_UK_SYSTEM_ROOT", str(SYSTEM_ROOT))

from super_uk_content.context import (  # noqa: E402
    build_standalone_context_capsule,
    resolve_context_scope,
)
from super_uk_content.language import (  # noqa: E402
    deterministic_language_check,
    resolve_typography_policy,
    typography_check,
    validate_language_profile,
)
from super_uk_content.learning import (  # noqa: E402
    classify_project_field,
    preview_project_correction,
)
from super_uk_content.project_pack import (  # noqa: E402
    init_project,
    load_project_pack,
    refresh_project_manifest,
)
from super_uk_content.utils import read_data, stable_hash, write_yaml  # noqa: E402
from super_uk_content.writer_policy import (  # noqa: E402
    build_writer_policy_bundle,
    validate_writer_policy_bundle,
)


def _language_profile(
    mode: str | None = "strict",
    selection_status: str = "default_recommended",
) -> dict:
    profile = {
        "schema_version": 1,
        "profile_version": 1,
        "language": "ru",
        "approved_foreign_terms": [],
        "approved_brands": [],
        "unwanted_anglicisms": [],
        "calque_watchlist": [],
        "typography_policy_id": "ru-minimal-dash-quotes-v1",
        "agent_native_review_required": True,
    }
    if mode is not None:
        profile["punctuation_usage"] = {
            "mode": mode,
            "selection_status": selection_status,
        }
    return profile


def _source_manifest() -> dict:
    payload = {
        "schema_version": 1,
        "artifact_type": "source_input_manifest",
        "created_at": "2026-08-27T00:00:00+00:00",
        "entries": [],
        "unresolved_count": 0,
    }
    payload["manifest_sha256"] = stable_hash(payload)
    return payload


def _punctuation_rows(bundle: dict) -> list[dict]:
    return [
        row
        for row in bundle["editorial_instructions"]
        if "punctuation" in str(row.get("source", "")).casefold()
    ]


class PunctuationUsageV159Test(unittest.TestCase):
    def test_missing_field_is_backward_compatible_and_resolves_to_strict(self) -> None:
        legacy = _language_profile(mode=None)
        self.assertEqual([], validate_language_profile(legacy))

        resolved = resolve_typography_policy(legacy)
        self.assertIsNotNone(resolved)
        usage = resolved["punctuation_usage"]
        self.assertEqual("strict", usage["mode"])
        self.assertEqual("default_recommended", usage["selection_status"])
        self.assertIsInstance(usage["definition"], dict)

    def test_all_three_modes_resolve_and_invalid_values_are_rejected(self) -> None:
        valid_pairs = (
            ("strict", "default_recommended"),
            ("soft", "explicit_user_choice"),
            ("strict", "explicit_user_choice"),
            ("free", "explicit_user_choice"),
        )
        for mode, status in valid_pairs:
            with self.subTest(mode=mode, status=status):
                profile = _language_profile(mode, status)
                self.assertEqual([], validate_language_profile(profile))
                usage = resolve_typography_policy(profile)["punctuation_usage"]
                self.assertEqual(mode, usage["mode"])
                self.assertEqual(status, usage["selection_status"])
                self.assertIsInstance(usage["definition"], dict)

        invalid_mode = validate_language_profile(
            _language_profile("mechanical", "explicit_user_choice")
        )
        self.assertTrue(
            any("punctuation_usage" in blocker for blocker in invalid_mode),
            invalid_mode,
        )
        invalid_status = validate_language_profile(
            _language_profile("soft", "inferred_from_references")
        )
        self.assertTrue(
            any(
                "punctuation_usage" in blocker
                for blocker in invalid_status
            ),
            invalid_status,
        )
        invalid_default = validate_language_profile(
            _language_profile("soft", "default_recommended")
        )
        self.assertTrue(
            any("punctuation_usage" in blocker for blocker in invalid_default),
            invalid_default,
        )

    def test_project_init_standalone_and_legacy_migration_use_strict_default(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "project"
            init_project(root, "Demo")
            language = load_project_pack(root)["language_profiles"]["default"]
            self.assertEqual(
                {
                    "mode": "strict",
                    "selection_status": "default_recommended",
                },
                language["punctuation_usage"],
            )

            language_path = root / "project-pack/profiles/language/default.yaml"
            legacy = read_data(language_path)
            legacy.pop("punctuation_usage")
            write_yaml(language_path, legacy)
            refresh_project_manifest(root)
            migrated = load_project_pack(root)["language_profiles"]["default"]
            self.assertEqual("strict", migrated["punctuation_usage"]["mode"])
            self.assertEqual(
                "default_recommended",
                migrated["punctuation_usage"]["selection_status"],
            )

            legacy_soft = read_data(language_path)
            legacy_soft["punctuation_usage"] = {
                "mode": "soft",
                "selection_status": "default_recommended",
            }
            write_yaml(language_path, legacy_soft)
            refresh_project_manifest(root)
            migrated_soft = load_project_pack(root)["language_profiles"]["default"]
            self.assertEqual("strict", migrated_soft["punctuation_usage"]["mode"])

            explicit_soft = read_data(language_path)
            explicit_soft["punctuation_usage"] = {
                "mode": "soft",
                "selection_status": "explicit_user_choice",
            }
            write_yaml(language_path, explicit_soft)
            refresh_project_manifest(root)
            preserved = load_project_pack(root)["language_profiles"]["default"]
            self.assertEqual("soft", preserved["punctuation_usage"]["mode"])
            self.assertEqual(
                "explicit_user_choice",
                preserved["punctuation_usage"]["selection_status"],
            )

        request = {
            "family": "article",
            "operation": "create",
            "topic": "Как проверить редакционный текст",
        }
        capsule = build_standalone_context_capsule(
            request,
            resolve_context_scope(request),
            _source_manifest(),
        )
        profile = capsule["applied_defaults"]["language_profile"]
        self.assertEqual("strict", profile["punctuation_usage"]["mode"])
        self.assertEqual(
            "default_recommended",
            profile["punctuation_usage"]["selection_status"],
        )
        self.assertEqual(
            "strict",
            capsule["applied_defaults"]["typography_policy"]
            ["punctuation_usage"]["mode"],
        )

    def test_punctuation_choice_is_configurable_but_not_style_trainable(self) -> None:
        for field in (
            "punctuation_usage.mode",
            "punctuation_usage.selection_status",
        ):
            with self.subTest(field=field):
                policy = classify_project_field(
                    "profiles/language/default.yaml",
                    field,
                )
                self.assertEqual("configurable", policy["field_class"])
                self.assertEqual("allow", policy["action"])
                self.assertIsNone(policy["training_scope"])

        before = _language_profile()
        proposal = preview_project_correction(
            before,
            "profiles/language/default.yaml",
            "punctuation_usage",
            {
                "mode": "free",
                "selection_status": "explicit_user_choice",
            },
            {"example": "user explicitly selected the free preset"},
        )
        self.assertEqual("configurable", proposal["field_class"])
        self.assertIsNone(proposal["training_scope"])
        self.assertEqual(
            {
                "punctuation_usage.mode",
                "punctuation_usage.selection_status",
            },
            set(proposal["changed_leaf_fields"]),
        )
        self.assertEqual(
            "deny",
            classify_project_field(
                "profiles/style/default.yaml",
                "punctuation_usage.mode",
            )["action"],
        )

    def test_writer_receives_strict_mode_as_mandatory_and_tamper_is_detected(self) -> None:
        mode_texts: dict[str, str] = {}
        required_by_mode: dict[str, list[str]] = {}
        for mode in ("strict", "soft", "free"):
            bundle = build_writer_policy_bundle(
                {"profile": "style-v2"},
                _language_profile(mode, "explicit_user_choice"),
                {"profile": "humanization-default"},
                {"voice": "author"},
                {"editorial_instructions": ["Сохранить ясность объяснения."]},
            )
            with self.subTest(mode=mode):
                self.assertEqual("pass", validate_writer_policy_bundle(bundle)["status"])
                rows = _punctuation_rows(bundle)
                self.assertTrue(rows)
                self.assertTrue(all(row["exact"] is False for row in rows))
                self.assertTrue(all(mode in row["source"] for row in rows))
                mode_texts[mode] = " ".join(row["text"] for row in rows).casefold()
                required_by_mode[mode] = bundle["application"][
                    "required_editorial_instruction_ids"
                ]
                if mode == "strict":
                    self.assertEqual(
                        ["editorial-001", *[
                            row["instruction_id"] for row in rows
                        ]],
                        required_by_mode[mode],
                    )
                    self.assertTrue(
                        bundle["application"]["punctuation_repair_contract"]
                        ["required_when_strict_gate_fails"]
                    )
                else:
                    self.assertEqual(["editorial-001"], required_by_mode[mode])

        for mode in ("strict", "soft"):
            text = mode_texts[mode]
            self.assertIn("акцент", text)
            self.assertIn("сомнен", text)
            self.assertIn("ирони", text)
            self.assertRegex(text, r"(?:без|не[^.]{0,40})\s+кавыч")
        self.assertIn("перечис", mode_texts["strict"])
        self.assertIn("авторск", mode_texts["free"])

        original = build_writer_policy_bundle(
            {"profile": "style-v2"},
            _language_profile("strict", "explicit_user_choice"),
            {"profile": "humanization-default"},
            {"voice": "author"},
            {},
        )
        tampered = deepcopy(original)
        language_component = tampered["components"]["language"]
        language_component["payload"]["punctuation_usage"]["mode"] = "free"
        language_component["payload_sha256"] = stable_hash(
            language_component["payload"]
        )
        unhashed = dict(tampered)
        unhashed.pop("bundle_sha256")
        tampered["bundle_sha256"] = stable_hash(unhashed)
        result = validate_writer_policy_bundle(tampered)
        self.assertEqual("fail", result["status"])
        self.assertIn(
            "writer_policy_editorial_instructions_mismatch",
            result["blockers"],
        )

    def test_strict_blocks_obvious_overuse_while_soft_and_free_remain_advisory(self) -> None:
        punctuation_heavy = " ".join(
            (
                f"Пункт {index}: автор сказал «важно» — и пояснил вывод."
                if index % 2
                else f"Пункт {index}: это определение — краткое и ясное."
            )
            for index in range(1, 31)
        )
        for mode in ("strict", "soft", "free"):
            with self.subTest(mode=mode):
                profile = _language_profile(mode, "explicit_user_choice")
                definition = resolve_typography_policy(profile)[
                    "punctuation_usage"
                ]["definition"]
                report = typography_check(punctuation_heavy, profile)
                if mode == "strict":
                    self.assertEqual("fail", report["status"])
                    self.assertIn(
                        "typography_strict_construction_overuse",
                        report["blockers"],
                    )
                    self.assertIn(
                        "typography_strict_unit_overuse",
                        report["blockers"],
                    )
                    self.assertEqual(
                        "strict_obvious_overuse_gate",
                        report["advisory"]["enforcement"],
                    )
                    self.assertEqual(0.2, report["advisory"]["numeric_style_target"])
                else:
                    self.assertEqual("pass", report["status"])
                    self.assertEqual([], report["blockers"])
                    self.assertIsNone(report["advisory"]["numeric_style_target"])

        malformed = "Автор открыл «кавычку и не закрыл её."
        malformed_report = typography_check(malformed, _language_profile())
        self.assertEqual("fail", malformed_report["status"])
        self.assertIn("typography_unpaired_quotes", malformed_report["blockers"])

    def test_real_markdown_list_with_colon_is_valid_in_every_mode(self) -> None:
        text = (
            "Для проверки нужны три шага:\n\n"
            "- собрать факты;\n"
            "- выбрать форму объяснения;\n"
            "- проверить итоговый текст."
        )
        for mode in ("strict", "soft", "free"):
            with self.subTest(mode=mode):
                profile = _language_profile(mode, "explicit_user_choice")
                language_report = deterministic_language_check(text, profile)
                typography_report = typography_check(text, profile)
                self.assertEqual([], language_report["blockers"])
                self.assertEqual("pass", typography_report["status"])
                self.assertEqual([], typography_report["blockers"])

    def test_strict_counts_colons_but_excludes_real_list_introductions(self) -> None:
        repeated = " ".join(
            f"Пункт {index}: краткое пояснение для читателя."
            for index in range(1, 16)
        )
        report = typography_check(repeated, _language_profile())
        self.assertEqual("fail", report["status"])
        self.assertEqual(15, report["counts_by_type"]["colon"])

        real_list = (
            "Для проверки нужны три шага:\n\n"
            "- собрать факты;\n"
            "- выбрать форму объяснения;\n"
            "- проверить итоговый текст."
        )
        list_report = typography_check(real_list, _language_profile())
        self.assertEqual("pass", list_report["status"])
        self.assertEqual(0, list_report["counts_by_type"]["colon"])


if __name__ == "__main__":
    unittest.main()

from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest


RUNTIME_ROOT = Path(__file__).resolve().parents[1]
SKILL_ROOT = Path(__file__).resolve().parents[3]
if str(RUNTIME_ROOT) not in sys.path:
    sys.path.insert(0, str(RUNTIME_ROOT))

from super_uk_content.knowledge import (  # noqa: E402
    index_knowledge_sources,
    knowledge_query_from_request,
    knowledge_scopes_from_request,
    retrieve_knowledge_context,
    validate_knowledge_retrieval_context,
)
from super_uk_content.learning import record_ab_verdict  # noqa: E402
from super_uk_content.project_pack import (  # noqa: E402
    _atomic_write_yaml,
    init_project,
    verify_project_manifest,
)
from super_uk_content.utils import (  # noqa: E402
    read_data,
    sha256_file,
    stable_hash,
)


class TrainingAndKnowledgeV15Tests(unittest.TestCase):
    def test_yaml_round_trip_preserves_hash_colon_quotes_and_unicode(self) -> None:
        payload = {
            "palette": ["#694eb5"],
            "instruction": "Тон: «спокойный», цвет #694eb5",
        }
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "profile.yaml"
            _atomic_write_yaml(path, payload)
            self.assertEqual(payload, read_data(path))

    def test_ab_decision_can_persist_profile_action_without_second_prompt(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            variant_a = root / "variant-A.txt"
            variant_b = root / "variant-B.txt"
            variant_a.write_text("baseline", encoding="utf-8")
            variant_b.write_text("candidate", encoding="utf-8")
            environment_sha256 = "e" * 64
            key = {
                "identity": {"A": "baseline", "B": "candidate"},
                "environment_sha256": environment_sha256,
            }
            public = {
                "status": "awaiting_verdict",
                "variants": {
                    "A": {
                        "artifact_ref": variant_a.name,
                        "sha256": sha256_file(variant_a),
                        "size_bytes": variant_a.stat().st_size,
                    },
                    "B": {
                        "artifact_ref": variant_b.name,
                        "sha256": sha256_file(variant_b),
                        "size_bytes": variant_b.stat().st_size,
                    },
                },
                "environment_sha256": environment_sha256,
                "answer_key_sha256": stable_hash(key),
            }
            public["blind_pack_sha256"] = stable_hash(public)
            result = record_ab_verdict(
                public,
                key,
                "b",
                actor="user",
                decided_at="2026-08-26T12:00:00+03:00",
                decision_receipt="choose-b-and-activate",
                rationale="Стиль B лучше соответствует задаче",
                variant_base_dir=root,
                profile_action="activate_selected",
            )
            self.assertEqual("candidate", result["selected_role"])
            self.assertEqual("activate_selected", result["profile_action"])
            self.assertEqual("decision_recorded", result["activation_status"])
            self.assertEqual("apply_saved_profile_action", result["next_action"])

    def test_ab_keep_current_is_terminal_without_profile_mutation(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            variant_a = root / "variant-A.txt"
            variant_b = root / "variant-B.txt"
            variant_a.write_text("baseline", encoding="utf-8")
            variant_b.write_text("candidate", encoding="utf-8")
            environment_sha256 = "e" * 64
            key = {
                "identity": {"A": "baseline", "B": "candidate"},
                "environment_sha256": environment_sha256,
            }
            public = {
                "status": "awaiting_verdict",
                "variants": {
                    "A": {
                        "artifact_ref": variant_a.name,
                        "sha256": sha256_file(variant_a),
                        "size_bytes": variant_a.stat().st_size,
                    },
                    "B": {
                        "artifact_ref": variant_b.name,
                        "sha256": sha256_file(variant_b),
                        "size_bytes": variant_b.stat().st_size,
                    },
                },
                "environment_sha256": environment_sha256,
                "answer_key_sha256": stable_hash(key),
            }
            public["blind_pack_sha256"] = stable_hash(public)

            result = record_ab_verdict(
                public,
                key,
                "a",
                actor="user",
                decided_at="2026-08-31T04:39:26+02:00",
                decision_receipt="choose-a-and-keep-current",
                rationale="Текущий профиль уже выбран",
                variant_base_dir=root,
                profile_action="keep_current",
            )

            self.assertEqual("keep_current", result["profile_action"])
            self.assertEqual("not_activated", result["activation_status"])
            self.assertEqual("complete_no_profile_change", result["next_action"])

    def test_knowledge_retrieval_uses_relevant_chunks_and_separates_personal(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            init_project(root, "Knowledge test")
            team = root / "team-case.md"
            personal = root / "personal-note.md"
            team.write_text(
                "Кейс команды по SEO стоматологии. Рост видимости обеспечила структура услуг.",
                encoding="utf-8",
            )
            personal.write_text(
                "Личный опыт автора о стоматологии и выборе клиники.",
                encoding="utf-8",
            )
            indexed = index_knowledge_sources(
                root,
                [
                    {
                        "path": str(team),
                        "source_id": "team-dental-case",
                        "title": "Командный кейс стоматологии",
                        "source_scope": "team",
                        "tags": ["SEO", "стоматология"],
                    },
                    {
                        "path": str(personal),
                        "source_id": "personal-dental-note",
                        "title": "Личная заметка",
                        "source_scope": "personal",
                        "tags": ["стоматология"],
                    },
                ],
            )
            self.assertEqual(2, indexed["source_count"])
            default_context = retrieve_knowledge_context(
                root, "SEO стоматологии кейс"
            )
            self.assertTrue(default_context["chunks"])
            self.assertEqual(
                {"team"},
                {chunk["source_scope"] for chunk in default_context["chunks"]},
            )
            personal_context = retrieve_knowledge_context(
                root,
                "стоматология личный опыт",
                allowed_scopes=["personal"],
            )
            self.assertEqual(
                {"personal"},
                {chunk["source_scope"] for chunk in personal_context["chunks"]},
            )
            self.assertEqual(
                [], validate_knowledge_retrieval_context(default_context)
            )
            tampered = json.loads(json.dumps(default_context, ensure_ascii=False))
            tampered["chunks"][0]["text"] += " подмена"
            self.assertIn(
                "knowledge_context_chunk_1_text_hash_mismatch",
                validate_knowledge_retrieval_context(tampered),
            )

    def test_material_request_builds_query_and_personal_scope_is_explicit(self) -> None:
        request = {
            "family": "commercial",
            "topic": "SEO для стоматологии",
            "intent": "выбрать подрядчика",
            "business_context": {
                "offer": "SEO-продвижение клиники",
                "conversion_action": "записаться на аудит",
            },
        }
        query = knowledge_query_from_request(request)
        self.assertIn("SEO для стоматологии", query)
        self.assertIn("записаться на аудит", query)
        self.assertIsNone(knowledge_scopes_from_request(request))
        with self.assertRaisesRegex(ValueError, "requires"):
            knowledge_scopes_from_request(
                {**request, "knowledge_scopes": ["team", "personal"]}
            )
        self.assertEqual(
            ["team", "personal"],
            knowledge_scopes_from_request({
                **request,
                "knowledge_scopes": ["team", "personal"],
                "include_personal_knowledge": True,
            }),
        )

    def test_knowledge_batch_conflict_is_rejected_before_project_mutation(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            init_project(root, "Atomic knowledge test")
            first = root / "first.md"
            second = root / "second.md"
            first.write_text("Первый источник", encoding="utf-8")
            second.write_text("Другой источник", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "different bytes"):
                index_knowledge_sources(
                    root,
                    [
                        {
                            "path": str(first),
                            "source_id": "same-id",
                            "source_scope": "team",
                        },
                        {
                            "path": str(second),
                            "source_id": "same-id",
                            "source_scope": "team",
                        },
                    ],
                )
            source_root = root / "project-pack" / "knowledge" / "sources"
            self.assertEqual([], list(source_root.iterdir()))
            self.assertEqual("pass", verify_project_manifest(root)["status"])

    def test_new_knowledge_schemas_are_valid_json(self) -> None:
        schema_root = SKILL_ROOT / "references" / "system" / "schemas"
        for name in (
            "knowledge-index.schema.json",
            "knowledge-retrieval-context.schema.json",
        ):
            payload = json.loads((schema_root / name).read_text(encoding="utf-8"))
            self.assertEqual(
                "https://json-schema.org/draft/2020-12/schema",
                payload["$schema"],
            )


if __name__ == "__main__":
    unittest.main()

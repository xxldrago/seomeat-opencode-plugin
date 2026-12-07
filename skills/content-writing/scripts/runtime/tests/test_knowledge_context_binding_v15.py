from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import tempfile
import unittest


RUNTIME_ROOT = Path(__file__).resolve().parents[1]
SKILL_ROOT = Path(__file__).resolve().parents[3]
VENDOR_ROOT = RUNTIME_ROOT / "vendor"
for import_root in (VENDOR_ROOT, RUNTIME_ROOT):
    if str(import_root) not in sys.path:
        sys.path.insert(0, str(import_root))
os.environ.setdefault(
    "SUPER_UK_SYSTEM_ROOT",
    str(SKILL_ROOT / "references" / "system"),
)

from super_uk_content.context import build_run_context_binding  # noqa: E402
from super_uk_content.execution_identity import (  # noqa: E402
    validate_execution_identity_ledger,
)
from super_uk_content.knowledge import index_knowledge_sources  # noqa: E402
from super_uk_content.project_pack import (  # noqa: E402
    create_run_pack,
    init_project,
)
from super_uk_content.routing import build_route_plan  # noqa: E402
from super_uk_content.run_pack import verify_run_integrity  # noqa: E402
from super_uk_content.utils import (  # noqa: E402
    read_data,
    sha256_file,
    stable_hash,
)


HASHES = {
    "context": "a" * 64,
    "manifest": "b" * 64,
    "project_binding": "c" * 64,
    "snapshot": "d" * 64,
    "style_policy": "e" * 64,
    "style_pack": "f" * 64,
    "compiled_style": "1" * 64,
    "knowledge_snapshot": "2" * 64,
    "knowledge_index": "3" * 64,
    "knowledge_context": "4" * 64,
}
KNOWLEDGE_FIELDS = {
    "knowledge_retrieval_context_ref": "inputs/knowledge-retrieval-context.json",
    "knowledge_retrieval_context_sha256": HASHES["knowledge_snapshot"],
    "knowledge_index_sha256": HASHES["knowledge_index"],
    "knowledge_context_sha256": HASHES["knowledge_context"],
}


def _resolution(scope: str) -> dict[str, object]:
    return {
        "requested_scope": scope,
        "resolved_scope": scope,
        "resolution_reason": (
            "explicit_project_pack" if scope == "project" else "explicit_standalone"
        ),
        "resolution_sha256": HASHES["context"],
    }


def _binding_kwargs(scope: str) -> dict[str, object]:
    values: dict[str, object] = {
        "context_snapshot_ref": "inputs/project-pack-manifest.json",
        "context_snapshot_sha256": HASHES["snapshot"],
        "bound_at": "2026-08-26T12:00:00+03:00",
    }
    if scope == "project":
        values.update({
            "project_pack_binding_sha256": HASHES["project_binding"],
            "style_policy_snapshot_ref": "inputs/style-policy.json",
            "style_policy_snapshot_sha256": HASHES["style_policy"],
            "style_instruction_pack_ref": "inputs/style-instructions.json",
            "style_instruction_pack_sha256": HASHES["style_pack"],
            "compiled_style_sha256": HASHES["compiled_style"],
        })
    return values


def _build(scope: str, **overrides: object) -> dict[str, object]:
    kwargs = _binding_kwargs(scope)
    kwargs.update(overrides)
    return build_run_context_binding(
        _resolution(scope),
        {"manifest_sha256": HASHES["manifest"]},
        **kwargs,
    )


class KnowledgeContextBindingV15Tests(unittest.TestCase):
    def test_complete_project_knowledge_tuple_is_hash_bound(self) -> None:
        binding = _build("project", **KNOWLEDGE_FIELDS)

        for field, value in KNOWLEDGE_FIELDS.items():
            self.assertEqual(value, binding[field])
        unhashed = dict(binding)
        claimed = unhashed.pop("binding_sha256")
        self.assertEqual(stable_hash(unhashed), claimed)

    def test_project_knowledge_tuple_is_optional_but_never_partial(self) -> None:
        binding = _build("project")
        self.assertTrue(KNOWLEDGE_FIELDS.keys().isdisjoint(binding))

        for field, value in KNOWLEDGE_FIELDS.items():
            with self.subTest(field=field):
                with self.assertRaisesRegex(
                    ValueError,
                    "knowledge context binding fields must be supplied together",
                ):
                    _build("project", **{field: value})

    def test_standalone_forbids_complete_knowledge_tuple(self) -> None:
        with self.assertRaisesRegex(
            ValueError,
            "knowledge context is forbidden for standalone scope",
        ):
            _build("standalone", **KNOWLEDGE_FIELDS)

    def test_binding_schema_is_closed_and_matches_runtime_tuple_rules(self) -> None:
        schema_path = (
            SKILL_ROOT
            / "references"
            / "system"
            / "schemas"
            / "run-context-binding.schema.json"
        )
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        self.assertFalse(schema["additionalProperties"])
        self.assertTrue(KNOWLEDGE_FIELDS.keys() <= schema["properties"].keys())

        required_together = schema["dependentRequired"]
        for field in KNOWLEDGE_FIELDS:
            self.assertEqual(
                set(KNOWLEDGE_FIELDS) - {field},
                set(required_together[field]),
            )

        standalone_rule = next(
            rule
            for rule in schema["allOf"]
            if rule.get("if", {})
            .get("properties", {})
            .get("resolved_scope", {})
            .get("const")
            == "standalone"
        )
        forbidden = {
            item["required"][0]
            for item in standalone_rule["then"]["not"]["anyOf"]
        }
        self.assertTrue(KNOWLEDGE_FIELDS.keys() <= forbidden)

    def test_request_schema_and_producer_contracts_expose_bounded_retrieval(self) -> None:
        system_root = SKILL_ROOT / "references" / "system"
        request_schema = json.loads(
            (system_root / "schemas" / "material-request.schema.json").read_text(
                encoding="utf-8"
            )
        )
        for field in (
            "knowledge_query",
            "knowledge_scopes",
            "include_personal_knowledge",
        ):
            self.assertIn(field, request_schema["properties"])
        personal_rule = request_schema["allOf"][0]
        self.assertEqual(
            {"const": "personal"},
            personal_rule["if"]["properties"]["knowledge_scopes"]["contains"],
        )
        self.assertEqual(
            {"const": True},
            personal_rule["then"]["properties"]["include_personal_knowledge"],
        )

        registry = read_data(system_root / "registry" / "skill-contracts.yaml")
        contracts = {contract["id"]: contract for contract in registry["skills"]}
        self.assertIn(
            "knowledge_index_snapshot",
            contracts["research-evidence"]["inputs"],
        )
        self.assertIn(
            "writer_research_handoff",
            contracts["write-content"]["inputs"],
        )
        self.assertNotIn(
            "knowledge_retrieval_context",
            contracts["write-content"]["inputs"],
        )

    def test_project_run_snapshots_retrieval_index_and_identity_ledger(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            init_project(root, "Knowledge run integration")
            team_source = root / "team-case.md"
            personal_source = root / "personal-case.md"
            team_source.write_text(
                "Командный SEO-кейс стоматологии: структура услуг повысила видимость.",
                encoding="utf-8",
            )
            personal_source.write_text(
                "Личный опыт автора при выборе стоматологии.",
                encoding="utf-8",
            )
            index_knowledge_sources(
                root,
                [
                    {
                        "path": str(team_source),
                        "source_id": "team-dental-case",
                        "title": "SEO-кейс стоматологии",
                        "source_scope": "team",
                    },
                    {
                        "path": str(personal_source),
                        "source_id": "personal-dental-case",
                        "title": "Личный кейс стоматологии",
                        "source_scope": "personal",
                    },
                ],
            )
            request = {
                "family": "article",
                "operation": "create",
                "topic": "SEO стоматологии и структура услуг",
                "semantic_evidence_current": True,
                "experience_required": False,
                "requires_visuals": False,
            }
            route = build_route_plan(request, project_root=root)
            self.assertEqual("project", route["resolved_context_scope"])
            created = create_run_pack(root, "knowledge-project", request, route)
            run_root = Path(created["run_root"])

            index_snapshot = run_root / "inputs" / "knowledge-index.json"
            context_snapshot = (
                run_root / "inputs" / "knowledge-retrieval-context.json"
            )
            ledger_path = run_root / "inputs" / "execution-identities.json"
            self.assertTrue(index_snapshot.is_file())
            self.assertTrue(context_snapshot.is_file())
            self.assertTrue(ledger_path.is_file())

            knowledge_context = read_data(context_snapshot)
            self.assertEqual(
                {"team"},
                {
                    chunk["source_scope"]
                    for chunk in knowledge_context["chunks"]
                },
            )
            project_binding = read_data(
                run_root / "inputs" / "project-pack-binding.json"
            )
            context_binding = read_data(
                run_root / "inputs" / "context-binding.json"
            )
            self.assertEqual(
                sha256_file(index_snapshot),
                project_binding["knowledge_index_snapshot_sha256"],
            )
            self.assertEqual(
                sha256_file(context_snapshot),
                project_binding["knowledge_retrieval_context_sha256"],
            )
            self.assertEqual(
                knowledge_context["index_sha256"],
                project_binding["knowledge_index_sha256"],
            )
            self.assertEqual(
                knowledge_context["context_sha256"],
                project_binding["knowledge_context_sha256"],
            )
            for field in KNOWLEDGE_FIELDS:
                self.assertEqual(project_binding[field], context_binding[field])
            for field in (
                "knowledge_retrieval_context_sha256",
                "knowledge_index_sha256",
                "knowledge_context_sha256",
            ):
                self.assertEqual(
                    project_binding[field],
                    created["status"][field],
                )

            ledger = read_data(ledger_path)
            self.assertEqual([], validate_execution_identity_ledger(ledger))
            self.assertEqual("knowledge-project", ledger["material_id"])
            self.assertEqual(
                ledger["ledger_sha256"],
                created["status"]["execution_identity_ledger_sha256"],
            )
            self.assertEqual("pass", verify_run_integrity(run_root)["status"])

            repeated = create_run_pack(
                root,
                "knowledge-project-repeat",
                request,
                route,
            )
            repeated_root = Path(repeated["run_root"])
            repeated_context_path = (
                repeated_root
                / "inputs"
                / "knowledge-retrieval-context.json"
            )
            self.assertEqual(
                knowledge_context,
                read_data(repeated_context_path),
            )
            self.assertEqual(
                sha256_file(context_snapshot),
                sha256_file(repeated_context_path),
            )
            self.assertEqual(
                "pass",
                verify_run_integrity(repeated_root)["status"],
            )

    def test_standalone_run_has_identity_ledger_but_no_knowledge_snapshot(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            request = {
                "family": "article",
                "operation": "create",
                "topic": "Standalone material",
                "context_scope": "standalone",
                "semantic_evidence_current": True,
                "experience_required": False,
                "requires_visuals": False,
            }
            route = build_route_plan(request, project_root=root)
            created = create_run_pack(root, "knowledge-standalone", request, route)
            run_root = Path(created["run_root"])

            self.assertFalse(
                (run_root / "inputs" / "knowledge-index.json").exists()
            )
            self.assertFalse(
                (
                    run_root
                    / "inputs"
                    / "knowledge-retrieval-context.json"
                ).exists()
            )
            self.assertFalse(
                (run_root / "inputs" / "project-pack-binding.json").exists()
            )
            context_binding = read_data(
                run_root / "inputs" / "context-binding.json"
            )
            self.assertTrue(KNOWLEDGE_FIELDS.keys().isdisjoint(context_binding))
            ledger = read_data(
                run_root / "inputs" / "execution-identities.json"
            )
            self.assertEqual([], validate_execution_identity_ledger(ledger))
            self.assertEqual(
                ledger["ledger_sha256"],
                created["status"]["execution_identity_ledger_sha256"],
            )
            self.assertEqual("pass", verify_run_integrity(run_root)["status"])


if __name__ == "__main__":
    unittest.main()

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path


SKILL_ROOT = Path(__file__).resolve().parents[1]
RUNTIME_ROOT = SKILL_ROOT / "scripts" / "runtime"
if str(RUNTIME_ROOT) not in sys.path:
    sys.path.insert(0, str(RUNTIME_ROOT))
os.environ.setdefault("SUPER_UK_SYSTEM_ROOT", str(SKILL_ROOT / "references" / "system"))

from super_uk_content.context import resolve_context_scope  # noqa: E402
from super_uk_content.learning import (  # noqa: E402
    _prepare_run_pack_invalidations,
    _rebind_invalidated_runs,
)
from super_uk_content.project_pack import (  # noqa: E402
    create_run_pack,
    init_project,
    load_project_pack,
    refresh_project_manifest,
    save_project_brief,
    verify_project_manifest,
)
from super_uk_content.routing import build_route_plan  # noqa: E402
from super_uk_content.run_pack import verify_run_integrity  # noqa: E402
from super_uk_content.utils import read_data, sha256_file, write_json, write_yaml  # noqa: E402


PACK_ONLY_STYLE_MARKER = "PACK_ONLY_STYLE_MARKER_DO_NOT_LEAK"
CONTEXT_STEPS = {
    "collect-client-brief",
    "build-project-pack",
    "apply-business-context",
    "apply-standalone-context",
}
HARD_GATE_STEPS = {
    "review-semantic-fitness",
    "analyze-semantic-architecture",
    "build-content-blueprint",
    "write-content",
    "edit-content",
    "verify-semantic-output",
    "final-quality-check",
}


def _request(**overrides: object) -> dict:
    request = {
        "family": "article",
        "operation": "create",
        "topic": "Как проверить контекстный роутинг",
        "semantic_evidence_current": True,
        "experience_required": False,
        "requires_visuals": False,
    }
    request.update(overrides)
    return request


def _steps(plan: dict) -> dict[str, dict]:
    return {step["id"]: step for step in plan["steps"]}


def _active_steps(plan: dict) -> set[str]:
    return {
        step["id"]
        for step in plan["steps"]
        if step.get("status") != "not_applicable"
    }


def _ready_project(root: Path, *, marker: str = PACK_ONLY_STYLE_MARKER) -> dict:
    init_project(root, "Context routing fixture")
    save_project_brief(
        root,
        {
            "schema_version": 1,
            "business": {
                "company": {"name": "Pack-only company"},
                "products_and_services": ["Context-aware content service"],
                "audiences": ["B2B marketing teams"],
                "offers": ["Project-scoped content production"],
                "proof": ["User-confirmed fixture proof"],
                "restrictions": ["Do not invent performance claims"],
                "competitors": [],
                "conversion_actions": ["Request a consultation"],
                "inferences": [],
                "unresolved_questions": [],
            },
            "onboarding": {
                "status": "complete",
                "facts": [
                    {
                        "id": "fixture-business-context",
                        "status": "confirmed",
                        "value": "Business context supplied by the test fixture",
                        "source_ref": "test:context-routing#ready-project",
                    }
                ],
                "pending_question_groups": [],
                "blocking_unknown_ids": [],
                "last_completed_batch": "fixture-ready",
            },
            "brief_status": "ready",
        },
        expected_revision=0,
        source_ref="test:context-routing#ready-project",
    )
    style_path = root / "project-pack" / "profiles" / "style" / "default.yaml"
    style = read_data(style_path)
    style["style_policy"]["sources"].append({
        "source_id": "context-routing-marker",
        "source_ref": "training/style-sources/context-routing-marker.txt",
        "source_type": "company_brief",
        "content_sha256": "0" * 64,
        "role": marker,
        "contexts": {
            "formats": [],
            "channels": [],
            "platforms": [],
            "audiences": [],
            "authors": [],
        },
    })
    write_yaml(style_path, style)
    refresh_project_manifest(root)
    pack = load_project_pack(root)
    if pack["project"].get("status") != "ready":
        raise AssertionError("ready Project Pack fixture was not created")
    return pack


class ContextRoutingTests(unittest.TestCase):
    def test_auto_without_pack_resolves_standalone_and_keeps_hard_gates(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            request = _request()
            resolution = resolve_context_scope(request, project_root=root)
            plan = build_route_plan(request, project_root=root)

            self.assertEqual("auto", resolution["requested_scope"])
            self.assertEqual("standalone", resolution["resolved_scope"])
            self.assertEqual("ready", resolution["route_status"])
            self.assertEqual("absent", resolution["project_pack_status"])
            self.assertTrue(resolution["uses_bundled_defaults"])
            self.assertTrue(resolution["quality_pipeline_unchanged"])
            self.assertEqual("standalone", plan["resolved_context_scope"])
            self.assertFalse(plan["onboarding_required"])
            self.assertTrue(HARD_GATE_STEPS <= _active_steps(plan))
            self.assertEqual("pending", _steps(plan)["apply-standalone-context"]["status"])
            for step_id in ("collect-client-brief", "build-project-pack", "apply-business-context"):
                self.assertEqual("not_applicable", _steps(plan)[step_id]["status"])

            created = create_run_pack(root, "auto-standalone", request, plan)
            run_root = Path(created["run_root"])
            self.assertFalse((root / "project-pack").exists())
            self.assertTrue((run_root / "inputs" / "standalone-context.yaml").is_file())
            self.assertTrue((run_root / "inputs" / "context-binding.json").is_file())
            self.assertFalse((run_root / "inputs" / "project-pack-binding.json").exists())
            self.assertEqual("pass", verify_run_integrity(run_root)["status"])

    def test_auto_ready_pack_resolves_project_and_binds_pack(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            pack = _ready_project(root)
            request = _request()
            resolution = resolve_context_scope(request, project_root=root)
            plan = build_route_plan(request, project_root=root)

            self.assertEqual("project", resolution["resolved_scope"])
            self.assertEqual("ready", resolution["project_pack_status"])
            self.assertEqual(pack["manifest"]["pack_sha256"], resolution["project_pack_sha256"])
            self.assertEqual("pending", _steps(plan)["apply-business-context"]["status"])
            self.assertEqual("not_applicable", _steps(plan)["apply-standalone-context"]["status"])
            self.assertEqual("not_applicable", _steps(plan)["collect-client-brief"]["status"])
            self.assertEqual("not_applicable", _steps(plan)["build-project-pack"]["status"])

            created = create_run_pack(root, "auto-project", request, plan)
            run_root = Path(created["run_root"])
            self.assertTrue((run_root / "inputs" / "project-pack-binding.json").is_file())
            self.assertFalse((run_root / "inputs" / "standalone-context.yaml").exists())
            binding = read_data(run_root / "inputs" / "context-binding.json")
            self.assertEqual("project", binding["resolved_scope"])
            self.assertIsNotNone(binding["project_pack_binding_sha256"])
            self.assertEqual("pass", verify_run_integrity(run_root)["status"])

    def test_auto_manifest_valid_draft_pack_resolves_project_partial(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            init_project(root, "Draft context")

            resolution = resolve_context_scope(_request(), project_root=root)
            plan = build_route_plan(_request(), project_root=root)

            self.assertEqual("project", resolution["resolved_scope"])
            self.assertEqual("partial", resolution["project_pack_status"])
            self.assertEqual("draft", resolution["project_brief_status"])
            self.assertEqual("ready", resolution["route_status"])
            self.assertFalse(resolution["onboarding_required"])
            self.assertEqual("pending", _steps(plan)["apply-business-context"]["status"])
            self.assertEqual("not_applicable", _steps(plan)["apply-standalone-context"]["status"])

            created = create_run_pack(root, "partial-project", _request(), plan)
            self.assertEqual("project", created["status"]["resolved_context_scope"])
            self.assertEqual("pass", verify_run_integrity(created["run_root"])["status"])

    def test_auto_corrupt_pack_blocks_without_silent_standalone_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            init_project(root, "Corrupt context")
            business_path = root / "project-pack" / "business-profile.yaml"
            business_path.write_text(
                business_path.read_text(encoding="utf-8") + "\n# unmanifested drift\n",
                encoding="utf-8",
            )
            request = _request()
            resolution = resolve_context_scope(request, project_root=root)
            plan = build_route_plan(request, project_root=root)

            self.assertIsNone(resolution["resolved_scope"])
            self.assertEqual("corrupt", resolution["project_pack_status"])
            self.assertEqual("blocked", resolution["route_status"])
            self.assertEqual(
                "project_pack_corrupt_no_silent_fallback",
                resolution["resolution_reason"],
            )
            self.assertIn("project_pack_file_inventory_mismatch", resolution["blockers"])
            self.assertEqual(set(), _active_steps(plan))
            with self.assertRaisesRegex(ValueError, "context route is not ready"):
                create_run_pack(root, "corrupt-pack", request, plan)
            self.assertFalse((root / "runs" / "corrupt-pack").exists())

    def test_explicit_standalone_ignores_ready_pack_and_does_not_mutate_it(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            _ready_project(root)
            before = verify_project_manifest(root)["pack_sha256"]
            request = _request(context_scope="standalone")
            plan = build_route_plan(request, project_root=root)

            self.assertEqual("standalone", plan["resolved_context_scope"])
            self.assertEqual("explicit_standalone", plan["context_resolution"]["resolution_reason"])
            created = create_run_pack(root, "explicit-standalone", request, plan)
            run_root = Path(created["run_root"])
            capsule_path = run_root / "inputs" / "standalone-context.yaml"
            self.assertTrue(capsule_path.is_file())
            self.assertNotIn(PACK_ONLY_STYLE_MARKER, capsule_path.read_text(encoding="utf-8"))
            self.assertFalse((run_root / "inputs" / "project-pack-binding.json").exists())
            self.assertIsNone(created["status"]["project_pack_sha256"])
            self.assertEqual(before, verify_project_manifest(root)["pack_sha256"])
            self.assertEqual("pass", verify_run_integrity(run_root)["status"])

    def test_explicit_project_without_pack_requires_onboarding_and_cannot_start_run(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            request = _request(context_scope="project")
            resolution = resolve_context_scope(request, project_root=root)
            plan = build_route_plan(request, project_root=root)

            self.assertEqual("project", resolution["resolved_scope"])
            self.assertEqual("onboarding_required", resolution["route_status"])
            self.assertTrue(resolution["onboarding_required"])
            self.assertEqual("pending", _steps(plan)["collect-client-brief"]["status"])
            self.assertEqual("pending", _steps(plan)["build-project-pack"]["status"])
            self.assertEqual("not_applicable", _steps(plan)["apply-business-context"]["status"])
            self.assertFalse(HARD_GATE_STEPS & _active_steps(plan))
            with self.assertRaisesRegex(ValueError, "explicit_project_requires_project_pack"):
                create_run_pack(root, "project-without-pack", request, plan)
            self.assertFalse((root / "project-pack").exists())

    def test_explicit_context_and_style_files_are_snapshotted_and_bound(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            context_file = root / "product-context.md"
            style_file = root / "style-rules.md"
            context_file.write_text("Only confirmed product facts.", encoding="utf-8")
            style_file.write_text("Use concise answer-first paragraphs.", encoding="utf-8")
            request = _request(
                context_scope="standalone",
                context_files=[str(context_file)],
                style_files=[str(style_file)],
                language="ru",
                audience="SEO specialists",
            )
            plan = build_route_plan(request, project_root=root)
            created = create_run_pack(root, "standalone-sources", request, plan)
            run_root = Path(created["run_root"])
            manifest = read_data(run_root / "inputs" / "source-input-manifest.json")
            capsule = read_data(run_root / "inputs" / "standalone-context.yaml")
            binding = read_data(run_root / "inputs" / "context-binding.json")

            self.assertEqual(2, plan["context_resolution"]["explicit_context_source_count"])
            entries = {entry["field"]: entry for entry in manifest["entries"]}
            self.assertEqual({"context_files", "style_files"}, set(entries))
            self.assertEqual(sha256_file(context_file), entries["context_files"]["sha256"])
            self.assertEqual(sha256_file(style_file), entries["style_files"]["sha256"])
            self.assertEqual(2, len(capsule["context_sources"]))
            self.assertEqual("SEO specialists", capsule["audience"])
            self.assertEqual(manifest["manifest_sha256"], binding["source_input_manifest_sha256"])
            self.assertEqual(sha256_file(run_root / binding["context_snapshot_ref"]), binding["context_snapshot_sha256"])
            self.assertEqual("pass", verify_run_integrity(run_root)["status"])

    def test_same_source_declared_in_two_fields_is_snapshotted_once(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "source.txt"
            source.write_bytes(b"same immutable source bytes")
            request = _request(
                context_scope="standalone",
                source_files=[str(source)],
                context_files=[str(source)],
            )
            plan = build_route_plan(request, project_root=root)
            created = create_run_pack(root, "deduplicated-source", request, plan)
            run_root = Path(created["run_root"])
            manifest = read_data(run_root / "inputs" / "source-input-manifest.json")

            self.assertEqual(1, len(manifest["entries"]))
            self.assertEqual("source_files", manifest["entries"][0]["field"])
            self.assertEqual(sha256_file(source), manifest["entries"][0]["sha256"])
            self.assertEqual("pass", verify_run_integrity(run_root)["status"])

    def test_unrelated_workspace_files_are_not_auto_imported_as_context(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            unrelated = root / "notes-secret.txt"
            unrelated.write_text("Must never be discovered implicitly.", encoding="utf-8")
            request = _request()
            plan = build_route_plan(request, project_root=root)
            created = create_run_pack(root, "no-file-discovery", request, plan)
            run_root = Path(created["run_root"])
            manifest = read_data(run_root / "inputs" / "source-input-manifest.json")
            capsule_text = (run_root / "inputs" / "standalone-context.yaml").read_text(
                encoding="utf-8"
            )

            self.assertEqual(0, plan["context_resolution"]["explicit_context_source_count"])
            self.assertEqual([], manifest["entries"])
            self.assertNotIn(unrelated.name, capsule_text)
            self.assertNotIn(unrelated.read_text(encoding="utf-8"), capsule_text)

    def test_context_inventory_unavailable_blocks_auto_resolution(self) -> None:
        request = _request(context_inventory_status="unavailable")
        resolution = resolve_context_scope(request)
        plan = build_route_plan(request)

        self.assertIsNone(resolution["resolved_scope"])
        self.assertEqual("blocked", resolution["route_status"])
        self.assertEqual(["context_inventory_unavailable"], resolution["blockers"])
        self.assertEqual(set(), _active_steps(plan))

    def test_commercial_without_business_facts_returns_only_minimal_gaps(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            request = _request(
                family="commercial",
                topic="Услуга контент-маркетинга",
            )
            resolution = resolve_context_scope(request, project_root=root)
            plan = build_route_plan(request, project_root=root)

            self.assertEqual("standalone", resolution["resolved_scope"])
            self.assertEqual("ready", resolution["route_status"])
            self.assertFalse(resolution["onboarding_required"])
            self.assertEqual(
                [
                    "offer_or_product_facts",
                    "proof_for_business_claims",
                    "conversion_action",
                ],
                resolution["minimal_context_gaps"],
            )
            self.assertEqual(resolution["minimal_context_gaps"], plan["minimal_context_gaps"])
            self.assertEqual([], resolution["context_gap_scope"]["blocking_now"])
            self.assertEqual(
                ["verify-commercial-page", "final-quality-check"],
                [
                    row["step_id"]
                    for row in resolution["context_gap_scope"]["blocked_steps"]
                ],
            )
            self.assertIn(
                "semantic_pipeline",
                resolution["context_gap_scope"]["can_continue_steps"],
            )
            self.assertEqual("pending", _steps(plan)["apply-standalone-context"]["status"])
            self.assertEqual("pending", _steps(plan)["verify-commercial-page"]["status"])
            self.assertEqual("not_applicable", _steps(plan)["collect-client-brief"]["status"])
            self.assertEqual("not_applicable", _steps(plan)["build-project-pack"]["status"])

            created = create_run_pack(root, "commercial-minimal-gaps", request, plan)
            capsule = read_data(
                Path(created["run_root"]) / "inputs" / "standalone-context.yaml"
            )
            self.assertEqual(resolution["minimal_context_gaps"], capsule["context_gaps"])
            self.assertEqual([], capsule["blocking_gaps"])
            self.assertEqual(
                resolution["context_gap_scope"], capsule["context_gap_scope"]
            )

    def test_commercial_request_scoped_facts_close_minimal_gaps(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            request = _request(
                family="commercial",
                topic="Услуга контент-маркетинга",
                business_context={
                    "offer": "Evidence-based content production",
                    "proof": ["User-provided case reference"],
                    "conversion_action": "Request a consultation",
                },
            )
            resolution = resolve_context_scope(request, project_root=root)
            plan = build_route_plan(request, project_root=root)

            self.assertEqual([], resolution["minimal_context_gaps"])
            self.assertEqual([], plan["minimal_context_gaps"])
            created = create_run_pack(root, "commercial-request-context", request, plan)
            capsule = read_data(
                Path(created["run_root"]) / "inputs" / "standalone-context.yaml"
            )
            self.assertEqual(request["business_context"], capsule["request_overrides"]["business_context"])
            self.assertEqual([], capsule["blocking_gaps"])
            self.assertEqual([], capsule["context_gaps"])
            self.assertEqual("pass", verify_run_integrity(created["run_root"])["status"])

    def test_project_and_standalone_keep_identical_non_context_hard_gates(self) -> None:
        with tempfile.TemporaryDirectory() as project_temporary, tempfile.TemporaryDirectory() as standalone_temporary:
            project_root = Path(project_temporary)
            standalone_root = Path(standalone_temporary)
            _ready_project(project_root)
            request = _request()
            project_plan = build_route_plan(request, project_root=project_root)
            standalone_plan = build_route_plan(request, project_root=standalone_root)
            project_steps = _steps(project_plan)
            standalone_steps = _steps(standalone_plan)

            self.assertEqual(
                _active_steps(project_plan) - CONTEXT_STEPS,
                _active_steps(standalone_plan) - CONTEXT_STEPS,
            )
            self.assertTrue(HARD_GATE_STEPS <= _active_steps(project_plan))
            self.assertTrue(HARD_GATE_STEPS <= _active_steps(standalone_plan))
            for step_id in HARD_GATE_STEPS:
                self.assertEqual(
                    project_steps[step_id]["critical"],
                    standalone_steps[step_id]["critical"],
                )
                self.assertEqual(
                    project_steps[step_id]["verifier_type"],
                    standalone_steps[step_id]["verifier_type"],
                )
                self.assertEqual(
                    project_steps[step_id]["dedicated_subagent_required"],
                    standalone_steps[step_id]["dedicated_subagent_required"],
                )

    def test_context_binding_tamper_is_detected(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            request = _request(context_scope="standalone")
            plan = build_route_plan(request, project_root=root)
            created = create_run_pack(root, "binding-tamper", request, plan)
            run_root = Path(created["run_root"])
            self.assertEqual("pass", verify_run_integrity(run_root)["status"])

            binding_path = run_root / "inputs" / "context-binding.json"
            binding = read_data(binding_path)
            binding["resolution_reason"] = "tampered"
            write_json(binding_path, binding)
            result = verify_run_integrity(run_root)
            self.assertEqual("fail", result["status"])
            self.assertIn("context_binding_hash_mismatch", result["blockers"])

    def test_project_correction_prepare_rejects_standalone_run_pack(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            _ready_project(root)
            request = _request(context_scope="standalone")
            plan = build_route_plan(request, project_root=root)
            created = create_run_pack(root, "standalone-correction-guard", request, plan)
            run_root = Path(created["run_root"])
            proposal = {
                "proposal_id": "standalone-correction-guard",
                "invalidated_steps": ["write-content"],
            }

            with self.assertRaisesRegex(
                ValueError,
                "standalone Run Pack cannot be rebound to Project Pack",
            ):
                _prepare_run_pack_invalidations(
                    root,
                    proposal,
                    "downstream",
                    [run_root],
                )

            self.assertFalse(
                (run_root / "steps" / "_invalidated" / proposal["proposal_id"]).exists()
            )
            self.assertFalse(
                (
                    run_root
                    / "checks"
                    / f"change-invalidation-{proposal['proposal_id']}.json"
                ).exists()
            )
            self.assertEqual("pass", verify_run_integrity(run_root)["status"])

    def test_project_correction_rebind_refreshes_all_context_route_bindings(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            _ready_project(root)
            request = _request()
            plan = build_route_plan(request, project_root=root)
            created = create_run_pack(root, "project-correction-rebind", request, plan)
            run_root = Path(created["run_root"])
            previous_binding = read_data(
                run_root / "inputs" / "project-pack-binding.json"
            )
            previous_context_resolution = read_data(
                run_root / "inputs" / "context-resolution.json"
            )
            previous_context_binding = read_data(
                run_root / "inputs" / "context-binding.json"
            )
            previous_route = read_data(run_root / "route-card.yaml")
            previous_route_resolution = read_data(
                run_root / "inputs" / "route-resolution.json"
            )

            style_path = root / "project-pack" / "profiles" / "style" / "default.yaml"
            style = read_data(style_path)
            style["style_policy"]["sources"][0]["role"] = (
                "PROJECT_CORRECTION_REBOUND_STYLE"
            )
            style["profile_version"] = int(style.get("profile_version", 1)) + 1
            write_yaml(style_path, style)
            project_manifest = refresh_project_manifest(root)
            self.assertNotEqual(
                previous_binding["project_pack_sha256"],
                project_manifest["pack_sha256"],
            )

            proposal_id = "project-correction-rebind"
            invalidation = {
                "run_root": str(run_root),
                "selected_steps": ["write-content"],
            }
            _rebind_invalidated_runs(
                [invalidation],
                project_manifest,
                proposal_id,
            )

            snapshot_path = run_root / "inputs" / "project-pack-manifest.json"
            binding = read_data(run_root / "inputs" / "project-pack-binding.json")
            context_resolution = read_data(
                run_root / "inputs" / "context-resolution.json"
            )
            context_binding = read_data(run_root / "inputs" / "context-binding.json")
            route = read_data(run_root / "route-card.yaml")
            route_resolution = read_data(
                run_root / "inputs" / "route-resolution.json"
            )
            status = read_data(run_root / "status.yaml")
            history_root = (
                run_root / "inputs" / "project-pack-history" / proposal_id
            )

            self.assertEqual(project_manifest, read_data(snapshot_path))
            self.assertEqual(
                previous_binding,
                read_data(history_root / "project-pack-binding.json"),
            )
            self.assertEqual(
                previous_context_resolution,
                read_data(history_root / "context-resolution.json"),
            )
            self.assertEqual(
                previous_context_binding,
                read_data(history_root / "context-binding.json"),
            )
            self.assertEqual(previous_route, read_data(history_root / "route-card.yaml"))
            self.assertEqual(
                previous_route_resolution,
                read_data(history_root / "route-resolution.json"),
            )

            self.assertEqual(project_manifest["pack_sha256"], binding["project_pack_sha256"])
            self.assertEqual(previous_binding["binding_sha256"], binding["previous_binding_sha256"])
            self.assertEqual(proposal_id, binding["change_proposal_id"])
            self.assertEqual(sha256_file(snapshot_path), binding["manifest_snapshot_sha256"])

            self.assertEqual("project", context_resolution["resolved_scope"])
            self.assertEqual(
                project_manifest["pack_sha256"],
                context_resolution["project_pack_sha256"],
            )
            self.assertEqual(
                "project_pack_rebound_after_approved_change",
                context_resolution["resolution_reason"],
            )
            self.assertEqual(context_resolution, route["context_resolution"])

            self.assertEqual(
                context_resolution["resolution_sha256"],
                context_binding["context_resolution_sha256"],
            )
            self.assertEqual(
                binding["binding_sha256"],
                context_binding["project_pack_binding_sha256"],
            )
            self.assertEqual(
                sha256_file(snapshot_path),
                context_binding["context_snapshot_sha256"],
            )
            self.assertEqual(
                context_resolution["resolution_sha256"],
                route_resolution["context_resolution_sha256"],
            )

            self.assertEqual(project_manifest["pack_sha256"], status["project_pack_sha256"])
            self.assertEqual(
                context_resolution["resolution_sha256"],
                status["context_resolution_sha256"],
            )
            self.assertEqual(
                context_binding["binding_sha256"],
                status["context_binding_sha256"],
            )
            self.assertEqual(route["plan_sha256"], status["route_plan_sha256"])
            self.assertEqual(
                route_resolution["resolution_sha256"],
                status["route_resolution_sha256"],
            )
            self.assertEqual(binding["binding_sha256"], invalidation["project_pack_binding_sha256"])
            self.assertEqual(context_binding["binding_sha256"], invalidation["context_binding_sha256"])
            self.assertEqual(
                previous_binding["binding_sha256"],
                invalidation["previous_project_pack_binding_sha256"],
            )
            self.assertEqual("pass", verify_run_integrity(run_root)["status"])

    def test_standalone_context_capsule_tamper_is_detected(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            request = _request(context_scope="standalone")
            plan = build_route_plan(request, project_root=root)
            created = create_run_pack(root, "standalone-capsule-tamper", request, plan)
            run_root = Path(created["run_root"])
            self.assertEqual("pass", verify_run_integrity(run_root)["status"])

            capsule_path = run_root / "inputs" / "standalone-context.yaml"
            capsule = read_data(capsule_path)
            capsule["audience"] = "tampered audience"
            write_yaml(capsule_path, capsule)

            result = verify_run_integrity(run_root)
            self.assertEqual("fail", result["status"])
            self.assertIn(
                "standalone_context_capsule_hash_mismatch",
                result["blockers"],
            )
            self.assertIn("context_snapshot_hash_mismatch", result["blockers"])

    def test_style_snapshot_tamper_is_detected(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            style_file = root / "style.md"
            style_file.write_text("Original style rules.", encoding="utf-8")
            request = _request(
                context_scope="standalone",
                style_files=[str(style_file)],
            )
            plan = build_route_plan(request, project_root=root)
            created = create_run_pack(root, "style-tamper", request, plan)
            run_root = Path(created["run_root"])
            manifest = read_data(run_root / "inputs" / "source-input-manifest.json")
            snapshot_ref = next(
                entry["snapshot_ref"]
                for entry in manifest["entries"]
                if entry["field"] == "style_files"
            )
            snapshot = run_root / snapshot_ref
            snapshot.write_text("Tampered style rules.", encoding="utf-8")

            result = verify_run_integrity(run_root)
            self.assertEqual("fail", result["status"])
            self.assertTrue(
                {
                    "source_input_snapshot_size_mismatch:1",
                    "source_input_snapshot_hash_mismatch:1",
                }
                & set(result["blockers"])
            )

    def test_invalid_context_scope_is_rejected(self) -> None:
        request = _request(context_scope="ambient")
        with self.assertRaisesRegex(ValueError, "unsupported context_scope"):
            resolve_context_scope(request)
        with self.assertRaisesRegex(ValueError, "unsupported context_scope"):
            build_route_plan(request)


if __name__ == "__main__":
    unittest.main()

from __future__ import annotations

import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


SKILL_ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("SUPER_UK_SYSTEM_ROOT", str(SKILL_ROOT / "references" / "system"))

from super_uk_content.project_pack import create_run_pack, init_project  # noqa: E402
from super_uk_content.completion_report import build_tz_completion_report  # noqa: E402
from super_uk_content.routing import build_route_plan  # noqa: E402
from super_uk_content.run_evidence import (  # noqa: E402
    _validate_receipt,
    build_recovery_package,
    handoff_persistence_status,
    restore_recovery_package,
    snapshot_and_validate_step_evidence,
    validate_persisted_step_evidence,
)
from super_uk_content.run_pack import verify_run_integrity  # noqa: E402
from super_uk_content.semantic_redundancy import (  # noqa: E402
    prepare_redundancy_task,
    verify_redundancy_review,
)
from super_uk_content.utils import (  # noqa: E402
    sha256_file,
    stable_hash,
    write_json,
    write_yaml,
)


FIXTURES = Path(__file__).resolve().parent / "fixtures" / "runtime-evidence"


def _write_hashed(path: Path, payload: dict, hash_field: str) -> dict:
    sealed = dict(payload)
    sealed[hash_field] = stable_hash(sealed)
    write_json(path, sealed)
    return sealed


def _report(
    path: Path,
    phase: str,
    content: Path,
    units: list[dict],
    *,
    producer_run_id: str | None = None,
) -> dict:
    producer = producer_run_id or f"producer-{phase}"
    if phase in {"semantic_architecture", "blueprint"}:
        task = prepare_redundancy_task(
            phase=phase,
            producer_run_id=producer,
            raw_units=units,
        )
    else:
        task = prepare_redundancy_task(
            phase=phase,
            producer_run_id=producer,
            text_path=content,
        )
    review = {
        "artifact_type": "semantic_redundancy_review",
        "task_sha256": task["task_sha256"],
        "candidate_sha256": task["candidate_sha256"],
        "reviewer_run_id": f"reviewer-{phase}",
        "execution_mode": "dedicated_host_subagent",
        "reviewer_role": "semantic_redundancy_reviewer",
        "fresh_context": True,
        "full_candidate_received": True,
        "independent": True,
        "global_review": {
            "all_units_reviewed": True,
            "shortlist_only": False,
            "missed_pair_scan_performed": True,
        },
        "judgments": [
            {
                "pair_id": row["pair_id"],
                "left_id": row["left_id"],
                "right_id": row["right_id"],
                "classification": "distinct",
                "rationale": "Разные reader jobs и новая информация.",
            }
            for row in task["required_pairs"]
        ],
    }
    report = verify_redundancy_review(task, review)
    write_json(path, report)
    return report


def _blueprint(units: list[dict]) -> dict:
    return {
        "blocks": [
            {
                "block_id": row["unit_id"],
                "title": row["text"],
                "reader_job": row["reader_job"],
                "main_claim": row["main_claim"],
                "new_information": row["new_information"],
            }
            for row in units
        ]
    }


def _write_attempt(
    run_root: Path,
    step_id: str,
    producer_run_id: str,
    source: Path,
    *,
    execution_number: int = 1,
) -> dict:
    artifact_dir = run_root / "steps" / step_id / "artifacts"
    artifact_dir.mkdir(parents=True, exist_ok=True)
    suffix = source.suffix or ".artifact"
    candidate = artifact_dir / f"candidate-{execution_number}{suffix}"
    shutil.copy2(source, candidate)
    attempt = {
        "step_id": step_id,
        "execution_number": execution_number,
        "producer_run_id": producer_run_id,
        "candidate_ref": candidate.relative_to(run_root).as_posix(),
        "candidate_sha256": sha256_file(candidate),
    }
    attempt["attempt_sha256"] = stable_hash(attempt)
    write_yaml(
        run_root / "steps" / step_id / f"attempt-{execution_number}.yaml",
        attempt,
    )
    return attempt


def _phase_attempts_and_reports(
    work: Path,
    run_root: Path,
    content: Path,
    structure_units: list[dict],
) -> tuple[list[str], dict[str, Path]]:
    blueprint_payload = _blueprint(structure_units)
    blueprint_path = work / "blueprint.json"
    write_json(blueprint_path, blueprint_payload)
    active_steps = [
        "build-content-blueprint",
        "write-content",
        "edit-content",
        "verify-semantic-output",
        "final-quality-check",
    ]
    _write_attempt(
        run_root,
        "build-content-blueprint",
        "producer-blueprint",
        blueprint_path,
    )
    _write_attempt(run_root, "write-content", "producer-draft", content)
    _write_attempt(run_root, "edit-content", "producer-edit", content)
    _write_attempt(
        run_root,
        "verify-semantic-output",
        "producer-final",
        content,
    )
    reports: dict[str, Path] = {}
    for key, phase, producer, raw_units in (
        ("structure", "blueprint", "producer-blueprint", blueprint_payload),
        ("final", "final", "producer-final", structure_units),
    ):
        report_path = work / f"{key}.json"
        _report(
            report_path,
            phase,
            content,
            raw_units,
            producer_run_id=producer,
        )
        reports[key] = report_path
    return active_steps, reports


def _persist_under_durable_root(
    durable_root: Path,
    identity: str,
    version: str,
    source: Path,
) -> Path:
    target = durable_root.joinpath(*identity.split("/"), version)
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, target)
    return target


def _receipt(
    path: Path,
    kind: str,
    source: Path,
    *,
    identity: str,
    version: str,
    provider: str = "configured_durable_filesystem",
    byte_readback_available: bool = True,
    extra: dict | None = None,
) -> dict:
    payload = {
        "schema_version": 1,
        "artifact_type": "persistence_receipt",
        "receipt_kind": kind,
        "status": "persisted",
        "provider": provider,
        "persistent_identity": identity,
        "persistent_version": version,
        "byte_size": source.stat().st_size,
        "sha256": sha256_file(source),
        "byte_readback_available": byte_readback_available,
    }
    if extra:
        payload.update(extra)
    return _write_hashed(path, payload, "receipt_sha256")


def _repairable_pre_edit_report(
    path: Path,
    content: Path,
    *,
    producer_run_id: str = "producer-edit",
) -> dict:
    task = prepare_redundancy_task(
        phase="pre_edit",
        producer_run_id=producer_run_id,
        text_path=content,
    )
    judgments = []
    for index, row in enumerate(task["required_pairs"]):
        judgment = {
            "pair_id": row["pair_id"],
            "left_id": row["left_id"],
            "right_id": row["right_id"],
            "classification": "harmful_duplicate" if index == 0 else "distinct",
            "rationale": "Повтор требует редакторского ремонта.",
        }
        if index == 0:
            judgment["repair_action"] = "Развести reader jobs двух блоков."
        judgments.append(judgment)
    review = {
        "artifact_type": "semantic_redundancy_review",
        "task_sha256": task["task_sha256"],
        "candidate_sha256": task["candidate_sha256"],
        "reviewer_run_id": "reviewer-pre-edit",
        "execution_mode": "dedicated_host_subagent",
        "reviewer_role": "semantic_redundancy_reviewer",
        "fresh_context": True,
        "full_candidate_received": True,
        "independent": True,
        "global_review": {
            "all_units_reviewed": True,
            "shortlist_only": False,
            "missed_pair_scan_performed": True,
        },
        "judgments": judgments,
    }
    report = verify_redundancy_review(task, review)
    write_json(path, report)
    return report


def _post_edit_repair_report(
    path: Path,
    content: Path,
    pre_edit_report: dict,
    *,
    include_lineage: bool,
) -> dict:
    task = prepare_redundancy_task(
        phase="edited",
        producer_run_id="producer-edit",
        text_path=content,
    )
    blocking_ids = [
        row["pair_id"]
        for row in pre_edit_report["judgments"]
        if row.get("classification") in {
            "harmful_duplicate",
            "partial_overlap",
            "contradiction",
        }
    ]
    review = {
        "artifact_type": "semantic_redundancy_review",
        "task_sha256": task["task_sha256"],
        "candidate_sha256": task["candidate_sha256"],
        "reviewer_run_id": "reviewer-edited",
        "execution_mode": "dedicated_host_subagent",
        "reviewer_role": "semantic_redundancy_reviewer",
        "fresh_context": True,
        "full_candidate_received": True,
        "independent": True,
        "global_review": {
            "all_units_reviewed": True,
            "shortlist_only": False,
            "missed_pair_scan_performed": True,
        },
        "judgments": [
            {
                "pair_id": row["pair_id"],
                "left_id": row["left_id"],
                "right_id": row["right_id"],
                "classification": "distinct",
                "rationale": "После ремонта блоки решают разные задачи.",
            }
            for row in task["required_pairs"]
        ],
        "repair_lineage": (
            [
                {
                    "previous_pair_id": pair_id,
                    "resolution": "differentiated",
                    "explanation": "Новая версия развела тезисы и reader jobs.",
                }
                for pair_id in blocking_ids
            ]
            if include_lineage
            else []
        ),
    }
    report = verify_redundancy_review(
        task,
        review,
        previous_report=pre_edit_report if include_lineage else None,
    )
    write_json(path, report)
    return report


class RuntimeHardGateTests(unittest.TestCase):
    def test_dev5_run_without_source_manifest_is_blocked(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            init_project(project, "Missing source manifest")
            request = {
                "family": "article",
                "operation": "create",
                "topic": "Проверка",
                "semantic_evidence_current": True,
            }
            route = build_route_plan(request, project_root=project)
            created = create_run_pack(project, "missing-source-manifest", request, route)
            manifest = (
                Path(created["run_root"])
                / "inputs"
                / "source-input-manifest.json"
            )
            manifest.unlink()
            result = verify_run_integrity(created["run_root"])
            self.assertIn("source_input_manifest_missing", result["blockers"])

    def test_source_snapshot_manifest_is_a_hard_integrity_gate(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            init_project(project, "Runtime gate")
            missing = project / "missing.xlsx"
            request = {
                "family": "article",
                "operation": "create",
                "topic": "Проверка",
                "source_tz": str(missing),
                "tz_format": "task_report_extended",
                "semantic_evidence_current": True,
            }
            route = build_route_plan(request, project_root=project)
            created = create_run_pack(project, "source-gate", request, route)
            result = verify_run_integrity(created["run_root"])
            self.assertEqual(result["status"], "fail")
            self.assertIn("source_input_snapshot_unresolved:1", result["blockers"])

    def test_source_xlsx_bytes_are_snapshotted_and_tamper_detected(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            init_project(project, "Source snapshot")
            source = project / "task-report-source.xlsx"
            from openpyxl import Workbook

            workbook = Workbook()
            workbook.active.title = "Текстовый анализ"
            workbook.active.append(["Слово", "Количество"])
            workbook.active.append(["проверка", 1])
            workbook.save(source)
            workbook.close()
            request = {
                "family": "article",
                "operation": "create",
                "topic": "Проверка snapshot",
                "source_tz": str(source),
                "tz_format": "task_report_extended",
                "semantic_evidence_current": True,
            }
            route = build_route_plan(request, project_root=project)
            created = create_run_pack(project, "source-snapshot", request, route)
            run_root = Path(created["run_root"])
            manifest = json.loads(
                (run_root / "inputs" / "source-input-manifest.json").read_text()
            )
            self.assertEqual(manifest["unresolved_count"], 0)
            self.assertEqual(len(manifest["entries"]), 1)
            snapshot = run_root / manifest["entries"][0]["snapshot_ref"]
            self.assertEqual(snapshot.read_bytes(), source.read_bytes())
            self.assertEqual(verify_run_integrity(run_root)["status"], "pass")

            snapshot.write_bytes(snapshot.read_bytes() + b"tampered")
            result = verify_run_integrity(run_root)
            self.assertEqual(result["status"], "fail")
            self.assertIn("source_input_snapshot_size_mismatch:1", result["blockers"])
            self.assertIn("source_input_snapshot_hash_mismatch:1", result["blockers"])

    def test_final_evidence_snapshots_all_reports_and_receipts(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            work = Path(temporary)
            run_root = work / "material-001"
            (run_root / "inputs").mkdir(parents=True)
            content = work / "final.md"
            content.write_bytes((FIXTURES / "final-content.md").read_bytes())
            final_hash = sha256_file(content)
            units = json.loads((FIXTURES / "structure-units.json").read_text())
            active_steps, reports = _phase_attempts_and_reports(
                work,
                run_root,
                content,
                units,
            )

            source_file = run_root / "inputs" / "source-files" / "source-001.xlsx"
            source_file.parent.mkdir(parents=True)
            source_file.write_bytes(b"exact workbook bytes")
            source_manifest = {
                "schema_version": 1,
                "artifact_type": "source_input_manifest",
                "created_at": "2026-08-22T00:00:00+00:00",
                "entries": [{
                    "field": "source_tz",
                    "source_ref": "original.xlsx",
                    "snapshot_status": "snapshotted",
                    "snapshot_ref": source_file.relative_to(run_root).as_posix(),
                    "byte_size": source_file.stat().st_size,
                    "sha256": sha256_file(source_file),
                }],
                "unresolved_count": 0,
            }
            _write_hashed(
                run_root / "inputs" / "source-input-manifest.json",
                source_manifest,
                "manifest_sha256",
            )
            source_manifest_path = run_root / "inputs" / "source-input-manifest.json"
            completion_path = work / "tz-completion-report.json"
            write_json(
                completion_path,
                build_tz_completion_report(
                    content.read_bytes().decode("utf-8")
                ),
            )

            recovery_entries = [
                {
                    "role": "final_content",
                    "source_ref": str(content),
                },
                {
                    "role": "source_input_manifest",
                    "source_ref": str(source_manifest_path),
                    "package_path": "inputs/source-input-manifest.json",
                },
                {
                    "role": "source_input_001",
                    "source_ref": str(source_file),
                    "package_path": source_file.relative_to(run_root).as_posix(),
                },
                {
                    "role": "tz_completion_report",
                    "source_ref": str(completion_path),
                    "package_path": (
                        "steps/final-quality-check/artifacts/evidence-1/"
                        "tz-completion-report.json"
                    ),
                },
            ]
            for key, path in reports.items():
                recovery_entries.append({
                    "role": f"redundancy_{key}",
                    "source_ref": str(path),
                })
            recovery_path = work / "persisted-recovery.zip"
            build_recovery_package(
                recovery_path,
                run_root.name,
                recovery_entries,
            )

            durable_root = work / "durable"
            material_identity = "materials/material-001"
            material_version = "v1.md"
            _persist_under_durable_root(
                durable_root,
                material_identity,
                material_version,
                content,
            )
            material_receipt_path = work / "material-receipt.json"
            _receipt(
                material_receipt_path,
                "material",
                content,
                identity=material_identity,
                version=material_version,
            )
            recovery_identity = "recovery/material-001"
            recovery_version = "v1.zip"
            _persist_under_durable_root(
                durable_root,
                recovery_identity,
                recovery_version,
                recovery_path,
            )
            recovery_receipt_path = work / "recovery-receipt.json"
            _receipt(
                recovery_receipt_path,
                "recovery_package",
                recovery_path,
                identity=recovery_identity,
                version=recovery_version,
            )
            evidence = {
                "schema_version": 1,
                "artifact_type": "step_evidence_manifest",
                "redundancy_reports": {
                    key: {"ref": str(path)} for key, path in reports.items()
                },
                "accepted_content_ref": str(content),
                "accepted_content_sha256": final_hash,
                "semantic_completion": {
                    "report_ref": str(completion_path),
                },
                "persistence": {
                    "material_receipt_ref": str(material_receipt_path),
                    "recovery_package_ref": str(recovery_path),
                    "recovery_receipt_ref": str(recovery_receipt_path),
                },
            }
            with patch.dict(
                os.environ,
                {"SUPER_UK_DURABLE_ROOT": str(durable_root)},
            ):
                snapshot = snapshot_and_validate_step_evidence(
                    run_root,
                    "final-quality-check",
                    1,
                    evidence,
                    candidate_sha256=final_hash,
                    active_steps=active_steps,
                    candidate_path=content,
                    final_checker_run_id="reviewer-final",
                    current_producer_run_id="producer-final",
                )
                self.assertEqual(snapshot["blockers"], [])
                final_candidate = (
                    run_root
                    / "steps"
                    / "final-quality-check"
                    / "artifacts"
                    / "candidate-1.md"
                )
                final_candidate.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(content, final_candidate)
                attempt = {
                    "execution_number": 1,
                    "producer_run_id": "producer-final",
                    "candidate_ref": final_candidate.relative_to(
                        run_root
                    ).as_posix(),
                    "candidate_sha256": final_hash,
                    "upstream_candidate_sha256": snapshot[
                        "upstream_candidate_sha256"
                    ],
                    "evidence_manifest_ref": snapshot["evidence_manifest_ref"],
                    "evidence_manifest_sha256": snapshot[
                        "evidence_manifest_sha256"
                    ],
                    "evidence_manifest_content_sha256": snapshot[
                        "evidence_manifest_content_sha256"
                    ],
                    "checker": {"checker_run_id": "reviewer-final"},
                    "decision": {"status": "passed"},
                }
                self.assertEqual(
                    validate_persisted_step_evidence(
                        run_root,
                        "final-quality-check",
                        attempt,
                        active_steps=active_steps,
                    ),
                    [],
                )
                persisted_manifest = json.loads(
                    (run_root / snapshot["evidence_manifest_ref"]).read_text(
                        encoding="utf-8"
                    )
                )
                persisted_completion = (
                    run_root
                    / persisted_manifest["semantic_completion"]["report_ref"]
                )
                original_completion_bytes = persisted_completion.read_bytes()
                persisted_completion.write_bytes(
                    original_completion_bytes + b"\n"
                )
                tamper_blockers = validate_persisted_step_evidence(
                    run_root,
                    "final-quality-check",
                    attempt,
                    active_steps=active_steps,
                )
                self.assertIn(
                    "persisted_semantic_completion_file_hash_mismatch:report",
                    tamper_blockers,
                )
                persisted_completion.write_bytes(original_completion_bytes)
                self.assertEqual(
                    [],
                    validate_persisted_step_evidence(
                        run_root,
                        "final-quality-check",
                        attempt,
                        active_steps=active_steps,
                    ),
                )
            expected_hashes = {
                row["role"]: row["sha256"]
                for row in build_recovery_package(
                    work / "determinism-check.zip",
                    run_root.name,
                    recovery_entries,
                )["manifest"]["entries"]
            }
            self.assertEqual(
                sha256_file(recovery_path),
                sha256_file(work / "determinism-check.zip"),
            )
            shutil.rmtree(run_root)
            content.unlink()
            for path in reports.values():
                path.unlink()
            restored = restore_recovery_package(
                recovery_path,
                work / "cold-restore",
            )
            self.assertEqual(restored["status"], "restored")
            self.assertEqual(
                {row["role"]: row["sha256"] for row in restored["entries"]},
                expected_hashes,
            )
            restored_root = work / "cold-restore"
            restored_source_manifest = json.loads(
                (restored_root / "inputs" / "source-input-manifest.json").read_text()
            )
            restored_source = (
                restored_root
                / restored_source_manifest["entries"][0]["snapshot_ref"]
            )
            self.assertTrue(restored_source.is_file())
            self.assertEqual(
                sha256_file(restored_source),
                restored_source_manifest["entries"][0]["sha256"],
            )

    def test_final_report_producer_is_bound_to_upstream_attempt(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            work = Path(temporary)
            run_root = work / "producer-binding"
            upstream_dir = run_root / "steps" / "build-content-blueprint"
            upstream_dir.mkdir(parents=True)
            blueprint_candidate = upstream_dir / "candidate.json"
            blueprint_candidate.write_text('{"note":"opaque legacy blueprint"}\n')
            (upstream_dir / "attempt-1.yaml").write_text(
                "producer_run_id: expected-blueprint-producer\n"
                f"candidate_ref: {blueprint_candidate.relative_to(run_root).as_posix()}\n"
                f"candidate_sha256: {sha256_file(blueprint_candidate)}\n",
                encoding="utf-8",
            )
            content = work / "final.md"
            content.write_bytes((FIXTURES / "final-content.md").read_bytes())
            units = json.loads((FIXTURES / "structure-units.json").read_text())
            reports = {}
            for key, phase in {
                "structure": "blueprint",
                "final": "final",
            }.items():
                path = work / f"binding-{key}.json"
                _report(path, phase, content, units, producer_run_id="foreign-producer")
                reports[key] = {"ref": str(path)}
            snapshot = snapshot_and_validate_step_evidence(
                run_root,
                "final-quality-check",
                1,
                {
                    "schema_version": 1,
                    "artifact_type": "step_evidence_manifest",
                    "redundancy_reports": reports,
                    "accepted_content_ref": str(content),
                    "accepted_content_sha256": sha256_file(content),
                },
                candidate_sha256=sha256_file(content),
                active_steps=["build-content-blueprint", "final-quality-check"],
            )
            self.assertIn(
                "final_report_producer_binding_mismatch:structure",
                snapshot["blockers"],
            )

    def test_self_resealed_fake_pair_inventory_fails_for_every_final_phase(self) -> None:
        for forged_key in ("structure", "final"):
            with self.subTest(forged_key=forged_key), tempfile.TemporaryDirectory() as temporary:
                work = Path(temporary)
                run_root = work / f"forged-{forged_key}"
                content = work / "final.md"
                content.write_bytes((FIXTURES / "final-content.md").read_bytes())
                units = json.loads((FIXTURES / "structure-units.json").read_text())
                active_steps, reports = _phase_attempts_and_reports(
                    work,
                    run_root,
                    content,
                    units,
                )
                forged = json.loads(reports[forged_key].read_text())
                forged["judgments"][0]["pair_id"] = "pair-00000000000000000000"
                forged["judgments"][0]["left_id"] = "forged-left"
                forged["judgments"][0]["right_id"] = "forged-right"
                forged["report_sha256"] = stable_hash(
                    {
                        key: value
                        for key, value in forged.items()
                        if key != "report_sha256"
                    }
                )
                write_json(reports[forged_key], forged)
                snapshot = snapshot_and_validate_step_evidence(
                    run_root,
                    "final-quality-check",
                    1,
                    {
                        "schema_version": 1,
                        "artifact_type": "step_evidence_manifest",
                        "redundancy_reports": {
                            key: {"ref": str(path)}
                            for key, path in reports.items()
                        },
                        "accepted_content_ref": str(content),
                        "accepted_content_sha256": sha256_file(content),
                    },
                    candidate_sha256=sha256_file(content),
                    active_steps=active_steps,
                    candidate_path=content,
                )
                self.assertTrue(
                    any(
                        blocker.startswith(
                            f"{forged_key}:semantic_redundancy_report_unknown_pair:"
                        )
                        for blocker in snapshot["blockers"]
                    ),
                    snapshot["blockers"],
                )

    def test_final_report_reviewer_cannot_be_any_upstream_producer(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            work = Path(temporary)
            run_root = work / "reviewer-lineage"
            content = work / "final.md"
            content.write_bytes((FIXTURES / "final-content.md").read_bytes())
            units = json.loads((FIXTURES / "structure-units.json").read_text())
            active_steps, reports = _phase_attempts_and_reports(
                work,
                run_root,
                content,
                units,
            )
            final_report = json.loads(reports["final"].read_text())
            final_report["reviewer_run_id"] = "producer-edit"
            final_report["report_sha256"] = stable_hash(
                {
                    key: value
                    for key, value in final_report.items()
                    if key != "report_sha256"
                }
            )
            write_json(reports["final"], final_report)
            snapshot = snapshot_and_validate_step_evidence(
                run_root,
                "final-quality-check",
                1,
                {
                    "schema_version": 1,
                    "artifact_type": "step_evidence_manifest",
                    "redundancy_reports": {
                        key: {"ref": str(path)} for key, path in reports.items()
                    },
                    "accepted_content_ref": str(content),
                    "accepted_content_sha256": sha256_file(content),
                },
                candidate_sha256=sha256_file(content),
                active_steps=active_steps,
                candidate_path=content,
                final_checker_run_id="producer-edit",
                current_producer_run_id="producer-final",
            )
            self.assertIn(
                "final_report_reviewer_in_producer_lineage:final",
                snapshot["blockers"],
            )

    def test_semantic_completion_step_does_not_own_final_redundancy_report(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            work = Path(temporary)
            run_root = work / "persisted-pair-reseal"
            content = work / "final.md"
            content.write_bytes((FIXTURES / "final-content.md").read_bytes())
            attempt = _write_attempt(
                run_root,
                "verify-semantic-output",
                "producer-final",
                content,
            )
            snapshot = snapshot_and_validate_step_evidence(
                run_root,
                "verify-semantic-output",
                1,
                {
                    "schema_version": 1,
                    "artifact_type": "step_evidence_manifest",
                    "redundancy_reports": {},
                },
                candidate_sha256=sha256_file(content),
                active_steps=["verify-semantic-output"],
                candidate_path=run_root / attempt["candidate_ref"],
            )
            self.assertEqual(snapshot["blockers"], [])
            attempt.update({
                "upstream_candidate_sha256": snapshot["upstream_candidate_sha256"],
                "evidence_manifest_ref": snapshot["evidence_manifest_ref"],
                "evidence_manifest_sha256": snapshot["evidence_manifest_sha256"],
                "evidence_manifest_content_sha256": snapshot[
                    "evidence_manifest_content_sha256"
                ],
                "decision": {"status": "passed"},
            })

            manifest_path = run_root / snapshot["evidence_manifest_ref"]
            manifest = json.loads(manifest_path.read_text())
            self.assertEqual({}, manifest["redundancy_reports"])
            self.assertEqual(
                [],
                validate_persisted_step_evidence(
                    run_root,
                    "verify-semantic-output",
                    attempt,
                    active_steps=["verify-semantic-output"],
                ),
            )

    def test_pre_edit_and_post_edit_phases_are_not_supported(self) -> None:
        content = FIXTURES / "final-content.md"
        for phase in ("pre_edit", "edited", "draft", "semantic_architecture"):
            with self.subTest(phase=phase), self.assertRaisesRegex(
                ValueError,
                "unsupported phase",
            ):
                prepare_redundancy_task(
                    phase=phase,
                    producer_run_id="producer",
                    text_path=content,
                )
        return
        with tempfile.TemporaryDirectory() as temporary:
            work = Path(temporary)
            run_root = work / "pre-edit-binding"
            content = work / "input.md"
            content.write_bytes((FIXTURES / "final-content.md").read_bytes())
            edited = work / "edited.md"
            edited.write_text(
                "# Материал\n\n## Первый раздел\n\nНовый первый тезис.\n\n"
                "## Второй раздел\n\nНовый второй тезис.\n",
                encoding="utf-8",
            )
            foreign = work / "foreign.md"
            foreign.write_text(
                "# Чужой материал\n\n## Иной A\n\nЧужой текст A.\n\n"
                "## Иной B\n\nЧужой текст B.\n",
                encoding="utf-8",
            )
            _write_attempt(
                run_root,
                "check-language-naturalness",
                "producer-language",
                content,
            )
            pre_path = work / "pre.json"
            post_path = work / "post.json"
            _report(
                pre_path,
                "pre_edit",
                foreign,
                [],
                producer_run_id="producer-edit",
            )
            _report(
                post_path,
                "edited",
                edited,
                [],
                producer_run_id="producer-edit",
            )
            snapshot = snapshot_and_validate_step_evidence(
                run_root,
                "edit-content",
                1,
                {
                    "schema_version": 1,
                    "artifact_type": "step_evidence_manifest",
                    "redundancy_reports": {
                        "pre_edit": {"ref": str(pre_path)},
                        "post_edit": {"ref": str(post_path)},
                    },
                },
                candidate_sha256=sha256_file(edited),
                active_steps=["check-language-naturalness", "edit-content"],
                candidate_path=edited,
            )
            self.assertIn(
                "pre_edit:semantic_redundancy_report_candidate_hash_mismatch",
                snapshot["blockers"],
            )

    def test_only_blueprint_and_final_are_canonical_redundancy_phases(self) -> None:
        units = json.loads((FIXTURES / "structure-units.json").read_text())
        blueprint = prepare_redundancy_task(
            phase="blueprint",
            producer_run_id="producer-blueprint",
            raw_units=units,
        )
        final = prepare_redundancy_task(
            phase="final",
            producer_run_id="producer-final",
            text_path=FIXTURES / "final-content.md",
        )
        self.assertEqual("blueprint", blueprint["phase"])
        self.assertEqual("final", final["phase"])
        return
        for include_lineage in (True, False):
            with self.subTest(include_lineage=include_lineage), tempfile.TemporaryDirectory() as temporary:
                work = Path(temporary)
                run_root = work / "repair-lineage"
                pre_content = work / "pre.md"
                pre_content.write_bytes((FIXTURES / "final-content.md").read_bytes())
                post_content = work / "post.md"
                post_content.write_text(
                    "# Проверочный материал\n\n## Первый раздел\n\n"
                    "Первый раздел фиксирует решение.\n\n## Второй раздел\n\n"
                    "Второй раздел описывает независимую проверку и критерии.\n",
                    encoding="utf-8",
                )
                _write_attempt(
                    run_root,
                    "check-language-naturalness",
                    "producer-language",
                    pre_content,
                )
                pre_path = work / "pre-report.json"
                post_path = work / "post-report.json"
                pre_report = _repairable_pre_edit_report(pre_path, pre_content)
                self.assertEqual(pre_report["status"], "fail")
                _post_edit_repair_report(
                    post_path,
                    post_content,
                    pre_report,
                    include_lineage=include_lineage,
                )
                snapshot = snapshot_and_validate_step_evidence(
                    run_root,
                    "edit-content",
                    1,
                    {
                        "schema_version": 1,
                        "artifact_type": "step_evidence_manifest",
                        "redundancy_reports": {
                            "pre_edit": {"ref": str(pre_path)},
                            "post_edit": {"ref": str(post_path)},
                        },
                    },
                    candidate_sha256=sha256_file(post_content),
                    active_steps=["check-language-naturalness", "edit-content"],
                    candidate_path=post_content,
                )
                lineage_blocker = (
                    "edit_repair:semantic_redundancy_repair_lineage_incomplete"
                )
                if include_lineage:
                    self.assertEqual(snapshot["blockers"], [])
                else:
                    self.assertIn(lineage_blocker, snapshot["blockers"])

    def test_final_candidate_must_be_the_accepted_content(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            work = Path(temporary)
            run_root = work / "candidate-binding"
            content = work / "final.md"
            content.write_bytes((FIXTURES / "final-content.md").read_bytes())
            units = json.loads((FIXTURES / "structure-units.json").read_text())
            reports = {}
            for key, phase in {
                "structure": "blueprint",
                "final": "final",
            }.items():
                path = work / f"candidate-{key}.json"
                _report(path, phase, content, units)
                reports[key] = {"ref": str(path)}
            snapshot = snapshot_and_validate_step_evidence(
                run_root,
                "final-quality-check",
                1,
                {
                    "schema_version": 1,
                    "artifact_type": "step_evidence_manifest",
                    "redundancy_reports": reports,
                    "accepted_content_ref": str(content),
                    "accepted_content_sha256": sha256_file(content),
                },
                candidate_sha256="f" * 64,
                active_steps=["final-quality-check"],
            )
            self.assertIn(
                "accepted_content_candidate_hash_mismatch",
                snapshot["blockers"],
            )

    def test_handoff_fails_without_persistence_evidence(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            run_root = Path(temporary) / "material-002"
            (run_root / "steps" / "final-quality-check").mkdir(parents=True)
            write_json(run_root / "route-card.yaml", {
                "steps": [{"id": "final-quality-check", "status": "required"}]
            })
            # A declared pass cannot bypass the evidence gate.
            (run_root / "steps" / "final-quality-check" / "attempt-1.yaml").write_text(
                "execution_number: 1\ndecision:\n  status: passed\n",
                encoding="utf-8",
            )
            result = handoff_persistence_status(run_root)
            self.assertEqual(result["status"], "fail")
            self.assertIn(
                "persisted_step_evidence_missing:final-quality-check",
                result["blockers"],
            )

    def test_persistence_receipt_requires_allowlisted_provider_and_real_readback(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            work = Path(temporary)
            durable_root = work / "durable"
            source = work / "material.md"
            source.write_text("durable artifact bytes\n", encoding="utf-8")
            identity = "materials/material-001"
            version = "v1.md"
            _persist_under_durable_root(
                durable_root,
                identity,
                version,
                source,
            )
            receipt_path = work / "receipt.json"
            valid = _receipt(
                receipt_path,
                "material",
                source,
                identity=identity,
                version=version,
            )
            snapshot_root = work / "snapshots"
            with patch.dict(
                os.environ,
                {"SUPER_UK_DURABLE_ROOT": str(durable_root)},
            ):
                self.assertEqual(
                    _validate_receipt(
                        valid,
                        expected_kind="material",
                        expected_sha256=sha256_file(source),
                        expected_size=source.stat().st_size,
                        snapshot_root=snapshot_root,
                    ),
                    [],
                )
                self.assertEqual(
                    (snapshot_root / "readback-material.md").read_bytes(),
                    source.read_bytes(),
                )

                forbidden = dict(valid)
                forbidden["provider"] = "receipt_supplied_local_path"
                forbidden["receipt_sha256"] = stable_hash(
                    {
                        key: value
                        for key, value in forbidden.items()
                        if key != "receipt_sha256"
                    }
                )
                self.assertIn(
                    "persistence_receipt_provider_not_allowed:material",
                    _validate_receipt(
                        forbidden,
                        expected_kind="material",
                        expected_sha256=sha256_file(source),
                        expected_size=source.stat().st_size,
                    ),
                )

                metadata_only = dict(valid)
                metadata_only["byte_readback_available"] = False
                metadata_only["local_version_metadata_applied"] = True
                metadata_only["receipt_sha256"] = stable_hash(
                    {
                        key: value
                        for key, value in metadata_only.items()
                        if key != "receipt_sha256"
                    }
                )
                metadata_snapshot = work / "metadata-snapshot"
                self.assertIn(
                    "persistence_receipt_readback_required:material",
                    _validate_receipt(
                        metadata_only,
                        expected_kind="material",
                        expected_sha256=sha256_file(source),
                        expected_size=source.stat().st_size,
                        snapshot_root=metadata_snapshot,
                    ),
                )
                self.assertFalse(metadata_snapshot.exists())

                generic_ref = dict(valid)
                generic_ref["persistent_identity"] = "missing/material"
                generic_ref["readback_ref"] = str(source)
                generic_ref["receipt_sha256"] = stable_hash(
                    {
                        key: value
                        for key, value in generic_ref.items()
                        if key != "receipt_sha256"
                    }
                )
                self.assertIn(
                    "persistence_receipt_readback_missing:material",
                    _validate_receipt(
                        generic_ref,
                        expected_kind="material",
                        expected_sha256=sha256_file(source),
                        expected_size=source.stat().st_size,
                    ),
                )

    def test_persistence_receipt_rejects_mismatched_provider_bytes(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            work = Path(temporary)
            durable_root = work / "durable"
            source = work / "material.md"
            source.write_text("expected bytes\n", encoding="utf-8")
            identity = "materials/material-002"
            version = "v1.md"
            persisted = _persist_under_durable_root(
                durable_root,
                identity,
                version,
                source,
            )
            persisted.write_text("substituted bytes\n", encoding="utf-8")
            receipt = _receipt(
                work / "receipt.json",
                "material",
                source,
                identity=identity,
                version=version,
            )
            snapshot_root = work / "snapshots"
            with patch.dict(
                os.environ,
                {"SUPER_UK_DURABLE_ROOT": str(durable_root)},
            ):
                blockers = _validate_receipt(
                    receipt,
                    expected_kind="material",
                    expected_sha256=sha256_file(source),
                    expected_size=source.stat().st_size,
                    snapshot_root=snapshot_root,
                )
            self.assertIn(
                "persistence_receipt_readback_hash_mismatch:material",
                blockers,
            )
            self.assertFalse(snapshot_root.exists())

    def test_draft_step_has_no_redundancy_evidence_gate(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            run_root = Path(temporary) / "material-003"
            (run_root / "steps" / "write-content").mkdir(parents=True)
            snapshot = snapshot_and_validate_step_evidence(
                run_root,
                "write-content",
                1,
                None,
                candidate_sha256="1" * 64,
                active_steps=["write-content"],
            )
            self.assertEqual([], snapshot["blockers"])
            attempt = {
                "execution_number": 1,
                "candidate_sha256": "1" * 64,
                "upstream_candidate_sha256": {},
                "evidence_manifest_ref": snapshot["evidence_manifest_ref"],
                "evidence_manifest_sha256": snapshot["evidence_manifest_sha256"],
                "evidence_manifest_content_sha256": snapshot[
                    "evidence_manifest_content_sha256"
                ],
                "decision": {"status": "passed"},
            }
            self.assertEqual(
                validate_persisted_step_evidence(
                    run_root,
                    "write-content",
                    attempt,
                    active_steps=["write-content"],
                ),
                [],
            )


if __name__ == "__main__":
    unittest.main()

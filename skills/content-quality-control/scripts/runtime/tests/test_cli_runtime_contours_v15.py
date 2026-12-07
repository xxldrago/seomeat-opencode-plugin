from __future__ import annotations

from contextlib import redirect_stderr, redirect_stdout
from concurrent.futures import ThreadPoolExecutor
from io import StringIO
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch


RUNTIME_ROOT = Path(__file__).resolve().parents[1]
if str(RUNTIME_ROOT) not in sys.path:
    sys.path.insert(0, str(RUNTIME_ROOT))
SKILL_ROOT = Path(__file__).resolve().parents[3]
os.environ.setdefault("SUPER_UK_SYSTEM_ROOT", str(SKILL_ROOT / "references" / "system"))

from super_uk_content.cli import (  # noqa: E402
    _compact_recorded_step_result,
    _json_or_yaml_or_inline,
    _run_root_command_lock,
    build_parser,
    main as cli_main,
)
from super_uk_content.execution_identity import attest_execution_identity  # noqa: E402
from super_uk_content.project_pack import init_project  # noqa: E402
from super_uk_content.utils import read_data, write_json  # noqa: E402


class CliRuntimeContoursV15Tests(unittest.TestCase):
    def _installed_failure(self, argv: list[str]) -> tuple[int, dict, str]:
        stdout = StringIO()
        stderr = StringIO()
        with patch.object(
            sys,
            "argv",
            ["super_uk_content_cli.py", *argv],
        ), redirect_stdout(stdout), redirect_stderr(stderr):
            with self.assertRaises(SystemExit) as raised:
                cli_main()
        return raised.exception.code, json.loads(stdout.getvalue()), stderr.getvalue()

    def test_cli_exposes_all_new_runtime_contours(self) -> None:
        help_text = build_parser().format_help()
        for command in (
            "knowledge-index",
            "knowledge-retrieve",
            "execution-identity-issue",
            "content-register",
            "visual-branch-resolve",
            "writer-prepare",
            "writer-finalize",
            "semantic-finalize",
            "semantic-strategy-review-prepare",
            "semantic-strategy-review-submit",
            "semantic-strategy-finalize",
            "visual-plan-finalize",
            "final-review-prepare",
            "final-review-submit",
            "final-finalize",
            "final-repair-prepare",
            "final-repair-register",
        ):
            self.assertIn(command, help_text)

    def test_recheck_only_preserves_blockers_without_candidate_attempt(self) -> None:
        compact = _compact_recorded_step_result(
            {
                "status": "recheck_only",
                "step_id": "design-semantic-strategy",
                "execution_count": 1,
                "candidate_sha256": "a" * 64,
                "blocker_codes": [
                    "writer_strategy_review_active_coverage_incomplete"
                ],
                "note": "Rerun the checker for the same candidate.",
            },
            {
                "action": "repair_step",
                "execution_count": 1,
                "step_guide": {
                    "strategy_repair_command": "must-not-survive",
                    "strategy_exclusion_contract": {"items": []},
                },
            },
        )

        self.assertEqual("recheck_only", compact["decision"])
        self.assertFalse(compact["candidate_attempt_recorded"])
        self.assertEqual(1, compact["execution_count"])
        self.assertEqual(
            ["writer_strategy_review_active_coverage_incomplete"],
            compact["blocker_codes"],
        )
        guide = compact["next_action"]["step_guide"]
        self.assertTrue(guide["strategy_review_recheck_required"])
        self.assertNotIn("strategy_repair_command", guide)
        self.assertNotIn("strategy_exclusion_contract", guide)

    def test_non_strategy_recheck_requires_candidate_change(self) -> None:
        compact = _compact_recorded_step_result(
            {
                "status": "recheck_only",
                "step_id": "research-evidence",
                "execution_count": 2,
                "candidate_sha256": "b" * 64,
                "blocker_codes": ["research_web_search_coverage_incomplete"],
                "required_action": "modify_research_draft_then_finalize",
                "note": "Modify the rejected research draft before retrying.",
            },
            {
                "action": "repair_step",
                "step_guide": {},
            },
        )

        self.assertEqual("recheck_only", compact["decision"])
        self.assertFalse(compact["candidate_attempt_recorded"])
        self.assertEqual(
            "modify_research_draft_then_finalize",
            compact["required_action"],
        )
        guide = compact["next_action"]["step_guide"]
        self.assertTrue(guide["unchanged_candidate_recheck_required"])
        self.assertEqual(
            ["research_web_search_coverage_incomplete"],
            guide["unchanged_candidate_blockers"],
        )
        self.assertNotIn("strategy_review_recheck_required", guide)

    def test_run_root_cli_commands_are_serialized(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            run_root = Path(directory) / "runs" / "serialized"
            run_root.mkdir(parents=True)
            argv = ["next-action", "--run-root", str(run_root)]
            first_entered = threading.Event()
            release_first = threading.Event()
            order: list[str] = []

            def first() -> None:
                with _run_root_command_lock(argv):
                    order.append("first-enter")
                    first_entered.set()
                    self.assertTrue(release_first.wait(timeout=2))
                    order.append("first-exit")

            def second() -> None:
                self.assertTrue(first_entered.wait(timeout=2))
                with _run_root_command_lock(argv):
                    order.append("second-enter")

            with ThreadPoolExecutor(max_workers=2) as pool:
                first_future = pool.submit(first)
                second_future = pool.submit(second)
                self.assertTrue(first_entered.wait(timeout=2))
                time.sleep(0.1)
                self.assertNotIn("second-enter", order)
                release_first.set()
                first_future.result(timeout=2)
                second_future.result(timeout=2)

        self.assertEqual(
            ["first-enter", "first-exit", "second-enter"],
            order,
        )

    def test_change_preview_accepts_long_inline_json_without_path_lookup(
        self,
    ) -> None:
        payload = {
            "summary": "исследовательское поведение " * 30,
            "subjective_change": False,
        }

        parsed = _json_or_yaml_or_inline(
            json.dumps(payload, ensure_ascii=False),
            label="behavior_preview",
        )

        self.assertEqual(payload, parsed)

    def test_installed_change_preview_explains_project_pack_relative_target(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as directory:
            scratch = Path(directory)
            profile = scratch / "research.yaml"
            value = scratch / "new-value.json"
            behavior = scratch / "behavior.json"
            write_json(profile, {"profile_version": 1})
            write_json(value, {"evidence_rules": []})
            write_json(behavior, {"summary": "Preview"})

            exit_code, payload, stderr = self._installed_failure([
                "change-preview",
                "--profile", str(profile),
                "--target-file", "project-pack/profiles/research/default.yaml",
                "--field", "project_preferences.research_policy",
                "--new-value", str(value),
                "--behavior-preview", str(behavior),
                "--output", str(scratch / "preview.json"),
            ])

        self.assertEqual(2, exit_code)
        self.assertEqual(
            ["change_preview_target_file_must_be_project_pack_relative_profile"],
            payload["blocker_codes"],
        )
        self.assertNotIn("Traceback", stderr)

    def test_installed_cli_emits_typed_operational_error_without_traceback(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            missing = Path(directory) / "missing-contract.json"
            stdout = StringIO()
            stderr = StringIO()
            with patch.object(sys, "argv", [
                "super_uk_content_cli.py",
                "validate-normalized-intake",
                "--contract",
                str(missing),
            ]), redirect_stdout(stdout), redirect_stderr(stderr):
                with self.assertRaises(SystemExit) as raised:
                    cli_main()

        self.assertEqual(2, raised.exception.code)
        rendered = stdout.getvalue()
        payload = json.loads(rendered)
        self.assertEqual("runtime_error", payload["artifact_type"])
        self.assertEqual("blocked", payload["status"])
        self.assertEqual("validate-normalized-intake", payload["command"])
        self.assertEqual(["required_file_missing"], payload["blocker_codes"])
        self.assertEqual(
            "missing_input_or_runtime_artifact",
            payload["repair_scope"],
        )
        self.assertNotIn("Traceback", rendered)
        self.assertNotIn("Traceback", stderr.getvalue())

    def test_brief_input_help_example_and_invalid_shapes_preserve_project(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "project"
            init_project(root, name="Synthetic workshop")
            update = Path(directory) / "update.json"
            initial_manifest = (root / "project-pack/manifest.json").read_bytes()
            for payload in ([], {"business": {"conversion_actions": "Send a photo"}},
                            {"business": {"unknown_field": []}}, {"onboarding": []}):
                with self.subTest(payload=payload):
                    write_json(update, payload)
                    code, error, stderr = self._installed_failure([
                        "brief-save", "--root", str(root), "--brief", str(update),
                        "--expected-revision", "0", "--source-ref", "synthetic:turn-1"])
                    self.assertEqual(code, 2)
                    self.assertEqual(error["artifact_type"], "runtime_error")
                    self.assertNotIn("Traceback", stderr)
                    self.assertEqual(initial_manifest, (root / "project-pack/manifest.json").read_bytes())
            parser = build_parser()
            import re
            # Execute the documented example through the public CLI.
            help_output = StringIO()
            with redirect_stdout(help_output), self.assertRaises(SystemExit):
                parser.parse_args(["brief-save", "--help"])
            example = re.search(r'Minimal update example: (\{.*\})', help_output.getvalue(), re.S)
            self.assertIsNotNone(example)
            write_json(update, json.loads(example.group(1)))
            stdout = StringIO()
            with redirect_stdout(stdout):
                cli_main(["brief-save", "--root", str(root), "--brief", str(update),
                          "--expected-revision", "0", "--source-ref", "synthetic:turn-1"])
            self.assertNotEqual(initial_manifest, (root / "project-pack/manifest.json").read_bytes())

    def test_installed_cli_does_not_hide_programming_errors(self) -> None:
        for error_type in (TypeError, ValueError, RuntimeError):
            with self.subTest(error_type=error_type.__name__), patch(
                "super_uk_content.cli._run_command",
                side_effect=error_type("programming regression"),
            ):
                with self.assertRaisesRegex(
                    error_type,
                    "programming regression",
                ):
                    cli_main()

    def test_installed_cli_maps_allowlisted_runtime_state_only(self) -> None:
        stdout = StringIO()
        stderr = StringIO()
        with patch.object(sys, "argv", [
            "super_uk_content_cli.py",
            "project-status",
            "--root",
            "project-pack",
        ]), patch(
            "super_uk_content.cli._run_command",
            side_effect=ValueError(
                "Project Pack manifest mismatch: "
                "project_pack_file_inventory_mismatch,project_pack_sha256_mismatch"
            ),
        ), redirect_stdout(stdout), redirect_stderr(stderr):
            with self.assertRaises(SystemExit) as raised:
                cli_main()

        payload = json.loads(stdout.getvalue())
        self.assertEqual(2, raised.exception.code)
        self.assertEqual("runtime_error", payload["artifact_type"])
        self.assertEqual([
            "project_pack_file_inventory_mismatch",
            "project_pack_sha256_mismatch",
        ], payload["blocker_codes"])
        self.assertNotIn("Traceback", stderr.getvalue())

    def test_real_corrupt_project_status_is_managed_and_read_only(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "project"
            init_project(root, "Corrupt Project CLI")
            managed = root / "project-pack" / "profiles" / "language" / "default.yaml"
            managed.write_text(
                managed.read_text(encoding="utf-8") + "\n# external corruption\n",
                encoding="utf-8",
            )
            before = managed.read_bytes()
            exit_code, payload, stderr = self._installed_failure([
                "project-status",
                "--root", str(root),
            ])
            after = managed.read_bytes()
            request = Path(directory) / "request.json"
            write_json(request, {
                "family": "article",
                "operation": "create",
                "mode": "standard",
                "topic": "Проверка повреждённого Project Pack",
                "context_scope": "project",
            })
            plan_exit, plan_payload, plan_stderr = self._installed_failure([
                "plan",
                "--root", str(root),
                "--material-id", "corrupt-pack-article",
                "--request", str(request),
            ])
            run_created = (root / "runs" / "corrupt-pack-article").exists()

        self.assertEqual(2, exit_code)
        self.assertEqual("runtime_error", payload["artifact_type"])
        self.assertEqual("project-status", payload["command"])
        self.assertEqual(before, after)
        self.assertTrue(any(
            code.startswith("project_pack_")
            for code in payload["blocker_codes"]
        ), payload)
        self.assertNotIn("Traceback", stderr)
        self.assertEqual(2, plan_exit)
        self.assertEqual("runtime_error", plan_payload["artifact_type"])
        self.assertEqual("plan", plan_payload["command"])
        self.assertFalse(run_created)
        self.assertNotIn("Traceback", plan_stderr)

    def test_installed_onboarding_invalid_payload_is_managed_and_atomic(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "project"
            init_project(root, "Onboarding CLI")
            update = Path(directory) / "wrapped-update.json"
            write_json(update, {
                "schema_version": 1,
                "onboarding": {"status": "in_progress"},
            })
            manifest_path = root / "project-pack" / "manifest.json"
            before = read_data(manifest_path)
            exit_code, payload, stderr = self._installed_failure([
                "onboarding-checkpoint",
                "--root", str(root),
                "--update", str(update),
                "--expected-revision", "0",
                "--source-ref", "qa-invalid-wrapper",
            ])
            after = read_data(manifest_path)

        self.assertEqual(2, exit_code)
        self.assertEqual("runtime_error", payload["artifact_type"])
        self.assertEqual("onboarding-checkpoint", payload["command"])
        self.assertEqual(before, after)
        self.assertNotIn("Traceback", stderr)

    def test_installed_reflect_without_run_pack_is_managed(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "project"
            init_project(root, "Reflection CLI")
            exit_code, payload, stderr = self._installed_failure([
                "reflect",
                "--run-root", str(root),
            ])

        self.assertEqual(2, exit_code)
        self.assertEqual(["required_file_missing"], payload["blocker_codes"])
        self.assertEqual("reflect", payload["command"])
        self.assertNotIn("Traceback", stderr)

    def test_knowledge_index_and_retrieve_use_project_pack_apis(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            scratch = Path(directory)
            root = scratch / "project"
            init_project(root, "Knowledge CLI")
            source = scratch / "team-guide.txt"
            source.write_text(
                "Редакция проверяет коммерческие обещания до публикации.",
                encoding="utf-8",
            )
            sources = scratch / "sources.json"
            write_json(sources, {
                "sources": [{
                    "path": str(source),
                    "source_id": "team-guide",
                    "title": "Регламент редакции",
                    "source_scope": "team",
                    "tags": ["редакция", "проверка"],
                }]
            })
            indexed_output = scratch / "indexed.json"
            cli_main([
                "knowledge-index",
                "--root",
                str(root),
                "--sources",
                str(sources),
                "--indexed-at",
                "2026-08-26T12:00:00+00:00",
                "--output",
                str(indexed_output),
            ])
            indexed = read_data(indexed_output)
            self.assertEqual("indexed", indexed["status"])
            self.assertEqual(["team-guide"], indexed["added_source_ids"])

            request = scratch / "request.json"
            write_json(request, {
                "family": "commercial",
                "topic": "Проверка коммерческих обещаний",
                "knowledge_scopes": ["team"],
            })
            retrieval_output = scratch / "retrieval.json"
            cli_main([
                "knowledge-retrieve",
                "--root",
                str(root),
                "--request",
                str(request),
                "--max-chunks",
                "2",
                "--output",
                str(retrieval_output),
            ])
            retrieval = read_data(retrieval_output)
            self.assertEqual("knowledge_retrieval_context", retrieval["artifact_type"])
            self.assertEqual(["team"], retrieval["allowed_scopes"])
            self.assertEqual(1, retrieval["retrieved_chunk_count"])
            self.assertEqual("team-guide", retrieval["chunks"][0]["source_id"])

    def test_execution_identity_issue_persists_ledger_and_returns_token(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            run_root = Path(directory) / "material-one"
            (run_root / "inputs").mkdir(parents=True)
            write_json(run_root / "request.yaml", {"topic": "Тест"})

            receipts = []
            for role in ("producer", "checker"):
                output = Path(directory) / f"{role}.json"
                cli_main([
                    "execution-identity-issue",
                    "--run-root",
                    str(run_root),
                    "--role",
                    role,
                    "--label",
                    f"{role} agent",
                    "--output",
                    str(output),
                ])
                receipts.append(read_data(output))

            ledger = read_data(run_root / "inputs" / "execution-identities.json")
            self.assertEqual(2, len(ledger["identities"]))
            self.assertNotEqual(receipts[0]["execution_id"], receipts[1]["execution_id"])
            for receipt in receipts:
                self.assertEqual(
                    "pass",
                    attest_execution_identity(
                        ledger,
                        execution_id=receipt["execution_id"],
                        token=receipt["token"],
                        role=receipt["role"],
                    )["status"],
                )

    def test_record_step_forwards_execution_ids_and_tokens(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            scratch = Path(directory)
            checker = scratch / "checker.json"
            candidate = scratch / "candidate.md"
            write_json(checker, {"deterministic_verdict": "pass"})
            candidate.write_text("Текст", encoding="utf-8")
            with patch(
                "super_uk_content.cli.record_step_attempt",
                return_value={"status": "recorded"},
            ) as mocked, patch(
                "super_uk_content.cli.next_action",
                return_value={"action": "execute_step", "next_step": "next"},
            ), redirect_stdout(StringIO()) as stdout:
                cli_main([
                    "record-step",
                    "--run-root",
                    str(scratch / "run"),
                    "--step",
                    "research-sources",
                    "--producer-execution-id",
                    "host-producer",
                    "--producer-identity-token",
                    "producer-secret",
                    "--checker-execution-id",
                    "host-checker",
                    "--checker-identity-token",
                    "checker-secret",
                    "--candidate",
                    str(candidate),
                    "--checker",
                    str(checker),
                ])

            args, kwargs = mocked.call_args
            self.assertEqual("host-producer", args[2])
            self.assertEqual("host-checker", args[4]["checker_run_id"])
            self.assertEqual("producer-secret", kwargs["producer_identity_token"])
            self.assertEqual("checker-secret", kwargs["checker_identity_token"])
            emitted = json.loads(stdout.getvalue())
            self.assertEqual("record_step_result", emitted["artifact_type"])
            self.assertEqual("execute_step", emitted["next_action"]["action"])

    def test_content_register_and_visual_branch_cli_bind_existing_apis(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            scratch = Path(directory)
            run_root = scratch / "run"
            content = scratch / "article.md"
            content.write_text("# Материал\n\nПроверенный текст.\n", encoding="utf-8")
            content_output = scratch / "content-result.json"
            cli_main([
                "content-register",
                "--run-root",
                str(run_root),
                "--content",
                str(content),
                "--output",
                str(content_output),
            ])
            registered = read_data(content_output)
            self.assertEqual("baseline_registered", registered["status"])
            self.assertTrue(
                (run_root / registered["current_snapshot_ref"]).is_file()
            )
            with self.assertRaisesRegex(
                ValueError,
                "content_register_output_must_be_json",
            ):
                cli_main([
                    "content-register",
                    "--run-root",
                    str(run_root),
                    "--content",
                    str(content),
                    "--output",
                    str(content),
                ])
            managed_output = (
                run_root
                / "checks/content-impact/content-revision-0002/report.json"
            )
            with self.assertRaisesRegex(
                ValueError,
                "content_register_output_must_stay_outside_run_root",
            ):
                cli_main([
                    "content-register",
                    "--run-root",
                    str(run_root),
                    "--content",
                    str(content),
                    "--output",
                    str(managed_output),
                ])
            self.assertFalse(managed_output.exists())

            visual_result = {
                "status": "resolved",
                "visual_branch_state": "useful",
                "resolved_visual_formats": ["svg"],
            }
            visual_output = scratch / "visual-result.json"
            with patch(
                "super_uk_content.cli.resolve_run_visual_branch",
                return_value=visual_result,
            ) as mocked:
                cli_main([
                    "visual-branch-resolve",
                    "--run-root",
                    str(run_root),
                    "--decision",
                    "useful",
                    "--decision-reason",
                    "Схема упрощает сравнение",
                    "--visual-format",
                    "svg",
                    "--output",
                    str(visual_output),
                ])
            mocked.assert_called_once_with(
                str(run_root),
                decision="useful",
                decision_reason="Схема упрощает сравнение",
                visual_formats=["svg"],
            )
            self.assertEqual(visual_result, read_data(visual_output))


if __name__ == "__main__":
    unittest.main()

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


RUNTIME_ROOT = Path(__file__).resolve().parents[1]
PLUGIN_ROOT = Path(__file__).resolve().parents[5]
if str(RUNTIME_ROOT) not in sys.path:
    sys.path.insert(0, str(RUNTIME_ROOT))
os.environ.setdefault(
    "SUPER_UK_SYSTEM_ROOT",
    str(Path(__file__).resolve().parents[3] / "references" / "system"),
)

from super_uk_content.cli import _activate_run_marker  # noqa: E402
from super_uk_content.utils import stable_hash, write_json  # noqa: E402


def _load_guard_module():
    path = PLUGIN_ROOT / "scripts" / "seomeat_stop_guard.py"
    spec = importlib.util.spec_from_file_location("seomeat_stop_guard", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("stop guard module could not be loaded")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _load_pretool_guard_module():
    path = PLUGIN_ROOT / "scripts" / "seomeat_pretool_guard.py"
    spec = importlib.util.spec_from_file_location("seomeat_pretool_guard", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("pre-tool guard module could not be loaded")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class CodexStopGuardV1514Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.guard_module = _load_guard_module()
        cls.pretool_guard_module = _load_pretool_guard_module()

    def test_active_matching_session_blocks_false_completion(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory)
            run_root = workspace / "runs" / "material"
            run_root.mkdir(parents=True)
            (run_root / "status.yaml").write_text("status: in_progress\n")
            with patch.dict(os.environ, {"CODEX_THREAD_ID": "thread-1"}):
                _activate_run_marker(
                    workspace,
                    run_root,
                    "material",
                    {
                        "action": "execute_step",
                        "terminal": False,
                        "next_step": "build-content-blueprint",
                    },
                )

            code, message = self.guard_module.guard({
                "cwd": str(workspace),
                "session_id": "thread-1",
                "hook_event_name": "Stop",
            })

            self.assertEqual(2, code)
            self.assertIn("build-content-blueprint", message)
            self.assertIn("Do not claim that a draft is completed", message)
            self.assertIn("include the full latest text inline", message)
            self.assertIn("a file link alone is not a delivery", message)
            self.assertIn("Do not call next-action again", message)
            self.assertIn("record the attempt", message)

    def test_pretool_guard_blocks_advance_while_plan_is_running(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory).resolve()
            payload = {
                "cwd": str(workspace),
                "session_id": "thread-1",
                "hook_event_name": "PreToolUse",
                "tool_name": "Bash",
                "tool_input": {
                    "command": (
                        "python3 runtime.py advance-until-model "
                        f"--run-root {workspace}/runs/material"
                    ),
                },
            }
            with patch.object(
                self.pretool_guard_module,
                "_active_plan_process",
                return_value={"pid": 42, "command": "plan"},
            ):
                code, message = self.pretool_guard_module.guard(payload)

            self.assertEqual(2, code)
            self.assertIn("plan concurrency guard", message)
            self.assertIn("Do not invent a versioned material ID", message)

    def test_semantic_repair_allows_only_hash_bound_writer_candidate(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory).resolve()
            run_root = workspace / "runs" / "material"
            candidate = run_root / "work" / "article.md"
            writer_artifact = (
                run_root / "steps" / "write-content" / "artifacts" / "candidate-1.md"
            )
            semantic_artifact = (
                run_root
                / "steps"
                / "verify-semantic-output"
                / "artifacts"
                / "candidate-1.md"
            )
            snapshot = run_root / "artifacts" / "content-revisions" / "revision-0001.md"
            for path in (candidate, writer_artifact, semantic_artifact, snapshot):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("Точный принятый текст.", encoding="utf-8")

            preparation = {
                "schema_version": 1,
                "artifact_type": "writer_generation_preparation",
                "step_id": "write-content",
                "execution_number": 1,
                "candidate": str(candidate),
                "candidate_ref": candidate.relative_to(workspace).as_posix(),
            }
            preparation["preparation_sha256"] = stable_hash(preparation)
            write_json(
                run_root
                / "steps"
                / "write-content"
                / "working"
                / "writer-preparation-1.json",
                preparation,
            )
            revision_state = {
                "schema_version": 1,
                "artifact_type": "run_content_revision_state",
                "current_snapshot_ref": snapshot.relative_to(run_root).as_posix(),
                "document_sha256": hashlib.sha256(candidate.read_bytes()).hexdigest(),
            }
            revision_state["state_sha256"] = stable_hash(revision_state)
            write_json(
                run_root / "inputs" / "content-revision-state.json",
                revision_state,
            )
            marker = {
                "current_action": "repair_step",
                "current_step": "verify-semantic-output",
            }

            locked = self.pretool_guard_module._semantic_repair_locked_candidate(
                marker=marker,
                cwd=workspace,
                run_root=run_root,
            )

            self.assertEqual(candidate, locked)
            self.assertTrue(
                self.pretool_guard_module._semantic_repair_write_allowed(
                    [str(candidate)],
                    marker=marker,
                    cwd=workspace,
                    run_root=run_root,
                )
            )
            self.assertFalse(
                self.pretool_guard_module._semantic_repair_write_allowed(
                    [str(run_root / "work" / "other.md")],
                    marker=marker,
                    cwd=workspace,
                    run_root=run_root,
                )
            )

    def test_recursive_stop_hook_never_silently_allows_nonterminal_exit(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory)
            run_root = workspace / "runs" / "material"
            run_root.mkdir(parents=True)
            (run_root / "status.yaml").write_text("status: in_progress\n")
            with patch.dict(os.environ, {"CODEX_THREAD_ID": "thread-1"}):
                _activate_run_marker(
                    workspace,
                    run_root,
                    "material",
                    {
                        "action": "execute_step",
                        "terminal": False,
                        "next_step": "design-semantic-strategy",
                    },
                )

            payload = {
                "cwd": str(workspace),
                "session_id": "thread-1",
                "hook_event_name": "Stop",
            }
            first = self.guard_module.guard(payload)
            second = self.guard_module.guard({
                **payload,
                "stop_hook_active": True,
            })
            third = self.guard_module.guard({
                **payload,
                "stop_hook_active": True,
            })
            exhausted = self.guard_module.guard({
                **payload,
                "stop_hook_active": True,
            })

            self.assertEqual(2, first[0])
            self.assertEqual(2, second[0])
            self.assertEqual(2, third[0])
            self.assertIn("checkpoint 2", second[1])
            self.assertIn("checkpoint 3", third[1])
            self.assertEqual(2, exhausted[0])
            self.assertIn("checkpoint 4", exhausted[1])

    def test_recursive_stop_hook_blocks_again_after_run_progress(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory)
            run_root = workspace / "runs" / "material"
            run_root.mkdir(parents=True)
            (run_root / "status.yaml").write_text("status: in_progress\n")
            payload = {
                "cwd": str(workspace),
                "session_id": "thread-1",
                "hook_event_name": "Stop",
            }
            with patch.dict(os.environ, {"CODEX_THREAD_ID": "thread-1"}):
                _activate_run_marker(
                    workspace,
                    run_root,
                    "material",
                    {
                        "action": "execute_step",
                        "terminal": False,
                        "next_step": "validate-keyword-demand",
                    },
                )
                first = self.guard_module.guard(payload)
                _activate_run_marker(
                    workspace,
                    run_root,
                    "material",
                    {
                        "action": "execute_step",
                        "terminal": False,
                        "next_step": "review-semantic-fitness",
                    },
                )
                progressed = self.guard_module.guard({
                    **payload,
                    "stop_hook_active": True,
                })
                unchanged = self.guard_module.guard({
                    **payload,
                    "stop_hook_active": True,
                })

            self.assertEqual(2, first[0])
            self.assertEqual(2, progressed[0])
            self.assertIn("review-semantic-fitness", progressed[1])
            self.assertEqual(2, unchanged[0])
            self.assertIn("checkpoint 2", unchanged[1])

    def test_recursive_stop_hook_detects_new_attempt_on_same_step(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory)
            run_root = workspace / "runs" / "material"
            run_root.mkdir(parents=True)
            (run_root / "status.yaml").write_text("status: in_progress\n")
            with patch.dict(os.environ, {"CODEX_THREAD_ID": "thread-1"}):
                _activate_run_marker(
                    workspace,
                    run_root,
                    "material",
                    {
                        "action": "repair_step",
                        "terminal": False,
                        "next_step": "research-evidence",
                    },
                )
            payload = {
                "cwd": str(workspace),
                "session_id": "thread-1",
                "hook_event_name": "Stop",
            }
            first = self.guard_module.guard(payload)
            attempt = run_root / "steps" / "research-evidence" / "attempt-1.yaml"
            attempt.parent.mkdir(parents=True)
            attempt.write_text("decision: repair_required\n", encoding="utf-8")
            progressed = self.guard_module.guard({
                **payload,
                "stop_hook_active": True,
            })

            self.assertEqual(2, first[0])
            self.assertEqual(2, progressed[0])
            self.assertIn("research-evidence", progressed[1])

    def test_recursive_stop_hook_detects_owned_draft_repair(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory)
            run_root = workspace / "runs" / "material"
            draft = run_root / "work" / "semantic-architecture-draft.json"
            draft.parent.mkdir(parents=True)
            draft.write_text('{"version": 1}\n', encoding="utf-8")
            with patch.dict(os.environ, {"CODEX_THREAD_ID": "thread-1"}):
                _activate_run_marker(
                    workspace,
                    run_root,
                    "material",
                    {
                        "action": "repair_step",
                        "terminal": False,
                        "next_step": "analyze-semantic-architecture",
                    },
                )
            payload = {
                "cwd": str(workspace),
                "session_id": "thread-1",
                "hook_event_name": "Stop",
            }
            first = self.guard_module.guard(payload)
            second = self.guard_module.guard({**payload, "stop_hook_active": True})
            draft.write_text('{"version": 2, "fixed": true}\n', encoding="utf-8")
            repaired = self.guard_module.guard({
                **payload,
                "stop_hook_active": True,
            })

            self.assertEqual(2, first[0])
            self.assertIn("checkpoint 2", second[1])
            self.assertEqual(2, repaired[0])
            self.assertIn("checkpoint 1", repaired[1])

    def test_recursive_stop_never_exits_while_finalizer_is_active(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory)
            run_root = workspace / "runs" / "material"
            run_root.mkdir(parents=True)
            with patch.dict(os.environ, {"CODEX_THREAD_ID": "thread-1"}):
                _activate_run_marker(
                    workspace,
                    run_root,
                    "material",
                    {
                        "action": "execute_step",
                        "terminal": False,
                        "next_step": "analyze-semantic-architecture",
                    },
                )
            payload = {
                "cwd": str(workspace),
                "session_id": "thread-1",
                "hook_event_name": "Stop",
                "stop_hook_active": True,
            }
            active = {"pid": 42, "command": "semantic-architecture-run-finalize"}
            with patch.object(
                self.guard_module,
                "_active_serialized_runtime_process",
                return_value=active,
            ):
                results = [self.guard_module.guard(payload) for _ in range(5)]

            self.assertTrue(all(code == 2 for code, _ in results))
            self.assertIn("still active as pid 42", results[-1][1])

    def test_installed_hook_command_resolves_plugin_root_from_foreign_cwd(self) -> None:
        hooks = json.loads(
            (PLUGIN_ROOT / "hooks" / "hooks.json").read_text(encoding="utf-8")
        )
        command = hooks["hooks"]["Stop"][0]["hooks"][0]["command"]
        self.assertIn("$CLAUDE_PLUGIN_ROOT", command)

        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory)
            run_root = workspace / "runs" / "material"
            run_root.mkdir(parents=True)
            with patch.dict(os.environ, {"CODEX_THREAD_ID": "thread-1"}):
                _activate_run_marker(
                    workspace,
                    run_root,
                    "material",
                    {
                        "action": "execute_step",
                        "terminal": False,
                        "next_step": "write-content",
                    },
                )
            environment = os.environ.copy()
            environment["CLAUDE_PLUGIN_ROOT"] = str(PLUGIN_ROOT)
            result = subprocess.run(
                command,
                shell=True,
                cwd=workspace,
                env=environment,
                input=json.dumps({
                    "cwd": str(workspace),
                    "session_id": "thread-1",
                    "hook_event_name": "Stop",
                }),
                text=True,
                capture_output=True,
                check=False,
            )

            self.assertEqual(2, result.returncode)
            self.assertIn("write-content", result.stderr)

    def test_pretool_guard_blocks_early_content_but_allows_step_candidates(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory)
            run_root = workspace / "runs" / "material"
            run_root.mkdir(parents=True)
            with patch.dict(os.environ, {"CODEX_THREAD_ID": "thread-1"}):
                _activate_run_marker(
                    workspace,
                    run_root,
                    "material",
                    {
                        "action": "execute_step",
                        "terminal": False,
                        "next_step": "build-semantic-query-set",
                    },
                )

            base_payload = {
                "cwd": str(workspace),
                "session_id": "thread-1",
                "hook_event_name": "PreToolUse",
                "tool_name": "apply_patch",
            }
            blocked = self.pretool_guard_module.guard({
                **base_payload,
                "tool_input": {
                    "command": "*** Begin Patch\n*** Add File: article.md\n+# Draft\n*** End Patch",
                },
            })
            allowed = self.pretool_guard_module.guard({
                **base_payload,
                "tool_input": {
                    "command": "*** Begin Patch\n*** Add File: query-set.json\n+{}\n*** End Patch",
                },
            })
            temporary_diagnostic = self.pretool_guard_module.guard({
                **base_payload,
                "tool_name": "Bash",
                "tool_input": {
                    "command": (
                        "jq -r '.final_content' candidate.json "
                        "> /tmp/semantic-projection-content.txt"
                    ),
                },
            })

            self.assertEqual(2, blocked[0])
            self.assertIn("build-semantic-query-set", blocked[1])
            self.assertIn("article.md", blocked[1])
            self.assertEqual((0, None), allowed)
            self.assertEqual((0, None), temporary_diagnostic)

    def test_pretool_guard_allows_content_in_writer_step(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory)
            run_root = workspace / "runs" / "material"
            run_root.mkdir(parents=True)
            with patch.dict(os.environ, {"CODEX_THREAD_ID": "thread-1"}):
                _activate_run_marker(
                    workspace,
                    run_root,
                    "material",
                    {
                        "action": "execute_step",
                        "terminal": False,
                        "next_step": "write-content",
                    },
                )

            result = self.pretool_guard_module.guard({
                "cwd": str(workspace),
                "session_id": "thread-1",
                "hook_event_name": "PreToolUse",
                "tool_name": "apply_patch",
                "tool_input": {
                    "command": "*** Begin Patch\n*** Add File: article.md\n+# Draft\n*** End Patch",
                },
            })

            self.assertEqual((0, None), result)

    def test_pretool_guard_blocks_duplicate_runtime_command(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory)
            run_root = workspace / "runs" / "material"
            run_root.mkdir(parents=True)
            with patch.dict(os.environ, {"CODEX_THREAD_ID": "thread-1"}):
                _activate_run_marker(
                    workspace,
                    run_root,
                    "material",
                    {
                        "action": "execute_step",
                        "terminal": False,
                        "next_step": "edit-content",
                    },
                )

            payload = {
                "cwd": str(workspace),
                "session_id": "thread-1",
                "hook_event_name": "PreToolUse",
                "tool_name": "Bash",
                "tool_input": {
                    "command": (
                        "python3 /plugin/scripts/super_uk_content_cli.py "
                        f"next-action --run-root {run_root}"
                    ),
                },
            }
            with patch.object(
                self.pretool_guard_module,
                "_active_serialized_runtime_process",
                return_value={"pid": 123, "command": "record-step"},
            ):
                blocked = self.pretool_guard_module.guard(payload)

            self.assertEqual(2, blocked[0])
            self.assertIn("runtime concurrency guard", blocked[1])
            self.assertIn("record-step", blocked[1])
            self.assertIn("write_stdin", blocked[1])

    def test_pretool_guard_allows_runtime_command_without_active_peer(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory)
            run_root = workspace / "runs" / "material"
            run_root.mkdir(parents=True)
            with patch.dict(os.environ, {"CODEX_THREAD_ID": "thread-1"}):
                _activate_run_marker(
                    workspace,
                    run_root,
                    "material",
                    {
                        "action": "execute_step",
                        "terminal": False,
                        "next_step": "edit-content",
                    },
                )

            with patch.object(
                self.pretool_guard_module,
                "_active_serialized_runtime_process",
                return_value=None,
            ):
                allowed = self.pretool_guard_module.guard({
                    "cwd": str(workspace),
                    "session_id": "thread-1",
                    "hook_event_name": "PreToolUse",
                    "tool_name": "Bash",
                    "tool_input": {
                        "command": (
                            "python3 /plugin/scripts/super_uk_content_cli.py "
                            f"next-action --run-root {run_root}"
                        ),
                    },
                })

            self.assertEqual((0, None), allowed)

    def test_pretool_guard_blocks_installed_plugin_in_place_patch(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory)
            run_root = workspace / "runs" / "material"
            run_root.mkdir(parents=True)
            with patch.dict(os.environ, {"CODEX_THREAD_ID": "thread-1"}):
                _activate_run_marker(
                    workspace,
                    run_root,
                    "material",
                    {
                        "action": "execute_step",
                        "terminal": False,
                        "next_step": "build-semantic-query-set",
                    },
                )

            plugin_file = self.pretool_guard_module.SCRIPT_ROOT.parent / "runtime.py"
            blocked = self.pretool_guard_module.guard({
                "cwd": str(workspace),
                "session_id": "thread-1",
                "hook_event_name": "PreToolUse",
                "tool_name": "Bash",
                "tool_input": {
                    "command": f"perl -0pi -e 's/a/b/' {shlex.quote(str(plugin_file))}",
                },
            })

            self.assertEqual(2, blocked[0])
            self.assertIn("plugin immutability guard", blocked[1])
            self.assertIn("never patch", blocked[1])

    def test_pretool_guard_blocks_direct_route_card_edit(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory)
            run_root = workspace / "runs" / "material"
            run_root.mkdir(parents=True)
            with patch.dict(os.environ, {"CODEX_THREAD_ID": "thread-1"}):
                _activate_run_marker(
                    workspace,
                    run_root,
                    "material",
                    {
                        "action": "execute_step",
                        "terminal": False,
                        "next_step": "final-quality-check",
                    },
                )

            blocked = self.pretool_guard_module.guard({
                "cwd": str(workspace),
                "session_id": "thread-1",
                "hook_event_name": "PreToolUse",
                "tool_name": "Edit",
                "tool_input": {"file_path": str(run_root / "route-card.yaml")},
            })

            self.assertEqual(2, blocked[0])
            self.assertIn("runtime-control guard", blocked[1])

    def test_pretool_guard_allows_only_bound_semantic_repair_candidate(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory)
            run_root = workspace / "runs" / "material"
            candidate = workspace / "article.md"
            content = "# Draft\n\nOriginal semantic candidate.\n"
            candidate.write_text(content, encoding="utf-8")
            content_hash = hashlib.sha256(content.encode("utf-8")).hexdigest()

            writer_artifact = (
                run_root
                / "steps"
                / "write-content"
                / "artifacts"
                / "candidate-1.md"
            )
            semantic_artifact = (
                run_root
                / "steps"
                / "verify-semantic-output"
                / "artifacts"
                / "candidate-1.md"
            )
            revision_snapshot = (
                run_root
                / "artifacts"
                / "content-revisions"
                / "revision-0001.md"
            )
            for path in (writer_artifact, semantic_artifact, revision_snapshot):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content, encoding="utf-8")

            preparation = {
                "schema_version": 1,
                "artifact_type": "writer_generation_preparation",
                "step_id": "write-content",
                "execution_number": 1,
                "candidate": str(candidate),
                "candidate_ref": "article.md",
            }
            preparation["preparation_sha256"] = stable_hash(preparation)
            write_json(
                run_root
                / "steps"
                / "write-content"
                / "working"
                / "writer-preparation-1.json",
                preparation,
            )
            revision_state = {
                "schema_version": 1,
                "artifact_type": "run_content_revision_state",
                "revision": 1,
                "current_snapshot_ref": (
                    "artifacts/content-revisions/revision-0001.md"
                ),
                "document_sha256": content_hash,
                "invalidated_steps": [],
            }
            revision_state["state_sha256"] = stable_hash(revision_state)
            write_json(
                run_root / "inputs" / "content-revision-state.json",
                revision_state,
            )

            payload = {
                "cwd": str(workspace),
                "session_id": "thread-1",
                "hook_event_name": "PreToolUse",
                "tool_name": "apply_patch",
                "tool_input": {
                    "command": (
                        "*** Begin Patch\n*** Update File: article.md\n"
                        "@@\n-Original semantic candidate.\n"
                        "+Repaired semantic candidate.\n*** End Patch"
                    ),
                },
            }
            with patch.dict(os.environ, {"CODEX_THREAD_ID": "thread-1"}):
                _activate_run_marker(
                    workspace,
                    run_root,
                    "material",
                    {
                        "action": "execute_step",
                        "terminal": False,
                        "next_step": "verify-semantic-output",
                    },
                )
                initial_review = self.pretool_guard_module.guard(payload)
                _activate_run_marker(
                    workspace,
                    run_root,
                    "material",
                    {
                        "action": "repair_step",
                        "terminal": False,
                        "next_step": "verify-semantic-output",
                    },
                )

            allowed = self.pretool_guard_module.guard(payload)
            unrelated = self.pretool_guard_module.guard({
                **payload,
                "tool_input": {
                    "command": (
                        "*** Begin Patch\n*** Add File: other.md\n"
                        "+Not the locked candidate.\n*** End Patch"
                    ),
                },
            })
            semantic_artifact.write_text(
                "# Tampered runtime artifact\n",
                encoding="utf-8",
            )
            tampered_binding = self.pretool_guard_module.guard(payload)

            self.assertEqual(2, initial_review[0])
            self.assertEqual((0, None), allowed)
            self.assertEqual(2, unrelated[0])
            self.assertIn("other.md", unrelated[1])
            self.assertEqual(2, tampered_binding[0])

    def test_pretool_guard_allows_only_bound_series_repair_candidate(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory) / "workspace"
            run_root = workspace / "runs" / "series"
            candidate = (
                run_root
                / "steps"
                / "write-content"
                / "working"
                / "draft-1.md"
            )
            content = "# Portfolio\n\nOriginal series candidate.\n"
            candidate.parent.mkdir(parents=True, exist_ok=True)
            candidate.write_text(content, encoding="utf-8")
            content_hash = hashlib.sha256(content.encode("utf-8")).hexdigest()

            writer_artifact = (
                run_root
                / "steps"
                / "write-content"
                / "artifacts"
                / "candidate-1.md"
            )
            revision_snapshot = (
                run_root
                / "artifacts"
                / "content-revisions"
                / "revision-0001.md"
            )
            for path in (writer_artifact, revision_snapshot):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content, encoding="utf-8")

            preparation = {
                "schema_version": 1,
                "artifact_type": "writer_generation_preparation",
                "step_id": "write-content",
                "execution_number": 1,
                "candidate": str(candidate),
                "candidate_ref": candidate.relative_to(workspace).as_posix(),
            }
            preparation["preparation_sha256"] = stable_hash(preparation)
            write_json(
                run_root
                / "steps"
                / "write-content"
                / "working"
                / "writer-preparation-1.json",
                preparation,
            )
            revision_state = {
                "schema_version": 1,
                "artifact_type": "run_content_revision_state",
                "revision": 1,
                "current_snapshot_ref": (
                    "artifacts/content-revisions/revision-0001.md"
                ),
                "document_sha256": content_hash,
                "invalidated_steps": [],
            }
            revision_state["state_sha256"] = stable_hash(revision_state)
            write_json(
                run_root / "inputs" / "content-revision-state.json",
                revision_state,
            )
            series_report = {
                "schema_version": 1,
                "artifact_type": "series_final_portfolio_report",
                "final_portfolio_candidate_sha256": "f" * 64,
                "status": "fail",
                "blockers": ["series_member_word_count_below_minimum"],
            }
            series_report["report_sha256"] = stable_hash(series_report)
            write_json(
                run_root
                / "steps"
                / "verify-content-series"
                / "artifacts"
                / "candidate-1.json",
                series_report,
            )
            evidence_manifest = {
                "schema_version": 1,
                "artifact_type": "step_evidence_manifest",
                "step_id": "verify-content-series",
                "execution_number": 1,
                "upstream_candidate_sha256": {
                    "write-content": content_hash,
                    "edit-content": content_hash,
                    "verify-semantic-output": content_hash,
                },
                "blockers": [],
            }
            evidence_manifest["manifest_sha256"] = stable_hash(
                evidence_manifest
            )
            evidence_path = (
                run_root
                / "steps"
                / "verify-content-series"
                / "artifacts"
                / "evidence-1"
                / "evidence-manifest.json"
            )
            write_json(evidence_path, evidence_manifest)

            payload = {
                "cwd": str(workspace),
                "session_id": "thread-1",
                "hook_event_name": "PreToolUse",
                "tool_name": "apply_patch",
                "tool_input": {
                    "command": (
                        "*** Begin Patch\n*** Update File: "
                        f"{candidate.relative_to(workspace).as_posix()}\n"
                        "@@\n-Original series candidate.\n"
                        "+Repaired series candidate.\n*** End Patch"
                    ),
                },
            }
            with patch.dict(os.environ, {"CODEX_THREAD_ID": "thread-1"}):
                _activate_run_marker(
                    workspace,
                    run_root,
                    "series",
                    {
                        "action": "repair_step",
                        "terminal": False,
                        "next_step": "verify-content-series",
                    },
                )

            allowed = self.pretool_guard_module.guard(payload)
            candidate.unlink()
            recreate = self.pretool_guard_module.guard({
                **payload,
                "tool_input": {
                    "command": (
                        "*** Begin Patch\n*** Add File: "
                        f"{candidate.relative_to(workspace).as_posix()}\n"
                        "+Recreated series candidate.\n*** End Patch"
                    ),
                },
            })
            candidate.write_text(
                "# Portfolio\n\nPartially repaired candidate.\n",
                encoding="utf-8",
            )
            changed_candidate = self.pretool_guard_module.guard(payload)
            unrelated = self.pretool_guard_module.guard({
                **payload,
                "tool_input": {
                    "command": (
                        "*** Begin Patch\n*** Add File: other.md\n"
                        "+Not the locked portfolio.\n*** End Patch"
                    ),
                },
            })
            evidence_path.write_text("{}\n", encoding="utf-8")
            tampered_binding = self.pretool_guard_module.guard(payload)

            self.assertEqual((0, None), allowed)
            self.assertEqual((0, None), recreate)
            self.assertEqual((0, None), changed_candidate)
            self.assertEqual(2, unrelated[0])
            self.assertIn("other.md", unrelated[1])
            self.assertEqual(2, tampered_binding[0])

    def test_pretool_guard_captures_completed_codex_web_searches(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory) / "workspace"
            run_root = workspace / "runs" / "material"
            run_root.mkdir(parents=True)
            transcript = Path(directory) / "rollout.jsonl"
            transcript.write_text(json.dumps({
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "ordinal": 17,
                "type": "event_msg",
                "payload": {
                    "type": "item_completed",
                    "turn_id": "turn-1",
                    "item": {
                        "type": "Extension",
                        "kind": "web.search",
                        "id": "web-1",
                        "action": {
                            "type": "search",
                            "queries": [
                                "general evidence query",
                                "primary evidence query",
                            ],
                        },
                        "results": [
                            {
                                "ref_id": "turn0search0",
                                "title": "Evidence",
                                "domain": "example.com",
                                "url": "https://example.com/evidence",
                            },
                        ],
                    },
                },
            }) + "\n", encoding="utf-8")
            with patch.dict(os.environ, {"CODEX_THREAD_ID": "thread-1"}):
                _activate_run_marker(
                    workspace,
                    run_root,
                    "material",
                    {
                        "action": "execute_step",
                        "terminal": False,
                        "next_step": "research-evidence",
                    },
                )
            payload = {
                "cwd": str(workspace),
                "session_id": "thread-1",
                "transcript_path": str(transcript),
                "hook_event_name": "PreToolUse",
                "tool_name": "Bash",
                "tool_input": {
                    "command": (
                        "python3 super_uk_content_cli.py research-finalize "
                        "--run-root runs/material --draft research.json "
                        "--output runs/material/artifacts/research.json "
                        "--agent-verdict pass"
                    ),
                },
            }
            with patch.dict(os.environ, {"CODEX_SESSION_ID": "thread-1"}):
                first = self.pretool_guard_module.guard(payload)
                telemetry_path = (
                    run_root
                    / "inputs"
                    / "codex-web-search-telemetry.json"
                )
                telemetry = json.loads(telemetry_path.read_text(encoding="utf-8"))
                first_hash = telemetry["telemetry_sha256"]
                second = self.pretool_guard_module.guard(payload)
                second_telemetry = json.loads(
                    telemetry_path.read_text(encoding="utf-8")
                )

            self.assertEqual((0, None), first)
            self.assertEqual((0, None), second)
            self.assertEqual(first_hash, second_telemetry["telemetry_sha256"])
            self.assertEqual(1, telemetry["event_count"])
            self.assertEqual(2, telemetry["query_count"])
            self.assertEqual(
                "https://example.com/evidence",
                telemetry["events"][0]["results"][0]["url"],
            )

            blocked = self.pretool_guard_module.guard({
                **payload,
                "tool_name": "Write",
                "tool_input": {
                    "file_path": str(telemetry_path),
                    "content": "{}",
                },
            })
            self.assertEqual(2, blocked[0])
            self.assertIn("agent-authored write", blocked[1])

    def test_parent_cannot_write_managed_review_but_child_session_can(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory)
            run_root = workspace / "runs" / "material"
            review = (
                run_root
                / "steps"
                / "design-semantic-strategy"
                / "working"
                / "independent-review-1.json"
            )
            review.parent.mkdir(parents=True)
            state = {
                "schema_version": 1,
                "artifact_type": "strategy_review_preparation",
                "step_id": "design-semantic-strategy",
                "execution_number": 1,
                "candidate_sha256": "a" * 64,
                "review_ref": review.relative_to(run_root).as_posix(),
            }
            state["preparation_sha256"] = (
                self.pretool_guard_module._stable_hash(state)
            )
            write_json(review.with_name("review-preparation-1.json"), state)
            expected_task_name = (
                self.pretool_guard_module._managed_reviewer_task_name(
                    "semantic_strategy_review",
                    state,
                )
            )
            child_transcript = workspace / "child-rollout.jsonl"
            child_transcript.write_text(json.dumps({
                "type": "session_meta",
                "payload": {
                    "id": "fresh-child-thread",
                    "parent_thread_id": "parent-thread",
                    "thread_source": "subagent",
                    "source": {
                        "subagent": {
                            "thread_spawn": {
                                "agent_path": f"/root/{expected_task_name}",
                            },
                        },
                    },
                },
            }) + "\n", encoding="utf-8")
            unrelated_transcript = workspace / "unrelated-rollout.jsonl"
            unrelated_transcript.write_text(json.dumps({
                "type": "session_meta",
                "payload": {
                    "id": "unrelated-child-thread",
                    "parent_thread_id": "parent-thread",
                    "thread_source": "subagent",
                    "source": {
                        "subagent": {
                            "thread_spawn": {
                                "agent_path": "/root/unrelated_review_1_deadbeef00",
                            },
                        },
                    },
                },
            }) + "\n", encoding="utf-8")
            with patch.dict(os.environ, {"CODEX_THREAD_ID": "parent-thread"}):
                _activate_run_marker(
                    workspace,
                    run_root,
                    "material",
                    {
                        "action": "execute_step",
                        "terminal": False,
                        "next_step": "design-semantic-strategy",
                    },
                )

            parent_payload = {
                "cwd": str(workspace),
                "session_id": "parent-thread",
                "hook_event_name": "PreToolUse",
                "tool_name": "Bash",
                "tool_input": {
                    "command": f"jq '.active_items=[]' input.json > {review}",
                },
            }
            blocked = self.pretool_guard_module.guard(parent_payload)
            child_allowed = self.pretool_guard_module.guard({
                **parent_payload,
                "transcript_path": str(child_transcript),
            })
            unrelated_child = self.pretool_guard_module.guard({
                **parent_payload,
                "transcript_path": str(unrelated_transcript),
            })
            direct_parent_write = self.pretool_guard_module.guard({
                **parent_payload,
                "tool_name": "Write",
                "tool_input": {"file_path": str(review), "content": "{}"},
            })

            self.assertEqual(2, blocked[0])
            self.assertIn("deterministic strategy guard", blocked[1])
            self.assertEqual(2, direct_parent_write[0])
            self.assertEqual(2, child_allowed[0])
            self.assertEqual(2, unrelated_child[0])
            self.assertIn("deterministic strategy guard", unrelated_child[1])

    def test_pretool_guard_blocks_deliverables_after_terminal_blocked(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory)
            run_root = workspace / "runs" / "material"
            run_root.mkdir(parents=True)
            write_json(workspace / ".seomeat-active-run.json", {
                "schema_version": 1,
                "artifact_type": "seomeat_active_run",
                "material_id": "material",
                "run_root": "runs/material",
                "session_id": "thread-1",
                "state": "blocked",
                "current_action": "blocked",
                "current_step": "design-semantic-strategy",
                "updated_at": datetime.now(timezone.utc).isoformat(),
            })
            base = {
                "cwd": str(workspace),
                "session_id": "thread-1",
                "hook_event_name": "PreToolUse",
            }

            patched = self.pretool_guard_module.guard({
                **base,
                "tool_name": "apply_patch",
                "tool_input": {
                    "command": (
                        "*** Begin Patch\n*** Add File: article.md\n"
                        "+# False completion\n*** End Patch"
                    ),
                },
            })
            redirected = self.pretool_guard_module.guard({
                **base,
                "tool_name": "Bash",
                "tool_input": {"command": "printf draft > article.md"},
            })
            direct_write = self.pretool_guard_module.guard({
                **base,
                "tool_name": "Write",
                "tool_input": {"file_path": "article.html", "content": "draft"},
            })
            diagnostic = self.pretool_guard_module.guard({
                **base,
                "tool_name": "Write",
                "tool_input": {"file_path": "blocker.json", "content": "{}"},
            })

            for result in (patched, redirected, direct_write):
                self.assertEqual(2, result[0])
                self.assertIn("terminal guard", result[1])
                self.assertIn("do not claim completion", result[1])
            self.assertEqual((0, None), diagnostic)

    def test_pretool_guard_still_blocks_run_move_in_writer_step(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory)
            run_root = workspace / "runs" / "material"
            run_root.mkdir(parents=True)
            with patch.dict(os.environ, {"CODEX_THREAD_ID": "thread-1"}):
                _activate_run_marker(
                    workspace,
                    run_root,
                    "material",
                    {
                        "action": "execute_step",
                        "terminal": False,
                        "next_step": "write-content",
                    },
                )

            result = self.pretool_guard_module.guard({
                "cwd": str(workspace),
                "session_id": "thread-1",
                "hook_event_name": "PreToolUse",
                "tool_name": "Bash",
                "tool_input": {"command": "mv runs /tmp/material-run"},
            })

            self.assertEqual(2, result[0])
            self.assertIn("protected path: runs", result[1])

    def test_pretool_guard_blocks_active_run_move_and_delete(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory)
            run_root = workspace / "runs" / "material"
            run_root.mkdir(parents=True)
            with patch.dict(os.environ, {"CODEX_THREAD_ID": "thread-1"}):
                _activate_run_marker(
                    workspace,
                    run_root,
                    "material",
                    {
                        "action": "execute_step",
                        "terminal": False,
                        "next_step": "research-semantic-competitors",
                    },
                )

            base_payload = {
                "cwd": str(workspace),
                "session_id": "thread-1",
                "hook_event_name": "PreToolUse",
                "tool_name": "shell",
            }
            moved_parent = self.pretool_guard_module.guard({
                **base_payload,
                "tool_input": {
                    "command": "mv runs /tmp/material-run",
                },
            })
            deleted_child = self.pretool_guard_module.guard({
                **base_payload,
                "tool_input": {
                    "command": "rm -rf runs/material/steps",
                },
            })
            unrelated = self.pretool_guard_module.guard({
                **base_payload,
                "tool_input": {
                    "command": "mv notes.json /tmp/notes.json",
                },
            })
            variable_path = self.pretool_guard_module.guard({
                **base_payload,
                "tool_input": {
                    "command": "mv $PWD/runs /tmp/material-run",
                },
            })
            unrelated_pwd_path = self.pretool_guard_module.guard({
                **base_payload,
                "tool_input": {
                    "command": "mv $PWD/notes.json /tmp/notes.json",
                },
            })
            unresolved_variable = self.pretool_guard_module.guard({
                **base_payload,
                "tool_input": {
                    "command": "rm -rf $UNKNOWN_MUTATION_TARGET",
                },
            })

            self.assertEqual(2, moved_parent[0])
            self.assertIn("protected path: runs", moved_parent[1])
            self.assertEqual(2, deleted_child[0])
            self.assertIn("runs/material/steps", deleted_child[1])
            self.assertEqual((0, None), unrelated)
            self.assertEqual(2, variable_path[0])
            self.assertIn("$PWD/runs", variable_path[1])
            self.assertEqual((0, None), unrelated_pwd_path)
            self.assertEqual(2, unresolved_variable[0])
            self.assertIn("$UNKNOWN_MUTATION_TARGET", unresolved_variable[1])

    def test_hooks_register_pretool_scope_guard(self) -> None:
        hooks = json.loads(
            (PLUGIN_ROOT / "hooks" / "hooks.json").read_text(encoding="utf-8")
        )
        group = hooks["hooks"]["PreToolUse"][0]
        self.assertEqual("Edit|Write|Bash|apply_patch", group["matcher"])
        self.assertIn("apply_patch", group["matcher"].split("|"))
        self.assertIn("seomeat_pretool_guard.py", group["hooks"][0]["command"])

    def test_plugin_root_cli_entry_point_works_from_foreign_cwd(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            result = subprocess.run(
                [
                    sys.executable,
                    str(PLUGIN_ROOT / "scripts" / "super_uk_content_cli.py"),
                    "--help",
                ],
                cwd=directory,
                text=True,
                capture_output=True,
                check=False,
            )

        self.assertEqual(0, result.returncode)
        self.assertIn("super-uk-content", result.stdout)

    def test_other_session_and_terminal_states_are_not_blocked(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory)
            run_root = workspace / "runs" / "material"
            report = run_root / "reports" / "material-report.md"
            report.parent.mkdir(parents=True)
            report.write_text("# Passed\n", encoding="utf-8")
            marker_path = workspace / ".seomeat-active-run.json"
            marker = {
                "schema_version": 1,
                "artifact_type": "seomeat_active_run",
                "material_id": "material",
                "run_root": "runs/material",
                "session_id": "thread-1",
                "state": "active",
                "current_action": "execute_step",
                "current_step": "write-content",
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }
            write_json(marker_path, marker)
            other = self.guard_module.guard({
                "cwd": str(workspace),
                "session_id": "thread-2",
            })
            self.assertEqual((0, None), other)

            marker["state"] = "complete"
            write_json(marker_path, marker)
            missing_handoff = self.guard_module.guard({
                "cwd": str(workspace),
                "session_id": "thread-1",
            })
            self.assertEqual(2, missing_handoff[0])
            self.assertIn("text-handoff", missing_handoff[1])

            candidate = run_root / "artifacts" / "accepted-content.md"
            candidate.parent.mkdir(parents=True)
            candidate.write_text("# Passed\n\nFull text.\n", encoding="utf-8")
            receipt = {
                "schema_version": 1,
                "artifact_type": "text_handoff_receipt",
                "run_id": "material",
                "run_status": "passed",
                "text_status": "accepted_final",
                "candidate_ref": candidate.relative_to(run_root).as_posix(),
                "candidate_sha256": hashlib.sha256(candidate.read_bytes()).hexdigest(),
                "candidate_bytes": candidate.stat().st_size,
                "material_report_sha256": hashlib.sha256(report.read_bytes()).hexdigest(),
                "delivery_contract": "full_text_loaded_into_host_context_for_inline_response",
                "loaded_at": datetime.now(timezone.utc).isoformat(),
            }
            receipt["receipt_sha256"] = stable_hash(receipt)
            write_json(run_root / "reports" / "text-handoff-receipt.json", receipt)
            complete = self.guard_module.guard({
                "cwd": str(workspace),
                "session_id": "thread-1",
            })
            self.assertEqual((0, None), complete)

            marker["state"] = "blocked"
            write_json(marker_path, marker)
            blocked = self.guard_module.guard({
                "cwd": str(workspace),
                "session_id": "thread-1",
            })
            self.assertEqual((0, None), blocked)


if __name__ == "__main__":
    unittest.main()

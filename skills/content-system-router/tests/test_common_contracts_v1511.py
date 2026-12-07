from __future__ import annotations

import json
import re
import sys
import unittest
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parents[1]
SKILLS_ROOT = SKILL_ROOT.parent
SYSTEM_ROOT = SKILL_ROOT / "references" / "system"
sys.path.insert(0, str(SKILL_ROOT / "scripts" / "runtime" / "vendor"))

import yaml  # noqa: E402


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


class CommonContractsV1511Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        registry = yaml.safe_load(
            _read(SYSTEM_ROOT / "registry" / "skill-contracts.yaml")
        )
        cls.contracts = {row["id"]: row for row in registry["skills"]}
        cls.routes = yaml.safe_load(_read(SYSTEM_ROOT / "registry" / "routes.yaml"))

    def test_redundancy_has_exactly_blueprint_and_final_phases(self) -> None:
        schema = json.loads(
            _read(SYSTEM_ROOT / "schemas" / "semantic-redundancy-report.schema.json")
        )
        self.assertEqual(["blueprint", "final"], schema["properties"]["phase"]["enum"])

        skill = _read(SKILLS_ROOT / "content-semantic-redundancy-review" / "SKILL.md")
        command_phases = re.findall(
            r"semantic-redundancy-prepare\s+\\\s*\n\s*--phase\s+([a-z_-]+)",
            skill,
        )
        self.assertEqual(["blueprint", "final"], command_phases)
        self.assertNotRegex(skill, r"--phase\s+(?:draft|pre[-_]?edit|edited)\b")

        policy = self.routes["semantic_redundancy_policy"]
        self.assertEqual(2, policy["exact_gate_count"])
        self.assertEqual(
            ["blueprint", "final_after_editorial_semantic_pass"], policy["gates"]
        )
        self.assertEqual(
            {
                "blueprint": "build-content-blueprint",
                "final_after_editorial_semantic_pass": "final-quality-check",
            },
            policy["gate_steps"],
        )

    def test_semantic_completion_does_not_own_final_redundancy(self) -> None:
        semantic = self.contracts["verify-semantic-output"]
        final = self.contracts["final-quality-check"]

        self.assertNotIn("final_semantic_redundancy_report", semantic["outputs"])
        self.assertIsNot(True, semantic["verifier"].get("dedicated_subagent"))
        self.assertNotIn("reviewer_skill", semantic["verifier"])
        self.assertIn("final_semantic_redundancy_report", final["outputs"])
        self.assertNotIn("final_semantic_redundancy_report", final["inputs"])
        self.assertIs(True, final["verifier"]["dedicated_subagent"])
        self.assertEqual(
            "content-semantic-redundancy-review", final["verifier"]["reviewer_skill"]
        )
        self.assertIn(
            "final_repetition_report_and_full_material_acceptance_produced_by_one_checker_execution",
            final["acceptance"],
        )

        compact = self.routes["compact_route_policy"]
        self.assertEqual(
            ["build-content-blueprint", "final-quality-check"],
            compact["repetition_gates"],
        )

        semantic_skill = _read(SKILLS_ROOT / "content-semantic-analysis" / "SKILL.md")
        semantic_instruction = _read(
            SYSTEM_ROOT / "skills" / "content-semantic-analysis" / "instructions.md"
        )
        writer_skill = _read(SKILLS_ROOT / "content-writing" / "SKILL.md")
        writer_instruction = _read(
            SYSTEM_ROOT / "skills" / "content-writing" / "instructions.md"
        )
        for text in (semantic_skill, semantic_instruction):
            self.assertNotIn("Run the only\n   text-level repetition gate", text)
            self.assertRegex(text, r"(?:does|must) not run\s+or own the text-level")
        for text in (writer_skill, writer_instruction):
            self.assertIn("writer must not run or own", text.lower())
            self.assertIn("same checker response", text)

        adapter_paths = (
            SYSTEM_ROOT / "adapters" / "chatgpt-work" / "PROJECT_INSTRUCTIONS.md",
            SYSTEM_ROOT / "adapters" / "claude-cowork" / "PROJECT_INSTRUCTIONS.md",
            SYSTEM_ROOT / "adapters" / "generic-agent" / "AGENT.md",
            SYSTEM_ROOT / "adapters" / "claude-code" / "CLAUDE.fragment.md",
        )
        adapters = "\n".join(_read(path) for path in adapter_paths)
        self.assertNotIn("final checker cannot self-award", adapters)
        self.assertNotIn("another dedicated task context", adapters)
        self.assertRegex(adapters, r"(?:same|one) response")

    def test_group_targets_stop_semantic_repair_loop(self) -> None:
        semantic = self.contracts["verify-semantic-output"]
        optimizer = self.contracts["optimize-semantic-coverage"]
        self.assertIn(
            "group_targets_pass_stops_optimization_without_forcing_every_medium_unscored_or_low_item",
            semantic["acceptance"],
        )
        self.assertIn(
            "stop_adding_after_group_and_main_targets_pass", optimizer["acceptance"]
        )
        policy = _read(SYSTEM_ROOT / "references" / "semantic-optimization.md")
        self.assertIn("Do not keep iterating to turn every reported row green", policy)
        self.assertIn("cannot keep the writer in a repair loop", policy)

    def test_series_reuses_structure_and_varies_meaning(self) -> None:
        series = self.routes["series_redundancy_policy"]
        self.assertIs(True, series["same_block_types_order_and_levels_required"])
        self.assertIs(True, series["shared_block_sameness_is_not_duplication"])
        self.assertIs(True, series["final_report_and_full_series_acceptance_same_execution"])
        self.assertEqual(
            "verify_and_bind_portfolio_checker_result_no_new_subagent",
            series["final_quality_behavior"],
        )
        self.assertEqual(
            ["text_meaning", "heading_wording", "query_cluster", "reader_job", "angle"],
            series["differentiation_dimensions"],
        )
        contract = self.contracts["plan-content-series"]
        self.assertIn(
            "no_item_specific_block_set_for_formal_uniqueness", contract["acceptance"]
        )
        guide = _read(SYSTEM_ROOT / "references" / "series-pack.md")
        self.assertIn("Совпадение каркаса не считается межстраничным дублем", guide)
        final = self.contracts["final-quality-check"]
        self.assertIn(
            "series_final_quality_reuses_portfolio_checker_result_without_new_content_review",
            final["acceptance"],
        )
        series_skill = _read(SKILLS_ROOT / "content-series-batch" / "SKILL.md")
        self.assertIn("query cluster", series_skill)
        self.assertIn("without launching another independent", series_skill)
        for command in (
            "series-review-prepare",
            "series-review-submit",
            "series-finalize",
            "series-final-quality-finalize",
        ):
            self.assertIn(command, series_skill)
        self.assertIn("Generic `final-review-prepare` is forbidden", series_skill)
        commands = _read(SYSTEM_ROOT / "references" / "commands.md")
        for command in (
            "series-review-prepare",
            "series-review-submit",
            "series-finalize",
            "series-final-quality-finalize",
        ):
            self.assertIn(f"`{command}`", commands)
        qc_instruction = _read(
            SYSTEM_ROOT / "skills" / "content-quality-control" / "instructions.md"
        )
        self.assertIn("verify and bind the existing one-portfolio-checker", qc_instruction)
        self.assertIn("never launch another content checker", qc_instruction)
        agents = _read(SYSTEM_ROOT / "AGENTS.md")
        self.assertIn("One final portfolio checker", agents)
        self.assertIn("never launches another content checker", agents)
        for path in (
            SYSTEM_ROOT / "adapters" / "chatgpt-work" / "PROJECT_INSTRUCTIONS.md",
            SYSTEM_ROOT / "adapters" / "claude-cowork" / "PROJECT_INSTRUCTIONS.md",
            SYSTEM_ROOT / "adapters" / "generic-agent" / "AGENT.md",
            SYSTEM_ROOT / "adapters" / "claude-code" / "CLAUDE.fragment.md",
        ):
            adapter = _read(path)
            self.assertIn("one final portfolio checker", adapter.lower())

    def test_gaps_and_timing_are_scoped_and_evidence_based(self) -> None:
        texts = "\n".join(
            _read(path)
            for path in (
                SKILL_ROOT / "SKILL.md",
                SYSTEM_ROOT / "references" / "quality-loop.md",
                SYSTEM_ROOT / "skills" / "content-quality-control" / "instructions.md",
                SYSTEM_ROOT
                / "skills"
                / "content-reporting-learning"
                / "instructions.md",
                SYSTEM_ROOT / "adapters" / "codex" / "AGENTS.fragment.md",
            )
        )
        for field in ("blocking_now", "blocked_steps", "can_continue_steps"):
            self.assertIn(field, texts)
        self.assertIn("runtime timestamps", texts)
        self.assertRegex(texts, r"(?:Never invent an ETA|не обещает ETA)")

        report = self.contracts["build-material-report"]
        self.assertIn(
            "attempts_and_elapsed_time_derived_only_from_runtime_timestamps",
            report["acceptance"],
        )
        self.assertIn(
            "run_not_globally_blocked_while_independent_ready_step_can_continue",
            report["acceptance"],
        )
        for path in (
            SKILLS_ROOT / "content-quality-control" / "SKILL.md",
            SKILLS_ROOT / "content-reporting-learning" / "SKILL.md",
        ):
            text = _read(path)
            for field in ("blocking_now", "blocked_steps", "can_continue_steps"):
                self.assertIn(field, text)
            self.assertIn("runtime", text)
            self.assertIn("ETA", text)

    def test_review_threshold_remains_strict_and_not_a_target(self) -> None:
        policy = self.routes["semantic_fitness_policy"]
        self.assertEqual(3, policy["policy_version"])
        self.assertEqual(0.3, policy["review_trigger"]["threshold"])
        self.assertEqual(
            "strictly_greater_than", policy["review_trigger"]["comparison"]
        )
        self.assertIs(True, policy["item_verdicts_frozen_before_review_gate_calculation"])
        self.assertIs(True, policy["review_threshold_is_not_a_selection_target"])
        self.assertIs(
            True, policy["verdict_adjustment_to_avoid_independent_review_forbidden"]
        )
        contract = self.contracts["review-semantic-fitness"]
        for invariant in (
            "item_verdicts_frozen_before_review_gate_calculation",
            "review_threshold_is_not_a_selection_target",
            "verdict_adjustment_to_avoid_independent_review_forbidden",
        ):
            self.assertIn(invariant, contract["acceptance"])
        for path in (
            SKILL_ROOT / "SKILL.md",
            SKILLS_ROOT / "content-semantic-analysis" / "SKILL.md",
            SYSTEM_ROOT / "skills" / "content-system-router" / "instructions.md",
            SYSTEM_ROOT / "skills" / "content-semantic-analysis" / "instructions.md",
        ):
            text = _read(path)
            self.assertRegex(text, r"(?:not|never) a selection target")
            self.assertRegex(text, r"avoid (?:independent )?review is forbidden")

    def test_testing_workflow_is_version_neutral_and_dual_platform(self) -> None:
        workflow = _read(SYSTEM_ROOT / "TESTING_WORKFLOW.md")
        self.assertNotIn("test/1.1", workflow)
        self.assertNotIn("1.1.0.devN", workflow)
        self.assertIn("Codex", workflow)
        self.assertIn("Claude Code", workflow)
        self.assertIn("generated output", workflow)

    def test_codex_runtime_commands_preserve_long_shell_sessions(self) -> None:
        texts = (
            _read(SKILL_ROOT / "SKILL.md"),
            _read(
                SYSTEM_ROOT
                / "skills"
                / "content-system-router"
                / "instructions.md"
            ),
        )
        for text in texts:
            with self.subTest(text=text[:40]):
                self.assertIn("`yield_time_ms: 30000`", text)
                self.assertIn("`session_id`", text)
                self.assertIn("`write_stdin`", text)
                lowered = text.lower()
                self.assertRegex(lowered, r"empty\s+first yield")
                self.assertRegex(
                    text,
                    r"Never (?:launch|start) a duplicate",
                )


if __name__ == "__main__":
    unittest.main()

from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import tempfile
import unittest


TEST_ROOT = Path(__file__).resolve().parent
RUNTIME_ROOT = TEST_ROOT.parent
SKILL_ROOT = Path(__file__).resolve().parents[3]
if str(RUNTIME_ROOT) not in sys.path:
    sys.path.insert(0, str(RUNTIME_ROOT))
os.environ.setdefault(
    "SUPER_UK_SYSTEM_ROOT",
    str(SKILL_ROOT / "references" / "system"),
)

from super_uk_content.ratings import calculate_rating  # noqa: E402
from super_uk_content.routing import build_route_plan  # noqa: E402
from super_uk_content.run_pack import (  # noqa: E402
    _rating_objective_runtime_attestation,
    _requested_rating_candidate_count,
)
from super_uk_content.html_delivery import build_html_delivery  # noqa: E402
from super_uk_content.run_evidence import (  # noqa: E402
    _snapshot_html_delivery,
    _snapshot_visual_acceptance,
    _validate_persisted_html_delivery,
    _validate_persisted_visual_acceptance,
    accepted_semantic_completion_projection,
    run_pack_finalize_receipt,
)
from super_uk_content.report_contract import material_report_projection  # noqa: E402
from super_uk_content.utils import (  # noqa: E402
    sha256_bytes,
    sha256_file,
    stable_hash,
    write_json,
    write_yaml,
)
from super_uk_content.visuals import validate_visual_manifest  # noqa: E402


def _standalone_resolution() -> dict:
    value = {
        "schema_version": 1,
        "artifact_type": "context_resolution",
        "requested_scope": "standalone",
        "resolved_scope": "standalone",
        "route_status": "ready",
        "minimal_context_gaps": [],
        "context_gap_scope": {
            "blocking_now": [],
            "blocked_steps": [],
            "can_continue_steps": [],
        },
        "blockers": [],
    }
    value["resolution_sha256"] = stable_hash(value)
    return value


def _rating_input() -> dict:
    return {
        "schema_version": 2,
        "artifact_type": "rating_input",
        "methodology_id": "method-v1",
        "methodology": {
            "universe_definition": "All candidates meeting the published scope.",
            "eligibility_rule": "Include every candidate with both required records.",
            "universe_frozen_at": "before_scoring",
            "frozen_before_scoring": True,
            "criteria_selection_rationale": "Two independent decision dimensions.",
            "tie_epsilon_points": 0.01,
            "sensitivity_weight_delta_fraction": 0.1,
        },
        "candidates": [
            {"id": "a", "name": "A", "eligible": True},
            {"id": "b", "name": "B", "eligible": True},
        ],
        "criteria": [
            {
                "id": "quality",
                "name": "Quality",
                "definition": "Verified quality on the common scale.",
                "weight": 0.5,
                "min": 0,
                "max": 10,
                "direction": "higher_better",
                "applies_to": "all",
                "rubric": [
                    {"value": 0, "description": "No verified quality."},
                    {"value": 10, "description": "Fully verified quality."},
                ],
            },
            {
                "id": "coverage",
                "name": "Coverage",
                "definition": "Verified coverage on the common scale.",
                "weight": 0.5,
                "min": 0,
                "max": 10,
                "direction": "higher_better",
                "applies_to": "all",
                "rubric": [
                    {"value": 0, "description": "No verified coverage."},
                    {"value": 10, "description": "Fully verified coverage."},
                ],
            },
        ],
        "evidence": [
            {"id": "a-q", "claim": "A quality evidence", "source_ref": "source-a"},
            {"id": "a-c", "claim": "A coverage evidence", "source_ref": "source-a"},
            {"id": "b-q", "claim": "B quality evidence", "source_ref": "source-b"},
            {"id": "b-c", "claim": "B coverage evidence", "source_ref": "source-b"},
        ],
        "scores": [
            {
                "candidate_id": "a",
                "criterion_id": "quality",
                "value": 9,
                "source_ids": ["a-q"],
                "rationale": "The cited record meets the nine-point anchor.",
            },
            {
                "candidate_id": "a",
                "criterion_id": "coverage",
                "value": 8,
                "source_ids": ["a-c"],
                "rationale": "The cited record supports broad coverage.",
            },
            {
                "candidate_id": "b",
                "criterion_id": "quality",
                "value": 4,
                "source_ids": ["b-q"],
                "rationale": "The cited record supports a four-point score.",
            },
            {
                "candidate_id": "b",
                "criterion_id": "coverage",
                "value": 5,
                "source_ids": ["b-c"],
                "rationale": "The cited record supports half coverage.",
            },
        ],
    }


def _rating_input_for_count(count: int) -> dict:
    payload = _rating_input()
    candidate_ids = [f"candidate-{index}" for index in range(1, count + 1)]
    payload["candidates"] = [
        {"id": candidate_id, "name": candidate_id.title(), "eligible": True}
        for candidate_id in candidate_ids
    ]
    payload["evidence"] = [
        {
            "id": f"{candidate_id}-{criterion_id}",
            "claim": f"Verified {criterion_id} evidence for {candidate_id}",
            "source_ref": f"source-{candidate_id}-{criterion_id}",
        }
        for candidate_id in candidate_ids
        for criterion_id in ("quality", "coverage")
    ]
    payload["scores"] = [
        {
            "candidate_id": candidate_id,
            "criterion_id": criterion_id,
            "value": max(1, 10 - index),
            "source_ids": [f"{candidate_id}-{criterion_id}"],
            "rationale": "The cited record supports the anchored score.",
        }
        for index, candidate_id in enumerate(candidate_ids)
        for criterion_id in ("quality", "coverage")
    ]
    return payload


class RouteOverlayAndSourceIsolationTests(unittest.TestCase):
    def test_natural_page_function_aliases_are_canonicalized(self) -> None:
        for alias in ("editorial_note", "informational", "guide", "blog_post"):
            with self.subTest(alias=alias):
                plan = build_route_plan(
                    {
                        "family": "article",
                        "operation": "create",
                        "topic": "Short editorial note",
                        "context_scope": "standalone",
                        "page_function": alias,
                    },
                    context_resolution=_standalone_resolution(),
                )
                self.assertEqual("informational_article", plan["page_function"])

    def test_descriptive_short_shape_selects_compact_route(self) -> None:
        for shape in (
            "short practical editorial note, 350-500 words",
            "короткая практическая заметка, 350-500 слов",
        ):
            with self.subTest(shape=shape):
                plan = build_route_plan(
                    {
                        "family": "article",
                        "operation": "create",
                        "mode": "standard",
                        "topic": "AI referrals",
                        "context_scope": "standalone",
                        "content_shape": shape,
                    },
                    context_resolution=_standalone_resolution(),
                )
                self.assertEqual("compact", plan["route_profile"])
                self.assertTrue(
                    plan["compact_route_has_exactly_two_repetition_gates"]
                )

    def test_series_id_is_deterministically_derived_when_omitted(self) -> None:
        request = {
            "family": "commercial",
            "operation": "series",
            "topic": "General service pages",
            "context_scope": "standalone",
            "source_tz": ["brief/general-report.xlsx"],
        }
        first = build_route_plan(request, context_resolution=_standalone_resolution())
        second = build_route_plan(request, context_resolution=_standalone_resolution())
        self.assertRegex(first["series_id"], r"^series-[a-f0-9]{16}$")
        self.assertEqual(first["series_id"], second["series_id"])
        self.assertEqual("deterministic_from_request", first["series_id_origin"])
        self.assertEqual(
            first["series_id"], first["series_redundancy"]["series_id"]
        )

        explicit = build_route_plan(
            {**request, "series_id": "service-pages"},
            context_resolution=_standalone_resolution(),
        )
        self.assertEqual("service-pages", explicit["series_id"])
        self.assertEqual("explicit_series_id", explicit["series_id_origin"])

    def test_rating_commercial_html_keeps_all_three_independent_gates(self) -> None:
        plan = build_route_plan(
            {
                "family": "rating",
                "operation": "create",
                "topic": "General comparison",
                "context_scope": "standalone",
                "page_function": "commercial_landing",
                "delivery_shape": "html",
                "source_files": ["explicit-source.txt"],
            },
            context_resolution=_standalone_resolution(),
        )
        statuses = {row["id"]: row["status"] for row in plan["steps"]}
        self.assertEqual("pending", statuses["calculate-and-verify-rating"])
        self.assertEqual("pending", statuses["verify-commercial-page"])
        self.assertEqual("pending", statuses["render-delivery-html"])
        self.assertEqual("commercial_landing", plan["page_function"])
        self.assertEqual("html", plan["delivery_shape"])
        self.assertTrue(plan["output_axes_are_orthogonal_to_family"])
        ordered = [row["id"] for row in plan["steps"]]
        self.assertLess(
            ordered.index("verify-content-visuals"),
            ordered.index("render-delivery-html"),
        )
        self.assertLess(
            ordered.index("render-delivery-html"),
            ordered.index("final-quality-check"),
        )

        policy = plan["standalone_source_access_policy"]
        self.assertEqual("deny_unlisted_workspace_reads", policy["enforcement"])
        self.assertEqual(
            [{
                "field": "source_files",
                "source_ref": "explicit-source.txt",
                "origin": "current_request_or_explicit_host_designation",
            }],
            policy["allowed_request_refs"],
        )
        self.assertFalse(policy["unlisted_prior_run_reads_allowed"])
        state = plan["execution_state_machine"]
        self.assertEqual("context_resolved_ready", state["current_state"])
        self.assertEqual("diagnostic_only", state["ad_hoc_report_acceptance_scope"])


class RatingMethodologyTests(unittest.TestCase):
    def test_requested_candidate_count_is_recovered_from_user_language(self) -> None:
        natural = _requested_rating_candidate_count({
            "family": "rating",
            "topic": "Инструменты для GEO",
            "constraints": [
                "Шесть реально доступных GEO-инструментов для российского рынка",
                "Объем текста: 2500 слов",
            ],
        })
        self.assertEqual(6, natural["count"])
        self.assertEqual(
            "number_word_before_candidate_noun",
            natural["extraction"],
        )

        top = _requested_rating_candidate_count({
            "family": "rating",
            "topic": "Top 10 AI visibility platforms",
        })
        self.assertEqual(10, top["count"])
        self.assertEqual("top_number", top["extraction"])

        structured = _requested_rating_candidate_count({
            "family": "rating",
            "rating_candidate_count": 8,
            "topic": "Топ-10 сервисов",
        })
        self.assertEqual(8, structured["count"])
        self.assertEqual("structured_field", structured["extraction"])

        self.assertIsNone(_requested_rating_candidate_count({
            "family": "rating",
            "constraints": ["Объем текста: 2500 слов"],
        }))

    def test_rating_objective_attestation_enforces_requested_universe(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write_yaml(root / "request.yaml", {
                "family": "rating",
                "operation": "create",
                "topic": "Рейтинг GEO-инструментов",
                "constraints": [
                    "Шесть реально доступных инструментов для российского рынка"
                ],
            })
            candidate = root / "rating-calculation.json"

            write_json(candidate, calculate_rating(_rating_input_for_count(3)))
            failed = _rating_objective_runtime_attestation(root, candidate)
            self.assertEqual("fail", failed["status"])
            self.assertEqual(6, failed["requested_candidate_count"])
            self.assertEqual(3, failed["actual_candidate_universe_count"])
            self.assertIn(
                "requested_rating_candidate_count_mismatch:expected=6:actual=3",
                failed["blockers"],
            )

            write_json(candidate, calculate_rating(_rating_input_for_count(6)))
            passed = _rating_objective_runtime_attestation(root, candidate)
            self.assertEqual("pass", passed["status"], passed["blockers"])
            self.assertEqual([], passed["blockers"])
            self.assertEqual(6, passed["ranking_count"])

    def test_rating_recalculates_frozen_methodology_and_sensitivity(self) -> None:
        report = calculate_rating(_rating_input())
        self.assertEqual("pass", report["status"])
        self.assertEqual("diagnostic_only", report["acceptance_scope"])
        self.assertEqual("a", report["ranking"][0]["candidate_id"])
        self.assertEqual(4, report["sensitivity_check"]["scenario_count"])
        self.assertTrue(report["sensitivity_check"]["winner_stable"])
        self.assertFalse(report["sensitivity_check"]["disclosure_required"])
        self.assertEqual([], report["warnings"])
        self.assertFalse(report["tie_check"]["tie_detected"])
        self.assertTrue(report["independent_methodology_review_required"])

    def test_tie_group_uses_group_anchor_instead_of_adjacent_chain(self) -> None:
        payload = _rating_input()
        payload["methodology"]["tie_epsilon_points"] = 0.6
        payload["candidates"] = [
            {"id": "a", "name": "A", "eligible": True},
            {"id": "b", "name": "B", "eligible": True},
            {"id": "c", "name": "C", "eligible": True},
        ]
        payload["criteria"] = [{
            "id": "quality",
            "name": "Quality",
            "definition": "Verified quality on the common scale.",
            "weight": 1.0,
            "min": 0,
            "max": 100,
            "direction": "higher_better",
            "applies_to": "all",
            "rubric": [
                {"value": 0, "description": "No verified quality."},
                {"value": 100, "description": "Fully verified quality."},
            ],
        }]
        payload["evidence"] = [
            {"id": "a-q", "claim": "A evidence", "source_ref": "source-a"},
            {"id": "b-q", "claim": "B evidence", "source_ref": "source-b"},
            {"id": "c-q", "claim": "C evidence", "source_ref": "source-c"},
        ]
        payload["scores"] = [
            {
                "candidate_id": candidate_id,
                "criterion_id": "quality",
                "value": score,
                "source_ids": [f"{candidate_id}-q"],
                "rationale": "The cited record supports this anchored score.",
            }
            for candidate_id, score in (
                ("a", 100),
                ("b", 99.5),
                ("c", 99.0),
            )
        ]
        report = calculate_rating(payload)
        self.assertEqual("pass", report["status"], report["blockers"])
        self.assertEqual([100.0, 99.5, 99.0], [
            row["score"] for row in report["ranking"]
        ])
        self.assertEqual([1, 1, 3], [
            row["rank"] for row in report["ranking"]
        ])
        self.assertEqual(["a", "b"], report["tie_check"]["top_candidate_ids"])

    def test_sensitivity_instability_is_disclosed_without_failing(self) -> None:
        payload = _rating_input()
        values = {
            ("a", "quality"): 10,
            ("a", "coverage"): 0,
            ("b", "quality"): 0,
            ("b", "coverage"): 9.9,
        }
        for row in payload["scores"]:
            row["value"] = values[(row["candidate_id"], row["criterion_id"])]
        report = calculate_rating(payload)
        warning = "rating_winner_unstable_under_weight_sensitivity"
        self.assertEqual("pass", report["status"], report["blockers"])
        self.assertEqual([], report["blockers"])
        self.assertIn(warning, report["warnings"])
        self.assertFalse(report["sensitivity_check"]["winner_stable"])
        self.assertTrue(report["sensitivity_check"]["disclosure_required"])
        self.assertIn(warning, report["sensitivity_check"]["disclosures"])

    def test_incomplete_methodology_remains_blocking(self) -> None:
        payload = _rating_input()
        payload["methodology"]["criteria_selection_rationale"] = ""
        report = calculate_rating(payload)
        self.assertEqual("fail", report["status"])
        self.assertIn(
            "methodology_criteria_selection_rationale_missing",
            report["blockers"],
        )

    def test_unknown_criterion_direction_fails_without_scoring_it(self) -> None:
        payload = _rating_input()
        payload["criteria"][0]["direction"] = "ascending"
        report = calculate_rating(payload)
        self.assertEqual("fail", report["status"])
        self.assertIn(
            "criterion_direction_invalid:quality",
            report["blockers"],
        )
        self.assertTrue(report["ranking"])
        self.assertTrue(all(
            contribution["criterion_id"] != "quality"
            for row in report["ranking"]
            for contribution in row["contributions"]
        ))

    def test_score_without_evidence_rationale_fails(self) -> None:
        payload = _rating_input()
        payload["scores"][0]["rationale"] = ""
        payload["scores"][0]["source_ids"] = []
        report = calculate_rating(payload)
        self.assertEqual("fail", report["status"])
        self.assertIn("score_evidence_missing:a:quality", report["blockers"])
        self.assertIn("score_rationale_missing:a:quality", report["blockers"])


class VisualScopeAndCandidateBindingTests(unittest.TestCase):
    @staticmethod
    def _svg(label: str) -> str:
        return (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 40">'
            f'<text x="5" y="24" font-size="14">{label}</text></svg>'
        )

    def test_stale_scan_is_limited_to_manifest_asset_roots(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            assets = root / "assets"
            assets.mkdir()
            visual = assets / "visual.svg"
            visual.write_text(self._svg("One"), encoding="utf-8")
            (root / "unrelated.svg").write_text(
                self._svg("Outside"), encoding="utf-8"
            )
            manifest = {
                "asset_roots": ["assets"],
                "assets": [{
                    "id": "visual-1",
                    "path": "assets/visual.svg",
                    "format": "svg",
                    "sha256": sha256_file(visual),
                    "alt_text": "General diagram",
                    "content_anchor": "Anchor",
                }],
            }
            report = validate_visual_manifest(manifest, root, "Anchor")
            self.assertEqual("pass", report["status"])
            self.assertEqual(["assets"], report["asset_scope_roots"])
            self.assertEqual([], report["stale_assets"])

            (assets / "stale.svg").write_text(
                self._svg("Stale"), encoding="utf-8"
            )
            report = validate_visual_manifest(manifest, root, "Anchor")
            self.assertEqual("fail", report["status"])
            self.assertIn(
                "stale_unreferenced_asset:assets/stale.svg",
                report["blockers"],
            )

            (assets / "stale.svg").unlink()
            (root / "other-assets").mkdir()
            manifest["asset_roots"] = ["other-assets"]
            report = validate_visual_manifest(manifest, root, "Anchor")
            self.assertEqual("fail", report["status"])
            self.assertIn(
                "asset_outside_declared_roots:assets/visual.svg",
                report["blockers"],
            )

    def test_final_visual_evidence_rejects_replaced_working_svg(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            assets = root / "assets"
            assets.mkdir()
            visual = assets / "visual.svg"
            visual.write_text(self._svg("Accepted"), encoding="utf-8")
            candidate_sha = sha256_file(visual)
            write_yaml(root / "steps/create-svg-or-chart/attempt-1.yaml", {
                "schema_version": 1,
                "step_id": "create-svg-or-chart",
                "execution_number": 1,
                "candidate_sha256": candidate_sha,
                "decision": {"status": "passed", "blocker_codes": []},
            })
            final_content = root / "final.md"
            final_content.write_text("# Material\n\nAnchor\n", encoding="utf-8")
            manifest = {
                "asset_roots": ["assets"],
                "assets": [{
                    "id": "visual-1",
                    "path": "assets/visual.svg",
                    "format": "svg",
                    "sha256": candidate_sha,
                    "alt_text": "General diagram",
                    "content_anchor": "Anchor",
                    "accepted_candidate": {
                        "producer_step_id": "create-svg-or-chart",
                        "producer_execution_number": 1,
                        "candidate_sha256": candidate_sha,
                    },
                }],
            }
            manifest_path = root / "visual-manifest.json"
            qa_path = root / "visual-qa.json"
            write_json(manifest_path, manifest)
            write_json(
                qa_path,
                validate_visual_manifest(
                    manifest, root, final_content.read_text(encoding="utf-8")
                ),
            )
            active_steps = ["create-svg-or-chart", "verify-content-visuals"]
            canonical, blockers = _snapshot_visual_acceptance(
                root,
                root / "evidence/final",
                {
                    "manifest_ref": "visual-manifest.json",
                    "qa_report_ref": "visual-qa.json",
                    "base_dir_ref": ".",
                },
                active_steps=active_steps,
                accepted_path=final_content,
            )
            self.assertEqual([], blockers)

            visual.write_text(self._svg("Replacement"), encoding="utf-8")
            blockers = _validate_persisted_visual_acceptance(
                root,
                canonical,
                active_steps=active_steps,
                accepted_path=final_content,
            )
            self.assertIn(
                "persisted_visual_working_asset_hash_mismatch:visual-1",
                blockers,
            )

    def test_visual_bundle_candidate_binds_multiple_assets(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            assets = root / "assets"
            assets.mkdir()
            first = assets / "first.svg"
            second = assets / "second.svg"
            first.write_text(self._svg("First"), encoding="utf-8")
            second.write_text(self._svg("Second"), encoding="utf-8")
            asset_rows = [{
                "id": "visual-1",
                "path": "assets/first.svg",
                "sha256": sha256_file(first),
            }, {
                "id": "visual-2",
                "path": "assets/second.svg",
                "sha256": sha256_file(second),
            }]
            producer_candidate = root / "producer-assets.json"
            write_json(producer_candidate, {
                "artifact_type": "svg_assets",
                "assets": asset_rows,
            })
            candidate_sha = sha256_file(producer_candidate)
            write_yaml(root / "steps/create-svg-or-chart/attempt-1.yaml", {
                "schema_version": 1,
                "step_id": "create-svg-or-chart",
                "execution_number": 1,
                "candidate_ref": "producer-assets.json",
                "candidate_sha256": candidate_sha,
                "decision": {"status": "passed", "blocker_codes": []},
            })
            final_content = root / "final.md"
            final_content.write_text(
                "# Material\n\nFirst anchor\n\nSecond anchor\n",
                encoding="utf-8",
            )
            manifest_assets = []
            for index, source in enumerate(asset_rows, start=1):
                manifest_assets.append({
                    **source,
                    "format": "svg",
                    "alt_text": f"Diagram {index}",
                    "content_anchor": f"{'First' if index == 1 else 'Second'} anchor",
                    "accepted_candidate": {
                        "producer_step_id": "create-svg-or-chart",
                        "producer_execution_number": 1,
                        "candidate_sha256": candidate_sha,
                    },
                })
            manifest = {
                "asset_roots": ["assets"],
                "assets": manifest_assets,
            }
            manifest_path = root / "visual-manifest.json"
            qa_path = root / "visual-qa.json"
            write_json(manifest_path, manifest)
            write_json(
                qa_path,
                validate_visual_manifest(
                    manifest, root, final_content.read_text(encoding="utf-8")
                ),
            )

            canonical, blockers = _snapshot_visual_acceptance(
                root,
                root / "evidence/final",
                {
                    "manifest_ref": "visual-manifest.json",
                    "qa_report_ref": "visual-qa.json",
                    "base_dir_ref": ".",
                },
                active_steps=["create-svg-or-chart", "verify-content-visuals"],
                accepted_path=final_content,
            )

            self.assertEqual([], blockers)
            self.assertEqual(
                ["asset_manifest", "asset_manifest"],
                [row["producer_binding_mode"] for row in canonical["assets"]],
            )
            self.assertEqual(
                [],
                _validate_persisted_visual_acceptance(
                    root,
                    canonical,
                    active_steps=[
                        "create-svg-or-chart",
                        "verify-content-visuals",
                    ],
                    accepted_path=final_content,
                ),
            )

    def test_visual_bundle_candidate_rejects_unlisted_asset_hash(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            assets = root / "assets"
            assets.mkdir()
            visual = assets / "visual.svg"
            visual.write_text(self._svg("Actual"), encoding="utf-8")
            producer_candidate = root / "producer-assets.json"
            write_json(producer_candidate, {
                "artifact_type": "svg_assets",
                "assets": [{
                    "id": "visual-1",
                    "path": "assets/visual.svg",
                    "sha256": "0" * 64,
                }],
            })
            candidate_sha = sha256_file(producer_candidate)
            write_yaml(root / "steps/create-svg-or-chart/attempt-1.yaml", {
                "schema_version": 1,
                "step_id": "create-svg-or-chart",
                "execution_number": 1,
                "candidate_ref": "producer-assets.json",
                "candidate_sha256": candidate_sha,
                "decision": {"status": "passed", "blocker_codes": []},
            })
            final_content = root / "final.md"
            final_content.write_text("# Material\n\nAnchor\n", encoding="utf-8")
            manifest = {
                "asset_roots": ["assets"],
                "assets": [{
                    "id": "visual-1",
                    "path": "assets/visual.svg",
                    "format": "svg",
                    "sha256": sha256_file(visual),
                    "alt_text": "Diagram",
                    "content_anchor": "Anchor",
                    "accepted_candidate": {
                        "producer_step_id": "create-svg-or-chart",
                        "producer_execution_number": 1,
                        "candidate_sha256": candidate_sha,
                    },
                }],
            }
            write_json(root / "visual-manifest.json", manifest)
            write_json(
                root / "visual-qa.json",
                validate_visual_manifest(
                    manifest, root, final_content.read_text(encoding="utf-8")
                ),
            )

            _, blockers = _snapshot_visual_acceptance(
                root,
                root / "evidence/final",
                {
                    "manifest_ref": "visual-manifest.json",
                    "qa_report_ref": "visual-qa.json",
                    "base_dir_ref": ".",
                },
                active_steps=["create-svg-or-chart", "verify-content-visuals"],
                accepted_path=final_content,
            )

            self.assertIn(
                "visual_asset_candidate_binding:visual-1:producer_candidate_asset_not_bound",
                blockers,
            )


class FinalizeAndMaterialTruthfulnessTests(unittest.TestCase):
    def test_passed_decision_without_final_evidence_cannot_unlock_handoff(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            write_yaml(root / "route-card.yaml", {
                "schema_version": 2,
                "delivery_target": "review_ready",
                "steps": [{
                    "id": "final-quality-check",
                    "status": "pending",
                    "critical": True,
                }],
            })
            write_yaml(root / "steps/final-quality-check/attempt-1.yaml", {
                "schema_version": 1,
                "step_id": "final-quality-check",
                "execution_number": 1,
                "terminal_reason": "final_quality_passed",
                "decision": {"status": "passed", "blocker_codes": []},
            })
            receipt = run_pack_finalize_receipt(
                root,
                run_integrity={"status": "pass", "blockers": []},
            )
            self.assertEqual("fail", receipt["status"])
            self.assertEqual("run_pack_finalize", receipt["acceptance_scope"])
            self.assertTrue(any(
                "evidence" in blocker for blocker in receipt["blockers"]
            ), receipt["blockers"])

    def test_semantic_material_projection_uses_passed_step_report_only(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            candidate = root / "candidates/semantic.md"
            candidate.parent.mkdir(parents=True)
            candidate.write_text("Verified material", encoding="utf-8")
            candidate_sha = sha256_file(candidate)
            report = {
                "schema_version": 1,
                "artifact_type": "tz_completion_report",
                "mode": "no_tz",
                "status": "pass",
                "final_content_sha256": candidate_sha,
                "summary": {"selected_item_count": 0, "satisfied_item_count": 0},
                "items": [],
            }
            report["report_sha256"] = stable_hash(report)
            report_path = root / "checks/tz-completion.json"
            write_json(report_path, report)
            attempt = {
                "schema_version": 1,
                "step_id": "verify-semantic-output",
                "execution_number": 1,
                "candidate_ref": candidate.relative_to(root).as_posix(),
                "candidate_sha256": candidate_sha,
                "decision": {"status": "passed", "blocker_codes": []},
                "checker": {
                    "tz_completion_report": {
                        "ref": report_path.relative_to(root).as_posix(),
                        "file_sha256": sha256_file(report_path),
                        "report_sha256": report["report_sha256"],
                        "status": "pass",
                    }
                },
            }
            attempt["attempt_sha256"] = stable_hash(attempt)
            write_yaml(
                root / "steps/verify-semantic-output/attempt-1.yaml", attempt
            )
            projection = accepted_semantic_completion_projection(root)
            self.assertEqual("pass", projection["status"])
            self.assertEqual("diagnostic_only", projection["acceptance_scope"])
            self.assertEqual(
                "verify-semantic-output", projection["source_step"]
            )

            write_yaml(root / "status.yaml", {
                "material_id": "semantic-projection",
                "status": "in_progress",
            })
            write_yaml(root / "route-card.yaml", {
                "schema_version": 2,
                "family": "article",
                "mode": "standard",
                "delivery_target": "review_ready",
                "steps": [{
                    "id": "verify-semantic-output",
                    "status": "pending",
                    "critical": True,
                }],
            })
            report_projection = material_report_projection(root)
            self.assertEqual(
                "pass", report_projection["tz_completion"]["status"]
            )
            self.assertEqual(
                report["report_sha256"],
                report_projection["tz_completion"]["report_sha256"],
            )


class HTMLFinalEvidenceBindingTests(unittest.TestCase):
    def test_html_snapshot_binds_route_page_function_and_final_markdown(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            write_yaml(root / "route-card.yaml", {
                "schema_version": 2,
                "family": "commercial",
                "page_function": "commercial_landing",
                "delivery_shape": "html",
                "steps": [
                    {"id": "render-delivery-html", "status": "pending"},
                    {"id": "final-quality-check", "status": "pending"},
                ],
            })
            final_content = root / "final.md"
            final_content.write_text("# Service\n\nUseful answer.\n", encoding="utf-8")
            html_path = root / "working/delivery.html"
            manifest_path = root / "working/delivery-manifest.json"
            build_html_delivery(
                final_content.read_text(encoding="utf-8"),
                page_function="commercial_landing",
                html_output=html_path,
                manifest_output=manifest_path,
            )
            canonical, blockers = _snapshot_html_delivery(
                root,
                root / "evidence/final",
                {
                    "html_ref": html_path.relative_to(root).as_posix(),
                    "manifest_ref": manifest_path.relative_to(root).as_posix(),
                },
                accepted_path=final_content,
                visual_acceptance=None,
                page_function="commercial_landing",
                delivery_shape="html",
            )
            self.assertEqual([], blockers)
            self.assertEqual("commercial_landing", canonical["page_function"])
            self.assertEqual(
                [],
                _validate_persisted_html_delivery(
                    root,
                    canonical,
                    accepted_path=final_content,
                    visual_acceptance=None,
                    page_function="commercial_landing",
                    delivery_shape="html",
                ),
            )

            snapshot = root / canonical["html_ref"]
            snapshot.write_text(
                snapshot.read_text(encoding="utf-8") + "<!-- changed -->",
                encoding="utf-8",
            )
            persisted_blockers = _validate_persisted_html_delivery(
                root,
                canonical,
                accepted_path=final_content,
                visual_acceptance=None,
                page_function="commercial_landing",
                delivery_shape="html",
            )
            self.assertIn(
                "persisted_delivery_html_html_hash_mismatch",
                persisted_blockers,
            )

    def test_html_snapshot_packages_visuals_at_reader_facing_paths(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            final_content = root / "final.md"
            final_content.write_text(
                "# Guide\n\n![Chart](svgs/chart.svg)\n",
                encoding="utf-8",
            )
            source_asset = root / "working/svgs/chart.svg"
            source_asset.parent.mkdir(parents=True)
            source_asset.write_text(
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10">'
                "<title>Chart</title><desc>Data</desc></svg>\n",
                encoding="utf-8",
            )
            asset_sha = sha256_file(source_asset)
            visual_manifest = {
                "assets": [{
                    "id": "chart",
                    "path": "svgs/chart.svg",
                    "sha256": asset_sha,
                }],
            }
            manifest_snapshot = root / "accepted/visual-manifest.json"
            write_json(manifest_snapshot, visual_manifest)
            asset_snapshot = root / "accepted/visual-assets/001-chart.svg"
            asset_snapshot.parent.mkdir(parents=True)
            asset_snapshot.write_bytes(source_asset.read_bytes())
            visual_acceptance = {
                "manifest_ref": manifest_snapshot.relative_to(root).as_posix(),
                "manifest_file_sha256": sha256_file(manifest_snapshot),
                "assets": [{
                    "id": "chart",
                    "snapshot_ref": asset_snapshot.relative_to(root).as_posix(),
                    "snapshot_sha256": asset_sha,
                }],
            }
            html_path = root / "working/delivery.html"
            delivery_manifest_path = root / "working/delivery-manifest.json"
            build_html_delivery(
                final_content.read_text(encoding="utf-8"),
                visual_manifest,
                page_function="informational_article",
                html_output=html_path,
                manifest_output=delivery_manifest_path,
            )
            target_root = root / "evidence/final"
            canonical, blockers = _snapshot_html_delivery(
                root,
                target_root,
                {
                    "html_ref": html_path.relative_to(root).as_posix(),
                    "manifest_ref": delivery_manifest_path.relative_to(root).as_posix(),
                },
                accepted_path=final_content,
                visual_acceptance=visual_acceptance,
                page_function="informational_article",
                delivery_shape="html",
            )
            self.assertEqual([], blockers)
            packaged = target_root / "svgs/chart.svg"
            self.assertEqual(asset_sha, sha256_file(packaged))
            self.assertEqual(
                [],
                _validate_persisted_html_delivery(
                    root,
                    canonical,
                    accepted_path=final_content,
                    visual_acceptance=visual_acceptance,
                    page_function="informational_article",
                    delivery_shape="html",
                ),
            )

            packaged.unlink()
            self.assertIn(
                "persisted_delivery_visual_asset_missing:chart",
                _validate_persisted_html_delivery(
                    root,
                    canonical,
                    accepted_path=final_content,
                    visual_acceptance=visual_acceptance,
                    page_function="informational_article",
                    delivery_shape="html",
                ),
            )

    def test_stale_html_or_wrong_page_function_cannot_be_accepted(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            accepted = root / "accepted.md"
            accepted.write_text("# New version\n", encoding="utf-8")
            html_path = root / "delivery.html"
            manifest_path = root / "delivery.json"
            build_html_delivery(
                "# Old version\n",
                page_function="informational_article",
                html_output=html_path,
                manifest_output=manifest_path,
            )
            _, blockers = _snapshot_html_delivery(
                root,
                root / "evidence/final",
                {"html_ref": "delivery.html", "manifest_ref": "delivery.json"},
                accepted_path=accepted,
                visual_acceptance=None,
                page_function="commercial_landing",
                delivery_shape="html",
            )
            self.assertIn("delivery_html:content_sha256_mismatch", blockers)
            self.assertIn("delivery_html_page_function_mismatch", blockers)


class PolicyVersionContractTests(unittest.TestCase):
    def test_typography_schema_matches_runtime_policy_version(self) -> None:
        schema = json.loads((
            SKILL_ROOT
            / "references/system/schemas/typography-report.schema.json"
        ).read_text(encoding="utf-8"))
        policies = (SKILL_ROOT / "references/system/registry/language-policies.yaml")
        self.assertEqual(4, schema["properties"]["policy_version"]["const"])
        self.assertIn("policy_version: 4", policies.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()

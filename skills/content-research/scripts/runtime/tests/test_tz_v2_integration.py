from __future__ import annotations

from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from openpyxl import Workbook


RUNTIME_ROOT = Path(__file__).resolve().parents[1]
SKILL_ROOT = Path(__file__).resolve().parents[3]
if str(RUNTIME_ROOT) not in sys.path:
    sys.path.insert(0, str(RUNTIME_ROOT))
os.environ.setdefault(
    "SUPER_UK_SYSTEM_ROOT",
    str(SKILL_ROOT / "references" / "system"),
)

from super_uk_content.cli import (  # noqa: E402
    _writer_pack_coverage_requirements,
    build_parser,
    main,
)
from super_uk_content.morphology import check_semantic_coverage  # noqa: E402
from super_uk_content.run_pack import (  # noqa: E402
    _latest_semantic_fitness_source,
    _snapshot_candidate_artifact,
    record_step_attempt,
    verify_run_integrity,
)
from super_uk_content.seo_tz import write_seomeat_tz_bundle  # noqa: E402
from super_uk_content.utils import (  # noqa: E402
    read_data,
    sha256_file,
    write_json,
    write_yaml,
)


class TzV2RuntimeIntegrationTests(unittest.TestCase):
    def _general_report(self, path: Path) -> None:
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "Данные"
        sheet.append(["A", "H", "Тем. фразы"])
        sheet.append([
            "видимость бренда +1",
            "Мониторинг видимости бренда +1",
            "мониторинг упоминаний +1",
        ])
        workbook.save(path)

    def _bundle(self, root: Path) -> tuple[Path, dict]:
        workbook = root / "general-report.xlsx"
        manifest_path = root / "contract.json"
        self._general_report(workbook)
        manifest = write_seomeat_tz_bundle([workbook], manifest_path)
        return manifest_path, manifest

    def _record_bundle(self, root: Path) -> tuple[Path, dict, Path, dict]:
        source_root = root / "source"
        source_root.mkdir()
        manifest_path, manifest = self._bundle(source_root)
        run_root = root / "run"
        run_root.mkdir()
        write_yaml(run_root / "route-card.yaml", {
            "steps": [
                {"id": "normalize-seo-tz-contract", "status": "pending"}
            ]
        })
        write_yaml(run_root / "status.yaml", {
            "status": "in_progress",
            "blocked_steps": [],
            "current_step": "normalize-seo-tz-contract",
        })
        checker = {
            "checker_run_id": "tz-validator-001",
            "candidate_sha256": sha256_file(manifest_path),
            "agent_verdict": "pass",
            "deterministic_verdict": "pass",
            "independent": True,
            "unresolved_blockers": [],
        }
        with patch(
            "super_uk_content.run_pack.verify_run_integrity",
            return_value={"status": "pass", "blockers": []},
        ):
            attempt = record_step_attempt(
                run_root,
                "normalize-seo-tz-contract",
                "tz-parser-001",
                manifest_path,
                checker,
            )
        return run_root, attempt, manifest_path, manifest

    def test_cli_loads_v2_manifest_by_path_and_emits_bounded_receipt(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            manifest_path, _ = self._bundle(root)
            task_context_path = root / "task-context.json"
            output_path = root / "query-projection.json"
            write_json(task_context_path, {
                "family": "article",
                "topic": "Мониторинг видимости бренда",
                "primary_intent": "объяснить мониторинг",
            })
            stdout = io.StringIO()
            with redirect_stdout(stdout):
                main([
                    "semantic-query-project",
                    "--intake", str(manifest_path),
                    "--task-context", str(task_context_path),
                    "--output", str(output_path),
                ])

            receipt_text = stdout.getvalue().strip()
            receipt = json.loads(receipt_text)
            projection = read_data(output_path)
            self.assertLess(len(receipt_text), 1024)
            self.assertEqual("written", receipt["status"])
            self.assertEqual("semantic_query_projection", receipt["artifact_type"])
            self.assertEqual("semantic_query_projection", projection["artifact_type"])
            self.assertNotIn("source_row_inventory", receipt_text)
            self.assertNotIn("full_input_inventory", receipt_text)

    def test_writer_pack_coverage_preserves_zonal_hard_gate_and_phrase_diagnostic(self) -> None:
        pack = {
            "zonal_lemmas": [{
                "item_id": "tz-111111111111111111111111",
                "item_type": "zonal_lemma",
                "text": "видимость бренда",
                "planned_action": "implement_or_improve",
            }],
            "phrases": [{
                "item_id": "tz-222222222222222222222222",
                "item_type": "recommended_phrase",
                "text": "мониторинг упоминаний",
                "semantic_concept": "отслеживание упоминаний бренда",
                "planned_action": "implement_or_improve",
            }],
            # Deliberately compact projected rows: text and item_type live in
            # the typed arrays and must survive this join.
            "coverage": [
                {
                    "item_id": "tz-111111111111111111111111",
                    "target_blocks": ["monitoring"],
                },
                {
                    "item_id": "tz-222222222222222222222222",
                    "target_blocks": ["monitoring"],
                },
            ],
        }
        requirements = _writer_pack_coverage_requirements(pack)
        report = check_semantic_coverage(
            "Видимость бренда оценивают через мониторинг упоминаний в AI.",
            requirements,
            "ru",
        )
        rows = {row["item_id"]: row for row in report["rows"]}
        self.assertEqual(
            "covered",
            rows["tz-111111111111111111111111"]["status"],
        )
        self.assertEqual(
            "hard_gate",
            rows["tz-111111111111111111111111"]["deterministic_role"],
        )
        self.assertEqual(
            "needs_semantic_review",
            rows["tz-222222222222222222222222"]["status"],
        )
        missing = check_semantic_coverage(
            "Здесь раскрыта другая тема.", requirements, "ru"
        )
        self.assertIn(
            "semantic_item_missing:tz-111111111111111111111111",
            missing["blockers"],
        )

    def test_run_pack_snapshots_manifest_and_both_ledgers_and_detects_tampering(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            run_root, attempt, _, _ = self._record_bundle(root)
            artifacts = attempt["candidate_bundle_artifacts"]
            self.assertEqual(
                {"manifest", "source_rows", "semantic_items"},
                {row["role"] for row in artifacts},
            )
            self.assertTrue(all(row["sha256"] for row in artifacts))
            self.assertTrue(all(row["size"] > 0 for row in artifacts))
            self.assertTrue(all(row["record_count"] > 0 for row in artifacts))
            hydrated, source_binding, source_blockers = (
                _latest_semantic_fitness_source(
                    run_root,
                    ["normalize-seo-tz-contract", "review-semantic-fitness"],
                )
            )
            self.assertEqual([], source_blockers)
            self.assertTrue(hydrated["hydrated_from_ledgers"])
            self.assertTrue(hydrated["full_input_inventory"])
            self.assertEqual(
                artifacts,
                source_binding["source_candidate_bundle_artifacts"],
            )
            self.assertEqual(
                attempt["candidate_bundle_sha256"],
                source_binding["source_candidate_bundle_sha256"],
            )

            before = verify_run_integrity(run_root)["blockers"]
            self.assertFalse(
                any(
                    blocker.startswith(("candidate_bundle_", "candidate_v2_bundle_"))
                    for blocker in before
                ),
                before,
            )
            item_ref = next(
                row["ref"] for row in artifacts if row["role"] == "semantic_items"
            )
            item_path = run_root / item_ref
            item_path.write_bytes(item_path.read_bytes() + b" ")
            blockers = verify_run_integrity(run_root)["blockers"]
            self.assertIn(
                "candidate_bundle_hash_mismatch:semantic_items",
                blockers,
            )
            self.assertIn(
                "candidate_bundle_size_mismatch:semantic_items",
                blockers,
            )

    def test_run_pack_rejects_symlinked_bundle_member(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            run_root, attempt, manifest_path, manifest = self._record_bundle(root)
            item_ref = next(
                row["ref"]
                for row in attempt["candidate_bundle_artifacts"]
                if row["role"] == "semantic_items"
            )
            snapshot_item = run_root / item_ref
            source_item = manifest_path.parent / manifest["ledgers"][
                "semantic_items"
            ]["path"]
            snapshot_item.unlink()
            try:
                snapshot_item.symlink_to(source_item)
            except (OSError, NotImplementedError) as exc:
                self.skipTest(
                    "filesystem does not permit unprivileged symlink creation: "
                    f"{type(exc).__name__}"
                )

            blockers = verify_run_integrity(run_root)["blockers"]
            self.assertIn("bundle_semantic_items_symlink_forbidden", blockers)

    def test_normalize_step_rejects_validation_receipt_before_writing_attempt(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            run_root = root / "run"
            run_root.mkdir()
            write_yaml(run_root / "route-card.yaml", {
                "steps": [{
                    "id": "normalize-seo-tz-contract",
                    "status": "pending",
                }]
            })
            write_yaml(run_root / "status.yaml", {
                "status": "in_progress",
                "blocked_steps": [],
                "current_step": "normalize-seo-tz-contract",
            })
            receipt_path = root / "normalized-intake-validation.json"
            write_json(receipt_path, {
                "schema_version": 1,
                "artifact_type": "normalized_intake_validation",
                "status": "pass",
                "blockers": [],
            })
            checker = {
                "checker_run_id": "intake-checker",
                "candidate_sha256": sha256_file(receipt_path),
                "agent_verdict": "pass",
                "deterministic_verdict": "pass",
                "independent": True,
                "unresolved_blockers": [],
            }

            with patch(
                "super_uk_content.run_pack.verify_run_integrity",
                return_value={"status": "pass", "blockers": []},
            ):
                with self.assertRaisesRegex(
                    ValueError,
                    "normalize_seo_tz_contract_requires_full_contract_v2_bundle",
                ):
                    record_step_attempt(
                        run_root,
                        "normalize-seo-tz-contract",
                        "intake-producer",
                        receipt_path,
                        checker,
                    )

            step_root = run_root / "steps" / "normalize-seo-tz-contract"
            self.assertFalse((step_root / "status.yaml").exists())
            self.assertEqual([], list(step_root.glob("attempt-*.yaml")))
            self.assertEqual([], list(step_root.glob("artifacts/*")))

    def test_svg_and_binary_candidate_snapshots_remain_typed_and_hashable(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            run_root = root / "run"
            artifact_dir = run_root / "steps" / "visual" / "artifacts"
            artifact_dir.mkdir(parents=True)
            svg = root / "visual.svg"
            svg.write_text(
                '<svg xmlns="http://www.w3.org/2000/svg" '
                'viewBox="0 0 120 40">'
                '<text>Этап: проверка</text></svg>',
                encoding="utf-8",
            )
            raster = root / "visual.png"
            raster.write_bytes(b"\x89PNG\r\n\x1a\n\x00\xff")

            frozen_svg, svg_bundle = _snapshot_candidate_artifact(
                svg,
                artifact_dir,
                1,
                run_root,
            )
            frozen_raster, raster_bundle = _snapshot_candidate_artifact(
                raster,
                artifact_dir,
                2,
                run_root,
            )
            svg_hash = sha256_file(frozen_svg)
            raster_hash = sha256_file(frozen_raster)

            self.assertEqual([], svg_bundle)
            self.assertEqual([], raster_bundle)
            self.assertEqual(svg.read_bytes(), frozen_svg.read_bytes())
            self.assertEqual(raster.read_bytes(), frozen_raster.read_bytes())
            frozen_svg.write_text("<svg>tampered</svg>", encoding="utf-8")
            frozen_raster.write_bytes(b"tampered")
            self.assertNotEqual(svg_hash, sha256_file(frozen_svg))
            self.assertNotEqual(raster_hash, sha256_file(frozen_raster))

    def test_recorded_svg_integrity_scan_never_parses_markup_as_yaml(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            run_root = root / "run"
            run_root.mkdir()
            write_yaml(run_root / "route-card.yaml", {
                "steps": [{"id": "create-svg-or-chart", "status": "pending"}]
            })
            write_yaml(run_root / "status.yaml", {
                "status": "in_progress",
                "blocked_steps": [],
                "current_step": "create-svg-or-chart",
            })
            svg = root / "visual.svg"
            svg.write_text(
                '<svg xmlns="http://www.w3.org/2000/svg" '
                'viewBox="0 0 160 80">\n'
                '<text>Проверка: этап</text>\n'
                '<text>- первый пункт</text>\n'
                '</svg>\n',
                encoding="utf-8",
            )
            checker = {
                "checker_run_id": "visual-checker",
                "candidate_sha256": sha256_file(svg),
                "agent_verdict": "pass",
                "deterministic_verdict": "pass",
                "independent": True,
                "unresolved_blockers": [],
            }
            with patch(
                "super_uk_content.run_pack.verify_run_integrity",
                return_value={"status": "pass", "blockers": []},
            ):
                attempt = record_step_attempt(
                    run_root,
                    "create-svg-or-chart",
                    "visual-producer",
                    svg,
                    checker,
                )

            first_scan = verify_run_integrity(run_root)
            self.assertFalse(any(
                blocker.startswith("candidate_snapshot_unreadable:")
                for blocker in first_scan["blockers"]
            ), first_scan["blockers"])
            self.assertFalse(any(
                blocker.startswith("create_svg_candidate_invalid:")
                for blocker in first_scan["blockers"]
            ), first_scan["blockers"])
            frozen = run_root / attempt["candidate_ref"]
            frozen.write_text("<svg>tampered</svg>", encoding="utf-8")
            second_scan = verify_run_integrity(run_root)
            self.assertIn(
                f"candidate_snapshot_hash_mismatch:{attempt['candidate_ref']}",
                second_scan["blockers"],
            )

    def test_recorded_svg_manifest_binds_multiple_valid_masters(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            run_root = root / "run"
            run_root.mkdir()
            write_yaml(run_root / "route-card.yaml", {
                "steps": [{"id": "create-svg-or-chart", "status": "pending"}]
            })
            write_yaml(run_root / "status.yaml", {
                "status": "in_progress",
                "blocked_steps": [],
                "current_step": "create-svg-or-chart",
            })
            assets = root / "assets"
            assets.mkdir()
            first = assets / "first.svg"
            second = assets / "second.svg"
            for path, label in ((first, "First"), (second, "Second")):
                path.write_text(
                    '<svg xmlns="http://www.w3.org/2000/svg" '
                    f'viewBox="0 0 160 80"><text>{label}</text></svg>',
                    encoding="utf-8",
                )
            manifest = root / "svg-assets.json"
            write_json(manifest, {
                "artifact_type": "svg_master_manifest",
                "assets": [{
                    "id": "first",
                    "path": "assets/first.svg",
                    "format": "svg",
                    "sha256": sha256_file(first),
                }, {
                    "id": "second",
                    "path": "assets/second.svg",
                    "format": "svg",
                    "sha256": sha256_file(second),
                }],
            })
            checker = {
                "checker_run_id": "visual-checker",
                "candidate_sha256": sha256_file(manifest),
                "agent_verdict": "pass",
                "deterministic_verdict": "pass",
                "independent": True,
                "unresolved_blockers": [],
            }
            with patch(
                "super_uk_content.run_pack.verify_run_integrity",
                return_value={"status": "pass", "blockers": []},
            ):
                attempt = record_step_attempt(
                    run_root,
                    "create-svg-or-chart",
                    "visual-producer",
                    manifest,
                    checker,
                )

            scan = verify_run_integrity(run_root)
            self.assertFalse(any(
                blocker.startswith("create_svg_candidate_manifest_invalid:")
                for blocker in scan["blockers"]
            ), scan["blockers"])
            self.assertEqual(".json", Path(attempt["candidate_ref"]).suffix)

    def test_create_svg_manifest_rejects_hash_mismatch_before_attempt(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            run_root = root / "run"
            run_root.mkdir()
            write_yaml(run_root / "route-card.yaml", {
                "steps": [{"id": "create-svg-or-chart", "status": "pending"}]
            })
            write_yaml(run_root / "status.yaml", {
                "status": "in_progress",
                "blocked_steps": [],
                "current_step": "create-svg-or-chart",
            })
            assets = root / "assets"
            assets.mkdir()
            visual = assets / "visual.svg"
            visual.write_text(
                '<svg xmlns="http://www.w3.org/2000/svg" '
                'viewBox="0 0 160 80"><text>Visual</text></svg>',
                encoding="utf-8",
            )
            manifest = root / "svg-assets.json"
            write_json(manifest, {
                "artifact_type": "svg_master_manifest",
                "assets": [{
                    "id": "visual",
                    "path": "assets/visual.svg",
                    "format": "svg",
                    "sha256": "0" * 64,
                }],
            })
            checker = {
                "checker_run_id": "visual-checker",
                "candidate_sha256": sha256_file(manifest),
                "agent_verdict": "pass",
                "deterministic_verdict": "pass",
                "independent": True,
                "unresolved_blockers": [],
            }

            with patch(
                "super_uk_content.run_pack.verify_run_integrity",
                return_value={"status": "pass", "blockers": []},
            ):
                with self.assertRaisesRegex(ValueError, "asset_1_hash_mismatch"):
                    record_step_attempt(
                        run_root,
                        "create-svg-or-chart",
                        "visual-producer",
                        manifest,
                        checker,
                    )

            self.assertEqual(
                [],
                list((run_root / "steps/create-svg-or-chart").glob(
                    "attempt-*.yaml"
                )),
            )

    def test_create_svg_rejects_unsafe_or_non_responsive_candidate_before_attempt(self) -> None:
        cases = {
            "missing-viewbox": (
                '<svg xmlns="http://www.w3.org/2000/svg"><text>x</text></svg>',
                "svg_viewbox_missing",
            ),
            "script": (
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10">'
                '<script>alert(1)</script></svg>',
                "forbidden_svg_element:script",
            ),
            "event-handler": (
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10" '
                'onload="alert(1)"></svg>',
                "svg_event_handler:onload",
            ),
            "external-reference": (
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10">'
                '<image href="https://example.invalid/x.png"/></svg>',
                "unsafe_svg_reference",
            ),
        }
        for label, (markup, expected_blocker) in cases.items():
            with self.subTest(label=label), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                run_root = root / "run"
                run_root.mkdir()
                write_yaml(run_root / "route-card.yaml", {
                    "steps": [{"id": "create-svg-or-chart", "status": "pending"}]
                })
                write_yaml(run_root / "status.yaml", {
                    "status": "in_progress",
                    "blocked_steps": [],
                    "current_step": "create-svg-or-chart",
                })
                svg = root / "visual.svg"
                svg.write_text(markup, encoding="utf-8")
                checker = {
                    "checker_run_id": "visual-checker",
                    "candidate_sha256": sha256_file(svg),
                    "agent_verdict": "pass",
                    "deterministic_verdict": "pass",
                    "independent": True,
                    "unresolved_blockers": [],
                }

                with patch(
                    "super_uk_content.run_pack.verify_run_integrity",
                    return_value={"status": "pass", "blockers": []},
                ):
                    with self.assertRaisesRegex(
                        ValueError,
                        expected_blocker,
                    ):
                        record_step_attempt(
                            run_root,
                            "create-svg-or-chart",
                            "visual-producer",
                            svg,
                            checker,
                        )

                step_root = run_root / "steps" / "create-svg-or-chart"
                self.assertFalse((step_root / "status.yaml").exists())
                self.assertEqual([], list(step_root.glob("attempt-*.yaml")))
                self.assertEqual([], list(step_root.glob("artifacts/*")))

    def test_heavy_cli_commands_require_output(self) -> None:
        parser = build_parser()
        subparsers = next(
            action for action in parser._actions if getattr(action, "choices", None)
        ).choices
        commands = {
            "import-tz",
            "semantic-query-project",
            "semantic-fitness-prepare",
            "semantic-fitness-validate",
            "semantic-architecture-project",
            "semantic-writer-ready",
            "semantic-strategy-repair",
            "semantic-redundancy-prepare",
            "semantic-redundancy-verify",
            "check-coverage",
            "semantic-reconcile",
        }
        for command in commands:
            output_action = next(
                action
                for action in subparsers[command]._actions
                if "--output" in action.option_strings
            )
            self.assertTrue(output_action.required, command)

    def test_semantic_writer_ready_forwards_strategy_exclusions(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            output = root / "writer-ready.json"
            exclusions = {"artifact_type": "writer_ready_strategy_exclusions"}
            with (
                patch(
                    "super_uk_content.cli._normalized_intake",
                    return_value={"artifact_type": "normalized_intake"},
                ),
                patch(
                    "super_uk_content.cli._json_or_yaml",
                    side_effect=lambda path: (
                        exclusions
                        if str(path).endswith("exclusions.json")
                        else {"artifact_type": "semantic_design"}
                    ),
                ),
                patch(
                    "super_uk_content.cli.build_writer_ready_semantic_export",
                    return_value={"artifact_type": "writer_ready_semantic_pack"},
                ) as build,
                patch("super_uk_content.cli._persist_artifact"),
            ):
                main([
                    "semantic-writer-ready",
                    "--intake", str(root / "intake.json"),
                    "--design", str(root / "design.json"),
                    "--run-root", str(root),
                    "--strategy-exclusions", str(root / "exclusions.json"),
                    "--output", str(output),
                ])

            self.assertEqual(
                exclusions,
                build.call_args.kwargs["strategy_exclusions"],
            )


if __name__ == "__main__":
    unittest.main()

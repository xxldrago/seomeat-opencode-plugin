from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path


PLUGIN_ROOT = Path(__file__).resolve().parents[1]
RUNTIME_PATH = PLUGIN_ROOT / "scripts" / "director_runtime.py"


def load_runtime():
    scripts = str(RUNTIME_PATH.parent)
    if scripts not in sys.path:
        sys.path.insert(0, scripts)
    spec = importlib.util.spec_from_file_location("director_runtime", RUNTIME_PATH)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


runtime = load_runtime()


def make_minimal_xlsx(path: Path) -> None:
    content_types = """<?xml version="1.0" encoding="UTF-8"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>
  <Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>
  <Override PartName="/xl/sharedStrings.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml"/>
</Types>"""
    workbook = """<?xml version="1.0" encoding="UTF-8"?>
<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
  <sheets><sheet name="Terms" sheetId="1" r:id="rId1"/></sheets>
</workbook>"""
    relationships = """<?xml version="1.0" encoding="UTF-8"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>
</Relationships>"""
    shared = """<?xml version="1.0" encoding="UTF-8"?>
<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" count="4" uniqueCount="4">
  <si><t>Phrase</t></si><si><t>Target</t></si><si><t>поисковая оптимизация</t></si><si><t>2</t></si>
</sst>"""
    sheet = """<?xml version="1.0" encoding="UTF-8"?>
<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>
  <row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c></row>
  <row r="2"><c r="A2" t="s"><v>2</v></c><c r="B2" t="s"><v>3</v></c></row>
</sheetData></worksheet>"""
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("[Content_Types].xml", content_types)
        archive.writestr("xl/workbook.xml", workbook)
        archive.writestr("xl/_rels/workbook.xml.rels", relationships)
        archive.writestr("xl/sharedStrings.xml", shared)
        archive.writestr("xl/worksheets/sheet1.xml", sheet)


class DirectorRuntimeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.workspace = Path(self.temp.name)
        self.request = self.workspace / "request.md"
        self.request.write_text("Подготовь только структуру статьи по ТЗ.", encoding="utf-8")

    def tearDown(self) -> None:
        self.temp.cleanup()

    def cli(self, *args: str, expected: int = 0) -> dict:
        completed = subprocess.run(
            # Shared fixtures model Codex handles explicitly; packaging must not
            # silently turn them into Claude host receipts. Claude tests opt in.
            [sys.executable, str(RUNTIME_PATH), '--host', 'codex', '--response-view', 'full', *args],
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertEqual(completed.returncode, expected, completed.stdout + completed.stderr)
        return json.loads(completed.stdout)

    def init_run(self, source: Path | None = None, baseline: Path | None = None) -> Path:
        args = [
            "init", "--workspace", str(self.workspace), "--request", str(self.request),
            "--run-id", "test-run",
            "--punctuation-mode", "strict",
        ]
        if source:
            args.extend(["--source", str(source)])
        if baseline:
            args.extend(["--baseline", str(baseline)])
        result = self.cli(*args)
        return Path(result["run_root"])

    def complete_json_node(
        self,
        run_root: Path,
        node: str,
        value: dict,
        checkpoint_decision: str = "accept",
    ) -> dict:
        prepared = self.cli("prepare", "--run-root", str(run_root), "--node", node)
        self.cli(
            "mark-spawned", "--run-root", str(run_root), "--node", node,
            "--agent-id", f"/root/{prepared['spawn_agent_call']['arguments']['task_name']}",
        )
        output = Path(prepared["expected_output"])
        output.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
        self.cli("complete", "--run-root", str(run_root), "--node", node)
        return self.cli(
            "checkpoint", "--run-root", str(run_root), "--node", node,
            "--director-decision", checkpoint_decision, "--reason", "Test fixture decision.",
        )

    def scorecard_path(self, decision: str = "publication_ready") -> Path:
        path = self.workspace / f"scorecard-{decision}.json"
        criteria = {
            criterion_id: {
                "applicable": True,
                "score": 100,
                "target": 100,
                "status": "achieved",
                "evidence": ["Test fixture evidence"],
                "remaining": "None",
                "continue_work": False,
            }
            for criterion_id in runtime.REQUIRED_SCORE_CRITERIA
        }
        path.write_text(json.dumps({
            "artifact_type": "quality_scorecard",
            "schema_version": 1,
            "summary": "All applicable test goals are achieved.",
            "delivery_status": decision,
            "criteria": criteria,
        }), encoding="utf-8")
        return path

    def natural_text(self, extra: str = "") -> str:
        sentences = [
            "Поисковая оптимизация помогает сайту.",
            "Сначала команда проверяет задачу читателя и выбирает понятную цель для страницы.",
            "Затем специалисты собирают факты.",
            "Хороший материал отвечает на вопрос подробно и сохраняет естественный порядок аргументов.",
            "Короткие выводы поддерживают ритм.",
            "Более длинные пояснения нужны там, где читателю важно увидеть причины, ограничения и практический порядок действий.",
            "Каждый блок раскрывает собственную тему.",
            "Финальная проверка подтверждает качество текста и его готовность к публикации без лишних повторов.",
        ]
        return "# Полезный текст\n\n" + " ".join(sentences) + extra

    def complete_text_node(self, run_root: Path, node: str, text: str) -> dict:
        prepared = self.cli("prepare", "--run-root", str(run_root), "--node", node)
        self.cli(
            "mark-spawned", "--run-root", str(run_root), "--node", node,
            "--agent-id", f"/root/{prepared['spawn_agent_call']['arguments']['task_name']}",
        )
        Path(prepared["expected_output"]).write_text(text, encoding="utf-8")
        self.cli("complete", "--run-root", str(run_root), "--node", node)
        return self.cli(
            "checkpoint", "--run-root", str(run_root), "--node", node,
            "--director-decision", "accept", "--reason", "Text fixture accepted.",
        )

    def complete_partial_semantic_and_architecture(self, run_root: Path) -> None:
        self.complete_json_node(run_root, "semantic", {
            "artifact_type": "semantic_brief",
            "schema_version": 1,
            "summary": "One accepted concept.",
            "concepts": [{
                "id": "seo",
                "decision": "accept_core",
                "phrases": [{"item_id": "p1", "text": "поисковая оптимизация"}],
            }],
        })
        self.complete_json_node(run_root, "architecture", {
            "artifact_type": "content_blueprint",
            "schema_version": 1,
            "summary": "Two distinct blocks.",
            "title": "Понятная оптимизация",
            "blocks": [
                {"id": "intro", "heading": "Задача страницы", "reader_job": "Goal"},
                {"id": "body", "heading": "Порядок работы", "reader_job": "Method"},
            ],
            "concept_coverage": [{"concept_id": "seo", "primary_block_ids": ["body"]}],
        })

    def test_catalog_has_typed_modules_and_routes(self) -> None:
        catalog = self.cli("catalog")
        module_ids = {row["id"] for row in catalog["modules"]}
        route_ids = {row["route_id"] for row in catalog["routes"]}
        self.assertIn("writer", module_ids)
        self.assertIn("semantic-interpreter", module_ids)
        self.assertIn("article", route_ids)
        self.assertIn("optimize", route_ids)

    def test_plugin_version_resolves_claude_parent_manifest(self) -> None:
        plugin_root = self.workspace / "plugin"
        director_root = plugin_root / "director"
        director_root.mkdir(parents=True)
        manifest = plugin_root / ".claude-plugin" / "plugin.json"
        manifest.parent.mkdir(parents=True)
        manifest.write_text('{"version": "9.8.7"}\n', encoding="utf-8")
        original = runtime.PLUGIN_ROOT
        try:
            runtime.PLUGIN_ROOT = director_root
            self.assertEqual(runtime.plugin_version(), "9.8.7")
        finally:
            runtime.PLUGIN_ROOT = original

    def test_xlsx_is_snapshotted_and_extracted(self) -> None:
        workbook = self.workspace / "terms.xlsx"
        make_minimal_xlsx(workbook)
        run_root = self.init_run(workbook)
        bundle = json.loads((run_root / "inputs" / "source-bundle.json").read_text(encoding="utf-8"))
        source = bundle["sources"][0]
        projection = json.loads(Path(source["extracted_path"]).read_text(encoding="utf-8"))
        self.assertEqual(projection["sheets"][0]["rows"][1][0], "поисковая оптимизация")
        semantic_projection = json.loads(
            Path(source["semantic_projection_path"]).read_text(encoding="utf-8")
        )
        self.assertEqual(source["seo_tz_format"], "unknown_xlsx")
        self.assertEqual(semantic_projection["sheets"][0]["role"], "phrase_inventory")
        self.assertEqual(
            semantic_projection["sheets"][0]["columns"],
            ["item_id", "Phrase", "Target"],
        )
        self.assertEqual(
            semantic_projection["sheets"][0]["rows"][0],
            ["sheet-01-row-000001", "поисковая оптимизация", "2"],
        )
        self.assertLess(
            Path(source["semantic_projection_path"]).stat().st_size,
            Path(source["extracted_path"]).stat().st_size,
        )

    def test_optimize_requires_baseline_and_locks_accepted_baseline_terms(self) -> None:
        missing_baseline = self.init_run()
        rejected = self.cli(
            "plan-template", "--run-root", str(missing_baseline), "--route", "optimize",
            expected=2,
        )
        self.assertIn("requires --baseline", rejected["error"])

        baseline = self.workspace / "baseline.md"
        baseline.write_text(self.natural_text(), encoding="utf-8")
        run_root = Path(self.cli(
            "init", "--workspace", str(self.workspace), "--request", str(self.request),
            "--run-id", "optimize-run", "--baseline", str(baseline),
        )["run_root"])
        self.cli("plan-template", "--run-root", str(run_root), "--route", "optimize")
        prepared = self.cli("prepare", "--run-root", str(run_root), "--node", "semantic")
        invocation_path = Path(prepared["spawn_agent_call"]["arguments"]["message"].split("`")[1])
        invocation = json.loads(invocation_path.read_text(encoding="utf-8"))
        self.assertIn("baseline_content", invocation["input_artifacts"])
        self.cli(
            "mark-spawned", "--run-root", str(run_root), "--node", "semantic",
            "--agent-id", "/root/semantic_a1",
        )
        Path(prepared["expected_output"]).write_text(json.dumps({
            "artifact_type": "semantic_brief",
            "schema_version": 1,
            "summary": "One accepted baseline concept.",
            "operation": "optimize_existing",
            "concepts": [{
                "id": "seo",
                "decision": "accept_core",
                "phrases": [{"item_id": "p1", "text": "поисковая оптимизация"}],
            }],
        }, ensure_ascii=False), encoding="utf-8")
        completed = self.cli("complete", "--run-root", str(run_root), "--node", "semantic")
        self.assertEqual(completed["checkpoint_observation"]["metrics"]["baseline_term_locks"], 1)
        state = json.loads((run_root / "state.json").read_text(encoding="utf-8"))
        locks = json.loads(Path(state["artifacts"]["term_locks"][-1]["path"]).read_text(encoding="utf-8"))
        self.assertEqual(locks["text_sha256"], runtime.sha256_path(Path(state["artifacts"]["baseline_content"][-1]["path"])))
        self.assertEqual(locks["locks"][0]["item_id"], "p1")

    def test_small_word_count_margin_is_minor_evidence(self) -> None:
        self.request.write_text("Отредактируй текст, максимум 100 слов.", encoding="utf-8")
        baseline = self.workspace / "short-baseline.md"
        baseline.write_text("Исходный текст " * 60, encoding="utf-8")
        run_root = self.init_run(baseline=baseline)
        plan = {
            "schema_version": 1,
            "route_id": "word-margin",
            "goal": "Edit within a practical word margin",
            "nodes": [{
                "id": "edit",
                "module": "editor",
                "depends_on": [],
                "input_types": ["user_request", "baseline_content"],
                "objective": "Edit the baseline",
            }],
        }
        plan_path = self.workspace / "word-margin.json"
        plan_path.write_text(json.dumps(plan), encoding="utf-8")
        self.cli(
            "plan-custom", "--run-root", str(run_root), "--plan", str(plan_path),
            "--reason", "word margin test",
        )
        prepared = self.cli("prepare", "--run-root", str(run_root), "--node", "edit")
        self.cli(
            "mark-spawned", "--run-root", str(run_root), "--node", "edit",
            "--agent-id", "/root/edit_a1",
        )
        text = "# Текст\n\n" + " ".join(["слово"] * 101) + "."
        Path(prepared["expected_output"]).write_text(text, encoding="utf-8")
        completed = self.cli("complete", "--run-root", str(run_root), "--node", "edit")
        finding = next(
            row for row in completed["checkpoint_observation"]["findings"]
            if row["id"].endswith("word-count-max")
        )
        self.assertEqual(finding["severity"], "minor")

    def test_source_views_separate_semantic_project_and_research_inputs(self) -> None:
        workbook = self.workspace / "task-report.xlsx"
        make_minimal_xlsx(workbook)
        brief = self.workspace / "project-brief.md"
        brief.write_text("Project facts and style.", encoding="utf-8")
        notes = self.workspace / "existing-page.md"
        notes.write_text("Existing page baseline.", encoding="utf-8")
        result = self.cli(
            "init", "--workspace", str(self.workspace), "--request", str(self.request),
            "--run-id", "source-views", "--source", str(workbook),
            "--source", str(brief), "--source", str(notes),
        )
        root = Path(result["run_root"])

        def names(filename: str) -> set[str]:
            value = json.loads((root / "inputs" / filename).read_text(encoding="utf-8"))
            return {Path(row["original_path"]).name for row in value["sources"]}

        self.assertEqual(names("project-source-bundle.json"), {"project-brief.md"})
        self.assertEqual(names("semantic-source-bundle.json"), {"task-report.xlsx", "existing-page.md"})
        self.assertEqual(names("research-source-bundle.json"), {"existing-page.md"})

    def test_equivalent_contract_shapes_are_normalized_without_repair(self) -> None:
        run_root = self.init_run()
        self.cli("plan-template", "--run-root", str(run_root), "--route", "partial-architecture")
        self.complete_json_node(run_root, "semantic", {
            "artifact_type": "semantic_brief",
            "schema_version": 1,
            "summary": "One accepted concept.",
            "concepts": [{
                "id": "seo", "decision": "accept_core",
                "phrases": [{"item_id": "p1", "text": "поисковая оптимизация"}],
            }],
        })
        prepared = self.cli("prepare", "--run-root", str(run_root), "--node", "architecture")
        self.cli(
            "mark-spawned", "--run-root", str(run_root), "--node", "architecture",
            "--agent-id", f"/root/{prepared['spawn_agent_call']['arguments']['task_name']}",
        )
        Path(prepared["expected_output"]).write_text(json.dumps({
            "artifact_type": "content_blueprint",
            "schema_version": 1,
            "summary": "Object-form concept coverage.",
            "title": "Понятная оптимизация",
            "blocks": [
                {"id": "intro", "heading": "Задача страницы", "reader_job": "Goal"},
                {"id": "body", "heading": "Порядок работы", "reader_job": "Method"},
            ],
            "concept_coverage": {
                "seo": {
                    "primary_block_ids": ["body"],
                    "secondary_block_ids": ["intro"],
                },
            },
        }, ensure_ascii=False), encoding="utf-8")
        completed = self.cli("complete", "--run-root", str(run_root), "--node", "architecture")
        self.assertEqual(completed["normalizations"][0]["field"], "concept_coverage")
        stored = json.loads(Path(completed["completed"]["artifact_path"]).read_text(encoding="utf-8"))
        self.assertIsInstance(stored["concept_coverage"], list)
        self.assertEqual(stored["h1"], "Понятная оптимизация")
        self.assertEqual(stored["concept_coverage"][0]["primary_block_ids"], ["body"])
        self.assertEqual(stored["concept_coverage"][0]["secondary_block_ids"], ["intro"])
        checked = self.cli(
            "checkpoint", "--run-root", str(run_root), "--node", "architecture",
            "--director-decision", "accept", "--reason", "Meaning and coverage are complete.",
        )
        self.assertEqual(checked["checkpoint"]["scanner_status"], "clear")

        review = self.cli("prepare", "--run-root", str(run_root), "--node", "architecture-review")
        self.cli(
            "mark-spawned", "--run-root", str(run_root), "--node", "architecture-review",
            "--agent-id", f"/root/{review['spawn_agent_call']['arguments']['task_name']}",
        )
        Path(review["expected_output"]).write_text(json.dumps({
            "artifact_type": "architecture_review",
            "schema_version": 1,
            "summary": "Positive review with an equivalent verdict.",
            "verdict": "pass_with_minor_issue",
            "h2_pair_review": {
                "pairs": [{"block_a": "intro", "block_b": "body", "decision": "distinct"}],
                "conflicting_pairs": [],
            },
            "issues": [],
        }), encoding="utf-8")
        completed_review = self.cli(
            "complete", "--run-root", str(run_root), "--node", "architecture-review",
        )
        self.assertEqual(completed_review["normalizations"][0]["canonical"], "pass_with_warnings")
        stored_review = json.loads(
            Path(completed_review["completed"]["artifact_path"]).read_text(encoding="utf-8")
        )
        self.assertEqual(stored_review["verdict"], "pass_with_warnings")
        checked_review = self.cli(
            "checkpoint", "--run-root", str(run_root), "--node", "architecture-review",
            "--director-decision", "accept_with_limits", "--reason", "No H2 pair conflicts.",
        )
        self.assertEqual(checked_review["checkpoint"]["scanner_status"], "clear")

    def test_registered_artifact_mutation_blocks_downstream_work(self) -> None:
        run_root = self.init_run()
        self.cli("plan-template", "--run-root", str(run_root), "--route", "partial-architecture")
        self.complete_json_node(run_root, "semantic", {
            "artifact_type": "semantic_brief",
            "schema_version": 1,
            "summary": "Accepted semantics.",
            "concepts": [],
        })
        state = json.loads((run_root / "state.json").read_text(encoding="utf-8"))
        semantic_path = Path(state["artifacts"]["semantic_brief"][-1]["path"])
        semantic_path.write_text("{}\n", encoding="utf-8")
        status = self.cli("status", "--run-root", str(run_root))
        self.assertEqual(status["artifact_integrity"]["status"], "mismatch")
        blocked = self.cli(
            "prepare", "--run-root", str(run_root), "--node", "architecture", expected=2,
        )
        self.assertIn("integrity mismatch", blocked["error"])

    def test_default_routes_use_one_final_reviewer_and_explicit_inputs(self) -> None:
        routes = runtime.load_routes()
        for route_id in ("article", "article-project", "landing", "rating", "optimize", "bar", "bar-optimize"):
            nodes = routes[route_id]["nodes"]
            self.assertEqual(
                sum(node["module"] == "publication-reviewer" for node in nodes), 1,
                route_id,
            )
            self.assertEqual(
                sum(node["module"] == "blueprint-reviewer" for node in nodes), 1,
                route_id,
            )
            self.assertFalse(any(node["module"] == "semantic-auditor" for node in nodes), route_id)
            self.assertTrue(all("input_types" in node for node in nodes), route_id)
            edit = next(node for node in nodes if node["module"] == "editor")
            self.assertFalse(
                {"quality_review", "lexical_scan", "language_scan"}
                & set(edit["input_types"]),
                route_id,
            )
        rating_ids = [node["id"] for node in routes["rating"]["nodes"]]
        self.assertLess(rating_ids.index("candidate-research"), rating_ids.index("architecture"))
        architecture = next(
            node for node in routes["rating"]["nodes"] if node["id"] == "architecture"
        )
        self.assertIn("candidate-research", architecture["depends_on"])
        for route_id in ("bar", "bar-optimize"):
            semantic = next(
                node for node in routes[route_id]["nodes"]
                if node["module"] == "semantic-interpreter"
            )
            self.assertEqual(semantic["depends_on"], [], route_id)
            self.assertIn("semantic_source_bundle", semantic["input_types"], route_id)

    def test_numeric_rating_requires_reproducible_scorecards_before_writing(self) -> None:
        run_root = self.init_run()
        self.cli("plan-template", "--run-root", str(run_root), "--route", "rating")
        self.complete_json_node(run_root, "semantic", {
            "artifact_type": "semantic_brief",
            "schema_version": 1,
            "summary": "Rating intent and one concept.",
            "concepts": [{"id": "rating", "decision": "accept_core", "phrases": []}],
        })
        prepared = self.cli("prepare", "--run-root", str(run_root), "--node", "candidate-research")
        self.cli(
            "mark-spawned", "--run-root", str(run_root), "--node", "candidate-research",
            "--agent-id", "/root/candidate_research_a1",
        )
        Path(prepared["expected_output"]).write_text(json.dumps({
            "artifact_type": "evidence_pack",
            "schema_version": 1,
            "summary": "Candidates exist but score arithmetic is not reproducible.",
            "candidate_discovery": {
                "inclusion_criteria": ["Current product"],
                "considered_candidates": ["A"],
                "included_candidates": ["A"],
            },
            "rating_methodology": {
                "criteria": [{"id": "quality", "weight": 100, "scoring": "zero to five"}],
                "formula": "Normalize to 100",
            },
            "block_coverage": [],
            "sources": [],
            "claims": [],
            "project_evidence": [],
            "unresolved_needs": [],
            "issues": [],
        }), encoding="utf-8")
        completed = self.cli(
            "complete", "--run-root", str(run_root), "--node", "candidate-research",
        )
        finding_ids = {
            row["id"] for row in completed["checkpoint_observation"]["findings"]
        }
        self.assertIn("checkpoint-candidate-research-rating-scoring-contract", finding_ids)

    def test_dependency_cannot_bypass_pending_director_checkpoint(self) -> None:
        run_root = self.init_run()
        self.cli("plan-template", "--run-root", str(run_root), "--route", "partial-architecture")
        prepared = self.cli("prepare", "--run-root", str(run_root), "--node", "semantic")
        self.cli(
            "mark-spawned", "--run-root", str(run_root), "--node", "semantic",
            "--agent-id", f"/root/{prepared['spawn_agent_call']['arguments']['task_name']}",
        )
        Path(prepared["expected_output"]).write_text(json.dumps({
            "artifact_type": "semantic_brief",
            "schema_version": 1,
            "summary": "One accepted concept.",
            "concepts": [{
                "id": "seo",
                "decision": "accept_core",
                "phrases": [{"item_id": "p1", "text": "поисковая оптимизация"}],
            }],
        }, ensure_ascii=False), encoding="utf-8")
        completed = self.cli("complete", "--run-root", str(run_root), "--node", "semantic")
        self.assertEqual(completed["ready_nodes"], [])
        rejected = self.cli(
            "prepare", "--run-root", str(run_root), "--node", "architecture", expected=2,
        )
        self.assertIn("dependencies are incomplete", rejected["error"])
        accepted = self.cli(
            "checkpoint", "--run-root", str(run_root), "--node", "semantic",
            "--director-decision", "accept", "--reason", "Semantic result is complete.",
        )
        self.assertEqual(accepted["ready_nodes"], ["architecture"])

    def test_xlsx_semantic_checkpoint_requires_full_tz_classification(self) -> None:
        workbook = self.workspace / "task-report.xlsx"
        make_minimal_xlsx(workbook)
        run_root = self.init_run(workbook)
        self.cli("plan-template", "--run-root", str(run_root), "--route", "partial-architecture")
        result = self.complete_json_node(run_root, "semantic", {
            "artifact_type": "semantic_brief",
            "schema_version": 1,
            "summary": "Phrase accepted but inventory omitted.",
            "concepts": [{
                "id": "seo",
                "decision": "accept_core",
                "phrases": [{"item_id": "p1", "text": "поисковая оптимизация"}],
            }],
        })
        self.assertEqual(result["checkpoint"]["scanner_status"], "findings")
        self.assertEqual(result["checkpoint"]["checkpoint_status"], "accepted")
        self.assertIn("checkpoint-semantic-tz-classification", result["checkpoint"]["finding_ids"])
        self.assertEqual(result["ready_nodes"], ["architecture"])

    def test_project_brief_is_not_misclassified_as_seo_tz(self) -> None:
        brief = self.workspace / "project-brief.md"
        brief.write_text("Факты и стиль проекта.", encoding="utf-8")
        run_root = self.init_run(brief)
        self.cli("plan-template", "--run-root", str(run_root), "--route", "partial-architecture")
        result = self.complete_json_node(run_root, "semantic", {
            "artifact_type": "semantic_brief",
            "schema_version": 1,
            "summary": "User intent interpreted without an SEO workbook.",
            "concepts": [{
                "id": "intent",
                "decision": "accept_core",
                "phrases": [{"item_id": "p1", "text": "полезный материал"}],
            }],
        })
        self.assertEqual(result["checkpoint"]["scanner_status"], "clear")

    def test_custom_plan_cycle_is_rejected(self) -> None:
        run_root = self.init_run()
        plan = {
            "schema_version": 1,
            "route_id": "cycle",
            "goal": "Invalid cycle",
            "nodes": [
                {"id": "a-node", "module": "semantic-interpreter", "depends_on": ["b-node"], "objective": "A"},
                {"id": "b-node", "module": "content-architect", "depends_on": ["a-node"], "objective": "B"},
            ],
        }
        plan_path = self.workspace / "cycle.json"
        plan_path.write_text(json.dumps(plan), encoding="utf-8")
        result = self.cli(
            "plan-custom", "--run-root", str(run_root), "--plan", str(plan_path),
            "--reason", "test", expected=2,
        )
        self.assertIn("cycle detected", result["error"])

    def test_replan_changes_future_work_but_preserves_execution_ledger(self) -> None:
        run_root = self.init_run()
        self.cli("plan-template", "--run-root", str(run_root), "--route", "partial-architecture")
        self.complete_json_node(run_root, "semantic", {
            "artifact_type": "semantic_brief",
            "schema_version": 1,
            "summary": "Completed semantic work.",
            "concepts": [],
        })
        plan = {
            "schema_version": 1,
            "route_id": "custom-project-step",
            "goal": "Run a separate requested project-context step.",
            "nodes": [{
                "id": "project-only",
                "module": "project-context",
                "depends_on": [],
                "input_types": ["user_request", "project_source_bundle"],
                "objective": "Return project context only.",
            }],
        }
        plan_path = self.workspace / "project-only.json"
        plan_path.write_text(json.dumps(plan), encoding="utf-8")
        result = self.cli(
            "plan-custom", "--run-root", str(run_root), "--plan", str(plan_path),
            "--reason", "User requested another standalone step.",
        )
        self.assertEqual([row["id"] for row in result["nodes"]], ["project-only"])
        state = json.loads((run_root / "state.json").read_text(encoding="utf-8"))
        self.assertEqual(state["nodes"]["semantic"]["status"], "pass")
        self.assertEqual(len(state["plan_history"]), 2)

        invalid = {**plan, "nodes": [{
            "id": "semantic",
            "module": "project-context",
            "depends_on": [],
            "input_types": ["user_request", "project_source_bundle"],
            "objective": "Illegally replace a completed node under the same ID.",
        }]}
        invalid_path = self.workspace / "invalid-replacement.json"
        invalid_path.write_text(json.dumps(invalid), encoding="utf-8")
        rejected = self.cli(
            "plan-custom", "--run-root", str(run_root), "--plan", str(invalid_path),
            "--reason", "Invalid replacement", expected=2,
        )
        self.assertIn("cannot change the module of started node", rejected["error"])

    def test_reviewer_finding_routes_repair_to_artifact_owner_without_duplicates(self) -> None:
        run_root = self.init_run()
        self.cli("plan-template", "--run-root", str(run_root), "--route", "partial-architecture")
        self.complete_partial_semantic_and_architecture(run_root)
        result = self.complete_json_node(run_root, "architecture-review", {
            "artifact_type": "architecture_review",
            "schema_version": 1,
            "summary": "One real overlap.",
            "verdict": "repair",
            "h2_pair_review": {
                "pairs": [{"block_a": "intro", "block_b": "body", "decision": "merge"}],
                "conflicting_pairs": [{"block_a": "intro", "block_b": "body"}],
            },
            "issues": [{
                "id": "overlap-1",
                "severity": "major",
                "repair_scope": "Clarify the boundary of the two blocks.",
                "acceptance_criterion": "The reader jobs are distinct.",
            }],
        }, checkpoint_decision="repair")
        self.assertEqual(result["checkpoint"]["artifact_issue_ids"], ["overlap-1"])
        self.assertEqual(result["checkpoint"]["finding_ids"], [])
        self.assertEqual(result["repair_options"][0]["owner_node"], "architecture")
        state = json.loads((run_root / "state.json").read_text(encoding="utf-8"))
        open_issues = [row for row in state["issues"].values() if row["status"] == "open"]
        self.assertEqual([row["id"] for row in open_issues], ["overlap-1"])
        repair = self.cli(
            "prepare", "--run-root", str(run_root), "--node", "architecture",
            "--repair-issue", "overlap-1",
        )
        invocation = json.loads(
            Path(repair["spawn_agent_call"]["arguments"]["message"].split("`")[1])
            .read_text(encoding="utf-8")
        )
        self.assertIn("repair_baseline", invocation["input_artifacts"])
        self.assertEqual(invocation["repair_intent"]["quality_metrics"], ["architecture_quality"])

    def test_accepting_a_finding_does_not_authorize_repair(self) -> None:
        run_root = self.init_run()
        self.cli("plan-template", "--run-root", str(run_root), "--route", "partial-architecture")
        self.complete_partial_semantic_and_architecture(run_root)
        result = self.complete_json_node(run_root, "architecture-review", {
            "artifact_type": "architecture_review",
            "schema_version": 1,
            "summary": "One accepted limitation.",
            "verdict": "repair",
            "h2_pair_review": {
                "pairs": [{"block_a": "intro", "block_b": "body", "decision": "merge"}],
                "conflicting_pairs": [{"block_a": "intro", "block_b": "body"}],
            },
            "issues": [{
                "id": "accepted-limit",
                "severity": "major",
                "repair_scope": "Clarify one boundary.",
            }],
        })
        self.assertEqual(result["repair_options"], [])
        rejected = self.cli(
            "prepare", "--run-root", str(run_root), "--node", "architecture",
            "--repair-issue", "accepted-limit", expected=2,
        )
        self.assertIn("not authorized", rejected["error"])

    def test_same_reviewer_cannot_be_reintroduced_for_unchanged_inputs(self) -> None:
        run_root = self.init_run()
        self.cli("plan-template", "--run-root", str(run_root), "--route", "partial-architecture")
        self.complete_partial_semantic_and_architecture(run_root)
        first_plan = {
            "schema_version": 1,
            "route_id": "double-review",
            "goal": "Prove duplicate review rejection.",
            "nodes": [
                *runtime.current_plan(runtime.load_state(run_root))["nodes"][:2],
                {
                    "id": "review-one", "module": "blueprint-reviewer",
                    "depends_on": ["architecture"],
                    "input_types": ["user_request", "semantic_brief", "content_blueprint"],
                    "objective": "Review the architecture.",
                },
                {
                    "id": "review-two", "module": "blueprint-reviewer",
                    "depends_on": ["architecture"],
                    "input_types": ["user_request", "semantic_brief", "content_blueprint"],
                    "objective": "Review the architecture.",
                },
            ],
        }
        plan_path = self.workspace / "double-review.json"
        plan_path.write_text(json.dumps(first_plan), encoding="utf-8")
        self.cli(
            "plan-custom", "--run-root", str(run_root), "--plan", str(plan_path),
            "--reason", "Duplicate reviewer regression test.",
        )
        self.complete_json_node(run_root, "review-one", {
            "artifact_type": "architecture_review",
            "schema_version": 1,
            "summary": "All pairs are distinct.",
            "verdict": "pass",
            "h2_pair_review": {
                "pairs": [{"block_a": "intro", "block_b": "body", "decision": "distinct"}],
                "conflicting_pairs": [],
            },
            "issues": [],
        })
        rejected = self.cli(
            "prepare", "--run-root", str(run_root), "--node", "review-two", expected=2,
        )
        self.assertIn("already evaluated this exact artifact set", rejected["error"])

    def test_partial_route_completes_and_delivers(self) -> None:
        run_root = self.init_run()
        status = self.cli("plan-template", "--run-root", str(run_root), "--route", "partial-architecture")
        self.assertEqual(status["ready_nodes"], ["semantic"])
        self.complete_json_node(run_root, "semantic", {
            "artifact_type": "semantic_brief",
            "schema_version": 1,
            "summary": "One accepted concept.",
            "concepts": [{
                "id": "search-optimization",
                "decision": "accept_core",
                "phrases": [{"item_id": "p1", "text": "поисковая оптимизация"}],
            }],
        })
        self.complete_json_node(run_root, "architecture", {
            "artifact_type": "content_blueprint",
            "schema_version": 1,
            "summary": "Two-block architecture.",
            "title": "Понятная оптимизация",
            "blocks": [
                {"id": "intro", "heading": "Задача страницы", "reader_job": "Understand the goal."},
                {"id": "process", "heading": "Порядок работы", "reader_job": "Understand the process."},
            ],
            "concept_coverage": [{"concept_id": "search-optimization", "primary_block_ids": ["process"]}],
        })
        result = self.complete_json_node(run_root, "architecture-review", {
            "artifact_type": "architecture_review",
            "schema_version": 1,
            "summary": "Every pair is distinct.",
            "verdict": "pass",
            "h2_pair_review": {
                "block_count": 2,
                "expected_pair_count": 1,
                "pairs": [{"block_a": "intro", "block_b": "process", "decision": "distinct", "reason": "Different jobs."}],
                "conflicting_pairs": [],
            },
        })
        self.assertEqual(result["ready_nodes"], [])
        finalization = result["finalization"]
        self.assertEqual(finalization["final_artifact_type"], "content_blueprint")
        self.assertIn(
            "--final-artifact-type content_blueprint",
            finalization["commands"]["requested_deliverable_ready"],
        )
        self.assertEqual(finalization["action"], "finish_requested_operation")
        self.assertNotIn("--scorecard", finalization["commands"]["requested_deliverable_ready"])
        self.assertEqual(
            finalization["issue_decision_contract"]["allowed"],
            ["resolve", "downgrade_minor", "downgrade_note", "retain"],
        )
        report = self.cli(
            "finish", "--run-root", str(run_root),
            "--final-artifact-type", "content_blueprint",
            "--scorecard", str(self.scorecard_path("requested_deliverable_ready")),
            "--decision", "requested_deliverable_ready",
        )
        self.assertEqual(report["decision"], "requested_deliverable_ready")
        self.assertTrue(Path(report["final_artifact"]["path"]).is_file())
        presentation = Path(report["presentation_artifact"]["path"])
        self.assertTrue(presentation.is_file())
        self.assertTrue(presentation.read_text(encoding="utf-8").startswith("# Понятная оптимизация\n"))
        self.assertNotIn("## H1", presentation.read_text(encoding="utf-8"))
        manifest = runtime.read_json(run_root/'outputs/delivery-manifest.json')
        presentation_ref = next(row for row in manifest['companion_artifacts'] if row['path'] == str(presentation))
        self.assertEqual(presentation_ref['sha256'], runtime.sha256_path(presentation))
        final_scorecard = json.loads(
            Path(report["quality_scorecard"]["path"]).read_text(encoding="utf-8")
        )
        criteria = {row["id"]: row for row in final_scorecard["criteria"]}
        self.assertEqual(criteria["opening_quality"]["status"], "not_applicable")
        self.assertTrue(criteria["punctuation_profile"]["applicable"])
        self.assertTrue(criteria["architecture_quality"]["applicable"])

    def test_best_effort_returns_material_without_forcing_another_loop(self) -> None:
        run_root = self.init_run()
        self.cli("plan-template", "--run-root", str(run_root), "--route", "partial-architecture")
        self.complete_json_node(run_root, "semantic", {
            "artifact_type": "semantic_brief",
            "schema_version": 1,
            "summary": "Usable partial semantic result.",
            "concepts": [],
        })
        blocked = self.cli(
            "finish", "--run-root", str(run_root),
            "--final-artifact-type", "semantic_brief",
            "--scorecard", str(self.scorecard_path()),
            "--decision", "publication_ready", expected=2,
        )
        self.assertIn("incomplete nodes", blocked["error"])

        scorecard = self.scorecard_path("best_effort_not_ready")
        value = json.loads(scorecard.read_text(encoding="utf-8"))
        value["criteria"]["architecture_quality"].update({
            "score": 0,
            "target": 90,
            "status": "not_achieved",
            "remaining": "Architecture was not requested from another model after stopping.",
        })
        scorecard.write_text(json.dumps(value), encoding="utf-8")
        report = self.cli(
            "finish", "--run-root", str(run_root),
            "--final-artifact-type", "semantic_brief",
            "--scorecard", str(scorecard),
            "--decision", "best_effort_not_ready",
        )
        self.assertEqual(report["decision"], "best_effort_not_ready")
        self.assertIn("architecture", report["incomplete_nodes"])
        self.assertTrue(Path(report["final_artifact"]["path"]).is_file())

    def test_scorecard_cannot_claim_achievement_below_its_target(self) -> None:
        path = self.scorecard_path("publication_ready_with_limits")
        value = json.loads(path.read_text(encoding="utf-8"))
        value["criteria"]["writing_quality"].update({
            "score": 80,
            "target": 90,
            "status": "achieved",
        })
        path.write_text(json.dumps(value), encoding="utf-8")
        with self.assertRaisesRegex(
            runtime.RuntimeErrorWithCode,
            "status contradicts score and target",
        ):
            runtime.validate_scorecard(path, "publication_ready_with_limits")

    def test_unfinished_scorecard_template_is_rejected(self) -> None:
        with self.assertRaisesRegex(
            runtime.RuntimeErrorWithCode,
            "template must be completed",
        ):
            runtime.validate_scorecard(
                PLUGIN_ROOT / "references" / "quality-scorecard-template.json",
                "publication_ready_with_limits",
                "edited_content",
            )

    def test_phrase_export_projection_preserves_phrase_and_stable_item_id(self) -> None:
        output = self.workspace / "projection.json"
        runtime.build_xlsx_semantic_projection({
            "source_path": "/tmp/source.xlsx",
            "source_sha256": "a" * 64,
            "seo_tz_format": "phrase_export",
            "sheets": [{
                "name": "Рекомендованные фразы",
                "role": "phrase_inventory",
                "rows": [
                    ["phrase", "final_score", "ignored"],
                    ["geo аналитика", "100", "x"],
                ],
            }],
        }, output)
        projection = json.loads(output.read_text(encoding="utf-8"))
        sheet = projection["sheets"][0]
        self.assertEqual(sheet["columns"], ["item_id", "phrase", "final_score"])
        self.assertEqual(
            sheet["rows"][0],
            ["sheet-01-row-000001", "geo аналитика", "100"],
        )

    def test_blueprint_renderer_formats_structured_scale_as_markdown(self) -> None:
        rendered = runtime.render_blueprint_markdown({
            "title": "Понятная структура",
            "blocks": [{
                "id": "body",
                "heading": "Основной раздел",
                "heading_level": 2,
                "reader_job": "Решить задачу читателя.",
                "expected_scale": {"body_words": 120, "format": "чеклист"},
            }],
        })
        self.assertIn("Объём блока: 120 слов, формат: чеклист", rendered)
        self.assertNotIn("{'body_words'", rendered)

    def test_research_checkpoint_requires_traceable_claim_excerpt(self) -> None:
        evidence_path = self.workspace / "evidence.json"
        evidence_path.write_text(json.dumps({
            "artifact_type": "evidence_pack",
            "schema_version": 1,
            "summary": "One sourced claim.",
            "sources": [{"id": "source-1", "url": "https://example.com"}],
            "claims": [{
                "id": "claim-1",
                "claim": "A current factual statement.",
                "source_refs": ["source-1"],
            }],
        }), encoding="utf-8")
        state = {
            "current_plan": {"route_id": "article"},
            "nodes": {"research": {"artifact_ref": runtime.artifact_record(
                "evidence_pack", evidence_path, producer="research", summary="Evidence"
            )}},
            "artifacts": {"evidence_pack": [runtime.artifact_record(
                "evidence_pack", evidence_path, producer="research", summary="Evidence"
            )]},
        }
        findings, metrics = runtime._checkpoint_findings(
            self.workspace,
            state,
            "research",
            runtime.load_modules()["researcher"],
        )
        self.assertIn(
            "checkpoint-research-research-claim-evidence",
            {row["id"] for row in findings},
        )
        self.assertEqual(metrics["supported_claim_count"], 0)

    def test_publication_review_must_close_only_machine_residuals_by_item_id(self) -> None:
        content_path = self.workspace / "edited.md"
        content_path.write_text(self.natural_text(), encoding="utf-8")
        lexical_path = self.workspace / "lexical.json"
        lexical_path.write_text(json.dumps({
            "artifact_type": "lexical_scan",
            "rows": [
                {"item_id": "p1", "concept_id": "seo", "text": "поисковая оптимизация", "covered": True},
                {"item_id": "p2", "concept_id": "seo", "text": "работа с сайтом", "covered": False},
            ],
        }), encoding="utf-8")
        review_path = self.workspace / "review.json"
        review = {
            "artifact_type": "quality_review",
            "schema_version": 1,
            "summary": "Aggregate review without residual rows.",
            "reviewed_content_sha256": runtime.sha256_path(content_path),
            "verdict": "pass",
            "semantic_coverage": {"status": "complete", "residual_reviews": []},
            "issues": [],
        }
        review_path.write_text(json.dumps(review), encoding="utf-8")
        content_record = runtime.artifact_record(
            "edited_content", content_path, producer="edit", summary="Edited content"
        )
        lexical_record = runtime.artifact_record(
            "lexical_scan", lexical_path, producer="runtime", summary="Lexical scan"
        )
        review_record = runtime.artifact_record(
            "quality_review", review_path, producer="review", summary="Review"
        )
        state = {
            "nodes": {"review": {"artifact_ref": review_record}},
            "artifacts": {
                "edited_content": [content_record],
                "lexical_scan": [lexical_record],
                "quality_review": [review_record],
            },
        }
        module = runtime.load_modules()["publication-reviewer"]
        findings, metrics = runtime._checkpoint_findings(
            self.workspace, state, "review", module
        )
        contract = next(
            row for row in findings
            if row["id"] == "checkpoint-review-semantic-residual-review-contract"
        )
        self.assertEqual(contract["repair_owner_node"], "review")
        self.assertEqual(metrics["semantic_residual_count"], 1)

        review["semantic_coverage"]["residual_reviews"] = [{
            "item_id": "p2",
            "concept_id": "seo",
            "text": "работа с сайтом",
            "verdict": "covered_by_meaning",
            "evidence": "The same reader meaning is explicit in the second paragraph.",
        }]
        review_path.write_text(json.dumps(review), encoding="utf-8")
        state["nodes"]["review"]["artifact_ref"] = runtime.artifact_record(
            "quality_review", review_path, producer="review", summary="Review"
        )
        clean_findings, clean_metrics = runtime._checkpoint_findings(
            self.workspace, state, "review", module
        )
        self.assertNotIn(
            "checkpoint-review-semantic-residual-review-contract",
            {row["id"] for row in clean_findings},
        )
        self.assertEqual(clean_metrics["reviewed_semantic_residual_count"], 1)

    def test_director_can_downgrade_a_finding_without_repairing_content(self) -> None:
        run_root = self.init_run()
        self.cli("plan-template", "--run-root", str(run_root), "--route", "partial-architecture")
        self.complete_partial_semantic_and_architecture(run_root)
        reviewed = self.complete_json_node(run_root, "architecture-review", {
            "artifact_type": "architecture_review",
            "schema_version": 1,
            "summary": "One bounded concern for director judgment.",
            "verdict": "repair",
            "h2_pair_review": {
                "pairs": [{"block_a": "intro", "block_b": "body", "decision": "merge"}],
                "conflicting_pairs": [{"block_a": "intro", "block_b": "body"}],
            },
            "issues": [{
                "id": "bounded-overlap",
                "severity": "major",
                "repair_scope": "Clarify one block boundary.",
                "acceptance_criterion": "Reader jobs remain understandable.",
            }],
        })
        self.assertEqual(reviewed["checkpoint"]["checkpoint_status"], "accepted")
        decision = self.cli(
            "issue-decision", "--run-root", str(run_root),
            "--issue", "bounded-overlap", "--decision", "downgrade_minor",
            "--reason", "The overlap does not reduce usefulness enough to justify another model call.",
        )
        self.assertEqual(decision["issue"]["severity"], "minor")
        state = json.loads((run_root / "state.json").read_text(encoding="utf-8"))
        self.assertEqual(len(state["invocations"]), 3)

    def test_completed_node_cannot_repeat_without_issue(self) -> None:
        run_root = self.init_run()
        self.cli("plan-template", "--run-root", str(run_root), "--route", "partial-architecture")
        self.complete_json_node(run_root, "semantic", {
            "artifact_type": "semantic_brief",
            "schema_version": 1,
            "summary": "Accepted semantics.",
            "concepts": [],
        })
        result = self.cli(
            "prepare", "--run-root", str(run_root), "--node", "semantic", expected=2,
        )
        self.assertIn("requires --repair-issue", result["error"])

    def test_semantic_scan_matches_split_lemmas_and_detects_lock_loss(self) -> None:
        run_root = self.init_run()
        brief = self.workspace / "brief.json"
        brief.write_text(json.dumps({
            "artifact_type": "semantic_brief",
            "schema_version": 1,
            "summary": "Semantic brief",
            "concepts": [{
                "id": "seo",
                "decision": "keep",
                "phrases": [{"item_id": "p1", "text": "поисковая оптимизация"}],
            }],
        }, ensure_ascii=False), encoding="utf-8")
        text = self.workspace / "text.md"
        text.write_text("Поисковая работа над сайтом включает техническую оптимизацию.", encoding="utf-8")
        scan = runtime.semantic_scan(text, brief)
        self.assertTrue(scan["rows"][0]["covered"])
        self.assertEqual(scan["rows"][0]["match_method"], "sentence_lemma_unordered")

    def test_semantic_scan_accepts_contract_decision_prefixes(self) -> None:
        brief = {
            "concepts": [
                {"id": "core", "decision": "accept_core", "phrases": ["видимость сайта"]},
                {"id": "noise", "decision": "reject_noise", "phrases": ["лишняя фраза"]},
            ]
        }
        phrases = runtime.phrases_from_brief(brief)
        self.assertEqual([row["text"] for row in phrases], ["видимость сайта"])

    def test_semantic_details_are_externalized_without_losing_scan_terms(self) -> None:
        run_root = self.init_run()
        self.cli("plan-template", "--run-root", str(run_root), "--route", "partial-architecture")
        result = self.complete_json_node(run_root, "semantic", {
            "artifact_type": "semantic_brief",
            "schema_version": 1,
            "summary": "Compact semantic brief with a full evidence ledger.",
            "concepts": [{
                "id": "seo",
                "decision": "accept_core",
                "phrases": [{
                    "item_id": "p1",
                    "text": "поисковая оптимизация",
                    "source_row": 17,
                    "raw_metrics": {"score": 0.91},
                }],
            }],
            "excluded_items": [
                {"item_id": f"x{index}", "text": f"noise {index}", "reason": "noise"}
                for index in range(100)
            ],
            "tz_coverage": {"inventory": [{"item_id": f"r{index}"} for index in range(100)]},
        })
        state = json.loads((run_root / "state.json").read_text(encoding="utf-8"))
        brief_record = state["artifacts"]["semantic_brief"][-1]
        brief = json.loads(Path(brief_record["path"]).read_text(encoding="utf-8"))
        self.assertNotIn("inventory", brief["tz_coverage"])
        self.assertEqual(len(brief["excluded_items"]), 1)
        self.assertEqual(brief["concepts"][0]["phrases"][0], {
            "item_id": "p1", "text": "поисковая оптимизация",
        })
        self.assertTrue(Path(brief["item_ledger_ref"]["path"]).is_file())
        self.assertEqual(result["checkpoint"]["scanner_status"], "clear")

    def test_verdict_aliases_and_primary_block_normalization(self) -> None:
        for alias, expected in (
            ("publish_ready", "pass"),
            ("publication_ready", "pass"),
            ("accept_with_warning", "pass_with_warnings"),
        ):
            value, _ = runtime.normalize_json_artifact(
                {"verdict": alias}, "quality_review",
            )
            self.assertEqual(value["verdict"], expected)
        blueprint, _ = runtime.normalize_json_artifact({
            "title": "Главная тема",
            "blocks": [
                {"id": "hero", "heading": "Главная тема"},
                {"id": "a", "heading": "Первый раздел"},
                {"id": "b", "heading": "Второй раздел"},
            ],
            "concept_coverage": [{
                "concept_id": "c1", "primary_block_ids": ["a", "b"],
            }],
        }, "content_blueprint")
        self.assertEqual(runtime.blueprint_h2_block_ids(blueprint), ["a", "b"])
        self.assertEqual(blueprint["concept_coverage"][0]["primary_block_ids"], ["a"])
        self.assertEqual(blueprint["concept_coverage"][0]["secondary_block_ids"], ["b"])
        evidence, receipts = runtime.normalize_json_artifact({
            "candidate_discovery": {
                "considered": [{"name": "A"}],
                "included": ["A"],
            },
        }, "evidence_pack")
        self.assertEqual(evidence["candidate_discovery"]["considered_candidates"], [{"name": "A"}])
        self.assertEqual(evidence["candidate_discovery"]["included_candidates"], ["A"])
        self.assertEqual(len(receipts), 2)

    def test_complete_returns_checkpoint_preview_and_checkpoint_reuses_it(self) -> None:
        run_root = self.init_run()
        self.cli("plan-template", "--run-root", str(run_root), "--route", "partial-architecture")
        prepared = self.cli("prepare", "--run-root", str(run_root), "--node", "semantic")
        self.cli(
            "mark-spawned", "--run-root", str(run_root), "--node", "semantic",
            "--agent-id", "/root/semantic_a1",
        )
        Path(prepared["expected_output"]).write_text(json.dumps({
            "artifact_type": "semantic_brief",
            "schema_version": 1,
            "summary": "One accepted concept.",
            "concepts": [{"id": "seo", "decision": "accept_core", "phrases": []}],
        }), encoding="utf-8")
        completed = self.cli("complete", "--run-root", str(run_root), "--node", "semantic")
        observation = completed["checkpoint_observation"]
        self.assertEqual(observation["artifact_digest"]["accepted_concept_count"], 1)
        self.assertEqual(observation["scanner_status"], "clear")
        result = self.cli(
            "checkpoint", "--run-root", str(run_root), "--node", "semantic",
            "--director-decision", "accept", "--reason", "The concept is classified.",
        )
        self.assertTrue(result["checkpoint"]["preview_reused"])
        self.assertEqual(result["ready_nodes"], ["architecture"])

    def test_semantic_repair_invalidates_all_completed_descendants(self) -> None:
        run_root = self.init_run()
        self.cli("plan-template", "--run-root", str(run_root), "--route", "partial-architecture")
        self.complete_partial_semantic_and_architecture(run_root)
        self.complete_json_node(run_root, "architecture-review", {
            "artifact_type": "architecture_review",
            "schema_version": 1,
            "summary": "Every pair is distinct.",
            "verdict": "pass",
            "h2_pair_review": {
                "pairs": [{"block_a": "intro", "block_b": "body", "decision": "distinct"}],
                "conflicting_pairs": [],
            },
            "issues": [],
        })
        decision = self.cli(
            "checkpoint", "--run-root", str(run_root), "--node", "semantic",
            "--director-decision", "repair", "--reason", "One concept label is unclear.",
        )
        issue_id = decision["repair_options"][0]["issue_ids"][0]
        repair = self.cli(
            "prepare", "--run-root", str(run_root), "--node", "semantic",
            "--repair-issue", issue_id,
        )
        invocation = json.loads(Path(
            repair["spawn_agent_call"]["arguments"]["message"].split("`")[1]
        ).read_text(encoding="utf-8"))
        self.assertIn("repair_baseline", invocation["input_artifacts"])
        self.cli(
            "mark-spawned", "--run-root", str(run_root), "--node", "semantic",
            "--agent-id", "/root/semantic_a2",
        )
        Path(repair["expected_output"]).write_text(json.dumps({
            "artifact_type": "semantic_brief",
            "schema_version": 1,
            "summary": "Clarified concept label.",
            "concepts": [{"id": "seo", "decision": "accept_core", "phrases": []}],
        }), encoding="utf-8")
        completed = self.cli(
            "complete", "--run-root", str(run_root), "--node", "semantic",
            "--resolved-issue", issue_id,
        )
        self.assertEqual(completed["invalidated_nodes"], ["architecture", "architecture-review"])

    def test_h1_only_architecture_repair_reuses_accepted_h2_review(self) -> None:
        run_root = self.init_run()
        self.cli("plan-template", "--run-root", str(run_root), "--route", "partial-architecture")
        self.complete_partial_semantic_and_architecture(run_root)
        self.complete_json_node(run_root, "architecture-review", {
            "artifact_type": "architecture_review",
            "schema_version": 1,
            "summary": "Every H2 pair is distinct.",
            "verdict": "pass",
            "h2_pair_review": {
                "pairs": [{"block_a": "intro", "block_b": "body", "decision": "distinct"}],
                "conflicting_pairs": [],
            },
            "issues": [],
        })
        decision = self.cli(
            "checkpoint", "--run-root", str(run_root), "--node", "architecture",
            "--director-decision", "repair", "--reason", "Use a more precise on-page H1.",
        )
        issue_id = decision["repair_options"][0]["issue_ids"][0]
        prepared = self.cli(
            "prepare", "--run-root", str(run_root), "--node", "architecture",
            "--repair-issue", issue_id,
        )
        self.cli(
            "mark-spawned", "--run-root", str(run_root), "--node", "architecture",
            "--agent-id", "/root/architecture_a2",
        )
        state = json.loads((run_root / "state.json").read_text(encoding="utf-8"))
        previous = json.loads(Path(state["nodes"]["architecture"]["artifact_ref"]["path"]).read_text(encoding="utf-8"))
        previous["h1"] = "Как работает понятная оптимизация"
        Path(prepared["expected_output"]).write_text(
            json.dumps(previous, ensure_ascii=False), encoding="utf-8",
        )
        completed = self.cli(
            "complete", "--run-root", str(run_root), "--node", "architecture",
            "--resolved-issue", issue_id,
        )
        self.assertEqual(completed["invalidated_nodes"], [])
        self.assertEqual(completed["reused_review_nodes"], ["architecture-review"])
        current = json.loads((run_root / "state.json").read_text(encoding="utf-8"))
        self.assertEqual(current["nodes"]["architecture-review"]["status"], "pass")
        self.assertEqual(current["nodes"]["architecture-review"]["checkpoint_status"], "accepted")

    def test_parallel_issue_decisions_preserve_both_transactions(self) -> None:
        run_root = self.init_run()
        self.cli("plan-template", "--run-root", str(run_root), "--route", "partial-architecture")
        self.complete_partial_semantic_and_architecture(run_root)
        self.complete_json_node(run_root, "architecture-review", {
            "artifact_type": "architecture_review",
            "schema_version": 1,
            "summary": "Two independent minor limitations.",
            "verdict": "pass_with_warnings",
            "h2_pair_review": {
                "pairs": [{"block_a": "intro", "block_b": "body", "decision": "distinct"}],
                "conflicting_pairs": [],
            },
            "issues": [
                {"id": "parallel-a", "severity": "minor", "repair_scope": "none"},
                {"id": "parallel-b", "severity": "minor", "repair_scope": "none"},
            ],
        })
        processes = []
        for issue_id in ("parallel-a", "parallel-b"):
            processes.append(subprocess.Popen(
                [
                    sys.executable, str(RUNTIME_PATH), "issue-decision",
                    "--run-root", str(run_root), "--issue", issue_id,
                    "--decision", "resolve", "--reason", "Verified as non-actionable.",
                ],
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            ))
        for process in processes:
            stdout, stderr = process.communicate(timeout=10)
            self.assertEqual(process.returncode, 0, stdout + stderr)
        state = json.loads((run_root / "state.json").read_text(encoding="utf-8"))
        self.assertEqual(state["issues"]["parallel-a"]["status"], "resolved")
        self.assertEqual(state["issues"]["parallel-b"]["status"], "resolved")
        self.assertEqual(len(state["issue_decisions"]), 2)

    def test_global_repair_budget_stops_second_repair(self) -> None:
        source = self.workspace / "baseline.md"
        source.write_text(self.natural_text(), encoding="utf-8")
        result = self.cli(
            "init", "--workspace", str(self.workspace), "--request", str(self.request),
            "--run-id", "repair-run", "--baseline", str(source), "--max-repairs", "1",
        )
        run_root = Path(result["run_root"])
        plan = {
            "schema_version": 1,
            "route_id": "repair-budget",
            "goal": "Prove bounded repairs",
            "nodes": [
                {"id": "edit", "module": "editor", "depends_on": [], "objective": "Edit baseline"},
                {"id": "review-one", "module": "project-context", "depends_on": ["edit"], "objective": "First review"},
                {"id": "review-two", "module": "project-context", "depends_on": ["edit"], "objective": "Second independent review"},
            ],
        }
        plan_path = self.workspace / "repair-plan.json"
        plan_path.write_text(json.dumps(plan), encoding="utf-8")
        self.cli(
            "plan-custom", "--run-root", str(run_root), "--plan", str(plan_path),
            "--reason", "budget test",
        )

        prepared = self.cli("prepare", "--run-root", str(run_root), "--node", "edit")
        self.cli(
            "mark-spawned", "--run-root", str(run_root), "--node", "edit",
            "--agent-id", f"/root/{prepared['spawn_agent_call']['arguments']['task_name']}",
        )
        Path(prepared["expected_output"]).write_text(self.natural_text(), encoding="utf-8")
        self.cli("complete", "--run-root", str(run_root), "--node", "edit")
        self.cli(
            "checkpoint", "--run-root", str(run_root), "--node", "edit",
            "--director-decision", "accept", "--reason", "Editor fixture accepted.",
        )
        self.complete_json_node(run_root, "review-one", {
            "artifact_type": "project_context", "schema_version": 1,
            "summary": "One major issue.", "verdict": "repair",
            "issues": [{
                "id": "q1", "severity": "major", "repair_scope": "intro",
                "repair_owner_node": "edit",
            }],
        }, checkpoint_decision="repair")

        repair = self.cli(
            "prepare", "--run-root", str(run_root), "--node", "edit",
            "--repair-issue", "q1",
        )
        self.cli(
            "mark-spawned", "--run-root", str(run_root), "--node", "edit",
            "--agent-id", f"/root/{repair['spawn_agent_call']['arguments']['task_name']}",
        )
        Path(repair["expected_output"]).write_text(
            self.natural_text("\n\nПрактический вывод помогает применить рекомендации."),
            encoding="utf-8",
        )
        self.cli(
            "complete", "--run-root", str(run_root), "--node", "edit",
            "--resolved-issue", "q1",
        )
        self.cli(
            "checkpoint", "--run-root", str(run_root), "--node", "edit",
            "--director-decision", "accept", "--reason", "Repaired editor fixture accepted.",
        )
        self.complete_json_node(run_root, "review-two", {
            "artifact_type": "project_context", "schema_version": 1,
            "summary": "Another major issue.", "verdict": "repair",
            "issues": [{
                "id": "q2", "severity": "major", "repair_scope": "ending",
                "repair_owner_node": "edit",
            }],
        }, checkpoint_decision="repair")
        rejected = self.cli(
            "prepare", "--run-root", str(run_root), "--node", "edit",
            "--repair-issue", "q2", expected=2,
        )
        self.assertIn("global repair budget exhausted", rejected["error"])

    def test_prose_punctuation_frequency_requires_judgment_not_automatic_repair(self) -> None:
        overloaded = self.workspace / "overloaded.md"
        overloaded.write_text(
            "Первый тезис — это важный вывод. Второй тезис: это ещё один вывод. "
            "Третий тезис — это повторение конструкции.",
            encoding="utf-8",
        )
        scan = runtime.punctuation_scan(overloaded, "strict")
        self.assertEqual(scan["verdict"], "pass")
        self.assertTrue(scan["style_attention"])
        self.assertIn("advisory", scan["style_note"])
        self.assertIsNone(scan["repair_instruction"])

        natural = self.workspace / "natural.md"
        natural.write_text(
            "Сначала определите задачу пользователя. Затем соберите факты. "
            "После этого подготовьте ясный текст и проверьте выводы.",
            encoding="utf-8",
        )
        self.assertEqual(runtime.punctuation_scan(natural, "strict")["verdict"], "pass")

    def test_strict_heading_gate_catches_short_heading(self) -> None:
        text = self.workspace / "bad-heading.md"
        text.write_text(
            "# SEO: курс\n\nКороткий текст поясняет задачу читателя спокойно и последовательно.",
            encoding="utf-8",
        )
        scan = runtime.punctuation_scan(text, "strict")
        self.assertEqual(scan["verdict"], "repair")
        self.assertEqual(scan["metrics"]["strict_heading_violations"], 1)
        self.assertEqual(scan["heading_violations"][0]["heading"], "SEO: курс")

    def test_text_repair_invalidates_only_final_reviewer(self) -> None:
        run_root = self.init_run()
        self.cli("plan-template", "--run-root", str(run_root), "--route", "article")
        self.complete_json_node(run_root, "semantic", {
            "artifact_type": "semantic_brief",
            "schema_version": 1,
            "summary": "One accepted concept.",
            "concepts": [{
                "id": "seo",
                "decision": "accept_core",
                "phrases": [{"item_id": "p1", "text": "поисковая оптимизация"}],
            }],
        })
        self.complete_json_node(run_root, "architecture", {
            "artifact_type": "content_blueprint",
            "schema_version": 1,
            "summary": "Compact article structure.",
            "title": "Понятная оптимизация",
            "blocks": [
                {"id": "intro", "heading": "Задача страницы", "reader_job": "Understand the goal."},
                {"id": "body", "heading": "Порядок работы", "reader_job": "Understand the process."},
            ],
            "concept_coverage": [{"concept_id": "seo", "primary_block_ids": ["body"]}],
        })
        self.complete_json_node(run_root, "architecture-review", {
            "artifact_type": "architecture_review",
            "schema_version": 1,
            "summary": "Every pair is distinct.",
            "verdict": "pass",
            "h2_pair_review": {
                "block_count": 2,
                "expected_pair_count": 1,
                "pairs": [{"block_a": "intro", "block_b": "body", "decision": "distinct", "reason": "Different jobs."}],
                "conflicting_pairs": [],
            },
        })
        self.cli(
            "skip", "--run-root", str(run_root), "--node", "research",
            "--reason", "No fresh facts needed for runtime test",
        )
        draft_text = self.natural_text()
        prepared = self.cli("prepare", "--run-root", str(run_root), "--node", "draft")
        self.cli(
            "mark-spawned", "--run-root", str(run_root), "--node", "draft",
            "--agent-id", f"/root/{prepared['spawn_agent_call']['arguments']['task_name']}",
        )
        Path(prepared["expected_output"]).write_text(draft_text, encoding="utf-8")
        self.cli("complete", "--run-root", str(run_root), "--node", "draft")
        self.cli(
            "checkpoint", "--run-root", str(run_root), "--node", "draft",
            "--director-decision", "accept", "--reason", "Draft fixture accepted.",
        )

        edit = self.cli("prepare", "--run-root", str(run_root), "--node", "edit")
        self.cli(
            "mark-spawned", "--run-root", str(run_root), "--node", "edit",
            "--agent-id", f"/root/{edit['spawn_agent_call']['arguments']['task_name']}",
        )
        Path(edit["expected_output"]).write_text(draft_text, encoding="utf-8")
        completed_edit = self.cli("complete", "--run-root", str(run_root), "--node", "edit")
        edited_path = completed_edit["completed"]["artifact_path"]
        self.cli(
            "checkpoint", "--run-root", str(run_root), "--node", "edit",
            "--director-decision", "accept", "--reason", "Edited fixture accepted.",
        )
        reviewed_sha = runtime.sha256_path(Path(edited_path))
        self.complete_json_node(run_root, "publication-review", {
            "artifact_type": "quality_review",
            "schema_version": 1,
            "summary": "One bounded publication issue.",
            "reviewed_content_sha256": reviewed_sha,
            "verdict": "repair",
            "issues": [{"id": "q-local", "severity": "major", "repair_scope": "intro"}],
        }, checkpoint_decision="repair")

        repair = self.cli(
            "prepare", "--run-root", str(run_root), "--node", "edit",
            "--repair-issue", "q-local",
        )
        repair_invocation = json.loads(
            Path(repair["prompt_path"]).with_name("invocation.json").read_text(encoding="utf-8")
        )
        self.assertTrue(
            {"quality_review", "term_locks", "lexical_scan", "language_scan"}
            <= set(repair_invocation["input_artifacts"])
        )
        self.cli(
            "mark-spawned", "--run-root", str(run_root), "--node", "edit",
            "--agent-id", f"/root/{repair['spawn_agent_call']['arguments']['task_name']}",
        )
        Path(repair["expected_output"]).write_text(
            self.natural_text("\n\nФинальный абзац уточняет практический вывод без смены темы."),
            encoding="utf-8",
        )
        result = self.cli(
            "complete", "--run-root", str(run_root), "--node", "edit",
            "--resolved-issue", "q-local",
        )
        self.assertEqual(result["invalidated_nodes"], ["publication-review"])
        status = self.cli("status", "--run-root", str(run_root))
        node_status = {row["id"]: row["status"] for row in status["nodes"]}
        self.assertEqual(node_status["publication-review"], "pending")
        self.assertEqual(node_status["semantic"], "pass")
        self.assertEqual(node_status["architecture"], "pass")
        self.assertEqual(node_status["draft"], "pass")

    def test_mark_spawned_rejects_fabricated_agent_handle(self) -> None:
        run_root = self.init_run()
        self.cli("plan-template", "--run-root", str(run_root), "--route", "partial-architecture")
        self.cli("prepare", "--run-root", str(run_root), "--node", "semantic")
        rejected = self.cli(
            "mark-spawned", "--run-root", str(run_root), "--node", "semantic",
            "--agent-id", "semantic", expected=2,
        )
        self.assertIn("exact canonical Codex task name", rejected["error"])

    def test_codex_v2_spawn_and_wait_protocol(self) -> None:
        run_root = self.init_run()
        self.cli("plan-template", "--run-root", str(run_root), "--route", "partial-architecture")
        prepared = self.cli("prepare", "--run-root", str(run_root), "--node", "semantic")
        arguments = prepared["spawn_agent_call"]["arguments"]
        self.assertEqual(arguments["fork_turns"], "none")
        self.assertEqual(arguments["task_name"], "semantic_a1")
        self.assertNotIn("fork_context", arguments)
        spawned = self.cli(
            "mark-spawned", "--run-root", str(run_root), "--node", "semantic",
            "--agent-id", "/root/semantic_a1",
        )
        self.assertEqual(spawned["wait_agent_call"]["arguments"], {"timeout_ms": 60000})

    def test_claude_foreground_agent_protocol(self) -> None:
        run_root = self.init_run()
        self.cli("plan-template", "--run-root", str(run_root), "--route", "partial-architecture")
        prepared = self.cli("prepare", "--run-root", str(run_root), "--node", "semantic")
        call = prepared["claude_agent_call"]
        self.assertEqual(call["tool"], "Agent")
        self.assertEqual(
            call["arguments"]["subagent_type"],
            "seomeat-copywriter-killer:content-module-worker",
        )
        self.assertNotIn("run_in_background", call["arguments"])
        self.assertNotIn("fork", call["arguments"])
        self.assertIn("Closed module task", call["arguments"]["prompt"])
        self.assertIn("<ACTUAL_RETURNED_AGENT_ID>", prepared["mark_spawned_commands"]["claude_code"])
        spawned = self.cli(
            "--host", "claude_code", "mark-spawned", "--run-root", str(run_root), "--node", "semantic",
            "--agent-id", "synthetic-claude-agent-id", "--host-status", "completed",
        )
        self.assertEqual(spawned["action"], "complete_saved_result")
        self.assertNotIn("wait_agent_call", spawned)


if __name__ == "__main__":
    unittest.main()

from __future__ import annotations

from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

SKILL_ROOT = Path(__file__).resolve().parents[3]
os.environ.setdefault(
    "SUPER_UK_SYSTEM_ROOT",
    str(SKILL_ROOT / "references" / "system"),
)

from super_uk_content.contracts import decide_step, load_skill_contracts
from super_uk_content.execution_identity import empty_execution_identity_ledger
from super_uk_content.run_pack import (
    record_step_attempt,
    semantic_fitness_task_context_from_run,
)
from super_uk_content.semantic_design import (
    PHRASE_REALIZATION_POLICY,
    ZONAL_LEMMA_REALIZATION_POLICY,
    build_resolved_semantic_fitness_review,
    build_semantic_fitness_candidate,
    build_semantic_fitness_review_gate,
    build_writer_ready_semantic_export,
    deterministic_semantic_fitness_reason_codes,
    semantic_fitness_independent_review_projection,
    validate_semantic_design,
    validate_semantic_fitness_review,
)
from super_uk_content.morphology import check_semantic_coverage
from super_uk_content.semantic_redundancy import (
    prepare_redundancy_task,
    verify_redundancy_review,
)
from super_uk_content.utils import sha256_file, stable_hash, write_json, write_yaml


KEEP_ID = "tz-111111111111111111111111"
REJECT_ID = "tz-222222222222222222222222"
PRODUCER_RUN_ID = "host-semantic-producer-001"
REVIEWER_RUN_ID = "host-semantic-fitness-reviewer-001"
PRODUCER_IDENTITY_TOKEN = "p" * 40
REVIEWER_IDENTITY_TOKEN = "r" * 40
TASK_CONTEXT = {
    "family": "commercial",
    "operation": "create",
    "topic": "Мониторинг видимости бренда в ответах AI",
    "primary_intent": "выбрать сервис мониторинга видимости бренда в AI",
    "reader_job": "понять, как отслеживать представленность бренда в ответах AI",
    "audience": "маркетологи и владельцы брендов",
    "target_url": "https://example.test/brand-ai-visibility",
}
BRAND_AI_PHRASES = [
    "видимости бренда",
    "упоминания бренда",
    "видимости мониторинг",
    "бренда в ответах",
    "нейросети о бренд",
    "бренда в AI",
    "мониторинга AI",
    "AI видимости",
    "мониторинг упоминаний",
    "мониторинга AI видимости",
]
BRAND_AI_CONCEPTS = [
    "видимость бренда",
    "упоминания бренда",
    "мониторинг видимости",
    "присутствие бренда в ответах AI",
    "что нейросети говорят о бренде",
    "представленность бренда в AI",
    "мониторинг видимости бренда в AI",
    "видимость в AI",
    "мониторинг упоминаний",
    "мониторинг видимости бренда в AI",
]
BRAND_AI_NOTES = [
    "Фраза задаёт сводную метрику присутствия бренда в ответах AI.",
    "Фраза нужна для отдельного подсчёта прямых упоминаний бренда.",
    "Переставленные слова восстанавливаются в действие регулярного мониторинга видимости.",
    "Фраза описывает место появления бренда внутри сгенерированных ответов.",
    "Фраза задаёт читательский вопрос о содержании ответов нейросетей про бренд.",
    "Фраза связывает бренд с каналом AI и отличает его от обычного поиска.",
    "Фраза обозначает процесс наблюдения именно за AI-каналом.",
    "Короткий термин нужен как название измеряемого показателя AI visibility.",
    "Фраза выделяет счётчик упоминаний как самостоятельную метрику.",
    "Фраза объединяет процесс, канал и измеряемую видимость в итоговую задачу сервиса.",
]


def _seal(payload: dict, hash_field: str) -> dict:
    payload.pop(hash_field, None)
    payload[hash_field] = stable_hash(payload)
    return payload


def _intake() -> dict:
    inventory = [
        {
            "item_id": KEEP_ID,
            "source_sheet": "Recommended phrases",
            "source_row": 2,
            "source_column": "phrase",
            "source_line": 1,
            "source_order": 1,
            "item_type": "recommended_phrase",
            "text": "мониторинг ответов нейросетей",
            "priority": "important",
            "raw_delta": 3.0,
            "planned_action": "implement_or_improve",
            "reason": "positive delta",
            "raw_value": "мониторинг ответов нейросетей",
        },
        {
            "item_id": REJECT_ID,
            "source_sheet": "Thematic phrases",
            "source_row": 3,
            "source_column": "phrase",
            "source_line": 1,
            "source_order": 2,
            "item_type": "thematic_phrase",
            "text": "Могут знать!",
            "priority": "low",
            "raw_delta": None,
            "planned_action": "natural_semantic_coverage",
            "reason": "source phrase",
            "raw_value": "Могут знать!",
        },
    ]
    rows = [
        {
            "sheet": "Recommended phrases",
            "row": 2,
            "classification": "data",
            "raw_values": ["мониторинг ответов нейросетей"],
            "atom_ids": [KEEP_ID],
            "atom_count": 1,
        },
        {
            "sheet": "Thematic phrases",
            "row": 3,
            "classification": "data",
            "raw_values": ["Могут знать!"],
            "atom_ids": [REJECT_ID],
            "atom_count": 1,
        },
    ]
    dispositions = [
        {
            "item_id": row["item_id"],
            "source_sheet": row["source_sheet"],
            "source_row": row["source_row"],
            "source_column": row["source_column"],
            "source_line": row["source_line"],
            "source_order": row["source_order"],
            "item_type": row["item_type"],
            "text": row["text"],
            "raw_delta": row["raw_delta"],
            "priority": row["priority"],
            "planned_action": row["planned_action"],
            "reason": row["reason"],
            "target_blocks": [],
            "final_status": "pending",
        }
        for row in inventory
    ]
    payload = {
        "schema_version": 1,
        "artifact_type": "normalized_semantic_intake",
        "source_row_inventory": rows,
        "full_input_inventory": inventory,
        "term_disposition_seed": dispositions,
        "inventory_is_truncated": False,
        "reconciliation": {
            "non_header_source_rows": 2,
            "raw_atoms": 2,
            "normalized_items": 2,
            "disposition_rows": 2,
            "unaccounted_rows": [],
            "duplicate_item_ids": 0,
        },
        "blockers": [],
    }
    return _seal(payload, "contract_sha256")


def _fitness_review(intake: dict, task_context: dict = TASK_CONTEXT) -> dict:
    candidate = build_semantic_fitness_candidate(
        intake,
        PRODUCER_RUN_ID,
        task_context,
    )
    projection = candidate["model_review_projection"]
    primary = {
        "schema_version": 1,
        "artifact_type": "semantic_fitness_model_review",
        "model_review_projection_sha256": projection["projection_sha256"],
        "reviewer_run_id": PRODUCER_RUN_ID,
        "reviewer_identity": "semantic step owner",
        "independent": False,
        "items": [
            {
                "item_id": KEEP_ID,
                "text": "мониторинг ответов нейросетей",
                "item_type": "recommended_phrase",
                "verdict": "REVIEW",
                "reason_codes": ["genuinely_ambiguous_after_full_context"],
                "semantic_concept": "мониторинг ответов нейросетей",
                "reviewer_note": (
                    "Мониторинг ответов нейросетей требует точечной проверки контекста."
                ),
            },
        ],
        "summary": {"total": 1, "KEEP": 0, "REVIEW": 1, "REJECT": 0},
    }
    _seal(primary, "model_review_sha256")
    independent_projection = semantic_fitness_independent_review_projection(
        candidate,
        primary,
    )
    independent = {
        "schema_version": 1,
        "artifact_type": "semantic_fitness_independent_review",
        "independent_review_projection_sha256": independent_projection[
            "projection_sha256"
        ],
        "reviewer_run_id": REVIEWER_RUN_ID,
        "reviewer_identity": "fresh-context semantic fitness reviewer",
        "independent": True,
        "items": [{
            "item_id": row["item_id"],
            "text": row["text"],
            "item_type": row["item_type"],
            "primary_verdict": row["primary_verdict"],
            "verdict": "KEEP",
            "reason_codes": ["semantic_concept_recoverable", "topic_relevant"],
            "semantic_concept": "мониторинг ответов нейросетей",
            "reviewer_note": (
                f"Фраза «{row['text']}» передаёт релевантную предметную идею."
            ),
        } for row in independent_projection["items"]],
        "summary": {"total": 1, "KEEP": 1, "REVIEW": 0, "REJECT": 0},
    }
    _seal(independent, "independent_review_sha256")
    return build_resolved_semantic_fitness_review(candidate, primary, independent)


def _brand_ai_intake() -> dict:
    inventory = []
    rows = []
    for index, text in enumerate(BRAND_AI_PHRASES, start=1):
        item_id = f"tz-{index:024x}"
        item = {
            "item_id": item_id,
            "source_sheet": "Thematic phrases",
            "source_row": index + 1,
            "source_column": "phrase",
            "source_line": 1,
            "source_order": index,
            "item_type": "thematic_phrase",
            "text": text,
            "priority": "important",
            "raw_delta": None,
            "planned_action": "natural_semantic_coverage",
            "reason": "source phrase",
            "raw_value": text,
        }
        inventory.append(item)
        rows.append({
            "sheet": "Thematic phrases",
            "row": index + 1,
            "classification": "data",
            "raw_values": [text],
            "atom_ids": [item_id],
            "atom_count": 1,
        })
    dispositions = [
        {
            "item_id": row["item_id"],
            "source_sheet": row["source_sheet"],
            "source_row": row["source_row"],
            "source_column": row["source_column"],
            "source_line": row["source_line"],
            "source_order": row["source_order"],
            "item_type": row["item_type"],
            "text": row["text"],
            "raw_delta": row["raw_delta"],
            "priority": row["priority"],
            "planned_action": row["planned_action"],
            "reason": row["reason"],
            "target_blocks": [],
            "final_status": "pending",
        }
        for row in inventory
    ]
    payload = {
        "schema_version": 1,
        "artifact_type": "normalized_semantic_intake",
        "source_row_inventory": rows,
        "full_input_inventory": inventory,
        "term_disposition_seed": dispositions,
        "inventory_is_truncated": False,
        "reconciliation": {
            "non_header_source_rows": len(rows),
            "raw_atoms": len(inventory),
            "normalized_items": len(inventory),
            "disposition_rows": len(dispositions),
            "unaccounted_rows": [],
            "duplicate_item_ids": 0,
        },
        "blockers": [],
    }
    return _seal(payload, "contract_sha256")


def _brand_ai_keep_review(intake: dict, task_context: dict = TASK_CONTEXT) -> dict:
    candidate = build_semantic_fitness_candidate(
        intake,
        PRODUCER_RUN_ID,
        task_context,
    )
    projection = candidate["model_review_projection"]
    primary = {
        "schema_version": 1,
        "artifact_type": "semantic_fitness_model_review",
        "model_review_projection_sha256": projection["projection_sha256"],
        "reviewer_run_id": PRODUCER_RUN_ID,
        "reviewer_identity": "semantic step owner",
        "independent": False,
        "items": [
            {
                "item_id": source["item_id"],
                "text": source["text"],
                "item_type": source["item_type"],
                "verdict": "KEEP",
                "reason_codes": [
                    "contextually_recoverable_concept",
                    "topic_relevant",
                ],
                "semantic_concept": concept,
                "reviewer_note": f"{concept}: {note}",
            }
            for source, concept, note in zip(
                projection["items"],
                BRAND_AI_CONCEPTS,
                BRAND_AI_NOTES,
            )
        ],
        "summary": {"total": 10, "KEEP": 10, "REVIEW": 0, "REJECT": 0},
    }
    _seal(primary, "model_review_sha256")
    return build_resolved_semantic_fitness_review(candidate, primary)


def _redundancy_report(aspects: list[dict]) -> dict:
    task = prepare_redundancy_task(
        phase="semantic_architecture",
        producer_run_id=PRODUCER_RUN_ID,
        raw_units={"artifact_type": "semantic_design", "aspect_map": aspects},
    )
    judgments = [
        {
            "pair_id": row["pair_id"],
            "left_id": row["left_id"],
            "right_id": row["right_id"],
            "classification": "distinct",
            "rationale": "The aspects answer different reader jobs.",
        }
        for row in task["required_pairs"]
    ]
    review = {
        "artifact_type": "semantic_redundancy_review",
        "task_sha256": task["task_sha256"],
        "candidate_sha256": task["candidate_sha256"],
        "execution_mode": "dedicated_host_subagent",
        "reviewer_role": "semantic_redundancy_reviewer",
        "fresh_context": True,
        "full_candidate_received": True,
        "reviewer_run_id": "semantic-redundancy-reviewer-001",
        "independent": True,
        "global_review": {
            "all_units_reviewed": True,
            "shortlist_only": False,
            "missed_pair_scan_performed": True,
        },
        "judgments": judgments,
        "repair_lineage": [],
    }
    return verify_redundancy_review(task, review)


def _design(intake: dict) -> dict:
    fitness_candidate = build_semantic_fitness_candidate(
        intake,
        PRODUCER_RUN_ID,
        TASK_CONTEXT,
    )
    aspects = [
        {
            "aspect_id": "aspect-monitoring",
            "name": "Мониторинг",
            "reader_job": "Понять, что отслеживается",
            "main_claim": "Сервис собирает ответы нейросетей",
            "new_information": "Показывает изменения ответов",
            "source_item_ids": [KEEP_ID],
        },
        {
            "aspect_id": "aspect-decisions",
            "name": "Решения",
            "reader_job": "Понять, что делать с данными",
            "main_claim": "Отчёт помогает выбрать действие",
            "new_information": "Связывает сигнал с приоритетом",
            "source_item_ids": [KEEP_ID],
        },
    ]
    return {
        "schema_version": 3,
        "artifact_type": "semantic_design",
        "source_intake_sha256": intake["contract_sha256"],
        "producer_run_id": PRODUCER_RUN_ID,
        "mode": "standard",
        "task_context": dict(TASK_CONTEXT),
        "semantic_fitness_context": fitness_candidate["task_context"],
        "query_set": [
            {
                "query_id": "query-1",
                "text": "как отслеживать ответы нейросетей",
                "intent": "commercial investigation",
                "source_item_ids": [KEEP_ID],
            }
        ],
        "aspect_map": aspects,
        "ownership_map": [
            {
                "item_id": KEEP_ID,
                "aspect_id": "aspect-monitoring",
                "disposition": "implement",
                "reason": "Meaningful source requirement",
                "target_blocks": ["block-monitoring"],
            },
            {
                "item_id": REJECT_ID,
                "disposition": "exclude",
                "reason": "Rejected by semantic fitness review",
                "target_blocks": [],
            },
        ],
        "sibling_exclusions": [],
        "semantic_strategy": {
            "summary": "Use only meaningful, page-owned phrases.",
            "natural_use_rules": ["Use phrases naturally and once where sufficient."],
            "research_units": [
                {
                    "unit_id": "research-monitoring",
                    "aspect_id": "aspect-monitoring",
                    "block_title": "Monitoring AI answers",
                    "research_question": "How should AI-answer monitoring be explained?",
                },
                {
                    "unit_id": "research-decisions",
                    "aspect_id": "aspect-decisions",
                    "block_title": "Using monitoring data",
                    "research_question": "How should monitoring data guide decisions?",
                },
            ],
        },
        "semantic_fitness_review": _fitness_review(intake),
        "coverage_contract": [
            {
                "item_id": KEEP_ID,
                "text": "мониторинг ответов нейросетей",
                "item_type": "recommended_phrase",
                "planned_action": "implement_or_improve",
                "target_blocks": ["block-monitoring"],
                "natural_use_rule": "Use in the monitoring explanation.",
                "semantic_concept": "мониторинг ответов нейросетей",
                "realization_policy": dict(PHRASE_REALIZATION_POLICY),
            }
        ],
        "blockers": [],
    }


def _minimal_semantic_fitness_run(root: Path, intake: dict) -> Path:
    run_root = root / "semantic-fitness-run"
    run_root.mkdir(parents=True)
    identity_ledger = empty_execution_identity_ledger(run_root.name)
    identity_ledger.pop("ledger_sha256")
    identity_ledger["identities"] = [
        {
            "execution_id": PRODUCER_RUN_ID,
            "role": "producer",
            "label": "semantic owner",
            "issued_at": "2026-08-26T12:00:00+00:00",
            "token_sha256": hashlib.sha256(
                PRODUCER_IDENTITY_TOKEN.encode("utf-8")
            ).hexdigest(),
            "revoked": False,
        },
        {
            "execution_id": REVIEWER_RUN_ID,
            "role": "checker",
            "label": "conditional independent semantic reviewer",
            "issued_at": "2026-08-26T12:00:01+00:00",
            "token_sha256": hashlib.sha256(
                REVIEWER_IDENTITY_TOKEN.encode("utf-8")
            ).hexdigest(),
            "revoked": False,
        },
    ]
    _seal(identity_ledger, "ledger_sha256")
    write_json(
        run_root / "inputs" / "execution-identities.json",
        identity_ledger,
    )
    write_yaml(run_root / "request.yaml", TASK_CONTEXT)
    source_candidate = run_root / "steps" / "generate-seo-task" / "artifacts" / "candidate-1.json"
    source_candidate.parent.mkdir(parents=True)
    write_json(source_candidate, intake)
    source_attempt = {
        "schema_version": 1,
        "step_id": "generate-seo-task",
        "execution_number": 1,
        "producer_run_id": "seo-task-producer-001",
        "candidate_ref": source_candidate.relative_to(run_root).as_posix(),
        "candidate_sha256": sha256_file(source_candidate),
        "decision": {
            "status": "passed",
            "execution_count": 1,
            "may_retry": False,
            "blocker_codes": [],
        },
    }
    source_attempt["attempt_sha256"] = stable_hash(source_attempt)
    write_yaml(
        run_root / "steps" / "generate-seo-task" / "attempt-1.yaml",
        source_attempt,
    )
    write_yaml(
        run_root / "steps" / "generate-seo-task" / "status.yaml",
        source_attempt["decision"],
    )
    write_yaml(
        run_root / "route-card.yaml",
        {
            "steps": [
                {"id": "generate-seo-task", "status": "pending"},
                {"id": "review-semantic-fitness", "status": "pending"},
            ]
        },
    )
    write_yaml(
        run_root / "status.yaml",
        {
            "status": "in_progress",
            "blocked_steps": [],
            "current_step": "review-semantic-fitness",
        },
    )
    return run_root


def _passing_gate_checker(candidate_path: Path) -> dict:
    return {
        "checker_run_id": REVIEWER_RUN_ID,
        "candidate_sha256": sha256_file(candidate_path),
        "agent_verdict": "pass",
        "deterministic_verdict": "pass",
        "independent": True,
        "unresolved_blockers": [],
    }


class SemanticHygieneTests(unittest.TestCase):
    def setUp(self) -> None:
        self.intake = _intake()
        self.design = _design(self.intake)

    def test_schema_is_valid_json(self) -> None:
        schema = (
            Path(__file__).parents[3]
            / "references"
            / "system"
            / "schemas"
            / "semantic-design.schema.json"
        )
        json.loads(schema.read_text(encoding="utf-8"))

    def test_candidate_binds_every_recommended_and_thematic_phrase(self) -> None:
        candidate = build_semantic_fitness_candidate(
            self.intake,
            PRODUCER_RUN_ID,
            TASK_CONTEXT,
        )
        self.assertEqual([KEEP_ID, REJECT_ID], [row["item_id"] for row in candidate["items"]])
        self.assertEqual(2, candidate["schema_version"])
        self.assertEqual(TASK_CONTEXT["topic"], candidate["task_context"]["topic"])
        self.assertFalse(candidate["evaluation_policy"]["surface_form_is_fitness_signal"])
        self.assertFalse(candidate["evaluation_policy"]["source_phrase_exact_match_required"])
        self.assertEqual(stable_hash({k: v for k, v in candidate.items() if k != "candidate_sha256"}), candidate["candidate_sha256"])

    def test_run_context_binds_project_contract_into_fitness_candidate(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            run_root = Path(temporary)
            write_yaml(run_root / "request.yaml", TASK_CONTEXT)
            write_json(
                run_root / "inputs" / "context-binding.json",
                {
                    "binding_sha256": "b" * 64,
                    "requested_scope": "auto",
                    "resolved_scope": "project",
                    "context_resolution_sha256": "c" * 64,
                    "source_input_manifest_sha256": "d" * 64,
                    "context_snapshot_ref": "inputs/project-pack-manifest.json",
                    "context_snapshot_sha256": "e" * 64,
                    "project_pack_binding_sha256": "f" * 64,
                },
            )
            business_contract = run_root / "steps" / "apply-business-context" / "artifacts" / "candidate-1.json"
            write_json(
                business_contract,
                {
                    "offer": "AI visibility monitoring",
                    "audience": "brand marketers",
                },
            )
            attempt = {
                "candidate_ref": business_contract.relative_to(run_root).as_posix(),
                "candidate_sha256": sha256_file(business_contract),
            }
            attempt["attempt_sha256"] = stable_hash(attempt)
            write_yaml(
                run_root / "steps" / "apply-business-context" / "attempt-1.yaml",
                attempt,
            )
            write_yaml(
                run_root / "route-card.yaml",
                {"steps": [
                    {"id": "apply-business-context", "status": "pending"},
                    {"id": "review-semantic-fitness", "status": "pending"},
                ]},
            )

            context, metadata, blockers = semantic_fitness_task_context_from_run(
                run_root
            )
            candidate = build_semantic_fitness_candidate(
                self.intake,
                PRODUCER_RUN_ID,
                context,
            )

            self.assertEqual([], blockers)
            self.assertEqual("project", candidate["task_context"]["context_scope"])
            self.assertEqual(
                "AI visibility monitoring",
                candidate["task_context"]["material_context"]["contract"]["offer"],
            )
            self.assertEqual(
                "apply-business-context",
                metadata["material_context_step_id"],
            )

    def test_valid_review_and_design_pass(self) -> None:
        result = validate_semantic_design(self.intake, self.design)
        self.assertEqual("pass", result["status"], result["blockers"])
        self.assertEqual(2, result["semantic_fitness_reviewed_item_count"])
        self.assertEqual(2, result["research_unit_count"])

    def test_design_requires_research_unit_for_every_aspect(self) -> None:
        design = deepcopy(self.design)
        design["semantic_strategy"]["research_units"] = []

        result = validate_semantic_design(self.intake, design)

        self.assertIn("semantic_design_research_units_required", result["blockers"])
        self.assertIn(
            "semantic_design_research_unit_aspect_coverage_incomplete",
            result["blockers"],
        )

    def test_v2_design_requires_full_rerun(self) -> None:
        design = deepcopy(self.design)
        design["schema_version"] = 2
        result = validate_semantic_design(self.intake, design)
        self.assertIn(
            "semantic_design_schema_version_3_required_full_rerun",
            result["blockers"],
        )

    def test_final_verdict_cannot_bypass_resolved_review_lineage(self) -> None:
        review = deepcopy(self.design["semantic_fitness_review"])
        review["items"][1]["verdict"] = "KEEP"
        review["items"][1]["reason_codes"] = ["semantic_concept_recoverable"]
        review["items"][1]["semantic_concept"] = "неподтверждённая идея"
        review["summary"] = {"total": 2, "KEEP": 2, "REVIEW": 0, "REJECT": 0}
        _seal(review, "review_sha256")
        result = validate_semantic_fitness_review(
            self.intake,
            PRODUCER_RUN_ID,
            review,
            TASK_CONTEXT,
        )
        self.assertIn("semantic_fitness_review_not_runtime_resolved", result["blockers"])

    def test_review_must_bind_every_target_phrase(self) -> None:
        review = deepcopy(self.design["semantic_fitness_review"])
        review["items"] = review["items"][:1]
        review["summary"] = {"total": 2, "KEEP": 1, "REVIEW": 0, "REJECT": 0}
        _seal(review, "review_sha256")
        result = validate_semantic_fitness_review(
            self.intake,
            PRODUCER_RUN_ID,
            review,
            TASK_CONTEXT,
        )
        self.assertIn("semantic_fitness_review_binding_incomplete", result["blockers"])

    def test_reviewer_must_be_independent(self) -> None:
        review = deepcopy(self.design["semantic_fitness_review"])
        review["independent_review"]["reviewer_run_id"] = PRODUCER_RUN_ID
        _seal(review["independent_review"], "independent_review_sha256")
        review["independent_reviewer_run_id"] = PRODUCER_RUN_ID
        review["independent_review_sha256"] = review["independent_review"][
            "independent_review_sha256"
        ]
        _seal(review, "review_sha256")
        result = validate_semantic_fitness_review(
            self.intake,
            PRODUCER_RUN_ID,
            review,
            TASK_CONTEXT,
        )
        self.assertIn(
            "semantic_fitness_independent_review:"
            "semantic_fitness_independent_reviewer_identity_conflict",
            result["blockers"],
        )

    def test_unresolved_review_blocks(self) -> None:
        review = deepcopy(self.design["semantic_fitness_review"])
        review["items"][0]["verdict"] = "REVIEW"
        review["items"][0]["reason_codes"] = ["genuinely_ambiguous_after_full_context"]
        review["items"][0]["semantic_concept"] = None
        review["summary"] = {"total": 2, "KEEP": 0, "REVIEW": 1, "REJECT": 1}
        _seal(review, "review_sha256")
        result = validate_semantic_fitness_review(
            self.intake,
            PRODUCER_RUN_ID,
            review,
            TASK_CONTEXT,
        )
        self.assertIn(f"semantic_fitness_review_unresolved:{KEEP_ID}", result["blockers"])

    def test_review_hash_tampering_is_detected(self) -> None:
        review = deepcopy(self.design["semantic_fitness_review"])
        review["reviewer_identity"] = "tampered identity"
        result = validate_semantic_fitness_review(
            self.intake,
            PRODUCER_RUN_ID,
            review,
            TASK_CONTEXT,
        )
        self.assertIn("semantic_fitness_review_hash_mismatch", result["blockers"])

    def test_writer_ready_export_excludes_rejected_noise(self) -> None:
        result = build_writer_ready_semantic_export(self.intake, self.design)
        self.assertEqual("ready", result["status"])
        self.assertEqual(1, result["writer_ready_item_count"])
        self.assertEqual([KEEP_ID], [row["item_id"] for row in result["items"]])
        self.assertEqual(1, result["rejected_item_count"])
        self.assertEqual(PHRASE_REALIZATION_POLICY, result["phrase_realization_policy"])
        self.assertEqual(
            "мониторинг ответов нейросетей",
            result["items"][0]["semantic_concept"],
        )
        self.assertEqual(
            stable_hash({k: v for k, v in result.items() if k != "export_sha256"}),
            result["export_sha256"],
        )

    def test_detector_does_not_reject_meaningful_sentence_by_substring(self) -> None:
        self.assertEqual(
            [],
            deterministic_semantic_fitness_reason_codes(
                "Как пользователи могут знать, что ответ модели изменился"
            ),
        )

    def test_brand_ai_visibility_all_ten_phrases_keep_with_context(self) -> None:
        intake = _brand_ai_intake()
        candidate = build_semantic_fitness_candidate(
            intake,
            PRODUCER_RUN_ID,
            TASK_CONTEXT,
        )
        review = _brand_ai_keep_review(intake)
        result = validate_semantic_fitness_review(
            intake,
            PRODUCER_RUN_ID,
            review,
            TASK_CONTEXT,
        )

        self.assertEqual("pass", result["status"], result["blockers"])
        self.assertEqual(
            {"total": 10, "KEEP": 10, "REVIEW": 0, "REJECT": 0},
            result["summary"],
        )
        self.assertEqual(BRAND_AI_PHRASES, [row["text"] for row in candidate["items"]])
        self.assertEqual(BRAND_AI_CONCEPTS, [row["semantic_concept"] for row in review["items"]])
        self.assertTrue(all(row["verdict"] == "KEEP" for row in review["items"]))

    def test_surface_form_reason_and_justification_are_rejected(self) -> None:
        intake = _brand_ai_intake()
        review = _brand_ai_keep_review(intake)
        target = review["items"][2]
        target["verdict"] = "REJECT"
        target["reason_codes"] = ["grammatical_noise"]
        target["semantic_concept"] = None
        target["reviewer_note"] = "Неестественный порядок слов и грамматический шум."
        review["summary"] = {"total": 10, "KEEP": 9, "REVIEW": 0, "REJECT": 1}
        _seal(review, "review_sha256")

        result = validate_semantic_fitness_review(
            intake,
            PRODUCER_RUN_ID,
            review,
            TASK_CONTEXT,
        )
        item_id = target["item_id"]
        self.assertEqual("fail", result["status"])
        self.assertIn(
            f"semantic_fitness_surface_form_reason_forbidden:{item_id}",
            result["blockers"],
        )
        self.assertIn(
            f"semantic_fitness_surface_form_justification_forbidden:{item_id}",
            result["blockers"],
        )
        self.assertIn(
            f"semantic_fitness_reason_code_invalid:{item_id}",
            result["blockers"],
        )

    def test_task_context_change_invalidates_review_hash_binding(self) -> None:
        intake = _brand_ai_intake()
        original_candidate = build_semantic_fitness_candidate(
            intake,
            PRODUCER_RUN_ID,
            TASK_CONTEXT,
        )
        review = _brand_ai_keep_review(intake)
        changed_context = dict(TASK_CONTEXT)
        changed_context["topic"] = "Мониторинг доставки пиццы"
        changed_candidate = build_semantic_fitness_candidate(
            intake,
            PRODUCER_RUN_ID,
            changed_context,
        )

        result = validate_semantic_fitness_review(
            intake,
            PRODUCER_RUN_ID,
            review,
            changed_context,
        )
        self.assertNotEqual(
            original_candidate["task_context_sha256"],
            changed_candidate["task_context_sha256"],
        )
        self.assertNotEqual(
            original_candidate["candidate_sha256"],
            changed_candidate["candidate_sha256"],
        )
        self.assertIn(
            "semantic_fitness_review_task_context_hash_mismatch",
            result["blockers"],
        )
        self.assertIn(
            "semantic_fitness_review_candidate_hash_mismatch",
            result["blockers"],
        )

    def test_design_cannot_change_reviewed_audience_or_intent(self) -> None:
        design = deepcopy(self.design)
        design["task_context"]["audience"] = "только разработчики"
        design["task_context"]["primary_intent"] = "написать API"

        result = validate_semantic_design(self.intake, design)

        self.assertIn(
            "semantic_design_fitness_context_mismatch:audience",
            result["blockers"],
        )
        self.assertIn(
            "semantic_design_fitness_context_mismatch:primary_intent",
            result["blockers"],
        )
        self.assertIn(
            "semantic_design_fitness_context_hash_mismatch",
            result["blockers"],
        )

    def test_phrase_miss_is_diagnostic_but_zonal_lemma_miss_blocks(self) -> None:
        requirements = [
            {
                "item_id": "phrase-miss",
                "text": "видимости мониторинг",
                "semantic_concept": "мониторинг видимости",
                "item_type": "thematic_phrase",
                "planned_action": "implement_or_improve",
                "realization_policy": dict(PHRASE_REALIZATION_POLICY),
            },
            {
                "item_id": "lemma-miss",
                "text": "аналитика",
                "semantic_concept": "аналитика",
                "item_type": "zonal_lemma",
                "planned_action": "implement_or_improve",
                "realization_policy": dict(ZONAL_LEMMA_REALIZATION_POLICY),
            },
        ]
        report = check_semantic_coverage(
            "Материал объясняет порядок работы сервиса.",
            requirements,
            language="ru",
        )
        rows = {row["item_id"]: row for row in report["rows"]}

        self.assertEqual("needs_semantic_review", rows["phrase-miss"]["status"])
        self.assertEqual("diagnostic", rows["phrase-miss"]["deterministic_role"])
        self.assertNotIn("semantic_item_missing:phrase-miss", report["blockers"])
        self.assertEqual("fail", report["status"])
        self.assertEqual("missing", rows["lemma-miss"]["status"])
        self.assertEqual("hard_gate", rows["lemma-miss"]["deterministic_role"])
        self.assertEqual(["semantic_item_missing:lemma-miss"], report["blockers"])

    def test_phrase_miss_requires_agent_review_without_deterministic_blocker(self) -> None:
        report = check_semantic_coverage(
            "Материал объясняет представленность компании в ответах моделей.",
            [{
                "item_id": "phrase-paraphrase",
                "text": "мониторинга AI видимости",
                "semantic_concept": "мониторинг видимости бренда в AI",
                "item_type": "thematic_phrase",
                "planned_action": "implement_or_improve",
                "realization_policy": dict(PHRASE_REALIZATION_POLICY),
            }],
            language="ru",
        )

        self.assertEqual([], report["blockers"])
        self.assertEqual(1, report["semantic_review_required_count"])
        self.assertEqual("needs_semantic_review", report["status"])

    def test_already_sufficient_phrase_still_requires_semantic_review(self) -> None:
        report = check_semantic_coverage(
            "Материал описывает ответы моделей естественными словами.",
            [{
                "item_id": "claimed-covered",
                "text": "мониторинга AI видимости",
                "semantic_concept": "мониторинг видимости бренда в AI",
                "item_type": "recommended_phrase",
                "planned_action": "already_sufficient",
                "realization_policy": dict(PHRASE_REALIZATION_POLICY),
            }],
            language="ru",
        )

        self.assertEqual([], report["blockers"])
        self.assertEqual("needs_semantic_review", report["status"])
        self.assertTrue(report["rows"][0]["claimed_already_sufficient"])

    def test_inflection_and_word_reordering_cover_all_ten_phrases(self) -> None:
        requirements = [
            {
                "item_id": f"phrase-{index:03d}",
                "text": phrase,
                "semantic_concept": concept,
                "item_type": "thematic_phrase",
                "planned_action": "implement_or_improve",
                "realization_policy": dict(PHRASE_REALIZATION_POLICY),
            }
            for index, (phrase, concept) in enumerate(
                zip(BRAND_AI_PHRASES, BRAND_AI_CONCEPTS),
                start=1,
            )
        ]
        text = (
            "Мониторинг видимости бренда в AI показывает, насколько часто бренд "
            "встречается в ответах нейросетей. Мониторинг упоминаний бренда помогает "
            "увидеть, что именно нейросети говорят о компании."
        )
        report = check_semantic_coverage(text, requirements, language="ru")

        self.assertEqual("needs_semantic_review", report["status"], report["blockers"])
        self.assertEqual(10, report["covered_count"])
        self.assertEqual(10, report["diagnostic_phrase_match_count"])
        self.assertEqual(10, report["semantic_review_required_count"])
        self.assertEqual([], report["blockers"])
        for awkward_source in (
            "видимости мониторинг",
            "нейросети о бренд",
            "AI видимости",
            "мониторинга AI видимости",
        ):
            self.assertNotIn(awkward_source.lower(), text.lower())
        rows = {row["item_id"]: row for row in report["rows"]}
        self.assertEqual("sentence_morphology", rows["phrase-003"]["method"])
        self.assertEqual("sentence_morphology", rows["phrase-005"]["method"])
        self.assertEqual("sentence_morphology", rows["phrase-008"]["method"])
        self.assertEqual("sentence_morphology", rows["phrase-010"]["method"])

    def test_decide_step_rejects_generic_pass_without_runtime_attestation(self) -> None:
        contract = load_skill_contracts()["review-semantic-fitness"]
        checker = {
            "checker_run_id": REVIEWER_RUN_ID,
            "candidate_sha256": "a" * 64,
            "candidate_hash_attested": True,
            "agent_verdict": "pass",
            "deterministic_verdict": "pass",
            "independent": True,
            "unresolved_blockers": [],
        }
        decision = decide_step(
            contract,
            [{
                "producer_run_id": PRODUCER_RUN_ID,
                "candidate_sha256": "a" * 64,
                "checker": checker,
            }],
        )
        self.assertEqual("blocked", decision.status)
        self.assertIn(
            "semantic_fitness_runtime_context_verification_required",
            decision.blocker_codes,
        )

    def test_record_step_blocks_arbitrary_candidate_and_generic_pass(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            work = Path(temporary)
            run_root = _minimal_semantic_fitness_run(work, self.intake)
            arbitrary = work / "arbitrary.json"
            write_json(arbitrary, {"arbitrary": True})
            checker = {
                "candidate_sha256": sha256_file(arbitrary),
                "deterministic_verdict": "pass",
                "unresolved_blockers": [],
            }
            with patch(
                "super_uk_content.run_pack.verify_run_integrity",
                return_value={"status": "pass", "blockers": []},
            ):
                attempt = record_step_attempt(
                    run_root,
                    "review-semantic-fitness",
                    PRODUCER_RUN_ID,
                    arbitrary,
                    checker,
                    producer_identity_token=PRODUCER_IDENTITY_TOKEN,
                )
            self.assertEqual("repair_required", attempt["decision"]["status"])
            attestation = attempt["checker"][
                "semantic_fitness_runtime_attestation"
            ]
            self.assertEqual("fail", attestation["status"])
            self.assertIn(
                "semantic_fitness_candidate_payload_mismatch",
                attestation["blockers"],
            )
            self.assertIn(
                "semantic_fitness_review_object_required",
                attestation["blockers"],
            )

    def test_record_step_accepts_hash_bound_keep_and_reject_review(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            work = Path(temporary)
            run_root = _minimal_semantic_fitness_run(work, self.intake)
            candidate = work / "semantic-fitness-candidate.json"
            write_json(
                candidate,
                build_semantic_fitness_candidate(
                    self.intake,
                    PRODUCER_RUN_ID,
                    TASK_CONTEXT,
                ),
            )
            checker = _passing_gate_checker(candidate)
            checker["semantic_fitness_review"] = _fitness_review(self.intake)
            with patch(
                "super_uk_content.run_pack.verify_run_integrity",
                return_value={"status": "pass", "blockers": []},
            ):
                attempt = record_step_attempt(
                    run_root,
                    "review-semantic-fitness",
                    PRODUCER_RUN_ID,
                    candidate,
                    checker,
                    producer_identity_token=PRODUCER_IDENTITY_TOKEN,
                    checker_identity_token=REVIEWER_IDENTITY_TOKEN,
                )
            self.assertEqual("passed", attempt["decision"]["status"])
            attestation = attempt["checker"][
                "semantic_fitness_runtime_attestation"
            ]
            self.assertEqual("pass", attestation["status"])
            self.assertEqual(
                {"total": 2, "KEEP": 1, "REVIEW": 0, "REJECT": 1},
                attestation["summary"],
            )

    def test_workflow_design_requires_recorded_passed_fitness_attempt(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            work = Path(temporary)
            empty_run = work / "empty-run"
            empty_run.mkdir()
            with patch(
                "super_uk_content.run_pack.verify_run_integrity",
                return_value={"status": "pass", "blockers": []},
            ):
                blocked = validate_semantic_design(
                    self.intake,
                    self.design,
                    run_root=empty_run,
                )
            self.assertIn(
                "semantic_design_passed_fitness_attempt_required",
                blocked["blockers"],
            )

            run_root = _minimal_semantic_fitness_run(work, self.intake)
            candidate = work / "semantic-fitness-candidate.json"
            write_json(
                candidate,
                build_semantic_fitness_candidate(
                    self.intake,
                    PRODUCER_RUN_ID,
                    TASK_CONTEXT,
                ),
            )
            checker = _passing_gate_checker(candidate)
            checker["semantic_fitness_review"] = _fitness_review(self.intake)
            with patch(
                "super_uk_content.run_pack.verify_run_integrity",
                return_value={"status": "pass", "blockers": []},
            ):
                record_step_attempt(
                    run_root,
                    "review-semantic-fitness",
                    PRODUCER_RUN_ID,
                    candidate,
                    checker,
                    producer_identity_token=PRODUCER_IDENTITY_TOKEN,
                    checker_identity_token=REVIEWER_IDENTITY_TOKEN,
                )
                accepted = validate_semantic_design(
                    self.intake,
                    self.design,
                    run_root=run_root,
                )
            self.assertEqual("pass", accepted["status"], accepted["blockers"])

    def test_corrected_review_can_retry_the_same_candidate(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            work = Path(temporary)
            run_root = _minimal_semantic_fitness_run(work, self.intake)
            candidate = work / "semantic-fitness-candidate.json"
            write_json(
                candidate,
                build_semantic_fitness_candidate(
                    self.intake,
                    PRODUCER_RUN_ID,
                    TASK_CONTEXT,
                ),
            )
            invalid_review = _fitness_review(self.intake)
            invalid_review["items"][0]["reviewer_note"] = (
                "Падеж был использован как основание решения."
            )
            _seal(invalid_review, "review_sha256")
            invalid_checker = _passing_gate_checker(candidate)
            invalid_checker["semantic_fitness_review"] = invalid_review

            with patch(
                "super_uk_content.run_pack.verify_run_integrity",
                return_value={"status": "pass", "blockers": []},
            ):
                first = record_step_attempt(
                    run_root,
                    "review-semantic-fitness",
                    PRODUCER_RUN_ID,
                    candidate,
                    invalid_checker,
                    producer_identity_token=PRODUCER_IDENTITY_TOKEN,
                    checker_identity_token=REVIEWER_IDENTITY_TOKEN,
                )
                corrected_checker = _passing_gate_checker(candidate)
                corrected_checker["semantic_fitness_review"] = _fitness_review(
                    self.intake
                )
                second = record_step_attempt(
                    run_root,
                    "review-semantic-fitness",
                    PRODUCER_RUN_ID,
                    candidate,
                    corrected_checker,
                    producer_identity_token=PRODUCER_IDENTITY_TOKEN,
                    checker_identity_token=REVIEWER_IDENTITY_TOKEN,
                )

            self.assertEqual("repair_required", first["decision"]["status"])
            self.assertEqual("passed", second["decision"]["status"])
            self.assertEqual(2, second["execution_number"])


if __name__ == "__main__":
    unittest.main()

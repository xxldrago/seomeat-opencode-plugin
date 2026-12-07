from __future__ import annotations

from copy import deepcopy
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

from super_uk_content.cli import build_parser
from super_uk_content.contracts import load_skill_contracts, validate_checker_result
from super_uk_content.execution_identity import (
    empty_execution_identity_ledger,
    issue_execution_identity,
)
from super_uk_content.run_pack import record_step_attempt, verify_run_integrity
from super_uk_content.semantic_design import (
    PHRASE_REALIZATION_POLICY,
    build_resolved_semantic_fitness_review,
    build_semantic_architecture_projection,
    build_semantic_fitness_candidate,
    build_semantic_fitness_model_review_from_draft,
    build_semantic_fitness_review_gate,
    build_writer_ready_semantic_pack,
    semantic_fitness_independent_review_projection,
    semantic_fitness_independent_review_gate,
    validate_semantic_fitness_independent_review,
    validate_semantic_fitness_review,
    validate_semantic_stage_projection,
)
from super_uk_content.utils import (
    read_data,
    sha256_file,
    stable_hash,
    write_json,
    write_yaml,
)


TASK_CONTEXT = {
    "family": "article",
    "operation": "create",
    "topic": "Мониторинг бренда",
    "primary_intent": "Объяснить мониторинг бренда",
    "reader_job": "Понять метод мониторинга",
    "audience": "маркетологи",
    "target_url": "",
}
PRODUCER_ID = "semantic-owner-1"

PRIMARY_CONCEPTS = [
    "отслеживание упоминаний бренда",
    "анализ тональности публикаций",
    "контроль репутационных рисков",
    "сравнение динамики инфополя",
    "поиск площадок с отзывами",
    "оценка реакции аудитории",
    "выявление кризисных сигналов",
    "измерение доли голоса",
    "анализ конкурентного фона",
    "подготовка отчета для команды",
]

PRIMARY_NOTES = [
    "Формулировка относится к наблюдению за появлением бренда в источниках.",
    "Через этот смысл читатель сможет оценить отношение аудитории.",
    "Здесь затронуто раннее обнаружение угроз для репутации.",
    "Идея помогает сопоставить изменения информационного поля во времени.",
    "Смысл полезен для поиска площадок, на которых обсуждают компанию.",
    "Формулировка раскрывает реакцию людей на сообщения бренда.",
    "Этот аспект нужен для своевременного выявления кризисных сигналов.",
    "Идея связана с оценкой заметности компании среди конкурентов.",
    "Смысл раскрывает конкурентный фон вокруг коммуникаций бренда.",
    "Формулировка пригодна для итогового отчета маркетинговой команды.",
]

INDEPENDENT_CONCEPTS = [
    "контекст мониторинга упоминаний",
    "сигналы отношения аудитории",
    "наблюдение за репутационным риском",
    "динамика информационного поля",
]

INDEPENDENT_NOTES = [
    "В контексте задачи смысл можно восстановить как работу с упоминаниями.",
    "Связь с темой проявляется через оценку реакции аудитории.",
    "Формулировка допустима как сигнал возможного репутационного риска.",
    "Эта идея помогает объяснить изменение информационного фона.",
]


def _seal(payload: dict, field: str) -> dict:
    payload.pop(field, None)
    payload[field] = stable_hash(payload)
    return payload


def _intake(phrase_count: int) -> dict:
    inventory = [
        {
            "item_id": f"tz-{index:024x}",
            "source_sheet": "Semantic",
            "source_row": index + 1,
            "source_column": "A",
            "source_line": 1,
            "source_order": index,
            "item_type": "recommended_phrase",
            "text": f"релевантная тема мониторинга номер {index}",
            "priority": "important",
            "raw_delta": None,
            "planned_action": "implement_or_improve",
            "reason": "threshold fixture",
        }
        for index in range(1, phrase_count + 1)
    ]
    rows = [
        {
            "sheet": "Semantic",
            "row": item["source_row"],
            "classification": "data",
            "raw_values": [item["text"]],
            "atom_ids": [item["item_id"]],
            "atom_count": 1,
        }
        for item in inventory
    ]
    payload = {
        "schema_version": 1,
        "artifact_type": "normalized_semantic_intake",
        "source_row_inventory": rows,
        "full_input_inventory": inventory,
        "term_disposition_seed": [
            {"item_id": item["item_id"]} for item in inventory
        ],
        "inventory_is_truncated": False,
        "reconciliation": {
            "non_header_source_rows": phrase_count,
            "raw_atoms": phrase_count,
            "normalized_items": phrase_count,
            "disposition_rows": phrase_count,
            "unaccounted_rows": [],
        },
        "blockers": [],
    }
    return _seal(payload, "contract_sha256")


def _primary_selection(candidate: dict, verdicts: list[str]) -> dict:
    projection = candidate["model_review_projection"]
    if len(projection["items"]) != len(verdicts):
        raise ValueError("semantic_fitness_test_verdict_count_mismatch")
    items = []
    for index, (source, verdict) in enumerate(
        zip(projection["items"], verdicts)
    ):
        if verdict == "KEEP":
            reason_codes = ["semantic_concept_recoverable", "topic_relevant"]
            concept = PRIMARY_CONCEPTS[index % len(PRIMARY_CONCEPTS)]
        elif verdict == "REVIEW":
            reason_codes = ["topic_relevance_uncertain"]
            concept = None
        else:
            reason_codes = ["off_topic"]
            concept = None
        items.append({
            "item_id": source["item_id"],
            "text": source["text"],
            "item_type": source["item_type"],
            "verdict": verdict,
            "reason_codes": reason_codes,
            "semantic_concept": concept,
            "reviewer_note": (
                f"{concept or source['text']}: "
                f"{PRIMARY_NOTES[index % len(PRIMARY_NOTES)]}"
            ),
        })
    payload = {
        "schema_version": 1,
        "artifact_type": "semantic_fitness_model_review",
        "model_review_projection_sha256": projection["projection_sha256"],
        "reviewer_run_id": candidate["producer_run_id"],
        "reviewer_identity": "semantic step owner",
        "independent": False,
        "items": items,
        "summary": {
            "total": len(items),
            "KEEP": verdicts.count("KEEP"),
            "REVIEW": verdicts.count("REVIEW"),
            "REJECT": verdicts.count("REJECT"),
        },
    }
    return _seal(payload, "model_review_sha256")


def _independent_review(
    projection: dict,
    reviewer_run_id: str = "independent-reviewer-1",
) -> dict:
    items = [
        {
            "item_id": source["item_id"],
            "text": source["text"],
            "item_type": source["item_type"],
            "primary_verdict": source["primary_verdict"],
            "verdict": "KEEP",
            "reason_codes": ["contextually_recoverable_concept", "topic_relevant"],
            "semantic_concept": (
                concept := INDEPENDENT_CONCEPTS[
                    index % len(INDEPENDENT_CONCEPTS)
                ]
            ),
            "reviewer_note": (
                f"{concept}: "
                f"{INDEPENDENT_NOTES[index % len(INDEPENDENT_NOTES)]}"
            ),
        }
        for index, source in enumerate(projection["items"])
    ]
    payload = {
        "schema_version": 1,
        "artifact_type": "semantic_fitness_independent_review",
        "independent_review_projection_sha256": projection["projection_sha256"],
        "reviewer_run_id": reviewer_run_id,
        "reviewer_identity": "independent semantic reviewer",
        "independent": True,
        "items": items,
        "summary": {
            "total": len(items),
            "KEEP": len(items),
            "REVIEW": 0,
            "REJECT": 0,
        },
    }
    return _seal(payload, "independent_review_sha256")


def _minimal_run(root: Path, intake: dict) -> Path:
    run_root = root / "semantic-threshold-run"
    run_root.mkdir(parents=True)
    write_yaml(run_root / "request.yaml", TASK_CONTEXT)
    source_candidate = (
        run_root
        / "steps"
        / "generate-seo-task"
        / "artifacts"
        / "candidate-1.json"
    )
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


def _issued_identities(run_root: Path) -> tuple[dict, dict]:
    ledger = empty_execution_identity_ledger(run_root.name)
    ledger, producer = issue_execution_identity(
        ledger,
        "producer",
        label="semantic owner",
        issued_at="2026-08-26T12:00:00+00:00",
        _token="p" * 40,
    )
    ledger, checker = issue_execution_identity(
        ledger,
        "checker",
        label="conditional independent reviewer",
        issued_at="2026-08-26T12:00:01+00:00",
        _token="c" * 40,
    )
    write_json(run_root / "inputs" / "execution-identities.json", ledger)
    return producer, checker


class SemanticReviewThresholdTests(unittest.TestCase):
    def _candidate_and_primary(
        self,
        verdicts: list[str],
    ) -> tuple[dict, dict, dict]:
        intake = _intake(len(verdicts))
        candidate = build_semantic_fitness_candidate(
            intake,
            PRODUCER_ID,
            TASK_CONTEXT,
        )
        primary = _primary_selection(candidate, verdicts)
        return intake, candidate, primary

    def test_any_review_row_triggers_focused_adjudication(self) -> None:
        intake, candidate, primary = self._candidate_and_primary(
            ["REJECT", "REVIEW", "REJECT"] + ["KEEP"] * 7
        )
        gate_artifact = build_semantic_fitness_review_gate(candidate, primary)
        gate = gate_artifact["independent_review_gate"]
        self.assertEqual(3, gate["non_keep_phrase_count"])
        self.assertEqual(0.3, gate["non_keep_ratio"])
        self.assertTrue(gate["independent_review_required"])
        self.assertEqual(1, gate["reviewed_phrase_count"])
        self.assertEqual(2, gate["frozen_reject_phrase_count"])
        self.assertNotIn("independent_review_projection", gate_artifact)
        projection = semantic_fitness_independent_review_projection(
            candidate,
            primary,
        )
        self.assertEqual(1, projection["item_count"])
        resolved = build_resolved_semantic_fitness_review(
            candidate,
            primary,
            _independent_review(projection),
        )
        self.assertEqual("completed", resolved["independent_review_status"])

    def test_runtime_rejects_invalid_reason_metadata_without_rechecking_verdicts(self) -> None:
        intake = _intake(3)
        candidate = build_semantic_fitness_candidate(
            intake,
            PRODUCER_ID,
            TASK_CONTEXT,
        )
        draft = {
            "items": [
                {
                    "item_id": row["item_id"],
                    "verdict": "KEEP",
                    "reason_codes": ["invented_model_code"],
                    "semantic_concept": row["text"],
                    "reviewer_note": "Фраза относится к теме страницы.",
                }
                for row in candidate["model_review_projection"]["items"]
            ]
        }

        with self.assertRaises(ValueError) as raised:
            build_semantic_fitness_model_review_from_draft(candidate, draft)
        self.assertIn(
            "semantic_fitness_model_reason_codes_required",
            str(raised.exception),
        )

    def test_rejects_are_frozen_and_only_review_rows_are_projected(self) -> None:
        intake, candidate, primary = self._candidate_and_primary(
            ["REJECT", "REVIEW", "REJECT", "REVIEW"] + ["KEEP"] * 6
        )
        gate_artifact = build_semantic_fitness_review_gate(candidate, primary)
        gate = gate_artifact["independent_review_gate"]
        self.assertTrue(gate["independent_review_required"])
        self.assertNotIn("independent_review_projection", gate_artifact)
        projection = semantic_fitness_independent_review_projection(
            candidate,
            primary,
        )
        self.assertEqual(
            projection["projection_sha256"],
            gate_artifact["independent_review_projection_sha256"],
        )
        self.assertEqual(2, projection["item_count"])
        self.assertEqual(10, projection["frozen_primary_summary"]["total"])
        self.assertEqual(2, projection["frozen_primary_summary"]["REJECT"])
        self.assertEqual("primary_keep_and_reject_rows_not_reopened", projection["frozen_scope"])
        with self.assertRaisesRegex(ValueError, "independent_review_required"):
            build_resolved_semantic_fitness_review(candidate, primary)

        independent = _independent_review(projection)
        resolved = build_resolved_semantic_fitness_review(
            candidate,
            primary,
            independent,
        )
        self.assertEqual("completed", resolved["independent_review_status"])
        self.assertEqual(8, resolved["summary"]["KEEP"])
        self.assertEqual(2, resolved["summary"]["REJECT"])
        validation = validate_semantic_fitness_review(
            intake,
            PRODUCER_ID,
            resolved,
            TASK_CONTEXT,
        )
        self.assertEqual("pass", validation["status"], validation["blockers"])

    def test_reject_only_primary_result_does_not_trigger(self) -> None:
        _, candidate, primary = self._candidate_and_primary(
            ["REJECT", "REJECT"] + ["KEEP"] * 8
        )
        gate = build_semantic_fitness_review_gate(
            candidate,
            primary,
        )["independent_review_gate"]
        self.assertEqual(0.2, gate["non_keep_ratio"])
        self.assertFalse(gate["independent_review_required"])

    def test_rejected_and_disputed_are_summed(self) -> None:
        gate = semantic_fitness_independent_review_gate([
            {"verdict": "REJECT"},
            {"verdict": "REJECT"},
            {"verdict": "REVIEW"},
            {"verdict": "KEEP"},
            {"verdict": "KEEP"},
            {"verdict": "KEEP"},
            {"verdict": "KEEP"},
            {"verdict": "KEEP"},
        ])
        self.assertEqual(2, gate["rejected_phrase_count"])
        self.assertEqual(1, gate["disputed_phrase_count"])
        self.assertEqual(3, gate["non_keep_phrase_count"])
        self.assertTrue(gate["independent_review_required"])

    def test_zero_phrases_never_triggers(self) -> None:
        intake, candidate, primary = self._candidate_and_primary([])
        gate_artifact = build_semantic_fitness_review_gate(candidate, primary)
        gate = gate_artifact["independent_review_gate"]
        self.assertEqual(0, gate["total_phrase_count"])
        self.assertEqual(0.0, gate["non_keep_ratio"])
        self.assertFalse(gate["independent_review_required"])
        self.assertNotIn("independent_review_projection", gate_artifact)
        self.assertIsNone(gate_artifact["independent_review_projection_sha256"])
        resolved = build_resolved_semantic_fitness_review(candidate, primary)
        validation = validate_semantic_fitness_review(
            intake,
            PRODUCER_ID,
            resolved,
            TASK_CONTEXT,
        )
        self.assertEqual("pass", validation["status"], validation["blockers"])

    def test_morphology_and_word_order_equivalents_share_one_model_decision(self) -> None:
        intake = _intake(2)
        phrases = ["мониторинг бренда", "брендов мониторинга"]
        for index, phrase in enumerate(phrases):
            intake["full_input_inventory"][index]["text"] = phrase
            intake["source_row_inventory"][index]["raw_values"] = [phrase]
        _seal(intake, "contract_sha256")

        candidate = build_semantic_fitness_candidate(
            intake,
            PRODUCER_ID,
            TASK_CONTEXT,
        )

        self.assertEqual(1, candidate["model_review_projection"]["item_count"])
        self.assertEqual(1, len(candidate["deterministic_dispositions"]))
        duplicate = candidate["deterministic_dispositions"][0]
        self.assertEqual("DUPLICATE_OF", duplicate["action"])
        self.assertEqual(
            ["morphology_equivalent_source_item"],
            duplicate["reason_codes"],
        )
        primary = _primary_selection(candidate, ["KEEP"])
        resolved = build_resolved_semantic_fitness_review(candidate, primary)
        self.assertEqual(2, resolved["summary"]["KEEP"])
        self.assertEqual(
            resolved["items"][0]["semantic_concept"],
            resolved["items"][1]["semantic_concept"],
        )

    def test_cli_exposes_gate_and_resolve_boundaries(self) -> None:
        parser = build_parser()
        primary_args = parser.parse_args([
            "semantic-fitness-primary-project",
            "--candidate", "candidate.json",
            "--output", "primary-projection.json",
        ])
        self.assertEqual("semantic-fitness-primary-project", primary_args.command)
        gate_args = parser.parse_args([
            "semantic-fitness-review-gate",
            "--candidate", "candidate.json",
            "--primary-selection", "primary.json",
            "--output", "gate.json",
        ])
        self.assertEqual("semantic-fitness-review-gate", gate_args.command)
        independent_args = parser.parse_args([
            "semantic-fitness-independent-project",
            "--candidate", "candidate.json",
            "--primary-selection", "primary.json",
            "--output", "independent-projection.json",
        ])
        self.assertEqual(
            "semantic-fitness-independent-project",
            independent_args.command,
        )
        resolve_args = parser.parse_args([
            "semantic-fitness-resolve",
            "--candidate", "candidate.json",
            "--primary-selection", "primary.json",
            "--independent-review", "independent.json",
            "--output", "resolved.json",
        ])
        self.assertEqual("semantic-fitness-resolve", resolve_args.command)

    def test_low_path_nonkeep_phrase_does_not_leak_downstream(self) -> None:
        intake, candidate, primary = self._candidate_and_primary(
            ["REJECT", "REJECT", "REJECT"] + ["KEEP"] * 7
        )
        resolved = build_resolved_semantic_fitness_review(candidate, primary)
        excluded_id = candidate["items"][0]["item_id"]
        excluded_text = candidate["items"][0]["text"]
        kept_rows = [
            row for row in resolved["items"] if row["verdict"] == "KEEP"
        ]
        kept_ids = [row["item_id"] for row in kept_rows]
        kept_id = kept_ids[0]
        architecture = build_semantic_architecture_projection(
            intake,
            resolved,
            [
                {
                    "query_id": "query-excluded",
                    "text": excluded_text,
                    "intent": "informational",
                    "source_item_ids": [excluded_id],
                },
                {
                    "query_id": "query-kept",
                    "text": "релевантный запрос",
                    "intent": "informational",
                    "source_item_ids": [kept_id],
                },
            ],
        )
        self.assertEqual(
            ["query-kept"],
            [row["query_id"] for row in architecture["query_set"]],
        )

        source_by_id = {
            row["item_id"]: row for row in intake["full_input_inventory"]
        }
        design = {
            "schema_version": 3,
            "artifact_type": "semantic_design",
            "source_intake_sha256": intake["contract_sha256"],
            "producer_run_id": PRODUCER_ID,
            "mode": "standard",
            "task_context": dict(TASK_CONTEXT),
            "semantic_fitness_context": candidate["task_context"],
            "query_set": [{
                "query_id": "query-kept",
                "text": "релевантный запрос",
                "intent": "informational",
                "source_item_ids": [kept_id],
            }],
            "aspect_map": [{
                "aspect_id": "aspect-kept",
                "name": "Релевантный аспект",
                "reader_job": "Понять релевантную тему",
                "main_claim": "Тема помогает решить задачу читателя",
                "new_information": "Каждая идея связана с мониторингом",
                "source_item_ids": kept_ids,
            }],
            "ownership_map": [
                {
                    "item_id": item_id,
                    "aspect_id": "aspect-kept",
                    "disposition": "implement",
                    "reason": "Релевантная KEEP-фраза",
                    "target_blocks": ["block-kept"],
                }
                for item_id in kept_ids
            ],
            "sibling_exclusions": [],
            "semantic_strategy": {
                "summary": "Использовать только подтверждённые идеи.",
                "natural_use_rules": ["Формулировать фразы естественно."],
                "research_units": [{
                    "unit_id": "research-kept",
                    "aspect_id": "aspect-kept",
                    "block_title": "Подтверждённые идеи",
                    "research_question": "Какие факты раскрывают сохранённые идеи?",
                }],
            },
            "semantic_fitness_review": resolved,
            "coverage_contract": [
                {
                    "item_id": item_id,
                    "text": source_by_id[item_id]["text"],
                    "item_type": source_by_id[item_id]["item_type"],
                    "planned_action": "implement_or_improve",
                    "target_blocks": ["block-kept"],
                    "natural_use_rule": "Передать идею естественно.",
                    "semantic_concept": next(
                        row["semantic_concept"]
                        for row in kept_rows
                        if row["item_id"] == item_id
                    ),
                    "realization_policy": dict(PHRASE_REALIZATION_POLICY),
                }
                for item_id in kept_ids
            ],
            "blockers": [],
        }
        writer_pack = build_writer_ready_semantic_pack(intake, design)
        self.assertEqual(0, writer_pack["excluded_review_item_count"])
        self.assertEqual(0, writer_pack["unresolved_review_item_count"])
        self.assertNotIn(
            excluded_id,
            {
                source_id
                for field in ("queries", "aspects")
                for row in writer_pack[field]
                for source_id in row["source_item_ids"]
            },
        )
        self.assertNotIn(excluded_text, str(writer_pack["queries"]))
        self.assertNotIn(excluded_text, str(writer_pack["aspects"]))

        tampered_projection = deepcopy(architecture)
        tampered_projection["query_set"][0]["source_item_ids"] = [excluded_id]
        tampered_projection["query_set_sha256"] = stable_hash(
            tampered_projection["query_set"]
        )
        _seal(tampered_projection, "projection_sha256")
        projection_validation = validate_semantic_stage_projection(
            tampered_projection,
            expected_artifact_type="semantic_architecture_projection",
        )
        self.assertIn(
            "semantic_architecture_projection_query_nonkeep_source:1",
            projection_validation["blockers"],
        )

    def test_independent_projection_context_hash_is_bound(self) -> None:
        _, candidate, primary = self._candidate_and_primary(
            ["REJECT", "REVIEW", "REJECT", "REVIEW"] + ["KEEP"] * 6
        )
        projection = semantic_fitness_independent_review_projection(
            candidate,
            primary,
        )
        independent = _independent_review(projection)
        tampered_projection = deepcopy(projection)
        tampered_projection["frozen_primary_summary"]["REJECT"] = 999
        _seal(tampered_projection, "projection_sha256")
        independent["independent_review_projection_sha256"] = (
            tampered_projection["projection_sha256"]
        )
        _seal(independent, "independent_review_sha256")
        validation = validate_semantic_fitness_independent_review(
            candidate,
            primary,
            independent,
        )
        self.assertIn(
            "semantic_fitness_independent_projection_hash_mismatch",
            validation["blockers"],
        )

    def test_low_path_forbids_checker_only_identity_fields(self) -> None:
        _, candidate, primary = self._candidate_and_primary(
            ["REJECT"] + ["KEEP"] * 9
        )
        resolved = build_resolved_semantic_fitness_review(candidate, primary)
        checker = {
            "checker_run_id": "unneeded-checker",
            "candidate_sha256": candidate["candidate_sha256"],
            "candidate_hash_attested": True,
            "deterministic_verdict": "pass",
            "agent_verdict": "pass",
            "independent": True,
            "blind_first": True,
            "semantic_fitness_review": resolved,
            "semantic_fitness_runtime_attestation": {},
            "unresolved_blockers": [],
        }
        blockers = validate_checker_result(
            load_skill_contracts()["review-semantic-fitness"],
            PRODUCER_ID,
            checker,
        )
        for field in (
            "checker_run_id",
            "agent_verdict",
            "independent",
            "blind_first",
        ):
            self.assertIn(
                f"semantic_fitness_low_path_checker_field_forbidden:{field}",
                blockers,
            )

    def test_high_path_requires_exact_independent_checker_fields(self) -> None:
        _, candidate, primary = self._candidate_and_primary(
            ["REJECT", "REVIEW", "REJECT", "REVIEW"] + ["KEEP"] * 6
        )
        projection = semantic_fitness_independent_review_projection(
            candidate,
            primary,
        )
        resolved = build_resolved_semantic_fitness_review(
            candidate,
            primary,
            _independent_review(projection),
        )
        blockers = validate_checker_result(
            load_skill_contracts()["review-semantic-fitness"],
            PRODUCER_ID,
            {
                "candidate_sha256": candidate["candidate_sha256"],
                "candidate_hash_attested": True,
                "deterministic_verdict": "pass",
                "semantic_fitness_review": resolved,
                "semantic_fitness_runtime_attestation": {},
                "unresolved_blockers": [],
            },
        )
        self.assertIn("checker_run_id_missing", blockers)
        self.assertIn("agent_verdict_missing", blockers)
        self.assertIn("checker_independence_unproven", blockers)

    def test_runtime_identity_roles_follow_threshold_and_reject_tampering(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            work = Path(temporary)
            intake = _intake(10)
            run_root = _minimal_run(work, intake)
            producer, checker_identity = _issued_identities(run_root)
            candidate_payload = build_semantic_fitness_candidate(
                intake,
                producer["execution_id"],
                TASK_CONTEXT,
            )
            primary = _primary_selection(
                candidate_payload,
                ["REJECT"] + ["KEEP"] * 9,
            )
            resolved = build_resolved_semantic_fitness_review(
                candidate_payload,
                primary,
            )
            candidate_path = work / "low-candidate.json"
            write_json(candidate_path, candidate_payload)
            low_checker = {
                "candidate_sha256": sha256_file(candidate_path),
                "deterministic_verdict": "pass",
                "semantic_fitness_review": resolved,
                "unresolved_blockers": [],
            }
            with patch(
                "super_uk_content.run_pack.verify_run_integrity",
                return_value={"status": "pass", "blockers": []},
            ):
                with self.assertRaisesRegex(
                    ValueError,
                    "low_path_checker_run_id_forbidden",
                ):
                    record_step_attempt(
                        run_root,
                        "review-semantic-fitness",
                        producer["execution_id"],
                        candidate_path,
                        {**low_checker, "checker_run_id": checker_identity["execution_id"]},
                        producer_identity_token=producer["token"],
                    )
                with self.assertRaisesRegex(
                    PermissionError,
                    "low_path_checker_identity_token_forbidden",
                ):
                    record_step_attempt(
                        run_root,
                        "review-semantic-fitness",
                        producer["execution_id"],
                        candidate_path,
                        low_checker,
                        producer_identity_token=producer["token"],
                        checker_identity_token=checker_identity["token"],
                    )
                invalid_low_attempt = record_step_attempt(
                    run_root,
                    "review-semantic-fitness",
                    producer["execution_id"],
                    candidate_path,
                    {
                        **low_checker,
                        "agent_verdict": "pass",
                        "independent": True,
                    },
                    producer_identity_token=producer["token"],
                )
                low_attempt = record_step_attempt(
                    run_root,
                    "review-semantic-fitness",
                    producer["execution_id"],
                    candidate_path,
                    low_checker,
                    producer_identity_token=producer["token"],
                )
            self.assertEqual(
                "repair_required",
                invalid_low_attempt["decision"]["status"],
            )
            self.assertEqual("passed", low_attempt["decision"]["status"])
            self.assertEqual(2, low_attempt["execution_number"])
            self.assertEqual(
                {"ledger_sha256", "producer"},
                set(low_attempt["execution_identity_attestations"]),
            )

            ledger_path = run_root / "inputs" / "execution-identities.json"
            extended_ledger = read_data(ledger_path)
            extended_ledger, _ = issue_execution_identity(
                extended_ledger,
                "producer",
                label="later unrelated writer",
                issued_at="2026-08-26T12:00:02+00:00",
                _token="n" * 40,
            )
            write_json(ledger_path, extended_ledger)
            post_append_integrity = verify_run_integrity(run_root)
            self.assertFalse(
                any(
                    blocker.startswith(
                        "execution_identity_ledger_binding_mismatch:"
                    )
                    for blocker in post_append_integrity["blockers"]
                ),
                post_append_integrity["blockers"],
            )

            attempt_path = (
                run_root
                / "steps"
                / "review-semantic-fitness"
                / "attempt-2.yaml"
            )
            tampered = read_data(attempt_path)
            tampered["execution_identity_attestations"]["checker"] = {}
            _seal(tampered, "attempt_sha256")
            write_yaml(attempt_path, tampered)
            integrity = verify_run_integrity(run_root)
            self.assertIn(
                "execution_identity_attestation_roles_mismatch:"
                "steps/review-semantic-fitness/artifacts/candidate-2.json",
                integrity["blockers"],
            )

        with tempfile.TemporaryDirectory() as temporary:
            work = Path(temporary)
            intake = _intake(10)
            run_root = _minimal_run(work, intake)
            producer, checker_identity = _issued_identities(run_root)
            candidate_payload = build_semantic_fitness_candidate(
                intake,
                producer["execution_id"],
                TASK_CONTEXT,
            )
            primary = _primary_selection(
                candidate_payload,
                ["REJECT", "REVIEW", "REJECT", "REVIEW"] + ["KEEP"] * 6,
            )
            projection = semantic_fitness_independent_review_projection(
                candidate_payload,
                primary,
            )
            resolved = build_resolved_semantic_fitness_review(
                candidate_payload,
                primary,
                _independent_review(
                    projection,
                    reviewer_run_id=checker_identity["execution_id"],
                ),
            )
            candidate_path = work / "high-candidate.json"
            write_json(candidate_path, candidate_payload)
            high_checker = {
                "checker_run_id": checker_identity["execution_id"],
                "candidate_sha256": sha256_file(candidate_path),
                "deterministic_verdict": "pass",
                "agent_verdict": "pass",
                "independent": True,
                "semantic_fitness_review": resolved,
                "unresolved_blockers": [],
            }
            with patch(
                "super_uk_content.run_pack.verify_run_integrity",
                return_value={"status": "pass", "blockers": []},
            ):
                invalid_high_checker = dict(high_checker)
                invalid_high_checker.pop("agent_verdict")
                invalid_high_checker.pop("independent")
                invalid_high_attempt = record_step_attempt(
                    run_root,
                    "review-semantic-fitness",
                    producer["execution_id"],
                    candidate_path,
                    invalid_high_checker,
                    producer_identity_token=producer["token"],
                    checker_identity_token=checker_identity["token"],
                )
                high_attempt = record_step_attempt(
                    run_root,
                    "review-semantic-fitness",
                    producer["execution_id"],
                    candidate_path,
                    high_checker,
                    producer_identity_token=producer["token"],
                    checker_identity_token=checker_identity["token"],
                )
            self.assertEqual(
                "repair_required",
                invalid_high_attempt["decision"]["status"],
            )
            self.assertEqual("passed", high_attempt["decision"]["status"])
            self.assertEqual(2, high_attempt["execution_number"])
            self.assertEqual(
                {"ledger_sha256", "producer", "checker"},
                set(high_attempt["execution_identity_attestations"]),
            )


if __name__ == "__main__":
    unittest.main()

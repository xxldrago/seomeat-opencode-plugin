from __future__ import annotations

from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import yaml


SKILL_ROOT = Path(__file__).resolve().parents[3]
os.environ.setdefault(
    "SUPER_UK_SYSTEM_ROOT",
    str(SKILL_ROOT / "references" / "system"),
)

from super_uk_content.semantic_design import (
    PHRASE_REALIZATION_POLICY,
    ZONAL_LEMMA_REALIZATION_POLICY,
    _delivery_semantic_budget_spec,
    _select_delivery_budget_item_ids,
    build_semantic_architecture_projection,
    build_semantic_fitness_candidate,
    build_resolved_semantic_fitness_review,
    build_semantic_fitness_review_gate,
    build_semantic_query_projection,
    build_writer_ready_semantic_pack,
    normalize_semantic_query_collection,
    semantic_fitness_independent_review_projection,
    validate_semantic_design,
    validate_semantic_stage_projection,
    validate_writer_ready_semantic_pack,
)
from super_uk_content.cli import main as cli_main
from super_uk_content.semantic_redundancy import (
    prepare_redundancy_task,
    verify_redundancy_review,
)
from super_uk_content.utils import read_data, stable_hash, write_json


KEEP_ID = "tz-000000000000000000000001"
REJECT_ID = "tz-000000000000000000000002"
LEMMA_ID = "tz-000000000000000000000003"
DIRECTIVE_ID = "tz-000000000000000000000004"
VOLUME_ID = "tz-000000000000000000000005"
CONTEXT_ID = "tz-000000000000000000000006"
QUERY_CONTEXT_ID = "tz-000000000000000000000007"
TASK_ID = "tz-000000000000000000000008"
COMPETITOR_ID = "tz-000000000000000000000009"
IGNORED_ID = "tz-00000000000000000000000a"
ADVISORY_ID = "tz-00000000000000000000000b"
PRODUCER_ID = "semantic-producer-handoff-v2"
REVIEWER_ID = "semantic-reviewer-handoff-v2"
TASK_CONTEXT = {
    "family": "article",
    "operation": "create",
    "topic": "Мониторинг видимости бренда",
    "primary_intent": "Объяснить мониторинг видимости бренда",
    "reader_job": "Понять метод мониторинга",
    "audience": "маркетологи",
    "target_url": "",
    "content_shape": "short",
    "editorial_instructions": (
        "Исключить рейтинги генераторов и интерфейсный шум."
    ),
    "delivery_shape": "markdown",
    "language": "ru",
}


def _seal(payload: dict, field: str) -> dict:
    payload.pop(field, None)
    payload[field] = stable_hash(payload)
    return payload


def _item(item_id: str, item_type: str, text: str, order: int, **extra) -> dict:
    payload = {
        "item_id": item_id,
        "source_sheet": "Semantic",
        "source_row": order + 1,
        "source_column": "A",
        "source_line": 1,
        "source_order": order,
        "item_type": item_type,
        "text": text,
        "priority": "important" if item_type in {
            "recommended_phrase", "thematic_phrase", "zonal_lemma", "zone_directive"
        } else "context",
        "raw_delta": None,
        "planned_action": "implement_or_improve" if item_type in {
            "recommended_phrase", "thematic_phrase", "zonal_lemma", "zone_directive"
        } else "use_as_context",
        "reason": "fixture",
        "raw_value": {"raw_payload": "must never reach model projection"},
        "raw_record": {"source_row_payload": "must never reach model projection"},
    }
    payload.update(extra)
    return payload


def _intake() -> dict:
    inventory = [
        _item(KEEP_ID, "recommended_phrase", "мониторинг упоминаний бренда", 1),
        _item(REJECT_ID, "thematic_phrase", "могут знать", 2),
        _item(
            LEMMA_ID,
            "zonal_lemma",
            "видимость бренда",
            3,
            zone="TXT",
            importance=80.0,
        ),
        _item(
            DIRECTIVE_ID,
            "zone_directive",
            "видимость бренда",
            4,
            zone="TXT",
            parent_item_id=LEMMA_ID,
            raw_delta=1.0,
            zone_delta=1.0,
        ),
        _item(
            VOLUME_ID,
            "zone_volume_guidance",
            "article",
            5,
            metric="words",
            raw_delta=120.0,
            planned_action="use_as_corridor",
            raw_record={
                "competitor_value": 1200,
                "our_value": 1080,
                "comment": "soft corridor",
                "raw_payload": "hidden",
            },
        ),
        _item(CONTEXT_ID, "source_preamble", "Материал для блога", 6),
        _item(QUERY_CONTEXT_ID, "query_context", "видимость бренда в AI", 7),
        _item(TASK_ID, "task_identity", "Статья о мониторинге", 8),
        _item(COMPETITOR_ID, "competitor_evidence", "example.org", 9),
        _item(
            IGNORED_ID,
            "ignored_sheet_row",
            "Aspect Clusters row",
            10,
            planned_action="ignored",
        ),
        _item(
            ADVISORY_ID,
            "advisory_diagnostic",
            "Optimization Comparison",
            11,
            planned_action="advisory_only",
        ),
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
        "term_disposition_seed": [{"item_id": row["item_id"]} for row in inventory],
        "inventory_is_truncated": False,
        "reconciliation": {
            "non_header_source_rows": len(rows),
            "raw_atoms": len(inventory),
            "normalized_items": len(inventory),
            "disposition_rows": len(inventory),
            "unaccounted_rows": [],
        },
        "blockers": [],
    }
    return _seal(payload, "contract_sha256")


def _review(
    intake: dict,
    task_context: dict | None = None,
) -> tuple[dict, dict]:
    context = task_context or TASK_CONTEXT
    candidate = build_semantic_fitness_candidate(intake, PRODUCER_ID, context)
    projection = candidate["model_review_projection"]
    primary = {
        "schema_version": 1,
        "artifact_type": "semantic_fitness_model_review",
        "model_review_projection_sha256": projection["projection_sha256"],
        "reviewer_run_id": PRODUCER_ID,
        "reviewer_identity": "semantic step owner",
        "independent": False,
        "items": [
            {
                "item_id": KEEP_ID,
                "text": "мониторинг упоминаний бренда",
                "item_type": "recommended_phrase",
                "verdict": "KEEP",
                "reason_codes": ["semantic_concept_recoverable", "topic_relevant"],
                "semantic_concept": "отслеживание упоминаний бренда в ответах AI",
                "reviewer_note": (
                    "Мониторинг упоминаний бренда соответствует теме материала."
                ),
            },
        ],
        "summary": {"total": 1, "KEEP": 1, "REVIEW": 0, "REJECT": 0},
    }
    _seal(primary, "model_review_sha256")
    gate = build_semantic_fitness_review_gate(candidate, primary)
    if not gate["independent_review_required"]:
        return candidate, build_resolved_semantic_fitness_review(candidate, primary)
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
        "reviewer_run_id": REVIEWER_ID,
        "reviewer_identity": "fresh semantic reviewer",
        "independent": True,
        "items": [{
            "item_id": row["item_id"],
            "text": row["text"],
            "item_type": row["item_type"],
            "primary_verdict": row["primary_verdict"],
            "verdict": "REJECT",
            "reason_codes": ["off_topic"],
            "semantic_concept": None,
            "reviewer_note": (
                f"Фраза «{row['text']}» не содержит предметной идеи."
            ),
        } for row in independent_projection["items"]],
        "summary": {
            "total": len(independent_projection["items"]),
            "KEEP": 0,
            "REVIEW": 0,
            "REJECT": len(independent_projection["items"]),
        },
    }
    _seal(independent, "independent_review_sha256")
    return candidate, build_resolved_semantic_fitness_review(
        candidate,
        primary,
        independent,
    )


def _redundancy_report(aspects: list[dict]) -> dict:
    task = prepare_redundancy_task(
        phase="semantic_architecture",
        producer_run_id=PRODUCER_ID,
        raw_units={"artifact_type": "semantic_design", "aspect_map": aspects},
    )
    review = {
        "artifact_type": "semantic_redundancy_review",
        "task_sha256": task["task_sha256"],
        "candidate_sha256": task["candidate_sha256"],
        "execution_mode": "dedicated_host_subagent",
        "reviewer_role": "semantic_redundancy_reviewer",
        "fresh_context": True,
        "full_candidate_received": True,
        "reviewer_run_id": "redundancy-reviewer-handoff-v2",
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
                "rationale": "The aspects answer different reader jobs.",
            }
            for row in task["required_pairs"]
        ],
        "repair_lineage": [],
    }
    return verify_redundancy_review(task, review)


def _design(intake: dict, task_context: dict | None = None) -> dict:
    context = dict(task_context or TASK_CONTEXT)
    candidate, review = _review(intake, context)
    aspects = [
        {
            "aspect_id": "aspect-monitoring",
            "name": "Мониторинг видимости",
            "reader_job": "Понять, что отслеживать",
            "main_claim": "Нужно отслеживать присутствие бренда в ответах AI",
            "new_information": "Сигнал связывается с конкретным ответом и периодом",
            "source_item_ids": [KEEP_ID],
        },
        {
            "aspect_id": "aspect-application",
            "name": "Применение результатов",
            "reader_job": "Понять, как использовать сигнал",
            "main_claim": "Результат мониторинга должен вести к приоритету действий",
            "new_information": "Приоритет зависит от зоны и выраженности дефицита",
            "source_item_ids": [LEMMA_ID],
        },
    ]
    ownership = [
        {
            "item_id": item_id,
            "aspect_id": (
                "aspect-application" if item_id == LEMMA_ID else "aspect-monitoring"
            ),
            "disposition": "implement",
            "reason": "Actionable semantic requirement",
            "target_blocks": ["block-monitoring"],
        }
        for item_id in (KEEP_ID, LEMMA_ID)
    ]
    coverage = [
        {
            "item_id": KEEP_ID,
            "text": "мониторинг упоминаний бренда",
            "item_type": "recommended_phrase",
            "planned_action": "implement_or_improve",
            "target_blocks": ["block-monitoring"],
            "natural_use_rule": "Express the idea naturally in the monitoring block.",
            "semantic_concept": "отслеживание упоминаний бренда в ответах AI",
            "realization_policy": dict(PHRASE_REALIZATION_POLICY),
        },
        {
            "item_id": LEMMA_ID,
            "text": "видимость бренда",
            "item_type": "zonal_lemma",
            "planned_action": "implement_or_improve",
            "target_blocks": ["block-monitoring"],
            "natural_use_rule": "Cover the lemma in the assigned zone.",
            "semantic_concept": "видимость бренда",
            "realization_policy": dict(ZONAL_LEMMA_REALIZATION_POLICY),
        },
    ]
    return {
        "schema_version": 3,
        "artifact_type": "semantic_design",
        "source_intake_sha256": intake["contract_sha256"],
        "producer_run_id": PRODUCER_ID,
        "mode": "standard",
        "task_context": context,
        "semantic_fitness_context": candidate["task_context"],
        "query_set": [
            {
                "query_id": "query-1",
                "text": "как мониторить видимость бренда в AI",
                "intent": "informational",
                "source_item_ids": [KEEP_ID],
                "raw_payload": "must not be copied",
            }
        ],
        "aspect_map": aspects,
        "ownership_map": ownership,
        "sibling_exclusions": [],
        "semantic_strategy": {
            "summary": "Explain monitoring from signal to action.",
            "natural_use_rules": ["Prefer one clear realization per idea."],
            "research_units": [
                {
                    "unit_id": "research-monitoring",
                    "aspect_id": "aspect-monitoring",
                    "block_title": "Monitoring signals",
                    "research_question": "Which signals distinguish AI visibility?",
                },
                {
                    "unit_id": "research-application",
                    "aspect_id": "aspect-application",
                    "block_title": "Applying findings",
                    "research_question": "How should monitoring findings guide action?",
                },
            ],
        },
        "semantic_fitness_review": review,
        "coverage_contract": coverage,
        "blockers": [],
    }


def _large_architecture_fixture(
    *,
    lemma_count: int = 80,
    directives_per_lemma: int = 4,
    task_context: dict | None = None,
) -> tuple[dict, dict, list[str], list[str]]:
    intake = _intake()
    inventory = intake["full_input_inventory"]
    lemma_ids: list[str] = []
    directive_ids: list[str] = []
    source_order = len(inventory) + 1
    for lemma_index in range(lemma_count):
        lemma_id = f"tz-synthetic-lemma-{lemma_index:04d}"
        lemma_ids.append(lemma_id)
        inventory.append(_item(
            lemma_id,
            "zonal_lemma",
            f"уникальная остаточная лемма {lemma_index}",
            source_order,
            zone="TXT",
            importance=80.0,
        ))
        source_order += 1
        for directive_index in range(directives_per_lemma):
            directive_id = (
                f"tz-synthetic-directive-{lemma_index:04d}-{directive_index:02d}"
            )
            directive_ids.append(directive_id)
            inventory.append(_item(
                directive_id,
                "zone_directive",
                f"уникальная остаточная лемма {lemma_index}",
                source_order,
                zone="TXT",
                parent_item_id=lemma_id,
                raw_delta=1.0,
                zone_delta=1.0,
            ))
            source_order += 1

    intake["source_row_inventory"] = [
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
    intake["term_disposition_seed"] = [
        {"item_id": row["item_id"]} for row in inventory
    ]
    intake["reconciliation"] = {
        "non_header_source_rows": len(inventory),
        "raw_atoms": len(inventory),
        "normalized_items": len(inventory),
        "disposition_rows": len(inventory),
        "unaccounted_rows": [],
    }
    _seal(intake, "contract_sha256")

    design = _design(intake, task_context)
    design["aspect_map"][0]["source_item_ids"].extend(lemma_ids)
    for lemma_id in lemma_ids:
        source = next(row for row in inventory if row["item_id"] == lemma_id)
        design["ownership_map"].append({
            "item_id": lemma_id,
            "aspect_id": "aspect-monitoring",
            "disposition": "implement",
            "reason": "Residual writer-controlled lemma.",
            "target_blocks": ["block-monitoring"],
        })
        design["coverage_contract"].append({
            "item_id": lemma_id,
            "text": source["text"],
            "item_type": "zonal_lemma",
            "planned_action": "implement_or_improve",
            "target_blocks": ["block-monitoring"],
            "natural_use_rule": "Use naturally in the assigned writer zone.",
            "semantic_concept": source["text"],
            "realization_policy": dict(ZONAL_LEMMA_REALIZATION_POLICY),
        })
    return intake, design, lemma_ids, directive_ids


def _all_keys(value) -> set[str]:
    if isinstance(value, dict):
        keys = {str(key).lower() for key in value}
        for nested in value.values():
            keys.update(_all_keys(nested))
        return keys
    if isinstance(value, list):
        keys: set[str] = set()
        for nested in value:
            keys.update(_all_keys(nested))
        return keys
    return set()


class SemanticHandoffV2Tests(unittest.TestCase):
    def setUp(self) -> None:
        self.intake = _intake()
        self.design = _design(self.intake)

    def test_query_and_architecture_projections_are_compact_and_reconciled(self) -> None:
        query_projection = build_semantic_query_projection(
            self.intake,
            {**TASK_CONTEXT, "raw_payload": "hidden"},
        )
        architecture_projection = build_semantic_architecture_projection(
            self.intake,
            self.design["semantic_fitness_review"],
            self.design["query_set"],
            {
                "summary": "Intent-aligned competitor sample.",
                "content_gaps": [
                    {"message": "Explain monitoring cadence", "raw_payload": "hidden"}
                ],
                "raw_rows": [{"secret": True}],
            },
        )

        forbidden = {
            "raw", "raw_value", "raw_values", "raw_record", "raw_payload",
            "payload", "source_row_inventory", "full_input_inventory",
            "term_disposition_seed", "raw_rows",
        }
        self.assertFalse(_all_keys(query_projection) & forbidden)
        self.assertFalse(_all_keys(architecture_projection) & forbidden)
        self.assertEqual(
            query_projection["reconciliation"]["source_item_count"],
            query_projection["reconciliation"]["reconciled_item_count"],
        )
        self.assertEqual(
            architecture_projection["reconciliation"]["source_item_count"],
            architecture_projection["reconciliation"]["reconciled_item_count"],
        )
        architecture_ids = {
            row["item_id"] for row in architecture_projection["semantic_items"]
        }
        self.assertEqual({KEEP_ID, LEMMA_ID}, architecture_ids)
        self.assertFalse(any(
            row.get("item_type") == "zone_directive"
            for row in architecture_projection["semantic_items"]
        ))
        self.assertTrue(
            architecture_projection["projection_policy"][
                "source_items_are_provenance_not_occurrence_quotas"
            ]
        )
        self.assertTrue(
            architecture_projection["projection_policy"][
                "equivalent_requirements_may_share_one_realization"
            ]
        )
        self.assertTrue(
            architecture_projection["projection_policy"][
                "item_count_alone_never_creates_density_blocker"
            ]
        )
        self.assertNotIn(REJECT_ID, architecture_ids)
        self.assertEqual(
            stable_hash({
                key: value
                for key, value in architecture_projection.items()
                if key != "projection_sha256"
            }),
            architecture_projection["projection_sha256"],
        )
        self.assertEqual(
            "pass",
            validate_semantic_stage_projection(
                query_projection,
                source_intake=self.intake,
            )["status"],
        )
        self.assertEqual(
            "pass",
            validate_semantic_stage_projection(architecture_projection)["status"],
        )

    def test_large_architecture_projection_omits_and_restores_runtime_directives(self) -> None:
        intake, design, lemma_ids, directive_ids = _large_architecture_fixture()
        projection = build_semantic_architecture_projection(
            intake,
            design["semantic_fitness_review"],
            design["query_set"],
        )

        projected_ids = {
            row["item_id"] for row in projection["semantic_items"]
        }
        self.assertTrue(set(lemma_ids) <= projected_ids)
        self.assertFalse(set(directive_ids) & projected_ids)
        self.assertFalse(any(
            row.get("item_type") == "zone_directive"
            for row in projection["semantic_items"]
        ))
        self.assertEqual(
            len(intake["full_input_inventory"]),
            projection["reconciliation"]["reconciled_item_count"],
        )

        naive_rows = [
            {
                key: row.get(key)
                for key in (
                    "item_id",
                    "item_type",
                    "text",
                    "priority",
                    "planned_action",
                    "source_order",
                    "raw_delta",
                    "importance",
                    "zone",
                    "parent_item_id",
                )
            }
            for row in intake["full_input_inventory"]
            if row.get("item_type") in {
                "zonal_lemma",
                "zone_directive",
                "recommended_phrase",
                "thematic_phrase",
            }
        ]
        compact_size = len(json.dumps(projection, ensure_ascii=False))
        naive_size = len(json.dumps(naive_rows, ensure_ascii=False))
        self.assertLess(compact_size, naive_size // 2)

        writer_pack = build_writer_ready_semantic_pack(intake, design)
        restored_directive_ids = {
            row["item_id"] for row in writer_pack["zone_directives"]
        }
        selected_lemma_ids = {
            row["item_id"] for row in writer_pack["zonal_lemmas"]
        }
        expected_directive_ids = {
            row["item_id"]
            for row in intake["full_input_inventory"]
            if row.get("item_type") == "zone_directive"
            and row.get("parent_item_id") in selected_lemma_ids
        }
        self.assertEqual(expected_directive_ids, restored_directive_ids)
        self.assertTrue(restored_directive_ids <= set(directive_ids) | {DIRECTIVE_ID})
        self.assertEqual(
            "pass",
            validate_writer_ready_semantic_pack(
                writer_pack,
                intake=intake,
                design=design,
            )["status"],
        )

    def test_explicit_word_limit_caps_residual_writer_obligations(self) -> None:
        task_context = {
            **TASK_CONTEXT,
            "constraints": {
                "word_count": {"min_words": 600, "max_words": 800},
            },
        }
        intake, design, _, _ = _large_architecture_fixture(
            task_context=task_context,
        )

        writer_pack = build_writer_ready_semantic_pack(intake, design)
        budget = writer_pack["delivery_semantic_budget"]
        budget_exclusions = [
            row
            for row in writer_pack["strategy_exclusions"]
            if row["origin"] == "delivery_budget"
        ]

        self.assertEqual("applied", budget["status"])
        self.assertEqual(33, budget["combined_obligation_limit"])
        self.assertEqual(22, budget["phrase_limit"])
        self.assertEqual(11, budget["residual_lemma_limit"])
        self.assertEqual(32, budget["effective_residual_lemma_limit"])
        self.assertEqual(32, len(writer_pack["zonal_lemmas"]))
        self.assertEqual(49, budget["budget_excluded_residual_lemma_count"])
        self.assertEqual(49, len(budget_exclusions))
        self.assertTrue(all(
            row["item_type"] == "zonal_lemma" for row in budget_exclusions
        ))
        self.assertFalse(any(
            row["origin"] == "delivery_budget"
            for row in writer_pack["strategy_review_projection"][
                "existing_exclusions"
            ]
        ))
        self.assertEqual(
            task_context["constraints"],
            writer_pack["task_context"]["constraints"],
        )
        self.assertEqual(
            "pass",
            validate_writer_ready_semantic_pack(
                writer_pack,
                intake=intake,
                design=design,
            )["status"],
        )
        self.assertEqual(
            writer_pack,
            build_writer_ready_semantic_pack(intake, design),
        )

    def test_short_shape_without_numeric_limit_gets_compact_budget(self) -> None:
        budget = _delivery_semantic_budget_spec({
            "content_shape": "short_practical_guide",
            "constraints": {},
        })

        self.assertEqual("applied", budget["status"])
        self.assertEqual("short_content_shape_budget", budget["reason"])
        self.assertEqual(800, budget["word_count"]["max_words"])
        self.assertEqual(33, budget["combined_obligation_limit"])

    def test_delivery_budget_phrase_selection_is_bounded_and_aspect_aware(self) -> None:
        budget = _delivery_semantic_budget_spec({
            "constraints": {
                "word_count": {"min_words": 600, "max_words": 800},
            },
        })
        candidates = [
            {
                "item_id": f"phrase-{index:03d}",
                "source_order": index,
                "importance": 100 - index,
                "raw_delta": index % 5,
            }
            for index in range(75)
        ]
        ownership = {
            row["item_id"]: {"aspect_id": f"aspect-{index % 8}"}
            for index, row in enumerate(candidates)
        }
        fitness = {
            row["item_id"]: {"reason_codes": ["topic_relevant"]}
            for row in candidates
        }

        selected = _select_delivery_budget_item_ids(
            candidates,
            limit=budget["phrase_limit"],
            ownership_by_id=ownership,
            fitness_by_id=fitness,
            main_ids={"phrase-074"},
        )

        self.assertEqual(22, len(selected))
        self.assertIn("phrase-074", selected)
        self.assertEqual(
            {f"aspect-{index}" for index in range(8)},
            {ownership[item_id]["aspect_id"] for item_id in selected},
        )
        self.assertEqual(
            selected,
            _select_delivery_budget_item_ids(
                candidates,
                limit=budget["phrase_limit"],
                ownership_by_id=ownership,
                fitness_by_id=fitness,
                main_ids={"phrase-074"},
            ),
        )

    def test_delivery_budget_deduplicates_phrase_concepts_within_aspect(self) -> None:
        candidates = [
            {"item_id": "a-1", "text": "phrase one", "importance": 80},
            {"item_id": "a-2", "text": "phrase two", "importance": 70},
            {"item_id": "b-1", "text": "phrase three", "importance": 60},
        ]
        ownership = {
            "a-1": {"aspect_id": "aspect-a"},
            "a-2": {"aspect_id": "aspect-a"},
            "b-1": {"aspect_id": "aspect-b"},
        }
        fitness = {
            item_id: {
                "reason_codes": ["topic_relevant"],
                "semantic_concept": "shared concept",
            }
            for item_id in ownership
        }

        selected = _select_delivery_budget_item_ids(
            candidates,
            limit=10,
            ownership_by_id=ownership,
            fitness_by_id=fitness,
            main_ids=set(),
            deduplicate_concepts=True,
        )

        self.assertEqual({"a-1", "b-1"}, selected)

    def test_architecture_projection_accepts_supported_query_containers(self) -> None:
        canonical_row = {
            "query_id": "query-canonical",
            "text": "как измерять видимость бренда",
            "intent": "informational",
            "source_item_ids": [KEEP_ID],
        }
        article_row = {
            "query_id": "query-article",
            "query": "как анализировать упоминания бренда",
            "intent_class": "how-to",
            "source_item_ids": [KEEP_ID],
            "route_specific_metadata": "not projected",
        }
        cases = (
            ([canonical_row], "query-canonical"),
            ({"query_set": [canonical_row]}, "query-canonical"),
            ({"queries": [canonical_row]}, "query-canonical"),
            ({"query_inventory": [article_row]}, "query-article"),
        )
        for collection, expected_id in cases:
            with self.subTest(collection=type(collection).__name__, query=expected_id):
                projection = build_semantic_architecture_projection(
                    self.intake,
                    self.design["semantic_fitness_review"],
                    collection,
                )
                self.assertEqual([expected_id], [
                    row["query_id"] for row in projection["query_set"]
                ])
                self.assertEqual(
                    stable_hash(projection["query_set"]),
                    projection["query_set_sha256"],
                )
                self.assertNotIn(
                    "route_specific_metadata",
                    projection["query_set"][0],
                )

    def test_architecture_projection_rejects_unknown_or_ambiguous_container(self) -> None:
        with self.assertRaisesRegex(
            ValueError,
            "semantic_query_collection_container_unknown",
        ):
            normalize_semantic_query_collection({"query_rows": []})
        with self.assertRaisesRegex(
            ValueError,
            "semantic_query_collection_container_ambiguous",
        ):
            normalize_semantic_query_collection({
                "query_set": [],
                "query_inventory": [],
            })

    def test_query_collection_rejects_malformed_rows(self) -> None:
        cases = (
            (
                ["not-an-object"],
                "semantic_query_collection_row_object_required:0",
            ),
            (
                [{
                    "query_id": "query-1",
                    "query": "запрос",
                    "intent_class": "informational",
                    "source_item_ids": KEEP_ID,
                }],
                "semantic_query_collection_row_source_item_ids_list_required:0",
            ),
            (
                [{
                    "query_id": "query-1",
                    "intent_class": "informational",
                    "source_item_ids": [KEEP_ID],
                }],
                "semantic_query_collection_row_text_required:0",
            ),
            (
                [{
                    "query_id": "",
                    "query": "запрос",
                    "intent_class": "informational",
                    "source_item_ids": [KEEP_ID],
                }],
                "semantic_query_collection_row_query_id_nonempty_required:0",
            ),
            (
                [{
                    "query_id": "query-1",
                    "query": "",
                    "intent_class": "informational",
                    "source_item_ids": [KEEP_ID],
                }],
                "semantic_query_collection_row_text_nonempty_required:0",
            ),
            (
                [{
                    "query_id": "query-1",
                    "query": "запрос",
                    "intent_class": "",
                    "source_item_ids": [KEEP_ID],
                }],
                "semantic_query_collection_row_intent_nonempty_required:0",
            ),
            (
                [{
                    "query_id": "query-1",
                    "query": "запрос",
                    "intent_class": "informational",
                    "source_item_ids": [],
                }],
                "semantic_query_collection_row_source_item_ids_nonempty_required:0",
            ),
            (
                [{
                    "query_id": "query-1",
                    "query": "запрос",
                    "intent_class": "informational",
                    "source_item_ids": [KEEP_ID, ""],
                }],
                "semantic_query_collection_row_source_item_ids_nonempty_strings_required:0",
            ),
            (
                [{
                    "query_id": "query-1",
                    "query": "запрос",
                    "intent_class": "informational",
                    "source_item_ids": [KEEP_ID, KEEP_ID],
                }],
                "semantic_query_collection_row_source_item_ids_unique_required:0",
            ),
        )
        for collection, expected_error in cases:
            with self.subTest(expected_error=expected_error):
                with self.assertRaisesRegex(ValueError, expected_error):
                    normalize_semantic_query_collection(collection)

    def test_cli_does_not_write_projection_for_empty_accepted_query_row(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            intake_path = root / "intake.json"
            review_path = root / "review.json"
            query_path = root / "queries.json"
            output_path = root / "architecture.json"
            write_json(intake_path, self.intake)
            write_json(review_path, self.design["semantic_fitness_review"])
            write_json(query_path, {
                "query_inventory": [{
                    "query_id": "query-empty",
                    "query": "",
                    "intent_class": "informational",
                    "source_item_ids": [KEEP_ID],
                }]
            })

            with self.assertRaisesRegex(
                ValueError,
                "semantic_query_collection_row_text_nonempty_required:0",
            ):
                cli_main([
                    "semantic-architecture-project",
                    "--intake", str(intake_path),
                    "--review", str(review_path),
                    "--query-set", str(query_path),
                    "--output", str(output_path),
                ])

            self.assertFalse(output_path.exists())

    def test_article_query_inventory_survives_cli_projection_and_keep_pruning(self) -> None:
        article_rows = [
            {
                "query_id": f"query-article-{index:02d}",
                "query": f"исследовательский запрос {index}",
                "intent_class": "informational",
                "source_item_ids": [KEEP_ID],
                "recommended_phrase_item_ids": [KEEP_ID],
            }
            for index in range(1, 24)
        ]
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            intake_path = root / "intake.json"
            review_path = root / "review.json"
            query_path = root / "queries.json"
            output_path = root / "architecture.json"
            write_json(intake_path, self.intake)
            write_json(review_path, self.design["semantic_fitness_review"])
            write_json(query_path, {"query_inventory": article_rows})
            stdout = io.StringIO()
            with redirect_stdout(stdout):
                cli_main([
                    "semantic-architecture-project",
                    "--intake", str(intake_path),
                    "--review", str(review_path),
                    "--query-set", str(query_path),
                    "--output", str(output_path),
                ])
            receipt = json.loads(stdout.getvalue())
            projection = read_data(output_path)

        self.assertEqual("written", receipt["status"])
        self.assertEqual(23, len(projection["query_set"]))
        self.assertEqual(
            stable_hash(projection["query_set"]),
            projection["query_set_sha256"],
        )
        self.assertTrue(all(
            set(row) == {"query_id", "text", "intent", "source_item_ids"}
            for row in projection["query_set"]
        ))
        self.assertEqual(
            "исследовательский запрос 1",
            projection["query_set"][0]["text"],
        )
        self.assertEqual(
            "informational",
            projection["query_set"][0]["intent"],
        )

    def test_architecture_projection_schema_matches_runtime_reconciliation(self) -> None:
        projection = build_semantic_architecture_projection(
            self.intake,
            self.design["semantic_fitness_review"],
            self.design["query_set"],
        )
        schema_path = (
            SKILL_ROOT
            / "references"
            / "system"
            / "schemas"
            / "semantic-architecture-projection.schema.json"
        )
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        definition = schema["$defs"]["architectureReconciliation"]
        reconciliation = projection["reconciliation"]

        self.assertEqual(
            {"$ref": "#/$defs/architectureReconciliation"},
            schema["properties"]["reconciliation"],
        )
        self.assertEqual(set(definition["required"]), set(reconciliation))
        self.assertEqual(set(definition["properties"]), set(reconciliation))
        self.assertEqual(
            reconciliation["source_item_count"],
            reconciliation["model_item_count"]
            + reconciliation["auto_disposed_item_count"],
        )

    def test_architecture_builder_fails_if_its_projection_does_not_self_validate(self) -> None:
        with patch(
            "super_uk_content.semantic_design.validate_semantic_stage_projection",
            return_value={"status": "fail", "blockers": ["forced_regression"]},
        ):
            with self.assertRaisesRegex(
                ValueError,
                "semantic_architecture_projection_self_validation_failed",
            ):
                build_semantic_architecture_projection(
                    self.intake,
                    self.design["semantic_fitness_review"],
                    self.design["query_set"],
                )

    def test_validator_auto_disposes_service_items_without_model_ownership(self) -> None:
        result = validate_semantic_design(self.intake, self.design)
        self.assertEqual("pass", result["status"], result["blockers"])
        self.assertEqual(2, result["owned_item_count"])
        self.assertEqual(len(self.intake["full_input_inventory"]), result["reconciled_item_count"])
        self.assertGreaterEqual(result["auto_disposed_item_count"], 1)

    def test_writer_pack_carries_complete_handoff_and_filters_phrase_verdicts(self) -> None:
        pack = build_writer_ready_semantic_pack(self.intake, self.design)

        self.assertEqual(2, pack["schema_version"])
        self.assertEqual("writer_ready_semantic_pack", pack["artifact_type"])
        self.assertEqual([LEMMA_ID], [row["item_id"] for row in pack["zonal_lemmas"]])
        self.assertEqual(
            [DIRECTIVE_ID], [row["item_id"] for row in pack["zone_directives"]]
        )
        self.assertEqual([KEEP_ID], [row["item_id"] for row in pack["phrases"]])
        self.assertEqual([KEEP_ID], [row["item_id"] for row in pack["semantic_concepts"]])
        self.assertEqual([VOLUME_ID], [row["item_id"] for row in pack["volume_guidance"]])
        self.assertNotIn(REJECT_ID, json.dumps(pack, ensure_ascii=False))
        self.assertTrue(pack["ownership"])
        self.assertTrue(pack["coverage"])
        self.assertTrue(pack["aspects"])
        self.assertTrue(pack["queries"])
        self.assertNotIn("realization_policy", pack["items"][0])
        self.assertEqual(PHRASE_REALIZATION_POLICY, pack["phrase_realization_policy"])
        self.assertEqual(
            ZONAL_LEMMA_REALIZATION_POLICY,
            pack["zonal_lemma_realization_policy"],
        )
        self.assertEqual(
            stable_hash({key: value for key, value in pack.items() if key != "export_sha256"}),
            pack["export_sha256"],
        )
        self.assertEqual("pass", validate_writer_ready_semantic_pack(pack)["status"])

    def test_contracts_use_projections_and_writer_pack(self) -> None:
        registry_path = (
            SKILL_ROOT / "references" / "system" / "registry" / "skill-contracts.yaml"
        )
        contracts = {
            row["id"]: row
            for row in yaml.safe_load(registry_path.read_text(encoding="utf-8"))["skills"]
        }

        self.assertEqual(
            ["semantic_query_projection"],
            contracts["build-semantic-query-set"]["inputs"],
        )
        self.assertEqual(
            ["semantic_architecture_projection"],
            contracts["analyze-semantic-architecture"]["inputs"],
        )
        self.assertIn(
            "writer_semantic_projection_bound_to_writer_ready_semantic_pack",
            contracts["build-content-blueprint"]["inputs"],
        )
        self.assertNotIn("source_tz", contracts["verify-semantic-output"]["inputs"])
        self.assertNotIn("seo_tz_contract", contracts["verify-semantic-output"]["inputs"])
        self.assertIn(
            "writer_ready_semantic_pack",
            contracts["verify-semantic-output"]["inputs"],
        )

    def test_new_handoff_schemas_are_valid_json(self) -> None:
        schema_root = SKILL_ROOT / "references" / "system" / "schemas"
        for name in (
            "semantic-query-projection.schema.json",
            "semantic-architecture-projection.schema.json",
            "writer-ready-semantic-pack.schema.json",
        ):
            payload = json.loads((schema_root / name).read_text(encoding="utf-8"))
            self.assertEqual(
                "https://json-schema.org/draft/2020-12/schema",
                payload["$schema"],
            )


if __name__ == "__main__":
    unittest.main()

from __future__ import annotations

import copy
import json
import os
from pathlib import Path
import sys
import unittest


TEST_ROOT = Path(__file__).resolve().parent
RUNTIME_ROOT = TEST_ROOT.parent
SKILL_ROOT = Path(__file__).resolve().parents[3]
for import_root in (TEST_ROOT, RUNTIME_ROOT):
    if str(import_root) not in sys.path:
        sys.path.insert(0, str(import_root))
os.environ.setdefault(
    "SUPER_UK_SYSTEM_ROOT",
    str(SKILL_ROOT / "references" / "system"),
)

from super_uk_content.completion_report import (
    build_tz_completion_report,
    render_tz_completion_report_markdown,
    validate_tz_completion_report,
)
from super_uk_content.semantic_design import (
    build_final_semantic_reconciliation,
    build_writer_ready_semantic_pack,
)
from super_uk_content.utils import sha256_bytes, stable_hash
from test_semantic_handoff_v2 import KEEP_ID, LEMMA_ID, REJECT_ID, _design, _intake


FINAL_REVIEWER = "completion-report-independent-reviewer"


def _coverage(
    *,
    phrase_verdict: str = "COVERED",
    lemma_covered: bool = True,
    evidence_quote: str | None = None,
    evidence_section_id: str | None = None,
    evidence_occurrence: int | None = None,
) -> dict:
    phrase = {
        "item_id": KEEP_ID,
        "status": "diagnostic",
        "covered": False,
        "method": "missing",
        "diagnostic_match": False,
        "deterministic_role": "diagnostic",
        "semantic_review_verdict": phrase_verdict,
        "semantic_review_independent": True,
        "semantic_reviewer_run_id": FINAL_REVIEWER,
    }
    if evidence_quote is not None:
        phrase["semantic_evidence_quote"] = evidence_quote
    if evidence_section_id is not None:
        phrase["semantic_evidence_section_id"] = evidence_section_id
    if evidence_occurrence is not None:
        phrase["semantic_evidence_occurrence"] = evidence_occurrence
    return {
        "artifact_type": "semantic_coverage_report",
        "rows": [
            phrase,
            {
                "item_id": LEMMA_ID,
                "status": "covered" if lemma_covered else "missing",
                "covered": lemma_covered,
                "method": "normalized_zonal_lemma_gate",
                "deterministic_role": "hard_gate",
            },
        ],
    }


class TzCompletionReportV152Tests(unittest.TestCase):
    def setUp(self) -> None:
        self.intake = _intake()
        self.design = _design(self.intake)
        self.pack = build_writer_ready_semantic_pack(self.intake, self.design)

    def _reconciliation(self, text: str, coverage: dict) -> dict:
        return build_final_semantic_reconciliation(
            self.intake,
            self.design,
            self.pack,
            coverage,
            sha256_bytes(text.encode("utf-8")),
        )

    def _report(self, text: str, coverage: dict, **kwargs) -> dict:
        return build_tz_completion_report(
            text,
            **self._dependencies(text, coverage),
            **kwargs,
        )

    def _dependencies(self, text: str, coverage: dict) -> dict:
        return {
            "writer_ready_semantic_pack": self.pack,
            "final_semantic_reconciliation": self._reconciliation(text, coverage),
            "normalized_intake": self.intake,
            "semantic_design": self.design,
            "semantic_coverage_report": coverage,
        }

    def test_no_tz_mode_keeps_empty_inventory_and_real_volume(self) -> None:
        text = "Короткий итог.\nВторая строка."
        report = build_tz_completion_report(text)

        self.assertEqual("no_tz", report["mode"])
        self.assertEqual("pass", report["status"])
        self.assertEqual([], report["items"])
        self.assertEqual(4, report["actual_volume"]["word_count"])
        self.assertEqual(len(text), report["actual_volume"]["character_count"])
        self.assertEqual(
            sha256_bytes(text.encode("utf-8")),
            report["final_content_sha256"],
        )
        validation = validate_tz_completion_report(report, text)
        self.assertEqual("pass", validation["status"], validation["blockers"])

    def test_volume_counts_reader_visible_code_examples(self) -> None:
        text = "Ввод.\n\n```text\nпервое слово\n```\n\n`ещё пример`"
        report = build_tz_completion_report(text)

        self.assertEqual(5, report["actual_volume"]["word_count"])

    def test_every_selected_lemma_and_phrase_has_exactly_one_row(self) -> None:
        text = (
            "## Проверка\n\n"
            "Видимость бренда измеряют регулярно. "
            "Мониторинг упоминаний бренда помогает видеть динамику."
        )
        report = self._report(text, _coverage())

        self.assertEqual("pass", report["status"], report["blockers"])
        self.assertEqual([LEMMA_ID, KEEP_ID], [row["item_id"] for row in report["items"]])
        self.assertNotIn(REJECT_ID, json.dumps(report, ensure_ascii=False))
        lemma, phrase = report["items"]
        self.assertEqual("hard_gate", lemma["lexical_evidence"]["role"])
        self.assertTrue(lemma["closure_proven"])
        self.assertEqual("diagnostic", phrase["lexical_evidence"]["role"])
        self.assertEqual("covered", phrase["final_status"])
        self.assertTrue(phrase["closure_proven"])
        validation = validate_tz_completion_report(
            report,
            text,
            **self._dependencies(text, _coverage()),
        )
        self.assertEqual("pass", validation["status"], validation["blockers"])

    def test_semantic_only_covered_requires_quote_found_in_final_text(self) -> None:
        quote = "Система отслеживает, что говорят о компании в ответах нейросетей."
        text = f"## Практика\n\nВидимость бренда важна. {quote}"
        coverage = _coverage(
            evidence_quote=quote,
            evidence_section_id="Практика",
            evidence_occurrence=1,
        )
        report = self._report(text, coverage)
        phrase = next(row for row in report["items"] if row["item_id"] == KEEP_ID)

        self.assertEqual("pass", report["status"], report["blockers"])
        self.assertFalse(phrase["lexical_evidence"]["covered"])
        self.assertEqual("covered", phrase["final_status"])
        self.assertTrue(phrase["closure_proven"])
        self.assertTrue(phrase["semantic_review"]["evidence_verified"])
        self.assertEqual(
            "semantic_evidence",
            phrase["semantic_review"]["evidence_location"]["kind"],
        )
        self.assertEqual(1, report["summary"]["semantic_only_covered_count"])

    def test_deterministic_phrase_closure_does_not_require_model_review(self) -> None:
        text = (
            "## Проверка\n\n"
            "Видимость бренда измеряют регулярно. "
            "Мониторинг упоминаний бренда помогает видеть динамику."
        )
        coverage = _coverage()
        phrase = next(row for row in coverage["rows"] if row["item_id"] == KEEP_ID)
        phrase.pop("semantic_review_verdict")
        phrase.pop("semantic_review_independent")
        phrase.pop("semantic_reviewer_run_id")
        phrase["deterministic_phrase_closure"] = {
            "status": "covered",
            "method": "casefold_literal",
            "evidence_quote": "Мониторинг упоминаний бренда",
        }

        report = self._report(text, coverage)
        result = next(row for row in report["items"] if row["item_id"] == KEEP_ID)

        self.assertEqual("pass", report["status"], report["blockers"])
        self.assertEqual("covered", result["final_status"])
        self.assertTrue(result["lexical_evidence"]["covered"])
        self.assertIsNone(result["semantic_review"])
        self.assertTrue(result["closure_proven"])
        self.assertEqual("deterministic_phrase_closure", result["closure_method"])

    def test_stale_deterministic_closure_cannot_hide_missing_phrase(self) -> None:
        text = "## Проверка\n\nВидимость бренда измеряют регулярно."
        coverage = _coverage()
        phrase = next(row for row in coverage["rows"] if row["item_id"] == KEEP_ID)
        phrase.pop("semantic_review_verdict")
        phrase.pop("semantic_review_independent")
        phrase.pop("semantic_reviewer_run_id")
        phrase["deterministic_phrase_closure"] = {
            "status": "covered",
            "method": "casefold_literal",
            "evidence_quote": "Мониторинг упоминаний бренда",
        }

        report = self._report(text, coverage)
        result = next(row for row in report["items"] if row["item_id"] == KEEP_ID)

        self.assertEqual("fail", report["status"])
        self.assertFalse(result["closure_proven"])
        self.assertIn(
            f"tz_completion_deterministic_phrase_evidence_missing:{KEEP_ID}",
            report["blockers"],
        )

    def test_semantic_only_covered_without_real_span_is_blocked_truthfully(self) -> None:
        text = "## Практика\n\nВидимость бренда важна. Компания анализирует ответы."
        report = self._report(text, _coverage())
        phrase = next(row for row in report["items"] if row["item_id"] == KEEP_ID)

        self.assertEqual("covered", phrase["final_status"])
        self.assertFalse(phrase["closure_proven"])
        self.assertEqual([], phrase["locations"])
        self.assertIn(
            f"semantic_evidence_location_missing:{KEEP_ID}",
            report["blockers"],
        )
        self.assertEqual("fail", report["status"])

    def test_fake_or_ambiguous_semantic_quote_never_becomes_location(self) -> None:
        text = "## Практика\n\nВидимость бренда важна. Реальный смысловой фрагмент."
        missing_quote_report = self._report(
            text,
            _coverage(evidence_quote="Такого фрагмента в тексте нет."),
        )
        self.assertIn(
            f"semantic_evidence_quote_not_found:{KEEP_ID}",
            missing_quote_report["blockers"],
        )

        quote = "Реальный смысловой фрагмент."
        duplicated = text + "\n\n## Итог\n\n" + quote
        ambiguous_report = self._report(
            duplicated,
            _coverage(evidence_quote=quote),
        )
        self.assertIn(
            f"semantic_evidence_quote_ambiguous:{KEEP_ID}",
            ambiguous_report["blockers"],
        )

    def test_hidden_markdown_cannot_supply_semantic_evidence_location(self) -> None:
        quote = "Скрытая смысловая формулировка."
        text = (
            "---\nsummary: Скрытая смысловая формулировка.\n---\n\n"
            "## Практика\n\nВидимость бренда важна.\n\n"
            "```text\nСкрытая смысловая формулировка.\n```\n\n"
            "<!-- Скрытая смысловая формулировка. -->"
        )
        report = self._report(text, _coverage(evidence_quote=quote))
        phrase = next(row for row in report["items"] if row["item_id"] == KEEP_ID)

        self.assertFalse(phrase["semantic_review"]["evidence_verified"])
        self.assertEqual([], phrase["locations"])
        self.assertIn(
            f"semantic_evidence_quote_not_found:{KEEP_ID}",
            report["blockers"],
        )

    def test_lemma_is_hard_gate_and_phrase_lexical_hit_cannot_override_missing(self) -> None:
        text_without_lemma = "## Блок\n\nМониторинг упоминаний бренда описан подробно."
        lemma_report = self._report(text_without_lemma, _coverage())
        self.assertIn(
            "seo_coverage_target_not_met:high",
            lemma_report["blockers"],
        )

        text = (
            "## Блок\n\nВидимость бренда измеряется. "
            "Мониторинг упоминаний бренда описан подробно."
        )
        phrase_missing = self._report(text, _coverage(phrase_verdict="MISSING"))
        phrase = next(row for row in phrase_missing["items"] if row["item_id"] == KEEP_ID)
        self.assertTrue(phrase["lexical_evidence"]["covered"])
        self.assertEqual("missing", phrase["final_status"])
        self.assertFalse(phrase["closure_proven"])
        self.assertIn(
            "seo_coverage_target_not_met:unscored_phrases",
            phrase_missing["blockers"],
        )

    def test_tz_mode_requires_full_semantic_dependencies(self) -> None:
        text = "Видимость бренда и мониторинг упоминаний бренда."
        with self.assertRaisesRegex(
            ValueError,
            "tz_completion_full_semantic_dependencies_required",
        ):
            build_tz_completion_report(
                text,
                writer_ready_semantic_pack=self.pack,
            )

    def test_volume_guidance_is_soft_and_zone_counts_need_explicit_mapping(self) -> None:
        text = "Видимость бренда. Первый блок текста. Второй блок текста."
        zone_start = text.index("Первый")
        zone_end = text.index(" Второй")
        explicit = {
            "requirements": [
                {
                    "requirement_id": "overall-words",
                    "scope": "overall",
                    "metric": "words",
                    "minimum": 100,
                },
                {
                    "requirement_id": "intro-words",
                    "scope": "zone",
                    "zone": "intro",
                    "metric": "words",
                    "minimum": 1,
                    "maximum": 10,
                },
                {
                    "requirement_id": "unmapped-words",
                    "scope": "zone",
                    "zone": "outro",
                    "metric": "words",
                },
            ],
            "zone_mappings": [
                {"zone": "intro", "start": zone_start, "end": zone_end},
            ],
        }
        report = build_tz_completion_report(
            text,
            explicit_volume_requirements=explicit,
        )
        by_id = {row["requirement_id"]: row for row in report["volume_guidance"]}

        self.assertEqual("pass", report["status"])
        self.assertEqual("below_guidance", by_id["overall-words"]["status"])
        self.assertTrue(by_id["intro-words"]["measured"])
        self.assertEqual(3, by_id["intro-words"]["actual"])
        self.assertFalse(by_id["unmapped-words"]["measured"])
        self.assertIsNone(by_id["unmapped-words"]["actual"])
        self.assertEqual(
            "not_measured_without_explicit_zone_mapping",
            by_id["unmapped-words"]["status"],
        )
        self.assertNotEqual([], report["volume_guidance"])
        validation = validate_tz_completion_report(
            report,
            text,
            explicit_volume_requirements=explicit,
        )
        self.assertEqual("pass", validation["status"], validation["blockers"])

    def test_validator_catches_hash_inventory_content_and_row_tampering(self) -> None:
        text = (
            "## Проверка\n\nВидимость бренда. "
            "Мониторинг упоминаний бренда работает."
        )
        coverage = _coverage()
        reconciliation = self._reconciliation(text, coverage)
        report = build_tz_completion_report(
            text,
            **self._dependencies(text, coverage),
        )

        direct_tamper = copy.deepcopy(report)
        direct_tamper["items"][0]["text"] = "подмена"
        direct_validation = validate_tz_completion_report(
            direct_tamper,
            text,
            **self._dependencies(text, coverage),
        )
        self.assertIn("tz_completion_report_hash_mismatch", direct_validation["blockers"])

        resealed = copy.deepcopy(report)
        resealed["items"] = resealed["items"][1:]
        resealed.pop("report_sha256")
        resealed["report_sha256"] = stable_hash(resealed)
        resealed_validation = validate_tz_completion_report(
            resealed,
            text,
            **self._dependencies(text, coverage),
        )
        self.assertIn("tz_completion_report_inventory_mismatch", resealed_validation["blockers"])

        stale_validation = validate_tz_completion_report(
            report,
            text + " Подмена.",
            **self._dependencies(text, coverage),
        )
        self.assertIn("tz_completion_report_content_hash_mismatch", stale_validation["blockers"])

    def test_nonkeep_or_tampered_pack_is_rejected_before_report(self) -> None:
        tampered = copy.deepcopy(self.pack)
        tampered["phrases"][0]["fitness_verdict"] = "REJECT"
        tampered.pop("export_sha256")
        tampered["export_sha256"] = stable_hash(tampered)

        with self.assertRaisesRegex(ValueError, "tz_completion_writer_pack_blocked"):
            build_tz_completion_report(
                "Видимость бренда.",
                writer_ready_semantic_pack=tampered,
                final_semantic_reconciliation=self._reconciliation(
                    "Видимость бренда.",
                    _coverage(),
                ),
                normalized_intake=self.intake,
                semantic_design=self.design,
                semantic_coverage_report=_coverage(),
            )

    def test_markdown_has_exact_table_row_per_item_and_first_plus_n_location(self) -> None:
        text = (
            "## Проверка\n\nВидимость бренда. "
            "Мониторинг упоминаний бренда работает.\n\n"
            "Мониторинг упоминаний бренда повторён для теста."
        )
        report = self._report(text, _coverage())
        markdown = render_tz_completion_report_markdown(report)
        table_rows = [line for line in markdown.splitlines() if line.startswith("| tz-")]

        self.assertIn("| ID | Фраза/лемма | Как закрыто | Вхождения | Где |", markdown)
        self.assertEqual(len(report["items"]), len(table_rows))
        self.assertIn("+1", next(line for line in table_rows if KEEP_ID in line))

    def test_report_matches_new_json_schema(self) -> None:
        schema_path = (
            SKILL_ROOT
            / "references"
            / "system"
            / "schemas"
            / "tz-completion-report.schema.json"
        )
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        self.assertEqual("tz-completion-report.schema.json", schema["$id"])
        self.assertFalse(schema["additionalProperties"])
        report = build_tz_completion_report("Без отдельного ТЗ.")
        self.assertEqual(set(schema["required"]), set(report))
        self.assertLessEqual(set(report["summary"]), set(schema["$defs"]["summary"]["properties"]))
        try:
            from jsonschema import Draft202012Validator
        except ImportError:
            self.skipTest("jsonschema is required for full report schema validation")
        Draft202012Validator.check_schema(schema)
        errors = list(Draft202012Validator(schema).iter_errors(report))
        self.assertEqual([], errors, [error.message for error in errors])
        report["summary"]["volume_unverified_count"] = -1
        self.assertTrue(list(Draft202012Validator(schema).iter_errors(report)))
        report["summary"]["volume_unverified_count"] = "unknown"
        self.assertTrue(list(Draft202012Validator(schema).iter_errors(report)))


if __name__ == "__main__":
    unittest.main()

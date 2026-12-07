from __future__ import annotations

from pathlib import Path
import sys
import unittest


RUNTIME_ROOT = Path(__file__).resolve().parents[1]
if str(RUNTIME_ROOT) not in sys.path:
    sys.path.insert(0, str(RUNTIME_ROOT))

from super_uk_content.morphology import (  # noqa: E402
    MorphologyEngine,
    check_term,
    visible_markdown_projection,
)


class SemanticAutolocationV152Tests(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = MorphologyEngine("ru")

    def check(self, text: str, term: str) -> dict:
        return check_term(text, term, self.engine)

    def test_exact_and_casefold_literals_are_distinct_and_all_hits_count(self) -> None:
        text = "## Выбор\nSEO курс. seo курс. SEO курс."

        result = self.check(text, "SEO курс")

        self.assertTrue(result["covered"])
        self.assertEqual("exact_phrase", result["method"])
        self.assertEqual("exact_literal", result["match_method"])
        self.assertEqual(3, result["count"])
        self.assertEqual(
            ["exact_literal", "casefold_literal", "exact_literal"],
            [row["method"] for row in result["evidence"]],
        )
        self.assertEqual(result["evidence"][0], result["primary_evidence"])
        self.assertTrue(all(row["section_h2"] == "Выбор" for row in result["evidence"]))

    def test_russian_inflection_is_contiguous_morphology(self) -> None:
        text = "## Метрики\nДинамика видимости бренда изменилась."

        result = self.check(text, "видимость бренда")

        self.assertEqual("morphology_contiguous", result["match_method"])
        self.assertEqual("видимости бренда", result["primary_evidence"]["matched_text"])
        self.assertEqual(2, result["primary_evidence"]["line_start"])
        self.assertEqual("Метрики", result["primary_evidence"]["section_h2"])

    def test_all_nonoverlapping_morphology_hits_are_reported(self) -> None:
        text = "Видимости бренда растут. Видимость брендов тоже меняется."

        result = self.check(text, "видимость бренда")

        self.assertEqual(2, result["count"])
        self.assertEqual(
            ["morphology_contiguous", "morphology_contiguous"],
            [row["method"] for row in result["evidence"]],
        )
        self.assertLess(
            result["evidence"][0]["char_end"],
            result["evidence"][1]["char_start"],
        )

    def test_natural_gap_is_bounded_ordered_morphology(self) -> None:
        result = self.check(
            "Мы измеряем видимость крупного бренда еженедельно.",
            "видимость бренда",
        )

        self.assertEqual("bounded_morphology_ordered", result["match_method"])
        self.assertEqual("ordered_morphology", result["method"])

    def test_reordered_words_are_bounded_unordered_morphology(self) -> None:
        result = self.check(
            "Бренда сигналы показывает мониторинг.",
            "мониторинг бренда",
        )

        self.assertEqual("bounded_morphology_unordered", result["match_method"])
        self.assertEqual("sentence_morphology", result["method"])

    def test_unordered_matching_honors_token_multiplicity(self) -> None:
        one = self.check("Бренд показывает мониторинг.", "бренд бренд")
        two = self.check(
            "Бренд проверяет мониторинг другого бренда.",
            "бренд бренд",
        )

        self.assertFalse(one["covered"])
        self.assertEqual("missing", one["match_method"])
        self.assertTrue(two["covered"])
        self.assertEqual("bounded_morphology_ordered", two["match_method"])

    def test_far_apart_lemmas_in_one_sentence_are_covered(self) -> None:
        text = (
            "Бренд очень далеко находится в этом крайне длинном предложении "
            "с массой ненужных промежуточных слов и только в конце мониторинг."
        )

        result = self.check(text, "бренд мониторинг")

        self.assertTrue(result["covered"])
        self.assertEqual("sentence_lemma_unordered", result["match_method"])
        self.assertEqual("sentence_morphology", result["method"])

    def test_sentence_lemma_matching_accepts_inflection_and_reordering(self) -> None:
        result = self.check(
            "Конкурентов в этой большой выборке тщательно изучали до того, "
            "как завершился итоговый анализ.",
            "анализ конкурента",
        )

        self.assertTrue(result["covered"])
        self.assertEqual("sentence_lemma_unordered", result["match_method"])

    def test_sentence_lemma_matching_does_not_cross_sentence_boundary(self) -> None:
        result = self.check(
            "Мы подробно анализируем бренд. Затем запускается мониторинг.",
            "бренд мониторинг",
        )

        self.assertFalse(result["covered"])
        self.assertEqual("missing", result["match_method"])

    def test_sentence_lemma_matching_honors_distant_token_multiplicity(self) -> None:
        result = self.check(
            "Бренд изучают специалисты, которые после длинного обсуждения "
            "снова упоминают другой бренд.",
            "бренд бренд",
        )

        self.assertTrue(result["covered"])
        self.assertEqual("sentence_lemma_unordered", result["match_method"])

    def test_word_boundaries_block_substrings_for_literal_and_morphology(self) -> None:
        result = self.check("суперseo курс и метакурс", "SEO курс")

        self.assertFalse(result["covered"])
        self.assertEqual(0, result["count"])

    def test_hidden_markdown_is_excluded_but_labels_lists_and_tables_are_visible(self) -> None:
        text = (
            "---\n"
            "title: SEO курс\n"
            "---\n"
            "<!-- ```\n"
            "SEO курс\n"
            "-->\n"
            "`SEO курс`\n"
            "[SEO курс](https://example.test/SEO-курс)\n"
            "[другая метка](https://example.test/SEO%20курс)\n"
            "```md\n"
            "## Поддельный раздел\n"
            "SEO курс\n"
            "```\n"
            "## Настоящий раздел\n"
            "- **SEO** курс\n"
            "| SEO | курс |\n"
        )

        result = self.check(text, "SEO курс")

        self.assertEqual(3, result["count"])
        self.assertEqual(
            [None, "Настоящий раздел", "Настоящий раздел"],
            [row["section_h2"] for row in result["evidence"]],
        )
        self.assertNotIn(
            "Поддельный раздел",
            {row["section_h2"] for row in result["evidence"]},
        )
        self.assertEqual(
            ["exact_literal", "morphology_contiguous", "morphology_contiguous"],
            [row["method"] for row in result["evidence"]],
        )

    def test_link_label_stays_searchable_while_destination_does_not(self) -> None:
        label = self.check(
            "Читайте [SEO курс](https://example.test/hidden-keyword).",
            "SEO курс",
        )
        destination = self.check(
            "Читайте [материал](https://example.test/SEO-курс).",
            "SEO курс",
        )

        self.assertTrue(label["covered"])
        self.assertEqual("exact_literal", label["match_method"])
        self.assertFalse(destination["covered"])

    def test_no_h2_reports_null_section_and_original_offsets(self) -> None:
        text = "Введение. SEO курс помогает выбрать программу."

        result = self.check(text, "SEO курс")
        evidence = result["primary_evidence"]

        self.assertIsNone(evidence["section_h2"])
        self.assertIsNone(evidence["section_h2_line"])
        self.assertEqual(text.index("SEO курс"), evidence["char_start"])
        self.assertEqual(
            text.index("SEO курс") + len("SEO курс"),
            evidence["char_end"],
        )
        self.assertEqual("SEO курс", text[evidence["char_start"]:evidence["char_end"]])

    def test_crlf_projection_preserves_offsets_lines_and_h2_location(self) -> None:
        text = (
            "# Документ\r\n"
            "Вводный текст.\r\n"
            "## Проверка\r\n"
            "Здесь описана видимость бренда.\r\n"
        )

        projection = visible_markdown_projection(text)
        result = self.check(text, "видимость бренда")
        evidence = result["primary_evidence"]

        self.assertEqual(len(text), len(projection))
        self.assertEqual(text.count("\r\n"), projection.count("\r\n"))
        self.assertEqual(text.index("видимость бренда"), evidence["char_start"])
        self.assertEqual(4, evidence["line_start"])
        self.assertEqual(4, evidence["line_end"])
        self.assertEqual("Проверка", evidence["section_h2"])
        self.assertEqual(3, evidence["section_h2_line"])


if __name__ == "__main__":
    unittest.main()

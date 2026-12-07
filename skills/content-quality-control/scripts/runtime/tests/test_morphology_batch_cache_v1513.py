from __future__ import annotations

from pathlib import Path
import sys
import unittest
from unittest.mock import patch


TEST_ROOT = Path(__file__).resolve().parent
RUNTIME_ROOT = TEST_ROOT.parent
for import_root in (TEST_ROOT, RUNTIME_ROOT):
    if str(import_root) not in sys.path:
        sys.path.insert(0, str(import_root))

from super_uk_content import morphology


class MorphologyBatchCacheV1513Tests(unittest.TestCase):
    def test_reuses_full_text_analysis_for_multiple_terms(self) -> None:
        engine = morphology.MorphologyEngine("en")
        text = "# Audit\n\nAlpha beta gamma. Beta supports alpha."

        original = morphology._sentence_token_groups
        calls = 0

        def counted(projection: str, active_engine: morphology.MorphologyEngine):
            nonlocal calls
            calls += 1
            return original(projection, active_engine)

        with patch.object(morphology, "_sentence_token_groups", side_effect=counted):
            alpha = morphology.check_term(text, "alpha", engine)
            beta = morphology.check_term(text, "beta", engine)

        self.assertTrue(alpha["covered"])
        self.assertTrue(beta["covered"])
        self.assertEqual(1, calls)

    def test_new_text_invalidates_full_text_analysis(self) -> None:
        engine = morphology.MorphologyEngine("en")
        original = morphology._sentence_token_groups
        calls = 0

        def counted(projection: str, active_engine: morphology.MorphologyEngine):
            nonlocal calls
            calls += 1
            return original(projection, active_engine)

        with patch.object(morphology, "_sentence_token_groups", side_effect=counted):
            morphology.check_term("Alpha beta.", "alpha", engine)
            morphology.check_term("Gamma delta.", "gamma", engine)

        self.assertEqual(2, calls)


if __name__ == "__main__":
    unittest.main()

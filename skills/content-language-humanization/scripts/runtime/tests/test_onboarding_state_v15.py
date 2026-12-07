from __future__ import annotations

import sys
import unittest
from pathlib import Path


RUNTIME_ROOT = Path(__file__).resolve().parents[1]
if str(RUNTIME_ROOT) not in sys.path:
    sys.path.insert(0, str(RUNTIME_ROOT))

from super_uk_content.onboarding_state import (  # noqa: E402
    checkpoint_onboarding_state,
    empty_onboarding_state,
    validate_onboarding_state,
)


class OnboardingStateV15Tests(unittest.TestCase):
    def test_pause_resume_complete_keeps_explicit_fact_statuses(self) -> None:
        state = empty_onboarding_state()
        paused = checkpoint_onboarding_state(
            state,
            {
                "status": "paused",
                "paused_reason": "Пользователь переключился на обучение",
                "facts": [
                    {"id": "geo", "status": "confirmed", "value": "Москва", "source_ref": "dialog:1"},
                    {"id": "tone", "status": "inferred", "value": "деловой", "source_ref": "import:brief"},
                    {"id": "price", "status": "unknown", "value": None, "source_ref": "gap:price"},
                ],
                "blocking_unknown_ids": ["price"],
                "pending_question_groups": [
                    {"id": "offer", "questions": ["Какая цена?"]}
                ],
                "last_completed_batch": "business-basics",
            },
            expected_revision=0,
        )
        self.assertEqual(paused["status"], "paused")
        self.assertEqual(validate_onboarding_state(paused), [])
        resumed = checkpoint_onboarding_state(
            paused,
            {
                "status": "in_progress",
                "facts": [
                    *paused["facts"][:2],
                    {"id": "price", "status": "confirmed", "value": "от 50 000 ₽", "source_ref": "dialog:2"},
                ],
                "blocking_unknown_ids": [],
                "pending_question_groups": [],
            },
            expected_revision=1,
        )
        complete = checkpoint_onboarding_state(
            resumed,
            {"status": "complete"},
            expected_revision=2,
        )
        self.assertEqual(complete["production_readiness"], "ready")
        self.assertEqual(validate_onboarding_state(complete), [])

    def test_complete_with_blocking_unknown_is_honestly_not_ready(self) -> None:
        state = checkpoint_onboarding_state(
            empty_onboarding_state(),
            {
                "status": "complete",
                "facts": [
                    {"id": "legal", "status": "unknown", "value": None, "source_ref": "gap:legal"}
                ],
                "blocking_unknown_ids": ["legal"],
            },
            expected_revision=0,
        )
        self.assertEqual(state["production_readiness"], "needs_context")

    def test_complete_with_pending_question_group_is_not_ready(self) -> None:
        state = checkpoint_onboarding_state(
            empty_onboarding_state(),
            {
                "status": "complete",
                "pending_question_groups": [
                    {"id": "offer", "questions": ["Какой основной CTA?"]}
                ],
            },
            expected_revision=0,
        )
        self.assertEqual(state["production_readiness"], "needs_context")

    def test_revision_conflict_and_reopen_guard(self) -> None:
        complete = checkpoint_onboarding_state(
            empty_onboarding_state(),
            {"status": "complete"},
            expected_revision=0,
        )
        with self.assertRaisesRegex(ValueError, "explicit reopen"):
            checkpoint_onboarding_state(
                complete,
                {"status": "in_progress"},
                expected_revision=1,
            )
        reopened = checkpoint_onboarding_state(
            complete,
            {"status": "in_progress", "reopen": True},
            expected_revision=1,
        )
        self.assertEqual(reopened["status"], "in_progress")


if __name__ == "__main__":
    unittest.main()

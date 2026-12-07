from __future__ import annotations

from pathlib import Path
import sys
import unittest


TEST_ROOT = Path(__file__).resolve().parent
RUNTIME_ROOT = TEST_ROOT.parent
for import_root in (TEST_ROOT, RUNTIME_ROOT):
    if str(import_root) not in sys.path:
        sys.path.insert(0, str(import_root))

from super_uk_content.contracts import load_skill_contracts
from super_uk_content.run_pack import _checker_submission_protocol_blockers


class CheckerProtocolPreflightV1513Tests(unittest.TestCase):
    def setUp(self) -> None:
        registry_root = TEST_ROOT.parents[2] / "references/system/registry"
        self.contract = load_skill_contracts(registry_root)["plan-content-visuals"]
        self.candidate_sha256 = "a" * 64
        self.producer_run_id = "visual-producer"

    def _valid_checker(self) -> dict:
        return {
            "checker_run_id": "visual-checker",
            "candidate_sha256": self.candidate_sha256,
            "independent": True,
            "agent_verdict": "pass",
            "deterministic_verdict": "pass",
            "unresolved_blockers": [],
        }

    def test_missing_independence_is_recheck_protocol_blocker(self) -> None:
        checker = self._valid_checker()
        checker.pop("independent")

        blockers = _checker_submission_protocol_blockers(
            self.contract,
            self.producer_run_id,
            checker,
            self.candidate_sha256,
        )

        self.assertEqual(["checker_independence_unproven"], blockers)

    def test_complete_visual_checker_envelope_passes_preflight(self) -> None:
        blockers = _checker_submission_protocol_blockers(
            self.contract,
            self.producer_run_id,
            self._valid_checker(),
            self.candidate_sha256,
        )

        self.assertEqual([], blockers)

    def test_content_failure_is_valid_checker_evidence(self) -> None:
        checker = self._valid_checker()
        checker["agent_verdict"] = "fail"
        checker["unresolved_blockers"] = ["visual_anchor_missing"]

        blockers = _checker_submission_protocol_blockers(
            self.contract,
            self.producer_run_id,
            checker,
            self.candidate_sha256,
        )

        self.assertEqual([], blockers)


if __name__ == "__main__":
    unittest.main()

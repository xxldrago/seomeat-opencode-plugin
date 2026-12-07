from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest.mock import patch


RUNTIME_ROOT = Path(__file__).resolve().parents[1]
if str(RUNTIME_ROOT) not in sys.path:
    sys.path.insert(0, str(RUNTIME_ROOT))

from super_uk_content.execution_identity import (  # noqa: E402
    attest_execution_identity,
    empty_execution_identity_ledger,
    execution_identity_ledger_snapshot,
    issue_execution_identity,
    validate_execution_identity_ledger,
)
from super_uk_content.utils import stable_hash  # noqa: E402


class ExecutionIdentityV15Tests(unittest.TestCase):
    def test_generated_token_cannot_be_parsed_as_a_cli_option(self) -> None:
        ledger = empty_execution_identity_ledger("material-1")
        with patch(
            "super_uk_content.execution_identity.secrets.token_urlsafe",
            return_value="-unsafe-leading-hyphen-token-value-1234567890",
        ):
            ledger, receipt = issue_execution_identity(ledger, "checker")

        self.assertTrue(receipt["token"].startswith("id_"))
        self.assertFalse(receipt["token"].startswith("-"))
        self.assertEqual(
            "pass",
            attest_execution_identity(
                ledger,
                execution_id=receipt["execution_id"],
                token=receipt["token"],
                role="checker",
            )["status"],
        )

    def test_free_form_identity_cannot_be_attested(self) -> None:
        ledger = empty_execution_identity_ledger("material-1")
        forged = attest_execution_identity(
            ledger,
            execution_id="writer-says-it-is-independent",
            token="x" * 40,
            role="producer",
        )
        self.assertEqual(forged["status"], "fail")
        self.assertIn("execution_identity_not_issued", forged["blockers"])

    def test_runtime_issued_producer_and_checker_are_distinct_and_bound(self) -> None:
        ledger = empty_execution_identity_ledger("material-1")
        ledger, producer = issue_execution_identity(
            ledger,
            "producer",
            label="writer",
            issued_at="2026-08-26T12:00:00+00:00",
            _token="p" * 40,
        )
        ledger, checker = issue_execution_identity(
            ledger,
            "checker",
            label="final reviewer",
            issued_at="2026-08-26T12:00:01+00:00",
            _token="c" * 40,
        )
        self.assertNotEqual(producer["execution_id"], checker["execution_id"])
        self.assertEqual(validate_execution_identity_ledger(ledger), [])
        self.assertEqual(
            attest_execution_identity(
                ledger,
                execution_id=checker["execution_id"],
                token=checker["token"],
                role="checker",
            )["status"],
            "pass",
        )
        wrong_role = attest_execution_identity(
            ledger,
            execution_id=checker["execution_id"],
            token=checker["token"],
            role="producer",
        )
        self.assertIn("execution_identity_role_mismatch", wrong_role["blockers"])

    def test_later_identity_preserves_prior_append_only_snapshot(self) -> None:
        ledger = empty_execution_identity_ledger("material-1")
        ledger, producer = issue_execution_identity(
            ledger,
            "producer",
            label="writer",
            issued_at="2026-08-26T12:00:00+00:00",
            _token="p" * 40,
        )
        ledger, checker = issue_execution_identity(
            ledger,
            "checker",
            label="reviewer",
            issued_at="2026-08-26T12:00:01+00:00",
            _token="c" * 40,
        )
        historical_sha256 = ledger["ledger_sha256"]
        producer_attestation = attest_execution_identity(
            ledger,
            execution_id=producer["execution_id"],
            token=producer["token"],
            role="producer",
        )
        checker_attestation = attest_execution_identity(
            ledger,
            execution_id=checker["execution_id"],
            token=checker["token"],
            role="checker",
        )

        ledger, later = issue_execution_identity(
            ledger,
            "producer",
            label="later writer",
            issued_at="2026-08-26T12:00:02+00:00",
            _token="n" * 40,
        )

        snapshot = execution_identity_ledger_snapshot(
            ledger,
            historical_sha256,
        )
        self.assertIsNotNone(snapshot)
        assert snapshot is not None
        self.assertEqual("material-1", snapshot["material_id"])
        self.assertEqual(
            [producer["execution_id"], checker["execution_id"]],
            [identity["execution_id"] for identity in snapshot["identities"]],
        )
        self.assertNotIn(
            later["execution_id"],
            {identity["execution_id"] for identity in snapshot["identities"]},
        )
        self.assertEqual(
            historical_sha256,
            producer_attestation["ledger_sha256"],
        )
        self.assertEqual(
            historical_sha256,
            checker_attestation["ledger_sha256"],
        )

    def test_historical_snapshot_rejects_record_or_material_rewrite(self) -> None:
        ledger = empty_execution_identity_ledger("material-1")
        ledger, producer = issue_execution_identity(
            ledger,
            "producer",
            issued_at="2026-08-26T12:00:00+00:00",
            _token="p" * 40,
        )
        historical_sha256 = ledger["ledger_sha256"]
        ledger, _ = issue_execution_identity(
            ledger,
            "checker",
            issued_at="2026-08-26T12:00:01+00:00",
            _token="c" * 40,
        )

        ledger["identities"][0]["role"] = "checker"
        ledger["ledger_sha256"] = stable_hash(
            {key: value for key, value in ledger.items() if key != "ledger_sha256"}
        )
        self.assertIsNone(
            execution_identity_ledger_snapshot(ledger, historical_sha256)
        )
        role_check = attest_execution_identity(
            ledger,
            execution_id=producer["execution_id"],
            token=producer["token"],
            role="producer",
        )
        self.assertIn("execution_identity_role_mismatch", role_check["blockers"])

        material_ledger = empty_execution_identity_ledger("material-1")
        material_ledger, _ = issue_execution_identity(
            material_ledger,
            "producer",
            issued_at="2026-08-26T12:00:00+00:00",
            _token="m" * 40,
        )
        material_historical_sha256 = material_ledger["ledger_sha256"]
        material_ledger, _ = issue_execution_identity(
            material_ledger,
            "checker",
            issued_at="2026-08-26T12:00:01+00:00",
            _token="r" * 40,
        )
        material_ledger["material_id"] = "material-2"
        material_ledger["ledger_sha256"] = stable_hash(
            {
                key: value
                for key, value in material_ledger.items()
                if key != "ledger_sha256"
            }
        )
        self.assertIsNone(
            execution_identity_ledger_snapshot(
                material_ledger,
                material_historical_sha256,
            )
        )


if __name__ == "__main__":
    unittest.main()

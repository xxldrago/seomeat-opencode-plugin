from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re
from typing import Any

from .modes import default_registry_root
from .utils import read_static_data, stable_hash


MAX_STEP_EXECUTIONS = 3
VERIFIER_TYPES = {"deterministic", "agent", "hybrid", "human"}
VERDICTS = {"pass", "fail", "blocked"}
SHA256_RE = re.compile(r"^[a-f0-9]{64}$")
CONTENT_POLICY_STEPS = {
    "write-content",
    "final-quality-check",
}
WRITER_POLICY_STEP = "compile-writer-policy-bundle"
SEMANTIC_CHECKER_ENVELOPE_FIELDS = (
    "checker_run_id",
    "candidate_sha256",
    "agent_verdict",
    "deterministic_verdict",
    "independent",
    "blind_first",
    "unresolved_blockers",
)


@dataclass(frozen=True)
class StepDecision:
    status: str
    execution_count: int
    may_retry: bool
    blocker_codes: tuple[str, ...]


def semantic_checker_envelope_fingerprint(checker: Any) -> str:
    """Hash only submitted semantic checker controls, preserving field presence."""

    payload = checker if isinstance(checker, dict) else {}
    review = payload.get("semantic_fitness_review")
    projected = {
        field: {
            "present": field in payload,
            "value": payload.get(field),
        }
        for field in SEMANTIC_CHECKER_ENVELOPE_FIELDS
    }
    projected["semantic_fitness_review"] = {
        "present": "semantic_fitness_review" in payload,
        "review_sha256": (
            review.get("review_sha256") if isinstance(review, dict) else None
        ),
    }
    return stable_hash(projected)


def load_skill_contracts(registry_root: str | Path | None = None) -> dict[str, dict[str, Any]]:
    root = Path(registry_root) if registry_root else default_registry_root()
    payload = read_static_data(root / "skill-contracts.yaml")
    contracts = payload.get("skills", [])
    by_id: dict[str, dict[str, Any]] = {}
    for contract in contracts:
        skill_id = contract.get("id")
        if not skill_id or skill_id in by_id:
            raise ValueError(f"missing or duplicate skill id: {skill_id!r}")
        validate_skill_contract(contract)
        by_id[skill_id] = contract
    return by_id


def validate_skill_contract(contract: dict[str, Any]) -> None:
    required = {
        "id",
        "title",
        "group",
        "inputs",
        "outputs",
        "acceptance",
        "verifier",
        "critical",
        "max_executions",
    }
    missing = sorted(required - set(contract))
    if missing:
        raise ValueError(f"{contract.get('id', '<unknown>')}: missing {missing}")
    if contract["max_executions"] != MAX_STEP_EXECUTIONS:
        raise ValueError(f"{contract['id']}: max_executions must be 3")
    verifier = contract["verifier"]
    if verifier.get("type") not in VERIFIER_TYPES:
        raise ValueError(f"{contract['id']}: unsupported verifier")
    if not verifier.get("checks"):
        raise ValueError(f"{contract['id']}: verifier checks are required")
    if contract["critical"] and verifier.get("type") == "human" and not verifier.get("precheck"):
        raise ValueError(f"{contract['id']}: critical human decision needs a precheck")


def validate_checker_result(
    contract: dict[str, Any],
    producer_run_id: str,
    checker: dict[str, Any],
) -> list[str]:
    blockers: list[str] = []
    verifier_type = contract["verifier"]["type"]
    checker_run_id = str(checker.get("checker_run_id", "")).strip()
    producer_run_id = str(producer_run_id).strip()
    semantic_review = (
        checker.get("semantic_fitness_review", {})
        if contract.get("id") == "review-semantic-fitness"
        else {}
    )
    semantic_independent_required = (
        isinstance(semantic_review, dict)
        and semantic_review.get("independent_review_gate", {}).get(
            "independent_review_required"
        )
        is True
    )
    is_semantic_fitness = contract.get("id") == "review-semantic-fitness"
    # The semantic-fitness contract is deterministic at the outer step.  Its
    # one model checker is conditional, so the generic verifier type cannot be
    # used to decide whether checker evidence is required.
    agent_verifier_required = (
        verifier_type in {"agent", "hybrid"} and not is_semantic_fitness
    ) or (is_semantic_fitness and semantic_independent_required)
    if is_semantic_fitness and not semantic_independent_required:
        forbidden_low_path_fields = (
            "checker_run_id",
            "agent_verdict",
            "independent",
            "blind_first",
        )
        for field in forbidden_low_path_fields:
            if field in checker:
                blockers.append(
                    f"semantic_fitness_low_path_checker_field_forbidden:{field}"
                )
    elif is_semantic_fitness and "blind_first" in checker:
        blockers.append("semantic_fitness_checker_field_forbidden:blind_first")
    if not checker_run_id and (not is_semantic_fitness or semantic_independent_required):
        blockers.append("checker_run_id_missing")
    if not producer_run_id:
        blockers.append("producer_run_id_missing")
    candidate_sha256 = checker.get("candidate_sha256")
    if candidate_sha256 is None:
        blockers.append("candidate_hash_missing")
    elif not isinstance(candidate_sha256, str) or not SHA256_RE.fullmatch(candidate_sha256):
        blockers.append("candidate_hash_invalid")
    if checker.get("candidate_hash_attested") is not True:
        blockers.append("checker_candidate_hash_unattested")
    if (
        contract.get("verifier", {}).get("blind_first") is True
        and (
            not is_semantic_fitness or semantic_independent_required
        )
    ):
        if checker.get("blind_first") is not True:
            blockers.append("blind_first_review_missing")
    agent_verdict = checker.get("agent_verdict")
    deterministic_verdict = checker.get("deterministic_verdict")
    if agent_verifier_required:
        if agent_verdict is None or agent_verdict == "":
            blockers.append("agent_verdict_missing")
        elif agent_verdict not in VERDICTS:
            blockers.append("agent_verdict_invalid")
        if checker_run_id and producer_run_id and checker_run_id == producer_run_id:
            blockers.append("checker_not_independent")
        if checker.get("independent") is not True:
            blockers.append("checker_independence_unproven")
    elif agent_verdict is not None and agent_verdict not in VERDICTS:
        blockers.append("agent_verdict_invalid")
    if verifier_type in {"deterministic", "hybrid"}:
        if deterministic_verdict is None or deterministic_verdict == "":
            blockers.append("deterministic_verdict_missing")
        elif deterministic_verdict not in VERDICTS:
            blockers.append("deterministic_verdict_invalid")
    elif deterministic_verdict is not None and deterministic_verdict not in VERDICTS:
        blockers.append("deterministic_verdict_invalid")
    if contract.get("id") == "final-quality-check":
        producer_lineage = checker.get("producer_lineage_run_ids")
        if (
            not isinstance(producer_lineage, list)
            or not producer_lineage
            or any(not isinstance(value, str) or not value.strip() for value in producer_lineage)
            or len(producer_lineage) != len(set(producer_lineage))
        ):
            blockers.append("final_checker_producer_lineage_invalid")
        else:
            if checker_run_id in producer_lineage:
                blockers.append("final_checker_is_upstream_producer")
            if checker.get("lineage_independence_attested") is not True:
                blockers.append("final_checker_lineage_unattested")
    if contract.get("id") == WRITER_POLICY_STEP:
        attestation = checker.get("writer_policy_runtime_attestation")
        if not isinstance(attestation, dict):
            blockers.append("writer_policy_runtime_attestation_missing")
        else:
            claimed = attestation.get("attestation_sha256")
            unhashed = dict(attestation)
            unhashed.pop("attestation_sha256", None)
            if not (
                attestation.get("schema_version") == 1
                and attestation.get("artifact_type")
                == "writer_policy_runtime_attestation"
                and attestation.get("generated_by")
                == "super_uk_content.run_pack.record_step_attempt"
                and claimed == stable_hash(unhashed)
            ):
                blockers.append("writer_policy_runtime_attestation_invalid")
            if attestation.get("candidate_sha256") != candidate_sha256:
                blockers.append("writer_policy_runtime_candidate_mismatch")
            if attestation.get("status") != "pass":
                blockers.append("writer_policy_runtime_attestation_failed")
            policy_blockers = attestation.get("blockers")
            if not isinstance(policy_blockers, list):
                blockers.append("writer_policy_runtime_blockers_invalid")
            elif policy_blockers:
                blockers.extend(
                    f"writer_policy:{value}" for value in policy_blockers
                )
    if contract.get("id") in CONTENT_POLICY_STEPS:
        attestation = checker.get("runtime_content_policy_attestation")
        if not isinstance(attestation, dict):
            blockers.append("runtime_content_policy_attestation_missing")
        else:
            if (
                attestation.get("schema_version") != 1
                or attestation.get("artifact_type")
                != "runtime_content_policy_attestation"
                or attestation.get("generated_by")
                != "super_uk_content.run_pack.record_step_attempt"
            ):
                blockers.append("runtime_content_policy_attestation_invalid")
            claimed_hash = attestation.get("attestation_sha256")
            unhashed = dict(attestation)
            unhashed.pop("attestation_sha256", None)
            if (
                not isinstance(claimed_hash, str)
                or not SHA256_RE.fullmatch(claimed_hash)
                or stable_hash(unhashed) != claimed_hash
            ):
                blockers.append("runtime_content_policy_attestation_hash_invalid")
            if attestation.get("candidate_sha256") != candidate_sha256:
                blockers.append("runtime_content_policy_candidate_mismatch")
            if attestation.get("status") != "pass":
                blockers.append("runtime_content_policy_attestation_failed")
            policy_blockers = attestation.get("blockers")
            if not isinstance(policy_blockers, list):
                blockers.append("runtime_content_policy_blockers_invalid")
            elif policy_blockers:
                blockers.extend(
                    f"runtime_content_policy:{value}" for value in policy_blockers
                )
    if contract.get("id") == "review-semantic-fitness":
        attestation = checker.get("semantic_fitness_runtime_attestation")
        if not isinstance(attestation, dict):
            blockers.append("semantic_fitness_runtime_attestation_missing")
        else:
            if attestation.get("schema_version") != 2:
                blockers.append("semantic_fitness_runtime_attestation_schema_invalid")
            if (
                attestation.get("artifact_type")
                != "semantic_fitness_runtime_attestation"
            ):
                blockers.append("semantic_fitness_runtime_attestation_type_invalid")
            if (
                attestation.get("generated_by")
                != "super_uk_content.run_pack.record_step_attempt"
            ):
                blockers.append("semantic_fitness_runtime_attestation_origin_invalid")
            claimed_attestation_hash = attestation.get("attestation_sha256")
            unhashed_attestation = dict(attestation)
            unhashed_attestation.pop("attestation_sha256", None)
            if (
                not isinstance(claimed_attestation_hash, str)
                or not SHA256_RE.fullmatch(claimed_attestation_hash)
                or stable_hash(unhashed_attestation) != claimed_attestation_hash
            ):
                blockers.append("semantic_fitness_runtime_attestation_hash_invalid")
            if attestation.get("status") != "pass":
                blockers.append("semantic_fitness_runtime_attestation_failed")
            attestation_blockers = attestation.get("blockers")
            if (
                not isinstance(attestation_blockers, list)
                or any(not isinstance(value, str) for value in attestation_blockers)
            ):
                blockers.append("semantic_fitness_runtime_blockers_invalid")
            elif attestation_blockers:
                blockers.extend(
                    f"semantic_fitness:{value}" for value in attestation_blockers
                )
            if attestation.get("producer_run_id") != producer_run_id:
                blockers.append("semantic_fitness_runtime_producer_mismatch")
            expected_attested_checker_run_id = (
                checker_run_id if semantic_independent_required else None
            )
            if attestation.get("checker_run_id") != expected_attested_checker_run_id:
                blockers.append("semantic_fitness_runtime_checker_mismatch")
            if attestation.get("primary_reviewer_run_id") != producer_run_id:
                blockers.append("semantic_fitness_runtime_primary_reviewer_mismatch")
            attested_gate = attestation.get("independent_review_gate")
            if attested_gate != semantic_review.get("independent_review_gate"):
                blockers.append("semantic_fitness_runtime_review_gate_mismatch")
            if semantic_independent_required:
                if attestation.get("independent_reviewer_run_id") != checker_run_id:
                    blockers.append("semantic_fitness_runtime_reviewer_mismatch")
                if attestation.get("independent") is not True:
                    blockers.append("semantic_fitness_runtime_independence_unproven")
            else:
                if attestation.get("independent_reviewer_run_id") is not None:
                    blockers.append("semantic_fitness_runtime_unneeded_reviewer")
                if attestation.get("independent") is not False:
                    blockers.append("semantic_fitness_runtime_false_independence_claim")
            if attestation.get("submitted_candidate_file_sha256") != candidate_sha256:
                blockers.append("semantic_fitness_runtime_candidate_file_mismatch")
            if attestation.get("evaluation_policy_version") != 3:
                blockers.append("semantic_fitness_runtime_policy_version_invalid")
            context_scope = attestation.get("context_scope")
            if context_scope not in {"", "project", "standalone"}:
                blockers.append("semantic_fitness_runtime_context_scope_invalid")
            for field in (
                "source_intake_sha256",
                "semantic_candidate_sha256",
                "task_context_sha256",
                "primary_review_sha256",
                "review_sha256",
                "validation_sha256",
            ):
                value = attestation.get(field)
                if not isinstance(value, str) or not SHA256_RE.fullmatch(value):
                    blockers.append(f"semantic_fitness_runtime_hash_invalid:{field}")
            if semantic_independent_required:
                independent_hash = attestation.get("independent_review_sha256")
                if (
                    not isinstance(independent_hash, str)
                    or not SHA256_RE.fullmatch(independent_hash)
                ):
                    blockers.append(
                        "semantic_fitness_runtime_hash_invalid:independent_review_sha256"
                    )
            elif attestation.get("independent_review_sha256") is not None:
                blockers.append("semantic_fitness_runtime_unneeded_review_hash")
            source_binding = attestation.get("source_binding")
            if not isinstance(source_binding, dict):
                blockers.append("semantic_fitness_runtime_source_binding_missing")
            else:
                if source_binding.get("source_step_id") not in {
                    "generate-seo-task",
                    "normalize-seo-tz-contract",
                }:
                    blockers.append("semantic_fitness_runtime_source_step_invalid")
                if source_binding.get("task_context_ref") != "request.yaml":
                    blockers.append("semantic_fitness_runtime_task_context_ref_invalid")
                for field in (
                    "source_attempt_sha256",
                    "source_candidate_sha256",
                    "source_candidate_file_sha256",
                    "task_context_file_sha256",
                ):
                    value = source_binding.get(field)
                    if not isinstance(value, str) or not SHA256_RE.fullmatch(value):
                        blockers.append(
                            f"semantic_fitness_runtime_source_hash_invalid:{field}"
                        )
                if (
                    source_binding.get("source_candidate_sha256")
                    != source_binding.get("source_candidate_file_sha256")
                ):
                    blockers.append("semantic_fitness_runtime_source_hash_mismatch")
                if context_scope in {"project", "standalone"}:
                    for field in (
                        "context_binding_file_sha256",
                        "material_context_attempt_sha256",
                        "material_context_candidate_file_sha256",
                    ):
                        value = source_binding.get(field)
                        if not isinstance(value, str) or not SHA256_RE.fullmatch(value):
                            blockers.append(
                                "semantic_fitness_runtime_context_hash_invalid:"
                                f"{field}"
                            )
                    expected_context_step = (
                        "apply-business-context"
                        if context_scope == "project"
                        else "apply-standalone-context"
                    )
                    if (
                        source_binding.get("material_context_step_id")
                        != expected_context_step
                    ):
                        blockers.append(
                            "semantic_fitness_runtime_material_context_step_invalid"
                        )
            review = checker.get("semantic_fitness_review")
            if not isinstance(review, dict):
                blockers.append("semantic_fitness_review_missing")
            else:
                if review.get("schema_version") != 2:
                    blockers.append("semantic_fitness_review_schema_invalid")
                if review.get("artifact_type") != "semantic_fitness_review":
                    blockers.append("semantic_fitness_review_type_invalid")
                if review.get("review_sha256") != attestation.get("review_sha256"):
                    blockers.append("semantic_fitness_runtime_review_hash_mismatch")
                if (
                    review.get("source_intake_sha256")
                    != attestation.get("source_intake_sha256")
                ):
                    blockers.append("semantic_fitness_review_source_hash_mismatch")
                if (
                    review.get("candidate_sha256")
                    != attestation.get("semantic_candidate_sha256")
                ):
                    blockers.append("semantic_fitness_review_candidate_hash_mismatch")
                if (
                    review.get("task_context_sha256")
                    != attestation.get("task_context_sha256")
                ):
                    blockers.append("semantic_fitness_review_context_hash_mismatch")
                if (
                    review.get("evaluation_policy_version")
                    != attestation.get("evaluation_policy_version")
                ):
                    blockers.append("semantic_fitness_review_policy_mismatch")
                if review.get("producer_run_id") != producer_run_id:
                    blockers.append("semantic_fitness_review_producer_mismatch")
                if review.get("primary_reviewer_run_id") != producer_run_id:
                    blockers.append("semantic_fitness_review_primary_identity_mismatch")
                if (
                    review.get("primary_review_sha256")
                    != attestation.get("primary_review_sha256")
                ):
                    blockers.append("semantic_fitness_review_primary_hash_mismatch")
                if semantic_independent_required:
                    if review.get("independent_review_status") != "completed":
                        blockers.append("semantic_fitness_review_incomplete")
                    if review.get("independent_reviewer_run_id") != checker_run_id:
                        blockers.append(
                            "semantic_fitness_review_checker_identity_mismatch"
                        )
                    if (
                        review.get("independent_review_sha256")
                        != attestation.get("independent_review_sha256")
                    ):
                        blockers.append(
                            "semantic_fitness_review_independent_hash_mismatch"
                        )
                else:
                    if review.get("independent_review_status") != "not_required":
                        blockers.append("semantic_fitness_review_status_mismatch")
                    if review.get("independent_review") is not None:
                        blockers.append("semantic_fitness_review_unneeded_review_present")
            summary = attestation.get("summary")
            if not isinstance(summary, dict) or set(summary) != {
                "total",
                "KEEP",
                "REVIEW",
                "REJECT",
            }:
                blockers.append("semantic_fitness_runtime_summary_invalid")
            else:
                counts = [
                    summary.get("KEEP"),
                    summary.get("REVIEW"),
                    summary.get("REJECT"),
                ]
                if any(
                    not isinstance(value, int) or isinstance(value, bool) or value < 0
                    for value in counts
                ) or summary.get("total") != sum(counts):
                    blockers.append("semantic_fitness_runtime_summary_counts_invalid")
                if semantic_independent_required and summary.get("REVIEW") != 0:
                    blockers.append("semantic_fitness_runtime_review_unresolved")
                if attestation.get("candidate_item_count") != summary.get("total"):
                    blockers.append("semantic_fitness_runtime_candidate_count_mismatch")
                if attestation.get("reviewed_item_count") != summary.get("total"):
                    blockers.append("semantic_fitness_runtime_reviewed_count_mismatch")
    verdicts = [agent_verdict, deterministic_verdict]
    if any(value in {"fail", "blocked"} for value in verdicts):
        blockers.append("checker_failed")
    unresolved_blockers = checker.get("unresolved_blockers")
    if (
        not isinstance(unresolved_blockers, list)
        or any(not isinstance(value, str) for value in unresolved_blockers)
    ):
        blockers.append("unresolved_checker_blockers_invalid")
    elif unresolved_blockers:
        blockers.append("unresolved_checker_blockers")
    return blockers


def _attempt_fingerprint(
    contract: dict[str, Any],
    attempt: dict[str, Any],
) -> tuple[Any, ...]:
    candidate_sha256 = attempt.get("candidate_sha256")
    checker = attempt.get("checker", {})
    envelope_sha256 = (
        checker.get("submitted_checker_envelope_sha256")
        if isinstance(checker, dict)
        else None
    )
    if not isinstance(envelope_sha256, str):
        envelope_sha256 = semantic_checker_envelope_fingerprint(checker)
    if contract.get("id") != "review-semantic-fitness":
        return (candidate_sha256, envelope_sha256)
    review = checker.get("semantic_fitness_review", {}) if isinstance(checker, dict) else {}
    review_sha256 = review.get("review_sha256") if isinstance(review, dict) else None
    return (candidate_sha256, review_sha256, envelope_sha256)


def decide_step(
    contract: dict[str, Any],
    attempts: list[dict[str, Any]],
    *,
    runtime_context_verified: bool = False,
) -> StepDecision:
    if len(attempts) > MAX_STEP_EXECUTIONS:
        raise ValueError("a step cannot execute more than three times")
    if not attempts:
        return StepDecision("pending", 0, True, ())

    if (
        contract.get("id") == "review-semantic-fitness"
        and runtime_context_verified is not True
    ):
        return StepDecision(
            "blocked",
            len(attempts),
            False,
            ("semantic_fitness_runtime_context_verification_required",),
        )

    candidate_hashes = [attempt.get("candidate_sha256") for attempt in attempts]
    if any(not value for value in candidate_hashes):
        return StepDecision(
            "blocked",
            len(attempts),
            len(attempts) < MAX_STEP_EXECUTIONS,
            ("candidate_hash_missing",),
        )
    fingerprints = [_attempt_fingerprint(contract, attempt) for attempt in attempts]
    if len(set(fingerprints)) != len(fingerprints):
        duplicate_code = (
            "unchanged_candidate_and_review_resubmitted"
            if contract.get("id") == "review-semantic-fitness"
            else "unchanged_candidate_resubmitted"
        )
        return StepDecision(
            "blocked",
            len(attempts),
            len(attempts) < MAX_STEP_EXECUTIONS,
            (duplicate_code,),
        )

    latest = attempts[-1]
    blockers = validate_checker_result(
        contract,
        str(latest.get("producer_run_id", "")),
        latest.get("checker", {}),
    )
    if not blockers:
        return StepDecision("passed", len(attempts), False, ())
    if len(attempts) == MAX_STEP_EXECUTIONS:
        return StepDecision("blocked", len(attempts), False, tuple(sorted(set(blockers))))
    return StepDecision("repair_required", len(attempts), True, tuple(sorted(set(blockers))))


def contract_fingerprint(contract: dict[str, Any]) -> str:
    return stable_hash(contract)

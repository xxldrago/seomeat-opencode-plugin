from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from .project_pack import utc_now
from .report_contract import (
    material_report_projection,
    reflection_projection,
    terminal_binding,
)
from .run_evidence import (
    run_pack_finalize_receipt,
)
from .run_pack import verify_run_integrity
from .utils import read_data, sha256_file, stable_hash, write_json, write_yaml


TEXT_HANDOFF_RECEIPT = "reports/text-handoff-receipt.json"


def _cell(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "")).replace("|", "\\|").strip()


def _completion_method(row: dict[str, Any]) -> str:
    labels = {
        "deterministic_lexical_hit": "найдено автоматически",
        "deterministic_lexical_missing": "не найдено",
        "semantic_reconciliation_with_lexical_support": (
            "смысл подтверждён, есть вхождение"
        ),
        "semantic_reconciliation_with_verified_span": (
            "смысл подтверждён проверенным фрагментом"
        ),
        "semantic_reconciliation_without_verified_span": (
            "нет проверяемого фрагмента"
        ),
        "semantic_reconciliation_missing": "смысл не закрыт",
        "semantic_reconciliation_rejected": "отклонено",
        "semantic_reconciliation_blocked": "заблокировано",
        "semantic_reconciliation_unresolved_semantic_review": (
            "нужно смысловое ревью"
        ),
    }
    method = str(row.get("closure_method") or "")
    return labels.get(method, method or "не подтверждено")


def _completion_location(row: dict[str, Any]) -> str:
    locations = row.get("locations")
    if not isinstance(locations, list) or not locations:
        return "—"
    first = locations[0] if isinstance(locations[0], dict) else {}
    section = first.get("section") or first.get("section_h2")
    line_start = first.get("line_start")
    line_end = first.get("line_end")
    if isinstance(line_start, int):
        line_label = (
            f"строки {line_start}–{line_end}"
            if isinstance(line_end, int) and line_end != line_start
            else f"строка {line_start}"
        )
    else:
        paragraph = first.get("paragraph")
        line_label = f"абзац {paragraph}" if paragraph else "позиция найдена"
    suffix = f" +{len(locations) - 1}" if len(locations) > 1 else ""
    return ((f"{section}, " if section else "") + line_label + suffix)


def render_material_report_markdown(report: dict[str, Any]) -> str:
    """Render the short Russian handoff document from verified report data."""

    status_labels = {
        "pass": "выполнено",
        "blocked": "есть блокеры",
        "in_progress": "в работе",
        "planned": "запланировано",
    }
    readiness_labels = {
        "release_ready": "готово к релизу",
        "review_ready": "готово к передаче",
        "draft_ready": "черновик готов",
        "working": "не завершено",
    }
    lines = [
        "# Отчёт о выполнении материала",
        "",
        (
            "Статус: **"
            + status_labels.get(str(report.get("status")), str(report.get("status")))
            + "**. Результат: **"
            + readiness_labels.get(
                str(report.get("achieved_readiness")),
                str(report.get("achieved_readiness")),
            )
            + "**."
        ),
    ]
    accepted_sha = report.get("accepted_content_sha256")
    if accepted_sha:
        lines.extend(["", f"Финальный текст: `{accepted_sha}`."])
    timing = report.get("timing", {})
    elapsed = timing.get("observed_elapsed_seconds")
    if timing.get("status") == "observed" and isinstance(elapsed, int):
        hours, remainder = divmod(elapsed, 3600)
        minutes, seconds = divmod(remainder, 60)
        duration_parts = []
        if hours:
            duration_parts.append(f"{hours} ч")
        if minutes or hours:
            duration_parts.append(f"{minutes} мин")
        duration_parts.append(f"{seconds} сек")
        lines.extend([
            "",
            "Наблюдаемое время по runtime-отметкам: "
            + " ".join(duration_parts)
            + ". Это не оценка.",
        ])
    telemetry = report.get("host_telemetry", {})
    telemetry_summary = telemetry.get("summary", {})
    if telemetry.get("status") == "observed":
        token_summary = telemetry_summary.get("tokens", {})
        rendered_tokens = ", ".join(
            f"{name}={value if value is not None else 'unavailable'}"
            for name, value in (
                ("input", token_summary.get("input")),
                ("cache", token_summary.get("cache_read")),
                ("output", token_summary.get("output")),
            )
        )
        lines.extend([
            "",
            (
                "Host-телеметрия: "
                f"{telemetry_summary.get('event_count', 0)} событий, "
                f"{telemetry_summary.get('duration_ms', 0)} мс; "
                f"токены {rendered_tokens}."
            ),
        ])

    context = report.get("context_confirmation", {})
    lines.extend([
        "",
        "## Контекст и требования до написания",
        "",
        (
            "- Контекст: "
            + (
                f"привязан ({context.get('resolved_scope')})"
                if context.get("binding_status") == "bound"
                else "не привязан"
            )
            + "."
        ),
        (
            "- Требования writer до генерации: "
            + (
                "подтверждены"
                if context.get("writer_requirements_before_generation")
                == "attested"
                else "не подтверждены"
            )
            + "."
        ),
    ])

    summary = report.get("check_summary", {})
    lines.extend([
        "",
        "## Шаги и проверки",
        "",
        (
            f"Пройдено {summary.get('passed_count', 0)} из "
            f"{summary.get('planned_count', 0)} шагов; "
            f"незакрытых: {summary.get('unresolved_count', 0)}."
        ),
        "",
        "| Шаг | Статус | Проверка |",
        "|---|---|---|",
    ])
    for row in report.get("step_verification", []):
        if not isinstance(row, dict):
            continue
        proof = row.get("candidate_sha256") or row.get("checker_run_id") or "—"
        lines.append(
            f"| {_cell(row.get('step_id'))} | {_cell(row.get('status'))} | "
            f"{_cell(proof)} |"
        )

    completion = report.get("tz_completion", {})
    lines.extend(["", "## Закрытие ТЗ", ""])
    if completion.get("status") == "not_run":
        lines.append("Проверка ТЗ не выполнялась: пайплайн завершился раньше финала.")
    else:
        actual = completion.get("actual_volume") or {}
        completion_summary = completion.get("summary") or {}
        exceptions = completion.get("exceptions", [])
        lines.extend([
            (
                f"Объём: {actual.get('word_count', 0)} слов, "
                f"{actual.get('character_count', 0)} символов. "
                f"Закрыто {completion_summary.get('satisfied_item_count', 0)} из "
                f"{completion_summary.get('selected_item_count', 0)} отобранных "
                "фраз и лемм."
            ),
        ])
        if exceptions:
            lines.extend([
                "",
                "Незакрытые или спорные элементы:",
                "",
                "| ID | Фраза или лемма | Как закрыто | Вхождения | Где |",
                "|---|---|---|---:|---|",
            ])
            for row in exceptions:
                if not isinstance(row, dict):
                    continue
                lexical = row.get("lexical_evidence", {})
                lines.append(
                    f"| {_cell(row.get('item_id'))} | {_cell(row.get('text'))} | "
                    f"{_cell(_completion_method(row))} | "
                    f"{_cell(lexical.get('count', 0))} | "
                    f"{_cell(_completion_location(row))} |"
                )
        if completion.get("items_ref"):
            lines.extend([
                "",
                "Полный построчный аудит ТЗ: "
                f"`{_cell(completion.get('items_ref'))}`.",
            ])
        guidance = completion.get("volume_guidance")
        if isinstance(guidance, list) and guidance:
            lines.extend([
                "",
                "Ограничения по объёму: "
                + "; ".join(
                    f"{_cell(row.get('requirement_id'))} — {_cell(row.get('status'))}"
                    for row in guidance
                    if isinstance(row, dict)
                )
                + ".",
            ])

    unresolved = report.get("unresolved_steps", [])
    if unresolved:
        lines.extend([
            "",
            "Незакрытые шаги: " + ", ".join(f"`{_cell(value)}`" for value in unresolved) + ".",
        ])
    finalize_blockers = report.get("finalize_blockers", [])
    if finalize_blockers:
        lines.extend([
            "",
            "Финальная передача заблокирована: "
            + ", ".join(f"`{_cell(value)}`" for value in finalize_blockers)
            + ".",
        ])
    accepted_html = report.get("finalize_receipt", {}).get("accepted_html")
    if isinstance(accepted_html, dict) and accepted_html.get("html_ref"):
        lines.extend([
            "",
            "HTML-представление: "
            f"`{_cell(accepted_html.get('html_ref'))}` "
            f"(SHA-256 `{_cell(accepted_html.get('html_sha256'))}`).",
        ])
    return "\n".join(lines) + "\n"


def build_material_report(run_root: str | Path) -> dict[str, Any]:
    root = Path(run_root).resolve()
    existing_path = root / "reports/material-report.json"
    if existing_path.is_file() and terminal_binding(root):
        frozen = read_data(existing_path)
        claimed = frozen.get("report_sha256")
        unhashed = dict(frozen)
        unhashed.pop("report_sha256", None)
        if claimed != stable_hash(unhashed):
            raise ValueError("terminal_material_report_hash_mismatch")
        return frozen
    integrity = verify_run_integrity(root)
    from .workflow_runtime import host_telemetry_report

    report = {
        **material_report_projection(root),
        "generated_at": utc_now(),
        "run_integrity": integrity,
        "host_telemetry": host_telemetry_report(root),
    }
    finalize_receipt = run_pack_finalize_receipt(
        root,
        run_integrity=integrity,
    )
    finalize_path = root / "reports/run-pack-finalize-receipt.json"
    write_json(finalize_path, finalize_receipt)
    report["acceptance_scope"] = "run_pack_finalize"
    report["finalize_receipt"] = finalize_receipt
    report["finalize_blockers"] = list(finalize_receipt.get("blockers", []))
    report["finalize_receipt_ref"] = finalize_path.relative_to(root).as_posix()
    report["finalize_receipt_file_sha256"] = sha256_file(finalize_path)
    finalize_passed = finalize_receipt.get("status") == "pass"
    report["review_ready"] = finalize_passed
    report["release_ready"] = (
        finalize_passed and report.get("delivery_target") == "release_ready"
    )
    report["handoff_ready"] = finalize_passed
    report["accepted_content_sha256"] = finalize_receipt.get(
        "accepted_content_sha256"
    )
    report["achieved_readiness"] = (
        "release_ready"
        if report["release_ready"]
        else "review_ready"
        if report["review_ready"]
        else "draft_ready"
        if report.get("draft_ready")
        else "working"
    )
    if finalize_passed:
        report["status"] = "pass"
    elif integrity["blockers"] or report.get("status") == "pass":
        report["status"] = "blocked"
    markdown_path = root / "reports/material-report.md"
    markdown_path.parent.mkdir(parents=True, exist_ok=True)
    with markdown_path.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(render_material_report_markdown(report))
    report["human_report_ref"] = "reports/material-report.md"
    report["human_report_sha256"] = sha256_file(markdown_path)
    report["human_report_byte_size"] = markdown_path.stat().st_size
    report["report_sha256"] = stable_hash(report)
    write_json(existing_path, report)
    return report


def _latest_text_candidate(root: Path) -> tuple[Path | None, str]:
    """Resolve accepted text first, then the latest hash-bound content attempt."""

    material_report_path = root / "reports" / "material-report.json"
    if material_report_path.is_file():
        material_report = read_data(material_report_path)
        finalize_receipt = material_report.get("finalize_receipt", {})
        accepted_html = (
            finalize_receipt.get("accepted_html")
            if isinstance(finalize_receipt, dict)
            else None
        )
        if (
            material_report.get("status") == "pass"
            and isinstance(accepted_html, dict)
        ):
            html_ref = accepted_html.get("html_ref")
            html_path = (root / str(html_ref or "")).resolve()
            if (
                isinstance(html_ref, str)
                and html_ref
                and root in html_path.parents
                and html_path.is_file()
                and sha256_file(html_path) == accepted_html.get("html_sha256")
            ):
                return html_path, "accepted_final"

    final_attempts = sorted(
        (root / "steps" / "final-quality-check").glob("attempt-*.yaml")
    )
    for final_attempt_path in reversed(final_attempts):
        final_attempt = read_data(final_attempt_path)
        if final_attempt.get("decision", {}).get("status") != "passed":
            continue
        evidence_ref = final_attempt.get("evidence_manifest_ref")
        if isinstance(evidence_ref, str) and evidence_ref:
            evidence_path = (root / evidence_ref).resolve()
            if root in evidence_path.parents and evidence_path.is_file():
                evidence = read_data(evidence_path)
                accepted_ref = evidence.get("accepted_content_ref")
                if isinstance(accepted_ref, str) and accepted_ref:
                    accepted = (root / accepted_ref).resolve()
                    if (
                        root in accepted.parents
                        and accepted.is_file()
                        and sha256_file(accepted)
                        == evidence.get("accepted_content_sha256")
                    ):
                        return accepted, "accepted_final"

    candidates: list[tuple[str, Path]] = []
    for step_id in (
        "write-content",
        "edit-content",
        "verify-semantic-output",
        "final-quality-check",
    ):
        for attempt_path in (root / "steps" / step_id).glob("attempt-*.yaml"):
            attempt = read_data(attempt_path)
            candidate_ref = attempt.get("candidate_ref")
            candidate = (root / str(candidate_ref or "")).resolve()
            if (
                isinstance(candidate_ref, str)
                and candidate_ref
                and root in candidate.parents
                and candidate.is_file()
                and candidate.suffix.casefold() in {".md", ".txt", ".html", ".htm", ".rst"}
                and sha256_file(candidate) == attempt.get("candidate_sha256")
            ):
                candidates.append((str(attempt.get("recorded_at") or ""), candidate))
    if candidates:
        return max(candidates, key=lambda row: row[0])[1], "latest_recorded_candidate"
    return None, "unavailable"


def build_text_handoff(run_root: str | Path) -> dict[str, Any]:
    """Emit the full latest text and persist proof that it reached host context."""

    root = Path(run_root).resolve()
    status = read_data(root / "status.yaml")
    candidate, text_status = _latest_text_candidate(root)
    if candidate is None:
        raise ValueError("text_handoff_candidate_unavailable")
    try:
        content = candidate.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError) as exc:
        raise ValueError("text_handoff_candidate_not_utf8") from exc
    candidate_sha256 = sha256_file(candidate)
    report_path = root / "reports" / "material-report.md"
    report_sha256 = sha256_file(report_path) if report_path.is_file() else None
    binding = (
        terminal_binding(root)
        if (root / "route-card.yaml").is_file()
        else {}
    )
    receipt_core = {
        "schema_version": 1,
        "artifact_type": "text_handoff_receipt",
        "run_id": root.name,
        "run_status": status.get("status"),
        "text_status": text_status,
        "candidate_ref": candidate.relative_to(root).as_posix(),
        "candidate_sha256": candidate_sha256,
        "candidate_bytes": candidate.stat().st_size,
        "material_report_sha256": report_sha256,
        "terminal_reason": binding.get("terminal_reason"),
        "terminal_source_attempt_sha256": binding.get(
            "terminal_source_attempt_sha256"
        ),
        "delivery_contract": "full_text_loaded_into_host_context_for_inline_response",
    }
    receipt_path = root / TEXT_HANDOFF_RECEIPT
    if receipt_path.is_file():
        receipt = read_data(receipt_path)
        claimed = receipt.get("receipt_sha256")
        unhashed = dict(receipt)
        unhashed.pop("receipt_sha256", None)
        if claimed != stable_hash(unhashed):
            raise ValueError("text_handoff_receipt_hash_mismatch")
        existing_core = dict(unhashed)
        existing_core.pop("loaded_at", None)
        if existing_core != receipt_core:
            generation_fields = {
                "terminal_reason",
                "terminal_source_attempt_sha256",
            }
            legacy_core = {
                key: value
                for key, value in receipt_core.items()
                if key not in generation_fields
            }
            legacy_generation_binding_missing = (
                binding
                and not (generation_fields & set(existing_core))
                and existing_core == legacy_core
            )
            if legacy_generation_binding_missing:
                archive = (
                    root
                    / "reports"
                    / "_legacy"
                    / f"text-handoff-receipt-{claimed}.json"
                )
                if archive.is_file():
                    if read_data(archive) != receipt:
                        raise ValueError("text_handoff_legacy_archive_changed")
                else:
                    write_json(archive, receipt)
                receipt = {
                    **receipt_core,
                    "loaded_at": receipt.get("loaded_at") or utc_now(),
                }
                receipt["receipt_sha256"] = stable_hash(receipt)
                write_json(receipt_path, receipt)
            elif binding:
                raise ValueError("terminal_text_handoff_binding_changed")
            else:
                receipt = {**receipt_core, "loaded_at": utc_now()}
                receipt["receipt_sha256"] = stable_hash(receipt)
                write_json(receipt_path, receipt)
    else:
        receipt = {**receipt_core, "loaded_at": utc_now()}
        receipt["receipt_sha256"] = stable_hash(receipt)
        write_json(receipt_path, receipt)
    return {
        "schema_version": 1,
        "artifact_type": "text_handoff",
        "run_status": status.get("status"),
        "text_status": text_status,
        "candidate_ref": receipt["candidate_ref"],
        "candidate_sha256": candidate_sha256,
        "material_report_ref": (
            report_path.relative_to(root).as_posix()
            if report_path.is_file()
            else None
        ),
        "handoff_receipt_ref": receipt_path.relative_to(root).as_posix(),
        "inline_response_required": True,
        "file_link_alone_forbidden": True,
        "content": content,
    }


def reflect_on_run(run_root: str | Path, user_interventions: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    root = Path(run_root).resolve()
    reflection_path = root / "reports/reflection.yaml"
    if reflection_path.is_file() and terminal_binding(root):
        frozen = read_data(reflection_path)
        if frozen.get("reflection_sha256") != stable_hash({
            key: value
            for key, value in frozen.items()
            if key != "reflection_sha256"
        }):
            raise ValueError("terminal_reflection_hash_mismatch")
        if frozen.get("user_interventions", []) != list(user_interventions or []):
            raise ValueError("terminal_reflection_frozen")
        return frozen
    reflection = reflection_projection(root, user_interventions)
    reflection["acceptance_scope"] = "diagnostic_only"
    reflection["reflection_sha256"] = stable_hash(reflection)
    write_yaml(reflection_path, reflection)
    return reflection

"""Deliver saved work and explicit stage limitations without accepting it."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import shutil
import uuid


def stage_outcomes(state):
    rows = []
    for node_id, node in state.get("nodes", {}).items():
        checkpoint = next((row for row in reversed(state.get("checkpoints", []))
                           if row.get("node") == node_id), {})
        attempt = next(iter(reversed(node.get("attempts", []))), {})
        acceptance = node.get("checkpoint_status", "pending")
        quality = {"accepted": "accepted", "accepted_with_limits": "accepted_with_limits",
                   "pass": "accepted", "repair_requested": "needs_repair",
                   "blocked": "not_accepted", "skipped": "not_assessed"}.get(acceptance, "not_assessed")
        issues = [issue for issue in state.get("issues", {}).values()
                  if issue.get("status") == "open" and node_id in
                  {issue.get("source_node"), issue.get("repair_owner_node")}]
        rows.append({"node_id": node_id, "module": node.get("module"), "status": node.get("status"),
                     "quality_status": quality, "checkpoint_status": acceptance,
                     "reason": checkpoint.get("director_reason") if checkpoint.get("checkpoint_status") == acceptance else None,
                     "stop_reason": attempt.get("stop_reason"), "stop_outcome": attempt.get("stop_outcome"),
                     "skip_reason": node.get("skip_reason"), "open_issue_ids": [row.get("id") for row in issues]})
    return rows


def director_notice(rows, *, ready=False):
    attention = [row for row in rows if row["quality_status"] != "accepted" or row["open_issue_ids"]]
    return {"must_disclose": bool(attention) or not ready,
            "instruction": "Tell the user which steps were incomplete, failed quality checks, were skipped or accepted with limits, "
                           "why, and which saved files are available. Do not describe a partial/unreviewed file as a finished article.",
            "stages_requiring_disclosure": [row["node_id"] for row in attention]}


def deliver_recovery(root, state, *, decision, final_type, reason, write_json, sha256_path, now):
    """All inputs are registered refs or immutable stop snapshots, never live outputs."""
    rows = stage_outcomes(state)
    candidates, problems, seen = [], [], set()
    problems.extend({"path": str(path), "reason": "Uncommitted preparation journal preserved; worker creation is not established by this journal"}
                    for path in sorted((root / "transactions").glob("prepare-*.json")))
    for node_id, node in state.get("nodes", {}).items():
        ref = node.get("artifact_ref")
        if ref:
            owner_attempt = next((a["attempt"] for a in reversed(node.get("attempts", []))
                                  if (a.get("artifact_ref") or {}).get("sha256") == ref["sha256"]), 0)
            candidates.append({**ref, "node_id": node_id, "attempt": owner_attempt, "recovery_status": "registered_candidate"})
        for attempt in node.get("attempts", []):
            for stop_index, stop in enumerate(attempt.get("stops", [])):
                ref = stop.get("partial_output")
                if ref:
                    candidates.append({**ref, "node_id": node_id, "attempt": attempt["attempt"], "stop_index": stop_index,
                                       "artifact_type": ref.get("artifact_type") or attempt.get("output_artifact_type"),
                                       "recovery_status": "partial_unreviewed"})
    # Read only the declared invocation metadata to type historical snapshots.
    for row in candidates:
        if row.get("artifact_type") is None:
            attempt = next(a for a in state["nodes"][row["node_id"]]["attempts"] if a["attempt"] == row["attempt"])
            try:
                invocation = json.loads(Path(attempt["invocation_path"]).read_text(encoding="utf-8"))
                row["artifact_type"] = invocation["output"]["artifact_type"]
            except (OSError, ValueError, KeyError, TypeError):
                row["artifact_type"] = "untyped_partial"
    if final_type:
        imported = state.get("artifacts", {}).get(final_type, [])
        if imported and not any(row["artifact_type"] == final_type for row in candidates):
            candidates.insert(0, {**imported[-1], "node_id": "user-import", "recovery_status": "saved_input"})

    fingerprint = {"plan": state.get("current_plan"), "decision": decision, "final_type": final_type,
                   "reason": reason, "stages": rows, "candidates": candidates, "issues": state.get("issues", {})}
    digest = hashlib.sha256(json.dumps(fingerprint, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    destination = root / "outputs" / f"recovery-{digest[:16]}"
    staging = root / "outputs" / f".recovery-{uuid.uuid4().hex}.tmp"
    staging.mkdir(parents=True)
    copied = []
    try:
        for row in candidates:
            key = (row["path"], row.get("sha256"))
            if key in seen:
                continue
            seen.add(key)
            source = Path(row["path"])
            try:
                if not source.is_file() or sha256_path(source) != row.get("sha256"):
                    problems.append({"path": str(source), "reason": "Saved file missing or SHA changed; not delivered"})
                    continue
                relative = Path("files") / f"{len(copied) + 1:03d}" / source.name
                target = staging / relative
                target.parent.mkdir(parents=True)
                shutil.copy2(source, target)
                if sha256_path(target) != row["sha256"]:
                    raise OSError("source changed while copying recovery output")
                assets = []
                for asset in row.get("assets", []):
                    rel = Path(asset["relative_path"])
                    if rel.is_absolute() or ".." in rel.parts or rel == Path('.') or rel == Path(source.name):
                        problems.append({"path": asset.get("path"), "reason": "Unsafe/colliding asset path; not delivered"})
                        continue
                    original = Path(asset["path"])
                    if not original.is_file() or sha256_path(original) != asset["sha256"]:
                        problems.append({"path": str(original), "reason": "Saved asset missing or SHA changed; not delivered"})
                        continue
                    saved = target.parent / rel
                    saved.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(original, saved)
                    if sha256_path(saved) != asset["sha256"]:
                        raise OSError("asset changed while copying recovery output")
                    assets.append({**asset, "path": str(destination / relative.parent / rel)})
                copied.append({**row, "source_path": str(source), "path": str(destination / relative), "assets": assets})
            except OSError as exc:
                # Storage failures must be retryable; do not claim a successful delivery.
                raise OSError(f"Recovery copy failed for {source}: {exc}") from exc

        eligible = [row for row in copied if not final_type or row["artifact_type"] == final_type]
        if not final_type:
            prose = [row for row in eligible if row["artifact_type"] in {"draft_content", "edited_content", "html_content"}]
            eligible = prose or eligible
        order = {row["node_id"]: index for index, row in enumerate(rows)}
        try:
            plan = json.loads(Path(state['current_plan']['path']).read_text(encoding='utf-8'))
            order = {node['id']: index for index, node in enumerate(plan['nodes'])}
        except (OSError, ValueError, KeyError, TypeError):
            pass
        # A completed same-attempt result supersedes its earlier stop snapshots;
        # a newer interrupted repair supersedes the older candidate only as partial.
        selected = max(eligible, key=lambda row: (order.get(row['node_id'], -1), row.get('attempt', 0),
                       row['recovery_status'] == 'registered_candidate', row.get('stop_index', 0))) if eligible else None
        lines = ["# Незавершённый результат", "", reason or "Задача не завершена. Ниже сохранённые материалы и ограничения.", "",
                 "Готовность к публикации не подтверждена. Partial-файлы не прошли приёмку; их факты и полноту нужно проверить.", "",
                 "## Состояние этапов", ""]
        labels = {"accepted": "принят", "accepted_with_limits": "принят с ограничениями",
                  "needs_repair": "требует доработки", "not_accepted": "не принят", "not_assessed": "качество не оценено"}
        for row in rows:
            details = [row.get(key) for key in ("reason", "stop_reason", "skip_reason") if row.get(key)]
            lines.append(f"- {row['node_id']}: {labels[row['quality_status']]}; состояние {row['status']}. " + " ".join(details))
        lines += ["", "## Сохранённые материалы", ""]
        for row in copied:
            relative = Path(row["path"]).relative_to(destination).as_posix()
            lines.append(f"- [{row['node_id']} / {row['artifact_type']}](<{relative}>): {row['recovery_status']}; SHA256 `{row['sha256']}`.")
        if not copied:
            lines.append("Выходных материалов ещё нет. Сохранён отчёт об остановке; наличие отчёта не означает выполнение задачи.")
        issues = [row for row in state.get("issues", {}).values() if row.get("status") == "open"]
        if issues or problems:
            lines += ["", "## Незакрытые замечания", ""]
            lines += [f"- {row.get('id')}: {row.get('severity')} — {row.get('repair_scope') or row.get('title') or row.get('observed') or 'см. JSON-отчёт'}" for row in issues]
            lines += [f"- {row['path']}: {row['reason']}" for row in problems]
        lines += ["", "## Продолжение", "", "Продолжайте этот Run Pack с сохранёнными входами и историей. "
                  "Сначала установите фактический исход ещё активных workers. Новые источники подключайте после их остановки. "
                  "Исчерпанный бюджет можно расширить только по явному запросу пользователя через extend-budget; "
                  "это не сбрасывает историю и не принимает незавершённые этапы."]
        presentation = staging / "recovery.md"
        presentation.write_text("\n".join(lines) + "\n", encoding="utf-8")
        presentation_ref = {"artifact_type": "recovery_report", "path": str(destination / "recovery.md"),
                            "sha256": sha256_path(presentation), "summary": "Saved work and explicit incomplete stage outcomes."}
        report = {"artifact_type": "material_report", "schema_version": 1, "run_id": state["run_id"],
                  "decision": decision, "requested_final_artifact_type": final_type, "reason": reason,
                  "execution_status": "incomplete", "task_status": "limited_or_blocked", "publication_status": "not_assessed",
                  "final_artifact": selected or presentation_ref, "presentation_artifact": presentation_ref,
                  "companion_artifacts": copied, "stage_outcomes": rows,
                  "director_notice": director_notice(rows), "open_issues": issues,
                  "incomplete_nodes": [row["node_id"] for row in rows if row["status"] not in {"pass", "pass_with_warnings", "skipped"}
                                       or row["quality_status"] not in {"accepted", "accepted_with_limits"}],
                  "active_workers": [row["node_id"] for row in rows if row["status"] in {"running", "prepared"}],
                  "delivery_limitations": problems, "quality_scorecard": None,
                  "recovery_evidence": {"publication_assessment": "not_assessed", "node_evidence": rows},
                  "report_path": str(destination / "material-report.json"), "finished_at": now()}
        if any(row["recovery_status"] == "partial_unreviewed" for row in copied):
            report["delivery_limitations"].append({"reason": "Partial files are incomplete and unreviewed; local assets may not have been captured."})
        write_json(staging / "material-report.json", report)
        if destination.exists():
            # A prior command may have committed delivery but failed to save state.
            old = json.loads((destination / "material-report.json").read_text(encoding="utf-8"))
            for ref in [old["presentation_artifact"], *old["companion_artifacts"],
                        *(asset for row in old["companion_artifacts"] for asset in row.get("assets", []))]:
                if sha256_path(Path(ref["path"])) != ref["sha256"]:
                    raise ValueError("Recovery delivery changed; preserve it and inspect its integrity before retrying")
            report = old
        else:
            staging.rename(destination)
        write_json(root / "reports" / "material-report.json", report)
        return report
    finally:
        if staging.exists():
            shutil.rmtree(staging)

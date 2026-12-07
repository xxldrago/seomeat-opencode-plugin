from __future__ import annotations

import html
import json
import math
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

from .utils import sha256_file, stable_hash


SVG_NS = "http://www.w3.org/2000/svg"
VISUAL_FILE_EXTENSIONS = {".svg", ".png", ".jpg", ".jpeg", ".webp"}
ET.register_namespace("", SVG_NS)


def select_visual_format(request: dict[str, Any], capabilities: dict[str, Any]) -> dict[str, Any]:
    goal = str(request.get("goal", "")).lower()
    has_numeric_data = bool(request.get("numeric_data"))
    exact_labels = bool(request.get("exact_labels"))
    type_hint = str(request.get("type_hint", "")).lower()
    if has_numeric_data or type_hint in {"chart", "graph", "rating", "scale"}:
        selected = "deterministic_chart"
        reason = "Numeric values and scales require deterministic rendering."
    elif exact_labels or type_hint in {"process", "matrix", "comparison", "timeline", "infographic"}:
        selected = "svg"
        reason = "Exact labels and structured relationships require editable SVG."
    elif type_hint in {"cover", "hero", "concept", "atmosphere", "illustration"} or any(
        word in goal for word in ("облож", "hero", "атмосфер", "концепт", "иллюстрац")
    ):
        selected = "raster_ai" if capabilities.get("image_generation") else "raster_prompt_only"
        reason = "Conceptual imagery is best handled by an image generator."
    else:
        selected = "svg"
        reason = "A precise, portable visual is the safest default."
    return {
        "format": selected,
        "reason": reason,
        "image_generator_available": bool(capabilities.get("image_generation")),
        "requires_verified_data": selected == "deterministic_chart",
        "requires_alt_text": True,
    }


def build_raster_prompt(request: dict[str, Any], visual_profile: dict[str, Any]) -> dict[str, Any]:
    prompt = {
        "subject": request.get("subject"),
        "goal": request.get("goal"),
        "composition": request.get("composition") or visual_profile.get("raster", {}).get("composition"),
        "palette": visual_profile.get("palette", []),
        "style": visual_profile.get("raster", {}).get("style"),
        "must_include": request.get("must_include", []),
        "must_avoid": request.get("must_avoid", []),
        "text_in_image": "avoid unless explicitly required",
    }
    return {"prompt": json.dumps(prompt, ensure_ascii=False), "prompt_spec": prompt}


def _svg_text(x: float, y: float, value: Any, size: int = 18, weight: int = 400, anchor: str = "start") -> str:
    return (
        f'<text x="{x}" y="{y}" font-family="Arial, sans-serif" font-size="{size}" '
        f'font-weight="{weight}" text-anchor="{anchor}" fill="#172033">{html.escape(str(value))}</text>'
    )


def build_svg(spec: dict[str, Any]) -> str:
    kind = spec.get("kind", "process")
    width = int(spec.get("width", 1200))
    if width < 320 or width > 4096:
        raise ValueError("SVG width must be between 320 and 4096")
    background = spec.get("background", "#ffffff")
    accent = spec.get("accent", "#5B5CE2")
    title = spec.get("title", "")
    body: list[str] = [f'<rect width="100%" height="100%" fill="{html.escape(background)}"/>']
    if title:
        body.append(_svg_text(60, 60, title, size=28, weight=700))

    if kind == "process":
        steps = list(spec.get("steps", []))
        columns = min(4, max(1, len(steps)))
        rows = max(1, (len(steps) + columns - 1) // columns)
        box_w = (width - 120 - (columns - 1) * 30) / columns
        box_h = 130
        for index, step in enumerate(steps):
            row, column = divmod(index, columns)
            x = 60 + column * (box_w + 30)
            y = 100 + row * 170
            body.append(f'<rect x="{x:.1f}" y="{y}" width="{box_w:.1f}" height="{box_h}" rx="18" fill="#F3F4FF" stroke="{html.escape(accent)}" stroke-width="2"/>')
            body.append(_svg_text(x + 24, y + 38, index + 1, size=16, weight=700))
            body.append(_svg_text(x + 24, y + 76, step.get("title", ""), size=18, weight=700))
            body.append(_svg_text(x + 24, y + 106, step.get("caption", ""), size=14))
        height = 130 + rows * 170
    elif kind == "comparison":
        columns_data = list(spec.get("columns", []))
        columns = max(1, len(columns_data))
        box_w = (width - 120 - (columns - 1) * 24) / columns
        max_rows = max((len(column.get("items", [])) for column in columns_data), default=0)
        height = 180 + max_rows * 42
        for index, column_data in enumerate(columns_data):
            x = 60 + index * (box_w + 24)
            body.append(f'<rect x="{x:.1f}" y="100" width="{box_w:.1f}" height="{height - 140}" rx="18" fill="#F8F9FC" stroke="#D9DDEA"/>')
            body.append(_svg_text(x + 24, 140, column_data.get("title", ""), size=20, weight=700))
            for row, item in enumerate(column_data.get("items", [])):
                body.append(_svg_text(x + 24, 184 + row * 42, f"• {item}", size=15))
    elif kind == "bar_chart":
        data = list(spec.get("data", []))
        try:
            values = [float(item["value"]) for item in data]
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError("bar_chart values must be finite numbers") from exc
        if any(not math.isfinite(value) for value in values):
            raise ValueError("bar_chart values must be finite numbers")
        if any(value < 0 for value in values):
            raise ValueError("bar_chart currently supports non-negative values only")
        maximum = max(values, default=1.0) or 1.0
        height = 170 + len(data) * 56
        for index, item in enumerate(data):
            y = 120 + index * 56
            value = float(item["value"])
            bar_width = (width - 420) * value / maximum
            body.append(_svg_text(60, y + 24, item.get("label", ""), size=16))
            body.append(f'<rect x="300" y="{y}" width="{bar_width:.1f}" height="32" rx="8" fill="{html.escape(accent)}"/>')
            body.append(_svg_text(320 + bar_width, y + 24, item.get("display", value), size=15, weight=700))
    else:
        raise ValueError(f"unsupported SVG kind: {kind}")

    root = (
        f'<svg xmlns="{SVG_NS}" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" role="img" aria-label="{html.escape(str(spec.get("alt", title)))}">'
        + "".join(body)
        + "</svg>"
    )
    return root


def validate_svg(path: str | Path, expected_labels: list[str] | None = None, expected_values: list[Any] | None = None) -> list[str]:
    blockers: list[str] = []
    source = Path(path)
    try:
        root = ET.fromstring(source.read_text(encoding="utf-8"))
    except Exception as exc:
        return [f"svg_parse_error:{type(exc).__name__}"]
    if root.tag not in {f"{{{SVG_NS}}}svg", "svg"}:
        blockers.append("svg_root_missing")
    if not root.get("viewBox"):
        blockers.append("svg_viewbox_missing")
    passive_elements = {
        "svg", "g", "rect", "circle", "ellipse", "line", "polyline",
        "polygon", "path", "text", "tspan", "title", "desc", "defs",
        "clipPath", "mask", "linearGradient", "radialGradient", "stop",
    }
    allowed_attributes = {
        "width", "height", "viewbox", "role", "aria-label", "aria-labelledby",
        "aria-describedby", "id", "x", "y", "x1", "y1", "x2", "y2",
        "cx", "cy", "r", "rx", "ry", "d", "points", "transform", "fill",
        "stroke", "stroke-width", "opacity", "fill-opacity", "stroke-opacity",
        "stroke-linecap", "stroke-linejoin", "font-family", "font-size",
        "font-weight", "text-anchor", "dominant-baseline", "offset",
        "stop-color", "stop-opacity", "gradientunits", "gradienttransform",
        "clip-path", "mask",
    }
    for element in root.iter():
        local = element.tag.rsplit("}", 1)[-1]
        if local not in passive_elements:
            blockers.append(f"forbidden_svg_element:{local}")
        for attribute, value in element.attrib.items():
            local_attribute = attribute.rsplit("}", 1)[-1].lower()
            if local_attribute.startswith("on"):
                blockers.append(f"svg_event_handler:{local_attribute}")
            if local_attribute not in allowed_attributes:
                blockers.append(f"forbidden_svg_attribute:{local_attribute}")
            normalized_value = str(value).strip()
            if local_attribute in {"href", "xlink:href", "style"}:
                blockers.append(f"forbidden_svg_attribute:{local_attribute}")
            if re.search(r"(?:javascript|vbscript|file|data|https?):|//", normalized_value, re.I):
                blockers.append("unsafe_svg_reference")
            for url_value in re.findall(r"url\((.*?)\)", normalized_value, re.I):
                if not re.fullmatch(r"\s*#[A-Za-z_][A-Za-z0-9_.:-]*\s*", url_value):
                    blockers.append("unsafe_svg_reference")
    visible_text = " ".join("".join(root.itertext()).split())
    for label in expected_labels or []:
        if str(label) not in visible_text:
            blockers.append(f"expected_label_missing:{label}")
    for value in expected_values or []:
        if str(value) not in visible_text:
            blockers.append(f"expected_value_missing:{value}")
    return sorted(set(blockers))


def _actual_asset_format(path: Path) -> str:
    """Identify the stored format from file bytes, not from the manifest."""
    head = path.read_bytes()[:1024]
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if head.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if len(head) >= 12 and head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "webp"
    normalized = head.lstrip(b"\xef\xbb\xbf \t\r\n").lower()
    if normalized.startswith(b"<svg") or (
        normalized.startswith(b"<?xml") and b"<svg" in normalized
    ):
        return "svg"
    return "unknown"


def _numeric_svg_length(value: str | None) -> float | None:
    if value is None:
        return None
    match = re.fullmatch(r"\s*([0-9]+(?:\.[0-9]+)?)\s*(?:px)?\s*", value)
    return float(match.group(1)) if match else None


def _svg_measured_constraints(path: Path) -> dict[str, Any]:
    root = ET.fromstring(path.read_text(encoding="utf-8"))
    raw_viewbox = root.get("viewBox")
    viewbox: list[float] | None = None
    if raw_viewbox:
        try:
            values = [float(value) for value in re.split(r"[\s,]+", raw_viewbox.strip())]
        except ValueError:
            values = []
        if len(values) == 4 and values[2] > 0 and values[3] > 0:
            viewbox = values
    text_elements = [
        element
        for element in root.iter()
        if element.tag.rsplit("}", 1)[-1] in {"text", "tspan"}
        and "".join(element.itertext()).strip()
    ]
    font_sizes = [
        size
        for element in text_elements
        if (size := _numeric_svg_length(element.get("font-size"))) is not None
    ]
    viewbox_width = viewbox[2] if viewbox else None
    viewbox_height = viewbox[3] if viewbox else None
    assumed_mobile_width = 360
    minimum_font_size = min(font_sizes) if font_sizes else None
    projected_minimum = (
        minimum_font_size * min(1.0, assumed_mobile_width / viewbox_width)
        if minimum_font_size is not None and viewbox_width
        else None
    )
    deterministic_mobile_status = (
        "pass"
        if viewbox is not None
        and (not text_elements or (projected_minimum is not None and projected_minimum >= 12))
        else "needs_independent_review"
    )
    return {
        "viewbox": viewbox,
        "viewbox_raw": raw_viewbox,
        "viewbox_valid": viewbox is not None,
        "viewbox_width": viewbox_width,
        "viewbox_height": viewbox_height,
        "aspect_ratio": (
            round(viewbox_width / viewbox_height, 4)
            if viewbox_width and viewbox_height
            else None
        ),
        "declared_width": _numeric_svg_length(root.get("width")),
        "declared_height": _numeric_svg_length(root.get("height")),
        "text_element_count": len(text_elements),
        "measured_font_size_count": len(font_sizes),
        "minimum_font_size_px": minimum_font_size,
        "assumed_mobile_width_px": assumed_mobile_width,
        "projected_minimum_font_size_px": (
            round(projected_minimum, 2) if projected_minimum is not None else None
        ),
        "deterministic_mobile_status": deterministic_mobile_status,
    }


def _png_dimensions(path: Path) -> tuple[int, int] | None:
    head = path.read_bytes()[:24]
    if len(head) >= 24 and head.startswith(b"\x89PNG\r\n\x1a\n"):
        return int.from_bytes(head[16:20], "big"), int.from_bytes(head[20:24], "big")
    return None


def _jpeg_dimensions(path: Path) -> tuple[int, int] | None:
    data = path.read_bytes()
    if not data.startswith(b"\xff\xd8"):
        return None
    offset = 2
    while offset + 9 < len(data):
        if data[offset] != 0xFF:
            offset += 1
            continue
        marker = data[offset + 1]
        offset += 2
        if marker in {0xD8, 0xD9}:
            continue
        if offset + 2 > len(data):
            break
        length = int.from_bytes(data[offset : offset + 2], "big")
        if length < 2 or offset + length > len(data):
            break
        if marker in {
            0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7,
            0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF,
        } and length >= 7:
            height = int.from_bytes(data[offset + 3 : offset + 5], "big")
            width = int.from_bytes(data[offset + 5 : offset + 7], "big")
            return width, height
        offset += length
    return None


def _raster_measured_constraints(path: Path, actual_format: str) -> dict[str, Any]:
    dimensions = (
        _png_dimensions(path)
        if actual_format == "png"
        else _jpeg_dimensions(path)
        if actual_format == "jpeg"
        else None
    )
    width, height = dimensions if dimensions else (None, None)
    return {
        "pixel_width": width,
        "pixel_height": height,
        "aspect_ratio": round(width / height, 4) if width and height else None,
        "dimensions_measured": dimensions is not None,
        "deterministic_mobile_status": (
            "pass" if width is not None and width >= 360 else "needs_independent_review"
        ),
    }


def _mobile_readability_result(
    asset: dict[str, Any],
    actual_sha256: str | None,
    measured: dict[str, Any],
    asset_blockers: list[str],
) -> dict[str, Any]:
    review = asset.get("mobile_readability_review")
    review_status = "not_run"
    reviewer_run_id = None
    candidate_sha256 = None
    if review is not None:
        if not isinstance(review, dict):
            asset_blockers.append("mobile_readability_review_invalid")
        else:
            review_status = str(review.get("status", ""))
            reviewer_run_id = review.get("reviewer_run_id")
            candidate_sha256 = review.get("candidate_sha256")
            if review_status not in {"pass", "fail", "not_applicable"}:
                asset_blockers.append("mobile_readability_status_invalid")
            if review_status in {"pass", "fail"} and (
                not isinstance(reviewer_run_id, str) or not reviewer_run_id.strip()
            ):
                asset_blockers.append("mobile_readability_reviewer_missing")
            if candidate_sha256 != actual_sha256:
                asset_blockers.append("mobile_readability_candidate_hash_mismatch")
            if review_status == "fail":
                asset_blockers.append("mobile_readability_failed")
    deterministic_status = measured.get("deterministic_mobile_status", "needs_independent_review")
    if (
        asset.get("mobile_readability_required") is True
        and deterministic_status != "pass"
        and review_status != "pass"
    ):
        asset_blockers.append("mobile_readability_required_but_unpassed")
    return {
        "deterministic_status": deterministic_status,
        "independent_review_status": review_status,
        "reviewer_run_id": reviewer_run_id,
        "candidate_sha256": candidate_sha256,
        "required": asset.get("mobile_readability_required") is True,
    }


def _visual_asset_scope(
    manifest: dict[str, Any],
    root: Path,
    referenced_paths: set[str],
) -> tuple[list[Path], list[str], list[str]]:
    blockers: list[str] = []
    warnings: list[str] = []
    declared_roots = manifest.get("asset_roots")
    scope_roots: list[Path] = []
    if declared_roots is not None:
        if not isinstance(declared_roots, list) or not declared_roots:
            blockers.append("asset_roots_invalid")
            declared_roots = []
        for index, value in enumerate(declared_roots, start=1):
            relative = Path(str(value or ""))
            resolved = (root / relative).resolve()
            if relative.is_absolute() or ".." in relative.parts or (
                resolved != root and root not in resolved.parents
            ):
                blockers.append(f"asset_root_unsafe:{index}")
                continue
            if resolved == root:
                warnings.append("asset_scope_uses_broad_base_dir")
            elif not resolved.is_dir():
                blockers.append(f"asset_root_missing:{relative.as_posix()}")
            scope_roots.append(resolved)
    else:
        for relative_text in referenced_paths:
            parent = Path(relative_text).parent
            if parent == Path("."):
                continue
            resolved = (root / parent).resolve()
            if root in resolved.parents:
                scope_roots.append(resolved)
        if not scope_roots:
            warnings.append("stale_scan_skipped_without_manifest_bound_asset_root")
    unique = sorted(set(scope_roots), key=lambda path: path.as_posix())
    return unique, sorted(set(blockers)), sorted(set(warnings))


def validate_visual_manifest(manifest: dict[str, Any], base_dir: str | Path, final_content: str = "") -> dict[str, Any]:
    root = Path(base_dir).resolve()
    blockers: list[str] = []
    assets_report: list[dict[str, Any]] = []
    seen_paths: set[str] = set()
    seen_ids: set[str] = set()
    assets = manifest.get("assets")
    if not isinstance(assets, list) or not assets:
        blockers.append("visual_assets_required")
        assets = []
    for asset in assets:
        if not isinstance(asset, dict):
            blockers.append("visual_asset_not_object")
            continue
        asset_id = asset.get("id")
        if not asset_id:
            blockers.append("asset_id_missing")
        elif str(asset_id) in seen_ids:
            blockers.append(f"duplicate_asset_id:{asset_id}")
        seen_ids.add(str(asset_id))
        relative_path = Path(str(asset.get("path", "")))
        relative = relative_path.as_posix()
        path = (root / relative_path).resolve()
        if (
            relative_path.is_absolute()
            or ".." in relative_path.parts
            or root not in path.parents
        ):
            blockers.append(f"asset_path_escape:{asset_id}")
            continue
        if relative in seen_paths:
            blockers.append(f"duplicate_asset_path:{relative}")
        seen_paths.add(relative)
        asset_blockers: list[str] = []
        actual_sha256: str | None = None
        actual_size: int | None = None
        actual_format: str | None = None
        measured_constraints: dict[str, Any] = {}
        if not path.is_file():
            asset_blockers.append("file_missing")
        if not str(asset.get("alt_text", "")).strip():
            asset_blockers.append("alt_text_missing")
        if not asset.get("content_anchor"):
            asset_blockers.append("content_anchor_missing")
        elif final_content and str(asset["content_anchor"]) not in final_content:
            asset_blockers.append("content_anchor_not_found")
        if asset.get("contains_data") and not asset.get("source_refs"):
            asset_blockers.append("data_sources_missing")
        accepted_candidate = asset.get("accepted_candidate")
        if accepted_candidate is not None:
            if not isinstance(accepted_candidate, dict):
                asset_blockers.append("accepted_candidate_binding_invalid")
            else:
                if accepted_candidate.get("producer_step_id") not in {
                    "generate-raster-visuals",
                    "create-svg-or-chart",
                }:
                    asset_blockers.append("accepted_candidate_step_invalid")
                execution_number = accepted_candidate.get(
                    "producer_execution_number"
                )
                if (
                    not isinstance(execution_number, int)
                    or isinstance(execution_number, bool)
                    or execution_number < 1
                    or execution_number > 3
                ):
                    asset_blockers.append("accepted_candidate_execution_invalid")
                if not re.fullmatch(
                    r"[a-f0-9]{64}",
                    str(accepted_candidate.get("candidate_sha256") or ""),
                ):
                    asset_blockers.append("accepted_candidate_hash_invalid")
        if path.is_file() and path.suffix.lower() == ".svg":
            asset_blockers.extend(validate_svg(path, asset.get("expected_labels"), asset.get("expected_values")))
        if path.is_file():
            digest = sha256_file(path)
            actual_sha256 = digest
            actual_size = path.stat().st_size
            actual_format = _actual_asset_format(path)
            if actual_format == "svg":
                try:
                    measured_constraints = _svg_measured_constraints(path)
                except Exception as exc:
                    asset_blockers.append(
                        f"svg_measurement_error:{type(exc).__name__}"
                    )
            elif actual_format in {"png", "jpeg", "webp"}:
                measured_constraints = _raster_measured_constraints(
                    path, actual_format
                )
            expected = asset.get("sha256")
            if not expected:
                asset_blockers.append("sha256_missing")
            elif expected != digest:
                asset_blockers.append("sha256_mismatch")
            # Candidate-to-asset binding needs the producer attempt. It is
            # enforced while Run Pack evidence is snapshotted, where both
            # direct asset candidates and hash-bound asset manifests can be
            # verified. This standalone diagnostic only owns working bytes.
            suffix = path.suffix.lower()
            declared_format = asset.get("format")
            if declared_format == "svg" and suffix != ".svg":
                asset_blockers.append("format_extension_mismatch")
            if declared_format == "svg" and actual_format != "svg":
                asset_blockers.append("format_content_mismatch")
            if declared_format == "raster_ai" and suffix not in {".png", ".jpg", ".jpeg", ".webp"}:
                asset_blockers.append("format_extension_mismatch")
            if declared_format == "raster_ai" and actual_format not in {
                "png", "jpeg", "webp",
            }:
                asset_blockers.append("format_content_mismatch")
            if declared_format == "deterministic_chart" and suffix not in {".svg", ".png"}:
                asset_blockers.append("format_extension_mismatch")
            if declared_format == "deterministic_chart" and actual_format not in {
                "svg", "png",
            }:
                asset_blockers.append("format_content_mismatch")
        mobile_readability = _mobile_readability_result(
            asset,
            actual_sha256,
            measured_constraints,
            asset_blockers,
        )
        blockers.extend(f"{asset_id}:{value}" for value in asset_blockers)
        assets_report.append({
            "id": asset_id,
            "path": relative,
            "sha256": actual_sha256,
            "size": actual_size,
            "format": actual_format,
            "measured_constraints": measured_constraints,
            "mobile_readability": mobile_readability,
            "blockers": sorted(set(asset_blockers)),
        })
    referenced = {
        Path(str(asset.get("path"))).as_posix()
        for asset in assets
        if isinstance(asset, dict) and asset.get("path")
    }
    scope_roots, scope_blockers, scope_warnings = _visual_asset_scope(
        manifest,
        root,
        referenced,
    )
    blockers.extend(scope_blockers)
    if manifest.get("asset_roots") is not None and scope_roots:
        for relative_text in referenced:
            resolved_asset = (root / relative_text).resolve()
            if not any(
                scope_root == resolved_asset or scope_root in resolved_asset.parents
                for scope_root in scope_roots
            ):
                blockers.append(
                    f"asset_outside_declared_roots:{relative_text}"
                )
    declared_files = {
        path.relative_to(root).as_posix()
        for scope_root in scope_roots
        if scope_root.is_dir()
        for path in scope_root.rglob("*")
        if path.is_file() and path.suffix.casefold() in VISUAL_FILE_EXTENSIONS
    }
    stale = sorted(declared_files - referenced)
    if stale:
        blockers.extend(f"stale_unreferenced_asset:{path}" for path in stale)
    result = {
        "schema_version": 1,
        "artifact_type": "visual_qa_report",
        "acceptance_scope": "diagnostic_only",
        "assets": assets_report,
        "asset_scope_roots": [
            path.relative_to(root).as_posix() or "." for path in scope_roots
        ],
        "scope_warnings": scope_warnings,
        "stale_assets": stale,
        "independent_visual_review_required": True,
        "blockers": sorted(set(blockers)),
        "status": "pass" if not blockers else "fail",
    }
    result["report_sha256"] = stable_hash(result)
    return result

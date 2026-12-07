from __future__ import annotations

import html
import json
import re
from html.parser import HTMLParser
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import unquote, urlsplit

from .utils import sha256_bytes, stable_hash


_HEADING_RE = re.compile(r"^(#{1,6})[ \t]+(.+?)\s*$")
_UNORDERED_RE = re.compile(r"^[ \t]{0,3}[-+*][ \t]+(.+?)\s*$")
_ORDERED_RE = re.compile(r"^[ \t]{0,3}\d+[.)][ \t]+(.+?)\s*$")
_BLOCKQUOTE_RE = re.compile(r"^[ \t]{0,3}>[ \t]?(.*?)\s*$")
_FOOTNOTE_DEFINITION_RE = re.compile(
    r"^[ \t]{0,3}\[\^([A-Za-z0-9_-]+)\]:[ \t]+(.+?)\s*$"
)
_FOOTNOTE_REFERENCE_RE = re.compile(r"\[\^([A-Za-z0-9_-]+)\]")
_FOOTNOTE_TOKEN_RE = re.compile(
    r"!?\[[^\]\n]+\]\([^)\n]+\)|https?://[^\s<>()]+"
)
_TABLE_SEPARATOR_RE = re.compile(
    r"^\s*\|?\s*:?-{3,}:?\s*(?:\|\s*:?-{3,}:?\s*)+\|?\s*$"
)
_INLINE_RE = re.compile(r"(!?)\[([^\]\n]+)\]\(([^)\n]+)\)")
_MARKDOWN_RESIDUE_RE = re.compile(
    r"!?\[[^\]\n]+\]\([^)\n]+\)|\[\^[A-Za-z0-9_-]+\](?::)?"
    r"|\*\*[^\n*]+\*\*|__[^\n_]+__|`[^\n`]+`"
)
_BLOCK_MARKDOWN_RESIDUE_RE = re.compile(
    r"(?m)^(?:#{1,6}[ \t]+|[ \t]{0,3}(?:[-+*>]|\d+[.)])[ \t]+|```|~~~)"
    r"|^\s*---+\s*$"
)
_SHA256_RE = re.compile(r"^[a-f0-9]{64}$")
_SAFE_LANGUAGE_RE = re.compile(r"^[A-Za-z]{2,8}(?:-[A-Za-z0-9]{1,8})*$")
_VOID_HTML_TAGS = frozenset({"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"})
HTML_PAGE_FUNCTIONS = frozenset({
    "informational_article",
    "commercial_landing",
    "comparison_rating",
})


def _sha256_text(value: str) -> str:
    return sha256_bytes(value.encode("utf-8"))


def _safe_relative_reference(value: str, *, field: str) -> str:
    reference = html.unescape(str(value or "").strip())
    if not reference:
        raise ValueError(f"{field}_empty")
    if "\\" in reference or "\x00" in reference:
        raise ValueError(f"{field}_unsafe")
    if reference.startswith("#"):
        if field == "image_reference":
            raise ValueError(f"{field}_unsafe")
        return reference

    decoded_reference = reference
    for _ in range(3):
        next_value = unquote(decoded_reference)
        if next_value == decoded_reference:
            break
        decoded_reference = next_value
    if "\\" in decoded_reference or "\x00" in decoded_reference:
        raise ValueError(f"{field}_unsafe")
    split = urlsplit(decoded_reference)
    if split.scheme or split.netloc or reference.startswith(("/", "//")):
        raise ValueError(f"{field}_must_be_relative")
    decoded_path = split.path
    path = PurePosixPath(decoded_path)
    if path.is_absolute() or not decoded_path or any(
        part in {"", ".", ".."} for part in path.parts
    ):
        raise ValueError(f"{field}_unsafe")
    if re.match(r"^[A-Za-z]:", decoded_path):
        raise ValueError(f"{field}_must_be_relative")
    return reference


def _safe_link_reference(value: str) -> str:
    reference = html.unescape(str(value or "").strip())
    if not reference or "\x00" in reference or "\\" in reference:
        raise ValueError("link_reference_unsafe")
    if reference.startswith("#"):
        return reference
    decoded = reference
    for _ in range(3):
        next_value = unquote(decoded)
        if next_value == decoded:
            break
        decoded = next_value
    split = urlsplit(decoded)
    if split.scheme:
        if split.scheme.casefold() not in {"http", "https"}:
            raise ValueError("link_reference_scheme_forbidden")
        if not split.hostname or split.username is not None or split.password is not None:
            raise ValueError("link_reference_unsafe")
        return reference
    return _safe_relative_reference(reference, field="link_reference")


def _plain_inline_text(value: str) -> str:
    plain = _INLINE_RE.sub(lambda match: match.group(2).strip(), value)
    return re.sub(r"(?:\*\*|__|[*_`])", "", plain).strip()


def _render_plain_inline(value: str, footnote_ids: set[str] | None = None) -> str:
    rendered = html.escape(value, quote=False)
    rendered = re.sub(r"`([^`\n]+)`", r"<code>\1</code>", rendered)
    rendered = re.sub(r"\*\*([^*\n]+)\*\*", r"<strong>\1</strong>", rendered)
    rendered = re.sub(r"__([^_\n]+)__", r"<strong>\1</strong>", rendered)
    rendered = re.sub(r"(?<!\*)\*([^*\n]+)\*(?!\*)", r"<em>\1</em>", rendered)
    rendered = re.sub(r"(?<!_)_([^_\n]+)_(?!_)", r"<em>\1</em>", rendered)
    if footnote_ids is not None:
        def replace_footnote(match: re.Match[str]) -> str:
            footnote_id = match.group(1)
            if footnote_id not in footnote_ids:
                raise ValueError(f"footnote_definition_missing:{footnote_id}")
            return (
                f'<sup id="fnref-{footnote_id}"><a href="#fn-{footnote_id}" '
                f'aria-label="Источник {footnote_id}">[{footnote_id}]</a></sup>'
            )

        rendered = _FOOTNOTE_REFERENCE_RE.sub(replace_footnote, rendered)
    return rendered


def _visual_projection(visual_manifest: dict[str, Any] | None) -> tuple[dict[str, str], str]:
    if visual_manifest is None:
        return {}, stable_hash({})
    if not isinstance(visual_manifest, dict):
        raise ValueError("visual_manifest_object_required")
    assets = visual_manifest.get("assets", [])
    if not isinstance(assets, list):
        raise ValueError("visual_manifest_assets_array_required")
    projection: dict[str, str] = {}
    for index, asset in enumerate(assets, start=1):
        if not isinstance(asset, dict):
            raise ValueError(f"visual_asset_not_object:{index}")
        relative = _safe_relative_reference(
            str(asset.get("path", "")), field="image_reference"
        )
        digest = str(asset.get("sha256", ""))
        if not _SHA256_RE.fullmatch(digest):
            raise ValueError(f"visual_asset_sha256_invalid:{index}")
        if relative in projection:
            raise ValueError(f"duplicate_visual_asset_path:{relative}")
        projection[relative] = digest
    return projection, stable_hash(visual_manifest)


def _render_inline(
    value: str,
    visual_paths: dict[str, str],
    footnote_ids: set[str] | None = None,
) -> tuple[str, set[str]]:
    output: list[str] = []
    referenced_visuals: set[str] = set()
    cursor = 0
    for match in _INLINE_RE.finditer(value):
        output.append(
            _render_plain_inline(value[cursor : match.start()], footnote_ids)
        )
        is_image, label, raw_reference = match.groups()
        field = "image_reference" if is_image else "link_reference"
        reference = (
            _safe_relative_reference(raw_reference, field=field)
            if is_image
            else _safe_link_reference(raw_reference)
        )
        escaped_reference = html.escape(reference, quote=True)
        escaped_label = html.escape(label.strip(), quote=True)
        if is_image:
            if reference not in visual_paths:
                raise ValueError(f"image_not_bound_to_visual_manifest:{reference}")
            referenced_visuals.add(reference)
            output.append(
                f'<img src="{escaped_reference}" alt="{escaped_label}" loading="lazy">'
            )
        else:
            output.append(f'<a href="{escaped_reference}">{escaped_label}</a>')
        cursor = match.end()
    output.append(_render_plain_inline(value[cursor:], footnote_ids))
    return "".join(output), referenced_visuals


def _render_footnote_definition(
    value: str,
    visual_paths: dict[str, str],
    footnote_ids: set[str],
) -> str:
    """Render a footnote definition and turn bare source URLs into links."""

    output: list[str] = []
    cursor = 0
    for match in _FOOTNOTE_TOKEN_RE.finditer(value):
        output.append(
            _render_inline(value[cursor : match.start()], visual_paths, footnote_ids)[0]
        )
        token = match.group(0)
        if token.startswith(("[", "![")):
            output.append(_render_inline(token, visual_paths, footnote_ids)[0])
        else:
            raw_url = token
            trailing = ""
            while raw_url and raw_url[-1] in ".,;:":
                trailing = raw_url[-1] + trailing
                raw_url = raw_url[:-1]
            reference = _safe_link_reference(raw_url)
            escaped = html.escape(reference, quote=True)
            output.append(f'<a href="{escaped}">{html.escape(raw_url)}</a>')
            output.append(html.escape(trailing))
        cursor = match.end()
    output.append(_render_inline(value[cursor:], visual_paths, footnote_ids)[0])
    return "".join(output)


def _split_table_row(value: str) -> list[str]:
    stripped = value.strip()
    if stripped.startswith("|"):
        stripped = stripped[1:]
    if stripped.endswith("|"):
        stripped = stripped[:-1]
    return [cell.strip() for cell in stripped.split("|")]


def _render_body(markdown: str, visual_paths: dict[str, str]) -> tuple[str, set[str], str | None]:
    blocks: list[str] = []
    paragraph: list[str] = []
    list_kind: str | None = None
    list_items: list[str] = []
    referenced_visuals: set[str] = set()
    first_h1: str | None = None

    source_lines = markdown.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    footnotes: dict[str, str] = {}
    lines: list[str] = []
    for line in source_lines:
        definition = _FOOTNOTE_DEFINITION_RE.match(line)
        if definition:
            footnote_id, content = definition.groups()
            if footnote_id in footnotes:
                raise ValueError(f"footnote_definition_duplicate:{footnote_id}")
            footnotes[footnote_id] = content.strip()
        else:
            lines.append(line)
    footnote_ids = set(footnotes)

    def render_inline(value: str) -> str:
        rendered, references = _render_inline(value, visual_paths, footnote_ids)
        referenced_visuals.update(references)
        return rendered

    def flush_paragraph() -> None:
        if paragraph:
            blocks.append(f"<p>{render_inline(' '.join(paragraph))}</p>")
            paragraph.clear()

    def flush_list() -> None:
        nonlocal list_kind
        if list_kind is not None:
            items = "\n".join(f"<li>{render_inline(item)}</li>" for item in list_items)
            blocks.append(f"<{list_kind}>\n{items}\n</{list_kind}>")
            list_items.clear()
            list_kind = None

    index = 0
    while index < len(lines):
        raw_line = lines[index]
        line = raw_line.rstrip()
        if not line.strip():
            flush_paragraph()
            index += 1
            continue
        if re.fullmatch(r"[ \t]{0,3}---+[ \t]*", line):
            flush_paragraph()
            flush_list()
            blocks.append("<hr>")
            index += 1
            continue
        if (
            "|" in line
            and index + 1 < len(lines)
            and _TABLE_SEPARATOR_RE.fullmatch(lines[index + 1])
        ):
            flush_paragraph()
            flush_list()
            headers = _split_table_row(line)
            separator = _split_table_row(lines[index + 1])
            if len(headers) < 2 or len(headers) != len(separator):
                raise ValueError("markdown_table_shape_invalid")
            index += 2
            rows: list[list[str]] = []
            while index < len(lines) and "|" in lines[index] and lines[index].strip():
                row = _split_table_row(lines[index])
                if len(row) != len(headers):
                    raise ValueError("markdown_table_shape_invalid")
                rows.append(row)
                index += 1
            head = "".join(f"<th>{render_inline(cell)}</th>" for cell in headers)
            body_rows = "\n".join(
                "<tr>" + "".join(f"<td>{render_inline(cell)}</td>" for cell in row) + "</tr>"
                for row in rows
            )
            body = f"\n<tbody>\n{body_rows}\n</tbody>" if rows else ""
            blocks.append(f"<table>\n<thead><tr>{head}</tr></thead>{body}\n</table>")
            continue
        heading = _HEADING_RE.match(line)
        unordered = _UNORDERED_RE.match(line)
        ordered = _ORDERED_RE.match(line)
        blockquote = _BLOCKQUOTE_RE.match(line)
        if heading:
            flush_paragraph()
            flush_list()
            level = len(heading.group(1))
            text = heading.group(2).strip()
            if level == 1 and first_h1 is None:
                first_h1 = text
            blocks.append(f"<h{level}>{render_inline(text)}</h{level}>")
        elif unordered or ordered:
            flush_paragraph()
            wanted_kind = "ul" if unordered else "ol"
            if list_kind != wanted_kind:
                flush_list()
                list_kind = wanted_kind
            list_items.append((unordered or ordered).group(1).strip())
        elif blockquote:
            flush_paragraph()
            flush_list()
            blocks.append(f"<blockquote><p>{render_inline(blockquote.group(1))}</p></blockquote>")
        else:
            flush_list()
            paragraph.append(line.strip())
        index += 1
    flush_paragraph()
    flush_list()
    if footnotes:
        items = []
        for footnote_id, content in footnotes.items():
            rendered = _render_footnote_definition(
                content,
                visual_paths,
                footnote_ids,
            )
            items.append(
                f'<li id="fn-{footnote_id}">{rendered} '
                f'<a href="#fnref-{footnote_id}" aria-label="Вернуться к ссылке">↩</a></li>'
            )
        blocks.append(
            '<section class="footnotes" aria-label="Источники">\n<ol>\n'
            + "\n".join(items)
            + "\n</ol>\n</section>"
        )
    return "\n".join(blocks), referenced_visuals, first_h1


def _compose_document(body: str, *, language: str, title: str) -> str:
    escaped_language = html.escape(language, quote=True)
    escaped_title = html.escape(title, quote=False)
    return (
        "<!doctype html>\n"
        f'<html lang="{escaped_language}">\n'
        "<head>\n"
        '<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>{escaped_title}</title>\n"
        "</head>\n"
        "<body>\n"
        f"{body}\n"
        "</body>\n"
        "</html>\n"
    )


def _write_new_delivery_pair(
    html_output: str | Path,
    manifest_output: str | Path,
    document: str,
    manifest: dict[str, Any],
) -> None:
    """Write the delivery pair without overwriting either destination."""

    html_path = Path(html_output).resolve()
    manifest_path = Path(manifest_output).resolve()
    if html_path == manifest_path:
        raise ValueError("html_delivery_output_paths_must_differ")
    if html_path.exists() or manifest_path.exists():
        raise FileExistsError("html delivery output already exists")
    html_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    serialized_manifest = json.dumps(
        manifest,
        ensure_ascii=False,
        indent=2,
    ) + "\n"
    if json.loads(serialized_manifest) != manifest:
        raise ValueError("html_delivery_manifest_round_trip_mismatch")
    created: list[Path] = []
    try:
        html_handle = html_path.open("x", encoding="utf-8", newline="\n")
        created.append(html_path)
        with html_handle as handle:
            handle.write(document)
        manifest_handle = manifest_path.open("x", encoding="utf-8", newline="\n")
        created.append(manifest_path)
        with manifest_handle as handle:
            handle.write(serialized_manifest)
    except Exception:
        for path in reversed(created):
            path.unlink(missing_ok=True)
        raise


class _DeliveryHTMLInspector(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.image_sources: list[str] = []
        self.link_targets: list[str] = []
        self.visible_text: list[str] = []
        self.script_or_style = False
        self.tag_stack: list[str] = []
        self.markdown_residue_blocks: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag not in _VOID_HTML_TAGS:
            self.tag_stack.append(tag)
        attributes = dict(attrs)
        if tag in {"script", "style", "iframe", "object", "embed"}:
            self.script_or_style = True
        if tag == "img":
            self.image_sources.append(str(attributes.get("src") or ""))
        if tag == "a":
            self.link_targets.append(str(attributes.get("href") or ""))

    def handle_endtag(self, tag: str) -> None:
        if self.tag_stack and self.tag_stack[-1] == tag:
            self.tag_stack.pop()
        elif tag in self.tag_stack:
            self.tag_stack = self.tag_stack[: self.tag_stack.index(tag)]

    def handle_data(self, data: str) -> None:
        self.visible_text.append(data)
        if (
            self.tag_stack
            and self.tag_stack[-1] in {"p", "li", "blockquote", "td", "th"}
            and _BLOCK_MARKDOWN_RESIDUE_RE.search(data)
        ):
            self.markdown_residue_blocks.append(data)


def build_html_delivery(
    final_markdown: str,
    visual_manifest: dict[str, Any] | None = None,
    *,
    language: str = "ru",
    title: str | None = None,
    page_function: str | None = None,
    html_output: str | Path | None = None,
    manifest_output: str | Path | None = None,
) -> dict[str, Any]:
    """Render accepted Markdown into a deterministic, self-bound HTML5 delivery."""

    if not isinstance(final_markdown, str) or not final_markdown.strip():
        raise ValueError("final_markdown_required")
    if not _SAFE_LANGUAGE_RE.fullmatch(language):
        raise ValueError("language_invalid")
    if page_function not in HTML_PAGE_FUNCTIONS:
        raise ValueError("page_function_invalid")
    visual_paths, visual_manifest_sha256 = _visual_projection(visual_manifest)
    body, referenced_visuals, first_h1 = _render_body(final_markdown, visual_paths)
    resolved_title = _plain_inline_text(str(title or first_h1 or "Документ"))
    if not resolved_title:
        raise ValueError("title_required")
    document = _compose_document(body, language=language, title=resolved_title)
    content_sha256 = _sha256_text(final_markdown)
    html_sha256 = _sha256_text(document)
    manifest: dict[str, Any] = {
        "schema_version": 1,
        "artifact_type": "delivery_html_manifest",
        "renderer": "super_uk_html_v1",
        "content_sha256": content_sha256,
        "html_sha256": html_sha256,
        "visual_manifest_sha256": visual_manifest_sha256,
        "visual_asset_paths": sorted(visual_paths),
        "referenced_visual_paths": sorted(referenced_visuals),
        "language": language,
        "title": resolved_title,
        "page_function": page_function,
    }
    manifest["manifest_sha256"] = stable_hash(manifest)
    result = validate_html_delivery(final_markdown, document, manifest, visual_manifest)
    if result["status"] != "pass":
        raise ValueError("html_delivery_validation_failed:" + ",".join(result["blockers"]))
    if (html_output is None) != (manifest_output is None):
        raise ValueError("html_delivery_outputs_must_be_paired")
    if html_output is not None and manifest_output is not None:
        _write_new_delivery_pair(
            html_output,
            manifest_output,
            document,
            manifest,
        )
    return {"html": document, "manifest": manifest, "validation": result}


def validate_html_delivery(
    final_markdown: str,
    html_document: str,
    delivery_manifest: dict[str, Any],
    visual_manifest: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Validate integrity, safe references and reader-facing HTML completeness."""

    blockers: list[str] = []
    try:
        visual_paths, expected_visual_hash = _visual_projection(visual_manifest)
    except ValueError as exc:
        visual_paths, expected_visual_hash = {}, ""
        blockers.append(str(exc))

    if not isinstance(delivery_manifest, dict):
        delivery_manifest = {}
        blockers.append("delivery_manifest_object_required")
    if delivery_manifest.get("artifact_type") != "delivery_html_manifest":
        blockers.append("delivery_manifest_type_invalid")
    if delivery_manifest.get("content_sha256") != _sha256_text(final_markdown):
        blockers.append("content_sha256_mismatch")
    if delivery_manifest.get("html_sha256") != _sha256_text(html_document):
        blockers.append("html_sha256_mismatch")
    if delivery_manifest.get("visual_manifest_sha256") != expected_visual_hash:
        blockers.append("visual_manifest_sha256_mismatch")
    manifest_without_hash = dict(delivery_manifest)
    declared_manifest_hash = manifest_without_hash.pop("manifest_sha256", None)
    if declared_manifest_hash != stable_hash(manifest_without_hash):
        blockers.append("manifest_sha256_mismatch")

    language = delivery_manifest.get("language")
    title = delivery_manifest.get("title")
    page_function = delivery_manifest.get("page_function")
    if not isinstance(language, str) or not _SAFE_LANGUAGE_RE.fullmatch(language):
        blockers.append("delivery_language_invalid")
    if not isinstance(title, str) or not title.strip():
        blockers.append("delivery_title_invalid")
    if page_function not in HTML_PAGE_FUNCTIONS:
        blockers.append("delivery_page_function_invalid")
    if not blockers or (
        isinstance(language, str)
        and _SAFE_LANGUAGE_RE.fullmatch(language)
        and isinstance(title, str)
        and title.strip()
    ):
        try:
            expected_body, expected_images, _ = _render_body(final_markdown, visual_paths)
            expected_document = _compose_document(
                expected_body, language=language, title=title.strip()
            )
            if html_document != expected_document:
                blockers.append("html_not_deterministic_projection_of_content")
            if set(delivery_manifest.get("referenced_visual_paths") or []) != expected_images:
                blockers.append("referenced_visual_paths_mismatch")
        except ValueError as exc:
            blockers.append(str(exc))

    lowered = html_document.casefold()
    if not lowered.startswith("<!doctype html>\n<html "):
        blockers.append("complete_html5_document_required")
    for required in ("<head>", '<meta charset="utf-8">', "<body>", "</body>", "</html>"):
        if required not in lowered:
            blockers.append("complete_html5_document_required")
            break
    inspector = _DeliveryHTMLInspector()
    try:
        inspector.feed(html_document)
        inspector.close()
    except Exception:
        blockers.append("html_parse_failed")
    if inspector.script_or_style:
        blockers.append("active_or_embedded_content_forbidden")

    for target in inspector.link_targets:
        try:
            _safe_link_reference(target)
        except ValueError as exc:
            blockers.append(str(exc))
    actual_images: set[str] = set()
    for source in inspector.image_sources:
        try:
            safe_source = _safe_relative_reference(source, field="image_reference")
        except ValueError as exc:
            blockers.append(str(exc))
            continue
        actual_images.add(safe_source)
        if safe_source not in visual_paths:
            blockers.append(f"image_not_bound_to_visual_manifest:{safe_source}")
    declared_images = set(delivery_manifest.get("referenced_visual_paths") or [])
    if actual_images != declared_images:
        blockers.append("referenced_visual_paths_mismatch")
    if sorted(visual_paths) != delivery_manifest.get("visual_asset_paths"):
        blockers.append("visual_asset_paths_mismatch")

    visible = "\n".join(inspector.visible_text)
    if _MARKDOWN_RESIDUE_RE.search(visible) or inspector.markdown_residue_blocks:
        blockers.append("reader_facing_markdown_residue")
    return {
        "artifact_type": "delivery_html_validation",
        "status": "fail" if blockers else "pass",
        "blockers": sorted(set(blockers)),
        "content_sha256": _sha256_text(final_markdown),
        "html_sha256": _sha256_text(html_document),
    }

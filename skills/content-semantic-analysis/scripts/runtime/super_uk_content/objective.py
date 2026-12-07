from __future__ import annotations

import re
from typing import Any

from .morphology import WORD_RE, visible_markdown_projection


HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*$", re.MULTILINE)
URL_RE = re.compile(r"https?://[^\s)\]>]+")
NUMBER_RE = re.compile(r"(?<!\w)[+-]?\d+(?:[.,]\d+)?%?(?!\w)")
PLACEHOLDER_RE = re.compile(
    r"(?:"
    r"\bTODO\b|\bTBD\b|<PLACEHOLDER>|"
    r"\[(?:ВСТАВИТЬ|ДОБАВИТЬ)[^\]]*\]|"
    r"\[(?:CTA|ССЫЛК[АО]|КНОПК[АО])\s*:[^\]]*"
    r"(?:встав|добав|подстав|указ|замен)[^\]]*\]"
    r")",
    re.I,
)
def objective_text_check(text: str, constraints: dict[str, Any]) -> dict[str, Any]:
    blockers: list[str] = []
    findings: dict[str, Any] = {}
    words = WORD_RE.findall(
        visible_markdown_projection(text, include_code_content=True)
    )
    characters = len(text)
    findings["word_count"] = len(words)
    findings["character_count"] = characters
    minimum_words = constraints.get("min_words")
    maximum_words = constraints.get("max_words")
    minimum_characters = constraints.get("min_characters")
    maximum_characters = constraints.get("max_characters")
    if minimum_words is not None and len(words) < int(minimum_words):
        blockers.append("word_count_below_minimum")
    if maximum_words is not None and len(words) > int(maximum_words):
        blockers.append("word_count_above_maximum")
    if minimum_characters is not None and characters < int(minimum_characters):
        blockers.append("character_count_below_minimum")
    if maximum_characters is not None and characters > int(maximum_characters):
        blockers.append("character_count_above_maximum")

    headings = [{"level": len(marker), "text": value} for marker, value in HEADING_RE.findall(text)]
    findings["headings"] = headings
    for required in constraints.get("required_headings", []):
        required_text = str(required).casefold()
        if not any(required_text in row["text"].casefold() for row in headings):
            blockers.append(f"required_heading_missing:{required}")
    for span in constraints.get("required_exact_spans", []):
        if str(span) not in text:
            blockers.append(f"required_exact_span_missing:{span}")
    for span in constraints.get("forbidden_exact_spans", []):
        if str(span) in text:
            blockers.append(f"forbidden_exact_span_present:{span}")

    urls = URL_RE.findall(text)
    allowed_urls = set(map(str, constraints.get("allowed_urls", [])))
    if allowed_urls:
        for url in urls:
            if url not in allowed_urls:
                blockers.append(f"url_not_allowed:{url}")
    elif constraints.get("visible_urls_forbidden") and urls:
        blockers.append("visible_urls_forbidden")
    findings["urls"] = urls

    numbers = NUMBER_RE.findall(text)
    allowed_numbers = {str(value) for value in constraints.get("allowed_numbers", [])}
    if allowed_numbers:
        for number in numbers:
            if number not in allowed_numbers:
                blockers.append(f"number_not_allowed:{number}")
    findings["numbers"] = numbers

    placeholders = PLACEHOLDER_RE.findall(text)
    if placeholders:
        blockers.append("unresolved_placeholders")
    findings["placeholders"] = placeholders
    return {
        "schema_version": 1,
        "findings": findings,
        "blockers": sorted(set(blockers)),
        "status": "pass" if not blockers else "fail",
        "subjective_quality_scored": False,
    }

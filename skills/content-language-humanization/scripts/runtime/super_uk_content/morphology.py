from __future__ import annotations

import re
from bisect import bisect_right
from collections import Counter
from dataclasses import dataclass
from typing import Any, Iterable


WORD_RE = re.compile(r"[A-Za-zА-Яа-яЁёІіЇїЄєҐґ0-9-]+", re.UNICODE)
TOKEN_PART_RE = re.compile(r"[A-Za-z]+|[А-Яа-яЁёІіЇїЄєҐґ]+|[0-9]+", re.UNICODE)
SENTENCE_RE = re.compile(r"(?<=[.!?])\s+|\n+")
SEMANTIC_PHRASE_TYPES = {"recommended_phrase", "thematic_phrase"}
MATCH_METHOD_PRIORITY = {
    "exact_literal": 0,
    "casefold_literal": 1,
    "morphology_contiguous": 2,
    "bounded_morphology_ordered": 3,
    "bounded_morphology_unordered": 4,
    "sentence_lemma_unordered": 5,
}
RU_VOWELS = "аеиоуыэюя"
RU_STOPWORDS = {
    "а", "без", "бы", "был", "была", "были", "в", "во", "для", "до",
    "его", "ее", "если", "же", "за", "и", "из", "или", "к", "как",
    "на", "не", "но", "о", "об", "от", "по", "при", "с", "со", "то",
    "у", "что", "это", "этот", "эта", "эти",
}
RU_VERB_ENDINGS = (
    "етесь", "итесь", "ешься", "ишься", "ются", "утся", "ятся", "атся",
    "ете", "ите", "ешь", "ишь", "ем", "им", "ет", "ит", "ют", "ут",
    "ят", "ат", "ла", "ло", "ли", "л", "ть", "ти",
)
RU_PRODUCTIVE_VERB_ALTERNATIONS = {
    "хоч": "хот",
    "пиш": "пис",
    "скаж": "сказ",
    "ищ": "иск",
}
RU_IRREGULAR_VERB_LEMMAS = {
    "дать": "дать",
    "дам": "дать",
    "дашь": "дать",
    "даст": "дать",
    "дадим": "дать",
    "дадите": "дать",
    "дадут": "дать",
    "дал": "дать",
    "дала": "дать",
    "дали": "дать",
    "дай": "дать",
    "дайте": "дать",
}


@dataclass(frozen=True)
class MorphologyBackend:
    name: str
    language: str
    is_morphology_aware: bool


@dataclass(frozen=True)
class _SpanToken:
    normalized: str
    raw: str
    start: int
    end: int


def _region_after_first_vowel(word: str, start: int = 0) -> int:
    for index in range(start, len(word)):
        if word[index] in RU_VOWELS:
            return index + 1
    return len(word)


def _r1_r2(word: str) -> tuple[int, int]:
    def region(start: int) -> int:
        for index in range(start, len(word) - 1):
            if word[index] in RU_VOWELS and word[index + 1] not in RU_VOWELS:
                return index + 2
        return len(word)

    r1 = region(0)
    r2 = region(r1)
    return r1, r2


def _remove_suffix(text: str, suffixes: Iterable[str]) -> tuple[str, bool]:
    for suffix in sorted(suffixes, key=len, reverse=True):
        if text.endswith(suffix):
            return text[: -len(suffix)], True
    return text, False


def russian_stem(word: str) -> str:
    """Deterministic Snowball-style Russian morphological stemmer."""

    lowered = word.lower().replace("ё", "е")
    if lowered.isdigit() or re.fullmatch(r"[a-z]+", lowered):
        return lowered
    normalized = re.sub(r"[^а-я]", "", lowered)
    if len(normalized) <= 3:
        return normalized
    rv_start = _region_after_first_vowel(normalized)
    prefix, rv = normalized[:rv_start], normalized[rv_start:]

    original_rv = rv
    rv, removed = _remove_suffix(rv, ("ившись", "ывшись", "ивши", "ывши", "ив", "ыв"))
    if not removed:
        for suffix in ("вшись", "вши", "в"):
            if rv.endswith(suffix):
                before = rv[: -len(suffix)]
                if before.endswith(("а", "я")):
                    rv, removed = before, True
                    break

    if not removed:
        rv, _ = _remove_suffix(rv, ("ся", "сь"))
        adjective_suffixes = (
            "ими", "ыми", "его", "ого", "ему", "ому", "ее", "ие", "ые", "ое",
            "ей", "ий", "ый", "ой", "ем", "им", "ым", "ом", "их", "ых", "ую",
            "юю", "ая", "яя", "ою", "ею",
        )
        rv_after_adj, adj_removed = _remove_suffix(rv, adjective_suffixes)
        if adj_removed:
            rv = rv_after_adj
            participle_suffixes = ("ем", "нн", "вш", "ющ", "щ")
            for suffix in sorted(participle_suffixes, key=len, reverse=True):
                if rv.endswith(suffix):
                    before = rv[: -len(suffix)]
                    if suffix in {"вш", "щ"} and not before.endswith(("а", "я")):
                        continue
                    rv = before
                    break
        else:
            verb_suffixes = (
                "ила", "ыла", "ена", "ейте", "уйте", "ите", "или", "ыли", "ей",
                "уй", "ил", "ыл", "им", "ым", "ен", "ило", "ыло", "ено", "ят",
                "ует", "уют", "ит", "ыт", "ены", "ить", "ыть", "ишь", "ую", "ю",
            )
            rv_after_verb, verb_removed = _remove_suffix(rv, verb_suffixes)
            if not verb_removed:
                for suffix in ("ла", "на", "ете", "йте", "ли", "й", "л", "ем", "н", "ло", "но", "ет", "ны", "ть", "ешь", "нно"):
                    if rv.endswith(suffix):
                        before = rv[: -len(suffix)]
                        if before.endswith(("а", "я")):
                            rv_after_verb, verb_removed = before, True
                            break
            if verb_removed:
                rv = rv_after_verb
            else:
                noun_suffixes = (
                    "иями", "ями", "ами", "ией", "иям", "ием", "иях", "ев", "ов",
                    "ие", "ье", "еи", "ии", "ей", "ой", "ий", "ям", "ем", "ам",
                    "ом", "о", "у", "ах", "иях", "ях", "ы", "ь", "ию", "ью", "ю",
                    "ия", "ья", "я", "а", "евы", "ова", "ева", "е", "и",
                )
                rv, _ = _remove_suffix(rv, noun_suffixes)

    if rv.endswith("и"):
        rv = rv[:-1]
    stem = prefix + rv
    _, r2_start = _r1_r2(stem)
    if stem.endswith("ость") and len(stem) - 4 >= r2_start:
        stem = stem[:-4]
    elif stem.endswith("ост") and len(stem) - 3 >= r2_start:
        stem = stem[:-3]
    if stem.endswith("ейше"):
        stem = stem[:-4]
    if stem.endswith("нн"):
        stem = stem[:-1]
    elif stem.endswith("ь"):
        stem = stem[:-1]
    if not stem:
        return original_rv or normalized
    return stem


def russian_verb_lemma_key(word: str) -> str | None:
    """Conflate common Russian finite/infinitive forms before Snowball.

    The built-in backend remains dependency-free, but verb endings need a
    lemma-oriented pass: a pure suffix stemmer does not join pairs such as
    ``знает``/``знать`` or consonant alternations such as ``хочет``/``хотеть``.
    This helper is deliberately limited to grammatical verb surfaces and a
    small set of productive, high-confidence stem alternations.
    """

    value = re.sub(r"[^а-я]", "", word.lower().replace("ё", "е"))
    if len(value) < 4:
        return None
    imperative = re.fullmatch(
        r"((?:на|за|пере|под|до|вы|при|про|от|с)?пиш)(?:и|ите)",
        value,
    )
    if imperative:
        return imperative.group(1)[:-1] + "с"
    ending = next((suffix for suffix in RU_VERB_ENDINGS if value.endswith(suffix)), None)
    if ending is None:
        return None
    base = value[:-len(ending)]
    if (
        ending in {"ть", "ти"}
        and len(base) > 3
        and base.endswith(("а", "я", "е", "и"))
    ):
        base = base[:-1]
    for alternating, canonical in RU_PRODUCTIVE_VERB_ALTERNATIONS.items():
        if base.endswith(alternating):
            return base[:-len(alternating)] + canonical
    return base if len(base) >= 3 else None


def ukrainian_stem(word: str) -> str:
    normalized = re.sub(r"[^а-щьюяєіїґ]", "", word.lower())
    if len(normalized) <= 3:
        return normalized
    suffixes = (
        "уватимуть", "юватимуть", "ування", "ювання", "овувати", "евувати",
        "ими", "ого", "ому", "ами", "ями", "ість", "ості", "ення", "ання",
        "ати", "яти", "ити", "уть", "ють", "ий", "ій", "а", "я", "и", "і", "у", "ю",
    )
    stem, _ = _remove_suffix(normalized, suffixes)
    return stem or normalized


class MorphologyEngine:
    def __init__(self, language: str = "ru") -> None:
        self.language = language.lower().split("-")[0]
        self._analyzer = None
        self._normalization_cache: dict[str, str] = {}
        self._normalized_stopwords: set[str] | None = None
        self._text_analysis_cache: tuple[
            str,
            str,
            list[int],
            list[dict[str, Any]],
            list[list[_SpanToken]],
        ] | None = None
        if self.language == "ru":
            try:
                import pymorphy3  # type: ignore

                self._analyzer = pymorphy3.MorphAnalyzer()
                self.backend = MorphologyBackend("pymorphy3", "ru", True)
            except Exception:
                self.backend = MorphologyBackend("builtin-russian-morphology", "ru", True)
        elif self.language == "uk":
            self.backend = MorphologyBackend("builtin-ukrainian-morphology", "uk", True)
        else:
            self.backend = MorphologyBackend("normalized-token", self.language, False)

    def normalize(self, token: str) -> str:
        lowered = token.lower().replace("ё", "е")
        cached = self._normalization_cache.get(lowered)
        if cached is not None:
            return cached
        if lowered.isdigit() or re.fullmatch(r"[a-z]+", lowered):
            normalized = lowered
        elif self.language == "ru":
            if self._analyzer is not None:
                parsed = self._analyzer.parse(lowered)
                if parsed:
                    normalized = parsed[0].normal_form
                else:
                    normalized = russian_stem(lowered)
            else:
                normalized = (
                    RU_IRREGULAR_VERB_LEMMAS.get(lowered)
                    or russian_verb_lemma_key(lowered)
                    or russian_stem(lowered)
                )
        elif self.language == "uk":
            normalized = ukrainian_stem(lowered)
        else:
            normalized = lowered
        self._normalization_cache[lowered] = normalized
        return normalized

    def tokens(self, text: str, remove_stopwords: bool = False) -> list[str]:
        result = [
            self.normalize(part)
            for token in WORD_RE.findall(text)
            for part in TOKEN_PART_RE.findall(token)
        ]
        if remove_stopwords and self.language == "ru":
            if self._normalized_stopwords is None:
                self._normalized_stopwords = {
                    self.normalize(word) for word in RU_STOPWORDS
                }
            result = [
                token
                for token in result
                if token and token not in self._normalized_stopwords
            ]
        return [token for token in result if token]


def _mask_range(chars: list[str], start: int, end: int) -> None:
    """Hide a Markdown source range without changing offsets or line numbers."""

    for index in range(max(0, start), min(len(chars), end)):
        if chars[index] not in {"\r", "\n"}:
            chars[index] = " "


def _mask_frontmatter(source: str, chars: list[str]) -> None:
    match = re.match(
        r"\A(?:\ufeff)?---[ \t]*\r?\n.*?^(?:---|\.\.\.)[ \t]*(?:\r?\n|\Z)",
        source,
        flags=re.MULTILINE | re.DOTALL,
    )
    if match:
        _mask_range(chars, match.start(), match.end())


def _mask_fenced_code(chars: list[str]) -> None:
    projection = "".join(chars)
    offset = 0
    opening_start: int | None = None
    fence_character = ""
    fence_length = 0
    for line in projection.splitlines(keepends=True):
        content = line.rstrip("\r\n")
        if opening_start is None:
            opening = re.match(r"^[ \t]{0,3}(`{3,}|~{3,})", content)
            if opening:
                marker = opening.group(1)
                opening_start = offset
                fence_character = marker[0]
                fence_length = len(marker)
        else:
            closing = re.match(
                rf"^[ \t]{{0,3}}{re.escape(fence_character)}{{{fence_length},}}[ \t]*$",
                content,
            )
            if closing:
                _mask_range(chars, opening_start, offset + len(line))
                opening_start = None
                fence_character = ""
                fence_length = 0
        offset += len(line)
    if opening_start is not None:
        _mask_range(chars, opening_start, len(projection))


def _mask_fenced_code_delimiters(chars: list[str]) -> None:
    """Hide Markdown fences while retaining reader-visible example content."""

    projection = "".join(chars)
    in_fence = False
    fence_character = ""
    fence_length = 0
    offset = 0
    for line in projection.splitlines(keepends=True):
        content = line.rstrip("\r\n")
        if not in_fence:
            match = re.match(r"^[ \t]{0,3}(`{3,}|~{3,})", content)
            if match:
                marker = match.group(1)
                in_fence = True
                fence_character = marker[0]
                fence_length = len(marker)
                _mask_range(chars, offset, offset + len(content))
        elif re.match(
            rf"^[ \t]{{0,3}}{re.escape(fence_character)}{{{fence_length},}}[ \t]*$",
            content,
        ):
            _mask_range(chars, offset, offset + len(content))
            in_fence = False
            fence_character = ""
            fence_length = 0
        offset += len(line)


def _mask_inline_code(chars: list[str]) -> None:
    projection = "".join(chars)
    cursor = 0
    while cursor < len(projection):
        opening = re.search(r"`+", projection[cursor:])
        if not opening:
            return
        start = cursor + opening.start()
        marker = opening.group(0)
        closing_pattern = re.compile(
            rf"(?<!`){re.escape(marker)}(?!`)"
        )
        closing = closing_pattern.search(projection, start + len(marker))
        if not closing:
            cursor = start + len(marker)
            continue
        end = closing.end()
        _mask_range(chars, start, end)
        projection = "".join(chars)
        cursor = end


def _mask_inline_code_delimiters(chars: list[str]) -> None:
    """Hide backtick markers while retaining their reader-visible content."""

    projection = "".join(chars)
    cursor = 0
    while cursor < len(projection):
        opening = re.search(r"`+", projection[cursor:])
        if not opening:
            return
        start = cursor + opening.start()
        marker = opening.group(0)
        closing = re.compile(rf"(?<!`){re.escape(marker)}(?!`)").search(
            projection, start + len(marker)
        )
        if not closing:
            cursor = start + len(marker)
            continue
        _mask_range(chars, start, start + len(marker))
        _mask_range(chars, closing.start(), closing.end())
        cursor = closing.end()


def _mask_link_destinations(chars: list[str]) -> None:
    projection = "".join(chars)

    # Reference definitions are metadata, not rendered prose.
    for match in re.finditer(
        r"(?m)^[ \t]{0,3}\[[^\]\r\n]+\]:[^\r\n]*(?:\r?$)",
        projection,
    ):
        _mask_range(chars, match.start(), match.end())
    projection = "".join(chars)

    # Autolinks and raw HTML tags do not contribute visible lexical text.
    for pattern in (
        r"<(?:(?:https?|mailto):)[^>\r\n]+>",
        r"</?[A-Za-z][^>\r\n]*>",
    ):
        for match in re.finditer(pattern, projection, flags=re.IGNORECASE):
            _mask_range(chars, match.start(), match.end())
        projection = "".join(chars)

    # Keep [the visible label], but hide its inline destination or reference id.
    cursor = 0
    while cursor < len(projection) - 1:
        if projection[cursor] != "]" or projection[cursor + 1] not in {"(", "["}:
            cursor += 1
            continue
        opening = projection[cursor + 1]
        closing = ")" if opening == "(" else "]"
        depth = 1
        index = cursor + 2
        while index < len(projection):
            if projection[index] == "\\":
                index += 2
                continue
            if projection[index] == opening and opening == "(":
                depth += 1
            elif projection[index] == closing:
                depth -= 1
                if depth == 0:
                    _mask_range(chars, cursor + 1, index + 1)
                    projection = "".join(chars)
                    cursor = index + 1
                    break
            index += 1
        else:
            cursor += 1


def visible_markdown_projection(
    source: str,
    *,
    include_code_content: bool = False,
) -> str:
    """Return rendered-text-like Markdown while retaining source coordinates.

    Hidden constructs are replaced with spaces and all CR/LF characters remain in
    place. Consequently every index in the projection is also the same index in
    the original Markdown source.
    """

    chars = list(source)
    _mask_frontmatter(source, chars)
    projection = "".join(chars)
    for comment in re.finditer(r"<!--[\s\S]*?-->", projection):
        _mask_range(chars, comment.start(), comment.end())
    if include_code_content:
        _mask_fenced_code_delimiters(chars)
        _mask_inline_code_delimiters(chars)
    else:
        _mask_fenced_code(chars)
        _mask_inline_code(chars)
    _mask_link_destinations(chars)
    return "".join(chars)


def _line_starts(text: str) -> list[int]:
    return [0, *(match.end() for match in re.finditer(r"\n", text))]


def _line_number(line_starts: list[int], offset: int) -> int:
    return bisect_right(line_starts, offset)


def _clean_heading_label(label: str) -> str:
    label = re.sub(r"!?(?:\[([^\]]+)\])", r"\1", label)
    label = re.sub(r"[*_~]+", "", label)
    label = re.sub(r"\\([\\`*{}\[\]()#+\-.!_>])", r"\1", label)
    return re.sub(r"\s+", " ", label).strip()


def _h2_sections(projection: str, line_starts: list[int]) -> list[dict[str, Any]]:
    sections: list[dict[str, Any]] = []
    pattern = re.compile(
        r"(?m)^[ \t]{0,3}##(?!#)[ \t]+([^\r\n]*?)[ \t]*#*[ \t]*(?:\r)?$"
    )
    for match in pattern.finditer(projection):
        title = _clean_heading_label(match.group(1))
        if title:
            sections.append({
                "start": match.start(),
                "title": title,
                "line": _line_number(line_starts, match.start()),
            })
    return sections


def _section_for_offset(
    sections: list[dict[str, Any]],
    offset: int,
) -> dict[str, Any] | None:
    current = None
    for section in sections:
        if section["start"] > offset:
            break
        current = section
    return current


def _snippet(projection: str, start: int, end: int, limit: int = 180) -> str:
    left = projection.rfind("\n", 0, start) + 1
    right = projection.find("\n", end)
    if right < 0:
        right = len(projection)
    rendered = re.sub(r"\s+", " ", projection[left:right]).strip()
    if len(rendered) <= limit:
        return rendered
    relative = max(0, start - left)
    relative = min(relative, len(rendered))
    window_start = max(0, relative - limit // 3)
    window_end = min(len(rendered), window_start + limit)
    window_start = max(0, window_end - limit)
    snippet = rendered[window_start:window_end].strip()
    if window_start:
        snippet = "…" + snippet
    if window_end < len(rendered):
        snippet += "…"
    return snippet


def _span_tokens(
    projection: str,
    start: int,
    end: int,
    engine: MorphologyEngine,
) -> list[_SpanToken]:
    tokens: list[_SpanToken] = []
    for word_match in WORD_RE.finditer(projection, start, end):
        word = word_match.group(0)
        for part_match in TOKEN_PART_RE.finditer(word):
            # Script/number transitions inside an unseparated word are not word
            # boundaries ("superSEO" must not satisfy the standalone "SEO").
            # Hyphens remain valid separators, as in "AI-видимость".
            part_start = part_match.start()
            part_end = part_match.end()
            if part_start and word[part_start - 1] != "-":
                continue
            if part_end < len(word) and word[part_end] != "-":
                continue
            normalized = engine.normalize(part_match.group(0))
            if normalized:
                tokens.append(_SpanToken(
                    normalized=normalized,
                    raw=part_match.group(0),
                    start=word_match.start() + part_start,
                    end=word_match.start() + part_end,
                ))
    return tokens


def _sentence_token_groups(
    projection: str,
    engine: MorphologyEngine,
) -> list[list[_SpanToken]]:
    groups: list[list[_SpanToken]] = []
    cursor = 0
    for separator in SENTENCE_RE.finditer(projection):
        tokens = _span_tokens(projection, cursor, separator.start(), engine)
        if tokens:
            groups.append(tokens)
        cursor = separator.end()
    tokens = _span_tokens(projection, cursor, len(projection), engine)
    if tokens:
        groups.append(tokens)
    return groups


def _prepared_text_analysis(
    text: str,
    engine: MorphologyEngine,
) -> tuple[str, list[int], list[dict[str, Any]], list[list[_SpanToken]]]:
    cached = engine._text_analysis_cache
    if cached is not None and cached[0] == text:
        return cached[1], cached[2], cached[3], cached[4]

    projection = visible_markdown_projection(text)
    line_starts = _line_starts(projection)
    sections = _h2_sections(projection, line_starts)
    token_groups = _sentence_token_groups(projection, engine)
    engine._text_analysis_cache = (
        text,
        projection,
        line_starts,
        sections,
        token_groups,
    )
    return projection, line_starts, sections, token_groups


def _literal_pattern(term: str, ignore_case: bool = False) -> re.Pattern[str]:
    prefix = r"(?<!\w)" if term and re.match(r"\w", term[0], re.UNICODE) else ""
    suffix = r"(?!\w)" if term and re.match(r"\w", term[-1], re.UNICODE) else ""
    flags = re.IGNORECASE if ignore_case else 0
    return re.compile(prefix + re.escape(term) + suffix, flags)


def _bounded_window_size(term_length: int) -> int:
    # Enough room for natural function words, but too short for accidental
    # matches assembled from distant mentions in one long sentence.
    return min(16, max(term_length + 4, term_length * 2))


def _morphology_candidates(
    token_groups: list[list[_SpanToken]],
    needle: list[str],
    allow_noncontiguous: bool,
) -> dict[str, list[tuple[int, int]]]:
    candidates = {
        "morphology_contiguous": [],
        "bounded_morphology_ordered": [],
        "bounded_morphology_unordered": [],
        "sentence_lemma_unordered": [],
    }
    needed = Counter(needle)
    max_window = _bounded_window_size(len(needle))
    for tokens in token_groups:
        normalized = [token.normalized for token in tokens]
        if len(needle) <= len(tokens):
            for index in range(len(tokens) - len(needle) + 1):
                if normalized[index:index + len(needle)] == needle:
                    candidates["morphology_contiguous"].append(
                        (tokens[index].start, tokens[index + len(needle) - 1].end)
                    )
        if not allow_noncontiguous:
            continue

        for start_index, token in enumerate(tokens):
            if token.normalized != needle[0]:
                continue
            needle_index = 1
            end_index = start_index
            while needle_index < len(needle) and end_index + 1 < len(tokens):
                end_index += 1
                if end_index - start_index + 1 > max_window:
                    break
                if tokens[end_index].normalized == needle[needle_index]:
                    needle_index += 1
            if needle_index == len(needle):
                candidates["bounded_morphology_ordered"].append(
                    (token.start, tokens[end_index].end)
                )

        # Counter-based comparison retains token multiplicity ("бренд бренд"
        # needs two occurrences). For each plausible start keep only the
        # shortest bounded window, preventing combinatorial duplicate evidence.
        for start_index, token in enumerate(tokens):
            if token.normalized not in needed:
                continue
            observed: Counter[str] = Counter()
            end_limit = min(len(tokens), start_index + max_window)
            for end_index in range(start_index, end_limit):
                observed[tokens[end_index].normalized] += 1
                if all(observed[value] >= count for value, count in needed.items()):
                    candidates["bounded_morphology_unordered"].append(
                        (token.start, tokens[end_index].end)
                    )
                    break

        # Final deterministic fallback: all normalized phrase lemmas may occur
        # in any order and at any distance, but they must stay in one sentence.
        # Keep the smallest evidence span and preserve lemma multiplicity.
        relevant = [token for token in tokens if token.normalized in needed]
        observed: Counter[str] = Counter()
        missing = sum(needed.values())
        left = 0
        best_span: tuple[int, int] | None = None
        for right, token in enumerate(relevant):
            observed[token.normalized] += 1
            if observed[token.normalized] <= needed[token.normalized]:
                missing -= 1
            while missing == 0 and left <= right:
                left_token = relevant[left]
                span = (left_token.start, token.end)
                if best_span is None or (
                    span[1] - span[0], span[0]
                ) < (
                    best_span[1] - best_span[0], best_span[0]
                ):
                    best_span = span
                observed[left_token.normalized] -= 1
                if observed[left_token.normalized] < needed[left_token.normalized]:
                    missing += 1
                left += 1
        if best_span is not None:
            candidates["sentence_lemma_unordered"].append(best_span)
    return candidates


def _overlaps(span: tuple[int, int], occupied: list[tuple[int, int]]) -> bool:
    return any(span[0] < end and start < span[1] for start, end in occupied)


def _legacy_method(match_method: str, has_numeric_token: bool) -> str:
    if match_method in {"exact_literal", "casefold_literal"}:
        return "exact_phrase"
    if match_method == "morphology_contiguous":
        return "contiguous_numeric_morphology" if has_numeric_token else "ordered_morphology"
    if match_method == "bounded_morphology_ordered":
        return "ordered_morphology"
    return "sentence_morphology"


def _build_evidence(
    source: str,
    projection: str,
    method: str,
    start: int,
    end: int,
    line_starts: list[int],
    sections: list[dict[str, Any]],
) -> dict[str, Any]:
    section = _section_for_offset(sections, start)
    return {
        "method": method,
        "char_start": start,
        "char_end": end,
        "line_start": _line_number(line_starts, start),
        "line_end": _line_number(line_starts, max(start, end - 1)),
        "section_h2": section["title"] if section else None,
        "section_h2_line": section["line"] if section else None,
        "matched_text": source[start:end],
        "snippet": _snippet(projection, start, end),
    }


def _contains_ordered(container: list[str], needle: list[str]) -> bool:
    if not needle:
        return False
    position = 0
    for token in container:
        if token == needle[position]:
            position += 1
            if position == len(needle):
                return True
    return False


def _contains_contiguous(container: list[str], needle: list[str]) -> bool:
    if not needle or len(needle) > len(container):
        return False
    return any(
        container[index:index + len(needle)] == needle
        for index in range(len(container) - len(needle) + 1)
    )


def check_term(text: str, term: str, engine: MorphologyEngine) -> dict[str, Any]:
    source_term = term.strip()
    term_tokens = engine.tokens(source_term, remove_stopwords=True)
    if not term_tokens:
        return {
            "covered": False,
            "method": "empty_term",
            "match_method": "empty_term",
            "method_v2": "empty_term",
            "count": 0,
            "evidence": [],
            "primary_evidence": None,
        }

    projection, line_starts, sections, token_groups = _prepared_text_analysis(
        text,
        engine,
    )
    occupied: list[tuple[int, int]] = []
    evidence: list[dict[str, Any]] = []

    def add_candidates(method: str, spans: Iterable[tuple[int, int]]) -> None:
        for start, end in sorted(set(spans)):
            span = (start, end)
            if start == end or _overlaps(span, occupied):
                continue
            evidence.append(_build_evidence(
                text,
                projection,
                method,
                start,
                end,
                line_starts,
                sections,
            ))
            occupied.append(span)

    exact_spans = [
        (match.start(), match.end())
        for match in _literal_pattern(source_term).finditer(projection)
    ]
    add_candidates("exact_literal", exact_spans)
    casefold_spans = [
        (match.start(), match.end())
        for match in _literal_pattern(source_term, ignore_case=True).finditer(projection)
    ]
    add_candidates("casefold_literal", casefold_spans)

    has_numeric_token = any(token.isdigit() for token in term_tokens)
    morphology = _morphology_candidates(
        token_groups,
        term_tokens,
        allow_noncontiguous=not has_numeric_token,
    )
    for method in (
        "morphology_contiguous",
        "bounded_morphology_ordered",
        "bounded_morphology_unordered",
        "sentence_lemma_unordered",
    ):
        add_candidates(method, morphology[method])

    if not evidence:
        return {
            "covered": False,
            "method": "missing",
            "match_method": "missing",
            "method_v2": "missing",
            "count": 0,
            "evidence": [],
            "primary_evidence": None,
        }

    evidence.sort(key=lambda row: (row["char_start"], row["char_end"]))
    primary = min(
        evidence,
        key=lambda row: (
            MATCH_METHOD_PRIORITY[row["method"]],
            row["char_start"],
            row["char_end"],
        ),
    )
    match_method = primary["method"]
    return {
        "covered": True,
        # Keep the pre-1.5.2 method vocabulary for consumers that already use
        # it, while match_method/method_v2 and every evidence row expose the
        # precise matching classification.
        "method": _legacy_method(match_method, has_numeric_token),
        "match_method": match_method,
        "method_v2": match_method,
        "count": len(evidence),
        "evidence": evidence,
        "primary_evidence": primary,
    }


def check_semantic_coverage(
    text: str,
    requirements: list[dict[str, Any]],
    language: str = "ru",
) -> dict[str, Any]:
    engine = MorphologyEngine(language)
    rows: list[dict[str, Any]] = []
    blockers: list[str] = []
    required_types = {"zonal_lemma", "recommended_phrase", "thematic_phrase"}
    for requirement in requirements:
        action = requirement.get("planned_action")
        item_type = requirement.get("item_type")
        row = {
            "item_id": requirement.get("item_id"),
            "text": requirement.get("text", ""),
            "semantic_concept": requirement.get("semantic_concept"),
            "item_type": item_type,
            "planned_action": action,
            "realization_policy": requirement.get("realization_policy"),
        }
        if action in {"ignored", "advisory_only", "exclude_user_page", "use_as_context", "use_as_serp_context", "use_for_weighted_volume", "use_as_corridor"} or item_type not in required_types:
            row.update({"status": "not_required_for_text", "covered": None, "method": None})
        elif action == "defer_reduction_ask_user":
            row.update({"status": "needs_user_decision", "covered": None, "method": None})
        elif action == "reduce_or_remove":
            result = check_term(text, row["text"], engine)
            row.update(result)
            row["status"] = "reduction_required"
            row["deterministic_role"] = "reduction_guidance"
            row["diagnostic_match"] = result["covered"]
        elif action == "already_sufficient":
            result = check_term(text, row["text"], engine)
            row.update(result)
            if item_type in SEMANTIC_PHRASE_TYPES:
                row["status"] = "needs_semantic_review"
                row["deterministic_role"] = "diagnostic"
                row["diagnostic_match"] = result["covered"]
                row["claimed_already_sufficient"] = True
            else:
                row["status"] = (
                    "already_sufficient"
                    if result["covered"]
                    else "not_required_to_add"
                )
        else:
            result = check_term(text, row["text"], engine)
            row.update(result)
            if item_type in SEMANTIC_PHRASE_TYPES:
                row["status"] = "needs_semantic_review"
                row["deterministic_role"] = "diagnostic"
                row["diagnostic_match"] = result["covered"]
            elif result["covered"]:
                row["status"] = "covered"
                row["deterministic_role"] = "hard_gate"
            else:
                row["status"] = "missing"
                row["deterministic_role"] = "hard_gate"
                blockers.append(f"semantic_item_missing:{row['item_id']}")
        rows.append(row)
    semantic_review_required_count = sum(
        row["status"] == "needs_semantic_review" for row in rows
    )
    return {
        "schema_version": 1,
        "language": language,
        "morphology_backend": engine.backend.name,
        "morphology_aware": engine.backend.is_morphology_aware,
        "rows": rows,
        "required_count": sum(
            row["status"] in {"covered", "missing", "needs_semantic_review"}
            for row in rows
        ),
        "covered_count": sum(row.get("covered") is True for row in rows),
        "diagnostic_phrase_match_count": sum(
            row.get("item_type") in SEMANTIC_PHRASE_TYPES
            and row.get("diagnostic_match") is True
            for row in rows
        ),
        "semantic_review_required_count": semantic_review_required_count,
        "phrase_match_role": "diagnostic_only",
        "zonal_lemma_match_role": "deterministic_hard_gate",
        "blockers": blockers,
        "status": (
            "fail"
            if blockers
            else "needs_semantic_review"
            if semantic_review_required_count
            else "pass"
        ),
    }

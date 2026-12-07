"""Publication text extraction and bounded HTML edits, independent of AI policy."""
from __future__ import annotations

from html.parser import HTMLParser
from html import unescape
from pathlib import Path
from collections import Counter
from copy import deepcopy
import re
from typing import Any


class DisclosureTargets(HTMLParser):
    """Explicit interactive ownership; no site-specific CSS guesses."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.ids = set()
        self.index = 0
        self.regions = {'articleBody': [], 'article': [], 'main': []}

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        self.index += 1
        if 'articleBody' in str(attrs.get('itemprop', '')).split(): self.regions['articleBody'].append(self.index)
        if tag in {'article', 'main'}: self.regions[tag].append(self.index)
        if attrs.get('aria-controls'):
            self.ids.update(attrs['aria-controls'].split())


class PageSurface(HTMLParser):
    def __init__(self, disclosure_ids=None, primary_start=None):
        super().__init__(convert_charrefs=True)
        self.stack = []
        self.units = []
        self.current = []
        self.zone = 'TXT'
        self.headings = []
        self.structural = {'hrefs': [], 'images': [], 'forms': 0, 'tables': 0, 'ids': []}
        self.hidden = 0
        self.comments = 0
        self.disclosure_ids = disclosure_ids or set()
        self.disclosure_count = 0
        self.index = 0
        self.primary_start = primary_start
        self.primary_depth = None

    def flush(self):
        text = re.sub(r'\s+', ' ', ''.join(self.current)).strip()
        if text:
            unit = {'zone': self.zone, 'text': text,
                    'in_primary': self.primary_start is None or self.primary_depth is not None}
            heading_level = next((int(tag[1]) for tag, _, _ in reversed(self.stack)
                                  if re.fullmatch(r'h[1-6]', tag)), None)
            reference_heading = self.zone == 'REFERENCE' and self.stack and re.fullmatch(r'h[1-6]', self.stack[-1][0])
            if self.zone in {'H', 'H1'} or reference_heading:
                unit['heading_level'] = heading_level or (1 if self.zone == 'H1' else 2)
            self.units.append(unit)
        self.current = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        self.index += 1
        void = tag in {'area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input', 'link', 'meta', 'param', 'source', 'track', 'wbr'}
        disclosable = attrs.get('id') in self.disclosure_ids or 'acceptedAnswer' in str(attrs.get('itemprop', '')).split()
        hidden_attribute = 'hidden' in attrs or attrs.get('aria-hidden') == 'true' or bool(re.search(r'(?:display\s*:\s*none|visibility\s*:\s*hidden)', attrs.get('style', ''), re.I))
        suppressed = tag in {'script', 'style', 'svg', 'noscript', 'template'} or (hidden_attribute and not disclosable)
        reference = bool(set(attrs.get('role', '').split()) & {'doc-bibliography', 'doc-endnotes', 'doc-endnote', 'doc-footnote', 'doc-noteref'}
                         or set(attrs.get('epub:type', '').split()) & {'bibliography', 'endnotes', 'endnote', 'footnote', 'noteref'})
        if hidden_attribute and disclosable and not suppressed: self.disclosure_count += 1
        if not void:
            self.stack.append((tag, suppressed, self.zone))
        if suppressed and not void:
            self.hidden += 1
        if self.hidden or suppressed:
            return
        if reference or tag in {'p', 'div', 'section', 'article', 'li', 'tr', 'td', 'th', 'br', 'title', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'nav', 'footer', 'aside', 'form'}:
            self.flush()
        if self.index == self.primary_start:
            self.flush()
            self.primary_depth = len(self.stack)
        if reference: self.zone = 'REFERENCE'
        elif tag in {'nav', 'footer', 'aside', 'form'} and self.zone != 'REFERENCE': self.zone = 'UI'
        elif self.zone not in {'UI', 'REFERENCE'}:
            if tag == 'title': self.zone = 'T'
            elif tag == 'h1': self.zone = 'H1'
            elif tag in {'h2', 'h3', 'h4', 'h5', 'h6'}: self.zone = 'H'
        if tag == 'meta' and attrs.get('name', '').lower() == 'description' and attrs.get('content'):
            self.units.append({'zone': 'DESCRIPTION', 'text': attrs['content']})
        if attrs.get('id'): self.structural['ids'].append(attrs['id'])
        if tag == 'a' and attrs.get('href'): self.structural['hrefs'].append(attrs['href'])
        if tag == 'img' and attrs.get('src'): self.structural['images'].append(attrs['src'])
        if tag == 'form': self.structural['forms'] += 1
        if tag == 'table': self.structural['tables'] += 1

    def handle_endtag(self, tag):
        index = next((i for i in range(len(self.stack) - 1, -1, -1) if self.stack[i][0] == tag), None)
        if index is None:
            return
        old = self.stack[index:]
        if not self.hidden and (self.zone != old[0][2] or tag in {'p', 'div', 'section', 'article', 'li', 'tr', 'td', 'th', 'title', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'nav', 'footer', 'aside', 'form'}):
            text = re.sub(r'\s+', ' ', ''.join(self.current)).strip()
            if tag.startswith('h') and len(tag) == 2 and tag[1].isdigit() and text and self.zone in {'H', 'H1'}:
                self.headings.append({'level': int(tag[1]), 'text': text,
                                      'in_primary': self.primary_start is None or self.primary_depth is not None})
            self.flush()
        self.hidden = max(0, self.hidden - sum(int(row[1]) for row in old))
        self.zone = old[0][2]
        self.stack = self.stack[:index]
        if self.primary_depth is not None and len(self.stack) < self.primary_depth:
            self.primary_depth = None

    def handle_data(self, data):
        if not self.hidden:
            self.current.append(data)

    def handle_comment(self, data):
        self.comments += 1


def _markdown_reference_lines(lines):
    """Identify explicit footnotes; a heading name alone never hides prose."""
    references, names = set(), set()
    in_note = False
    fence = False
    for index, line in enumerate(lines):
        definition = re.match(r'^ {0,3}\[\^([^\]\s]+)\]:', line)
        if in_note and line.strip() and not (definition or re.match(r'^(?: {4}|\t)', line)):
            in_note = False
        if re.match(r'^\s*(```|~~~)', line) and not in_note:
            fence = not fence
            continue
        if fence:
            continue
        if definition:
            in_note = True
            names.add(definition[1])
        if in_note:
            references.add(index)
    for index, line in enumerate(lines):
        heading = re.match(r'^(#{1,6})\s+(.+)', line)
        if not heading or heading[2].strip().rstrip(':').strip().casefold() not in {
                'источники', 'сноски', 'примечания', 'sources', 'references', 'footnotes', 'endnotes', 'bibliography'}:
            continue
        end = next((i for i in range(index + 1, len(lines))
                    if (match := re.match(r'^(#{1,6})\s+', lines[i])) and len(match[1]) <= len(heading[1])), len(lines))
        content = {i for i in range(index + 1, end) if lines[i].strip()}
        if content and content <= references:
            references.add(index)
    return references, names


def _without_footnote_markers(text, names):
    # Code spans and unresolved/escaped references remain ordinary visible text.
    return re.sub(r'`+[^`]*`+|(?<!\\)\[\^([^\]\s]+)\]',
                  lambda match: '' if match[1] in names else match[0], text)


def extract_surface(text: str, content_format: str | None = None) -> dict[str, Any]:
    prefix = re.sub(r'^(?:\s|\ufeff|<!--.*?-->)+', '', text, flags=re.S)
    # A Markdown document may contain fenced examples or an inline HTML block.
    # A tag deep inside it must not reinterpret all preceding Markdown as HTML.
    is_html = content_format == 'html' or (content_format is None and bool(re.match(r'<(?:!doctype|html|head|body|article|main|section|div|p|h[1-6])\b', prefix, re.I)))
    if is_html:
        disclosures = DisclosureTargets(); disclosures.feed(text)
        primary_kind = next((kind for kind in ('articleBody', 'article', 'main') if disclosures.regions[kind]), None)
        regions = disclosures.regions.get(primary_kind, [])
        primary_start = regions[0] if len(regions) == 1 else None
        parser = PageSurface(disclosures.ids, primary_start)
        parser.feed(text)
        parser.flush()
        units = parser.units
        headings = parser.headings
        if primary_start is not None:
            single_h1 = sum(row['zone'] == 'H1' for row in units) == 1
            units = [row for row in units if row.get('in_primary') or row['zone'] in {'T', 'DESCRIPTION', 'REFERENCE'} or single_h1 and row['zone'] == 'H1']
            headings = [row for row in headings if row.get('in_primary') or single_h1 and row['level'] == 1]
        errors = []
        if text.count('<!--') != text.count('-->'):
            errors.append('unclosed_html_comment')
        if not parser.units:
            errors.append('no_visible_html_content')
        unclosed = [tag for tag, _, _ in parser.stack if tag in {'html', 'body', 'script', 'style', 'table', 'form'}]
        errors.extend('unclosed_' + tag for tag in unclosed)
        ids = parser.structural['ids']
        duplicate_ids = sorted({x for x in ids if ids.count(x) > 1})
        return {'format': 'html', 'units': units, 'headings': headings,
                'text': '\n'.join(row['text'] for row in units),
                'structure': parser.structural, 'duplicate_ids': duplicate_ids, 'errors': errors,
                'included_disclosures': parser.disclosure_count,
                'content_scope': {'kind': primary_kind if primary_start is not None else 'whole_document',
                                  'ambiguous': bool(regions) and len(regions) != 1,
                                  'excluded_page_context_units': len(parser.units) - len(units)}}
    units, headings = [], []
    fence = False
    text = re.sub(r'<!--.*?-->', '', text, flags=re.S)
    lines = text.splitlines()
    reference_lines, footnote_names = _markdown_reference_lines(lines)
    for line_index, line in enumerate(lines):
        if re.match(r'^\s*(```|~~~)', line):
            fence = not fence
            continue
        if fence:
            continue
        if re.match(r'^#{1,6}\s+(?:служебн\w*|seo[- ]?(?:отч[её]т|report)|саморефлексия|отч[её]т\s+(?:по\s+seo|о\s+(?:выполнении|соблюдении)\s+(?:seo[- ]?тз|тз)))\b', line, re.I):
            break
        match = re.match(r'^(#{1,6})\s+(.+)', line)
        zone = 'REFERENCE' if line_index in reference_lines else 'H1' if match and len(match[1]) == 1 else 'H' if match else 'TXT'
        value = match[2] if match else line
        # Titles and descriptions are distinct metadata, not body length.
        metadata = re.match(r'^(?:\*\*)?(title|description)(?:\*\*)?\s*:\s*(.+)', value, re.I)
        if metadata and zone != 'REFERENCE':
            zone, value = ('T' if metadata[1].lower() == 'title' else 'DESCRIPTION'), metadata[2]
        value = re.sub(r'!\[([^]]*)\]\([^)]*\)', r'\1', value)
        value = re.sub(r'\[([^]]*)\]\([^)]*\)', r'\1', value)
        value = re.sub(r'https?://\S+', '', value)
        value = re.sub(r'<!--.*?-->', '', value)
        value = unescape(re.sub(r'<[^>]+>', '', value))
        reading_value = re.sub(r'[*_`]', '', value).strip()
        if zone != 'REFERENCE':
            value = _without_footnote_markers(value, footnote_names)
        value = re.sub(r'[*_`]', '', value).strip()
        if not value and reading_value:
            zone, value = 'REFERENCE', reading_value
        if not value or re.fullmatch(r'[\s|:\-]+', value):
            continue
        if match and zone != 'REFERENCE':
            headings.append({'level': len(match[1]), 'text': value})
        # Table cells and paragraphs are separate matching boundaries.
        parts = value.strip('|').split('|') if '|' in value else [value]
        reading_parts = reading_value.strip('|').split('|') if '|' in reading_value else [reading_value]
        for part, reading_part in zip(parts, reading_parts):
            if part.strip():
                unit = {'zone': zone, 'text': part.strip()}
                if reading_part.strip() != part.strip(): unit['reading_text'] = reading_part.strip()
                if match: unit['heading_level'] = len(match[1])
                units.append(unit)
    return {'format': 'markdown', 'units': units, 'headings': headings,
            'text': '\n'.join(row['text'] for row in units), 'structure': {}, 'duplicate_ids': [], 'errors': []}


def zone_text(surface: dict[str, Any], zone: str | None = None) -> str:
    if not zone or zone in {'ALL', 'BODY'}:
        selected = [row for row in surface['units'] if row['zone'] not in {'T', 'DESCRIPTION', 'UI', 'REFERENCE'}]
    else:
        selected = [row for row in surface['units'] if row['zone'] == zone or (zone == 'H' and row['zone'] == 'H1')]
    # Sentence boundaries prevent matches crossing cells, headings, paragraphs.
    return '.\n'.join(row['text'] for row in selected)


def surface_markdown(surface: dict[str, Any], *, include_reference_metadata: bool = True) -> str:
    return '\n\n'.join(('#' * row.get('heading_level', 1 if row['zone'] == 'H1' else 2) + ' ' if row.get('heading_level') or row['zone'] in {'H1', 'H'} else
                        'Title: ' if row['zone'] == 'T' else '') + (row.get('reading_text', row['text']) if include_reference_metadata else row['text'])
                       for row in surface['units'] if row['zone'] != 'DESCRIPTION' and
                       (include_reference_metadata or row['zone'] != 'REFERENCE'))


def surface_match(surface: dict[str, Any], term: str, engine, zone: str | None = None) -> dict[str, Any]:
    from morphology import check_term, _prepared_text_analysis, _literal_pattern
    # A negative token prefilter skips impossible units. It never accepts a
    # phrase: the unchanged matcher still supplies every count and evidence span.
    # Literal matching remains a separate path for mixed-script/numeric words.
    needle = Counter(engine.tokens(term.strip(), remove_stopwords=True))
    if not needle: return check_term('', term, engine)
    signature = (engine.language, engine.backend.name, tuple((u['zone'], u['text']) for u in surface['units']))
    if surface.get('_match_cache_signature') != signature:
        surface['_match_cache_signature'] = signature
        surface['_analysis_cache'] = {}
        surface['_unit_token_counts'] = {}
        surface['_match_results'] = {}
    key = (term.strip(), zone)
    memo = surface['_match_results']
    if key in memo: return deepcopy(memo[key])
    results = []
    cache = surface['_analysis_cache']; counts = surface['_unit_token_counts']
    literal = _literal_pattern(term.strip(), ignore_case=True)
    for index, unit in enumerate(surface['units']):
        if not zone_text({'units': [unit]}, zone): continue
        if index not in cache:
            analysis = _prepared_text_analysis(unit['text'], engine)
            cache[index] = engine._text_analysis_cache
            counts[index] = Counter(token.normalized for group in analysis[3] for token in group)
        analysis = cache[index]
        if not all(counts[index][word] >= n for word, n in needle.items()) and not literal.search(analysis[1]):
            continue
        engine._text_analysis_cache = analysis
        result = check_term(unit['text'], term, engine)
        if result['count']:
            for evidence in result.get('evidence', []):
                evidence['surface_unit'] = index
                evidence['zone'] = unit['zone']
            results.append(result)
    result = dict(results[0]) if results else check_term('', term, engine)
    if results:
        result['count'] = sum(row['count'] for row in results)
        result['evidence'] = [evidence for row in results for evidence in row['evidence']]
    memo[key] = deepcopy(result)
    return result


def apply_text_patches(baseline: str, patches: list[dict[str, Any]]) -> str:
    spans = []
    for patch in patches:
        old, new = patch.get('old'), patch.get('new')
        if not isinstance(old, str) or not old or not isinstance(new, str):
            raise ValueError('Each patch needs non-empty old and string new')
        if baseline.count(old) != 1:
            raise ValueError('Patch precondition must identify exactly one original span')
        start = baseline.index(old)
        spans.append((start, start + len(old), new))
    spans.sort()
    if any(right[0] < left[1] for left, right in zip(spans, spans[1:])):
        raise ValueError('Patches overlap')
    for start, end, new in reversed(spans):
        baseline = baseline[:start] + new + baseline[end:]
    return baseline

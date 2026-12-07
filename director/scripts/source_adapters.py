"""Data adapters shared by Codex and Claude; no workflow decisions here."""
from __future__ import annotations

import hashlib
import importlib
import json
from html.parser import HTMLParser
import posixpath
from pathlib import Path, PurePosixPath
import re
import shutil
import sys
from typing import Any
from urllib.parse import unquote, urljoin, urlsplit


_ASCII_SPACE = ' \t\n\r\f'
_CSS_STRING = r'''(?:"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*')'''
_CSS_URL = r'''url\(\s*(?:''' + _CSS_STRING + r'''|(?:\\.|[^)'"\\])*)\s*\)'''
_CSS_ASSET_TOKEN = re.compile(
    r'/\*.*?\*/|(?P<import>@import\s+(?:' + _CSS_URL + '|' + _CSS_STRING + r'))'
    r'|(?P<url>' + _CSS_URL + r')|(?P<string>' + _CSS_STRING + r')', re.I | re.S)


def _css_unescape(value: str) -> str:
    def decode(match):
        token = match.group(1)
        if re.fullmatch(r'[0-9a-fA-F]{1,6}[ \t\r\n\f]?', token):
            code = int(token.strip(), 16)
            return chr(code) if 0 < code <= 0x10ffff and not 0xd800 <= code <= 0xdfff else '\ufffd'
        return '' if token in {'\n', '\r', '\r\n', '\f'} else token
    return re.sub(r'\\([0-9a-fA-F]{1,6}[ \t\r\n\f]?|\r\n|[\s\S])', decode, value)


def _css_asset_references(css: str) -> list[tuple[str, bool]]:
    result = []
    for token in _CSS_ASSET_TOKEN.finditer(css):
        is_import = token.group('import') is not None
        raw = token.group('import') or token.group('url')
        if not raw:
            continue  # Comments and ordinary CSS strings are not dependencies.
        if is_import:
            raw = re.sub(r'^@import\s+', '', raw, flags=re.I)
        if raw[:4].lower() == 'url(':
            raw = raw[4:-1].strip()
        if len(raw) >= 2 and raw[0] in {'"', "'"} and raw[-1] == raw[0]:
            raw = raw[1:-1]
        result.append((_css_unescape(raw), is_import))
    return result


def _srcset_urls(value: str) -> list[str]:
    """Read URL tokens before descriptors, keeping commas inside data URLs."""
    result = []; position = 0
    while position < len(value):
        while position < len(value) and value[position] in _ASCII_SPACE + ',':
            position += 1
        start = position
        while position < len(value) and value[position] not in _ASCII_SPACE:
            position += 1
        raw = value[start:position]
        if not raw:
            break
        result.append(raw.rstrip(','))
        if raw.endswith(','):
            continue
        # Descriptors may contain parenthesized future syntax; only a comma
        # outside parentheses starts another candidate. No viewport is selected.
        depth = 0
        while position < len(value):
            char = value[position]; position += 1
            if char == '(':
                depth += 1
            elif char == ')' and depth:
                depth -= 1
            elif char == ',' and not depth:
                break
    return result


class _NativeAssetParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.base_href = None
        self.references = []
        self.styles = []
        self.in_style = False

    def handle_starttag(self, tag, attributes):
        attrs = {}
        for key, value in attributes:
            attrs.setdefault(key, value)
        if tag == 'base' and self.base_href is None and attrs.get('href') is not None:
            self.base_href = attrs['href']
        if tag == 'style':
            self.in_style = True
        if attrs.get('style'):
            self.references.extend(_css_asset_references(attrs['style']))
        if tag == 'link':
            rel = set((attrs.get('rel') or '').lower().split())
            if rel & {'stylesheet', 'icon', 'preload', 'modulepreload', 'prefetch', 'manifest', 'apple-touch-icon', 'mask-icon'} and attrs.get('href'):
                self.references.append((attrs['href'], 'stylesheet' in rel))
            if attrs.get('imagesrcset'):
                self.references.extend((url, False) for url in _srcset_urls(attrs['imagesrcset']))
        if tag in {'img', 'source', 'script', 'video', 'audio', 'track', 'embed'} or (tag == 'input' and attrs.get('type', '').lower() == 'image'):
            if attrs.get('src'):
                self.references.append((attrs['src'], False))
        if tag in {'img', 'source'} and attrs.get('srcset'):
            self.references.extend((url, False) for url in _srcset_urls(attrs['srcset']))
        if tag == 'video' and attrs.get('poster'):
            self.references.append((attrs['poster'], False))
        if tag == 'object' and attrs.get('data'):
            self.references.append((attrs['data'], False))
        if tag in {'image', 'use'} and (attrs.get('href') or attrs.get('xlink:href')):
            self.references.append((attrs.get('href') or attrs['xlink:href'], False))

    def handle_startendtag(self, tag, attributes):
        self.handle_starttag(tag, attributes)
        self.handle_endtag(tag)

    def handle_endtag(self, tag):
        if tag == 'style':
            self.in_style = False

    def handle_data(self, data):
        if self.in_style:
            self.styles.append(data)


def _markdown_image_references(native: str) -> list[str]:
    destination = r'(<[^>\n]+>|(?:\\.|[^\\\s()]|\([^()\s]*\))+)'
    image_label = r'!\[((?:\\.|[^\]\\])*)\]'
    inline = image_label + r'\(\s*' + destination + r'(?:\s+(?:"[^"\n]*"|\x27[^\x27\n]*\x27|\([^\n]*\)))?\s*\)'
    urls = [match.group(2).strip('<>') for match in re.finditer(inline, native)]
    aliases = {re.sub(r'\s+', ' ', m.group(1)).strip().casefold(): m.group(2).strip('<>')
               for m in re.finditer(r'(?m)^ {0,3}\[([^\]\n]+)\]:\s*' + destination, native)}
    for match in re.finditer(image_label + r'(?:\[([^\]\n]*)\])?(?!\()', native):
        label = re.sub(r'\s+', ' ', match.group(2) or match.group(1)).strip().casefold()
        if label in aliases:
            urls.append(aliases[label])
    return [re.sub(r'\\([\\()\[\] ])', r'\1', raw) for raw in urls]


def content_asset_inventory(text: str, content_format: str, source_path: Path | None = None) -> dict[str, Any]:
    """Resolve native dependencies without altering bytes or fetching remote URLs.

    Paths are relative to the document's directory. Supplying source_path also
    checks local files and follows local stylesheet imports/URLs to closure.
    """
    native = text
    if content_format == 'markdown':
        native = re.sub(r'(?ms)^ {0,3}(`{3,}|~{3,})[^\n]*\n.*?^ {0,3}\1[^\n]*(?:\n|$)', '', native)
        native = re.sub(r'(`+).*?\1', '', native)
    parser = _NativeAssetParser(); parser.feed(native); parser.close()
    references = [*parser.references]
    for css in parser.styles:
        references.extend(_css_asset_references(css))
    if content_format == 'markdown':
        references.extend((url, False) for url in _markdown_image_references(native))
    # A synthetic file origin gives URL joining browser semantics without
    # allowing references to escape the package directory on the filesystem.
    package = PurePosixPath('/__suk_native_assets__')
    document_url = (package/'document.html').as_uri()
    base_url = urljoin(document_url, parser.base_href) if parser.base_href is not None else document_url
    source_root = Path(source_path).resolve().parent if source_path is not None else None
    inventory = {'local_paths': [], 'remote_urls': [], 'missing_local_paths': [],
                 'unread_stylesheets': [], 'local_files_checked': source_root is not None,
                 'base_href': parser.base_href}
    visited_styles = set()

    def include(raw, stylesheet, origin):
        raw = raw.strip()
        if not raw or raw.startswith('#'):
            return
        resolved = urljoin(origin, raw)
        parts = urlsplit(resolved)
        if parts.netloc or parts.scheme not in {'', 'file'}:
            if parts.scheme not in {'data', 'blob', 'javascript', 'about'}:
                # Scheme-relative URLs under a file document remain network
                # references; do not package a same-named local decoy.
                external = resolved[5:] if parts.scheme == 'file' and parts.netloc else resolved
                if external not in inventory['remote_urls']:
                    inventory['remote_urls'].append(external)
            return
        decoded = PurePosixPath(unquote(parts.path).replace('\\', '/'))
        # URL joining normalizes ordinary ..; encoded traversal must normalize
        # as well before validating the package boundary.
        normalized = PurePosixPath(posixpath.normpath(str(decoded)))
        try:
            relative = normalized.relative_to(package)
        except ValueError as exc:
            raise ValueError(f'Local {content_format.upper()} asset must be packaged with a safe relative path: {raw}') from exc
        if not relative.parts or '\x00' in str(relative):
            raise ValueError(f'Invalid local {content_format.upper()} asset path: {raw}')
        path = relative.as_posix()
        if path not in inventory['local_paths']:
            inventory['local_paths'].append(path)
        source = source_root/relative if source_root is not None else None
        if source is not None:
            if source_root not in source.resolve().parents:
                raise ValueError(f'Local asset escapes its source directory: {path}')
            if not source.is_file():
                if path not in inventory['missing_local_paths']:
                    inventory['missing_local_paths'].append(path)
                return
        if stylesheet and path not in visited_styles:
            visited_styles.add(path)
            if source is None:
                inventory['unread_stylesheets'].append(path)
                return
            try:
                css = source.read_text(encoding='utf-8-sig')
            except (OSError, UnicodeError) as exc:
                raise ValueError(f'Cannot read local stylesheet {path}: {exc}') from exc
            stylesheet_url = (package/relative).as_uri()
            for dependency, imported in _css_asset_references(css):
                include(dependency, imported, stylesheet_url)

    for raw, stylesheet in references:
        include(raw, stylesheet, base_url)
    return inventory


def local_content_asset_paths(text: str, content_format: str, source_path: Path | None = None) -> list[Path]:
    """Compatibility view of the inventory; complete owns missing-file policy."""
    return [Path(path) for path in content_asset_inventory(text, content_format, source_path)['local_paths']]


def project_reference_paths(bound_artifacts: dict) -> dict[str, Path]:
    """Resolve citation aliases only from the invocation's immutable internal inputs."""
    aliases: dict[str, set[Path]] = {}
    def add(path, extra=()):
        path = Path(path).resolve()
        if not path.is_file(): return
        for alias in (str(path), path.name, *extra):
            aliases.setdefault(str(alias), set()).add(path)
    request = bound_artifacts.get('user_request') or {}
    if isinstance(request.get('path'), str):
        request_path = Path(request['path']).resolve()
        if (request_path.is_file() and request.get('sha256')
                and hashlib.sha256(request_path.read_bytes()).hexdigest() == request['sha256']):
            # This establishes the identity of supplied project evidence only.
            # The researcher still judges whether its excerpt supports the claim.
            add(request_path)
    for kind in ('context_source_bundle', 'project_source_bundle', 'research_source_bundle',
                 'semantic_source_bundle', 'source_bundle'):
        record = bound_artifacts.get(kind)
        if not record: continue
        bundle = json.loads(Path(record['path']).read_text(encoding='utf-8'))
        for source in bundle.get('sources', []):
            # Roles select a worker's inputs; they do not decide whether an
            # explicitly supplied file can support a factual statement. A wrong
            # role must not force a second researcher over identical bytes.
            if not source.get('path'): continue  # URL-only records are not local snapshots.
            path = Path(source['path']).resolve()
            if not path.is_file(): continue
            if source.get('sha256') and hashlib.sha256(path.read_bytes()).hexdigest() != source['sha256']: continue
            add(path, [source['original_path']] if source.get('original_path') else [])
            if path.suffix.lower() != '.json': continue
            try: value = json.loads(path.read_text(encoding='utf-8'))
            except (ValueError, OSError): continue
            pack = value.get('pack', {})
            if not pack.get('snapshot_root'): continue
            root = Path(pack['snapshot_root']).resolve()
            for ref in pack.get('allowed_reference_files', []):
                candidate = Path(ref).resolve()
                if root not in candidate.parents: continue
                relative = str(candidate.relative_to(root))
                add(candidate, [relative, 'project-pack/' + relative])
    return {alias: next(iter(paths)) for alias, paths in aliases.items() if len(paths) == 1}


def valid_project_reference(ref, aliases: dict[str, Path]) -> bool:
    if not isinstance(ref, str): return False
    name, _, fragment = ref.partition('#')
    path = aliases.get(name)
    if path is None: return False
    if path.suffix.lower() == '.json' and fragment:
        try:
            value = json.loads(path.read_text(encoding='utf-8'))
            for part in fragment.split('.'):
                value = value[int(part)] if isinstance(value, list) else value[part]
        except (ValueError, KeyError, IndexError, TypeError): return False
    # A Markdown section label is a locator hint. The checked file identity is
    # the source contract; the model still judges the excerpt and its meaning.
    return True


def legacy_module(name: str):
    plugin = Path(__file__).resolve().parents[2]
    roots = [plugin / 'skills/content-system-router/scripts/runtime', plugin / 'core/runtime']
    root = next((p for p in roots if (p / 'super_uk_content').is_dir()), None)
    if root is None:
        raise ValueError('Bundled data runtime is missing from this plugin installation')
    for path in (root, root / 'vendor'):
        if str(path) not in sys.path:
            sys.path.insert(0, str(path))
    return importlib.import_module('super_uk_content.' + name)


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, separators=(',', ':')) + '\n', encoding='utf-8')


def canonical_seo_source(source: Path, destination: Path) -> dict[str, Any]:
    """Keep the full validated ledger; expose only typed atoms to the model."""
    parser = legacy_module('seo_tz')
    detection = parser.detect_seomeat_format(source)
    if detection.get('format') == 'unknown':
        return {'seo_tz_format': 'unknown_xlsx'}
    # Unknown spreadsheets remain sources. They must not masquerade as a valid TZ.
    manifest = parser.write_seomeat_tz_bundle([source], destination)
    if manifest.get('blockers'):
        raise ValueError('SEO source import: ' + '; '.join(map(str, manifest['blockers'])))
    parser.load_seomeat_tz_bundle(destination, hydrate=False)
    ledger = destination.parent / manifest['ledgers']['semantic_items']['path']
    items = [json.loads(line) for line in ledger.read_text(encoding='utf-8').splitlines() if line.strip()]
    projected = []
    for item in items:
        attrs = item.get('attributes') or {}
        row = {key: item.get(key) for key in ('item_id', 'item_type', 'text', 'priority', 'raw_delta', 'planned_action')}
        row['zone'] = attrs.get('zone')
        if attrs.get('parent_item_id'): row['parent_item_id'] = attrs['parent_item_id']
        for key in ('importance', 'our_coverage', 'zone_directives', 'our_count', 'baseline_count', 'metric',
                    'competitor_value', 'our_value', 'comment'):
            if key in attrs:
                row[key] = attrs[key]
        projected.append(row)
    projection = destination.with_name(destination.stem + '.projection.json')
    write_json(projection, {
        'artifact_type': 'seo_tz_projection', 'schema_version': 2,
        'source_sha256': hashlib.sha256(source.read_bytes()).hexdigest(),
        'seo_tz_format': manifest.get('seomeat_format'),
        'summary': f'{len(items)} typed source atoms; context rows are not prose obligations.',
        'items': projected,
        'classification_contract': {
            'semantic_types': ['recommended_phrase', 'thematic_phrase', 'zonal_lemma'],
            'context_types': ['task_identity', 'query_context', 'competitor_evidence', 'source_preamble'],
            'rule': 'Map each semantic item ID to an accepted concept or explicit excluded/uncertain decision. '
                    'Equivalent IDs may share a concept. Numeric source constraints are preserved by runtime; '
                    'do not replace them with representative phrases or aggregate counts.',
        },
    })
    return {'seo_tz_format': manifest.get('seomeat_format'), 'semantic_projection_path': str(projection.resolve()),
            'canonical_manifest_path': str(destination.resolve()), 'semantic_item_count': len(items),
            'format_detection': detection.get('format') or detection.get('seomeat_format')}


def read_semantic_atoms(sources: list[dict[str, Any]]) -> list[dict[str, Any]]:
    result = {}
    for source in sources:
        path = source.get('canonical_manifest_path')
        if not path:
            continue
        parser = legacy_module('seo_tz')
        manifest = parser.load_seomeat_tz_bundle(Path(path), hydrate=False)
        ledger = Path(path).parent / manifest['ledgers']['semantic_items']['path']
        for line in ledger.read_text(encoding='utf-8').splitlines():
            if line.strip():
                item = json.loads(line)
                result[item['item_id']] = item
    return list(result.values())


def snapshot_project(project_root: Path, destination: Path) -> dict[str, Any]:
    loader = legacy_module('project_pack')
    if project_root.name == 'project-pack':
        project_root = project_root.parent
    # Validate before copying and validate again at the relocated snapshot.
    loader.load_project_pack(project_root, read_only=True)
    destination.mkdir(parents=True, exist_ok=True)
    shutil.copytree(project_root / 'project-pack', destination / 'project-pack')
    pack = loader.load_project_pack(destination, read_only=True)
    pack_root = destination / 'project-pack'
    for entry in pack.get('knowledge_index', {}).get('entries', []):
        ref = entry.get('snapshot_ref')
        if ref:
            candidate = (pack_root / ref).resolve()
            candidate.relative_to(pack_root.resolve())
            entry['snapshot_path'] = str(candidate)
    pack['snapshot_root'] = str(pack_root.resolve())
    references = set()
    def collect_refs(value):
        if isinstance(value, dict):
            for key, item in value.items():
                if key in {'source_ref', 'snapshot_ref'} and isinstance(item, str) and '://' not in item:
                    candidate = (pack_root / item.split('#')[0]).resolve()
                    if pack_root.resolve() in candidate.parents and candidate.is_file():
                        references.add(str(candidate))
                collect_refs(item)
        elif isinstance(value, list):
            for item in value: collect_refs(item)
    collect_refs(pack)
    for filename in ('PROJECT_BRIEF.md', 'project.yaml', 'business.yaml', 'authors.yaml'):
        if (pack_root / filename).is_file(): references.add(str((pack_root / filename).resolve()))
    pack['allowed_reference_files'] = sorted(references)
    # Verification already ran on the immutable snapshot. Its repeated file
    # inventories are machine evidence, not business or style context.
    write_json(destination / 'project-context-source.full.json',
               {'artifact_type': 'project_source_evidence', 'schema_version': 1, 'pack': pack})
    working_pack = {key: value for key, value in pack.items() if key != 'manifest_verification'}
    working_pack['manifest'] = {'pack_sha256': pack['manifest']['pack_sha256']}
    working_pack['validation_status'] = 'passed_before_snapshot_and_after_relocation'
    path = destination / 'project-context-source.json'
    write_json(path, {'artifact_type': 'project_source', 'schema_version': 1,
                      'summary': 'Validated Project Pack snapshot including profiles and knowledge source paths.',
                      'pack': working_pack})
    return {'id': 'project-pack', 'kind': 'json', 'path': str(path.resolve()), 'roles': ['project'],
            'sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
            'project_pack_sha256': pack['manifest']['pack_sha256'],
            'profile_inventory': {k: list(pack.get(k, {})) for k in
                                  ['style_profiles', 'humanization_profiles', 'language_profiles']}}

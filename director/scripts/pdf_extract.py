"""Read selected PDF pages locally; emit file receipts, never the whole text."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

# Embedded/isolated Python may omit the script directory from sys.path.
# Load only the installed Director's own modules, before any sibling import.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from host_commands import command_line, python_command, shell_join, shell_quote

sys.dont_write_bytecode = True

MAX_BYTES = 8 * 1024 * 1024
MAX_PAGES = 10
MAX_TEXT = 120000


def selected_pages(value):
    pages = set()
    if not isinstance(value, str) or not re.fullmatch(r'\d+(?:-\d+)?(?:,\d+(?:-\d+)?)*', value):
        raise ValueError('pdf_pages_use_one_based_numbers_or_ranges')
    for part in value.split(','):
        bounds = [int(x) for x in part.split('-')]
        first, last = bounds[0], bounds[-1]
        if not 1 <= first <= last <= 100000 or last - first >= MAX_PAGES:
            raise ValueError('pdf_page_range_invalid_or_exceeds_10_pages')
        pages.update(range(first, last + 1))
        if len(pages) > MAX_PAGES:
            raise ValueError('pdf_selection_exceeds_10_pages')
    return sorted(pages)


def ref(path):
    raw = path.read_bytes()
    return {'path': str(path.resolve()), 'sha256': hashlib.sha256(raw).hexdigest(), 'size_bytes': len(raw)}


def _worker(path, pages):
    # Limits contain expensive or malformed PDF decoding; unavailable OS limits
    # are reported rather than treated as an all-platform sandbox guarantee.
    limits = []
    try:
        import resource
        for kind, value, name in ((resource.RLIMIT_CPU, 20, 'cpu_20s'),
                                  (resource.RLIMIT_FSIZE, 2 * 1024 * 1024, 'output_2MiB'),
                                  (resource.RLIMIT_AS, 768 * 1024 * 1024, 'address_space_768MiB')):
            try:
                resource.setrlimit(kind, (value, value))
                limits.append(name)
            except (OSError, ValueError):
                pass
    except ImportError:
        pass
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'vendor'))
    from pypdf import PdfReader
    reader = PdfReader(path)
    if reader.is_encrypted:
        raise ValueError('encrypted_pdf_not_supported')
    count = len(reader.pages)
    requested = selected_pages(pages)
    if requested[0] > count:
        raise ValueError('pdf_first_page_out_of_range')
    selected = [page for page in requested if page <= count]
    rows, remaining, truncated = [], MAX_TEXT, False
    for number in selected:
        text = reader.pages[number - 1].extract_text() or ''
        clipped = len(text) > remaining
        rows.append({'page': number, 'text': text[:remaining], 'truncated': clipped})
        remaining -= len(text[:remaining])
        truncated = truncated or clipped
        if not remaining:
            truncated = truncated or number != selected[-1]
            break
    return {'page_count': count, 'requested_pages': requested, 'pages': rows,
            'truncated': truncated, 'os_limits_applied': limits}


def extract_pdf(input_path, output_dir, *, pages='1-3', expected_sha256):
    selected_pages(pages)
    if not re.fullmatch(r'[a-f0-9]{64}', expected_sha256):
        raise ValueError('pdf_sha256_required')
    path = Path(input_path).resolve()
    if not 0 < path.stat().st_size <= MAX_BYTES:
        raise ValueError('pdf_file_size_out_of_bounds')
    source = ref(path)
    if source['sha256'] != expected_sha256:
        raise ValueError('pdf_source_hash_mismatch')
    if not path.read_bytes().lstrip().startswith(b'%PDF-'):
        raise ValueError('pdf_signature_missing')
    output_dir = Path(output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=False)
    result = {'status': 'unverified', 'source_file': source, 'selected_pages': [],
              'errors': [], 'extraction': {'format': 'pdf_selected_pages', 'engine': 'pypdf 6.10.0',
              'scope': 'selected_pages_only', 'ocr': False,
              'limit': 'Text extraction can lose table, diagram and reading-order relationships. Empty/scanned pages are not evidence. Check the actual page when layout matters; unselected pages remain unread.'}}
    try:
        # Store bounded subprocess stdout outside model context; do not expose
        # parser stderr, which may contain binary data from a malformed source.
        transport = output_dir / 'page-text.json'
        with transport.open('wb') as stdout:
            child = subprocess.run([sys.executable, str(Path(__file__).resolve()), '--worker',
                                    '--input', str(path), '--pages', pages],
                                   stdout=stdout, stderr=subprocess.DEVNULL, timeout=25)
        if child.returncode:
            raise ValueError('pdf_parser_failed_or_resource_limit')
        payload = json.loads(transport.read_text(encoding='utf-8'))
        if ref(path)['sha256'] != expected_sha256:
            raise ValueError('pdf_source_changed_during_read')
        result['extraction'].update({k: payload[k] for k in ('page_count', 'requested_pages', 'truncated', 'os_limits_applied')})
        result['selected_pages'] = [row['page'] for row in payload['pages']]
        result['extraction']['empty_pages'] = [row['page'] for row in payload['pages'] if not row['text'].strip()]
        if not any(row['text'].strip() for row in payload['pages']):
            raise ValueError('pdf_no_extractable_text_no_ocr')
        text = '\n\n'.join(f"## PDF page {row['page']}\n\n{row['text']}" +
                            ('\n[EXTRACTION TRUNCATED]' if row['truncated'] else '') for row in payload['pages'])
        readable = output_dir / 'readable.md'
        readable.write_text(text, encoding='utf-8')
        result['readable_body'] = ref(readable)
        result['read_command'] = command_line([sys.executable, str(Path(__file__).with_name('read_input.py').resolve()),
                                           str(readable), '--sha256', result['readable_body']['sha256']])
        if payload['truncated']:
            result['errors'].append('pdf_text_limit_use_smaller_page_selection')
        else:
            result['status'] = 'extracted'
    except subprocess.TimeoutExpired:
        result['errors'].append('pdf_extraction_timeout')
    except (OSError, ValueError, KeyError) as exc:
        result['errors'].append(str(exc))
    result['metadata_path'] = str(output_dir / 'metadata.json')
    Path(result['metadata_path']).write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', type=Path, required=True)
    parser.add_argument('--pages', default='1-3')
    parser.add_argument('--sha256')
    parser.add_argument('--output-dir', type=Path)
    parser.add_argument('--worker', action='store_true', help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.worker:
        print(json.dumps(_worker(args.input, args.pages), ensure_ascii=False))
        return 0
    if args.output_dir is None or args.sha256 is None:
        parser.error('--output-dir and --sha256 are required')
    try:
        result = extract_pdf(args.input, args.output_dir, pages=args.pages, expected_sha256=args.sha256)
    except (OSError, ValueError) as exc:
        result = {'status': 'unverified', 'errors': [str(exc)]}
    print(json.dumps(result, ensure_ascii=False, separators=(',', ':')))
    return 0 if result['status'] == 'extracted' else 2


if __name__ == '__main__':
    sys.exit(main())

"""Fetch one primary URL into inspectable files; acquisition never verifies a claim."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import gzip
import hashlib
from html import escape, unescape
from html.parser import HTMLParser
from http.client import HTTPException, IncompleteRead
import io
import json
from pathlib import Path
import re
import sys
import time
import zlib
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

# Embedded/isolated Python may omit the script directory from sys.path.
# Load only the installed Director's own modules, before any sibling import.
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from host_commands import command_line, python_command, shell_join, shell_quote

from publication_surface import extract_surface, surface_markdown


DEFAULT_MAX_BYTES = 2 * 1024 * 1024
HEADER_NAMES = ('content-type', 'content-encoding', 'content-length', 'date',
                'last-modified', 'etag', 'cache-control', 'age')


def validate_url(url):
    if not isinstance(url, str) or any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in url) or '\\' in url:
        raise ValueError('URL must be a plain HTTP(S) URL without whitespace or controls')
    parsed = urlsplit(url)
    if parsed.scheme.lower() not in {'http', 'https'} or not parsed.hostname:
        raise ValueError('Only absolute HTTP(S) URLs are supported')
    if parsed.username is not None or parsed.password is not None:
        raise ValueError('URL credentials are not supported')
    parsed.port  # Validate malformed port numbers before any request.
    return url


def sha(data):
    return hashlib.sha256(data).hexdigest()


def file_ref(path):
    data = path.read_bytes()
    return {'path': str(path.resolve()), 'sha256': sha(data), 'size_bytes': len(data)}


class Redirects(HTTPRedirectHandler):
    def __init__(self, deadline, maximum):
        self.deadline, self.maximum, self.history = deadline, maximum, []

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        validate_url(newurl)
        if len(self.history) >= self.maximum:
            raise URLError('redirect_limit_exceeded')
        if time.monotonic() >= self.deadline:
            raise TimeoutError('fetch_deadline_exceeded')
        self.history.append({'http_status': code, 'from_url': req.full_url, 'to_url': newurl})
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class LinkMarkup(HTMLParser):
    """Annotate reading HTML with resolved links; retain raw HTTP bytes separately."""
    def __init__(self, url):
        super().__init__(convert_charrefs=False)
        self.base_url, self.base_seen = url, False
        self.parts, self.links, self.anchors = [], [], []

    def handle_starttag(self, tag, attrs):
        self.parts.append(self.get_starttag_text())
        attrs = dict(attrs)
        if tag == 'base' and attrs.get('href') and not self.base_seen:
            try:
                self.base_url = validate_url(urljoin(self.base_url, attrs['href']))
                self.base_seen = True
            except ValueError:
                pass
        if tag == 'a':
            try:
                url = validate_url(urljoin(self.base_url, attrs['href'])) if attrs.get('href') else None
            except ValueError:
                url = None
            self.anchors.append({'url': url, 'text': []})

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag == 'a':
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        self.parts.append('</' + tag + '>')
        if tag == 'a' and self.anchors:
            link = self.anchors.pop()
            if link['url']:
                label = re.sub(r'\s+', ' ', unescape(''.join(link['text']))).strip()
                self.links.append({'text': label, 'url': link['url']})
                self.parts.append(' [' + escape(link['url']) + ']')

    def handle_data(self, data):
        self.parts.append(data)
        for link in self.anchors:
            link['text'].append(data)

    def handle_entityref(self, name):
        self.handle_data('&' + name + ';')

    def handle_charref(self, name):
        self.handle_data('&#' + name + ';')

    def handle_comment(self, data):
        self.parts.append('<!--' + data + '-->')

    def handle_decl(self, decl):
        self.parts.append('<!' + decl + '>')


def fetch(url, output_dir, *, max_bytes=DEFAULT_MAX_BYTES, timeout=20, max_redirects=5,
          pdf_mode='ask', pdf_pages='1-3'):
    validate_url(url)
    if pdf_mode not in {'ask', 'allow', 'skip'}:
        raise ValueError('Invalid PDF mode')
    if not 1 <= max_bytes <= 8 * 1024 * 1024 or not 0 < timeout <= 60 or not 0 <= max_redirects <= 10:
        raise ValueError('Invalid transfer, timeout or redirect bound')
    output_dir = Path(output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=False)
    started = time.monotonic()
    redirects = Redirects(started + timeout, max_redirects)
    result = {'status': 'unverified', 'requested_url': url, 'final_url': None,
              'requested_at': datetime.now(timezone.utc).isoformat(), 'http_status': None,
              'redirects': redirects.history, 'headers': {}, 'max_bytes': max_bytes,
              'timeout_seconds': timeout, 'response_complete': False, 'response_sha256': None,
              'response_hash_scope': 'HTTP entity bytes before content decoding; only complete responses have response_sha256',
              'observed_response_bytes': 0, 'errors': [],
              'rule': 'A fresh HTTP request is evidence acquisition, not proof of freshness, factual support or publication readiness. Read the relevant passage and linked primary evidence; failed/incomplete retrieval remains unverified.'}
    chunks = []
    response = None
    try:
        request = Request(url, headers={'User-Agent': 'SeomeatPrimarySource/1.0',
                          'Accept': 'text/html, application/json, text/plain, */*;q=0.2',
                          'Accept-Encoding': 'identity', 'Cache-Control': 'no-cache', 'Pragma': 'no-cache'})
        try:
            response = build_opener(redirects).open(request, timeout=timeout)
        except HTTPError as exc:
            response = exc  # Preserve non-2xx status/body; never treat it as verified evidence.
        result.update(final_url=response.geturl(), http_status=response.code,
                      headers={name: response.headers[name] for name in HEADER_NAMES if response.headers.get(name)})
        size = 0
        while True:
            if time.monotonic() >= started + timeout:
                raise TimeoutError('fetch_deadline_exceeded')
            chunk = response.read1(min(65536, max_bytes + 1 - size))
            if not chunk:
                result['response_complete'] = True
                break
            chunks.append(chunk); size += len(chunk)
            if size > max_bytes:
                result['errors'].append('transfer_limit_exceeded')
                break
        expected_length = response.headers.get('Content-Length')
        if result['response_complete'] and expected_length and expected_length.isdigit() and int(expected_length) != size:
            result['response_complete'] = False
            result['errors'].append('incomplete_content_length')
        if not 200 <= response.code < 300 or response.code == 206:
            result['errors'].append('partial_http_response' if response.code == 206 else 'non_2xx_response')
    except IncompleteRead as exc:
        chunks.append(exc.partial[:max_bytes + 1 - sum(map(len, chunks))])
        result['errors'].append('incomplete_http_body')
    except (OSError, URLError, HTTPException, ValueError, UnicodeError) as exc:
        result['errors'].append(type(exc).__name__ + ': ' + str(exc))
    finally:
        if response is not None:
            response.close()
    raw = b''.join(chunks)
    result['observed_response_bytes'] = len(raw)
    if response is not None or raw:
        path = output_dir / 'response.bin'; path.write_bytes(raw)
        result['response_file'] = file_ref(path)
    if result['response_complete']:
        result['response_sha256'] = sha(raw)
    elif raw:
        result['partial_response_sha256'] = sha(raw)
    if result['response_complete']:
        try:
            encoding = result['headers'].get('content-encoding', 'identity').strip().lower()
            decoded = raw
            if encoding == 'gzip':
                with gzip.GzipFile(fileobj=io.BytesIO(raw)) as compressed:
                    decoded = compressed.read(max_bytes + 1)
                if len(decoded) > max_bytes:
                    raise ValueError('decoded_body_limit_exceeded')
            elif encoding not in {'', 'identity'}:
                raise ValueError('unsupported_content_encoding: ' + encoding)
            mime = result['headers'].get('content-type', '').split(';', 1)[0].strip().lower()
            is_pdf = mime == 'application/pdf' or decoded.lstrip().startswith(b'%PDF-')
            if is_pdf:
                from pdf_extract import extract_pdf
                path = output_dir / 'response.pdf'; path.write_bytes(decoded)
                result['pdf_file'] = file_ref(path)
                result['pdf_mode'] = pdf_mode
                result['pdf_read_command_template'] = command_line([sys.executable,
                    str(Path(__file__).with_name('pdf_extract.py').resolve()), '--input', str(path),
                    '--sha256', result['pdf_file']['sha256'], '--pages', 'PAGES',
                    '--output-dir', str(output_dir / 'selected-pages-02')])
                if pdf_mode != 'allow':
                    raise ValueError('pdf_disabled_by_choice' if pdf_mode == 'skip' else 'pdf_choice_required_before_reading')
                extracted = extract_pdf(path, output_dir / 'selected-pages-01', pages=pdf_pages,
                                        expected_sha256=result['pdf_file']['sha256'])
                for key in ('extraction', 'selected_pages', 'readable_body', 'read_command'):
                    if key in extracted:
                        result[key] = extracted[key]
                result['errors'].extend(extracted['errors'])
                if extracted['status'] == 'extracted' and not result['errors']:
                    result['status'] = 'fetched'
            elif not (mime.startswith('text/') or mime in {'application/json', 'application/xhtml+xml', 'application/xml'} or mime.endswith('+json')):
                raise ValueError('unsupported_content_type: ' + (mime or 'missing'))
            if not is_pdf:
                charset = response.headers.get_content_charset() or 'utf-8-sig'
                text = decoded.decode(charset)
                links = []
                if mime in {'text/html', 'application/xhtml+xml'}:
                    parser = LinkMarkup(result['final_url']); parser.feed(text); parser.close()
                    surface = extract_surface(''.join(parser.parts), content_format='html')
                    text = surface_markdown(surface)
                    links = parser.links
                    result['extraction'] = {'format': 'html_reading_view', 'scope': surface['content_scope'],
                          'warnings': surface['errors'], 'included_disclosures': surface['included_disclosures'],
                          'limit': 'No JavaScript execution or image OCR. Raw HTTP response is preserved separately.'}
                else:
                    result['extraction'] = {'format': 'decoded_text', 'charset': charset, 'values_rewritten': False}
                if not text.strip():
                    raise ValueError('no_readable_text')
                path = output_dir / 'readable.md'; path.write_text(text, encoding='utf-8')
                result['readable_body'] = file_ref(path)
                path = output_dir / 'links.json'; path.write_text(json.dumps(links, ensure_ascii=False) + '\n', encoding='utf-8')
                result['links_file'] = {**file_ref(path), 'link_count': len(links)}
                result['read_command'] = command_line([sys.executable, str(Path(__file__).with_name('read_input.py').resolve()),
                    result['readable_body']['path'], '--sha256', result['readable_body']['sha256']])
                if not result['errors']:
                    result['status'] = 'fetched'
        except (OSError, EOFError, LookupError, UnicodeError, ValueError, zlib.error) as exc:
            result['errors'].append(type(exc).__name__ + ': ' + str(exc))
    result['completed_at'] = datetime.now(timezone.utc).isoformat()
    result['elapsed_seconds'] = round(time.monotonic() - started, 3)
    result['metadata_path'] = str(output_dir / 'metadata.json')
    Path(result['metadata_path']).write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--url', required=True)
    parser.add_argument('--output-dir', type=Path, required=True, help='Fresh directory; existing evidence is never overwritten')
    parser.add_argument('--max-bytes', type=int, default=DEFAULT_MAX_BYTES)
    parser.add_argument('--timeout', type=float, default=20)
    parser.add_argument('--pdf-mode', choices=['ask', 'allow', 'skip'], default='ask',
                        help='Use allow only for an explicit PDF choice; ask/skip preserve the capture without reading it')
    parser.add_argument('--pdf-pages', default='1-3', help='One-based selection, at most 10 pages; reuse the saved PDF for more pages')
    args = parser.parse_args()
    try:
        result = fetch(args.url, args.output_dir, max_bytes=args.max_bytes, timeout=args.timeout,
                       pdf_mode=args.pdf_mode, pdf_pages=args.pdf_pages)
    except (OSError, ValueError) as exc:
        result = {'status': 'unverified', 'errors': [str(exc)]}
    print(json.dumps(result, ensure_ascii=False, separators=(',', ':')))
    return 0 if result['status'] == 'fetched' else 2


if __name__ == '__main__':
    sys.exit(main())

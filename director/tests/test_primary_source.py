from __future__ import annotations

import gzip
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import threading
import time
import unittest


SCRIPTS = Path(__file__).resolve().parents[1] / 'scripts'
sys.path.insert(0, str(SCRIPTS))
from primary_source import fetch, validate_url
from read_input import read_page
from test_pdf_extract import sample_pdf


HTML = b'''<!doctype html><html><head><base href="/docs/"></head><body>
<nav>Navigation only <a href="/menu">Menu</a></nav><main><h1>Current publication</h1>
<p>Version 42: consult <a href="list.json?x=1&amp;y=2">the <strong>published list</strong></a>.</p>
<details><summary>Source details</summary><p>Condition 17 applies.</p></details>
<button aria-controls="more">More</button><div id="more" hidden>Condition 18 is disclosed.</div>
<script>invisible script</script></main></body></html>'''
JSON_VALUE = {'items': [{'id': f'source-{i}', 'value': f'Смысл {i} 🔎'} for i in range(250)],
              'one_line': 'Я' * 20000, 'version': 42, 'fraction': 0.125, 'optional': None}
JSON_BODY = json.dumps(JSON_VALUE, ensure_ascii=False, separators=(',', ':')).encode('utf-8')


class Fixture(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def log_message(self, *args):
        pass

    def do_GET(self):
        self.server.observed.append({'path': self.path, 'headers': dict(self.headers)})
        if self.path in {'/redirect', '/loop', '/unsafe-redirect'}:
            self.send_response(302)
            self.send_header('Location', {'/redirect': '/article', '/loop': '/loop',
                                         '/unsafe-redirect': 'file:///etc/passwd'}[self.path])
            self.send_header('Content-Length', '0')
            self.end_headers()
            return
        if self.path == '/slow':
            time.sleep(0.15)
        if self.path == '/bad-status':
            self.wfile.write(b'NOT HTTP\r\n\r\n')
            self.close_connection = True
            return
        body, mime, status = HTML, 'text/html; charset=utf-8', 200
        if self.path == '/json':
            body, mime = JSON_BODY, 'application/json; charset=utf-8'
        elif self.path.startswith('/pdf'):
            body, mime = sample_pdf(), 'application/pdf'
        elif self.path == '/error':
            body, mime, status = b'Service unavailable; this is not source evidence.', 'text/plain', 503
        elif self.path == '/partial-status':
            body, mime, status = b'Only part of the resource.', 'text/plain', 206
        elif self.path in {'/oversize', '/chunked-oversize'}:
            body, mime = b'A' * 4096, 'text/plain'
        elif self.path == '/cut':
            body, mime = b'Incomplete resource', 'text/plain'
        elif self.path == '/gzip-corrupt':
            body = gzip.compress(b'body')
            body, mime = body[:10] + b'\x07' + body[11:], 'text/plain'
        elif self.path in {'/gzip', '/gzip-bomb'}:
            body, mime = gzip.compress(JSON_BODY if self.path == '/gzip' else b'A' * 10000), 'application/json'
        elif self.path == '/binary':
            body, mime = b'\x00\x80binary', 'application/octet-stream'
        elif self.path == '/invalid-utf8':
            body, mime = b'fact\xff', 'text/plain; charset=utf-8'
        self.send_response(status)
        self.send_header('Content-Type', mime)
        self.send_header('ETag', '"fixture-v42"')
        if self.path.startswith('/gzip'):
            self.send_header('Content-Encoding', 'gzip')
        if self.path == '/chunked-oversize':
            self.send_header('Transfer-Encoding', 'chunked')
        else:
            self.send_header('Content-Length', str(len(body) + (100 if self.path == '/cut' else 0)))
        self.end_headers()
        try:
            if self.path == '/chunked-oversize':
                self.wfile.write(f'{len(body):x}\r\n'.encode() + body + b'\r\n0\r\n\r\n')
            else:
                self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass
        self.close_connection = True


class PrimarySourceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(('127.0.0.1', 0), Fixture)
        cls.server.daemon_threads = True
        cls.server.observed = []
        cls.thread = threading.Thread(target=cls.server.serve_forever, kwargs={'poll_interval': 0.01}, daemon=True)
        cls.thread.start()
        cls.base = f'http://127.0.0.1:{cls.server.server_port}'

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=2)

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def get(self, path, **kwargs):
        return fetch(self.base + path, self.root / path.strip('/'), **kwargs)

    def test_redirect_html_keeps_exact_response_and_resolved_readable_links(self):
        result = self.get('/redirect')
        self.assertEqual(result['status'], 'fetched')
        self.assertTrue(result['response_complete'])
        self.assertEqual(result['requested_url'], self.base + '/redirect')
        self.assertEqual(result['final_url'], self.base + '/article')
        self.assertEqual(result['redirects'], [{'http_status': 302, 'from_url': self.base + '/redirect',
                                              'to_url': self.base + '/article'}])
        self.assertEqual(Path(result['response_file']['path']).read_bytes(), HTML)
        self.assertEqual(result['response_sha256'], hashlib.sha256(HTML).hexdigest())
        self.assertLessEqual(result['requested_at'], result['completed_at'])
        self.assertEqual(result['headers']['etag'], '"fixture-v42"')
        text = Path(result['readable_body']['path']).read_text()
        self.assertIn('Version 42', text)
        self.assertIn('the published list', text)
        self.assertIn(self.base + '/docs/list.json?x=1&y=2', text)
        self.assertIn('Condition 17 applies.', text)
        self.assertIn('Condition 18 is disclosed.', text)
        self.assertNotIn('Navigation only', text)
        self.assertNotIn('invisible script', text)
        self.assertEqual(result['extraction']['scope']['kind'], 'main')
        self.assertEqual(result['extraction']['included_disclosures'], 1)
        links = json.loads(Path(result['links_file']['path']).read_text())
        self.assertIn({'text': 'the published list', 'url': self.base + '/docs/list.json?x=1&y=2'}, links)
        self.assertEqual(json.loads(Path(result['metadata_path']).read_text()), result)
        self.assertIn('not proof', result['rule'])
        headers = self.server.observed[-1]['headers']
        self.assertEqual(headers['Accept-Encoding'], 'identity')
        self.assertEqual(headers['Cache-Control'], 'no-cache')

    def test_json_utf8_and_all_values_survive_acquisition_and_bounded_reading(self):
        result = self.get('/json')
        self.assertEqual(result['status'], 'fetched')
        self.assertEqual(result['response_sha256'], hashlib.sha256(JSON_BODY).hexdigest())
        path = Path(result['readable_body']['path'])
        self.assertEqual(path.read_bytes(), JSON_BODY)
        offset, pages = 0, []
        while True:
            page = read_page(path, offset=offset, expected_sha256=result['readable_body']['sha256'])
            pages.append(page['text'])
            if page['eof']:
                break
            offset = page['next_offset']
        self.assertGreater(len(pages), 1)
        self.assertEqual(json.loads(''.join(pages)), JSON_VALUE)
        self.assertEqual(''.join(pages).encode(), JSON_BODY)

    def test_pdf_requires_choice_and_uses_bundled_selected_page_reader(self):
        for mode in ('ask', 'skip'):
            result = self.get('/pdf-' + mode, pdf_mode=mode)
            self.assertEqual(result['status'], 'unverified')
            self.assertTrue(result['response_complete'])
            self.assertTrue(Path(result['pdf_file']['path']).is_file())
            self.assertNotIn('readable_body', result)
        result = self.get('/pdf-allow', pdf_mode='allow', pdf_pages='2')
        self.assertEqual(result['status'], 'fetched', result)
        self.assertEqual(result['selected_pages'], [2])
        text = Path(result['readable_body']['path']).read_text()
        self.assertIn('Second page exception.', text)
        self.assertNotIn('First page fact.', text)
        self.assertIn('pdf_extract.py', result['pdf_read_command_template'])

    def test_error_and_partial_http_status_never_become_verified_source(self):
        for path, code, error in [('/error', 503, 'non_2xx_response'),
                                  ('/partial-status', 206, 'partial_http_response')]:
            with self.subTest(path=path):
                result = self.get(path)
                self.assertEqual(result['status'], 'unverified')
                self.assertEqual(result['http_status'], code)
                self.assertIn(error, result['errors'])
                self.assertTrue(result['response_complete'])
                self.assertEqual(result['response_sha256'], result['response_file']['sha256'])
                self.assertTrue(Path(result['readable_body']['path']).is_file())

    def test_transfer_bound_and_broken_content_length_cannot_claim_full_body_hash(self):
        for path, limit, error in [('/oversize', 1024, 'transfer_limit_exceeded'),
                                    ('/chunked-oversize', 1024, 'transfer_limit_exceeded'),
                                    ('/cut', 1024, 'incomplete_content_length')]:
            with self.subTest(path=path):
                result = self.get(path, max_bytes=limit)
                self.assertEqual(result['status'], 'unverified')
                self.assertIn(error, result['errors'])
                self.assertFalse(result['response_complete'])
                self.assertIsNone(result['response_sha256'])
                self.assertEqual(result['partial_response_sha256'], result['response_file']['sha256'])
                self.assertLessEqual(result['observed_response_bytes'], limit + 1)
                self.assertNotIn('readable_body', result)

    def test_decoding_is_bounded_and_does_not_replace_invalid_bytes(self):
        good = self.get('/gzip')
        self.assertEqual(good['status'], 'fetched')
        self.assertEqual(Path(good['readable_body']['path']).read_bytes(), JSON_BODY)
        self.assertNotEqual(good['response_sha256'], good['readable_body']['sha256'])
        for path, error in [('/gzip-bomb', 'decoded_body_limit_exceeded'),
                            ('/gzip-corrupt', 'error'),
                            ('/binary', 'unsupported_content_type'),
                            ('/invalid-utf8', 'UnicodeDecodeError')]:
            with self.subTest(path=path):
                result = self.get(path, max_bytes=1024)
                self.assertEqual(result['status'], 'unverified')
                self.assertTrue(result['response_complete'])
                self.assertTrue(any(error in message for message in result['errors']))
                self.assertNotIn('readable_body', result)
                metadata = Path(result['response_file']['path']).with_name('metadata.json')
                self.assertEqual(json.loads(metadata.read_text())['status'], 'unverified')

    def test_unsafe_urls_redirect_loops_and_existing_output_fail_closed(self):
        for url in ['file:///tmp/source', 'ftp://example.test/a', 'http://u:p@example.test/',
                    'https://example.test/white space', 'https://example.test\\evil/',
                    'http://example.test:bad/']:
            with self.subTest(url=url), self.assertRaises(ValueError):
                validate_url(url)
        loop = self.get('/loop', max_redirects=2)
        self.assertEqual(loop['status'], 'unverified')
        self.assertEqual(len(loop['redirects']), 2)
        self.assertTrue(any('redirect_limit_exceeded' in item for item in loop['errors']))
        unsafe = self.get('/unsafe-redirect')
        self.assertEqual(unsafe['status'], 'unverified')
        self.assertFalse(any(item['path'].startswith('file:') for item in self.server.observed))
        existing = self.root / 'existing'; existing.mkdir()
        marker = existing / 'keep'; marker.write_text('unchanged')
        with self.assertRaises(FileExistsError):
            fetch(self.base + '/article', existing)
        self.assertEqual(marker.read_text(), 'unchanged')

    def test_network_timeout_and_malformed_response_remain_unverified(self):
        slow = self.get('/slow', timeout=0.03)
        self.assertEqual(slow['status'], 'unverified')
        self.assertIsNone(slow['response_sha256'])
        self.assertTrue(any('timed out' in item or 'TimeoutError' in item for item in slow['errors']))
        malformed = self.get('/bad-status')
        self.assertEqual(malformed['status'], 'unverified')
        self.assertTrue(any('BadStatusLine' in item for item in malformed['errors']))

    def test_cli_returns_metadata_and_an_executable_bounded_read_command(self):
        command = [sys.executable, str(SCRIPTS / 'primary_source.py'), '--url', self.base + '/article',
                   '--output-dir', str(self.root / 'cli')]
        process = subprocess.run(command, text=True, capture_output=True)
        self.assertEqual(process.returncode, 0, process.stderr)
        result = json.loads(process.stdout)
        self.assertNotIn('Version 42', process.stdout)
        reading = subprocess.run(shlex.split(result['read_command']), text=True, capture_output=True)
        self.assertEqual(reading.returncode, 0, reading.stderr)
        self.assertIn('Version 42', reading.stdout)
        self.assertIn('END INPUT next_offset=', reading.stdout)
        self.assertIn('eof=true', reading.stdout)
        process = subprocess.run(command, text=True, capture_output=True)
        self.assertEqual(process.returncode, 2)
        self.assertEqual(json.loads(process.stdout)['status'], 'unverified')


if __name__ == '__main__':
    unittest.main()

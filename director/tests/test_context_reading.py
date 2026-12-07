from __future__ import annotations

import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import test_director_runtime as fixtures
from context_views import dump, build_worker_brief
from read_input import PAGE_LIMIT, PAGE_BYTE_LIMIT, read_page
from source_adapters import write_json


class BoundedInputReadingTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.root = Path(self.directory.name)

    def tearDown(self):
        self.directory.cleanup()

    def reconstruct(self, path, limit):
        expected = hashlib.sha256(path.read_bytes()).hexdigest()
        offset = 0
        pages = []
        while True:
            page = read_page(path, offset=offset, limit=limit, expected_sha256=expected)
            self.assertEqual(page['offset_unit'], 'unicode_characters')
            self.assertEqual(page['offset'], offset)
            self.assertLessEqual(len(page['text']), limit)
            pages.append(page['text'])
            if page['eof']:
                break
            self.assertGreater(page['next_offset'], offset)
            offset = page['next_offset']
        return ''.join(pages)

    def test_complete_json_and_every_id_survive_paging_even_with_a_20k_field(self):
        value = {'items': [{'item_id': f'source-{i}', 'text': f'Смысл № {i} 🔎',
                            'delta': -i, 'numeric_required': i % 2 == 0,
                            'source_ref': f'https://example.test/source#{i}'} for i in range(1200)],
                 'single_line': 'Я' * 20000, 'line_endings': 'строка\r\nследующая\n',
                 'nested': {'none': None, 'ratio': 1.25}}
        for readable in (False, True):
            path = self.root/f'projection-{readable}.json'
            write_json(path, value)
            if readable:
                path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
            original = path.read_bytes()
            self.assertGreater(max(map(len, path.read_text().splitlines())), 20000)
            restored = self.reconstruct(path, limit=731)
            self.assertEqual(restored.encode('utf-8'), original)
            self.assertEqual(json.loads(restored), value)
            self.assertEqual([row['item_id'] for row in json.loads(restored)['items']],
                             [row['item_id'] for row in value['items']])
            self.assertEqual(path.read_bytes(), original)

    def test_unicode_boundaries_and_hash_mismatch(self):
        path = self.root/'body.md'
        path.write_bytes('А🔎Б\r\nВ😀Г'.encode('utf-8'))
        self.assertEqual(self.reconstruct(path, limit=1).encode('utf-8'), path.read_bytes())
        with self.assertRaisesRegex(ValueError, 'SHA256 mismatch'):
            read_page(path, expected_sha256='0' * 64)
        for kwargs in ({'offset': -1}, {'offset': 999}, {'limit': 0}, {'limit': PAGE_LIMIT + 1}):
            with self.assertRaises(ValueError):
                read_page(path, **kwargs)

    def test_transport_byte_cap_preserves_full_multibyte_input(self):
        path = self.root/'mixed.txt'
        path.write_bytes(('Я😀漢字A\r\n' * 5000).encode('utf-8'))
        page = read_page(path)
        self.assertLessEqual(len(page['text'].encode('utf-8')), PAGE_BYTE_LIMIT)
        self.assertFalse(page['eof'])
        self.assertEqual(self.reconstruct(path, PAGE_LIMIT).encode('utf-8'), path.read_bytes())

    def test_claude_larger_pages_reduce_reads_without_losing_multilingual_bytes(self):
        path = self.root/'source.txt'
        path.write_bytes(('Русский текст 😀漢字\r\n' * 7000).encode('utf-8'))
        counts = []
        for cap in (8000, 24000):
            pages = []; offset = 0
            while True:
                page = read_page(path, offset=offset, byte_limit=cap)
                self.assertLessEqual(page['page_bytes'], cap)
                self.assertLessEqual(len(page['text']), PAGE_LIMIT)
                pages.append(page['text'])
                if page['eof']: break
                offset = page['next_offset']
            self.assertEqual(''.join(pages).encode('utf-8'), path.read_bytes())
            counts.append(len(pages))
        self.assertLess(counts[1], counts[0] / 2)
        for cap in (0, 3, 24001):
            with self.assertRaises(ValueError):
                read_page(path, byte_limit=cap)

    def test_generic_json_compaction_preserves_all_rules_facts_and_unknown_fields(self):
        instruction = self.root/'instructions.md'; instruction.write_text('Use supplied facts.')
        original = {'artifact_type': 'project_context', 'project_facts': [{'id': 'fact', 'text': 'Факт 😀'}],
                    'prohibited_claims': ['Нельзя выдумывать опыт.'], 'language_rules': {'exact': 'Обязательная формулировка'},
                    'future_custom_field': {'nested': [None, False, 7, 'Keep every field.' * 600]}}
        path = self.root/'context.json'; path.write_text(json.dumps(original, ensure_ascii=False, indent=4))
        before = path.read_bytes()
        invocation = {'node_id': 'research', 'module': {'id': 'researcher', 'instructions_path': str(instruction)},
                      'objective': 'Check facts.', 'input_artifacts': {'project_context': {'path': str(path), 'sha256': hashlib.sha256(before).hexdigest()}},
                      'repair_issue_ids': [], 'repair_issues': [], 'language_policy': {}, 'output': {'path': str(self.root/'result.json')}}
        brief = json.loads(build_worker_brief(invocation, self.root, 'create', host='claude_code').read_text())
        ref = brief['input_artifacts']['project_context']
        self.assertEqual(json.loads(Path(ref['path']).read_text()), original)
        self.assertLess(Path(ref['path']).stat().st_size, len(before))
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(ref['canonical_sha256'], hashlib.sha256(before).hexdigest())

    def test_create_route_editor_repair_reads_current_work_and_exact_issue_evidence(self):
        refs = {}
        for kind, content in [('repair_baseline', 'Current accepted article with one wrong URL.'),
                              ('user_request', 'Create an article.'),
                              ('content_blueprint', '{"blocks": [{"id": "keep-me"}]}'),
                              ('evidence_pack', '{"sources": ["large original source"]}')]:
            path = self.root/(kind + ('.json' if kind in {'content_blueprint', 'evidence_pack'} else '.md'))
            path.write_text(content)
            refs[kind] = {'path': str(path), 'sha256': hashlib.sha256(path.read_bytes()).hexdigest()}
        instruction = self.root/'instructions.md'; instruction.write_text('Repair exactly the requested defect.')
        issue = {'id': 'url-1', 'severity': 'major', 'repair_scope': 'Two URLs only.',
                 'evidence_excerpt': 'Wrong https://example.test/old URL', 'source_refs': ['https://example.test/new']}
        invocation = {'node_id': 'edit', 'module': {'id': 'editor', 'instructions_path': str(instruction)},
                      'objective': 'Repair URLs.', 'input_artifacts': refs, 'repair_issue_ids': ['url-1'],
                      'repair_issues': [issue], 'language_policy': {}, 'output': {'path': str(self.root/'result.md')}}
        original = {kind: Path(ref['path']).read_bytes() for kind, ref in refs.items()}
        brief = json.loads(build_worker_brief(invocation, self.root, 'create').read_text())
        self.assertEqual(set(brief['input_artifacts']), {'repair_baseline', 'user_request'})
        self.assertEqual(brief['reference_artifacts']['evidence_pack']['sha256'], refs['evidence_pack']['sha256'])
        self.assertEqual(brief['repair_issues'][0]['evidence_excerpt'], issue['evidence_excerpt'])
        self.assertEqual(json.loads(Path(brief['repair_issue_details']['path']).read_text()), [issue])
        self.assertEqual({kind: Path(ref['path']).read_bytes() for kind, ref in refs.items()}, original)

    def test_smaller_retry_starts_at_the_same_offset_and_cli_has_an_end_marker(self):
        path = self.root/'body.txt'
        path.write_text('Начало. ' * 3000, encoding='utf-8')
        first = read_page(path, limit=100)
        retry = read_page(path, offset=first['next_offset'], limit=10)
        self.assertEqual(retry['text'], path.read_text()[100:110])
        script = Path(fixtures.RUNTIME_PATH).with_name('read_input.py')
        result = subprocess.run([sys.executable, str(script), str(path), '--offset', '100', '--limit', '10'],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('offset_unit=unicode_characters', result.stdout)
        self.assertTrue(result.stdout.endswith('END INPUT next_offset=110 eof=false\n'))
        self.assertIn(retry['text'], result.stdout)

    def test_working_json_reads_with_its_declared_file_hash(self):
        path = self.root/'view.json'
        value = {'phrases': [{'item_id': 'точный-ID', 'text': 'важный смысл', 'target_count': 17}]}
        reference = dump(path, value)
        page = read_page(path, expected_sha256=reference['sha256'])
        self.assertTrue(page['eof'])
        self.assertEqual(json.loads(page['text']), value)
        self.assertEqual(reference['sha256'], hashlib.sha256(path.read_bytes()).hexdigest())


class HtmlReadingBindingTests(unittest.TestCase):
    setUp = fixtures.DirectorRuntimeTests.setUp
    tearDown = fixtures.DirectorRuntimeTests.tearDown
    cli = fixtures.DirectorRuntimeTests.cli

    def test_first_editor_gets_native_metadata_and_complete_view_is_integrity_bound(self):
        baseline = self.workspace/'page.html'
        baseline.write_text('<html><head><style>' + '.unused{}' * 5000 + '</style></head><body>'
                            '<main><h1>Обзор</h1><h2>Условия</h2><p>Точный смысл.</p>'
                            '<div itemprop="acceptedAnswer" hidden>Полный ответ.</div></main></body></html>')
        original = baseline.read_bytes()
        packet = self.cli('init', '--workspace', str(self.workspace), '--request', str(self.request),
                          '--run-id', 'bound-html-reading', '--operation', 'edit', '--baseline', str(baseline),
                          '--route', 'local-edit', '--prepare-first')
        directory = Path(packet['prompt_path']).parent
        brief = json.loads((directory/'worker-brief.json').read_text())
        self.assertNotIn('selected_content', brief)
        view = brief['input_artifacts']['baseline_content']
        reading_path = Path(view['path'])
        self.assertEqual(reading_path.suffix, '.md')
        self.assertIn('## Условия\n', reading_path.read_text())
        self.assertIn('Полный ответ.', reading_path.read_text())
        self.assertNotIn('.unused', reading_path.read_text())
        self.assertEqual(view['sha256'], hashlib.sha256(reading_path.read_bytes()).hexdigest())
        self.assertEqual(view['canonical_html']['sha256'], hashlib.sha256(original).hexdigest())
        self.assertEqual(Path(view['canonical_html']['path']).read_bytes(), original)
        self.assertEqual(view['canonical_sha256'], view['canonical_html']['sha256'])
        self.assertNotEqual(view['sha256'], view['canonical_sha256'])
        for key in ('structure_counts', 'content_scope', 'included_disclosures', 'rule'):
            self.assertIn(key, view)
        self.assertIn('read_input.py', brief['read_input_command'])
        root = Path(packet['run_root'])
        self.cli('mark-spawned', '--run-root', str(root), '--node', 'edit', '--agent-id', '/root/edit_a1')
        Path(packet['expected_output']).write_bytes(original)
        reading_path.write_text('Подменённый смысл.')
        result = self.cli('complete', '--run-root', str(root), '--node', 'edit', expected=2)
        self.assertIn('integrity mismatch', result['error'])


if __name__ == '__main__':
    unittest.main()

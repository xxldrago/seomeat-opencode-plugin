"""Run public entrypoints as processes: do not repair sys.path in the test runner."""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


DIRECTOR = Path(__file__).resolve().parents[1]


class PortableStartupTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="suk space ' & ")
        self.base = Path(self.temp.name) / "Тест запуска"
        self.base.mkdir()
        self.director = self.base / "plugin" / "director"
        shutil.copytree(DIRECTOR, self.director, ignore=shutil.ignore_patterns('__pycache__', 'tests'))
        for name in ('.codex-plugin', '.claude-plugin'):
            source = DIRECTOR.parent / name
            if source.is_dir():
                shutil.copytree(source, self.director.parent / name)
        self.script = self.director / 'scripts' / 'director_runtime.py'
        self.env = {**os.environ, 'PYTHONDONTWRITEBYTECODE': '1', 'PYTHONUTF8': '1',
                    'PYTHONSAFEPATH': '1', 'PATH': ''}
        # The working directory must never substitute an installed sibling module.
        (self.base / 'morphology.py').write_text("raise RuntimeError('wrong module')", encoding='utf-8')

    def tearDown(self):
        self.temp.cleanup()

    def run_cli(self, *args):
        result = subprocess.run([sys.executable, '-X', 'utf8', '-I', str(self.script), '--response-view', 'full', *map(str,args)],
                                cwd=self.base, env=self.env, capture_output=True, text=True, encoding='utf-8', timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        return json.loads(result.stdout)

    def shell(self, command):
        if os.name == 'nt':
            shell = Path(os.environ['SystemRoot']) / 'System32/WindowsPowerShell/v1.0/powershell.exe'
            args = [str(shell), '-NoProfile', '-NonInteractive', '-Command', command]
        else:
            args = ['/bin/sh', '-c', command]
        result = subprocess.run(args, cwd=self.base, env=self.env, capture_output=True,
                                text=True, encoding='utf-8', timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        return result

    def test_public_helpers_start_in_isolated_python(self):
        for name in ('director_runtime.py', 'read_input.py', 'primary_source.py', 'pdf_extract.py'):
            with self.subTest(script=name):
                result = subprocess.run([sys.executable, '-X', 'utf8', '-I', str(self.script.with_name(name)), '--help'],
                                        cwd=self.base, env=self.env, capture_output=True, timeout=20)
                self.assertEqual(result.returncode, 0, result.stderr)

    def test_init_writer_selfcheck_complete_and_recovery_use_working_python(self):
        request = self.base / 'request.md'
        request.write_text('Напиши короткую заметку. Не выдумывай факты.', encoding='utf-8')
        packet = self.run_cli('init', '--workspace', self.base, '--request', request,
                              '--run-id', 'portable-startup', '--route', 'note', '--prepare-first')
        directory = Path(packet['prompt_path']).parent
        brief = json.loads((directory / 'worker-brief.json').read_text(encoding='utf-8'))
        output = Path(packet['expected_output'])
        output.write_text('# Заголовок\n\nСохраняем факты и проверяем текст.', encoding='utf-8')
        check = json.loads(self.shell(brief['self_check_command']).stdout)
        self.assertEqual(check['body_metrics']['word_count'], 5)
        self.assertIn(sys.executable, brief['self_check_command'].replace("''", "'"))
        self.assertIn('report the actual error', brief['self_check_rule'])
        self.shell(brief['read_input_command'].replace(' PATH ', ' ' + self.quote(output) + ' '))
        host = 'claude_code' if (self.director.parent / '.claude-plugin/plugin.json').is_file() else 'codex'
        binding = packet['mark_spawned_commands'][host].replace('<RETURNED_AGENT_ID>', '/root/draft_a1')
        binding = binding.replace('<ACTUAL_RETURNED_AGENT_ID>', 'synthetic-claude-worker').replace('<running|completed>', 'completed')
        bound = json.loads(self.shell(binding).stdout)
        complete = json.loads(self.shell(bound['complete_command']).stdout)
        self.assertEqual(complete['completed']['artifact_type'], 'draft_content')
        # Use the actual run root returned by init rather than inferring any host worker status.
        state_path = next(self.base.rglob('state.json'))
        status = self.run_cli('status', '--run-root', state_path.parent)
        finish = status['nonready_finish_command'].replace('<ACTUAL_LIMITATION>', self.quote('Synthetic check: no independent review'))
        report = json.loads(self.shell(finish).stdout)
        self.assertEqual(report['task_status'], 'limited_or_blocked')
        self.assertNotEqual(report['stage_outcomes'][0]['quality_status'], 'accepted')

    @staticmethod
    def quote(path):
        text = str(path)
        if os.name == 'nt':
            return "'" + text.replace("'", "''") + "'"
        import shlex
        return shlex.quote(text)

    def test_native_asset_urls_remain_relative_on_windows(self):
        request = self.base / 'request.md'
        request.write_text('Сохрани исходный HTML и изображения.', encoding='utf-8')
        assets = self.base / 'assets'
        assets.mkdir()
        (assets / 'a.png').write_bytes(b'fixture-image-bytes')
        (assets / 'site.css').write_text('body { background: url(a.png); }', encoding='utf-8')
        baseline = self.base / 'baseline.html'
        baseline.write_text('<link rel="stylesheet" href="assets/site.css"><p>Текст</p><img src="assets/a.png">', encoding='utf-8')
        packet = self.run_cli('init', '--workspace', self.base, '--request', request,
                              '--run-id', 'portable-assets', '--operation', 'edit',
                              '--baseline', baseline, '--route', 'local-edit', '--prepare-first')
        brief = json.loads((Path(packet['prompt_path']).parent / 'worker-brief.json').read_text(encoding='utf-8'))
        ref = brief['input_artifacts']['baseline_content']
        copied = Path(ref['path']).parent
        self.assertEqual((copied / 'assets/a.png').read_bytes(), b'fixture-image-bytes')
        self.assertEqual((copied / 'assets/site.css').read_bytes(), (assets / 'site.css').read_bytes())

    def test_native_asset_traversal_still_rejects_encoded_windows_separators(self):
        request = self.base / 'request.md'
        request.write_text('Сохрани HTML.', encoding='utf-8')
        baseline = self.base / 'unsafe.html'
        for index, url in enumerate(('../outside.png', '..%5Coutside.png', '%2e%2e%2foutside.png')):
            with self.subTest(url=url):
                baseline.write_text('<img src="' + url + '">', encoding='utf-8')
                result = subprocess.run([sys.executable, '-X', 'utf8', '-I', str(self.script),
                                         'init', '--workspace', str(self.base), '--request', str(request),
                                         '--run-id', 'unsafe-assets-' + str(index), '--operation', 'edit',
                                         '--baseline', str(baseline)], cwd=self.base, env=self.env,
                                        capture_output=True, text=True, encoding='utf-8', timeout=20)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn('safe relative path', json.loads(result.stdout)['error'])

    def test_missing_bundled_module_cannot_initialize_or_claim_success(self):
        self.script.with_name('morphology.py').unlink()
        result = subprocess.run([sys.executable, '-X', 'utf8', '-I', str(self.script), '--help'], cwd=self.base,
                                env=self.env, capture_output=True, text=True, encoding='utf-8', timeout=20)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("No module named 'morphology'", result.stderr)
        self.assertFalse(list(self.base.rglob('state.json')))

    def test_entry_contract_requires_plugin_even_before_init(self):
        text = (self.director / 'references/director-contract.md').read_text(encoding='utf-8')
        self.assertIn('A startup error never authorizes a manual article', text)
        self.assertIn('no plugin run started', text)
        self.assertIn('not a missing pip dependency', text)

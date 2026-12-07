from __future__ import annotations

import hashlib
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
from source_adapters import content_asset_inventory, local_content_asset_paths


FIXTURES = Path(__file__).parent/'fixtures/native_delivery'


class NativeAssetInventoryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def write(self, name, text):
        path = self.root/name; path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8'); return path

    def inventory(self, path, kind='html'):
        return content_asset_inventory(path.read_text(encoding='utf-8'), kind, path)

    def test_fixture35_html_local_delivers_four_dependencies_without_rewriting_bytes(self):
        folder = self.root/'source'; shutil.copytree(FIXTURES/'html-local', folder)
        source = folder/'article.html'; before = {p.relative_to(folder): p.read_bytes() for p in folder.rglob('*') if p.is_file()}
        edited = source.read_text().replace('Согласование занимает один рабочий день.', 'Согласование занимает два рабочих дня.')
        inventory = content_asset_inventory(edited, 'html', source)
        expected = {'assets/style.css', 'assets/flow.svg', 'assets/flow-2x.svg', 'assets/background.svg'}
        self.assertEqual(set(inventory['local_paths']), expected)
        self.assertEqual(inventory['missing_local_paths'], [])
        self.assertEqual(inventory['remote_urls'], [])
        self.assertEqual(inventory['unread_stylesheets'], [])
        delivery = self.root/'delivery'; delivery.mkdir(); (delivery/'article.html').write_text(edited)
        for relative in inventory['local_paths']:
            target = delivery/relative; target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(folder/relative, target)
            self.assertEqual(target.read_bytes(), before[Path(relative)])
        self.assertEqual({p.relative_to(folder): p.read_bytes() for p in folder.rglob('*') if p.is_file()}, before)
        self.assertEqual((delivery/'article.html').read_bytes(), before[Path('article.html')].replace(
            'Согласование занимает один рабочий день.'.encode(), 'Согласование занимает два рабочих дня.'.encode()))

    def test_fixture35_remote_base_is_external_and_never_uses_the_local_decoy(self):
        source = FIXTURES/'html-remote-base/article.html'
        inventory = self.inventory(source)
        self.assertEqual(inventory['local_paths'], [])
        self.assertEqual(inventory['remote_urls'], ['https://static.example.invalid/manual/flow.svg'])
        self.assertEqual(inventory['missing_local_paths'], [])
        self.assertTrue((source.parent/'flow.svg').is_file())
        self.assertEqual(local_content_asset_paths(source.read_text(), 'html', source), [])

    def test_fixture35_missing_required_image_remains_declared_and_missing(self):
        source = FIXTURES/'html-missing-asset/article.html'; before = source.read_bytes()
        inventory = self.inventory(source)
        self.assertEqual(inventory['local_paths'], ['required-decision-tree.svg'])
        self.assertEqual(inventory['missing_local_paths'], ['required-decision-tree.svg'])
        self.assertEqual(inventory['remote_urls'], [])
        self.assertEqual(source.read_bytes(), before)
        self.assertFalse((source.parent/'required-decision-tree.svg').exists())

    def test_fixture35_reference_markdown_preserves_its_angle_path_and_native_format(self):
        source = FIXTURES/'markdown-reference/article.md'; before = source.read_bytes()
        inventory = self.inventory(source, 'markdown')
        self.assertEqual(inventory['local_paths'], ['assets/request flow.svg'])
        self.assertEqual(inventory['missing_local_paths'], [])
        self.assertEqual(inventory['remote_urls'], [])
        self.assertEqual(source.read_bytes(), before)

    def test_css_import_closure_uses_each_stylesheet_directory_and_stops_cycles(self):
        page = self.write('article.html', '<link rel="stylesheet" href="assets/main.css">')
        self.write('assets/main.css', '@import "nested/theme"; body{background:url(../images/bg.svg?v=1#tile)}')
        self.write('assets/nested/theme', '@import url("../main.css"); @font-face{src:url("../../fonts/f.woff2")} .x{background:url(../wide\\20 tile.svg)}')
        self.write('images/bg.svg', '<svg/>'); self.write('fonts/f.woff2', 'font'); self.write('assets/wide tile.svg', '<svg/>')
        expected = {'assets/main.css', 'assets/nested/theme', 'images/bg.svg', 'fonts/f.woff2', 'assets/wide tile.svg'}
        inventory = self.inventory(page)
        self.assertEqual(set(inventory['local_paths']), expected)
        self.assertEqual(len(inventory['local_paths']), len(expected))
        self.assertEqual(inventory['missing_local_paths'], [])
        self.assertEqual(inventory['unread_stylesheets'], [])

    def test_missing_css_resource_and_stylesheet_are_explicit(self):
        page = self.write('article.html', '<link rel=stylesheet href=assets/main.css><link rel=stylesheet href=missing.css>')
        self.write('assets/main.css', '.x{background:url(required.svg)} @import "absent.css";')
        inventory = self.inventory(page)
        self.assertEqual(set(inventory['missing_local_paths']), {'assets/required.svg', 'assets/absent.css', 'missing.css'})
        self.assertEqual(set(inventory['local_paths']), {'assets/main.css', 'assets/required.svg', 'assets/absent.css', 'missing.css'})

    def test_inline_css_source_srcset_and_preload_are_collected_without_selecting_viewport(self):
        page = self.write('article.html', '''<style>.x{background:url("inline.svg")}</style>
        <link rel=preload as=image imagesrcset="preload.svg 1x, preload2.svg 2x">
        <picture><source srcset="small.svg 400w, large.svg 1200w"><img src=fallback.svg srcset="fallback.svg 1x, hires.svg 2x"></picture>
        <div style="background-image: url('attribute.svg')"></div>''')
        expected = {'inline.svg', 'preload.svg', 'preload2.svg', 'small.svg', 'large.svg', 'fallback.svg', 'hires.svg', 'attribute.svg'}
        for relative in expected: self.write(relative, '<svg/>')
        inventory = self.inventory(page)
        self.assertEqual(set(inventory['local_paths']), expected)
        self.assertEqual(inventory['missing_local_paths'], [])

    def test_srcset_does_not_split_data_or_comma_url_into_fake_local_assets(self):
        page = self.write('article.html', '<img srcset="data:image/svg+xml,%3Csvg%3E 1x, local,comma.svg 2x, third.svg 3x">')
        self.write('local,comma.svg', '<svg/>'); self.write('third.svg', '<svg/>')
        inventory = self.inventory(page)
        self.assertEqual(inventory['local_paths'], ['local,comma.svg', 'third.svg'])
        self.assertEqual(inventory['remote_urls'], [])
        self.assertEqual(inventory['missing_local_paths'], [])

    def test_remote_base_applies_to_all_declarations_and_first_base_wins(self):
        native = '''<!-- <base href="local/"> --><base href="https://cdn.example.test/manual/"><base href="ignored/">
        <link rel=stylesheet href=theme.css><style>.x{background:url(bg.svg)}</style>
        <img src="one.svg" srcset="two.svg 2x, /three.svg 3x"><source srcset="//images.example.test/four.svg 1x">
        <div style="background:url(attribute.svg)"></div>'''
        page = self.write('article.html', native)
        inventory = self.inventory(page)
        self.assertEqual(inventory['local_paths'], [])
        self.assertEqual(set(inventory['remote_urls']), {
            'https://cdn.example.test/manual/theme.css', 'https://cdn.example.test/manual/bg.svg',
            'https://cdn.example.test/manual/one.svg', 'https://cdn.example.test/manual/two.svg',
            'https://cdn.example.test/three.svg', 'https://images.example.test/four.svg',
            'https://cdn.example.test/manual/attribute.svg'})
        self.assertEqual(inventory['unread_stylesheets'], [])
        empty_first = self.write('empty.html', '<base href=""><base href="https://cdn.example.test/"><img src=local.svg>')
        self.write('local.svg', '<svg/>')
        self.assertEqual(self.inventory(empty_first)['local_paths'], ['local.svg'])

    def test_relative_base_and_css_parent_paths_resolve_within_the_package(self):
        page = self.write('article.html', '<base href="assets/"><link rel=stylesheet href=css/main.css><img src=chart.svg>')
        self.write('assets/css/main.css', '.x{background:url(../background.svg)}')
        self.write('assets/chart.svg', '<svg/>'); self.write('assets/background.svg', '<svg/>')
        self.assertEqual(set(self.inventory(page)['local_paths']), {'assets/css/main.css', 'assets/chart.svg', 'assets/background.svg'})

    def test_html_comments_code_and_canonical_links_do_not_create_assets(self):
        page = self.write('article.html', '''<!-- <img src=comment.svg> -->
        <script>const example = '<img src="script-example.svg">';</script>
        <link rel=canonical href="canonical.html"><a href=other.html>Next</a>
        <style>/* url(comment.svg) */ .x::before{content:"url(string.svg)"} .x{background:url(real.svg)}</style>''')
        self.write('real.svg', '<svg/>')
        self.assertEqual(self.inventory(page)['local_paths'], ['real.svg'])

    def test_without_source_path_never_claims_external_css_was_inspected(self):
        inventory = content_asset_inventory('<link rel=stylesheet href=assets/theme.css>', 'html')
        self.assertFalse(inventory['local_files_checked'])
        self.assertEqual(inventory['unread_stylesheets'], ['assets/theme.css'])
        self.assertEqual(inventory['local_paths'], ['assets/theme.css'])
        json.dumps(inventory)  # Runtime can persist the complete observation.

    def test_parent_traversal_and_symlink_escape_are_rejected_without_following_them(self):
        page = self.write('article.html', '<img src="%2e%2e/outside.svg">')
        with self.assertRaisesRegex(ValueError, 'safe relative path'): self.inventory(page)
        outside = self.root.parent/(self.root.name+'-outside.svg'); outside.write_text('outside')
        try:
            self.write('article.html', '<img src="link.svg">'); (self.root/'link.svg').symlink_to(outside)
            with self.assertRaisesRegex(ValueError, 'escapes its source directory'): self.inventory(page)
        finally: outside.unlink()

    def test_scheme_relative_base_remains_remote_with_no_network_request(self):
        page = self.write('article.html', '<base href="//cdn.example.test/manual/"><img src=chart.svg>')
        inventory = self.inventory(page)
        self.assertEqual(inventory['local_paths'], [])
        self.assertEqual(inventory['remote_urls'], ['//cdn.example.test/manual/chart.svg'])




import test_director_runtime as runtime_fixtures
runtime = runtime_fixtures.runtime


class NativeAssetRuntimeTests(unittest.TestCase):
    setUp = runtime_fixtures.DirectorRuntimeTests.setUp
    tearDown = runtime_fixtures.DirectorRuntimeTests.tearDown
    cli = runtime_fixtures.DirectorRuntimeTests.cli

    def start_fixture(self, variant):
        original = FIXTURES/variant/('article.md' if variant == 'markdown-reference' else 'article.html')
        packet = self.cli('init', '--workspace', str(self.workspace), '--request', str(self.request),
            '--run-id', variant, '--baseline', str(original), '--route', 'local-edit', '--operation', 'edit', '--prepare-first')
        root = Path(packet['run_root'])
        baseline = runtime.latest_artifacts(runtime.load_state(root))['baseline_content']
        self.cli('mark-spawned', '--run-root', str(root), '--node', 'edit', '--agent-id', '/root/'+packet['spawn_agent_call']['arguments']['task_name'])
        output = Path(packet['expected_output'])
        edited = original.read_text().replace('Согласование занимает один рабочий день.', 'Согласование занимает два рабочих дня.').replace('Версия для внутреннего просмотра.', 'Версия для согласования.')
        output.write_text(edited, encoding='utf-8')
        for asset in baseline['assets']:
            destination = output.parent/asset['relative_path']; destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(asset['path'], destination)
        return original, root, baseline, output, edited

    def finish_fixture(self, root, decision='requested_deliverable_ready'):
        self.cli('complete', '--run-root', str(root), '--node', 'edit')
        self.cli('checkpoint', '--run-root', str(root), '--node', 'edit', '--director-decision', 'accept', '--reason', 'Exact requested fixture edit with preserved native bytes')
        artifact = runtime.load_state(root)['nodes']['edit']['artifact_ref']
        return self.cli('finish', '--run-root', str(root), '--final-artifact-type', artifact['artifact_type'], '--decision', decision)

    def test_cli_fixture35_html_and_markdown_preserve_all_assets_to_delivery(self):
        for variant, expected_count in [('html-local', 4), ('markdown-reference', 1)]:
            original, root, baseline, output, edited = self.start_fixture(variant)
            self.assertEqual(len(baseline['assets']), expected_count)
            report = self.finish_fixture(root)
            final = Path(report['final_artifact']['path'])
            self.assertEqual(final.read_bytes(), edited.encode())
            self.assertEqual(len(report['final_artifact']['assets']), expected_count)
            manifest = runtime.read_json(final.parent/'delivery-manifest.json')
            self.assertEqual(len(manifest['assets']), expected_count)
            for asset in manifest['assets']:
                delivered = final.parent/asset['relative_path']
                self.assertEqual(delivered.read_bytes(), (original.parent/asset['relative_path']).read_bytes())
                self.assertEqual(runtime.sha256_path(delivered), asset['sha256'])
            self.assertEqual(Path(baseline['path']).read_bytes(), original.read_bytes())
            self.assertEqual(report['publication_status'], 'not_assessed')

    def test_cli_fixture35_remote_base_is_retained_with_offline_limit(self):
        original, root, baseline, output, edited = self.start_fixture('html-remote-base')
        self.assertEqual(baseline['assets'], [])
        self.assertEqual(baseline['asset_dependencies']['remote_urls'], ['https://static.example.invalid/manual/flow.svg'])
        report = self.finish_fixture(root, 'requested_deliverable_ready_with_limits')
        final = Path(report['final_artifact']['path']); manifest = runtime.read_json(final.parent/'delivery-manifest.json')
        self.assertEqual(final.read_text(), edited)
        self.assertFalse((final.parent/'flow.svg').exists())
        self.assertEqual(manifest['assets'], [])
        self.assertIn('offline completeness is not claimed', json.dumps(report))
        self.assertIn('https://static.example.invalid/manual/flow.svg', json.dumps(manifest))

    def test_cli_fixture35_missing_asset_persists_bound_candidate_but_cannot_claim_ready(self):
        original, root, baseline, output, edited = self.start_fixture('html-missing-asset')
        before = original.read_bytes()
        bound_agent = runtime.load_state(root)['invocations'][0]['agent_id']
        self.assertEqual(baseline['asset_dependencies']['missing_local_paths'], ['required-decision-tree.svg'])
        self.cli('complete', '--run-root', str(root), '--node', 'edit')
        state = runtime.load_state(root)
        node = state['nodes']['edit']; artifact = node['artifact_ref']
        self.assertEqual(node['status'], 'pass')
        self.assertEqual(state['invocations'][0]['status'], 'pass')
        self.assertEqual(state['invocations'][0]['agent_id'], bound_agent)
        self.assertEqual(artifact['artifact_type'], 'html_content')
        self.assertEqual(artifact['producer'], 'edit')
        self.assertEqual(Path(artifact['path']).read_bytes(), edited.encode())
        self.assertEqual(artifact['asset_dependencies']['missing_local_paths'], ['required-decision-tree.svg'])
        issue_id = 'checkpoint-edit-native-dependencies'
        finding = next(row for row in node['checkpoint_preview']['findings'] if row['id'] == issue_id)
        self.assertEqual(finding['severity'], 'major')
        self.cli('checkpoint', '--run-root', str(root), '--node', 'edit',
                 '--director-decision', 'accept_with_limits', '--reason', 'Adversarial acceptance cannot hide a missing asset')
        self.assertEqual(runtime.load_state(root)['issues'][issue_id]['severity'], 'major')
        for disposition in ('resolve', 'downgrade_minor', 'downgrade_note'):
            self.cli('issue-decision', '--run-root', str(root), '--issue', issue_id,
                     '--decision', disposition, '--reason', 'Regression attempts to bypass the physical dependency guard')
            for decision in ('publication_ready', 'publication_ready_with_limits',
                             'requested_deliverable_ready', 'requested_deliverable_ready_with_limits'):
                with self.subTest(disposition=disposition, decision=decision):
                    rejected = self.cli('finish', '--run-root', str(root), '--final-artifact-type', 'html_content',
                                        '--decision', decision, expected=2)
                    self.assertIn('missing or unreadable local dependencies', rejected['error'])
                    self.assertIn('required-decision-tree.svg', rejected['error'])
        self.assertFalse((root/'outputs/final.html').exists())
        self.cli('checkpoint', '--run-root', str(root), '--node', 'edit', '--director-decision', 'block',
                 '--reason', 'The supplied mandatory asset is unavailable; preserve the actual partial result')
        report = self.cli('finish', '--run-root', str(root), '--final-artifact-type', 'html_content',
                          '--decision', 'best_effort_not_ready')
        final = Path(report['final_artifact']['path'])
        manifest = runtime.read_json(final.parent/'delivery-manifest.json')
        self.assertEqual(final.read_bytes(), edited.encode())
        self.assertEqual(manifest['asset_dependencies']['missing_local_paths'], ['required-decision-tree.svg'])
        self.assertEqual(manifest['assets'], [])
        self.assertTrue(manifest['limitations'])
        self.assertEqual(report['decision'], 'best_effort_not_ready')
        self.assertEqual(report['task_status'], 'limited_or_blocked')
        self.assertEqual(report['publication_status'], 'not_assessed')
        self.assertEqual(runtime.load_state(root)['status'], 'done')
        self.assertEqual(runtime.load_state(root)['invocations'][0]['agent_id'], bound_agent)
        self.assertEqual(original.read_bytes(), before)
        self.assertIn('required-decision-tree.svg', output.read_text())
        self.assertFalse((output.parent/'required-decision-tree.svg').exists())
        self.assertFalse((final.parent/'required-decision-tree.svg').exists())

    def test_new_missing_asset_preserves_existing_assets_and_still_rejects_sha_changes(self):
        original, root, baseline, output, edited = self.start_fixture('html-local')
        self.assertEqual(baseline['asset_dependencies']['missing_local_paths'], [])
        (output.parent/'assets/flow.svg').unlink()
        self.cli('complete', '--run-root', str(root), '--node', 'edit')
        artifact = runtime.load_state(root)['nodes']['edit']['artifact_ref']
        self.assertEqual(artifact['asset_dependencies']['missing_local_paths'], ['assets/flow.svg'])
        self.assertEqual(len(artifact['assets']), 3)
        self.cli('checkpoint', '--run-root', str(root), '--node', 'edit', '--director-decision', 'block',
                 '--reason', 'A formerly available asset was lost; preserve only a non-ready candidate')
        issue = runtime.load_state(root)['issues']['checkpoint-edit-native-dependencies']
        self.assertEqual(issue['severity'], 'major')
        self.assertEqual(issue['evidence']['missing_local_paths'], ['assets/flow.svg'])
        stored_asset = Path(artifact['assets'][0]['path']); expected = stored_asset.read_bytes()
        stored_asset.write_bytes(expected + b'changed')
        rejected = self.cli('finish', '--run-root', str(root), '--final-artifact-type', 'html_content',
                            '--decision', 'best_effort_not_ready', expected=2)
        self.assertIn('registered artifact integrity mismatch', rejected['error'])
        stored_asset.write_bytes(expected)
        report = self.cli('finish', '--run-root', str(root), '--final-artifact-type', 'html_content',
                          '--decision', 'best_effort_not_ready')
        final = Path(report['final_artifact']['path']); manifest = runtime.read_json(final.parent/'delivery-manifest.json')
        self.assertEqual(final.read_bytes(), edited.encode())
        self.assertEqual(manifest['asset_dependencies']['missing_local_paths'], ['assets/flow.svg'])
        self.assertEqual(len(manifest['assets']), 3)
        for asset in manifest['assets']:
            delivered = final.parent/asset['relative_path']
            self.assertEqual(runtime.sha256_path(delivered), asset['sha256'])
            self.assertEqual(delivered.read_bytes(), (original.parent/asset['relative_path']).read_bytes())
        self.assertFalse((final.parent/'assets/flow.svg').exists())

    def test_unreadable_css_stays_rejected_but_missing_css_can_be_saved_blocked(self):
        _, root, _, output, edited = self.start_fixture('html-local')
        (output.parent/'assets/style.css').write_bytes(b'\xff')
        rejected = self.cli('complete', '--run-root', str(root), '--node', 'edit', expected=2)
        self.assertIn('Cannot read local stylesheet', rejected['error'])
        self.assertEqual(runtime.load_state(root)['nodes']['edit']['status'], 'running')
        self.assertIsNone(runtime.load_state(root)['nodes']['edit']['artifact_ref'])
        (output.parent/'assets/style.css').unlink()
        self.cli('complete', '--run-root', str(root), '--node', 'edit')
        artifact = runtime.load_state(root)['nodes']['edit']['artifact_ref']
        self.assertEqual(artifact['asset_dependencies']['missing_local_paths'], ['assets/style.css'])
        self.cli('checkpoint', '--run-root', str(root), '--node', 'edit', '--director-decision', 'accept',
                 '--reason', 'Adversarial acceptance of a missing stylesheet')
        self.cli('issue-decision', '--run-root', str(root), '--issue', 'checkpoint-edit-native-dependencies',
                 '--decision', 'resolve', '--reason', 'Regression attempts to waive the observed missing stylesheet')
        rejected = self.cli('finish', '--run-root', str(root), '--final-artifact-type', 'html_content',
                            '--decision', 'requested_deliverable_ready_with_limits', expected=2)
        self.assertIn('missing or unreadable local dependencies', rejected['error'])
        self.assertIn('assets/style.css', rejected['error'])
        report = self.cli('finish', '--run-root', str(root), '--final-artifact-type', 'html_content',
                          '--decision', 'blocked_by_missing_input')
        final = Path(report['final_artifact']['path']); manifest = runtime.read_json(final.parent/'delivery-manifest.json')
        self.assertEqual(final.read_bytes(), edited.encode())
        self.assertFalse((final.parent/'assets/style.css').exists())
        self.assertEqual(manifest['asset_dependencies']['missing_local_paths'], ['assets/style.css'])
        self.assertEqual(runtime.load_state(root)['status'], 'blocked')

    def test_cli_import_native_html_snapshots_css_and_srcset_closure(self):
        root = self.cli('init', '--workspace', str(self.workspace), '--request', str(self.request), '--run-id', 'import-assets')['run_root']
        original = FIXTURES/'html-local/article.html'
        response = self.cli('import-artifact', '--run-root', root, '--artifact-type', 'html_content', '--path', str(original), '--reason', 'User-approved native fixture')
        artifact = response['imported']
        self.assertEqual(len(artifact['assets']), 4)
        self.assertEqual(Path(artifact['path']).read_bytes(), original.read_bytes())
        for asset in artifact['assets']:
            self.assertEqual(Path(asset['path']).read_bytes(), (original.parent/asset['relative_path']).read_bytes())


if __name__ == '__main__': unittest.main()

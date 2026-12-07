"""Synthetic CLI review records only; no model calls or claimed host evidence."""
from __future__ import annotations

import json
from pathlib import Path
import unittest

import test_companion_delivery as fixtures

runtime = fixtures.runtime
helpers = fixtures.CompanionDeliveryTests


class ReviewAssetContractTests(unittest.TestCase):
    setUp = helpers.setUp
    tearDown = helpers.tearDown
    cli = helpers.cli
    scorecard_path = helpers.scorecard_path
    note = helpers.note
    start = helpers.start
    prepare = helpers.prepare
    write_output = helpers.write_output
    complete = helpers.complete
    review_value = helpers.review_value

    def ready_review(self, second_asset=False):
        root = self.start()
        packet, _ = self.prepare(root, 'write')
        output = self.write_output(packet, self.note(), '# Source\nSynthetic supplied evidence.')
        if second_asset:
            (output.parent/'appendix.md').write_text('A separate synthetic appendix.')
            (output.parent/'delivery-files.json').write_text(json.dumps({'schema_version': 1, 'files': ['sources.md', 'appendix.md']}))
        self.complete(root, 'write')
        packet, brief = self.prepare(root, 'review')
        return root, packet, brief

    def finish(self, root):
        return self.cli('finish', '--run-root', str(root), '--final-artifact-type', 'draft_content',
                        '--decision', 'publication_ready', '--scorecard', str(self.scorecard_path('publication_ready')))

    def test_valid_map_normalizes_only_shape_with_receipt_and_preserves_raw_review(self):
        root, packet, brief = self.ready_review()
        asset = brief['selected_content']['assets'][0]
        value = self.review_value(brief, hashes={asset['relative_path']: asset['sha256']})
        output = self.write_output(packet, json.dumps(value)); before = output.read_bytes()
        result, _ = self.complete(root, 'review')
        self.assertFalse(any(row['id'].endswith('unreviewed-assets') for row in result['checkpoint_observation']['findings']))
        stored = runtime.latest_artifacts(runtime.load_state(root))['quality_review']
        canonical = json.loads(Path(stored['path']).read_text())
        self.assertEqual(canonical, {**value, 'reviewed_asset_sha256s': [asset['sha256']]})
        receipt = next(row for row in stored['normalizations'] if row['field'] == 'reviewed_asset_sha256s')
        self.assertEqual(receipt['raw'], value['reviewed_asset_sha256s'])
        self.assertEqual(receipt['canonical'], [asset['sha256']])
        self.assertEqual(output.read_bytes(), before)
        report = self.finish(root)
        self.assertEqual(report['decision'], 'publication_ready')
        self.assertEqual(len(runtime.load_state(root)['invocations']), 2)

    def test_valid_array_is_unchanged_and_needs_no_shape_receipt(self):
        root, packet, brief = self.ready_review()
        value = self.review_value(brief)
        self.write_output(packet, json.dumps(value))
        self.complete(root, 'review')
        stored = runtime.latest_artifacts(runtime.load_state(root))['quality_review']
        self.assertEqual(json.loads(Path(stored['path']).read_text()), value)
        self.assertFalse(any(row['field'] == 'reviewed_asset_sha256s' for row in stored.get('normalizations', [])))
        self.finish(root)

    def test_malformed_unknown_and_wrong_bindings_reject_before_registration_then_reuse_same_slot(self):
        root, packet, brief = self.ready_review()
        asset = brief['selected_content']['assets'][0]
        before = (root/'state.json').read_bytes()
        invalid = [None, asset['sha256'], [123], ['bad'], ['f'*64],
                   {'unknown.md': asset['sha256']}, {asset['relative_path']: 'f'*64},
                   {asset['relative_path']: {'sha256': asset['sha256']}}]
        for hashes in invalid:
            with self.subTest(hashes=hashes):
                value = self.review_value(brief); value['reviewed_asset_sha256s'] = hashes
                output = self.write_output(packet, json.dumps(value)); raw = output.read_bytes()
                failed = self.cli('complete', '--run-root', str(root), '--node', 'review', expected=2)
                self.assertIn('reviewed_asset_sha256s', failed['error'])
                self.assertIn('existing output slot', failed['error'])
                self.assertEqual((root/'state.json').read_bytes(), before)
                self.assertEqual(output.read_bytes(), raw)
                self.assertNotIn('quality_review', runtime.latest_artifacts(runtime.load_state(root)))
        self.write_output(packet, json.dumps(self.review_value(brief)))
        self.complete(root, 'review')
        self.assertEqual(len(runtime.load_state(root)['nodes']['review']['attempts']), 1)
        self.finish(root)

    def check_incomplete_coverage(self, missing):
        root, packet, brief = self.ready_review(second_asset=True)
        assets = brief['selected_content']['assets']
        value = self.review_value(brief, hashes=[assets[0]['sha256']])
        if missing:
            value.pop('reviewed_asset_sha256s')
        self.write_output(packet, json.dumps(value))
        result, _ = self.complete(root, 'review', decision='repair')
        finding = next(row for row in result['checkpoint_observation']['findings'] if row['id'].endswith('unreviewed-assets'))
        self.assertEqual(finding['severity'], 'major')
        expected = {row['sha256'] for row in assets} if missing else {assets[1]['sha256']}
        self.assertEqual(set(finding['evidence']), expected)
        blocked = self.cli('finish', '--run-root', str(root), '--final-artifact-type', 'draft_content',
                           '--decision', 'publication_ready', '--scorecard', str(self.scorecard_path('publication_ready')), expected=2)
        self.assertIn('ready decision', blocked['error'])
        self.assertFalse((root/'outputs/final.md').exists())

    def test_missing_hashes_still_have_major_unreviewed_assets(self):
        self.check_incomplete_coverage(True)

    def test_incomplete_hashes_still_have_major_unreviewed_assets(self):
        self.check_incomplete_coverage(False)

    def test_legacy_map_recheckpoint_and_finish_preserve_registered_bytes_without_invocation(self):
        root, packet, brief = self.ready_review()
        assets = brief['selected_content']['assets']
        value = self.review_value(brief, hashes={row['relative_path']: row['sha256'] for row in assets})
        output = self.write_output(packet, json.dumps(value))
        self.complete(root, 'review')
        # Assemble a historical, correctly hashed UNIT fixture as old complete stored it.
        # This never changes a live RunPack or manufactures model/host provenance.
        state = runtime.load_state(root)
        stored = runtime.latest_artifacts(state)['quality_review']
        path = Path(stored['path']); path.write_bytes(output.read_bytes())
        digest = runtime.sha256_path(path)
        def legacy_binding(obj):
            if isinstance(obj, dict):
                if obj.get('path') == str(path):
                    obj['sha256'] = digest; obj['size_bytes'] = path.stat().st_size
                    obj.pop('normalizations', None)
                for child in obj.values(): legacy_binding(child)
            elif isinstance(obj, list):
                for child in obj: legacy_binding(child)
        legacy_binding(state)
        # Reproduce the old cached false finding with the SAME registered artifact SHA.
        # No checker identity existed before the fix; it must not survive an upgrade.
        state['nodes']['review']['checkpoint_preview'] = {
            'artifact_sha256': digest,
            'findings': [{'id': 'checkpoint-review-unreviewed-assets', 'severity': 'major',
                          'evidence': [assets[0]['sha256']], 'repair_scope': 'Old false finding',
                          'acceptance_criterion': 'Exact asset evidence'}],
            'metrics': {'review_verdict': 'pass'},
        }
        runtime.save_state(root, state)
        before = path.read_bytes(); invocations = len(state['invocations'])
        checkpoint = self.cli('checkpoint', '--run-root', str(root), '--node', 'review',
                              '--director-decision', 'accept', '--reason', 'Read existing exact legacy asset evidence.')
        self.assertEqual(checkpoint['checkpoint']['scanner_status'], 'clear')
        self.assertFalse(checkpoint['checkpoint']['preview_reused'])
        updated = runtime.load_state(root)
        self.assertEqual(updated['nodes']['review']['checkpoint_preview']['checker_sha256'],
                         runtime.checker_fingerprint())
        repeated = self.cli('checkpoint', '--run-root', str(root), '--node', 'review',
                            '--director-decision', 'accept', '--reason', 'Unchanged checker and artifact.')
        self.assertTrue(repeated['checkpoint']['preview_reused'])
        self.finish(root)
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(runtime.sha256_path(path), digest)
        self.assertEqual(len(runtime.load_state(root)['invocations']), invocations)


del helpers  # Do not collect the borrowed fixture TestCase as a second test suite.

if __name__ == '__main__': unittest.main()

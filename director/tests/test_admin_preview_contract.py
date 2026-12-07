"""Keep factual configuration previews distinct from profile training intake."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


PLUGIN = Path(__file__).resolve().parents[2]
OWNER = PLUGIN / 'skills/content-system-router'
SYSTEM = PLUGIN / 'core/system' if (PLUGIN / 'core/system').is_dir() else OWNER / 'references/system'
CLI = PLUGIN / 'scripts/super_uk_content_cli.py' if (PLUGIN / 'scripts/super_uk_content_cli.py').is_file() else OWNER / 'scripts/super_uk_content_cli.py'


class AdminPreviewContractTests(unittest.TestCase):
    def test_business_fact_preview_persists_canonical_proposal_without_activation(self):
        with tempfile.TemporaryDirectory(prefix='admin preview ') as directory:
            root = Path(directory)
            profile = root / 'business-profile.json'
            baseline = {'schema_version': 1, 'profile_version': 2,
                        'products_and_services': ['Ремонт мебели']}
            profile.write_text(json.dumps(baseline, ensure_ascii=False), encoding='utf-8')
            source = root / 'owner-fact.txt'
            source.write_text('После ремонта выдают памятку по уходу.', encoding='utf-8')
            review = root / 'review.txt'
            review.write_text('Synthetic review fixture; no actual host execution claimed.', encoding='utf-8')
            context = {'summary': 'Добавить только предоставленный факт.',
                       'source_reference': {'path': str(source), 'sha256': hashlib.sha256(source.read_bytes()).hexdigest()},
                       'independent_review_reference': {'path': str(review), 'sha256': hashlib.sha256(review.read_bytes()).hexdigest()}}
            preview = root / 'behavior-preview.json'
            preview.write_text(json.dumps(context, ensure_ascii=False), encoding='utf-8')
            proposal_path = root / 'proposal.json'
            before = profile.read_bytes()
            result = subprocess.run([sys.executable, str(CLI), 'change-preview',
                '--profile', str(profile), '--target-file', 'business-profile.yaml',
                '--field', 'products_and_services', '--new-value',
                json.dumps(baseline['products_and_services'] + ['Памятка по уходу'], ensure_ascii=False),
                '--behavior-preview', str(preview), '--output', str(proposal_path)],
                cwd=root, capture_output=True, text=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stderr)
            proposal = json.loads(proposal_path.read_text(encoding='utf-8'))
            self.assertEqual((proposal['field_class'], proposal['training_scope'], proposal['status']),
                             ('configurable', None, 'awaiting_consent'))
            self.assertEqual(proposal['old_value'], baseline['products_and_services'])
            self.assertEqual(proposal['new_value'], ['Ремонт мебели', 'Памятка по уходу'])
            self.assertEqual(proposal['behavior_preview'], context)
            self.assertRegex(proposal['proposal_sha256'], r'^[a-f0-9]{64}$')
            self.assertRegex(proposal['target_profile_sha256'], r'^[a-f0-9]{64}$')
            self.assertEqual(profile.read_bytes(), before)
            self.assertNotIn('review_orchestration', proposal)
            self.assertFalse((root / '.seomeat-director').exists())

    def test_admin_and_training_instructions_keep_configuration_out_of_training(self):
        director = (PLUGIN / 'director/references/director-contract.md').read_text(encoding='utf-8')
        admin = director.split("Route by the field's canonical policy class:", 1)[1].split('Every administrative delegation', 1)[0]
        configurable, trainable = admin.split('- Only `project_trainable`', 1)
        self.assertIn('`configurable`', configurable)
        self.assertIn('`content-change-management`', configurable)
        self.assertIn('`change-preview --output PROPOSAL`', configurable)
        self.assertNotIn('`project-learning-prepare`', configurable)
        self.assertIn('`project-learning-prepare`', trainable)
        self.assertIn('`review_orchestration`', trainable)
        self.assertIn('project-learning-review-submit', trainable)
        self.assertIn('does not verify those external references', configurable)
        self.assertIn('Neither preview nor a passing review supplies activation consent', trainable)
        self.assertIn('never write the active profile directly', trainable)
        entry = (SYSTEM / 'skills/content-training/instructions.md').read_text(encoding='utf-8')
        self.assertIn('`profile-training.md`', entry)
        self.assertNotIn('1. Train one implemented scope', entry)
        training = (SYSTEM / 'skills/content-training/profile-training.md').read_text(encoding='utf-8')
        boundary = training.split('1. Train one implemented scope', 1)[1].split('2. Apply default deny', 1)[0]
        self.assertIn('../content-change-management/instructions.md', boundary)
        self.assertIn('`change-preview --output PROPOSAL`', boundary)
        self.assertIn('does not supply activation consent', boundary)
        self.assertIn('Reserve the learning intake', boundary)


if __name__ == '__main__':
    unittest.main()

from copy import deepcopy
import json
import os
from pathlib import Path
import tempfile
import unittest

SKILL_ROOT = Path(__file__).resolve().parents[3]
os.environ.setdefault('SUPER_UK_SYSTEM_ROOT', str(SKILL_ROOT/'references/system'))

from jsonschema import Draft202012Validator
from super_uk_content.learning import classify_project_field, preview_project_correction, apply_project_correction
from super_uk_content.project_pack import init_project, verify_project_manifest
from super_uk_content.research import default_research_profile, validate_research_profile
from super_uk_content.utils import read_data


class PdfSourceChoiceTests(unittest.TestCase):
    def test_defaults_legacy_profiles_and_invalid_implicit_permission(self):
        schema=json.loads((SKILL_ROOT/'references/system/schemas/research-profile.schema.json').read_text())
        validator=Draft202012Validator(schema)
        profile=default_research_profile()
        self.assertEqual(profile['pdf_sources'], {'mode':'ask','selection_status':'default'})
        self.assertFalse(validate_research_profile(profile))
        self.assertFalse(list(validator.iter_errors(profile)))
        legacy=deepcopy(profile);del legacy['pdf_sources']
        self.assertFalse(validate_research_profile(legacy))
        self.assertFalse(list(validator.iter_errors(legacy)))
        for choice in ({'mode':'allow','selection_status':'default'},
                       {'mode':'skip','selection_status':'inferred'},
                       {'mode':'allow','selection_status':'explicit_user_choice','ocr':True}):
            candidate=deepcopy(profile);candidate['pdf_sources']=choice
            self.assertTrue(validate_research_profile(candidate))
            self.assertTrue(list(validator.iter_errors(candidate)))

    def test_explicit_pdf_answer_is_applied_and_persisted_as_configuration(self):
        target='profiles/research/default.yaml'
        for field in ('pdf_sources','pdf_sources.mode','pdf_sources.selection_status'):
            rule=classify_project_field(target,field)
            self.assertEqual(rule['field_class'],'configurable')
            self.assertIsNone(rule['training_scope'])
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);init_project(root,'PDF choice project')
            path=root/'project-pack'/target
            for mode in ('allow','skip'):
                choice={'mode':mode,'selection_status':'explicit_user_choice'}
                proposal=preview_project_correction(read_data(path),target,'pdf_sources',choice,
                    {'example':'Read only needed PDF pages' if mode=='allow' else 'Use HTML and disclose PDF-only gaps'})
                self.assertEqual(proposal['field_class'],'configurable')
                apply_project_correction(root,proposal,True,'none',consent_actor='user',
                    consent_at='2026-09-10T15:00:00+03:00',consent_receipt='test-explicit-pdf-'+mode)
                self.assertEqual(read_data(path)['pdf_sources'],choice)
            verification=verify_project_manifest(root)
            self.assertFalse(verification.get('blockers',[]),verification)

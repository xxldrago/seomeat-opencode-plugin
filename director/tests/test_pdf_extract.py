from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from pdf_extract import extract_pdf, selected_pages
from context_views import pdf_source_policy


def sample_pdf(texts=('First page fact.', 'Second page exception.')):
    """A tiny independent PDF fixture with explicit page text streams."""
    objects = [b'<< /Type /Catalog /Pages 2 0 R >>', b'']
    kids = []
    for text in texts:
        page_id = len(objects) + 1
        kids.append(f'{page_id} 0 R')
        stream = f'BT /F1 12 Tf 50 700 Td ({text}) Tj ET'.encode()
        objects.append(f'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> >> >> /Contents {page_id+1} 0 R >>'.encode())
        objects.append(f'<< /Length {len(stream)} >>\nstream\n'.encode() + stream + b'\nendstream')
    objects[1] = f'<< /Type /Pages /Count {len(texts)} /Kids [{" ".join(kids)}] >>'.encode()
    raw, offsets = b'%PDF-1.4\n', [0]
    for index, obj in enumerate(objects, 1):
        offsets.append(len(raw)); raw += f'{index} 0 obj\n'.encode() + obj + b'\nendobj\n'
    xref = len(raw)
    raw += f'xref\n0 {len(offsets)}\n0000000000 65535 f \n'.encode()
    raw += b''.join(f'{offset:010d} 00000 n \n'.encode() for offset in offsets[1:])
    return raw + f'trailer << /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n'.encode()


class PdfExtractTests(unittest.TestCase):
    def test_selected_page_is_hash_bound_and_does_not_read_unselected_text(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); source = root/'source.pdf'; source.write_bytes(sample_pdf())
            digest = hashlib.sha256(source.read_bytes()).hexdigest()
            result = extract_pdf(source, root/'reading', pages='2', expected_sha256=digest)
            self.assertEqual(result['status'], 'extracted', result)
            self.assertEqual(result['selected_pages'], [2])
            self.assertEqual(result['extraction']['page_count'], 2)
            text = Path(result['readable_body']['path']).read_text()
            self.assertIn('PDF page 2', text)
            self.assertIn('Second page exception.', text)
            self.assertNotIn('First page fact.', text)
            self.assertEqual(hashlib.sha256(source.read_bytes()).hexdigest(), digest)
            self.assertNotIn('Second page exception.', json.dumps(result))
            with self.assertRaises(FileExistsError):
                extract_pdf(source, root/'reading', pages='1', expected_sha256=digest)
            with self.assertRaisesRegex(ValueError, 'hash_mismatch'):
                extract_pdf(source, root/'changed', expected_sha256='0'*64)

    def test_page_bounds_empty_scan_and_malformed_pdf_remain_unverified(self):
        for pages in ('0', '1-11', '2-1', '1;rm', '1,2,3,4,5,6,7,8,9,10,11'):
            with self.assertRaises(ValueError): selected_pages(pages)
        self.assertEqual(selected_pages('2,1-3'), [1, 2, 3])
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name, raw in [('empty', sample_pdf(('',))), ('bad', b'%PDF-1.4\nbroken')]:
                source=root/(name+'.pdf'); source.write_bytes(raw)
                result=extract_pdf(source,root/name,expected_sha256=hashlib.sha256(raw).hexdigest())
                self.assertEqual(result['status'],'unverified')
                self.assertNotIn('readable_body',result)
                self.assertTrue(result['errors'])

    def test_explicit_pdf_choice_survives_compact_project_context(self):
        self.assertEqual(pdf_source_policy({})['mode'], 'ask')
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'context.json'
            for mode in ('allow','skip'):
                p.write_text(json.dumps({'pdf_sources': {'mode': mode, 'selection_status':'explicit_user_choice'}}))
                self.assertEqual(pdf_source_policy({'project_context':{'path':str(p)}})['mode'],mode)
            p.write_text(json.dumps({'pdf_sources':{'mode':'allow','selection_status':'default'}}))
            self.assertEqual(pdf_source_policy({'project_context':{'path':str(p)}})['mode'],'ask')

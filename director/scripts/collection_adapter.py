"""Thin Director adapter to the existing full-pair series checks."""
from __future__ import annotations

import hashlib
import json
import re
import zipfile
from pathlib import Path
from source_adapters import legacy_module
from publication_surface import extract_surface, surface_markdown


def prepare_plan(value):
    series = legacy_module('series')
    value = json.loads(json.dumps(value))
    value.setdefault('approved_structure_sha256', series.shared_structure_sha256(value))
    value.setdefault('approved_structure_approval_sha256', series.shared_structure_approval_sha256(value))
    structure = series.verify_series_structure(value)
    blockers = sorted(set(structure['blockers'] + series.validate_series_pack(value)))
    if blockers: raise ValueError('Invalid collection plan: ' + ', '.join(blockers))
    return {'artifact_type': 'collection_plan', 'schema_version': 1, 'summary': 'Shared structure and member scopes checked.',
            'series_pack': value, 'structure_report': structure}


def prepare_members(plan, members):
    series = legacy_module('series')
    pack = json.loads(json.dumps(plan['series_pack']))
    rows, contents = [], {}
    expected = {item['id'] for item in pack['items']}
    if set(members) != expected: raise ValueError('Member IDs must match the approved collection plan')
    for item in pack['items']:
        run_root = Path(members[item['id']]).resolve()
        state = json.loads((run_root/'state.json').read_text(encoding='utf-8'))
        report = json.loads(Path(state['final_report']).read_text(encoding='utf-8'))
        if state['status'] != 'done' or report['decision'] not in {'requested_deliverable_ready', 'requested_deliverable_ready_with_limits', 'publication_ready', 'publication_ready_with_limits'}:
            raise ValueError('Member has no accepted final result: ' + item['id'])
        artifact = dict(report['final_artifact'])
        if artifact.get('artifact_type') not in {'draft_content', 'edited_content', 'html_content'}:
            raise ValueError('Member final result is not native prose: ' + item['id'])
        path = Path(artifact['path'])
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != artifact['sha256']:
            raise ValueError('Member final hash mismatch: ' + item['id'])
        manifest = path.parent/'delivery-manifest.json'
        assets = artifact.get('assets') or (json.loads(manifest.read_text()).get('assets', []) if manifest.is_file() else [])
        artifact['assets'] = []
        for asset in assets:
            relative = Path(asset['relative_path'])
            if relative.is_absolute() or '..' in relative.parts:
                raise ValueError('Unsafe member asset path')
            native = (path.parent/relative).resolve()
            if path.parent.resolve() not in native.parents or not native.is_file() or hashlib.sha256(native.read_bytes()).hexdigest() != asset['sha256']:
                raise ValueError('Member asset missing or changed: ' + item['id'])
            artifact['assets'].append({**asset, 'path': str(native)})
        # Preserve native bytes for delivery; use explicit prose projection for pair analysis.
        text = data.decode('utf-8')
        contents[item['id']] = surface_markdown(extract_surface(text))
        item['producer_run_id'] = str(run_root)
        rows.append({'id': item['id'], 'run_root': str(run_root), 'artifact': artifact,
                     'report_path': str(Path(state['final_report']).resolve()), 'native_text': text})
    matrix = series.verify_content_series(pack, contents)
    return {'artifact_type': 'collection_candidate', 'schema_version': 1,
            'summary': f'{len(rows)} accepted member results and one full-pair review matrix.',
            'series_pack': pack, 'structure_report': plan['structure_report'],
            'members': rows, 'contents': contents, 'pair_matrix': matrix}


def verify_review(candidate, review, agent_id):
    series = legacy_module('series')
    if review.get('checker_run_id') != agent_id:
        raise ValueError('Collection checker_run_id must equal the returned bound host identity')
    if review.get('pair_matrix_sha256') != candidate['pair_matrix']['report_sha256']:
        raise ValueError('Collection review is stale for the full pair matrix')
    member_quality = review.get('member_quality', {})
    if not isinstance(member_quality, dict) or any(not isinstance(row, dict) for row in member_quality.values()):
        raise ValueError('Collection member_quality must be an object keyed by member ID, with an object for each member')
    for member in candidate['members']:
        assets = member['artifact'].get('assets', [])
        seen = set(member_quality.get(member['id'], {}).get('reviewed_asset_sha256s', []))
        for asset in assets:
            if hashlib.sha256(Path(asset['path']).read_bytes()).hexdigest() != asset['sha256']:
                raise ValueError('Collection asset changed after registration: ' + member['id'])
            if asset['sha256'] not in seen:
                raise ValueError('Collection review omitted a member asset: ' + member['id'])
    return series.verify_content_series(candidate['series_pack'], candidate['contents'], independent_review=review)


def delivery_view(candidate, verified_review, input_sha256):
    result = json.loads(json.dumps(candidate))
    result['review_input_binding'] = {'candidate_sha256': input_sha256,
                                     'pair_matrix_sha256': candidate['pair_matrix']['report_sha256']}
    result['pair_matrix'] = verified_review
    return result


def write_bundle(candidate, manifest_path, review_path, destination):
    """Package actual members and evidence, including an unreviewed partial result."""
    temporary = destination.with_suffix('.tmp'); index = {}
    with zipfile.ZipFile(temporary, 'w', zipfile.ZIP_DEFLATED) as archive:
        names = set()
        for member in candidate['members']:
            item_id = member['id']
            if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]*', item_id): raise ValueError('Unsafe member ID')
            assets = member['artifact'].get('assets', [])
            prefix = 'members/' + item_id + '/' if assets else ''
            filename = prefix + item_id + (Path(member['artifact']['path']).suffix or '.md')
            index[item_id] = filename; names.add(filename)
            archive.writestr(filename, member['native_text'].encode('utf-8'))
            for asset in assets:
                relative = Path(asset['relative_path'])
                name = prefix + relative.as_posix()
                if relative.is_absolute() or '..' in relative.parts or name in names: raise ValueError('Unsafe or colliding collection asset path')
                data = Path(asset['path']).read_bytes()
                if hashlib.sha256(data).hexdigest() != asset['sha256']: raise ValueError('Collection asset changed before packaging')
                names.add(name); archive.writestr(name, data)
        archive.write(manifest_path, 'collection-manifest.json')
        if review_path is not None:
            archive.write(review_path, 'collection-review.json')
        archive.writestr('delivery-index.json', json.dumps(index, ensure_ascii=False, indent=2))
    temporary.replace(destination)

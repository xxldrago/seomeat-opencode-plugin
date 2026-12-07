"""Reproducible SEO observations for delivery, separate from the authored article."""
from __future__ import annotations

import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

from context_views import expand_residual_reviews


def write_seo_report(directory, scan, brief, review=None):
    directory = Path(directory)
    review = review or {}
    current_review = review.get('reviewed_content_sha256') == scan.get('text_sha256')
    semantic = review.get('semantic_coverage') if isinstance(review.get('semantic_coverage'), dict) else {}
    submitted = semantic.get('residual_reviews', []) if current_review else []
    judgments, errors = expand_residual_reviews(submitted, scan)
    by_id = defaultdict(list)
    for row in judgments:
        by_id[str(row.get('item_id'))].append(row)
    zones = defaultdict(Counter)
    rows = []
    for original in scan.get('rows', []):
        row = {key: original[key] for key in ('item_id', 'concept_id', 'text', 'zone', 'assessment_kind', 'count',
               'lexical_present', 'numeric_required', 'target_count', 'max_count', 'numeric_satisfied',
               'delta', 'baseline_count', 'match_method') if key in original}
        matches = by_id[str(original.get('item_id'))]
        row['semantic_review'] = matches[0] if len(matches) == 1 else None
        row['semantic_review_status'] = ('not_required_for_planning' if original.get('assessment_kind') == 'planning'
                                        else 'machine_matched_requires_context' if original.get('covered')
                                        else matches[0].get('verdict') if len(matches) == 1 else 'not_verified')
        zones[str(original.get('zone') or 'BODY')]['items'] += 1
        zones[str(original.get('zone') or 'BODY')][row['semantic_review_status']] += 1
        if row.get('numeric_required') and row.get('numeric_satisfied') is False:
            zones[str(original.get('zone') or 'BODY')]['mandatory_quantity_failures'] += 1
        rows.append(row)
    coverage = brief.get('tz_coverage', {})
    source_decisions = brief.get('source_decisions', [])
    ref = brief.get('canonical_evidence_ref')
    if ref:
        data = Path(ref['path']).read_bytes()
        if hashlib.sha256(data).hexdigest() != ref['sha256']: raise ValueError('SEO report source decision evidence changed')
        source_decisions = json.loads(data).get('compiled_semantic_brief', {}).get('source_decisions', source_decisions)
    source_zones = defaultdict(Counter)
    for item in source_decisions:
        key = str(item.get('zone') or ('BODY' if item.get('semantic_obligation_candidate') else 'CONTEXT'))
        source_zones[key]['items'] += 1; source_zones[key][item['decision']] += 1
    result = {'artifact_type': 'seo_execution_report', 'schema_version': 1,
              'text_sha256': scan['text_sha256'], 'semantic_brief_sha256': scan.get('semantic_brief_sha256'),
              'source_units': {key: coverage.get(key) for key in ('source_item_count', 'semantic_item_count',
                               'context_item_count', 'classified_source_item_count', 'classified_item_count', 'coverage_complete')},
              'method': {'surface_version': scan.get('surface_version'), 'surface_sha256': scan.get('surface_sha256'),
                         'morphology_backend': scan.get('morphology_backend'),
                         'normalization': 'Visible publication units; metadata, body and UI zones are distinct. Morphological matching stays within each unit. URLs, scripts, styles and service reports do not add article coverage.',
                         'interpretation': 'A lexical match is not proof of meaning or truth. Residual judgments are copied from the independent current-content review. Missing or ambiguous judgments remain unverified. Source deltas are advisory unless numeric_required was explicitly accepted.'},
              'current_independent_review': current_review, 'review_contract_errors': errors,
              'source_classification': {'definition': 'Source classification is separate from selected-text coverage. Rejected and uncertain inputs remain listed with the interpreter decision; they do not become prose requirements.',
                                        'details_complete': len(source_decisions) == coverage.get('source_item_count'),
                                        'zones': dict(source_zones), 'items': source_decisions},
              'zones': dict(zones), 'rows': rows, 'lost_locks': scan.get('lost_locks', []),
              'limitations': scan.get('limitations', [])}
    data_path = directory/'seo-coverage.json'
    data_path.write_text(json.dumps(result, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    lines = ['# Отчёт по SEO-ТЗ', '', 'Это измерения итогового файла и суждения независимого ревьюера. Совпадение слов само по себе не доказывает смысловую реализацию.', '',
             f"SHA-256 текста: `{scan['text_sha256']}`.", '',
             'Единицы исходника: '+', '.join(f'{key}={value}' for key, value in result['source_units'].items() if value is not None)+'.',
             'source_item_count включает семантические и контекстные элементы; context_item_count не задаёт обязанность вставлять их в текст.', '',
             'coverage_complete относится к классификации исходных ID, а не к реализации всех строк в статье. Ниже измеряются только выбранные фразы и авторские реализации; исключения приведены отдельно.', '',
             '| Зона | Элементов | Машинных совпадений | Остатков закрыто по смыслу | Пропущено | Не проверено |',
             '| --- | ---: | ---: | ---: | ---: | ---: |']
    for zone, count in sorted(zones.items()):
        lines.append(f"| {zone} | {count['items']} | {count['machine_matched_requires_context']} | {count['covered_by_meaning']} | {count['missing']} | {count['not_verified']} |")
    lines.extend(['', '## Учёт всех исходных зон', '', '| Исходная зона | Элементов | Принято | Исключено | Неопределённо | Не классифицировано |', '| --- | ---: | ---: | ---: | ---: | ---: |'])
    for zone, count in sorted(source_zones.items()):
        lines.append(f"| {zone} | {count['items']} | {count['accepted']} | {count['rejected']} | {count['uncertain']} | {count['unclassified']} |")
    if not source_decisions: lines.append('Детализация исходных решений отсутствует в этом ранее созданном брифе; агрегаты не заменяют её.')
    exclusions = defaultdict(list)
    for item in source_decisions:
        if item['decision'] != 'accepted': exclusions[(item.get('zone') or 'CONTEXT', item['decision'], item.get('reason') or 'Причина не указана.')].append(item['item_id'])
    for (zone, decision, reason), ids in exclusions.items():
        lines.append(f'- {zone}: {decision}, {len(ids)} исходных ID. '+str(reason).replace('\n',' '))
    lines.extend(['', 'Рекомендованные частоты не превращены в обязательную плотность. Обязательные количества и их фактические значения, метод сопоставления каждой фразы и точные ID доступны в [машинной таблице](seo-coverage.json).', '',
                  f"Потерянных защит: {len(result['lost_locks'])}. Проверка суждений по текущему тексту: {'да' if current_review else 'нет'}. Ошибок формата суждений: {len(errors)}.", '', '## Остатки и решения', ''])
    grouped = defaultdict(list)
    for row in rows:
        if row['semantic_review_status'] in {'machine_matched_requires_context', 'not_required_for_planning'}: continue
        judgment = row.get('semantic_review') or {}
        grouped[(row.get('concept_id'), row['semantic_review_status'], str(judgment.get('evidence') or 'Суждение отсутствует.'))].append(row)
    for (concept, status, evidence), members in grouped.items():
        phrases = list(dict.fromkeys(f"{row['text']} [{row.get('zone') or 'BODY'}]" for row in members))
        lines.append(f"- {concept or 'Без группы'} — {status}: "+'; '.join(phrases)+'. '+evidence.replace('\n', ' '))
    if not grouped: lines.append('Остатков нет. Машинные совпадения по-прежнему требуют содержательной оценки.')
    lines.extend(['', '## Метод', '', result['method']['normalization'], result['method']['interpretation'], ''])
    markdown_path = directory/'seo-report.md'
    markdown_path.write_text('\n'.join(lines), encoding='utf-8')
    return [{'artifact_type': 'seo_execution_report', 'path': str(path.resolve()),
             'sha256': hashlib.sha256(path.read_bytes()).hexdigest(), 'size_bytes': path.stat().st_size}
            for path in (markdown_path, data_path)]

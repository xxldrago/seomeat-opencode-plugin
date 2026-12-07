"""Render the actual audit findings; never infer publication acceptance or edits."""
from __future__ import annotations

import json
from typing import Any


def _value(value: Any) -> str:
    if isinstance(value, str):
        return value.strip() or 'Не указано.'
    if value is None:
        return 'Не указано.'
    if isinstance(value, (dict, list)):
        # Preserve nested citations, locators and unexpected detail fields.
        return '```json\n' + json.dumps(value, ensure_ascii=False, indent=2) + '\n```'
    return json.dumps(value, ensure_ascii=False)


def render_audit_markdown(review: dict[str, Any]) -> str:
    """Produce a readable report from canonical review data, without truncation."""
    if not isinstance(review, dict):
        raise ValueError('Audit review must be an object')
    lines = ['# Аудит материала', '',
             '**Вердикт рецензента о материале:** ' + _value(review.get('verdict')), '',
             _value(review.get('summary')), '',
             'Рекомендации ниже описывают необходимые изменения; этот отчёт не означает, что они внесены.', '']
    handled = {'verdict', 'summary', 'issues'}
    if review.get('reviewed_content_sha256'):
        lines.extend(['**SHA256 проверенного материала:** `' + str(review['reviewed_content_sha256']) + '`', ''])
        handled.add('reviewed_content_sha256')
    if 'scope' in review or 'assessment_scope' in review:
        lines.extend(['## Область аудита', ''])
        for key in ('scope', 'assessment_scope'):
            if key in review:
                lines.extend([_value(review[key]), '']); handled.add(key)
    lines.extend(['## Замечания и рекомендации', ''])
    issues = review.get('issues')
    if not isinstance(issues, list):
        lines.extend(['Список замечаний не указан в ожидаемом формате.', ''])
        if issues is not None:
            lines.extend([_value(issues), ''])
    elif not issues:
        lines.extend(['Замечания в предоставленной рецензии не перечислены.', ''])
    for index, issue in enumerate(issues if isinstance(issues, list) else [], start=1):
        if not isinstance(issue, dict):
            lines.extend([f'### {index}. Замечание без структурированных полей', '', _value(issue), ''])
            continue
        identity = str(issue.get('id') or f'Замечание {index}')
        lines.extend([f'### {index}. {identity}', '', '**Серьёзность:** ' + _value(issue.get('severity')), ''])
        seen = {'id', 'severity'}
        groups = [
            ('Место', ('location', 'place', 'section', 'locator', 'line', 'line_number', 'excerpt_location')),
            ('Наблюдение и доказательство', ('evidence_excerpt', 'evidence', 'finding', 'description')),
            ('Первичное основание', ('source_ref', 'source_refs', 'source_url', 'source_urls', 'primary_source', 'primary_sources', 'basis', 'citations')),
            ('Рекомендация', ('recommendation', 'recommendations', 'suggestion', 'repair_scope', 'proposed_change')),
            ('Критерий проверки', ('acceptance_criterion', 'acceptance_criteria')),
        ]
        for label, keys in groups:
            present = [key for key in keys if key in issue]
            if not present:
                if label in {'Место', 'Наблюдение и доказательство', 'Рекомендация'}:
                    lines.extend(['**' + label + ':** Не указано в рецензии.', ''])
                continue
            lines.extend(['**' + label + ':**', ''])
            for key in present:
                if len(present) > 1:
                    lines.extend(['`' + key + '`', ''])
                lines.extend([_value(issue[key]), '']); seen.add(key)
        extra = {key: value for key, value in issue.items() if key not in seen}
        if extra:
            lines.extend(['**Дополнительные поля замечания:**', '', _value(extra), ''])
    for key, label in [('factual_checks', 'Проверки фактов'), ('strengths', 'Подтверждённые сильные стороны'),
                       ('warnings', 'Предупреждения рецензента'), ('limitations', 'Ограничения аудита')]:
        if key in review:
            lines.extend(['## ' + label, '', _value(review[key]), '']); handled.add(key)
    extra = {key: value for key, value in review.items() if key not in handled}
    if extra:
        lines.extend(['## Дополнительные поля рецензии', '', _value(extra), ''])
    return '\n'.join(lines).rstrip() + '\n'

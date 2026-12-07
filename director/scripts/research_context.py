"""Readable research tasks from model-owned blueprint fields, without summarizing facts."""
from __future__ import annotations


def research_outline(blueprint):
    """Return None for an unfamiliar outline; preserve the normal input fallback.

    Evidence needs are the architect's research scope. Code renders them verbatim;
    it does not infer relevance, invent questions or certify their completeness.
    """
    if not isinstance(blueprint, dict):
        return None
    blocks = blueprint.get('blocks')
    if not isinstance(blocks, list) or not blocks:
        return None
    ids = []
    for block in blocks:
        if not isinstance(block, dict) or any(
            not isinstance(block.get(key), str) or not block[key].strip()
            for key in ('id', 'heading', 'reader_job')
        ):
            return None
        for key in ('evidence_needs', 'required_points'):
            values = block.get(key, [])
            if not isinstance(values, list) or any(not isinstance(value, str) for value in values):
                return None
        ids.append(block['id'])
    if len(ids) != len(set(ids)):
        return None

    lines = ['# Research brief',
             'Plan research from the reader questions and evidence needs below. '
             'These are requirements and claims to check, not verified evidence. '
             'Use the exact block IDs in block_coverage. The current objective and repair scope take precedence.']

    def prose(label, value, depth=0):
        """Render complete selected values; no length caps or keyword filters."""
        if value is None or value == '' or value == [] or value == {}:
            return
        if isinstance(value, dict):
            lines.append('  ' * depth + label + ':')
            for key, item in value.items():
                prose(str(key).replace('_', ' '), item, depth + 1)
        elif isinstance(value, list):
            lines.append('  ' * depth + label + ':')
            for item in value:
                prose('-', item, depth + 1)
        else:
            lines.append('  ' * depth + (label + ' ' if label == '-' else label + ': ') + str(value))

    for key in ('title', 'h1', 'content_kind', 'summary', 'opening_job'):
        prose(key.replace('_', ' ').capitalize(), blueprint.get(key))
    fallback_ids = []
    for block in blocks:
        level = block.get('heading_level', 2)
        if not isinstance(level, int) or level not in range(2, 7):
            level = 2
        lines.extend(['', '#' * level + ' ' + block['heading'], 'Block ID: ' + block['id'],
                      'Reader question: ' + block['reader_job']])
        needs = [need for need in block.get('evidence_needs', []) if need.strip()]
        if needs:
            prose('Verify', needs)
        else:
            # A missing/empty research field never means that no research is needed.
            fallback_ids.append(block['id'])
            prose('Required points to assess for factual support', block.get('required_points', []))
            lines.append('Evidence needs are not specified. Identify factual gaps within this block; '
                         'do not infer no_research from the missing list.')
    lines.extend(['', '## Global constraints and limitations'])
    for key in ('preserve_rules', 'delivery_requirements', 'warnings', 'limitations'):
        prose(key.replace('_', ' ').capitalize(), blueprint.get(key))
    lines.extend(['', '## Targeted references',
                  'The full blueprint, semantic brief and compiled project context are reference material. '
                  'Consult only a named block or a specific missing company fact when needed. '
                  'Do not reread semantic ledgers, keyword counts, concept mapping or word budgets to plan searches. '
                  'Read the actual user request and supplied context instructions. Verify a company fact in its '
                  'declared original source before citing it. Report missing evidence explicitly.'])
    return {'text': '\n'.join(lines) + '\n', 'block_ids': ids,
            'blocks_without_explicit_evidence_needs': fallback_ids,
            'projection': 'verbatim reader jobs and evidence needs; required points fallback; complete global constraints',
            'deferred_fields': ['concept_coverage', 'volume_plan', 'blocks[].semantic_concept_ids',
                                'blocks[].expected_scale', 'blocks[].required_points when evidence_needs is populated']}

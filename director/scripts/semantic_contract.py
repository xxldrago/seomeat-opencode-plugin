"""Join model decisions to immutable source IDs; keep counting separate from meaning."""
from __future__ import annotations

from typing import Any
from publication_surface import extract_surface, surface_match
from morphology import MorphologyEngine, check_term

SEMANTIC_TYPES = {'recommended_phrase', 'thematic_phrase', 'zonal_lemma'}


def item_ids(row: dict[str, Any]) -> list[str]:
    result = []
    for field in ('source_item_ids', 'source_item_references', 'source_item_refs', 'item_ids'):
        for ref in row.get(field, []) or []:
            value = ref.get('item_id') if isinstance(ref, dict) else ref
            if isinstance(value, str): result.append(value)
    for field in ('source_item_ref', 'item_id'):
        if isinstance(row.get(field), str): result.append(row[field])
    for phrase in row.get('phrases', []) or []:
        if isinstance(phrase, dict): result.extend(item_ids(phrase))
    return list(dict.fromkeys(result))


def compile_brief(value: dict[str, Any], atoms: list[dict[str, Any]], baseline_text: str | None = None) -> dict[str, Any]:
    """Aggregate totals are derived here. Missing IDs remain findings, never silently accepted."""
    if not atoms:
        return value
    inventory = {item['item_id']: item for item in atoms}
    required = {key for key, item in inventory.items() if item.get('item_type') in SEMANTIC_TYPES}
    children = {}
    for key, item in inventory.items():
        if item.get('item_type') == 'zone_directive':
            children.setdefault((item.get('attributes') or {}).get('parent_item_id'), []).append(key)
    decisions, conflicts, unknown, missing_reasons = {}, [], [], []
    baseline = extract_surface(baseline_text) if baseline_text is not None else None
    engine = MorphologyEngine('ru')
    for collection, default in [('concepts', 'accepted'), ('excluded_items', 'rejected'), ('uncertain_items', 'uncertain')]:
        for row in value.get(collection, []) or []:
            if not isinstance(row, dict): continue
            status = default
            if collection == 'concepts' and str(row.get('decision', '')).startswith(('reject', 'exclud', 'drop', 'noise', 'irrelevant')):
                status = 'rejected'
            refs = item_ids(row)
            exact_refs = set(refs) - set(row.get('selector_source_item_ids', [])) - set(row.get('inherited_source_item_ids', []))
            selected_refs = set()
            # An explicit type selector is a grouped model decision, not a runtime relevance rule.
            selector = row.get('source_selector')
            if selector is not None:
                if not isinstance(selector, dict) or not row.get('reason'):
                    raise ValueError('source_selector needs an object and the model rationale in row.reason. Example: {"source_selector":{"item_type":"zonal_lemma","zone":"TXT"},"reason":"Model judgment"}. Correct the output shape in the same slot before complete; do not rerun semantic interpretation.')
                allowed_keys = {'item_type', 'zone', 'importance_lte'}
                if not set(selector) <= allowed_keys or not selector.get('item_type'):
                    raise ValueError('source_selector needs item_type and may use zone or importance_lte')
                for key, item in inventory.items():
                    attrs = item.get('attributes') or {}
                    if item.get('item_type') != selector['item_type']: continue
                    if 'zone' in selector and attrs.get('zone') != selector['zone']: continue
                    if 'importance_lte' in selector:
                        importance = attrs.get('importance')
                        if not isinstance(importance, (int, float)) or importance > selector['importance_lte']: continue
                    refs.append(key)
                    selected_refs.add(key)
            explicit_refs = exact_refs | selected_refs
            refs = list(dict.fromkeys(refs + [child for parent in refs for child in children.get(parent, [])]))
            row['source_item_ids'] = refs
            row['selector_source_item_ids'] = sorted(selected_refs - exact_refs)
            row['inherited_source_item_ids'] = [key for key in refs if key not in explicit_refs]
            if status != 'accepted' and refs and not row.get('reason'):
                missing_reasons.extend(refs)
            for key in refs:
                if key not in inventory:
                    unknown.append(key)
                    continue
                parent_id = (inventory[key].get('attributes') or {}).get('parent_item_id')
                # A fallback selecting a parent does not independently reject that
                # parent's children after an exact parent decision overrides it.
                # Direct child judgments still outrank every inherited judgment.
                inherited_specificity = 2 if parent_id in exact_refs else 1 if parent_id in selected_refs else 0
                assignment = {'decision': status, 'owner': row.get('id'), 'reason': row.get('reason'),
                              'inherited': key not in explicit_refs,
                              'specificity': (2, 0) if key in exact_refs else (1, 0) if key in selected_refs else (0, inherited_specificity)}
                previous = decisions.get(key)
                if previous:
                    # Exact model-selected IDs override broad selector defaults;
                    # selectors override inherited zonal metadata. Equal-specificity
                    # contradictions remain errors. This does not choose relevance.
                    if previous['specificity'] > assignment['specificity']:
                        continue
                    if previous['specificity'] < assignment['specificity']:
                        conflicts = [item for item in conflicts if item != key]
                    if previous['specificity'] == assignment['specificity'] and previous['decision'] != status:
                        conflicts.append(key)
                decisions[key] = assignment
            if status != 'accepted': continue
            # Keep authored phrases, but expand all accepted source IDs instead of only representatives.
            existing = {phrase.get('item_id'): phrase for phrase in row.get('phrases', []) if isinstance(phrase, dict)}
            expanded = []
            for key in refs:
                item = inventory.get(key, {})
                if item.get('item_type') not in SEMANTIC_TYPES | {'zone_directive'}: continue
                attrs = item.get('attributes') or {}
                phrase = {**existing.get(key, {}), 'item_id': key, 'text': item['text'], 'item_type': item['item_type']}
                zone = attrs.get('zone')
                if zone: phrase['zone'] = zone
                delta = item.get('raw_delta')
                if isinstance(delta, (int, float)): phrase['delta'] = delta
                importance = attrs.get('importance')
                # Existing policy: residual lemmas >40 in TXT/H, phrases covered semantically.
                numeric = item['item_type'] in {'zonal_lemma', 'zone_directive'} and isinstance(importance, (int, float)) and importance > 40 and zone in {'TXT', 'H'}
                phrase['numeric_eligible'] = numeric
                # Numeric source values are observations unless the semantic owner accepts
                # an explicit mandatory count. Existing density policy is advisory.
                phrase['numeric_required'] = phrase.get('numeric_required') is True or (
                    row.get('numeric_required') is True and isinstance(delta, (int, float)) and not isinstance(delta, bool))
                if isinstance(delta, (int, float)) and baseline is not None:
                    count = surface_match(baseline, item['text'], engine, zone)['count']
                    phrase['baseline_count'] = count
                    target = max(0, count + int(delta))
                    phrase['target_count'] = target
                    if delta < 0: phrase['max_count'] = target
                expanded.append(phrase)
            # No source-bound item may disappear; free phrases remain explicit model suggestions.
            row['phrases'] = expanded + [phrase for phrase in row.get('phrases', [])
                                         if not isinstance(phrase, dict) or phrase.get('item_id') not in refs]
    from source_adapters import legacy_module
    accepted_ids = {key for key, row in decisions.items() if row['decision'] == 'accepted'}
    # A rejected parent or direct child exception must also remove its expanded
    # zone phrase, including any mandatory count, from the accepted concept.
    phrase_ids = required | {key for key, item in inventory.items() if item.get('item_type') == 'zone_directive'}
    for concept in value.get('concepts', []):
        concept['phrases'] = [phrase for phrase in concept.get('phrases', [])
                              if not isinstance(phrase, dict) or phrase.get('item_id') not in phrase_ids or phrase['item_id'] in accepted_ids]
    expanded_atoms = [{**row, **(row.get('attributes') or {})} for key,row in inventory.items() if key in accepted_ids]
    selection = legacy_module('semantic_optimization').build_phrase_first_lemma_selection(
        [row for row in expanded_atoms if row['item_type'] == 'zonal_lemma'],
        [row for row in expanded_atoms if row['item_type'] in {'recommended_phrase','thematic_phrase'}],
        [row for row in expanded_atoms if row['item_type'] == 'zone_directive'])
    residual_ids = {row['item_id'] for row in selection['residual_lemmas']}
    for concept in value.get('concepts', []):
        for phrase in concept.get('phrases', []):
            if not isinstance(phrase, dict): continue
            item = inventory.get(phrase.get('item_id'), {})
            attrs = item.get('attributes') or {}
            if item.get('item_type') in {'zonal_lemma','zone_directive'}:
                parent = attrs.get('parent_item_id', phrase.get('item_id'))
                phrase['numeric_eligible'] = parent in residual_ids and phrase.get('zone') in {'TXT','H'}
                phrase['assessment_kind'] = 'numeric' if phrase['numeric_required'] else 'planning'
            else:
                phrase['assessment_kind'] = 'semantic'
    value['numeric_policy'] = selection['selection_policy']
    # Preserve source scale observations independently of the model's semantic
    # selection. These are zone averages, not mandatory prose word counts.
    value['source_volume_guidance'] = [
        {'source_item_id': key, 'zone': item.get('text'),
         'metric': (item.get('attributes') or {}).get('metric'),
         'competitor_value': (item.get('attributes') or {}).get('competitor_value'),
         'our_value': (item.get('attributes') or {}).get('our_value'),
         'delta': item.get('raw_delta'),
         'comment': (item.get('attributes') or {}).get('comment'),
         'role': 'advisory_source_average'}
        for key, item in inventory.items() if item.get('item_type') == 'zone_volume_guidance'
    ]
    value['source_decisions'] = [
        {'item_id': key, 'item_type': item.get('item_type'), 'text': item.get('text'),
         'zone': (item.get('attributes') or {}).get('zone'),
         'decision': decisions.get(key, {}).get('decision', 'unclassified'),
         'concept_id': decisions.get(key, {}).get('owner'),
         'reason': decisions.get(key, {}).get('reason'),
         'semantic_obligation_candidate': key in required}
        for key, item in inventory.items()
    ]
    unclassified = sorted(required - set(decisions))
    value['tz_coverage'] = {
        'source_item_count': len(inventory), 'semantic_item_count': len(required),
        'context_item_count': len(inventory)-len(required),
        'classified_item_count': len(set(decisions) & required),
        'classified_source_item_count': len(decisions),
        **{name+'_item_count': sum(key in required and row['decision'] == name for key,row in decisions.items())
           for name in ('accepted','rejected','uncertain')},
        'unclassified_items': unclassified, 'unknown_item_ids': sorted(set(unknown)),
        'conflicting_item_ids': sorted(set(conflicts)), 'missing_decision_reasons': sorted(set(missing_reasons)),
        'coverage_complete': not (unclassified or unknown or conflicts or missing_reasons),
        'classification_source': 'runtime_join_of_model_decisions_to_canonical_source_ids',
    }
    return value

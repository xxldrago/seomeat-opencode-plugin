"""Validate collection shapes before normalization/checkers iterate model JSON.

These are structural guards, not factual or editorial acceptance. Missing
optional fields keep their existing meaning; null is never silently made empty.
"""


COLLECTIONS = {
    "semantic_brief": {
        "concepts": list, "excluded_items": list, "uncertain_items": list,
        "concepts.*.phrases": list, "concepts.*.source_item_ids": list,
    },
    "content_blueprint": {
        "blocks": list, "concept_coverage": (list, dict),
    },
    "architecture_review": {"h2_pairs": list},
    "evidence_pack": {
        "claims": list, "sources": list, "block_coverage": (list, dict),
        "project_evidence": list,
        "rating_methodology.criteria": list,
        "rating_methodology.candidate_scorecards": list,
        "rating_methodology.candidate_scorecards.*.criterion_scores": list,
    },
    "quality_review": {},
    "semantic_audit": {},
    "project_context": {},
    "collection_review": {},
}


def validate_shapes(value, artifact_type):
    def check(current, segments, expected, label):
        if not segments:
            if not isinstance(current, expected):
                types = expected if isinstance(expected, tuple) else (expected,)
                names = "/".join({list: "array", dict: "object"}[kind] for kind in types)
                raise ValueError(f"{artifact_type}.{label} must be {names}; got {type(current).__name__}. "
                                 "Correct that field in the saved output; do not repeat completed research.")
            return
        head, *tail = segments
        if head == "*" and isinstance(current, list):
            for index, row in enumerate(current):
                check(row, tail, expected, label.replace("*", str(index), 1))
        elif isinstance(current, dict) and head in current:
            check(current[head], tail, expected, label)

    for field, expected in {"issues": list, **COLLECTIONS.get(artifact_type, {})}.items():
        check(value, field.split("."), expected, field)

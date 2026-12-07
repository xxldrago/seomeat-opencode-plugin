# Diff-aware content impact

`content_impact.py` is the isolated STATE-02/CONTROL-03 core. It does not
change a Run Pack itself. A later integration calls it with immutable before
and after bytes, persists the schema-valid report and applies only the listed
invalidation closure.

## Two hashes

- `document_sha256` binds the exact supplied UTF-8 bytes.
- `prose_sha256` binds the `visual-neutral-v1` projection. The projection
  removes Markdown image references and their image-only reference definitions
  plus HTML `img`, `picture`, `source` and `figure` tags outside code spans.
  Text inside a figure, such as a caption, remains prose. Other Markdown and
  HTML changes remain conservative prose changes.

Therefore adding or replacing `![Схема](assets/schema.svg)` changes the
document hash but not the prose hash. Editing an ordinary paragraph changes
both. Inline SVG markup is not silently stripped; asset-byte validity belongs
to visual evidence and VISUAL-01.

## Impact policy

| Class | Preserved | Invalidated |
|---|---|---|
| `unchanged` | all current evidence | nothing |
| `visual_only` | prose, language, fact and semantic QA | visual QA, document QA and final acceptance |
| `prose` | independent visual QA | prose, language, fact, semantic, document and final evidence |

The report also lists preserved and invalidated runtime step IDs. Integration
must intersect those IDs with the active route, invalidate downstream attempt
and report state atomically, and never treat a preserved evidence ID as a new
pass.

## Integration API

```python
from super_uk_content.content_impact import (
    classify_content_impact,
    content_hashes,
    validate_content_impact_report,
)

before = source_snapshot.read_bytes()
after = candidate_snapshot.read_bytes()
report = classify_content_impact(before, after)
validation = validate_content_impact_report(report)
```

`content_hashes(document)` is useful when storing candidate bindings.
`classify_content_impact(before, after)` returns the complete hash-bound
report. `validate_content_impact_report(report)` verifies its closed runtime
shape, policy projection and `report_sha256` before integration acts on it.

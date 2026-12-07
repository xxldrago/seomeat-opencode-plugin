from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import unittest


RUNTIME_ROOT = Path(__file__).resolve().parents[1]
SKILL_ROOT = Path(__file__).resolve().parents[3]
if str(RUNTIME_ROOT) not in sys.path:
    sys.path.insert(0, str(RUNTIME_ROOT))
os.environ.setdefault(
    "SUPER_UK_SYSTEM_ROOT",
    str(SKILL_ROOT / "references" / "system"),
)

from super_uk_content.tz_projection import (  # noqa: E402
    build_competitor_url_projection,
    build_tz_topic_bootstrap,
)
from super_uk_content.utils import stable_hash  # noqa: E402


def _contract() -> dict:
    source_id = "tzsrc-1111111111111111"
    rows = []
    items = []
    rows_data = [
        ("tzrow-111111111111111111111111", "tz-111111111111111111111111", "competitor_evidence", "https://Example.com/page/?utm_source=x&b=2&a=1#part", "use_as_serp_context", {"url": "https://Example.com/page/?utm_source=x&b=2&a=1#part"}),
        ("tzrow-222222222222222222222222", "tz-222222222222222222222222", "competitor_evidence", "https://example.com/page?a=1&b=2", "use_as_serp_context", {"url": "https://example.com/page?a=1&b=2"}),
        ("tzrow-333333333333333333333333", "tz-333333333333333333333333", "competitor_evidence", "https://owner.example/", "exclude_user_page", {"url": "https://owner.example/", "is_user_page": True}),
        ("tzrow-444444444444444444444444", "tz-444444444444444444444444", "task_identity", "45811", "use_as_context", {}),
        ("tzrow-555555555555555555555555", "tz-555555555555555555555555", "recommended_phrase", "service comparison", "implement_or_improve", {}),
        ("tzrow-666666666666666666666666", "tz-666666666666666666666666", "competitor_evidence", "http://127.0.0.1/admin", "use_as_serp_context", {"url": "http://127.0.0.1/admin"}),
        ("tzrow-777777777777777777777777", "tz-777777777777777777777777", "competitor_evidence", "http://169.254.169.254/latest/meta-data", "use_as_serp_context", {"url": "http://169.254.169.254/latest/meta-data"}),
        ("tzrow-888888888888888888888888", "tz-888888888888888888888888", "competitor_evidence", "http://localhost:8080/private", "use_as_serp_context", {"url": "http://localhost:8080/private"}),
        ("tzrow-999999999999999999999999", "tz-999999999999999999999999", "query_context", "How to choose a service", "use_as_context", {}),
        ("tzrow-aaaaaaaaaaaaaaaaaaaaaaaa", "tz-aaaaaaaaaaaaaaaaaaaaaaaa", "competitor_evidence", "http://127.1/private", "use_as_serp_context", {"url": "http://127.1/private"}),
        ("tzrow-bbbbbbbbbbbbbbbbbbbbbbbb", "tz-bbbbbbbbbbbbbbbbbbbbbbbb", "competitor_evidence", "http://2130706433/private", "use_as_serp_context", {"url": "http://2130706433/private"}),
        ("tzrow-cccccccccccccccccccccccc", "tz-cccccccccccccccccccccccc", "competitor_evidence", "http://0x7f000001/private", "use_as_serp_context", {"url": "http://0x7f000001/private"}),
        ("tzrow-dddddddddddddddddddddddd", "tz-dddddddddddddddddddddddd", "competitor_evidence", "https://8.8.8.8/search", "use_as_serp_context", {"url": "https://8.8.8.8/search"}),
    ]
    for order, (row_id, item_id, item_type, text, action, attrs) in enumerate(rows_data, 1):
        rows.append({
            "source_row_id": row_id,
            "sheet": "Data",
            "row": order,
            "classification": "data",
            "raw_values": [text],
            "atom_ids": [item_id],
            "atom_count": 1,
        })
        item = {
            "item_id": item_id,
            "source_row_id": row_id,
            "source_sheet": "Data",
            "source_row": order,
            "source_column": "col-1",
            "source_line": 1,
            "source_order": order,
            "item_type": item_type,
            "text": text,
            "priority": "context" if item_type in {"competitor_evidence", "task_identity"} else "medium",
            "raw_delta": None,
            "planned_action": action,
            "reason": "Fixture reason.",
            **attrs,
        }
        items.append(item)
    contract = {
        "schema_version": 2,
        "artifact_type": "normalized_semantic_intake",
        "seomeat_format": "task_report_extended",
        "source_manifest": {"source_id": source_id, "sha256": "1" * 64},
        "ledgers": {"semantic_items": {"sha256": "2" * 64}},
        "contract_sha256": "3" * 64,
        "source_row_inventory": rows,
        "full_input_inventory": items,
        "term_disposition_seed": [
            {
                "item_id": item["item_id"],
                "source_sheet": item["source_sheet"],
                "source_row": item["source_row"],
                "source_column": item["source_column"],
                "source_line": item["source_line"],
                "source_order": item["source_order"],
                "item_type": item["item_type"],
                "text": item["text"],
                "raw_delta": None,
                "priority": item["priority"],
                "planned_action": item["planned_action"],
                "reason": item["reason"],
                "target_blocks": [],
                "final_status": "pending",
            }
            for item in items
        ],
        "hydrated_from_ledgers": True,
    }
    return contract


class SafeTzProjectionTests(unittest.TestCase):
    def test_url_projection_deduplicates_and_excludes_user_page(self) -> None:
        projection = build_competitor_url_projection(_contract())
        self.assertEqual(2, projection["url_count"])
        urls = {row["url"]: row for row in projection["urls"]}
        self.assertEqual(
            2,
            len(urls["https://example.com/page?a=1&b=2"]["source_item_ids"]),
        )
        self.assertEqual("dns_name", urls[
            "https://example.com/page?a=1&b=2"
        ]["host_kind"])
        self.assertEqual(
            "public_literal_ip",
            urls["https://8.8.8.8/search"]["host_kind"],
        )
        self.assertEqual("candidate_urls_only", projection["candidate_semantics"])
        self.assertTrue(projection["fetch_validation_required"])
        self.assertTrue(all(row["candidate"] for row in projection["urls"]))
        self.assertTrue(all(
            row["needs_fetch_validation"] for row in projection["urls"]
        ))
        self.assertEqual(1, projection["excluded_user_page_count"])
        self.assertEqual(6, projection["invalid_url_count"])
        self.assertNotIn("127.0.0.1", str(projection))
        self.assertNotIn("127.1", str(projection))
        self.assertNotIn("2130706433", str(projection))
        self.assertNotIn("0x7f000001", str(projection))
        self.assertNotIn("169.254.169.254", str(projection))
        self.assertNotIn("localhost", str(projection))
        self.assertFalse(projection["raw_payload_included"])
        unhashed = dict(projection)
        claimed = unhashed.pop("projection_sha256")
        self.assertEqual(stable_hash(unhashed), claimed)
        self.assertNotIn("raw_values", str(projection))

    def test_url_projection_schema_marks_every_url_as_unvalidated_candidate(self) -> None:
        schema = json.loads((
            SKILL_ROOT
            / "references/system/schemas/seo-tz-url-projection.schema.json"
        ).read_text(encoding="utf-8"))
        self.assertEqual(
            "candidate_urls_only",
            schema["properties"]["candidate_semantics"]["const"],
        )
        self.assertTrue(
            schema["properties"]["fetch_validation_required"]["const"]
        )
        item_properties = schema["properties"]["urls"]["items"]["properties"]
        self.assertTrue(item_properties["candidate"]["const"])
        self.assertTrue(item_properties["needs_fetch_validation"]["const"])

    def test_topic_bootstrap_is_compact_and_not_authoritative(self) -> None:
        bootstrap = build_tz_topic_bootstrap(_contract(), limit=2)
        self.assertEqual("How to choose a service", bootstrap["primary_topic_hint"])
        self.assertEqual(2, bootstrap["topic_candidate_count"])
        self.assertEqual(
            ["query_context", "recommended_phrase"],
            [row["role"] for row in bootstrap["topic_candidates"]],
        )
        self.assertNotIn("45811", str(bootstrap["topic_candidates"]))
        self.assertEqual(1, bootstrap["inventory_counts_by_type"]["task_identity"])
        self.assertFalse(bootstrap["authoritative_brief"])
        self.assertTrue(bootstrap["requires_editorial_confirmation"])
        self.assertFalse(bootstrap["raw_payload_included"])

    def test_topic_bootstrap_schema_excludes_task_identity_role(self) -> None:
        schema = json.loads((
            SKILL_ROOT
            / "references/system/schemas/seo-tz-topic-bootstrap.schema.json"
        ).read_text(encoding="utf-8"))
        roles = schema["properties"]["topic_candidates"]["items"][
            "properties"
        ]["role"]["enum"]
        self.assertEqual(
            ["query_context", "recommended_phrase", "thematic_phrase"],
            roles,
        )
        self.assertNotIn("task_identity", roles)


if __name__ == "__main__":
    unittest.main()

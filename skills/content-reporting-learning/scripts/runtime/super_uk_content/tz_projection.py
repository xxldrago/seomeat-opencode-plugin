from __future__ import annotations

from collections import Counter
from ipaddress import ip_address
from pathlib import Path
import re
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from .seo_tz import load_seomeat_tz_bundle, validate_hydrated_tz_contract
from .utils import stable_hash


_TRACKING_QUERY_KEYS = {
    "fbclid",
    "gclid",
    "yclid",
    "_openstat",
}
_TOPIC_ITEM_PRIORITY = {
    "query_context": 0,
    "recommended_phrase": 1,
    "thematic_phrase": 2,
}


def _looks_like_legacy_numeric_ipv4(host: str) -> bool:
    """Reject browser/OS IPv4 spellings that ``ip_address`` will not parse.

    Numeric, hexadecimal, octal-looking and shortened dotted forms can resolve
    to an IPv4 address even though they look like DNS names to a strict parser.
    They must not escape the literal-IP policy through the DNS-candidate path.
    """

    parts = host.split(".")
    if not 1 <= len(parts) <= 4:
        return False
    return all(
        re.fullmatch(r"(?:0[xX][0-9A-Fa-f]+|[0-9]+)", part) is not None
        for part in parts
    )


def _hydrated_contract(value: dict[str, Any] | str | Path) -> dict[str, Any]:
    contract = (
        load_seomeat_tz_bundle(value, hydrate=True)
        if isinstance(value, (str, Path))
        else value
    )
    blockers = validate_hydrated_tz_contract(contract)
    if blockers:
        raise ValueError("seo_tz_projection_input_invalid:" + ",".join(blockers))
    return contract


def _source_binding(contract: dict[str, Any]) -> dict[str, Any]:
    source = contract["source_manifest"]
    semantic_ledger = contract.get("ledgers", {}).get("semantic_items", {})
    return {
        "source_id": source["source_id"],
        "source_sha256": source["sha256"],
        "contract_sha256": contract["contract_sha256"],
        "semantic_items_sha256": semantic_ledger.get("sha256"),
    }


def _projectable_web_url(value: Any) -> tuple[str, str] | None:
    """Return a normalized URL candidate and host kind, never fetch approval."""

    if not isinstance(value, str):
        return None
    candidate = value.strip()
    try:
        parsed = urlsplit(candidate)
    except ValueError:
        return None
    if parsed.scheme.casefold() not in {"http", "https"}:
        return None
    if not parsed.hostname or parsed.username is not None or parsed.password is not None:
        return None
    try:
        port = parsed.port
    except ValueError:
        return None
    host = parsed.hostname.casefold().rstrip(".")
    if not host or any(character.isspace() for character in host):
        return None
    if host == "localhost" or host.endswith(".localhost"):
        return None
    try:
        literal_ip = ip_address(host)
    except ValueError:
        # A colon in a hostname can only be an IPv6 literal here. Reject an
        # invalid or scoped literal instead of projecting an ambiguous target.
        if ":" in host or _looks_like_legacy_numeric_ipv4(host):
            return None
        host_kind = "dns_name"
    else:
        if not literal_ip.is_global or any((
            literal_ip.is_loopback,
            literal_ip.is_private,
            literal_ip.is_link_local,
            literal_ip.is_multicast,
            literal_ip.is_reserved,
            literal_ip.is_unspecified,
        )):
            return None
        host_kind = "public_literal_ip"
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    default_port = (parsed.scheme.casefold() == "http" and port == 80) or (
        parsed.scheme.casefold() == "https" and port == 443
    )
    netloc = host if port is None or default_port else f"{host}:{port}"
    query = urlencode(
        sorted(
            (key, item)
            for key, item in parse_qsl(parsed.query, keep_blank_values=True)
            if key.casefold() not in _TRACKING_QUERY_KEYS
            and not key.casefold().startswith("utm_")
        ),
        doseq=True,
    )
    path = re.sub(r"/{2,}", "/", parsed.path or "/")
    if path != "/":
        path = path.rstrip("/")
    return (
        urlunsplit((parsed.scheme.casefold(), netloc, path, query, "")),
        host_kind,
    )


def build_competitor_url_projection(
    contract_or_path: dict[str, Any] | str | Path,
) -> dict[str, Any]:
    """Expose fetch-validation candidates and provenance, never raw TZ rows."""

    contract = _hydrated_contract(contract_or_path)
    by_url: dict[str, dict[str, Any]] = {}
    excluded_user_page_count = 0
    invalid_url_count = 0
    for item in contract["full_input_inventory"]:
        if item.get("item_type") != "competitor_evidence":
            continue
        if item.get("planned_action") == "exclude_user_page" or item.get(
            "is_user_page"
        ) is True:
            excluded_user_page_count += 1
            continue
        projected = _projectable_web_url(item.get("url") or item.get("text"))
        if projected is None:
            invalid_url_count += 1
            continue
        url, host_kind = projected
        row = by_url.setdefault(
            url,
            {
                "url": url,
                "candidate": True,
                "needs_fetch_validation": True,
                "host_kind": host_kind,
                "source_item_ids": [],
                "source_row_ids": [],
            },
        )
        row["source_item_ids"].append(item["item_id"])
        row["source_row_ids"].append(item["source_row_id"])
    urls: list[dict[str, Any]] = []
    for url in sorted(by_url):
        row = by_url[url]
        row["source_item_ids"] = sorted(set(row["source_item_ids"]))
        row["source_row_ids"] = sorted(set(row["source_row_ids"]))
        urls.append(row)
    result = {
        "schema_version": 1,
        "artifact_type": "seo_tz_competitor_url_projection",
        "source_binding": _source_binding(contract),
        "candidate_semantics": "candidate_urls_only",
        "fetch_validation_required": True,
        "urls": urls,
        "url_count": len(urls),
        "excluded_user_page_count": excluded_user_page_count,
        "invalid_url_count": invalid_url_count,
        "raw_payload_included": False,
    }
    result["projection_sha256"] = stable_hash(result)
    return result


def build_tz_topic_bootstrap(
    contract_or_path: dict[str, Any] | str | Path,
    *,
    limit: int = 12,
) -> dict[str, Any]:
    """Build a compact, non-authoritative topic intake from a normalized TZ."""

    if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= 50:
        raise ValueError("limit must be an integer from 1 to 50")
    contract = _hydrated_contract(contract_or_path)
    counts = Counter(
        str(item.get("item_type")) for item in contract["full_input_inventory"]
    )
    candidates: list[dict[str, Any]] = []
    seen: set[str] = set()
    ordered = sorted(
        contract["full_input_inventory"],
        key=lambda item: (
            _TOPIC_ITEM_PRIORITY.get(str(item.get("item_type")), 99),
            int(item.get("source_order") or 0),
            str(item.get("item_id") or ""),
        ),
    )
    for item in ordered:
        item_type = str(item.get("item_type"))
        if item_type not in _TOPIC_ITEM_PRIORITY:
            continue
        text = " ".join(str(item.get("text") or "").split())
        normalized = text.casefold()
        if not text or normalized in seen:
            continue
        seen.add(normalized)
        candidates.append(
            {
                "item_id": item["item_id"],
                "role": item_type,
                "text": text,
            }
        )
        if len(candidates) >= limit:
            break
    result = {
        "schema_version": 1,
        "artifact_type": "seo_tz_topic_bootstrap",
        "source_binding": _source_binding(contract),
        "seomeat_format": contract["seomeat_format"],
        "primary_topic_hint": candidates[0]["text"] if candidates else None,
        "topic_candidates": candidates,
        "topic_candidate_count": len(candidates),
        "inventory_counts_by_type": dict(sorted(counts.items())),
        "authoritative_brief": False,
        "requires_editorial_confirmation": True,
        "raw_payload_included": False,
    }
    result["bootstrap_sha256"] = stable_hash(result)
    return result

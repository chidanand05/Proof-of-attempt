"""
ingest.py — Internal monitoring ingestion endpoint.

POST /ingest  (internal use only, requires INGEST_SECRET header)

Allows external monitoring agents (e.g., Hyderabad vantage) to push
probe results into the same DynamoDB table.
"""

import json
import logging
from common import (
    logger, ok, err, options_response, utc_now_iso, ttl_days,
    get_table, PROBES_TABLE, INGEST_SECRET, safe_put, portal_ids,
)


def handler(event, context):
    if event.get("httpMethod") == "OPTIONS" or event.get("requestContext", {}).get("http", {}).get("method") == "OPTIONS":
        return options_response(event)

    # --- Validate secret ---
    headers = event.get("headers") or {}
    secret  = headers.get("x-ingest-secret") or headers.get("X-Ingest-Secret") or ""
    if not INGEST_SECRET or secret != INGEST_SECRET:
        logger.warning("Ingest: unauthorized attempt")
        return err("Unauthorized", 401, event)

    # --- Parse body ---
    try:
        body = json.loads(event.get("body") or "{}")
    except json.JSONDecodeError:
        return err("Invalid JSON body", 400, event)

    # --- Validate payload ---
    portal_id = body.get("portal_id")
    if not portal_id or portal_id not in portal_ids():
        return err("Invalid or missing portal_id", 400, event)

    is_available = body.get("is_available")
    if not isinstance(is_available, bool):
        return err("is_available must be a boolean", 400, event)

    vantage = body.get("vantage", "external")
    if len(vantage) > 50:
        return err("vantage too long", 400, event)

    observed_at = body.get("observed_at") or utc_now_iso()

    # --- Store observation ---
    table = get_table(PROBES_TABLE)
    item  = {
        "pk":           f"PORTAL#{portal_id}",
        "sk":           f"OBS#{observed_at}",
        "portal_id":    portal_id,
        "observed_at":  observed_at,
        "is_available": is_available,
        "http_status":  body.get("http_status"),
        "response_ms":  body.get("response_ms"),
        "tls_valid":    body.get("tls_valid"),
        "vantage":      vantage,
        "simulated":    False,
        "note":         "Public HTTPS homepage availability only.",
        "expires_at":   ttl_days(7),
    }
    if body.get("error_message"):
        item["error_message"] = str(body["error_message"])[:300]

    try:
        safe_put(table, item)
    except Exception as e:
        logger.error(f"Ingest DDB write failed: {e}")
        return err("Storage error", 500, event)

    logger.info(json.dumps({
        "event": "ingest_ok",
        "portal_id": portal_id,
        "vantage": vantage,
        "is_available": is_available,
    }))
    return ok({"stored": True, "portal_id": portal_id, "observed_at": observed_at}, event, 201)

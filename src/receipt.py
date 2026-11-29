"""
receipt.py — Receipt retrieval endpoint.

GET /receipt/{rid}

Returns the full receipt record including monitoring evidence,
hash chain metadata, and anchor status.
"""

import json
import logging
from common import (
    logger, ok, err, options_response,
    get_table, LEDGER_TABLE, ANCHOR_BUCKET,
    get_s3, _serializer, utc_now_iso, ist_date_str,
)
from datetime import datetime, timezone


def get_anchor_status(date_key: str) -> dict:
    """
    Check if a daily Merkle root has been generated for the given date.
    Returns anchor info or None.
    """
    s3 = get_s3()
    key = f"anchors/{date_key}/merkle-root.json"
    try:
        resp = s3.get_object(Bucket=ANCHOR_BUCKET, Key=key)
        data = json.loads(resp["Body"].read())
        return {
            "anchored":   True,
            "date":       date_key,
            "root_hash":  data.get("root_hash"),
            "leaf_count": data.get("leaf_count"),
            "generated_at": data.get("generated_at"),
            "s3_key":     key,
        }
    except s3.exceptions.NoSuchKey:
        return {"anchored": False, "date": date_key, "reason": "Anchor not yet generated for this date."}
    except Exception as e:
        logger.warning(f"get_anchor_status({date_key}): {e}")
        return {"anchored": False, "date": date_key, "reason": "Anchor status unavailable."}


def handler(event, context):
    if event.get("httpMethod") == "OPTIONS" or \
       event.get("requestContext", {}).get("http", {}).get("method") == "OPTIONS":
        return options_response(event)

    path_params = event.get("pathParameters") or {}
    rid = path_params.get("rid") or ""
    rid = rid.strip().upper()

    if not rid or not rid.startswith("POA-"):
        return err("Invalid or missing receipt ID", 400, event)

    table = get_table(LEDGER_TABLE)
    try:
        resp = table.get_item(Key={"pk": f"RID#{rid}", "sk": "RECEIPT"})
        item = resp.get("Item")
    except Exception as e:
        logger.error(f"receipt get_item failed: {e}")
        return err("Database error", 500, event)

    if not item:
        return err(f"Receipt '{rid}' not found", 404, event)

    # Get anchor status for the receipt's date
    date_key = str(item.get("dkey", ""))
    anchor   = get_anchor_status(date_key) if date_key else {"anchored": False, "reason": "Date not recorded"}

    # Build safe response — do NOT include private fields
    receipt = {
        "receipt_id":          str(item.get("rid", rid)),
        "portal_id":           str(item.get("portal_id", "")),
        "portal_name":         str(item.get("portal_name", "")),
        "incident_type":       str(item.get("incident_type", "")),
        "incident_timestamp":  str(item.get("incident_timestamp", "")),
        "report_timestamp":    str(item.get("report_timestamp", "")),
        "portal_status_at_time": str(item.get("portal_status_at_time", "UNKNOWN")),
        "monitoring_evidence": item.get("monitoring_evidence", []),
        "record_hash":         str(item.get("record_hash", "")),
        "previous_hash":       str(item.get("previous_hash", "")),
        "sequence_number":     int(item.get("sequence_number", 0)),
        "date_key":            date_key,
        "anchor":              anchor,
        "note":                "Payment details were not transmitted to this server and are not stored here.",
        "disclaimer":          "This receipt records monitoring observations and report metadata. It does not prove that a payment transaction failed or that an application was lost.",
    }

    return ok(receipt, event)

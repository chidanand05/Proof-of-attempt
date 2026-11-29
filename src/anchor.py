"""
anchor.py — Daily Merkle root generation.

Triggered by EventBridge at 01:00 IST (19:30 UTC previous day).
Collects all ledger records for yesterday (IST), builds a Merkle tree,
and stores the root in S3.
"""

import json
import logging
from datetime import datetime, timezone, timedelta
from boto3.dynamodb.conditions import Key

from common import (
    logger, utc_now_iso, ist_date_str, IST,
    get_table, LEDGER_TABLE, META_TABLE, ANCHOR_BUCKET,
    sha256_hex, canonical_json, build_merkle_tree,
    safe_put, get_s3,
)


def get_date_records(date_key: str) -> list:
    """Retrieve all ledger records for a given IST date, ordered by sequence."""
    table = get_table(LEDGER_TABLE)
    items = []
    kwargs = {
        "KeyConditionExpression": Key("pk").eq(f"DATE#{date_key}"),
        "ScanIndexForward": True,
    }
    while True:
        resp = table.query(**kwargs)
        items.extend(resp.get("Items", []))
        last = resp.get("LastEvaluatedKey")
        if not last:
            break
        kwargs["ExclusiveStartKey"] = last
    return items


def handler(event, context):
    """
    Generate and store the daily Merkle root.

    If event contains {"target_date": "YYYY-MM-DD"}, that date is used.
    Otherwise, yesterday in IST is used.
    """
    # Determine target date
    target_date = None
    if isinstance(event, dict):
        target_date = event.get("target_date")

    if not target_date:
        yesterday = datetime.now(IST) - timedelta(days=1)
        target_date = yesterday.strftime("%Y-%m-%d")

    logger.info(f"anchor: generating Merkle root for {target_date}")

    # --- Collect records ---
    records = get_date_records(target_date)

    if not records:
        logger.info(f"anchor: no records for {target_date} — skipping")
        return {"status": "skipped", "date": target_date, "reason": "No records found"}

    # --- Build Merkle tree ---
    # Sort by sequence_number to ensure deterministic order
    records.sort(key=lambda r: int(r.get("sequence_number", 0)))
    leaf_hashes = [str(r["record_hash"]) for r in records if r.get("record_hash")]

    if not leaf_hashes:
        logger.warning(f"anchor: records found but no hashes for {target_date}")
        return {"status": "error", "date": target_date, "reason": "Records have no hashes"}

    tree = build_merkle_tree(leaf_hashes)
    root_hash  = tree["root"]
    generated_at = utc_now_iso()

    anchor_doc = {
        "date":        target_date,
        "root_hash":   root_hash,
        "leaf_count":  len(leaf_hashes),
        "leaf_hashes": leaf_hashes,
        "levels":      tree["levels"],
        "generated_at": generated_at,
        "note":        "Daily Merkle root for Proof of Attempt ledger records.",
    }

    # --- Store in S3 ---
    s3  = get_s3()
    key = f"anchors/{target_date}/merkle-root.json"
    try:
        s3.put_object(
            Bucket=ANCHOR_BUCKET,
            Key=key,
            Body=json.dumps(anchor_doc, indent=2).encode("utf-8"),
            ContentType="application/json",
        )
        logger.info(f"anchor: stored root {root_hash} at s3://{ANCHOR_BUCKET}/{key}")
    except Exception as e:
        logger.error(f"anchor: S3 put failed: {e}")
        return {"status": "error", "date": target_date, "reason": str(e)}

    # --- Store anchor metadata in DynamoDB META table ---
    meta_table = get_table(META_TABLE)
    try:
        safe_put(meta_table, {
            "pk":          f"ANCHOR#{target_date}",
            "sk":          "MERKLE",
            "date":        target_date,
            "root_hash":   root_hash,
            "leaf_count":  len(leaf_hashes),
            "s3_key":      key,
            "s3_bucket":   ANCHOR_BUCKET,
            "generated_at": generated_at,
        })
    except Exception as e:
        logger.warning(f"anchor: META table write failed (non-critical): {e}")

    logger.info(json.dumps({
        "event":      "anchor_generated",
        "date":       target_date,
        "root_hash":  root_hash,
        "leaf_count": len(leaf_hashes),
    }))

    return {
        "status":     "ok",
        "date":       target_date,
        "root_hash":  root_hash,
        "leaf_count": len(leaf_hashes),
        "s3_key":     key,
    }

"""
report.py — Incident report submission and receipt generation.

POST /report

Receives: { portal_id, incident_type, incident_timestamp, description }
NOTE: payment_amount and transaction_id are NEVER transmitted here.
      They remain browser-local only.

P2 fix: All three DynamoDB writes (ledger record, rid-lookup record, chain-head
        update) are performed in a single TransactWriteItems call.

P1 fix: Each ledger item carries seq_gsi_pk = "CHAIN" and
        seq_gsi_sk = sequence_number for cross-date chain lookup.

Reliability fixes:
- Chain-head retrieval uses strongly consistent reads.
- DynamoDB errors are never silently treated as an empty chain.
- Monitoring query failures are never silently treated as missing evidence.
- Chain-head updates validate both previous hash and sequence number.
"""

import json
import time
import logging
from datetime import datetime, timezone, timedelta
from decimal import Decimal

from boto3.dynamodb.conditions import Key, Attr
from botocore.exceptions import ClientError

from common import (
    logger, ok, err, options_response,
    get_dynamodb, get_table, LEDGER_TABLE, META_TABLE, PROBES_TABLE,
    utc_now_iso, ist_date_str, generate_receipt_id,
    sha256_hex, canonical_json, _to_dynamodb,
    validate_report_payload, get_portal, load_portals,
)

GENESIS_HASH = sha256_hex("PROOF_OF_ATTEMPT_GENESIS_V1")
SEQ_GSI_PK_VAL = "CHAIN"


def get_recent_monitoring(
    portal_id: str,
    incident_ts: str,
    window_minutes: int = 15
) -> list:
    """
    Retrieve monitoring observations within ±window_minutes
    of the incident timestamp.

    Returns up to 5 observations, newest first.

    Raises exceptions when DynamoDB retrieval fails.
    An empty list means no matching observations were found.
    """

    table = get_table(PROBES_TABLE)

    dt = datetime.fromisoformat(
        incident_ts.replace("Z", "+00:00")
    )

    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)

    since = (
        dt - timedelta(minutes=window_minutes)
    ).strftime("%Y-%m-%dT%H:%M:%SZ")

    until = (
        dt + timedelta(minutes=window_minutes)
    ).strftime("%Y-%m-%dT%H:%M:%SZ")

    resp = table.query(
        KeyConditionExpression=(
            Key("pk").eq(f"PORTAL#{portal_id}") &
            Key("sk").between(
                f"OBS#{since}",
                f"OBS#{until}"
            )
        ),
        ScanIndexForward=False,
        Limit=5,
    )

    items = resp.get("Items", [])

    return [
        {
            "observed_at": str(o.get("observed_at", "")),
            "is_available": bool(o.get("is_available", False)),
            "http_status": (
                int(o["http_status"])
                if o.get("http_status") is not None
                else None
            ),
            "response_ms": (
                int(o["response_ms"])
                if o.get("response_ms") is not None
                else None
            ),
            "vantage": str(o.get("vantage", "unknown")),
            "simulated": bool(o.get("simulated", False)),
        }
        for o in items
    ]


def get_chain_head() -> tuple[str, int]:
    """
    Retrieve the current hash chain head from META table.

    Returns:
        (GENESIS_HASH, 0) only when no chain head exists.

    Uses ConsistentRead=True to avoid reading a stale chain head.

    Raises exceptions when DynamoDB retrieval fails.
    """

    table = get_table(META_TABLE)

    try:
        resp = table.get_item(
            Key={
                "pk": "CHAIN_HEAD",
                "sk": "HEAD",
            },
            ConsistentRead=True,
        )

        item = resp.get("Item")

        if not item:
            return GENESIS_HASH, 0

        if (
            "last_hash" not in item
            or "last_sequence" not in item
        ):
            raise RuntimeError(
                "Chain head record is incomplete"
            )

        return (
            str(item["last_hash"]),
            int(item["last_sequence"]),
        )

    except Exception:
        logger.exception(
            "Failed to retrieve DynamoDB chain head"
        )
        raise


def atomic_commit(
    ledger_item: dict,
    rid_item: dict,
    new_hash: str,
    new_sequence: int,
    prev_hash: str,
    prev_sequence: int,
    is_first_record: bool,
):
    """
    Write the ledger record, receipt lookup record, and
    chain-head update in one DynamoDB transaction.

    First record:
        Chain head must not already exist.

    Subsequent records:
        Both previous hash and previous sequence must match.

    Raises ClientError when the transaction fails.
    """

    ddb = get_dynamodb().meta.client

    ledger_tn = get_table(LEDGER_TABLE).name
    meta_tn = get_table(META_TABLE).name

    now = utc_now_iso()

    def ddb_item(d: dict) -> dict:
        return _to_dynamodb(d)

    if is_first_record:

        chain_head_op = {
            "Put": {
                "TableName": meta_tn,
                "Item": ddb_item({
                    "pk": "CHAIN_HEAD",
                    "sk": "HEAD",
                    "last_hash": new_hash,
                    "last_sequence": new_sequence,
                    "updated_at": now,
                }),
                "ConditionExpression": (
                    "attribute_not_exists(pk)"
                ),
            }
        }

    else:

        chain_head_op = {
            "Update": {
                "TableName": meta_tn,
                "Key": {
                    "pk": {"S": "CHAIN_HEAD"},
                    "sk": {"S": "HEAD"},
                },
                "UpdateExpression": (
                    "SET last_hash = :nh, "
                    "last_sequence = :ns, "
                    "updated_at = :ua"
                ),
                "ConditionExpression": (
                    "last_hash = :ph "
                    "AND last_sequence = :ps"
                ),
                "ExpressionAttributeValues": {
                    ":nh": {"S": new_hash},
                    ":ns": {"N": str(new_sequence)},
                    ":ua": {"S": now},
                    ":ph": {"S": prev_hash},
                    ":ps": {"N": str(prev_sequence)},
                },
            }
        }

    ddb.transact_write_items(
        TransactItems=[
            {
                "Put": {
                    "TableName": ledger_tn,
                    "Item": ddb_item(ledger_item),
                    "ConditionExpression": (
                        "attribute_not_exists(pk)"
                    ),
                }
            },
            {
                "Put": {
                    "TableName": ledger_tn,
                    "Item": ddb_item(rid_item),
                    "ConditionExpression": (
                        "attribute_not_exists(pk)"
                    ),
                }
            },
            chain_head_op,
        ]
    )


def handler(event, context):

    if (
        event.get("httpMethod") == "OPTIONS"
        or event.get(
            "requestContext", {}
        ).get(
            "http", {}
        ).get("method") == "OPTIONS"
    ):
        return options_response(event)

    # --------------------------------------------------
    # Parse request body
    # --------------------------------------------------

    try:
        body = json.loads(event.get("body") or "{}")

    except json.JSONDecodeError:
        return err(
            "Invalid JSON body",
            400,
            event
        )

    # --------------------------------------------------
    # Validate request
    # --------------------------------------------------

    validation_error = validate_report_payload(body)

    if validation_error:
        return err(
            validation_error,
            400,
            event
        )

    portal_id = body["portal_id"]
    incident_type = body["incident_type"]
    incident_ts = body["incident_timestamp"]

    description = str(
        body.get("description", "")
    )[:500].strip()

    report_ts = utc_now_iso()

    portal = get_portal(portal_id)

    # --------------------------------------------------
    # Retrieve monitoring evidence
    # --------------------------------------------------

    try:

        monitoring_evidence = get_recent_monitoring(
            portal_id,
            incident_ts
        )

    except ClientError:
        logger.exception(
            "DynamoDB monitoring retrieval failed"
        )

        return err(
            "Monitoring service temporarily unavailable",
            503,
            event
        )

    except Exception:
        logger.exception(
            "Unexpected monitoring retrieval failure"
        )

        return err(
            "Unable to retrieve monitoring evidence",
            500,
            event
        )

    portal_status_at_time = (
        "UNAVAILABLE"
        if not monitoring_evidence
        else (
            "DOWN"
            if not monitoring_evidence[0]["is_available"]
            else "UP"
        )
    )

    # --------------------------------------------------
    # Build canonical record
    # --------------------------------------------------

    canonical_record = {
        "portal_id": portal_id,
        "incident_type": incident_type,
        "incident_timestamp": incident_ts,
        "report_timestamp": report_ts,
        "description_hash": (
            sha256_hex(description)
            if description
            else ""
        ),
        "portal_status_at_time": portal_status_at_time,
        "monitoring_count": len(monitoring_evidence),
    }

    # --------------------------------------------------
    # Atomic ledger transaction with retry
    # --------------------------------------------------

    max_retries = 3

    for attempt in range(max_retries):

        try:

            prev_hash, prev_seq = get_chain_head()

            new_sequence = prev_seq + 1

            receipt_id = generate_receipt_id()

            date_key = ist_date_str()

            is_first = (
                prev_hash == GENESIS_HASH
                and prev_seq == 0
            )

            canon_str = canonical_json(
                canonical_record
            )

            record_hash = sha256_hex(
                prev_hash,
                canon_str
            )

            # Build ledger record

            ledger_item = {
                "pk": f"DATE#{date_key}",
                "sk": f"SEQ#{new_sequence:010d}",

                "rid": receipt_id,
                "dkey": date_key,

                "portal_id": portal_id,
                "portal_name": (
                    portal["name"]
                    if portal
                    else portal_id
                ),

                "incident_type": incident_type,
                "incident_timestamp": incident_ts,
                "report_timestamp": report_ts,

                "description_hash": (
                    canonical_record["description_hash"]
                ),

                "portal_status_at_time": (
                    portal_status_at_time
                ),

                "monitoring_evidence": (
                    monitoring_evidence
                ),

                "monitoring_count": len(
                    monitoring_evidence
                ),

                "canonical_record": canon_str,

                "record_hash": record_hash,
                "previous_hash": prev_hash,

                "sequence_number": new_sequence,
                "created_at": report_ts,

                # BySequence GSI attributes

                "seq_gsi_pk": SEQ_GSI_PK_VAL,
                "seq_gsi_sk": new_sequence,
            }

            # Build receipt lookup record

            rid_item = dict(ledger_item)

            rid_item["pk"] = f"RID#{receipt_id}"
            rid_item["sk"] = "RECEIPT"

            # Commit all three writes atomically

            atomic_commit(
                ledger_item,
                rid_item,
                record_hash,
                new_sequence,
                prev_hash,
                prev_seq,
                is_first,
            )

            break

        except ClientError as e:

            code = e.response.get(
                "Error", {}
            ).get("Code", "Unknown")

            if code == "TransactionCanceledException":

                reasons = e.response.get(
                    "CancellationReasons",
                    []
                )

                logger.warning(
                    "TransactWrite cancelled "
                    "(attempt %s): %s",
                    attempt + 1,
                    reasons,
                )

                if attempt < max_retries - 1:

                    time.sleep(
                        0.12 * (attempt + 1)
                    )

                    continue

                logger.error(
                    "TransactWrite failed after maximum retries"
                )

                return err(
                    "Server busy — please retry",
                    503,
                    event
                )

            logger.exception(
                "DynamoDB error during report submission"
            )

            return err(
                "Internal error generating receipt",
                500,
                event
            )

        except Exception:

            logger.exception(
                "Report handler error"
            )

            return err(
                "Internal error generating receipt",
                500,
                event
            )

    # --------------------------------------------------
    # Log successful submission
    # --------------------------------------------------

    logger.info(
        json.dumps({
            "event": "report_submitted",
            "receipt_id": receipt_id,
            "portal_id": portal_id,
            "incident_type": incident_type,
            "portal_status_at_time": (
                portal_status_at_time
            ),
            "monitoring_evidence_count": (
                len(monitoring_evidence)
            ),
            "sequence_number": new_sequence,
        })
    )

    # --------------------------------------------------
    # Return receipt response
    # --------------------------------------------------

    return ok(
        {
            "receipt_id": receipt_id,
            "record_hash": record_hash,
            "sequence_number": new_sequence,
            "report_timestamp": report_ts,
            "portal_id": portal_id,

            "portal_name": (
                portal["name"]
                if portal
                else portal_id
            ),

            "incident_type": incident_type,
            "incident_timestamp": incident_ts,

            "portal_status_at_time": (
                portal_status_at_time
            ),

            "monitoring_evidence": (
                monitoring_evidence
            ),

            "verification_url": (
                f"/verify/{receipt_id}"
            ),

            "note": (
                "This record reflects monitoring observations "
                "and report metadata only. Payment details "
                "were not transmitted to this server."
            ),
        },
        event,
        201
    )
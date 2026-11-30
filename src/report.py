"""
report.py — Incident report submission and receipt generation.

POST /report

Receives:
{
    portal_id,
    incident_type,
    incident_timestamp,
    description
}

Payment amount and transaction ID remain browser-local.

Features:
- Atomic three-operation DynamoDB transaction.
- SHA-256 hash-linked ledger.
- Receipt lookup record.
- Strongly consistent chain-head retrieval.
- Conditional chain-head updates.
- Safe low-level DynamoDB serialization.
- Transaction diagnostics.
"""

import json
import time
import logging
import boto3

from datetime import datetime, timezone, timedelta
from decimal import Decimal

from boto3.dynamodb.conditions import Key
from boto3.dynamodb.types import TypeSerializer
from botocore.exceptions import ClientError

from common import (
    logger,
    ok,
    err,
    options_response,
    get_dynamodb,
    get_table,
    LEDGER_TABLE,
    META_TABLE,
    PROBES_TABLE,
    utc_now_iso,
    ist_date_str,
    generate_receipt_id,
    sha256_hex,
    canonical_json,
    _to_dynamodb,
    validate_report_payload,
    get_portal,
    load_portals,
)


GENESIS_HASH = sha256_hex("PROOF_OF_ATTEMPT_GENESIS_V1")
SEQ_GSI_PK_VAL = "CHAIN"

_serializer = TypeSerializer()


# ============================================================
# DYNAMODB SERIALIZATION
# ============================================================

def serialize_value(value):
    """
    Convert a Python value into DynamoDB AttributeValue format.

    Prevent accidental double serialization.
    """

    if isinstance(value, dict) and len(value) == 1:
        attribute_type = next(iter(value))

        if attribute_type in {
            "S", "N", "B", "BOOL", "NULL",
            "M", "L", "SS", "NS", "BS"
        }:
            return value

    if isinstance(value, float):
        value = Decimal(str(value))

    return _serializer.serialize(value)


def serialize_item(item: dict) -> dict:
    """
    Serialize a complete Python dictionary for the
    low-level DynamoDB client.
    """

    converted = _to_dynamodb(item)

    serialized = {
        key: serialize_value(value)
        for key, value in converted.items()
    }

    # Validate DynamoDB primary keys.
    for key in ("pk", "sk"):

        if key not in serialized:
            raise ValueError(
                f"Missing DynamoDB key: {key}"
            )

        attribute_value = serialized[key]

        if not isinstance(attribute_value, dict):
            raise ValueError(
                f"Invalid DynamoDB key: {key}"
            )

        if "S" not in attribute_value:
            raise ValueError(
                f"DynamoDB key {key} must be a String. "
                f"Received: {list(attribute_value.keys())}"
            )

    return serialized


# ============================================================
# MONITORING EVIDENCE
# ============================================================

def get_recent_monitoring(
    portal_id: str,
    incident_ts: str,
    window_minutes: int = 15
) -> list:

    """
    Retrieve monitoring observations within
    +/- window_minutes of the incident timestamp.

    Returns up to five observations, newest first.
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

    response = table.query(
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

    items = response.get("Items", [])

    return [
        {
            "observed_at": str(
                observation.get("observed_at", "")
            ),

            "is_available": bool(
                observation.get("is_available", False)
            ),

            "http_status": (
                int(observation["http_status"])
                if observation.get("http_status") is not None
                else None
            ),

            "response_ms": (
                int(observation["response_ms"])
                if observation.get("response_ms") is not None
                else None
            ),

            "vantage": str(
                observation.get("vantage", "unknown")
            ),

            "simulated": bool(
                observation.get("simulated", False)
            ),
        }
        for observation in items
    ]


# ============================================================
# HASH CHAIN HEAD
# ============================================================

def get_chain_head() -> tuple[str, int]:

    """
    Retrieve the current chain head.

    Returns the genesis hash and sequence zero only
    when no chain-head record exists.

    Uses strongly consistent reads.
    """

    table = get_table(META_TABLE)

    try:

        response = table.get_item(
            Key={
                "pk": "CHAIN_HEAD",
                "sk": "HEAD",
            },
            ConsistentRead=True,
        )

        item = response.get("Item")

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


# ============================================================
# ATOMIC LEDGER COMMIT
# ============================================================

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
    Atomically execute:

    1. Insert main ledger record.
    2. Insert receipt lookup record.
    3. Update chain head.

    Uses the low-level DynamoDB client with explicit
    AttributeValue serialization.
    """

    # Use a standalone low-level client for pre-serialized transaction items.
    ddb = boto3.client(
        "dynamodb",
        region_name=get_dynamodb().meta.client.meta.region_name
    )

    ledger_tn = get_table(LEDGER_TABLE).name
    meta_tn = get_table(META_TABLE).name

    now = utc_now_iso()

    # --------------------------------------------------------
    # Build chain-head operation
    # --------------------------------------------------------

    if is_first_record:

        chain_head_op = {
            "Put": {
                "TableName": meta_tn,

                "Item": serialize_item({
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

                "Key": serialize_item({
                    "pk": "CHAIN_HEAD",
                    "sk": "HEAD",
                }),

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
                    ":nh": serialize_value(new_hash),
                    ":ns": serialize_value(new_sequence),
                    ":ua": serialize_value(now),
                    ":ph": serialize_value(prev_hash),
                    ":ps": serialize_value(prev_sequence),
                },
            }
        }

    # --------------------------------------------------------
    # Construct transaction operations
    # --------------------------------------------------------

    transact_items = [

        # Operation 1: Main ledger record

        {
            "Put": {
                "TableName": ledger_tn,

                "Item": serialize_item(ledger_item),

                "ConditionExpression": (
                    "attribute_not_exists(pk)"
                ),
            }
        },

        # Operation 2: Receipt lookup record

        {
            "Put": {
                "TableName": ledger_tn,

                "Item": serialize_item(rid_item),

                "ConditionExpression": (
                    "attribute_not_exists(pk)"
                ),
            }
        },

        # Operation 3: Chain-head operation

        chain_head_op,
    ]

    # --------------------------------------------------------
    # Validate serialized transaction keys
    # --------------------------------------------------------

    for index, operation in enumerate(transact_items):

        if "Put" in operation:

            item = operation["Put"]["Item"]

            logger.info(
                "Transaction operation %s: Put",
                index + 1
            )

            logger.info(
                "Transaction operation %s pk: %s",
                index + 1,
                json.dumps(item.get("pk"), default=str)
            )

            logger.info(
                "Transaction operation %s sk: %s",
                index + 1,
                json.dumps(item.get("sk"), default=str)
            )

            if "S" not in item.get("pk", {}):
                raise ValueError(
                    f"Transaction operation {index + 1}: "
                    "pk is not a DynamoDB String"
                )

            if "S" not in item.get("sk", {}):
                raise ValueError(
                    f"Transaction operation {index + 1}: "
                    "sk is not a DynamoDB String"
                )

        elif "Update" in operation:

            key = operation["Update"]["Key"]

            logger.info(
                "Transaction operation %s: Update",
                index + 1
            )

            logger.info(
                "Transaction operation %s key: %s",
                index + 1,
                json.dumps(key, default=str)
            )

    # --------------------------------------------------------
    # Transaction diagnostics
    # --------------------------------------------------------

    logger.info(
        "========== TRANSACTION DIAGNOSTICS =========="
    )

    logger.info(
        "DynamoDB region: %s",
        ddb.meta.region_name
    )

    logger.info(
        "Ledger table: %s",
        ledger_tn
    )

    logger.info(
        "Meta table: %s",
        meta_tn
    )

    logger.info(
        "First record: %s",
        is_first_record
    )

    logger.info(
        "Previous sequence: %s",
        prev_sequence
    )

    logger.info(
        "New sequence: %s",
        new_sequence
    )

    logger.info(
        "Transaction operation count: %s",
        len(transact_items)
    )

    logger.info(
        "========== END TRANSACTION DIAGNOSTICS =========="
    )

    # --------------------------------------------------------
    # Execute transaction
    # --------------------------------------------------------

    try:

        ddb.transact_write_items(
            TransactItems=transact_items
        )

        logger.info(
            "Atomic ledger transaction completed successfully."
        )

    except ClientError as exc:

        logger.exception(
            "DynamoDB atomic transaction failed."
        )

        logger.error(
            "DynamoDB error response: %s",
            json.dumps(
                exc.response,
                default=str
            )
        )

        raise


# ============================================================
# REPORT API HANDLER
# ============================================================

def handler(event, context):

    # --------------------------------------------------------
    # Handle OPTIONS
    # --------------------------------------------------------

    if (
        event.get("httpMethod") == "OPTIONS"
        or event.get(
            "requestContext", {}
        ).get(
            "http", {}
        ).get("method") == "OPTIONS"
    ):

        return options_response(event)

    # --------------------------------------------------------
    # Parse request body
    # --------------------------------------------------------

    try:

        body = json.loads(
            event.get("body") or "{}"
        )

    except json.JSONDecodeError:

        return err(
            "Invalid JSON body",
            400,
            event
        )

    # --------------------------------------------------------
    # Validate payload
    # --------------------------------------------------------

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

    # --------------------------------------------------------
    # Retrieve monitoring evidence
    # --------------------------------------------------------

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

    # --------------------------------------------------------
    # Determine portal status
    # --------------------------------------------------------

    portal_status_at_time = (

        "UNAVAILABLE"

        if not monitoring_evidence

        else (

            "DOWN"

            if not monitoring_evidence[0]["is_available"]

            else "UP"
        )
    )

    # --------------------------------------------------------
    # Build canonical record
    # --------------------------------------------------------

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

    # --------------------------------------------------------
    # Atomic ledger transaction with retry
    # --------------------------------------------------------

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

            # ------------------------------------------------
            # Build main ledger record
            # ------------------------------------------------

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

                "seq_gsi_pk": SEQ_GSI_PK_VAL,

                "seq_gsi_sk": new_sequence,
            }

            # ------------------------------------------------
            # Build receipt lookup record
            # ------------------------------------------------

            rid_item = dict(ledger_item)

            rid_item["pk"] = f"RID#{receipt_id}"

            rid_item["sk"] = "RECEIPT"

            # ------------------------------------------------
            # Execute atomic transaction
            # ------------------------------------------------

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

        # ----------------------------------------------------
        # DynamoDB transaction error
        # ----------------------------------------------------

        except ClientError as exc:

            error_code = exc.response.get(
                "Error", {}
            ).get("Code", "Unknown")

            if error_code == "TransactionCanceledException":

                reasons = exc.response.get(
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

        # ----------------------------------------------------
        # Unexpected error
        # ----------------------------------------------------

        except Exception:

            logger.exception(
                "Report handler error"
            )

            return err(
                "Internal error generating receipt",
                500,
                event
            )

    # --------------------------------------------------------
    # Log successful submission
    # --------------------------------------------------------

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

    # --------------------------------------------------------
    # Return receipt response
    # --------------------------------------------------------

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
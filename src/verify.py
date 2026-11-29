"""
verify.py — Receipt verification endpoint.

GET /verify/{rid}

Performs full hash-chain verification:

1. Retrieves the receipt from DynamoDB using RID lookup.
2. Retrieves the previous record using the BySequence GSI.
3. Retries GSI lookup to account for eventual consistency.
4. Recomputes record_hash = SHA-256(previous_hash || canonical_record).
5. Compares computed hash with stored hash.
6. Checks daily Merkle anchor:
   - Loads anchor from S3.
   - Recomputes Merkle root from stored leaf_hashes.
   - Confirms recomputed root matches published root.
   - Confirms receipt hash is a leaf in that set.

Reliability improvements:
- Strongly consistent DynamoDB reads where supported.
- Bounded retries for eventually consistent GSI lookups.
- Distinguishes unavailable previous records from broken chains.
- Distinguishes missing anchors from AWS infrastructure errors.
"""

import json
import time

from botocore.exceptions import ClientError
from boto3.dynamodb.conditions import Key

from common import (
    logger,
    ok,
    err,
    options_response,
    get_table,
    LEDGER_TABLE,
    ANCHOR_BUCKET,
    sha256_hex,
    build_merkle_tree,
    get_s3,
    utc_now_iso,
)

GENESIS_HASH = sha256_hex("PROOF_OF_ATTEMPT_GENESIS_V1")
SEQ_GSI_PK_VAL = "CHAIN"

GSI_MAX_RETRIES = 3
GSI_RETRY_DELAY = 0.15


def get_receipt_by_rid(rid: str) -> dict | None:
    """
    Retrieve a receipt using a strongly consistent DynamoDB read.

    Returns None only when the receipt does not exist.
    AWS errors are propagated to the caller.
    """

    table = get_table(LEDGER_TABLE)

    resp = table.get_item(
        Key={
            "pk": f"RID#{rid}",
            "sk": "RECEIPT",
        },
        ConsistentRead=True,
    )

    return resp.get("Item")


def get_prev_record_by_sequence(
    sequence_number: int
) -> dict | None:
    """
    Retrieve the previous ledger record using the BySequence GSI.

    The GSI uses:
        seq_gsi_pk = CHAIN
        seq_gsi_sk = sequence_number

    GSI queries are eventually consistent.

    Therefore, retry a missing result before declaring the
    previous record unavailable.

    Returns:
        Previous ledger item if found.
        None if the record is still unavailable after retries.

    Raises:
        Exceptions when DynamoDB operations fail.
    """

    if sequence_number <= 1:
        return None

    table = get_table(LEDGER_TABLE)

    prev_seq = sequence_number - 1

    for attempt in range(GSI_MAX_RETRIES):

        resp = table.query(
            IndexName="BySequence",
            KeyConditionExpression=(
                Key("seq_gsi_pk").eq(SEQ_GSI_PK_VAL)
                &
                Key("seq_gsi_sk").eq(prev_seq)
            ),
            Limit=1,
        )

        keys_only = resp.get("Items", [])

        if keys_only:

            pk = keys_only[0]["pk"]
            sk = keys_only[0]["sk"]

            full = table.get_item(
                Key={
                    "pk": pk,
                    "sk": sk,
                },
                ConsistentRead=True,
            )

            item = full.get("Item")

            if item:
                return item

        if attempt < GSI_MAX_RETRIES - 1:

            logger.warning(
                "Previous record sequence %s not yet visible "
                "in GSI. Retry %s/%s",
                prev_seq,
                attempt + 1,
                GSI_MAX_RETRIES,
            )

            time.sleep(GSI_RETRY_DELAY * (attempt + 1))

    logger.warning(
        "Previous record sequence %s remains unavailable "
        "after %s attempts",
        prev_seq,
        GSI_MAX_RETRIES,
    )

    return None


def get_anchor_data(date_key: str) -> dict | None:
    """
    Retrieve the daily Merkle anchor document from S3.

    Returns None only when the anchor object does not exist.

    Other S3 errors are propagated instead of being
    silently interpreted as a missing anchor.
    """

    s3 = get_s3()

    key = f"anchors/{date_key}/merkle-root.json"

    try:

        resp = s3.get_object(
            Bucket=ANCHOR_BUCKET,
            Key=key,
        )

        return json.loads(
            resp["Body"].read()
        )

    except ClientError as e:

        error_code = e.response.get(
            "Error", {}
        ).get("Code", "")

        status_code = e.response.get(
            "ResponseMetadata", {}
        ).get("HTTPStatusCode")

        if error_code in (
            "NoSuchKey",
            "NotFound",
            "404",
        ) or status_code == 404:

            return None

        logger.exception(
            "S3 anchor retrieval failed for %s",
            key,
        )

        raise

    except Exception:

        logger.exception(
            "Unexpected anchor retrieval error for %s",
            key,
        )

        raise


def verify_anchor(
    anchor_data: dict,
    stored_hash: str
) -> dict:
    """
    Perform full Merkle anchor verification.

    Steps:
    1. Extract leaf_hashes.
    2. Recompute the Merkle root.
    3. Compare against published root.
    4. Check receipt hash membership.

    Returns:
        root_match
        hash_in_leaves
        published_root
        recomputed_root
        leaf_count
        note
    """

    published_root = str(
        anchor_data.get("root_hash", "")
    )

    leaf_hashes = list(
        anchor_data.get("leaf_hashes", [])
    )

    leaf_count = len(leaf_hashes)

    if not leaf_hashes:

        return {
            "root_match": False,
            "hash_in_leaves": False,
            "published_root": published_root,
            "recomputed_root": "",
            "leaf_count": 0,
            "note": (
                "Anchor document contains no leaf hashes. "
                "Verification cannot be completed."
            ),
        }

    tree = build_merkle_tree(leaf_hashes)

    recomputed_root = tree["root"]

    root_match = (
        recomputed_root == published_root
    )

    hash_in_leaves = (
        stored_hash in leaf_hashes
    )

    if not root_match:

        note = (
            "Recomputed Merkle root does not match "
            "the published root. The anchor document "
            "may have been tampered with."
        )

    elif hash_in_leaves:

        note = (
            f"Merkle root recomputation confirmed. "
            f"Receipt hash found in {leaf_count} leaves."
        )

    else:

        note = (
            f"Merkle root recomputation confirmed, "
            f"but receipt hash was not found among "
            f"{leaf_count} leaves. The receipt may "
            f"have been created after the anchor "
            f"was generated."
        )

    return {
        "root_match": root_match,
        "hash_in_leaves": hash_in_leaves,
        "published_root": published_root,
        "recomputed_root": recomputed_root,
        "leaf_count": leaf_count,
        "note": note,
    }


def handler(event, context):

    # --------------------------------------------------
    # Handle CORS preflight
    # --------------------------------------------------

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
    # Extract receipt ID
    # --------------------------------------------------

    path_params = (
        event.get("pathParameters") or {}
    )

    rid = (
        path_params.get("rid") or ""
    ).strip().upper()

    if not rid or not rid.startswith("POA-"):

        return err(
            "Invalid or missing receipt ID",
            400,
            event,
        )

    # --------------------------------------------------
    # Step 1: Retrieve receipt
    # --------------------------------------------------

    try:

        item = get_receipt_by_rid(rid)

    except Exception:

        logger.exception(
            "Failed to retrieve receipt %s",
            rid,
        )

        return err(
            "Receipt verification service temporarily unavailable",
            503,
            event,
        )

    if not item:

        return ok(
            {
                "receipt_id": rid,
                "outcome": "NOT_FOUND",
                "valid": False,
                "explanation": (
                    "No receipt with this ID was found "
                    "in the database."
                ),
            },
            event,
        )

    stored_hash = str(
        item.get("record_hash", "")
    )

    prev_hash = str(
        item.get("previous_hash", "")
    )

    canon_str = str(
        item.get("canonical_record", "")
    )

    seq_num = int(
        item.get("sequence_number", 0)
    )

    date_key = str(
        item.get("dkey", "")
    )

    # --------------------------------------------------
    # Step 2: Recompute expected hash
    # --------------------------------------------------

    if not canon_str:

        return ok(
            {
                "receipt_id": rid,
                "outcome": "INCOMPLETE",
                "valid": False,
                "explanation": (
                    "Canonical record data is missing. "
                    "Verification cannot be completed."
                ),
            },
            event,
        )

    expected_hash = sha256_hex(
        prev_hash,
        canon_str,
    )

    hash_match = (
        expected_hash == stored_hash
    )

    # --------------------------------------------------
    # Step 3: Verify previous-record linkage
    # --------------------------------------------------

    prev_linkage_ok = True

    prev_linkage_unavailable = False

    prev_linkage_note = (
        "Genesis record — no previous record expected."
    )

    if seq_num == 1:

        if prev_hash == GENESIS_HASH:

            prev_linkage_ok = True

            prev_linkage_note = (
                "Genesis record — previous hash matches "
                "the expected genesis constant."
            )

        else:

            prev_linkage_ok = False

            prev_linkage_note = (
                "First record but previous_hash does not "
                "match the genesis constant."
            )

    elif seq_num > 1:

        try:

            prev_item = get_prev_record_by_sequence(
                seq_num
            )

        except Exception:

            logger.exception(
                "Previous record retrieval failed "
                "for receipt %s",
                rid,
            )

            return err(
                "Chain verification service temporarily unavailable",
                503,
                event,
            )

        if prev_item:

            prev_stored_hash = str(
                prev_item.get("record_hash", "")
            )

            if prev_stored_hash == prev_hash:

                prev_linkage_ok = True

                prev_linkage_note = (
                    "Previous record hash matches chain "
                    "linkage. Verified via global sequence index."
                )

            else:

                prev_linkage_ok = False

                prev_linkage_note = (
                    "Previous record hash does not match "
                    "stored linkage. Chain may be broken "
                    "or the record may have been modified."
                )

        else:

            prev_linkage_ok = False

            prev_linkage_unavailable = True

            prev_linkage_note = (
                f"Previous record sequence {seq_num - 1} "
                "could not be retrieved after bounded retries. "
                "Chain linkage is currently unverifiable. "
                "This is not sufficient evidence of tampering."
            )

    else:

        prev_linkage_ok = False

        prev_linkage_note = (
            "Sequence number is 0 or missing. "
            "Record data is inconsistent."
        )

    # --------------------------------------------------
    # Step 4: Retrieve and verify Merkle anchor
    # --------------------------------------------------

    try:

        anchor_data = get_anchor_data(
            date_key
        )

    except Exception:

        logger.exception(
            "Anchor verification service failed "
            "for receipt %s",
            rid,
        )

        return err(
            "Anchor verification service temporarily unavailable",
            503,
            event,
        )

    anchor_available = (
        anchor_data is not None
    )

    anchor_result = None

    anchor_note = (
        "Anchor not yet generated for this date "
        "(generated at 01:00 IST)."
    )

    if anchor_data:

        anchor_result = verify_anchor(
            anchor_data,
            stored_hash,
        )

        anchor_note = anchor_result["note"]

    # --------------------------------------------------
    # Step 5: Determine verification results
    # --------------------------------------------------

    root_match = (
        anchor_result["root_match"]
        if anchor_result
        else False
    )

    hash_in_leaves = (
        anchor_result["hash_in_leaves"]
        if anchor_result
        else False
    )

    anchor_verified = (
        anchor_available
        and root_match
        and hash_in_leaves
    )

    chain_ok = (
        hash_match
        and prev_linkage_ok
    )

    # --------------------------------------------------
    # Step 6: Determine final outcome
    # --------------------------------------------------

    if not hash_match:

        outcome = "HASH_MISMATCH"

        explanation = (
            "The recomputed hash does not match "
            "the stored hash. Record content may "
            "have been modified."
        )

    elif prev_linkage_unavailable:

        outcome = "CHAIN_UNVERIFIABLE"

        explanation = (
            "The receipt hash matches its canonical record, "
            "but the previous ledger record could not be "
            "retrieved after retries. Chain integrity cannot "
            "currently be fully confirmed. This does not "
            "establish that tampering occurred."
        )

    elif not prev_linkage_ok:

        outcome = "CHAIN_BROKEN"

        explanation = (
            "The hash chain linkage to the previous record "
            "is inconsistent. This may indicate tampering "
            "or a database inconsistency."
        )

    elif anchor_verified:

        outcome = "VERIFIED"

        explanation = (
            "Hash chain integrity confirmed. Merkle root "
            "recomputed and verified. Receipt hash confirmed "
            "in the daily anchor."
        )

    elif anchor_available and not root_match:

        outcome = "ANCHOR_ROOT_MISMATCH"

        explanation = (
            "Hash chain integrity confirmed, but the Merkle "
            "anchor root does not match recomputation from "
            "its leaves. The anchor document may have "
            "been tampered with."
        )

    elif (
        anchor_available
        and root_match
        and not hash_in_leaves
    ):

        outcome = "CHAIN_OK_ANCHOR_MISMATCH"

        explanation = (
            "Hash chain integrity confirmed and Merkle root "
            "verified, but this receipt hash was not found "
            "among the anchor leaves. The receipt may have "
            "been submitted after the anchor was generated."
        )

    elif chain_ok and not anchor_available:

        outcome = "CHAIN_OK_ANCHOR_PENDING"

        explanation = (
            "Hash chain integrity confirmed. The daily "
            "Merkle anchor has not yet been generated "
            "for this date."
        )

    else:

        outcome = "INCOMPLETE"

        explanation = (
            "Verification could not be fully completed."
        )

    valid = outcome in (
        "VERIFIED",
        "CHAIN_OK_ANCHOR_PENDING",
    )

    # --------------------------------------------------
    # Step 7: Log verification result
    # --------------------------------------------------

    logger.info(
        json.dumps(
            {
                "event": "verify_result",
                "receipt_id": rid,
                "outcome": outcome,
                "hash_match": hash_match,
                "prev_linkage": prev_linkage_ok,
                "prev_linkage_unavailable": (
                    prev_linkage_unavailable
                ),
                "anchor_available": anchor_available,
                "root_match": root_match,
                "hash_in_leaves": hash_in_leaves,
            }
        )
    )

    # --------------------------------------------------
    # Step 8: Build response
    # --------------------------------------------------

    response = {

        "receipt_id": rid,

        "outcome": outcome,

        "valid": valid,

        # Chain integrity

        "hash_match": hash_match,

        "hash_expected": expected_hash,

        "hash_stored": stored_hash,

        "prev_linkage_ok": prev_linkage_ok,

        "prev_linkage_note": prev_linkage_note,

        # Anchor integrity

        "anchor_available": anchor_available,

        "anchor_root_match": root_match,

        "anchor_contains_hash": hash_in_leaves,

        "anchor_note": anchor_note,

        # Metadata

        "sequence_number": seq_num,

        "date_key": date_key,

        "explanation": explanation,

        "verified_at": utc_now_iso(),

        "disclaimer": (
            "Hash chain verification confirms record "
            "integrity only. It does not prove the truth "
            "of user-submitted description fields."
        ),
    }

    # Include anchor detail when available

    if anchor_result:

        response["anchor_detail"] = {

            "published_root": (
                anchor_result["published_root"]
            ),

            "recomputed_root": (
                anchor_result["recomputed_root"]
            ),

            "leaf_count": (
                anchor_result["leaf_count"]
            ),

            "root_match": (
                anchor_result["root_match"]
            ),
        }

    return ok(
        response,
        event,
    )
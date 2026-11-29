"""
common.py — Shared utilities for Proof of Attempt Lambda functions.

Provides: responses, hashing, timestamp helpers, validation, DynamoDB clients.
"""

import os
import json
import hashlib
import logging
import time
from datetime import datetime, timezone, timedelta
from decimal import Decimal

import boto3
from boto3.dynamodb.conditions import Key, Attr

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
logger = logging.getLogger()
logger.setLevel(logging.INFO)

# ---------------------------------------------------------------------------
# Environment variables (set in SAM template)
# ---------------------------------------------------------------------------
PROBES_TABLE   = os.environ.get("PROBES_TABLE",  "poa-probes")
LEDGER_TABLE   = os.environ.get("LEDGER_TABLE",  "poa-ledger")
META_TABLE     = os.environ.get("META_TABLE",     "poa-meta")
ANCHOR_BUCKET  = os.environ.get("ANCHOR_BUCKET", "poa-anchors")
INGEST_SECRET  = os.environ.get("INGEST_SECRET", "")
DEMO_SECRET    = os.environ.get("DEMO_SECRET",   "")
FRONTEND_ORIGIN = os.environ.get("FRONTEND_ORIGIN", "*")
PORTALS_FILE   = os.environ.get("PORTALS_FILE",  os.path.join(os.path.dirname(__file__), "portals.json"))

# ---------------------------------------------------------------------------
# AWS clients (lazy singletons)
# ---------------------------------------------------------------------------
_dynamodb = None
_s3       = None

def get_dynamodb():
    global _dynamodb
    if _dynamodb is None:
        _dynamodb = boto3.resource("dynamodb")
    return _dynamodb

def get_s3():
    global _s3
    if _s3 is None:
        _s3 = boto3.client("s3")
    return _s3

def get_table(name: str):
    return get_dynamodb().Table(name)

# ---------------------------------------------------------------------------
# CORS helpers
# ---------------------------------------------------------------------------
def cors_headers(origin: str = None) -> dict:
    allowed = FRONTEND_ORIGIN
    # Echo back a specific origin if provided and matches allowed pattern
    if origin and (allowed == "*" or origin == allowed):
        allowed = origin
    return {
        "Access-Control-Allow-Origin":  allowed,
        "Access-Control-Allow-Headers": "Content-Type,X-Demo-Key,X-Ingest-Secret",
        "Access-Control-Allow-Methods": "GET,POST,OPTIONS",
        "Access-Control-Max-Age":       "86400",
    }

def get_origin(event: dict) -> str:
    headers = event.get("headers") or {}
    return headers.get("origin") or headers.get("Origin") or ""

# ---------------------------------------------------------------------------
# Standard API response builders
# ---------------------------------------------------------------------------
def ok(body: dict, event: dict = None, status: int = 200) -> dict:
    return {
        "statusCode": status,
        "headers": {**cors_headers(get_origin(event) if event else None), "Content-Type": "application/json"},
        "body": json.dumps(body, default=_serializer),
    }

def err(message: str, status: int = 400, event: dict = None) -> dict:
    return {
        "statusCode": status,
        "headers": {**cors_headers(get_origin(event) if event else None), "Content-Type": "application/json"},
        "body": json.dumps({"error": message}),
    }

def options_response(event: dict = None) -> dict:
    return {
        "statusCode": 204,
        "headers": cors_headers(get_origin(event) if event else None),
        "body": "",
    }

# ---------------------------------------------------------------------------
# JSON serializer that handles Decimal (DynamoDB returns Decimal)
# ---------------------------------------------------------------------------
def _serializer(obj):
    if isinstance(obj, Decimal):
        return int(obj) if obj == int(obj) else float(obj)
    raise TypeError(f"Type {type(obj)} not serializable")

# ---------------------------------------------------------------------------
# Timestamp helpers
# ---------------------------------------------------------------------------
IST = timezone(timedelta(hours=5, minutes=30))

def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

def ist_date_str(dt: datetime = None) -> str:
    """Return YYYY-MM-DD in IST for a given UTC datetime (defaults to now)."""
    if dt is None:
        dt = datetime.now(timezone.utc)
    ist_dt = dt.astimezone(IST)
    return ist_dt.strftime("%Y-%m-%d")

def unix_ms() -> int:
    return int(time.time() * 1000)

def ttl_days(days: int) -> int:
    """Return Unix timestamp N days from now (for DynamoDB TTL)."""
    return int(time.time()) + days * 86400

# ---------------------------------------------------------------------------
# Cryptographic hashing
# ---------------------------------------------------------------------------
def sha256_hex(*parts: str) -> str:
    """
    Compute SHA-256 of the concatenation of all string parts (UTF-8 encoded).
    Used for hash chain: sha256_hex(prev_hash, canonical_record_json)
    """
    h = hashlib.sha256()
    for part in parts:
        h.update(part.encode("utf-8"))
    return h.hexdigest()

def canonical_json(obj: dict) -> str:
    """
    Deterministic JSON serialization: sorted keys, no extra whitespace.
    Equivalent to RFC 8785 for simple nested dicts without special Unicode.
    """
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True)

# ---------------------------------------------------------------------------
# Portal configuration loader
# ---------------------------------------------------------------------------
_portals_cache = None

def load_portals() -> list:
    global _portals_cache
    if _portals_cache is not None:
        return _portals_cache
    try:
        with open(PORTALS_FILE, "r", encoding="utf-8") as f:
            _portals_cache = json.load(f)
    except Exception as e:
        logger.error(f"Failed to load portals.json: {e}")
        _portals_cache = []
    return _portals_cache

def portal_ids() -> set:
    return {p["id"] for p in load_portals()}

def get_portal(portal_id: str) -> dict | None:
    for p in load_portals():
        if p["id"] == portal_id:
            return p
    return None

# ---------------------------------------------------------------------------
# Input validation helpers
# ---------------------------------------------------------------------------
VALID_INCIDENT_TYPES = {
    "PAYMENT_FAILED",
    "PAYMENT_DEDUCTED_NOT_UPDATED",
    "APPLICATION_SUBMISSION_FAILED",
    "PORTAL_UNAVAILABLE",
    "OTHER",
}

def validate_report_payload(body: dict) -> str | None:
    """
    Returns an error message string if validation fails, or None if valid.
    NOTE: payment_amount and transaction_id are intentionally NOT validated
    here because they must NEVER be transmitted to the backend.
    """
    portal_id = body.get("portal_id")
    if not portal_id or portal_id not in portal_ids():
        return f"Invalid portal_id. Must be one of: {sorted(portal_ids())}"

    incident_type = body.get("incident_type")
    if not incident_type or incident_type not in VALID_INCIDENT_TYPES:
        return f"Invalid incident_type. Must be one of: {sorted(VALID_INCIDENT_TYPES)}"

    incident_ts = body.get("incident_timestamp")
    if not incident_ts or not isinstance(incident_ts, str) or len(incident_ts) < 10:
        return "incident_timestamp is required (ISO8601 string)."

    description = body.get("description", "")
    if description and len(description) > 1000:
        return "description must be 1000 characters or fewer."

    # Explicit checks: reject payment details if accidentally included
    for forbidden in ("payment_amount", "transaction_id", "upi_ref", "bank_ref"):
        if forbidden in body:
            return f"Field '{forbidden}' must not be transmitted to the server. Keep payment details in the browser."

    return None  # valid

# ---------------------------------------------------------------------------
# Receipt ID generation
# ---------------------------------------------------------------------------
import secrets
import string

def generate_receipt_id() -> str:
    """
    Generate a URL-safe receipt ID: POA-YYYYMMDD-<8 uppercase alphanum>
    Example: POA-20240115-A3B7C2D1
    """
    today = datetime.now(IST).strftime("%Y%m%d")
    suffix = "".join(secrets.choice(string.ascii_uppercase + string.digits) for _ in range(8))
    return f"POA-{today}-{suffix}"

# ---------------------------------------------------------------------------
# DynamoDB safe attribute helpers
# ---------------------------------------------------------------------------
def safe_put(table, item: dict):
    """Put item, converting float to Decimal for DynamoDB compatibility."""
    return table.put_item(Item=_to_dynamodb(item))

def _to_dynamodb(obj):
    if isinstance(obj, dict):
        return {k: _to_dynamodb(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_to_dynamodb(v) for v in obj]
    if isinstance(obj, float):
        return Decimal(str(obj))
    return obj

# ---------------------------------------------------------------------------
# Merkle tree helpers
# ---------------------------------------------------------------------------
def build_merkle_tree(leaf_hashes: list[str]) -> dict:
    """
    Build a binary Merkle tree from a list of leaf hashes (hex strings).
    Odd nodes are duplicated (standard Bitcoin-style).
    Returns: { root: str, leaves: list[str], levels: list[list[str]] }
    """
    if not leaf_hashes:
        return {"root": sha256_hex("EMPTY_TREE"), "leaves": [], "levels": []}

    leaves = list(leaf_hashes)
    levels = [leaves[:]]
    current = leaves[:]

    while len(current) > 1:
        if len(current) % 2 == 1:
            current.append(current[-1])  # duplicate last node for odd count
        next_level = []
        for i in range(0, len(current), 2):
            parent = sha256_hex(current[i], current[i + 1])
            next_level.append(parent)
        levels.append(next_level[:])
        current = next_level

    return {"root": current[0], "leaves": leaves, "levels": levels}

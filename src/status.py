"""
status.py — Portal status endpoint.

GET /status            → all portals, last 60 minutes
GET /status/{id}       → single portal history
"""

import json
import logging
from datetime import datetime, timezone, timedelta
from decimal import Decimal
from boto3.dynamodb.conditions import Key

from common import (
    logger, ok, err, options_response, get_table, PROBES_TABLE,
    load_portals, get_portal, utc_now_iso, _serializer,
)


def _iso_60min_ago() -> str:
    dt = datetime.now(timezone.utc) - timedelta(minutes=60)
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def get_history_for_portal(portal_id: str, since_iso: str) -> list:
    """Return observations for one portal in the last 60 minutes, newest first."""
    table = get_table(PROBES_TABLE)
    resp  = table.query(
        KeyConditionExpression=(
            Key("pk").eq(f"PORTAL#{portal_id}") &
            Key("sk").gte(f"OBS#{since_iso}")
        ),
        ScanIndexForward=False,  # newest first
        Limit=100,
    )
    return resp.get("Items", [])


def summarise_portal(portal: dict, observations: list) -> dict:
    """Build a portal status summary from raw observations."""
    if not observations:
        return {
            "portal_id":    portal["id"],
            "name":         portal["name"],
            "url":          portal["url"],
            "current_status": "NO_DATA",
            "last_checked":   None,
            "last_available": None,
            "consecutive_failures": 0,
            "history":      [],
            "note":         "No recent observations. Monitoring may be initializing.",
        }

    latest = observations[0]
    # Find last available
    last_available = next(
        (o["observed_at"] for o in observations if o.get("is_available")), None
    )
    # Count consecutive failures from most recent
    consecutive_failures = 0
    for obs in observations:
        if obs.get("is_available"):
            break
        consecutive_failures += 1

    # Build compact history list (last 24 items for sparkline)
    history = [
        {
            "observed_at":  o.get("observed_at"),
            "is_available": o.get("is_available"),
            "http_status":  int(o["http_status"]) if o.get("http_status") is not None else None,
            "response_ms":  int(o["response_ms"]) if o.get("response_ms") is not None else None,
            "simulated":    o.get("simulated", False),
        }
        for o in observations[:24]
    ]

    return {
        "portal_id":    portal["id"],
        "name":         portal["name"],
        "url":          portal["url"],
        "current_status": "UP" if latest.get("is_available") else "DOWN",
        "last_checked": latest.get("observed_at"),
        "last_available": last_available,
        "http_status":  int(latest["http_status"]) if latest.get("http_status") is not None else None,
        "response_ms":  int(latest["response_ms"]) if latest.get("response_ms") is not None else None,
        "consecutive_failures": consecutive_failures,
        "history":      history,
        "note":         "Homepage availability only. Does not reflect payment or application service status.",
    }


def handler(event, context):
    if event.get("httpMethod") == "OPTIONS" or \
       event.get("requestContext", {}).get("http", {}).get("method") == "OPTIONS":
        return options_response(event)

    # Determine if single-portal or all-portals
    path_params = event.get("pathParameters") or {}
    portal_id   = path_params.get("id")
    since       = _iso_60min_ago()
    portals     = load_portals()

    if portal_id:
        portal = get_portal(portal_id)
        if not portal:
            return err(f"Portal '{portal_id}' not found", 404, event)
        observations = get_history_for_portal(portal_id, since)
        summary = summarise_portal(portal, observations)
        return ok(summary, event)

    # All portals
    summaries = []
    for portal in portals:
        try:
            observations = get_history_for_portal(portal["id"], since)
            summaries.append(summarise_portal(portal, observations))
        except Exception as e:
            logger.error(f"status: error for {portal['id']}: {e}")
            summaries.append({
                "portal_id": portal["id"],
                "name":      portal["name"],
                "current_status": "ERROR",
                "error":     str(e)[:100],
            })

    return ok({
        "portals":     summaries,
        "as_of":       utc_now_iso(),
        "window_mins": 60,
        "note":        "Homepage availability only. Does not reflect individual payment or application service status.",
    }, event)

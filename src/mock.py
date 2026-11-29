"""
mock.py — Demonstration control endpoints.

GET  /mock/portal    → get current simulated portal state
POST /mock/toggle    → toggle portal UP/DOWN (requires X-Demo-Key header)

Simulated observations are stored in the same probes table but
with simulated=True, making them distinguishable from real data.
"""

import json
import logging
from common import (
    logger, ok, err, options_response,
    get_table, PROBES_TABLE, META_TABLE,
    DEMO_SECRET, utc_now_iso, ttl_days,
    portal_ids, safe_put, load_portals,
)

DEMO_PORTAL_ID = "NTA"  # The portal used for demonstration
META_DEMO_PK   = "DEMO_STATE"
META_DEMO_SK   = "CURRENT"


def get_demo_state() -> dict:
    table = get_table(META_TABLE)
    try:
        resp = table.get_item(Key={"pk": META_DEMO_PK, "sk": META_DEMO_SK})
        item = resp.get("Item")
        if item:
            return {
                "portal_id":    str(item.get("portal_id", DEMO_PORTAL_ID)),
                "is_available": bool(item.get("is_available", True)),
                "updated_at":   str(item.get("updated_at", "")),
                "simulated":    True,
            }
    except Exception as e:
        logger.warning(f"get_demo_state failed: {e}")
    return {
        "portal_id":    DEMO_PORTAL_ID,
        "is_available": True,
        "updated_at":   None,
        "simulated":    True,
    }


def set_demo_state(portal_id: str, is_available: bool) -> dict:
    """
    Update demo state in META table and inject a simulated probe observation.
    """
    now   = utc_now_iso()
    table = get_table(META_TABLE)
    safe_put(table, {
        "pk":           META_DEMO_PK,
        "sk":           META_DEMO_SK,
        "portal_id":    portal_id,
        "is_available": is_available,
        "updated_at":   now,
        "simulated":    True,
    })

    # Inject a simulated probe observation into the probes table
    probes_table = get_table(PROBES_TABLE)
    sim_item = {
        "pk":           f"PORTAL#{portal_id}",
        "sk":           f"OBS#{now}",
        "portal_id":    portal_id,
        "observed_at":  now,
        "is_available": is_available,
        "http_status":  200 if is_available else 503,
        "response_ms":  None,
        "tls_valid":    None,
        "vantage":      "DEMO",
        "simulated":    True,
        "note":         "⚠ SIMULATED OBSERVATION — FOR DEMONSTRATION PURPOSES ONLY. NOT A REAL MONITORING RESULT.",
        "expires_at":   ttl_days(1),
    }
    safe_put(probes_table, sim_item)

    return {
        "portal_id":    portal_id,
        "is_available": is_available,
        "updated_at":   now,
        "simulated":    True,
        "warning":      "SIMULATED_DATA — not a real monitoring observation",
    }


def handler(event, context):
    if event.get("httpMethod") == "OPTIONS" or \
       event.get("requestContext", {}).get("http", {}).get("method") == "OPTIONS":
        return options_response(event)

    http_ctx    = event.get("requestContext", {}).get("http", {})
    method      = http_ctx.get("method") or event.get("httpMethod", "GET")
    path        = http_ctx.get("path") or event.get("path", "")

    # --- GET /mock/portal ---
    if method == "GET":
        state = get_demo_state()
        return ok({**state, "DEMO_WARNING": "This is a simulated state for demonstration purposes only."}, event)

    # --- POST /mock/toggle ---
    if method == "POST":
        headers   = event.get("headers") or {}
        demo_key  = headers.get("x-demo-key") or headers.get("X-Demo-Key") or ""
        if not DEMO_SECRET or demo_key != DEMO_SECRET:
            logger.warning("mock/toggle: unauthorized attempt")
            return err("Unauthorized", 401, event)

        try:
            body = json.loads(event.get("body") or "{}")
        except json.JSONDecodeError:
            return err("Invalid JSON body", 400, event)

        # P4a: reject invalid portal_id rather than silently substituting
        portal_id = body.get("portal_id", DEMO_PORTAL_ID)
        if portal_id not in portal_ids():
            return err(
                f"Invalid portal_id '{portal_id}'. Must be one of: {sorted(portal_ids())}",
                400, event,
            )

        # P4b: require is_available to be a real JSON boolean, not a string
        if "is_available" in body:
            raw_state = body["is_available"]
            if not isinstance(raw_state, bool):
                return err(
                    "is_available must be a JSON boolean (true or false), not a string or number.",
                    400, event,
                )
            new_state = raw_state
        else:
            current = get_demo_state()
            new_state = not current["is_available"]

        result = set_demo_state(portal_id, new_state)
        return ok(result, event)

    return err("Method not allowed", 405, event)

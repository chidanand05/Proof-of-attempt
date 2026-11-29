"""
probe.py — Portal availability monitor Lambda.

Triggered by EventBridge every 5 minutes.
Probes the public HTTPS homepage of each configured portal.
Stores results in DynamoDB poa-probes table.

IMPORTANT: Only public HTTPS homepages are probed.
Never probes login pages, payment endpoints, or application submission forms.
"""

import json
import ssl
import urllib.request
import urllib.error
import socket
import time
import logging

from common import (
    logger, utc_now_iso, ttl_days, unix_ms,
    get_table, PROBES_TABLE, safe_put, load_portals,
)

PROBE_TIMEOUT_SECONDS = 15
VANTAGE = "ap-south-1"
USER_AGENT = "ProofOfAttempt-Monitor/1.0 (homepage-availability-check; +https://github.com/proof-of-attempt)"


def probe_portal(portal: dict) -> dict:
    """
    Probe a single portal's public HTTPS homepage.
    Returns a probe result dict.
    """
    portal_id = portal["id"]
    probe_url = portal["homepage_probe_url"]
    start_ms  = unix_ms()
    observed_at = utc_now_iso()

    try:
        req = urllib.request.Request(
            probe_url,
            headers={
                "User-Agent": USER_AGENT,
                "Accept": "text/html,application/xhtml+xml",
            },
            method="HEAD",
        )
        ctx = ssl.create_default_context()
        with urllib.request.urlopen(req, context=ctx, timeout=PROBE_TIMEOUT_SECONDS) as resp:
            http_status   = resp.status
            elapsed_ms    = unix_ms() - start_ms
            tls_valid     = True
            is_available  = 200 <= http_status < 400
            error_message = None
    except urllib.error.HTTPError as e:
        http_status   = e.code
        elapsed_ms    = unix_ms() - start_ms
        tls_valid     = True
        is_available  = False
        error_message = f"HTTP {e.code}: {e.reason}"
    except ssl.SSLCertVerificationError as e:
        http_status   = None
        elapsed_ms    = unix_ms() - start_ms
        tls_valid     = False
        is_available  = False
        error_message = f"TLS_CERT_ERROR: {str(e)[:200]}"
    except socket.timeout:
        http_status   = None
        elapsed_ms    = unix_ms() - start_ms
        tls_valid     = None
        is_available  = False
        error_message = "TIMEOUT"
    except OSError as e:
        http_status   = None
        elapsed_ms    = unix_ms() - start_ms
        tls_valid     = None
        is_available  = False
        error_message = f"CONNECTION_ERROR: {str(e)[:200]}"
    except Exception as e:
        http_status   = None
        elapsed_ms    = unix_ms() - start_ms
        tls_valid     = None
        is_available  = False
        error_message = f"UNKNOWN_ERROR: {str(e)[:200]}"

    result = {
        "portal_id":    portal_id,
        "observed_at":  observed_at,
        "is_available": is_available,
        "http_status":  http_status,
        "response_ms":  elapsed_ms,
        "tls_valid":    tls_valid,
        "vantage":      VANTAGE,
        "simulated":    False,
        "note":         "Public HTTPS homepage availability only. Does not reflect payment or application service status.",
    }
    if error_message:
        result["error_message"] = error_message

    logger.info(json.dumps({
        "event": "probe_result",
        "portal_id": portal_id,
        "is_available": is_available,
        "http_status": http_status,
        "response_ms": elapsed_ms,
    }))

    return result


def store_probe(result: dict):
    """Store a probe result in DynamoDB poa-probes table."""
    table  = get_table(PROBES_TABLE)
    portal = result["portal_id"]
    ts     = result["observed_at"]

    item = {
        "pk":          f"PORTAL#{portal}",
        "sk":          f"OBS#{ts}",
        "portal_id":   portal,
        "observed_at": ts,
        "is_available": result["is_available"],
        "http_status": result.get("http_status"),
        "response_ms": result.get("response_ms"),
        "tls_valid":   result.get("tls_valid"),
        "vantage":     result["vantage"],
        "simulated":   result["simulated"],
        "note":        result["note"],
        "expires_at":  ttl_days(7),  # auto-expire after 7 days
    }
    if "error_message" in result:
        item["error_message"] = result["error_message"]

    safe_put(table, item)


def handler(event, context):
    """EventBridge scheduled handler — probe all configured portals."""
    portals = load_portals()
    if not portals:
        logger.error("No portals configured. Check portals.json.")
        return {"status": "error", "message": "No portals configured"}

    results = []
    for portal in portals:
        try:
            result = probe_portal(portal)
            store_probe(result)
            results.append({"portal_id": portal["id"], "success": True, "is_available": result["is_available"]})
        except Exception as e:
            logger.error(f"Failed to probe {portal['id']}: {e}")
            results.append({"portal_id": portal["id"], "success": False, "error": str(e)})

    logger.info(json.dumps({"event": "probe_cycle_complete", "results": results}))
    return {"status": "ok", "probed": len(portals), "results": results}

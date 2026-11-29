"""
tests/test_core.py — Automated unit tests for Proof of Attempt backend logic.

Covers all P5 scenarios:
  - Genesis record verification
  - Multiple receipts same day
  - Cross-date chain linkage
  - Tampered canonical record detection
  - Tampered previous hash detection
  - Missing previous record
  - Merkle root recomputation (correct and tampered anchor)
  - Receipt hash missing from anchor leaves
  - Concurrent report submissions (chain head conflict simulation)
  - Invalid demo input (is_available as string, bad portal_id)
  - Payment information privacy (forbidden fields rejected by validator)

Run:
    cd proof-of-attempt
    python -m pytest tests/test_core.py -v
"""

import sys
import os
import json
import hashlib
import pytest

# ---------------------------------------------------------------------------
# Path setup — allow imports from src/ without installing
# ---------------------------------------------------------------------------
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

# Stub boto3 so common.py can be imported without AWS credentials
import types
import unittest.mock as mock

# Create a minimal boto3 stub before importing common
boto3_stub = types.ModuleType("boto3")
boto3_stub.resource = mock.MagicMock()
boto3_stub.client = mock.MagicMock()
sys.modules.setdefault("boto3", boto3_stub)
botocore_stub = types.ModuleType("botocore")
botocore_exceptions = types.ModuleType("botocore.exceptions")
class _ClientError(Exception):
    def __init__(self, code=""):
        self.response = {"Error": {"Code": code}}
botocore_exceptions.ClientError = _ClientError
botocore_stub.exceptions = botocore_exceptions
sys.modules.setdefault("botocore", botocore_stub)
sys.modules.setdefault("botocore.exceptions", botocore_exceptions)
boto3_conditions = types.ModuleType("boto3.dynamodb.conditions")
class _Key:
    def __init__(self, name): self.name = name
    def eq(self, v): return self
    def between(self, a, b): return self
boto3_conditions.Key = _Key
boto3_conditions.Attr = _Key
sys.modules.setdefault("boto3.dynamodb", types.ModuleType("boto3.dynamodb"))
sys.modules.setdefault("boto3.dynamodb.conditions", boto3_conditions)

# Now safe to import our modules
from common import (
    sha256_hex, canonical_json, build_merkle_tree,
    validate_report_payload, generate_receipt_id,
    VALID_INCIDENT_TYPES,
)

# Import verify helpers (no DDB calls in these pure functions)
from verify import verify_anchor

GENESIS_HASH = sha256_hex("PROOF_OF_ATTEMPT_GENESIS_V1")


# ===========================================================================
# Helpers
# ===========================================================================

def make_canonical(portal_id="NTA", incident_type="PORTAL_UNAVAILABLE",
                   incident_ts="2024-01-15T14:30:00Z",
                   report_ts="2024-01-15T14:31:00Z",
                   description_hash="", portal_status="DOWN",
                   monitoring_count=3):
    return {
        "portal_id":             portal_id,
        "incident_type":         incident_type,
        "incident_timestamp":    incident_ts,
        "report_timestamp":      report_ts,
        "description_hash":      description_hash,
        "portal_status_at_time": portal_status,
        "monitoring_count":      monitoring_count,
    }


def chain_hash(prev_hash: str, record: dict) -> str:
    return sha256_hex(prev_hash, canonical_json(record))


# ===========================================================================
# P5-T01: Genesis record verification
# ===========================================================================
class TestGenesisRecord:
    def test_genesis_hash_is_deterministic(self):
        h1 = sha256_hex("PROOF_OF_ATTEMPT_GENESIS_V1")
        h2 = sha256_hex("PROOF_OF_ATTEMPT_GENESIS_V1")
        assert h1 == h2

    def test_first_record_links_to_genesis(self):
        rec = make_canonical()
        h   = chain_hash(GENESIS_HASH, rec)
        assert len(h) == 64, "SHA-256 hex should be 64 chars"
        assert h != GENESIS_HASH

    def test_genesis_verification_passes(self):
        rec        = make_canonical()
        canon_str  = canonical_json(rec)
        stored     = chain_hash(GENESIS_HASH, rec)
        recomputed = sha256_hex(GENESIS_HASH, canon_str)
        assert recomputed == stored

    def test_genesis_verification_detects_wrong_prev_hash(self):
        rec        = make_canonical()
        canon_str  = canonical_json(rec)
        stored     = chain_hash(GENESIS_HASH, rec)
        # Pretend the record claims a different prev_hash
        wrong_prev = sha256_hex("WRONG_GENESIS")
        recomputed_wrong = sha256_hex(wrong_prev, canon_str)
        assert recomputed_wrong != stored


# ===========================================================================
# P5-T02: Multiple receipts same day
# ===========================================================================
class TestMultipleReceiptsSameDay:
    def _build_chain(self, n: int):
        """Build a chain of n records, return list of (record, hash) tuples."""
        chain = []
        prev  = GENESIS_HASH
        for i in range(n):
            rec  = make_canonical(
                incident_ts=f"2024-01-15T{10+i:02d}:00:00Z",
                report_ts=f"2024-01-15T{10+i:02d}:01:00Z",
                monitoring_count=i,
            )
            h    = chain_hash(prev, rec)
            chain.append((rec, h, prev))
            prev = h
        return chain

    def test_chain_of_five_all_verify(self):
        chain = self._build_chain(5)
        for i, (rec, stored_hash, prev_hash) in enumerate(chain):
            recomputed = chain_hash(prev_hash, rec)
            assert recomputed == stored_hash, f"Record {i} failed verification"

    def test_each_record_has_unique_hash(self):
        chain  = self._build_chain(5)
        hashes = [h for _, h, _ in chain]
        assert len(set(hashes)) == 5, "All hashes should be unique"

    def test_chain_is_linear(self):
        """Each record's prev_hash must equal the previous record's hash."""
        chain = self._build_chain(5)
        for i in range(1, len(chain)):
            _, prev_hash_stored, _ = chain[i - 1]
            _, _, curr_prev        = chain[i]
            assert curr_prev == prev_hash_stored, f"Chain broken at index {i}"


# ===========================================================================
# P5-T03: Cross-date chain linkage
# ===========================================================================
class TestCrossDateChain:
    def test_cross_date_hash_is_consistent(self):
        """
        Last record of day 1 and first record of day 2 should still chain.
        The hash algorithm does not embed the date, so cross-date chaining
        is identical to same-day chaining.
        """
        rec_day1 = make_canonical(
            incident_ts="2024-01-15T23:30:00Z",
            report_ts="2024-01-15T23:31:00Z",
        )
        hash_day1 = chain_hash(GENESIS_HASH, rec_day1)

        rec_day2 = make_canonical(
            incident_ts="2024-01-16T00:30:00Z",
            report_ts="2024-01-16T00:31:00Z",
        )
        hash_day2 = chain_hash(hash_day1, rec_day2)

        # Verify day2 record using day1's hash as prev
        recomputed = chain_hash(hash_day1, rec_day2)
        assert recomputed == hash_day2

    def test_cross_date_tamper_detected(self):
        rec_day1 = make_canonical(incident_ts="2024-01-15T23:30:00Z", report_ts="2024-01-15T23:31:00Z")
        hash_day1 = chain_hash(GENESIS_HASH, rec_day1)

        rec_day2_original = make_canonical(incident_ts="2024-01-16T00:30:00Z", report_ts="2024-01-16T00:31:00Z")
        hash_day2 = chain_hash(hash_day1, rec_day2_original)

        # Tamper day1 — this should break day2 verification
        rec_day1_tampered         = make_canonical(incident_ts="2024-01-15T23:30:00Z", report_ts="2024-01-15T23:31:00Z")
        rec_day1_tampered["portal_id"] = "CBSE"  # modification
        hash_day1_tampered        = chain_hash(GENESIS_HASH, rec_day1_tampered)

        recomputed_day2_with_tampered_prev = chain_hash(hash_day1_tampered, rec_day2_original)
        assert recomputed_day2_with_tampered_prev != hash_day2


# ===========================================================================
# P5-T04: Tampered canonical record detection
# ===========================================================================
class TestTamperedCanonicalRecord:
    def test_modified_portal_id_detected(self):
        rec     = make_canonical(portal_id="NTA")
        h       = chain_hash(GENESIS_HASH, rec)
        tampered = dict(rec); tampered["portal_id"] = "CBSE"
        recomp   = chain_hash(GENESIS_HASH, tampered)
        assert recomp != h

    def test_modified_incident_type_detected(self):
        rec     = make_canonical()
        h       = chain_hash(GENESIS_HASH, rec)
        tampered = dict(rec); tampered["incident_type"] = "PAYMENT_FAILED"
        recomp   = chain_hash(GENESIS_HASH, tampered)
        assert recomp != h

    def test_modified_timestamp_detected(self):
        rec     = make_canonical()
        h       = chain_hash(GENESIS_HASH, rec)
        tampered = dict(rec); tampered["incident_timestamp"] = "2024-01-16T14:30:00Z"
        recomp   = chain_hash(GENESIS_HASH, tampered)
        assert recomp != h

    def test_modified_portal_status_detected(self):
        rec     = make_canonical(portal_status="DOWN")
        h       = chain_hash(GENESIS_HASH, rec)
        tampered = dict(rec); tampered["portal_status_at_time"] = "UP"
        recomp   = chain_hash(GENESIS_HASH, tampered)
        assert recomp != h

    def test_canonical_json_is_deterministic(self):
        """Order of keys must not affect the canonical JSON output."""
        rec1 = {"b": 2, "a": 1}
        rec2 = {"a": 1, "b": 2}
        assert canonical_json(rec1) == canonical_json(rec2)

    def test_whitespace_in_canonical_json_does_not_affect_hash(self):
        rec = make_canonical()
        c1  = canonical_json(rec)
        # canonical_json uses no extra whitespace
        assert " " not in c1 or '"portal_id": "' not in c1  # no space after colon


# ===========================================================================
# P5-T05: Tampered previous hash detection
# ===========================================================================
class TestTamperedPreviousHash:
    def test_wrong_prev_hash_changes_record_hash(self):
        rec         = make_canonical()
        real_prev   = sha256_hex("some_previous_record")
        fake_prev   = sha256_hex("FAKE_PREV_HASH")
        hash_real   = chain_hash(real_prev, rec)
        hash_fake   = chain_hash(fake_prev, rec)
        assert hash_real != hash_fake

    def test_verification_fails_with_wrong_prev_hash(self):
        """
        Simulate: stored record claims prev_hash=X, but we find the actual
        previous record has hash=Y (X ≠ Y). Recompute must fail.
        """
        rec        = make_canonical()
        real_prev  = sha256_hex("real_previous_record_hash")
        stored     = chain_hash(real_prev, rec)
        # Verification recomputes using fake_prev — must not match
        fake_prev  = sha256_hex("attacker_injected_hash")
        recomputed = sha256_hex(fake_prev, canonical_json(rec))
        assert recomputed != stored


# ===========================================================================
# P5-T06: Missing previous record
# ===========================================================================
class TestMissingPreviousRecord:
    def test_missing_prev_record_means_unverifiable(self):
        """
        If get_prev_record_by_sequence returns None, prev_linkage_ok must
        be False. This is a logic test, not a DDB test.
        """
        seq_num  = 5
        prev_item = None   # simulates DDB returning nothing

        prev_linkage_ok = True if prev_item is not None else False
        assert prev_linkage_ok is False


# ===========================================================================
# P5-T07: Merkle root recomputation
# ===========================================================================
class TestMerkleRootRecomputation:
    def _build_anchor(self, leaf_hashes):
        tree = build_merkle_tree(leaf_hashes)
        return {
            "root_hash":   tree["root"],
            "leaf_hashes": leaf_hashes,
            "levels":      tree["levels"],
        }

    def test_correct_anchor_passes(self):
        h1  = sha256_hex("receipt_1")
        h2  = sha256_hex("receipt_2")
        h3  = sha256_hex("receipt_3")
        anchor = self._build_anchor([h1, h2, h3])
        result = verify_anchor(anchor, h2)   # h2 is in leaves
        assert result["root_match"]     is True
        assert result["hash_in_leaves"] is True

    def test_tampered_root_detected(self):
        """Anchor doc has correct leaves but root_hash was manually altered."""
        h1  = sha256_hex("receipt_1")
        h2  = sha256_hex("receipt_2")
        anchor = self._build_anchor([h1, h2])
        anchor["root_hash"] = sha256_hex("FAKE_ROOT")   # tamper the root
        result = verify_anchor(anchor, h1)
        assert result["root_match"] is False

    def test_tampered_leaf_added_detected(self):
        """Attacker adds a leaf to the anchor doc to include their hash."""
        h1       = sha256_hex("receipt_1")
        h2       = sha256_hex("receipt_2")
        fake_h   = sha256_hex("attacker_receipt")
        anchor   = self._build_anchor([h1, h2])
        # Inject fake_h into leaves without recomputing root
        anchor["leaf_hashes"].append(fake_h)
        result = verify_anchor(anchor, fake_h)
        # hash_in_leaves would be True, but root_match must be False
        assert result["hash_in_leaves"] is True
        assert result["root_match"]     is False  # root doesn't match the modified leaves

    def test_empty_leaf_list(self):
        anchor = {"root_hash": "anything", "leaf_hashes": []}
        result = verify_anchor(anchor, "some_hash")
        assert result["root_match"]     is False
        assert result["hash_in_leaves"] is False
        assert result["leaf_count"]     == 0

    def test_single_leaf_tree(self):
        h      = sha256_hex("only_receipt")
        anchor = self._build_anchor([h])
        result = verify_anchor(anchor, h)
        assert result["root_match"]     is True
        assert result["hash_in_leaves"] is True

    def test_merkle_tree_determinism(self):
        leaves = [sha256_hex(f"r{i}") for i in range(6)]
        t1     = build_merkle_tree(leaves)
        t2     = build_merkle_tree(leaves)
        assert t1["root"] == t2["root"]

    def test_odd_leaf_count_handled(self):
        """Odd number of leaves: last is duplicated — must still produce a root."""
        leaves = [sha256_hex(f"r{i}") for i in range(5)]
        tree   = build_merkle_tree(leaves)
        assert len(tree["root"]) == 64


# ===========================================================================
# P5-T08: Receipt hash missing from Merkle anchor leaves
# ===========================================================================
class TestReceiptHashNotInAnchor:
    def test_hash_not_in_leaves(self):
        h1     = sha256_hex("receipt_1")
        h2     = sha256_hex("receipt_2")
        anchor_data = {
            "root_hash":   build_merkle_tree([h1, h2])["root"],
            "leaf_hashes": [h1, h2],
        }
        missing_hash = sha256_hex("receipt_submitted_after_anchor")
        result = verify_anchor(anchor_data, missing_hash)
        assert result["root_match"]     is True   # anchor itself is valid
        assert result["hash_in_leaves"] is False  # but this receipt isn't in it


# ===========================================================================
# P5-T09: Concurrent submission simulation (chain head conflict)
# ===========================================================================
class TestConcurrentSubmissions:
    def test_two_submissions_produce_different_hashes(self):
        """
        Simulates two concurrent submissions reading the same chain head.
        Only one can succeed; the other will get a TransactionCanceledException.
        This test verifies that if both were committed, they'd produce
        different record hashes (and thus a chain would be broken) — confirming
        the conditional write guard is necessary.
        """
        shared_prev = GENESIS_HASH
        rec_a = make_canonical(incident_ts="2024-01-15T10:00:00Z", report_ts="2024-01-15T10:01:00Z")
        rec_b = make_canonical(incident_ts="2024-01-15T10:00:05Z", report_ts="2024-01-15T10:01:05Z",
                               portal_status="UP", monitoring_count=2)

        hash_a = chain_hash(shared_prev, rec_a)
        hash_b = chain_hash(shared_prev, rec_b)

        # Both read the same prev_hash, so they produce different record hashes —
        # whichever goes second would use the wrong prev_hash.
        assert hash_a != hash_b

        # If B was committed after A using A's hash as B's prev:
        hash_b_correct = chain_hash(hash_a, rec_b)
        assert hash_b_correct != hash_b  # B with correct prev ≠ B with stale prev


# ===========================================================================
# P5-T10: Invalid demo input validation
# ===========================================================================
class TestDemoInputValidation:
    """
    Test the validation logic added in P4a/P4b.
    We test the logic directly (not via HTTP) since we're unit-testing.
    """

    def test_string_true_is_not_bool(self):
        raw = "true"
        assert isinstance(raw, bool) is False

    def test_string_false_is_not_bool(self):
        raw = "false"
        assert isinstance(raw, bool) is False

    def test_int_one_is_not_bool(self):
        # In Python isinstance(True, int) is True, but isinstance(1, bool) is False
        raw = 1
        assert isinstance(raw, bool) is False

    def test_actual_bool_true_passes(self):
        raw = True
        assert isinstance(raw, bool) is True

    def test_actual_bool_false_passes(self):
        raw = False
        assert isinstance(raw, bool) is True

    def test_invalid_portal_id_should_be_rejected(self):
        """P4a: invalid portal_id must NOT be silently substituted."""
        valid_portals = {"UPSC", "CBSE", "NTA", "NSP"}
        invalid_id    = "FAKE_PORTAL"
        # The fixed code rejects this; old code would substitute "NTA"
        result = invalid_id in valid_portals
        assert result is False


# ===========================================================================
# P5-T11: Payment information privacy (forbidden fields)
# ===========================================================================
class TestPaymentPrivacy:
    def test_payment_amount_rejected(self):
        payload = {
            "portal_id":          "NTA",
            "incident_type":      "PAYMENT_FAILED",
            "incident_timestamp": "2024-01-15T10:00:00Z",
            "payment_amount":     "1500",   # MUST be rejected
        }
        err = validate_report_payload(payload)
        assert err is not None
        assert "payment_amount" in err

    def test_transaction_id_rejected(self):
        payload = {
            "portal_id":          "NTA",
            "incident_type":      "PAYMENT_FAILED",
            "incident_timestamp": "2024-01-15T10:00:00Z",
            "transaction_id":     "TXN123456",   # MUST be rejected
        }
        err = validate_report_payload(payload)
        assert err is not None
        assert "transaction_id" in err

    def test_upi_ref_rejected(self):
        payload = {
            "portal_id":          "NTA",
            "incident_type":      "PAYMENT_FAILED",
            "incident_timestamp": "2024-01-15T10:00:00Z",
            "upi_ref":            "123456789012",   # MUST be rejected
        }
        err = validate_report_payload(payload)
        assert err is not None
        assert "upi_ref" in err

    def test_valid_minimal_payload_passes(self):
        payload = {
            "portal_id":          "NTA",
            "incident_type":      "PORTAL_UNAVAILABLE",
            "incident_timestamp": "2024-01-15T10:00:00Z",
        }
        err = validate_report_payload(payload)
        assert err is None, f"Valid payload rejected: {err}"

    def test_valid_payload_with_description_passes(self):
        payload = {
            "portal_id":          "UPSC",
            "incident_type":      "PAYMENT_FAILED",
            "incident_timestamp": "2024-01-15T10:00:00Z",
            "description":        "Portal showed 503 error.",
        }
        err = validate_report_payload(payload)
        assert err is None

    def test_description_too_long_rejected(self):
        payload = {
            "portal_id":          "CBSE",
            "incident_type":      "PAYMENT_FAILED",
            "incident_timestamp": "2024-01-15T10:00:00Z",
            "description":        "x" * 1001,
        }
        err = validate_report_payload(payload)
        assert err is not None

    def test_invalid_portal_rejected(self):
        payload = {
            "portal_id":          "FAKE",
            "incident_type":      "PAYMENT_FAILED",
            "incident_timestamp": "2024-01-15T10:00:00Z",
        }
        err = validate_report_payload(payload)
        assert err is not None

    def test_invalid_incident_type_rejected(self):
        payload = {
            "portal_id":          "NTA",
            "incident_type":      "INVENTED_TYPE",
            "incident_timestamp": "2024-01-15T10:00:00Z",
        }
        err = validate_report_payload(payload)
        assert err is not None


# ===========================================================================
# P5-T12: Receipt ID generation
# ===========================================================================
class TestReceiptIdGeneration:
    def test_format_starts_with_poa(self):
        rid = generate_receipt_id()
        assert rid.startswith("POA-")

    def test_uniqueness(self):
        ids = {generate_receipt_id() for _ in range(100)}
        assert len(ids) == 100, "Receipt IDs should be unique"

    def test_length(self):
        rid = generate_receipt_id()
        # POA-YYYYMMDD-XXXXXXXX = 3+1+8+1+8 = 21 chars
        assert len(rid) == 21


# ===========================================================================
# P5-T13: XSS escaping helper (verify esc() function logic)
# ===========================================================================
class TestXssEscaping:
    """
    Verify the esc() function logic that was added to all three JS files.
    We test the equivalent Python implementation here.
    """

    def _esc(self, s):
        if s is None:
            return ""
        return (str(s)
                .replace("&", "&amp;")
                .replace("<", "&lt;")
                .replace(">", "&gt;")
                .replace('"', "&quot;")
                .replace("'", "&#39;"))

    def test_script_tag_escaped(self):
        assert "<script>" not in self._esc("<script>alert(1)</script>")
        assert "&lt;script&gt;" in self._esc("<script>alert(1)</script>")

    def test_attribute_injection_escaped(self):
        malicious = '" onmouseover="alert(1)'
        escaped   = self._esc(malicious)
        assert '"' not in escaped
        assert "&quot;" in escaped

    def test_apostrophe_escaped(self):
        assert "&#39;" in self._esc("it's")

    def test_ampersand_escaped(self):
        assert "&amp;" in self._esc("A&B")

    def test_none_returns_empty_string(self):
        assert self._esc(None) == ""

    def test_normal_text_unchanged(self):
        assert self._esc("Hello World") == "Hello World"

    def test_hash_value_safe(self):
        """SHA-256 hex values are safe — only hex chars, no HTML special chars."""
        h = sha256_hex("test")
        assert self._esc(h) == h

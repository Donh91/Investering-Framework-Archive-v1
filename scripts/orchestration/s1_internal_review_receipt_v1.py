"""Offline verifier for an internal, revision-bound review attested by its runtime.

The runtime issuer, not the PR author or reviewer, must derive the exhaustive
writer census and enforce the reviewer's read-only execution. Its pinned
public key and the target must come from outside the supplied receipt. This
module is not called by either live S1 path and never authorizes a merge.
"""
from __future__ import annotations

import base64
import hashlib
import json
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

SCHEMA = "S1_INTERNAL_REVIEW_RECEIPT_V1"
FIELDS = {
    "schema", "repository_id", "pull_request", "base", "head", "diff_sha256",
    "policy_sha256", "writer_runs", "writer_census_complete", "review_run",
    "review_mode", "request_run", "head_observed_at", "requested_at",
    "reviewed_at", "expires_at", "verdict",
}
TARGET_FIELDS = ("repository_id", "pull_request", "base", "head", "diff_sha256", "policy_sha256")
MAX_LIFETIME = 86400


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
                      allow_nan=False).encode("ascii")


def _sha(value, size):
    return isinstance(value, str) and re.fullmatch(r"[a-f0-9]{%d}" % size, value) is not None


def _positive(value):
    return type(value) is int and value > 0


def _run(value):
    return isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9:_-]{1,128}", value) is not None


def _verify(payload, signed, public_key):
    if not isinstance(public_key, bytes) or len(public_key) != 44:
        return False
    # Fixed RFC 8410 SPKI format: Ed25519 OID and exactly 32 public key bytes.
    if not public_key.startswith(bytes.fromhex("302a300506032b6570032100")):
        return False
    if not isinstance(signed, str) or len(signed) != 88:
        return False
    try:
        sig = base64.b64decode(signed, validate=True)
        if len(sig) != 64:
            return False
        with TemporaryDirectory(prefix="s1-review-verify-") as directory:
            p = Path(directory)
            (p / "payload").write_bytes(payload)
            (p / "sig").write_bytes(sig)
            (p / "key").write_bytes(public_key)
            run = subprocess.run(
                ["openssl", "pkeyutl", "-verify", "-pubin", "-keyform", "DER",
                 "-inkey", str(p / "key"), "-rawin", "-in", str(p / "payload"),
                 "-sigfile", str(p / "sig")],
                stdin=subprocess.DEVNULL, capture_output=True, timeout=5, check=False,
            )
            return run.returncode == 0
    except (OSError, ValueError, subprocess.SubprocessError):
        return False


def assess(receipt, *, target, public_key, now, active_veto):
    """Compare with independently read target and veto; never grant write authority."""
    def result(status, evidence=None):
        value = {"status": status, "next_action": "NONE", "merge_authorized": False}
        if evidence is not None:
            value["evidence_sha256"] = hashlib.sha256(evidence).hexdigest()
        return value

    if active_veto is not False:
        return result("VETO_OR_VETO_UNKNOWN")
    if (not isinstance(target, dict) or set(target) != set(TARGET_FIELDS)
            or not all(_positive(target[k]) for k in TARGET_FIELDS[:2])
            or not all(_sha(target[k], 40) for k in TARGET_FIELDS[2:4])
            or not all(_sha(target[k], 64) for k in TARGET_FIELDS[4:])):
        return result("NATIVE_TARGET_UNPROVEN")
    if not isinstance(receipt, dict) or set(receipt) != {"payload", "signature"}:
        return result("RECEIPT_UNPROVEN")
    p = receipt["payload"]
    if not isinstance(p, dict) or set(p) != FIELDS or p["schema"] != SCHEMA:
        return result("RECEIPT_UNPROVEN")
    if any(type(p[k]) is not type(target[k]) or p[k] != target[k] for k in TARGET_FIELDS):
        return result("REVISION_MISMATCH")
    writers = p["writer_runs"]
    if (p["writer_census_complete"] is not True or not isinstance(writers, list)
            or not 1 <= len(writers) <= 128 or not all(_run(x) for x in writers)
            or writers != sorted(set(writers))):
        return result("WRITER_CENSUS_UNPROVEN")
    reviewer, request = p["review_run"], p["request_run"]
    if (not _run(reviewer) or not _run(request) or reviewer in writers or reviewer == request
            or p["review_mode"] != "READ_ONLY"):
        return result("NONWRITER_UNPROVEN")
    times = (p["head_observed_at"], p["requested_at"], p["reviewed_at"], now, p["expires_at"])
    if (not all(_positive(x) for x in times)
            or not times[0] <= times[1] < times[2] <= times[3] < times[4]
            or times[4] - times[1] > MAX_LIFETIME):
        return result("RECEIPT_TIME_UNPROVEN")
    if p["verdict"] != "APPROVE":
        return result("NO_APPROVAL")
    raw = canonical(p)
    if not _verify(raw, receipt["signature"], public_key):
        return result("ISSUER_SIGNATURE_UNPROVEN")
    return result("SHADOW_CONTRACT_MATCH", raw)

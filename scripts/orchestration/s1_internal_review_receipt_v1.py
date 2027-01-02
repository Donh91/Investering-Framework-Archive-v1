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


def project_c5(entry, receipt, *, legacy_review_route, policy, fallback="OFF",
               target, public_key, now, active_veto):
    """Offline comparator, not a decision input or a finding about any non-C5 gate.

    Use the current S1 selector unchanged. Authentication of the target and
    veto remains outside this adapter. A positive diagnostic never overrides
    unreadable evidence, a veto, existing C5 success or S1-authored work.
    """
    report = {"scope": "C5_ONLY", "internal_c5_candidate": False,
              "native_c5_gate": None, "next_action": "NONE",
              "merge_authorized": False}
    if (not isinstance(entry, dict) or not isinstance(target, dict)
            or not _positive(entry.get("n")) or entry["n"] != target.get("pull_request")
            or not _sha(entry.get("head"), 40) or entry["head"] != target.get("head")):
        return dict(report, status="ENTRY_TARGET_UNBOUND")
    route, reason = legacy_review_route(entry, policy, fallback)
    report["native_c5_gate"] = reason
    if route is not None:
        return dict(report, status="NATIVE_ROUTE_UNCHANGED")
    if (policy != "CODEX_CLAUDE_OR_OFFLINE_RECALL" or reason not in {
        "C5:independent_review_required", "C5:codex_authored",
        "C5:codex_review_required", "C5:codex_review_pending",
    }):
        return dict(report, status="NATIVE_STOP_UNCHANGED")
    author = entry.get("author")
    if not isinstance(author, dict) or author.get("s1") is not False:
        return dict(report, status="S1_AUTHORSHIP_UNPROVEN")
    if type(author.get("codex")) is not bool:
        return dict(report, status="CODEX_AUTHORSHIP_UNPROVEN")
    check = assess(receipt, target=target, public_key=public_key, now=now,
                   active_veto=active_veto)
    if check["status"] != "SHADOW_CONTRACT_MATCH":
        return dict(report, status=check["status"])
    return dict(report, status="SHADOW_C5_CANDIDATE",
                internal_c5_candidate=True, evidence_sha256=check["evidence_sha256"])

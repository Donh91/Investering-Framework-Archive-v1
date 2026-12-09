#!/usr/bin/env python3
"""Compatibility wrapper around the Entry Signal owner plus optional auto-state materialization."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

SCRIPTS_ROOT = Path(__file__).resolve().parents[1]
if str(SCRIPTS_ROOT) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_ROOT))
REPO_ROOT = SCRIPTS_ROOT.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from entry_signal.entry_signal_ledger_core import *  # noqa: F401,F403

AUTO_ROOT = Path("04_MARKET_LEARNING/entry_signals/auto_market_state")
AUTO_RECEIPT = "MATERIALIZATION_RECEIPT.json"
AUTO_RECEIPT_CONTRACT = "AUTO_MARKET_STATE_MATERIALIZATION_RECEIPT_v1"
AUTO_FAILURE_STATUS = "DEGRADED_OPTIONAL_ASSEMBLER_FAILURE"


_BINDING_ERRORS = ("AutoBindingFailure", "EntryReferenceBindingError")


class AutoBindingFailure(RuntimeError):
    """The Entry -> AUTO binding, or the receipt -> packet agreement, cannot be proven."""

    def __init__(self, reason: str, detail: str = "") -> None:
        super().__init__(f"{reason}: {detail}" if detail else reason)
        self.reason = reason


def _json_file(path: Path):
    try:
        return json.loads(Path(path).read_text())
    except Exception:
        return None


def _entry_run_field(entry_result, key: str):
    return entry_result.get(key) if isinstance(entry_result, dict) else None


def _bound_entry_reference(entry_result) -> dict:
    """The Entry LATEST this run produced (or found already published), bound to the evidence
    identity Entry recomputed in this run. It is read from the working tree on purpose: AUTO's
    market snapshot is the committed HEAD, which does not contain this run's Entry publication."""
    identity = _entry_run_field(entry_result, "evidence_identity_sha256")
    if not isinstance(identity, str):
        raise AutoBindingFailure("ENTRY_REFERENCE_MISSING", "no Entry run result with a recomputed evidence identity")
    latest = _json_file(LATEST)
    if not isinstance(latest, dict) or latest.get("contract") != "ENTRY_SIGNAL_LATEST_v1":
        raise AutoBindingFailure("ENTRY_REFERENCE_UNREADABLE", Path(LATEST).as_posix())
    recorded = latest.get("evidence_identity")
    recorded = recorded.get("sha256") if isinstance(recorded, dict) else None
    if recorded != identity:
        raise AutoBindingFailure("ENTRY_REFERENCE_IDENTITY_MISMATCH", f"latest={recorded} entry_run={identity}")
    if latest.get("state") != _entry_run_field(entry_result, "state"):
        raise AutoBindingFailure("ENTRY_REFERENCE_STATE_MISMATCH",
                                 f"latest={latest.get('state')} entry_run={_entry_run_field(entry_result, 'state')}")
    return latest


def _receipt_packet_disagreement(receipt: dict) -> str | None:
    """None when the published AUTO chain carries exactly what the receipt names, else the reason."""
    from data_ping.auto_market_state import evidence_identity, read_back_publication
    published = read_back_publication(AUTO_ROOT)
    if published is None:
        return "RECEIPT_PACKET_READBACK_FAILED"
    packet = published["packet"]
    ref = (packet.get("normalized_state") or {}).get("entry_signal_reference")
    ref = ref if isinstance(ref, dict) else {}
    for name, in_packet, in_receipt in (
        ("ENTRY_EVIDENCE_IDENTITY", ref.get("evidence_identity_sha256"), receipt.get("entry_evidence_identity_sha256")),
        ("ENTRY_STATE", ref.get("state"), receipt.get("entry_state")),
        ("AUTO_EVIDENCE_IDENTITY", evidence_identity(packet)["sha256"], receipt.get("auto_evidence_identity_sha256")),
        ("AUTO_PACKET_SHA256", published["pointer"].get("packet_sha256"), receipt.get("auto_latest_packet_sha256")),
    ):
        if in_packet is None or in_packet != in_receipt:
            return f"RECEIPT_PACKET_{name}_MISMATCH: packet={in_packet} receipt={in_receipt}"
    return None


def _auto_receipt(outcome: str, result: dict | None, failure: dict | None, entry_result) -> dict:
    """Deterministic (no wall clock): an identical replay rewrites nothing. The Entry fields are what
    this run's Entry returned, the observation AUTO was bound to; they are never re-read from disk."""
    pointer = _json_file(AUTO_ROOT / "LATEST.json") or {}
    return {
        "contract": AUTO_RECEIPT_CONTRACT,
        "outcome": outcome,
        "entry_evidence_identity_sha256": _entry_run_field(entry_result, "evidence_identity_sha256"),
        "entry_state": _entry_run_field(entry_result, "state"),
        "auto_evidence_identity_sha256": (result or {}).get("evidence_identity_sha256"),
        # What auto_market_state/LATEST.json points at after this attempt; after a failure
        # it is the last good packet, not one built for this Entry observation.
        "auto_latest_packet_sha256": pointer.get("packet_sha256") if isinstance(pointer, dict) else None,
        "auto_latest_packet_path": pointer.get("packet_path") if isinstance(pointer, dict) else None,
        "readback_verified": bool((result or {}).get("readback_verified")) and outcome == "SUCCESS",
        "failure": failure,
        "readback_rule": (
            "AUTO is materialized for this Entry observation only when outcome=SUCCESS, readback_verified=true, "
            "auto_latest_packet_sha256 equals auto_market_state/LATEST.json packet_sha256, and that packet's "
            "normalized_state.entry_signal_reference carries entry_evidence_identity_sha256 and entry_state."
        ),
        "entry_signal_owner_suppressed": False,
        "market_interpretation": "NONE",
        "authority": {"binding": False, "canonical_market_state": False, "portfolio_action": False},
    }


def _write_auto_receipt(receipt: dict) -> bool:
    path = AUTO_ROOT / AUTO_RECEIPT
    data = (json.dumps(receipt, indent=2, sort_keys=True) + "\n").encode()
    if path.is_file() and path.read_bytes() == data:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp")
    try:
        tmp.write_bytes(data)
        os.replace(tmp, path)
        if path.read_bytes() != data:
            raise RuntimeError("AUTO_MATERIALIZATION_RECEIPT_READBACK_MISMATCH")
    finally:
        tmp.unlink(missing_ok=True)
    return True


def _materialize_auto_market_state(entry_result: dict | None = None) -> dict:
    try:
        entry_latest = _bound_entry_reference(entry_result)
        from data_ping.auto_market_state import assemble_and_write
        result = assemble_and_write(repo_root=Path.cwd(), output_root=AUTO_ROOT, entry_latest=entry_latest,
                                    entry_evidence_identity_sha256=entry_result["evidence_identity_sha256"])
        receipt = _auto_receipt("SUCCESS", result, None, entry_result)
        disagreement = _receipt_packet_disagreement(receipt)
        if disagreement:
            reason, _, detail = disagreement.partition(": ")
            raise AutoBindingFailure(reason, detail)
        outcome = {**result, "outcome": "SUCCESS"}
    except Exception as exc:
        # The state assembler is optional QA/aggregation. Its failure must not
        # suppress a healthy Entry Signal owner or become market evidence (#719),
        # but it is recorded in a readable receipt instead of only being logged.
        # An unprovable Entry binding or receipt/packet disagreement fails closed here.
        failure = {
            "status": AUTO_FAILURE_STATUS,
            "reason": getattr(exc, "reason", None) if type(exc).__name__ in _BINDING_ERRORS else None,
            "error_class": type(exc).__name__,
            "error": str(exc)[:500],
        }
        outcome = {**failure, "outcome": "FAILED", "market_interpretation": "NONE",
                   "entry_signal_owner_suppressed": False}
        print(json.dumps({"auto_market_state": outcome}, sort_keys=True), file=sys.stderr)
        receipt = _auto_receipt("FAILED", None, failure, entry_result)
    try:
        written = _write_auto_receipt(receipt)
        print(json.dumps({"auto_market_state_receipt": {"outcome": receipt["outcome"], "written": written,
                                                        "path": (AUTO_ROOT / AUTO_RECEIPT).as_posix()}}, sort_keys=True))
    except Exception as exc:
        print(json.dumps({"auto_market_state_receipt": {"status": "RECEIPT_WRITE_FAILED", "outcome": "FAILED",
                                                        "intended_outcome": receipt["outcome"],
                                                        "error_class": type(exc).__name__, "error": str(exc)[:500]}},
                         sort_keys=True), file=sys.stderr)
        if outcome["outcome"] == "SUCCESS":
            # The packet may exist, but without an exact readable receipt the whole
            # materialization is unconfirmed. Keep healthy Entry and let a replay
            # reuse the packet while repairing the missing/mismatched receipt.
            outcome = {"outcome": "FAILED", "status": "RECEIPT_WRITE_FAILED",
                       "readback_verified": False, "market_interpretation": "NONE",
                       "entry_signal_owner_suppressed": False}
            print(json.dumps({"auto_market_state": outcome}, sort_keys=True), file=sys.stderr)
        return outcome
    if outcome["outcome"] == "SUCCESS":
        print(json.dumps({"auto_market_state": outcome}, sort_keys=True))
    return outcome


if __name__ == "__main__":
    # main is imported unchanged from entry_signal_ledger_core; its result names the Entry
    # observation (and recomputed identity) that AUTO must bind.
    _materialize_auto_market_state(main())

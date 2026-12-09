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


def _json_file(path: Path):
    try:
        return json.loads(Path(path).read_text())
    except Exception:
        return None


def _auto_receipt(outcome: str, result: dict | None, failure: dict | None) -> dict:
    """Deterministic (no wall clock): an identical replay rewrites nothing."""
    entry = _json_file(LATEST) or {}
    pointer = _json_file(AUTO_ROOT / "LATEST.json") or {}
    entry_identity = (entry.get("evidence_identity") or {}).get("sha256") if isinstance(entry, dict) else None
    return {
        "contract": AUTO_RECEIPT_CONTRACT,
        "outcome": outcome,
        "entry_evidence_identity_sha256": entry_identity,
        "auto_evidence_identity_sha256": (result or {}).get("evidence_identity_sha256"),
        # What auto_market_state/LATEST.json points at after this attempt; after a failure
        # it is the last good packet, not one built for this Entry observation.
        "auto_latest_packet_sha256": pointer.get("packet_sha256") if isinstance(pointer, dict) else None,
        "auto_latest_packet_path": pointer.get("packet_path") if isinstance(pointer, dict) else None,
        "readback_verified": bool((result or {}).get("readback_verified")) and outcome == "SUCCESS",
        "failure": failure,
        "readback_rule": (
            "AUTO is materialized for this Entry observation only when outcome=SUCCESS, readback_verified=true "
            "and auto_latest_packet_sha256 equals auto_market_state/LATEST.json packet_sha256."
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
    finally:
        tmp.unlink(missing_ok=True)
    return True


def _materialize_auto_market_state() -> dict:
    try:
        from data_ping.auto_market_state import assemble_and_write
        result = assemble_and_write(repo_root=Path.cwd(), output_root=AUTO_ROOT)
        outcome = {**result, "outcome": "SUCCESS"}
        print(json.dumps({"auto_market_state": outcome}, sort_keys=True))
        receipt = _auto_receipt("SUCCESS", result, None)
    except Exception as exc:
        # The state assembler is optional QA/aggregation. Its failure must not
        # suppress a healthy Entry Signal owner or become market evidence (#719),
        # but it is recorded in a readable receipt instead of only being logged.
        failure = {
            "status": AUTO_FAILURE_STATUS,
            "error_class": type(exc).__name__,
            "error": str(exc)[:500],
        }
        outcome = {**failure, "outcome": "FAILED", "market_interpretation": "NONE",
                   "entry_signal_owner_suppressed": False}
        print(json.dumps({"auto_market_state": outcome}, sort_keys=True), file=sys.stderr)
        receipt = _auto_receipt("FAILED", None, failure)
    try:
        written = _write_auto_receipt(receipt)
        print(json.dumps({"auto_market_state_receipt": {"outcome": receipt["outcome"], "written": written,
                                                        "path": (AUTO_ROOT / AUTO_RECEIPT).as_posix()}}, sort_keys=True))
    except Exception as exc:
        print(json.dumps({"auto_market_state_receipt": {"status": "RECEIPT_WRITE_FAILED", "outcome": receipt["outcome"],
                                                        "error_class": type(exc).__name__, "error": str(exc)[:500]}},
                         sort_keys=True), file=sys.stderr)
    return outcome


if __name__ == "__main__":
    main()  # imported unchanged from entry_signal_ledger_core
    _materialize_auto_market_state()

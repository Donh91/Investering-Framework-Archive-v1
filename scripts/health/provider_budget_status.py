#!/usr/bin/env python3
"""Materialize provider-credit health from already-paid owner receipts.

No provider/source calls are made here. The primary use is preserving CFGI's
X-Credits-* response headers from the Live Anchor artifact so the user-facing
Handlekompas can warn before/when the provider credit budget is exhausted.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

CONTRACT = "PROVIDER_BUDGET_STATUS_v1"
AUTHORITY = {
    "binding": False,
    "market_interpretation": "NONE",
    "portfolio_execution": False,
    "market_threshold_change": False,
    "provider_retry_authority": False,
    "purpose": "OPERATIONAL_PROVIDER_CREDIT_OBSERVABILITY_ONLY",
}


def canon(value: Any) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n").encode()


def digest(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def read_json(path: Path) -> Mapping[str, Any]:
    def unique(pairs):
        out = {}
        for key, value in pairs:
            if key in out:
                raise ValueError("PROVIDER_RECEIPT_DUPLICATE_KEY")
            out[key] = value
        return out

    def invalid(_):
        raise ValueError("PROVIDER_RECEIPT_NONFINITE")

    value = json.loads(path.read_text(), object_pairs_hook=unique, parse_constant=invalid)
    if not isinstance(value, Mapping):
        raise ValueError("PROVIDER_RECEIPT_NOT_OBJECT")
    return value


def integer(value: Any) -> int | None:
    # Provider owner collector already normalizes headers to integers or None.
    # Refuse coercion, booleans, negative values, and fractional counts.
    return value if type(value) is int and value >= 0 else None


def v3_header_observations_valid(billing: Mapping[str, Any]) -> bool:
    """V3 owner emits ordered successful response headers, then the final values."""
    count = billing.get("attempt_count")
    observations = billing.get("provider_credit_header_observations")
    if (type(count) is not int or not 1 <= count <= 3
            or type(observations) is not list or len(observations) != count
            or not all(k in billing for k in ("credits_used", "credits_remaining"))):
        return False
    for ordinal, observed in enumerate(observations, 1):
        if (type(observed) is not dict
                or set(observed) != {"attempt", "credits_used_header", "credits_remaining_header"}
                or type(observed["attempt"]) is not int or observed["attempt"] != ordinal):
            return False
        for key in ("credits_used_header", "credits_remaining_header"):
            value = observed[key]
            if value is not None and integer(value) is None:
                return False
    final = observations[-1]
    for top, header in (("credits_used", "credits_used_header"),
                        ("credits_remaining", "credits_remaining_header")):
        value, original = billing[top], final[header]
        # True == 1 and 1.0 == 1 in Python; match exact primitive type too.
        if type(value) is not type(original) or value != original:
            return False
    return True


def cfgi_status(receipt: Mapping[str, Any]) -> dict[str, Any]:
    billing = receipt.get("billing") if isinstance(receipt.get("billing"), Mapping) else {}
    used = integer(billing.get("credits_used"))
    remaining = integer(billing.get("credits_remaining"))
    expected = integer(billing.get("expected_credits"))
    receipt_status = str(receipt.get("status") or "UNKNOWN")

    contract = receipt.get("contract")
    v3_valid = contract == "CFGI_OWNER_RECEIPT_v3" and v3_header_observations_valid(billing)
    # No-contract fixtures support historical normalized replay only. Native CLI
    # requires v3 identity; a declared unknown contract never gains authority.
    contract_invalid = contract is not None and not v3_valid
    observed_degraded_headers = None
    if (v3_valid and receipt_status == "DEGRADED"
            and remaining is not None and expected is not None and expected > 0
            and (billing.get("credits_used") is None or used is not None)):
        stamp = receipt.get("retrieved_at_utc")
        try:
            if type(stamp) is str and stamp.endswith("Z") and datetime.fromisoformat(
                    stamp.replace("Z", "+00:00")).tzinfo == timezone.utc:
                observed_degraded_headers = {
                    "retrieved_at_utc": stamp, "credits_used": used, "credits_remaining": remaining,
                    "expected_credits": expected,
                    "semantics": "REPORTED_HEADERS_FROM_DEGRADED_OWNER_NOT_GATE_PASS",
                }
        except (ValueError, TypeError, AttributeError, OverflowError):
            pass
    if contract_invalid:
        status = "UNKNOWN_CREDIT_HEADER_ABSENT"
        reason = "CFGI_OWNER_HEADER_OBSERVATIONS_UNVERIFIED"
        used = remaining = None
    elif receipt_status != "PASS" or expected is None or expected <= 0 or (
        billing.get("credits_used") is not None and used is None
    ) or (billing.get("credits_remaining") is not None and remaining is None):
        status = "UNKNOWN_CREDIT_HEADER_ABSENT"
        reason = "CFGI_OWNER_RECEIPT_NONPASS_OR_INVALID"
        used = remaining = None
    elif remaining is None:
        status = "UNKNOWN_CREDIT_HEADER_ABSENT"
        reason = "CFGI_X_CREDITS_REMAINING_NOT_AVAILABLE"
    elif remaining <= 0:
        status = "EXHAUSTED"
        reason = "CFGI_CREDITS_REMAINING_ZERO"
    elif expected is not None and expected > 0 and remaining < expected:
        status = "LOW_INSUFFICIENT_FOR_NEXT_STANDARD_CALL"
        reason = "CFGI_REMAINING_BELOW_CURRENT_STANDARD_CALL_COST"
    else:
        status = "PASS"
        reason = "CFGI_CREDITS_AVAILABLE"

    row = {
        "provider": "CFGI",
        "status": status,
        "reason": reason,
        "owner_receipt_status": receipt_status,
        "retrieved_at_utc": receipt.get("retrieved_at_utc"),
        "credits_used": used,
        "credits_remaining": remaining,
        "current_standard_call_expected_credits": expected,
        "semantics": "PROVIDER_REPORTED_CREDIT_HEADERS_NOT_ACCOUNT_MONTHLY_SPEND",
    }
    if observed_degraded_headers is not None:
        row["observed_degraded_headers"] = observed_degraded_headers
    return row


def build(receipt: Mapping[str, Any], source_run_id: str, now: datetime | None = None) -> dict[str, Any]:
    generated = (now or datetime.now(timezone.utc)).astimezone(timezone.utc).replace(microsecond=0)
    return budget_packet(cfgi_status(receipt), source_run_id, generated)


def budget_packet(cfgi: Mapping[str, Any], source_run_id: str, generated: datetime, *,
                  failed_attempt: Mapping[str, Any] | None = None) -> dict[str, Any]:
    if cfgi["status"] in {"EXHAUSTED", "LOW_INSUFFICIENT_FOR_NEXT_STANDARD_CALL"}:
        overall = "DEGRADED"
    elif cfgi["status"] == "PASS":
        overall = "PASS"
    else:
        overall = "UNKNOWN"
    packet = {
        "contract": CONTRACT,
        "generated_at_utc": generated.isoformat().replace("+00:00", "Z"),
        "status": overall,
        "scope": "PROVIDER_CREDITS_ONLY_NOT_ACCOUNT_MONTHLY_SPEND",
        "source_run_id": source_run_id,
        "providers": {"CFGI": cfgi},
        "exact_monthly_spend_available": False,
        "exact_remaining_monthly_budget_available": False,
        "authority": AUTHORITY,
    }
    if failed_attempt is not None:
        packet["failed_attempt"] = dict(failed_attempt)
    packet["status_sha256"] = digest(canon({k: v for k, v in packet.items() if k != "status_sha256"}))
    return packet


def build_failed_capture(raw: bytes, source_run_id: str, capture_sha256: str,
                         now: datetime | None = None) -> dict[str, Any]:
    """Build UNKNOWN from native capture evidence, never a synthetic source receipt.

    The caller must independently verify immutable Git custody and the matching
    native run/attempt before supplying the exact capture bytes and SHA-256.
    A non-pass capture does not prove a provider response, charge, or cause.
    """
    if not re.fullmatch(r"gh-[1-9][0-9]*-[1-9][0-9]*", source_run_id):
        raise ValueError("CFGI_ATTEMPT_ID_INVALID")
    if not re.fullmatch(r"[a-f0-9]{64}", capture_sha256) or digest(raw) != capture_sha256:
        raise ValueError("CFGI_CAPTURE_HASH_MISMATCH")

    def unique(pairs):
        out = {}
        for k, v in pairs:
            if k in out:
                raise ValueError("CFGI_CAPTURE_DUPLICATE_KEY")
            out[k] = v
        return out

    def invalid(_):
        raise ValueError("CFGI_CAPTURE_NONFINITE")

    capture = json.loads(raw, object_pairs_hook=unique, parse_constant=invalid)
    if (type(capture) is not dict or capture.get("contract") != "DAILY_LIVE_ANCHOR_INDEX_v3"
            or capture.get("run_id") != source_run_id):
        raise ValueError("CFGI_CAPTURE_IDENTITY_INVALID")
    plan = capture.get("execution_plan")
    if (type(plan) is not dict or plan.get("contract") != "DAILY_LIVE_ANCHOR_EXECUTION_PLAN_v2"
            or plan.get("run_id") != source_run_id
            or plan.get("trigger") != capture.get("trigger")
            or plan.get("intent_basis") != "WORKFLOW_TRIGGER_AND_SLOW_MACRO_DECISION_ONLY"
            or plan.get("plan_sha256") != digest((json.dumps(
                {k: v for k, v in plan.items() if k != "plan_sha256"},
                sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode())
            or plan.get("frozen_before_owner_execution") is not True
            or plan.get("outcome_independent") is not True
            or type(plan.get("expected_owner_statuses")) is not dict
            or plan["expected_owner_statuses"].get("cfgi_sentiment") != "PASS"):
        raise ValueError("CFGI_CAPTURE_PLAN_INVALID")
    owners = capture.get("owners")
    if type(owners) is not list:
        raise ValueError("CFGI_CAPTURE_OWNER_INVALID")
    rows = [r for r in owners if type(r) is dict and r.get("owner_id") == "cfgi_sentiment"]
    if len(rows) != 1:
        raise ValueError("CFGI_CAPTURE_OWNER_INVALID")
    row = rows[0]
    code = row.get("collector_exit_code")
    if (row.get("owner_class") != "DAILY_CONTEXT" or row.get("status") != "FAIL" or type(code) is not int or code <= 0 or code == 78
            or type(row.get("file_count")) is not int or row["file_count"] != 0
            or type(row.get("total_bytes")) is not int or row["total_bytes"] != 0
            or row.get("files") != []):
        raise ValueError("CFGI_ATTEMPT_NOT_PROVEN_FAILED_WITHOUT_FILES")
    stamp = capture.get("captured_at_utc")
    planned = plan.get("planned_at_utc")
    generated = (now or datetime.now(timezone.utc)).astimezone(timezone.utc).replace(microsecond=0)
    try:
        cap_dt = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
        plan_dt = datetime.fromisoformat(planned.replace("Z", "+00:00"))
        if (type(stamp) is not str or type(planned) is not str or not stamp.endswith("Z")
                or not planned.endswith("Z") or cap_dt.tzinfo != timezone.utc
                or plan_dt.tzinfo != timezone.utc or not plan_dt <= cap_dt <= generated):
            raise ValueError
    except (ValueError, TypeError, AttributeError, OverflowError) as exc:
        raise ValueError("CFGI_CAPTURE_CLOCK_INVALID") from exc
    observation = {
        "contract": "CFGI_OWNER_ATTEMPT_NONPASS_v1",
        "source_run_id": source_run_id, "capture_sha256": capture_sha256,
        "capture_recorded_at_utc": stamp, "planned_at_utc": planned,
        "execution_plan_sha256": plan["plan_sha256"],
        "owner_id": "cfgi_sentiment", "timeframe": "4h",
        "collector_exit_code": code, "owner_status": "FAIL", "file_count": 0,
        "provider_response": "UNPROVEN", "cause": "UNKNOWN",
        "authority": "OPERATIONAL_DIAGNOSTIC_ONLY",
    }
    cfgi = {
        "provider": "CFGI", "status": "UNKNOWN_CREDIT_HEADER_ABSENT",
        "reason": "CFGI_SOURCE_ATTEMPT_FAILED_WITHOUT_RECEIPT",
        "owner_receipt_status": "MISSING", "retrieved_at_utc": None,
        "credits_used": None, "credits_remaining": None,
        "current_standard_call_expected_credits": None,
        "semantics": "PROVIDER_REPORTED_CREDIT_HEADERS_NOT_ACCOUNT_MONTHLY_SPEND",
    }
    return budget_packet(cfgi, source_run_id, generated, failed_attempt=observation)


def write(packet: Mapping[str, Any], output_root: Path) -> dict[str, Any]:
    dt = datetime.fromisoformat(str(packet["generated_at_utc"]).replace("Z", "+00:00"))
    run_path = output_root / "runs" / dt.strftime("%Y/%m/%d") / f"{dt:%H%M%S}_{packet['status_sha256'][:12]}.json"
    run_path.parent.mkdir(parents=True, exist_ok=True)
    run_path.write_bytes(canon(packet))
    output_root.mkdir(parents=True, exist_ok=True)
    (output_root / "LATEST.json").write_bytes(canon(packet))
    return {"path": run_path.as_posix(), "latest": (output_root / "LATEST.json").as_posix(), "sha256": packet["status_sha256"], "status": packet["status"]}


def main() -> None:
    parser = argparse.ArgumentParser()
    input_group = parser.add_mutually_exclusive_group(required=True)
    input_group.add_argument("--cfgi-receipt", type=Path)
    input_group.add_argument("--cfgi-failed-capture", type=Path)
    parser.add_argument("--capture-sha256")
    parser.add_argument("--source-run-id", required=True)
    parser.add_argument("--output-root", type=Path, default=Path("03_WEEKLY_OPERATIONS/provider_budget"))
    parser.add_argument("--no-write", action="store_true")
    args = parser.parse_args()
    if args.cfgi_failed_capture:
        if not args.capture_sha256:
            parser.error("--cfgi-failed-capture needs independently verified --capture-sha256")
        packet = build_failed_capture(args.cfgi_failed_capture.read_bytes(), args.source_run_id, args.capture_sha256)
    else:
        if args.capture_sha256:
            parser.error("--capture-sha256 is only valid with --cfgi-failed-capture")
        receipt = read_json(args.cfgi_receipt)
        if receipt.get("contract") != "CFGI_OWNER_RECEIPT_v3":
            raise ValueError("CFGI_NATIVE_RECEIPT_CONTRACT_REQUIRED")
        packet = build(receipt, args.source_run_id)
    result = packet if args.no_write else write(packet, args.output_root)
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

SCRIPTS_ROOT = Path(__file__).resolve().parents[1]
if str(SCRIPTS_ROOT) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_ROOT))
from api_agent.api_gateway import PRICES_PER_MILLION, USAGE_RECONCILIATION_METHOD, estimate_cost
from api_agent.check_monthly_cost_guard import CANONICAL_LIABILITY_LEDGER
from lib.evidence_io import budget_receipt, cost_receipt_identity, created_utc, finite_nonnegative, held_usage_exposure, json_evidence_paths, load_evidence


def parse_created(value: dict) -> datetime | None:
    return created_utc(value)


def task_of(value: dict) -> str | None:
    task = value.get("task")
    if task:
        return str(task)
    if value.get("contract") == "RESEARCH_AUTOMATION_COST_RECEIPT_v1":
        return "RESEARCH_AUTOMATION"
    return None


def effective_cost(value: dict) -> tuple[float | None, bool, str | None]:
    recorded = value.get("estimated_cost_usd")
    if not finite_nonnegative(recorded):
        return None, False, "INVALID_COST_OR_TIMESTAMP"
    model = value.get("model")
    has_usage = "input_tokens" in value or "output_tokens" in value
    is_api_receipt = value.get("contract") == "API_AGENT_RECEIPT_v3"
    held_applies, held_cost, held_error = held_usage_exposure(value)
    if held_error is not None:
        return None, False, held_error
    if held_applies:
        # Unreconciled provider usage keeps its held exposure; a valid reprice may only raise it.
        i, o = value.get("input_tokens"), value.get("output_tokens")
        if model in PRICES_PER_MILLION and type(i) is int and type(o) is int and i >= 0 and o >= 0:
            return max(held_cost, estimate_cost(str(model), i, o)), False, None
        return held_cost, False, None
    if is_api_receipt and (model in PRICES_PER_MILLION or has_usage):
        if model not in PRICES_PER_MILLION:
            return None, False, "UNKNOWN_MODEL_FOR_USAGE_RECEIPT"
        input_tokens = value.get("input_tokens")
        output_tokens = value.get("output_tokens")
        if isinstance(input_tokens, bool) or isinstance(output_tokens, bool) or not isinstance(input_tokens, int) or not isinstance(output_tokens, int) or input_tokens < 0 or output_tokens < 0:
            return None, False, "INVALID_TOKEN_USAGE"
        normalized = estimate_cost(str(model), input_tokens, output_tokens)
        return normalized, abs(float(recorded) - normalized) > 1e-12, None
    return float(recorded), False, None


WEEKLY_TASK = "WEEKLY_CALIBRATION_SHADOW"
PENDING_RECEIPTS = SCRIPTS_ROOT.parent / "runtime/api-cost-ledger"


def weekly_native_liability_error(path: Path) -> str | None:
    """Current canonical native rows have no authenticated task/receipt join."""
    evidence = load_evidence(path)
    ledger = evidence.value
    if (evidence.state != "USABLE" or not isinstance(ledger, dict)
            or ledger.get("contract") != "API_PENDING_BILLING_RISK_V1"
            or ledger.get("no_retry_original_ids") is not True
            or ledger.get("requires_reconciliation_before_releasing_reserve") is not True
            or not isinstance(ledger.get("unresolved"), list)):
        return "WEEKLY_LIABILITY_EVIDENCE_UNVERIFIED"
    # Settled and separately governed owner/mission reservations remain global-only.
    # Extra task labels or similarities in costs/clocks are not attribution.
    return "WEEKLY_NATIVE_LIABILITY_UNATTRIBUTED" if ledger["unresolved"] else None


def paid_proof(value: dict, path: Path) -> tuple | None:
    """Only provider identity plus request + lane + model + UTC billing month."""
    request, model, task = (value.get(k) for k in ("request_hash", "model", "task"))
    created = parse_created(value)
    if (value.get("contract") != "API_AGENT_RECEIPT_v3" or created is None
            or not isinstance(request, str) or re.fullmatch(r"[0-9a-f]{64}", request) is None
            or not isinstance(task, str) or not task or not isinstance(model, str)
            or model not in PRICES_PER_MILLION):
        return None
    try:
        identity = cost_receipt_identity(value, path, created)
        cost, _, error = effective_cost(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if identity[0] != "paid_responses" or cost is None or error:
        return None
    return identity, request, task, model, created.year, created.month


def is_verified_completion(value: dict) -> bool:
    recon = value.get("usage_reconciliation")
    reserve = value.get("reservation_check")
    actual, _, error = effective_cost(value)
    return (value.get("status") in {"PASS", "API_OUTPUT_INVALID"}
            and isinstance(recon, dict) and isinstance(reserve, dict)
            and recon.get("result") == "RECONCILED"
            and recon.get("method") == USAGE_RECONCILIATION_METHOD
            and reserve.get("result") == "VERIFIED"
            and finite_nonnegative(recon.get("actual_cost_usd"))
            and finite_nonnegative(reserve.get("reserved_usd"))
            and actual is not None and error is None
            and 0 < actual == recon["actual_cost_usd"] == value["estimated_cost_usd"]
            <= reserve["reserved_usd"] <= 3)


def weekly_pending_errors(root: Path, published: dict) -> list[dict]:
    # The existing optional root is not the source of paid authority. A distinct
    # liability seen only there cannot silently become a zero in the weekly cap.
    if not root.exists():
        return []
    if not root.is_dir():
        return [{"path": str(root), "reason": "WEEKLY_PENDING_ROOT_UNAVAILABLE"}]
    paths, errors = json_evidence_paths(root)
    for path in paths:
        evidence = load_evidence(path)
        try:
            pending = budget_receipt(evidence.value) if isinstance(evidence.value, dict) else {}
            proof = paid_proof(pending, path)
            candidates = published.get(proof, {})
            if len(candidates) == 1:
                rendered = json.dumps(pending, sort_keys=True, allow_nan=False)
                if rendered in candidates:
                    continue  # the already-accounted receipt was mirrored
                held, _, held_err = held_usage_exposure(pending)
                if held and held_err is None and is_verified_completion(next(iter(candidates.values()))):
                    continue  # same authenticated provider responses, not a second charge
        except (TypeError, ValueError, OverflowError):
            pass
        errors.append({"path": str(path), "reason": "WEEKLY_PENDING_RECEIPT_UNATTRIBUTED_OR_CONFLICT"})
    return errors


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--receipt-root", type=Path, required=True)
    parser.add_argument("--task", required=True)
    parser.add_argument("--cap-usd", type=float, required=True)
    parser.add_argument("--reserve-usd", type=float, default=0.1)
    parser.add_argument("--weekly-liability-ledger", type=Path, default=CANONICAL_LIABILITY_LEDGER)
    parser.add_argument("--pending-ledger-root", type=Path, default=PENDING_RECEIPTS)
    args = parser.parse_args()
    if not finite_nonnegative(args.cap_usd) or not finite_nonnegative(args.reserve_usd):
        parser.error("cap and reserve must be finite nonnegative amounts")

    now = datetime.now(timezone.utc)
    spent = 0.0
    weekly = args.task == WEEKLY_TASK
    weekly_spent = Decimal(0)
    published = {}
    receipts = 0
    repriced_api_receipts = 0
    seen: dict[tuple, tuple] = {}
    errors = []
    if weekly and (liability_error := weekly_native_liability_error(args.weekly_liability_ledger)):
        errors.append({"path": str(args.weekly_liability_ledger), "reason": liability_error})
    if not args.receipt_root.is_dir():
        errors.append({"path": str(args.receipt_root), "reason": "RECEIPT_ROOT_UNAVAILABLE"})
    else:
        paths, scan_errors = json_evidence_paths(args.receipt_root)
        errors.extend(scan_errors)
        for path in paths:
            evidence = load_evidence(path)
            if evidence.state != "USABLE":
                errors.append({"path": str(path), "reason": evidence.reason})
                continue
            value = evidence.value
            if not isinstance(value, dict):
                errors.append({"path": str(path), "reason": "RECEIPT_OBJECT_REQUIRED"})
                continue
            try:
                value = budget_receipt(value)
            except ValueError as exc:
                errors.append({"path": str(path), "reason": str(exc)})
                continue
            if weekly and (proof := paid_proof(value, path)) is not None:
                published.setdefault(proof, {})[json.dumps(value, sort_keys=True, allow_nan=False)] = value
            if task_of(value) != args.task:
                continue
            created = parse_created(value)
            cost, repriced, cost_error = effective_cost(value)
            if created is None or cost_error is not None or cost is None:
                errors.append({"path": str(path), "reason": cost_error or "INVALID_COST_OR_TIMESTAMP"})
                continue
            recorded = value.get("estimated_cost_usd")
            try:
                identity = cost_receipt_identity(value, path, created)
            except ValueError:
                errors.append({'path': str(path), 'reason': 'COST_IDENTITY_INVALID'})
                continue
            accounting = (recorded, cost, created.year, created.month)
            if identity in seen:
                if seen[identity] != accounting:
                    errors.append({"path": str(path), "reason": "CONFLICTING_DUPLICATE_COST"})
                continue
            seen[identity] = accounting
            if (created.year, created.month) == (now.year, now.month):
                spent += cost
                if weekly:
                    weekly_spent += Decimal(str(cost))
                receipts += 1
                repriced_api_receipts += int(repriced)
    if weekly:
        errors.extend(weekly_pending_errors(args.pending_ledger_root, published))
    if not math.isfinite(spent):
        errors.append({"path": str(args.receipt_root), "reason": "COST_TOTAL_NONFINITE"})
        spent = None
    remaining = args.cap_usd - spent if spent is not None else None
    # The complete bounded quote can fill (but never exceed) the weekly cap.
    # Retain strict historical reserve behavior for every independent lane.
    if weekly and spent is not None:
        remaining_exact = Decimal(str(args.cap_usd)) - weekly_spent
        fits = remaining_exact >= Decimal(str(args.reserve_usd))
        remaining = float(remaining_exact)
    else:
        fits = remaining is not None and remaining > args.reserve_usd
    status = "PASS" if not errors and fits else "BLOCKED"
    print(json.dumps({
        "status": status,
        "task": args.task,
        "month": now.strftime("%Y-%m"),
        "receipts": receipts,
        "repriced_api_receipts": repriced_api_receipts,
        "cost_basis": "CURRENT_GATEWAY_PRICING_FOR_TOKENIZED_OPENAI_RECEIPTS_ELSE_RECORDED_COST",
        "spent_usd": round(spent, 8) if spent is not None else None,
        "cap_usd": args.cap_usd,
        "remaining_usd": round(remaining, 8) if remaining is not None else None,
        "reserve_usd": args.reserve_usd,
        "cost_evidence_errors": errors,
        "fail_closed": True,
    }, sort_keys=True, allow_nan=False))
    if status != "PASS":
        raise SystemExit("api_lane_budget_blocked")


if __name__ == "__main__":
    main()

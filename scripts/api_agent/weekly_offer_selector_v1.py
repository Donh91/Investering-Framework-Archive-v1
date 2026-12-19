#!/usr/bin/env python3
"""Weekly calibration offer selector: at most one inference and one publication per frozen week.

Subcommands (each prints GitHub step outputs as key=value lines):

select          Before any inference. Checks the calibration cohort, a prior write-ahead marker, and both budget
                fences with zero reserve. Quotes and counts the primary (Sol) request. The separate fallback offer
                (Terra) is considered only when the primary was refused before any POST for one of two proven
                reasons: a valid exact count prices above the single-request cap, or both fences read clean
                evidence and refuse only the size of the primary reservation. Unknown or conflicting spend, a
                failed count, drift, or a refused fallback means NO_INFERENCE. Writes OFFER_DECISION.json.
                Token counting is nonbillable and is not an inference call.
marker          Before the POST, in a checkout of current main: re-checks both fences with the chosen reservation
                against main's receipts and writes the durable held-exposure write-ahead receipt for the week.
                The workflow commits and reads it back on main before the API step may run.
no-inference    A zero-cost receipt that says honestly that no AI analysis was produced, and why.
release-marker  In the publication commit only: removes this run's marker when the published gateway receipt
                is for the same run and the same exact request, so the cost is held in exactly one place.
                A foreign marker, or one without its matching receipt, stays and keeps the reserved exposure.
"""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import io
import json
import math
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

SCRIPTS_ROOT = Path(__file__).resolve().parents[1]
if str(SCRIPTS_ROOT) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_ROOT))
from api_agent import api_gateway as gateway  # noqa: E402
from api_agent import check_api_lane_budget as lane_guard  # noqa: E402
from api_agent import check_monthly_cost_guard as monthly_guard  # noqa: E402

TASK = "WEEKLY_CALIBRATION_SHADOW"
DECISION_NAME = "OFFER_DECISION.json"
MARKER_NAME = "INFERENCE_WRITE_AHEAD_RECEIPT.json"
MARKER_CONTRACT = "WEEKLY_INFERENCE_WRITE_AHEAD_v1"
NO_INFERENCE_STATUS = "BLOCKED_NO_INFERENCE"
COHORT_CONTRACT = "CALIBRATION_COHORT_ELIGIBILITY_v1"
RECEIPT_ROOT_REL = "research/api_agent/outputs"
WEEKLY_OUTPUT_REL = "research/api_agent/outputs/weekly"
LEDGER_REL = "research/api_agent/coordination/API_PENDING_BILLING_RISK_V1.json"
REGISTRY_REL = "research/api_agent/API_TASK_REGISTRY_v1.json"
MONTHLY_RESERVE_USD = 4.0


def canonical(value: Any) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run_main(fn: Callable[[], Any], argv: list[str], env: dict[str, str | None] | None = None) -> tuple[bool, str, str | None]:
    """Run an existing guard or gateway main() in-process: (exited cleanly, stdout, exit reason)."""
    saved_argv, saved_env = sys.argv, {k: os.environ.get(k) for k in (env or {})}
    sys.argv = ["prog", *[str(a) for a in argv]]
    for key, value in (env or {}).items():
        if value is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = value
    out = io.StringIO()
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            fn()
        return True, out.getvalue(), None
    except SystemExit as exc:
        code = exc.code
        return code in (None, 0), out.getvalue(), None if code in (None, 0) else str(code)
    except Exception as exc:  # noqa: BLE001 - any crash is a refusal, never a pass
        return False, out.getvalue(), f"CRASH:{type(exc).__name__}"
    finally:
        sys.argv = saved_argv
        for key, value in saved_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def last_json(text: str) -> dict[str, Any] | None:
    for line in reversed(text.strip().splitlines()):
        try:
            value = json.loads(line)
        except ValueError:
            continue
        return value if isinstance(value, dict) else None
    return None


def checked_caps(lane_cap: Any, hard_stop: Any) -> tuple[float, float]:
    """The workflow selects the caps (policy lane cap, monthly hard stop); this selector never changes them."""
    caps = (float(lane_cap), float(hard_stop))
    if not all(math.isfinite(c) and c > 0 for c in caps):
        raise SystemExit("CAPS_INVALID")
    return caps


def guard(kind: str, repo_root: Path, pending_root: Path, reserve: float, caps: tuple[float, float]) -> dict[str, Any]:
    lane_cap, hard_stop = caps
    receipts, ledger = repo_root / RECEIPT_ROOT_REL, repo_root / LEDGER_REL
    if kind == "lane":
        fn = lane_guard.main
        argv = ["--receipt-root", receipts, "--task", TASK, "--cap-usd", lane_cap, "--reserve-usd", f"{reserve:.8f}",
                "--weekly-liability-ledger", ledger, "--pending-ledger-root", pending_root]
    else:
        fn = monthly_guard.main
        argv = ["--receipt-root", receipts, "--pending-ledger-root", pending_root, "--liability-ledger", ledger,
                "--hard-stop-usd", hard_stop, "--reserve-usd", MONTHLY_RESERVE_USD,
                "--new-request-upper-usd", f"{reserve:.8f}"]
    ok, out, reason = run_main(fn, argv)
    result = last_json(out)
    passed = ok and isinstance(result, dict) and result.get("status") == "PASS"
    clean = (isinstance(result, dict) and result.get("cost_evidence_errors") == []
             and all(type(result.get(k)) in (int, float) and math.isfinite(result[k])
                     for k in (("remaining_usd",) if kind == "lane" else ("remaining_usd", "owner_remaining_usd"))))
    return {"guard": kind, "reserve_usd": reserve, "passed": passed, "clean_evidence": clean,
            "exit": reason, "result": result}


def fence(repo_root: Path, pending_root: Path, reserve: float, caps: tuple[float, float]) -> dict[str, Any]:
    """PASS, SIZE_ONLY (clean evidence, refused only because of this reservation's size) or BLOCKED."""
    rows = [guard(k, repo_root, pending_root, reserve, caps) for k in ("lane", "monthly")]
    if all(r["passed"] for r in rows):
        status = "PASS"
    elif all(r["passed"] or (r["clean_evidence"] and r["result"].get("status") == "BLOCKED") for r in rows):
        status = "SIZE_ONLY"
    else:
        status = "BLOCKED"
    return {"status": status, "reserve_usd": reserve, "guards": rows}


def cohort_failure(context: Any) -> str | None:
    cohort = context.get("calibration_cohort") if isinstance(context, dict) else None
    if not isinstance(cohort, dict) or cohort.get("contract") != COHORT_CONTRACT:
        return "COHORT_GATE_ABSENT"
    if cohort.get("status") != "APPLIED" or cohort.get("filter_applied") is not True:
        return "COHORT_NOT_APPLIED"
    lanes = cohort.get("lanes")
    if not isinstance(lanes, dict) or not any(isinstance(v, dict) and v.get("status") == "EVALUABLE" for v in lanes.values()):
        return "COHORT_EMPTY"
    return None


def week_rel(freeze: dict[str, Any]) -> str:
    year, week = freeze.get("iso_year"), freeze.get("iso_week")
    if type(year) is not int or type(week) is not int or not 1 <= week <= 53:
        raise SystemExit("FREEZE_WEEK_INVALID")
    return f"{year}/W{week:02d}"


def gateway_argv(a: argparse.Namespace, offer: str, out_dir: Path) -> list[Any]:
    return ["--task", TASK, "--registry", a.registry, "--prompt-file", a.prompt_file, "--context-file", a.context_file,
            "--output-dir", out_dir, "--intended-write-prefix", WEEKLY_OUTPUT_REL + "/", "--offer", offer]


def quote(a: argparse.Namespace, offer: str) -> dict[str, Any]:
    out_dir = a.output_dir / offer
    ok, _, reason = run_main(gateway.main, [*gateway_argv(a, offer, out_dir), "--quote-only"])
    path = out_dir / "quote.json"
    try:
        q = json.loads(path.read_text())
    except (OSError, ValueError):
        q = None
    if not ok or not isinstance(q, dict) or q.get("status") != "RESERVED":
        return {"ok": False, "reason": f"{offer.upper()}_QUOTE_REFUSED:{reason or 'NO_QUOTE'}"}
    reserved = q.get("reserved_usd")
    if type(reserved) not in (int, float) or not math.isfinite(reserved) or not 0 < reserved <= 3:
        return {"ok": False, "reason": f"{offer.upper()}_QUOTE_REFUSED:RESERVED_USD"}
    return {"ok": True, "path": path, "reserved_usd": f"{reserved:.8f}", "reserved": float(reserved),
            "sha256": sha256_file(path), "bindings": {k: q.get(k) for k in gateway.BINDING_KEYS}, "quote": q}


def count(a: argparse.Namespace, offer: str, q: dict[str, Any]) -> dict[str, Any]:
    out_dir = a.output_dir / offer
    ok, _, reason = run_main(gateway.main, [*gateway_argv(a, offer, out_dir), "--count-only",
                                            "--reservation", q["path"], "--reserved-usd", q["reserved_usd"]])
    try:
        c = json.loads((out_dir / "count.json").read_text())
    except (OSError, ValueError):
        c = None
    if not ok or not isinstance(c, dict) or c.get("contract") != gateway.COUNT_RECEIPT_CONTRACT or c.get("post_attempted") is not False:
        return {"result": f"COUNT_UNAVAILABLE:{reason or 'NO_COUNT'}", "count": None}
    return {"result": c.get("result"), "count": c, "sha256": sha256_file(out_dir / "count.json")}


def valid_over_cap(c: dict[str, Any]) -> bool:
    """A valid exact count that prices the request above the single-request cap; nothing else is a cap refusal."""
    tc = (c.get("count") or {}).get("token_count") if isinstance(c.get("count"), dict) else None
    cap = (c.get("count") or {}).get("single_request_cap_usd")
    return (c.get("result") == "TOKEN_COUNT_UPPER_ABOVE_CAP" and isinstance(tc, dict)
            and type(tc.get("input_tokens")) is int and tc["input_tokens"] > 0
            and type(tc.get("upper_usd")) in (int, float) and math.isfinite(tc["upper_usd"])
            and type(cap) in (int, float) and tc["upper_usd"] > cap and "error" not in tc)


def emit(values: dict[str, Any]) -> None:
    for key, value in values.items():
        print(f"{key}={'' if value is None else value}")


def cmd_select(a: argparse.Namespace) -> None:
    now = datetime.now(timezone.utc)
    caps = checked_caps(a.lane_cap_usd, a.monthly_hard_stop_usd)
    a.output_dir.mkdir(parents=True, exist_ok=True)
    context = json.loads(a.context_file.read_text())
    freeze = json.loads(a.freeze_file.read_text())
    week = week_rel(freeze)
    decision: dict[str, Any] = {
        "contract": gateway.OFFER_DECISION_CONTRACT, "task": TASK, "week": week,
        "freeze_sha256": freeze.get("freeze_sha256"), "run_id": os.environ.get("GITHUB_RUN_ID"),
        "run_attempt": os.environ.get("GITHUB_RUN_ATTEMPT"), "created_at_utc": now.isoformat().replace("+00:00", "Z"),
        "caps": {"weekly_lane_cap_usd": caps[0], "monthly_hard_stop_usd": caps[1],
                 "monthly_reserve_usd": MONTHLY_RESERVE_USD, "single_request_cap_usd": None},
        "decision": None, "reasons": [], "bindings": None,
        "primary": {"offer": "primary", "post_attempted": False, "trigger": None},
        "fallback": None, "chosen": None,
        "rule": ("Primary first. The fallback runs only after a primary refusal proven before any POST: a valid exact "
                 "count above the single-request cap, or clean budget evidence refusing only the primary reservation "
                 "size. Anything else means no inference and an honest deterministic publication."),
    }

    def finish(kind: str, reason: str | None = None, chosen: dict[str, Any] | None = None) -> None:
        decision["decision"] = kind
        if reason:
            decision["reasons"].append(reason)
        decision["chosen"] = chosen
        path = a.output_dir / DECISION_NAME
        path.write_bytes(canonical(decision))
        emit({"decision": kind, "offer": (chosen or {}).get("offer"), "reservation": (chosen or {}).get("reservation_path"),
              "reserved_usd": (chosen or {}).get("reserved_usd"), "reason": reason or kind,
              "decision_path": path, "decision_sha256": sha256_file(path), "week": week})

    if os.environ.get("GITHUB_ACTIONS") == "true" and os.environ.get("GITHUB_RUN_ATTEMPT") != "1":
        return finish("NO_INFERENCE", "RUN_ATTEMPT_NOT_FIRST_PRIOR_ATTEMPT_MAY_HAVE_SENT")
    if (reason := cohort_failure(context)) is not None:
        return finish("NO_INFERENCE", reason)
    if (a.repo_root / WEEKLY_OUTPUT_REL / week / MARKER_NAME).exists():
        return finish("NO_INFERENCE", "PRIOR_INFERENCE_MARKER_PRESENT")
    base = fence(a.repo_root, a.pending_ledger_root, 0.0, caps)
    decision["baseline_fence"] = base
    if base["status"] != "PASS":
        return finish("NO_INFERENCE", "BUDGET_EVIDENCE_BLOCKED_AT_ZERO_RESERVE")
    pq = quote(a, "primary")
    if not pq["ok"]:
        return finish("NO_INFERENCE", pq["reason"])
    decision["bindings"] = pq["bindings"]
    decision["caps"]["single_request_cap_usd"] = pq["quote"].get("single_request_cap_usd")
    pf = fence(a.repo_root, a.pending_ledger_root, pq["reserved"], caps)
    primary = decision["primary"]
    primary.update({"reserved_usd": pq["reserved_usd"], "reservation_sha256": pq["sha256"], "fence": pf})
    trigger = None
    if pf["status"] == "PASS":
        pc = count(a, "primary", pq)
        primary.update({"count_result": pc["result"], "count_sha256": pc.get("sha256"),
                        "model": (pc.get("count") or {}).get("model"),
                        "request_sha256": (pc.get("count") or {}).get("request_sha256")})
        if pc["result"] == "FITS":
            return finish("PRIMARY", None, {
                "offer": "primary", "model": primary["model"], "request_sha256": primary["request_sha256"],
                "reservation_path": str(pq["path"]), "reservation_sha256": pq["sha256"], "reserved_usd": pq["reserved_usd"]})
        if not valid_over_cap(pc):
            return finish("NO_INFERENCE", f"PRIMARY_{pc['result']}")
        trigger = "PRIMARY_COUNT_ABOVE_SINGLE_REQUEST_CAP"
    elif pf["status"] == "SIZE_ONLY":
        trigger = "PRIMARY_RESERVATION_ABOVE_REMAINING_BUDGET"
    else:
        return finish("NO_INFERENCE", "PRIMARY_BUDGET_EVIDENCE_BLOCKED")
    primary["trigger"] = trigger
    decision["reasons"].append(trigger)
    fq = quote(a, "fallback")
    if not fq["ok"]:
        return finish("NO_INFERENCE", fq["reason"])
    fallback: dict[str, Any] = {"offer": "fallback", "reserved_usd": fq["reserved_usd"], "reservation_sha256": fq["sha256"]}
    decision["fallback"] = fallback
    if fq["bindings"] != pq["bindings"]:
        return finish("NO_INFERENCE", "FALLBACK_SOURCE_OR_REQUEST_DRIFT")
    ff = fence(a.repo_root, a.pending_ledger_root, fq["reserved"], caps)
    fallback["fence"] = ff
    if ff["status"] != "PASS":
        return finish("NO_INFERENCE", "FALLBACK_BUDGET_REFUSED")
    fc = count(a, "fallback", fq)
    fallback.update({"count_result": fc["result"], "count_sha256": fc.get("sha256"),
                     "model": (fc.get("count") or {}).get("model"),
                     "request_sha256": (fc.get("count") or {}).get("request_sha256")})
    if fc["result"] != "FITS":
        return finish("NO_INFERENCE", f"FALLBACK_{fc['result']}")
    return finish("FALLBACK", None, {
        "offer": "fallback", "model": fallback["model"], "request_sha256": fallback["request_sha256"],
        "reservation_path": str(fq["path"]), "reservation_sha256": fq["sha256"], "reserved_usd": fq["reserved_usd"]})


def _parse_decision(raw: bytes) -> dict[str, Any]:
    decision = json.loads(raw.decode("utf-8"))
    chosen = decision.get("chosen") if isinstance(decision, dict) else None
    if (not isinstance(decision, dict) or decision.get("contract") != gateway.OFFER_DECISION_CONTRACT
            or decision.get("decision") not in ("PRIMARY", "FALLBACK") or not isinstance(chosen, dict)
            or chosen.get("offer") != decision["decision"].lower()):
        raise SystemExit("OFFER_DECISION_NOT_AN_INFERENCE")
    return decision


def cmd_marker(a: argparse.Namespace) -> None:
    try:
        raw_decision = a.decision.read_bytes()
        decision = _parse_decision(raw_decision)
    except (OSError, ValueError):
        raise SystemExit("OFFER_DECISION_UNREADABLE") from None
    caps = checked_caps((decision.get("caps") or {}).get("weekly_lane_cap_usd"),
                        (decision.get("caps") or {}).get("monthly_hard_stop_usd"))
    chosen = decision["chosen"]
    try:
        raw_reservation = Path(chosen["reservation_path"]).read_bytes()
        if hashlib.sha256(raw_reservation).hexdigest() != chosen.get("reservation_sha256"):
            raise ValueError
        reservation = json.loads(raw_reservation.decode("utf-8"))
        reserved = reservation.get("reserved_usd") if isinstance(reservation, dict) else None
        chosen_usd = chosen.get("reserved_usd")
        if (type(reserved) not in (int, float) or not 0 < reserved <= 3
                or reservation.get("status") != "RESERVED" or not isinstance(chosen_usd, str)
                or chosen_usd != f"{reserved:.8f}"):
            raise ValueError
    except (KeyError, OSError, TypeError, ValueError):
        raise SystemExit("MARKER_RESERVATION_MISMATCH") from None
    week_dir = a.repo_root / WEEKLY_OUTPUT_REL / decision["week"]
    marker = week_dir / MARKER_NAME
    if marker.exists():
        raise SystemExit("PRIOR_INFERENCE_MARKER_PRESENT")
    if (week_dir / "MASTER_MONDAY_DELIVERY_POINTER.json").exists() and a.force_reissue != "true":
        raise SystemExit("WEEK_ALREADY_PUBLISHED")
    check = fence(a.repo_root, a.pending_ledger_root, reserved, caps)
    if check["status"] != "PASS":
        raise SystemExit("MARKER_FENCE_REFUSED_ON_MAIN")
    registry = json.loads((a.repo_root / REGISTRY_REL).read_text())
    value = {
        "contract": "API_AGENT_RECEIPT_v3", "task": TASK, "model": chosen["model"], "offer": chosen["offer"],
        "request_hash": chosen["request_sha256"], "response_id": None, "response_ids": [],
        "input_tokens": None, "output_tokens": None, "estimated_cost_usd": reserved,
        "created_unix": int(time.time()), "status": "BLOCKED_USAGE_UNRECONCILED", "blocked_reason": "USAGE_UNRECONCILED",
        "authority": registry["authority"],
        "usage_reconciliation": {"method": gateway.USAGE_RECONCILIATION_METHOD, "result": "UNRECONCILED",
                                 "reasons": ["WRITE_AHEAD_BEFORE_INFERENCE"], "reserved_usd": reserved,
                                 "held_exposure_usd": reserved, "basis": "RESERVED_EXPOSURE_HELD_UNTIL_RECONCILED"},
        "durable_write_ahead": {"contract": MARKER_CONTRACT, "week": decision["week"],
                                "run_id": os.environ.get("GITHUB_RUN_ID"), "run_attempt": os.environ.get("GITHUB_RUN_ATTEMPT"),
                                "freeze_sha256": decision.get("freeze_sha256"), "decision_sha256": hashlib.sha256(raw_decision).hexdigest(),
                                "reservation_sha256": chosen["reservation_sha256"],
                                "release_rule": ("Removed only in this run's publication commit when the published gateway "
                                                 "receipt has the same request hash; otherwise it stays and holds the reserve.")},
    }
    week_dir.mkdir(parents=True, exist_ok=True)
    marker.write_bytes(canonical(value))
    emit({"marker": marker.relative_to(a.repo_root).as_posix(), "marker_sha256": sha256_file(marker)})


def cmd_no_inference(a: argparse.Namespace) -> None:
    reason = a.reason.strip() or "UNSPECIFIED"
    context = json.loads(a.context_file.read_text())
    task = json.loads(a.registry.read_text())["tasks"][TASK]
    model, effort = task.get("model"), task.get("reasoning_effort")
    if not isinstance(model, str) or model not in gateway.PRICES_PER_MILLION:
        raise SystemExit("NO_INFERENCE_MODEL_NOT_ADMITTED")
    output = gateway.blocked_output("NO_INFERENCE:" + reason, TASK)
    receipt = {"contract": "API_AGENT_RECEIPT_v3", "task": TASK, "model": model, "reasoning_effort": effort,
               "context_hash": hashlib.sha256(canonical(context)).hexdigest(), "prompt_hash": None,
               "output_hash": hashlib.sha256(canonical(output)).hexdigest(), "request_hash": None,
               "response_id": None, "response_ids": [], "attempt_count": 0, "input_tokens": 0, "output_tokens": 0,
               "estimated_cost_usd": 0.0, "created_unix": int(time.time()), "status": NO_INFERENCE_STATUS,
               "blocked_reason": "NO_INFERENCE:" + reason, "post_attempted": False,
               "authority": json.loads(a.registry.read_text())["authority"]}
    a.output_dir.mkdir(parents=True, exist_ok=True)
    (a.output_dir / "output.json").write_bytes(canonical(output))
    (a.output_dir / "receipt.json").write_bytes(canonical(receipt))
    emit({"no_inference_reason": reason})


def cmd_release_marker(a: argparse.Namespace) -> None:
    marker = a.repo_root / WEEKLY_OUTPUT_REL / a.week / MARKER_NAME
    if not marker.exists():
        return emit({"marker_release": "NO_MARKER"})
    try:
        held = json.loads(marker.read_text())
        receipt = json.loads(a.api_receipt.read_text()) if a.api_receipt.is_file() else None
    except (OSError, ValueError):
        return emit({"marker_release": "KEPT_UNREADABLE"})
    ahead = held.get("durable_write_ahead") if isinstance(held, dict) else None
    if not isinstance(ahead, dict) or ahead.get("run_id") != a.run_id:
        return emit({"marker_release": "KEPT_FOREIGN_RUN"})
    if (not isinstance(receipt, dict) or receipt.get("contract") != "API_AGENT_RECEIPT_v3" or receipt.get("task") != TASK
            or receipt.get("status") == NO_INFERENCE_STATUS or not isinstance(held.get("request_hash"), str)
            or receipt.get("request_hash") != held["request_hash"] or receipt.get("model") != held.get("model")
            or receipt.get("offer") != held.get("offer") or "estimated_cost_usd" not in receipt):
        return emit({"marker_release": "KEPT_RECEIPT_NOT_PROVEN"})
    marker.unlink()
    emit({"marker_release": "RELEASED_TO_PUBLISHED_RECEIPT"})


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("select")
    for name in ("--registry", "--prompt-file", "--context-file", "--freeze-file", "--output-dir"):
        s.add_argument(name, type=Path, required=True)
    s.add_argument("--repo-root", type=Path, default=Path("."))
    s.add_argument("--lane-cap-usd", required=True)
    s.add_argument("--monthly-hard-stop-usd", required=True)
    s.add_argument("--pending-ledger-root", type=Path, default=Path("runtime/api-cost-ledger"))
    m = sub.add_parser("marker")
    m.add_argument("--decision", type=Path, required=True)
    m.add_argument("--repo-root", type=Path, required=True)
    m.add_argument("--pending-ledger-root", type=Path, default=Path("runtime/api-cost-ledger"))
    m.add_argument("--force-reissue", default="false")
    n = sub.add_parser("no-inference")
    n.add_argument("--registry", type=Path, required=True)
    n.add_argument("--context-file", type=Path, required=True)
    n.add_argument("--output-dir", type=Path, required=True)
    n.add_argument("--reason", required=True)
    r = sub.add_parser("release-marker")
    r.add_argument("--repo-root", type=Path, default=Path("."))
    r.add_argument("--week", required=True)
    r.add_argument("--run-id", required=True)
    r.add_argument("--api-receipt", type=Path, required=True)
    a = ap.parse_args(argv)
    {"select": cmd_select, "marker": cmd_marker, "no-inference": cmd_no_inference,
     "release-marker": cmd_release_marker}[a.cmd](a)


if __name__ == "__main__":
    main()

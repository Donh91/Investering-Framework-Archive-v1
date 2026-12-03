"""F-EVT: the P1 shadow cause scored from committed receipts, ledger rows and hourly bars.

Implements the locked registrations P1_GATE_4W_v1 (G4 gate) and P1_KILL_8W_v1
(section 4.4 of the spec). Inputs are records that wrap one producer document
each with its provenance:

    {"doc": <receipt | ledger row | hourly bar>, "source_commit": "...",
     "source_sha256": "...", "committed_at_utc": "..."}

Records whose first main commit is later than ``now`` are not read (point in
time). Missing data never confirms, never re-arms and never counts as quiet.

The gate protects the weekly slot of the CN paid risk renewal (CN-05): at
most 1 paid call per ISO week, a limit for that renewal only; Master Monday
is outside the CN paid budget (owner 2026-12-03 D4). This module makes no
call of any kind.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Iterable, Mapping, Sequence

from scripts.research.scoreboard_1596 import schema

RECEIPT_CONTRACT = "COMPASS_EVENT_SHADOW_WOULD_TRIGGER_v1"
LIVE_HOT = "HOT_DOWNSIDE_REASSESSMENT"
KNOWN_SHADOW_STATUSES = ("EVALUATED", "BAR_ALREADY_EVALUATED", "HOURLY_SOURCE_STALE", "HOURLY_TAPE_INCOMPLETE")
CONFIRMED, UNCONFIRMED, UNTESTABLE, PENDING = "CONFIRMED", "UNCONFIRMED", "UNTESTABLE", "PENDING"
NOT_EVALUABLE = "NOT_EVALUABLE"


# --------------------------------------------------------------------------- parameters
def params(registration: Mapping[str, Any]) -> dict[str, Any]:
    subject = registration["subject"]
    firing = subject["firing"]
    metric = registration["metric"]
    conf, joint = metric["confirmation"], metric["joint"]
    validity = registration["week_validity"]
    rule = registration["decision_rule"]
    return {
        "cause": str(subject["cause"]),
        "receipt_kind": str(firing["receipt_kind"]),
        "threshold_pct": float(firing["threshold_pct"]),
        "factor": float(conf["factor"]),
        "window_hours": int(conf["window_hours"]),
        "short_lead_minutes": float(joint["short_lead_minutes"]),
        "pairing_hours": 24,
        "bars_per_week": int(validity["bars_per_week"]),
        "min_bars": int(validity["min_bars_evaluated"]),
        "max_gap": int(validity["max_consecutive_unevaluated_bars"]),
        "authority_flags": tuple(rule.get("G4_authority_flags") or (
            "user_notification", "paid_call", "compass_dispatch", "official_compass_change",
            "published_state_change", "portfolio_execution")),
    }


# --------------------------------------------------------------------------- record access
def _doc(record: Mapping[str, Any]) -> Mapping[str, Any]:
    doc = record.get("doc")
    return doc if isinstance(doc, Mapping) else {}


def _shadow(doc: Mapping[str, Any]) -> Mapping[str, Any]:
    out = doc.get("shadow_p1")
    return out if isinstance(out, Mapping) else {}


def _cite(record: Mapping[str, Any]) -> dict[str, Any]:
    return schema.provenance(record)


def _sorted_ledger(ledger: Iterable[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    rows = [r for r in ledger if schema.parse_utc(_doc(r).get("evaluated_at_utc")) is not None]
    return sorted(rows, key=lambda r: (schema.parse_utc(_doc(r)["evaluated_at_utc"]),
                                       str(_doc(r).get("market_observation_open_utc")),
                                       schema.canonical_bytes(_doc(r))))


# --------------------------------------------------------------------------- firings
def firings(receipts: Iterable[Mapping[str, Any]], p: Mapping[str, Any]) -> tuple[list[dict], list[dict]]:
    """One firing per (bar_open_utc, cause): the earliest receipt; later ones are duplicates."""
    candidates = []
    for record in receipts:
        doc = _doc(record)
        if doc.get("cause_code") != p["cause"] or doc.get("kind") != p["receipt_kind"]:
            continue
        bar = schema.parse_utc(doc.get("bar_open_utc"))
        evaluated = schema.parse_utc(doc.get("evaluated_at_utc"))
        if bar is None or evaluated is None:
            continue
        candidates.append((bar, evaluated, schema.canonical_bytes(doc), record))
    candidates.sort(key=lambda c: (c[0], c[1], c[2]))
    seen: set[tuple[datetime, str]] = set()
    kept, duplicates = [], []
    for bar, evaluated, _, record in candidates:
        doc = _doc(record)
        observation = doc.get("triggering_observation") if isinstance(doc.get("triggering_observation"), Mapping) else {}
        item = {
            "bar_open_utc": bar, "evaluated_at_utc": evaluated,
            "bar_close_utc": schema.parse_utc(doc.get("bar_close_utc")),
            "close": schema.finite(observation.get("close")),
            "receipt_id": doc.get("receipt_id"), "record": record,
        }
        key = (bar, p["cause"])
        if key in seen:
            duplicates.append(item)
        else:
            seen.add(key)
            kept.append(item)
    return kept, duplicates


def rearm_violations(fired: Sequence[Mapping[str, Any]], ledger: Iterable[Mapping[str, Any]],
                     p: Mapping[str, Any]) -> list[dict]:
    """A later firing needs an EVALUATED, USABLE, above-the-line shadow bar strictly between the two."""
    rearm_bars = []
    for record in ledger:
        shadow = _shadow(_doc(record))
        drawdown = schema.finite(shadow.get("p1_drawdown_from_prior24h_peak_pct"))
        bar = schema.parse_utc(shadow.get("bar_open_utc"))
        if (shadow.get("status") == "EVALUATED" and shadow.get("p1_status") == "USABLE" and bar is not None
                and drawdown is not None and drawdown > p["threshold_pct"]):
            rearm_bars.append(bar)
    out = []
    for prev, cur in zip(fired, fired[1:]):
        if not any(prev["bar_open_utc"] < bar < cur["bar_open_utc"] for bar in rearm_bars):
            out.append({"bar_open_utc": schema.iso(cur["bar_open_utc"]), "previous_bar_open_utc": schema.iso(prev["bar_open_utc"])})
    return out


# --------------------------------------------------------------------------- outcomes
def bar_closes(bars: Iterable[Mapping[str, Any]]) -> dict[datetime, float]:
    out: dict[datetime, float] = {}
    for record in bars:
        doc = _doc(record)
        t, close = schema.parse_utc(doc.get("bar_open_utc")), schema.finite(doc.get("close"))
        if t is not None and close is not None and close > 0:
            out[t] = close
    return out


def confirmation(firing: Mapping[str, Any], closes: Mapping[datetime, float], p: Mapping[str, Any],
                 now: datetime) -> str:
    """CONFIRMED | UNCONFIRMED | UNTESTABLE | PENDING over the bars opening +1 h .. +window_hours h."""
    base = firing.get("close")
    if base is None:
        return UNTESTABLE
    line = base * p["factor"]
    window = [firing["bar_open_utc"] + k * schema.HOUR for k in range(1, p["window_hours"] + 1)]
    if any(t in closes and closes[t] <= line for t in window):
        return CONFIRMED
    if window[-1] + schema.HOUR > now:
        return PENDING
    if any(t not in closes for t in window):
        return UNTESTABLE
    return UNCONFIRMED


def counts_unconfirmed(status: str) -> bool:
    return status in (UNCONFIRMED, UNTESTABLE)


def live_heat_entries(ledger: Iterable[Mapping[str, Any]]) -> list[datetime]:
    """Rows that are HOT while the previous row (by evaluated_at_utc) is not; the first row never is."""
    rows = _sorted_ledger(ledger)
    out = []
    for prev, cur in zip(rows, rows[1:]):
        if _doc(cur).get("heat_state") == LIVE_HOT and _doc(prev).get("heat_state") != LIVE_HOT:
            out.append(schema.parse_utc(_doc(cur)["evaluated_at_utc"]))
    return out


def pair(firing: Mapping[str, Any], entries: Sequence[datetime], p: Mapping[str, Any]) -> dict[str, Any]:
    window = timedelta(hours=p["pairing_hours"])
    t = firing["evaluated_at_utc"]
    near = sorted(e for e in entries if abs(e - t) <= window)
    if not near:
        return {"joint": False, "lead_minutes": None, "short_lead": None, "heat_entry_utc": None}
    lead = (near[0] - t).total_seconds() / 60
    return {"joint": True, "lead_minutes": lead, "short_lead": lead < p["short_lead_minutes"],
            "heat_entry_utc": schema.iso(near[0])}


# --------------------------------------------------------------------------- weekly coverage
def week_coverage(ledger: Iterable[Mapping[str, Any]], week: str, p: Mapping[str, Any]) -> dict[str, Any]:
    bars = schema.week_bars(week)
    start, end = bars[0], bars[-1] + schema.HOUR
    evaluated: set[datetime] = set()
    unknown = 0
    rows = 0
    for record in ledger:
        doc = _doc(record)
        shadow = _shadow(doc)
        anchor = schema.parse_utc(doc.get("market_observation_open_utc")) or schema.parse_utc(doc.get("evaluated_at_utc"))
        if anchor is not None and start <= anchor < end:
            rows += 1
            if shadow.get("status") not in KNOWN_SHADOW_STATUSES:
                unknown += 1
        bar = schema.parse_utc(shadow.get("bar_open_utc"))
        if shadow.get("status") == "EVALUATED" and bar is not None and start <= bar < end:
            evaluated.add(bar)
    gap = run = 0
    for bar in bars:
        run = 0 if bar in evaluated else run + 1
        gap = max(gap, run)
    valid = len(evaluated) >= p["min_bars"] and gap <= p["max_gap"] and unknown == 0
    return {"week": week, "ledger_rows": rows, "bars_evaluated": len(evaluated), "bars_per_week": len(bars),
            "max_consecutive_unevaluated": gap, "unknown_shadow_status_rows": unknown, "valid": valid}


# --------------------------------------------------------------------------- integrity (G4)
def authority_violations(records: Iterable[Mapping[str, Any]], flags: Sequence[str]) -> int:
    """A missing authority block is unproven authority and counts as a violation."""
    bad = 0
    for record in records:
        authority = _doc(record).get("authority")
        if not isinstance(authority, Mapping) or any(authority.get(f) is not False for f in flags):
            bad += 1
    return bad


def bar_commit_violations(fired: Iterable[Mapping[str, Any]], bar_commits: Mapping[str, Any]) -> list[str]:
    out = []
    for f in fired:
        committed = schema.parse_utc((bar_commits or {}).get(schema.iso(f["bar_open_utc"])))
        if committed is None or committed > f["evaluated_at_utc"]:
            out.append(schema.iso(f["bar_open_utc"]))
    return out


def attestation_ok(attestation: Any) -> bool:
    return (isinstance(attestation, Mapping) and attestation.get("replay_fixture_test") == "PASS"
            and isinstance(attestation.get("main_commit"), str) and len(attestation["main_commit"]) == 40)


# --------------------------------------------------------------------------- shared assembly
def _week_of(t: datetime) -> str:
    return schema.week_key(t)


def _in_window(records: Iterable[Mapping[str, Any]], weeks: set[str], key: str) -> list[Mapping[str, Any]]:
    out = []
    for record in records:
        doc = _doc(record)
        t = schema.parse_utc(doc.get(key)) or schema.parse_utc(doc.get("evaluated_at_utc"))
        if t is not None and _week_of(t) in weeks:
            out.append(record)
    return out


def assemble(inputs: Mapping[str, Any], p: Mapping[str, Any], now: datetime) -> dict[str, Any]:
    receipts, ex_r = schema.split_admitted(inputs.get("receipts") or [], now)
    ledger, ex_l = schema.split_admitted(inputs.get("ledger") or [], now)
    bars, ex_b = schema.split_admitted(inputs.get("bars") or [], now)
    fired, duplicates = firings(receipts, p)
    closes = bar_closes(bars)
    entries = live_heat_entries(ledger)
    rows = []
    for f in fired:
        joint = pair(f, entries, p)
        delay = None if f["bar_close_utc"] is None else (f["evaluated_at_utc"] - f["bar_close_utc"]).total_seconds()
        rows.append({
            "week": _week_of(f["bar_open_utc"]),
            "bar_open_utc": schema.iso(f["bar_open_utc"]),
            "evaluated_at_utc": schema.iso(f["evaluated_at_utc"]),
            "receipt_id": f["receipt_id"],
            "close": f["close"],
            "confirmation": confirmation(f, closes, p, now),
            "delivery_delay_seconds": delay,
            **joint,
            "provenance": _cite(f["record"]),
        })
    excluded = {k: ex_r[k] + ex_l[k] + ex_b[k] for k in ex_r}
    return {"receipts": receipts, "ledger": ledger, "fired": fired, "duplicates": duplicates,
            "rearm_violations": rearm_violations(fired, ledger, p), "rows": rows, "excluded": excluded}


def _week_summary(week: str, rows: Sequence[Mapping[str, Any]], coverage: Mapping[str, Any]) -> dict[str, Any]:
    mine = [r for r in rows if r["week"] == week]
    leads = sorted(r["lead_minutes"] for r in mine if r["joint"])
    return {
        **coverage,
        "firings": len(mine),
        "unconfirmed_firings": sum(counts_unconfirmed(r["confirmation"]) for r in mine),
        "untestable_firings": sum(r["confirmation"] == UNTESTABLE for r in mine),
        "pending_firings": sum(r["confirmation"] == PENDING for r in mine),
        "joint_firings": len(leads),
        "short_lead_firings": sum(1 for r in mine if r["joint"] and r["short_lead"]),
        "lead_minutes": leads,
    }


def _integrity(a: Mapping[str, Any], weeks: set[str], inputs: Mapping[str, Any], p: Mapping[str, Any]) -> dict[str, Any]:
    fired = [f for f in a["fired"] if _week_of(f["bar_open_utc"]) in weeks]
    dups = [d for d in a["duplicates"] if _week_of(d["bar_open_utc"]) in weeks]
    rearm = [v for v in a["rearm_violations"] if _week_of(schema.parse_utc(v["bar_open_utc"])) in weeks]
    authority = (authority_violations(_in_window(a["receipts"], weeks, "bar_open_utc"), p["authority_flags"])
                 + authority_violations(_in_window(a["ledger"], weeks, "market_observation_open_utc"), p["authority_flags"]))
    late = bar_commit_violations(fired, inputs.get("bar_commits") or {})
    attested = attestation_ok(inputs.get("attestation"))
    return {
        "authority_violations": authority,
        "duplicate_receipts": len(dups),
        "rearm_violations": len(rearm),
        "bar_committed_after_receipt": late,
        "replay_attestation": attested,
        "violations": authority + len(dups) + len(rearm) + len(late),
    }


# --------------------------------------------------------------------------- P1_GATE_4W_v1
def evaluate_p1_gate(registration: Mapping[str, Any], inputs: Mapping[str, Any], now: datetime) -> dict[str, Any]:
    p = params(registration)
    rule = registration["decision_rule"]
    window = registration["window"]
    required = int(window["required_valid_weeks"])
    a = assemble(inputs, p, now)
    weeks_out, valid_weeks, considered = [], [], []
    blocked = None
    for week in window["calendar_cap_weeks"]:
        if schema.week_end(week) > now:
            blocked = "WEEK_NOT_COMPLETE"
            break
        summary = _week_summary(week, a["rows"], week_coverage(a["ledger"], week, p))
        if summary["pending_firings"]:
            blocked = "PENDING_FIRING"
            break
        weeks_out.append(summary)
        considered.append(week)
        if summary["valid"]:
            valid_weeks.append(week)
        if len(valid_weeks) == required:
            break
    weeks_set = set(considered)
    integrity = _integrity(a, weeks_set, inputs, p)
    max_unconfirmed = int(rule["G2_max_unconfirmed_per_week"])
    g2_fail = [w["week"] for w in weeks_out if w["valid"] and w["unconfirmed_firings"] > max_unconfirmed]
    joint = sum(w["joint_firings"] for w in weeks_out if w["valid"])
    short = sum(w["short_lead_firings"] for w in weeks_out if w["valid"])
    complete = len(valid_weeks) == required
    g3 = NOT_EVALUABLE
    if complete and joint >= int(rule["G3_min_joint_firings"]):
        g3 = "FAIL" if short / joint >= float(rule["G3_max_short_lead_share"]) else "PASS"
    look = registration["looks"][0]
    earliest = schema.parse_utc(look.get("earliest_utc"))
    verdict = schema.RUNNING
    reason = blocked or "LOOK_NOT_REACHED"
    if g2_fail:
        verdict, reason = schema.FAIL, "G2_UNCONFIRMED_FIRINGS"
    elif integrity["violations"]:
        verdict, reason = schema.FAIL, "G4_INTEGRITY"
    elif complete and g3 == "FAIL":
        verdict, reason = schema.FAIL, "G3_SHORT_LEADS"
    elif complete and (earliest is None or now >= earliest):
        if not integrity["replay_attestation"]:
            verdict, reason = schema.FAIL, "G4_REPLAY_ATTESTATION_MISSING"
        else:
            verdict, reason = schema.PASS, "G1_G2_G3_G4_HOLD"
    elif blocked is None and len(considered) == len(window["calendar_cap_weeks"]):
        verdict, reason = schema.INSUFFICIENT_EVIDENCE, "FEWER_THAN_REQUIRED_VALID_WEEKS_IN_CAP"
    return {
        "verdict": verdict, "reason": reason,
        "gates": {"G1_valid_weeks": len(valid_weeks), "G1_required": required,
                  "G2_failed_weeks": g2_fail, "G3": g3, "G3_joint_firings": joint, "G3_short_leads": short,
                  "G4": integrity},
        "valid_weeks": valid_weeks, "weeks": weeks_out, "firings": a["rows"], "excluded": a["excluded"],
    }


# --------------------------------------------------------------------------- P1_KILL_8W_v1
def evaluate_p1_kill(registration: Mapping[str, Any], inputs: Mapping[str, Any], now: datetime) -> dict[str, Any]:
    p = params(registration)
    rule = registration["decision_rule"]
    window = registration["window"]
    start, end = schema.parse_utc(window["start_utc"]), schema.parse_utc(window["end_utc"])
    a = assemble(inputs, p, now)
    rows = [r for r in a["rows"] if start <= schema.parse_utc(r["bar_open_utc"]) < end]
    weeks = [window["partial_week"], *window["full_weeks"]]
    max_unconfirmed = int(rule["clause_a_max_unconfirmed_per_week"])
    weeks_out = []
    for week in weeks:
        coverage = week_coverage(a["ledger"], week, p) if week in window["full_weeks"] else {"week": week, "partial": True}
        summary = _week_summary(week, rows, coverage)
        summary["complete"] = schema.week_end(week) <= now
        weeks_out.append(summary)
    clause_a = [w["week"] for w in weeks_out if w["unconfirmed_firings"] > max_unconfirmed]
    joint = sum(1 for r in rows if r["joint"])
    short = sum(1 for r in rows if r["joint"] and r["short_lead"])
    pending = any(r["confirmation"] == PENDING for r in rows)
    ended = now >= end and not pending
    clause_b = None
    if ended and joint >= int(rule["clause_b_min_joint_firings"]):
        clause_b = short / joint >= float(rule["clause_b_max_short_lead_share"])
    if clause_a:
        verdict, reason = schema.KILLED, "CLAUSE_A_UNCONFIRMED_FIRINGS"
    elif clause_b:
        verdict, reason = schema.KILLED, "CLAUSE_B_SHORT_LEADS"
    elif not ended:
        verdict, reason = schema.RUNNING, "WINDOW_OPEN" if now < end else "PENDING_FIRING"
    elif all(w.get("valid") for w in weeks_out if w["week"] in window["full_weeks"]):
        verdict, reason = schema.PASS, "NEITHER_CLAUSE_ALL_FULL_WEEKS_VALID"
    else:
        verdict, reason = schema.INSUFFICIENT_EVIDENCE, "NEITHER_CLAUSE_SOME_FULL_WEEK_INVALID"
    return {
        "verdict": verdict, "reason": reason,
        "clauses": {"a_weeks": clause_a, "b": clause_b, "joint_firings": joint, "short_leads": short},
        "weeks": weeks_out, "firings": rows, "excluded": a["excluded"],
        "integrity": _integrity(a, set(weeks), inputs, p),
    }

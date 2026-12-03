"""F-PRB: probability forecasts scored with the Brier score through a fixed state map.

Implements RISK_STATE_BRIER_v1. A row is one UTC day: the state of that day's
first Official Daily Compass, mapped through the locked state_probability_map,
against the M6 BTC -10% barrier within 168 h of the forecast clock.

The renewal kill concerns the CN paid risk renewal (CN-05), whose budget is
at most 1 paid call per ISO week; Master Monday is outside the CN paid
budget (owner 2026-12-03 D4). This module makes no call of any kind.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Iterable, Mapping, Sequence

from scripts.research.scoreboard_1596 import schema

TOUCHED, NOT_TOUCHED, UNTESTABLE, PENDING = 1, 0, "UNTESTABLE", "PENDING"
RENEWAL_BASIS = "RENEWED_BY_WEEKLY_RISK_ASSESSMENT"


def params(registration: Mapping[str, Any]) -> dict[str, Any]:
    outcome = registration["outcome"]
    return {
        "map": {str(k): float(v) for k, v in registration["state_probability_map"].items()},
        "comparators": {str(c["id"]): float(c["probability"]) for c in registration["comparators"]},
        "tie_epsilon": float(registration.get("tie_epsilon", 0.0)),
        "min_rows": int(registration["week_validity"]["min_rows"]),
        "horizon_hours": int(outcome["horizon_hours"]),
        "level_pct": float(outcome["level_pct"]),
        "echo_min_weeks": int(registration["kill_rule"]["echo_min_weeks"]),
    }


def brier(probability: float, outcome: int) -> float:
    return (probability - outcome) ** 2


def pct(start: float, value: float) -> float:
    return (value / start - 1) * 100


def barrier_outcome(start_price: Any, knowledge_utc: datetime | None, bars: Mapping[datetime, Mapping[str, float]],
                    horizon_hours: int, level_pct: float, now: datetime) -> Any:
    """M6 basis: the close of the bar straddling the knowledge time plus every full later bar's close and low.

    ``bars`` maps a bar open to {"close", "low"}. A touch observed anywhere in
    the window counts; otherwise a missing bar is UNTESTABLE once the window has
    matured and PENDING before.
    """
    start = schema.finite(start_price)
    if start is None or start <= 0 or knowledge_utc is None:
        return UNTESTABLE
    end = knowledge_utc + timedelta(hours=horizon_hours)
    first_open = knowledge_utc.replace(minute=0, second=0, microsecond=0)
    if first_open + schema.HOUR <= knowledge_utc:
        first_open += schema.HOUR
    opens = []
    t = first_open
    while t + schema.HOUR <= end:
        opens.append(t)
        t += schema.HOUR
    missing = False
    for t in opens:
        bar = bars.get(t)
        if bar is None:
            missing = True
            continue
        observations = [bar.get("close")] + ([bar.get("low")] if t >= knowledge_utc else [])
        for value in observations:
            v = schema.finite(value)
            if v is not None and v > 0 and pct(start, v) <= level_pct:
                return TOUCHED
    if end > now:
        return PENDING
    return UNTESTABLE if missing or not opens else NOT_TOUCHED


def score_rows(rows: Iterable[Mapping[str, Any]], p: Mapping[str, Any], now: datetime) -> tuple[list[dict], dict]:
    """Each input row: day, week, state, state_basis, outcome (1, 0, UNTESTABLE or PENDING) and provenance."""
    admitted, excluded = schema.split_admitted(rows, now)
    out = []
    for row in admitted:
        state, outcome = row.get("state"), row.get("outcome")
        item = {"day": row.get("day"), "week": row.get("week"), "state": state, "state_basis": row.get("state_basis"),
                "outcome": outcome, "provenance": schema.provenance(row)}
        if state not in p["map"]:
            item.update(status=schema.UNTESTABLE, reason="STATE_OUTSIDE_MAP")
        elif outcome == PENDING:
            item.update(status=PENDING, reason="OUTCOME_NOT_MATURED")
        elif outcome not in (TOUCHED, NOT_TOUCHED) or isinstance(outcome, bool):
            item.update(status=schema.UNTESTABLE, reason="OUTCOME_UNTESTABLE")
        else:
            probs = {"SUBJECT": p["map"][state], **p["comparators"]}
            item.update(status=schema.SCORED, reason=None,
                        brier={k: brier(v, outcome) for k, v in probs.items()})
        out.append(item)
    out.sort(key=lambda r: (str(r["day"]), schema.canonical_bytes(r)))
    return out, excluded


def compare(subject: float, comparator: float, tie_epsilon: float) -> str:
    if subject < comparator - tie_epsilon:
        return "W"
    if comparator < subject - tie_epsilon:
        return "L"
    return "T"


def week_table(scored: Iterable[Mapping[str, Any]], comparators: Sequence[str], min_rows: int,
               tie_epsilon: float) -> list[dict[str, Any]]:
    by_week: dict[str, list[Mapping[str, Any]]] = {}
    for row in scored:
        by_week.setdefault(str(row["week"]), []).append(row)
    out = []
    for week in sorted(by_week):
        rows = by_week[week]
        ok = [r for r in rows if r["status"] == schema.SCORED]
        ids = ["SUBJECT", *comparators]
        means = {f: schema.mean(r["brier"][f] for r in ok) for f in ids}
        valid = len(ok) >= min_rows and not any(r["status"] == PENDING for r in rows)
        results = {c: (compare(means["SUBJECT"], means[c], tie_epsilon) if valid else None) for c in comparators}
        states = sorted({str(r["state"]) for r in ok})
        monday_day = schema.week_start(week).strftime("%Y-%m-%d")
        monday = next((r for r in rows if r["day"] == monday_day), None)
        out.append({
            "week": week, "rows": len(rows), "testable_rows": len(ok),
            "pending_rows": sum(r["status"] == PENDING for r in rows), "valid": valid,
            "mean_brier": means, "mean_brier_6": {f: schema.round6(v) for f, v in means.items()},
            "reliability": {s: {"n": sum(r["state"] == s for r in ok),
                                "touched": sum(r["outcome"] == TOUCHED for r in ok if r["state"] == s)} for s in states},
            "results": results,
            "decisive": valid and all(v in ("W", "L") for v in results.values()),
            "renewal_week": monday is not None and monday.get("state_basis") == RENEWAL_BASIS,
            "monday_state": None if monday is None else monday.get("state"),
        })
    return out


def renewal_kill(weeks: Sequence[Mapping[str, Any]], p: Mapping[str, Any], *,
                 vdr_weeks: Mapping[str, float] | None = None) -> dict[str, Any]:
    """Echo and no-gain kill over the first 8 valid renewal weeks; NOT_EVALUABLE before 8 exist.

    ``vdr_weeks`` maps a week to the VDR_v1 mean Brier (only weeks where it is
    paired). The echo compares each renewal week's Monday state with the Monday
    state of the calendar week before it; an unknown previous Monday is not an echo.
    """
    renewal = [w for w in weeks if w["valid"] and w["renewal_week"]][:8]
    if len(renewal) < 8:
        return {"status": "NOT_EVALUABLE", "renewal_weeks": len(renewal)}
    eps = p["tie_epsilon"]
    subject = schema.mean(w["mean_brier"]["SUBJECT"] for w in renewal)
    constant = schema.mean(w["mean_brier"]["CONSTANT_ELEVATED"] for w in renewal)
    vdr = vdr_weeks or {}
    if all(w["week"] in vdr for w in renewal):
        second_id, second = "VDR_v1", schema.mean(vdr[w["week"]] for w in renewal)
    else:
        second_id, second = "CLIMATOLOGY", schema.mean(w["mean_brier"]["CLIMATOLOGY"] for w in renewal)
    no_gain = not (subject < constant - eps) or not (subject < second - eps)
    monday = {w["week"]: w["monday_state"] for w in weeks}
    echoes = 0
    for w in renewal:
        prev = monday.get(schema.week_key(schema.week_start(w["week"]) - schema.WEEK))
        if prev is not None and w["monday_state"] == prev:
            echoes += 1
    echo = echoes >= p["echo_min_weeks"]
    return {"status": "KILLED" if (no_gain or echo) else "NOT_KILLED", "renewal_weeks": 8,
            "no_gain": no_gain, "second_comparator": second_id, "echo_weeks": echoes, "echo": echo,
            "mean_brier_6": {"SUBJECT": schema.round6(subject), "CONSTANT_ELEVATED": schema.round6(constant),
                             second_id: schema.round6(second)}}

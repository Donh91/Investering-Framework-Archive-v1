"""F-PRB: probability forecasts scored with the Brier score through a fixed state map.

Implements RISK_STATE_BRIER_v1. A row is one UTC day: the state of that day's
first Official Daily Compass, mapped through the locked state_probability_map,
against the M6 BTC -10% barrier within 168 h of the forecast clock.

A bar is observed only with a finite close > 0 and, for a full bar after the
knowledge time, a finite low > 0; anything else is missing, never quiet. A row
is PENDING until its window close plus the arrival grace unless a touch is
already observed, and bars first committed after that cutoff are ignored. A
forecast first committed more than knowledge_max_commit_lag_minutes after its
clock is UNTESTABLE (LATE_FORECAST_COMMIT); two rows for one day are both
UNTESTABLE (DUPLICATE_ROW).

Point-in-time guards come first (point_in_time_error): a row is UNTESTABLE when
its week label is not the ISO week of its day (WEEK_LABEL_MISMATCH), its
forecast clock is unknown, outside its UTC day (the clock is that day's first
Official Daily Compass) or after its commit, or its commit is late. Only rows
that pass them are counted for DUPLICATE_ROW, so a late row never makes an
on-time row UNTESTABLE. A row passing them was committed by its day end plus
the lag, before its week is first scored at week end plus the grace, and its
barrier window closes before the next week is scored: so only the latest
scored week can hold PENDING rows, and every row that can count is visible the
first time its week is scored.

Input contract: a row's ``committed_at_utc`` is the first main commit that
holds the day's forecast state (not the commit that scores it), and a bar's
``committed_at`` is the first main commit that holds the bar. The knowledge
guard compares the row's commit with forecast_clock_utc; a loader that copied
the clock into committed_at_utc would turn the guard into a no-op.

The touch test keeps M6's arithmetic, (v / start - 1) * 100 <= level_pct, as
m6_warning_event_outcomes.pct does. In binary floating point a low exactly
10% below the start gives -9.999999999999998, so it does NOT count as a touch
(for example 90.0 from 100.0); 89.99999999999999 does. This matches M6.

The renewal kill concerns the CN paid risk renewal (CN-05), whose budget is
at most 1 paid call per ISO week; Master Monday is outside the CN paid
budget (owner 2026-12-03 D4). This module makes no call of any kind.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Iterable, Mapping, Sequence

from scripts.research.scoreboard_1596 import schema

TOUCHED, NOT_TOUCHED, UNTESTABLE, PENDING = 1, 0, "UNTESTABLE", "PENDING"
DAY = timedelta(days=1)
RENEWAL_BASIS = "RENEWED_BY_WEEKLY_RISK_ASSESSMENT"


def params(registration: Mapping[str, Any]) -> dict[str, Any]:
    outcome = registration["outcome"]
    unit = registration["unit"]
    return {
        "grace": schema.grace(registration),
        "knowledge_lag": timedelta(minutes=int(unit["knowledge_max_commit_lag_minutes"])),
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


def _positive(value: Any) -> float | None:
    v = schema.finite(value)
    return v if v is not None and v > 0 else None


def observed(bar: Mapping[str, Any] | None, full: bool) -> list[float] | None:
    """The bar's usable prices, or None when the bar counts as missing.

    Observed means a finite close > 0 and, for a full bar after the knowledge
    time, also a finite low > 0. The straddling bar contributes its close only.
    """
    if not isinstance(bar, Mapping):
        return None
    close = _positive(bar.get("close"))
    if close is None:
        return None
    if not full:
        return [close]
    low = _positive(bar.get("low"))
    return None if low is None else [close, low]


def barrier_outcome(start_price: Any, knowledge_utc: datetime | None, bars: Mapping[datetime, Mapping[str, Any]],
                    horizon_hours: int, level_pct: float, now: datetime,
                    grace: timedelta = timedelta(0)) -> Any:
    """M6 basis: the close of the bar straddling the knowledge time plus every full later bar's close and low.

    ``bars`` maps a bar open to {"close", "low"} and optionally "committed_at"
    (its first main commit). A touch observed in a bar committed by the cutoff
    (window end plus ``grace``) counts at once; otherwise the row is PENDING
    until the cutoff, then UNTESTABLE when a bar is still missing.
    """
    start = schema.finite(start_price)
    if start is None or start <= 0 or knowledge_utc is None:
        return UNTESTABLE
    end = knowledge_utc + timedelta(hours=horizon_hours)
    cutoff = end + grace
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
        committed = bar.get("committed_at") if isinstance(bar, Mapping) else None
        prices = None if committed is not None and committed > cutoff else observed(bar, t >= knowledge_utc)
        if prices is None:
            missing = True
            continue
        for v in prices:
            if pct(start, v) <= level_pct:
                return TOUCHED
    if now < cutoff:
        return PENDING
    return UNTESTABLE if missing or not opens else NOT_TOUCHED


ARRIVAL_REASONS = ("WEEK_LABEL_MISMATCH", "FORECAST_CLOCK_UNKNOWN", "FORECAST_CLOCK_OUTSIDE_DAY",
                   "FORECAST_CLOCK_AFTER_COMMIT", "LATE_FORECAST_COMMIT")


def day_start(value: Any) -> datetime | None:
    """00:00Z of a canonical YYYY-MM-DD day, or None.

    The value must round-trip: strptime alone accepts "2026-12-7" and "2026-12- 7",
    which would let a twin row dodge DUPLICATE_ROW and the Monday lookup.
    """
    if not isinstance(value, str) or len(value) != 10:
        return None
    try:
        parsed = datetime.strptime(value, "%Y-%m-%d")
    except ValueError:
        return None
    return parsed.replace(tzinfo=timezone.utc) if parsed.strftime("%Y-%m-%d") == value else None


def point_in_time_error(row: Mapping[str, Any], lag: timedelta | None) -> str | None:
    """The first point-in-time guard the row fails (one of ARRIVAL_REASONS), or None."""
    day = day_start(row.get("day"))
    if day is None or row.get("week") != schema.week_key(day):
        return "WEEK_LABEL_MISMATCH"
    if lag is None:
        return None
    clock = schema.parse_utc(row.get("forecast_clock_utc"))
    if clock is None:
        return "FORECAST_CLOCK_UNKNOWN"
    if not day <= clock < day + DAY:
        return "FORECAST_CLOCK_OUTSIDE_DAY"
    committed = schema.committed_at(row)
    if committed < clock:
        return "FORECAST_CLOCK_AFTER_COMMIT"
    if committed - clock > lag:
        return "LATE_FORECAST_COMMIT"
    return None


def score_rows(rows: Iterable[Mapping[str, Any]], p: Mapping[str, Any], now: datetime) -> tuple[list[dict], dict]:
    """Each input row: day, week, state, state_basis, outcome (1, 0, UNTESTABLE or PENDING) and provenance.

    Point-in-time guards run first; DUPLICATE_ROW counts only rows that pass them.
    """
    admitted, excluded = schema.split_admitted(rows, now)
    lag = p.get("knowledge_lag")
    guard = {id(row): point_in_time_error(row, lag) for row in admitted}
    duplicated = schema.duplicate_keys([r for r in admitted if guard[id(r)] is None], lambda r: str(r.get("day")))
    out = []
    for row in admitted:
        state, outcome = row.get("state"), row.get("outcome")
        item = {"day": row.get("day"), "week": row.get("week"), "state": state, "state_basis": row.get("state_basis"),
                "outcome": outcome, "provenance": schema.provenance(row)}
        if guard[id(row)] is not None:
            item.update(status=schema.UNTESTABLE, reason=guard[id(row)])
        elif str(row.get("day")) in duplicated:
            item.update(status=schema.UNTESTABLE, reason=schema.DUPLICATE_ROW)
        elif not isinstance(state, str) or state not in p["map"]:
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
        # Only rows that pass the point-in-time guards can name the week's Monday state.
        monday = next((r for r in rows if r["day"] == monday_day and r.get("reason") not in ARRIVAL_REASONS), None)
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
    paired). Loader contract (WO-CN2-04): a week enters ``vdr_weeks`` only from a
    VDR_v1 file first committed to main by that week's end plus the grace, when the
    week is first scored; otherwise a VDR week arriving later could flip the kill.
    Entries whose key is not a string or whose value is not a finite number are
    ignored, so a malformed map never crashes the kill.

    The echo compares each renewal week's Monday state with the Monday state of
    the calendar week before it; an unknown previous Monday is not an echo.
    """
    # Unsettled prefix (as in verdict.decide_looks): a week still holding PENDING rows, and every later
    # week, waits; so the kill never skips a week that could later become a valid renewal week.
    ordered = sorted(weeks, key=lambda w: w["week"])
    cut = next((i for i, w in enumerate(ordered) if int(w.get("pending_rows") or 0) > 0), len(ordered))
    weeks = ordered[:cut]
    renewal = [w for w in weeks if w["valid"] and w["renewal_week"]][:8]
    if len(renewal) < 8:
        return {"status": "NOT_EVALUABLE", "renewal_weeks": len(renewal)}
    eps = p["tie_epsilon"]
    subject = schema.mean(w["mean_brier"]["SUBJECT"] for w in renewal)
    constant = schema.mean(w["mean_brier"]["CONSTANT_ELEVATED"] for w in renewal)
    vdr = {str(k): float(v) for k, v in (vdr_weeks.items() if isinstance(vdr_weeks, Mapping) else ())
           if isinstance(k, str) and schema.finite(v) is not None}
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

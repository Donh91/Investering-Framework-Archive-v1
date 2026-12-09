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

RISK_VDR_v1 (WO-CN2-06) scores the VDR_v1 shadow state on the same rows. That
state is issued once per ISO week and carried over its days, so it is on main
BEFORE a row's clock; its registration sets unit.forecast_issue to
WEEKLY_STATE_CARRIED and the carried guard applies instead: the state must be on
main at or before the clock (STATE_COMMITTED_AFTER_CLOCK otherwise) and issued
for the row's own week (STATE_WEEK_MISMATCH otherwise), and the Compass that
defines the clock and the start price must be on main within the knowledge lag
(``clock_committed_at_utc``). Its kill is CONSTANT_STATE_SHARE
(constant_state_kill), and its valid weeks are the VDR_v1 weeks of
RISK_STATE_BRIER_v1's renewal kill (vdr_weeks_from_verdict).

Pairing (Kompas Pro CP2): a VDR week pairs into the renewal kill only when its
set of scored row identities (PAIR_KEY_FIELDS: UTC day, forecast clock, start
price, outcome) equals the renewal kill's own set for that week and both
verdicts carry the same evaluated_at_utc. Equal row counts are not enough: the
weekly VDR lands after Monday's Compass, so a VDR week usually scores Tuesday
to Sunday against seven official days, and then CLIMATOLOGY stays the second
comparator. RISK_VDR_v1's own week validity (5 rows) is for its own shadow
evaluation only and never permits comparing unequal samples.
"""
from __future__ import annotations

import math
import re
from datetime import datetime, timedelta, timezone
from fractions import Fraction
from typing import Any, Iterable, Mapping, Sequence

from scripts.research.scoreboard_1596 import schema

TOUCHED, NOT_TOUCHED, UNTESTABLE, PENDING = 1, 0, "UNTESTABLE", "PENDING"
DAY = timedelta(days=1)
RENEWAL_BASIS = "RENEWED_BY_WEEKLY_RISK_ASSESSMENT"
CARRIED = "WEEKLY_STATE_CARRIED"
CONSTANT_STATE_SHARE = "CONSTANT_STATE_SHARE"
VDR_REGISTRATION_ID = "RISK_VDR_v1"
PAIR_KEY_FIELDS = ("day", "forecast_clock_utc", "start_price", "outcome")
_SHA256 = re.compile(r"[0-9a-f]{64}")


def params(registration: Mapping[str, Any]) -> dict[str, Any]:
    outcome = registration["outcome"]
    unit = registration["unit"]
    kill = registration["kill_rule"] if isinstance(registration["kill_rule"], Mapping) else {}
    return {
        "grace": schema.grace(registration),
        "knowledge_lag": timedelta(minutes=int(unit["knowledge_max_commit_lag_minutes"])),
        "map": {str(k): float(v) for k, v in registration["state_probability_map"].items()},
        "comparators": {str(c["id"]): float(c["probability"]) for c in registration["comparators"]},
        "tie_epsilon": float(registration.get("tie_epsilon", 0.0)),
        "min_rows": int(registration["week_validity"]["min_rows"]),
        "horizon_hours": int(outcome["horizon_hours"]),
        "level_pct": float(outcome["level_pct"]),
        "echo_min_weeks": int(kill["echo_min_weeks"]) if "echo_min_weeks" in kill else None,
        "carried": unit.get("forecast_issue") == CARRIED,
        "kill_kind": kill.get("kind"),
        "kill_rule": dict(kill),
    }


def brier(probability: float, outcome: int) -> float:
    return (probability - outcome) ** 2


def pct(start: float, value: float) -> float:
    return (value / start - 1) * 100


def _positive(value: Any) -> float | None:
    v = schema.finite(value)
    return v if v is not None and v > 0 else None


def _number(value: Any) -> float | None:
    """A finite float, or None for a non-number, a bool, or a value float() cannot represent (never raises)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        out = float(value)
    except (OverflowError, ValueError):
        return None
    return out if math.isfinite(out) else None


def _brier_mean(value: Any) -> float | None:
    """A mean Brier score: a finite number in [0, 1]; anything else is None."""
    out = _number(value)
    return out if out is not None and 0.0 <= out <= 1.0 else None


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
                   "FORECAST_CLOCK_AFTER_COMMIT", "LATE_FORECAST_COMMIT",
                   "STATE_COMMITTED_AFTER_CLOCK", "STATE_WEEK_MISMATCH")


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


def point_in_time_error(row: Mapping[str, Any], lag: timedelta | None, carried: bool = False) -> str | None:
    """The first point-in-time guard the row fails (one of ARRIVAL_REASONS), or None.

    ``carried`` (unit.forecast_issue WEEKLY_STATE_CARRIED): the row's
    ``committed_at_utc`` is the first main commit holding the weekly state and
    must be at or before the clock; ``clock_committed_at_utc`` is the first main
    commit holding the Compass that defines the clock and must be within the lag
    after it; ``state_week`` (the state's forecast week) must be the row's week.
    """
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
    if carried:
        if committed is None or committed > clock:
            return "STATE_COMMITTED_AFTER_CLOCK"
        committed = schema.parse_utc(row.get("clock_committed_at_utc"))
        if committed is None:
            return "FORECAST_CLOCK_AFTER_COMMIT"
    if committed < clock:
        return "FORECAST_CLOCK_AFTER_COMMIT"
    if committed - clock > lag:
        return "LATE_FORECAST_COMMIT"
    if carried and row.get("state_week") != row.get("week"):
        return "STATE_WEEK_MISMATCH"
    return None


def _clock_text(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def pair_key(row: Mapping[str, Any]) -> list | None:
    """A scored row's identity for VDR pairing, [day, forecast clock, start price, outcome]; None if incomplete."""
    clock = schema.parse_utc(row.get("forecast_clock_utc"))
    price = _positive(row.get("start_price"))
    outcome = row.get("outcome")
    if clock is None or price is None or isinstance(outcome, bool) or outcome not in (TOUCHED, NOT_TOUCHED):
        return None
    return [str(row.get("day")), _clock_text(clock), price, int(outcome)]


def _key_set(keys: Any, week: str | None = None) -> frozenset | None:
    """Validated row identities as a set of tuples (one per day); None when any is malformed or a day repeats.

    With ``week``, every day must lie in that ISO week.
    """
    if not isinstance(keys, (list, tuple)) or not keys:
        return None
    out, days = set(), set()
    for key in keys:
        if not isinstance(key, (list, tuple)) or len(key) != len(PAIR_KEY_FIELDS):
            return None
        day, clock, price, outcome = key
        start, parsed = day_start(day), schema.parse_utc(clock)
        number = _number(price)
        if (start is None or parsed is None or not isinstance(clock, str) or _clock_text(parsed) != clock
                or number is None or number <= 0 or isinstance(outcome, bool) or outcome not in (TOUCHED, NOT_TOUCHED)
                or day in days or (week is not None and schema.week_key(start) != week)):
            return None
        days.add(day)
        out.add((day, clock, number, int(outcome)))
    return frozenset(out)


def week_pair_keys(scored: Iterable[Mapping[str, Any]], keys: Mapping[str, Any]) -> dict[str, list | None]:
    """{week: sorted row identities of its SCORED rows}; a week with an incomplete identity maps to None."""
    out: dict[str, list | None] = {}
    for row in scored:
        if row.get("status") != schema.SCORED:
            continue
        week, key = str(row.get("week")), keys.get(str(row.get("day")))
        current = out.setdefault(week, [])
        if current is None or key is None:
            out[week] = None
        else:
            current.append(list(key))
    return {w: (None if v is None else sorted(v)) for w, v in out.items()}


def score_rows(rows: Iterable[Mapping[str, Any]], p: Mapping[str, Any], now: datetime,
               keys: dict | None = None) -> tuple[list[dict], dict]:
    """Each input row: day, week, state, state_basis, outcome (1, 0, UNTESTABLE or PENDING) and provenance.

    Point-in-time guards run first; DUPLICATE_ROW counts only rows that pass them.
    With ``keys``, each SCORED row's day maps to its pair_key (a SCORED day is unique).
    """
    admitted, excluded = schema.split_admitted(rows, now)
    lag = p.get("knowledge_lag")
    carried = p.get("carried") is True
    guard = {id(row): point_in_time_error(row, lag, carried) for row in admitted}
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
            if keys is not None:
                keys[str(row.get("day"))] = pair_key(row)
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


def settled_weeks(weeks: Sequence[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    """The weeks before the first week still holding PENDING rows, in week order.

    Unsettled prefix (as in verdict.decide_looks): a week still holding PENDING rows,
    and every later week, waits; so a kill never skips a week that could still
    become valid.
    """
    ordered = sorted(weeks, key=lambda w: w["week"])
    cut = next((i for i, w in enumerate(ordered) if int(w.get("pending_rows") or 0) > 0), len(ordered))
    return ordered[:cut]


def constant_state_kill(weeks: Sequence[Mapping[str, Any]], rule: Mapping[str, Any]) -> dict[str, Any]:
    """WO-CN2-06 kill: KILLED when ``rule["state"]`` is at least ``rule["min_share"]`` of the
    testable rows of the first ``rule["weeks"]`` valid weeks; NOT_EVALUABLE before they exist.

    The share is compared exactly (Fraction of the decimal min_share), so 0.9 of 50 rows is 45.
    """
    n = int(rule["weeks"])
    state = str(rule["state"])
    valid = [w for w in settled_weeks(weeks) if w["valid"]][:n]
    if len(valid) < n:
        return {"status": "NOT_EVALUABLE", "valid_weeks": len(valid)}
    testable = sum(int(w["testable_rows"]) for w in valid)
    hits = sum(int((w.get("reliability") or {}).get(state, {}).get("n", 0)) for w in valid)
    killed = testable > 0 and Fraction(hits) >= Fraction(str(rule["min_share"])) * testable
    return {"status": "KILLED" if killed else "NOT_KILLED", "valid_weeks": n, "state": state,
            "testable_rows": testable, "state_rows": hits,
            "state_share_6": schema.round6(hits / testable) if testable else None}


def subject_weeks(weeks: Sequence[Mapping[str, Any]],
                  pair_keys: Mapping[str, Any] | None = None) -> dict[str, dict[str, Any]]:
    """{week: {mean_brier, pair_keys}} for the settled valid weeks: the subject mean Brier at full precision
    and the week's scored row identities (week_pair_keys)."""
    keys = pair_keys if isinstance(pair_keys, Mapping) else {}
    return {str(w["week"]): {"mean_brier": w["mean_brier"]["SUBJECT"], "pair_keys": keys.get(str(w["week"]))}
            for w in settled_weeks(weeks) if w["valid"]}


def vdr_weeks_from_verdict(doc: Any, *, as_of: datetime | None) -> dict[str, dict[str, Any]]:
    """The ``vdr_weeks`` map for RISK_STATE_BRIER_v1's renewal kill from a RISK_VDR_v1 verdict.

    Only a complete RISK_VDR_v1 verdict envelope counts: the verdict contract, the
    F-PRB family, a verdict in the enum other than INVALID_REGISTRATION, no
    registration errors, 64-hex registration and prereg digests, and evaluated at
    exactly ``as_of`` (the renewal kill's own evaluation time). Only its settled
    valid weeks count (``subject_weeks``: the full-precision mean Brier, a number in
    [0, 1], since the public week table rounds to 6 decimals, plus the week's scored
    row identities). A VDR state first committed after a day's clock never makes
    that day testable, so a late VDR file never adds a day. Anything malformed,
    including a value float() cannot represent, gives an empty map. The envelope
    is a declaration, not proof of origin: the runner takes the verdict only from
    code (runner.run vdr_verdict), never from the inputs.
    """
    if (not isinstance(doc, Mapping) or doc.get("contract") != schema.VERDICT_CONTRACT
            or doc.get("registration_id") != VDR_REGISTRATION_ID or doc.get("family") != "F-PRB"
            or doc.get("errors") != [] or doc.get("verdict") not in schema.VERDICTS
            or doc.get("verdict") == schema.INVALID_REGISTRATION
            or not all(isinstance(doc.get(k), str) and _SHA256.fullmatch(doc[k])
                       for k in ("registration_sha256", "prereg_sha256"))
            or as_of is None or doc.get("evaluated_at_utc") != schema.iso(as_of)):
        return {}
    weeks = doc.get("subject_weeks")
    if not isinstance(weeks, Mapping):
        return {}
    out = {}
    for week, value in weeks.items():
        if not isinstance(week, str) or not isinstance(value, Mapping):
            return {}  # a malformed verdict pairs no week (fail closed to CLIMATOLOGY)
        number, keys = _brier_mean(value.get("mean_brier")), _key_set(value.get("pair_keys"), week)
        if number is None or keys is None:
            return {}
        out[week] = {"mean_brier": number, "pair_keys": [list(k) for k in sorted(keys)]}
    return out


def _vdr_pairing(renewal: Sequence[Mapping[str, Any]], vdr_weeks: Mapping[Any, Any],
                 pair_keys: Any) -> tuple[float | None, dict[str, Any]]:
    """The VDR_v1 mean over the renewal weeks and the pairing record; None unless every week pairs exactly."""
    own_keys = pair_keys if isinstance(pair_keys, Mapping) else {}
    for w in renewal:
        week = w["week"]
        own = _key_set(own_keys.get(week), week)
        if own is None or len(own) != int(w.get("testable_rows") or 0):
            return None, {"status": "UNPAIRED", "reason": "OWN_PAIR_KEYS_MISSING", "week": week}
        entry = vdr_weeks.get(week)
        theirs = _key_set(entry.get("pair_keys"), week) if isinstance(entry, Mapping) else None
        if theirs is None or _brier_mean(entry.get("mean_brier")) is None:
            return None, {"status": "UNPAIRED", "reason": "VDR_ENTRY_MALFORMED", "week": week}
        if theirs != own:
            return None, {"status": "UNPAIRED", "reason": "VDR_ROWS_MISMATCH", "week": week}
    mean = schema.mean(_brier_mean(vdr_weeks[w["week"]]["mean_brier"]) for w in renewal)
    return mean, {"status": "PAIRED", "weeks": len(renewal)}


def renewal_kill(weeks: Sequence[Mapping[str, Any]], p: Mapping[str, Any], *,
                 vdr_weeks: Mapping[str, Any] | None = None,
                 pair_keys: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Echo and no-gain kill over the first 8 valid renewal weeks; NOT_EVALUABLE before 8 exist.

    ``vdr_weeks`` maps a week to {mean_brier, pair_keys} from vdr_weeks_from_verdict;
    ``pair_keys`` maps a week to the kill's own scored row identities (week_pair_keys).
    VDR_v1 is the second comparator only when all 8 renewal weeks pair exactly (the
    same set of day, clock, start price and outcome, covering every testable row);
    otherwise CLIMATOLOGY, and ``vdr_pairing`` names the first week that failed and
    why. Without VDR weeks the output carries no ``vdr_pairing``. Loader contract
    (WO-CN2-04): a week enters ``vdr_weeks`` only from a VDR_v1 file first committed
    to main by that week's end plus the grace, when the week is first scored;
    otherwise a VDR week arriving later could flip the kill. Entries for weeks
    outside the 8 renewal weeks are never read, so they cannot void the pairing.

    The echo compares each renewal week's Monday state with the Monday state of
    the calendar week before it; an unknown previous Monday is not an echo.
    """
    # Unsettled prefix (settled_weeks): the kill never skips a week that could later become a valid renewal week.
    weeks = settled_weeks(weeks)
    renewal = [w for w in weeks if w["valid"] and w["renewal_week"]][:8]
    if len(renewal) < 8:
        return {"status": "NOT_EVALUABLE", "renewal_weeks": len(renewal)}
    eps = p["tie_epsilon"]
    subject = schema.mean(w["mean_brier"]["SUBJECT"] for w in renewal)
    constant = schema.mean(w["mean_brier"]["CONSTANT_ELEVATED"] for w in renewal)
    pairing = None
    vdr_mean = None
    if isinstance(vdr_weeks, Mapping) and vdr_weeks:
        vdr_mean, pairing = _vdr_pairing(renewal, vdr_weeks, pair_keys)
    if vdr_mean is not None:
        second_id, second = "VDR_v1", vdr_mean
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
    out = {"status": "KILLED" if (no_gain or echo) else "NOT_KILLED", "renewal_weeks": 8,
           "no_gain": no_gain, "second_comparator": second_id, "echo_weeks": echoes, "echo": echo,
           "mean_brier_6": {"SUBJECT": schema.round6(subject), "CONSTANT_ELEVATED": schema.round6(constant),
                            second_id: schema.round6(second)}}
    if pairing is not None:
        out["vdr_pairing"] = pairing
    return out

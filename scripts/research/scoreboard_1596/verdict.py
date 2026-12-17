"""Look-based verdicts for F-INT and F-PRB registrations (section 3.1 of the spec).

Only decisive valid weeks of completed ISO weeks (end plus the arrival grace)
enter the look sequence; a tie against any comparator, or an invalid week, is
skipped. A week that still holds PENDING rows (an F-PRB barrier window not yet
closed plus the grace) is not settled: it and every later week stay out of the
sequence until it settles, and the calendar cap cannot end the registration
(INSUFFICIENT_EVIDENCE) while any week up to the cap is unsettled.

Scope of "never changes after the fact": a completed look and a terminal
verdict (PASS, REVERSED, NOT_SUPPORTED, INSUFFICIENT_EVIDENCE) do not change as
later rows or bars arrive, provided committed_at_utc follows each family's input
contract. That holds because every row that can count passes the family's
point-in-time guards and is therefore committed by its week end plus the grace
(when the week is first scored), a row failing them is UNTESTABLE on its own and
never counts toward DUPLICATE_ROW, and only the latest scored week can hold
PENDING rows. INCONCLUSIVE at a non-final look is not terminal: a later look
may decide. ENDED_METHOD_CHANGED comes from an explicit input, not from data.

REVERSED is checked before PASS. The exact one-sided sign test is the existing
Challenger A one (AGENTS section 5: reuse existing scorers).
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Mapping, Sequence

from scripts.research import task2_challenger_a_sqrt_t_vol_band_v1 as challenger_a
from scripts.research.scoreboard_1596 import schema


def sign_test_p(wins: int, losses: int) -> float:
    """P(X >= wins) for X ~ Binomial(wins + losses, 1/2)."""
    return challenger_a.sign_test_one_sided_p(wins, losses)


def calendar_weeks(registration: Mapping[str, Any]) -> list[str]:
    cap = int(registration.get("max_calendar_weeks") or registration["max_weeks"])
    return schema.weeks_from(str(registration["first_week"]), cap)


def coverage_within(covered: int, paired: int, band: Sequence[float]) -> tuple[float | None, bool]:
    if paired <= 0:
        return None, False
    value = covered / paired
    return value, band[0] <= value <= band[1]


def decide_looks(weeks: Sequence[Mapping[str, Any]], registration: Mapping[str, Any], now: datetime, *,
                 subject: str | None = None, method_changed: bool = False) -> dict[str, Any]:
    """Verdict from week rows carrying ``week``, ``decisive`` and ``results`` {comparator: W|L|T}.

    A week row may carry ``pending_rows``; a positive count makes it unsettled
    (see the module docstring). Absent means 0.

    When the decision rule has a ``coverage_band``, the week rows must also carry
    ``covered_count[subject]`` and ``paired_rows``; pooled coverage over the
    look's decisive weeks must lie within the band (inclusive).
    """
    rule = registration["decision_rule"]
    comparators = [str(c["id"]) for c in registration["comparators"]]
    calendar = calendar_weeks(registration)
    grace = schema.grace(registration)  # arrival_rule: a week is complete at its end plus the grace
    cap_end = schema.week_end(calendar[-1]) + grace
    allowed = set(calendar)
    complete = sorted((w for w in weeks if w["week"] in allowed and schema.week_end(w["week"]) + grace <= now),
                      key=lambda w: w["week"])
    unsettled = next((i for i, w in enumerate(complete) if int(w.get("pending_rows") or 0) > 0), len(complete))
    pending_weeks = [w["week"] for w in complete[unsettled:]]
    sequence = [w for w in complete[:unsettled] if w["decisive"]]
    band = rule.get("coverage_band")
    if method_changed:
        return {"verdict": schema.ENDED_METHOD_CHANGED, "looks": [], "decisive_weeks": [w["week"] for w in sequence],
                "complete_weeks": len(complete), "unsettled_weeks": pending_weeks,
                "calendar_cap_end_utc": schema.iso(cap_end)}
    verdict = schema.RUNNING
    looks_out = []
    for look in registration["looks"]:
        n, need = int(look["valid_weeks"]), int(look["min_wins"])
        earliest = schema.parse_utc(look.get("earliest_utc"))
        if len(sequence) < n or (earliest is not None and now < earliest):
            break
        used = sequence[:n]
        wins = {c: sum(w["results"][c] == "W" for w in used) for c in comparators}
        losses = {c: sum(w["results"][c] == "L" for w in used) for c in comparators}
        entry: dict[str, Any] = {
            "look": look["look"], "weeks": [w["week"] for w in used], "min_wins": need,
            "wins": wins, "losses": losses,
            "sign_test_p": {c: sign_test_p(wins[c], losses[c]) for c in comparators},
        }
        coverage_ok = True
        if band is not None:
            covered = sum(int(w["covered_count"][subject]) for w in used)
            paired = sum(int(w["paired_rows"]) for w in used)
            value, coverage_ok = coverage_within(covered, paired, band)
            entry.update(pooled_coverage=value, pooled_covered=covered, pooled_paired=paired, coverage_ok=coverage_ok)
        reversed_by = sorted(c for c in comparators if losses[c] >= need)
        entry["reversed_by"] = reversed_by
        looks_out.append(entry)
        if reversed_by:
            verdict = schema.REVERSED
            break
        if all(wins[c] >= need for c in comparators) and coverage_ok:
            verdict = schema.PASS
            break
        verdict = schema.NOT_SUPPORTED if look.get("final") else schema.INCONCLUSIVE
    if verdict in (schema.RUNNING, schema.INCONCLUSIVE) and now >= cap_end and not pending_weeks:
        verdict = schema.INSUFFICIENT_EVIDENCE
    return {"verdict": verdict, "looks": looks_out, "decisive_weeks": [w["week"] for w in sequence],
            "complete_weeks": len(complete), "unsettled_weeks": pending_weeks,
            "calendar_cap_end_utc": schema.iso(cap_end)}

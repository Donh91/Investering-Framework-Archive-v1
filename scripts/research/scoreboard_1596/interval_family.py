"""F-INT: interval forecasts scored with the interval score IS(alpha).

Per row: IS(alpha) normalised by the row's P0, covered (l <= y <= u), width/P0.
Per ISO week: paired rows, mean IS, coverage, mean width, valid flag and
W/L/T of the subject against each comparator (section 3.1 of the spec).

The interval score itself is the existing one in
``scripts/research/task2_challenger_a_sqrt_t_vol_band_v1.py`` (AGENTS section 5:
reuse existing scorers), so Challenger A's committed results reproduce exactly.

Input contract: a row's ``committed_at_utc`` is the first main commit that
holds its outcome y (the 23:00Z y bar), not the forecast's issue commit. The
arrival guard (arrival_error) compares it with the y close plus the grace; a
loader that stamped the issue commit would turn the guard into a no-op.

Point-in-time guards come first (point_in_time_error): the issue clocks, the
y bar being the 23:00Z bar of the row's own week and day
(OUTCOME_BAR_NOT_ROW_DAY), and the arrival cutoff. Only rows that pass them are
counted for DUPLICATE_ROW, so a late or re-issued row never makes an on-time
row UNTESTABLE. A row passing them was committed by its y close plus the
grace, at or before its week end plus the grace, when the week is first
scored: every row that can count is visible then.
"""
from __future__ import annotations

import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.research import task2_challenger_a_sqrt_t_vol_band_v1 as challenger_a  # noqa: E402
from scripts.research.scoreboard_1596 import schema  # noqa: E402

WIN, LOSS, TIE = "W", "L", "T"
EQUAL_WIDTH_AROUND_P0 = "EQUAL_WIDTH_AROUND_ROW_P0_WITH_SUBJECT_WIDTH"


def interval_score(low: float, high: float, y: float, alpha: float) -> float:
    """(u - l) + (2/alpha)(l - y)+ + (2/alpha)(y - u)+; lower is better."""
    return challenger_a.interval_score(low, high, y, alpha)


def as_band(value: Any) -> tuple[float, float] | None:
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        return None
    lo, hi = schema.finite(value[0]), schema.finite(value[1])
    if lo is None or hi is None or not 0 < lo < hi:
        return None
    return lo, hi


def covered(band: tuple[float, float], y: float) -> bool:
    return band[0] <= y <= band[1]


def eqw_band(center: Any, reference: Any) -> tuple[float, float] | None:
    """EQW_PRIOR: an equal-width band (the reference's width) around ``center``."""
    c = schema.finite(center)
    ref = as_band(reference)
    if c is None or ref is None:
        return None
    width = ref[1] - ref[0]
    lo, hi = c - width / 2, c + width / 2
    return (lo, hi) if lo > 0 else None


def family_params(registration: Mapping[str, Any]) -> dict[str, Any]:
    alpha = schema.finite(registration.get("alpha"))
    if alpha is None or not 0 < alpha < 1:
        raise ValueError("F-INT registration needs 0 < alpha < 1")
    validity = registration.get("week_validity") or {}
    return {
        "alpha": alpha,
        "tie_epsilon": float(registration.get("tie_epsilon", 0.0)),
        "min_rows": int(validity["min_rows"]),
        "subject": str(registration["subject"]["id"]),
        "comparators": [str(c["id"]) for c in registration["comparators"]],
        "constructions": {str(c["id"]): str(c.get("construction", "FROZEN_FORECAST_BAND"))
                          for c in registration["comparators"]},
        "grace": schema.grace(registration),
        "assets": tuple(str(a) for a in (registration.get("unit") or {}).get("assets") or ()),
    }


def issue_clock_error(row: Mapping[str, Any], forecast_ids: Sequence[str]) -> str | None:
    """Eligible day: the outcome bar opens after the issue clock (first main commit) of every forecast."""
    bar = schema.parse_utc(row.get("y_bar_open_utc"))
    clocks = row.get("issue_clocks") if isinstance(row.get("issue_clocks"), Mapping) else {}
    if bar is None:
        return "OUTCOME_BAR_UNKNOWN"
    for fid in forecast_ids:
        clock = schema.parse_utc(clocks.get(fid))
        if clock is None:
            return "ISSUE_CLOCK_UNKNOWN"
        if not clock < bar:
            return "ISSUED_AFTER_OUTCOME_BAR"
    return None


def arrival_error(row: Mapping[str, Any], grace: timedelta) -> str | None:
    """arrival_rule: the asset-day closes with its y bar; a row first committed after that close plus
    the grace is ignored (UNTESTABLE), so a late or backfilled outcome never changes a verdict."""
    bar = schema.parse_utc(row.get("y_bar_open_utc"))
    if bar is None:
        return "OUTCOME_BAR_UNKNOWN"
    if schema.committed_at(row) > bar + schema.HOUR + grace:
        return "OUTCOME_COMMITTED_AFTER_ARRIVAL_CUTOFF"
    if bar != row_day_bar(row):
        return "OUTCOME_BAR_NOT_ROW_DAY"
    return None


def row_day_bar(row: Mapping[str, Any]) -> datetime | None:
    """Open of the 23:00Z bar of the row's ISO week and day (1 = Monday), or None when either is malformed."""
    day, week = row.get("day"), row.get("week")
    if isinstance(day, bool) or not isinstance(day, int) or not 1 <= day <= 7 or not isinstance(week, str):
        return None
    try:
        start = schema.week_start(week)
    except ValueError:
        return None
    return start + timedelta(days=day - 1, hours=23)


def point_in_time_error(row: Mapping[str, Any], forecast_ids: Sequence[str], *, require_issue_clocks: bool,
                        grace: timedelta | None, assets: Sequence[str] | None = None) -> str | None:
    """The first row guard the row fails (asset in unit.assets, issue clocks, then arrival), or None."""
    if assets is not None and row.get("asset") not in assets:
        return "ASSET_OUTSIDE_UNIT"
    if require_issue_clocks:
        error = issue_clock_error(row, forecast_ids)
        if error is not None:
            return error
    if grace is not None:
        return arrival_error(row, grace)
    return None


def score_row(row: Mapping[str, Any], forecast_ids: Sequence[str], alpha: float, *,
              require_issue_clocks: bool = False, grace: timedelta | None = None,
              assets: Sequence[str] | None = None) -> dict[str, Any]:
    out: dict[str, Any] = {
        "week": row.get("week"), "asset": row.get("asset"), "day": row.get("day"),
        "provenance": schema.provenance(row), "forecasts": {}, "paired": False,
    }
    y, p0 = schema.finite(row.get("y")), schema.finite(row.get("p0"))
    out["y"], out["p0"] = y, p0
    if y is None or y <= 0:
        return {**out, "status": schema.UNTESTABLE, "reason": "OUTCOME_MISSING"}
    if p0 is None or p0 <= 0:
        return {**out, "status": schema.UNTESTABLE, "reason": "NORMALIZER_MISSING"}
    error = point_in_time_error(row, forecast_ids, require_issue_clocks=require_issue_clocks, grace=grace,
                                assets=assets)
    if error is not None:
        return {**out, "status": schema.UNTESTABLE, "reason": error}
    forecasts = row.get("forecasts") if isinstance(row.get("forecasts"), Mapping) else {}
    for fid in forecast_ids:
        band = as_band(forecasts.get(fid))
        if band is None:
            out["forecasts"][fid] = None
            continue
        out["forecasts"][fid] = {
            "low": band[0], "high": band[1],
            "interval_score": interval_score(band[0], band[1], y, alpha) / p0,
            "covered": int(covered(band, y)),
            "width": (band[1] - band[0]) / p0,
        }
    out["paired"] = all(out["forecasts"][fid] is not None for fid in forecast_ids)
    return {**out, "status": schema.SCORED, "reason": None if out["paired"] else "FORECAST_MISSING"}


def row_key(row: Mapping[str, Any]) -> tuple[str, str, str]:
    return str(row.get("week")), str(row.get("asset")), str(row.get("day"))


def score_rows(rows: Iterable[Mapping[str, Any]], forecast_ids: Sequence[str], alpha: float,
               now: datetime, *, require_issue_clocks: bool = False,
               grace: timedelta | None = None,
               assets: Sequence[str] | None = None) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """Admitted rows scored; two rows for one (week, asset, day) make both UNTESTABLE (DUPLICATE_ROW).

    Only rows that pass the row guards (asset, point in time) are counted as rows of a key.
    """
    admitted, excluded = schema.split_admitted(rows, now)
    on_time = [r for r in admitted
               if point_in_time_error(r, forecast_ids, require_issue_clocks=require_issue_clocks, grace=grace,
                                      assets=assets) is None]
    duplicated = schema.duplicate_keys(on_time, row_key)
    on_time_ids = {id(r) for r in on_time}
    scored = []
    for r in admitted:
        if id(r) in on_time_ids and row_key(r) in duplicated:
            scored.append({"week": r.get("week"), "asset": r.get("asset"), "day": r.get("day"),
                           "provenance": schema.provenance(r), "forecasts": {}, "paired": False,
                           "y": schema.finite(r.get("y")), "p0": schema.finite(r.get("p0")),
                           "status": schema.UNTESTABLE, "reason": schema.DUPLICATE_ROW})
        else:
            scored.append(score_row(r, forecast_ids, alpha, require_issue_clocks=require_issue_clocks, grace=grace,
                                    assets=assets))
    scored.sort(key=lambda r: (str(r["week"]), str(r["asset"]), str(r["day"]).zfill(4), schema.canonical_bytes(r)))
    return scored, excluded


def compare(subject_mean: float, comparator_mean: float, tie_epsilon: float) -> str:
    if subject_mean < comparator_mean - tie_epsilon:
        return WIN
    if comparator_mean < subject_mean - tie_epsilon:
        return LOSS
    return TIE


def week_table(scored: Iterable[Mapping[str, Any]], subject: str, comparators: Sequence[str],
               min_rows: int, tie_epsilon: float) -> list[dict[str, Any]]:
    by_week: dict[str, list[Mapping[str, Any]]] = {}
    for row in scored:
        by_week.setdefault(str(row["week"]), []).append(row)
    out = []
    for week in sorted(by_week):
        rows = by_week[week]
        paired = [r for r in rows if r["status"] == schema.SCORED and r["paired"]]
        ids = [subject, *comparators]
        means = {f: schema.mean(r["forecasts"][f]["interval_score"] for r in paired) for f in ids}
        valid = len(paired) >= min_rows
        results = {c: (compare(means[subject], means[c], tie_epsilon) if valid else None) for c in comparators}
        out.append({
            "week": week,
            "rows": len(rows),
            "untestable_rows": sum(r["status"] == schema.UNTESTABLE for r in rows),
            "paired_rows": len(paired),
            "valid": valid,
            "mean_interval_score": means,
            "mean_interval_score_6": {f: schema.round6(v) for f, v in means.items()},
            "covered_count": {f: sum(r["forecasts"][f]["covered"] for r in paired) for f in ids},
            "coverage": {f: schema.round6(schema.mean(r["forecasts"][f]["covered"] for r in paired)) for f in ids},
            "mean_width_6": {f: schema.round6(schema.mean(r["forecasts"][f]["width"] for r in paired)) for f in ids},
            "results": results,
            "decisive": valid and all(v in (WIN, LOSS) for v in results.values()),
        })
    return out

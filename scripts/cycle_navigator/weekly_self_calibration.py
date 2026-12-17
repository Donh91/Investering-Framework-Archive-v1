"""CN weekly self-calibration artifact: the backward step (CN repair item 2, existing owner #1516).

Each Monday the publisher scores the frozen issue of the week that just completed against the committed hourly
archive, persists the result at ``05_CYCLE_NAVIGATOR/self_calibration/<Y>/W<nn>.json`` (named by the scored week)
and renders a "Prior week, scored" section into the readable and X-ready texts (public migration
CN_PUBLIC_SELF_CALIBRATION_v1). Scoring is prospective only: the first scored week is 2026-W49, inside the W50
issue. Earlier weeks are never written.

Conventions are reused, not reinvented:
- daily close = close of the 23:00-24:00 UTC candle, the ``cn_band_status`` convention, with the same row
  admission (one row per label, ``spot_status`` PASS, ``source_window_end_utc`` at or after the candle close);
- a row whose ``source_window_end_utc`` is after the run clock (the publication slot) is excluded: point in time;
- weekly full-range containment is cross-checked with ``deterministic_range_baseline.score_baseline``;
- the public 70/30 range score is ``materialize_public_scorecard.interval_score``;
- the daily close interval score and the EQW_PRIOR control are Challenger A's (#1596) ``interval_score``,
  with alpha = 1 - 0.80, the owner-declared nominal daily close coverage (decision 2026-12-03).

A missing or unadmitted hour is UNTESTABLE, never a pass. A breach that was observed stays a fact. Descriptive
only: nothing here changes a band, a forecast, a score of record, protection or any action; there is no
calibration claim before eight scored weeks.
"""
from __future__ import annotations

import csv
import hashlib
import math
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Mapping

from scripts.cycle_navigator.deterministic_range_baseline import canonical, digest, read_json, score_baseline
from scripts.cycle_navigator.materialize_public_scorecard import interval_score as public_range_score
from scripts.data_ping.native_handlekompas import HOURLY_DAILY_CSV_ROOT
from scripts.research.task2_challenger_a_sqrt_t_vol_band_v1 import interval_score as close_interval_score

CONTRACT = "CN_WEEKLY_SELF_CALIBRATION_v1"
PUBLIC_MIGRATION = "CN_PUBLIC_SELF_CALIBRATION_v1"
SECTION_HEADING = "## Prior week, scored (" + PUBLIC_MIGRATION + ")"
NOMINAL_DAILY_CLOSE_COVERAGE = 0.8
NOMINAL_BASIS = "OWNER-DECISION-CN-DAILY-BAND-COVERAGE-80-20261203"
ALPHA = round(1.0 - NOMINAL_DAILY_CLOSE_COVERAGE, 10)
FIRST_SCORED_WEEK = (2026, 49)
SELF_CALIBRATION_ROOT = "05_CYCLE_NAVIGATOR/self_calibration"
WEEKLY_PACK_ROOT = "03_DAILY_CAPTURE_LOGS/weekly"
ASSETS = ("BTC", "ETH")
HOUR = timedelta(hours=1)
DAILY_CLOSE_CANDLE_OPEN = timedelta(hours=23)
DIRECTIONAL = ("UP", "DOWN")
AUTHORITY = {
    "descriptive_only": True,
    "forecast_change": False,
    "band_change": False,
    "score_of_record_change": False,
    "protection_change": False,
    "calibration_claim": False,
    "portfolio_execution": False,
}


def _stamp(value: datetime) -> str:
    return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_utc(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return stamp.astimezone(timezone.utc) if stamp.utcoffset() is not None else None


def _positive(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) and number > 0 else None


def _pct(value: float) -> float:
    return round(value * 100.0, 4)


def _sha256_file(path: Path) -> str | None:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None


def _unavailable(reason: str, **extra: Any) -> dict[str, Any]:
    body = {"contract": CONTRACT, "public_migration": PUBLIC_MIGRATION, "status": "UNAVAILABLE", "reason": reason,
            "authority": AUTHORITY, **extra}
    body["self_calibration_sha256"] = digest(body)
    return body


def _count(items: list[str | None], hit: str) -> dict[str, int]:
    """``items`` holds one outcome per eligible unit; None is UNTESTABLE and never counts as a pass."""
    known = [x for x in items if x is not None]
    return {"hits": sum(x == hit for x in known), "n": len(known), "untestable": len(items) - len(known)}


def _status(breached: bool, untestable: int, observed: int) -> str:
    if breached:
        return "BREACHED"
    return "NOT_BREACHED" if observed and not untestable else "UNTESTABLE"


class _Hours:
    """Admitted hourly rows of one ISO week, read from the committed daily CSVs, point in time at ``as_of``."""

    def __init__(self, repo: Path, week_start: datetime, as_of: datetime):
        self.as_of = as_of
        self.rows: dict[datetime, dict[str, dict[str, float]]] = {}
        self.rejected: dict[datetime, str] = {}
        self.sources: list[dict[str, Any]] = []
        self.excluded_after_as_of = 0
        for offset in range(7):
            day = week_start + timedelta(days=offset)
            rel = f"{HOURLY_DAILY_CSV_ROOT}/{day:%Y/%m/%Y-%m-%d}.csv"
            path = repo / rel
            self.sources.append({"path": rel, "sha256": _sha256_file(path)})
            labelled: dict[str, list[dict[str, str]]] = {}
            if path.is_file():
                try:
                    with path.open(newline="", encoding="utf-8-sig") as handle:
                        for row in csv.DictReader(handle):
                            labelled.setdefault(str(row.get("timestamp_utc") or ""), []).append(row)
                except (OSError, UnicodeDecodeError, csv.Error):
                    labelled = {}
                    self.sources[-1]["sha256"] = None
            for hour in range(24):
                candle_open = day + timedelta(hours=hour)
                self._admit(candle_open, labelled.get(_stamp(candle_open)) or [])

    def _admit(self, candle_open: datetime, matches: list[dict[str, str]]) -> None:
        if candle_open + HOUR > self.as_of:
            self.rejected[candle_open] = "CANDLE_NOT_CLOSED_AT_AS_OF"
            return
        if len(matches) != 1:
            self.rejected[candle_open] = "ROW_MISSING" if not matches else "ROW_DUPLICATE"
            return
        row = matches[0]
        window_end = _parse_utc(row.get("source_window_end_utc"))
        if row.get("spot_status") != "PASS" or window_end is None or window_end < candle_open + HOUR:
            self.rejected[candle_open] = "ROW_NOT_A_COMPLETED_PASS_CANDLE"
            return
        if window_end > self.as_of:
            self.rejected[candle_open] = "ROW_CAPTURED_AFTER_AS_OF"
            self.excluded_after_as_of += 1
            return
        bar: dict[str, dict[str, float]] = {}
        for asset in ASSETS:
            values = {k: _positive(row.get(f"{asset.lower()}_{k}")) for k in ("open", "high", "low", "close")}
            if any(v is None for v in values.values()):
                self.rejected[candle_open] = "ROW_PRICE_INVALID"
                return
            bar[asset] = values  # type: ignore[assignment]
        self.rows[candle_open] = bar

    def get(self, candle_open: datetime, asset: str) -> tuple[dict[str, float] | None, str | None]:
        bar = self.rows.get(candle_open)
        if bar is None:
            return None, self.rejected.get(candle_open, "ROW_MISSING")
        return bar[asset], None


def _window(hours: _Hours, asset: str, start: datetime, end: datetime, low: float, high: float,
            anchor: float) -> dict[str, Any]:
    bars, missing = [], []
    stamp = start
    while stamp < end:
        bar, reason = hours.get(stamp, asset)
        if bar is None:
            missing.append({"candle_open_utc": _stamp(stamp), "reason": reason})
        else:
            bars.append((stamp, bar))
        stamp += HOUR
    expected = int((end - start) / HOUR)
    out: dict[str, Any] = {"start_utc": _stamp(start), "end_utc": _stamp(end), "hours_expected": expected,
                           "hours_admitted": len(bars), "missing_or_excluded_hours": missing}
    if not bars:
        out["status"] = "UNTESTABLE"
        return out
    realised_low = min(b["low"] for _, b in bars)
    realised_high = max(b["high"] for _, b in bars)
    breached = realised_low < low or realised_high > high
    out.update({
        "realised_low": realised_low,
        "realised_high": realised_high,
        "status": "NOT_CONTAINED" if breached else ("CONTAINED" if not missing else "UNTESTABLE"),
        "lower_miss_pct_of_anchor": _pct(max(0.0, low - realised_low) / anchor),
        "upper_miss_pct_of_anchor": _pct(max(0.0, realised_high - high) / anchor),
        "hourly_closes_inside": {"hits": sum(low <= b["close"] <= high for _, b in bars), "n": len(bars),
                                 "untestable": len(missing)},
    })
    if not missing:
        out["public_range_score_70_30"] = public_range_score(low, high, realised_low, realised_high)
    below = [(s, b["close"]) for s, b in bars if b["close"] < low]
    out["hourly_closes_below_floor"] = len(below)
    out["first_hourly_close_below_floor"] = (
        {"candle_open_utc": _stamp(below[0][0]), "close": below[0][1]} if below else None)
    out["bars"] = bars  # internal; removed before serialisation
    return out


def _max_drawdown(bars: list[tuple[datetime, dict[str, float]]], anchor: float) -> dict[str, Any]:
    peak, peak_at, worst = anchor, None, (0.0, None, None)
    for stamp, bar in bars:
        if bar["close"] > peak:
            peak, peak_at = bar["close"], stamp
        drawdown = (peak - bar["close"]) / peak
        if drawdown > worst[0]:
            worst = (drawdown, peak_at, stamp)
    return {"max_drawdown_pct_hourly_close": _pct(worst[0]),
            "peak_candle_open_utc": _stamp(worst[1]) if worst[1] else ("ANCHOR" if worst[2] else None),
            "trough_candle_open_utc": _stamp(worst[2]) if worst[2] else None,
            "basis": "RUNNING_PEAK_FROM_PRIOR_WEEK_CLOSE_OVER_HOURLY_CLOSES_DESCRIPTIVE_ONLY"}


def _score_asset(hours: _Hours, freeze: Mapping[str, Any], asset: str, week_start: datetime, issue: datetime,
                 anchor: float, completed_pack: Mapping[str, Any] | None, week_key: tuple[int, int]
                 ) -> dict[str, Any] | str:
    low, high = _positive(freeze.get(f"{asset.lower()}_range_low")), _positive(freeze.get(f"{asset.lower()}_range_high"))
    points = ((freeze.get("daily_price_path") or {}).get(asset) or {}).get("points")
    if low is None or high is None or not low < high:
        return "WEEKLY_BAND_UNAVAILABLE:" + asset
    if not isinstance(points, list) or [p.get("day") if isinstance(p, Mapping) else None for p in points] != list(range(1, 8)):
        return "DAILY_PATH_UNAVAILABLE:" + asset
    plan = []
    for p in points:
        lo, hi, exp = _positive(p.get("low")), _positive(p.get("high")), _positive(p.get("expected_close"))
        if lo is None or hi is None or exp is None or not lo <= exp <= hi or not lo < hi:
            return "DAILY_PATH_UNAVAILABLE:" + asset
        plan.append((lo, hi, exp))
    week_end = week_start + timedelta(days=7)
    # FIRST_COMPLETE_UTC_HOUR_AT_OR_AFTER_FREEZE_v1, the site receipt's score window policy.
    valid_from = datetime.fromtimestamp(math.ceil(issue.timestamp() / 3600) * 3600, tz=timezone.utc)
    full = _window(hours, asset, week_start, week_end, low, high, anchor)
    post = _window(hours, asset, max(week_start, valid_from), week_end, low, high, anchor)
    full_bars, post_bars = full.pop("bars", []), post.pop("bars", [])

    cross: dict[str, Any] = {"status": "UNAVAILABLE"}
    if isinstance(completed_pack, Mapping):
        try:
            got = score_baseline({"target_iso_year": week_key[0], "target_iso_week": week_key[1],
                                  "assets": {asset: {"status": "READY", "low": low, "high": high}}}, completed_pack)
            row = got["assets"][asset]
            if row.get("status") == "SCORED":
                cross = {k: row[k] for k in ("status", "full_range_contained", "actual_low", "actual_high",
                                              "lower_miss_pct_of_actual_open", "upper_miss_pct_of_actual_open",
                                              "midpoint_error_pct_of_actual_open")}
                if full["status"] in ("CONTAINED", "NOT_CONTAINED"):
                    cross["agrees_with_hourly_csv"] = (row["full_range_contained"] == (full["status"] == "CONTAINED")
                                                       and row["actual_low"] == full["realised_low"]
                                                       and row["actual_high"] == full["realised_high"])
        except (ValueError, KeyError, TypeError) as exc:
            cross = {"status": "UNAVAILABLE", "reason": str(exc)[:80]}

    days: list[dict[str, Any]] = []
    for index, (lo, hi, exp) in enumerate(plan):
        day_start = week_start + timedelta(days=index)
        candle_open = day_start + DAILY_CLOSE_CANDLE_OPEN
        entry: dict[str, Any] = {"day": index + 1, "date": day_start.date().isoformat(),
                                 "candle_open_utc": _stamp(candle_open), "band_low": lo, "band_high": hi,
                                 "expected_close": exp}
        day_bars, day_missing = [], 0
        for hour in range(24):
            bar, _ = hours.get(day_start + timedelta(hours=hour), asset)
            if bar is None:
                day_missing += 1
            else:
                day_bars.append(bar)
        if day_bars:
            d_low, d_high = min(b["low"] for b in day_bars), max(b["high"] for b in day_bars)
            entry.update({"intraday_low": d_low, "intraday_high": d_high})
            entry["full_day"] = ("NOT_CONTAINED" if d_low < lo or d_high > hi else
                                 ("CONTAINED" if not day_missing else "UNTESTABLE"))
        else:
            entry["full_day"] = "UNTESTABLE"
        entry["full_day_includes_pre_issue_hours"] = issue > day_start
        post_day = [b for s, b in post_bars if day_start <= s < day_start + timedelta(days=1)]
        entry["hourly_closes_below_daily_floor"] = sum(b["close"] < lo for b in post_day)
        if candle_open < issue:
            entry["state"] = "PRE_ISSUE"
            days.append(entry)
            continue
        bar, reason = hours.get(candle_open, asset)
        if bar is None:
            entry.update({"state": "UNTESTABLE", "reason": reason})
            days.append(entry)
            continue
        close = bar["close"]
        entry.update({
            "state": "OBSERVED",
            "close": close,
            "close_position": "BELOW_FLOOR" if close < lo else ("ABOVE_CEILING" if close > hi else "IN_BAND"),
            "close_below_weekly_floor": close < low,
            "abs_error_pct_of_expected": _pct(abs(close - exp) / exp),
            "no_change_abs_error_pct": _pct(abs(close - anchor) / anchor),
            "cn_close_interval_score": round(close_interval_score(lo, hi, close, ALPHA) / anchor, 6),
        })
        width = hi - lo
        if anchor - width / 2 > 0:
            entry["eqw_prior_close_interval_score"] = round(
                close_interval_score(anchor - width / 2, anchor + width / 2, close, ALPHA) / anchor, 6)
        days.append(entry)

    eligible = [d for d in days if d["state"] != "PRE_ISSUE"]
    position = [d.get("close_position") for d in eligible]
    observed = [d for d in eligible if d["state"] == "OBSERVED"]
    untestable_days = len(eligible) - len(observed)
    summary = {
        "close_in_band": {**_count(position, "IN_BAND"), "nominal": NOMINAL_DAILY_CLOSE_COVERAGE},
        "close_below_floor": _count(position, "BELOW_FLOOR"),
        "close_above_ceiling": _count(position, "ABOVE_CEILING"),
        "full_day_contained": _count([None if d["full_day"] == "UNTESTABLE" else d["full_day"] for d in eligible],
                                     "CONTAINED"),
        "pre_issue_days": len(days) - len(eligible),
    }
    if observed:
        n = len(observed)
        summary["mean_abs_error_pct_of_expected"] = round(sum(d["abs_error_pct_of_expected"] for d in observed) / n, 4)
        summary["mean_no_change_abs_error_pct"] = round(sum(d["no_change_abs_error_pct"] for d in observed) / n, 4)
        paired = [d for d in observed if "eqw_prior_close_interval_score" in d]
        if paired:
            summary["paired_interval_score"] = {
                "alpha": ALPHA, "n": len(paired), "normaliser": "PRIOR_WEEK_CLOSE",
                "cn_mean": round(sum(d["cn_close_interval_score"] for d in paired) / len(paired), 6),
                "eqw_prior_mean": round(sum(d["eqw_prior_close_interval_score"] for d in paired) / len(paired), 6),
                "lower_is_better": True}

    breach_dates = [d["date"] for d in observed if d["close_below_weekly_floor"]]
    below_daily = [d["date"] for d in observed if d["close_position"] == "BELOW_FLOOR"]
    post_untested = len(post["missing_or_excluded_hours"])
    hourly_daily_floor = [d["date"] for d in days if d["hourly_closes_below_daily_floor"]]
    floors = {
        "weekly_floor": {
            "floor": low,
            "daily_close": {"status": _status(bool(breach_dates), untestable_days, len(observed)),
                            "breach_dates": breach_dates},
            "hourly_close": {"status": _status(post.get("hourly_closes_below_floor", 0) > 0, post_untested,
                                               post["hours_admitted"]),
                             "first_breach": post.get("first_hourly_close_below_floor"),
                             "breach_hours": post.get("hourly_closes_below_floor", 0),
                             "window": "POST_ISSUE"},
        },
        "daily_floor": {
            "daily_close": {"status": _status(bool(below_daily), untestable_days, len(observed)),
                            "breach_dates": below_daily},
            "hourly_close": {"status": _status(bool(hourly_daily_floor), post_untested, post["hours_admitted"]),
                             "breach_dates": hourly_daily_floor, "window": "POST_ISSUE"},
        },
    }

    # Day-to-day direction of the expected path against the realised closes, starting from the anchor.
    pairs: list[str | None] = []
    prev_exp, prev_close = anchor, anchor
    for d in days:
        close = d.get("close") if d["state"] == "OBSERVED" else None
        if d["state"] == "PRE_ISSUE":
            prev_exp, prev_close = d["expected_close"], None
            continue
        exp_change = d["expected_close"] - prev_exp
        if close is None or prev_close is None:
            pairs.append(None)
        elif exp_change != 0 and close != prev_close:
            pairs.append("HIT" if (exp_change > 0) == (close > prev_close) else "MISS")
        prev_exp, prev_close = d["expected_close"], close
    claimed = min(range(7), key=lambda i: plan[i][2]) + 1
    if len(observed) == 7:
        realised = min(observed, key=lambda d: d["close"])["day"]
        trough = {"claimed_day": claimed, "realised_day": realised, "result": "HIT" if realised == claimed else "MISS"}
    else:
        trough = {"claimed_day": claimed, "realised_day": None, "result": "UNTESTABLE",
                  "reason": "NOT_ALL_SEVEN_DAILY_CLOSES_OBSERVED"}

    for block in (full, post):
        block.pop("first_hourly_close_below_floor", None)
    return {
        "anchor_prior_week_close": anchor,
        "weekly_band": {"low": low, "high": high, "full_week": full, "post_issue": post,
                        "score_baseline_cross_check": cross},
        "daily": {"days": days, "summary": summary},
        "floors": floors,
        "direction": {"day_path": _count(pairs, "HIT"), "trough": trough},
        "drawdown": _max_drawdown(full_bars, anchor),
    }


def _issue_clock(package: Mapping[str, Any]) -> datetime | None:
    stamp = package.get("generated_unix")
    if type(stamp) is not int or stamp <= 0:
        return None
    return datetime.fromtimestamp(stamp, tz=timezone.utc)


def _week_pack(repo: Path, year: int, week: int) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    rel = f"{WEEKLY_PACK_ROOT}/{year}/W{week:02d}.json"
    path = repo / rel
    source = {"path": rel, "sha256": _sha256_file(path)}
    if not path.is_file():
        return None, source
    try:
        value = read_json(path)
    except (OSError, ValueError):
        source["sha256"] = None
        return None, source
    return (value if isinstance(value, dict) else None), source


def score_week(repo: Path, *, prior_package: Mapping[str, Any], scored_year: int, scored_week: int,
               as_of: datetime) -> dict[str, Any]:
    """Score the frozen issue for ``scored_year``-W``scored_week`` from data admitted at ``as_of``. Pure, no wall clock."""
    if not isinstance(as_of, datetime) or as_of.utcoffset() is None:
        return _unavailable("AS_OF_INVALID")
    as_of = as_of.astimezone(timezone.utc)
    week_id = "%04d-W%02d" % (scored_year, scored_week)
    if not isinstance(prior_package, Mapping) or prior_package.get("contract") != "CYCLE_NAVIGATOR_MACHINE_PACKAGE_v1":
        return _unavailable("PRIOR_ISSUE_UNAVAILABLE", scored_week=week_id)
    freeze = prior_package.get("forecast_freeze")
    if not isinstance(freeze, Mapping):
        return _unavailable("PRIOR_FREEZE_UNAVAILABLE", scored_week=week_id)
    if (freeze.get("daily_price_path") or {}).get("forecast_week") != week_id:
        return _unavailable("PRIOR_FREEZE_WEEK_MISMATCH", scored_week=week_id)
    if any((freeze.get("price_quote") or {}).get(a) != "USDT" for a in ASSETS):
        return _unavailable("QUOTE_MISMATCH_OR_UNSTATED", scored_week=week_id)
    issue = _issue_clock(prior_package)
    if issue is None:
        return _unavailable("PRIOR_ISSUE_CLOCK_UNAVAILABLE", scored_week=week_id)
    if as_of < issue:
        return _unavailable("AS_OF_BEFORE_PRIOR_ISSUE", scored_week=week_id)
    week_start = datetime.fromisocalendar(scored_year, scored_week, 1).replace(tzinfo=timezone.utc)
    anchor_monday = week_start - timedelta(days=7)
    anchor_key = anchor_monday.isocalendar()
    anchor_pack, anchor_source = _week_pack(repo, int(anchor_key[0]), int(anchor_key[1]))
    completed_pack, completed_source = _week_pack(repo, scored_year, scored_week)
    anchors: dict[str, float] = {}
    prior_drift: dict[str, float] = {}
    for asset in ASSETS:
        rng = ((((anchor_pack or {}).get("hourly_sequence") or {}).get(asset.lower()) or {}).get("week_range") or {})
        close, opened = _positive(rng.get("close")), _positive(rng.get("open"))
        if close is None or opened is None:
            return _unavailable("ANCHOR_WEEK_PACK_UNAVAILABLE", scored_week=week_id)
        anchors[asset], prior_drift[asset] = close, close / opened - 1

    hours = _Hours(repo, week_start, as_of)
    assets: dict[str, Any] = {}
    for asset in ASSETS:
        scored = _score_asset(hours, freeze, asset, week_start, issue, anchors[asset], completed_pack,
                              (scored_year, scored_week))
        if isinstance(scored, str):
            return _unavailable(scored, scored_week=week_id)
        assets[asset] = scored

    projection = prior_package.get("decision_projection") or {}
    call = str((projection.get("next_1_3d") or {}).get("direction") or "UNAVAILABLE")
    per_asset: dict[str, Any] = {}
    for asset in ASSETS:
        day3 = assets[asset]["daily"]["days"][2]
        persistence = "DOWN" if prior_drift[asset] < 0 else ("UP" if prior_drift[asset] > 0 else "FLAT")
        row: dict[str, Any] = {"persistence_call": persistence}
        if day3["state"] != "OBSERVED":
            row["result"] = "UNTESTABLE"
            row["reason"] = day3.get("reason", day3["state"])
        else:
            change = day3["close"] / anchors[asset] - 1
            row["realised_change_pct"] = _pct(change)
            direction = "UP" if change > 0 else ("DOWN" if change < 0 else "FLAT")
            row["result"] = "ABSTAIN" if call not in DIRECTIONAL else ("HIT" if direction == call else "MISS")
            row["persistence_result"] = "HIT" if direction == persistence else "MISS"
        per_asset[asset] = row
    results = {r["result"] for r in per_asset.values()}
    overall = ("ABSTAIN" if call not in DIRECTIONAL else "UNTESTABLE" if "UNTESTABLE" in results else
               "HIT" if results == {"HIT"} else "MISS" if results == {"MISS"} else "MIXED")
    call_block = {"call": call, "horizon": "DAY_1_3_CLOSE_VS_PRIOR_WEEK_CLOSE", "result": overall,
                  "assets": per_asset,
                  "persistence_identical_to_call": all(r["persistence_call"] == call for r in per_asset.values())}

    untestable = any(
        a["daily"]["summary"]["close_in_band"]["untestable"] or a["weekly_band"]["full_week"]["missing_or_excluded_hours"]
        for a in assets.values())
    protection = projection.get("protection") or {}
    body = {
        "contract": CONTRACT,
        "public_migration": PUBLIC_MIGRATION,
        "status": "PARTIAL" if untestable else "SCORED",
        "scored_week": week_id,
        "scored_issue_number": prior_package.get("issue_number"),
        "scored_public_issue_number": prior_package.get("public_issue_number"),
        "scored_issue_clock_utc": _stamp(issue),
        "as_of_utc": _stamp(as_of),
        "nominal_daily_close_coverage": NOMINAL_DAILY_CLOSE_COVERAGE,
        "nominal_basis": NOMINAL_BASIS,
        "conventions": {
            "daily_close": "CLOSE_OF_23_00_UTC_CANDLE_CN_BAND_STATUS",
            "point_in_time": "ROW_ADMITTED_ONLY_IF_SOURCE_WINDOW_END_AT_OR_BEFORE_AS_OF",
            "missing_hour": "UNTESTABLE_NEVER_A_PASS",
            "anchor": "PRIOR_COMPLETED_WEEK_CLOSE_SAME_AS_ISSUER",
            "weekly_band_full_week": "168H_SAME_WINDOW_AS_CN_EVALUATION",
            "post_issue_window": "FIRST_COMPLETE_UTC_HOUR_AT_OR_AFTER_FREEZE_v1",
            "comparators": ["EQW_PRIOR", "PERSISTENCE", "NO_CHANGE"],
        },
        "sources": {
            "hourly_csv": hours.sources,
            "rows_excluded_captured_after_as_of": hours.excluded_after_as_of,
            "anchor_week_pack": anchor_source,
            "scored_week_pack": completed_source,
            "prior_forecast_freeze_sha256": digest(dict(freeze)),
        },
        "assets": assets,
        "call_1_3d": call_block,
        "risk_state_context": {
            "pullback_risk_state": protection.get("pullback_risk_state"),
            "state_basis": protection.get("state_basis"),
            "inherited_from_issue_number": protection.get("inherited_from_issue_number"),
            "note": "Shown beside the realised drawdown; descriptive only, not scored.",
        },
        "authority": AUTHORITY,
    }
    body["self_calibration_sha256"] = digest(body)
    return body


def artifact_rel_path(year: int, week: int) -> str:
    return f"{SELF_CALIBRATION_ROOT}/{year:04d}/W{week:02d}.json"


def publish_for_issue(repo: Path, *, prior_package: Mapping[str, Any] | None, completed_year: int,
                      completed_week: int, as_of_utc: str | None, enforce_prospective_start: bool = True
                      ) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """Score, persist and describe the completed week for the weekly publisher. Never raises for bad input.

    Returns (None, None) before the first prospective week, so earlier issues and their replays stay byte-identical.
    An existing artifact with different bytes is retained (append-only); the retained artifact is what is rendered.
    """
    if enforce_prospective_start and (completed_year, completed_week) < FIRST_SCORED_WEEK:
        return None, None
    as_of = _parse_utc(as_of_utc)
    try:
        calibration = (score_week(repo, prior_package=prior_package or {}, scored_year=completed_year,
                                  scored_week=completed_week, as_of=as_of)
                       if as_of is not None else _unavailable("AS_OF_INVALID"))
    except Exception as exc:  # fail soft: the backward step must never block the canonical weekly publication
        calibration = _unavailable("SELF_CALIBRATION_ERROR:" + type(exc).__name__)
    rel = artifact_rel_path(completed_year, completed_week)
    path = repo / rel
    payload = canonical(calibration)
    persistence = "CREATED"
    if path.exists():
        existing = path.read_bytes()
        if existing == payload:
            persistence = "NOOP_IDENTICAL"
        else:
            persistence = "RETAINED_EXISTING_REWRITE_CONFLICT"
            try:
                retained = read_json(path)
                calibration = retained if isinstance(retained, dict) else _unavailable("RETAINED_ARTIFACT_UNREADABLE")
            except (OSError, ValueError):
                calibration = _unavailable("RETAINED_ARTIFACT_UNREADABLE")
            payload = existing
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(payload)
    entry = {"contract": CONTRACT, "public_migration": PUBLIC_MIGRATION, "path": rel,
             "sha256": hashlib.sha256(payload).hexdigest(), "status": calibration.get("status"),
             "persistence": persistence}
    return calibration, entry


def _frac(block: Mapping[str, Any]) -> str:
    text = "%d/%d" % (block["hits"], block["n"])
    return text + (" (%d UNTESTABLE)" % block["untestable"] if block.get("untestable") else "")


def _signed(value: float) -> str:
    return "%+.2f%%" % value


def render_prior_week_section(calibration: Mapping[str, Any] | None) -> list[str]:
    """Markdown lines for the readable and X-ready texts. Unavailable input renders ``UNAVAILABLE: <reason>``."""
    lines = ["", SECTION_HEADING]
    if not isinstance(calibration, Mapping):
        return lines + ["UNAVAILABLE: SELF_CALIBRATION_NOT_PRODUCED"]
    if calibration.get("status") not in ("SCORED", "PARTIAL"):
        return lines + ["UNAVAILABLE: " + str(calibration.get("reason") or "UNKNOWN")]
    assets = calibration["assets"]
    lines += [
        "Frozen issue #%s for %s (frozen %s), scored from the hourly archive as known at %s."
        % (calibration.get("scored_public_issue_number"), calibration["scored_week"],
           calibration["scored_issue_clock_utc"], calibration["as_of_utc"]),
        "Daily close = 23:00 UTC candle close. Nominal daily-band close coverage target: %d%% per asset. "
        "Missing hours are UNTESTABLE, never a pass. Descriptive development evidence; no calibration claim "
        "before 8 scored weeks; nothing here changes this week's numbers."
        % round(100 * calibration["nominal_daily_close_coverage"]),
        "",
        "| Check | BTC | ETH |",
        "|---|---|---|",
    ]

    def row(label: str, fn) -> None:
        lines.append("| %s | %s | %s |" % (label, fn(assets["BTC"]), fn(assets["ETH"])))

    def weekly(a):
        band = a["weekly_band"]["full_week"]
        if band["status"] == "UNTESTABLE":
            return "UNTESTABLE (%d/%d hours)" % (band["hours_admitted"], band["hours_expected"])
        if band["status"] == "CONTAINED":
            return "contained"
        misses = []
        if band["lower_miss_pct_of_anchor"]:
            misses.append("below by %.2f%%" % band["lower_miss_pct_of_anchor"])
        if band["upper_miss_pct_of_anchor"]:
            misses.append("above by %.2f%%" % band["upper_miss_pct_of_anchor"])
        return "not contained (" + ", ".join(misses) + ")"

    def floor_dates(block):
        if block["status"] == "BREACHED":
            return ", ".join(block["breach_dates"])
        return "none" if block["status"] == "NOT_BREACHED" else "UNTESTABLE"

    def hourly_floor(a):
        block = a["floors"]["weekly_floor"]["hourly_close"]
        if block["status"] == "BREACHED":
            first = block["first_breach"]
            return "first %s at %.2f (%d hours)" % (first["candle_open_utc"], first["close"], block["breach_hours"])
        return "none" if block["status"] == "NOT_BREACHED" else "UNTESTABLE"

    def call(a_name):
        r = calibration["call_1_3d"]["assets"][a_name]
        if r["result"] == "UNTESTABLE":
            return "UNTESTABLE"
        return "%s (%s)" % (r["result"], _signed(r["realised_change_pct"]))

    def trough(a):
        t = a["direction"]["trough"]
        if t["result"] == "UNTESTABLE":
            return "UNTESTABLE (claimed day %d)" % t["claimed_day"]
        return "%s (claimed day %d, lowest close day %d)" % (t["result"], t["claimed_day"], t["realised_day"])

    def interval(a):
        p = a["daily"]["summary"].get("paired_interval_score")
        return "UNTESTABLE" if not p else "%.4f vs %.4f" % (p["cn_mean"], p["eqw_prior_mean"])

    def mae(a):
        s = a["daily"]["summary"]
        if "mean_abs_error_pct_of_expected" not in s:
            return "UNTESTABLE"
        return "%.2f%% vs %.2f%%" % (s["mean_abs_error_pct_of_expected"], s["mean_no_change_abs_error_pct"])

    row("Weekly band, full week", weekly)
    row("Hourly closes inside weekly band",
        lambda a: _frac(a["weekly_band"]["full_week"]["hourly_closes_inside"])
        if "hourly_closes_inside" in a["weekly_band"]["full_week"] else "UNTESTABLE")
    row("Daily close in band (target 80%)", lambda a: _frac(a["daily"]["summary"]["close_in_band"]))
    row("Daily close below floor", lambda a: _frac(a["daily"]["summary"]["close_below_floor"]))
    row("Daily close above ceiling", lambda a: _frac(a["daily"]["summary"]["close_above_ceiling"]))
    row("Full day inside band", lambda a: _frac(a["daily"]["summary"]["full_day_contained"]))
    row("Weekly floor, daily close below", lambda a: floor_dates(a["floors"]["weekly_floor"]["daily_close"]))
    row("Weekly floor, hourly close below", hourly_floor)
    lines.append("| 1–3 day call %s | %s | %s |" % (calibration["call_1_3d"]["call"], call("BTC"), call("ETH")))
    row("Day-to-day path direction", lambda a: _frac(a["direction"]["day_path"]))
    row("Trough day", trough)
    row("Close interval score, CN vs equal-width prior close (lower is better)", interval)
    row("Expected-close error, CN vs no change", mae)
    row("Max drawdown in week (hourly closes)",
        lambda a: "%.2f%%" % a["drawdown"]["max_drawdown_pct_hourly_close"])
    risk = calibration.get("risk_state_context") or {}
    notes = []
    if calibration["call_1_3d"].get("persistence_identical_to_call"):
        notes.append("The 1–3 day call equals prior-week persistence, so a hit is not skill evidence.")
    notes.append("Risk state carried into the week: %s (%s); shown beside the drawdown, not scored."
                 % (risk.get("pullback_risk_state") or "UNAVAILABLE", risk.get("state_basis") or "UNSTATED"))
    return lines + [""] + notes

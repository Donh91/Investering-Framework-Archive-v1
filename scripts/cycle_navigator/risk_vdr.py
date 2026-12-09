"""VDR_v1: the deterministic, price-only weekly pullback risk renewal of the CN weekly issuer.

Owner D1 (2026-12-03): when no valid paid weekly risk renewal exists, the deterministic VDR is the canonical floor
and the state it issues carries ``state_basis = RENEWED_BY_DETERMINISTIC_RULE`` (RISK_STATE_BRIER_v1
renewal_hierarchy rank 2). The rule is the Bridge CN-CRITICAL-REDESIGN-20261203 section 4.3 rule, copied exactly:
pre-registered round numbers, not fitted and never tuned on scored weeks. It is uncalibrated; every official state
it issues is scored by RISK_STATE_BRIER_v1 against the M6 BTC -10% barrier.

BTC only, from the committed hourly tape (``03_DAILY_CAPTURE_LOGS/hourly``). Point in time: the window ends at
``as_of`` (the forecast week's Monday 00:00Z, so the last bar is the completed week's Sunday 23:00Z bar).

  close = the close of the last bar before as_of
  d30   = close / max(close over the last 30 x 24 bars) - 1
  sigma = population standard deviation of the 168 hourly log returns of the 169 closes ending at a clock
  vpct  = weak percentile of sigma at as_of among the 90 daily samples sigma(as_of - k days), k = 0..89:
          the share of samples <= the current one (the current sample is counted)
  r7    = close / the close 168 bars earlier - 1

  HIGH      if d30 <= -20%, or (vpct >= 0.90 and r7 <= -10%)
  ELEVATED  if d30 <= -10%, or vpct >= 0.80
  BUILDING  if d30 <= -5%,  or vpct >= 0.60
  NORMAL    otherwise. VDR never emits CONFIRMED.

A missing, non-PASS, non-finite, non-positive or conflicting duplicate hour anywhere in the window gives
UNAVAILABLE, never NORMAL. No API, no model, no network, no trading or portfolio authority.
"""
from __future__ import annotations

import csv
import hashlib
import json
import math
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Mapping

CONTRACT = "CN_RISK_RENEWAL_v1"
METHOD = "VDR_v1"
STATE_BASIS = "RENEWED_BY_DETERMINISTIC_RULE"
TAPE_DIR = "03_DAILY_CAPTURE_LOGS/hourly"
STATES = ("NORMAL", "BUILDING", "ELEVATED", "HIGH")

DRAWDOWN_BARS = 30 * 24
RETURN_BARS = 168
SIGMA_RETURNS = 168
SIGMA_SAMPLES = 90
HOUR = timedelta(hours=1)
DAY = timedelta(days=1)
# Oldest bar the rule reads: the first close of the oldest daily sigma sample.
WINDOW_BARS = (SIGMA_SAMPLES - 1) * 24 + SIGMA_RETURNS + 1

HIGH_DRAWDOWN, HIGH_PERCENTILE, HIGH_RETURN = -0.20, 0.90, -0.10
ELEVATED_DRAWDOWN, ELEVATED_PERCENTILE = -0.10, 0.80
BUILDING_DRAWDOWN, BUILDING_PERCENTILE = -0.05, 0.60

RULE = {
    "HIGH": "d30 <= -20% or (vpct >= 0.90 and r7 <= -10%)",
    "ELEVATED": "d30 <= -10% or vpct >= 0.80",
    "BUILDING": "d30 <= -5% or vpct >= 0.60",
    "NORMAL": "otherwise; never CONFIRMED",
}
AUTHORITY = {"api_request": False, "model_inference": False, "trading": False, "portfolio_execution": False,
             "fitted_to_outcomes": False}


def classify(d30: float, vpct: float, r7: float) -> str:
    if d30 <= HIGH_DRAWDOWN or (vpct >= HIGH_PERCENTILE and r7 <= HIGH_RETURN):
        return "HIGH"
    if d30 <= ELEVATED_DRAWDOWN or vpct >= ELEVATED_PERCENTILE:
        return "ELEVATED"
    if d30 <= BUILDING_DRAWDOWN or vpct >= BUILDING_PERCENTILE:
        return "BUILDING"
    return "NORMAL"


def weak_percentile(samples: list[float]) -> float:
    """Share of ``samples`` that are <= the first one (the current sample, which counts itself)."""
    return sum(value <= samples[0] for value in samples) / len(samples)


def _stamp(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _valid_as_of(as_of: Any) -> bool:
    return (isinstance(as_of, datetime) and as_of.utcoffset() == timedelta(0)
            and as_of.minute == 0 and as_of.second == 0 and as_of.microsecond == 0)


def _price(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    value = float(value)
    return value if math.isfinite(value) and value > 0 else None


def _unavailable(as_of: Any, reason: str, **extra: Any) -> dict[str, Any]:
    return {"contract": CONTRACT, "method": METHOD, "status": "UNAVAILABLE", "reason": reason,
            "pullback_risk_state": "UNAVAILABLE",
            "as_of_utc": _stamp(as_of) if _valid_as_of(as_of) else None, **extra}


def _sigma(closes: list[float]) -> float:
    returns = [math.log(closes[i + 1] / closes[i]) for i in range(len(closes) - 1)]
    mean = sum(returns) / len(returns)
    return math.sqrt(sum((r - mean) ** 2 for r in returns) / len(returns))


def evaluate(closes: Mapping[datetime, Any], as_of: Any) -> dict[str, Any]:
    """Pure VDR_v1 on hourly BTC closes keyed by bar-open UTC clock. Bars at or after ``as_of`` are ignored."""
    if not _valid_as_of(as_of):
        return _unavailable(as_of, "AS_OF_INVALID")
    window = [as_of - age * HOUR for age in range(WINDOW_BARS, 0, -1)]
    prices = [_price(closes.get(clock)) for clock in window]
    missing = [clock for clock, price in zip(window, prices) if price is None]
    if missing:
        return _unavailable(as_of, "MISSING_HOUR", missing_hour_count=len(missing),
                            first_missing_bar_open_utc=_stamp(missing[0]))
    close = prices[-1]
    peak = max(prices[-DRAWDOWN_BARS:])
    d30 = close / peak - 1
    r7 = close / prices[-1 - RETURN_BARS] - 1
    samples = []
    for k in range(SIGMA_SAMPLES):
        end = len(prices) - 24 * k
        samples.append(_sigma(prices[end - SIGMA_RETURNS - 1:end]))
    vpct = weak_percentile(samples)
    return {
        "contract": CONTRACT, "method": METHOD, "status": "EVALUATED", "reason": None,
        "pullback_risk_state": classify(d30, vpct, r7),
        "as_of_utc": _stamp(as_of), "last_bar_open_utc": _stamp(window[-1]),
        "inputs": {
            "btc_close": round(close, 2),
            "btc_max_close_30d": round(peak, 2),
            "drawdown_30d_pct": round(100 * d30, 6),
            "return_7d_pct": round(100 * r7, 6),
            "sigma_168h": round(samples[0], 8),
            "sigma_168h_percentile_90d": round(vpct, 6),
            "sigma_168h_daily_samples": len(samples),
        },
        "rule": RULE,
        "calibration": "UNCALIBRATED_PREREGISTERED_ROUND_THRESHOLDS",
    }


def load_btc_closes(repo_root: Path, first: datetime, last: datetime) -> tuple[dict[datetime, float], list[list[Any]]]:
    """BTC closes from the committed hourly tape for bars first..last (inclusive). A row counts only with
    spot_status PASS and a finite positive close; a clock seen twice with different closes is dropped."""
    closes: dict[datetime, float] = {}
    conflicts: set[datetime] = set()
    rows: list[list[Any]] = []
    day = first.date()
    while day <= last.date():
        path = Path(repo_root) / TAPE_DIR / f"{day.year:04d}" / f"{day.month:02d}" / f"{day.isoformat()}.csv"
        day += timedelta(days=1)
        try:
            with path.open(newline="") as handle:
                records = list(csv.DictReader(handle))
        except OSError:
            continue
        for record in records:
            try:
                clock = datetime.fromisoformat(str(record.get("timestamp_utc")).replace("Z", "+00:00"))
                value = float(record.get("btc_close"))
            except (TypeError, ValueError):
                continue
            if clock.utcoffset() != timedelta(0) or not first <= clock <= last:
                continue
            if record.get("spot_status") != "PASS" or _price(value) is None:
                continue
            if clock in closes and closes[clock] != value:
                conflicts.add(clock)
            closes[clock] = value
            rows.append([_stamp(clock), value])
    for clock in conflicts:
        closes.pop(clock, None)
    return closes, sorted(rows)


def renew(repo_root: Path, as_of: Any) -> dict[str, Any]:
    """The weekly VDR record for ``as_of``, bound to the exact tape rows it read. Never raises."""
    if not _valid_as_of(as_of):
        return _unavailable(as_of, "AS_OF_INVALID", authority=AUTHORITY)
    first, last = as_of - WINDOW_BARS * HOUR, as_of - HOUR
    try:
        closes, rows = load_btc_closes(repo_root, first, last)
    except Exception as exc:  # the issuer must never fail on the risk floor
        return _unavailable(as_of, "TAPE_UNREADABLE:" + type(exc).__name__, authority=AUTHORITY)
    record = evaluate(closes, as_of)
    record["source"] = {
        "asset": "BTC", "tape": TAPE_DIR, "first_bar_open_utc": _stamp(first), "last_bar_open_utc": _stamp(last),
        "hours": WINDOW_BARS, "rows_read": len(rows),
        "rows_sha256": hashlib.sha256(json.dumps(rows, separators=(",", ":")).encode()).hexdigest(),
    }
    record["authority"] = AUTHORITY
    return record

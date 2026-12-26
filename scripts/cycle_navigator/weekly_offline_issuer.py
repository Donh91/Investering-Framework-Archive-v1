"""API-free, source-first weekly CN scenario issuer (existing owner #1516).

Forecasts are uncertain hypotheses. This is not replay, measured economic edge,
an API response, a trade action or an override of archived prior forecasts.
"""
from __future__ import annotations
from copy import deepcopy
from datetime import date, datetime, timezone
import math

from scripts.cycle_navigator.daily_price_journey import (
    INHERITED_BASIS, OFFLINE_ISSUER_METHOD, issue_time, protection_inherited, risk_age_days, utc_stamp)

METHOD = OFFLINE_ISSUER_METHOD
DIM_IDS = ("REGIME_RESILIENCE", "LEADERSHIP", "ROTATION_TRANSMISSION",
           "BREADTH_PERSISTENCE", "FLOW_QUALITY_FRAGILITY")
DOWN_SEQ = (-.7, -.55, .35, -.45, .9, .65, -.3)
UP_SEQ = (.7, .55, -.35, .45, -.9, -.65, .3)


def _risk_clock(previous, issue, origin, as_of):
    """Label-only provenance of the carried protection state (CN repair item 1, risk-clock truth).

    ``origin`` is the publisher's hash-bound walk (daily_price_journey.origin_for_week_dir) from the prior issue.
    When it is not supplied (a direct caller), the prior package alone decides: a prior that evaluated the state
    is the origin; a prior that carried it (explicit state_basis, or the offline METHOD for packages that predate
    the field) can only pass on its own declaration, marked unverified. A supplied but unresolved walk never falls
    back to a declaration. This issuer has no weekly risk assessor, so the state is always NOT_RENEWED.
    """
    prior_issue = int(previous["issue_number"])
    prior_protection = (previous.get("decision_projection") or {}).get("protection") or {}
    origin_issue, evaluated, chain = None, None, None
    if isinstance(origin, dict) and origin.get("status") == "RESOLVED":
        prior_chain = origin.get("chain_issue_numbers")
        if (type(origin.get("issue_number")) is int and isinstance(prior_chain, list) and prior_chain
                and prior_chain[0] == prior_issue and prior_chain[-1] == origin["issue_number"]):
            origin_issue, evaluated = origin["issue_number"], origin.get("evaluated_at_utc")
            chain = [issue] + prior_chain
            resolution = {"status": "RESOLVED", "method": "HASH_BOUND_IMMEDIATE_PREDECESSOR_WALK"}
        else:
            resolution = {"status": "UNRESOLVED", "reason": "ORIGIN_NOT_FOR_PRIOR_ISSUE"}
    elif isinstance(origin, dict):
        resolution = {"status": "UNRESOLVED", "reason": str(origin.get("reason") or "UNKNOWN")}
    elif not protection_inherited(previous, require_projection_contract=False):
        prior_clock = issue_time(previous)
        origin_issue, evaluated, chain = prior_issue, (utc_stamp(prior_clock) if prior_clock else None), [issue, prior_issue]
        resolution = {"status": "RESOLVED", "method": "PRIOR_ISSUE_EVALUATED"}
    elif (prior_protection.get("state_basis") == INHERITED_BASIS
          and type(prior_protection.get("inherited_from_issue_number")) is int):
        origin_issue = prior_protection["inherited_from_issue_number"]
        stated = prior_protection.get("risk_last_evaluated_at_utc")
        evaluated = stated if isinstance(stated, str) else None
        resolution = {"status": "DECLARED_BY_PRIOR_UNVERIFIED", "method": "PRIOR_ISSUE_DECLARATION"}
    else:
        resolution = {"status": "UNRESOLVED", "reason": "PRIOR_CARRIED_STATE_ORIGIN_UNKNOWN"}
    if chain is not None:
        resolution.update({"chain_issue_numbers": chain, "issues_carried": len(chain) - 1})
    as_of_ok = isinstance(as_of, datetime) and as_of.utcoffset() is not None
    return {
        "state_basis": INHERITED_BASIS,
        "inherited_from_issue_number": origin_issue,
        "risk_last_evaluated_at_utc": evaluated,
        "risk_age_days": risk_age_days(evaluated, as_of) if as_of_ok else None,
        "risk_age_as_of_utc": utc_stamp(as_of) if as_of_ok else None,
        "renewal": {"status": "NOT_RENEWED", "reason": "NO_WEEKLY_RISK_ASSESSOR"},
        "risk_origin": resolution,
    }


# ---------------------------------------------------------------------------------------------------------
# VDR_v1 SHADOW: the deterministic, price-only weekly pullback risk rule (owner D1 2026-12-03), qualified in
# shadow first (DOT disposition on #2496, Bridge #212/7553925346). It never changes the official protection
# state, its age, the publication, bands or actions: owner D2 (RISK_STATE_BRIER_v1 promotion_rule) makes VDR
# replacing the inherited state an official-output change that needs four valid scored weeks and a
# retrospective adjudication, never an automatic switch. It lives in this module, whose path the S1
# required-job manifest already lists, so the canonical issuer gains no new executed path.
#
# Rule (Bridge CN-CRITICAL-REDESIGN-20261203 section 4.3, pre-registered round numbers, never fitted or tuned):
#   close = the close of the last bar before as_of (the forecast week's Monday 00:00Z)
#   d30   = close / max(close over the last 30 x 24 bars) - 1
#   sigma = population standard deviation of the 168 hourly log returns of the 169 closes ending at a clock
#   vpct  = weak percentile of sigma at as_of among the 90 daily samples sigma(as_of - k days), k = 0..89
#   r7    = close / the close 168 bars earlier - 1
#   HIGH if d30 <= -20% or (vpct >= 0.90 and r7 <= -10%); ELEVATED if d30 <= -10% or vpct >= 0.80;
#   BUILDING if d30 <= -5% or vpct >= 0.60; NORMAL otherwise. VDR never emits CONFIRMED.
# A missing, non-PASS, non-finite, non-positive or conflicting duplicate hour anywhere in the window gives
# UNAVAILABLE, never NORMAL.
#
# Point in time (DOT clock finding): filtering bar clocks is not provenance. The tape is read from ONE
# immutable input commit, the last commit of the checked-out first-parent line whose committer time is at or
# before the knowledge cutoff, never from the working tree; a bar or correction first committed after the
# cutoff cannot change the record. The record keeps four clocks apart: the bar-window end (as_of), the
# knowledge cutoff, the input commit's committer time and the issue time. The publisher writes the record once
# per forecast week, so an UNAVAILABLE shadow stays UNAVAILABLE.
# No API, no model, no network, no trading or portfolio authority.
import csv
import hashlib
import io
import json
import os
import re
import subprocess
from datetime import timedelta
from fractions import Fraction
from pathlib import Path
from typing import Any, Mapping

VDR_CONTRACT = "CN_RISK_SHADOW_VDR_v1"
VDR_METHOD = "VDR_v1"
VDR_MODE = "SHADOW"
VDR_SHADOW_FILE = "CYCLE_NAVIGATOR_RISK_SHADOW_VDR.json"
VDR_TAPE_DIR = "03_DAILY_CAPTURE_LOGS/hourly"
VDR_STATES = ("NORMAL", "BUILDING", "ELEVATED", "HIGH")

VDR_DRAWDOWN_BARS = 30 * 24
VDR_RETURN_BARS = 168
VDR_SIGMA_RETURNS = 168
VDR_SIGMA_SAMPLES = 90
VDR_HOUR = timedelta(hours=1)
# Oldest bar the rule reads: the first close of the oldest daily sigma sample.
VDR_WINDOW_BARS = (VDR_SIGMA_SAMPLES - 1) * 24 + VDR_SIGMA_RETURNS + 1

VDR_HIGH_DRAWDOWN, VDR_HIGH_PERCENTILE, VDR_HIGH_RETURN = -0.20, 0.90, -0.10
VDR_ELEVATED_DRAWDOWN, VDR_ELEVATED_PERCENTILE = -0.10, 0.80
VDR_BUILDING_DRAWDOWN, VDR_BUILDING_PERCENTILE = -0.05, 0.60

VDR_RULE = {
    "HIGH": "d30 <= -20% or (vpct >= 0.90 and r7 <= -10%)",
    "ELEVATED": "d30 <= -10% or vpct >= 0.80",
    "BUILDING": "d30 <= -5% or vpct >= 0.60",
    "NORMAL": "otherwise; never CONFIRMED",
}
VDR_AUTHORITY = {
    "official_output": False, "publication": False, "automatic_promotion": False, "api_request": False,
    "model_inference": False, "trading": False, "portfolio_execution": False, "fitted_to_outcomes": False,
    "promotion_rule": ("RISK_STATE_BRIER_v1 promotion_rule (owner D2): VDR replacing the inherited state is an "
                       "official-output change; it needs 4 valid scored weeks under a locked registration and a "
                       "retrospective adjudication; never automatic, never on one week"),
}
VDR_GIT_TIMEOUT_SECONDS = 120


def _vdr_exact(value: Any) -> Fraction:
    """A number as the decimal it is written as: a float through its shortest repr, so 0.6 is 3/5 and -0.2 is -1/5."""
    if isinstance(value, Fraction):
        return value
    return Fraction(repr(value)) if isinstance(value, float) else Fraction(value)


def vdr_classify(d30: Any, vpct: Any, r7: Any) -> str:
    """The VDR_v1 state. Every comparison is exact on the values and thresholds as written, so a price exactly on a
    round threshold keeps the inclusive state (vdr_evaluate passes exact price ratios; Codex P2 on #2496)."""
    d30, vpct, r7 = _vdr_exact(d30), _vdr_exact(vpct), _vdr_exact(r7)
    if d30 <= _vdr_exact(VDR_HIGH_DRAWDOWN) or (vpct >= _vdr_exact(VDR_HIGH_PERCENTILE)
                                                 and r7 <= _vdr_exact(VDR_HIGH_RETURN)):
        return "HIGH"
    if d30 <= _vdr_exact(VDR_ELEVATED_DRAWDOWN) or vpct >= _vdr_exact(VDR_ELEVATED_PERCENTILE):
        return "ELEVATED"
    if d30 <= _vdr_exact(VDR_BUILDING_DRAWDOWN) or vpct >= _vdr_exact(VDR_BUILDING_PERCENTILE):
        return "BUILDING"
    return "NORMAL"


def vdr_weak_percentile(samples: list[float]) -> float:
    """Share of ``samples`` that are <= the first one (the current sample, which counts itself)."""
    return sum(value <= samples[0] for value in samples) / len(samples)


def _vdr_stamp(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _vdr_aware(value: Any) -> bool:
    return isinstance(value, datetime) and value.utcoffset() is not None


def _vdr_valid_as_of(as_of: Any) -> bool:
    return (_vdr_aware(as_of) and as_of.utcoffset() == timedelta(0)
            and as_of.minute == 0 and as_of.second == 0 and as_of.microsecond == 0)


def _vdr_price(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    value = float(value)
    return value if math.isfinite(value) and value > 0 else None


def _vdr_unavailable(as_of: Any, reason: str, **extra: Any) -> dict[str, Any]:
    return {"method": VDR_METHOD, "status": "UNAVAILABLE", "reason": reason, "pullback_risk_state": "UNAVAILABLE",
            "as_of_utc": _vdr_stamp(as_of) if _vdr_valid_as_of(as_of) else None, **extra}


def _vdr_sigma(closes: list[float]) -> float:
    returns = [math.log(closes[i + 1] / closes[i]) for i in range(len(closes) - 1)]
    mean = sum(returns) / len(returns)
    return math.sqrt(sum((r - mean) ** 2 for r in returns) / len(returns))


def vdr_evaluate(closes: Mapping[datetime, Any], as_of: Any) -> dict[str, Any]:
    """Pure VDR_v1 on hourly BTC closes keyed by bar-open UTC clock. Bars at or after ``as_of`` are ignored."""
    if not _vdr_valid_as_of(as_of):
        return _vdr_unavailable(as_of, "AS_OF_INVALID")
    window = [as_of - age * VDR_HOUR for age in range(VDR_WINDOW_BARS, 0, -1)]
    prices = [_vdr_price(closes.get(clock)) for clock in window]
    missing = [clock for clock, price in zip(window, prices) if price is None]
    if missing:
        return _vdr_unavailable(as_of, "MISSING_HOUR", missing_hour_count=len(missing),
                                first_missing_bar_open_utc=_vdr_stamp(missing[0]))
    close = prices[-1]
    peak = max(prices[-VDR_DRAWDOWN_BARS:])
    d30 = close / peak - 1
    r7 = close / prices[-1 - VDR_RETURN_BARS] - 1
    samples = []
    for k in range(VDR_SIGMA_SAMPLES):
        end = len(prices) - 24 * k
        samples.append(_vdr_sigma(prices[end - VDR_SIGMA_RETURNS - 1:end]))
    vpct = vdr_weak_percentile(samples)
    # The state is classified on exact ratios of the closes as written; the rounded floats below are display only.
    exact_close = _vdr_exact(close)
    state = vdr_classify(exact_close / _vdr_exact(peak) - 1,
                         Fraction(sum(value <= samples[0] for value in samples), len(samples)),
                         exact_close / _vdr_exact(prices[-1 - VDR_RETURN_BARS]) - 1)
    return {
        "method": VDR_METHOD, "status": "EVALUATED", "reason": None,
        "pullback_risk_state": state,
        "as_of_utc": _vdr_stamp(as_of), "last_bar_open_utc": _vdr_stamp(window[-1]),
        "inputs": {
            "btc_close": round(close, 2),
            "btc_max_close_30d": round(peak, 2),
            "drawdown_30d_pct": round(100 * d30, 6),
            "return_7d_pct": round(100 * r7, 6),
            "sigma_168h": round(samples[0], 8),
            "sigma_168h_percentile_90d": round(vpct, 6),
            "sigma_168h_daily_samples": len(samples),
        },
        "rule": VDR_RULE,
        "calibration": "UNCALIBRATED_PREREGISTERED_ROUND_THRESHOLDS",
    }


def _vdr_git(repo_root: Path, *args: str, stdin: bytes | None = None) -> bytes:
    return subprocess.run(["git", "-C", str(repo_root), *args], input=stdin, capture_output=True, check=True,
                          timeout=VDR_GIT_TIMEOUT_SECONDS).stdout


def vdr_input_commit(repo_root: Path, knowledge_cutoff: datetime, ref: str = "HEAD") -> tuple[str, datetime] | None:
    """The last commit of ``ref``'s first-parent line whose committer time is at or before the cutoff, or None."""
    try:
        sha = _vdr_git(repo_root, "rev-list", "-1", "--first-parent",
                       "--min-age=%d" % math.floor(knowledge_cutoff.timestamp()), ref, "--").decode().strip()
        if not re.fullmatch(r"[0-9a-f]{40}", sha):
            return None
        committed = datetime.fromtimestamp(int(_vdr_git(repo_root, "show", "-s", "--format=%ct", sha).decode().strip()),
                                           timezone.utc)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    return (sha, committed) if committed <= knowledge_cutoff else None


def _vdr_tape_blobs(repo_root: Path, commit: str, days: list[date]) -> list[bytes | None]:
    """The tape file of each day as stored in ``commit`` (one ``git cat-file --batch`` call); None when absent."""
    specs = ["%s:%s/%04d/%02d/%s.csv" % (commit, VDR_TAPE_DIR, day.year, day.month, day.isoformat()) for day in days]
    out = _vdr_git(repo_root, "cat-file", "--batch", stdin=("\n".join(specs) + "\n").encode())
    blobs: list[bytes | None] = []
    pos = 0
    for _ in specs:
        end = out.index(b"\n", pos)
        header = out[pos:end].split()
        pos = end + 1
        if len(header) == 3 and header[2].isdigit():
            size = int(header[2])
            blobs.append(out[pos:pos + size] if header[1] == b"blob" else None)
            pos += size + 1
        else:
            blobs.append(None)
    return blobs


def vdr_load_btc_closes(repo_root: Path, commit: str, first: datetime,
                        last: datetime) -> tuple[dict[datetime, float], list[list[Any]]]:
    """BTC closes for bars first..last (inclusive) from the tape stored in ``commit``. A row counts only with
    spot_status PASS and a finite positive close; a clock seen twice with different closes is dropped."""
    closes: dict[datetime, float] = {}
    conflicts: set[datetime] = set()
    rows: list[list[Any]] = []
    days = [first.date() + timedelta(days=i) for i in range((last.date() - first.date()).days + 1)]
    for blob in _vdr_tape_blobs(repo_root, commit, days):
        if blob is None:
            continue
        for record in csv.DictReader(io.StringIO(blob.decode("utf-8", errors="replace"), newline="")):
            try:
                clock = datetime.fromisoformat(str(record.get("timestamp_utc")).replace("Z", "+00:00"))
                value = float(record.get("btc_close"))
            except (TypeError, ValueError):
                continue
            if clock.utcoffset() != timedelta(0) or not first <= clock <= last:
                continue
            if record.get("spot_status") != "PASS" or _vdr_price(value) is None:
                continue
            if clock in closes and closes[clock] != value:
                conflicts.add(clock)
            closes[clock] = value
            rows.append([_vdr_stamp(clock), value])
    for clock in conflicts:
        closes.pop(clock, None)
    return closes, sorted(rows)


def vdr_shadow(repo_root: Path, as_of: Any, knowledge_cutoff: Any, issued_at: Any, ref: str = "HEAD") -> dict[str, Any]:
    """The week's VDR_v1 shadow record: evaluated at ``as_of`` from the tape known at ``knowledge_cutoff``.

    The clocks must be in order: bar window end <= knowledge cutoff <= issue, and the input commit is the last one at
    or before the cutoff, so nothing evaluated can postdate the issue. A missing or naive issue clock, or a cutoff
    after the issue, is UNAVAILABLE (NEXUS on #2496).

    Never raises. Never an official state: the issuer's protection is not read or changed here."""
    week = as_of.isocalendar() if _vdr_valid_as_of(as_of) else None
    clocks = {"bar_window_end_utc": _vdr_stamp(as_of) if _vdr_valid_as_of(as_of) else None,
              "knowledge_cutoff_utc": _vdr_stamp(knowledge_cutoff) if _vdr_aware(knowledge_cutoff) else None,
              "issued_at_utc": _vdr_stamp(issued_at) if _vdr_aware(issued_at) else None,
              "input_commit": None, "input_commit_committed_at_utc": None}

    def finish(record: dict[str, Any]) -> dict[str, Any]:
        return {"contract": VDR_CONTRACT, "mode": VDR_MODE,
                "forecast_week": "%04d-W%02d" % (week[0], week[1]) if week else None,
                **record, "clocks": clocks, "authority": VDR_AUTHORITY}

    if not _vdr_valid_as_of(as_of):
        return finish(_vdr_unavailable(as_of, "AS_OF_INVALID"))
    if not _vdr_aware(knowledge_cutoff):
        return finish(_vdr_unavailable(as_of, "KNOWLEDGE_CUTOFF_INVALID"))
    if knowledge_cutoff < as_of:
        return finish(_vdr_unavailable(as_of, "KNOWLEDGE_CUTOFF_BEFORE_WINDOW_END"))
    if not _vdr_aware(issued_at):
        return finish(_vdr_unavailable(as_of, "ISSUED_AT_INVALID"))
    if knowledge_cutoff > issued_at:
        return finish(_vdr_unavailable(as_of, "KNOWLEDGE_CUTOFF_AFTER_ISSUE"))
    found = vdr_input_commit(repo_root, knowledge_cutoff, ref)
    if found is None:
        return finish(_vdr_unavailable(as_of, "INPUT_COMMIT_UNAVAILABLE"))
    commit, committed = found
    clocks["input_commit"], clocks["input_commit_committed_at_utc"] = commit, _vdr_stamp(committed)
    first, last = as_of - VDR_WINDOW_BARS * VDR_HOUR, as_of - VDR_HOUR
    try:
        closes, rows = vdr_load_btc_closes(repo_root, commit, first, last)
    except Exception as exc:  # the publisher must never fail on a shadow
        return finish(_vdr_unavailable(as_of, "TAPE_UNREADABLE:" + type(exc).__name__))
    try:
        record = vdr_evaluate(closes, as_of)
    except Exception as exc:  # the publisher must never fail on a shadow
        return finish(_vdr_unavailable(as_of, "EVALUATION_FAILED:" + type(exc).__name__))
    record["source"] = {
        "asset": "BTC", "tape": VDR_TAPE_DIR, "input_commit": commit,
        "first_bar_open_utc": _vdr_stamp(first), "last_bar_open_utc": _vdr_stamp(last),
        "hours": VDR_WINDOW_BARS, "rows_read": len(rows),
        "rows_sha256": hashlib.sha256(json.dumps(rows, separators=(",", ":")).encode()).hexdigest(),
    }
    return finish(record)


VDR_SHADOW_ROW = {"file": VDR_SHADOW_FILE, "mode": VDR_MODE, "official_output": False}
VDR_SHADOW_STATUSES = ("EVALUATED", "UNAVAILABLE")
VDR_READBACK_CONTRACT = "CN_RISK_SHADOW_READBACK_v1"
VDR_READBACK_FILES = {
    "pointer": "CYCLE_NAVIGATOR_DELIVERY_POINTER.json",
    "package": "CYCLE_NAVIGATOR_MACHINE_PACKAGE.json",
    "freeze": "CYCLE_NAVIGATOR_FORECAST_FREEZE.json",
    "manifest": "CYCLE_NAVIGATOR_SOURCE_MANIFEST.json",
    "shadow": VDR_SHADOW_FILE,
}


VDR_CLOCK_KEYS = ("bar_window_end_utc", "knowledge_cutoff_utc", "issued_at_utc", "input_commit",
                  "input_commit_committed_at_utc")
VDR_SOURCE_KEYS = ("asset", "tape", "input_commit", "first_bar_open_utc", "last_bar_open_utc", "hours", "rows_read",
                   "rows_sha256")
VDR_INPUT_KEYS = ("btc_close", "btc_max_close_30d", "drawdown_30d_pct", "return_7d_pct", "sigma_168h",
                  "sigma_168h_percentile_90d", "sigma_168h_daily_samples")
_VDR_STAMP_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{6})?Z")


def _vdr_canonical(record: Any) -> bytes:
    """The one byte form of a record. A non-finite number raises ValueError: shadow JSON is strict and finite."""
    return (json.dumps(record, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def _vdr_strict_json(data: bytes) -> Any:
    """JSON with finite numbers only: NaN, Infinity and literals that overflow (1e999) raise ValueError."""
    def finite(text: str) -> float:
        value = float(text)
        if not math.isfinite(value):
            raise ValueError("NON_FINITE_NUMBER")
        return value

    def constant(text: str) -> Any:
        raise ValueError("NON_FINITE_NUMBER")
    return json.loads(data, parse_float=finite, parse_constant=constant)


def _vdr_clock(value: Any) -> datetime | None:
    """A clock exactly as ``_vdr_stamp`` writes it (UTC with Z), parsed; None for anything else."""
    if not isinstance(value, str) or _VDR_STAMP_RE.fullmatch(value) is None:
        return None
    try:
        parsed = datetime.fromisoformat(value[:-1] + "+00:00")
    except ValueError:
        return None
    return parsed if _vdr_stamp(parsed) == value else None


def _vdr_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _vdr_number(value: Any) -> bool:
    return _vdr_int(value) or (isinstance(value, float) and math.isfinite(value))


def _vdr_clocks_typed(clocks: Any) -> bool:
    """Exactly the five clock fields, each None or as this module writes it (a 40-hex commit, UTC Z stamps)."""
    if not isinstance(clocks, dict) or set(clocks) != set(VDR_CLOCK_KEYS):
        return False
    commit = clocks["input_commit"]
    return (all(clocks[key] is None or _vdr_clock(clocks[key]) is not None
                for key in VDR_CLOCK_KEYS if key != "input_commit")
            and (commit is None or (isinstance(commit, str) and re.fullmatch(r"[0-9a-f]{40}", commit) is not None)))


def _vdr_evaluated_complete(record: dict, forecast_week: str) -> bool:
    """An EVALUATED record carries every clock, in order (input commit <= knowledge cutoff <= issue, bar window end
    <= knowledge cutoff), the window of its forecast week, the source bound to its input commit and window, every
    input as a finite number and a VDR_v1 state (NEXUS REQUEST_CHANGES on #2496 86dee3a1)."""
    clocks, source, inputs = record.get("clocks"), record.get("source"), record.get("inputs")
    if not (_vdr_clocks_typed(clocks) and isinstance(source, dict) and isinstance(inputs, dict)):
        return False
    window_end, cutoff, issued, committed = (_vdr_clock(clocks[key]) for key in (
        "bar_window_end_utc", "knowledge_cutoff_utc", "issued_at_utc", "input_commit_committed_at_utc"))
    if (None in (window_end, cutoff, issued, committed) or clocks["input_commit"] is None
            or not _vdr_valid_as_of(window_end) or not (committed <= cutoff <= issued and window_end <= cutoff)):
        return False
    year, week, _ = window_end.isocalendar()
    first, last = window_end - VDR_WINDOW_BARS * VDR_HOUR, window_end - VDR_HOUR
    if (forecast_week != "%04d-W%02d" % (year, week) or record.get("as_of_utc") != clocks["bar_window_end_utc"]
            or record.get("last_bar_open_utc") != _vdr_stamp(last)
            or record.get("pullback_risk_state") not in VDR_STATES or record.get("reason") is not None
            or record.get("rule") != VDR_RULE):
        return False
    rows_sha256 = source.get("rows_sha256")
    if (set(source) != set(VDR_SOURCE_KEYS) or source["asset"] != "BTC" or source["tape"] != VDR_TAPE_DIR
            or source["input_commit"] != clocks["input_commit"]
            or source["first_bar_open_utc"] != _vdr_stamp(first) or source["last_bar_open_utc"] != _vdr_stamp(last)
            or not _vdr_int(source["hours"]) or source["hours"] != VDR_WINDOW_BARS
            or not _vdr_int(source["rows_read"]) or source["rows_read"] < VDR_WINDOW_BARS
            or not isinstance(rows_sha256, str) or re.fullmatch(r"[0-9a-f]{64}", rows_sha256) is None):
        return False
    return (set(inputs) == set(VDR_INPUT_KEYS) and all(_vdr_number(inputs[key]) for key in VDR_INPUT_KEYS)
            and inputs["btc_close"] > 0 and inputs["btc_max_close_30d"] > 0 and inputs["sigma_168h"] >= 0
            and 0 <= inputs["sigma_168h_percentile_90d"] <= 1
            and _vdr_int(inputs["sigma_168h_daily_samples"]) and inputs["sigma_168h_daily_samples"] == VDR_SIGMA_SAMPLES)


def vdr_shadow_valid(data: Any, forecast_week: Any) -> bool:
    """True only for the bytes this module writes for ``forecast_week``: the canonical strict finite JSON of a VDR
    shadow record of that week with typed clocks and no official authority, and either UNAVAILABLE with a reason
    and no state, or EVALUATED and complete (``_vdr_evaluated_complete``). Nothing else is ever bound. The same
    check runs when the shadow is issued (``vdr_shadow_persist``) and at its durable readback."""
    if not isinstance(data, bytes) or not isinstance(forecast_week, str):
        return False
    try:
        record = _vdr_strict_json(data)
        canonical = _vdr_canonical(record)
    except (ValueError, TypeError, RecursionError):
        return False
    if not isinstance(record, dict):
        return False
    authority, status, reason = record.get("authority"), record.get("status"), record.get("reason")
    if not (canonical == data and record.get("contract") == VDR_CONTRACT and record.get("mode") == VDR_MODE
            and record.get("method") == VDR_METHOD and record.get("forecast_week") == forecast_week
            and status in VDR_SHADOW_STATUSES and _vdr_clocks_typed(record.get("clocks"))
            and isinstance(authority, dict) and authority.get("official_output") is False):
        return False
    if status == "UNAVAILABLE":
        return record.get("pullback_risk_state") == "UNAVAILABLE" and isinstance(reason, str) and bool(reason)
    return _vdr_evaluated_complete(record, forecast_week)


def vdr_shadow_persist(path: Path, record: Mapping[str, Any]) -> dict[str, Any]:
    """Write-once persistence of the week's optional shadow file. Returns its source-manifest row. Never raises.

    It runs BEFORE the source manifest is sealed, so the row says what really happened:
    - an existing valid shadow of the week is kept byte for byte and bound (origin EXISTING);
    - an existing path that is not one (bad bytes, another week, a directory or link, unreadable) is neither bound
      nor rewritten: NOT_BOUND with the reason;
    - otherwise the record is written now and bound only when its bytes read back (origin WRITTEN).
    A shadow read or write failure is NOT_BOUND; it never stops or changes the official issue. The row also records
    the run that seals the manifest (``vdr_publication_run``), which binds the publication durably in git."""
    run: dict[str, Any] | None = None

    def not_bound(reason: str) -> dict[str, Any]:
        return {**VDR_SHADOW_ROW, "binding": "NOT_BOUND", "origin": None, "reason": reason, "sha256": None,
                "publication_run": run}

    def bound(data: bytes, origin: str) -> dict[str, Any]:
        return {**VDR_SHADOW_ROW, "binding": "BOUND", "origin": origin, "reason": None,
                "sha256": hashlib.sha256(data).hexdigest(), "publication_run": run}

    try:
        run = vdr_publication_run()
        path = Path(path)
        week = record.get("forecast_week") if isinstance(record, Mapping) else None
        if os.path.lexists(path):
            if path.is_symlink() or not path.is_file():
                return not_bound("EXISTING_SHADOW_NOT_A_FILE")
            try:
                data = path.read_bytes()
            except OSError as exc:
                return not_bound("EXISTING_SHADOW_UNREADABLE:" + type(exc).__name__)
            return bound(data, "EXISTING") if vdr_shadow_valid(data, week) else not_bound("EXISTING_SHADOW_INVALID")
        try:
            data = _vdr_canonical(dict(record))
        except (TypeError, ValueError, RecursionError) as exc:
            return not_bound("SHADOW_RECORD_UNSERIALIZABLE:" + type(exc).__name__)
        if not vdr_shadow_valid(data, week):
            return not_bound("SHADOW_RECORD_INVALID")
        try:
            path.write_bytes(data)
            written = path.read_bytes()
        except OSError as exc:
            return not_bound("SHADOW_WRITE_FAILED:" + type(exc).__name__)
        return bound(data, "WRITTEN") if written == data else not_bound("SHADOW_WRITE_UNVERIFIED")
    except Exception as exc:  # the official issue must never fail on its optional shadow
        return not_bound("SHADOW_PERSISTENCE_FAILED:" + type(exc).__name__)


def vdr_publication_run(environ: Mapping[str, Any] | None = None) -> dict[str, Any] | None:
    """The GitHub Actions run that seals the manifest, from its own environment; None outside Actions or when any
    field is malformed. The start SHA is what the job checked out, never the publication commit."""
    env = os.environ if environ is None else environ
    run_id, attempt, start, ref = (str(env.get(key) or "") for key in
                                   ("GITHUB_RUN_ID", "GITHUB_RUN_ATTEMPT", "GITHUB_SHA", "GITHUB_WORKFLOW_REF"))
    if not (re.fullmatch(r"[1-9][0-9]*", run_id) and re.fullmatch(r"[1-9][0-9]*", attempt)
            and re.fullmatch(r"[0-9a-f]{40}", start) and ref.strip()):
        return None
    return {"run_id": int(run_id), "run_attempt": int(attempt), "start_sha": start, "workflow_ref": ref}


def _vdr_positive_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def _vdr_valid_run(run: Any) -> bool:
    return (isinstance(run, dict) and _vdr_positive_int(run.get("run_id")) and _vdr_positive_int(run.get("run_attempt"))
            and isinstance(run.get("start_sha"), str) and re.fullmatch(r"[0-9a-f]{40}", run["start_sha"]) is not None
            and isinstance(run.get("workflow_ref"), str) and bool(run["workflow_ref"].strip()))


def _vdr_ref_blob(repo_root: Path, commit: str, path: str) -> bytes | None:
    try:
        return _vdr_git(repo_root, "cat-file", "blob", "%s:%s" % (commit, path))
    except (OSError, subprocess.SubprocessError):
        return None


def _vdr_first_parent_touches(repo_root: Path, commit: str, path: str) -> list[str] | None:
    """The first-parent commits of ``commit`` that changed ``path``, oldest first; None when git cannot tell."""
    try:
        out = _vdr_git(repo_root, "--literal-pathspecs", "-c", "log.follow=false", "log", "--first-parent",
                       "--format=%H", commit, "--", path)
    except (OSError, subprocess.SubprocessError):
        return None
    return list(reversed(out.decode().split()))


def _vdr_strict_ancestor(repo_root: Path, older: str, newer: str) -> bool:
    if older == newer:
        return False
    try:
        _vdr_git(repo_root, "merge-base", "--is-ancestor", older, newer)
    except (OSError, subprocess.SubprocessError):
        return False
    return True


def vdr_shadow_readback(repo_root: Path, week_dir: Any, ref: str = "origin/main", *, start_sha: Any = None,
                        head: Any = None, run_id: Any = None, run_attempt: Any = None) -> dict[str, Any]:
    """Independent durable readback of the week's optional shadow, bound to the commit that actually published it.
    The official readback does not cover the shadow and is never read as proof of it. Never raises.

    The publication commit is the single first-parent commit of ``ref`` that introduced the week's source manifest;
    the package, delivery pointer, freeze and sidecar must have been introduced by that same commit and never
    changed since (a later commit fails even when it restores the bytes). Every byte is read at that commit, never
    at the moving ref and never in the work tree; shallow history cannot prove it.

    SHADOW_DURABLE_PASS needs the whole chain there (pointer -> package and freeze, package -> manifest, the
    manifest's BOUND row -> sidecar bytes, a valid shadow record of the target week) and the run the row records:
    its start SHA strictly before the publication commit. In the job, ``head`` (its HEAD after rebase and push),
    ``start_sha``, ``run_id`` and ``run_attempt`` must match too, which rejects the no-diff exit, another run and
    a later replacement. Without them the same proof is re-derivable from git alone. A NOT_BOUND row reads back as
    SHADOW_NOT_BOUND, never as a pass."""
    receipt: dict[str, Any] = {"contract": VDR_READBACK_CONTRACT, "ref": ref, "commit": None, "week_dir": None,
                               "status": "SHADOW_READBACK_FAIL", "reasons": [], "artifacts": {},
                               "publication_commit": None, "publication_committed_at_utc": None,
                               "publication_run": None, "official_output": False,
                               "expected": {"start_sha": start_sha, "head": head, "run_id": run_id,
                                            "run_attempt": run_attempt}}

    def fail(reason: str) -> dict[str, Any]:
        if reason not in receipt["reasons"]:
            receipt["reasons"].append(reason)
        return receipt

    parts = str(week_dir).split("/") if isinstance(week_dir, str) else []
    if not parts or any(part in ("", ".", "..") for part in parts):
        return fail("WEEK_DIR_INVALID")
    receipt["week_dir"] = "/".join(parts)
    if not isinstance(ref, str) or not ref or ref.startswith("-"):
        return fail("REF_UNRESOLVED")
    sha_expected = [value for value in (start_sha, head) if value is not None]
    if (any(not isinstance(value, str) or re.fullmatch(r"[0-9a-f]{40}", value) is None for value in sha_expected)
            or any(value is not None and not _vdr_positive_int(value) for value in (run_id, run_attempt))):
        return fail("RUN_EXPECTATION_INVALID")
    try:
        commit = _vdr_git(repo_root, "rev-parse", "--verify", "--quiet", ref + "^{commit}").decode().strip()
    except (OSError, subprocess.SubprocessError):
        commit = ""
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        return fail("REF_UNRESOLVED")
    receipt["commit"] = commit
    try:
        shallow = _vdr_git(repo_root, "rev-parse", "--is-shallow-repository").decode().strip()
    except (OSError, subprocess.SubprocessError):
        shallow = "unknown"
    if shallow != "false":
        return fail("HISTORY_SHALLOW")
    paths = {key: receipt["week_dir"] + "/" + name for key, name in VDR_READBACK_FILES.items()}
    touches = {key: _vdr_first_parent_touches(repo_root, commit, path) for key, path in paths.items()}
    if not touches["manifest"]:
        return fail("MANIFEST_MISSING_AT_REF")
    publication = touches["manifest"][0]
    receipt["publication_commit"] = publication
    try:
        committed = int(_vdr_git(repo_root, "show", "-s", "--format=%ct", publication).decode().strip())
        receipt["publication_committed_at_utc"] = _vdr_stamp(datetime.fromtimestamp(committed, timezone.utc))
    except (OSError, ValueError, OverflowError, subprocess.SubprocessError):
        return fail("PUBLICATION_COMMIT_UNREADABLE")
    blobs, sha = {}, {}
    for key, path in paths.items():
        blobs[key] = _vdr_ref_blob(repo_root, publication, path)
        sha[key] = hashlib.sha256(blobs[key]).hexdigest() if blobs[key] is not None else None
        receipt["artifacts"][key] = {"path": path, "sha256": sha[key]}
    docs = {}
    for key in ("pointer", "package", "manifest"):
        if blobs[key] is None:
            fail(key.upper() + "_MISSING_AT_PUBLICATION")
            continue
        try:
            docs[key] = json.loads(blobs[key])
        except (ValueError, RecursionError):
            docs[key] = None
        if not isinstance(docs[key], dict):
            fail(key.upper() + "_UNPARSABLE")
    if blobs["freeze"] is None:
        fail("FREEZE_MISSING_AT_PUBLICATION")
    for key in ("manifest", "package", "pointer", "freeze", "shadow"):
        if touches[key] is None:
            return fail("HISTORY_UNREADABLE")
    for key in ("manifest", "package", "pointer", "freeze"):
        found = touches[key]
        if found and found[0] != publication:
            fail(key.upper() + "_NOT_PUBLISHED_WITH_MANIFEST")
        if len(found) > 1:
            fail(key.upper() + "_REPLACED_AFTER_PUBLICATION")
    if receipt["reasons"]:
        return receipt
    if docs["pointer"].get("machine_package_sha256") != sha["package"]:
        fail("PACKAGE_NOT_BOUND_BY_POINTER")
    if docs["pointer"].get("forecast_freeze_sha256") != sha["freeze"]:
        fail("FREEZE_NOT_BOUND_BY_POINTER")
    if docs["package"].get("source_manifest_sha256") != sha["manifest"]:
        fail("MANIFEST_NOT_BOUND_BY_PACKAGE")
    if receipt["reasons"]:
        return receipt
    manifest = docs["manifest"]
    row = manifest.get("risk_shadow")
    if not isinstance(row, dict) or row.get("file") != VDR_SHADOW_FILE:
        return fail("MANIFEST_HAS_NO_SHADOW_ROW")
    if row.get("binding") != "BOUND":
        receipt["status"] = "SHADOW_NOT_BOUND"
        receipt["reasons"].append("NOT_BOUND:%s" % row.get("reason"))
        return receipt
    year, week = manifest.get("target_iso_year"), manifest.get("target_iso_week")
    if isinstance(year, bool) or isinstance(week, bool) or not isinstance(year, int) or not isinstance(week, int):
        return fail("MANIFEST_TARGET_WEEK_INVALID")
    if blobs["shadow"] is None:
        return fail("SHADOW_MISSING_AT_PUBLICATION")
    if row.get("sha256") != sha["shadow"]:
        return fail("SHADOW_BYTES_DIFFER_FROM_MANIFEST")
    found = touches["shadow"]
    if not found or found[0] != publication:
        return fail("SHADOW_NOT_PUBLISHED_WITH_MANIFEST")
    if len(found) > 1:
        return fail("SHADOW_REPLACED_AFTER_PUBLICATION")
    if not vdr_shadow_valid(blobs["shadow"], "%04d-W%02d" % (year, week)):
        return fail("SHADOW_RECORD_INVALID")
    run = row.get("publication_run")
    if not _vdr_valid_run(run):
        return fail("RUN_NOT_RECORDED")
    receipt["publication_run"] = run
    if not _vdr_strict_ancestor(repo_root, run["start_sha"], publication):
        fail("RUN_START_NOT_BEFORE_PUBLICATION")
    for expected, recorded in ((start_sha, run["start_sha"]), (run_id, run["run_id"]),
                               (run_attempt, run["run_attempt"])):
        if expected is not None and expected != recorded:
            fail("WRONG_RUN")
    if head is not None and head != publication:
        fail("NOT_PUBLISHED_BY_THIS_RUN")
    if receipt["reasons"]:
        return receipt
    receipt["status"] = "SHADOW_DURABLE_PASS"
    return receipt


def _vdr_readback_parser():
    """argparse whose usage errors exit 1, so exit 2 always means SHADOW_NOT_BOUND."""
    import argparse

    class Parser(argparse.ArgumentParser):
        def error(self, message):
            self.print_usage()
            print("error: " + message)
            raise SystemExit(1)
    return Parser(description="Optional VDR SHADOW durable readback; never an official gate.")


def vdr_shadow_readback_main(argv: list[str] | None = None) -> int:
    """CLI for the optional shadow readback step: exit 0 only on SHADOW_DURABLE_PASS, 2 on SHADOW_NOT_BOUND, 1 on
    anything else. The workflow step passes the job's HEAD after push and its own run identity; it runs after the
    official readback and never blocks the official issue."""
    ap = _vdr_readback_parser()
    ap.add_argument("--repo-root", type=Path, default=Path("."))
    ap.add_argument("--pointer", default="05_CYCLE_NAVIGATOR/LATEST_CYCLE_NAVIGATOR_POINTER.json",
                    help="repository path of the pointer whose week_dir is read back, read at --ref")
    ap.add_argument("--ref", default="origin/main")
    ap.add_argument("--start-sha", help="GITHUB_SHA of this run")
    ap.add_argument("--head", help="this job's HEAD after its commit, rebase and push")
    ap.add_argument("--run-id", help="GITHUB_RUN_ID of this run")
    ap.add_argument("--run-attempt", help="GITHUB_RUN_ATTEMPT of this run")
    ap.add_argument("--output", type=Path, required=True)
    args = ap.parse_args(argv)

    def number(text: Any) -> Any:
        return int(text) if isinstance(text, str) and re.fullmatch(r"[0-9]+", text) else text
    commit = ""
    if not args.ref.startswith("-"):
        try:
            commit = _vdr_git(args.repo_root, "rev-parse", "--verify", "--quiet",
                              args.ref + "^{commit}").decode().strip()
        except (OSError, subprocess.SubprocessError):
            commit = ""
    reason, week_dir = None, None
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        reason = "REF_UNRESOLVED"
    else:
        pointer = _vdr_ref_blob(args.repo_root, commit, args.pointer)
        if pointer is None:
            reason = "POINTER_MISSING_AT_REF"
        else:
            try:
                week_dir = json.loads(pointer)["week_dir"]
            except (ValueError, TypeError, KeyError, IndexError, RecursionError) as exc:
                reason = "POINTER_UNREADABLE:" + type(exc).__name__
    if reason is None:
        receipt = vdr_shadow_readback(args.repo_root, week_dir, commit, start_sha=args.start_sha, head=args.head,
                                      run_id=number(args.run_id), run_attempt=number(args.run_attempt))
    else:
        receipt = {"contract": VDR_READBACK_CONTRACT, "ref": commit or None, "commit": commit or None,
                   "week_dir": None, "status": "SHADOW_READBACK_FAIL", "artifacts": {}, "official_output": False,
                   "publication_commit": None, "publication_run": None, "reasons": [reason]}
    receipt["requested_ref"] = args.ref
    receipt["pointer"] = args.pointer
    args.output.write_bytes(_vdr_canonical(receipt))
    print(receipt["status"])
    return {"SHADOW_DURABLE_PASS": 0, "SHADOW_NOT_BOUND": 2}.get(receipt["status"], 1)


def build_offline_value(context, baseline, previous, year, week, issue, public_issue,
                        protection_origin=None, as_of=None):
    source = context.get("completed_week_hourly_capture") or {}
    mm = context.get("master_monday_pointer") or {}
    diag = source.get("hourly_gap_diagnostics") or {}
    if (source.get("contract") != "WEEKLY_RAW_CALIBRATION_PACK_v3"
        or source.get("readiness") != "READY"
        or source.get("iso_year") != mm.get("iso_year")
        or source.get("iso_week") != mm.get("iso_week")
        or diag.get("observed_hours") != 168 or diag.get("missing_hour_count") != 0
        or not source.get("source_capture_paths")):
        raise ValueError("CN_OFFLINE_SOURCE_UNQUALIFIED")
    if (baseline.get("status") != "READY" or
        baseline.get("target_iso_year") != year or baseline.get("target_iso_week") != week or
        baseline.get("anchor_contiguous") is not True):
        raise ValueError("CN_OFFLINE_BASELINE_UNQUALIFIED")
    if previous is None or previous.get("contract") != "CYCLE_NAVIGATOR_MACHINE_PACKAGE_v1":
        raise ValueError("CN_OFFLINE_PRIOR_ISSUE_UNAVAILABLE")
    week_id = "%04d-W%02d" % (year, week)
    assets, weekly_ranges = {}, {}
    moves = {}
    for asset in ("BTC", "ETH"):
        completed = source["hourly_sequence"][asset.lower()]["week_range"]
        predicted = baseline["assets"][asset]
        if predicted.get("status") != "READY":
            raise ValueError("CN_OFFLINE_ASSET_BASELINE_UNAVAILABLE:" + asset)
        anchor, opened = float(completed["close"]), float(completed["open"])
        low, high = float(predicted["low"]), float(predicted["high"])
        if (not all(math.isfinite(x) for x in (anchor, opened, low, high))
            or not 0 < low < anchor < high or opened <= 0):
            raise ValueError("CN_OFFLINE_NONFINITE_OR_INCONSISTENT:" + asset)
        weekly_ranges[asset] = (round(low, 2), round(high, 2))
        drift = anchor / opened - 1
        moves[asset] = drift
        scale = min(.017, max(.005, abs(drift)/7))
        seq = DOWN_SEQ if drift < 0 else UP_SEQ
        reason = ("retest, tentative stabilization, renewed test, conditional late recovery"
                  if drift < 0 else
                  "continuation, possible pullback, support test, tentative recovery")
        total_width = high-low
        current = anchor
        closes, intervals = [], []
        for i, factor in enumerate(seq, 1):
            current = max(low + .10*total_width,
                          min(high - .10*total_width, current*(1+scale*factor)))
            half = total_width*(.13+.012*i)
            a, b = round(max(low, current-half),2), round(min(high, current+half),2)
            center = round(current,2)
            if not a < center < b:
                raise ValueError("CN_OFFLINE_DAILY_BOUNDS_INVALID")
            closes.append(dict(day=i,expected_close=center,low=a,high=b))
            intervals.append(dict(day=i,low=a,high=b,
              why="Day %d: %s. Conditional source-week volatility scenario, not a known future outcome." % (i,reason),
              invalidate_if="Source-qualified price breaks the frozen weekly envelope or the conditional sequence fails."))
        assets[asset] = dict(close=closes, range=intervals)
    bearish = moves["BTC"] < 0 or moves["ETH"] < 0
    bias = "LEAN_BEARISH" if bearish else "LEAN_BULLISH"
    week_text = ("Previous BTC/ETH week declined. Conditional early retest, midweek stabilization and possible late recovery."
                 if bearish else
                 "Previous BTC/ETH week rose. Conditional early extension, midweek support test and possible late recovery.")
    week_text += " Prices are pre-outcome deterministic hypotheses with uncalibrated uncertainty, not API model predictions."
    medium = "No verified 2–3-week numeric price path or confirmed broad altcoin rotation; no timing guarantee."
    long = "4–8-week price sequence and established market cycle phase remain UNAVAILABLE."
    freeze = deepcopy(previous["forecast_freeze"])
    freeze.update({
        "btc_range_low": weekly_ranges["BTC"][0],
        "btc_range_high": weekly_ranges["BTC"][1],
        "eth_range_low": weekly_ranges["ETH"][0],
        "eth_range_high": weekly_ranges["ETH"][1],
        "price_quote": {"BTC":"USDT","ETH":"USDT"},
        "forecast_horizon_days":7,
        "daily_price_path": {"contract":"CN_FROZEN_DAILY_PRICE_PATH_v1","forecast_week":week_id,
            **{a:dict(status="PUBLISHED",reason="API-free owner-authorized uncertain scenario; independently verified source gate still required.",points=assets[a]["close"]) for a in assets}},
        "daily_range_plan":{"contract":"CN_FROZEN_DAILY_RANGE_PLAN_v1","forecast_week":week_id,
            **{a:dict(status="PUBLISHED",reason="Day-specific source-week volatility hypothesis.",points=assets[a]["range"]) for a in assets}},
        "ethbtc_condition":"Durable ETH-relative leadership remains unverified; no forced ETH/BTC daily target.",
        "breadth_condition":"Persistent broad altcoin participation not verified by source-week BTC/ETH alone.",
        "structural_calls":[
            "REGIME_RESILIENCE: test whether source-week pressure stabilizes.",
            "LEADERSHIP: require independently observed ETH-relative strength.",
            "ROTATION_TRANSMISSION: do not infer microcap handoffs.",
            "BREADTH_PERSISTENCE: broad altseason remains unconfirmed.",
            "FLOW_QUALITY_FRAGILITY: retained venue spot flow is not market-wide flow."],
    })
    windows = {"day_1_2":(0,2),"day_3_4":(2,4),"day_5_7":(4,7)}
    freeze["intraday_map"] = {}
    for window,(first,stop) in windows.items():
        phrases=[]
        for asset in ("BTC","ETH"):
            daily=assets[asset]["close"][first:stop]
            lo=min(x["low"] for x in daily);hi=max(x["high"] for x in daily)
            phrases.append("%s $%.2f–$%.2f" % (asset,lo,hi))
        freeze["intraday_map"][window]="; ".join(phrases)+". Original daily scenario envelope aggregation, never reverse interpolation."
    dims = [
        "Previous-week price weakness admits another retest, not a guaranteed breakdown.",
        "ETH/BTC leadership is not established by source OHLC alone.",
        "Large, mid and microcap transmission require different independently admitted data.",
        "No verified durable broad participation in this deterministic issue.",
        "Hourly venue taker data are not proof of global buying or distribution.",
    ]
    freeze["market_structure_analysis"]={
        "contract":"CN_PUBLIC_MARKET_STRUCTURE_ANALYSIS_v1","status":"FROZEN_WEEK_AHEAD_ANALYSIS",
        "public_issue_number":public_issue,"forecast_week":week_id,"scoring_authority":False,
        "dimensions":[{"id":k,"label":k.replace("_"," ").title(),"analysis":txt} for k,txt in zip(DIM_IDS,dims)],
        "invariants":["Analysis only, no market structure accuracy claim.","No portfolio action."]}
    freeze["bull_bear_scale"]={
        "contract":"CN_PUBLIC_BULL_BEAR_SCALE_v1","public_issue_number":public_issue,
        "forecast_week":week_id,"semantics":"EVIDENCE_BALANCE_NOT_PROBABILITY",
        "horizons":{h:{"bull":4 if bearish else 6,"bear":6 if bearish else 4,
                       "bias":bias,"summary":week_text if h!="2_3w" else medium}
                    for h in ("1_3d","5_7d","2_3w")},
        "invariants":["Evidence balance not probability.","No independent economic edge."]}
    # Independent actual W45 containment scoring, no false structural grading.
    prior=previous["forecast_freeze"]
    expected=[]
    for k in ("btc_range","eth_range"):
        if prior.get(k+"_low") is not None and prior.get(k+"_high") is not None: expected.append(k)
    if prior.get("ethbtc_condition"): expected.append("ethbtc_condition")
    if prior.get("breadth_condition"): expected.append("breadth_condition")
    expected += ["structural_call_"+str(i) for i,s in enumerate(prior.get("structural_calls") or [],1) if s]
    expected += ["intraday_"+w for w in windows if str((prior.get("intraday_map") or {}).get(w) or "").strip().upper() != "UNAVAILABLE"]
    scored={}
    for k in ("btc_range","eth_range"):
        actual=source["hourly_sequence"][k[:3]]["week_range"]
        lo,hi=prior.get(k+"_low"),prior.get(k+"_high")
        if lo is not None and hi is not None:
            yes=float(lo)<=float(actual["low"]) and float(actual["high"])<=float(hi)
            scored[k]=(yes,"%s actual %.2f–%.2f; prior freeze %.2f–%.2f"%(k,actual["low"],actual["high"],lo,hi))
    rows=[]
    for k in expected:
        t=scored.get(k)
        rows.append(dict(parameter_id=k,status=("SUPPORTED" if t[0] else "CONTRADICTED") if t else "NOT_EVALUABLE",
            score=(100 if t[0] else 0) if t else None,
            evidence=t[1] if t else "Not independently evaluated, no invented scoring."))
    count=sum(x["score"] is not None for x in rows)
    eval_={"score_status":"REPRODUCIBLE",
           "public_continuity_score":sum(x["score"] for x in rows if x["score"] is not None)/count if count else None,
           "price_range_score":100*sum(t[0] for t in scored.values())/len(scored) if scored else None,
           "structural_score":None,"decision_utility_score":None,"parameter_scores":rows,
           "parameter_coverage_pct":round(100*count/len(rows),6) if rows else 0,
           "strengths":["Prior weekly BTC/ETH ranges scored against completed 168h source."],
           "misses":["Unadmitted structure and intraday analysis remain NOT_EVALUABLE rather than fabricated."],
           "method_note":"REPRODUCIBLE partial-range-only completed-week test; excludes non-evaluable parameters, with explicitly limited coverage."}
    decision=deepcopy(previous["decision_projection"])
    decision["next_1_3d"]={"direction":"DOWN" if bearish else "UP","summary":week_text}
    decision["next_5_7d"]={"direction":"MIXED","summary":"Conditional late-week recovery or failure of the retest; no guaranteed turning day."}
    decision["next_2_3w"]={"direction":"NO_EDGE","summary":medium}
    month=decision["next_21_30d"]
    month.update({"direction":"NO_EDGE","btc_direction":"NO_EDGE","eth_direction":"NO_EDGE",
                  "ethbtc_direction":"NO_EDGE","regime_destination":"NO_EDGE","confidence":"UNKNOWN",
                  "action_posture":"WAIT","summary":"No source-qualified month-ahead numeric price forecast.",
                  "expected_path":"Wait for source-qualified breadth and ETH/BTC confirmation.",
                  "falsification":["Independent durable broad expansion.","Independent persistent contraction."]})
    month["scenarios"]=[{"label":k,"weight_pct":w,"thesis":t} for k,w,t in
       [("BASE",50,"No proven edge."),("BULL",25,"Broad recovery confirms."),("BEAR",25,"Contraction persists.")]]
    decision["weeks_4_8"].update({"direction":"UNAVAILABLE","state":"UNCLEAR","warning":"NONE",
                                  "action_posture":"UNAVAILABLE","summary":long,
                                  "through_date":None,"horizon_days":None,"confidence":"UNKNOWN",
                                  "eta":"No supported transition window."})
    decision["protection"].update({"drivers":["Completed-week source price moves and bounded original weekly ranges."],
                                    "eta_window":"UNAVAILABLE","confidence_quality":"LOW",
                                    "invalidation":"Source-bound recovery and durable improved breadth weaken downside concern."})
    # K11 (2026-11-19): this issuer refreshes drivers only; pullback_risk_state, class and public text are carried
    # forward from the prior issue, not re-evaluated. Say so instead of presenting an inherited state as current.
    # CN repair item 1 (risk-clock truth): label-only fields; no band, price, path or forecast number changes.
    decision["protection"].update(_risk_clock(previous, issue, protection_origin, as_of))
    decision["issuer_method"] = METHOD
    lines=["# Cycle Navigator "+week_id,"","Method: "+METHOD,
           "ISSUED after completed source week. Original UTC issue/freeze clock is recorded by the publisher.",
           "Not backdated, not an AI answer, not a known outcome or calibrated investment edge.",
           "",week_text,"",
           "| UTC day | BTC expected close | BTC low/high | ETH expected close | ETH low/high | Sequence |",
           "|---|---:|---:|---:|---:|---|"]
    for i in range(7):
        stamp=date.fromordinal(date.fromisocalendar(year,week,1).toordinal()+i).isoformat()
        b=assets["BTC"]["close"][i];e=assets["ETH"]["close"][i]
        direction="UP" if i and b["expected_close"]>assets["BTC"]["close"][i-1]["expected_close"] else "DOWN/RETEST"
        lines.append("| %s | %.2f | %.2f–%.2f | %.2f | %.2f–%.2f | %s |"%
                    (stamp,b["expected_close"],b["low"],b["high"],e["expected_close"],e["low"],e["high"],direction))
    lines += ["","All price units USDT, independent quote integrity must pass before public daily admission.",
              "Daily uncertainty bands and expected close are separate original day-level hypotheses.",
              "## Day-window summary"] + [k+": "+v for k,v in freeze["intraday_map"].items()]
    lines += ["","## 2–3 weeks",medium,"","## 4–8 weeks",long]
    # CN repair item 2 (CN_PUBLIC_SELF_CALIBRATION_v1): the publisher supplies the scored prior week from
    # W49 on; it is text only and changes no forecast, band, score of record or protection field.
    if "prior_week_self_calibration" in context:
        from scripts.cycle_navigator.weekly_self_calibration import render_prior_week_section
        lines += render_prior_week_section(context["prior_week_self_calibration"])
    return {
        "status":"DEGRADED","status_reason_codes":["CONTINUITY_FALLBACK","COVERAGE_LIMITATION"],
        "issue_number":issue,"previous_issue_number":int(previous["issue_number"]),
        # K10: a deterministic rule, not a model (1-3d DOWN if BTC or ETH fell; 5-7d MIXED; 2-3w NO_EDGE; scaled path).
        "issuer_method":METHOD,
        "market_state":"MIXED_WITH_DOWNSIDE_PRESSURE" if bearish else "MIXED_WITH_UPSIDE_BIAS",
        "evaluation":eval_,
        "base_case_this_week":week_text,"base_case_2_3_weeks":medium,"base_case_4_8_weeks":long,
        "altseason_countdown":[{"phase":p,"window":w} for p,w in [
            ("Source-issued daily BTC/ETH scenario, altseason not confirmed",week_id),
            ("ETH relative leadership requires independent confirmation","2-3 weeks conditional"),
            ("Large and midcap rotation unverified","No valid ETA"),
            ("Microcap rotation unverified","No valid ETA")]],
        "rotation_ladder":[{"segment":k,"status":"UNCONFIRMED"} for k in ("BTC","ETH","LARGE","MID","MICRO")],
        "market_cycle_context":{"current_phase":"UNAVAILABLE",
              "why":"Original price source does not independently establish cycle phase.",
              "next_gate":"Confirm persistent relative strength and broad participation."},
        "forecast_freeze":freeze,"decision_projection":decision,
        "readable_markdown":"\n".join(lines),"x_ready_markdown":"\n".join(lines),
        "uncertainties":["Daily forecasts generated without API; deterministic source-based uncalibrated hypotheses.",
                         "Raw Binance quote attestation and source/PIT admission gates still apply.",
                         "Only selected previous-range rows scored, no invented structural outcomes.",
                         "No automated trading or false market-cycle authority."],
        "public_translations":[
          {"en":week_text,"da":"Afsluttet kildeuge angiver en betinget kurssekvens med risiko for test og mulig rekyl. Ikke en AI-beregnet eller kalibreret prognose."},
          {"en":medium,"da":"Ingen verificeret 2–3-ugers prissti eller bekræftet bred altcoin-rotation."},
          {"en":long,"da":"4–8-ugers prissti og markedsfase er ikke tilgængelige."}]
    }

# Versioned experimental strategic contract; no public promotion authority.
from datetime import timedelta, timezone
import hashlib
import re
from scripts.cycle_navigator.price_input_attestation import OriginalSpotPriceProof, _canonical, _clock

STRATEGIC_METHOD_V2 = 'CN_OWNER_AUTHORIZED_API_FREE_STRATEGIC_v2'
STRATEGIC_TARGET_DAYS = (14, 21, 28, 30)
STRATEGIC_TARGET_QUOTES = {'BTC': 'USDT', 'ETH': 'USDT', 'ETHBTC': 'ETHUSDT/BTCUSDT'}
STRATEGIC_ADMISSION_WINDOW = timedelta(hours=48)
FIELD = 'strategic_forward_path_v2'
CLOCK = 'strategic_target_clock'


def admit_strategic_source(capture, proof, *, generated_unix, target_year, target_week):
    """Validate already-attested completed week at actual freeze, not slot time.
    Only the original publisher may supply the object from attest_completed_week.
    A Python type check is a guard, not a cryptographic proof of caller identity.
    Returns qualified per-asset OHLC or raises on a globally invalid source.
    No model invocation, forecast, publication or trading authority.
    """
    if type(proof) is not OriginalSpotPriceProof or type(generated_unix) is not int:
        raise ValueError('STRATEGIC_TYPED_SOURCE_REQUIRED')
    if type(target_year) is not int or type(target_week) is not int:
        raise ValueError('STRATEGIC_TARGET_WEEK_INVALID')
    end = datetime.combine(date.fromisocalendar(target_year,target_week,1),datetime.min.time(),timezone.utc)
    prior = (end-timedelta(days=7)).isocalendar()
    issue = datetime.fromtimestamp(generated_unix,timezone.utc)
    if not end <= issue <= end+STRATEGIC_ADMISSION_WINDOW or not end <= _clock(proof.attested_at_utc) <= issue:
        raise ValueError('STRATEGIC_SOURCE_CLOCK_INVALID')
    if proof.completed_week != f'{prior.year:04d}-W{prior.week:02d}' or not isinstance(capture,dict) or (capture.get('iso_year'),capture.get('iso_week')) != (prior.year,prior.week):
        raise ValueError('STRATEGIC_SOURCE_WEEK_MISMATCH')
    if hashlib.sha256(_canonical(capture)).hexdigest() != proof.completed_capture_sha256:
        raise ValueError('STRATEGIC_CAPTURE_HASH_MISMATCH')
    if not isinstance(proof.weekly_ohlc_sha256,str) or not re.fullmatch(r'[0-9a-f]{64}',proof.weekly_ohlc_sha256) or not proof.source_run_ids or any(type(i) is not int or i<=0 for i in proof.source_run_ids):
        raise ValueError('STRATEGIC_PROOF_IDENTITY_INVALID')
    diag = capture.get('hourly_gap_diagnostics') or {}
    if capture.get('contract') != 'WEEKLY_RAW_CALIBRATION_PACK_v3' or capture.get('readiness') != 'READY' or diag.get('observed_hours') != 168 or diag.get('missing_hour_count') != 0 or not capture.get('source_capture_paths'):
        raise ValueError('STRATEGIC_SOURCE_INCOMPLETE')
    assets = {}
    for asset in ('BTC','ETH'):
        if proof.quote_for(asset) != 'USDT':
            continue
        raw = ((capture.get('hourly_sequence') or {}).get(asset.lower()) or {}).get('week_range') or {}
        vals = [raw.get(k) for k in ('open','high','low','close')]
        if any(isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) or v<=0 for v in vals):
            continue
        o,h,l,c = vals
        if not l<=min(o,c)<=max(o,c)<=h:
            continue
        assets[asset] = {'quote':'USDT','open':o,'high':h,'low':l,'close':c}
    return {'assets':assets,'source_reference_at_utc':end.isoformat().replace('+00:00','Z'),
            'source_proof':proof.public_summary(),'generated_unix':generated_unix}


def build_strategic_target_clock(generated_unix, machine_issue_number):
    """Store once inside the ORIGINAL freeze before package/manifest serialization.
    Caller must use the publisher's actual generated_unix, never the slot or anchor clock.
    """
    if any(type(x) is not int or x<=0 for x in (generated_unix,machine_issue_number)):
        raise ValueError('STRATEGIC_CLOCK_IDENTITY_INVALID')
    origin = ((generated_unix+3599)//3600)*3600
    return {'contract':'CN_STRATEGIC_TARGET_CLOCK_v2','machine_issue_number':machine_issue_number,
            'generated_unix':generated_unix,'origin_unix':origin,
            'target_unix':{str(d):origin+d*86400 for d in STRATEGIC_TARGET_DAYS}}

from math import log, exp, sqrt, isfinite


def _direction(base, ref):
    return 'UP' if base > ref else 'DOWN' if base < ref else 'SIDEWAYS'


def _asset_path(o):
    ref = o['close']
    center = (log(o['high']) + log(o['low'])) / 2
    width = (log(o['high']) - log(o['low'])) / 2
    result = []
    for d in range(1, 31):
        base_log = log(ref) + (center-log(ref)) * (1-2**(-d/14))
        base = exp(base_log) if o['low'] != o['high'] else ref
        sensitivity = width*sqrt(d/7)
        bull, bear = exp(base_log+sensitivity), exp(base_log-sensitivity)
        if o['low'] == o['high']:
            bull = bear = ref
        result.append({'day':d,'base':base,'bull':bull,'bear':bear})
    return ref, result, _direction(ref,o['open'])


def _cross(btc,eth):
    return eth[0]/btc[0], [dict(day=b['day'],base=e['base']/b['base'],bull=e['bull']/b['bear'],bear=e['bear']/b['bull']) for b,e in zip(btc[1],eth[1])], None


def finalize_strategic(value, capture, proof, *, generated_unix, target_year, target_week):
    """Original publisher calls once AFTER quarantine and BEFORE serialization.
    Separate versioned numeric lane; existing legacy checkpoint directions unchanged.
    No numeric path when source admission fails, even after prior v2 issue.
    """
    out = deepcopy(value)
    freeze, projection = out['forecast_freeze'],out['decision_projection']
    if out.get('issuer_method') != METHOD or projection.get('issuer_method') != METHOD:
        raise ValueError('STRATEGIC_LEGACY_ISSUER_METHOD_MISMATCH')
    for obj in (freeze,projection):
        obj.pop(FIELD,None)
        obj.pop(CLOCK,None)
    clock = build_strategic_target_clock(generated_unix,out['issue_number'])
    source = None
    admission_reason = None
    try:
        source = admit_strategic_source(capture,proof,generated_unix=generated_unix,target_year=target_year,target_week=target_week)
    except (ValueError,TypeError,RuntimeError,OverflowError,OSError) as exc:
        code = str(exc)
        admission_reason = code if re.fullmatch(r"STRATEGIC_[A-Z_]+", code) else "STRATEGIC_SOURCE_UNQUALIFIED"
    paths = {}
    if source:
        for a,o in source['assets'].items():
            try:
                paths[a] = _asset_path(o)
            except (ValueError,OverflowError,ZeroDivisionError):
                pass
        if 'BTC' in paths and 'ETH' in paths:
            try:
                paths['ETHBTC'] = _cross(paths['BTC'],paths['ETH'])
            except (ValueError,OverflowError,ZeroDivisionError):
                pass
    assets = {}
    for a,quote in STRATEGIC_TARGET_QUOTES.items():
        result = paths.get(a)
        valid = result is not None and isfinite(result[0]) and result[0]>0 and len(result[1])==30 and all(all(isfinite(p[k]) and p[k]>0 for k in ('base','bull','bear')) and p['bear']<=p['base']<=p['bull'] for p in result[1])
        if not valid:
            assets[a] = {'status':'UNAVAILABLE','quote':quote,'targets':{str(d):{'status':'UNAVAILABLE','target_unix':clock['target_unix'][str(d)]} for d in STRATEGIC_TARGET_DAYS},'path':[]}
            continue
        ref, points, momentum = result
        points = [{**p,'target_unix':clock['origin_unix']+p['day']*86400} for p in points]
        assets[a] = {'status':'EXPERIMENTAL','quote':quote,'source_reference':ref,'source_reference_at_utc':source['source_reference_at_utc'],'path':points,'targets':{str(d):{**points[d-1],'status':'EXPERIMENTAL','direction':_direction(points[d-1]['base'],ref),'flat_baseline':ref,'prior_week_momentum_direction':momentum} for d in STRATEGIC_TARGET_DAYS}}
    payload = {'contract':'CN_STRATEGIC_FORWARD_PATH_v2','method':STRATEGIC_METHOD_V2,'status':'EXPERIMENTAL' if any(a['status']=='EXPERIMENTAL' for a in assets.values()) else 'UNAVAILABLE','source_proof':source['source_proof'] if source else None,'semantics':'TERMINAL_SENSITIVITY_NOT_CALIBRATED_INTERVAL_OR_INTRAPERIOD_EXTREMA','reference_semantics':'PREVIOUS_COMPLETED_WEEK_CLOSE_NOT_ISSUE_PRICE','authority':{'portfolio_execution':False,'edge_validated':False,'scientific_promotion':False},'assets':assets}
    if payload["status"] == "UNAVAILABLE":
        payload["admission_reason"] = admission_reason or "STRATEGIC_NO_VALID_ASSET_PATH"
    freeze[CLOCK]=clock
    freeze[FIELD]=payload
    # Keep the legacy 21–30d/4–8w fields and scorer contract distinct. Never
    # score a 28d terminal forecast on a legacy 7/14/21/30 checkpoint.
    projection[FIELD]={'contract':payload['contract'],'status':payload['status'],'targets':{a:r['targets'] for a,r in assets.items()},'source':'forecast_freeze.'+FIELD}
    # The outer weekly issuer still owns unchanged v1 seven-day and constant
    # legacy NO_EDGE calls. Version only the additive strategic payload; changing
    # the outer method would relabel legacy abstentions and risk lineage.
    # No public 28d direction or alternate public forecast before the original
    # authority owner explicitly admits it. Preserve both public texts exactly.
    return out


def propose_neutral_14d(rows, source_proof, *, expected_binding, generated_unix, machine_issue_number):
    """Pure candidate; caller must independently verify original source receipt.
    expected_binding is independently authenticated by the original owner:
    exact native run/attempt, committed snapshot, original receipt bytes, and
    normalized tape bytes. An input proof cannot establish its own authority.
    Caller must verify every original row hash/known-by clock against that
    snapshot before invoking. This helper is unwired and cannot publish.
    No publication, calibrated probability, directional edge or action authority.
    """
    from statistics import stdev
    try:
        if (type(generated_unix) is not int or generated_unix <= 0
                or type(machine_issue_number) is not int or machine_issue_number <= 0):
            raise ValueError('CLOCK_IDENTITY_INVALID')
        clock = build_strategic_target_clock(generated_unix, machine_issue_number)
        for stamp in (generated_unix, clock['origin_unix'], clock['target_unix']['14']):
            datetime.fromtimestamp(stamp, timezone.utc)
    except (ValueError,TypeError,OverflowError,OSError):
        return {'contract':'CN_ORIGINAL_14D_CANDIDATE_v1', 'authority':'CANDIDATE_ONLY_NO_RELEASE',
                'status':'UNAVAILABLE', 'method':'NC_VOL50_14D_V1', 'reason':'CLOCK_IDENTITY_INVALID', 'assets':{}}
    result = {
        'contract': 'CN_ORIGINAL_14D_CANDIDATE_v1',
        'authority': 'CANDIDATE_ONLY_NO_RELEASE',
        'status': 'UNAVAILABLE', 'method': 'NC_VOL50_14D_V1',
        'semantics': 'NEUTRAL_TERMINAL_SENSITIVITY_NOT_CALIBRATED_INTERVAL',
        'machine_issue_number': clock['machine_issue_number'],
        'generated_unix': clock['generated_unix'],
        'origin_unix': clock['origin_unix'],
        'target_unix': clock['target_unix']['14'],
        'horizon_days': 14, 'source_proof': None, 'assets': {},
    }
    def refuse(reason):
        return {**result, 'reason': reason}
    cut = generated_unix * 1000
    hour = 3600000
    end = cut // hour * hour
    keys = {'contract', 'tape_sha256', 'original_receipt_sha256', 'cut_unix_ms',
            'snapshot_sha', 'run_id', 'run_attempt', 'snapshot_known_ms'}
    rowkeys = {'symbol', 'venue', 'quote', 'open_ms', 'close_ms', 'known_ms', 'close', 'original_row_sha256'}
    def digest_ok(x):
        return isinstance(x, str) and re.fullmatch(r'[0-9a-f]{64}', x) is not None
    if type(source_proof) is not dict or set(source_proof) != keys:
        return refuse('SOURCE_PROOF_SHAPE')
    if (source_proof['contract'] != 'CN_NC_VOL50_PIT_INPUT_RECEIPT_v1'
            or type(source_proof['cut_unix_ms']) is not int or source_proof['cut_unix_ms'] != cut
            or not digest_ok(source_proof['tape_sha256'])
            or not digest_ok(source_proof['original_receipt_sha256'])
            or not isinstance(source_proof['snapshot_sha'], str)
            or re.fullmatch(r'[0-9a-f]{40}', source_proof['snapshot_sha']) is None
            or any(type(source_proof[k]) is not int or source_proof[k] <= 0
                   for k in ('run_id','run_attempt','snapshot_known_ms'))
            or source_proof['snapshot_known_ms'] > cut):
        return refuse('SOURCE_PROOF_INVALID')
    if type(expected_binding) is not dict or set(expected_binding) != keys - {'contract','cut_unix_ms'}:
        return refuse('SOURCE_BINDING_REQUIRED')
    if any(type(expected_binding[k]) is not type(source_proof[k]) or expected_binding[k] != source_proof[k]
           for k in expected_binding):
        return refuse('SOURCE_BINDING_MISMATCH')
    if type(rows) is not list or len(rows) != 2 * 673:
        return refuse('SOURCE_GRID_INCOMPLETE')
    try:
        if hashlib.sha256(_canonical(rows)).hexdigest() != source_proof['tape_sha256']:
            return refuse('SOURCE_BYTES_UNBOUND')
        by_symbol = {'BTCUSDT': {}, 'ETHUSDT': {}}
        for row in rows:
            if type(row) is not dict or set(row) != rowkeys:
                return refuse('SOURCE_ROW_SHAPE')
            symbol = row['symbol']
            if (symbol not in by_symbol or row['venue'] != 'BINANCE_SPOT'
                    or row['quote'] != 'USDT' or not digest_ok(row['original_row_sha256'])):
                return refuse('SOURCE_IDENTITY_INVALID')
            opened, closed, known, price = (row[k] for k in ('open_ms','close_ms','known_ms','close'))
            if (any(type(x) is not int for x in (opened,closed,known))
                    or closed != opened + hour - 1 or opened % hour
                    or not closed < known <= source_proof['snapshot_known_ms'] <= cut or closed >= end):
                return refuse('SOURCE_CLOCK_INVALID')
            if type(price) not in (int,float) or not isfinite(price) or price <= 0:
                return refuse('SOURCE_PRICE_INVALID')
            if opened in by_symbol[symbol]:
                return refuse('SOURCE_GRID_DUPLICATE')
            by_symbol[symbol][opened] = row
        grid = list(range(end - 673 * hour, end, hour))
        assets = {}
        for symbol, values in by_symbol.items():
            if sorted(values) != grid:
                return refuse('SOURCE_GRID_INCOMPLETE')
            points = [values[t] for t in grid]
            log_prices = [log(row['close']) for row in points]
            returns = [b-a for a,b in zip(log_prices,log_prices[1:])]
            sigma = stdev(returns)
            p0 = points[-1]['close']
            width = 0.674490 * sigma * sqrt(336)
            if not isfinite(sigma) or sigma < 0 or not isfinite(width) or width < 0:
                return refuse('SOURCE_BAND_INVALID')
            low, high = p0 * exp(-width), p0 * exp(width)
            if not all(isfinite(x) and x > 0 for x in (p0,low,high)) or not low <= p0 <= high:
                return refuse('SOURCE_BAND_INVALID')
            assets[symbol.removesuffix('USDT')] = {
                'quote': 'USDT', 'venue': 'BINANCE_SPOT', 'reference': p0,
                'reference_close_ms': points[-1]['close_ms'],
                'reference_known_ms': points[-1]['known_ms'],
                'reference_to_target_ms': clock['target_unix']['14'] * 1000 - points[-1]['close_ms'],
                'reference_row_sha256': points[-1]['original_row_sha256'],
                'return_count': len(returns), 'hourly_sample_sigma': sigma,
                'base': p0, 'lower_sensitivity': low, 'upper_sensitivity': high,
            }
    except (ValueError,TypeError,KeyError,OverflowError,ZeroDivisionError):
        return refuse('SOURCE_NUMERIC_OR_SHAPE_INVALID')
    return {**result, 'status': 'SOURCE_BOUND_CANDIDATE', 'source_proof': dict(source_proof), 'assets': assets}


# Detached proposed original-issuer readback, not a publisher or proof issuer.
_NEUTRAL14_ORIGINAL_FILES={
    "package":"CYCLE_NAVIGATOR_MACHINE_PACKAGE.json",
    "freeze":"CYCLE_NAVIGATOR_FORECAST_FREEZE.json",
    "manifest":"CYCLE_NAVIGATOR_SOURCE_MANIFEST.json",
    "pointer":"CYCLE_NAVIGATOR_DELIVERY_POINTER.json",
    "series":"CYCLE_NAVIGATOR_PUBLIC_SERIES_BINDING.json",
    "site":"CYCLE_NAVIGATOR_SITE_PUBLIC_FREEZE_RECEIPT.json",
}
def _neutral14_original_binding_check(artifacts, week_dir, source_observation):
    """Pure check of ORIGINAL bytes at first-main; never constructs issuer proof.
    source_observation must come from the independent authenticated native
    source reader BEFORE sealing. The original owner is the trust boundary.
    No replay proof or renamed historical aggregate is an original receipt.
    """
    def require(ok, reason):
        if not ok: raise ValueError(reason)
    match=re.fullmatch(r"05_CYCLE_NAVIGATOR/weekly/(\d{4})/W(\d{2})",week_dir)
    require(match is not None,"NEUTRAL14_WEEK_PATH")
    year,week=map(int,match.groups())
    date.fromisocalendar(year,week,1)
    require(type(artifacts) is dict and set(artifacts)==set(_NEUTRAL14_ORIGINAL_FILES)
            and all(isinstance(v,bytes) for v in artifacts.values()),"NEUTRAL14_ORIGINAL_BYTE_SET")
    def unique_object(pairs):
        out={}
        for k,v in pairs:
            if k in out: raise ValueError("NEUTRAL14_ORIGINAL_DUPLICATE_KEY")
            out[k]=v
        return out
    def reject_constant(_): raise ValueError("NEUTRAL14_ORIGINAL_NONFINITE_JSON")
    docs={k:json.loads(v,object_pairs_hook=unique_object,parse_constant=reject_constant) for k,v in artifacts.items()}
    require(all(type(v) is dict for v in docs.values()),"NEUTRAL14_ORIGINAL_DOC_SHAPE")
    p,f,m,t,b,r=map(docs.__getitem__,("package","freeze","manifest","pointer","series","site"))
    sha={k:hashlib.sha256(v).hexdigest() for k,v in artifacts.items()}
    require(p.get("contract")=="CYCLE_NAVIGATOR_MACHINE_PACKAGE_v1"
            and m.get("contract")=="CYCLE_NAVIGATOR_SOURCE_MANIFEST_v1"
            and t.get("contract")=="CYCLE_NAVIGATOR_DELIVERY_POINTER_v1"
            and b.get("contract")=="CN_PUBLIC_SERIES_BINDING_v1"
            and r.get("contract")=="CN_SITE_PUBLIC_FREEZE_RECEIPT_v1","NEUTRAL14_ORIGINAL_CONTRACT")
    require(t.get("machine_package_sha256")==sha["package"] and t.get("forecast_freeze_sha256")==sha["freeze"]
            and p.get("source_manifest_sha256")==sha["manifest"] and _canonical(p.get("forecast_freeze"))==_canonical(f)
            and r.get("source_forecast_freeze_sha256")==sha["freeze"] and r.get("source_manifest_sha256")==sha["manifest"],"NEUTRAL14_ORIGINAL_HASH_BINDING")
    issue,public,generated=p.get("issue_number"),p.get("public_issue_number"),p.get("generated_unix")
    require(all(type(x) is int and x>0 for x in (issue,public,generated))
            and all(x==issue and type(x) is int for x in (m.get("issue_number"),t.get("issue_number"),b.get("machine_issue_number"),r.get("machine_issue_number")))
            and all(x==public and type(x) is int for x in (m.get("public_issue_number"),t.get("public_issue_number"),b.get("public_issue_number"),r.get("public_issue_number")))
            and r.get("frozen_unix")==generated and type(r.get("frozen_unix")) is int,"NEUTRAL14_ORIGINAL_ISSUE_CLOCK")
    fw=f"{year:04d}-W{week:02d}"
    require(t.get("week_dir")==week_dir and all(type(x) is int for x in (t.get("iso_year"),t.get("iso_week"),m.get("target_iso_year"),m.get("target_iso_week")))
            and (t.get("iso_year"),t.get("iso_week"))==(year,week)
            and (m.get("target_iso_year"),m.get("target_iso_week"))==(year,week)
            and b.get("forecast_week")==r.get("forecast_week")==fw
            and r.get("source_forecast_freeze_path")==week_dir+"/"+_NEUTRAL14_ORIGINAL_FILES["freeze"]
            and r.get("source_binding_path")==week_dir+"/"+_NEUTRAL14_ORIGINAL_FILES["series"]
            and b.get("site_publication_receipt")==week_dir+"/"+_NEUTRAL14_ORIGINAL_FILES["site"],"NEUTRAL14_ORIGINAL_WEEK_PATH")
    require(r.get("status")=="SITE_FROZEN_SOURCE_OF_RECORD"
            and r.get("identity_basis")=="SITE_FROZEN_PUBLIC_SERIES_BINDING"
            and b.get("site_publication_status")=="SITE_FROZEN_SOURCE_OF_RECORD","NEUTRAL14_ORIGINAL_SITE_RECEIPT")
    # New block, absent in W52: never manufacture by extrapolating seven days.
    candidate=f.get("neutral_forward_path_14d")
    manifest_row=m.get("neutral_forward_path_14d")
    require(type(candidate) is dict and type(manifest_row) is dict,"NEUTRAL14_NOT_IN_ORIGINAL_FREEZE")
    clock=build_strategic_target_clock(generated,issue)
    require(candidate.get("contract")=="CN_ORIGINAL_14D_CANDIDATE_v1"
            and candidate.get("authority")=="CANDIDATE_ONLY_NO_RELEASE"
            and candidate.get("status")=="SOURCE_BOUND_CANDIDATE"
            and candidate.get("method")=="NC_VOL50_14D_V1" and all(type(candidate.get(k)) is int for k in ("horizon_days","machine_issue_number","generated_unix","origin_unix","target_unix")) and candidate.get("horizon_days")==14
            and candidate.get("machine_issue_number")==issue and candidate.get("generated_unix")==generated
            and candidate.get("origin_unix")==clock["origin_unix"] and candidate.get("target_unix")==clock["target_unix"]["14"]
            and set(candidate.get("assets",{}))=={"BTC","ETH"},"NEUTRAL14_CANDIDATE_IDENTITY")
    # Exact same native source hashes used during original owner pre-seal stage;
    # reject replay-only even when other fields were copied to a new wrapper.
    require(type(source_observation) is dict and source_observation.get("contract")=="CN_NEUTRAL14_NATIVE_ORIGINAL_PREFLIGHT_v1"
            and source_observation.get("source_class")=="NEUTRAL14_DURABLE_NATIVE_SOURCE_v1"
            and type(source_observation.get("machine_issue_number")) is int and source_observation.get("machine_issue_number")==issue
            and type(source_observation.get("generated_unix")) is int and source_observation.get("generated_unix")==generated,"NEUTRAL14_NATIVE_ORIGINAL_PREFLIGHT_MISSING")
    observed=source_observation.get("source_proof")
    require(type(observed) is dict and observed.get("contract")=="CN_NC_VOL50_PIT_INPUT_RECEIPT_v1"
            and type(observed.get("cut_unix_ms")) is int and observed.get("cut_unix_ms")==generated*1000
            and type(observed.get("snapshot_known_ms")) is int and 0<observed["snapshot_known_ms"]<=generated*1000
            and _canonical(candidate.get("source_proof"))==_canonical(observed),"NEUTRAL14_NATIVE_SOURCE_BINDING")
    expected_binding=source_observation.get("expected_binding")
    proposed=propose_neutral_14d(source_observation.get("rows"),observed,expected_binding=expected_binding,
                                 generated_unix=generated,machine_issue_number=issue)
    require(proposed.get("status")=="SOURCE_BOUND_CANDIDATE" and _canonical(proposed)==_canonical(candidate),"NEUTRAL14_ORIGINAL_CANDIDATE_RECOMPUTE")
    # Hash only provenance metadata, never raw tape market values in the manifest.
    provenance={k:v for k,v in source_observation.items() if k!="rows"}
    require(manifest_row.get("source_class")==source_observation["source_class"]
            and manifest_row.get("payload_sha256")==hashlib.sha256(_canonical(candidate)).hexdigest()
            and manifest_row.get("source_preflight_sha256")==hashlib.sha256(_canonical(provenance)).hexdigest(),
            "NEUTRAL14_ORIGINAL_MANIFEST_SOURCE_BINDING")
    return {"status":"ORIGINAL_BYTES_AND_SOURCE_BOUND_NOT_RELEASED","machine_issue_number":issue,
            "public_issue_number":public,"generated_unix":generated,"origin_unix":clock["origin_unix"],
            "target_unix":clock["target_unix"]["14"],"original_artifact_sha256":sha,
            "source_preflight_sha256":manifest_row["source_preflight_sha256"]}

def neutral14_original_first_main_readback(repo_root, week_dir, source_observation, *, expected_native_main_sha, ref="origin/main"):
    """Read-only reuse of existing first-parent native Git proof. UNWIRED.
    An authenticated native source reader is still mandatory. The caller must
    independently read the authorized GitHub main SHA, not accept a submitted
    SHA or derive it from this local checkout. This helper cannot authenticate
    that caller, manufacture an original receipt, or publish anything.
    """
    try:
        if not isinstance(week_dir,str) or not re.fullmatch(r"05_CYCLE_NAVIGATOR/weekly/\d{4}/W\d{2}",week_dir):
            raise ValueError("NEUTRAL14_WEEK_PATH")
        if ref!="origin/main" or not isinstance(expected_native_main_sha,str) or not re.fullmatch(r"[a-f0-9]{40}",expected_native_main_sha):
            raise ValueError("NEUTRAL14_NATIVE_MAIN_REQUIRED")
        commit=_vdr_git(repo_root,"rev-parse","--verify","--quiet","refs/remotes/origin/main^{commit}").decode().strip()
        if commit!=expected_native_main_sha:raise ValueError("NEUTRAL14_NATIVE_MAIN_MISMATCH")
        if not re.fullmatch(r"[a-f0-9]{40}",commit) or _vdr_git(repo_root,"rev-parse","--is-shallow-repository").decode().strip()!="false":
            raise ValueError("NEUTRAL14_HISTORY_UNPROVEN")
        paths={k:week_dir+"/"+name for k,name in _NEUTRAL14_ORIGINAL_FILES.items()}
        touches={k:_vdr_first_parent_touches(repo_root,commit,path) for k,path in paths.items()}
        if any(not isinstance(v,list) or len(v)!=1 for v in touches.values()) or len({v[0] for v in touches.values()})!=1:
            raise ValueError("NEUTRAL14_ORIGINAL_FIRST_MAIN_OR_REWRITE_UNPROVEN")
        original=touches["manifest"][0]
        if not isinstance(original,str) or not re.fullmatch(r"[a-f0-9]{40}",original):raise ValueError("NEUTRAL14_ORIGINAL_COMMIT_INVALID")
        _vdr_git(repo_root,"merge-base","--is-ancestor",original,commit)
        artifacts={k:_vdr_ref_blob(repo_root,original,path) for k,path in paths.items()}
        result=_neutral14_original_binding_check(artifacts,week_dir,source_observation)
        committed=int(_vdr_git(repo_root,"show","-s","--format=%ct",original).decode().strip())
        if committed<result["generated_unix"]:raise ValueError("NEUTRAL14_ORIGINAL_COMMIT_PRECEDES_GENERATION")
        return {**result,"first_main_commit":original,"observed_ref_commit":commit,
                "original_commit_clock_unix":committed,"clock_class":"MAIN_COMMITTER_CLOCK_NOT_HTTP_DELIVERY"}
    except (ValueError,TypeError,KeyError,AttributeError,OSError,subprocess.SubprocessError,OverflowError,RecursionError) as exc:
        reason=str(exc)
        return {"status":"UNAVAILABLE","reason":reason if re.fullmatch(r"NEUTRAL14_[A-Z_]+",reason) else "NEUTRAL14_ORIGINAL_READBACK_UNPROVEN"}


if __name__ == "__main__":
    raise SystemExit(vdr_shadow_readback_main())

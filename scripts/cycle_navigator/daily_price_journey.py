"""Presentation contracts for prospective daily paths and the carried protection-state origin; no scoring/action authority."""
from __future__ import annotations

import hashlib
import json
import math
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Mapping


CONTRACT = "CN_FROZEN_DAILY_PRICE_PATH_v1"
COPY_CONTRACT = "CN_PUBLIC_PROTECTION_COPY_v1"


def daily_path_schema() -> dict[str, Any]:
    point = {"type": "object", "additionalProperties": False,
             "required": ["day", "expected_close", "low", "high"], "properties": {
                 "day": {"type": "integer", "minimum": 1, "maximum": 7},
                 **{k: {"type": "number", "exclusiveMinimum": 0} for k in ("expected_close", "low", "high")}}}
    asset = {"type": "object", "additionalProperties": False,
             "required": ["status", "reason", "points"], "properties": {
                 "status": {"type": "string", "enum": ["PUBLISHED", "UNAVAILABLE"]},
                 "reason": {"type": "string"},
                 "points": {"type": "array", "maxItems": 7, "items": point}}}
    return {"type": "object", "additionalProperties": False,
            "required": ["contract", "forecast_week", "BTC", "ETH"], "properties": {
                "contract": {"type": "string", "const": CONTRACT},
                "forecast_week": {"type": "string"}, "BTC": asset, "ETH": asset}}


def validate_daily_path(value: Any, freeze: Mapping[str, Any], year: int, week: int) -> dict[str, Any] | None:
    if value is None:  # Immutable legacy archives remain compatible.
        return None
    if not isinstance(value, dict) or value.get("contract") != CONTRACT or value.get("forecast_week") != f"{year:04d}-W{week:02d}":
        raise ValueError("daily_path_identity_invalid")
    monday = date.fromisocalendar(year, week, 1)
    for asset in ("BTC", "ETH"):
        item = value.get(asset)
        if not isinstance(item, dict) or item.get("status") not in {"PUBLISHED", "UNAVAILABLE"}:
            raise ValueError("daily_path_asset_invalid")
        points = item.get("points")
        if item["status"] == "UNAVAILABLE":
            if points != [] or not str(item.get("reason") or "").strip():
                raise ValueError("daily_path_unavailable_invalid")
            continue
        if not isinstance(points, list) or len(points) != 7:
            raise ValueError("daily_path_seven_days_required")
        lo, hi = freeze.get(asset.lower() + "_range_low"), freeze.get(asset.lower() + "_range_high")
        if not all(isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) and x > 0 for x in (lo, hi)) or lo >= hi:
            raise ValueError("daily_path_weekly_bounds_required")
        for day, point in enumerate(points, 1):
            if not isinstance(point, dict) or point.get("day") != day:
                raise ValueError("daily_path_order_invalid")
            values = [point.get(k) for k in ("low", "expected_close", "high")]
            if not all(isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) for x in values) or not lo <= values[0] <= values[1] <= values[2] <= hi or values[0] == values[2]:
                raise ValueError("daily_path_price_bounds_invalid")
    return value


def daily_path_issue_summary(value: Any, freeze: Mapping[str, Any], year: int, week: int) -> dict[str, Any]:
    """Value-free coverage readback for an ORIGINAL weekly analytical issue.

    Only the already validated frozen CN path may enter this summary.  This
    does NOT synthesize prices, add action permission or claim forecast edge.
    """
    validated = validate_daily_path(value, freeze, year, week)
    assets: dict[str, dict[str, Any]] = {}
    for asset in ("BTC", "ETH"):
        item = (validated or {}).get(asset) if isinstance(validated, dict) else None
        issued = isinstance(item, dict) and item.get("status") == "PUBLISHED"
        assets[asset] = {
            "status": "PUBLISHED" if issued else "UNAVAILABLE",
            "point_count": 7 if issued else 0,
        }
    published = sum(row["status"] == "PUBLISHED" for row in assets.values())
    return {
        "contract": "CN_DAILY_PATH_ISSUANCE_READBACK_v1",
        "forecast_week": f"{year:04d}-W{week:02d}",
        "source": "EXISTING_WEEKLY_CYCLE_NAVIGATOR_SYNTHESIS",
        "status": "PUBLISHED_BOTH" if published == 2 else "PARTIAL" if published else "UNAVAILABLE",
        "assets": assets,
        "prospective_price_model_authority": False,
        "scoring_authority": False,
        "portfolio_execution": False,
    }



def daily_product_acceptance(freeze: Mapping[str, Any], year: int, week: int,
                             issued_at: datetime) -> dict[str, Any]:
    """Separate PRODUCT completeness from scientific honesty and source validity.

    This does not generate, amend, or score a forecast. A 0/7 abstention can be
    an honest scientific answer but is a failed daily-price PRODUCT delivery.
    The trusted original issuer must still independently validate source custody
    and quote parity before the frozen candidate can be called PUBLISHED.
    """
    if issued_at.tzinfo is None:
        raise ValueError("daily_product_issue_clock_unzoned")
    issued_utc = issued_at.astimezone(timezone.utc)
    monday = datetime.combine(date.fromisocalendar(year, week, 1),
                              datetime.min.time(), timezone.utc)
    before_first_close = monday <= issued_utc < monday + timedelta(days=1)
    path = validate_daily_path(freeze.get("daily_price_path"), freeze, year, week)
    ranges = validate_daily_range_plan(freeze.get("daily_range_plan"), freeze, year, week)
    quote = freeze.get("price_quote") or {}
    assets: dict[str, dict[str, Any]] = {}
    for asset in ("BTC", "ETH"):
        daily = (path or {}).get(asset) or {}
        day_ranges = (ranges or {}).get(asset) or {}
        close_count = len(daily.get("points") or []) if daily.get("status") == "PUBLISHED" else 0
        range_count = len(day_ranges.get("points") or []) if day_ranges.get("status") == "PUBLISHED" else 0
        unit = quote.get(asset) if isinstance(quote, dict) else None
        unit_valid = unit in ("USD", "USDT")
        # Two separately validated original contracts must describe the SAME
        # seven reasoned bounds, not merely have seven rows apiece.
        same_bounds = close_count == range_count == 7 and all(
            (left["day"], left["low"], left["high"]) ==
            (right["day"], right["low"], right["high"])
            for left, right in zip(daily["points"], day_ranges["points"])
        )
        complete = before_first_close and unit_valid and same_bounds
        missing = []
        if not before_first_close:
            missing.append("ORIGINAL_ISSUANCE_AFTER_FIRST_UTC_CLOSE_OR_WRONG_WEEK")
        if not unit_valid:
            missing.append("ORIGINAL_FORECAST_QUOTE_NOT_DECLARED")
        if close_count != 7:
            missing.append("SEVEN_DAILY_EXPECTED_CLOSES_NOT_ISSUED")
        if range_count != 7:
            missing.append("SEVEN_DAILY_LOW_HIGH_RANGES_NOT_ISSUED")
        if close_count == range_count == 7 and not same_bounds:
            missing.append("DAILY_PATH_RANGE_BOUNDS_MISMATCH")
        assets[asset] = {
            "status": "COMPLETE" if complete else "INCOMPLETE",
            "expected_close_points": close_count,
            "low_high_range_points": range_count,
            "model_declared_quote": unit if unit_valid else "UNAVAILABLE",
            "missing_requirements": missing,
        }
    return {
        "contract": "CN_MONDAY_SEVEN_DAY_PRODUCT_ACCEPTANCE_v1",
        "forecast_week": f"{year:04d}-W{week:02d}",
        "issued_at_utc": issued_utc.isoformat().replace("+00:00", "Z"),
        "required_assets": ["BTC", "ETH"],
        "required_daily_expected_close_points_per_asset": 7,
        "required_daily_low_high_range_points_per_asset": 7,
        "status": "COMPLETE" if all(v["status"] == "COMPLETE" for v in assets.values()) else "INCOMPLETE",
        "assets": assets,
        "product_completion_not_proof_of_accuracy_or_edge": True,
        "no_backward_reconstruction": True,
        "scoring_authority": False,
        "portfolio_execution": False,
    }


def public_copy_schema() -> dict[str, Any]:
    return {"type": "object", "additionalProperties": False,
            "required": ["contract", "summary", "watch_for", "weakens_if", "onset_start_day", "onset_end_day"],
            "properties": {
                "contract": {"type": "string", "const": COPY_CONTRACT},
                **{k: {"type": "string", "maxLength": 180} for k in ("summary", "watch_for", "weakens_if")},
                **{k: {"type": ["integer", "null"], "minimum": 1, "maximum": 7} for k in ("onset_start_day", "onset_end_day")}}}


def validated_public_copy(protection: Mapping[str, Any], year: int, week: int) -> dict[str, Any] | None:
    copy = protection.get("public_explanation")
    if not isinstance(copy, dict) or copy.get("contract") != COPY_CONTRACT:
        return None
    texts = [copy.get(k) for k in ("summary", "watch_for", "weakens_if")]
    # Copy explains evidence only. Numbers/dates/actions remain typed owner fields.
    if any(not isinstance(s, str) or not s.strip() or len(s) > 180 or re.search(r"\d|%|\b(?:buy|sell|short|rebuy|guaranteed|probability|internal|shadow|data_ping)\b", s, re.I) for s in texts):
        return None
    a, b = copy.get("onset_start_day"), copy.get("onset_end_day")
    if (a is None) != (b is None) or (a is not None and (type(a) is not int or type(b) is not int or not 1 <= a <= b <= 7)):
        return None
    monday = datetime.combine(date.fromisocalendar(year, week, 1), datetime.min.time(), timezone.utc)
    result = {"contract": COPY_CONTRACT, **dict(zip(("summary", "watch_for", "weakens_if"), texts)),
              "risk_state": protection.get("pullback_risk_state"), "risk_class": str(protection.get("pullback_class") or "").upper(),
              "forecast_week": f"{year:04d}-W{week:02d}", "method": "EXISTING_WEEKLY_LLM_PUBLIC_LANGUAGE_FILTER", "action_authority": False}
    result["onset_start_utc"] = (monday + timedelta(days=a-1)).isoformat().replace("+00:00", "Z") if a else None
    result["onset_end_utc"] = (monday + timedelta(days=b)).isoformat().replace("+00:00", "Z") if b else None
    return result


# Separate original daily high/low research ranges; not a smoothed
# reconstruction from the 3-window range, nor a daily expected close.
DAILY_RANGE_CONTRACT = "CN_FROZEN_DAILY_RANGE_PLAN_v1"


def daily_range_plan_schema() -> dict[str, Any]:
    point = {"type": "object", "additionalProperties": False,
             "required": ["day", "low", "high", "why", "invalidate_if"],
             "properties": {
                 "day": {"type": "integer", "minimum": 1, "maximum": 7},
                 "low": {"type": "number", "exclusiveMinimum": 0},
                 "high": {"type": "number", "exclusiveMinimum": 0},
                 "why": {"type": "string", "minLength": 12, "maxLength": 340},
                 "invalidate_if": {"type": "string", "minLength": 8, "maxLength": 240}}}
    asset = {"type": "object", "additionalProperties": False,
             "required": ["status", "reason", "points"],
             "properties": {
                 "status": {"type": "string", "enum": ["PUBLISHED", "UNAVAILABLE"]},
                 "reason": {"type": "string"},
                 "points": {"type": "array", "maxItems": 7, "items": point}}}
    return {"type": "object", "additionalProperties": False,
            "required": ["contract", "forecast_week", "BTC", "ETH"],
            "properties": {"contract": {"type": "string", "const": DAILY_RANGE_CONTRACT},
                           "forecast_week": {"type": "string"},
                           "BTC": asset, "ETH": asset}}


def validate_daily_range_plan(value: Any, freeze: Mapping[str, Any], year: int, week: int) -> dict[str, Any] | None:
    """Original point-in-time DAILY range research, no score/action permission.

    Legacy freezes without this additive field stay immutable and compatible.
    Cross-check independently against both the canonical whole-week envelope
    and its actual original 1-2/3-4/5-7 window, NEVER derive a point from it.
    """
    if value is None:
        return None
    if not isinstance(value, dict) or value.get("contract") != DAILY_RANGE_CONTRACT or value.get("forecast_week") != f"{year:04d}-W{week:02d}":
        raise ValueError("daily_range_identity_invalid")
    for asset in ("BTC", "ETH"):
        block = value.get(asset)
        if not isinstance(block, dict) or block.get("status") not in ("PUBLISHED", "UNAVAILABLE"):
            raise ValueError("daily_range_asset_invalid")
        points = block.get("points")
        if block["status"] == "UNAVAILABLE":
            if points != [] or not str(block.get("reason") or "").strip():
                raise ValueError("daily_range_abstention_invalid")
            continue
        if not isinstance(points, list) or len(points) != 7:
            raise ValueError("daily_range_seven_days_required")
        wlow, whigh = freeze.get(asset.lower() + "_range_low"), freeze.get(asset.lower() + "_range_high")
        if not all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and v > 0 for v in (wlow, whigh)) or wlow >= whigh:
            raise ValueError("daily_range_week_bounds_missing")
        for i, point in enumerate(points, 1):
            if not isinstance(point, dict) or point.get("day") != i:
                raise ValueError("daily_range_day_sequence_invalid")
            lo, hi = point.get("low"), point.get("high")
            if not all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in (lo, hi)) or not wlow <= lo < hi <= whigh:
                raise ValueError("daily_range_outside_frozen_week")
            if any(not isinstance(point.get(key), str) or len(point[key].strip()) < 8 for key in ("why", "invalidate_if")):
                raise ValueError("daily_range_explanation_missing")
    return value


# ---------------------------------------------------------------------------------------------------------
# Origin of the carried CN protection (risk) state. Label-only (#1516 G06/K11, CN repair item 1, risk-clock truth).
# Shared by the weekly offline issuer and the daily Compass (native_handlekompas). It lives in this module, which
# both already import, so the import closure of the required gate jobs gains no new file (the S1 manifest's
# required_job_executed_paths stays equal to its derivation).
#
# The weekly offline issuer copies the prior issue's protection state forward and never re-evaluates it. This
# section answers one descriptive question for both the issuer and the daily Compass: which weekly issue last
# EVALUATED the risk state that an issue carries, when, and how many issues carried it since.
#
# Rules:
# - A package carries its state when its protection says ``state_basis: INHERITED_FROM_PRIOR_ISSUE``, or, for the
#   immutable packages that predate that field (W46/W47), when its issuer method is the offline method.
# - The walk goes issue by issue through each package's IMMEDIATE predecessor, read only through its hash-binding
#   delivery pointer. It never jumps along a declared ``inherited_from_issue_number``: W48/W49 declare 35 while the
#   true origin is 33, and a jump would skip carried issues.
# - An unprovable chain is UNRESOLVED with a reason; it is never guessed.
# - Nothing here changes a band, a price, a path, a forecast number, a risk state or an action. Inherited risk is
#   never relabelled as fresh.
# ---------------------------------------------------------------------------------------------------------
OFFLINE_ISSUER_METHOD = "CN_OWNER_AUTHORIZED_API_FREE_SEVEN_DAY_v1"
INHERITED_BASIS = "INHERITED_FROM_PRIOR_ISSUE"
DECISION_PROJECTION_CONTRACT = "CYCLE_NAVIGATOR_DECISION_PROJECTION_v1"
DELIVERY_POINTER_CONTRACT = "CYCLE_NAVIGATOR_DELIVERY_POINTER_v1"
INHERITANCE_WALK_MAX_WEEKS = 12
RISK_STATE_KEYS = ("pullback_risk_state", "pullback_class", "distribution_risk")

# Renewal of the weekly risk assessment. RENEWED means this issue evaluated the state itself: since owner D1
# (2026-12-03) the offline issuer renews it with the deterministic VDR_v1 floor (state_basis
# RENEWED_BY_DETERMINISTIC_RULE, scripts/cycle_navigator/risk_vdr.py); a paid weekly renewal (repair item 5) is
# not built. A carried state says NOT_RENEWED and why; DETERMINISTIC_RULE_UNAVAILABLE means VDR_v1 ran but had
# no complete tape for the week.
RENEWAL_STATUSES = ("RENEWED", "NOT_RENEWED")
RENEWAL_REASONS = ("NO_WEEKLY_RISK_ASSESSOR", "SLOT_UNUSED", "BUDGET_BLOCKED", "LEDGER_UNREADABLE",
                   "DETERMINISTIC_RULE_UNAVAILABLE", "UNKNOWN")
DETERMINISTIC_RENEWAL_BASIS = "RENEWED_BY_DETERMINISTIC_RULE"

_WEEK_DIR = re.compile(r"^05_CYCLE_NAVIGATOR/weekly/(\d{4})/W(\d{2})$")


def _nested(value: Any, *keys: str) -> Any:
    for key in keys:
        if not isinstance(value, Mapping):
            return None
        value = value.get(key)
    return value


def utc_stamp(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def parse_utc(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.utcoffset() is None:
        return None
    return parsed.astimezone(timezone.utc)


def iso_week_start(iso_year: Any, iso_week: Any) -> datetime | None:
    if type(iso_year) is not int or type(iso_week) is not int:
        return None
    try:
        monday = datetime.fromisocalendar(iso_year, iso_week, 1)
    except (ValueError, TypeError):
        return None
    return monday.replace(tzinfo=timezone.utc)


def issue_time(package: Mapping[str, Any]) -> datetime | None:
    """The issue's own publication clock (``generated_unix``)."""
    generated = package.get("generated_unix") if isinstance(package, Mapping) else None
    if isinstance(generated, bool) or not isinstance(generated, (int, float)):
        return None
    generated = float(generated)
    if not math.isfinite(generated) or generated <= 0:
        return None
    try:
        return datetime.fromtimestamp(generated, timezone.utc)
    except (OverflowError, ValueError, OSError):
        return None


def issuer_method(package: Mapping[str, Any] | None) -> str:
    """K10 (2026-11-19): which issuer produced the weekly CN. W46/W47 predate the explicit field and state the
    method only in their readable text; those immutable packages are classified from that text, never rewritten."""
    if not isinstance(package, Mapping):
        return "UNAVAILABLE"
    explicit = package.get("issuer_method")
    if isinstance(explicit, str) and explicit:
        return explicit
    text = package.get("readable_markdown")
    if isinstance(text, str) and ("Method: " + OFFLINE_ISSUER_METHOD) in text:
        return OFFLINE_ISSUER_METHOD
    return "UNSTATED"


def protection_state_basis(package: Mapping[str, Any] | None, *, require_projection_contract: bool = True) -> str:
    """K11: an offline-issued protection state is carried forward, not re-evaluated.

    The Compass reads only a contract-bound decision projection (``require_projection_contract``). The issuer
    reads the prior package it was handed, whatever its projection contract field says.
    """
    if not isinstance(package, Mapping):
        return "UNAVAILABLE"
    projection = package.get("decision_projection")
    if not isinstance(projection, Mapping) or (
            require_projection_contract and str(projection.get("contract") or "") != DECISION_PROJECTION_CONTRACT):
        projection = {}
    protection = projection.get("protection")
    basis = protection.get("state_basis") if isinstance(protection, Mapping) else None
    if isinstance(basis, str) and basis:
        return basis
    return INHERITED_BASIS if issuer_method(package) == OFFLINE_ISSUER_METHOD else "UNSTATED"


def protection_inherited(package: Mapping[str, Any] | None, *, require_projection_contract: bool = True) -> bool:
    return protection_state_basis(package, require_projection_contract=require_projection_contract) == INHERITED_BASIS


def _same_protection_state(left: Mapping[str, Any], right: Mapping[str, Any]) -> bool:
    a = _nested(left, "decision_projection", "protection")
    b = _nested(right, "decision_projection", "protection")
    return bool(isinstance(a, Mapping) and isinstance(b, Mapping) and all(
        isinstance(a.get(key), str) and a.get(key) == b.get(key) for key in RISK_STATE_KEYS))


def read_bound_weekly_issue(repo_root: Path, week_start: datetime) -> tuple[Mapping[str, Any], str, str] | None:
    """One weekly machine package, accepted only through its own hash-binding delivery pointer."""
    iso = week_start.isocalendar()
    week_dir = Path(f"05_CYCLE_NAVIGATOR/weekly/{iso[0]:04d}/W{iso[1]:02d}")
    try:
        pointer = json.loads((repo_root / week_dir / "CYCLE_NAVIGATOR_DELIVERY_POINTER.json").read_text())
        raw = (repo_root / week_dir / "CYCLE_NAVIGATOR_MACHINE_PACKAGE.json").read_bytes()
        package = json.loads(raw)
    except (OSError, ValueError):
        return None
    sha = hashlib.sha256(raw).hexdigest()
    if (not isinstance(pointer, Mapping) or not isinstance(package, Mapping)
            or pointer.get("contract") != DELIVERY_POINTER_CONTRACT
            or pointer.get("week_dir") != week_dir.as_posix()
            or pointer.get("machine_package_sha256") != sha
            or pointer.get("issue_number") != package.get("issue_number")):
        return None
    return package, sha, f"{iso[0]:04d}-W{iso[1]:02d}"


def _unresolved(reason: str, chain: list[int]) -> dict[str, Any]:
    return {"status": "UNRESOLVED", "reason": reason, "chain_issue_numbers": chain}


def walk_protection_origin(
    package: Mapping[str, Any] | None,
    *,
    iso_year: Any,
    iso_week: Any,
    package_sha256: Any,
    repo_root: Path,
    require_projection_contract: bool = True,
) -> dict[str, Any]:
    """The last weekly issue that EVALUATED the protection state ``package`` (forecast week iso_year/iso_week)
    carries. ``chain_issue_numbers`` starts at ``package`` and lists every issue down to the origin, and
    ``issues_carried`` counts the issues that carried the state (the chain without its origin)."""
    if not isinstance(package, Mapping):
        return _unresolved("CN_UNAVAILABLE", [])
    cursor = iso_week_start(iso_year, iso_week)
    issue_number = package.get("issue_number")
    if cursor is None or type(issue_number) is not int or issue_number <= 0:
        return _unresolved("CN_WEEK_OR_ISSUE_UNAVAILABLE", [])
    sha = package_sha256
    week = f"{iso_year:04d}-W{iso_week:02d}"
    chain = [issue_number]
    weeks_left = INHERITANCE_WALK_MAX_WEEKS
    while protection_inherited(package, require_projection_contract=require_projection_contract):
        current = package.get("issue_number")
        # The immediate predecessor, never the declared origin: a declared origin can skip carried issues.
        prior = package.get("previous_issue_number")
        if prior is None:
            prior = _nested(package, "decision_projection", "protection", "inherited_from_issue_number")
        if type(prior) is not int or type(current) is not int or not 0 < prior < current:
            return _unresolved("PRIOR_ISSUE_NUMBER_INVALID", chain)
        found = None
        while weeks_left > 0 and found is None:
            weeks_left -= 1
            cursor = cursor - timedelta(days=7)
            candidate = read_bound_weekly_issue(repo_root, cursor)
            if candidate is not None and candidate[0].get("issue_number") == prior:
                found = candidate
        if found is None:
            return _unresolved("PRIOR_ISSUE_NOT_FOUND_HASH_BOUND", chain)
        earlier = issue_time(found[0])
        later = issue_time(package)
        if earlier is None or later is None or earlier >= later or not _same_protection_state(package, found[0]):
            return _unresolved("PRIOR_ISSUE_STATE_OR_CLOCK_MISMATCH", chain)
        package, sha, week = found
        chain.append(prior)
    issued = issue_time(package)
    if issued is None:
        return _unresolved("ORIGIN_ISSUE_CLOCK_UNAVAILABLE", chain)
    return {
        "status": "RESOLVED",
        "issue_number": package.get("issue_number"),
        "public_issue_number": package.get("public_issue_number"),
        "forecast_week": week,
        "evaluated_at_utc": utc_stamp(issued),
        "machine_package_sha256": sha,
        "issuer_method": issuer_method(package),
        "chain_issue_numbers": chain,
        "issues_carried": len(chain) - 1,
    }


def origin_for_week_dir(repo_root: Path, week_dir: Any, expected_issue_number: Any) -> dict[str, Any]:
    """Origin of the state carried by the hash-bound issue in ``week_dir`` (the issuer's prior issue).

    The issuer is handed the prior package as data; the walk starts again from the hash-bound bytes on disk so
    the origin it reports is the same one the daily Compass reports."""
    match = _WEEK_DIR.match(week_dir) if isinstance(week_dir, str) else None
    if match is None:
        return _unresolved("PRIOR_WEEK_DIR_INVALID", [])
    iso_year, iso_week = int(match.group(1)), int(match.group(2))
    start = iso_week_start(iso_year, iso_week)
    found = read_bound_weekly_issue(repo_root, start) if start is not None else None
    if found is None or type(expected_issue_number) is not int or found[0].get("issue_number") != expected_issue_number:
        return _unresolved("PRIOR_ISSUE_NOT_HASH_BOUND", [])
    package, sha, _ = found
    return walk_protection_origin(package, iso_year=iso_year, iso_week=iso_week, package_sha256=sha,
                                  repo_root=repo_root)


def risk_age_days(evaluated_at_utc: Any, as_of: datetime | None) -> int | None:
    """Whole days since the risk state was last evaluated, at ``as_of``. Unknown or future clocks give None."""
    evaluated = parse_utc(evaluated_at_utc)
    if evaluated is None or not isinstance(as_of, datetime) or as_of.utcoffset() is None:
        return None
    elapsed = as_of.astimezone(timezone.utc) - evaluated
    if elapsed < timedelta(0):
        return None
    return elapsed // timedelta(days=1)


def renewal_reason(package: Mapping[str, Any] | None) -> str:
    """Why a carried state was not renewed. A reason the issue states itself wins when it is a known code; an
    offline-issued state has no weekly risk assessor; anything else is UNKNOWN."""
    stated = _nested(package, "decision_projection", "protection", "renewal", "reason")
    if isinstance(stated, str) and stated in RENEWAL_REASONS:
        return stated
    if issuer_method(package) == OFFLINE_ISSUER_METHOD:
        return "NO_WEEKLY_RISK_ASSESSOR"
    return "UNKNOWN"

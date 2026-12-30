"""Text-only Kompas Pro view, source-conservative and analyst-overlay aware.

This is a presentation consumer, NOT a price model, source authenticator,
forecast issuer, official market/action owner, scorer or portfolio executor.
The upstream caller is responsible for independent source custody/receipt
verification. Pro-analysis scenarios are human-authored, nonbinding and never
become original CN forecasts, official targets or scored prospective rows.
"""
from __future__ import annotations

import csv
from datetime import datetime, timedelta, timezone
import hashlib
import io
import math
import re
from typing import Any, Callable, Mapping

from scripts.cycle_navigator.daily_price_journey import (
    DECISION_PROJECTION_CONTRACT, OFFLINE_ISSUER_METHOD, daily_product_acceptance,
    issue_time, issuer_method, protection_state_basis,
)
from scripts.data_ping.truth_integrity import (
    GitHubObject, IntegrityError, PinnedGitHubSnapshot, Reader, RefResolver, normalized_sha256,
)
from scripts.learning.kompas_pro_horizon_readback_v2 import HORIZON_IDS, validate_route_and_ledger

CONTRACT = "KOMPAS_PRO_CHAT_PRESENTATION_v1"
LONG_HORIZONS = frozenset(("H1_3M", "H3_6M", "H6_9M", "H9_12M"))
SHORT_HORIZONS = frozenset(("H0_12H", "H24H", "H1_3D", "H5_7D"))
OFFICIAL_HORIZONS = {
    "H0_12H": "NEXT_12H", "H1_3D": "NEXT_1_3D",
    "H5_7D": "NEXT_5_7D", "H2_3W": "NEXT_2_3W",
}
METHODS = frozenset(("CONDITIONAL_MACRO_CYCLE", "STRUCTURE_AND_LIQUIDITY", "RISK_ENVELOPE", "VOLATILITY_BASELINE_ONLY"))
FORBIDDEN_SCENARIO_KEYS = frozenset((
    "official_action", "original_issue_id", "original_source_sha256",
    "public_issuance_verified", "model_authority", "probability",
    "calibrated_probability", "win_probability", "trade_signal",
))
ALLOWED_DIRECTIONS = frozenset(("UP", "CAUTIOUS_UP", "MIXED", "CAUTIOUS_DOWN", "DOWN", "NO_EDGE"))
SHA256 = re.compile(r"[0-9a-f]{64}\Z")
RISK_ORDER = {"NORMAL": 1, "BUILDING": 2, "ELEVATED": 3, "HIGH": 4, "CONFIRMED": 5}
ASSET_IDS = ("BTC", "ETH", "LARGE_CAPS", "MID_CAPS", "SMALL_CAPS", "MICROCAPS", "MEMES")


def _parse_utc(v: Any) -> datetime:
    if not isinstance(v, str) or not v.endswith("Z"):
        raise ValueError("UTC_SOURCE_CLOCK_REQUIRED")
    try:
        d = datetime.fromisoformat(v[:-1] + "+00:00")
    except ValueError as exc:
        raise ValueError("UTC_SOURCE_CLOCK_INVALID") from exc
    if d.tzinfo is None:
        raise ValueError("UTC_SOURCE_CLOCK_INVALID")
    return d.astimezone(timezone.utc)


def _num(v: Any) -> float:
    if isinstance(v, bool) or not isinstance(v, (float, int)) or not math.isfinite(float(v)) or v <= 0:
        raise ValueError("PRICE_MUST_BE_FINITE_POSITIVE")
    return float(v)


def _validate_case(case: Any) -> tuple[float, float]:
    if not isinstance(case, Mapping):
        raise ValueError("BASE_BULL_BEAR_CASE_REQUIRED")
    low, high = _num(case.get("low")), _num(case.get("high"))
    if low > high:
        raise ValueError("PRICE_BOUNDS_REVERSED")
    return low, high


def validate_analysis_overlay(analyst: Mapping[str, Any], *, as_of_utc: str) -> dict[str, dict[str, Any]]:
    """Validate already-authored analyst estimates, never calculate or issue any."""
    now = _parse_utc(as_of_utc)
    if not isinstance(analyst, Mapping):
        raise ValueError("ANALYST_OVERLAY_MUST_BE_MAPPING")
    result = {}
    for horizon_id, row in analyst.items():
        if horizon_id not in HORIZON_IDS or horizon_id == "NOW" or not isinstance(row, Mapping):
            raise ValueError("UNKNOWN_ANALYST_HORIZON")
        if set(row).intersection(FORBIDDEN_SCENARIO_KEYS):
            raise ValueError("ANALYST_CANNOT_ASSERT_OFFICIAL_OR_PROBABILITY_AUTHORITY")
        if row.get("classification") != "PRO_ANALYSIS_NONBINDING_UNCALIBRATED" or row.get("asset") != "BTC":
            raise ValueError("ANALYST_CLASSIFICATION_REQUIRED")
        if row.get("quote") not in ("USD", "USDT"):
            raise ValueError("ANALYST_QUOTE_REQUIRED")
        method = row.get("method")
        if method not in METHODS or (horizon_id in LONG_HORIZONS and method != "CONDITIONAL_MACRO_CYCLE"):
            raise ValueError("UNSUPPORTED_METHOD_OR_LONG_RANGE_EXTRAPOLATION")
        direction = row.get("direction")
        if direction not in ALLOWED_DIRECTIONS:
            raise ValueError("ANALYST_DIRECTION_INVALID")
        observed_at = _parse_utc(row.get("source_observed_at_utc"))
        assessed_at = _parse_utc(row.get("assessed_at_utc"))
        if not (observed_at <= assessed_at <= now) or (horizon_id in SHORT_HORIZONS and (now - observed_at).total_seconds() > 24 * 3600):
            raise ValueError("ANALYST_SOURCE_FUTURE_OR_STALE")
        if (now - assessed_at).total_seconds() > 7 * 86400:
            raise ValueError("ANALYST_ASSESSMENT_EXPIRED")
        evidence = row.get("source_refs")
        if not isinstance(evidence, list) or not evidence or any(not isinstance(v, str) or not v.startswith("https://") or "Donh91/secrets" in v for v in evidence):
            raise ValueError("ANALYST_SOURCE_REFERENCES_REQUIRED")
        assumptions = row.get("assumptions")
        if not isinstance(assumptions, list) or len(assumptions) < (2 if horizon_id in LONG_HORIZONS else 1) or any(not isinstance(v, str) or not v.strip() for v in assumptions):
            raise ValueError("ANALYST_ASSUMPTIONS_REQUIRED")
        falsifier = row.get("falsifier")
        if not isinstance(falsifier, str) or len(falsifier.strip()) < 10:
            raise ValueError("ANALYST_FALSIFIER_REQUIRED")
        qualitative = row.get("qualitative_only", False)
        if type(qualitative) is not bool:
            raise ValueError("QUALITATIVE_MODE_INVALID")
        cases = row.get("cases")
        qualitative_cases = row.get("qualitative_cases")
        if "qualitative_cases" in row:
            if not qualitative:
                raise ValueError("QUALITATIVE_CASES_REQUIRE_QUALITATIVE_MODE")
            if (not isinstance(qualitative_cases, Mapping)
                or set(qualitative_cases) != {"base", "bull", "bear"}
                or any(not isinstance(v, str) or not v.strip() for v in qualitative_cases.values())):
                raise ValueError("QUALITATIVE_CASES_INVALID")
        if qualitative:
            if cases is not None:
                raise ValueError("QUALITATIVE_PRICE_CONFLICT")
            valid_cases = None
        else:
            if not isinstance(cases, Mapping) or set(cases) != {"base", "bull", "bear"}:
                raise ValueError("ALL_THREE_CONDITIONAL_CASES_REQUIRED")
            valid_cases = {name: _validate_case(case) for name, case in cases.items()}
        result[horizon_id] = {
            "classification": "PRO_ANALYSIS_NONBINDING_UNCALIBRATED",
            "direction": direction, "quote": row["quote"], "cases": valid_cases,
            **({"qualitative_only": True} if qualitative else {}),
            **({"qualitative_cases": dict(qualitative_cases)} if qualitative_cases is not None else {}),
            "assessed_at_utc": row["assessed_at_utc"],
            "source_observed_at_utc": row["source_observed_at_utc"],
            "source_refs": list(evidence), "method": method,
            "assumptions": list(assumptions), "falsifier": falsifier,
        }
    return result


def _inline(value: str) -> str:
    """Make external text safe for a one-line Markdown presentation."""
    return value.replace("|", "/").replace("\n", " ").replace("\r", " ").replace("<", "&lt;").replace(">", "&gt;")


def _official_current(official: Mapping[str, Any], pointer: Mapping[str, Any] | None,
                      now: datetime) -> bool:
    """Necessary pointer/clock/quality gates, not independent Git custody proof."""
    if not isinstance(pointer, Mapping):
        return False
    if (pointer.get("contract") != "OFFICIAL_DAILY_COMPASS_LATEST_POINTER_v1"
        or official.get("contract") != "OFFICIAL_DAILY_COMPASS_v1"
        or pointer.get("data_status") != "OK" or official.get("data_status") != "OK"):
        return False
    sha = official.get("compass_sha256")
    if (not isinstance(sha, str) or not SHA256.fullmatch(sha)
        or pointer.get("compass_id") != official.get("compass_id")
        or pointer.get("compass_sha256") != sha
        or pointer.get("issued_at_utc") != official.get("issued_at_utc")):
        return False
    # An invalid nested source must withhold official authority, not crash
    # the independent PRO analysis or Strategic/CN context presentation.
    for key in ("source_bindings", "market_reference", "horizons", "protection_tracker", "sell_assessment"):
        if official.get(key) is not None and not isinstance(official[key], Mapping):
            return False
    bindings = official.get("source_bindings") or {}
    native = bindings.get("auto_market_state") or {}
    if not isinstance(native, Mapping) or not isinstance(native.get("freshness"), Mapping):
        return False
    if any(v is not None and not isinstance(v, Mapping) for v in (official.get("horizons") or {}).values()):
        return False
    protect = official.get("protection_tracker") or {}
    sell = official.get("sell_assessment") or {}
    if any(v is not None and not isinstance(v, str) for v in (
        protect.get("pullback_risk_state"), protect.get("confidence_quality"), sell.get("state")
    )):
        return False
    if ((native.get("freshness") or {}).get("status") != "PASS"
        or not isinstance(native.get("packet_sha256"), str)
        or pointer.get("source_packet_sha256") != native.get("packet_sha256")):
        return False
    try:
        age = (now - _parse_utc(official.get("issued_at_utc"))).total_seconds()
        observed_age = (now - _parse_utc((official.get("market_reference") or {}).get("observation_open_utc"))).total_seconds()
    except ValueError:
        return False
    return 0 <= age <= 10800 and 0 <= observed_age <= 10800


def _pullback_label(
    official: Mapping[str, Any], official_ok: bool, now: datetime,
    bound_weekly: tuple[Mapping[str, Any], str] | None,
) -> str:
    """Render the weekly risk clock separately from fresh market prices."""
    unknown = "UKENDT (ugentlig risikovurdering ikke verificeret)."
    if not official_ok:
        return unknown
    freshness = official.get("risk_freshness")
    protect = official.get("protection_tracker") or {}
    risk = protect.get("pullback_risk_state")
    if (not isinstance(freshness, Mapping)
            or freshness.get("contract") != "COMPASS_RISK_FRESHNESS_v1"
            or freshness.get("displayed_pullback_risk_state") != risk
            or not isinstance(risk, str) or risk not in RISK_ORDER):
        return unknown
    renewal = freshness.get("renewal")
    renewal_status = renewal.get("status") if isinstance(renewal, Mapping) else None
    status = freshness.get("status")
    try:
        evaluated = _parse_utc(freshness.get("risk_last_evaluated_at_utc"))
        issued = _parse_utc(official.get("issued_at_utc"))
        age = (issued - evaluated).days if evaluated <= issued else None
    except ValueError:
        age = None
    if renewal_status == "NOT_RENEWED":
        if age is None:
            return "Arvet vurdering, ikke fornyet. Tidspunkt ikke verificeret."
        return (f"Arvet vurdering, ikke fornyet. Sidst vurderede niveau: {risk} ({RISK_ORDER[risk]}/5), "
                f"{evaluated.isoformat().replace('+00:00', 'Z')} ({age} dage ved udstedelse).")
    if status != "FRESH" or renewal_status != "RENEWED" or age is None or bound_weekly is None:
        return unknown
    # Only the caller-authenticated original weekly issue can attest its clock.
    package, package_hash = bound_weekly
    method = issuer_method(package)
    projection = package.get("decision_projection")
    decision = projection.get("protection") if isinstance(projection, Mapping) else None
    declared_renewal = decision.get("renewal") if isinstance(decision, Mapping) else None
    inheritance = freshness.get("inheritance")
    origin = inheritance.get("origin") if isinstance(inheritance, Mapping) else None
    basis = freshness.get("basis")
    if (freshness.get("authority") != "DESCRIPTIVE_ONLY_NO_SCORE_RISK_OR_ACTION"
            or freshness.get("source_freshness_status") != "FRESH"
            or not isinstance(renewal, Mapping) or "reason" not in renewal or renewal["reason"] is not None
            or not isinstance(basis, list) or "EVALUATED_IN_BOUND_WEEKLY_ISSUE" not in basis
            or any(code in basis for code in ("INHERITED_FROM_PRIOR_ISSUE", "CN_FORECAST_WEEK_EXPIRED"))
            or not isinstance(inheritance, Mapping) or inheritance.get("issuer_method") != method
            or inheritance.get("state_basis") != protection_state_basis(package)
            or inheritance.get("state_basis") == "INHERITED_FROM_PRIOR_ISSUE"
            or inheritance.get("declared_inherited_from_issue_number") is not None
            or not method.strip() or method in ("UNAVAILABLE", "UNSTATED", OFFLINE_ISSUER_METHOD)
            or not isinstance(decision, Mapping) or projection.get("contract") != DECISION_PROJECTION_CONTRACT
            or decision.get("pullback_risk_state") != risk or issue_time(package) != evaluated
            or decision.get("inherited_from_issue_number") is not None
            # Older original issues omit renewal; an explicit declaration must be coherent.
            or ("renewal" in decision and (not isinstance(declared_renewal, Mapping)
                or declared_renewal.get("status") != "RENEWED"
                or "reason" not in declared_renewal or declared_renewal["reason"] is not None))
            or not isinstance(origin, Mapping) or origin.get("status") != "RESOLVED"
            or type(origin.get("issues_carried")) is not int or origin["issues_carried"] != 0
            or origin.get("issuer_method") != method or origin.get("machine_package_sha256") != package_hash
            or origin.get("evaluated_at_utc") != freshness.get("risk_last_evaluated_at_utc")
            or type(freshness.get("risk_age_days")) is not int or freshness["risk_age_days"] != age):
        return unknown
    binding = official["source_bindings"]["cycle_navigator"]
    year, week, issue = (binding[k] for k in ("iso_year", "iso_week", "issue_number"))
    monday = datetime.fromisocalendar(year, week, 1).replace(tzinfo=timezone.utc)
    public = package["public_issue_number"]
    if (now >= monday + timedelta(days=8)  # Native Sunday-close grace, not an arbitrary risk TTL.
            or origin.get("forecast_week") != f"{year:04d}-W{week:02d}"
            or type(origin.get("issue_number")) is not int or origin["issue_number"] != issue
            or type(origin.get("public_issue_number")) is not int or origin["public_issue_number"] != public
            or origin.get("chain_issue_numbers") != [issue]
            or freshness.get("since") != {
                "kind": "RISK_STATE_LAST_EVALUATED_BY_WEEKLY_ISSUER",
                "at_utc": origin["evaluated_at_utc"], "issue_number": issue,
                "public_issue_number": public, "forecast_week": origin["forecast_week"],
            }):
        return unknown
    quality = protect.get("confidence_quality") or "UKENDT"
    return f"{RISK_ORDER[risk]}/5 ({risk}), evidenskvalitet {_inline(quality)}."


def _price_range(pair: tuple[float, float], quote: str) -> str:
    low, high = pair
    return f"{low:,.0f}–{high:,.0f} {quote}".replace(",", ".")


def _strategic_context(pointer: Any, anchor: Any, now: datetime) -> dict[str, Any]:
    """Project the existing weekly anchor as source context, never admission.

    Caller must authenticate canonical pointer, artifact and CN source custody.
    Matching identities and VERIFIED labels are necessary, not proof by themselves.
    Preserve the original issue clock; never turn scenario weights into odds,
    clone a month-ahead thesis into a 14-day forecast or grant action authority.
    """
    if not isinstance(pointer, Mapping) or not isinstance(anchor, Mapping):
        return {}
    if (pointer.get("contract") != "STRATEGIC_COMPASS_LATEST_POINTER_v1"
            or anchor.get("contract") != "STRATEGIC_COMPASS_ANCHOR_v1"
            or pointer.get("source_binding_status") != "VERIFIED"
            or anchor.get("source_binding_status") != "VERIFIED"):
        return {}
    for key in ("anchor_id", "anchor_sha256", "source_fingerprint", "issued_at_utc"):
        if not isinstance(anchor.get(key), str) or not anchor[key] or pointer.get(key) != anchor[key]:
            return {}
    if not all(SHA256.fullmatch(anchor[key]) for key in ("anchor_sha256", "source_fingerprint")):
        return {}
    if not re.fullmatch(r"SC-20[0-9]{6}-[0-9a-f]{12}", anchor["anchor_id"]):
        return {}
    expected_path = ("04_MARKET_LEARNING/handlekompas/strategic/anchors/"
                     + anchor["anchor_id"][3:7] + "/" + anchor["anchor_id"][7:9] + "/"
                     + anchor["anchor_id"][9:11] + "/" + anchor["anchor_id"] + ".json")
    if pointer.get("anchor_path") != expected_path:
        return {}
    bindings = anchor.get("source_bindings")
    cn = bindings.get("cycle_navigator") if isinstance(bindings, Mapping) else None
    if not isinstance(cn, Mapping):
        return {}
    cn_sha = cn.get("expected_package_sha256")
    if (not isinstance(cn_sha, str) or not SHA256.fullmatch(cn_sha)
            or cn.get("sha256") != cn_sha or pointer.get("cn_expected_package_sha256") != cn_sha):
        return {}
    authority = anchor.get("authority")
    if (not isinstance(authority, Mapping)
            or authority.get("classification") != "OFFICIAL_NAVIGATION_OUTPUT"
            or any(authority.get(k) is not False for k in ("forecast_rewrite", "market_threshold_change",
                    "model_weight_change", "portfolio_execution", "source_override"))):
        return {}
    try:
        age = (now - _parse_utc(anchor["issued_at_utc"])).total_seconds()
    except ValueError:
        return {}
    if not 0 <= age <= 8 * 86400:
        return {}
    month, cycle = anchor.get("strategic_21_30d"), anchor.get("cycle_4_8w")
    result: dict[str, Any] = {}
    if isinstance(month, Mapping):
        # The pointer binds the strategic aggregate direction, not the separate BTC field.
        direction = month.get("direction")
        if (isinstance(direction, str) and direction in ALLOWED_DIRECTIONS.union({"UNAVAILABLE"})
                and pointer.get("strategic_21_30d_direction") == month.get("direction")
                and month.get("scenario_semantics") == "UNCALIBRATED_SCENARIO_WEIGHT_NOT_PROBABILITY"
                and month.get("derived_from_2_3w") is False
                and month.get("source_owner") == "CYCLE_NAVIGATOR_DECISION_PROJECTION"):
            cases = month.get("scenarios")
            if (isinstance(cases, list) and len(cases) == 3
                    and all(isinstance(c, Mapping) and isinstance(c.get("label"), str)
                            and isinstance(c.get("thesis"), str) and c["thesis"].strip() for c in cases)
                    and {c["label"] for c in cases} == {"BASE", "BULL", "BEAR"}):
                result["H21_30D"] = {"direction": direction,
                                    "cases": {c["label"].lower(): c["thesis"] for c in cases}}
    if isinstance(cycle, Mapping):
        direction = cycle.get("direction")
        if (isinstance(direction, str) and direction in ALLOWED_DIRECTIONS.union({"UNAVAILABLE"})
                and pointer.get("cycle_4_8w_direction") == direction
                and cycle.get("source_owner") == "CYCLE_NAVIGATOR"
                and cycle.get("parallel_engine") is False):
            result["H4_8W"] = {"direction": direction}
    return result


def render_chat(ledger: Mapping[str, Any], official: Mapping[str, Any], *,
                official_pointer: Mapping[str, Any] | None = None,
                as_of_utc: str, analyst: Mapping[str, Any] | None = None,
                strategic_pointer: Mapping[str, Any] | None = None,
                strategic_anchor: Mapping[str, Any] | None = None,
                interpretation: str = "Ingen uafhængig prognose konkluderet.",
                _bound_weekly_risk: tuple[Mapping[str, Any], str] | None = None) -> str:
    """Make a source-aware, text-only chat view; the caller verifies real custody."""
    now = _parse_utc(as_of_utc)
    if not isinstance(ledger, Mapping) or [x.get("id") for x in ledger.get("horizons", [])] != list(HORIZON_IDS):
        raise ValueError("CANONICAL_14_HORIZON_LEDGER_REQUIRED")
    if not isinstance(official, Mapping):
        raise ValueError("OFFICIAL_SOURCE_OBJECT_REQUIRED")
    rows = validate_analysis_overlay(analyst or {}, as_of_utc=as_of_utc)
    official_ok = _official_current(official, official_pointer, now)
    strategic = _strategic_context(strategic_pointer, strategic_anchor, now)
    raw = official.get("market_reference") or {}
    if not isinstance(raw, Mapping):
        raw = {}
    btc_spot = raw.get("btc_usdt")
    try:
        spot_time = _parse_utc(raw.get("observation_open_utc"))
        spot_fresh = 0 <= (now - spot_time).total_seconds() <= 10800
        spot_str = f"{_num(btc_spot):,.0f} USDT (observation {raw['observation_open_utc']})".replace(",", ".") if spot_fresh else "UKENDT / ikke frisk"
    except (ValueError, KeyError):
        spot_str = "UKENDT / ikke frisk"
    if not official_ok:
        spot_str = "UKENDT / kilde ikke verificeret"
    action = official.get("action_now") if official_ok else None
    if action not in ("HOLD_WAIT", "HOLD_DEFENSIVE_WAIT", "PREPARE", "GRADUATED_TOPUP_ACTIVE", "HOLD_WAIT_DATA_DEGRADED"):
        action = "OFFICIEL HANDLING IKKE TILGÆNGELIG"
    hdr = ["# 🧭 KOMPAS PRO", f"As of {as_of_utc} · Official {'OK' if official_ok else 'DEGRADED/EXPIRED'} · BTC {spot_str}",
           f"**Officiel handling:** {action}. **PRO ANALYSIS:** ikke-bindende, ukalibrerede betingede scenarier.", "",
           "## Horisonter, BTC", "| Horisont | Kildesignal | BTC-pris / status |", "|---|---|---|"]
    tactical = []
    for h in ledger["horizons"]:
        hid = h["id"]
        name = h["label"]
        signal = "IKKE UDSTEDT"
        field = OFFICIAL_HORIZONS.get(hid)
        if official_ok and field:
            raw_h = (official.get("horizons") or {}).get(field) or {}
            direction = raw_h.get("expected_direction")
            if direction in ("UP", "DOWN", "MIXED", "SIDEWAYS", "LEAN_BULLISH", "LEAN_BEARISH", "NO_EDGE", "UNAVAILABLE"):
                signal = f"OBSERVATION {direction}" if hid == "H0_12H" else f"OFFICIAL {direction}"
        elif field:
            signal = "OFFICIAL KILDE UTILGÆNGELIG / FORÆLDET"
        context = strategic.get(hid)
        if context:
            signal = f"STRATEGIC CONTEXT {context['direction']}"
        r = rows.get(hid)
        price = "Ikke udstedt / ingen selvstændig analyse"
        if r:
            if r.get("qualitative_only") is True:
                price = f"PRO ANALYSIS, retning {r['direction']} (ingen pris udstedt)"
            else:
                price = f"PRO ANALYSIS, base {_price_range(r['cases']['base'], r['quote'])}; retning {r['direction']}"
        if hid == "NOW":
            price = f"Observation: {spot_str}"
        hdr.append(f"| {name} | {signal} | {price} |")
        if hid in ("H0_12H", "H1_3D", "H5_7D", "H8_14D", "H15_21D", "H2_3W", "H21_30D", "H4_8W"):
            posture = ((official.get("horizons") or {}).get(field) or {}).get("action_posture") if official_ok and field else None
            tactical_signal = f"{signal}; PRO ANALYSIS {r['direction']}" if r and not field else signal
            tactical.append((name, tactical_signal, posture if posture in ("HOLD", "WAIT", "PREPARE") else "Ingen ny officiel handling"))
    hdr.extend(["", "## Mit taktiske Kompas", "| Tid | Retning | Handling |", "|---|---|---|"])
    hdr.extend(f"| {name} | {signal} | {posture} |" for name, signal, posture in tactical)
    hdr.extend(["", "## Aktivklasser", "| Aktiv | Status | Handling |", "|---|---|---|"])
    ladder = official.get("capitalization_ladder") or []
    by_asset = {entry.get("segment"): entry for entry in ladder
                if isinstance(entry, Mapping) and entry.get("segment") in ASSET_IDS} if official_ok and isinstance(ladder, list) else {}
    for asset in ASSET_IDS:
        entry = by_asset.get(asset) or {}
        state = entry.get("direction")
        posture = entry.get("action")
        if posture not in ("HOLD", "WAIT", "HARD_WAIT", "UNAVAILABLE"):
            posture = "Ingen ny autoriseret handling"
        hdr.append(f"| {asset} | {_inline(state) if isinstance(state, str) and state else 'Ikke aktuelt vurderet'} | {posture} |")
    sell = (official.get("sell_assessment") or {}).get("state", "UNAVAILABLE") if official_ok else "UNAVAILABLE"
    hdr.extend(["", f"**Pullback Radar:** {_pullback_label(official, official_ok, now, _bound_weekly_risk)}",
                f"**SELL/Swing/Re-entry:** SELL {sell}, ingen automatisk porteføljehandling eller implicit genkøb."])
    if strategic:
        hdr.extend(["", "**Strategic Compass, eksisterende ugentlig kildekontekst (ikke ny prognose):**",
                    f"Anker {strategic_anchor['anchor_id']} · udstedt {strategic_anchor['issued_at_utc']}. Ingen ny handlingsautoritet eller prisudstedelse."])
        for hid in ("H21_30D", "H4_8W"):
            context = strategic.get(hid)
            if not context:
                continue
            line = f"- {hid}: {context['direction']}"
            if "cases" in context:
                line += "; " + "; ".join(f"{case}: {_inline(context['cases'][case])}" for case in ("base", "bull", "bear"))
            hdr.append(line)
    elif strategic_pointer is not None or strategic_anchor is not None:
        hdr.extend(["", "**Strategic Compass:** Strategisk kilde kunne ikke verificeres."])
    if rows:
        hdr.extend(["", "**PRO ANALYSIS, retninger og betingede scenarier (ikke officielle prognoser):**"])
        for hid in HORIZON_IDS:
            r = rows.get(hid)
            if not r:
                continue
            if r.get("qualitative_only") is True:
                scenario = f"retning {r['direction']}; ingen prisestimat"
                if "qualitative_cases" in r:
                    scenario += "; " + "; ".join(f"{case}: {_inline(r['qualitative_cases'][case])}" for case in ("base", "bull", "bear"))
            else:
                scenario = f"bear {_price_range(r['cases']['bear'], r['quote'])}, base {_price_range(r['cases']['base'], r['quote'])}, bull {_price_range(r['cases']['bull'], r['quote'])}; retning {r['direction']}"
            hdr.append(f"- {hid}: {scenario}. {r['method']}. Antagelser: {'; '.join(_inline(a) for a in r['assumptions'])}. Ugyldiggøres hvis: {_inline(r['falsifier'])}. Kilder: {', '.join(_inline(ref) for ref in r['source_refs'])}. Kildeobserveret {r['source_observed_at_utc']}; analyseret {r['assessed_at_utc']}.")
    if not isinstance(interpretation, str) or not interpretation.strip():
        raise ValueError("ANALYST_INTERPRETATION_REQUIRED")
    hdr.extend(["", "## 🧠 MIN FORTOLKNING · NÆSTE 1–3 DAGE", _inline(interpretation.strip())])
    return "\n".join(hdr) + "\n"


def _source_day_closes(raw: bytes, day: datetime, observed: datetime) -> dict[str, float]:
    """The existing public UTC hourly tape; reproduce its complete-day eligibility.

    This is a readback of native Binance BTCUSDT/ETHUSDT spot closes, not a
    settlement writer, new issuer, range score or substitute for official
    weekly outcome. Conflicting/duplicate hours are never resolved by order.
    """
    required = {"timestamp_utc", "source_window_end_utc", "spot_status",
                *(f"{a}_{k}" for a in ("btc", "eth") for k in ("low", "high", "close"))}
    with io.StringIO(raw.decode("utf-8"), newline="") as tape:
        reader = csv.DictReader(tape, strict=True)
        fields = reader.fieldnames or []
        if not required.issubset(fields) or len(fields) != len(set(fields)):
            raise ValueError("KOMPAS_HOURLY_FIELDS_INVALID")
        known = {}
        for row in reader:
            opened = _parse_utc(row["timestamp_utc"])
            captured_through = _parse_utc(row["source_window_end_utc"])
            if (None in row or not day <= opened < day + timedelta(days=1)
                    or opened.minute or opened.second or opened.microsecond
                    or not opened + timedelta(hours=1) <= captured_through <= observed
                    or opened in known
                    or row["spot_status"] not in ("PASS", "OK")):
                raise ValueError("KOMPAS_HOURLY_EVIDENCE_INVALID")
            known[opened] = row
    if set(known) != {day + timedelta(hours=h) for h in range(24)}:
        raise ValueError("KOMPAS_HOURLY_DAY_INCOMPLETE")
    result = {}
    for asset in ("BTC", "ETH"):
        symbol = asset.lower()
        prices = []
        for hour in range(24):
            row = known[day + timedelta(hours=hour)]
            try:
                low, close, high = (float(row[f"{symbol}_{key}"]) for key in ("low", "close", "high"))
            except (TypeError, ValueError):
                break
            if not (all(math.isfinite(x) for x in (low, close, high)) and 0 < low <= close <= high):
                break
            prices.append(close)
        if len(prices) == 24:
            result[asset] = prices[-1]
    return result


def _render_original_weekly_ranges(
    read, now: datetime, read_hourly: Callable[[str, datetime], dict[str, float]] | None = None,
) -> tuple[str, str, int]:
    """Independently read the original CN public freeze; never generate a range."""
    cn = "05_CYCLE_NAVIGATOR/"
    latest, _ = read(cn + "LATEST_CYCLE_NAVIGATOR_POINTER.json")
    year, week = latest.get("iso_year"), latest.get("iso_week")
    if type(year) is not int or type(week) is not int:
        raise ValueError("KOMPAS_WEEK_ID_INVALID")
    monday = datetime.fromisocalendar(year, week, 1).replace(tzinfo=timezone.utc)
    week_id = f"{year:04d}-W{week:02d}"
    directory = f"{cn}weekly/{year:04d}/W{week:02d}"
    if (latest.get("contract") != "CYCLE_NAVIGATOR_DELIVERY_POINTER_v1"
            or latest.get("week_dir") != directory
            or latest.get("status") not in ("OK", "DEGRADED")
            or latest.get("consumer_receipt_state") != "VERIFIED"
            or latest.get("consumer_receipt_status") != "PASS"
            or type(latest.get("issue_number")) is not int
            or type(latest.get("public_issue_number")) is not int):
        raise ValueError("KOMPAS_WEEK_POINTER_INVALID")
    specific, _ = read(f"{directory}/CYCLE_NAVIGATOR_DELIVERY_POINTER.json")
    if specific != latest:
        raise ValueError("KOMPAS_WEEK_POINTER_CONFLICT")

    freeze_path = f"{directory}/CYCLE_NAVIGATOR_FORECAST_FREEZE.json"
    freeze, freeze_digest = read(freeze_path, canonical_bytes=False)
    receipt, _ = read(f"{directory}/CYCLE_NAVIGATOR_SITE_PUBLIC_FREEZE_RECEIPT.json")
    if (receipt.get("contract") != "CN_SITE_PUBLIC_FREEZE_RECEIPT_v1"
            or receipt.get("status") != "SITE_FROZEN_SOURCE_OF_RECORD"
            or receipt.get("public_site_is_valid_distribution_channel") is not True
            or receipt.get("forecast_week") != week_id
            or receipt.get("source_forecast_freeze_path") != freeze_path
            or receipt.get("machine_issue_number") != latest["issue_number"]
            or receipt.get("public_issue_number") != latest["public_issue_number"]
            or receipt.get("source_forecast_freeze_sha256") != freeze_digest
            or latest.get("forecast_freeze_sha256") != freeze_digest):
        raise ValueError("KOMPAS_WEEK_PUBLIC_FREEZE_NOT_VERIFIED")
    product = receipt.get("daily_product_acceptance")
    if not isinstance(product, dict):
        raise ValueError("KOMPAS_WEEK_PRODUCT_RECEIPT_REQUIRED")
    issued = _parse_utc(product.get("issued_at_utc"))
    if (issued > now or type(receipt.get("frozen_unix")) is not int
            or int(issued.timestamp()) != receipt["frozen_unix"]
            or product.get("status") != "COMPLETE"
            or daily_product_acceptance(freeze, year, week, issued) != product):
        raise ValueError("KOMPAS_WEEK_PRICE_RANGE_NOT_ISSUED")
    historical = now >= monday + timedelta(days=7)
    status = "HISTORICAL_FROZEN_WEEK" if historical else "CURRENT_FROZEN_WEEK"
    label = "Historisk uge" if historical else "Frosset ugeinterval"
    if latest["status"] == "DEGRADED":
        reasons = latest.get("status_reason_codes")
        fallback = isinstance(reasons, list) and "CONTINUITY_FALLBACK" in reasons
        if fallback:
            label += " · kontinuitetsfallback"
        if not fallback or "COVERAGE_LIMITATION" in reasons:
            label += " · begrænset kildedækning"
    lines = ["", "## Prisintervaller · Cycle Navigator",
             f"{label} {week_id} · udstedt {product['issued_at_utc']}.",
             "Oprindelige dagsintervaller. Ikke sandsynligheder eller ny prognose.",
             "| Dato (UTC) | BTC | ETH |", "|---|---|---|"]
    path = freeze["daily_price_path"]
    def display(value):
        return f"{value:,.2f}".translate(str.maketrans(",.", ".,"))

    def cell(point, asset, close, maturity):
        unit = freeze["price_quote"][asset]
        value = f"{display(point['low'])}–{display(point['high'])} {unit}"
        if close is None:
            return f"{value} · {maturity}"
        if unit != "USDT":
            return f"{value} · luk {display(close)} USDT (ikke sammenlignet)"
        membership = "under" if close < point["low"] else "over" if close > point["high"] else "i interval"
        return f"{value} · luk {display(close)} USDT ({membership})"

    count = 0
    for day, (btc, eth) in enumerate(zip(path["BTC"]["points"], path["ETH"]["points"])):
        start = monday + timedelta(days=day)
        closed = start + timedelta(days=1) <= now
        maturity = "Døgnluk ikke verificeret" if closed else "Afventer døgnluk"
        values = {}
        if closed and read_hourly is not None:
            source = f"03_DAILY_CAPTURE_LOGS/hourly/{start:%Y/%m/%Y-%m-%d}.csv"
            try:
                values = read_hourly(source, start)
            except (IntegrityError, OSError, csv.Error, KeyError, TypeError, ValueError):
                pass
        count += len(values)
        b, e = cell(btc, "BTC", values.get("BTC"), maturity), cell(eth, "ETH", values.get("ETH"), maturity)
        lines.append(f"| {start:%d/%m} | {b} | {e} |")
    if count:
        lines.append("Døgnluk er observationer ved 00:00 UTC. Placeringen er ikke den officielle ugescore.")
    return "\n".join(lines) + "\n", status, count


def render_canonical_chat(prompt: str, snapshot: PinnedGitHubSnapshot, *,
                          as_of_utc: str, analyst: Mapping[str, Any] | None = None,
                          interpretation: str = "Ingen uafhængig prognose konkluderet.",
                          _read_hourly: Callable[[str, datetime], dict[str, float]] | None = None
                          ) -> tuple[str, dict[str, Any]]:
    """Invoke the existing PRO route from one caller-authenticated Archive main snapshot.

    Read-only consumer. The original chat owner resolves main once on a trusted
    Git/connector reader before calling; a caller-supplied commit label alone
    grants no source, freshness, forecast or action authority.
    """
    if not isinstance(snapshot, PinnedGitHubSnapshot) or snapshot.repository != "Donh91/Investering-Framework-Archive-v1":
        raise ValueError("KOMPAS_CANONICAL_SNAPSHOT_REQUIRED")
    now = _parse_utc(as_of_utc)
    prompt_dir = "07_PROMPTS_AND_AGENTS/action_compass/"
    src = "04_MARKET_LEARNING/handlekompas/"

    read_cache = {}

    def read(path: str, *, canonical_bytes: bool = True):
        # The existing snapshot checks exact ref and path; use its raw digest
        # rather than reserializing the original CN package.
        if path not in read_cache:
            read_cache[path] = snapshot.read_json(path)
        v, meta = read_cache[path]
        raw_digest = meta["raw_response_sha256"]
        blob = meta.get("git_blob_sha")
        if not isinstance(blob, str) or not re.fullmatch(r"[a-f0-9]{40}", blob):
            raise ValueError("KOMPAS_SOURCE_BLOB_ID_REQUIRED")
        if canonical_bytes and raw_digest != normalized_sha256(v):
            raise ValueError("KOMPAS_SOURCE_ENCODING_MISMATCH")
        return v, raw_digest

    route, _ = read(prompt_dir + "GLOBAL_ACTION_COMPASS_ROUTE_v1.json", canonical_bytes=False)
    alias = prompt.strip().casefold().rstrip(".!?").strip()
    if (route.get("status") != "ACTIVE" or
            route.get("output", {}).get("prompt_presentation_routing", {}).get(alias) != "KOMPAS_PRO_CURRENT"):
        raise ValueError("KOMPAS_PRO_ROUTE_REQUIRED")
    ledger, _ = read(prompt_dir + "KOMPAS_PRO_HORIZON_IMPLEMENTATION_LEDGER_v2.json", canonical_bytes=False)
    validate_route_and_ledger(route, ledger)

    # Keep the three independent identities: content digest, immutable path,
    # and original publication/observation clocks. Never use a raw hash as a
    # substitute for the producer's self-excluding digest or the reverse.
    def validate_leaf(obj, key, declared):
        if (not isinstance(declared, str) or not SHA256.fullmatch(declared)
                or obj.get(key) != declared
                or normalized_sha256({k: v for k, v in obj.items() if k != key}) != declared):
            raise ValueError("KOMPAS_SEALED_CONTENT_MISMATCH")

    def expected_path(binding, stem_key, pointer_key, directory, pattern):
        name = binding.get(stem_key)
        path = binding.get(pointer_key)
        if not isinstance(name, str) or not re.fullmatch(pattern, name):
            raise ValueError("KOMPAS_SOURCE_ID_INVALID")
        stamp = _parse_utc(binding.get("issued_at_utc"))
        expected = f"{src}{directory}/{stamp:%Y/%m/%d}/{name}.json"
        if path != expected:
            raise ValueError("KOMPAS_SOURCE_PATH_MISMATCH")
        return expected

    official, op = {}, None
    official_status = "FAILED_BINDING"
    try:
        p, _ = read(src + "official/LATEST_COMPASS.json")
        path = expected_path(p, "compass_id", "compass_path", "official/daily", r"CMP-20\d{6}-[a-f0-9]{12}")
        value, raw = read(path)
        validate_leaf(value, "compass_sha256", p.get("compass_sha256"))
        if (p.get("contract") != "OFFICIAL_DAILY_COMPASS_LATEST_POINTER_v1"
                or value.get("contract") != "OFFICIAL_DAILY_COMPASS_v1"
                or p.get("compass_content_sha256") != raw
                or any(p.get(k) != value.get(k) for k in ("compass_id", "issued_at_utc", "data_status"))):
            raise ValueError("KOMPAS_OFFICIAL_BINDING_MISMATCH")
        official, op = value, p
        official_status = "BOUND_CURRENT" if _official_current(official, op, now) else "BOUND_NOT_CURRENT"
    except (IntegrityError, KeyError, TypeError, ValueError):
        pass

    # This optional risk proof is from the Official packet's original CN package,
    # not from the Strategic package or the current public forecast on another clock.
    bound_weekly_risk = None
    freshness = official.get("risk_freshness")
    if official_status == "BOUND_CURRENT" and isinstance(freshness, Mapping) and freshness.get("status") == "FRESH":
        try:
            binding = official["source_bindings"]["cycle_navigator"]
            year, week, issue = (binding[key] for key in ("iso_year", "iso_week", "issue_number"))
            if (binding.get("status") != "PASS" or binding.get("decision_projection_source") != "MACHINE_PACKAGE"
                    or any(type(v) is not int for v in (year, week, issue))):
                raise ValueError("KOMPAS_RISK_WEEK_BINDING_INVALID")
            datetime.fromisocalendar(year, week, 1)
            directory = f"05_CYCLE_NAVIGATOR/weekly/{year:04d}/W{week:02d}"
            path = directory + "/CYCLE_NAVIGATOR_MACHINE_PACKAGE.json"
            expected = binding["machine_package"]
            if expected.get("path") != path:
                raise ValueError("KOMPAS_RISK_PACKAGE_PATH_MISMATCH")
            p_week, _ = read(directory + "/CYCLE_NAVIGATOR_DELIVERY_POINTER.json")
            p_source, digest = read(path, canonical_bytes=False)
            if (p_week.get("contract") != "CYCLE_NAVIGATOR_DELIVERY_POINTER_v1"
                    or p_week.get("week_dir") != directory
                    or any(type(p_week.get(key)) is not int or p_week[key] != v for key, v in
                           (("iso_year", year), ("iso_week", week), ("issue_number", issue)))
                    or p_source.get("contract") != "CYCLE_NAVIGATOR_MACHINE_PACKAGE_v1"
                    or any(type(p_source.get(key)) is not int or p_source[key] != p_week.get(key)
                           for key in ("issue_number", "public_issue_number"))
                    or p_source.get("status") not in ("OK", "DEGRADED")
                    or p_source.get("status") != p_week.get("status")
                    or digest != p_week.get("machine_package_sha256")
                    or digest != expected.get("content_sha256")):
                raise ValueError("KOMPAS_RISK_PACKAGE_CUSTODY_MISMATCH")
            bound_weekly_risk = (p_source, digest)
        except (IntegrityError, AttributeError, KeyError, TypeError, ValueError, OverflowError):
            pass

    # A rejected Strategic source must never suppress an independently
    # validated Official source, or change its action. The converse also holds.
    strategic, sp = None, {}
    strategic_status, cn_status = "FAILED_BINDING", None
    try:
        p, _ = read(src + "strategic/LATEST_STRATEGIC_COMPASS.json")
        path = expected_path(p, "anchor_id", "anchor_path", "strategic/anchors", r"SC-20\d{6}-[a-f0-9]{12}")
        value, _ = read(path)
        validate_leaf(value, "anchor_sha256", p.get("anchor_sha256"))
        context = _strategic_context(p, value, now)
        if not context:
            raise ValueError("KOMPAS_STRATEGIC_CONTEXT_UNAVAILABLE")
        sources = value["source_bindings"]
        cn, prev = sources["cycle_navigator"], sources["official_compass"]
        if not isinstance(cn, Mapping) or not isinstance(prev, Mapping):
            raise ValueError("KOMPAS_STRATEGIC_SOURCE_BINDINGS_INVALID")
        year, week = cn.get("iso_year"), cn.get("iso_week")
        if type(year) is not int or type(week) is not int:
            raise ValueError("KOMPAS_CN_WEEK_INVALID")
        monday = datetime.fromisocalendar(year, week, 1)
        directory = f"05_CYCLE_NAVIGATOR/weekly/{monday.isocalendar().year}/W{week:02d}"
        path = directory + "/CYCLE_NAVIGATOR_MACHINE_PACKAGE.json"
        if cn.get("path") != path:
            raise ValueError("KOMPAS_CN_PATH_MISMATCH")
        week_ptr, _ = read(directory + "/CYCLE_NAVIGATOR_DELIVERY_POINTER.json")
        package, raw = read(path, canonical_bytes=False)
        if (week_ptr.get("contract") != "CYCLE_NAVIGATOR_DELIVERY_POINTER_v1"
                or week_ptr.get("week_dir") != directory
                or package.get("contract") != "CYCLE_NAVIGATOR_MACHINE_PACKAGE_v1"
                or not isinstance(package.get("decision_projection"), dict)
                or any(type(cn.get(k)) is not int or week_ptr.get(k) != cn[k]
                       for k in ("iso_year", "iso_week", "issue_number", "public_issue_number"))
                or any(week_ptr.get(k) != package.get(k) for k in ("issue_number", "public_issue_number", "status"))
                or raw != week_ptr.get("machine_package_sha256")
                or raw != p.get("cn_expected_package_sha256") or raw != cn.get("expected_package_sha256")):
            raise ValueError("KOMPAS_CN_CUSTODY_MISMATCH")
        issued = _parse_utc(value.get("issued_at_utc"))
        prev_id, prev_path = prev.get("compass_id"), prev.get("path")
        match = re.fullmatch(
            re.escape(src) + r"official/daily/\d{4}/\d{2}/\d{2}/(CMP-20\d{6}-[a-f0-9]{12})\.json",
            prev_path if isinstance(prev_path, str) else "")
        if not match or match[1] != prev_id:
            raise ValueError("KOMPAS_STRATEGIC_OFFICIAL_PATH_INVALID")
        previous, raw = read(prev_path)
        if (raw != prev.get("sha256") or previous.get("compass_id") != prev_id
                or previous.get("contract") != "OFFICIAL_DAILY_COMPASS_v1"
                or _parse_utc(previous.get("issued_at_utc")) > issued):
            raise ValueError("KOMPAS_STRATEGIC_OFFICIAL_BINDING_MISMATCH")
        bound_status = package.get("status")
        if bound_status not in ("OK", "DEGRADED", "UNAVAILABLE"):
            raise ValueError("KOMPAS_CN_STATUS_INVALID")
        strategic, sp = value, p
        cn_status = bound_status
        strategic_status = "BOUND_CONTEXT_ONLY"
    except (IntegrityError, KeyError, TypeError, ValueError):
        pass

    weekly_status, outcome_count = "UNAVAILABLE", 0
    try:
        weekly, weekly_status, outcome_count = _render_original_weekly_ranges(read, now, _read_hourly)
    except (IntegrityError, KeyError, TypeError, ValueError, OverflowError):
        weekly = "\n## Prisintervaller · Cycle Navigator\nIkke tilgængelig: ingen verificeret original udstedelse for visningen.\n"
    output = render_chat(ledger, official, official_pointer=op, as_of_utc=as_of_utc,
                         analyst=analyst, strategic_anchor=strategic, strategic_pointer=sp,
                         interpretation=interpretation, _bound_weekly_risk=bound_weekly_risk)
    return output + weekly, {"commit_sha": snapshot.commit_sha, "official_status": official_status,
                             "strategic_status": strategic_status, "source_package_status": cn_status,
                             "weekly_range_status": weekly_status, "weekly_outcome_count": outcome_count}



def render_from_canonical_main(prompt: str, *, resolve_main: RefResolver, read_object: Reader,
                               as_of_utc: str, analyst: Mapping[str, Any] | None = None,
                               interpretation: str = "Ingen uafhængig prognose konkluderet.",
                               snapshot_observed_at_utc: str | None = None
                               ) -> tuple[str, dict[str, Any]]:
    """Adapter for the existing repository-aware chat caller, not an issuer.

    The caller must resolve native Archive main and obtain Git objects from
    that authenticated source. No prompt-provided ref, cached fallback, local
    checkout override, or write/dispatch path is accepted here. Outcomes
    additionally require the time the authenticated main was actually read.
    An old evaluation cannot use a later capture or fill an unfinished day.
    """
    def bound_reader(path: str, ref: str) -> GitHubObject:
        obj = read_object(path, ref)
        if (not isinstance(obj, GitHubObject) or not isinstance(obj.raw, bytes)
                or obj.path != path or obj.commit_sha != ref):
            raise IntegrityError("GITHUB_SOURCE_READ_FAIL", "invalid_git_object")
        hashed = hashlib.sha1(f"blob {len(obj.raw)}\0".encode(), usedforsecurity=False)
        hashed.update(obj.raw)
        if obj.git_blob_sha != hashed.hexdigest():
            raise IntegrityError("GITHUB_SOURCE_READ_FAIL", "git_blob_bytes_mismatch")
        return obj

    snapshot = PinnedGitHubSnapshot.open("Donh91/Investering-Framework-Archive-v1", resolve_main, bound_reader)
    # The observer supplies the time of its trusted ref read, not the
    # committer timestamp on an arbitrary snapshot or a price-bar clock.
    try:
        observed = _parse_utc(snapshot_observed_at_utc)
    except ValueError:
        observed = None
    known = observed is not None and observed <= _parse_utc(as_of_utc)

    def read_hourly(path: str, day: datetime) -> dict[str, float]:
        if observed is None:  # unreachable from the admitted caller
            return {}
        try:
            return _source_day_closes(bound_reader(path, snapshot.commit_sha).raw, day, observed)
        except IntegrityError:
            raise
        except Exception as exc:
            raise IntegrityError("GITHUB_SOURCE_READ_FAIL", "hourly_unavailable") from exc

    return render_canonical_chat(prompt, snapshot, as_of_utc=as_of_utc, analyst=analyst,
                                 interpretation=interpretation, _read_hourly=read_hourly if known else None)

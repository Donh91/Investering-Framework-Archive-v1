#!/usr/bin/env python3
"""Event-driven Compass refresh admission.

This watcher does not create a forecast or trading signal. It decides whether
new canonical owner evidence is material enough to request a fresh Official
Compass between the two scheduled daily freezes.

Materiality reuses existing framework semantics:
- a change in accepted Compass action / directional state / capitalization ladder,
- a change in fail-closed data health,
- Entry Signal's existing HOT classification,
- a symmetric downside reuse of the same registered HOT magnitudes, for
  reassessment only (never as a buy/sell threshold).

A heat episode triggers once, then rearms after NORMAL. Action/health/ladder
changes are not suppressed by the heat episode. Same-source dispatches are
deduplicated. If required owner freshness is stale, this watcher requests a
fresh Hourly Sequence first and defers Compass materiality until the canonical
owner chain has rebuilt from fresh evidence.

A separate P1 SHADOW block (see the constants below) records would-trigger
receipts and a per-bar decision ledger under shadow_p1/. It has no authority
and never changes the live decision.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import math
import os
import sys
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from pathlib import Path
from typing import Any, Mapping

SCRIPTS_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = SCRIPTS_ROOT.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.data_ping import native_handlekompas as nh

AUTO_POINTER = Path("04_MARKET_LEARNING/entry_signals/auto_market_state/LATEST.json")
COMPASS_POINTER = Path("04_MARKET_LEARNING/handlekompas/official/LATEST_COMPASS.json")
ENTRY_LATEST = Path("04_MARKET_LEARNING/entry_signals/LATEST.json")
HOURLY_POINTER = Path("03_DAILY_CAPTURE_LOGS/hourly/LATEST.json")
DEFAULT_ROOT = Path("04_MARKET_LEARNING/handlekompas/event_refresh")
CONTRACT = "COMPASS_EVENT_REFRESH_DECISION_v1"
PUBLIC_CONTRACT = "PUBLIC_COMPASS_EVENT_STATUS_v1"
STATE_CONTRACT = "COMPASS_EVENT_REFRESH_STATE_v1"
HOURLY_OWNER_LIVENESS_MAX_AGE_SECONDS = 65 * 60  # Existing live-anchor source rule.
REQUEST_RETRY_SECONDS = 20 * 60
NON_PROTECTIVE_COOLDOWN_SECONDS = 3 * 60 * 60
SCHEDULE_PROXIMITY_SECONDS = 30 * 60
# Delay window is a dispatch-liveness grace period, NOT a forecast backdate.
MISSING_SLOT_GRACE_SECONDS = 45 * 60
# Source-continuity re-issue: when the ORIGINAL Official freshness deadline is
# within the lead window AND a genuinely newer completed market hour exists,
# request a current-time reassessment. It never extends a deadline, never
# backdates a forecast and never re-issues over the same observation hour.
# First owner-approved as a 22-31 Oct bridge (708e08df). The bounded end date
# made Kompas validity fall from ~80 % to ~47 % of the time after 1 Nov
# (Bridge FABLE52-SHIPPABLE T5 P-1a). SOURCE_CONTINUITY_END = None keeps the
# same rule standing; set a date again to re-bound it (rollback: date(2026, 11, 1)).
SOURCE_CONTINUITY_START = date(2026, 10, 22)
SOURCE_CONTINUITY_END: date | None = None
SOURCE_CONTINUITY_LEAD_SECONDS = 75 * 60
ACTION_RANK = {
    "HOLD_WAIT_DATA_DEGRADED": 0,
    "HOLD_DEFENSIVE_WAIT": 1,
    "HOLD_WAIT": 2,
    "PREPARE": 3,
    "GRADUATED_TOPUP_ACTIVE": 4,
}
LADDER_RANK = {"UNAVAILABLE": -1, "HARD_WAIT": 0, "WAIT": 1, "HOLD": 2, "PREPARE": 3, "DEPLOY": 4}

# ---------------------------------------------------------------------------
# P1 SHADOW: react faster to an observed fall (shadow-first, free).
# Source: Bridge CRASH-POSTMORTEM-20261203 SYNTHESIS section 3 P1 (Bridge
# 166bf3f7) and the DOT offline replay (INPUT-DOT-W49). Owners #1553 / #1827.
#
# SHADOW ONLY. Everything below writes "would-trigger" receipts and a decision
# ledger under <output_root>/shadow_p1/ and nothing else. It never changes the
# live decision returned by evaluate(), STATE.json, LATEST.json, runs/ or
# PUBLIC_STATUS.json; never dispatches; never notifies a user; never makes a
# paid call; never changes a published Compass state. Thresholds are the
# existing registered heat magnitudes; nothing here is tuned to 3 December.
#
# KILL RULE (pre-registered in SYNTHESIS P1; evaluated over 8 forward weeks
# from the first shadow receipt, by the owner, never automatically):
#   kill PRICE_ONLY_PRIOR24H_PEAK_5PCT if EITHER
#   (a) it fires more than 2 times in any week without a further BTC fall of
#       at least 1.5 % within 12 h of the firing, OR
#   (b) in at least 80 % of joint firings (this cause and the existing heat
#       gate both fire in the same episode) it leads the existing heat gate by
#       less than 30 minutes.
#   The decision ledger (R2) records the live gate next to the shadow once per
#   (bar_open, cause), so later live heat transitions within a bar are kept and
#   (a) and (b) can be scored from committed rows (KOM-01 P2-2, WO-CN2-01).
#   Locked registrations: 06_RESEARCH_LAB/scoreboard_1596/registrations/
#   P1_GATE_4W_v1.json (G4 gate) and P1_KILL_8W_v1.json (this kill rule).
# Rollback: revert the PR that added this block; the shadow files are inert.
# ---------------------------------------------------------------------------
HOURLY_ROOT = Path("03_DAILY_CAPTURE_LOGS/hourly")
BREADTH_LATEST = Path("03_DAILY_CAPTURE_LOGS/breadth_rich/LATEST.json")
SHADOW_P1_DIR = "shadow_p1"
SHADOW_STATE_CONTRACT = "COMPASS_EVENT_SHADOW_P1_STATE_v1"
SHADOW_RECEIPT_CONTRACT = "COMPASS_EVENT_SHADOW_WOULD_TRIGGER_v1"
DECISION_LEDGER_CONTRACT = "COMPASS_EVENT_REFRESH_DECISION_LEDGER_ROW_v1"
P1_CAUSE = "PRICE_ONLY_PRIOR24H_PEAK_5PCT"
HEAT_ENTERED_CAUSE = "SHADOW_HEAT_DOWNSIDE_ENTERED"
HEAT_ESCALATION_CAUSE = "SHADOW_HEAT_DOWNSIDE_ESCALATION"
# M6 Lane C price-only comparator (06_RESEARCH_LAB/m6_protocols/
# 2026-10-06__M6_EVENT_OUTCOME_CONTRACT_v1.md): "first hourly close >=5 %
# below running peak", with the running peak taken over the prior 24 completed
# hourly closes (as in the Bridge base-rate census). BTC only, as replayed.
# Re-arm: "first" close means one firing per excursion; the cause re-arms only
# after an OBSERVED close back above the line (missing/unknown never re-arms),
# the same observed-false rule as the heat episode in this file.
P1_DRAWDOWN_PCT = -5.0
P1_PEAK_WINDOW_HOURS = 24
# Existing registered heat magnitudes, reused symmetrically (see heat_state).
HEAT_BTC_DOWNSIDE_PCT = -8.0
HEAT_ETH_DOWNSIDE_PCT = -12.0
HEAT_MEDIAN_DOWNSIDE_PCT = -4.0
# Pre-registered heat-input freshness limit for the Top-100 breadth median
# (Bridge track C suggestion of about 65 min). A NEW, SEPARATE rule: it is not
# the 10,800 s recovery/owner TTL and not the 5 h breadth watchdog. The median
# is usable only when its own source age is strictly below this limit; at or
# above it the leg reads HEAT_INPUT_STALE (UNKNOWN, never NORMAL); a missing
# value or clock reads UNKNOWN.
HEAT_INPUT_FRESHNESS_MAX_AGE_SECONDS = 65 * 60


def read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text())


def parse_utc(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.utcoffset() is None:
        return None
    return dt.astimezone(timezone.utc)


def hourly_source_liveness(pointer: Mapping[str, Any] | None, now: datetime) -> dict[str, Any]:
    """Mirror the EXISTING 65m Hourly observed-window gate, not 3h Compass TTL.

    This is a read-only recovery trigger, never approval of a market signal or
    an original price forecast. An absent, incomplete or future-dated pointer
    must request source recovery rather than issue fresh Compass over old bars.
    """
    if not isinstance(pointer, Mapping) or pointer.get("contract") != "HOURLY_SEQUENCE_LATEST_POINTER_v2_2":
        return {"status": "STALE", "reason": "HOURLY_POINTER_UNVERIFIED"}
    if pointer.get("status") != "COMPLETE":
        return {"status": "STALE", "reason": "HOURLY_WINDOW_NOT_COMPLETE"}
    expected = pointer.get("requested_hours")
    fields = ("spot_complete_hours", "spot_flow_complete_hours",
              "derivatives_oi_complete_hours", "long_short_complete_hours")
    if type(expected) is not int or expected <= 0 or any(
        type(pointer.get(k)) is not int or pointer[k] < expected for k in fields
    ):
        return {"status": "STALE", "reason": "HOURLY_WINDOW_COVERAGE_UNVERIFIED"}
    end = parse_utc(pointer.get("window_end_utc"))
    retrieved = parse_utc(pointer.get("retrieved_at_utc"))
    if end is None or retrieved is None or retrieved < end or retrieved > now:
        return {"status": "STALE", "reason": "HOURLY_SOURCE_CLOCK_UNVERIFIED"}
    age = (now - end).total_seconds()
    if not 0 <= age <= HOURLY_OWNER_LIVENESS_MAX_AGE_SECONDS:
        return {"status": "STALE", "reason": "HOURLY_OBSERVATION_OLDER_THAN_65M",
                "age_seconds": age}
    return {"status": "PASS", "reason": "HOURLY_OBSERVATION_FRESH",
            "age_seconds": age}


def finite(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    out = float(value)
    return out if out == out and out not in (float("inf"), float("-inf")) else None


def heat_state(entry: Mapping[str, Any]) -> tuple[str, dict[str, Any]]:
    snap = entry.get("market_snapshot") if isinstance(entry.get("market_snapshot"), Mapping) else {}
    btc = finite(snap.get("btc_return_24h_pct"))
    eth = finite(snap.get("eth_return_24h_pct"))
    median = finite(snap.get("median_return_24h_pct"))
    existing_hot = str(entry.get("execution_temperature") or "NORMAL") == "HOT"

    # Existing owner magnitudes are +8% BTC, +12% ETH, +4% median Top-100.
    # Downside uses the same magnitudes symmetrically for refresh admission only.
    downside_hot = (
        (btc is not None and btc <= -8.0)
        or (eth is not None and eth <= -12.0)
        or (median is not None and median <= -4.0)
    )
    if downside_hot:
        state = "HOT_DOWNSIDE_REASSESSMENT"
    elif existing_hot:
        state = "HOT_UPSIDE_REASSESSMENT"
    else:
        state = "NORMAL"
    return state, {
        "btc_return_24h_pct": btc,
        "eth_return_24h_pct": eth,
        "median_return_24h_pct": median,
        "existing_entry_temperature": entry.get("execution_temperature"),
        "downside_semantics": "SYMMETRIC_REUSE_OF_EXISTING_HEAT_MAGNITUDES_EVENT_ONLY",
    }


def _ladder_status(rows: Any) -> list[tuple[str, str]]:
    if not isinstance(rows, list):
        return []
    out: list[tuple[str, str]] = []
    for row in rows:
        if isinstance(row, Mapping):
            out.append((str(row.get("segment") or ""), str(row.get("status") or "")))
    return out


def _age_seconds(now: datetime, value: Any) -> float | None:
    dt = parse_utc(value)
    if dt is None:
        return None
    age = (now - dt).total_seconds()
    return age if age >= 0 else None


def _ladder_more_defensive(previous: Any, current: Any) -> bool:
    prev = dict(_ladder_status(previous))
    cur = dict(_ladder_status(current))
    for segment, current_status in cur.items():
        previous_status = prev.get(segment)
        if previous_status is None:
            continue
        if LADDER_RANK.get(current_status, 0) < LADDER_RANK.get(previous_status, 0):
            return True
    return False


def _ladder_materially_changed(previous: Any, current: Any) -> bool:
    """Ignore schema-only fail-closed rung additions while preserving real changes."""
    prev = dict(_ladder_status(previous))
    cur = dict(_ladder_status(current))
    for segment in prev.keys() & cur.keys():
        if prev[segment] != cur[segment]:
            return True
    for segment in cur.keys() - prev.keys():
        if cur[segment] != "UNAVAILABLE":
            return True
    for segment in prev.keys() - cur.keys():
        if prev[segment] != "UNAVAILABLE":
            return True
    return False


def _seconds_to_next_scheduled_compass(now: datetime) -> float:
    cph = ZoneInfo("Europe/Copenhagen")
    local = now.astimezone(cph)
    candidates = [
        local.replace(hour=8, minute=17, second=0, microsecond=0),
        local.replace(hour=20, minute=17, second=0, microsecond=0),
    ]
    for candidate in candidates:
        if candidate >= local:
            return (candidate - local).total_seconds()
    tomorrow = (local + timedelta(days=1)).replace(hour=8, minute=17, second=0, microsecond=0)
    return (tomorrow - local).total_seconds()


def _missing_scheduled_freeze(now: datetime, issued_at: Any) -> str | None:
    """Return a missed local scheduled slot using only source issue time.

    This is NOT verification of GitHub workflow execution, user delivery or
    historical publication. It only admits a current-time refresh request when
    the latest immutable Compass issue predates a due investor-facing slot.
    """
    original_issue = parse_utc(issued_at)
    if original_issue is None:
        return None  # Missing/invalid immutable time cannot prove a miss.
    cph = now.astimezone(ZoneInfo("Europe/Copenhagen"))
    # The first post-midnight watcher must still notice yesterday's
    # missed evening slot; otherwise the date rollover masks a real outage.
    previous_day = cph - timedelta(days=1)
    slots = (
        ("PREVIOUS_EVENING", previous_day.replace(hour=20, minute=17, second=0, microsecond=0)),
        ("MORNING", cph.replace(hour=8, minute=17, second=0, microsecond=0)),
        ("EVENING", cph.replace(hour=20, minute=17, second=0, microsecond=0)),
    )
    overdue = [
        (name, slot) for name, slot in slots
        if cph >= slot + timedelta(seconds=MISSING_SLOT_GRACE_SECONDS)
    ]
    if not overdue:
        return None
    name, due_at = overdue[-1]
    return name if original_issue < due_at.astimezone(timezone.utc) else None


def _official_source_expiry(compass: Mapping[str, Any], now: datetime) -> datetime | None:
    """Strictest verified ORIGINAL Official owner freshness deadline.

    Uses only timestamps and SLAs already frozen in the Official Compass.
    An unrelated newer auto packet cannot extend those original clocks.
    """
    if str(compass.get("data_status") or "") != "OK":
        return None
    owner = nh.nested(compass, "source_bindings", "auto_market_state", "freshness")
    if not isinstance(owner, Mapping) or owner.get("status") != "PASS":
        return None
    checks = owner.get("checks")
    if not isinstance(checks, list) or not checks:
        return None
    issued = parse_utc(compass.get("issued_at_utc"))
    if issued is None or issued > now:
        return None
    deadlines = []
    for row in checks:
        if not isinstance(row, Mapping) or row.get("status") != "PASS":
            return None
        stamp = parse_utc(row.get("timestamp"))
        sla = row.get("max_age_seconds")
        if (stamp is None or stamp > issued or isinstance(sla, bool)
                or not isinstance(sla, (int, float)) or not 0 < sla <= 86400):
            return None
        deadlines.append(stamp + timedelta(seconds=sla))
    deadline = min(deadlines)
    return deadline if issued <= deadline else None


def _continuity_active(now: datetime) -> bool:
    """True inside the continuity window; open-ended when END is None."""
    local_day = now.astimezone(ZoneInfo("Europe/Copenhagen")).date()
    if local_day < SOURCE_CONTINUITY_START:
        return False
    return SOURCE_CONTINUITY_END is None or local_day < SOURCE_CONTINUITY_END


def _public_refresh_message(cause_codes: Any) -> str:
    """Distinguish missed scheduled output from a genuine market event."""
    causes = set(cause_codes or [])
    if causes & {"PROTECTION_STATE_CHANGED", "REENTRY_REVIEW_OPENED"}:
        return "Protection or re-entry state changed. Compass reassessment is in progress."
    if causes - {"PRIOR_REQUEST_NOT_BOUND_RETRY"} == {"SCHEDULED_FREEZE_MISSING"}:
        return (
            "Scheduled Compass update missed. A fresh current-time reassessment "
            "has been requested; this does not indicate a new market move "
            "or a delivered forecast."
        )
    if causes - {"PRIOR_REQUEST_NOT_BOUND_RETRY"} == {"OFFICIAL_SOURCE_REFRESH_DUE"}:
        return (
            "Official Compass source freshness is near expiry. A current-time "
            "reassessment was requested from fresh owner evidence; "
            "this does not imply a material market move or new action."
        )
    return "Material market move or decision-state change detected. Compass reassessment is in progress."


def _protective_transition(
    *, latest_compass: Mapping[str, Any], current_data_status: str,
    current_action: str, current_market: Mapping[str, Any], current_ladder: Any,
    heat: str, last_heat: str,
) -> bool:
    previous_status = str(latest_compass.get("data_status") or "")
    if previous_status != current_data_status:
        return True
    previous_action = str(latest_compass.get("action_now") or "")
    if ACTION_RANK.get(current_action, 0) < ACTION_RANK.get(previous_action, 0):
        return True
    previous_market = latest_compass.get("market_now") if isinstance(latest_compass.get("market_now"), Mapping) else {}
    if str(current_market.get("directional_state") or "") == "BEARISH" and str(previous_market.get("directional_state") or "") != "BEARISH":
        return True
    if _ladder_more_defensive(latest_compass.get("capitalization_ladder"), current_ladder):
        return True
    # Persistent downside heat is not a new protective transition: an
    # accepted same-source missed-slot request must retain in-flight dedupe.
    if heat == "HOT_DOWNSIDE_REASSESSMENT" and heat != last_heat:
        return True
    return False


def _bound_cn_context_sha(binding: Any) -> str | None:
    """Identity of an admitted CN projection; legacy/incomplete bindings are unknown."""
    if not isinstance(binding, Mapping) or binding.get("status") != "PASS":
        return None
    machine = nh.nested(binding, "machine_package", "content_sha256")
    addendum = nh.nested(binding, "decision_projection_addendum", "content_sha256")
    source = binding.get("decision_projection_source")
    issue = binding.get("issue_number")
    def valid_sha(value: Any) -> bool:
        return isinstance(value, str) and len(value) == 64 and all(x in "0123456789abcdef" for x in value)
    if not valid_sha(machine) or isinstance(issue, bool) or not isinstance(issue, (int, str)) or not str(issue).strip():
        return None
    if source == "MACHINE_PACKAGE":
        addendum = None
    elif source != "HASH_BOUND_COMPATIBILITY_ADDENDUM" or not valid_sha(addendum):
        return None
    return nh.digest(nh.canon({
        "machine_package_sha256": machine,
        "projection_addendum_sha256": addendum,
        "projection_source": source,
        "issue_number": issue,
    }))


def evaluate(
    *,
    auto_state: Mapping[str, Any],
    auto_pointer: Mapping[str, Any],
    latest_compass: Mapping[str, Any],
    entry_latest: Mapping[str, Any],
    prior_state: Mapping[str, Any] | None,
    cn_package: Mapping[str, Any] | None,
    cn_binding: Mapping[str, Any] | None,
    now: datetime,
    hourly_pointer: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    prior_state = prior_state or {}
    source_sha = str(auto_pointer.get("packet_sha256") or auto_state.get("packet_sha256") or "")
    compass_source_sha = str(
        nh.nested(latest_compass, "source_bindings", "auto_market_state", "packet_sha256") or ""
    )
    heat, heat_detail = heat_state(entry_latest)

    if not source_sha:
        return {
            "contract": CONTRACT,
            "evaluated_at_utc": nh.iso(now) if hasattr(nh, "iso") else now.isoformat().replace("+00:00", "Z"),
            "dispatch": False,
            "upstream_refresh_required": False,
            "reason": "AUTO_STATE_SOURCE_SHA_MISSING",
            "heat_state": heat,
            "heat_detail": heat_detail,
        }

    # Separate the Hourly observation SLA from the upstream decision packet's
    # longer TTL. The existing 65m live-anchor check may report STALE while the
    # Compass owner_freshness still says PASS (observed 26 Oct 21:38 UTC).
    # Do not reissue Compass over stale bars or substitute synthetic forecasts.
    if hourly_pointer is not None:
        hourly = hourly_source_liveness(hourly_pointer, now)
        if hourly["status"] != "PASS":
            return {
                "contract": CONTRACT,
                "evaluated_at_utc": now.isoformat().replace("+00:00", "Z"),
                "dispatch": False,
                "upstream_refresh_required": True,
                "reason": "HOURLY_OWNER_OBSERVATION_STALE",
                "hourly_source_reason": hourly["reason"],
                "hourly_source_age_seconds": hourly.get("age_seconds"),
                "source_packet_sha256": source_sha,
                "latest_compass_source_packet_sha256": compass_source_sha or None,
                "heat_state": heat,
                "heat_detail": heat_detail,
                "authority": {
                    "portfolio_execution": False,
                    "forecast_change": False,
                    "market_threshold_change": False,
                    "purpose": "REQUEST_EXISTING_HOURLY_RECOVERY_BEFORE_COMPASS_REASSESSMENT",
                },
            }

    owner_freshness = nh.owner_freshness(auto_state, now)
    if str(owner_freshness.get("status") or "") != "PASS":
        return {
            "contract": CONTRACT,
            "evaluated_at_utc": now.isoformat().replace("+00:00", "Z"),
            "dispatch": False,
            "upstream_refresh_required": True,
            "reason": "UPSTREAM_OWNER_FRESHNESS_STALE",
            "source_packet_sha256": source_sha,
            "latest_compass_source_packet_sha256": compass_source_sha or None,
            "owner_freshness_status": owner_freshness.get("status"),
            "owner_freshness_reasons": list(owner_freshness.get("reasons") or []),
            "heat_state": heat,
            "heat_detail": heat_detail,
            "authority": {
                "portfolio_execution": False,
                "forecast_change": False,
                "market_threshold_change": False,
                "purpose": "REQUEST_FRESH_OWNER_EVIDENCE_BEFORE_COMPASS_REASSESSMENT",
            },
        }

    missing_freeze = _missing_scheduled_freeze(now, latest_compass.get("issued_at_utc"))
    cn_ok = isinstance(cn_package, Mapping) and str((cn_binding or {}).get("status") or "") == "PASS"
    cn_context_sha = _bound_cn_context_sha(cn_binding) if cn_ok else None
    prior_cn_context_sha = _bound_cn_context_sha(nh.nested(latest_compass, "source_bindings", "cycle_navigator"))
    cn_only_change = bool(
        source_sha == compass_source_sha and missing_freeze is None
        and cn_context_sha is not None and prior_cn_context_sha is not None
        and cn_context_sha != prior_cn_context_sha
    )
    # Matching source hashes normally suppress duplicate work. Exception:
    # a genuinely missed scheduled publication is a separate liveness event,
    # even when its last source packet remains time-valid. Freshness and CN
    # admission gates still apply below; no source/forecast is backdated.
    if source_sha == compass_source_sha and missing_freeze is None and not cn_only_change:
        return {
            "contract": CONTRACT,
            "evaluated_at_utc": now.isoformat().replace("+00:00", "Z"),
            "dispatch": False,
            "upstream_refresh_required": False,
            "reason": "LATEST_COMPASS_ALREADY_BINDS_CURRENT_OWNER_PACKET",
            "source_packet_sha256": source_sha,
            "heat_state": heat,
            "heat_detail": heat_detail,
        }

    last_request_at = prior_state.get("last_request_at_utc") or prior_state.get("last_dispatch_at_utc")
    last_request_age = _age_seconds(now, last_request_at)
    last_requested_source = str(
        prior_state.get("last_requested_source_sha")
        or prior_state.get("last_dispatched_source_sha")
        or ""
    )
    latest_issued = parse_utc(latest_compass.get("issued_at_utc"))
    # A source hash can legitimately stay identical between a pre-slot issue
    # and the overdue investor-facing freeze. Missing scheduled publication is
    # an independent liveness reason, so an accepted recovery request must be
    # tracked as in-flight/retry even if source bytes have not changed.
    # Bind the same-source exception to THIS source's recorded request so an
    # unrelated older request cannot manufacture a retry.
    same_source_missed_request = (
        source_sha == compass_source_sha
        and missing_freeze is not None
        and last_requested_source == source_sha
    )
    same_source_cn_request = bool(
        cn_only_change and last_requested_source == source_sha
        and prior_state.get("last_requested_cn_context_sha256") == cn_context_sha
    )
    request_unbound = bool(
        last_request_age is not None
        and (latest_issued is None or latest_issued < parse_utc(last_request_at))
        and (source_sha != compass_source_sha or same_source_missed_request or same_source_cn_request)
    )
    request_in_flight = bool(request_unbound and last_request_age < REQUEST_RETRY_SECONDS)
    request_retry_due = bool(request_unbound and last_request_age >= REQUEST_RETRY_SECONDS)

    owner_ok = nh._health_ok(auto_state, now)
    current_data_status = "OK" if owner_ok and cn_ok else "DEGRADED"
    action = nh.action_context(auto_state, as_of=now)
    market = nh.derive_market_now(auto_state, action, as_of=now)
    ladder = nh.capitalization_ladder(auto_state, action, market, as_of=now)
    protection = nh.protection_tracker(
        auto_state, action, market, cn_package if cn_ok else None, as_of=now, prior_compass=latest_compass
    )

    # Standing source-continuity rule (see constants). Preserve the original
    # Official source clock and require genuinely newer completed market data.
    source_expiry = _official_source_expiry(latest_compass, now)
    continuity_active = _continuity_active(now)
    prior_open = parse_utc(nh.nested(latest_compass, "market_now", "market_observation_open_utc"))
    current_open = parse_utc(market.get("market_observation_open_utc"))
    expiry_due = bool(
        continuity_active and source_expiry is not None
        and source_expiry <= now + timedelta(seconds=SOURCE_CONTINUITY_LEAD_SECONDS)
        and current_data_status == "OK"
        and source_sha != compass_source_sha
        and prior_open is not None and current_open is not None
        and prior_open < current_open <= now
    )

    causes: list[str] = []
    if expiry_due:
        causes.append("OFFICIAL_SOURCE_REFRESH_DUE")
    if str(latest_compass.get("data_status") or "") != current_data_status:
        causes.append("DATA_HEALTH_CHANGED")
    if str(latest_compass.get("action_now") or "") != str(action.get("NOW") or ""):
        causes.append("ACTION_STATE_CHANGED")

    prior_market = latest_compass.get("market_now") if isinstance(latest_compass.get("market_now"), Mapping) else {}
    current_direction = str(market.get("directional_state") or "")
    prior_direction = str(prior_market.get("directional_state") or "")
    if (
        current_direction != "UNCHANGED_NO_NEW_OBSERVATION"
        and current_direction != prior_direction
    ):
        causes.append("MARKET_STATE_CHANGED")

    if _ladder_materially_changed(latest_compass.get("capitalization_ladder"), ladder):
        causes.append("CAPITALIZATION_LADDER_CHANGED")

    previous_protection = latest_compass.get("protection_tracker")
    if isinstance(previous_protection, Mapping):
        protection_keys = (
            "pullback_risk_state", "pullback_class", "distribution_risk",
            "eta_window", "confidence_quality", "reentry_state",
        )
        if tuple(previous_protection.get(k) for k in protection_keys) != tuple(protection.get(k) for k in protection_keys):
            causes.append("PROTECTION_STATE_CHANGED")
        if (
            str(protection.get("reentry_state") or "") == "REVIEW"
            and str(previous_protection.get("reentry_state") or "") != "REVIEW"
        ):
            causes.append("REENTRY_REVIEW_OPENED")

    last_heat = str(prior_state.get("last_heat_state") or "NORMAL")
    # Heat is a refresh accelerator only when the current owner evidence is
    # decision-eligible. Stale/degraded evidence must never manufacture a
    # "market move" event; health transitions are handled separately above.
    if current_data_status == "OK" and heat != "NORMAL" and heat != last_heat:
        causes.append("MARKET_HEAT_ENTERED")

    # A delayed GitHub cron job may terminate SUCCESS while its own slot gate
    # skips the freeze. The EXISTING hourly event watcher can request a fresh
    # current-time issue without pretending it was published at the missed slot.
    # Never manufacture a new release from unverified/stale owner data.
    if missing_freeze is not None and current_data_status == "OK":
        causes.append("SCHEDULED_FREEZE_MISSING")

    # A CN-only exception is not permission to re-credit unchanged Auto
    # momentum, heat, action or ladder as fresh evidence.
    if cn_only_change:
        causes = [x for x in causes if x in {"PROTECTION_STATE_CHANGED", "REENTRY_REVIEW_OPENED"}]
    if request_retry_due and causes:
        causes.insert(0, "PRIOR_REQUEST_NOT_BOUND_RETRY")

    current_action = str(action.get("NOW") or "")
    non_cn_protective = _protective_transition(
        latest_compass=latest_compass,
        current_data_status=current_data_status,
        current_action=current_action,
        current_market=market,
        current_ladder=ladder,
        heat=heat,
        last_heat=last_heat,
    )
    if cn_only_change:
        non_cn_protective = False
    protective = non_cn_protective
    protection_event_sha = None
    if isinstance(previous_protection, Mapping):
        old_risk = str(previous_protection.get("pullback_risk_state") or "NORMAL")
        new_risk = str(protection.get("pullback_risk_state") or "NORMAL")
        old_dist = str(previous_protection.get("distribution_risk") or "NONE")
        new_dist = str(protection.get("distribution_risk") or "NONE")
        dist_rank = {"NONE": 0, "WARNING": 1, "CONFIRMED": 2, "UNKNOWN": -1}
        cn_escalation = (
            cn_ok and owner_ok and (
                nh.PROTECTION_RANK.get(new_risk, -1) > nh.PROTECTION_RANK.get(old_risk, -1)
                or dist_rank.get(new_dist, -1) > dist_rank.get(old_dist, -1)
            )
        )
        if cn_escalation:
            protective = True
            # Same semantic escalation from the same outstanding Official
            # issue remains one event even if a new Auto packet arrives.
            if cn_context_sha is not None and latest_issued is not None:
                protection_event_sha = nh.digest(nh.canon({
                    "prior_compass_id": latest_compass.get("compass_id"),
                    "prior_issued_at": latest_compass.get("issued_at_utc"),
                    "old_risk": old_risk, "old_distribution": old_dist,
                    "new_risk": new_risk, "new_distribution": new_dist,
                    "new_class": protection.get("pullback_class"),
                }))
    same_pending_protection = bool(
        protection_event_sha is not None
        and protection_event_sha == prior_state.get("last_requested_protection_event_sha256")
        and last_request_age is not None and 0 <= last_request_age < REQUEST_RETRY_SECONDS
        and latest_issued is not None and latest_issued < parse_utc(last_request_at)
    )
    cooldown_age = last_request_age
    suppressed: list[str] = []
    reason = "NO_MATERIAL_CHANGE"
    dispatch = bool(causes)
    seconds_to_scheduled = _seconds_to_next_scheduled_compass(now)
    if dispatch and same_pending_protection and not non_cn_protective:
        suppressed = list(causes)
        dispatch = False
        reason = "PROTECTION_REQUEST_IN_FLIGHT"
    elif dispatch and request_in_flight and not protective:
        suppressed = list(causes)
        dispatch = False
        reason = "REQUEST_IN_FLIGHT"
    elif (
        dispatch
        and not protective
        and not expiry_due
        and not request_retry_due
        and 0 <= seconds_to_scheduled <= SCHEDULE_PROXIMITY_SECONDS
    ):
        suppressed = list(causes)
        dispatch = False
        reason = "SCHEDULED_SLOT_IMMINENT"
    elif (
        dispatch
        and not protective
        and not expiry_due
        and not request_retry_due
        and cooldown_age is not None
        and cooldown_age < NON_PROTECTIVE_COOLDOWN_SECONDS
    ):
        suppressed = list(causes)
        dispatch = False
        reason = "COOLDOWN_ACTIVE"
    elif dispatch:
        reason = "MATERIAL_REASSESSMENT_REQUIRED"

    return {
        "contract": CONTRACT,
        "evaluated_at_utc": now.isoformat().replace("+00:00", "Z"),
        "dispatch": dispatch,
        "upstream_refresh_required": False,
        "reason": reason,
        "cause_codes": causes if dispatch else [],
        "suppressed_cause_codes": suppressed,
        "protective_bypass": protective,
        "cooldown_seconds": NON_PROTECTIVE_COOLDOWN_SECONDS,
        "request_retry_seconds": REQUEST_RETRY_SECONDS,
        "scheduled_slot_proximity_seconds": SCHEDULE_PROXIMITY_SECONDS,
        "seconds_to_next_scheduled_compass": seconds_to_scheduled,
        "missing_scheduled_freeze": missing_freeze,
        "missing_freeze_observation_only": True,
        "temporary_source_continuity": {
            "active": continuity_active,
            "expiry_at_utc": source_expiry.isoformat().replace("+00:00", "Z") if source_expiry else None,
            "refresh_admitted": expiry_due,
            "expires_local_date": SOURCE_CONTINUITY_END.isoformat() if SOURCE_CONTINUITY_END else None,
            "policy": "BOUNDED_WINDOW" if SOURCE_CONTINUITY_END else "STANDING_UNTIL_REBOUNDED",
            "semantics": "SOURCE_FRESHNESS_MAINTENANCE_ONLY_NO_MARKET_OR_PORTFOLIO_ACTION",
        },
        "last_request_age_seconds": cooldown_age,
        "last_requested_source_sha": last_requested_source or None,
        "cn_context_sha256": cn_context_sha,
        "cn_only_context_change": cn_only_change,
        "protection_event_sha256": protection_event_sha,
        "source_packet_sha256": source_sha,
        "latest_compass_source_packet_sha256": compass_source_sha or None,
        "current_data_status": current_data_status,
        "current_action": current_action,
        "current_market_state": market,
        "current_ladder": _ladder_status(ladder),
        "current_protection_tracker": protection,
        "heat_state": heat,
        "heat_detail": heat_detail,
        "authority": {
            "portfolio_execution": False,
            "forecast_change": False,
            "market_threshold_change": False,
            "purpose": "EVENT_DRIVEN_REASSESSMENT_ADMISSION_ONLY",
        },
    }


SHADOW_AUTHORITY = {
    "user_notification": False,
    "paid_call": False,
    "compass_dispatch": False,
    "official_compass_change": False,
    "published_state_change": False,
    "portfolio_execution": False,
    "purpose": "SHADOW_WOULD_REQUEST_REASSESSMENT_ONLY",
}
SHADOW_KILL_RULE = (
    "Over 8 forward weeks, kill PRICE_ONLY_PRIOR24H_PEAK_5PCT if (a) it fires more than 2 times in a week "
    "without a further BTC fall of at least 1.5% within 12h, or (b) in at least 80% of joint firings it leads "
    "the existing heat gate by less than 30 minutes (Bridge CRASH-POSTMORTEM-20261203 SYNTHESIS P1)."
)
SHADOW_HEAT_LEGS = ("btc_24h_tape", "eth_24h_tape", "median_24h")


def _z(value: datetime | None) -> str | None:
    return value.isoformat().replace("+00:00", "Z") if value is not None else None


def _read_json_optional(path: Path) -> Any:
    """Plain read for shadow-only inputs: missing or malformed is None (fail closed)."""
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError, TypeError):
        return None


def _positive_float(value: Any) -> float | None:
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) and out > 0 else None


def load_hourly_tape(repo_root: Path, latest_open: datetime) -> tuple[dict[datetime, dict[str, float | None]], list[dict[str, str]]]:
    """BTC/ETH hourly closes keyed by bar OPEN from the committed hourly tape.

    Reads only bars opened in [latest_open - 24h, latest_open], so a tape file
    that already holds later bars can never leak them into this evaluation.
    `timestamp_utc` is the bar open (the bar closes one hour later);
    `source_window_end_utc` is not used because it is not a reliable bar clock.
    Conflicting duplicate rows for one bar remove that bar (fail closed).
    """
    first = latest_open - timedelta(hours=P1_PEAK_WINDOW_HOURS)
    rows: dict[datetime, dict[str, float | None]] = {}
    conflicts: set[datetime] = set()
    bindings: list[dict[str, str]] = []
    day = first.date()
    while day <= latest_open.date():
        rel = HOURLY_ROOT / f"{day:%Y}" / f"{day:%m}" / f"{day:%Y-%m-%d}.csv"
        path = repo_root / rel
        if path.exists():
            raw = path.read_bytes()
            bindings.append({"path": rel.as_posix(), "sha256": hashlib.sha256(raw).hexdigest()})
            for row in csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))):
                if row.get("spot_status") != "PASS":
                    continue
                opened = parse_utc(row.get("timestamp_utc"))
                if opened is None or opened.minute or opened.second or opened.microsecond:
                    continue
                if not first <= opened <= latest_open:
                    continue
                value = {"btc": _positive_float(row.get("btc_close")), "eth": _positive_float(row.get("eth_close"))}
                if opened in rows and rows[opened] != value:
                    conflicts.add(opened)
                rows[opened] = value
        day += timedelta(days=1)
    for opened in conflicts:
        rows.pop(opened, None)
    return rows, bindings


def _p1_observation(rows: Mapping[datetime, Mapping[str, Any]], latest_open: datetime) -> dict[str, Any]:
    """M6 Lane C comparator on BTC: latest close vs the max of the prior 24 closes."""
    current = (rows.get(latest_open) or {}).get("btc")
    prior = [latest_open - timedelta(hours=k) for k in range(P1_PEAK_WINDOW_HOURS, 0, -1)]
    closes = [(t, (rows.get(t) or {}).get("btc")) for t in prior]
    if current is None or any(c is None for _, c in closes):
        return {"status": "UNKNOWN", "reason": "HOURLY_TAPE_INCOMPLETE", "threshold_pct": P1_DRAWDOWN_PCT}
    peak_at, peak = max(closes, key=lambda item: item[1])
    drawdown = (current / peak - 1.0) * 100.0
    return {
        "status": "USABLE",
        "asset": "BTC",
        "bar_open_utc": _z(latest_open),
        "bar_close_utc": _z(latest_open + timedelta(hours=1)),
        "close": current,
        "prior24h_peak_close": peak,
        "prior24h_peak_bar_open_utc": _z(peak_at),
        "drawdown_from_prior24h_peak_pct": round(drawdown, 6),
        "threshold_pct": P1_DRAWDOWN_PCT,
        "below_line": drawdown <= P1_DRAWDOWN_PCT,
    }


def _tape_leg(rows: Mapping[datetime, Mapping[str, Any]], latest_open: datetime, asset: str, threshold: float) -> dict[str, Any]:
    """24h return from the hourly tape: latest close vs the close exactly 24 bars earlier."""
    reference_open = latest_open - timedelta(hours=24)
    current = (rows.get(latest_open) or {}).get(asset)
    reference = (rows.get(reference_open) or {}).get(asset)
    if current is None or reference is None:
        return {"status": "UNKNOWN", "reason": "HOURLY_TAPE_INCOMPLETE", "threshold_pct": threshold, "crossed": False}
    value = (current / reference - 1.0) * 100.0
    return {
        "status": "USABLE",
        "value_pct": round(value, 6),
        "threshold_pct": threshold,
        "crossed": value <= threshold,
        "bar_open_utc": _z(latest_open),
        "close": current,
        "reference_bar_open_utc": _z(reference_open),
        "reference_close": reference,
        "source": "HOURLY_TAPE",
    }


def breadth_median_leg(breadth: Any, binding: Mapping[str, Any] | None, now: datetime) -> dict[str, Any]:
    """Top-100 median 24h leg with its OWN source clock and age.

    Clock order mirrors rich-breadth-checkpoint: retrieved_at_utc,
    retrieval_timestamp, observation.retrieval_timestamp_utc. Usable only when
    age < HEAT_INPUT_FRESHNESS_MAX_AGE_SECONDS; at or above it the leg is
    HEAT_INPUT_STALE; a missing value or clock, or a future clock, is UNKNOWN.
    """
    base = {"threshold_pct": HEAT_MEDIAN_DOWNSIDE_PCT, "crossed": False,
            "max_age_seconds": HEAT_INPUT_FRESHNESS_MAX_AGE_SECONDS,
            "source_path": BREADTH_LATEST.as_posix(),
            "source_sha256": (binding or {}).get("sha256")}
    if not isinstance(breadth, Mapping):
        return {**base, "status": "UNKNOWN", "reason": "BREADTH_LATEST_MISSING"}
    agg = breadth.get("aggregate") if isinstance(breadth.get("aggregate"), Mapping) else breadth
    value = finite(agg.get("median_return_24h_pct"))
    observation = breadth.get("observation") if isinstance(breadth.get("observation"), Mapping) else {}
    observed = parse_utc(
        breadth.get("retrieved_at_utc")
        or breadth.get("retrieval_timestamp")
        or observation.get("retrieval_timestamp_utc")
    )
    base.update({"value_pct": value, "source_observed_at_utc": _z(observed), "contract": breadth.get("contract")})
    if value is None:
        return {**base, "status": "UNKNOWN", "reason": "MEDIAN_MISSING"}
    if observed is None:
        return {**base, "status": "UNKNOWN", "reason": "SOURCE_CLOCK_MISSING"}
    if observed > now:
        return {**base, "status": "UNKNOWN", "reason": "SOURCE_CLOCK_IN_FUTURE"}
    age = round((now - observed).total_seconds(), 3)
    if age >= HEAT_INPUT_FRESHNESS_MAX_AGE_SECONDS:
        return {**base, "status": "HEAT_INPUT_STALE", "reason": "MEDIAN_AGE_AT_OR_ABOVE_LIMIT", "age_seconds": age}
    return {**base, "status": "USABLE", "age_seconds": age, "crossed": value <= HEAT_MEDIAN_DOWNSIDE_PCT}


def shadow_heat_state(legs: Mapping[str, Mapping[str, Any]]) -> dict[str, Any]:
    """HOT if any usable leg crosses; NORMAL only if every leg is usable; else UNKNOWN."""
    crossed = [name for name in SHADOW_HEAT_LEGS if legs[name]["status"] == "USABLE" and legs[name]["crossed"]]
    if crossed:
        return {"state": "HOT_DOWNSIDE_REASSESSMENT", "reason": "USABLE_LEG_CROSSED", "crossed_legs": crossed}
    if all(legs[name]["status"] == "USABLE" for name in SHADOW_HEAT_LEGS):
        return {"state": "NORMAL", "reason": "ALL_LEGS_USABLE_NONE_CROSSED", "crossed_legs": []}
    stale = any(legs[name]["status"] == "HEAT_INPUT_STALE" for name in SHADOW_HEAT_LEGS)
    return {"state": "UNKNOWN", "reason": "HEAT_INPUT_STALE" if stale else "HEAT_INPUT_MISSING", "crossed_legs": []}


def _write_receipt_once(path: Path, receipt: Mapping[str, Any]) -> bool:
    """Immutable receipt: never rewritten, never duplicated."""
    if path.exists():
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(receipt, sort_keys=True, indent=2) + "\n")
    return True


def run_shadow_p1(
    repo_root: Path,
    output_root: Path,
    now: datetime,
    *,
    decision: Mapping[str, Any],
    prior_live_heat_state: str,
    source_commit: str | None = None,
    source_commit_basis: str = "UNKNOWN",
) -> dict[str, Any]:
    """Shadow P1 evaluation of the newest completed hourly bar. Writes only under shadow_p1/."""
    root = repo_root / output_root / SHADOW_P1_DIR
    state_path = root / "STATE.json"
    prior = _read_json_optional(state_path)
    prior = prior if isinstance(prior, Mapping) and prior.get("contract") == SHADOW_STATE_CONTRACT else {}
    result: dict[str, Any] = {
        "contract": "COMPASS_EVENT_SHADOW_P1_EVALUATION_v1",
        "shadow": True,
        "evaluated_at_utc": _z(now),
        "receipt_ids": [],
        "p1": {"status": "NOT_EVALUATED"},
        "heat": {"state": "UNKNOWN", "reason": "NOT_EVALUATED", "legs": {}},
    }

    hourly_pointer = _read_json_optional(repo_root / HOURLY_POINTER)
    liveness = hourly_source_liveness(hourly_pointer if isinstance(hourly_pointer, Mapping) else None, now)
    window_end = parse_utc((hourly_pointer or {}).get("window_end_utc")) if isinstance(hourly_pointer, Mapping) else None
    if liveness["status"] != "PASS" or window_end is None or window_end.minute or window_end.second:
        # A stale or unverified pointer consumes nothing: the bar is evaluated when fresh.
        result.update({"status": "HOURLY_SOURCE_STALE", "hourly_source_reason": liveness.get("reason")})
        return result
    latest_open = window_end - timedelta(hours=1)
    result["bar_open_utc"] = _z(latest_open)
    last_open = parse_utc(prior.get("last_evaluated_bar_open_utc"))
    if last_open is not None and latest_open <= last_open:
        result["status"] = "BAR_ALREADY_EVALUATED"
        return result

    tape, tape_bindings = load_hourly_tape(repo_root, latest_open)
    if latest_open not in tape:
        result["status"] = "HOURLY_TAPE_INCOMPLETE"
        return result

    breadth_path = repo_root / BREADTH_LATEST
    breadth_binding = None
    if breadth_path.exists():
        breadth_binding = {"path": BREADTH_LATEST.as_posix(), "sha256": hashlib.sha256(breadth_path.read_bytes()).hexdigest()}
    p1 = _p1_observation(tape, latest_open)
    legs = {
        "btc_24h_tape": _tape_leg(tape, latest_open, "btc", HEAT_BTC_DOWNSIDE_PCT),
        "eth_24h_tape": _tape_leg(tape, latest_open, "eth", HEAT_ETH_DOWNSIDE_PCT),
        "median_24h": breadth_median_leg(_read_json_optional(breadth_path), breadth_binding, now),
    }
    heat = {**shadow_heat_state(legs), "legs": legs}

    # P1 armed/fired: fire once when armed; re-arm only on an observed close above the line.
    p1_armed_before = prior.get("p1_armed", True) is not False
    p1_fires = p1["status"] == "USABLE" and p1["below_line"] and p1_armed_before
    if p1["status"] == "USABLE":
        p1_armed_after = not p1["below_line"]
    else:
        p1_armed_after = p1_armed_before
    p1 = {**p1, "armed_before": p1_armed_before, "fired": p1_fires}

    # Heat legs: each fires once while armed and re-arms when observed usable and not crossed.
    fired_before = prior.get("heat_legs_fired") if isinstance(prior.get("heat_legs_fired"), Mapping) else {}
    fired_after: dict[str, bool] = {}
    newly_fired: list[str] = []
    for name in SHADOW_HEAT_LEGS:
        was = fired_before.get(name) is True
        leg = legs[name]
        if leg["status"] == "USABLE" and leg["crossed"]:
            fired_after[name] = True
            if not was:
                newly_fired.append(name)
        elif leg["status"] == "USABLE":
            fired_after[name] = False
        else:
            fired_after[name] = was  # stale or unknown never re-arms
    already_hot: list[str] = []
    if str(prior_live_heat_state or "") == "HOT_DOWNSIDE_REASSESSMENT":
        already_hot.append("LIVE_HEAT_ALREADY_HOT_DOWNSIDE")
    already_hot.extend(f"SHADOW_LEG_ALREADY_FIRED:{name}" for name in SHADOW_HEAT_LEGS
                       if fired_after[name] and name not in newly_fired)

    source = {
        "hourly_window_end_utc": _z(window_end),
        "hourly_retrieved_at_utc": hourly_pointer.get("retrieved_at_utc"),
        "hourly_run_id": hourly_pointer.get("run_id"),
        "hourly_run_path": hourly_pointer.get("run_path"),
        "tape_bindings": tape_bindings,
        "source_commit": source_commit,
        "source_commit_basis": source_commit_basis if source_commit else "UNKNOWN",
    }
    live = {
        "dispatch": bool(decision.get("dispatch")),
        "reason": decision.get("reason"),
        "cause_codes": list(decision.get("cause_codes") or []),
        "heat_state": decision.get("heat_state"),
        "prior_heat_state": prior_live_heat_state,
        "heat_inputs": decision.get("heat_detail"),
    }
    preregistration = {
        "p1_drawdown_pct": P1_DRAWDOWN_PCT,
        "p1_peak_window_hours": P1_PEAK_WINDOW_HOURS,
        "heat_btc_downside_pct": HEAT_BTC_DOWNSIDE_PCT,
        "heat_eth_downside_pct": HEAT_ETH_DOWNSIDE_PCT,
        "heat_median_downside_pct": HEAT_MEDIAN_DOWNSIDE_PCT,
        "heat_input_freshness_max_age_seconds": HEAT_INPUT_FRESHNESS_MAX_AGE_SECONDS,
    }

    def receipt(kind: str, cause: str, observation: dict[str, Any], extra: dict[str, Any] | None = None) -> dict[str, Any]:
        rid = "SP1-" + hashlib.sha256(f"{cause}|{_z(latest_open)}".encode()).hexdigest()[:16]
        out = {
            "contract": SHADOW_RECEIPT_CONTRACT,
            "receipt_id": rid,
            "kind": kind,
            "cause_code": cause,
            "shadow": True,
            "evaluated_at_utc": _z(now),
            "bar_open_utc": _z(latest_open),
            "bar_close_utc": _z(window_end),
            "triggering_observation": observation,
            "live_comparator": live,
            "authority": dict(SHADOW_AUTHORITY),
            "kill_rule": SHADOW_KILL_RULE,
            "preregistration": preregistration,
            "semantics": "OBSERVED_FALL_REACTION_NOT_A_FORECAST_OR_WARNING",
        }
        out.update(extra or {})
        return out

    pending: list[tuple[str, dict[str, Any]]] = []
    if p1_fires:
        observation = {k: p1[k] for k in ("asset", "bar_open_utc", "bar_close_utc", "close", "prior24h_peak_close",
                                          "prior24h_peak_bar_open_utc", "drawdown_from_prior24h_peak_pct", "threshold_pct")}
        observation["source"] = source
        pending.append((P1_CAUSE, receipt("WOULD_TRIGGER", P1_CAUSE, observation, {"heat": heat})))
    if newly_fired:
        escalation = bool(already_hot)
        cause = HEAT_ESCALATION_CAUSE if escalation else HEAT_ENTERED_CAUSE
        observation = {"legs_fired": newly_fired, "legs": legs,
                       "source": {**source, "breadth_binding": breadth_binding}}
        pending.append((cause, receipt("ESCALATION" if escalation else "WOULD_TRIGGER", cause, observation,
                                       {"heat_already_hot_because": already_hot, "heat": heat, "p1": p1})))
    for cause, body in pending:
        path = root / "receipts" / f"{latest_open:%Y}" / f"{latest_open:%m}" / f"{latest_open:%d}" / f"{latest_open:%H%M}Z_{cause}.json"
        if _write_receipt_once(path, body):
            result["receipt_ids"].append(body["receipt_id"])

    new_state = {
        "contract": SHADOW_STATE_CONTRACT,
        "last_evaluated_bar_open_utc": _z(latest_open),
        "p1_armed": p1_armed_after,
        "heat_legs_fired": fired_after,
    }
    root.mkdir(parents=True, exist_ok=True)
    state_path.write_text(json.dumps(new_state, sort_keys=True, indent=2) + "\n")
    result.update({"status": "EVALUATED", "p1": p1, "heat": heat, "heat_already_hot_because": already_hot})
    return result


def ledger_cause(row: Mapping[str, Any]) -> str:
    """Live cause half of the decision-ledger dedupe key (bar_open, cause).

    KOM-01 P2-2 (WO-CN2-01): deduplicating on the bar alone kept only the
    first decision of a bar, so a live HOT transition or a newly dispatched or
    suppressed cause on a later evaluation of the same bar never reached the
    ledger. The live cause is the heat state, the dispatch flag and the sorted
    union of dispatched and suppressed cause codes. A pure reason change (for
    example COOLDOWN_ACTIVE after NO_MATERIAL_CHANGE with no cause codes) is
    not a new cause. Computed from row fields only, so rows written before
    this change dedupe the same way.
    """
    codes = sorted({str(c) for c in list(row.get("cause_codes") or []) + list(row.get("suppressed_cause_codes") or [])})
    return "|".join((
        f"heat={row.get('heat_state') or 'UNKNOWN'}",
        f"dispatch={'1' if row.get('dispatch') is True else '0'}",
        f"causes={'+'.join(codes) or '-'}",
    ))


def _evaluated_shadow_bar(row: Mapping[str, Any]) -> Any:
    shadow = row.get("shadow_p1") if isinstance(row.get("shadow_p1"), Mapping) else {}
    return shadow.get("bar_open_utc") if shadow.get("status") == "EVALUATED" else None


def persist_decision_ledger(
    repo_root: Path,
    output_root: Path,
    decision: Mapping[str, Any],
    market: Mapping[str, Any] | None,
    shadow: Mapping[str, Any] | None,
    now: datetime,
) -> bool:
    """R2: append every decision with new_price_observation=true, once per (bar open, cause).

    Includes NO_MATERIAL_CHANGE and suppressed decisions, which the live path
    never commits. Append-only daily JSONL; an existing row is never rewritten.
    The dedupe key is (market_observation_open_utc, ledger_cause(row)), so a
    later evaluation of the same bar is recorded only when its cause differs.

    A fresh shadow EVALUATED read is recorded even when the live market state
    is not a new observation (UNAVAILABLE or UNCHANGED_NO_NEW_OBSERVATION): the
    row is filed under the shadow bar's date with market_observation_open_utc
    null. Otherwise G1 would undercount evaluated bars and the G4 re-arm check
    could miss the only above-line read between two firings (review of #2452).
    """
    shadow = shadow if isinstance(shadow, Mapping) else {}
    market = market if isinstance(market, Mapping) else {}
    market_bar = parse_utc(market.get("market_observation_open_utc"))
    new_observation = market.get("new_price_observation") is True and market_bar is not None
    shadow_bar = parse_utc(shadow.get("bar_open_utc")) if shadow.get("status") == "EVALUATED" else None
    if new_observation:
        bar_key: str | None = _z(market_bar)
        file_day = market_bar
    elif shadow_bar is not None:
        bar_key, file_day = None, shadow_bar
    else:
        return False
    day_dir = repo_root / output_root / SHADOW_P1_DIR / "decisions"
    path = day_dir / f"{file_day:%Y}" / f"{file_day:%m}" / f"{file_day:%Y-%m-%d}.jsonl"
    heat = shadow.get("heat") if isinstance(shadow.get("heat"), Mapping) else {}
    p1 = shadow.get("p1") if isinstance(shadow.get("p1"), Mapping) else {}
    row = {
        "contract": DECISION_LEDGER_CONTRACT,
        "evaluated_at_utc": decision.get("evaluated_at_utc") or _z(now),
        "market_observation_open_utc": bar_key,
        "predecessor_market_observation_open_utc": market.get("predecessor_market_observation_open_utc"),
        "directional_state": market.get("directional_state"),
        "new_price_observation": True if new_observation else market.get("new_price_observation"),
        "dispatch": bool(decision.get("dispatch")),
        "reason": decision.get("reason"),
        "cause_codes": list(decision.get("cause_codes") or []),
        "suppressed_cause_codes": list(decision.get("suppressed_cause_codes") or []),
        "protective_bypass": decision.get("protective_bypass"),
        "upstream_refresh_required": decision.get("upstream_refresh_required"),
        "heat_state": decision.get("heat_state"),
        "heat_detail": decision.get("heat_detail"),
        "source_packet_sha256": decision.get("source_packet_sha256"),
        "latest_compass_source_packet_sha256": decision.get("latest_compass_source_packet_sha256"),
        "shadow_p1": {
            "status": shadow.get("status"),
            "bar_open_utc": shadow.get("bar_open_utc"),
            "p1_status": p1.get("status"),
            "p1_drawdown_from_prior24h_peak_pct": p1.get("drawdown_from_prior24h_peak_pct"),
            "p1_fired": p1.get("fired"),
            "heat_state": heat.get("state"),
            "heat_reason": heat.get("reason"),
            "heat_crossed_legs": heat.get("crossed_legs"),
            "median_status": ((heat.get("legs") or {}).get("median_24h") or {}).get("status"),
            "median_age_seconds": ((heat.get("legs") or {}).get("median_24h") or {}).get("age_seconds"),
            "receipt_ids": list(shadow.get("receipt_ids") or []),
        },
        "authority": {"shadow_record_only": True, **SHADOW_AUTHORITY},
    }
    # The shadow's first EVALUATED read of its bar is its own cause: it is
    # recorded even when the live cause repeats (the P1 gate counts evaluated
    # shadow bars from these rows), and only once per shadow bar.
    cause = ledger_cause(row)
    row["ledger_cause"] = cause
    fresh_shadow_bar = _evaluated_shadow_bar(row)
    live_seen = shadow_seen = False
    # The shadow bar's EVALUATED read may sit in the market bar's day file or
    # in the shadow bar's own day file; both are scanned for it.
    scan = [path]
    if shadow_bar is not None:
        shadow_path = day_dir / f"{shadow_bar:%Y}" / f"{shadow_bar:%m}" / f"{shadow_bar:%Y-%m-%d}.jsonl"
        if shadow_path != path:
            scan.append(shadow_path)
    for candidate in scan:
        if not candidate.exists():
            continue
        for line in candidate.read_text().splitlines():
            try:
                old = json.loads(line)
                if (bar_key is not None and candidate == path
                        and old.get("market_observation_open_utc") == bar_key and ledger_cause(old) == cause):
                    live_seen = True
                if fresh_shadow_bar is not None and _evaluated_shadow_bar(old) == fresh_shadow_bar:
                    shadow_seen = True
            except (ValueError, AttributeError):
                continue
    if bar_key is None and shadow_seen:
        return False
    if live_seen and (fresh_shadow_bar is None or shadow_seen):
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as fh:
        fh.write(json.dumps(row, sort_keys=True) + "\n")
    return True


def run(
    repo_root: Path,
    output_root: Path,
    now: datetime | None = None,
    *,
    source_commit: str | None = None,
    source_commit_basis: str = "UNKNOWN",
) -> dict[str, Any]:
    now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc).replace(microsecond=0)
    auto_pointer = read_json(repo_root / AUTO_POINTER)
    auto_state = read_json(repo_root / Path(str(auto_pointer["packet_path"])))
    latest_compass = nh.load_prior_compass(repo_root, COMPASS_POINTER)
    entry_latest = read_json(repo_root / ENTRY_LATEST)
    state_path = repo_root / output_root / "STATE.json"
    prior_state = read_json(state_path) if state_path.exists() else None
    cn_package, cn_binding = nh.load_cn_context(repo_root)
    try:
        hourly_pointer = read_json(repo_root / HOURLY_POINTER)
    except (OSError, ValueError, TypeError):
        hourly_pointer = {}  # Missing or malformed source must fail closed.

    prior_live_heat = str((prior_state or {}).get("last_heat_state") or "NORMAL")
    decision = evaluate(
        auto_state=auto_state,
        auto_pointer=auto_pointer,
        latest_compass=latest_compass,
        entry_latest=entry_latest,
        prior_state=prior_state,
        cn_package=cn_package,
        cn_binding=cn_binding,
        now=now,
        hourly_pointer=hourly_pointer,
    )

    heat = str(decision.get("heat_state") or "NORMAL")
    requested_sha = (
        decision.get("source_packet_sha256")
        if decision.get("dispatch")
        else (prior_state or {}).get("last_requested_source_sha")
        or (prior_state or {}).get("last_dispatched_source_sha")
    )
    requested_at = (
        decision.get("evaluated_at_utc")
        if decision.get("dispatch")
        else (prior_state or {}).get("last_request_at_utc")
        or (prior_state or {}).get("last_dispatch_at_utc")
    )
    new_state = {
        "contract": STATE_CONTRACT,
        "last_heat_state": heat,
        "last_requested_source_sha": requested_sha,
        "last_request_at_utc": requested_at,
        "last_requested_cn_context_sha256": (
            decision.get("cn_context_sha256") if decision.get("dispatch")
            else (prior_state or {}).get("last_requested_cn_context_sha256")
        ),
        "last_requested_protection_event_sha256": (
            decision.get("protection_event_sha256") if decision.get("dispatch")
            else (prior_state or {}).get("last_requested_protection_event_sha256")
        ),
        # Legacy aliases retained for old readers. They mean workflow dispatch
        # accepted, not that a new Compass necessarily finished binding yet.
        "last_dispatched_source_sha": requested_sha,
        "last_dispatch_at_utc": requested_at,
    }

    root = repo_root / output_root
    root.mkdir(parents=True, exist_ok=True)
    if decision.get("dispatch") or prior_state is None or heat != str((prior_state or {}).get("last_heat_state") or "NORMAL"):
        state_path.write_text(json.dumps(new_state, sort_keys=True, indent=2) + "\n")

    if decision.get("dispatch"):
        dt = now.strftime("%Y/%m/%d")
        run_dir = root / "runs" / dt
        run_dir.mkdir(parents=True, exist_ok=True)
        run_path = run_dir / f"{now:%H%M%S}_{str(decision['source_packet_sha256'])[:12]}.json"
        run_path.write_text(json.dumps(decision, sort_keys=True, indent=2) + "\n")
        (root / "LATEST.json").write_text(json.dumps(decision, sort_keys=True, indent=2) + "\n")
        public = {
            "contract": PUBLIC_CONTRACT,
            "status": "REASSESSMENT_REQUESTED",
            "detected_at_utc": decision["evaluated_at_utc"],
            "cause_codes": decision.get("cause_codes", []),
            "message": _public_refresh_message(decision.get("cause_codes", [])),
            "authority": {
                "official_compass_change": False,
                "portfolio_execution": False,
            },
        }
        (root / "PUBLIC_STATUS.json").write_text(json.dumps(public, sort_keys=True, indent=2) + "\n")

    # P1 SHADOW (see the constants block). Runs after every live write above,
    # reads its own inputs and writes only under shadow_p1/. A shadow failure
    # is reported on stderr and never changes the returned live decision.
    shadow: dict[str, Any] | None = None
    try:
        shadow = run_shadow_p1(
            repo_root, output_root, now, decision=decision,
            prior_live_heat_state=prior_live_heat,
            source_commit=source_commit, source_commit_basis=source_commit_basis,
        )
    except Exception as exc:  # noqa: BLE001 - shadow must never break the live watcher
        print(f"COMPASS_EVENT_SHADOW_P1_ERROR {type(exc).__name__}: {exc}", file=sys.stderr)
    try:
        market = decision.get("current_market_state")
        if not isinstance(market, Mapping):
            market = nh.derive_market_now(auto_state, nh.action_context(auto_state, as_of=now), as_of=now)
        persist_decision_ledger(repo_root, output_root, decision, market, shadow, now)
    except Exception as exc:  # noqa: BLE001 - the ledger is a record, never a gate
        print(f"COMPASS_EVENT_DECISION_LEDGER_ERROR {type(exc).__name__}: {exc}", file=sys.stderr)

    return decision


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo-root", type=Path, default=Path.cwd())
    parser.add_argument("--output-root", type=Path, default=DEFAULT_ROOT)
    args = parser.parse_args()
    # GITHUB_SHA names the commit of the evaluating run (a provenance label for
    # shadow receipts only); it is not proof of when a bar was first committed.
    commit = os.environ.get("GITHUB_SHA") or None
    decision = run(args.repo_root, args.output_root, source_commit=commit,
                   source_commit_basis="GITHUB_SHA_OF_EVALUATING_RUN" if commit else "UNKNOWN")
    print(json.dumps(decision, sort_keys=True))


if __name__ == "__main__":
    main()

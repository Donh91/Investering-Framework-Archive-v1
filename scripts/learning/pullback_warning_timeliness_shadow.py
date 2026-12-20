"""Bounded post-issuance pullback warning accountability, research ONLY.

Do not confuse sustained market-risk state (ELEVATED) with a new time-bound
predictive warning. No live alerts, calibrated likelihoods, model reweights,
portfolio decisions, first-known/edge claims or source-authority upgrades.
"""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta, timezone
import hashlib
import json
import math
from typing import Any

CONTRACT = "PULLBACK_RADAR_TIMEBOX_SHADOW_v1"
HOUR = timedelta(hours=1)
# Research hypotheses fixed for FORWARD evaluation. This historical replay
# is DEVELOPMENT_ONLY; thresholds are NOT official pullback classifications.
HORIZONS = {"12h": (12, -1.5), "24h": (24, -2.5), "72h": (72, -4.0)}
RANK = {"NORMAL": 0, "BUILDING": 1, "ELEVATED": 2, "HIGH": 3, "CONFIRMED": 4}
TRUST_GAP_HOURS = 24
EXPIRY_HOURS = 72
# STORMWATCH SW1 (2026-12-02). A human-facing ACTION band laid over the
# canonical ordinal risk state; it is not a sixth risk state, a probability
# or a sell rule. It spans ELEVATED to HIGH and ends before CONFIRMED.
PROTECT_REVIEW_CONTRACT = "PULLBACK_PROTECT_REVIEW_ACTION_BAND_SHADOW_v1"
PROTECT_BAND_FLOOR = RANK["ELEVATED"]
PROTECT_BAND_ALWAYS = RANK["HIGH"]
PROTECT_BAND_END = RANK["CONFIRMED"]


def iso(t: datetime) -> str:
    return t.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def target_close_after(issued: datetime) -> datetime:
    """First completed UTC hourly candle STRICTLY after issuance."""
    utc = issued.astimezone(timezone.utc)
    start = utc.replace(minute=0, second=0, microsecond=0)
    if utc != start:
        start += HOUR
    # Entire bar must open at or after issue. Do not use the straddling bar.
    return start + HOUR


def evaluate_path(issued: datetime, asof: datetime, market: dict, horizon_hours: int,
                  barrier_pct: float) -> dict[str, Any]:
    """Post-alert close-only downside: no intrahour lookahead, no retro credit."""
    target = issued + timedelta(hours=horizon_hours)
    base = {
        "target_at_utc": iso(target), "maturity": "PENDING",
        "hit_within_window": None, "first_touch_at_utc": None,
        "lead_hours": None, "observed_worst_btc_close_drawdown_pct": None,
        "barrier_pct": barrier_pct, "definition": "FIRST_POST_ISSUE_CLOSE_TO_SUBSEQUENT_HOURLY_CLOSES",
        "authority": "EXPOST_DEVELOPMENT_ONLY",
    }
    if asof < target:
        return base
    anchor = target_close_after(issued)
    # A forecast issued between hourly boundaries cannot claim the
    # price movement in the partially observed first hour.
    if anchor > target:
        return {**base, "maturity": "UNKNOWN_NO_POST_ISSUE_ANCHOR"}
    closes = []
    t = anchor
    while t <= target:
        item = market.get(t)
        if (not item or isinstance(item.get("btc"), bool) or
                not isinstance(item.get("btc"), (float, int)) or
                not math.isfinite(float(item["btc"])) or item["btc"] <= 0):
            return {**base, "maturity": "UNKNOWN_MISSING_COMPLETED_HOUR"}
        closes.append((t, float(item["btc"])))
        t += HOUR
    if len(closes) < 2:
        return {**base, "maturity": "UNKNOWN_INSUFFICIENT_POST_ISSUE_PATH"}
    start = closes[0][1]
    downs = [(when, 100*(p/start-1)) for when,p in closes[1:]]
    first = next(((when, ret) for when,ret in downs if ret <= barrier_pct), None)
    worst_when, worst = min(downs, key=lambda v: v[1])
    # Conservative close-only ordering: reclaim must occur at a STRICTLY
    # LATER completed close after the observed within-window lowest close.
    # One reclaim is not proof of a durable bottom or tradeable fill.
    first_reclaim = (next((when for when, close in closes
                          if when > worst_when and close >= start), None)
                     if worst < 0 else None)
    recovery_status = ("NO_OBSERVED_ADVERSE_CLOSE" if worst >= 0 else
                       "OBSERVED_FIRST_LATER_CLOSE_RECLAIM" if first_reclaim else
                       "RIGHT_CENSORED_AT_HORIZON")
    return {
        **base, "maturity": "MATURED_EXPOST_ONLY",
        "hit_within_window": first is not None,
        "first_touch_at_utc": iso(first[0]) if first else None,
        "lead_hours": round((first[0]-issued).total_seconds()/3600, 5) if first else None,
        "observed_worst_btc_close_drawdown_pct": round(worst, 6),
        "observed_worst_close_at_utc": iso(worst_when),
        "time_to_observed_worst_close_hours": round((worst_when-issued).total_seconds()/3600, 5),
        "first_later_reclaim_close_at_utc": iso(first_reclaim) if first_reclaim else None,
        "time_from_worst_close_to_reclaim_hours": (
            round((first_reclaim-worst_when).total_seconds()/3600, 5)
            if first_reclaim else None),
        "recovery_status": recovery_status,
        "recovery_right_censored": worst < 0 and first_reclaim is None,
        "observed_within_horizon_only_not_final_cycle_trough": True,
        "reclaim_is_not_durable_recovery_proof": True,
        "anchor_close_utc": iso(anchor), "anchor_price_source": "FIRST_FULLY_POST_ISSUE_HOURLY_CLOSE",
        "candle_count": len(closes),
    }



def price_only_24h_context(issued: datetime, market: dict) -> dict[str, Any]:
    """Strict 24 completed historical closes, with original collector clocks.

    Bounded 24h peak proxy for the frozen M6 5% running-peak comparator.
    NOT the original unlimited-history running peak, NOT source provider
    first-known proof, and never a decision/action recommendation.
    """
    end = issued.astimezone(timezone.utc).replace(minute=0, second=0, microsecond=0)
    base = {
        "contract": "PULLBACK_PRIOR24H_PRICE_ONLY_SHADOW_v1",
        "status": "UNKNOWN",
        "source_window_start_at_utc": iso(end-timedelta(hours=23)),
        "source_window_end_at_utc": iso(end),
        "close_count_required": 24,
        "source_clock_rule": "ALL_24_COMPLETED_CANDLES_COLLECTED_NOT_LATER_THAN_ORIGINAL_ISSUE",
        "prior24h_peak_price": None,
        "last_known_close_price": None,
        "distance_from_peak_pct": None,
        "price_only_5pct_drawdown_context": None,
        "threshold_source": "M6_PRICE_ONLY_5PCT_RUNNING_PEAK_BOUNDED_24H_PROXY",
        "provider_first_known_verified": False,
        "prospective_model_comparison_admitted": False,
        "portfolio_action": False,
    }
    closes = []
    for i in range(24):
        close_at = end - timedelta(hours=23-i)
        row = market.get(close_at)
        if not isinstance(row, dict):
            return {**base, "status": "UNKNOWN_MISSING_PRIOR_HOURLY_CLOSE"}
        value = row.get("btc")
        if (isinstance(value, bool) or not isinstance(value, (int, float))
                or not math.isfinite(float(value)) or value <= 0):
            return {**base, "status": "UNKNOWN_INVALID_PRIOR_HOURLY_PRICE"}
        collected_text = row.get("source_window_end_utc")
        if not isinstance(collected_text, str):
            return {**base, "status": "UNKNOWN_MISSING_OR_INVALID_COLLECTION_CLOCK"}
        try:
            collected = datetime.fromisoformat(collected_text.replace("Z", "+00:00"))
        except (TypeError, ValueError):
            return {**base, "status": "UNKNOWN_MISSING_OR_INVALID_COLLECTION_CLOCK"}
        if collected.utcoffset() is None:
            return {**base, "status": "UNKNOWN_MISSING_OR_INVALID_COLLECTION_CLOCK"}
        collected = collected.astimezone(timezone.utc)
        if collected < close_at or collected > issued:
            return {**base, "status": "UNKNOWN_CANDLE_NOT_COLLECTED_BY_ISSUE"}
        closes.append(float(value))
    peak = max(closes)
    last = closes[-1]
    drawdown = 100*(last/peak-1)
    return {
        **base, "status": "OBSERVABLE_AT_COLLECTOR_CLOCK_NOT_PROVIDER_VERIFIED",
        "prior24h_peak_price": peak,
        "last_known_close_price": last,
        "distance_from_peak_pct": round(drawdown, 6),
        "price_only_5pct_drawdown_context": drawdown <= -5.0,
    }


def reference_clock_valid(f: dict, issued: datetime) -> bool:
    """Do not admit a warning using a future, ambiguous or missing reference."""
    ref = f.get("market_reference") or {}
    opened = ref.get("observation_open_utc")
    if not isinstance(opened, str):
        return False
    try:
        t = datetime.fromisoformat(opened.replace("Z", "+00:00"))
    except (ValueError, TypeError):
        return False
    if t.utcoffset() is None:
        return False
    t = t.astimezone(timezone.utc)
    if t.minute or t.second or t.microsecond or t + HOUR > issued:
        return False
    for asset in ("btc_usdt", "eth_usdt"):
        v = ref.get(asset)
        if isinstance(v, bool) or not isinstance(v, (float, int)) or not math.isfinite(v) or v <= 0:
            return False
    return True


def protect_review_band_state(risk: str, price_context: dict) -> tuple[str, list[str], list[str]]:
    """Band state for ONE source-qualified issuance, from at-issue facts only.

    HIGH is inside the band on the canonical state alone. ELEVATED enters it
    only with the existing M6 price-only proxy (5% below the prior 24h peak,
    collector clock not later than issuance). No new threshold is introduced,
    and a price drop below ELEVATED never creates the band.
    """
    rank = RANK[risk]
    worsening = price_context.get("price_only_5pct_drawdown_context")
    reasons, contrary = [], []
    if worsening is True:
        reasons.append("PRICE_ONLY_PRIOR24H_PEAK_DRAWDOWN_AT_OR_BEYOND_5PCT")
    elif worsening is False:
        contrary.append("PRICE_NOT_WORSENING")
    else:
        contrary.append("PRICE_CONTEXT_UNKNOWN")
    if rank >= PROTECT_BAND_END:
        # Downside is already confirmed: late exit / wait-for-reclaim is the
        # Protection Tracker's re-entry lane, never a fresh review or a buy.
        return "PAST_BAND_CONFIRMED", reasons, contrary
    if rank < PROTECT_BAND_FLOOR:
        return "NOT_IN_BAND", reasons, contrary
    if rank >= PROTECT_BAND_ALWAYS:
        return "PROTECT_REVIEW", ["CANONICAL_RISK_HIGH"] + reasons, contrary
    reasons = ["CANONICAL_RISK_ELEVATED"] + reasons
    if worsening is True:
        return "PROTECT_REVIEW", reasons, contrary
    if worsening is False:
        return "IN_BAND_WATCH", reasons, contrary
    return "ABSTAIN_EVIDENCE_GAP", reasons, contrary


def protect_review_action_band(admitted: list[dict], market: dict, asof: datetime) -> dict[str, Any]:
    """Frozen shadow/paper PROTECT REVIEW decisions for manual review only.

    `admitted` holds the issuances that already passed the evaluator's source
    admission, in at-issue order. A decision uses the freeze and collector-
    clocked closes known at issuance; later market data can only fill in the
    ex-post outcome block, never the decision or its id. The id belongs to one
    issuance and is stable across reports; which issuance opens a 72h review
    episode depends on the rows a report covers, so a rolling-window report
    labels its grouping as its own. The canonical pullback_risk_state is read,
    never written.
    """
    counts = Counter()
    decisions = []
    repeats = escalations = episodes = 0
    episode_at = None
    episode_peak = -1
    slots = {}
    for row in admitted:
        issued, risk, f = row["issued"], row["risk"], row["freeze"]
        context = price_only_24h_context(issued, market)
        state, reasons, contrary = protect_review_band_state(risk, context)
        counts[state] += 1
        slots.setdefault(int(issued.timestamp()) // (12 * 3600), {
            "issued": issued, "state": state,
            "price_only_alert": context.get("price_only_5pct_drawdown_context") is True,
        })
        if state != "PROTECT_REVIEW":
            continue
        tracker = f.get("protection_tracker") or {}
        sell = f.get("sell_assessment")
        sell_state = str(sell.get("state") or "UNAVAILABLE") if isinstance(sell, dict) else "UNAVAILABLE"
        basis = f.get("cn_protection_state_basis")
        basis = basis if isinstance(basis, str) and basis else "UNSTATED"
        if basis == "INHERITED_FROM_PRIOR_ISSUE":
            contrary = contrary + ["CANONICAL_STATE_INHERITED_NOT_REEVALUATED"]
        if sell_state == "UNAVAILABLE":
            contrary = contrary + ["NO_GOVERNED_SELL_OWNER_BOUND"]
        contrary = contrary + ["PROVIDER_FIRST_KNOWN_NOT_VERIFIED"]
        reentry = tracker.get("reentry_state")
        # Hashed inputs come from THIS issuance alone: its freeze and the
        # closes collected by its clock. Nothing here depends on earlier rows,
        # so the id is the same in every report that contains the issuance.
        frozen = {
            "contract": PROTECT_REVIEW_CONTRACT,
            "source_path": row["path"], "source_sha256": row["sha256"],
            "issued_at_utc": iso(issued),
            "canonical_risk_state": risk,
            "canonical_state_basis": basis,
            "action_band": state,
            "reasons": reasons, "contrary_evidence": contrary,
            "review_window_hours": EXPIRY_HOURS,
            "protection_owner_reentry_state": reentry if isinstance(reentry, str) else None,
            "sell_owner_state": sell_state,
            "price_only_prior24h": context,
        }
        digest = hashlib.sha256(json.dumps(
            frozen, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()
        decision_id = "PRV-" + digest[:16]
        open_episode = (episode_at is not None and
                        timedelta(0) <= issued - episode_at < timedelta(hours=EXPIRY_HOURS))
        if open_episode and RANK[risk] <= episode_peak:
            # One correlated shock is one review. A repeat neither re-arms the
            # reassessment clock nor earns a second outcome.
            repeats += 1
            decisions[-1]["repeats_in_this_report"].append(
                {"decision_id": decision_id, "issued_at_utc": iso(issued)})
            continue
        if open_episode:
            # A new severity peak (ELEVATED to HIGH) inside an open review is
            # shown as its own correlated row; it does not move the clock.
            role = "ESCALATION_WITHIN_OPEN_REVIEW_CORRELATED"
            escalations += 1
        else:
            role = "OPENS_REVIEW_EPISODE"
            episode_at, episode_peak = issued, -1
            episodes += 1
        episode_peak = max(episode_peak, RANK[risk])
        decisions.append({
            "decision_id": decision_id, "decision_inputs_sha256": digest,
            **frozen,
            # Grouping fields below are relative to the rows in THIS report: a
            # rolling window that starts later can group the same issuances
            # differently. The full-history output is the reference grouping.
            "episode_role_in_this_report": role,
            "episode_opened_at_utc": iso(episode_at),
            "reassess_by_utc": iso(episode_at + timedelta(hours=EXPIRY_HOURS)),
            "canonical_transition_class_in_this_report": row["transition"],
            "repeats_in_this_report": [],
            "stand_down": "REVIEW_WINDOW_EXPIRY_ONLY_A_CANONICAL_DOWNGRADE_DOES_NOT_REARM",
            "manual_review_only": True, "frozen_shadow_paper_only": True,
            "sell_authority": False, "portfolio_action": False,
            "reduction_size_or_price_target": None,
            "outcomes": {name: evaluate_path(issued, asof, market, hours, barrier)
                         for name, (hours, barrier) in HORIZONS.items()},
        })
    # Fixed-slot census on the SAME admitted rows: what the band flagged, what
    # an always-HOLD reader saw, and the simple baselines. Overlapping slots
    # are not independent events; these are counts, never a rate or an edge.
    census = {}
    for name, (hours, barrier) in HORIZONS.items():
        tally = Counter()
        for slot in slots.values():
            outcome = evaluate_path(slot["issued"], asof, market, hours, barrier)
            if outcome["maturity"] == "PENDING":
                tally["pending"] += 1
                continue
            if outcome["maturity"] != "MATURED_EXPOST_ONLY":
                tally["unknown"] += 1
                continue
            down = outcome["hit_within_window"] is True
            review = slot["state"] == "PROTECT_REVIEW"
            tally["matured"] += 1
            tally["down"] += down
            tally["review"] += review
            tally["review_hit"] += review and down
            tally["price_alert"] += slot["price_only_alert"]
            tally["price_hit"] += slot["price_only_alert"] and down
        census[name] = {
            "matured_n": tally["matured"], "pending_n": tally["pending"],
            "unknown_n": tally["unknown"],
            "observed_downside_n": tally["down"],
            "protect_review_n": tally["review"],
            "protect_review_hit_n": tally["review_hit"],
            "protect_review_false_alarm_n": tally["review"] - tally["review_hit"],
            "missed_downside_n": tally["down"] - tally["review_hit"],
            "always_hold_missed_downside_n": tally["down"],
            "always_protect_false_alarm_n": tally["matured"] - tally["down"],
            "price_only_alert_n": tally["price_alert"],
            "price_only_hit_n": tally["price_hit"],
            "price_only_false_alarm_n": tally["price_alert"] - tally["price_hit"],
            "price_only_missed_downside_n": tally["down"] - tally["price_hit"],
            "skill_or_edge": None,
        }
    return {
        "contract": PROTECT_REVIEW_CONTRACT,
        "status": "FROZEN_SHADOW_PAPER_ONLY_MANUAL_REVIEW_NOT_ALERTING",
        "band_definition": {
            "spans": "ELEVATED_TO_HIGH_BEFORE_CONFIRMED",
            "high": "IN_BAND_ON_CANONICAL_STATE",
            "elevated": "IN_BAND_ONLY_WITH_M6_PRICE_ONLY_5PCT_PRIOR24H_PEAK_PROXY",
            "confirmed": "PAST_BAND_REENTRY_LANE_OF_PROTECTION_TRACKER",
            "review_window_hours": EXPIRY_HOURS,
            "new_threshold_introduced": False,
        },
        "band_state_counts": dict(sorted(counts.items())),
        "review_episodes_n": episodes,
        "escalation_within_open_review_n": escalations,
        "repeat_within_open_review_n": repeats,
        "decision_id_scope": "AT_ISSUE_INPUTS_OF_ONE_ISSUANCE_STABLE_ACROSS_REPORTS",
        "episode_grouping_scope": "RELATIVE_TO_THE_ROWS_IN_THIS_REPORT_FULL_HISTORY_IS_REFERENCE",
        "decisions": decisions,
        "slot_census": {
            "selection": "FIRST_ADMITTED_ISSUANCE_PER_FIXED_UTC_12H_SLOT",
            "slots_n": len(slots),
            "horizons": census,
            "overlapping_horizons_not_independent": True,
            "matched_controls_or_equal_alert_budget": False,
        },
        "canonical_risk_state_changed": False,
        "sell_owner_bound": False,
        "executable_fill_or_cost_model": None,
        "calibrated_probability": None, "economically_executable_edge": None,
        "first_known_publication_verified": False,
        "prospective_holdout_completed": False,
        "trade_permission": "NONE",
    }


def evaluate(freezes: list[dict], market: dict, asof: datetime) -> dict[str, Any]:
    """No new warning without a real fresh state transition. No aging credit."""
    previous = None
    active_since = None
    # One correlated market-risk episode can contain transient NORMAL ticks and
    # legitimate severity escalation. Neither resets the 72h episode clock.
    episode_at = None
    episode_peak = -1
    counts = Counter()
    rows = []
    # Descriptive source-qualified no-warning snapshots, NOT matched controls.
    no_warning_candidates = []
    # Every source-qualified issuance, for the shadow PROTECT REVIEW band.
    admitted = []
    for e in sorted(freezes, key=lambda x: (x["issued"], x["path"])):
        f = e["data"]
        issued = e["issued"]
        if issued > asof:
            continue
        tracker = f.get("protection_tracker") or {}
        risk = str(tracker.get("pullback_risk_state") or "UNAVAILABLE")
        good = (risk in RANK and tracker.get("data_quality") == "OK" and
                tracker.get("contract") == "COMPASS_PROTECTION_TRACKER_v1" and
                f.get("contract") == "OFFICIAL_DAILY_COMPASS_v1" and
                # Same admission rule as the M6 owner (eligible_freezes): a
                # freeze the producer itself marked DEGRADED is not evidence.
                f.get("data_status") == "OK")
        if not good or not reference_clock_valid(f, issued):
            counts["SOURCE_UNAVAILABLE_OR_UNQUALIFIED" if not good else
                   "INVALID_REFERENCE_CLOCK_OR_PRICE"] += 1
            previous = None
            active_since = None
            continue
        status = None
        if previous is None or not (timedelta(0) <= issued - previous[0] <= timedelta(hours=TRUST_GAP_HOURS)):
            status = "LEFT_CENSORED_NO_TRANSITION_PROOF" if RANK[risk] >= 2 else "NO_WARNING"
            active_since = None
        elif RANK[risk] >= 2 and RANK[previous[1]] < 2:
            status = "NEW_WARNING"
            active_since = issued
        elif RANK[risk] >= 3 and RANK[risk] > RANK[previous[1]]:
            status = "ESCALATION"
            active_since = issued
        elif RANK[risk] >= 2:
            if active_since is not None and issued - active_since > timedelta(hours=EXPIRY_HOURS):
                status = "EXPIRED_NO_FRESH_WARNING"
            else:
                status = "REPEAT_STATE_NOT_NEW_WARNING"
        else:
            status = "NO_WARNING"
            active_since = None
        if status in {"NEW_WARNING", "ESCALATION"}:
            open_episode = (episode_at is not None and
                            timedelta(0) <= issued - episode_at < timedelta(hours=EXPIRY_HOURS))
            if open_episode and RANK[risk] <= episode_peak:
                # Risk flapping is not a fresh forecast. Suppression must not
                # re-arm the countdown or grant later market drops extra credit.
                status = "RETRIGGER_WITHIN_OPEN_WINDOW_NOT_SCORED"
                active_since = episode_at
            else:
                if not open_episode:
                    episode_at, episode_peak = issued, -1
                episode_peak = max(episode_peak, RANK[risk])
        previous = (issued, risk)
        counts[status] += 1
        admitted.append({"issued": issued, "path": e["path"], "sha256": e["sha256"],
                         "risk": risk, "transition": status, "freeze": f})
        if status == "NO_WARNING" and risk in {"NORMAL", "BUILDING"}:
            no_warning_candidates.append({
                "issued": issued, "path": e["path"], "sha256": e["sha256"], "risk": risk,
            })
        # A persistent ELEVATED flag is neither repeated warning coverage nor
        # proof of a correct downside forecast.
        if status not in {"NEW_WARNING", "ESCALATION"}:
            continue
        horizons = {
            name: evaluate_path(issued, asof, market, hours, barrier)
            for name, (hours, barrier) in HORIZONS.items()
        }
        rows.append({
            "source_path": e["path"], "source_sha256": e["sha256"],
            "issued_at_utc": iso(issued), "risk_state": risk,
            "new_alert_class": status, "outcomes": horizons,
            "first_known_source_verified": False,
            "price_only_prior24h": price_only_24h_context(issued, market),
            "portfolio_action": False,
        })
    # Development denominator: sample the FIRST eligible at-issue NORMAL/BUILDING
    # state per fixed UTC 12h slot, regardless of future market outcome.
    # These slots are NOT independent shock families or propensity-matched.
    first_per_slot = {}
    for candidate in no_warning_candidates:
        slot = int(candidate["issued"].timestamp()) // (12 * 3600)
        first_per_slot.setdefault(slot, candidate)
    controls = []
    for slot, candidate in sorted(first_per_slot.items()):
        issued = candidate["issued"]
        outcomes = {
            name: evaluate_path(issued, asof, market, hours, barrier)
            for name, (hours, barrier) in HORIZONS.items()
        }
        later_warning_within_72h = any(
            issued < datetime.fromisoformat(alert["issued_at_utc"].replace("Z", "+00:00"))
            <= issued + timedelta(hours=EXPIRY_HOURS)
            for alert in rows
        )
        controls.append({
            "source_path": candidate["path"],
            "source_sha256": candidate["sha256"],
            "issued_at_utc": iso(issued),
            "risk_state": candidate["risk"],
            "slot_start_at_utc": iso(datetime.fromtimestamp(
                slot * 12 * 3600, tz=timezone.utc)),
            "subsequent_new_warning_within_72h": later_warning_within_72h,
            "outcomes": outcomes,
            "price_only_prior24h": price_only_24h_context(issued, market),
            "original_provider_first_known_verified": False,
        })
    control_horizon_summary = {}
    for name in HORIZONS:
        observations = [row["outcomes"][name] for row in controls]
        mature = [x for x in observations if x["maturity"] == "MATURED_EXPOST_ONLY"]
        downs = sum(x["hit_within_window"] is True for x in mature)
        control_horizon_summary[name] = {
            "snapshot_candidates_n": len(controls),
            "matured_n": len(mature),
            "observed_downside_n": downs,
            "no_downside_n": len(mature) - downs,
            "pending_n": sum(x["maturity"] == "PENDING" for x in observations),
            "unknown_n": sum(x["maturity"].startswith("UNKNOWN") for x in observations),
            "prospective_false_negative_rate": None,
            "independent_event_n": None,
        }
    no_warning_snapshot_controls = {
        "contract": "PULLBACK_NO_WARNING_SNAPSHOT_DEVELOPMENT_v1",
        "status": "DESCRIPTIVE_AT_ISSUE_NOT_MATCHED_CONTROLS",
        "selection": "FIRST_ELIGIBLE_NORMAL_OR_BUILDING_PER_FIXED_UTC_12H_SLOT",
        "all_qualified_no_warning_issuances_n": len(no_warning_candidates),
        "slot_candidate_count": len(controls),
        "horizons": control_horizon_summary,
        "snapshots": controls,
        "overlapping_horizons_not_independent": True,
        "future_warning_can_follow_no_warning_snapshot": True,
        "first_known_publication_verified": False,
        "independent_shock_family_census_completed": False,
        "regime_matched_no_warning_controls_completed": False,
        "false_negative_recall": None,
        "certified_warning_skill": None,
        "economic_action_authority": False,
    }
    # Collector-legal price-only context on the exact same at-issue rows.
    # Alerts and selected controls are NOT a matched/equally sampled cohort;
    # do not compute comparative hit rate, recall, edge or an action vote.
    contexts = rows + controls
    baseline_counts = Counter(
        item["price_only_prior24h"]["status"] for item in contexts)
    baseline_context = {
        "contract": "PULLBACK_PRICE_ONLY_SAME_ISSUANCE_CONTEXT_v1",
        "status": "DESCRIPTIVE_UNMATCHED_SOURCE_CLOCK_CENSUS",
        "warning_rows_n": len(rows),
        "no_warning_snapshot_rows_n": len(controls),
        "total_selected_rows_n": len(contexts),
        "source_admission_counts": dict(sorted(baseline_counts.items())),
        "original_m6_running_peak_exact_equivalent": False,
        "method": "TRAILING_24_COMPLETED_HOURLY_CLOSE_PEAK_5PCT_PROXY",
        "source_provider_first_known_verified": False,
        "independent_event_families_verified": False,
        "equal_sampling_or_alert_budget_verified": False,
        "paired_predictive_skill": None,
        "economic_action_edge": None,
        "trade_permission": "NONE",
    }
    horizon_summary = {}
    for name in HORIZONS:
        mature = [row["outcomes"][name] for row in rows
                  if row["outcomes"][name]["maturity"] == "MATURED_EXPOST_ONLY"]
        hits = sum(v["hit_within_window"] is True for v in mature)
        horizon_summary[name] = {
            "new_warning_or_escalation_n": len(rows),
            "matured_n": len(mature),
            "hit_n": hits,
            "false_alarm_n": len(mature)-hits,
            "pending_n": sum(row["outcomes"][name]["maturity"] == "PENDING" for row in rows),
            "unknown_n": sum(row["outcomes"][name]["maturity"].startswith("UNKNOWN") for row in rows),
            "hit_rate_descriptive": round(hits/len(mature), 5) if mature else None,
            "warning_skill_or_edge": None,
        }
    return {
        "contract": CONTRACT, "asof_utc": iso(asof),
        "status": "EXPOST_RESEARCH_NOT_ALERTING",
        "thresholds": {k: {"horizon_hours": h, "btc_close_decline_pct": p}
                       for k,(h,p) in HORIZONS.items()},
        "warning_state_counts": dict(sorted(counts.items())),
        "new_warning_or_escalation_events": len(rows),
        "horizons": horizon_summary, "alerts": rows,
        "no_warning_snapshot_controls": no_warning_snapshot_controls,
        # Legacy ordinal risk snapshots are not explicit negative warnings.
        # Neither freeze availability nor weekly risk renewal carries an
        # authenticated per-slot negative assertion/publication witness.
        "strict_no_warning_readiness": {
            "contract": "PULLBACK_STRICT_NO_WARNING_READINESS_v1",
            "status": "BLOCKED_NO_AUTHENTICATED_AT_ISSUE_NEGATIVE_RECEIPT",
            "legacy_descriptive_candidates_n": len(no_warning_candidates),
            "legacy_descriptive_slots_n": len(controls),
            "strict_negative_slots_n": 0,
            "matched_control_credit_allowed": False,
            "false_negative_recall": None,
        },
        "same_issuance_price_only_context": baseline_context,
        "protect_review_action_band_shadow": protect_review_action_band(admitted, market, asof),
        "repeated_elevated_count_is_not_warning_success": True,
        "expired_alert_cannot_be_credited_from_later_drop": True,
        "false_negative_recall_unknown_without_matched_no_alert_grid": True,
        "first_known_publication_verified": False,
        "prospective_holdout_completed": False,
        "independent_event_clustering_verified": False,
        "calibrated_probability": None, "economically_executable_edge": None,
        "automatic_model_reweighting": False,
        "trade_permission": "NONE",
    }

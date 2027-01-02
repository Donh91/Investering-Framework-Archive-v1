#!/usr/bin/env python3
"""Non-binding automated market-state assembly from existing GitHub owners."""
from __future__ import annotations

import argparse
import contextlib
import csv
import hashlib
import io
import json
import math
import os
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Mapping

from scripts.data_ping import truth_integrity as ti

REPO = "Donh91/Investering-Framework-Archive-v1"
REPOSITORY = REPO
CONTRACT = "AUTO_MARKET_STATE_PACKET_v1"
POINTER = "AUTO_MARKET_STATE_LATEST_POINTER_v1"
SCORE = "MANUAL_DATA_PING_REPLACEMENT_SCORE_v1"
EVIDENCE_IDENTITY = "AUTO_MARKET_STATE_EVIDENCE_IDENTITY_v1"
PUBLISHED = "PUBLISHED"
SAME_EVIDENCE_NOOP = "SAME_EVIDENCE_NOOP"
# A pure replay changes only these, so they never enter the evidence identity: AUTO's own
# generation clock, the whole-repo HEAD, predecessor-relative fields and per-run ages.
EVIDENCE_IDENTITY_EXCLUDED = (
    "packet_generated_at_utc", "source_snapshot", "predecessor", "deltas_since_prior_auto_packet",
    "source_health.*.(everything except status/classification; provenance, ages, timestamps)",
    "normalized_state.entry_signal_reference.generated_at_utc",
    "normalized_state.altseason_carry.age_hours", "normalized_state.altseason_carry.carry_origin",
)
_STATUS_KEYS = ("status", "classification", "hourly_status")
ENTRY_LATEST_PATH = "04_MARKET_LEARNING/entry_signals/LATEST.json"
# How the Entry reference was bound (provenance only, never part of the evidence identity). The
# Entry run writes its LATEST before the workflow commits, so its wrapper passes that reference
# explicitly; the committed HEAD binding remains for standalone callers only.
ENTRY_BINDING_EXPLICIT = "EXPLICIT_ENTRY_RUN_OUTPUT"
ENTRY_BINDING_COMMITTED = "COMMITTED_HEAD_SNAPSHOT"
REGISTRY = "02_DATA_PING/source_integrations/2026-09-02__auto-market-state-source-admission-v1_1.json"
REPLAY = "02_DATA_PING/development_validation/2026-09-01__auto-market-state-replay-report-v1.json"
BREADTH_OWNER = "03_DAILY_CAPTURE_LOGS/breadth_rich/LATEST.json"
BREADTH_OWNER_CONTRACTS = frozenset({"RICH_BREADTH_CHECKPOINT_v1", "C5E_TOP100_BREADTH_OWNER_v1_2"})
DEFAULT_ROOT = Path("04_MARKET_LEARNING/entry_signals/auto_market_state")
AUTH = {
    "binding": False,
    "canonical_acceptance": False,
    "canonical_market_state": False,
    "state_change": False,
    "portfolio_action": False,
    "model_weight_change": False,
    "market_threshold_change": False,
    "purpose": "AUTOMATED_NON_BINDING_STATE_ASSEMBLY_AND_QA",
}
AUTHORITY = AUTH
LANES = (
    "hourly_market", "live_anchor", "btc_dominance", "derivatives", "breadth", "settled_etf",
    "stablecoin_liquidity", "macro_risk", "sentiment", "altseason_context", "catalyst_context",
    "entry_signal_reference",
)
# BC 90d carry: last valid published value from an earlier capture, max age.
ALTSEASON_CARRY_MAX_HOURS = 72
# BC (Top-50) vs CMC (Top-100) 90d methods legitimately differ; only a gap
# above this many index points is flagged, and only as a warning.
ALTSEASON_CROSSCHECK_DIVERGENCE_POINTS = 35


def canon(value: Any) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False) + "\n").encode()


def h(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def num(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    out = float(value)
    return out if math.isfinite(out) else None


def ptime(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if stamp.utcoffset() is None:
        return None
    return stamp.astimezone(timezone.utc)


def nested(value: Any, *keys: str) -> Any:
    for key in keys:
        if not isinstance(value, Mapping):
            return None
        value = value.get(key)
    return value


def read_json(snapshot: Any, path: str) -> tuple[Any, dict[str, Any]]:
    try:
        value, provenance = snapshot.read_json(path)
        return value, {"status": "PASS", "path": path, "provenance": provenance}
    except Exception as exc:
        return None, {"status": "UNAVAILABLE", "path": path, "classification": getattr(exc, "classification", type(exc).__name__), "detail": getattr(exc, "detail", str(exc))}


def resolve(snapshot: Any, path: str, contract: Any, now: datetime, max_age: timedelta) -> tuple[Any, dict[str, Any]]:
    try:
        policy = ti.FreshnessPolicy("AUTO_STATE_v1", retrieval_max_age=max_age, source_observation_max_age=max_age, pointer_max_age=max_age, coverage_max_lag=max_age)
        result = ti.resolve_pointer_chain(snapshot, path, contract, now_utc=now, freshness_policy=policy)
        status = "PASS" if result["freshness"]["status"] == "PASS" else "DEGRADED"
        return result, {"status": status, "classification": result["classification"], "freshness": result["freshness"], "pointer_path": result["pointer_path"], "target_path": result["target_path"], "provenance": result["provenance"]}
    except Exception as exc:
        return None, {"status": "FAIL", "classification": getattr(exc, "classification", type(exc).__name__), "detail": getattr(exc, "detail", str(exc)), "pointer_path": path}


def git_bytes(repo_root: Path, sha: str, path: str) -> tuple[bytes, dict[str, Any]]:
    raw = subprocess.check_output(["git", "show", f"{sha}:{path}"], cwd=repo_root)
    blob = subprocess.check_output(["git", "rev-parse", "--verify", f"{sha}:{path}"], cwd=repo_root, text=True).strip()
    return raw, {"repository": REPO, "exact_commit_sha": sha, "exact_path": path, "git_blob_sha": blob, "raw_response_sha256": h(raw)}


def hourly_price_fields_valid(row: Any) -> bool:
    """CSV prices must be finite, strictly positive numbers, not missing or bool."""
    if not isinstance(row, Mapping):
        return False
    for key in ("btc_close", "eth_close", "ethbtc_close"):
        value = row.get(key)
        if isinstance(value, bool):
            return False
        try:
            parsed = float(value)
        except (TypeError, ValueError, OverflowError):
            return False
        if not math.isfinite(parsed) or parsed <= 0:
            return False
    return True


def hourly_market_source_health(pointer_health: Mapping[str, Any], row_health: Mapping[str, Any]) -> dict[str, Any]:
    """A valid pointer is necessary but not sufficient for exact-row health."""
    result = {**pointer_health, "row": dict(row_health)}
    if pointer_health.get("status") != "PASS":
        result["status"] = pointer_health.get("status") or "UNAVAILABLE"
    elif row_health.get("status") != "PASS":
        result["status"] = "UNAVAILABLE"
        result["classification"] = row_health.get("classification") or "HOURLY_EXACT_ROW_UNAVAILABLE"
        result["pointer_classification"] = pointer_health.get("classification")
    return result


def hourly_row(repo_root: Path, sha: str, result: Mapping[str, Any]) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    end = ptime(nested(result, "target", "window_end_utc"))
    if not end:
        return None, {"status": "UNAVAILABLE", "classification": "HOURLY_WINDOW_END_UNAVAILABLE"}
    candle_open = end - timedelta(hours=1)
    path = f"03_DAILY_CAPTURE_LOGS/hourly/{candle_open:%Y/%m/%Y-%m-%d}.csv"
    try:
        raw, provenance = git_bytes(repo_root, sha, path)
        expected = iso(candle_open)
        rows = list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))
        row = next((item for item in reversed(rows) if item.get("timestamp_utc") == expected), None)
        if not row:
            return None, {"status": "UNAVAILABLE", "classification": "HOURLY_EXACT_ROW_MISSING", "expected": expected, "provenance": provenance}
        if not hourly_price_fields_valid(row):
            return None, {"status": "UNAVAILABLE", "classification": "HOURLY_EXACT_ROW_INVALID_REQUIRED_PRICES", "expected": expected, "provenance": provenance}
        return row, {"status": "PASS", "classification": "HOURLY_EXACT_ROW_BOUND", "timestamp_utc": expected, "provenance": provenance}
    except Exception as exc:
        return None, {"status": "UNAVAILABLE", "classification": type(exc).__name__, "detail": str(exc), "path": path}


def btc_d(repo_root: Path, sha: str, now: datetime) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    path = "03_DAILY_CAPTURE_LOGS/btc_d_cmc/latest/BTC_D_DIRECT_SOURCE_DAILY_2023_CURRENT.csv"
    try:
        raw, provenance = git_bytes(repo_root, sha, path)
        rows = list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))
        eligible = [row for row in rows if row.get("data_quality") == "PASS" and row.get("source_status") == "PUBLIC_SOURCE_BACKED" and ptime(row.get("source_timestamp")) and ptime(row["source_timestamp"]) <= now]
        if not eligible:
            return None, {"status": "UNAVAILABLE", "classification": "BTC_D_NO_ELIGIBLE_ROW"}
        row = max(eligible, key=lambda item: item["source_timestamp"])
        source_stamp = ptime(row["source_timestamp"])
        verified_stamp = ptime(row.get("source_verified_timestamp"))
        if source_stamp is None or verified_stamp is None or verified_stamp > now:
            return None, {"status": "UNAVAILABLE", "classification": "BTC_D_FRESHNESS_TIMESTAMP_INVALID", "provenance": provenance}
        try:
            settled_date = datetime.fromisoformat(row["date_utc"]).date()
        except (KeyError, ValueError):
            return None, {"status": "UNAVAILABLE", "classification": "BTC_D_SETTLED_DATE_INVALID", "provenance": provenance}
        calendar_lag_days = (now.date() - settled_date).days
        verification_age = (now - verified_stamp).total_seconds()
        freshness_ok = 0 <= calendar_lag_days <= 2 and 0 <= verification_age <= timedelta(hours=36).total_seconds()
        return {"value_pct": float(row["btc_d_close"]), "date_utc": row["date_utc"], "source_timestamp": row["source_timestamp"], "source_verified_timestamp": row["source_verified_timestamp"], "source_provider": row["source_provider"], "source_convention": row["source_convention"], "settlement_semantics": "LATEST_COMPLETE_DAILY_ROW_NOT_INTRADAY_POINT"}, {"status": "PASS" if freshness_ok else "DEGRADED", "classification": "BTC_D_LATEST_ELIGIBLE_SETTLED_ROW" if freshness_ok else "BTC_D_SETTLED_OWNER_STALE", "calendar_lag_days": calendar_lag_days, "verification_age_seconds": verification_age, "freshness_semantics": "SOURCE_VERIFICATION_FRESHNESS_PLUS_SETTLED_CALENDAR_LAG", "provenance": provenance}
    except Exception as exc:
        return None, {"status": "UNAVAILABLE", "classification": type(exc).__name__, "detail": str(exc)}


def stablecoin(value: Any) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    if not isinstance(value, Mapping) or value.get("contract") != "DEFILLAMA_STABLECOIN_LIQUIDITY_OWNER_v1_1":
        return None, {"status": "UNAVAILABLE", "classification": "STABLECOIN_CONTRACT_UNAVAILABLE"}
    global_state = value.get("global") or {}
    semantics = value.get("evidence_semantics") or {}
    authority = value.get("authority") or {}
    if num(global_state.get("total_usd")) is None:
        return None, {"status": "UNAVAILABLE", "classification": "STABLECOIN_NON_NORMALIZABLE_GLOBAL"}
    if semantics.get("evidence_role") != "SUPPLY_LIQUIDITY" or semantics.get("deployment_confirmation") != "NOT_ESTABLISHED":
        return None, {"status": "FAIL", "classification": "STABLECOIN_SEMANTICS_ESCALATED"}
    if any(authority.get(key) is True for key in ("binding", "canonical_acceptance", "state_change", "portfolio_action")):
        return None, {"status": "FAIL", "classification": "STABLECOIN_AUTHORITY_ESCALATION"}
    source_timestamp = None
    if isinstance(global_state.get("timestamp"), (int, float)) and not isinstance(global_state.get("timestamp"), bool):
        try:
            source_timestamp = iso(datetime.fromtimestamp(float(global_state["timestamp"]), tz=timezone.utc))
        except (OverflowError, OSError, ValueError):
            source_timestamp = None
    return {
        "total_usd": num(global_state.get("total_usd")),
        "change_1d_pct": num(global_state.get("change_1d_pct")),
        "change_7d_pct": num(global_state.get("change_7d_pct")),
        "change_30d_pct": num(global_state.get("change_30d_pct")),
        "source_timestamp": source_timestamp,
        "retrieved_at_utc": value.get("retrieved_at_utc"),
        "evidence_role": "SUPPLY_LIQUIDITY",
        "deployment_confirmation": "NOT_ESTABLISHED",
    }, {"status": "PASS", "classification": "STABLECOIN_SUPPLY_LIQUIDITY_NORMALIZED"}


def etf(value: Any) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    if not isinstance(value, Mapping) or value.get("contract") != "DAILY_SETTLED_ETF_CALIBRATION_v2":
        return None, {"status": "UNAVAILABLE", "classification": "ETF_CONTRACT_UNAVAILABLE"}
    rows = {row.get("asset"): row for row in value.get("rows", []) if isinstance(row, Mapping)}
    valid = all(asset in rows and rows[asset].get("session_final") is True and rows[asset].get("total_parity") is True and num(rows[asset].get("reported_total")) is not None for asset in ("BTC", "ETH"))
    if not valid:
        return None, {"status": "UNAVAILABLE", "classification": "ETF_FINALITY_OR_PARITY_UNAVAILABLE"}
    return {
        "session_date": value.get("session_date"),
        "retrieved_at_utc": value.get("retrieved_at_utc"),
        "btc_reported_total_musd": num(rows["BTC"]["reported_total"]),
        "eth_reported_total_musd": num(rows["ETH"]["reported_total"]),
        "session_final": True,
        "total_parity": True,
    }, {"status": "PASS", "classification": "ETF_SETTLED_FINAL_PARITY"}


def read_json_lane(snapshot: Any, path: str) -> tuple[Any, dict[str, Any]]:
    return read_json(snapshot, path)


def normalize_stablecoin(value: Any, *, now_utc: datetime | None = None) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    out, health = stablecoin(value)
    if out is not None:
        out = {**out, "evidence_semantics": {"evidence_role": "SUPPLY_LIQUIDITY", "deployment_confirmation": "NOT_ESTABLISHED"}}
    return out, health


def normalize_crosscheck(primary: Any, crosscheck: Any, *, primary_family: str, crosscheck_family: str, comparable: bool = True, tolerance_pct: float = 0.25) -> dict[str, Any]:
    base = {"primary_family": primary_family, "crosscheck_family": crosscheck_family, "independent": primary_family != crosscheck_family, "independent_source_family": primary_family != crosscheck_family, "comparable": comparable, "owner_switch_permitted": False, "market_interpretation": "NONE", "difference_pct": None}
    if primary is None:
        return {**base, "status": "STALE_PRIMARY"}
    if crosscheck is None:
        return {**base, "status": "STALE_CROSSCHECK"}
    if not comparable:
        return {**base, "status": "NOT_COMPARABLE"}
    try:
        difference = abs(float(primary) - float(crosscheck)) / max(abs(float(primary)), 1e-12) * 100
    except Exception:
        return {**base, "status": "SCHEMA_MISMATCH"}
    return {**base, "status": "AGREE" if difference <= tolerance_pct else "TRUE_CONFLICT", "difference_pct": difference, "relative_difference_pct": difference}


def normalize_etf(result: Any, *, now_utc: datetime | None = None) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    value = result.get("target") if isinstance(result, Mapping) and isinstance(result.get("target"), Mapping) else result
    out, health = etf(value)
    if out is None and isinstance(value, Mapping) and value.get("contract") == "DAILY_SETTLED_ETF_CALIBRATION_v2":
        rows = {row.get("asset"): row for row in value.get("rows", []) if isinstance(row, Mapping)}
        if any(rows.get(asset, {}).get("session_final") is not True for asset in ("BTC", "ETH")):
            health = {"status": "UNAVAILABLE", "classification": "ETF_SESSION_NOT_FINAL"}
    return out, health


def normalize_breadth(value: Any, *, now_utc: datetime, max_age: timedelta = timedelta(hours=8)) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    if not isinstance(value, Mapping):
        return None, {"status": "UNAVAILABLE", "classification": "BREADTH_OWNER_UNAVAILABLE"}
    contract = value.get("contract")
    if contract not in BREADTH_OWNER_CONTRACTS:
        return None, {"status": "UNAVAILABLE", "classification": "BREADTH_CONTRACT_UNAVAILABLE", "observed_contract": contract}
    try:
        validated = ti.validate_breadth_owner_interface(value)
    except Exception as exc:
        return None, {"status": "FAIL", "classification": getattr(exc, "classification", "BREADTH_OWNER_INTERFACE_FAIL"), "detail": getattr(exc, "detail", str(exc))}
    stamp_text = (
        value.get("retrieved_at_utc")
        or value.get("retrieval_timestamp")
        or nested(value, "observation", "retrieval_timestamp_utc")
    )
    stamp = ptime(stamp_text)
    if stamp is None:
        return None, {"status": "UNAVAILABLE", "classification": "BREADTH_TIMESTAMP_UNAVAILABLE", "source_contract": contract}
    if stamp > now_utc:
        return None, {"status": "FAIL", "classification": "BREADTH_FUTURE_TIMESTAMP", "retrieved_at_utc": stamp_text, "source_contract": contract}
    age = now_utc - stamp
    if age > max_age:
        return None, {"status": "DEGRADED", "classification": "BREADTH_OWNER_STALE", "age_seconds": age.total_seconds(), "retrieved_at_utc": stamp_text, "source_contract": contract}
    return dict(value), {"status": "PASS", "classification": validated["classification"], "evidence_role": validated["evidence_role"], "canonical_large_cap_breadth": validated["canonical_large_cap_breadth"], "canonical_broad_alt_breadth": validated["canonical_broad_alt_breadth"], "retrieved_at_utc": stamp_text, "source_contract": contract, "age_seconds": age.total_seconds()}


def _breadth_point(value: Any, source: str) -> dict[str, Any] | None:
    if not isinstance(value, Mapping):
        return None
    aggregate = value.get("aggregate") if isinstance(value.get("aggregate"), Mapping) else value
    advancers = num(aggregate.get("advancers"))
    decliners = num(aggregate.get("decliners"))
    flat = num(aggregate.get("flat"))
    count = num(aggregate.get("constituent_count")) or num(nested(value, "universe", "constituent_count"))
    ratio = num(aggregate.get("advance_ratio"))
    if ratio is None and advancers is not None and count not in (None, 0):
        ratio = advancers / count
    observed_at = (
        value.get("retrieved_at_utc")
        or nested(value, "observation", "retrieval_timestamp_utc")
        or value.get("retrieval_timestamp")
    )
    if ratio is None and advancers is None and decliners is None:
        return None
    return {
        "source": source,
        "observed_at_utc": observed_at,
        "advance_ratio": ratio,
        "advancers": int(advancers) if advancers is not None else None,
        "decliners": int(decliners) if decliners is not None else None,
        "flat": int(flat) if flat is not None else None,
        "constituent_count": int(count) if count is not None else None,
        "membership_hash": value.get("membership_hash") or nested(value, "universe", "membership_hash"),
        "evidence_role": nested(value, "evidence_semantics", "evidence_role")
        or nested(value, "aggregate", "evidence_semantics", "evidence_role")
        or "PROXY_ONLY",
    }


def select_current_breadth(rich_breadth: Any, live_anchor_breadth: Any) -> dict[str, Any] | None:
    """Select the freshest same-family point-in-time breadth observation without double voting.

    Rich breadth remains the owner for richer statistics such as equal-weight return.
    This selector only provides the freshest overlapping breadth counts/ratio.
    """
    candidates = [
        _breadth_point(rich_breadth, "RICH_BREADTH_OWNER"),
        _breadth_point(live_anchor_breadth, "LIVE_ANCHOR_BREADTH_REFERENCE"),
    ]
    candidates = [row for row in candidates if row is not None]
    if not candidates:
        return None

    def rank(row: Mapping[str, Any]) -> tuple[int, datetime]:
        stamp = ptime(row.get("observed_at_utc"))
        return (1 if stamp is not None else 0, stamp or datetime.min.replace(tzinfo=timezone.utc))

    selected = max(candidates, key=rank)
    comparison = None
    if len(candidates) == 2:
        a, b = candidates
        ar, br = num(a.get("advance_ratio")), num(b.get("advance_ratio"))
        comparison = {
            "same_upstream_family": True,
            "independent_vote": False,
            "advance_ratio_absolute_difference": None if ar is None or br is None else abs(ar - br),
            "older_source": min(candidates, key=rank).get("source"),
            "newer_source": max(candidates, key=rank).get("source"),
        }
    return {
        **selected,
        "selection_semantics": "FRESHEST_SAME_FAMILY_POINT_ONLY_NO_DOUBLE_VOTE",
        "candidate_count": len(candidates),
        "temporal_comparison": comparison,
    }


NON_BETA_PROXY_EXCLUSIONS: dict[str, str] = {
    # Explicit point-in-time transmission exclusions only. These assets remain
    # untouched in the Rich Breadth owner/universe so membership continuity is preserved.
    "figure-heloc": "TOKENIZED_CREDIT_RWA",
    "tether-gold": "TOKENIZED_COMMODITY",
    "hashnote-usyc": "TOKENIZED_TREASURY_OR_CASH_EQUIVALENT",
    "ondo-us-dollar-yield": "TOKENIZED_TREASURY_OR_CASH_EQUIVALENT",
    "blackrock-usd-institutional-digital-liquidity-fund": "TOKENIZED_MONEY_MARKET",
    "pax-gold": "TOKENIZED_COMMODITY",
    "spiko-amundi-overnight-swap-fund-eur": "TOKENIZED_MONEY_MARKET",
    "united-stables": "STABLE_VALUE_ASSET",
    "falcon-finance": "STABLE_VALUE_ASSET",
    "bfusd": "STABLE_VALUE_ASSET",
    "usdgo": "STABLE_VALUE_ASSET",
    "blockchain-capital": "TOKENIZED_FUND",
    "superstate-short-duration-us-government-securities-fund-ustb": "TOKENIZED_TREASURY",
    "eutbl": "TOKENIZED_TREASURY",
    "janus-henderson-anemoy-aaa-clo-fund": "TOKENIZED_CREDIT_RWA",
    "kinesis-gold": "TOKENIZED_COMMODITY",
}


def capitalization_transmission_proxy(breadth: Any) -> dict[str, Any]:
    """Measure crypto-beta rank-bucket participation without changing the owner universe.

    Rich Breadth intentionally preserves its point-in-time Top-100 membership.
    This downstream proxy excludes only an explicit reviewed list of obvious
    tokenized commodities, stable-value/cash-equivalent instruments and tokenized
    funds/credit so those assets do not masquerade as alt-beta transmission.
    These remain descriptive proxy buckets only, with zero execution authority.
    """
    rows = breadth.get("constituents") if isinstance(breadth, Mapping) else None
    rows = rows if isinstance(rows, list) else []
    valid = [row for row in rows if isinstance(row, Mapping) and num(row.get("filtered_rank")) is not None and num(row.get("change_24h_pct")) is not None]
    btc = next((num(row.get("change_24h_pct")) for row in valid if row.get("asset_id") == "bitcoin"), None)
    eth = next((num(row.get("change_24h_pct")) for row in valid if row.get("asset_id") == "ethereum"), None)
    excluded_non_beta_assets = [
        {
            "asset_id": str(row.get("asset_id") or ""),
            "symbol": row.get("symbol"),
            "filtered_rank": int(float(row["filtered_rank"])),
            "market_cap_usd": num(row.get("market_cap_usd")),
            "return_24h_pct": num(row.get("change_24h_pct")),
            "exclusion_class": NON_BETA_PROXY_EXCLUSIONS[str(row.get("asset_id"))],
        }
        for row in valid
        if str(row.get("asset_id")) in NON_BETA_PROXY_EXCLUSIONS
    ]

    definitions = {
        "LARGE_ALT_PROXY": (3, 20, "TOP100_FULL_RANK_WINDOW"),
        "MID_ALT_PROXY": (21, 50, "TOP100_FULL_RANK_WINDOW"),
        "SMALL_ALT_PROXY": (51, 100, "TOP100_TAIL_ONLY_NOT_FULL_SMALL_CAP_UNIVERSE"),
    }
    buckets: dict[str, Any] = {}
    for name, (lo, hi, coverage) in definitions.items():
        raw_selected = [
            row for row in valid
            if lo <= int(float(row["filtered_rank"])) <= hi
        ]
        excluded_in_bucket = [
            row for row in raw_selected
            if str(row.get("asset_id")) in NON_BETA_PROXY_EXCLUSIONS
        ]
        selected = [
            row for row in raw_selected
            if str(row.get("asset_id")) not in NON_BETA_PROXY_EXCLUSIONS
        ]
        changes = [float(row["change_24h_pct"]) for row in selected]
        if not changes:
            buckets[name] = {
                "status": "UNAVAILABLE",
                "rank_window": [lo, hi],
                "coverage": coverage,
                "raw_rank_window_constituent_count": len(raw_selected),
                "excluded_non_beta_count": len(excluded_in_bucket),
                "constituent_count": 0,
            }
            continue
        adv = sum(v > 0 for v in changes)
        buckets[name] = {
            "status": "OBSERVED_PROXY",
            "rank_window": [lo, hi],
            "coverage": coverage,
            "raw_rank_window_constituent_count": len(raw_selected),
            "excluded_non_beta_count": len(excluded_in_bucket),
            "constituent_count": len(changes),
            "advance_ratio_24h": round(adv / len(changes), 6),
            "median_return_24h_pct": round(float(__import__("statistics").median(changes)), 6),
            "equal_weight_return_24h_pct": round(sum(changes) / len(changes), 6),
            "outperforming_btc_share_24h": None if btc is None else round(sum(v > btc for v in changes) / len(changes), 6),
            "outperforming_eth_share_24h": None if eth is None else round(sum(v > eth for v in changes) / len(changes), 6),
            "membership": [
                {
                    "asset_id": row.get("asset_id"),
                    "symbol": row.get("symbol"),
                    "filtered_rank": int(float(row["filtered_rank"])),
                    "market_cap_usd": num(row.get("market_cap_usd")),
                    "return_24h_pct": num(row.get("change_24h_pct")),
                }
                for row in selected
            ],
        }
    buckets["MICROCAP_PROXY"] = {
        "status": "UNAVAILABLE",
        "coverage": "BELOW_TOP100_SOURCE_UNIVERSE_NOT_OBSERVED",
        "reason": "Current Rich Breadth owner cannot represent the framework microcap universe.",
    }
    return {
        "contract": "CAPITALIZATION_TRANSMISSION_PROXY_v2",
        "source_universe": nested(breadth, "universe", "identifier"),
        "source_membership_hash": nested(breadth, "universe", "membership_hash") or nested(breadth, "aggregate", "membership_hash"),
        "source_retrieved_at_utc": (
            breadth.get("retrieved_at_utc")
            or breadth.get("retrieval_timestamp")
            or nested(breadth, "observation", "retrieval_timestamp_utc")
        ) if isinstance(breadth, Mapping) else None,
        "bucket_semantics": "FILTERED_TOP100_RANK_WINDOWS_EXPLICIT_NON_BETA_EXCLUSIONS_PROXY_ONLY",
        "non_beta_exclusion_policy": {
            "policy_id": "CAP_TRANSMISSION_NON_BETA_EXCLUSIONS_2026_10_01_A",
            "scope": "DOWNSTREAM_PROXY_ONLY_OWNER_UNIVERSE_UNCHANGED",
            "match_semantics": "EXACT_ASSET_ID_ONLY_NO_HEURISTIC_INFERENCE",
            "excluded_asset_ids": sorted(NON_BETA_PROXY_EXCLUSIONS),
        },
        "excluded_non_beta_assets": excluded_non_beta_assets,
        "excluded_non_beta_count": len(excluded_non_beta_assets),
        "btc_return_24h_pct": btc,
        "eth_return_24h_pct": eth,
        "buckets": buckets,
        "authority": {
            "binding": False,
            "canonical_rotation": False,
            "portfolio_action": False,
            "market_threshold_change": False,
            "execution_weight": 0,
        },
    }


def latest_macro(repo_root: Path, sha: str, now: datetime, *, max_age: timedelta = timedelta(hours=36)) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    prefix = "03_DAILY_CAPTURE_LOGS/captures"
    try:
        names = subprocess.check_output(["git", "ls-tree", "-r", "--name-only", sha, "--", prefix], cwd=repo_root, text=True).splitlines()
    except Exception as exc:
        return None, {"status": "UNAVAILABLE", "classification": "MACRO_CAPTURE_ENUMERATION_FAILED", "detail": str(exc)}
    candidates = [path for path in names if path.endswith(".json") and "/20" in path and not path.endswith("/LATEST.json")]
    for path in reversed(sorted(candidates)[-48:]):
        try:
            raw, provenance = git_bytes(repo_root, sha, path)
            value = json.loads(raw)
        except Exception:
            continue
        if not isinstance(value, Mapping) or value.get("contract") != "DAILY_LIVE_ANCHOR_INDEX_v3":
            continue
        macro = nested(value, "market_metrics", "macro")
        if not isinstance(macro, Mapping) or not macro:
            continue
        stamp = ptime(value.get("captured_at_utc"))
        if stamp is None or stamp > now:
            continue
        age = now - stamp
        if age > max_age:
            return None, {"status": "UNAVAILABLE", "classification": "MACRO_OWNER_STALE", "source_capture_path": path, "source_capture_utc": value.get("captured_at_utc"), "age_seconds": age.total_seconds(), "provenance": provenance}
        return dict(macro), {"status": "PASS", "classification": "LATEST_ELIGIBLE_SLOW_MACRO_CONTEXT", "source_capture_path": path, "source_capture_utc": value.get("captured_at_utc"), "age_seconds": age.total_seconds(), "reuse_semantics": "SOURCE_CADENCE_CONTEXT_REUSE_NOT_FORWARD_FILL", "provenance": provenance}
    return None, {"status": "UNAVAILABLE", "classification": "NO_ELIGIBLE_SLOW_MACRO_CAPTURE", "reuse_semantics": "SOURCE_CADENCE_CONTEXT_REUSE_NOT_FORWARD_FILL"}


def decision_lanes(registry: Any) -> tuple[str, ...]:
    if not isinstance(registry, Mapping):
        return LANES
    by_lane = {row.get("manual_replacement_lane"): row for row in registry.get("sources", []) if isinstance(row, Mapping) and row.get("manual_replacement_lane") in LANES}
    return tuple(lane for lane in LANES if by_lane.get(lane, {}).get("decision_context_required", True) is not False)


def replacement_score(registry: Any, health: Mapping[str, Mapping[str, Any]], replay: Any) -> dict[str, Any]:
    entries = registry.get("sources", []) if isinstance(registry, Mapping) else []
    by_lane = {row.get("manual_replacement_lane"): row for row in entries if isinstance(row, Mapping)}
    total = len(LANES)
    required = decision_lanes(registry)
    acquisition = sum(bool(by_lane.get(lane, {}).get("unattended_git_owner")) for lane in LANES)
    normalization = sum(bool(by_lane.get(lane, {}).get("normalization_contract")) for lane in LANES)
    ready = sum(health.get(lane, {}).get("status") == "PASS" for lane in required)
    parity = replay.get("packet_parity_pct") if isinstance(replay, Mapping) else None
    packets = replay.get("packets_replayed", 0) if isinstance(replay, Mapping) else 0
    fields = replay.get("comparable_fields", 0) if isinstance(replay, Mapping) else 0
    a_score = round(acquisition / total * 100, 2)
    b_score = round(normalization / total * 100, 2)
    d_score = round(ready / len(required) * 100, 2) if required else 100.0
    e_score = round((total - acquisition) / total * 100, 2)
    return {"contract": SCORE, "denominator": {"functional_lanes": total, "lanes": list(LANES), "decision_context_required_lanes": len(required), "decision_context_lanes": list(required)}, "acquisition_automation_pct": a_score, "normalization_validation_automation_pct": b_score, "packet_parity_pct": parity, "packet_parity_evidence": {"status": "MEASURED" if isinstance(parity, (int, float)) else "UNMEASURED_LINEAGE_GAP", "packets": packets, "comparable_fields": fields}, "decision_context_readiness_pct": d_score, "manual_input_residual_pct": e_score, "A_acquisition_automation_pct": a_score, "B_normalization_validation_pct": b_score, "C_packet_parity_pct": parity, "D_decision_context_readiness_pct": d_score, "E_manual_input_residual_pct": e_score, "no_blended_marketing_score": True, "blended_marketing_score": "NOT_COMPUTED"}


def prior_packet(snapshot: Any) -> tuple[Any, dict[str, Any]]:
    """Read the predecessor only when pointer, packet and canonical bytes agree."""
    pointer, pointer_health = read_json(snapshot, "04_MARKET_LEARNING/entry_signals/auto_market_state/LATEST.json")
    if pointer is None:
        # Missing and unreadable Git objects share GITHUB_SOURCE_READ_FAIL.
        # Only a successful exact-commit tree lookup proving path ABSENCE may
        # mean legitimate first-packet startup; existing corrupt blobs fail closed.
        if pointer_health.get("classification") == "GITHUB_SOURCE_READ_FAIL":
            try:
                absent = (
                    isinstance(snapshot, ti.GitCliSnapshot)
                    and snapshot.pinned_path_absent(
                        "04_MARKET_LEARNING/entry_signals/auto_market_state/LATEST.json"
                    )
                )
            except Exception:
                return None, {"status": "UNAVAILABLE", "classification": "PREDECESSOR_POINTER_ABSENCE_UNVERIFIED"}
            if absent:
                return None, {"status": "NOT_AVAILABLE_FIRST_PACKET"}
        return None, {"status": "UNAVAILABLE", "classification": "PREDECESSOR_POINTER_UNREADABLE"}

    def reject(reason: str) -> tuple[None, dict[str, Any]]:
        return None, {"status": "UNAVAILABLE", "classification": "PREDECESSOR_PACKET_IDENTITY_FAIL", "reason": reason}

    if not isinstance(pointer, Mapping) or pointer.get("contract") != POINTER:
        return reject("POINTER_CONTRACT_MISMATCH")
    packet_path = pointer.get("packet_path")
    declared = pointer.get("packet_sha256")
    if not isinstance(packet_path, str) or not packet_path:
        return reject("POINTER_TARGET_MISSING")
    if not isinstance(declared, str) or len(declared) != 64 or any(
        char not in "0123456789abcdef" for char in declared
    ):
        return reject("POINTER_DIGEST_INVALID")

    packet, packet_health = read_json(snapshot, packet_path)
    if packet is None:
        return None, {
            "status": "UNAVAILABLE",
            "classification": packet_health.get("classification", "PREDECESSOR_TARGET_UNAVAILABLE"),
        }
    if not isinstance(packet, Mapping) or packet.get("contract") != CONTRACT:
        return reject("PACKET_CONTRACT_MISMATCH")
    packet_digest = packet.get("packet_sha256")
    if not isinstance(packet_digest, str) or packet_digest != declared:
        return reject("PACKET_POINTER_DIGEST_MISMATCH")
    try:
        recalculated = h(canon({key: value for key, value in packet.items() if key != "packet_sha256"}))
    except (TypeError, ValueError, OverflowError):
        return reject("PACKET_CANONICAL_HASH_INVALID")
    if recalculated != packet_digest:
        return reject("PACKET_CONTENT_DIGEST_MISMATCH")
    return packet, {"status": "AVAILABLE", "packet_sha256": declared}


def delta(current: Any, predecessor: Any) -> dict[str, Any] | None:
    if num(current) is None or num(predecessor) is None:
        return None
    current_value = float(current)
    predecessor_value = float(predecessor)
    return {"absolute": current_value - predecessor_value, "pct": None if predecessor_value == 0 else (current_value / predecessor_value - 1) * 100}


def sentiment_source_health(sentiment: Any) -> dict[str, str]:
    """PASS only for the original Official Compass required CFGI fields.

    A truthy wrapper such as {"cfgi": {}} is incomplete, not a healthy
    source. This does not invent a score, change a trading rule or impose
    a new age/threshold policy on the referenced source.
    """
    symbols = nested(sentiment, "cfgi", "symbols")
    complete = isinstance(symbols, Mapping) and all(
        isinstance(symbols.get(symbol), Mapping)
        and num(symbols[symbol].get("score")) is not None
        # A row the owner collector marked stale is not a current observation (#2153).
        and symbols[symbol].get("owner_status", "PASS") == "PASS"
        and symbols[symbol].get("stale") is not True
        for symbol in ("MARKET", "BTC", "ETH")
    )
    market = symbols.get("MARKET") if isinstance(symbols, Mapping) else None
    complete = bool(
        complete
        and isinstance(market.get("classification"), str)
        and market["classification"].strip()
    )
    return {
        "status": "PASS" if complete else "UNAVAILABLE",
        "classification": (
            "LIVE_ANCHOR_SENTIMENT"
            if complete else "LIVE_ANCHOR_SENTIMENT_CFGI_REQUIRED_FIELDS_MISSING"
        ),
    }


def _bc90_score(altseason: Any) -> float | None:
    """The BlockchainCenter 90-day published score when PASS and in 0..100."""
    bc = nested(altseason, "blockchaincenter_altcoin_season")
    score = num(nested(bc, "horizons", "90", "published_score"))
    if isinstance(bc, Mapping) and bc.get("status") == "PASS" and score is not None and 0 <= score <= 100:
        return score
    return None


def live_altseason_has_observation(altseason: Any) -> bool:
    """PASS only for the BlockchainCenter 90-day score consumed by Kompas."""
    return _bc90_score(altseason) is not None


def altseason_carry_candidate(prior: Any) -> dict[str, Any] | None:
    """Most recent valid BC 90d observation held by the verified predecessor packet.

    Either the predecessor's own fresh BC 90d observation, or the carry it
    already exposed. The carried value is the source's published value, never
    interpolated, and the age is always measured from the ORIGINAL source
    retrieval, so chained carries can never extend the window.
    """
    bc = nested(prior, "normalized_state", "altseason_context", "blockchaincenter_altcoin_season")
    score = _bc90_score(nested(prior, "normalized_state", "altseason_context"))
    if score is not None and ptime(nested(bc, "retrieved_at_utc")) is not None:
        return {
            "value": score,
            "source_retrieved_at_utc": bc["retrieved_at_utc"],
            "source_observation_date_utc": bc.get("observation_date_utc"),
            "source_raw_sha256": bc.get("source_raw_sha256"),
            "source_packet_generated_at_utc": nested(prior, "packet_generated_at_utc"),
            "carry_origin": "PREDECESSOR_PACKET_FRESH_OBSERVATION",
        }
    previous = nested(prior, "normalized_state", "altseason_carry")
    value = num(nested(previous, "value"))
    if (isinstance(previous, Mapping) and value is not None and 0 <= value <= 100
            and ptime(previous.get("source_retrieved_at_utc")) is not None):
        return {
            "value": value,
            "source_retrieved_at_utc": previous["source_retrieved_at_utc"],
            "source_observation_date_utc": previous.get("source_observation_date_utc"),
            "source_raw_sha256": previous.get("source_raw_sha256"),
            "source_packet_generated_at_utc": previous.get("source_packet_generated_at_utc"),
            "carry_origin": "PREDECESSOR_PACKET_CARRY",
        }
    return None


def altseason_source_health(fresh: bool, prior: Any, now: datetime) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """Three-state BC 90d health: PASS, DEGRADED_CARRY (<= 72h), UNAVAILABLE.

    ``fresh`` is live_altseason_has_observation() of the current capture.
    DEGRADED_CARRY is never PASS: every consumer gating on PASS is unchanged.
    CoinMarketCap is never used as the value (different methodology).
    """
    if fresh:
        return {"status": "PASS", "classification": "LIVE_ANCHOR_ALTSEASON_CONTEXT"}, None
    unavailable = {"status": "UNAVAILABLE", "classification": "BLOCKCHAINCENTER_90D_REQUIRED_VALUE_UNAVAILABLE"}
    candidate = altseason_carry_candidate(prior)
    source_time = ptime(nested(candidate, "source_retrieved_at_utc"))
    if candidate is None or source_time is None or source_time > now:
        return unavailable, None
    age = now - source_time
    if age > timedelta(hours=ALTSEASON_CARRY_MAX_HOURS):
        return unavailable, None
    carry = {
        **candidate,
        "age_hours": round(age.total_seconds() / 3600, 6),
        "max_age_hours": ALTSEASON_CARRY_MAX_HOURS,
        "semantics": "LAST_VALID_PUBLISHED_VALUE_CARRIED_NOT_INTERPOLATED_NOT_PASS",
    }
    return {
        "status": "DEGRADED_CARRY",
        "classification": "BLOCKCHAINCENTER_90D_CARRIED_FROM_PRIOR_CAPTURE",
        "carry_age_hours": carry["age_hours"],
        "carry_source_retrieved_at_utc": carry["source_retrieved_at_utc"],
        "carry_max_age_hours": ALTSEASON_CARRY_MAX_HOURS,
    }, carry


def altseason_crosscheck(altseason: Any) -> dict[str, Any]:
    """Informational BC-vs-CMC 90d warning only; it changes no signal or value."""
    bc = _bc90_score(altseason)
    cmc_row = nested(altseason, "coinmarketcap_altcoin_season")
    cmc = num(nested(cmc_row, "published_score"))
    if not (isinstance(cmc_row, Mapping) and cmc_row.get("status") == "PASS" and cmc is not None and 0 <= cmc <= 100):
        cmc = None
    out: dict[str, Any] = {
        "status": "UNAVAILABLE", "bc": bc, "cmc": cmc, "abs_diff": None,
        "divergence_threshold_points": ALTSEASON_CROSSCHECK_DIVERGENCE_POINTS,
        "authority": "INFORMATIONAL_WARNING_ONLY_NO_SIGNAL_CHANGE",
    }
    if bc is not None and cmc is not None:
        diff = abs(bc - cmc)
        out["abs_diff"] = diff
        out["status"] = "DIVERGENT" if diff > ALTSEASON_CROSSCHECK_DIVERGENCE_POINTS else "CONSISTENT"
    return out


def derivatives_source_health(derivatives: Any) -> dict[str, str]:
    """PASS only when the live-anchor funding rates that Kompas consumes are numeric.

    A truthy wrapper such as {"BTC-USDT-SWAP": {}} is incomplete, not healthy.
    Open interest stays owned by the hourly row (hourly_status), unchanged.
    """
    complete = isinstance(derivatives, Mapping) and all(
        num(nested(derivatives, instrument, "funding", "funding_rate")) is not None
        for instrument in ("BTC-USDT-SWAP", "ETH-USDT-SWAP")
    )
    return {
        "status": "PASS" if complete else "UNAVAILABLE",
        "classification": (
            "LIVE_ANCHOR_DERIVATIVES"
            if complete else "LIVE_ANCHOR_DERIVATIVES_FUNDING_REQUIRED_FIELDS_MISSING"
        ),
    }


def _status_vector(value: Any) -> dict[str, Any]:
    """Only the status/classification leaves of a lane's health, so a freshness or
    availability transition changes the identity while ages and provenance do not."""
    out: dict[str, Any] = {}
    if not isinstance(value, Mapping):
        return out
    for key, item in value.items():
        if key == "provenance":
            continue
        if key in _STATUS_KEYS and (item is None or isinstance(item, str)):
            out[key] = item
        elif isinstance(item, Mapping) and (inner := _status_vector(item)):
            out[key] = inner
    return out


class EntryReferenceBindingError(ValueError):
    """An explicit Entry reference that is incomplete or does not carry Entry's recomputed identity."""

    def __init__(self, reason: str, detail: str = "") -> None:
        super().__init__(f"{reason}: {detail}" if detail else reason)
        self.reason = reason


def explicit_entry_reference(entry_latest: Any, entry_evidence_identity_sha256: Any) -> dict[str, Any] | None:
    """The Entry reference passed in by the Entry run, or None when nothing was passed (HEAD binding).

    Both parts are required together, and the reference must carry exactly the evidence identity
    Entry recomputed in that run; anything else fails closed before AUTO reads or writes anything.
    """
    if entry_latest is None and entry_evidence_identity_sha256 is None:
        return None
    if entry_latest is None or entry_evidence_identity_sha256 is None:
        raise EntryReferenceBindingError("AUTO_ENTRY_REFERENCE_BINDING_INCOMPLETE",
                                         "the Entry reference and its recomputed evidence identity go together")
    recorded = nested(entry_latest, "evidence_identity", "sha256")
    if (not isinstance(entry_evidence_identity_sha256, str) or len(entry_evidence_identity_sha256) != 64
            or recorded != entry_evidence_identity_sha256):
        raise EntryReferenceBindingError("AUTO_ENTRY_REFERENCE_IDENTITY_MISMATCH",
                                         f"reference={recorded} recomputed={entry_evidence_identity_sha256}")
    return dict(entry_latest)


def evidence_identity(packet: Mapping[str, Any]) -> dict[str, Any]:
    """Consumer-side effective evidence identity of an assembled packet.

    The normalized source content (hourly row, breadth owner, live anchor, the bound
    Entry reference with its evidence identity, ...) plus each lane's health status and
    the scoring policy inputs. A freshness degradation or a changed source changes it; a
    replay at another clock or HEAD does not.
    """
    state = dict(packet.get("normalized_state") or {})
    entry = state.get("entry_signal_reference")
    if isinstance(entry, Mapping):
        state["entry_signal_reference"] = {k: v for k, v in entry.items() if k != "generated_at_utc"}
    carry = state.get("altseason_carry")
    if isinstance(carry, Mapping):
        state["altseason_carry"] = {k: v for k, v in carry.items() if k not in ("age_hours", "carry_origin")}
    basis = {
        "contract": EVIDENCE_IDENTITY,
        "packet_contract": packet.get("contract"),
        "normalized_state": state,
        "source_status": {lane: _status_vector(row) for lane, row in (packet.get("source_health") or {}).items()},
        **{key: packet.get(key) for key in (
            "crosschecks", "replacement_score", "decision_context_status", "blockers", "optional_degraded_lanes",
            "validation_status", "source_registry_path", "replay_report_path", "missingness_policy", "fallback_policy",
        )},
    }
    return {
        "contract": EVIDENCE_IDENTITY,
        "sha256": h(canon(basis)),
        "market_observation_open_utc": nested(state, "live_market", "observation_open_utc"),
        "excluded": list(EVIDENCE_IDENTITY_EXCLUDED),
        "semantics": "SOURCE_CONTENT_AND_STATUS_IDENTITY_NOT_GENERATION_CLOCK_OR_REPO_HEAD",
    }


def assemble(repo_root: Path = Path.cwd(), now_utc: datetime | None = None, *, entry_latest: Mapping[str, Any] | None = None,
             entry_evidence_identity_sha256: str | None = None) -> dict[str, Any]:
    explicit_entry = explicit_entry_reference(entry_latest, entry_evidence_identity_sha256)
    now = (now_utc or datetime.now(timezone.utc)).astimezone(timezone.utc)
    snapshot = ti.GitCliSnapshot.open_repo(repo_root, repository=REPO, ref="HEAD")
    health: dict[str, dict[str, Any]] = {}
    live, live_health = resolve(snapshot, "03_DAILY_CAPTURE_LOGS/captures/LATEST.json", ti.DAILY_POINTER, now, timedelta(hours=8))
    health["live_anchor"] = live_health
    hourly, hourly_health = resolve(snapshot, "03_DAILY_CAPTURE_LOGS/hourly/LATEST.json", ti.HOURLY_POINTER, now, timedelta(hours=3))
    row, row_health = hourly_row(repo_root, snapshot.commit_sha, hourly or {})
    health["hourly_market"] = hourly_market_source_health(hourly_health, row_health)
    market_metrics = nested(live, "target", "market_metrics") or {}
    derivatives = market_metrics.get("derivatives") or {}
    microstructure = market_metrics.get("microstructure") or {}
    live_breadth_reference = market_metrics.get("breadth") or {}
    sentiment = market_metrics.get("sentiment") or {}
    altseason = market_metrics.get("altseason_context") or market_metrics.get("rotation_context") or {}
    health["derivatives"] = derivatives_source_health(derivatives)
    health["sentiment"] = sentiment_source_health(sentiment)
    prior, predecessor_status = prior_packet(snapshot)
    altseason_fresh = live_altseason_has_observation(altseason)
    health["altseason_context"], altseason_carry = altseason_source_health(altseason_fresh, prior, now)
    breadth_raw, breadth_read_health = read_json(snapshot, BREADTH_OWNER)
    breadth, breadth_normalization_health = normalize_breadth(breadth_raw, now_utc=now)
    current_breadth = select_current_breadth(breadth, live_breadth_reference)
    cap_transmission = capitalization_transmission_proxy(breadth or {})
    health["breadth"] = {
        **breadth_read_health,
        "normalization": breadth_normalization_health,
        "temporal_selection": None if current_breadth is None else {
            "source": current_breadth.get("source"),
            "observed_at_utc": current_breadth.get("observed_at_utc"),
            "selection_semantics": current_breadth.get("selection_semantics"),
            "temporal_comparison": current_breadth.get("temporal_comparison"),
        },
        "status": "PASS" if breadth_read_health.get("status") == "PASS" and breadth_normalization_health.get("status") == "PASS" else breadth_normalization_health.get("status"),
        "classification": breadth_normalization_health.get("classification"),
    }
    macro, macro_health = latest_macro(repo_root, snapshot.commit_sha, now)
    health["macro_risk"] = macro_health
    dominance, dominance_health = btc_d(repo_root, snapshot.commit_sha, now)
    health["btc_dominance"] = dominance_health
    etf_pointer, etf_pointer_health = read_json(snapshot, "03_DAILY_CAPTURE_LOGS/etf/LATEST.json")
    etf_value = None
    if etf_pointer and isinstance(etf_pointer.get("path"), str):
        etf_target, etf_target_health = read_json(snapshot, etf_pointer["path"])
        etf_value, etf_normalization_health = etf(etf_target)
        health["settled_etf"] = {**etf_pointer_health, "target": etf_target_health, "normalization": etf_normalization_health, "status": "PASS" if etf_pointer_health.get("status") == etf_target_health.get("status") == etf_normalization_health.get("status") == "PASS" else etf_normalization_health.get("status")}
    else:
        health["settled_etf"] = {"status": "UNAVAILABLE", "classification": "ETF_POINTER_UNAVAILABLE"}
    stable_raw, stable_read_health = read_json(snapshot, "03_DAILY_CAPTURE_LOGS/stablecoin_liquidity/LATEST.json")
    stable_state, stable_normalization_health = stablecoin(stable_raw)
    health["stablecoin_liquidity"] = {**stable_read_health, "normalization": stable_normalization_health, "status": "PASS" if stable_read_health.get("status") == "PASS" and stable_normalization_health.get("status") == "PASS" else stable_normalization_health.get("status")}
    catalyst, catalyst_read_health = read_json(snapshot, "03_DAILY_CAPTURE_LOGS/catalyst_overlay/situation_room/LATEST.json")
    if catalyst and catalyst.get("authority") == "RESEARCH_ONLY_NON_CANONICAL" and catalyst.get("run_status") == "PASS":
        catalyst_status = "PASS"
    elif catalyst and catalyst.get("authority") == "RESEARCH_ONLY_NON_CANONICAL":
        catalyst_status = "DEGRADED"
    else:
        catalyst_status = "UNAVAILABLE"
    health["catalyst_context"] = {**catalyst_read_health, "status": catalyst_status, "classification": "CATALYST_DISCOVERY_ONLY_REFERENCE", "decision_context_required": False}
    if explicit_entry is None:
        entry, entry_read_health = read_json(snapshot, ENTRY_LATEST_PATH)
        entry_read_health["binding"] = ENTRY_BINDING_COMMITTED
    else:
        entry, entry_read_health = explicit_entry, {"status": "PASS", "path": ENTRY_LATEST_PATH, "binding": ENTRY_BINDING_EXPLICIT}
    health["entry_signal_reference"] = {**entry_read_health, "status": "PASS" if entry and entry.get("contract") == "ENTRY_SIGNAL_LATEST_v1" and nested(entry, "authority", "portfolio_execution") is False else "UNAVAILABLE", "classification": "ENTRY_SIGNAL_REFERENCE_NON_BINDING"}
    registry, _ = read_json(snapshot, REGISTRY)
    replay, _ = read_json(snapshot, REPLAY)
    live_market = None
    if row:
        live_market = {"observation_open_utc": row.get("timestamp_utc"), "observation_semantics": "COMPLETED_1H_CANDLE_CLOSE_VALUE_ON_CANDLE_OPEN_LABEL", "btc_usdt": float(row["btc_close"]) if row.get("btc_close") else None, "eth_usdt": float(row["eth_close"]) if row.get("eth_close") else None, "ethbtc": float(row["ethbtc_close"]) if row.get("ethbtc_close") else None}
    health["derivatives"]["hourly_status"] = "PASS" if row and row.get("btc_open_interest") and row.get("eth_open_interest") else "UNAVAILABLE"
    scalar_values = {"btc_usdt": nested(live_market, "btc_usdt"), "eth_usdt": nested(live_market, "eth_usdt"), "ethbtc": nested(live_market, "ethbtc"), "btc_dominance_pct": nested(dominance, "value_pct"), "breadth_advance_ratio": nested(breadth, "aggregate", "advance_ratio"), "stablecoin_total_usd": nested(stable_state, "total_usd"), "btc_etf_musd": nested(etf_value, "btc_reported_total_musd"), "eth_etf_musd": nested(etf_value, "eth_reported_total_musd")}
    if isinstance(predecessor_status, dict) and predecessor_status.get("status") == "AVAILABLE":
        predecessor_status = {
            **predecessor_status,
            "packet_generated_at_utc": nested(prior, "packet_generated_at_utc"),
            "market_observation_open_utc": nested(prior, "normalized_state", "live_market", "observation_open_utc"),
        }
    prior_values = nested(prior, "normalized_state", "scalar_values") or {}
    deltas = {key: delta(value, prior_values.get(key)) for key, value in scalar_values.items()}
    derived_ethbtc = None if not live_market or not live_market.get("btc_usdt") or not live_market.get("eth_usdt") else live_market["eth_usdt"] / live_market["btc_usdt"]
    crosschecks = {"ethbtc_direct_vs_derived_same_binance_family": normalize_crosscheck(nested(live_market, "ethbtc"), derived_ethbtc, primary_family="BINANCE_SPOT", crosscheck_family="BINANCE_SPOT"), "altseason_crosscheck": altseason_crosscheck(altseason)}
    required_lanes = decision_lanes(registry)
    blockers = [lane for lane in required_lanes if health.get(lane, {}).get("status") != "PASS"]
    optional_degraded = [lane for lane in LANES if lane not in required_lanes and health.get(lane, {}).get("status") != "PASS"]
    score = replacement_score(registry, health, replay)
    critical_fail = any(health[lane].get("status") == "FAIL" for lane in ("hourly_market", "live_anchor"))
    any_nonpass = any(health.get(lane, {}).get("status") != "PASS" for lane in LANES)
    validation_status = "FAIL" if critical_fail else "DEGRADED" if any_nonpass else "PASS"
    decision_context_status = "PASS" if not blockers else "DEGRADED"
    spot_hourly = {
        "observation_open_utc": row.get("timestamp_utc") if row else None,
        "BTCUSDT": {
            "open": float(row["btc_open"]) if row and row.get("btc_open") else None,
            "high": float(row["btc_high"]) if row and row.get("btc_high") else None,
            "low": float(row["btc_low"]) if row and row.get("btc_low") else None,
            "close": float(row["btc_close"]) if row and row.get("btc_close") else None,
            "volume": float(row["btc_volume"]) if row and row.get("btc_volume") else None,
            "quote_volume": float(row["btc_quote_volume"]) if row and row.get("btc_quote_volume") else None,
            "trade_count": int(float(row["btc_trade_count"])) if row and row.get("btc_trade_count") else None,
            "taker_buy_quote_share": float(row["btc_taker_buy_quote_share"]) if row and row.get("btc_taker_buy_quote_share") else None,
            "return_1h_pct": float(row["btc_return_1h_pct"]) if row and row.get("btc_return_1h_pct") else None,
            "range_1h_pct": float(row["btc_range_1h_pct"]) if row and row.get("btc_range_1h_pct") else None,
        },
        "ETHUSDT": {
            "open": float(row["eth_open"]) if row and row.get("eth_open") else None,
            "high": float(row["eth_high"]) if row and row.get("eth_high") else None,
            "low": float(row["eth_low"]) if row and row.get("eth_low") else None,
            "close": float(row["eth_close"]) if row and row.get("eth_close") else None,
            "volume": float(row["eth_volume"]) if row and row.get("eth_volume") else None,
            "quote_volume": float(row["eth_quote_volume"]) if row and row.get("eth_quote_volume") else None,
            "trade_count": int(float(row["eth_trade_count"])) if row and row.get("eth_trade_count") else None,
            "taker_buy_quote_share": float(row["eth_taker_buy_quote_share"]) if row and row.get("eth_taker_buy_quote_share") else None,
            "return_1h_pct": float(row["eth_return_1h_pct"]) if row and row.get("eth_return_1h_pct") else None,
            "range_1h_pct": float(row["eth_range_1h_pct"]) if row and row.get("eth_range_1h_pct") else None,
        },
        "ETHBTC": {
            "open": float(row["ethbtc_open"]) if row and row.get("ethbtc_open") else None,
            "high": float(row["ethbtc_high"]) if row and row.get("ethbtc_high") else None,
            "low": float(row["ethbtc_low"]) if row and row.get("ethbtc_low") else None,
            "close": float(row["ethbtc_close"]) if row and row.get("ethbtc_close") else None,
            "return_1h_pct": float(row["ethbtc_return_1h_pct"]) if row and row.get("ethbtc_return_1h_pct") else None,
            "range_1h_pct": float(row["ethbtc_range_1h_pct"]) if row and row.get("ethbtc_range_1h_pct") else None,
        },
    }
    hourly_derivatives = {
        "btc_open_interest": float(row["btc_open_interest"]) if row and row.get("btc_open_interest") else None,
        "eth_open_interest": float(row["eth_open_interest"]) if row and row.get("eth_open_interest") else None,
        "btc_oi_change_1h_pct": float(row["btc_oi_change_1h_pct"]) if row and row.get("btc_oi_change_1h_pct") else None,
        "eth_oi_change_1h_pct": float(row["eth_oi_change_1h_pct"]) if row and row.get("eth_oi_change_1h_pct") else None,
        "btc_long_short_ratio": float(row["btc_long_short_ratio"]) if row and row.get("btc_long_short_ratio") else None,
        "eth_long_short_ratio": float(row["eth_long_short_ratio"]) if row and row.get("eth_long_short_ratio") else None,
        "btc_funding_event_rate": float(row["btc_funding_event_rate"]) if row and row.get("btc_funding_event_rate") else None,
        "eth_funding_event_rate": float(row["eth_funding_event_rate"]) if row and row.get("eth_funding_event_rate") else None,
        "btc_price_oi_state": row.get("btc_price_oi_state") if row else None,
        "eth_price_oi_state": row.get("eth_price_oi_state") if row else None,
        "observation_open_utc": row.get("timestamp_utc") if row else None,
    }
    packet = {
        "contract": CONTRACT,
        "packet_generated_at_utc": iso(now),
        "source_snapshot": {"repository": REPO, "exact_commit_sha": snapshot.commit_sha, "ref_resolution_count": snapshot.resolution_count, "consistency": snapshot.consistency()},
        "source_registry_path": REGISTRY,
        "replay_report_path": REPLAY,
        "source_health": health,
        "normalized_state": {
            "live_market": live_market,
            "spot_hourly": spot_hourly,
            "microstructure": microstructure or None,
            "btc_dominance": dominance,
            "derivatives": {"live_anchor": derivatives, "hourly": hourly_derivatives},
            "breadth": breadth,
            "current_breadth": current_breadth,
            "capitalization_transmission_proxy": cap_transmission,
            "live_anchor_breadth_reference": live_breadth_reference or None,
            "settled_etf": etf_value,
            "stablecoin_liquidity": stable_state,
            "macro_risk": macro,
            "sentiment": sentiment or None,
            "altseason_context": altseason or None,
            "altseason_carry": altseason_carry,
            "catalyst_context": catalyst,
            "entry_signal_reference": None if not entry else {
                "contract": entry.get("contract"),
                "generated_at_utc": entry.get("generated_at_utc"),
                "state": entry.get("state"),
                "observer_state": entry.get("observer_state"),
                "authority": entry.get("authority"),
                "evidence_identity_sha256": nested(entry, "evidence_identity", "sha256"),
            },
            "scalar_values": scalar_values,
        },
        "crosschecks": crosschecks,
        "predecessor": predecessor_status,
        "deltas_since_prior_auto_packet": deltas,
        "replacement_score": score,
        "decision_context_status": decision_context_status,
        "blockers": blockers,
        "optional_degraded_lanes": optional_degraded,
        "validation_status": validation_status,
        "missingness_policy": "MISSING_IS_UNKNOWN_DEGRADED_OR_UNAVAILABLE_NEVER_BEARISH",
        "fallback_policy": "NO_SILENT_FALLBACK_NO_OWNER_SWITCH_FROM_CROSSCHECK",
        "authority": AUTH,
    }
    packet["evidence_identity"] = evidence_identity(packet)
    packet["packet_sha256"] = h(canon({key: value for key, value in packet.items() if key != "packet_sha256"}))
    return packet


def read_back_publication(root: Path) -> dict[str, Any] | None:
    """The on-disk LATEST pointer and its packet, only if the chain verifies end to end."""
    try:
        pointer = json.loads((Path(root) / "LATEST.json").read_bytes())
        packet = json.loads(Path(pointer["packet_path"]).read_bytes())
        digest = h(canon({key: value for key, value in packet.items() if key != "packet_sha256"}))
    except Exception:
        return None
    if (not isinstance(pointer, Mapping) or pointer.get("contract") != POINTER
            or not isinstance(packet, Mapping) or packet.get("contract") != CONTRACT
            or digest != packet.get("packet_sha256") or digest != pointer.get("packet_sha256")):
        return None
    return {"pointer": pointer, "packet": packet}


def _atomic_write(path: Path, data: bytes) -> None:
    tmp = path.with_name(f".{path.name}.tmp")
    try:
        tmp.write_bytes(data)
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def write_packet(packet: Mapping[str, Any], root: Path) -> dict[str, Any]:
    root = Path(root)
    pointer_path = root / "LATEST.json"
    identity = nested(packet, "evidence_identity", "sha256")
    if isinstance(identity, str):
        published = read_back_publication(root)
        if (published is not None and published["pointer"].get("evidence_identity_sha256") == identity
                and nested(published["packet"], "evidence_identity", "sha256") == identity
                and evidence_identity(published["packet"])["sha256"] == identity):
            # Same effective evidence is already published and its content recomputes to it:
            # no new packet, LATEST stays.
            current = published["pointer"]
            return {"publication_status": SAME_EVIDENCE_NOOP, "packet_path": current["packet_path"], "pointer_path": pointer_path.as_posix(), "packet_sha256": current["packet_sha256"], "validation_status": current.get("validation_status"), "decision_context_status": current.get("decision_context_status"), "evidence_identity_sha256": identity, "readback_verified": True}
    generated = ptime(packet["packet_generated_at_utc"]) or datetime.now(timezone.utc)
    run_root = root / "runs" / generated.strftime("%Y/%m/%d")
    run_root.mkdir(parents=True, exist_ok=True)
    path = run_root / f"{generated:%H%M%S}_{packet['packet_sha256'][:12]}.json"
    pointer = {"contract": POINTER, "packet_path": path.as_posix(), "packet_sha256": packet["packet_sha256"], "packet_generated_at_utc": packet["packet_generated_at_utc"], "source_snapshot_commit_sha": nested(packet, "source_snapshot", "exact_commit_sha"), "validation_status": packet["validation_status"], "decision_context_status": packet.get("decision_context_status"), "manual_input_residual_pct": nested(packet, "replacement_score", "manual_input_residual_pct"), "evidence_identity_sha256": identity, "authority": AUTH}
    packet_bytes, pointer_bytes = canon(packet), canon(pointer)
    prior_pointer = pointer_path.read_bytes() if pointer_path.is_file() else None
    packet_existed = path.exists()
    pointer_written = False
    try:
        _atomic_write(path, packet_bytes)
        _atomic_write(pointer_path, pointer_bytes)
        pointer_written = True
        if path.read_bytes() != packet_bytes or pointer_path.read_bytes() != pointer_bytes:
            raise RuntimeError("AUTO_MARKET_STATE_PUBLICATION_READBACK_MISMATCH")
    except BaseException:
        # A failed publish leaves neither an orphan packet nor a half-moved LATEST,
        # so the next attempt is a clean retry, never a same-evidence no-op.
        with contextlib.suppress(OSError):
            if pointer_written:
                if prior_pointer is None:
                    pointer_path.unlink(missing_ok=True)
                else:
                    _atomic_write(pointer_path, prior_pointer)
            if not packet_existed:
                path.unlink(missing_ok=True)
        raise
    return {"publication_status": PUBLISHED, "packet_path": path.as_posix(), "pointer_path": pointer_path.as_posix(), "packet_sha256": packet["packet_sha256"], "validation_status": packet["validation_status"], "decision_context_status": packet.get("decision_context_status"), "evidence_identity_sha256": identity, "readback_verified": True}


def assemble_and_write(repo_root: Path = Path.cwd(), output_root: Path = DEFAULT_ROOT, now_utc: datetime | None = None, *,
                       entry_latest: Mapping[str, Any] | None = None, entry_evidence_identity_sha256: str | None = None) -> dict[str, Any]:
    packet = assemble(repo_root, now_utc, entry_latest=entry_latest, entry_evidence_identity_sha256=entry_evidence_identity_sha256)
    return {**write_packet(packet, output_root), "replacement_score": packet["replacement_score"], "blockers": packet["blockers"], "optional_degraded_lanes": packet["optional_degraded_lanes"]}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo-root", type=Path, default=Path.cwd())
    parser.add_argument("--output-root", type=Path, default=DEFAULT_ROOT)
    parser.add_argument("--now-utc")
    parser.add_argument("--no-write", action="store_true")
    args = parser.parse_args()
    now = ti.parse_utc(args.now_utc, "now_utc") if args.now_utc else datetime.now(timezone.utc)
    packet = assemble(args.repo_root, now)
    output = packet if args.no_write else {**write_packet(packet, args.output_root), "replacement_score": packet["replacement_score"], "blockers": packet["blockers"], "optional_degraded_lanes": packet["optional_degraded_lanes"]}
    print(json.dumps(output, sort_keys=True))
    raise SystemExit(2 if packet["validation_status"] == "FAIL" else 0)


if __name__ == "__main__":
    main()

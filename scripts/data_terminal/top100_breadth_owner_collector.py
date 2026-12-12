#!/usr/bin/env python3
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import math
import re
import statistics
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

AUTHORITY = {"binding": False, "canonical_acceptance": False, "state_change": False, "portfolio_action": False}
ROTATION_AUTHORITY = {
    **AUTHORITY,
    "shadow_context_only": True,
    "shared_row_tournament_eligible": False,
    "can_create_outcome_rows": False,
}
BASE = "https://api.coingecko.com/api/v3/coins/markets"
BLOCKCHAINCENTER_URL = "https://www.blockchaincenter.net/altcoin-season-index/"
COINMARKETCAP_URL = "https://coinmarketcap.com/charts/altcoin-season-index/"
MAX_SOURCE_BYTES = 2_000_000
EXTRA_RETURN_WINDOWS = ("7d", "30d", "200d")
EXTENDED_PRICE_CHANGE_QUERY = "24h,7d,30d,200d"
TIMEFRAMES = ("30", "90", "365")
STABLE_SYMBOLS = frozenset({
    "USDT", "USDC", "BUSD", "DAI", "TUSD", "USDP", "PAX", "GUSD",
    "USDD", "FRAX", "LUSD", "DOLA", "MIM", "USTC", "UST", "USDN",
    "FEI", "FDUSD", "PYUSD", "USDE", "USDS", "SUSD", "CRVUSD", "GHO",
    "CUSD", "CEUR", "EURT", "EURC", "EURS", "XSGD", "XIDR", "BIDR",
    "IDRT", "VAI", "OUSD", "HUSD", "USDK", "USDX", "USDR", "USDB",
    "USDL", "USD0", "RLUSD", "USDA", "DJED", "MAI", "MUSD", "ALUSD",
    "TOR", "USN", "USX", "USK", "USC", "USDJ", "USD1", "USDG",
})
STABLECOIN_TAXONOMY_ID = "CMC_FROZEN_BREADTH_V2_EXACT_STABLE_SYMBOLS"
STABLECOIN_TAXONOMY_VERSION = "2026-07-12"
STABLECOIN_TAXONOMY_SOURCE = {
    "repository": "Donh91/Eksperimenter-framework-",
    "commit": "7f338cfbac1da29682fea9bb5772e47fb4af421a",
    "path": "scripts/fetch_cmc_frozen_breadth_v2.py",
    "blob_sha": "4010dc34628b98aad80bf3b6771dc94dae37cd37",
}
BREADTH_UNIVERSE_ID = "COINGECKO_MARKET_CAP_TOP100_FILTERED_EX_STABLECOINS_v1"
BREADTH_UNIVERSE_VERSION = "TOP100_FILTERED_STABLE_EXCLUSION_RICH_BREADTH_v1_2"
BLOCKCHAINCENTER_METHOD = {
    "benchmark": "BTC",
    "published_score_definition": "PERCENT_OF_49_NON_BTC_CONSTITUENTS_OUTPERFORMING_BTC_ROUNDED_TO_INTEGER",
    "headline_horizon_days": 90,
    "captured_horizons_days": [30, 90, 365],
    "published_altcoin_season_threshold_inclusive": 75,
    "published_bitcoin_season_threshold_inclusive": 25,
    "published_universe_description": "TOP_50_COINS_WITH_BTC_BENCHMARK",
    "published_exclusions": ["STABLECOINS", "ASSET_BACKED_TOKENS"],
    "observation_semantics": "LIVE_POINT_IN_TIME_ROLLING_WINDOW_NOT_SETTLED_DAILY_CLOSE",
    "framework_role": "SHADOW_STATE_LABEL_AND_BREADTH_VALIDATION_ONLY",
}
COINMARKETCAP_METHOD = {
    "benchmark": "BTC",
    "published_score_definition": "PERCENT_OF_TOP_100_COINS_OUTPERFORMING_BTC_SCALED_1_TO_100",
    "headline_horizon_days": 90,
    "captured_horizons_days": [90],
    "published_altcoin_season_threshold_inclusive": 75,
    "published_bitcoin_season_threshold_inclusive": 25,
    "published_universe_description": "TOP_100_COINMARKETCAP_RANKED_COINS",
    "published_exclusions": ["STABLECOINS", "ASSET_BACKED_AND_WRAPPED_TOKENS"],
    "source_refresh_expectation": "DAILY",
    "component_returns_available_in_normalized_capture": False,
    "framework_role": "LOWER_GRADE_INDEPENDENT_METHOD_DISPERSION_CROSSCHECK_ONLY",
}


class E(RuntimeError):
    def __init__(self, status: str, msg: str):
        super().__init__(msg)
        self.status = status


class ScriptCollector(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.in_script = False
        self.parts: list[str] = []
        self.scripts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() == "script":
            self.in_script = True
            self.parts = []

    def handle_data(self, data: str) -> None:
        if self.in_script:
            self.parts.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() == "script" and self.in_script:
            self.scripts.append("".join(self.parts))
            self.in_script = False
            self.parts = []


def sha(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def canonical(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def stablecoin_taxonomy_metadata() -> dict[str, Any]:
    exact_symbols = sorted(STABLE_SYMBOLS)
    return {
        "identifier": STABLECOIN_TAXONOMY_ID,
        "version": STABLECOIN_TAXONOMY_VERSION,
        "basis": "CASE_NORMALIZED_EXACT_SYMBOL_MATCH",
        "exact_symbols": exact_symbols,
        "exact_symbol_count": len(exact_symbols),
        "exact_symbols_sha256": sha(canonical(exact_symbols)),
        "validated_source": dict(STABLECOIN_TAXONOMY_SOURCE),
        "live_source_tags_available": False,
        "limitations": [
            "CoinGecko markets payload has no validated stablecoin tags; no category call is added.",
            "Ambiguous tokenized treasuries, commodity proxies and wrapped/LST assets "
            "are not inferred as stablecoins.",
            "Exact-symbol taxonomy can require a reviewed version update when stablecoin symbols change.",
        ],
    }


def owner_interface(aggregate: dict[str, Any], retrieval: str) -> dict[str, Any]:
    return {
        "universe": {
            "identifier": BREADTH_UNIVERSE_ID,
            "version": BREADTH_UNIVERSE_VERSION,
            "ranking_source": "COINGECKO_MARKET_CAP",
            "ranking_metric": "market_cap_usd",
            "raw_rank_depth": 150,
            "constituent_count": aggregate["constituent_count"],
            "membership_hash": aggregate["membership_hash"],
            "membership_semantics": "POINT_IN_TIME_FILTERED_MEMBERSHIP_AT_RETRIEVAL",
            "explicit_exclusions": ["STABLECOINS", "MISSING_REQUIRED_VALUE"],
            "stablecoin_exclusion_taxonomy": stablecoin_taxonomy_metadata(),
        },
        "observation": {
            "cutoff_utc": retrieval,
            "retrieval_timestamp_utc": retrieval,
            "window_semantics": "SOURCE_REPORTED_ROLLING_24H_AT_RETRIEVAL",
        },
        "evidence_semantics": {
            "availability": "AVAILABLE",
            "evidence_role": "PROXY_ONLY",
            "owner_evidence": "OWNER_EVIDENCE",
            "canonical_large_cap_breadth": "UNCONFIRMED",
            "canonical_broad_alt_breadth": "UNCONFIRMED",
            "canonical_compatible": False,
            "registered_threshold_compatibility": "UNCONFIRMED",
            "substitution_policy": "NO_HIDDEN_SUBSTITUTION",
        },
    }


def fetch(url: str, timeout: int = 20, *, accept: str = "application/json") -> bytes:
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "Investering-Breadth-Owner/1.3 shadow-research", "Accept": accept},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            payload = response.read(MAX_SOURCE_BYTES + 1)
    except urllib.error.HTTPError as exc:
        raise E("HTTP_ERROR", f"HTTP {exc.code}: {exc.read()[:240]!r}") from exc
    except Exception as exc:
        raise E("NETWORK_ERROR", str(exc)) from exc
    if not payload:
        raise E("EMPTY_RESPONSE", "empty response")
    if len(payload) > MAX_SOURCE_BYTES:
        raise E("SOURCE_TOO_LARGE", f"source exceeded {MAX_SOURCE_BYTES} bytes")
    return payload


def fetch_optional_html_with_empty_retry(url: str, timeout: int = 20) -> bytes:
    """Bounded two-retry public-HTML recovery; never retry HTTP/quota/schema errors."""
    for attempt in range(3):
        try:
            return fetch(url, timeout=timeout, accept="text/html,application/xhtml+xml")
        except E as exc:
            if exc.status != "EMPTY_RESPONSE" or attempt == 2:
                raise
            time.sleep(30)
    raise AssertionError("unreachable")


def parse_optional_return_windows(row: dict[str, Any]) -> dict[str, float | None]:
    """Source-reported windows, not predictive signals or reconstructed history."""
    parsed: dict[str, float | None] = {}
    for days in EXTRA_RETURN_WINDOWS:
        key = f"price_change_percentage_{days}_in_currency"
        value = row.get(key)
        if value is None:
            parsed[days] = None
        elif isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            # Optional research-only source drift must not break canonical 24h breadth.
            # Record invalid coverage separately; no zero-fill or outcome authority.
            parsed[days] = None
        else:
            parsed[days] = float(value)
    return parsed


def extra_window_provenance(constituents: list[dict[str, Any]], payload: bytes, retrieval: str) -> dict[str, Any]:
    """Capture-only receipt; independently count invalid source values per window."""
    raw_rows = json.loads(payload)
    invalid: dict[str, int] = {}
    missing: dict[str, int] = {}
    for days in EXTRA_RETURN_WINDOWS:
        key = f"price_change_percentage_{days}_in_currency"
        values = [raw_rows[x["source_rank"] - 1].get(key) for x in constituents]
        invalid[days] = sum(
            value is not None and (
                isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value)
            ) for value in values
        )
        missing[days] = sum(value is None for value in values)
    available = {
        days: sum(x["extra_return_windows_pct"][days] is not None for x in constituents)
        for days in EXTRA_RETURN_WINDOWS
    }
    if any(invalid.values()):
        status = "DEGRADED_OPTIONAL_ONLY"
    elif not any(available.values()):
        status = "SOURCE_FIELDS_ABSENT_OPTIONAL_ONLY"
    else:
        status = "CAPTURE_ONLY_NOT_OUTCOME_ADMITTED"
    return {
        "contract": "COINGECKO_EXTRA_WINDOWS_CAPTURE_v1",
        "source": "COINGECKO_COINS_MARKETS",
        "source_query_price_change_percentage": EXTENDED_PRICE_CHANGE_QUERY,
        "source_fields": {days: f"price_change_percentage_{days}_in_currency" for days in EXTRA_RETURN_WINDOWS},
        "first_collector_seen_utc": retrieval,
        "retrieved_at_utc": retrieval,
        "raw_sha256": sha(payload),
        "membership_hash": sha(canonical([
            {"filtered_rank": x["filtered_rank"], "asset_id": x["asset_id"]} for x in constituents
        ])),
        "available_member_counts": available,
        "invalid_member_counts": invalid,
        "missing_member_counts": missing,
        "member_count": len(constituents),
        "provider_first_known_proven": False,
        "status": status,
        "forward_from_capture_only": True,
        "authority": ROTATION_AUTHORITY,
    }


def parse(payload: bytes, *, include_extra_windows: bool = False) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    try:
        rows = json.loads(payload)
    except Exception as exc:
        raise E("SCHEMA_DRIFT", "invalid json") from exc
    if not isinstance(rows, list) or len(rows) < 100:
        count = len(rows) if isinstance(rows, list) else "non-list"
        raise E("INCOMPLETE_UNIVERSE", f"expected >=100 raw rows, got {count}")
    seen: set[str] = set()
    ranked: list[dict[str, Any]] = []
    exclusions: list[dict[str, Any]] = []
    required = ("id", "symbol", "name", "market_cap", "current_price", "price_change_percentage_24h")
    for source_rank, row in enumerate(rows, 1):
        if not isinstance(row, dict) or any(key not in row for key in required):
            raise E("SCHEMA_DRIFT", f"row {source_rank} missing fields or is not object")
        asset_id = str(row["id"])
        symbol = str(row["symbol"]).lower()
        normalized_symbol = symbol.upper()
        if asset_id in seen:
            raise E("DUPLICATE_ASSET", asset_id)
        seen.add(asset_id)
        if normalized_symbol in STABLE_SYMBOLS:
            exclusions.append({
                "asset_id": asset_id,
                "symbol": symbol,
                "source_rank": source_rank,
                "reason": "STABLECOIN",
                "taxonomy_identifier": STABLECOIN_TAXONOMY_ID,
                "taxonomy_version": STABLECOIN_TAXONOMY_VERSION,
            })
            continue
        change = row["price_change_percentage_24h"]
        if row["market_cap"] is None or row["current_price"] is None or change is None:
            exclusions.append({
                "asset_id": asset_id,
                "symbol": symbol,
                "source_rank": source_rank,
                "reason": "MISSING_REQUIRED_VALUE",
            })
            continue
        ranked.append({
            "asset_id": asset_id,
            "symbol": symbol,
            "name": str(row["name"]),
            "source_rank": source_rank,
            "market_cap_usd": float(row["market_cap"]),
            "price_usd": float(row["current_price"]),
            "change_24h_pct": float(change),
        })
    constituents = ranked[:100]
    if len(constituents) != 100:
        raise E("INSUFFICIENT_FILTERED_UNIVERSE", f"expected 100, got {len(constituents)}")
    for filtered_rank, row in enumerate(constituents, 1):
        row["filtered_rank"] = filtered_rank
        if include_extra_windows:
            # Only members of the frozen filtered Top100 get optional fields.
            # Bad optional fields on excluded/surplus provider rows must not
            # turn an otherwise valid source capture into a false outage.
            row["extra_return_windows_pct"] = parse_optional_return_windows(
                rows[row["source_rank"] - 1]
            )
    membership = [{"filtered_rank": row["filtered_rank"], "asset_id": row["asset_id"]} for row in constituents]
    membership_hash = sha(canonical(membership))
    changes = [row["change_24h_pct"] for row in constituents]
    advancers = sum(value > 0 for value in changes)
    decliners = sum(value < 0 for value in changes)
    btc = next((row["change_24h_pct"] for row in constituents if row["asset_id"] == "bitcoin"), None)
    eth = next((row["change_24h_pct"] for row in constituents if row["asset_id"] == "ethereum"), None)
    aggregate = {
        "constituent_count": 100,
        "advancers": advancers,
        "decliners": decliners,
        "flat": 100 - advancers - decliners,
        "advancer_pct": advancers,
        "advance_ratio": round(advancers / 100, 6),
        "median_return_24h_pct": round(float(statistics.median(changes)), 6),
        "equal_weight_mean_return_24h_pct": round(sum(changes) / len(changes), 6),
        "btc_return_24h_pct": btc,
        "eth_return_24h_pct": eth,
        "outperforming_btc_count": sum(value > btc for value in changes) if btc is not None else None,
        "outperforming_eth_count": sum(value > eth for value in changes) if eth is not None else None,
        "membership_hash": membership_hash,
    }
    return constituents, exclusions, aggregate


def _all_altcoin_props(value: Any) -> list[dict[str, Any]]:
    found = []
    if isinstance(value, dict):
        if "latestScores" in value and any(key in value for key in ("stats", "change", "score", "series")):
            if not {"stats", "latestScores", "change"}.issubset(value) or not ("score" in value or "series" in value):
                raise E("BLOCKCHAINCENTER_SCHEMA_DRIFT", "incomplete Altcoin Season props")
            found.append(value)
        for child in value.values():
            found.extend(_all_altcoin_props(child))
    elif isinstance(value, list):
        for child in value:
            found.extend(_all_altcoin_props(child))
    return found


def _unique_bc_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def parse_blockchaincenter(payload: bytes) -> dict[str, Any]:
    parser = ScriptCollector()
    try:
        parser.feed(payload.decode("utf-8"))
    except Exception as exc:
        raise E("BLOCKCHAINCENTER_SCHEMA_DRIFT", "invalid UTF-8/HTML") from exc
    pattern = re.compile(r"self\.__next_f\.push\(\[1,((?:\"(?:\\.|[^\"\\])*\")|null)\]\)", re.S)
    candidates = []
    for script in parser.scripts:
        for match in pattern.finditer(script):
            try:
                flight_payload = json.loads(match.group(1))
            except json.JSONDecodeError:
                continue
            if not isinstance(flight_payload, str):
                continue
            for row in flight_payload.split("\n"):
                prefix = re.match(r"^[0-9a-fA-F]+:(?=\[)", row)
                if prefix is None:
                    continue
                try:
                    tree = json.loads(row[prefix.end():], object_pairs_hook=_unique_bc_object)
                except (ValueError, RecursionError) as exc:
                    # Ignore unrelated malformed Flight rows, but never silently
                    # discard a broken candidate, even with an escaped key.
                    keys = re.finditer(r'"(?:[A-Za-z]|\\u[0-9a-fA-F]{4})+"(?=\s*:)', row)
                    if '"latestScores"' not in row and not any(json.loads(k.group()) == "latestScores" for k in keys):
                        continue
                    raise E("BLOCKCHAINCENTER_SCHEMA_DRIFT", "invalid Altcoin Season model row") from exc
                try:
                    candidates.extend(_all_altcoin_props(tree))
                except RecursionError as exc:
                    raise E("BLOCKCHAINCENTER_SCHEMA_DRIFT", "invalid Altcoin Season model row") from exc
                if len(candidates) > 1:
                    raise E("BLOCKCHAINCENTER_SCHEMA_DRIFT", "ambiguous Altcoin Season props")
    if len(candidates) == 1:
        return candidates[0]
    raise E("BLOCKCHAINCENTER_SCHEMA_DRIFT", "Next.js Altcoin Season props not found")


def _expand_blockchaincenter_series(series: Any, horizon: str, latest: int, retrieval: str) -> dict[str, int]:
    """Decode the public provider's dated dense series without filling nulls."""
    if not isinstance(series, dict) or not isinstance(series.get("start"), str):
        raise E("BLOCKCHAINCENTER_SCHEMA_DRIFT", f"invalid {horizon}d dense series")
    points = series.get("scores")
    if not isinstance(points, list) or not points:
        raise E("BLOCKCHAINCENTER_SCHEMA_DRIFT", f"empty {horizon}d dense series")
    try:
        start = datetime.strptime(series["start"], "%Y-%m-%d").date()
        if start.isoformat() != series["start"]:
            raise ValueError("noncanonical date")
        end = start + timedelta(days=len(points) - 1)
        if end > datetime.strptime(retrieval[:10], "%Y-%m-%d").date():
            raise ValueError("future series")
    except (ValueError, OverflowError) as exc:
        raise E("BLOCKCHAINCENTER_SCHEMA_DRIFT", f"invalid {horizon}d dense series dates") from exc
    normalized = {}
    for offset, value in enumerate(points):
        if value is None:
            continue  # retain the gap at its original calendar position
        if type(value) is not int or not 0 <= value <= 100:
            raise E("BLOCKCHAINCENTER_SCHEMA_DRIFT", f"invalid {horizon}d dense score")
        normalized[(start + timedelta(days=offset)).isoformat()] = value
    if not normalized or points[-1] != latest:
        raise E("BLOCKCHAINCENTER_RECONCILIATION_FAIL", f"{horizon}d series endpoint differs from headline")
    return normalized


def _finite_float(value: Any, field: str) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise E("BLOCKCHAINCENTER_SCHEMA_DRIFT", f"{field} is not numeric") from exc
    if not math.isfinite(number):
        raise E("BLOCKCHAINCENTER_SCHEMA_DRIFT", f"{field} is not finite")
    return number


def _source_state(score: int) -> str:
    return "ALTCOIN_SEASON" if score >= 75 else "BITCOIN_SEASON" if score <= 25 else "BETWEEN_PUBLISHED_THRESHOLDS"


def build_rotation_context(payload: bytes, retrieval: str) -> dict[str, Any]:
    props = parse_blockchaincenter(payload)
    dense_series = "score" not in props and "series" in props
    scores, changes, stats = (props.get(key) for key in ("latestScores", "change", "stats"))
    histories = props.get("series" if dense_series else "score")
    if not all(isinstance(value, dict) for value in (scores, changes, histories, stats)):
        raise E("BLOCKCHAINCENTER_SCHEMA_DRIFT", "required props are not objects")
    required_stats = {
        "altseasondays", "bitcoinseasondays", "avg_alt_run", "avg_btc_run",
        "max_alt_run", "max_btc_run", "days_since_last_alt", "days_since_last_btc",
        "longest_no_alt_streak", "longest_no_btc_streak", "current_alt_run_length", "current_btc_run_length",
    }
    horizons: dict[str, Any] = {}
    historical_series: dict[str, Any] = {}
    normalized_stats: dict[str, Any] = {}
    for horizon in TIMEFRAMES:
        if any(horizon not in value for value in (scores, changes, histories, stats)):
            raise E("BLOCKCHAINCENTER_SCHEMA_DRIFT", f"missing {horizon}-day payload")
        try:
            published_score = int(scores[horizon])
        except (TypeError, ValueError) as exc:
            raise E("BLOCKCHAINCENTER_SCHEMA_DRIFT", f"invalid {horizon}-day score") from exc
        if not 0 <= published_score <= 100:
            raise E("BLOCKCHAINCENTER_SCHEMA_DRIFT", f"out-of-range {horizon}-day score")
        source_returns = changes[horizon]
        if not isinstance(source_returns, dict) or "BTC" not in source_returns or len(source_returns) != 50:
            count = len(source_returns) if isinstance(source_returns, dict) else "non-object"
            raise E("BLOCKCHAINCENTER_SCHEMA_DRIFT", f"expected BTC plus 49 assets for {horizon}d, got {count}")
        returns = {str(symbol): _finite_float(value, f"change.{horizon}.{symbol}") for symbol, value in source_returns.items()}
        btc_return = returns["BTC"]
        alt_returns = {symbol: value for symbol, value in returns.items() if symbol != "BTC"}
        outperformers = sum(value > btc_return for value in alt_returns.values())
        recomputed_score = round(100 * outperformers / len(alt_returns))
        if recomputed_score != published_score:
            raise E("BLOCKCHAINCENTER_RECONCILIATION_FAIL", f"{horizon}d published={published_score} recomputed={recomputed_score}")
        ordered = sorted(alt_returns.items(), key=lambda item: (item[1], item[0]), reverse=True)
        values = list(alt_returns.values())
        horizons[horizon] = {
            "horizon_days": int(horizon),
            "published_score": published_score,
            "recomputed_score": recomputed_score,
            "score_reconciliation": "PASS_EXACT",
            "source_state": _source_state(published_score),
            "benchmark_symbol": "BTC",
            "benchmark_return_decimal": btc_return,
            "alt_constituent_count": len(alt_returns),
            "outperforming_btc_count": outperformers,
            "outperforming_btc_share": round(outperformers / len(alt_returns), 12),
            "positive_alt_count": sum(value > 0 for value in values),
            "negative_alt_count": sum(value < 0 for value in values),
            "flat_alt_count": sum(value == 0 for value in values),
            "equal_weight_mean_alt_return_decimal": round(statistics.fmean(values), 12),
            "median_alt_return_decimal": round(float(statistics.median(values)), 12),
            "median_alt_minus_btc_return_decimal": round(float(statistics.median(value - btc_return for value in values)), 12),
            "membership_hash": sha(canonical(sorted(alt_returns))),
            "symbols": sorted(alt_returns),
            "top_5_alt_performers": [{"symbol": symbol, "return_decimal": value} for symbol, value in ordered[:5]],
            "bottom_5_alt_performers": [{"symbol": symbol, "return_decimal": value} for symbol, value in reversed(ordered[-5:])],
            "returns_decimal": dict(sorted(returns.items())),
        }
        series = histories[horizon]
        if dense_series:
            series = _expand_blockchaincenter_series(series, horizon, published_score, retrieval)
        if not isinstance(series, dict) or not series:
            raise E("BLOCKCHAINCENTER_SCHEMA_DRIFT", f"empty {horizon}d historical series")
        normalized_series: dict[str, int] = {}
        for day, value in series.items():
            try:
                parsed_score = int(value)
                datetime.strptime(str(day), "%Y-%m-%d")
            except (TypeError, ValueError) as exc:
                raise E("BLOCKCHAINCENTER_SCHEMA_DRIFT", f"invalid {horizon}d historical point") from exc
            if not 0 <= parsed_score <= 100:
                raise E("BLOCKCHAINCENTER_SCHEMA_DRIFT", f"out-of-range {horizon}d historical point")
            normalized_series[str(day)] = parsed_score
        ordered_days = sorted(normalized_series)
        historical_series[horizon] = {
            "observation_count": len(normalized_series),
            "first_date": ordered_days[0],
            "last_date": ordered_days[-1],
            "last_score": normalized_series[ordered_days[-1]],
            "series_sha256": sha(canonical(normalized_series)),
            "full_series_retained_in_compressed_raw_artifact": True,
        }
        horizon_stats = stats[horizon]
        if not isinstance(horizon_stats, dict) or not required_stats.issubset(horizon_stats):
            raise E("BLOCKCHAINCENTER_SCHEMA_DRIFT", f"incomplete {horizon}d season statistics")
        normalized_stats[horizon] = horizon_stats
    return {
        "contract": "BLOCKCHAINCENTER_ALTCOIN_SEASON_SHADOW_CONTEXT_v1",
        "status": "PASS",
        "retrieved_at_utc": retrieval,
        "observation_date_utc": retrieval[:10],
        "source": {
            "provider": "BlockchainCenter",
            "url": BLOCKCHAINCENTER_URL,
            "transport": "PUBLIC_HTML_NEXTJS_FLIGHT_PAYLOAD",
            "raw_bytes": len(payload),
            "raw_sha256": sha(payload),
            "parser_contract": "NEXTJS_FLIGHT_ALTCOIN_DENSE_SERIES_v2" if dense_series else "NEXTJS_FLIGHT_ALTCOIN_PROPS_v1",
        },
        "methodology": {**BLOCKCHAINCENTER_METHOD, "methodology_fingerprint_sha256": sha(canonical(BLOCKCHAINCENTER_METHOD))},
        "headline": horizons["90"],
        "horizons": horizons,
        "season_statistics": normalized_stats,
        "historical_series_metadata": historical_series,
        "interpolation": False,
        "forward_fill": False,
        "backfill_materialized_as_daily_rows": False,
        "market_interpretation": False,
        "authority": ROTATION_AUTHORITY,
    }


BLOCKCHAINCENTER_DRIFT_RECEIPT = "blockchaincenter_drift_receipt.json"
BLOCKCHAINCENTER_DRIFT_STATES = frozenset({"BLOCKCHAINCENTER_SCHEMA_DRIFT", "BLOCKCHAINCENTER_RECONCILIATION_FAIL"})
BLOCKCHAINCENTER_PARSER_CONTRACTS = ("NEXTJS_FLIGHT_ALTCOIN_PROPS_v1", "NEXTJS_FLIGHT_ALTCOIN_DENSE_SERIES_v2")


def blockchaincenter_drift_receipt(context: dict[str, Any]) -> dict[str, Any] | None:
    """Small machine-readable canary for parser drift; detection only, no repair."""
    if context.get("failure_state") not in BLOCKCHAINCENTER_DRIFT_STATES:
        return None
    source = context.get("source") if isinstance(context.get("source"), dict) else {}
    return {
        "contract": "BLOCKCHAINCENTER_SCHEMA_DRIFT_RECEIPT_v1",
        "source": "BlockchainCenter",
        "source_url": BLOCKCHAINCENTER_URL,
        "error_code": context["failure_state"],
        "error_message": context.get("failure_message"),
        "raw_sha256": source.get("raw_sha256"),
        "raw_bytes": source.get("raw_bytes"),
        "retrieved_at_utc": context.get("retrieved_at_utc"),
        "parser_contracts_tried": list(BLOCKCHAINCENTER_PARSER_CONTRACTS),
        "action": "DETECTION_ONLY_NO_AUTOMATIC_PARSER_CHANGE",
        "authority": AUTHORITY,
    }


def degraded_rotation_context(retrieval: str, failure_state: str, message: str) -> dict[str, Any]:
    return {
        "contract": "BLOCKCHAINCENTER_ALTCOIN_SEASON_SHADOW_CONTEXT_v1",
        "status": "DEGRADED",
        "retrieved_at_utc": retrieval,
        "observation_date_utc": retrieval[:10],
        "source": {
            "provider": "BlockchainCenter", "url": BLOCKCHAINCENTER_URL,
            "transport": "PUBLIC_HTML_NEXTJS_FLIGHT_PAYLOAD", "raw_bytes": None,
            "raw_sha256": None, "parser_contract": "NEXTJS_FLIGHT_ALTCOIN_PROPS_v1",
        },
        "failure_state": failure_state,
        "failure_message": message[:500],
        "missing_semantics": "UNKNOWN_NOT_NEGATIVE_AND_NOT_NO_ROTATION",
        "methodology": {**BLOCKCHAINCENTER_METHOD, "methodology_fingerprint_sha256": sha(canonical(BLOCKCHAINCENTER_METHOD))},
        "horizons": {},
        "interpolation": False,
        "forward_fill": False,
        "backfill_materialized_as_daily_rows": False,
        "market_interpretation": False,
        "authority": ROTATION_AUTHORITY,
    }


def parse_coinmarketcap(payload: bytes) -> tuple[int, str | None]:
    parser = ScriptCollector()
    try:
        parser.feed(payload.decode("utf-8"))
    except Exception as exc:
        raise E("COINMARKETCAP_SCHEMA_DRIFT", "invalid UTF-8/HTML") from exc
    for script in parser.scripts:
        if '"altcoinIndex"' not in script:
            continue
        try:
            document = json.loads(script)
            raw_score = document["props"]["pageProps"]["pageSharedData"]["altcoinIndex"]
        except (json.JSONDecodeError, KeyError, TypeError):
            continue
        if isinstance(raw_score, bool):
            raise E("COINMARKETCAP_SCHEMA_DRIFT", "altcoinIndex is boolean")
        try:
            score = int(raw_score)
        except (TypeError, ValueError) as exc:
            raise E("COINMARKETCAP_SCHEMA_DRIFT", "altcoinIndex is not integer-like") from exc
        if str(score) != str(raw_score) and not isinstance(raw_score, int):
            raise E("COINMARKETCAP_SCHEMA_DRIFT", "altcoinIndex is not an exact integer")
        if not 0 <= score <= 100:
            raise E("COINMARKETCAP_SCHEMA_DRIFT", "altcoinIndex is out of range")
        build_id = document.get("buildId")
        return score, str(build_id) if build_id is not None else None
    raise E("COINMARKETCAP_SCHEMA_DRIFT", "__NEXT_DATA__ Altcoin Season score not found")


def build_coinmarketcap_context(payload: bytes, retrieval: str) -> dict[str, Any]:
    score, build_id = parse_coinmarketcap(payload)
    return {
        "contract": "COINMARKETCAP_ALTCOIN_SEASON_SHADOW_CROSSCHECK_v1",
        "status": "PASS",
        "retrieved_at_utc": retrieval,
        "observation_date_utc": retrieval[:10],
        "published_score": score,
        "source_state": _source_state(score),
        "horizon_days": 90,
        "source": {
            "provider": "CoinMarketCap", "url": COINMARKETCAP_URL,
            "transport": "PUBLIC_HTML_NEXT_DATA_PAYLOAD", "raw_bytes": len(payload),
            "raw_sha256": sha(payload), "source_build_id": build_id,
            "parser_contract": "NEXT_DATA_CMC_ALTCOIN_INDEX_v1",
        },
        "methodology": {**COINMARKETCAP_METHOD, "methodology_fingerprint_sha256": sha(canonical(COINMARKETCAP_METHOD))},
        "component_reconciliation": "NOT_AVAILABLE_FROM_CAPTURED_PAGE",
        "evidence_grade": "PUBLISHED_LABEL_ONLY",
        "interpolation": False,
        "forward_fill": False,
        "backfill_materialized_as_daily_rows": False,
        "market_interpretation": False,
        "authority": ROTATION_AUTHORITY,
    }


def degraded_coinmarketcap_context(retrieval: str, failure_state: str, message: str) -> dict[str, Any]:
    return {
        "contract": "COINMARKETCAP_ALTCOIN_SEASON_SHADOW_CROSSCHECK_v1",
        "status": "DEGRADED",
        "retrieved_at_utc": retrieval,
        "observation_date_utc": retrieval[:10],
        "published_score": None,
        "source_state": "UNKNOWN",
        "horizon_days": 90,
        "source": {
            "provider": "CoinMarketCap", "url": COINMARKETCAP_URL,
            "transport": "PUBLIC_HTML_NEXT_DATA_PAYLOAD", "raw_bytes": None,
            "raw_sha256": None, "source_build_id": None,
            "parser_contract": "NEXT_DATA_CMC_ALTCOIN_INDEX_v1",
        },
        "methodology": {**COINMARKETCAP_METHOD, "methodology_fingerprint_sha256": sha(canonical(COINMARKETCAP_METHOD))},
        "failure_state": failure_state,
        "failure_message": message[:500],
        "missing_semantics": "UNKNOWN_NOT_NEGATIVE_AND_NOT_NO_ROTATION",
        "component_reconciliation": "NOT_AVAILABLE_FROM_CAPTURED_PAGE",
        "evidence_grade": "PUBLISHED_LABEL_ONLY",
        "interpolation": False,
        "forward_fill": False,
        "backfill_materialized_as_daily_rows": False,
        "market_interpretation": False,
        "authority": ROTATION_AUTHORITY,
    }


def verify(root: Path) -> dict[str, Any]:
    try:
        manifest = json.loads((root / "artifact_manifest.json").read_text())
        owner = json.loads((root / "owner_snapshot.json").read_text())
    except Exception:
        return {"status": "FAIL", "member_count": 0, "failures": [{"path": "metadata", "error": "INVALID_JSON"}]}
    failures: list[dict[str, str]] = []
    for member in manifest["members"]:
        path = root / member["path"]
        if not path.is_file():
            failures.append({"path": member["path"], "error": "MISSING"})
            continue
        payload = path.read_bytes()
        if len(payload) != member["bytes"] or sha(payload) != member["sha256"]:
            failures.append({"path": member["path"], "error": "HASH_OR_SIZE"})
    replay_hash = sha(canonical([
        {"filtered_rank": row["filtered_rank"], "asset_id": row["asset_id"]}
        for row in owner.get("constituents", [])
    ]))
    aggregate = owner.get("aggregate", {})
    if aggregate.get("membership_hash") != replay_hash or aggregate.get("constituent_count") != 100:
        failures.append({"path": "owner_snapshot.json", "error": "MEMBERSHIP_REPLAY_MISMATCH"})
    if "extra_return_capture" in owner:
        try:
            original = (root / "raw_source_payload.json").read_bytes()
            rows, _, _ = parse(original, include_extra_windows=True)
            capture = extra_window_provenance(rows, original, owner["retrieval_timestamp"])
            if capture != owner["extra_return_capture"] or rows != owner["constituents"]:
                raise ValueError("extended return replay differs")
        except (ValueError, KeyError, OSError, E):
            failures.append({"path": "raw_source_payload.json", "error": "EXTRA_WINDOW_REPLAY_MISMATCH"})
    checks = (
        ("rotation_context", "rotation_context_snapshot.json", "raw_blockchaincenter_altcoin_season.html.gz", build_rotation_context),
        ("rotation_method_crosscheck", "rotation_method_crosscheck_snapshot.json", "raw_coinmarketcap_altcoin_season.html.gz", build_coinmarketcap_context),
    )
    for owner_key, snapshot_name, raw_name, builder in checks:
        context = owner.get(owner_key)
        snapshot_path = root / snapshot_name
        if not isinstance(context, dict) or not snapshot_path.is_file():
            failures.append({"path": snapshot_name, "error": "MISSING_CONTEXT"})
            continue
        try:
            stored = json.loads(snapshot_path.read_text())
        except Exception:
            stored = None
        if stored != context:
            failures.append({"path": snapshot_name, "error": "OWNER_CONTEXT_MISMATCH"})
        if context.get("status") == "PASS":
            try:
                replay = builder(gzip.decompress((root / raw_name).read_bytes()), str(context.get("retrieved_at_utc")))
            except Exception:
                replay = None
            if replay != context:
                failures.append({"path": raw_name, "error": "CONTEXT_REPLAY_MISMATCH"})
    return {"status": "PASS" if not failures else "FAIL", "member_count": len(manifest["members"]), "failures": failures}


def _materialize_context(
    payload: bytes | None,
    error: dict[str, str] | None,
    retrieval: str,
    output: Path,
    raw_name: str,
    builder: Any,
    degraded_builder: Any,
    fixture_label: str,
) -> dict[str, Any]:
    if payload is not None:
        (output / raw_name).write_bytes(gzip.compress(payload, compresslevel=9, mtime=0))
        try:
            return builder(payload, retrieval)
        except E as exc:
            context = degraded_builder(retrieval, exc.status, str(exc))
            context["source"]["raw_bytes"] = len(payload)
            context["source"]["raw_sha256"] = sha(payload)
            return context
    if error:
        return degraded_builder(
            retrieval,
            error.get("failure_state", "SOURCE_UNAVAILABLE"),
            error.get("message", "source unavailable"),
        )
    return degraded_builder(
        retrieval,
        "FIXTURE_NOT_SUPPLIED",
        f"{fixture_label} fixture was not supplied; no live call was made in deterministic fixture mode.",
    )


def run(
    payload: bytes,
    output: Path,
    retrieval: str,
    rotation_payload: bytes | None = None,
    rotation_error: dict[str, str] | None = None,
    coinmarketcap_payload: bytes | None = None,
    coinmarketcap_error: dict[str, str] | None = None,
    include_extra_windows: bool = False,
) -> dict[str, Any]:
    output.mkdir(parents=True, exist_ok=True)
    for name in (
        "artifact_manifest.json", "owner_snapshot.json", "raw_blockchaincenter_altcoin_season.html.gz",
        "raw_coinmarketcap_altcoin_season.html.gz", "raw_source_payload.json", "receipt.json",
        "rotation_method_crosscheck_snapshot.json", "rotation_context_snapshot.json",
        BLOCKCHAINCENTER_DRIFT_RECEIPT,
    ):
        (output / name).unlink(missing_ok=True)
    (output / "raw_source_payload.json").write_bytes(payload)
    constituents, exclusions, aggregate = parse(payload, include_extra_windows=include_extra_windows)
    rotation_context = _materialize_context(
        rotation_payload, rotation_error, retrieval, output, "raw_blockchaincenter_altcoin_season.html.gz",
        build_rotation_context, degraded_rotation_context, "BlockchainCenter",
    )
    coinmarketcap_context = _materialize_context(
        coinmarketcap_payload, coinmarketcap_error, retrieval, output, "raw_coinmarketcap_altcoin_season.html.gz",
        build_coinmarketcap_context, degraded_coinmarketcap_context, "CoinMarketCap",
    )
    run_id = "DT_TOP100_" + retrieval.replace("-", "").replace(":", "")[:15] + "_" + aggregate["membership_hash"][:12]
    interface = owner_interface(aggregate, retrieval)
    owner = {
        "contract": "C5E_TOP100_BREADTH_OWNER_v1_2", "run_id": run_id,
        "retrieval_timestamp": retrieval, "freeze_timestamp": retrieval,
        "source": "COINGECKO_MARKET_CAP", "raw_rank_depth": 150,
        "ranking_metric": "market_cap_usd", "method_version": "TOP100_FILTERED_STABLE_EXCLUSION_RICH_BREADTH_v1_2",
        "constituents": constituents, "exclusions": exclusions, "aggregate": aggregate,
        **interface,
        "rotation_context": rotation_context, "rotation_method_crosscheck": coinmarketcap_context,
        "interpolation": False, "forward_fill": False, "authority": AUTHORITY,
    }
    if include_extra_windows:
        owner["extra_return_capture"] = extra_window_provenance(constituents, payload, retrieval)
    receipt = {
        "run_id": run_id, "raw_sha256": sha(payload), "membership_hash": aggregate["membership_hash"],
        "constituent_count": 100, "aggregate_replay": "PASS",
        "universe_identifier": interface["universe"]["identifier"],
        "universe_version": interface["universe"]["version"],
        "evidence_role": interface["evidence_semantics"]["evidence_role"],
        "rotation_context_status": rotation_context["status"],
        "rotation_context_failure_state": rotation_context.get("failure_state"),
        "rotation_crosscheck_status": coinmarketcap_context["status"],
        "rotation_crosscheck_failure_state": coinmarketcap_context.get("failure_state"),
        "status": "PASS", "authority": AUTHORITY,
    }
    if include_extra_windows:
        receipt["extra_return_capture"] = owner["extra_return_capture"]
    drift_receipt = blockchaincenter_drift_receipt(rotation_context)
    if drift_receipt is not None:
        (output / BLOCKCHAINCENTER_DRIFT_RECEIPT).write_text(json.dumps(drift_receipt, indent=2, sort_keys=True) + "\n")
        receipt["rotation_context_drift_receipt"] = BLOCKCHAINCENTER_DRIFT_RECEIPT
    (output / "owner_snapshot.json").write_text(json.dumps(owner, indent=2, sort_keys=True) + "\n")
    (output / "rotation_context_snapshot.json").write_text(json.dumps(rotation_context, indent=2, sort_keys=True) + "\n")
    (output / "rotation_method_crosscheck_snapshot.json").write_text(json.dumps(coinmarketcap_context, indent=2, sort_keys=True) + "\n")
    (output / "receipt.json").write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n")
    members = []
    for path in sorted(candidate for candidate in output.rglob("*") if candidate.is_file()):
        member_payload = path.read_bytes()
        members.append({"path": path.relative_to(output).as_posix(), "bytes": len(member_payload), "sha256": sha(member_payload)})
    (output / "artifact_manifest.json").write_text(json.dumps({
        "contract": "C5E_ARTIFACT_MANIFEST_v1", "run_id": run_id, "members": members,
    }, indent=2, sort_keys=True) + "\n")
    return owner


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fixture", type=Path)
    parser.add_argument("--blockchaincenter-fixture", type=Path)
    parser.add_argument("--coinmarketcap-fixture", type=Path)
    parser.add_argument("--output-dir", type=Path, default=Path("top100-breadth-owner-output"))
    parser.add_argument("--retrieval-timestamp")
    parser.add_argument("--timeout", type=int, default=20)
    args = parser.parse_args()
    retrieval = args.retrieval_timestamp or datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    try:
        if args.fixture:
            payload = args.fixture.read_bytes()
        else:
            query = {
                "vs_currency": "usd", "order": "market_cap_desc", "per_page": 150, "page": 1,
                "sparkline": "false", "price_change_percentage": EXTENDED_PRICE_CHANGE_QUERY,
            }
            payload = fetch(BASE + "?" + urllib.parse.urlencode(query), timeout=args.timeout)
        contexts: dict[str, bytes | dict[str, str] | None] = {
            "rotation_payload": args.blockchaincenter_fixture.read_bytes() if args.blockchaincenter_fixture else None,
            "rotation_error": None,
            "coinmarketcap_payload": args.coinmarketcap_fixture.read_bytes() if args.coinmarketcap_fixture else None,
            "coinmarketcap_error": None,
        }
        if not args.fixture:
            for payload_key, error_key, url in (
                ("rotation_payload", "rotation_error", BLOCKCHAINCENTER_URL),
                ("coinmarketcap_payload", "coinmarketcap_error", COINMARKETCAP_URL),
            ):
                if contexts[payload_key] is None:
                    try:
                        contexts[payload_key] = fetch_optional_html_with_empty_retry(url, timeout=args.timeout)
                    except E as exc:
                        contexts[error_key] = {"failure_state": exc.status, "message": str(exc)}
        owner = run(payload, args.output_dir, retrieval, include_extra_windows=not bool(args.fixture), **contexts)
        readback = verify(args.output_dir)
        print(json.dumps({
            "status": readback["status"], "run_id": owner["run_id"], "constituents": 100,
            "membership_hash": owner["aggregate"]["membership_hash"],
            "rotation_context_status": owner["rotation_context"]["status"],
            "rotation_context_failure_state": owner["rotation_context"].get("failure_state"),
            "rotation_crosscheck_status": owner["rotation_method_crosscheck"]["status"],
            "rotation_crosscheck_failure_state": owner["rotation_method_crosscheck"].get("failure_state"),
        }, sort_keys=True))
        return 0 if readback["status"] == "PASS" else 3
    except E as exc:
        print(json.dumps({"status": exc.status, "error": str(exc), "authority": AUTHORITY}, sort_keys=True))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

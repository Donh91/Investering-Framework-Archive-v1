from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.daily_capture.freeze_capture_execution_plan import validate_plan


def c5_vix_context(directory, capture_run_id, captured_at, cutoff, owner_exit_code):
    # Isolate both import and execution failures from live capture.
    try:
        from scripts.daily_capture.c5_context import capture_fred_context, unavailable
    except Exception:
        return {"status": "UNAVAILABLE", "reason": "FRED_CAPTURE_UNVERIFIED",
                "authority": "CONTEXT_ONLY_NOT_DECISION_OR_SCORING", "scoring_allowed": False}
    try:
        return capture_fred_context(directory, capture_run_id, captured_at, cutoff, owner_exit_code)
    except Exception:
        return unavailable("FRED_CAPTURE_UNVERIFIED")

OWNER_DIRS = {
    "fred_macro": "fred-owner-output",
    "binance_spot": "binance-spot-owner-output",
    "binance_microstructure": "binance-spot-microstructure-output",
    "okx_swap": "okx-swap-owner-output",
    "top100_breadth": "top100-breadth-owner-output",
    "cfgi_sentiment": "cfgi-owner-output",
}
ANCHOR_CORE_OWNER_IDS = {"binance_microstructure", "okx_swap", "top100_breadth"}
DAILY_CONTEXT_OWNER_IDS = {"fred_macro", "cfgi_sentiment"}
SEQUENCE_OWNED_OWNER_IDS = {"binance_spot"}


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text())
    except Exception:
        return None


def compact_json_summary(path: Path, *, allow_cfgi_metadata: bool = False) -> dict[str, Any]:
    data = read_json(path)
    wanted = {
        "status", "run_id", "snapshot_id", "retrieval_timestamp_utc",
        "retrieval_timestamp", "retrieved_at_utc", "freeze_timestamp_utc", "as_of_utc",
        "rows", "row_count", "constituent_count", "membership_hash",
        "capture_integrity", "freshness_status", "source", "venue",
        "advancers", "decliners", "flat", "advancer_percentage",
        "timeframe", "symbols", "fields",
    }
    if isinstance(data, dict):
        summary = {k: data[k] for k in wanted if k in data}
        if allow_cfgi_metadata and data.get("contract") in ("CFGI_OWNER_SNAPSHOT_v3", "CFGI_OWNER_RECEIPT_v3"):
            metadata = data.get("source_metadata")
            if isinstance(metadata, dict) and metadata.get("contract") == "CFGI_RESPONSE_SOURCE_METADATA_v1":
                # Explicit allowlist prevents provider values, arbitrary meta or URLs entering this summary.
                allowed = {"contract", "authority", "raw_response_sha256", "request_started_at_utc", "response_received_at_utc", "provider_timeframe",
                           "timeframe_matches", "provider_row_count_matches", "provider_symbol_count_matches",
                           "symbol_coverage_matches", "status", "scientific_admission"}
                if set(metadata) == allowed:
                    try:
                        clocks = []
                        for key in ("request_started_at_utc", "response_received_at_utc"):
                            stamp = metadata[key]
                            clock = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
                            if (type(stamp) is not str or clock.tzinfo != timezone.utc
                                    or clock.isoformat().replace("+00:00", "Z") != stamp):
                                raise ValueError("noncanonical_source_clock")
                            clocks.append(clock)
                        retrieved_stamp = data.get("retrieved_at_utc")
                        retrieved = datetime.fromisoformat(retrieved_stamp.replace("Z", "+00:00"))
                        clock_ok = (type(retrieved_stamp) is str and retrieved.tzinfo == timezone.utc
                                    and retrieved.isoformat().replace("+00:00", "Z") == retrieved_stamp
                                    and clocks[0] <= clocks[1] <= retrieved + timedelta(seconds=1))
                    except (ValueError, TypeError, AttributeError, OverflowError):
                        clock_ok = False
                    flags = tuple(metadata[k] for k in ("timeframe_matches", "provider_row_count_matches",
                                                        "provider_symbol_count_matches", "symbol_coverage_matches"))
                    valid_flags = all(v is None or type(v) is bool for v in flags)
                    expected_status = ("CONFLICTED" if False in flags else "UNKNOWN" if None in flags
                                       else "MATCHED_REQUEST_METADATA")
                    tf = metadata["provider_timeframe"]
                    tf_ok = (tf in (None, "15m", "1h", "4h", "1d")
                             and flags[0] is (None if tf is None else tf == data.get("timeframe")))
                    all_unknown = all(v is None for v in flags)
                    coverage_ok = all_unknown if flags[3] is None else True
                    if data.get("contract") == "CFGI_OWNER_SNAPSHOT_v3" and flags[3] is not None:
                        request_symbols = data.get("symbols")
                        actual_rows = data.get("rows")
                        limit = data.get("limit")
                        if (type(request_symbols) is list and request_symbols
                                and all(type(v) is str for v in request_symbols)
                                and len(set(request_symbols)) == len(request_symbols)
                                and type(actual_rows) is list and type(limit) is int and limit > 0):
                            observed = [r.get("symbol") for r in actual_rows if type(r) is dict]
                            actual_coverage = (len(observed) == len(actual_rows)
                                               and all(type(v) is str and v in request_symbols for v in observed)
                                               and all(observed.count(v) == limit for v in request_symbols))
                            coverage_ok = flags[3] is actual_coverage
                        else:
                            coverage_ok = False
                    if (metadata["authority"] == "OBSERVATION_ONLY"
                            and metadata["scientific_admission"] is False
                            and isinstance(metadata["raw_response_sha256"], str)
                            and len(metadata["raw_response_sha256"]) == 64
                            and all(ch in "0123456789abcdef" for ch in metadata["raw_response_sha256"])
                            and clock_ok and valid_flags and tf_ok and coverage_ok
                            and metadata["status"] == expected_status):
                        summary["source_metadata"] = {k: metadata[k] for k in allowed}
        return summary
    return {}


def last_kline(path: Path) -> dict[str, Any] | None:
    data = read_json(path)
    if not isinstance(data, list) or not data:
        return None
    row = data[-1]
    if not isinstance(row, list) or len(row) < 6:
        return None
    try:
        return {
            "open_time_ms": int(row[0]),
            "open": float(row[1]),
            "high": float(row[2]),
            "low": float(row[3]),
            "close": float(row[4]),
            "volume": float(row[5]),
            "range_pct": round((float(row[2]) / float(row[3]) - 1.0) * 100.0, 6) if float(row[3]) else None,
        }
    except (TypeError, ValueError, ZeroDivisionError):
        return None


def _fred_health_by_series(directory: Path) -> dict[str, dict[str, Any]]:
    health = read_json(directory / "source_health.json")
    if not isinstance(health, dict) or not isinstance(health.get("series"), list):
        return {}
    grouped: dict[str, list[dict[str, Any]]] = {}
    for row in health["series"]:
        if not isinstance(row, dict):
            continue
        series = str(row.get("series") or "").strip().upper()
        if series:
            grouped.setdefault(series, []).append(row)
    # Duplicate health rows are ambiguous. Preserve the numeric observation but do
    # not manufacture a quality classification from conflicting owner metadata.
    return {series: rows[0] for series, rows in grouped.items() if len(rows) == 1}


def latest_fred_values(directory: Path) -> dict[str, Any]:
    values: dict[str, Any] = {}
    health_by_series = _fred_health_by_series(directory)
    for path in sorted((directory / "raw/source_payloads").glob("*.csv")):
        series = path.stem.split("__")[-1].upper()
        try:
            rows = list(csv.DictReader(path.open()))
        except Exception:
            continue
        for row in reversed(rows):
            raw = next((v for k, v in row.items() if k.lower() not in {"date", "observation_date"} and v not in {None, "", "."}), None)
            date = row.get("DATE") or row.get("date") or row.get("observation_date")
            if raw is None:
                continue
            try:
                compact: dict[str, Any] = {"value": float(raw), "date": date}
            except ValueError:
                continue

            health = health_by_series.get(series)
            if health is not None:
                quality_fields = {
                    "source_timestamp": health.get("source_timestamp"),
                    "retrieval_timestamp": health.get("retrieval_timestamp"),
                    "freshness_seconds": health.get("freshness_seconds"),
                    "stale_after_seconds": health.get("stale_after_seconds"),
                    "status": health.get("status"),
                }
                if (
                    isinstance(quality_fields["source_timestamp"], str)
                    and isinstance(quality_fields["retrieval_timestamp"], str)
                    and isinstance(quality_fields["freshness_seconds"], int)
                    and not isinstance(quality_fields["freshness_seconds"], bool)
                    and quality_fields["freshness_seconds"] >= 0
                    and isinstance(quality_fields["stale_after_seconds"], int)
                    and not isinstance(quality_fields["stale_after_seconds"], bool)
                    and quality_fields["stale_after_seconds"] >= 0
                    and quality_fields["status"] in {"PASS", "STALE"}
                ):
                    compact.update(quality_fields)
            values[series] = compact
            break
    return values


def public_fred_values(directory: Path) -> dict[str, Any]:
    # C5 owner decision: no raw VIX/VIX3M observations in new public captures.
    # Legacy other macro fields are unchanged; derived C5 state has its own seam.
    return {key: value for key, value in latest_fred_values(directory).items()
            if key not in {"VIXCLS", "VXVCLS"}}


def extract_cfgi(directory: Path) -> dict[str, Any]:
    snapshot = read_json(directory / "owner_snapshot.json")
    if not isinstance(snapshot, dict):
        return {}
    compact: dict[str, Any] = {
        "retrieved_at_utc": snapshot.get("retrieved_at_utc"),
        "timeframe": snapshot.get("timeframe"),
        "symbols": {},
    }
    for row in snapshot.get("rows", []):
        if not isinstance(row, dict):
            continue
        symbol = str(row.get("symbol") or row.get("asset") or row.get("ticker") or "UNKNOWN")
        compact["symbols"][symbol] = {
            key: row.get(key) for key in ("score", "price", "whales", "classification", "stale", "owner_status", "timestamp") if key in row
        }
    return compact


def extract_microstructure(directory: Path) -> dict[str, Any]:
    snapshot = read_json(directory / "owner_snapshot.json")
    if not isinstance(snapshot, dict):
        return {}
    out: dict[str, Any] = {
        "retrieval_timestamp": snapshot.get("retrieval_timestamp"),
        "source": snapshot.get("source"),
        "symbols": {},
    }
    data = snapshot.get("data", {})
    if not isinstance(data, dict):
        return out
    for symbol, record in data.items():
        if not isinstance(record, dict):
            continue
        depth = record.get("depth", {}) if isinstance(record.get("depth"), dict) else {}
        trades = record.get("agg_trades", {}) if isinstance(record.get("agg_trades"), dict) else {}
        depth20 = (depth.get("depth_metrics") or {}).get("20", {}) if isinstance(depth.get("depth_metrics"), dict) else {}
        out["symbols"][symbol] = {
            "midpoint": depth.get("midpoint"),
            "spread_bps": depth.get("spread_bps"),
            "depth20_quote_notional_imbalance": depth20.get("quote_notional_imbalance"),
            "trade_count": trades.get("trade_count"),
            "taker_quote_imbalance": trades.get("taker_quote_imbalance"),
            "vwap": trades.get("vwap"),
            "first_trade_time": trades.get("first_trade_time"),
            "last_trade_time": trades.get("last_trade_time"),
        }
    return out


def extract_rotation_context(directory: Path) -> dict[str, Any]:
    snapshot = read_json(directory / "rotation_context_snapshot.json")
    if not isinstance(snapshot, dict):
        owner = read_json(directory / "owner_snapshot.json")
        snapshot = owner.get("rotation_context") if isinstance(owner, dict) else None
    if not isinstance(snapshot, dict):
        return {}
    source = snapshot.get("source") if isinstance(snapshot.get("source"), dict) else {}
    methodology = snapshot.get("methodology") if isinstance(snapshot.get("methodology"), dict) else {}
    horizons = snapshot.get("horizons") if isinstance(snapshot.get("horizons"), dict) else {}
    out: dict[str, Any] = {
        "contract": snapshot.get("contract"),
        "status": snapshot.get("status"),
        "retrieved_at_utc": snapshot.get("retrieved_at_utc"),
        "observation_date_utc": snapshot.get("observation_date_utc"),
        "failure_state": snapshot.get("failure_state"),
        "source_raw_sha256": source.get("raw_sha256"),
        "methodology_fingerprint_sha256": methodology.get("methodology_fingerprint_sha256"),
        "horizons": {},
        "authority": snapshot.get("authority"),
    }
    for horizon, row in sorted(horizons.items()):
        if not isinstance(row, dict):
            continue
        out["horizons"][horizon] = {
            key: row.get(key)
            for key in (
                "published_score", "recomputed_score", "score_reconciliation", "source_state",
                "benchmark_return_decimal", "alt_constituent_count", "outperforming_btc_count",
                "outperforming_btc_share", "median_alt_return_decimal",
                "median_alt_minus_btc_return_decimal", "membership_hash",
            )
        }
    return out


def extract_rotation_crosscheck(directory: Path) -> dict[str, Any]:
    snapshot = read_json(directory / "rotation_method_crosscheck_snapshot.json")
    if not isinstance(snapshot, dict):
        owner = read_json(directory / "owner_snapshot.json")
        snapshot = owner.get("rotation_method_crosscheck") if isinstance(owner, dict) else None
    if not isinstance(snapshot, dict):
        return {}
    source = snapshot.get("source") if isinstance(snapshot.get("source"), dict) else {}
    methodology = snapshot.get("methodology") if isinstance(snapshot.get("methodology"), dict) else {}
    return {
        key: snapshot.get(key)
        for key in (
            "contract", "status", "retrieved_at_utc", "observation_date_utc",
            "published_score", "source_state", "horizon_days", "evidence_grade",
            "component_reconciliation", "failure_state", "authority",
        )
    } | {
        "source_raw_sha256": source.get("raw_sha256"),
        "source_build_id": source.get("source_build_id"),
        "methodology_fingerprint_sha256": methodology.get("methodology_fingerprint_sha256"),
    }


def extract_metrics(root: Path) -> dict[str, Any]:
    metrics: dict[str, Any] = {
        "spot_legacy": {},
        "microstructure": {},
        "derivatives": {},
        "breadth": {},
        "rotation_context": {},
        "macro": {},
        "sentiment": {},
    }
    # Legacy support only. Hourly spot sequence now belongs to 03_DAILY_CAPTURE_LOGS/hourly.
    for symbol in ("BTCUSDT", "ETHUSDT", "ETHBTC"):
        row = last_kline(root / "binance-spot-owner-output" / "raw" / f"{symbol}.json")
        if row:
            metrics["spot_legacy"][symbol] = row

    metrics["microstructure"] = extract_microstructure(root / "binance-spot-microstructure-output")

    okx = read_json(root / "okx-swap-owner-output" / "owner_snapshot.json")
    if isinstance(okx, dict):
        for row in okx.get("rows", []):
            if not isinstance(row, dict):
                continue
            inst = str(row.get("instrument", "UNKNOWN"))
            metric = str(row.get("metric", "unknown"))
            metrics["derivatives"].setdefault(inst, {})[metric] = {
                k: v for k, v in row.items() if k not in {"instrument", "metric", "venue"}
            }

    breadth = read_json(root / "top100-breadth-owner-output" / "owner_snapshot.json")
    if isinstance(breadth, dict):
        for key in ("universe", "observation", "evidence_semantics", "authority"):
            if key in breadth:
                metrics["breadth"][key] = breadth[key]
        for key in ("advancers", "decliners", "flat", "advancer_percentage", "constituent_count", "membership_hash", "retrieval_timestamp"):
            if key in breadth:
                metrics["breadth"][key] = breadth[key]
        aggregate = breadth.get("aggregate")
        if isinstance(aggregate, dict):
            for key in ("advancers", "decliners", "flat", "advancer_percentage", "constituent_count", "membership_hash"):
                if key in aggregate:
                    metrics["breadth"][key] = aggregate[key]

    rotation_owner = root / "top100-breadth-owner-output"
    blockchaincenter = extract_rotation_context(rotation_owner)
    coinmarketcap = extract_rotation_crosscheck(rotation_owner)
    metrics["rotation_context"]["blockchaincenter_altcoin_season"] = blockchaincenter
    metrics["rotation_context"]["coinmarketcap_altcoin_season"] = coinmarketcap
    blockchaincenter_90 = blockchaincenter.get("horizons", {}).get("90", {})
    blockchaincenter_score = (
        blockchaincenter_90.get("published_score") if isinstance(blockchaincenter_90, dict) else None
    )
    coinmarketcap_score = coinmarketcap.get("published_score")
    if (
        isinstance(blockchaincenter_score, (int, float))
        and not isinstance(blockchaincenter_score, bool)
        and isinstance(coinmarketcap_score, (int, float))
        and not isinstance(coinmarketcap_score, bool)
    ):
        metrics["rotation_context"]["method_dispersion"] = {
            "measure": "CMC_TOP100_MINUS_BLOCKCHAINCENTER_TOP50_90D_SCORE",
            "value": coinmarketcap_score - blockchaincenter_score,
            "authority": "LOWER_GRADE_SHADOW_CONTEXT_ONLY",
        }

    metrics["macro"] = public_fred_values(root / "fred-owner-output")
    metrics["sentiment"]["cfgi"] = extract_cfgi(root / "cfgi-owner-output")
    return metrics


def owner_class(owner_id: str) -> str:
    if owner_id in ANCHOR_CORE_OWNER_IDS:
        return "ANCHOR_CORE"
    if owner_id in DAILY_CONTEXT_OWNER_IDS:
        return "DAILY_CONTEXT"
    if owner_id in SEQUENCE_OWNED_OWNER_IDS:
        return "SEQUENCE_OWNED"
    return "OPTIONAL"


def bind_cfgi_source_metadata(root: Path, directory: Path, files: list[dict[str, Any]],
                              capture_cutoff: datetime | None) -> None:
    """Keep new metadata only for an exact, mutually bound original owner pair."""
    summaries = [item["summary"] for item in files if isinstance(item.get("summary"), dict)]
    if not any("source_metadata" in summary for summary in summaries):
        return

    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("duplicate_key")
            result[key] = value
        return result

    def invalid(_):
        raise ValueError("nonfinite")

    def canonical_compare(left, right):
        return json.dumps(left, sort_keys=True, separators=(",", ":"), allow_nan=False) == json.dumps(
            right, sort_keys=True, separators=(",", ":"), allow_nan=False)

    def load_bound(name):
        path = directory / name
        matches = [item for item in files if item["path"] == str(path.relative_to(root))]
        if len(matches) != 1 or not isinstance(matches[0].get("summary"), dict):
            raise ValueError("missing_owner_pair")
        item = matches[0]
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != item["sha256"] or len(raw) != item["bytes"]:
            raise ValueError("owner_pair_bytes_changed")
        value = json.loads(raw, object_pairs_hook=unique, parse_constant=invalid)
        if not isinstance(value, dict):
            raise ValueError("owner_pair_not_object")
        if not canonical_compare(value.get("source_metadata"), item["summary"].get("source_metadata")):
            raise ValueError("owner_pair_metadata_conflict")
        return item, value

    try:
        snap_item, snapshot = load_bound("owner_snapshot.json")
        receipt_item, receipt = load_bound("receipt.json")
        metadata = snapshot.get("source_metadata")
        # The cutoff comes from the live index builder, not from either owner artifact.
        # Unknown cutoff (including historical callers) cannot qualify new metadata.
        cutoff_ok = (type(capture_cutoff) is datetime and capture_cutoff.tzinfo == timezone.utc)
        valid = (cutoff_ok
                 and snapshot.get("contract") == "CFGI_OWNER_SNAPSHOT_v3"
                 and snapshot.get("source") == "CFGI_V3"
                 and receipt.get("contract") == "CFGI_OWNER_RECEIPT_v3"
                 and isinstance(metadata, dict)
                 and datetime.fromisoformat(metadata["response_received_at_utc"].replace("Z", "+00:00")) <= capture_cutoff
                 and datetime.fromisoformat(snapshot["retrieved_at_utc"].replace("Z", "+00:00")) <= capture_cutoff
                 and isinstance(snap_item["summary"].get("source_metadata"), dict)
                 and isinstance(receipt_item["summary"].get("source_metadata"), dict)
                 and receipt.get("sha256") == snap_item["sha256"]
                 and canonical_compare(metadata, receipt.get("source_metadata"))
                 and type(snapshot.get("rows")) is list
                 and type(receipt.get("row_count")) is int
                 and receipt["row_count"] == len(snapshot["rows"])
                 and all(canonical_compare(snapshot.get(k), receipt.get(k))
                         for k in ("timeframe", "fields", "retrieved_at_utc")))
        if valid:
            for item in files:
                if item is not snap_item and item is not receipt_item and isinstance(item.get("summary"), dict):
                    item["summary"].pop("source_metadata", None)
            return
    except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError, RecursionError):
        pass
    for summary in summaries:
        summary.pop("source_metadata", None)


def owner_record(root: Path, owner_id: str, relative_dir: str, exit_codes: dict[str, int], *,
                 capture_cutoff: datetime | None = None) -> dict[str, Any]:
    directory = root / relative_dir
    cfgi_owner = owner_id == "cfgi_sentiment" and relative_dir == OWNER_DIRS["cfgi_sentiment"]
    files: list[dict[str, Any]] = []
    if directory.exists():
        for path in sorted(p for p in directory.rglob("*") if p.is_file()):
            item: dict[str, Any] = {"path": str(path.relative_to(root)), "bytes": path.stat().st_size, "sha256": sha256(path)}
            if path.suffix.lower() == ".json":
                summary = compact_json_summary(path, allow_cfgi_metadata=cfgi_owner)
                if summary:
                    item["summary"] = summary
            files.append(item)
    if cfgi_owner:
        bind_cfgi_source_metadata(root, directory, files, capture_cutoff)
    code = int(exit_codes.get(owner_id, 78 if owner_id in SEQUENCE_OWNED_OWNER_IDS else 999))
    if code == 78:
        status = "DISABLED"
    elif code == 0 and files:
        status = "PASS"
    elif code == 0:
        status = "EMPTY"
    else:
        status = "FAIL"
    return {
        "owner_id": owner_id,
        "owner_class": owner_class(owner_id),
        "collector_exit_code": code,
        "status": status,
        "file_count": len(files),
        "total_bytes": sum(item["bytes"] for item in files),
        "files": files,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path("."))
    parser.add_argument("--status-file", type=Path, required=True)
    parser.add_argument("--output-root", type=Path, required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--trigger", required=True)
    parser.add_argument("--schedule-id", default="")
    parser.add_argument("--execution-plan-file", type=Path, required=True)
    args = parser.parse_args()

    exit_codes = json.loads(args.status_file.read_text())
    execution_plan = validate_plan(json.loads(args.execution_plan_file.read_text()))
    if execution_plan.get("run_id") != args.run_id:
        raise ValueError("execution_plan_run_id_mismatch")
    if execution_plan.get("trigger") != args.trigger:
        raise ValueError("execution_plan_trigger_mismatch")
    if execution_plan.get("schedule_id") != (args.schedule_id or None):
        raise ValueError("execution_plan_schedule_id_mismatch")

    capture_cutoff = datetime.now(timezone.utc)
    captured_at = capture_cutoff.replace(microsecond=0)
    owners = [owner_record(args.root, key, value, exit_codes, capture_cutoff=capture_cutoff)
              for key, value in OWNER_DIRS.items()]
    anchor_core = [owner for owner in owners if owner["owner_id"] in ANCHOR_CORE_OWNER_IDS]
    anchor_passed = sum(owner["status"] == "PASS" for owner in anchor_core)
    context_passed = sum(owner["status"] == "PASS" for owner in owners if owner["owner_id"] in DAILY_CONTEXT_OWNER_IDS)
    overall = "COMPLETE" if anchor_passed == len(anchor_core) else "PARTIAL" if anchor_passed else "FAILED"

    packet = {
        "contract": "DAILY_LIVE_ANCHOR_INDEX_v3",
        "authority": "SHADOW_OBSERVATION_ONLY",
        "capture_lane": "LIVE_POINT_IN_TIME_ANCHOR",
        "run_id": args.run_id,
        "captured_at_utc": captured_at.isoformat().replace("+00:00", "Z"),
        "trigger": args.trigger,
        "execution_plan": execution_plan,
        "status": overall,
        "owners_passed": sum(owner["status"] == "PASS" for owner in owners),
        "owners_planned": len(owners),
        "owners_active_planned": sum(owner["status"] != "DISABLED" for owner in owners),
        "owners_disabled": sum(owner["status"] == "DISABLED" for owner in owners),
        "anchor_core_passed": anchor_passed,
        "anchor_core_planned": len(anchor_core),
        # Compatibility aliases consumed by older health tooling.
        "core_owners_passed": anchor_passed,
        "core_owners_planned": len(anchor_core),
        "context_owners_passed": context_passed,
        "owners": owners,
        "market_metrics": extract_metrics(args.root),
        "c5_vix_context": c5_vix_context(args.root / "fred-owner-output", args.run_id,
            captured_at, datetime.now(timezone.utc), int(exit_codes.get("fred_macro", 999))),
        "hourly_sequence_lane": "03_DAILY_CAPTURE_LOGS/hourly",
        "hourly_sequence_owned_fields": [
            "BTCUSDT_1H_OHLCV", "ETHUSDT_1H_OHLCV", "ETHBTC_1H_OHLC",
            "BTC_ETH_QUOTE_VOLUME_1H", "BTC_ETH_TRADE_COUNT_1H", "BTC_ETH_TAKER_BUY_SHARE_1H",
            "BTC_OPEN_INTEREST_1H", "ETH_OPEN_INTEREST_1H",
            "BTC_LONG_SHORT_1H", "ETH_LONG_SHORT_1H", "FUNDING_EVENTS",
        ],
        "canonical_data_ping": False,
        "framework_state_change": False,
        "portfolio_action": False,
        "weekly_calibration_eligible": anchor_passed >= 2,
        "interpolation": False,
        "forward_fill": False,
    }

    day_dir = args.output_root / captured_at.strftime("%Y/%m/%d")
    day_dir.mkdir(parents=True, exist_ok=True)
    output = day_dir / f"{captured_at.strftime('%H%M%S')}_{args.run_id}.json"
    output.write_text(json.dumps(packet, indent=2, sort_keys=True) + "\n")
    (args.output_root / "LATEST.json").write_text(json.dumps({
        "contract": "DAILY_LIVE_ANCHOR_LATEST_POINTER_v1",
        "path": str(output.relative_to(args.output_root.parent)),
        "run_id": args.run_id,
        "captured_at_utc": packet["captured_at_utc"],
        "status": overall,
        "anchor_core_passed": anchor_passed,
        "anchor_core_planned": len(anchor_core),
    }, indent=2, sort_keys=True) + "\n")
    print(output)


if __name__ == "__main__":
    main()

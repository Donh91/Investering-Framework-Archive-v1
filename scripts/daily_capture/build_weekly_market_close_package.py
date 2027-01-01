from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

SYMBOLS = ["BTCUSDT", "ETHUSDT", "ETHBTC"]
BINANCE_MARKET_DATA_BASE = "https://data-api.binance.vision"
HOUR_MS = 3_600_000


def canonical(value: object) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def fetch_klines(symbol: str, start_ms: int, end_ms: int, base_url: str = BINANCE_MARKET_DATA_BASE) -> list[list[object]]:
    query = urllib.parse.urlencode({"symbol": symbol, "interval": "1h", "startTime": start_ms, "endTime": end_ms - 1, "limit": 1000})
    url = base_url.rstrip("/") + "/api/v3/klines?" + query
    request = urllib.request.Request(url, headers={"User-Agent": "investering-framework-weekly-close/1.0"})
    with urllib.request.urlopen(request, timeout=60) as response:
        payload = json.loads(response.read())
    if not isinstance(payload, list):
        raise ValueError(f"invalid_kline_payload:{symbol}")
    return payload


def summarize_day(rows: list[list[object]], date: str) -> dict[str, object]:
    return {
        "date_utc": date,
        "open": float(rows[0][1]),
        "high": max(float(r[2]) for r in rows),
        "low": min(float(r[3]) for r in rows),
        "close": float(rows[-1][4]),
        "volume": sum(float(r[5]) for r in rows),
        "hour_count": len(rows),
        "first_open_time_ms": int(rows[0][0]),
        "last_close_time_ms": int(rows[-1][6]),
    }


def validated_closed_rows(rows, start, end, *, final: bool, symbol: str):
    """Validate actual UTC candles before any weekly artifact can be published."""
    if not isinstance(rows, list):
        raise ValueError(f"invalid_kline_payload:{symbol}")
    start_ms = int(start.timestamp() * 1000)
    end_ms = int(end.timestamp() * 1000)
    closed_end_ms = end_ms - end_ms % HOUR_MS
    seen = set()
    closed = []
    for row in rows:
        if not isinstance(row, list) or len(row) < 7:
            raise ValueError(f"invalid_kline_shape:{symbol}")
        stamp, close_time = row[0], row[6]
        if type(stamp) is not int or type(close_time) is not int:
            raise ValueError(f"invalid_kline_timestamp:{symbol}")
        if stamp % HOUR_MS or close_time != stamp + HOUR_MS - 1:
            raise ValueError(f"invalid_hour_interval:{symbol}")
        # A pre-close request may also return the currently forming candle.
        if not final and stamp == closed_end_ms and closed_end_ms < end_ms:
            continue
        if stamp < start_ms or stamp >= closed_end_ms:
            raise ValueError(f"kline_outside_requested_window:{symbol}")
        if stamp in seen:
            raise ValueError(f"duplicate_hour:{symbol}")
        seen.add(stamp)
        try:
            if any(isinstance(value, bool) for value in row[1:6]):
                raise ValueError("boolean")
            open_, high, low, close, volume = map(float, row[1:6])
            if not all(math.isfinite(n) for n in (open_, high, low, close, volume)):
                raise ValueError("non_finite")
            if min(open_, high, low, close) <= 0 or volume < 0:
                raise ValueError("invalid_range")
            if high < max(open_, close) or low > min(open_, close):
                raise ValueError("invalid_ohlc")
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError(f"invalid_kline_values:{symbol}") from exc
        closed.append(row)
    return sorted(closed, key=lambda row: row[0])


def resolve_window(now: datetime, mode: str) -> tuple[datetime, datetime, bool, str]:
    this_monday = (now - timedelta(days=now.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
    if mode == "final":
        end = this_monday
        start = end - timedelta(days=7)
        return start, end, True, "FINAL_COMPLETED_ISO_WEEK"
    start = this_monday
    end = min(now, start + timedelta(days=7))
    return start, end, False, "PRE_CLOSE_CURRENT_ISO_WEEK"


def validate_actions_week_binding(now: datetime, mode: str, *, event_name: str, event_path: str, run_attempt: str, consumer: bool = False) -> None:
    """Reject wrong-week scheduled PRE-CLOSE / FINAL before any network or writes.

    GitHub's schedule payload identifies the cron but does NOT bind the original
    ISO week. A delayed run after the UTC week/day rollover or a rerun cannot
    safely infer that week from datetime.now(). Never silently backdate it.
    """
    if event_name not in {"schedule", "workflow_dispatch"}:
        return  # Offline/tests; production workflow uses schedule/dispatch.
    if run_attempt != "1":
        raise ValueError("WEEKLY_CLOSE_RERUN_ORIGINAL_WEEK_UNBOUND")
    if event_name == "workflow_dispatch":
        # The existing Metronome dispatches the original GitHub owner on time.
        # A dispatch is safe ONLY within the current local source slot; the
        # event must bind to main and its producer mode. We never infer a
        # historical week from a delayed or rerun dispatch.
        if not event_path:
            raise ValueError("WEEKLY_CLOSE_DISPATCH_EVENT_UNAVAILABLE")
        try:
            payload = json.loads(Path(event_path).read_text())
        except (OSError, ValueError) as exc:
            raise ValueError("WEEKLY_CLOSE_DISPATCH_EVENT_UNAVAILABLE") from exc
        if not isinstance(payload, dict) or payload.get("ref") not in {"main", "refs/heads/main"}:
            raise ValueError("WEEKLY_CLOSE_DISPATCH_ORIGINAL_WEEK_UNBOUND")
        inputs = payload.get("inputs") or {}
        if not isinstance(inputs, dict):
            raise ValueError("WEEKLY_CLOSE_DISPATCH_INPUTS_INVALID")
        local = now.astimezone(ZoneInfo("Europe/Copenhagen"))
        minutes = local.hour * 60 + local.minute
        if consumer and mode == "final":
            # The paid weekly owner has no 'mode' workflow input; its source
            # verification below is read-only and byte/hash checked.
            valid = "mode" not in inputs and local.weekday() == 0 and minutes >= 2 * 60 + 40
        elif mode == "final":
            valid = inputs.get("mode") == "final" and local.weekday() == 0 and minutes >= 2 * 60 + 5
        elif mode == "preclose":
            valid = (inputs.get("mode") == "preclose" and local.weekday() == 6
                     and 23 * 60 + 35 <= minutes < 23 * 60 + 59)
        else:
            valid = False
        if not valid:
            raise ValueError("WEEKLY_CLOSE_DISPATCH_ORIGINAL_WEEK_UNBOUND")
        return
    if not event_path:
        raise ValueError("WEEKLY_CLOSE_SCHEDULE_EVENT_UNAVAILABLE")
    try:
        payload = json.loads(Path(event_path).read_text())
    except (OSError, ValueError) as exc:
        raise ValueError("WEEKLY_CLOSE_SCHEDULE_EVENT_UNAVAILABLE") from exc
    schedules = {"35 23 * * 0": "preclose", "5 2 * * 1": "final"}
    if consumer:
        # Master Monday consumes, but never produces, the settled FINAL week.
        schedules["40 2 * * 1"] = "final"
    if not isinstance(payload, dict) or schedules.get(payload.get("schedule")) != mode:
        raise ValueError("WEEKLY_CLOSE_SCHEDULE_MODE_MISMATCH")
    if now.astimezone(timezone.utc).weekday() != (6 if mode == "preclose" else 0):
        raise ValueError("WEEKLY_CLOSE_SCHEDULED_WEEK_ROLLOVER_UNBOUND")


def verify_raw_quartet(repo: Path, now: datetime) -> dict:
    """Bind the final RAW producer to this checkout. Never rebuild a second generation."""
    import csv
    import io
    import re
    import subprocess
    import time
    import urllib.error

    def require(ok):
        if not ok:
            raise ValueError("MASTER_MONDAY_RAW_GENERATION_UNVERIFIED")

    def git(*args):
        return subprocess.check_output(["git", *args], cwd=repo, text=True).strip()

    start, end, _, _ = resolve_window(now, "final")
    year, week, _ = start.isocalendar()
    require(now.astimezone(ZoneInfo("Europe/Copenhagen")).weekday() == 0 and end <= now)
    label = f"{year:04d}/W{week:02d}"
    prefix = f"weekly/{label}"
    paths = ["weekly/LATEST_WEEKLY_CALIBRATION.json", prefix + ".json",
             prefix + "/WEEKLY_SEQUENCE_FACTS.json", prefix + "/WEEKLY_HOURLY_ENRICHED.csv"]
    files = ["03_DAILY_CAPTURE_LOGS/" + p for p in paths]
    commit = git("log", "-1", "--format=%H", "--", files[1])
    require(re.fullmatch(r"[a-f0-9]{40}", commit) is not None)
    require(not git("rev-list", "--full-history", "--max-count=1", commit + "..HEAD", "--", *files))
    message = git("show", "-s", "--format=%B", commit)
    match = re.fullmatch(r"data: build final weekly sequence calibration pack\n\n"
                         r"Raw-Run: ([1-9][0-9]*)/1\nRaw-Checkout: ([0-9a-f]{40})", message)
    require(match is not None)
    run_id, checkout = match.groups()
    parent = git("rev-parse", commit + "^")
    git("merge-base", "--is-ancestor", checkout, parent)
    # A queue delay may move the tip. A second writer touching RAW invalidates the run.
    source = ".github/workflows/weekly-raw-calibration-bridge.yml"
    builder = "scripts/daily_capture/build_weekly_calibration.py"
    require(not git("rev-list", "--full-history", "--max-count=1", checkout + ".." + parent,
                    "--", *files, source, builder))
    require(set(git("diff", "--name-only", parent, commit).splitlines()) <= set(files))
    payload, bindings = [], []
    for path in files:
        p = repo / path
        require(p.is_file() and not p.is_symlink())
        raw = p.read_bytes()
        blob = git("rev-parse", commit + ":" + path)
        require(blob == git("hash-object", "--no-filters", "--", path))
        payload.append(raw)
        bindings.append({"path": path, "blob_sha": blob, "sha256": hashlib.sha256(raw).hexdigest()})
    pointer, pack, facts = [json.loads(data) for data in payload[:3]]
    for obj, contract in zip((pointer, pack, facts), ("LATEST_WEEKLY_CALIBRATION_POINTER_v3",
            "WEEKLY_RAW_CALIBRATION_PACK_v3", "WEEKLY_SEQUENCE_FACTS_v1")):
        require(obj["contract"] == contract and (obj["iso_year"], obj["iso_week"]) == (year, week))
    require(pointer["path"] == paths[1] and pointer["readiness"] == pack["readiness"] == "READY"
            and pointer["hourly_rows"] == 168 and pointer["missing_hour_count"] == 0
            and pointer["capture_count"] == pack["capture_count"] > 0)
    for obj in (pointer, pack):
        require((obj["sequence_facts_path"], obj["enriched_hourly_path"]) == tuple(paths[2:]))
    gaps = facts["gap_diagnostics"]
    require(pack["hourly_gap_diagnostics"] == gaps and gaps["observed_hours"] == 168
            and gaps["missing_hour_count"] == 0 and facts["interpolation"] is False
            and facts["forward_fill"] is False and pack["sequence_evidence_built"] is True)
    for field in ("generated_at_utc", "day_window_actuals", "rotation_context", "settled_etf",
                  "hourly_ingestion_diagnostics"):
        require(pack[field] == facts[field])
    rows = list(csv.DictReader(io.StringIO(payload[3].decode("utf-8"))))
    require(len(rows) == 168)
    for hour, row in enumerate(rows):
        stamp = start + timedelta(hours=hour)
        require(datetime.fromisoformat(row["timestamp_utc"]) == stamp
                and datetime.fromisoformat(row["source_window_end_utc"]) == stamp + timedelta(hours=1))
        for key in ("btc_close", "eth_close"):
            require(0 < float(row[key]) < math.inf)
    # Read public metadata for the exact run recorded by the existing producer.
    repository = "Donh91/Investering-Framework-Archive-v1"
    request = urllib.request.Request(f"https://api.github.com/repos/{repository}/actions/runs/{run_id}",
                                     headers={"User-Agent": "weekly-source-readback"})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                run = json.loads(response.read())
            break
        except (urllib.error.URLError, TimeoutError) as error:
            if attempt == 2 or (isinstance(error, urllib.error.HTTPError) and error.code < 500):
                raise
            time.sleep(2 ** attempt)
    require(run["id"] == int(run_id) and run["workflow_id"] == 324942664 and run["path"] == source
            and run["repository"]["full_name"] == run["head_repository"]["full_name"] == repository
            and run["run_attempt"] == 1 and run["head_branch"] == "main"
            and run["event"] in ("schedule", "workflow_dispatch")
            and run["status"] == "completed" and run["conclusion"] == "success")
    require(re.fullmatch("[0-9a-f]{40}", run["head_sha"]) is not None)
    git("merge-base", "--is-ancestor", run["head_sha"], checkout)
    require(not git("rev-list", "--full-history", "--max-count=1", run["head_sha"] + ".." + checkout,
                    "--", source, builder))
    require(end <= datetime.fromisoformat(run["created_at"]) <= datetime.fromisoformat(run["run_started_at"])
            <= datetime.fromisoformat(pack["generated_at_utc"]) <= datetime.fromisoformat(git("show", "-s", "--format=%cI", commit))
            <= datetime.fromisoformat(run["updated_at"]) <= now)
    return {"contract": "MASTER_MONDAY_RAW_READBACK_v1", "iso_year": year, "iso_week": week,
            "source_commit": commit, "source_checkout": checkout, "run_id": int(run_id), "attempt": 1,
            "artifacts": bindings}


def verify_existing_final(now: datetime, output_root: Path) -> dict[str, object]:
    """Consume a settled producer package without fetching or rewriting source."""
    start, end, final, mode = resolve_window(now, "final")
    week = start.isocalendar()
    folder = output_root / str(week.year) / f"W{week.week:02d}"
    package_path = folder / "WEEKLY_MARKET_CLOSE_PACKAGE.json"
    receipt_path = folder / "WEEKLY_MARKET_CLOSE_RECEIPT.json"
    pointer_path = output_root / "LATEST_WEEKLY_MARKET_CLOSE.json"
    try:
        package_bytes = package_path.read_bytes()
        package = json.loads(package_bytes)
        receipt = json.loads(receipt_path.read_bytes())
        pointer = json.loads(pointer_path.read_bytes())
        digest = hashlib.sha256(package_bytes).hexdigest()
        expected_hours = int((end - start).total_seconds() // 3600)
        def match(obj: object, contract: str) -> bool:
            return (
                isinstance(obj, dict)
                and obj.get("contract") == contract
                and obj.get("iso_year") == week.year
                and obj.get("iso_week") == week.week
                and obj.get("final") is True
                and obj.get("close_mode") == mode
                and obj.get("completeness") == "COMPLETE"
            )
        symbols = package.get("symbols", {})
        valid = (
            match(package, "WEEKLY_MARKET_CLOSE_PACKAGE_v3")
            and match(receipt, "WEEKLY_MARKET_CLOSE_RECEIPT_v3")
            and match(pointer, "WEEKLY_MARKET_CLOSE_POINTER_v3")
            and package.get("window_start_utc") == start.isoformat().replace("+00:00", "Z")
            and package.get("window_end_utc") == end.isoformat().replace("+00:00", "Z")
            and pointer.get("window_end_utc") == package.get("window_end_utc")
            and receipt.get("status") == pointer.get("status") == "PASS"
            and receipt.get("sha256") == pointer.get("sha256") == digest
            and receipt.get("generated_at_utc") == package.get("generated_at_utc")
            and set(receipt.get("symbols", [])) == set(SYMBOLS)
            and pointer.get("path") == str(package_path.relative_to(output_root.parent))
            and isinstance(symbols, dict)
            and set(symbols) == set(SYMBOLS)
            and all(
                isinstance(symbols[name], dict)
                and symbols[name].get("hour_count") == expected_hours
                and symbols[name].get("expected_hour_count") == expected_hours
                and symbols[name].get("completeness") == "PASS"
                for name in SYMBOLS
            )
        )
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        valid = False
    if not valid:
        raise SystemExit("EXISTING_FINAL_MARKET_CLOSE_INTEGRITY_FAIL_CLOSED")
    return {
        "status": "PASS",
        "mode": "REUSE_VERIFIED_FINAL_NO_SOURCE_MUTATION",
        "iso_year": week.year,
        "iso_week": week.week,
        "sha256": digest,
        "source_path": str(package_path),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-root", type=Path, required=True)
    parser.add_argument("--mode", choices=["preclose", "final"], required=True)
    parser.add_argument("--now-utc", help="Test-only ISO timestamp")
    parser.add_argument("--base-url", default=BINANCE_MARKET_DATA_BASE, help="Test override; production uses Binance market-data-only endpoint")
    parser.add_argument("--require-existing-final", action="store_true", help="Consumer mode: verify immutable FINAL package and receipt, never fetch or rewrite")
    args = parser.parse_args()

    now = datetime.fromisoformat(args.now_utc.replace("Z", "+00:00")) if args.now_utc else datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    now = now.astimezone(timezone.utc)
    validate_actions_week_binding(now, args.mode, event_name=os.getenv('GITHUB_EVENT_NAME', ''), event_path=os.getenv('GITHUB_EVENT_PATH', ''), run_attempt=os.getenv('GITHUB_RUN_ATTEMPT', ''), consumer=args.require_existing_final)
    if args.require_existing_final:
        if args.mode != "final":
            raise SystemExit("EXISTING_FINAL_REQUIRES_FINAL_MODE")
        print(json.dumps(verify_existing_final(now, args.output_root), sort_keys=True))
        return
    start, end, final, close_mode = resolve_window(now, args.mode)
    if final and now < end:
        raise SystemExit("FINAL_WINDOW_NOT_YET_CLOSED")

    package: dict[str, object] = {
        "contract": "WEEKLY_MARKET_CLOSE_PACKAGE_v3",
        "iso_year": start.isocalendar().year,
        "iso_week": start.isocalendar().week,
        "window_start_utc": start.isoformat().replace("+00:00", "Z"),
        "window_end_utc": end.isoformat().replace("+00:00", "Z"),
        "generated_at_utc": now.replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        "final": final,
        "close_mode": close_mode,
        "source": "BINANCE_MARKET_DATA_ONLY_1H_KLINES",
        "source_base_url": args.base_url,
        "symbols": {},
        "authority": "SHADOW_CALIBRATION_INPUT",
        "canonical_data_ping": False,
        "framework_state_change": False,
        "portfolio_action": False,
    }

    # FINAL is an immutable source issuance, not a mutable re-capture. A late
    # native cron or a queued metronome retry after an earlier successful FINAL
    # must NOT regenerate its generated_at_utc, hash or pointer. Pre-close is
    # deliberately a partial draft for the SAME completed ISO week and may be
    # replaced by the first real FINAL.
    if final:
        week = start.isocalendar()
        existing_path = (args.output_root / str(week.year) / f"W{week.week:02d}"
                         / "WEEKLY_MARKET_CLOSE_PACKAGE.json")
        if existing_path.exists():
            try:
                existing = json.loads(existing_path.read_bytes())
            except (OSError, ValueError, TypeError) as exc:
                raise SystemExit("FINAL_EXISTING_PACKAGE_UNREADABLE") from exc
            if not isinstance(existing, dict):
                raise SystemExit("FINAL_EXISTING_PACKAGE_NOT_OBJECT")
            if existing.get("final") is True:
                # This verifies exact package, receipt, pointer and 168 hourly
                # candles per symbol. Corruption FAILS CLOSED, never repair by
                # rewriting an already-issued source from later market data.
                print(json.dumps(verify_existing_final(now, args.output_root), sort_keys=True))
                return
            if not (existing.get("contract") == "WEEKLY_MARKET_CLOSE_PACKAGE_v3"
                    and existing.get("final") is False
                    and existing.get("close_mode") == "PRE_CLOSE_CURRENT_ISO_WEEK"
                    and existing.get("iso_year") == week.year
                    and existing.get("iso_week") == week.week):
                raise SystemExit("FINAL_EXISTING_PACKAGE_STATE_UNEXPECTED")

    expected_hours = int((end - start).total_seconds() // 3600)
    all_complete = True
    for symbol in SYMBOLS:
        rows = fetch_klines(symbol, int(start.timestamp() * 1000), int(end.timestamp() * 1000), args.base_url)
        rows = validated_closed_rows(rows, start, end, final=final, symbol=symbol)
        if not rows:
            raise SystemExit(f"empty_closed_klines:{symbol}")
        if final and len(rows) != expected_hours:
            all_complete = False
        by_day: dict[str, list[list[object]]] = {}
        for row in rows:
            day = datetime.fromtimestamp(int(row[0]) / 1000, tz=timezone.utc).date().isoformat()
            by_day.setdefault(day, []).append(row)
        daily = [summarize_day(by_day[d], d) for d in sorted(by_day)]
        completeness = "PASS" if len(rows) == expected_hours else "DEGRADED"
        package["symbols"][symbol] = {
            "weekly_open": float(rows[0][1]),
            "weekly_high": max(float(r[2]) for r in rows),
            "weekly_low": min(float(r[3]) for r in rows),
            "weekly_close": float(rows[-1][4]),
            "hour_count": len(rows),
            "expected_hour_count": expected_hours,
            "last_close_time_ms": int(rows[-1][6]),
            "daily_ranges": daily,
            "completeness": completeness,
        }

    package["completeness"] = "COMPLETE" if final and all_complete else ("PARTIAL" if not final else "DEGRADED")
    if final and package["completeness"] != "COMPLETE":
        raise SystemExit("FINAL_WEEK_INCOMPLETE")

    body = canonical(package)
    digest = hashlib.sha256(body).hexdigest()
    out = args.output_root / str(start.isocalendar().year) / f"W{start.isocalendar().week:02d}"
    out.mkdir(parents=True, exist_ok=True)
    package_path = out / "WEEKLY_MARKET_CLOSE_PACKAGE.json"
    package_path.write_bytes(body)
    receipt = {
        "contract": "WEEKLY_MARKET_CLOSE_RECEIPT_v3",
        "sha256": digest,
        "generated_at_utc": package["generated_at_utc"],
        "iso_year": package["iso_year"],
        "iso_week": package["iso_week"],
        "final": final,
        "close_mode": close_mode,
        "completeness": package["completeness"],
        "source_base_url": args.base_url,
        "symbols": SYMBOLS,
        "status": "PASS",
        "handoff_targets": ["CYCLE_NAVIGATOR", "RAW_WEEKLY_CALIBRATION", "MASTER_MONDAY", "FORECAST_LEDGER", "SPECIALIST_REVIEW"],
    }
    (out / "WEEKLY_MARKET_CLOSE_RECEIPT.json").write_bytes(canonical(receipt))
    pointer = {
        "contract": "WEEKLY_MARKET_CLOSE_POINTER_v3",
        "path": str(package_path.relative_to(args.output_root.parent)),
        "sha256": digest,
        "status": "PASS",
        "iso_year": package["iso_year"],
        "iso_week": package["iso_week"],
        "window_end_utc": package["window_end_utc"],
        "final": final,
        "close_mode": close_mode,
        "completeness": package["completeness"],
        "source_base_url": args.base_url,
    }
    (args.output_root / "LATEST_WEEKLY_MARKET_CLOSE.json").write_bytes(canonical(pointer))
    print(json.dumps(receipt, sort_keys=True))


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import stat
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

UTC = timezone.utc
OWNER_CONTRACT = "FORECAST_SETTLEMENT_PRICE_OWNER_v1"
EVIDENCE_CONTRACT = "FORECAST_SETTLEMENT_EVIDENCE_v1"
SETTLEMENT_CONTRACT = "FORECAST_SETTLEMENT_EXACT_TARGET_TIME_v1"
RAW_CONTRACT = "FORECAST_SETTLEMENT_RAW_RECEIPT_v1"

BINANCE_BASE = "https://data-api.binance.vision/api/v3/klines"
OKX_BASE = "https://www.okx.com/api/v5/market/history-mark-price-candles"

AUTHORITY = {
    "portfolio_action": False,
    "framework_state_change": False,
    "model_weight_change": False,
    "canonical_promotion": False,
    "scientific_skill_authority": False,
}

SUPPORTED = {
    "spot.BTCUSDT.close": {"kind": "BINANCE_SPOT_1M", "symbol": "BTCUSDT", "output_path": "spot.BTCUSDT.close"},
    "spot.ETHUSDT.close": {"kind": "BINANCE_SPOT_1M", "symbol": "ETHUSDT", "output_path": "spot.ETHUSDT.close"},
    "spot.ETHBTC.close": {"kind": "BINANCE_SPOT_1M", "symbol": "ETHBTC", "output_path": "spot.ETHBTC.close"},
    "derivatives.BTC-USDT-SWAP.mark_price.mark_price": {"kind": "OKX_MARK_1M", "inst_id": "BTC-USDT-SWAP", "output_path": "derivatives.BTC-USDT-SWAP.mark_price.mark_price"},
    "derivatives.ETH-USDT-SWAP.mark_price.mark_price": {"kind": "OKX_MARK_1M", "inst_id": "ETH-USDT-SWAP", "output_path": "derivatives.ETH-USDT-SWAP.mark_price.mark_price"},
}


class SettlementSourceError(RuntimeError):
    pass


def canon(value: Any) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode()


def digest(value: Any) -> str:
    return hashlib.sha256(canon(value)).hexdigest()


def digest_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def parse_dt(value: str) -> datetime:
    dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def iso(dt: datetime) -> str:
    return dt.astimezone(UTC).isoformat().replace("+00:00", "Z")


def unix_ms(dt: datetime) -> int:
    return int(dt.timestamp() * 1000)


def normalize_metric_path(path: str) -> str:
    prefix = "market_metrics."
    return path[len(prefix):] if path.startswith(prefix) else path


def last_closed_minute_open(target: datetime) -> datetime:
    # A 1m candle opened at T is only eligible once the full [T,T+1m) interval
    # is complete. This is therefore the largest minute boundary with T+1m <= target.
    target = target.astimezone(UTC)
    floored = target.replace(second=0, microsecond=0)
    return floored - timedelta(minutes=1)


def set_path(root: dict[str, Any], path: str, value: float) -> None:
    node = root
    parts = path.split(".")
    for part in parts[:-1]:
        node = node.setdefault(part, {})
    node[parts[-1]] = value


def fetch_bytes(url: str, timeout: float = 20.0) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "Investering-Forecast-Settlement/1.0", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            payload = response.read()
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", "replace")
        raise SettlementSourceError(f"HTTP_{exc.code}:{body[:200]}") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise SettlementSourceError(f"NETWORK_ERROR:{exc}") from exc
    if not payload:
        raise SettlementSourceError("EMPTY_RESPONSE")
    return payload


def binance_request(symbol: str, target: datetime) -> tuple[str, datetime]:
    open_dt = last_closed_minute_open(target)
    start = unix_ms(open_dt)
    params = {"symbol": symbol, "interval": "1m", "startTime": start, "endTime": start + 59_999, "limit": 1}
    return BINANCE_BASE + "?" + urllib.parse.urlencode(params), open_dt


def okx_request(inst_id: str, target: datetime) -> tuple[str, datetime]:
    open_dt = last_closed_minute_open(target)
    # OKX `after` returns records earlier than the supplied timestamp. Request
    # just after the target open so the desired completed bar is in the page.
    params = {"instId": inst_id, "bar": "1m", "after": unix_ms(target), "limit": 100}
    return OKX_BASE + "?" + urllib.parse.urlencode(params), open_dt


def parse_binance(payload: bytes, symbol: str, target: datetime, expected_open: datetime) -> dict[str, Any]:
    try:
        rows = json.loads(payload)
    except Exception as exc:
        raise SettlementSourceError("BINANCE_INVALID_JSON") from exc
    if not isinstance(rows, list) or len(rows) != 1 or not isinstance(rows[0], list) or len(rows[0]) < 7:
        raise SettlementSourceError("BINANCE_SCHEMA_DRIFT")
    row = rows[0]
    try:
        open_ms, close_ms = int(row[0]), int(row[6])
        close = float(row[4])
    except (TypeError, ValueError, OverflowError) as exc:
        raise SettlementSourceError("BINANCE_NUMERIC_PARSE") from exc
    if not math.isfinite(close) or close <= 0:
        raise SettlementSourceError("BINANCE_INVALID_CLOSE")
    if open_ms != unix_ms(expected_open):
        raise SettlementSourceError("BINANCE_WRONG_CANDLE")
    if close_ms > unix_ms(target):
        raise SettlementSourceError("BINANCE_CANDLE_NOT_CLOSED_BY_TARGET")
    return {
        "source": "BINANCE_SPOT_MARKET_DATA_ONLY_KLINES",
        "instrument": symbol,
        "candle_open_utc": iso(datetime.fromtimestamp(open_ms / 1000, tz=UTC)),
        "candle_close_utc": iso(datetime.fromtimestamp(close_ms / 1000, tz=UTC)),
        "close": close,
        "confirmed": True,
    }


def parse_okx(payload: bytes, inst_id: str, target: datetime, expected_open: datetime) -> dict[str, Any]:
    try:
        doc = json.loads(payload)
    except Exception as exc:
        raise SettlementSourceError("OKX_INVALID_JSON") from exc
    if not isinstance(doc, dict) or str(doc.get("code")) != "0" or not isinstance(doc.get("data"), list):
        raise SettlementSourceError("OKX_SCHEMA_OR_SOURCE_ERROR")
    desired_ms = unix_ms(expected_open)
    selected = None
    for row in doc["data"]:
        if not isinstance(row, list) or len(row) < 6:
            continue
        try:
            if int(row[0]) == desired_ms:
                selected = row
                break
        except (TypeError, ValueError):
            continue
    if selected is None:
        raise SettlementSourceError("OKX_EXPECTED_CANDLE_MISSING")
    try:
        close = float(selected[4])
        confirm = str(selected[-1])
    except (TypeError, ValueError, IndexError) as exc:
        raise SettlementSourceError("OKX_NUMERIC_PARSE") from exc
    if confirm != "1":
        raise SettlementSourceError("OKX_CANDLE_UNCONFIRMED")
    if not math.isfinite(close) or close <= 0:
        raise SettlementSourceError("OKX_INVALID_CLOSE")
    close_dt = expected_open + timedelta(minutes=1)
    if close_dt > target:
        raise SettlementSourceError("OKX_CANDLE_NOT_CLOSED_BY_TARGET")
    return {
        "source": "OKX_MARK_PRICE_CANDLES_HISTORY",
        "instrument": inst_id,
        "candle_open_utc": iso(expected_open),
        "candle_close_utc": iso(close_dt),
        "close": close,
        "confirmed": True,
    }


def load_fixture(fixture_dir: Path, kind: str, identity: str) -> bytes:
    name = f"{kind}__{identity}.json"
    path = fixture_dir / name
    if not path.is_file():
        raise SettlementSourceError(f"FIXTURE_MISSING:{name}")
    return path.read_bytes()


class ResponseClock:
    """One local clock per live batch. No source-publication or custody claim."""

    def __init__(self, cutoff: datetime, sample=None):
        self.cutoff = self.last = cutoff
        self.sample = sample or (lambda: datetime.now(UTC))

    def fetch(self, url: str) -> bytes:
        payload = fetch_bytes(url)
        completed = self.sample()
        if (not isinstance(completed, datetime) or completed.utcoffset() is None
                or completed < self.last):
            raise SettlementSourceError("RESPONSE_CLOCK_UNKNOWN_OR_REVERSED")
        self.last = completed.astimezone(UTC)
        return payload


def source_observation(spec: dict[str, Any], target: datetime, fixture_dir: Path | None,
                       *, response_clock: ResponseClock | None = None) -> tuple[bytes, str, dict[str, Any]]:
    fetch = response_clock.fetch if response_clock is not None else fetch_bytes
    if spec["kind"] == "BINANCE_SPOT_1M":
        url, expected_open = binance_request(spec["symbol"], target)
        payload = load_fixture(fixture_dir, spec["kind"], spec["symbol"]) if fixture_dir else fetch(url)
        return payload, url, parse_binance(payload, spec["symbol"], target, expected_open)
    url, expected_open = okx_request(spec["inst_id"], target)
    payload = load_fixture(fixture_dir, spec["kind"], spec["inst_id"]) if fixture_dir else fetch(url)
    return payload, url, parse_okx(payload, spec["inst_id"], target, expected_open)


def validate_forecast(forecast: dict[str, Any]) -> tuple[str, dict[str, Any], datetime]:
    if forecast.get("contract") != "FROZEN_FORECAST_v1":
        raise ValueError("NOT_FROZEN_FORECAST")
    if forecast.get("settlement_contract_version") != SETTLEMENT_CONTRACT:
        raise ValueError("FORECAST_NOT_EXACT_SETTLEMENT_ENABLED")
    metric_path = str(forecast.get("metric_path") or "")
    normalized = normalize_metric_path(metric_path)
    if normalized not in SUPPORTED:
        raise ValueError(f"UNSUPPORTED_SETTLEMENT_METRIC:{metric_path}")
    target = parse_dt(str(forecast["outcome_due_utc"]))
    return normalized, SUPPORTED[normalized], target


def build_evidence(
    forecast: dict[str, Any], normalized_path: str, spec: dict[str, Any], target: datetime,
    raw_path: Path, raw_payload: bytes, source_url: str, obs: dict[str, Any], retrieved_at: datetime,
    *, batch_cutoff: datetime | None = None,
) -> dict[str, Any]:
    market_metrics: dict[str, Any] = {}
    set_path(market_metrics, spec["output_path"], float(obs["close"]))
    source_close = parse_dt(obs["candle_close_utc"])
    source_offset = (source_close - target).total_seconds()
    if source_offset > 0 or source_offset < -60.001:
        raise SettlementSourceError("SOURCE_CANDLE_OUTSIDE_LAST_CLOSED_MINUTE_WINDOW")
    evidence = {
        "contract": EVIDENCE_CONTRACT,
        "owner_contract": OWNER_CONTRACT,
        "forecast_id": forecast["forecast_id"],
        "forecast_sha256": digest(forecast),
        "settlement_contract_version": SETTLEMENT_CONTRACT,
        "metric_path": forecast["metric_path"],
        "normalized_metric_path": normalized_path,
        "settlement_target_utc": iso(target),
        "captured_at_utc": iso(target),
        "captured_at_semantics": "ADJUDICATION_TARGET_TIME_NOT_SOURCE_OBSERVATION",
        "source_candle_open_utc": obs["candle_open_utc"],
        "source_candle_close_utc": obs["candle_close_utc"],
        "source_candle_offset_seconds": round(source_offset, 6),
        "source_candle_confirmed": bool(obs["confirmed"]),
        "source_retrieved_at_utc": iso(retrieved_at),
        "source_publication_lag_seconds": round((retrieved_at - target).total_seconds(), 6),
        "source_id": obs["source"],
        "source_instrument": obs["instrument"],
        "source_request_url": source_url,
        "source_raw_path": raw_path.as_posix(),
        "source_raw_sha256": digest_bytes(raw_payload),
        "source_raw_bytes": len(raw_payload),
        "market_metrics": market_metrics,
        "authority": AUTHORITY,
    }
    if batch_cutoff is not None:
        if not target <= batch_cutoff <= retrieved_at:
            raise SettlementSourceError("RESPONSE_CLOCK_OUT_OF_ORDER")
        # A local receipt cannot establish when the provider published the bar.
        evidence["source_publication_lag_seconds"] = None
        evidence["local_response_v1"] = {
            "batch_cutoff_utc": iso(batch_cutoff),
            "target_to_receipt_seconds": round((retrieved_at - target).total_seconds(), 6),
            "independent_receipt_utc": None,
        }
    evidence["evidence_sha256"] = digest(evidence)
    return evidence


def run_one(forecast_path: Path, output_root: Path, raw_root: Path, now: datetime, fixture_dir: Path | None,
            *, response_clock: ResponseClock | None = None) -> str:
    forecast = json.loads(forecast_path.read_text())
    normalized, spec, target = validate_forecast(forecast)
    if target > now:
        return "PENDING_FUTURE_DUE"
    evidence_path = output_root / f"{forecast['forecast_id']}.json"
    if evidence_path.exists():
        existing = json.loads(evidence_path.read_text())
        if existing.get("forecast_sha256") != digest(forecast) or existing.get("contract") != EVIDENCE_CONTRACT:
            raise RuntimeError(f"EVIDENCE_COLLISION:{forecast['forecast_id']}")
        return "DUPLICATE_NOOP"
    # Only the live CLI supplies a shared clock. The historical replay owner calls
    # run_one directly and must retain the original as-of semantics.
    clock = response_clock if fixture_dir is None else None
    if clock is not None and clock.cutoff != now:
        raise SettlementSourceError("RESPONSE_CLOCK_CUTOFF_MISMATCH")
    payload, url, obs = source_observation(spec, target, fixture_dir, response_clock=clock)
    raw_dir = raw_root / forecast["forecast_id"]
    raw_path = raw_dir / "source.json"
    raw_dir.mkdir(parents=True, exist_ok=True)
    if raw_path.exists() and digest_bytes(raw_path.read_bytes()) != digest_bytes(payload):
        raise RuntimeError(f"RAW_COLLISION:{forecast['forecast_id']}")
    evidence = build_evidence(forecast, normalized, spec, target, raw_path, payload, url, obs,
                              clock.last if clock else now, batch_cutoff=now if clock else None)
    if not raw_path.exists():
        raw_path.write_bytes(payload)
    evidence_path.parent.mkdir(parents=True, exist_ok=True)
    evidence_path.write_bytes(canon(evidence))
    return "CREATED"



# ORACLE is a separate target-bound extension of this owner, never a
# FROZEN_FORECAST_v1 or a scientific cohort. Existing CLI remains unchanged.
ORACLE_EVIDENCE_CONTRACT = "FORECAST_SETTLEMENT_ORACLE_EVIDENCE_v1"
ORACLE_SETTLEMENT_CONTRACT = "FORECAST_SETTLEMENT_ORACLE_EXACT_TARGET_TIME_v1"
_ORACLE_LEGS = {"BTC": ("BTCUSDT",), "ETH": ("ETHUSDT",), "ETHBTC": ("BTCUSDT", "ETHUSDT")}
_ORACLE_QUOTES = {"BTC": "USDT", "ETH": "USDT", "ETHBTC": "ETHUSDT/BTCUSDT"}
_ORACLE_BINDING_KEYS = frozenset((
    "receipt_id", "week", "pages_run_id", "site_checkout_sha",
    "machine_issue_number", "public_issue_number", "freeze_sha256",
    "manifest_sha256", "package_sha256", "issued_at_utc",
    "first_verified_at_utc", "target_key", "target_at_utc",
    "asset", "quote", "forecast_sha256",
))
_ORACLE_EVIDENCE_ROOT = Path("research/framework_memory/settlement_evidence/oracle")
_ORACLE_RAW_ROOT = Path("research/framework_memory/settlement_raw/oracle")


def _oracle_utc(value: Any) -> datetime:
    if not isinstance(value, str) or not re.fullmatch(
        r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?Z", value
    ):
        raise ValueError("ORACLE_OWNER_EXACT_UTC_REQUIRED")
    return parse_dt(value)


def _oracle_hex(value: Any, length: int = 64) -> bool:
    return isinstance(value, str) and len(value) == length and re.fullmatch("[0-9a-f]+", value) is not None


def _oracle_validate_binding(binding: dict, as_of: datetime) -> tuple[datetime, tuple[str, ...]]:
    if not isinstance(binding, dict) or set(binding) != _ORACLE_BINDING_KEYS:
        raise ValueError("ORACLE_OWNER_BINDING_SCHEMA_INVALID")
    for field in ("receipt_id", "pages_run_id", "machine_issue_number", "public_issue_number"):
        if type(binding[field]) is not int or binding[field] <= 0:
            raise ValueError("ORACLE_OWNER_BINDING_ID_INVALID")
    for field in ("freeze_sha256", "manifest_sha256", "package_sha256", "forecast_sha256"):
        if not _oracle_hex(binding[field]):
            raise ValueError("ORACLE_OWNER_BINDING_HASH_INVALID")
    if not _oracle_hex(binding["site_checkout_sha"], 40):
        raise ValueError("ORACLE_OWNER_CHECKOUT_INVALID")
    asset = binding["asset"]
    if asset not in _ORACLE_LEGS or binding["quote"] != _ORACLE_QUOTES[asset]:
        raise ValueError("ORACLE_OWNER_QUOTE_INVALID")
    match = re.fullmatch(
        r"CN([1-9][0-9]*)-([0-9a-f]{64})-(BTC|ETH|ETHBTC)-(14|21|28|30)d", binding["target_key"]
    )
    if not match or (int(match[1]), match[2], match[3]) != (
        binding["machine_issue_number"], binding["freeze_sha256"], asset
    ):
        raise ValueError("ORACLE_OWNER_TARGET_KEY_INVALID")
    issued = _oracle_utc(binding["issued_at_utc"])
    verified = _oracle_utc(binding["first_verified_at_utc"])
    target = _oracle_utc(binding["target_at_utc"])
    year, week, day = issued.isocalendar()
    origin = issued.replace(minute=0, second=0, microsecond=0)
    if issued != origin:
        origin += timedelta(hours=1)
    if (day != 1 or issued.microsecond or binding["week"] != f"{year}-W{week:02d}"
            or not issued <= verified <= issued + timedelta(hours=36)
            or verified >= target or target != origin + timedelta(days=int(match[4]))
            or not isinstance(as_of, datetime) or as_of.utcoffset() is None):
        raise ValueError("ORACLE_OWNER_BINDING_CLOCK_INVALID")
    return target, _ORACLE_LEGS[asset]


def _oracle_strict_object(raw: bytes) -> dict:
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("ORACLE_OWNER_DUPLICATE_JSON_KEY")
            result[key] = value
        return result

    def reject_constant(_):
        raise ValueError("ORACLE_OWNER_NONFINITE_JSON")

    result = json.loads(raw, object_pairs_hook=unique, parse_constant=reject_constant)
    if not isinstance(result, dict):
        raise ValueError("ORACLE_OWNER_EVIDENCE_OBJECT_REQUIRED")
    return result


def _oracle_pinned_bytes(repo: Path, relative: Path, expected: str, limit: int) -> bytes:
    # Fixed paths, no traversal or symlinked ancestor; descriptors bind the
    # actual file read. The digest is independently supplied, not self-pinned.
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    fd = os.open(repo.resolve(), flags)
    try:
        for part in relative.parts[:-1]:
            if part in ("", ".", ".."):
                raise ValueError("ORACLE_OWNER_PATH_INVALID")
            child = os.open(part, flags, dir_fd=fd)
            os.close(fd)
            fd = child
        with os.fdopen(os.open(relative.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                               dir_fd=fd), "rb") as stream:
            info = os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_size > limit:
                raise ValueError("ORACLE_OWNER_FILE_INVALID")
            raw = stream.read(limit + 1)
        if not raw or len(raw) > limit or digest_bytes(raw) != expected:
            raise ValueError("ORACLE_OWNER_CUSTODY_HASH_MISMATCH")
        return raw
    finally:
        os.close(fd)


def read_verified_oracle_settlement(repo: Path, binding: dict, *, as_of: datetime,
                                    authenticated_custody=None):
    """Read an original-owner, independently pinned, exact target receipt.

    The ordinary consumer supplies only repo/binding/as_of. It therefore
    cannot authorize itself: without the original owner's independently
    authenticated custody reader, return None without opening evidence files.
    The explicit dependency is reserved for that trusted original-owner
    integration (and offline tests), never JSON, env flags or local filenames.
    A custody reader must verify original #722 issuer/source admission and
    immutable custody in the existing protected plane, and return pins for
    THIS binding; this function validates their shape and exact bytes, not
    the identity of a caller-supplied Python callable. No price request, new
    registry, legacy forecast admission, file mutation or authority elevation.
    """
    target, instruments = _oracle_validate_binding(binding, as_of)
    if as_of < target or authenticated_custody is None:
        return None
    pins = authenticated_custody(repo, dict(binding), as_of=as_of)
    if pins is None:
        return None
    if (not isinstance(pins, dict) or set(pins) != {
            "binding_sha256", "admission", "evidence_bytes_sha256", "raw_sha256"}
            or pins["binding_sha256"] != digest(binding)
            or not _oracle_hex(pins["evidence_bytes_sha256"])
            or not isinstance(pins["raw_sha256"], dict)
            or set(pins["raw_sha256"]) != set(instruments)
            or any(not _oracle_hex(v) for v in pins["raw_sha256"].values())):
        raise ValueError("ORACLE_OWNER_CUSTODY_BINDING_INVALID")
    admission = pins["admission"]
    if (not isinstance(admission, dict) or set(admission) != {"receipt_id", "receipt_sha256"}
            or type(admission["receipt_id"]) is not int or admission["receipt_id"] <= 0
            or not _oracle_hex(admission["receipt_sha256"])):
        raise ValueError("ORACLE_OWNER_ADMISSION_INVALID")

    key = binding["target_key"]
    raw_receipt = _oracle_pinned_bytes(
        repo, _ORACLE_EVIDENCE_ROOT / (key + ".json"), pins["evidence_bytes_sha256"], 262144
    )
    receipt = _oracle_strict_object(raw_receipt)
    if (set(receipt) != {"contract", "owner_contract", "settlement_contract_version",
                         "oracle_binding", "admission", "legs", "authority", "evidence_sha256"}
            or receipt["contract"] != ORACLE_EVIDENCE_CONTRACT
            or receipt["owner_contract"] != OWNER_CONTRACT
            or receipt["settlement_contract_version"] != ORACLE_SETTLEMENT_CONTRACT
            or digest(receipt["oracle_binding"]) != digest(binding)
            or digest(receipt["admission"]) != digest(admission)
            or receipt["authority"] != AUTHORITY
            or any(value is not False for value in receipt["authority"].values())
            or receipt["evidence_sha256"] != digest({k: v for k, v in receipt.items() if k != "evidence_sha256"})
            or not isinstance(receipt["legs"], dict)
            or set(receipt["legs"]) != set(instruments)):
        raise ValueError("ORACLE_OWNER_RECEIPT_INVALID")
    raw_legs = {}
    for symbol in instruments:
        leg = receipt["legs"][symbol]
        if (not isinstance(leg, dict) or set(leg) != {
                "source_id", "source_instrument", "source_candle_open_utc",
                "source_candle_close_utc", "source_candle_confirmed", "source_request_url",
                "source_raw_sha256", "source_raw_bytes", "source_retrieved_at_utc"}
                or leg["source_raw_sha256"] != pins["raw_sha256"][symbol]
                or type(leg["source_raw_bytes"]) is not int
                or not 0 < leg["source_raw_bytes"] <= 100000):
            raise ValueError("ORACLE_OWNER_LEG_BINDING_INVALID")
        raw = _oracle_pinned_bytes(
            repo, _ORACLE_RAW_ROOT / key / (symbol + ".json"), pins["raw_sha256"][symbol], 100000
        )
        expected_url, opened = binance_request(symbol, target)
        obs = parse_binance(raw, symbol, target, opened)
        closed = target - timedelta(milliseconds=1)
        if (len(raw) != leg["source_raw_bytes"]
                or opened != target - timedelta(minutes=1)
                or _oracle_utc(obs["candle_open_utc"]) != opened
                or _oracle_utc(obs["candle_close_utc"]) != closed
                or obs["confirmed"] is not True
                or leg["source_id"] != obs["source"]
                or leg["source_instrument"] != symbol
                or leg["source_candle_confirmed"] is not True
                or leg["source_request_url"] != expected_url
                or _oracle_utc(leg["source_candle_open_utc"]) != opened
                or _oracle_utc(leg["source_candle_close_utc"]) != closed
                or not target <= _oracle_utc(leg["source_retrieved_at_utc"]) <= as_of):
            raise ValueError("ORACLE_OWNER_EXACT_CANDLE_INVALID")
        raw_legs[symbol] = raw
    return receipt, raw_legs


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--forecast-root", type=Path, required=True)
    ap.add_argument("--output-root", type=Path, required=True)
    ap.add_argument("--raw-root", type=Path, required=True)
    ap.add_argument("--fixture-dir", type=Path)
    ap.add_argument("--now-utc")
    args = ap.parse_args()
    now = parse_dt(args.now_utc) if args.now_utc else datetime.now(UTC)
    response_clock = ResponseClock(now)
    counts: dict[str, int] = {}
    errors: list[dict[str, str]] = []
    for path in sorted(args.forecast_root.rglob("*.json")) if args.forecast_root.exists() else []:
        try:
            forecast = json.loads(path.read_text())
            if forecast.get("contract") != "FROZEN_FORECAST_v1" or forecast.get("settlement_contract_version") != SETTLEMENT_CONTRACT:
                continue
            status = run_one(path, args.output_root, args.raw_root, now, args.fixture_dir, response_clock=response_clock)
            counts[status] = counts.get(status, 0) + 1
        except Exception as exc:
            errors.append({"path": str(path), "error": str(exc)})
    result = {"contract": RAW_CONTRACT, "owner_contract": OWNER_CONTRACT, "counts": counts, "errors": errors, "authority": AUTHORITY}
    print(json.dumps(result, sort_keys=True))
    if errors:
        raise SystemExit(2)


if __name__ == "__main__":
    main()

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

USER_AGENT = "Investering-Framework-CFGI-Owner/1.1"


def canonical(value: object) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode()


def parse_int_header(headers: object, name: str) -> int | None:
    try:
        value = headers.get(name)  # type: ignore[attr-defined]
        return int(value) if value is not None else None
    except (TypeError, ValueError, AttributeError):
        return None


def strict_response_shape(raw: bytes) -> bool:
    """Observe ambiguous JSON separately without changing the existing retry/parser path."""
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("duplicate_key")
            result[key] = value
        return result

    def finite(value):
        number = float(value)
        if not math.isfinite(number):
            raise ValueError("nonfinite")
        return number

    def invalid(_):
        raise ValueError("nonfinite")

    try:
        json.loads(raw, object_pairs_hook=unique, parse_float=finite, parse_constant=invalid)
        return True
    except (ValueError, UnicodeError, TypeError, OverflowError, RecursionError):
        return False


def timeout_failure(stage: str, attempt: int) -> str:
    """Sanitized failure event, not an owner snapshot or a billing receipt."""
    return json.dumps({
        "contract": "CFGI_OWNER_TIMEOUT_DIAGNOSTIC_v1",
        "authority": "DIAGNOSTIC_ONLY",
        "status": "FAIL",
        "reason": "READ_TIMEOUT" if stage == "RESPONSE_READ" else "TIMEOUT",
        "failure_stage": stage,
        "attempt_count": attempt,
        "attempt_count_scope": "LOCAL_URLOPEN_INVOCATIONS",
        "billing": {"status": "UNKNOWN", "credits_used": None, "credits_remaining": None},
        "scientific_admission": False,
    }, sort_keys=True, separators=(",", ":"))


def read_with_empty_retries(req: urllib.request.Request, *, response_receipt: dict | None = None) -> tuple[dict, int | None, int | None, int, list[dict]]:
    """Up to two 30s retries only for truly empty successful responses.

    Malformed, quota-blocked and HTTP-error outcomes are not silently retried.
    Each attempted response's provider credit headers are kept independently.
    """
    observed_headers: list[dict] = []
    for attempt in range(1, 4):
        requested_at_utc = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        failure_stage = "OPEN_OR_REDIRECT"
        try:
            with urllib.request.urlopen(req, timeout=60) as response:
                failure_stage = "RESPONSE_READ"
                raw = response.read()
                failure_stage = "RESPONSE_METADATA_OR_CLOSE"
                received_at_utc = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
                used = parse_int_header(response.headers, "X-Credits-Used")
                remaining = parse_int_header(response.headers, "X-Credits-Remaining")
        except TimeoutError:
            raise SystemExit(timeout_failure(failure_stage, attempt)) from None
        except urllib.error.HTTPError:
            raise
        except urllib.error.URLError as exc:
            if isinstance(exc.reason, TimeoutError):
                raise SystemExit(timeout_failure(failure_stage, attempt)) from None
            raise
        observed_headers.append({"attempt": attempt, "credits_used_header": used, "credits_remaining_header": remaining})
        if raw:
            payload = json.loads(raw)  # malformed payload is schema failure, never retry
            if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
                raise SystemExit("CFGI_SCHEMA_DRIFT")
            if payload["data"]:
                if response_receipt is not None:
                    response_receipt.update({"raw_response_sha256": hashlib.sha256(raw).hexdigest(),
                                             "request_started_at_utc": requested_at_utc,
                                             "response_received_at_utc": received_at_utc,
                                             "strict_response_shape": strict_response_shape(raw)})
                return payload, used, remaining, attempt, observed_headers
        if attempt < 3:
            time.sleep(30)
    raise SystemExit("cfgi_empty_after_2_retries")


def source_metadata(payload: dict, receipt: dict, symbols: list[str], timeframe: str, limit: int) -> dict:
    """Value-free source observation; not a scientific admission or health override."""
    meta = payload.get("meta")
    meta = meta if type(meta) is dict else {}
    tf = meta.get("timeframe")
    rows = meta.get("rows")
    provider_symbols = meta.get("symbols")
    tf = tf if tf in ("15m", "1h", "4h", "1d") else None
    rows = rows if type(rows) is int and rows >= 0 else None
    provider_symbols = provider_symbols if type(provider_symbols) is int and provider_symbols >= 0 else None
    actual = payload["data"]
    observed_symbols = [r.get("symbol") for r in actual if type(r) is dict]
    symbol_match = (len(observed_symbols) == len(actual)
                    and all(type(v) is str and v in symbols for v in observed_symbols)
                    and all(observed_symbols.count(v) == limit for v in symbols))
    timeframe_match = None if tf is None else tf == timeframe
    row_count_match = None if rows is None else rows == len(actual)
    symbol_count_match = None if provider_symbols is None else provider_symbols == len(symbols)
    if receipt["strict_response_shape"] is not True:
        tf = None
        timeframe_match = row_count_match = symbol_count_match = symbol_match = None
    flags = (timeframe_match, row_count_match, symbol_count_match, symbol_match)
    status = ("CONFLICTED" if False in flags else "UNKNOWN" if None in flags
              else "MATCHED_REQUEST_METADATA")
    return {"contract": "CFGI_RESPONSE_SOURCE_METADATA_v1", "authority": "OBSERVATION_ONLY",
            "raw_response_sha256": receipt["raw_response_sha256"],
            "request_started_at_utc": receipt["request_started_at_utc"],
            "response_received_at_utc": receipt["response_received_at_utc"],
            "provider_timeframe": tf, "timeframe_matches": timeframe_match,
            "provider_row_count_matches": row_count_match,
            "provider_symbol_count_matches": symbol_count_match,
            "symbol_coverage_matches": symbol_match,
            "status": status, "scientific_admission": False}

def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--symbols", default="MARKET,BTC,ETH")
    parser.add_argument("--timeframe", default="4h")
    parser.add_argument("--fields", default="score")
    parser.add_argument("--limit", type=int, default=1)
    args = parser.parse_args()
    key = os.environ.get("CFGI_API_KEY")
    if not key:
        raise SystemExit("CFGI_API_KEY_missing")
    query = urllib.parse.urlencode({
        "api_key": key,
        "symbols": args.symbols,
        "timeframe": args.timeframe,
        "fields": args.fields,
        "limit": args.limit,
    })
    url = "https://cfgi.io/api/v3/scores?" + query
    req = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": USER_AGENT})
    response_receipt: dict = {}
    try:
        payload, credits_used, credits_remaining, attempts, credit_headers = read_with_empty_retries(req, response_receipt=response_receipt)
    except urllib.error.HTTPError as exc:
        # Do not expose a provider error body or URL that may echo the API key.
        raise SystemExit(f"CFGI_HTTP_{exc.code}") from None
    response_metadata = source_metadata(payload, response_receipt, args.symbols.split(","), args.timeframe, args.limit)
    rows = payload["data"]
    for row in rows:
        row["owner_status"] = "STALE" if row.get("stale") is True else "PASS"
    now = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    billing = {
        "credits_used": credits_used,
        "credits_remaining": credits_remaining,
        "expected_credits": len(args.symbols.split(",")) * len(args.fields.split(",")) * args.limit,
        "attempt_count": attempts,
        "provider_credit_header_observations": credit_headers,
        "max_requested_field_units": attempts * len(args.symbols.split(",")) * len(args.fields.split(",")) * args.limit,
    }
    packet = {
        "contract": "CFGI_OWNER_SNAPSHOT_v3",
        "source": "CFGI_V3",
        "retrieved_at_utc": now,
        "symbols": args.symbols.split(","),
        "timeframe": args.timeframe,
        "fields": args.fields.split(","),
        "limit": args.limit,
        "billing": billing,
        "source_metadata": response_metadata,
        "rows": rows,
        "authority": "SHADOW_OBSERVATION_ONLY",
        "canonical_data_ping": False,
        "framework_state_change": False,
        "portfolio_action": False,
    }
    args.output_dir.mkdir(parents=True, exist_ok=True)
    body = canonical(packet)
    (args.output_dir / "owner_snapshot.json").write_bytes(body)
    receipt = {
        "contract": "CFGI_OWNER_RECEIPT_v3",
        "retrieved_at_utc": now,
        "sha256": hashlib.sha256(body).hexdigest(),
        "row_count": len(rows),
        "timeframe": args.timeframe,
        "fields": args.fields.split(","),
        "billing": billing,
        "source_metadata": response_metadata,
        "status": "PASS" if all(r.get("owner_status") == "PASS" for r in rows) else "DEGRADED",
    }
    (args.output_dir / "receipt.json").write_bytes(canonical(receipt))
    print(json.dumps(receipt, sort_keys=True))


if __name__ == "__main__":
    main()

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import urllib.request
from datetime import date, datetime, timezone
from html import unescape
from pathlib import Path
from typing import Any

URLS = {
    "BTC": "https://farside.co.uk/bitcoin-etf-flow-all-data/",
    "ETH": "https://farside.co.uk/ethereum-etf-flow-all-data/",
}

CANONICAL_FUND_HEADERS = {
    "BTC": ["IBIT", "FBTC", "BITB", "ARKB", "BTCO", "EZBC", "BRRR", "HODL", "BTCW", "MSBT", "GBTC", "BTC"],
    "ETH": ["ETHA", "ETHB", "FETH", "ETHW", "TETH", "ETHV", "QETH", "EZET", "ETHE", "ETH"],
}

# Explicitly registered source schemas. Width alone is never authority: a same-width
# rename/reorder must fail closed because totals can still reconcile under a wrong
# ticker binding.
FUND_SCHEMA_REGISTRY = {
    "BTC": [
        {"schema_id": "FARSIDE_BTC_v1_12F", "tickers": CANONICAL_FUND_HEADERS["BTC"]},
        {
            # Source table now labels the same fund TBIT (formerly ARKB).
            # Preserve the previous registered source schema for old receipts.
            "schema_id": "FARSIDE_BTC_v2_12F_TBIT",
            "tickers": CANONICAL_FUND_HEADERS["BTC"][:3] + ["TBIT"] + CANONICAL_FUND_HEADERS["BTC"][4:],
        },
    ],
    "ETH": [
        {"schema_id": "FARSIDE_ETH_v1_10F", "tickers": CANONICAL_FUND_HEADERS["ETH"]},
        {
            "schema_id": "FARSIDE_ETH_v2_11F_MSSE",
            "tickers": CANONICAL_FUND_HEADERS["ETH"][:8] + ["MSSE"] + CANONICAL_FUND_HEADERS["ETH"][8:],
        },
    ],
}


def clean(value: str) -> str:
    value = re.sub(r"<[^>]+>", " ", value)
    return re.sub(r"\s+", " ", unescape(value)).strip()


def parse_number(value: str) -> float | None:
    value = value.strip().replace(",", "").replace("$", "").replace("(", "-").replace(")", "")
    if value in {"", "-", "–", "—", "N/A"}:
        return None
    match = re.fullmatch(r"(-?\d+(?:\.\d+)?)\s*([KMB]?)", value, re.I)
    if not match:
        return None
    scale = {"": 1, "K": 1e3, "M": 1e6, "B": 1e9}[match.group(2).upper()]
    number = float(match.group(1)) * scale
    return number if math.isfinite(number) else None


def parse_date_label(value: str) -> date | None:
    for fmt in ("%d %b %Y", "%d %B %Y", "%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(value.strip(), fmt).date()
        except ValueError:
            pass
    return None


def normalized_header(cells: list[str]) -> list[str]:
    return [re.sub(r"[^a-z0-9]+", "", cell.lower()) for cell in cells]


def looks_like_header(cells: list[str]) -> bool:
    if len(cells) < 3:
        return False
    normalized = normalized_header(cells)
    return normalized[0] == "date" and normalized[-1] == "total"


def registered_schema(asset: str, tickers: list[str]) -> dict[str, Any] | None:
    for schema in FUND_SCHEMA_REGISTRY[asset]:
        if tickers == schema["tickers"]:
            return schema
    return None


def source_ticker_header_candidate(cells: list[str], asset: str) -> tuple[list[str], str] | None:
    """Bind a one-row source header only by exact ticker names, never by width."""
    if len(cells) < 3:
        return None
    first = clean(cells[0]).lower()
    last = clean(cells[-1]).lower()
    if first not in {"", "date"} or last != "total":
        return None

    raw_tickers = [clean(value) for value in cells[1:-1]]
    tickers = [value.upper() for value in raw_tickers]
    if not tickers:
        return None

    schema = registered_schema(asset, tickers)
    if schema is not None:
        return ["Date", *schema["tickers"], "Total"], schema["schema_id"]

    # Issuer-name rows in the legacy two-row ETH layout also have blank...Total
    # edges. Only source tokens already presented as uppercase ticker symbols are
    # schema claims; title/mixed-case issuer labels fall through to the exact
    # second-row ticker matcher below.
    ticker_like = all(
        value == value.upper() and re.fullmatch(r"[A-Z0-9]{2,6}", value)
        for value in raw_tickers
    )
    if not ticker_like:
        return None
    if len(set(tickers)) != len(tickers):
        raise ValueError("DUPLICATE_TICKER")
    if any(set(tickers) == set(schema["tickers"]) for schema in FUND_SCHEMA_REGISTRY[asset]):
        raise ValueError("UNKNOWN_SCHEMA_REVISION:REORDERED")
    raise ValueError("UNKNOWN_SCHEMA_REVISION")


def two_row_header_candidate(rows: list[list[str]], asset: str) -> tuple[list[str], str] | None:
    """Accept the legacy issuer-row + ticker-row layout only by exact registry match."""
    for index, cells in enumerate(rows[:-1]):
        normalized = normalized_header(cells)
        if not normalized or normalized[-1] != "total":
            continue
        next_cells = rows[index + 1]
        if len(next_cells) < 3:
            continue
        tickers = [clean(value).upper() for value in next_cells[1:-1] if clean(value)]
        if not tickers:
            continue
        if len(set(tickers)) != len(tickers):
            raise ValueError("DUPLICATE_TICKER")
        schema = registered_schema(asset, tickers)
        if schema is not None:
            return ["Date", *schema["tickers"], "Total"], schema["schema_id"]
    return None


def parse_table(html: str, asset: str, today_utc: date) -> tuple[list[dict[str, Any]], list[str], str]:
    table_rows = re.findall(r"<tr\b[^>]*>(.*?)</tr>", html, re.I | re.S)
    headers: list[str] | None = None
    header_mode = "DIRECT_DATE_TOTAL"
    parsed: list[dict[str, Any]] = []
    non_date_rows: list[list[str]] = []
    for tr in table_rows:
        th = [clean(cell) for cell in re.findall(r"<th\b[^>]*>(.*?)</th>", tr, re.I | re.S)]
        cells = [clean(cell) for cell in re.findall(r"<t[dh]\b[^>]*>(.*?)</t[dh]>", tr, re.I | re.S)]

        matched_header = None
        for candidate in (cells, th):
            if not candidate:
                continue
            matched_header = source_ticker_header_candidate(candidate, asset)
            if matched_header is not None:
                headers, schema_id = matched_header
                header_mode = (
                    "DIRECT_DATE_TOTAL"
                    if clean(candidate[0]).lower() == "date"
                    else f"SOURCE_TICKER_HEADER:{schema_id}"
                )
                break
        if matched_header is not None:
            continue

        if len(cells) < 3:
            continue
        parsed_date = parse_date_label(cells[0])
        if parsed_date is None:
            non_date_rows.append(cells)
            continue
        values = [parse_number(cell) for cell in cells[1:]]
        parsed.append({
            "asset": asset,
            "date": parsed_date.isoformat(),
            "date_label": cells[0],
            "values": values,
            "raw_cells": cells,
        })

    if not headers:
        two_row = two_row_header_candidate(non_date_rows, asset)
        if two_row is not None:
            headers, _schema_id = two_row
            # Preserve the established mode string for historical consumers/tests.
            header_mode = "SOURCE_TWO_ROW_TICKER_HEADER"

    # Width-only fallback was removed deliberately. A renamed or reordered source
    # table can preserve both width and Total parity while silently binding values
    # to the wrong funds.
    if not headers or len(headers) < 3:
        raise ValueError("HEADER_NOT_FOUND")
    if not looks_like_header(headers):
        raise ValueError("HEADER_CONTRACT_DRIFT")
    if registered_schema(asset, headers[1:-1]) is None:
        raise ValueError("HEADER_SCHEMA_MISMATCH")
    final_rows = [row for row in parsed if date.fromisoformat(row["date"]) < today_utc]
    return final_rows, headers, header_mode


def decorate(row: dict[str, Any], headers: list[str], header_mode: str) -> dict[str, Any]:
    item = dict(row)
    values = item.pop("values")
    expected_columns = len(headers) - 1
    if len(values) != expected_columns or len(item["raw_cells"]) != len(headers):
        raise ValueError("COLUMN_COUNT_DRIFT")
    item["headers"] = headers
    item["header_mode"] = header_mode
    item["fund_headers"] = headers[1:-1]
    item["fund_values"] = values[:-1]
    item["reported_total"] = values[-1]
    calculated = sum(value for value in item["fund_values"] if value is not None)
    if not math.isfinite(calculated):
        calculated = None
    tolerance = None if item["reported_total"] is None else max(0.2, abs(item["reported_total"]) * 0.01)
    parity = None if tolerance is None else (
        calculated is not None and abs(calculated - item["reported_total"]) <= tolerance
    )
    raw_fund_cells = item["raw_cells"][1:-1]
    unknown_cells = [
        {"fund": item["fund_headers"][index], "raw": raw_fund_cells[index]}
        for index, value in enumerate(item["fund_values"])
        if value is None
    ]
    item["calculated_total"] = calculated
    item["total_parity"] = parity
    item["unknown_fund_cells"] = unknown_cells
    item["unknown_fund_cell_count"] = len(unknown_cells)
    # #1211 D1/D2: parity of the reported subset is not completeness.
    # No fund-inception metadata is bound to this source schema; absence of
    # earlier observations cannot establish that a missing value is structural.
    item["session_final"] = parity is True and not unknown_cells
    item["unknown_cells_fully_accounted_by_reported_total"] = item["session_final"]
    if not item["session_final"]:
        if len(unknown_cells) == len(item["fund_headers"]):
            item["incomplete_reason"] = "PENDING_ALL_DASH"
        elif item["reported_total"] is None:
            item["incomplete_reason"] = "PROVISIONAL_REPORTED_TOTAL_MISSING"
        elif parity is not True:
            item["incomplete_reason"] = "PROVISIONAL_TOTAL_PARITY"
        else:
            item["incomplete_reason"] = "PROVISIONAL_UNKNOWN_FUND_CELLS"
    return item


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--output-dir", type=Path, required=True)
    ap.add_argument("--fixture-dir", type=Path)
    ap.add_argument("--now-utc")
    ap.add_argument("--history-limit", type=int, default=10)
    args = ap.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    now = datetime.fromisoformat(args.now_utc.replace("Z", "+00:00")) if args.now_utc else datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    now = now.astimezone(timezone.utc)

    output_rows: list[dict[str, Any]] = []
    history_rows: dict[str, list[dict[str, Any]]] = {}
    provisional_rows: dict[str, list[dict[str, Any]]] = {}
    source_hashes: dict[str, str] = {}
    errors: list[dict[str, str]] = []
    parity_failed = False

    for asset, url in URLS.items():
        try:
            if args.fixture_dir:
                raw = (args.fixture_dir / f"{asset.lower()}.html").read_bytes()
            else:
                request = urllib.request.Request(url, headers={"User-Agent": "InvesteringFramework/2.2 (+verified ETF owner capture)"})
                with urllib.request.urlopen(request, timeout=30) as response:
                    raw = response.read()
            source_hashes[asset] = hashlib.sha256(raw).hexdigest()
            rows, headers, header_mode = parse_table(raw.decode("utf-8", "replace"), asset, now.date())
            if not rows:
                raise ValueError("NO_FINALIZED_ROWS")
            decorated = [decorate(row, headers, header_mode) for row in rows]
            decorated.sort(key=lambda row: row["date"])
            # Keep the existing observation window; filtering must not silently
            # reach back further and materialize older sessions.
            window = decorated[-max(1, args.history_limit):]
            provisional_rows[asset] = [row for row in window if not row["session_final"]]
            recent = [row for row in window if row["session_final"]]
            history_rows[asset] = recent
            if any(row["total_parity"] is False for row in window):
                parity_failed = True
            if not recent:
                raise ValueError("NO_FINALIZED_ROWS")
            output_rows.append(recent[-1])
        except Exception as exc:
            errors.append({"asset": asset, "error": str(exc)})

    if not output_rows:
        status = "SOURCE_UNAVAILABLE"
    elif len(output_rows) != 2 or errors or parity_failed:
        status = "DEGRADED"
    else:
        status = "PASS"

    snapshot = {
        "contract": "FARSIDE_ETF_OWNER_SNAPSHOT_v4",
        "retrieved_at_utc": now.isoformat().replace("+00:00", "Z"),
        "status": status,
        "rows": output_rows,
        "history_rows": history_rows,
        "provisional_rows": provisional_rows,
        "history_limit": args.history_limit,
        "errors": errors,
        "source_hashes": source_hashes,
        "authority": "SHADOW_ONLY",
        "unknown_cells_are_not_imputed": True,
    }
    raw_snapshot = (json.dumps(snapshot, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()
    snapshot_sha = hashlib.sha256(raw_snapshot).hexdigest()
    (args.output_dir / "owner_snapshot.json").write_bytes(raw_snapshot)
    receipt = {
        "contract": "FARSIDE_ETF_OWNER_RECEIPT_v4",
        "status": status,
        "snapshot_sha256": snapshot_sha,
        "row_count": len(output_rows),
        "history_row_count": sum(len(rows) for rows in history_rows.values()),
        "parity_failed": parity_failed,
        "source_type": "WEB_TABLE",
        "portfolio_action": False,
    }
    (args.output_dir / "receipt.json").write_text(json.dumps(receipt, sort_keys=True) + "\n")
    print(json.dumps(receipt, sort_keys=True))
    if status == "SOURCE_UNAVAILABLE":
        raise SystemExit(2)


if __name__ == "__main__":
    main()

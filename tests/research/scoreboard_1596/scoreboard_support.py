"""Shared helpers for the scoreboard #1596 scorer tests (not a test module)."""
from __future__ import annotations

import hashlib
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.research.scoreboard_1596 import schema  # noqa: E402

REGISTRATIONS = REPO_ROOT / "06_RESEARCH_LAB" / "scoreboard_1596" / "registrations"
FIXTURES = Path(__file__).resolve().parent / "fixtures"
H = timedelta(hours=1)
LOCK = datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc)  # a lock commit before the deadline
COMMIT = "c" * 40
P1_CAUSE = "PRICE_ONLY_PRIOR24H_PEAK_5PCT"
SHADOW_AUTHORITY = {"user_notification": False, "paid_call": False, "compass_dispatch": False,
                    "official_compass_change": False, "published_state_change": False,
                    "portfolio_execution": False}


def utc(text: str) -> datetime:
    return schema.parse_utc(text)


def z(t: datetime) -> str:
    return schema.iso(t)


def registration(name: str) -> tuple[dict, str]:
    return schema.load_registration(REGISTRATIONS / f"{name}.json")


def record(doc: dict, committed_at: datetime | str, commit: str = COMMIT) -> dict:
    """Wrap a producer document with the provenance the scorer requires."""
    return {"doc": doc, "source_commit": commit,
            "source_sha256": hashlib.sha256(json.dumps(doc, sort_keys=True).encode()).hexdigest(),
            "committed_at_utc": committed_at if isinstance(committed_at, str) else z(committed_at)}


def receipt_id(bar: datetime) -> str:
    return "SP1-" + hashlib.sha256(f"{P1_CAUSE}|{z(bar)}".encode()).hexdigest()[:16]


def ledger_row(bar: datetime, *, status: str = "EVALUATED", heat: str = "NORMAL", drawdown: float = -1.0,
               evaluated: datetime | None = None, authority: dict | None = None, fired: bool = False,
               market: bool = True) -> dict:
    return {
        "contract": "COMPASS_EVENT_REFRESH_DECISION_LEDGER_ROW_v1",
        "evaluated_at_utc": z(evaluated or bar + H + timedelta(minutes=5)),
        "market_observation_open_utc": z(bar) if market else None,
        "heat_state": heat,
        "shadow_p1": {"status": status, "bar_open_utc": z(bar), "p1_status": "USABLE",
                      "p1_drawdown_from_prior24h_peak_pct": drawdown, "p1_fired": fired,
                      "receipt_ids": [receipt_id(bar)] if fired else []},
        "authority": {"shadow_record_only": True, **(authority or SHADOW_AUTHORITY)},
    }


def receipt(bar: datetime, *, close: float = 100.0, delay_minutes: int = 10, authority: dict | None = None) -> dict:
    return {
        "contract": "COMPASS_EVENT_SHADOW_WOULD_TRIGGER_v1",
        "receipt_id": receipt_id(bar),
        "kind": "WOULD_TRIGGER", "cause_code": P1_CAUSE, "shadow": True,
        "evaluated_at_utc": z(bar + H + timedelta(minutes=delay_minutes)),
        "bar_open_utc": z(bar), "bar_close_utc": z(bar + H),
        "triggering_observation": {"asset": "BTC", "close": close},
        "authority": dict(authority or SHADOW_AUTHORITY),
    }


def bar_record(bar: datetime, close: float, low: float | None = None) -> dict:
    return record({"bar_open_utc": z(bar), "close": close, "low": close if low is None else low},
                  bar + H + timedelta(minutes=8))

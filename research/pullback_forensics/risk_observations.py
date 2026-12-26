"""Passive BTC observations inside Rolling14. No orders, files or live inputs."""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import queue
import re
import threading
import time
import urllib.request
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
from zoneinfo import ZoneInfo

from research.pullback_forensics import daily_shadow as owner

TITLE = "## Rolling14 risk observations, amendment to #2551 under #1553 and #1596"
PIN = "71b9f7f1c191b0f265a9d6fcfd17f5f2c983be307f70b829d14f462e810e0875"
FIELD = "risk_observations"
LOCAL = ZoneInfo("Europe/Copenhagen")
DAY = dt.timedelta(days=1)
SIZES = (10_000, 100_000)
SOURCE = "https://www.bitstamp.net/api/v2/ohlc/btcusd/"
require = owner.require


def registered(text):
    require(text.count(TITLE) == 1 and TITLE in text.splitlines())
    section = TITLE + text.split(TITLE)[1].split("\n## ")[0].rstrip()
    require(hashlib.sha256(section.encode()).hexdigest() == PIN)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def fetch(step, first, count):
    require((step, count) in {(86400, 200), (3600, 721), (86400, 208), (3600, 817)})
    url = f"{SOURCE}?step={step}&limit={count}&start={first}&end={first + (count - 1) * step}"
    with urllib.request.build_opener(NoRedirect).open(url, timeout=5) as response:
        require(response.status == 200 and response.geturl() == url)
        raw = response.read(180001)
    require(len(raw) <= 180000)
    return json.loads(raw, object_pairs_hook=owner.audit.unique)["data"]


def scaled(value, places):
    require(isinstance(value, str) and re.fullmatch(r"[0-9]{1,12}(\.[0-9]{1,12})?", value))
    n = Decimal(value) * 10**places
    require(n == int(n))
    return int(n)


def bars(step, first, count):
    data = fetch(step, first, count)
    require(data["pair"] == "BTC/USD" and len(data["ohlc"]) == count)
    out = []
    for i, row in enumerate(data["ohlc"]):
        require(row["timestamp"] == str(first + i * step))
        close = scaled(row["close"], 2)
        require(close > 0)
        out.append((close, scaled(row["volume"], 8)))
    return out


def snapshot(d, mature):
    # All times in requests label bar opens. Never use a still-open bar.
    t = int(d.timestamp())
    days = bars(86400, t - 200 * 86400, 208 if mature else 200)
    hours = bars(3600, t - 721 * 3600, 817 if mature else 721)
    for i in range(-30, 5 if mature else 1):
        require(hours[720 + 24 * i][0] == days[199 + i][0])
    return [x[0] for x in days], [x[1] for x in hours]


def capacity(vol):
    require(len(vol) == 73)
    return sum(min(x, y) for x, y in zip(vol, vol[1:]))


def shortfall(limit, cents):
    # limit is the sum of paired hourly minima in satoshis. Use 1% in BTC.
    return {str(size): size * 100 * 100 * 10**8 > cents * limit for size in SIZES}


def commitment(d, prices, volumes):
    p, v = prices[:200], volumes[:721]
    require(len(p) == 200 and len(v) == 721)
    above = p[-1] * 200 > sum(p)
    weak = p[-1] <= p[-29]
    cap = min(capacity(v[j:j + 73]) for j in range(0, 720, 72))
    return {
        "anchor": owner.iso(d),
        "input_sha256": owner.CN.digest([PIN, SOURCE, owner.iso(d), p, v]),
        "market": {"above_sma200": above, "nonpositive_28d": weak},
        "capital": {"stress_loss_b_bp": 2000 if above else 1000,
                    "stress_loss_t_bp": 1500 if above and weak else 2000 if above else 1000},
        "execution": {"capacity_review": shortfall(cap, p[-1])},
    }


def original(d, now):
    path = owner.daily_path(d.date())
    require(path.resolve() == Path.cwd() / path and path.is_file()
            and path.stat().st_size <= 8_000_000)
    doc = owner.audit.read(path)
    at, commit, _, blob = owner.prior(path, doc, owner.introductions([path]))
    git = owner.audit.a._git
    sha = git(owner.ROOT, "log", "--first-parent", "--diff-merges=first-parent",
              "-1", "--format=%H", "refs/heads/main", "--", path.as_posix())
    require(re.fullmatch(r"[a-f0-9]{40}", sha))
    registered(git(owner.ROOT, "show", f"{sha}^1:{owner.LIVE.REGISTRY}"))
    row = doc[owner.FIELD][FIELD]
    received = owner.utc(row["received_utc"])
    require(row["protocol"] == PIN and row["status"] == "PENDING"
            and row["trading"] is False and row["promotion"] is False
            and d <= at <= received <= commit < d + DAY <= now
            and received - at < dt.timedelta(minutes=5))
    return row["freeze"], blob


def follow_up(d, p, v, frozen):
    require(len(p) == 208 and len(v) == 817)
    expected = commitment(d, p, v)
    require(owner.CN.digest(expected) == owner.CN.digest(frozen))
    # Single isolated round trip. Equal initial wealth. No cash yield.
    ratio = Fraction(p[-1], p[200])
    fee = Fraction(25, 10000)
    losses = frozen["capital"]

    def wealth(arm):
        w = Fraction(losses[f"stress_loss_{arm}_bp"], 2000)
        return (1 - w + w * ratio * (1 - fee)) / (1 + w * fee)

    return {
        "market": {"below_or_at_sma200_d7": p[206] * 200 <= sum(p[7:207])},
        "capital": {
            "worst_close_bp": round(10000 * (Fraction(min(p[200:]), p[200]) - 1)),
            "t_minus_b_net_bp": round(10000 * (wealth("t") - wealth("b"))),
        },
        "execution": {"shortfall_72h": shortfall(capacity(v[744:817]), p[199])},
        "outcome_sha256": owner.CN.digest([PIN, owner.iso(d), p[200:], v[721:]]),
    }


def clock():
    return dt.datetime.now(dt.UTC)


def observe(now):
    registered((owner.ROOT / owner.LIVE.REGISTRY).read_text(encoding="utf-8"))
    local = now.astimezone(LOCAL).date()
    base = {"protocol": PIN, "trading": False, "promotion": False}
    if local.weekday() not in (6, 1):
        return {**base, "status": "NOT_DUE"}
    mature = local.weekday() == 1
    d = dt.datetime.combine(local, dt.time.min, dt.UTC) - (9 * DAY if mature else 0 * DAY)
    if not mature and now < d:
        return {**base, "status": "TOO_EARLY"}
    if mature and now < d + 8 * DAY:
        return {**base, "status": "PENDING_HORIZON"}
    require(dt.timedelta(0) <= clock() - now < dt.timedelta(minutes=5))
    if mature:
        frozen, blob = original(d, now)
    p, v = snapshot(d, mature)
    received = clock()
    require(now <= received < now + dt.timedelta(minutes=5)
            and received.astimezone(LOCAL).date() == local)
    base["received_utc"] = owner.iso(received)
    if mature:
        return {**base, "status": "DESCRIPTIVE_ONLY", "source_blob": blob,
                "anchor": owner.iso(d), "follow_up": follow_up(d, p, v, frozen)}
    require(d <= now <= received < d + DAY)
    return {**base, "status": "PENDING", "freeze": commitment(d, p, v)}

def attach(report, now, started):
    """Last in the disposable daily child. Never let optional I/O hold the report."""
    if len(json.dumps(report, indent=2)) > 97_000:
        return report
    result = queue.Queue(maxsize=1)

    def collect():
        result.put(owner.guarded(observe, now))

    # Leave headroom for the shared 75 s limit, even on a slow drip response.
    deadline = min(started + 60, time.monotonic() + 15)
    if time.monotonic() < deadline:
        threading.Thread(target=collect, daemon=True).start()
    try:
        extra = result.get(timeout=max(0, deadline - time.monotonic()))
    except queue.Empty:
        extra = {"status": "UNKNOWN", "error_class": "TimeoutError"}
    require(len(json.dumps(extra, indent=2)) <= 2000)
    return {**report, FIELD: extra}

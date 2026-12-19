"""Offline diagnostic on a trusted public checkout, #1553. Run from repository root:
python -m research.pullback_forensics.calibration_audit --as-of <UTC> [--iv-dir <dir>]

Optional local BTCiv.json and ETHiv.json are trusted Deribit DVOL hourly
{open_epoch_ms: [open, high, low, close]} in percent, with no interpolation.
No network, writes, first-known proof, independent samples or live authority.
"""

from __future__ import annotations

import argparse
import itertools
import json
import math
from pathlib import Path
from statistics import mean

from scripts.cycle_navigator import kompas_live_calibration as live
from scripts.cycle_navigator import weekly_self_calibration as cn
from scripts.learning import compass_rolling_14d_audit as rolling
from scripts.learning import pullback_warning_timeliness_shadow as radar
from scripts.research import task2_challenger_a_sqrt_t_vol_band_v1 as a

H = a.HOUR


def unique(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError("duplicate key")
        result[key] = value
    return result


def read(path):
    return json.loads(path.read_bytes(), object_pairs_hook=unique)


def dvol(tape, closed):
    bar = tape.get(str(int((closed - H).timestamp()) * 1000))
    if bar is None:
        return None
    if (
        not isinstance(bar, list)
        or len(bar) != 4
        or not all(type(x) in (int, float) and math.isfinite(x) and x > 0 for x in bar)
    ):
        raise ValueError("bad DVOL bar")
    o, h, l, c = bar
    if not l <= min(o, c) <= max(o, c) <= h:
        raise ValueError("bad DVOL extrema")
    return c / 100


def volatility(market, asset, issued, tape):
    closed = issued.replace(minute=0, second=0, microsecond=0) - H

    def price(t):
        return market.get(t, {}).get(asset.lower())

    def rms(n, step):
        values = [price(closed - j * step * H) for j in range(n + 1)]
        if any(x is None for x in values):
            return None
        return math.sqrt(
            mean(math.log(x / y) ** 2 for x, y in itertools.pairwise(values))
            * 8760
            / step
        )

    return price(closed), {
        "RV7h": rms(168, 1),
        "RV30": rms(30, 24),
        "DVOL": dvol(tape, closed),
    }


def measures(bars, lo, hi, anchor):
    # All rows are fully post-issue. Hour of breach is a bar index, not a fill.
    close = bars[-1]["close"]
    low = min(x["low"] for x in bars)
    high = max(x["high"] for x in bars)
    touches = [i for i, x in enumerate(bars, 1) if x["low"] < lo or x["high"] > hi]
    inside = lo <= close <= hi
    return {
        "loss": cn.close_interval_score(lo, hi, close, cn.ALPHA) / anchor,
        "width": (hi - lo) / anchor,
        "boundary_error": (abs(low - lo) + abs(high - hi)) / (2 * anchor),
        "close_hit": inside,
        "path_hit": not touches,
        "returned": inside and bool(touches),
        "first_breach_hour": touches[0] if touches else None,
        "midpoint_error": abs((hi + lo) / 2 - close) / anchor,
    }


def inspect_week(root, monday, asof, tapes):
    year, week, _ = monday.isocalendar()
    path = root / cn.artifact_rel_path(year, week)
    if monday + 7 * a.DAY > asof:
        return {"status": "PENDING"}
    if not path.exists():
        return {"status": "NO_ARTIFACT"}
    doc = read(path)
    if doc.get("status") == "SCORED" and a.utc(doc["as_of_utc"]) > asof:
        return {"status": "PENDING"}
    if doc["self_calibration_sha256"] != cn.digest(
        {k: v for k, v in doc.items() if k != "self_calibration_sha256"}
    ):
        raise ValueError("changed CN report")
    if doc.get("status") != "SCORED":
        return {"status": "UNAVAILABLE"}
    when = a.utc(doc["as_of_utc"])
    directory = (root / a.FREEZE_PATH.format(year=year, week=week)).parent
    package = read(directory / "CYCLE_NAVIGATOR_MACHINE_PACKAGE.json")
    freeze = read(directory / "CYCLE_NAVIGATOR_FORECAST_FREEZE.json")
    if (
        doc["scored_week"] != monday.strftime("%G-W%V")
        or package["forecast_freeze"] != freeze
        or doc["sources"]["prior_forecast_freeze_sha256"] != cn.digest(freeze)
    ):
        raise ValueError("freeze mismatch")
    replay = cn.score_week(
        root, prior_package=package, scored_year=year, scored_week=week, as_of=when
    )

    # Detect regenerated pack bytes separately. Require all scientific fields,
    # including every original day, and the scored hourly input hashes to reproduce.
    def evidence(x):
        return cn.digest(
            {
                k: v
                for k, v in x.items()
                if k not in ("sources", "self_calibration_sha256")
            }
        )

    if (
        evidence(replay) != evidence(doc)
        or replay["sources"]["hourly_csv"] != doc["sources"]["hourly_csv"]
    ):
        raise ValueError("cannot reproduce original CN results")
    if set(doc["sources"]) != set(replay["sources"]):
        raise ValueError("incomplete source census")
    drift = sorted(
        k for k in doc["sources"] if doc["sources"][k] != replay["sources"][k]
    )
    if set(drift) - {"anchor_week_pack", "scored_week_pack"}:
        raise ValueError("source mismatch")
    issued = a.utc(doc["scored_issue_clock_utc"])
    if not monday <= issued < monday + a.DAY or when < monday + 7 * a.DAY:
        raise ValueError("invalid week clocks")
    market, _, quality = rolling.load_market(root, issued - 723 * H, issued)
    hours = cn._Hours(root, monday, when)
    rows = []
    for asset in cn.ASSETS:
        price, vols = volatility(market, asset, issued, tapes.get(asset, {}))
        anchor = doc["assets"][asset]["anchor_prior_week_close"]
        days = doc["assets"][asset]["daily"]["days"]
        if [x["day"] for x in days] != list(range(1, 8)):
            raise ValueError("incomplete day identities")
        for day in days:
            k = day["day"]
            stop = monday + k * a.DAY
            start = max(stop - a.DAY, live.ceil_hour(issued))
            bars = [
                hours.rows.get(start + j * H, {}).get(asset)
                for j in range((stop - start) // H)
            ]
            row = {"asset": asset, "day": k, "status": "UNKNOWN"}
            rows.append(row)
            if day["state"] != "OBSERVED" or len(bars) < live.MIN_BARS or None in bars:
                continue
            if any(
                not x["low"]
                <= min(x["close"], x["open"])
                <= max(x["close"], x["open"])
                <= x["high"]
                for x in bars
            ):
                raise ValueError("invalid OHLC")
            lo, hi = day["band_low"], day["band_high"]
            mid = (hi + lo) / 2
            obs = measures(bars, lo, hi, anchor)
            if round(obs["loss"], 6) != day["cn_close_interval_score"]:
                raise ValueError("loss mismatch")
            row.update(
                status="OBSERVED",
                CN=obs,
                issued_direction_vs_prior=live.frozen_direction(
                    day["expected_close"], anchor
                ),
                observed_direction_vs_prior=live.frozen_direction(day["close"], anchor),
            )
            for model, sigma in vols.items():
                if price is not None and sigma is not None:
                    width = (
                        (hi - lo) / 2
                        + price * sigma * math.sqrt((stop - issued) / H / 8760)
                    ) / 2
                    row[model] = measures(bars, mid - width, mid + width, anchor)
    return {
        "status": "DESCRIPTIVE_SOURCE_DRIFT" if drift else "DESCRIPTIVE",
        "source_drift": drift,
        "report_sha256": doc["self_calibration_sha256"],
        "market_quality": quality,
        "rows": rows,
    }


def acceleration(market, issued):
    # Two consecutive 6h BTC returns known by issuance, change in percentage points.
    t = issued.replace(minute=0, second=0, microsecond=0) - H
    closes = []
    for i in range(13):
        row = market.get(t - i * H)
        if not row or a.utc(row["source_window_end_utc"]) > issued:
            return None
        closes.append(row["btc"])
    return round(100 * (closes[0] / closes[6] - closes[6] / closes[12]), 6)


def warnings(root, asof):
    freezes, census = rolling.parse_freezes(root, asof, None)
    if len({x["data"]["compass_id"] for x in freezes}) != len(freezes):
        raise ValueError("duplicate forecast identity")
    if not freezes or any(
        n for k, n in census["excluded"].items() if k != "AFTER_REPLAY_ASOF"
    ):
        return {"status": "UNKNOWN", "census": census}
    market, _, quality = rolling.load_market(root, freezes[0]["issued"] - 24 * H, asof)
    result = radar.evaluate(freezes, market, asof)
    alerts = []
    for event in result["alerts"]:
        t = a.utc(event["issued_at_utc"])
        alerts.append(
            {
                "issued": event["issued_at_utc"],
                "kind": event["new_alert_class"],
                "acceleration_pp": acceleration(market, t),
                "outcomes": {
                    k: {
                        f: v[f] for f in ("maturity", "lead_hours", "hit_within_window")
                    }
                    for k, v in event["outcomes"].items()
                },
            }
        )
    return {
        "status": "DESCRIPTIVE",
        "quality": quality,
        "states": result["warning_state_counts"],
        "horizons": result["horizons"],
        "alerts": alerts,
    }


def paired(rows, models=("CN", "RV7h", "RV30", "DVOL")):
    common = [x for x in rows if all(m in x for m in models)]
    metrics = (
        "loss",
        "width",
        "boundary_error",
        "close_hit",
        "path_hit",
        "returned",
        "midpoint_error",
    )
    return {
        "total": len(rows),
        "common": len(common),
        "unavailable": {m: sum(m not in x for x in rows) for m in models},
        "means": {
            m: {k: round(mean(float(x[m][k]) for x in common), 8) for k in metrics}
            for m in models
        }
        if common
        else None,
    }


def run(root, asof, iv_dir=None):
    tapes = {}
    if iv_dir is not None and not iv_dir.is_dir():
        raise ValueError("missing IV directory")
    for asset in cn.ASSETS:
        if iv_dir and (iv_dir / f"{asset}iv.json").is_file():
            tapes[asset] = read(iv_dir / f"{asset}iv.json")
    weeks = {}
    monday = a.week_monday(*cn.FIRST_SCORED_WEEK)
    while monday < asof:
        weeks[monday.strftime("%G-W%V")] = inspect_week(root, monday, asof, tapes)
        monday += 7 * a.DAY
    rows = [r for w in weeks.values() for r in w.get("rows", [])]
    exact = [
        r for w in weeks.values() if w["status"] == "DESCRIPTIVE" for r in w["rows"]
    ]
    return {
        "development_only": True,
        "first_known_verified": False,
        "promotion": False,
        "asof": a.iso(asof),
        "CN_nominal_close": cn.NOMINAL_DAILY_CLOSE_COVERAGE,
        "iv_sha256": {k: cn.digest(v) for k, v in tapes.items()},
        "weeks": weeks,
        "paired_including_flagged_pack_drift": paired(rows),
        "paired_matching_cn_sources": paired(exact),
        "price_controls_matching_cn_sources": paired(exact, ("CN", "RV7h", "RV30")),
        "kompas_live": live.public_summary(root, asof),
        "radar": warnings(root, asof),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--as-of", required=True, type=a.utc)
    parser.add_argument("--iv-dir", type=Path)
    args = parser.parse_args()
    print(
        json.dumps(
            run(Path("."), args.as_of, args.iv_dir), sort_keys=True, allow_nan=False
        )
    )

"""Bounded companion to the daily Rolling14 report. No files written here.
Use only previously committed input commitments. No replay of missed freezes.
"""

from __future__ import annotations

import datetime as dt
import json
import math
import re
import subprocess
import sys
import urllib.request
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean, median
from zoneinfo import ZoneInfo

from research.pullback_forensics import calibration_audit as audit

H = audit.H
DAY = 24 * H
CN, LIVE, RADAR = audit.cn, audit.live, audit.radar
LOCAL = ZoneInfo("Europe/Copenhagen")
UTC = dt.UTC
CONTRACT = "ROLLING14_WIDTH_OBSERVATION_V1"
FIELD = "daily_shadow_calibration"
MODELS = ("RV7h", "RV30", "DVOL")
utc, iso = audit.a.utc, audit.a.iso
ROOT = Path(".")
DAILY = audit.rolling.OUTPUT_ROOT / "daily"


def require(condition):
    if not condition:
        raise ValueError("unverified evidence")


def guarded(fn, *args):
    try:
        return fn(*args)
    except Exception as exc:  # noqa: BLE001 - isolate optional observations
        # Never pass provider payloads, untrusted exception text or secrets through.
        return {"status": "UNKNOWN", "error_class": type(exc).__name__}


def endpoint(asset, start, end, reads=None):
    require(asset in CN.ASSETS)
    route = (
        f"/api/v2/public/get_volatility_index_data?currency={asset}"
        f"&start_timestamp={start}&end_timestamp={end}&resolution=3600"
    )

    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args, **kwargs):
            return None

    opener = urllib.request.build_opener(NoRedirect)
    started = dt.datetime.now(UTC)
    with opener.open(
        "https://www.deribit.com" + route, timeout=7
    ) as response:
        require(response.status == 200)
        body = response.read(256001)
        received = dt.datetime.now(UTC)
        require(len(body) <= 256000)
        if reads is not None:
            reads[asset] = {
                "request_started_utc": started.isoformat(),
                "body_read_utc": received.isoformat(),
                "sha256": LIVE.K.sha256_bytes(body),
            }
        return json.loads(body, object_pairs_hook=audit.unique)


def tape(asset, now, reads=None):
    # Current bar excluded. At most 33 days, within one provider page.
    end = int((now.replace(minute=0, second=0, microsecond=0) - H).timestamp()) * 1000
    start = end - 33 * 86400000
    payload = endpoint(asset, start, end - 1, reads)
    result = payload["result"]
    require("error" not in payload and result["continuation"] is None)
    data = {}
    for row in result["data"]:
        require(isinstance(row, list) and len(row) == 5)
        t = row[0]
        require(
            type(t) is int
            and start <= t < end
            and t % 3600000 == 0
            and str(t) not in data
        )
        data[str(t)] = row[1:]
        audit.dvol(data, dt.datetime.fromtimestamp(t / 1000, UTC) + H)
    require(data)
    return data


def inputs(at, asset, market, tapes):
    closed = at.replace(minute=0, second=0, microsecond=0) - H
    # Match the historical extra one-hour lag, and reject future collections.
    causal = {
        c: v
        for c, v in market.items()
        if closed - 720 * H <= c <= closed and utc(v["source_window_end_utc"]) <= at
    }
    price, vols = audit.volatility(causal, asset, at, tapes[asset])
    return {"P0": price, **vols}


def fingerprints(at, asset, values):
    return {
        k: CN.digest([CONTRACT, iso(at), asset, k, round(v, 12)])
        if v is not None
        else None
        for k, v in values.items()
    }


def introductions(paths):
    """One full main walk for the same single-introduction rule as first_in_main."""
    git = audit.a._git
    require(git(ROOT, "rev-parse", "--is-shallow-repository") == "false")
    lines = git(
        ROOT,
        "log",
        "--first-parent",
        "--diff-merges=first-parent",
        "--no-renames",
        "--raw",
        "--no-abbrev",
        "--format=@%ct",
        "refs/heads/main",
        "--",
        *(p.as_posix() for p in paths),
    )
    changes = defaultdict(list)
    clock = None
    for line in lines.splitlines():
        if line.startswith("@"):
            clock = dt.datetime.fromtimestamp(int(line[1:]), UTC)
        elif line:
            meta, path = line.split("\t")
            _, mode, _, digest, action = meta.split()
            require(clock is not None)
            changes[Path(path)].append((clock, digest, mode, action))
    return changes


def prior(path, doc, changes):
    """Match working bytes to the only introduction, including on merge commits."""
    [(commit, expected, mode, action)] = changes[path]
    require(action == "A" and mode == "100644")
    blob = audit.a._git(ROOT, "hash-object", "--no-filters", "--", path.as_posix())
    require(blob == expected)
    at = utc(doc["generated_at_utc"])
    section = doc[FIELD]
    require(
        doc["scope"] == "rolling14"
        and doc["contract"] == audit.rolling.CONTRACT
        and section["contract"] == CONTRACT
        and section["promotion"] is False
        and section["trading"] is False
        and section["status"] == "RESEARCH_ONLY"
        and path == daily_path(at.astimezone(LOCAL).date())
        and at <= commit
    )
    return at, commit, section["fingerprints"], blob


def daily_path(date):
    return DAILY / date.strftime("%Y/%m/%d") / (date.isoformat() + "_ROLLING14.json")


def history(now, market, tapes):
    census = Counter()
    records = []
    dates = [now.astimezone(LOCAL).date() - dt.timedelta(days=i) for i in range(1, 32)]
    changes = None
    for date in dates:
        path = daily_path(date)
        if not path.exists():
            census["no_report"] += 1
            continue
        try:
            require(
                path.is_file()
                and not path.is_symlink()
                and path.stat().st_size <= 8_000_000
            )
            doc = audit.read(path)
            if FIELD not in doc:
                census["before_registration_or_absent"] += 1
                continue
            if changes is None:
                changes = introductions([daily_path(d) for d in dates])
            at, commit, digests, blob = prior(path, doc, changes)
            require(commit <= now)
            paired = {}
            for asset in CN.ASSETS:
                values = inputs(at, asset, market, tapes)
                actual = fingerprints(at, asset, values)
                paired[asset] = {}
                for key, val in values.items():
                    want = digests[asset][key]
                    ok = want is not None and actual[key] == want
                    paired[asset][key] = val if ok else None
                    if not ok:
                        census[
                            key
                            + (
                                "_missing"
                                if want is None or val is None
                                else "_changed"
                            )
                        ] += 1
            records.append((at, commit, paired, blob))
            census["verified_reports"] += 1
        except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError):
            census["rejected_report"] += 1
            # A corrupt receipt must not make an older observation eligible.
            barrier = dt.datetime.combine(date, dt.time.min, LOCAL).astimezone(UTC)
            records.append((barrier, barrier, {a: {} for a in CN.ASSETS}, None))
    return records, dict(census)


def available(records, issued, asset):
    # Never choose a different vintage based on subsequent price or data availability.
    for at, commit, assets, _ in records:
        if commit < issued:
            close = at.replace(minute=0, second=0, microsecond=0) - H
            if issued - close <= 30 * H:
                return assets[asset]
            break
    return {}


def observe(
    buckets,
    asset,
    issued,
    end,
    lo,
    hi,
    p0,
    anchor,
    low,
    high,
    close,
    alpha,
    values,
    loss,
):
    require(
        0 < lo <= hi
        and 0 < low <= close <= high
        and p0 > 0
        and anchor > 0
        and issued < end
    )
    h = (end - issued) / H
    mid, half = (hi + lo) / 2, (hi - lo) / 2
    widths = {"original": half, "fixed90": 0.9 * half}
    for model in MODELS:
        if values.get(model) is not None:
            widths[model] = (half + p0 * values[model] * math.sqrt(h / 8760)) / 2
    outcomes = {}
    for model, w in widths.items():
        l, u = (lo, hi) if model == "original" else (mid - w, mid + w)
        score = LIVE.A.interval_score(l, u, close, alpha) / anchor
        if model == "original":
            require(abs(score - loss) < 0.000001)
        path = l <= low and high <= u
        inside = l <= close <= u
        outcomes[model] = (
            score,
            (u - l) / anchor,
            int(inside),
            int(path),
            int(inside and not path),
            (abs(low - l) + abs(high - u)) / (2 * anchor),
        )
    horizon = next(x for x in (12, 24, 72, 168, 336) if h <= x)
    buckets.append(((asset, end), horizon, outcomes))


def summary(rows):
    # Report missingness before pairing. Never compare unequal model populations.
    result = {
        "eligible": len(rows),
        "unavailable": {m: sum(m not in x for _, _, x in rows) for m in MODELS},
    }
    for name, models in (
        ("paired", ("original", "fixed90", *MODELS)),
        ("price_only", ("original", "fixed90", *MODELS[:2])),
    ):
        grouped = defaultdict(list)
        for key, _, x in rows:
            if all(m in x for m in models):
                grouped[key].append(x)
        metrics = (
            "close_loss",
            "width",
            "close_hit",
            "path_hit",
            "returned",
            "boundary_error",
        )
        result[name] = {
            "asset_days": len(grouped),
            "rows": sum(map(len, grouped.values())),
            "means": {
                m: {
                    k: round(
                        mean(mean(x[m][j] for x in g) for g in grouped.values()), 8
                    )
                    for j, k in enumerate(metrics)
                }
                for m in models
            }
            if grouped
            else None,
        }
    return result


def summarize(rows, counts):
    # The same target can recur tomorrow. Keys permit deduplication across days.
    keys = sorted({f"{asset}/{iso(end)}" for (asset, end), _, x in rows if len(x) == 5})
    return {
        "paired_target_keys": keys,
        "status": "DESCRIPTIVE"
        if any(len(x) == 5 for _, _, x in rows)
        else "NO_COMPLETE_PAIR",
        "census": dict(counts),
        "all": summary(rows),
        "by_asset": {a: summary([r for r in rows if r[0][0] == a]) for a in CN.ASSETS},
        "by_hours_up_to": {
            str(h): summary([r for r in rows if r[1] == h])
            for h in (12, 24, 72, 168, 336)
        },
    }


def retrospective(now, records):
    """T14 supplement. Consume verified matured rows only, never touch the memory writer."""
    binding = LIVE.validate_registry(ROOT)
    floor_record = LIVE.read_floor(ROOT)
    require(
        floor_record
        and floor_record["registry_binding_sha256"]
        == LIVE.K.sha256_bytes(binding.encode())
    )
    official = LIVE.public_summary(ROOT, now)
    if official["status"] != "OK":
        return {"status": official["status"]}
    floor = utc(official["eligible_from_utc"])
    rows = []
    counts = Counter()
    for path in sorted((ROOT / LIVE.SCORE_DIR).glob("*/W*.jsonl")):
        monday = audit.a.week_monday(int(path.parent.name), int(path.stem[1:]))
        if monday + 22 * DAY < now - 14 * DAY:
            continue
        week, memory = LIVE.read_memory(ROOT, monday)
        by_id = {m["row_sha256"]: m for m in memory}
        for score in LIVE.read_scores(path, week, memory, floor):
            end = utc(score["target_end_utc"])
            if not now - 14 * DAY < end <= now or utc(score["scored_at_utc"]) > now:
                continue
            snap = by_id[score["snapshot"]["row_sha256"]]
            issued = utc(snap["issued_at_utc"])
            for asset, v in score["assets"].items():
                counts[v["status"]] += 1
                if v["status"] != LIVE.SCORED or v.get("interval_score") is None:
                    continue
                d = LIVE.snapshot_day(snap, asset, score["target_end_utc"])
                p = snap["assets"][asset]["p0"]
                observe(
                    rows,
                    asset,
                    issued,
                    end,
                    d["lo"],
                    d["hi"],
                    p,
                    p,
                    v["low"],
                    v["high"],
                    v["close"],
                    LIVE.INTERVAL_ALPHA,
                    available(records, issued, asset),
                    v["interval_score"],
                )
    return {"test_id": LIVE.TEST_ID, "range_target": 0.5, **summarize(rows, counts)}


def weekly(now, records):
    rows = []
    counts = Counter()
    monday = audit.a.week_monday(*now.isocalendar()[:2])
    for offset in (1, 2):
        start = monday - 7 * offset * DAY
        proof = audit.inspect_week(ROOT, start, now, {})
        counts[proof["status"]] += 1
        if proof["status"] != "DESCRIPTIVE":
            continue
        doc = audit.read(ROOT / CN.artifact_rel_path(*start.isocalendar()[:2]))
        issued = utc(doc["scored_issue_clock_utc"])
        bars = CN._Hours(ROOT, start, utc(doc["as_of_utc"])).rows
        for row in proof["rows"]:
            counts[row["status"]] += 1
            if row["status"] != "OBSERVED":
                continue
            asset, k = row["asset"], row["day"]
            values = available(records, issued, asset)
            block = doc["assets"][asset]
            anchor = block["anchor_prior_week_close"]
            d = block["daily"]["days"][k - 1]
            end = start + k * DAY
            begin = max(end - DAY, LIVE.ceil_hour(issued))
            obs = [bars[begin + i * H][asset] for i in range((end - begin) // H)]
            if values.get("P0") is None:
                values = {}
            observe(
                rows,
                asset,
                issued,
                end,
                d["band_low"],
                d["band_high"],
                values.get("P0", anchor),
                anchor,
                min(b["low"] for b in obs),
                max(b["high"] for b in obs),
                obs[-1]["close"],
                CN.ALPHA,
                values,
                d["cn_close_interval_score"],
            )
    return {"close_target": CN.NOMINAL_DAILY_CLOSE_COVERAGE, **summarize(rows, counts)}


def radar(now, market, records):
    # Reuse the native evaluator as the source admission and slot census.
    freezes, census = audit.rolling.parse_freezes(ROOT, now, now - 14 * DAY)
    require(len({x["data"]["compass_id"] for x in freezes}) == len(freezes))
    require(
        not any(
            n
            for k, n in census["excluded"].items()
            if k not in {"AFTER_REPLAY_ASOF", "OUTSIDE_14D_ISSUANCE_WINDOW"}
        )
    )
    native = RADAR.evaluate(freezes, market, now)
    slots = {}
    for e in freezes:
        f, issued = e["data"], e["issued"]
        tr = f.get("protection_tracker") or {}
        risk = tr.get("pullback_risk_state")
        if (
            risk not in RADAR.RANK
            or tr.get("data_quality") != "OK"
            or tr.get("contract") != "COMPASS_PROTECTION_TRACKER_v1"
            or f.get("data_status") != "OK"
            or not RADAR.reference_clock_valid(f, issued)
        ):
            continue
        pc = RADAR.price_only_24h_context(issued, market)
        state = RADAR.protect_review_band_state(risk, pc)[0]
        slots.setdefault(
            int(issued.timestamp()) // 43200,
            (
                issued,
                state,
                pc["price_only_5pct_drawdown_context"],
                audit.acceleration(market, issued),
            ),
        )
    require(
        len(slots)
        == native["protect_review_action_band_shadow"]["slot_census"]["slots_n"]
    )
    result = {"status": "EXPOST_ONLY", "overlapping_reports": True, "slots": len(slots)}
    for label, (h, barrier) in RADAR.HORIZONS.items():
        counts = Counter()
        groups = {
            "review": [],
            "price": [],
            "review_negative_acceleration": [],
            "paired_review": [],
            "paired_price": [],
            "paired_review_dvol_above_rv30": [],
        }
        stop = None
        for issued, state, price, acc in slots.values():
            if stop and issued < stop:
                counts["overlap"] += 1
                continue
            stop = issued + h * H
            if price is None or state == "ABSTAIN_EVIDENCE_GAP" or acc is None:
                counts["missing_input"] += 1
                continue
            outcome = RADAR.evaluate_path(issued, now, market, h, barrier)
            counts[outcome["maturity"]] += 1
            if outcome["maturity"] != "MATURED_EXPOST_ONLY":
                continue
            review = state == "PROTECT_REVIEW"
            counts["discordant"] += int(review != price)
            for k, flag in (
                ("review", review),
                ("price", price),
                ("review_negative_acceleration", review and acc < 0),
            ):
                groups[k].append(
                    (flag, outcome["hit_within_window"], outcome["lead_hours"])
                )
            prior_inputs = available(records, issued, "BTC")
            iv, rv = prior_inputs.get("DVOL"), prior_inputs.get("RV30")
            if iv is None or rv is None:
                counts["no_prior_vol_pair"] += 1
                continue
            for k, flag in (
                ("paired_review", review),
                ("paired_price", price),
                ("paired_review_dvol_above_rv30", review and iv > rv),
            ):
                groups[k].append(
                    (flag, outcome["hit_within_window"], outcome["lead_hours"])
                )
        metrics = {}
        for k, items in groups.items():
            leads = [l for alert, hit, l in items if alert and hit]
            metrics[k] = {
                "n": len(items),
                "hits": len(leads),
                "false": sum(flag and not hit for flag, hit, _ in items),
                "missed": sum(hit and not flag for flag, hit, _ in items),
                "median_lead_h": median(leads) if leads else None,
            }
        result[label] = {"counts": dict(counts), "controls": metrics}
    return result


def rebound(now):
    """Reuse the public RQS owner. Count clusters and pending/missing follow-ups only."""
    from scripts.research import rebound_quality_shadow as rqs

    paths = [
        rqs.PUBLIC_OWNER_ROOT / (now - n * DAY).strftime("%Y/%m/%Y-%m-%d.csv")
        for n in range(9)
    ]
    rows = rqs.read_public_owner(ROOT, [p for p in paths if (ROOT / p).is_file()])
    census = rqs.replay_census(rows, iso(now))
    require(
        census["evaluated_cutoffs"] == 168
        and census["official_action_permission"] == "NONE"
    )
    clusters = {}
    for gap, panel in census["cluster_sensitivity_NOT_CHOSEN_OR_CALIBRATED"].items():
        counts = {h: Counter() for h in ("6h", "24h", "72h")}
        for group in panel["groups"]:
            follow = rqs.due_only_outcome_preview(rows, group["first_utc"], iso(now))
            require(
                follow["trade_permission"] == "NONE"
                and follow["prediction_or_skill_scored"] is False
            )
            for h, count in counts.items():
                count[follow["horizons"][h]["status"]] += 1
        clusters[gap] = {"episodes": len(panel["groups"]), "follow_up": counts}
    return {
        "status": "REPLAY_COVERAGE_ONLY",
        "cutoffs": census["evaluated_cutoffs"],
        "eligible": census["eligible_complete_cutoffs"],
        "excluded": census["excluded_cutoffs_by_reason"],
        "candidate_hours": census["raw_rebound_candidate_cutoffs"],
        "overlapping_groupings": clusters,
    }


def inventory(now):
    from scripts.research import shadow_registry_weekly as sw

    reg = audit.read(sw.REGISTRY)
    sw.validate_registry(reg)
    previous = audit.read(sw.LATEST)
    sw.validate_snapshot(previous)
    require(utc(previous["generated_at_utc"]) <= now)
    known = {s["sensor_id"]: s["calibration_readiness"] for s in previous["sensors"]}
    readiness = {}
    for s in reg["sensors"]:
        for rel in s["evidence_paths"]:
            require(
                not Path(rel).is_absolute()
                and ".." not in Path(rel).parts
                and (ROOT / rel).resolve().is_relative_to(ROOT.resolve())
            )
        state = sw.evaluate_sensor(s)
        sid = s["sensor_id"]
        readiness[sid] = {
            "shape": state["calibration_readiness"],
            "last_reviewed": known.get(sid),
            "forward_enabled": s["forward_observation_enabled"],
            "missing": state["missing_path_count"],
        }
        if "entry_signal_summary" in state:
            src = state["entry_signal_summary"]
            require(utc(src["generated_at_utc"]) <= now)
            readiness[sid]["asof"] = src["generated_at_utc"]
            readiness[sid]["activations"] = src["activation_event_count"]
            readiness[sid]["matured"] = {
                h: x["matured_event_count"] for h, x in src["horizons"].items()
            }
    recovered = audit.read(sw.REGISTRY.parent / "LEGACY_RECOVERY_QUEUE.json")
    tests = Path("04_MARKET_LEARNING/forward_tests/historical_shadow_v1")
    pending = audit.read(tests / "PROSPECTIVE_TEST_REGISTRY.json")
    blockers = audit.read(tests / "SOURCE_ACQUISITION_BLOCKERS.json")
    for doc in (recovered, pending, blockers):
        require(
            doc["authority"] == "RESEARCH_ONLY_NON_CANONICAL"
            and doc.get("automatic_rule_changes", False) is False
        )
    cross = sw.cross_domain.build(ROOT, now)
    return {
        "status": "INVENTORY_ONLY",
        "accepted_week": previous["week"],
        "current_week": now.strftime("%G-W%V"),
        "registered": readiness,
        "removed_since_review": sorted(known.keys() - readiness.keys()),
        "legacy_queue_size": len(recovered["candidates"]),
        "legacy_p0": [
            s["sensor_id"] for s in recovered["candidates"] if s["priority"] == "P0"
        ],
        "registered_recovery": {s["sensor_id"]: s["status"] for s in pending["tests"]},
        "source_gate_open": blockers["activation_allowed"] is True,
        "source_gaps": {
            s["field_id"]: s["status"] for s in blockers["blocking_fields"]
        },
        "owner_source_status": {
            lane["lane_id"]: lane["source_status"] for lane in cross["lanes"]
        },
    }


def _tenors(asset, observed, legs):
    """Report the nearest calendar legs. No interpolation or substitution."""
    require(isinstance(legs, list) and 0 < len(legs) <= 60)
    chain = {}
    for leg in legs:
        expiry = utc(leg["expiration_timestamp_utc"])
        require(expiry not in chain and expiry.time() == dt.time(8))
        days = (expiry - observed) / DAY
        keys = (
            "days_to_expiry",
            "put_90m_mark_iv",
            "call_110m_mark_iv",
            "put_90m_actual_moneyness",
            "call_110m_actual_moneyness",
            "moneyness_skew_points",
        )
        for field in keys:
            value = leg[field]
            require(type(value) in (int, float) and math.isfinite(value))
            require(field == "moneyness_skew_points" or value > 0)
        require(
            1 <= leg["days_to_expiry"] <= 60
            and abs(days - leg["days_to_expiry"]) <= 0.000051
        )
        month = "JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split()[
            expiry.month - 1
        ]
        date = f"{expiry.day}{month}{expiry.year % 100:02d}"
        for prefix, kind in (("put_90m", "P"), ("call_110m", "C")):
            name, maturity, strike, side = leg[prefix + "_instrument"].split("-")
            require((name, maturity, side) == (asset, date, kind))
            require(
                re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", strike)
                and 0 < float(strike) < math.inf
            )
        iv_difference = leg["put_90m_mark_iv"] - leg["call_110m_mark_iv"]
        require(abs(iv_difference - leg["moneyness_skew_points"]) <= 0.00000051)
        chain[expiry] = leg

    result = {}
    for days in (7, 30):
        target = observed + days * DAY
        expiry = min(chain, key=lambda x: (abs(x - target), x))
        leg = chain[expiry]
        put, call = leg["put_90m_actual_moneyness"], leg["call_110m_actual_moneyness"]
        result[f"{days}d"] = {
            "expiry_utc": iso(expiry),
            "offset_hours": round((expiry - target) / H, 6),
            "put_moneyness": put,
            "call_moneyness": call,
            "within_window": abs(expiry - target) <= DAY
            and 0.88 <= put <= 0.92
            and 1.08 <= call <= 1.12,
        }
    return result


def skew_health(now, *, capture=False):
    # Existing public passive pilot only. Never inspect a restricted chain or score skew.
    from scripts.daily_capture import pullback_forensics_collector as pilot

    base = ROOT / "03_DAILY_CAPTURE_LOGS/pullback_forensics"
    latest = base / "LATEST.json"
    require(
        latest.resolve() == latest.absolute()
        and latest.is_file()
        and latest.stat().st_size <= 1_000_000
    )
    raw = latest.read_bytes()
    doc = json.loads(raw, object_pairs_hook=audit.unique)
    observed = utc(doc["observed_at_utc"])
    require(re.fullmatch(r"pfr-[0-9]+-[0-9]+", doc["run_id"]))
    source = (
        base
        / observed.strftime("runs/%Y/%m/%d")
        / doc["run_id"]
        / "PULLBACK_FORENSICS.json"
    )
    require(
        source.resolve() == source.absolute()
        and source.is_file()
        and source.stat().st_size <= 1_000_000
    )
    require(source.read_bytes() == raw)
    digest = doc.pop("payload_sha256")
    require(
        digest == pilot.sha256_bytes(pilot.canonical_bytes(doc))
        and doc["contract"] == "PULLBACK_FORENSICS_PASSIVE_CAPTURE_v1"
        and doc["authority"] == pilot.AUTHORITY
    )
    age = (now - observed) / H
    require(0 <= age <= 24)
    health, nearest = {}, {}
    for asset in CN.ASSETS:
        entry = doc["lane2b_moneyness_skew"][asset]
        require(
            entry["status"] == "PASS"
            and entry["method"] == "MONEYNESS_BUCKET_SKEW_NOT_25_DELTA"
        )
        for key, suffix in (
            ("summary", f"get_book_summary_by_currency?currency={asset}&kind=option"),
            (
                "instruments",
                f"get_instruments?currency={asset}&kind=option&expired=false",
            ),
        ):
            receipt = entry["source_receipts"][key]
            require(observed <= utc(receipt["retrieved_at_utc"]) <= now)
            require(
                receipt["http_status"] == 200
                and receipt["url"] == pilot.DERIBIT + "/public/" + suffix
            )
            require(
                type(receipt["payload_bytes"]) is int and receipt["payload_bytes"] > 0
            )
            require(re.fullmatch(r"[a-f0-9]{64}", receipt["payload_sha256"]))
        nearest[asset] = _tenors(asset, observed, entry["expiries_1_to_60d"])
        health[asset] = len(entry["expiries_1_to_60d"])
    if capture:
        return doc, digest
    return {
        "status": "COVERAGE_ONLY",
        "age_hours": round(age, 2),
        "expiries": health,
        "asof_capture_utc": doc["observed_at_utc"],
        "method": "MONEYNESS_BUCKET_SKEW_NOT_25_DELTA",
        "nearest": nearest,
        "common_expiry_coverage": {
            h: all(v[h]["within_window"] for v in nearest.values())
            and len({v[h]["expiry_utc"] for v in nearest.values()}) == 1
            for h in ("7d", "30d")
        },
        "source_sha256": digest,
    }


SEVEN_TITLE = "## Rolling14 seven-day interval protocol, amendment to #2551 and #2555"
SEVEN_SHA = "6c6c934a449cf68d394d9d77e7089213e5224e3e4b2577064c2ed8a995699a8e"


def _seven_options(now, anchor):
    # Reuse the public pilot's archived pointer, digest, URL, status and leg gates.
    doc, digest = skew_health(now, capture=True)
    observed = utc(doc["observed_at_utc"])
    evidence = {
        "observed_at_utc": doc["observed_at_utc"],
        "run_id": doc["run_id"],
        "source_sha256": digest,
    }
    if anchor - observed > DAY:
        return {**evidence, "status": "ABSTAIN_AGE"}
    chains = {}
    requests = {}
    for asset in CN.ASSETS:
        entry = doc["lane2b_moneyness_skew"][asset]
        requests[asset] = {k: entry["source_receipts"][k]["retrieved_at_utc"]
                           for k in ("summary", "instruments")}
        chains[asset] = {utc(v["expiration_timestamp_utc"]): v
                         for v in entry["expiries_1_to_60d"]}
    evidence["request_started_utc"] = requests
    common = chains["BTC"].keys() & chains["ETH"].keys()
    target = anchor + 7 * DAY
    left = max((x for x in common if x < target), default=None)
    right = min((x for x in common if target < x), default=None)
    if left is None or right is None:
        return {**evidence, "status": "ABSTAIN_BRACKET"}
    evidence["offset_hours"] = [(x - target) / H for x in (left, right)]
    if right - left > 7 * DAY:
        return {**evidence, "status": "ABSTAIN_DISTANCE"}
    weight = (target - left) / (right - left)
    q = {}
    for asset, chain in chains.items():
        total = 0.0
        for expiry, share in ((left, 1 - weight), (right, weight)):
            leg = chain[expiry]
            if not (0.88 <= leg["put_90m_actual_moneyness"] <= 0.92
                    and 1.08 <= leg["call_110m_actual_moneyness"] <= 1.12):
                return {**evidence, "status": "ABSTAIN_LEGS"}
            variance = ((leg["put_90m_mark_iv"] / 100) ** 2
                        + (leg["call_110m_mark_iv"] / 100) ** 2) / 2
            total += share * ((expiry - anchor) / H) * variance / 8760
        require(math.isfinite(total) and total > 0)
        q[asset] = math.sqrt(total)
    return {**evidence, "status": "FROZEN", "q": q}


def _seven_scale(vol):
    if vol is not None and math.isfinite(vol) and vol > 0:
        return vol * math.sqrt(168 / 8760)
    return None


def freeze_seven(now, market, tapes, completed, registry, reads):
    """Fixed pre-issue width terms, never outcomes. Admission needs later main proof."""
    require(registry.count(SEVEN_TITLE) == 1)
    section = SEVEN_TITLE + registry.split(SEVEN_TITLE)[1].split("\n## ")[0]
    require(LIVE.K.sha256_bytes(section.strip().encode()) == SEVEN_SHA)
    anchor = now.replace(hour=0, minute=0, second=0, microsecond=0) + DAY
    closed = now.replace(minute=0, second=0, microsecond=0) - H
    require(now <= completed < anchor and anchor - closed <= 30 * H)
    checkout = audit.a._git(ROOT, "rev-parse", "HEAD")
    require(re.fullmatch(r"[a-f0-9]{40}", checkout))
    controls, tape_digests = {}, {}
    lag = anchor - 7 * DAY
    for asset in CN.ASSETS:
        tape_data = tapes[asset]
        rv = inputs(now, asset, market, tapes)["RV30"]
        delayed = audit.dvol(tape_data, lag)
        controls[asset] = {"RV30": _seven_scale(rv), "DVOL_lag7": _seven_scale(delayed)}
        if delayed is not None:
            receipt = reads[asset]
            require(now <= utc(receipt["request_started_utc"])
                    <= utc(receipt["body_read_utc"]) <= completed)
            require(re.fullmatch(r"[a-f0-9]{64}", receipt["sha256"]))
            key = str(int((lag - H).timestamp()) * 1000)
            tape_digests[asset] = CN.digest([asset, key, tape_data[key]])
    return {
        "method": "R14-7D-1",
        "method_sha256": SEVEN_SHA,
        "checkout": checkout,
        "status": "PENDING_MAIN_PROOF",
        "decision": "INSUFFICIENT_EVIDENCE",
        "issue_hour_utc": iso(anchor),
        "target_end_utc": iso(anchor + 7 * DAY),
        "rv_close_utc": iso(closed),
        "lag_close_utc": iso(lag),
        "tapes_read_by_utc": completed.isoformat(),
        "dvol_receipts": reads,
        "lag_bar_sha256": tape_digests,
        "controls": controls,
        "options": guarded(_seven_options, now, anchor),
    }


def registration(text):
    # Pin only this observer. Unrelated registry entries can still be appended.
    marker = "## Rolling14 daily width observation, supplemental to T14, CN and #1553"
    require(text.count(marker) == 1 and text.count("test_id: " + CONTRACT) == 1)
    section = text.split(marker)[1].split("\n## ")[0].strip()
    require(
        LIVE.K.sha256_bytes(section.encode())
        == "bddc1e3dd9d69f0ef20d93e4d6231499a42830143cabd60a2ab74b0ff17ac78d"
    )


def recovery_coverage(now, archive, cn):
    from research.pullback_forensics.sensor_observations import observe

    return observe(ROOT, now, archive, cn)


def run(now):
    registry = (ROOT / LIVE.REGISTRY).read_text(encoding="utf-8")
    registration(registry)
    market, _, quality = audit.rolling.load_market(ROOT, now - 63 * DAY, now)
    reads = {}
    tapes = {a: guarded(tape, a, now, reads) for a in CN.ASSETS}
    seven = guarded(freeze_seven, now, market, tapes, dt.datetime.now(UTC), registry, reads)
    marks = {a: fingerprints(now, a, inputs(now, a, market, tapes)) for a in CN.ASSETS}
    records, census = history(now, market, tapes)
    cn = guarded(weekly, now, records)
    archive = guarded(inventory, now)
    return {
        "contract": CONTRACT,
        "promotion": False,
        "trading": False,
        "first_known_verified": False,
        "clock": "PRE_ISSUE_MAIN_COMMIT_DAILY_INPUTS_MAX_BAR_AGE_30H",
        "status": "RESEARCH_ONLY",
        "fingerprints": marks,
        "seven_day_width": seven,
        "provider_bars": {
            a: len(data) if "status" not in data else None for a, data in tapes.items()
        },
        "price_quality": quality,
        "history": census,
        "source_blobs": [r[3] for r in records if r[3]],
        "t14": guarded(retrospective, now, records),
        "cn": cn,
        "radar": guarded(radar, now, market, records),
        "archive": archive,
        "recovery_coverage": guarded(recovery_coverage, now, archive, cn),
        "rebound": guarded(rebound, now),
        "public_moneyness_skew": guarded(skew_health, now),
    }


if __name__ == "__main__":
    print(json.dumps(run(utc(sys.argv[1])), allow_nan=False, sort_keys=True))

#!/usr/bin/env python3
"""Kompas live retrospective calibration (Active Test Registry T14, KOMPAS_LIVE_PATH_CALIBRATION_V1).

Owner decision 2026-11-30, Bridge #173 comment 7285143735 ("Ja, scor live"); AGENTS.md section 4.
Research calibration, not authority: no number here reaches a trade, decision or promotion lane.

What it does. After a target UTC day has fully closed, each live-path snapshot remembered in
KOMPAS_LIVE_WEEK_MEMORY_v1 is scored once on that day, per asset:
  * direction: the remembered Challenger B p_up against 1[close > P0], Brier by the imported Challenger B
    scorer (B.score), baseline 0.25;
  * interval: the remembered live frame (Challenger A range family, q 0.5) by Challenger A's own
    interval_score at alpha 0.5 normalized by P0, and its range coverage (A.realized census);
  * the frozen weekly forecast's day direction and band on the same asset-day, where the freeze exists.
Nothing is recomputed from the snapshot: P0, p_up and the frame are the remembered numbers.

Point-in-time rules (each one has a red test in tests/cycle_navigator/test_kompas_live_calibration.py):
  * no backfill: the first scoring run writes REGISTRATION_FLOOR.json once; earlier snapshots never score;
  * only snapshots issued before the target close; only after the close; only bars closed by the clock;
  * exactly once per (snapshot, target day); append-only, hash-chained score ledger next to the memory;
  * a score is written within A.SCORE_FIRST_MATURITY_GRACE of the close or never (then an abstention);
  * abstentions are mechanical and verified, so a bad result cannot be hidden by abstaining;
  * a late, duplicate, premature, out-of-order or tampered row, or a broken memory chain, refuses the
    whole run and nothing is appended.

Writes happen only from the producer's --remember run (real clock). The Pages build only reads and
publishes aggregates (no per-row probabilities) in kompas-live-week.json. Stdlib only.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "research"))
import task2_challenger_a_sqrt_t_vol_band_v1 as A  # noqa: E402  (registered Challenger A, imported, not forked)
import task2_challenger_b_kompas_tilt_v1 as B  # noqa: E402  (registered Challenger B scorer, imported, not forked)

try:
    from scripts.cycle_navigator import build_kompas_live_path as K
except ModuleNotFoundError:  # run as a script from the repository root
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import build_kompas_live_path as K  # noqa: E402

TEST_ID = "KOMPAS_LIVE_PATH_CALIBRATION_V1"
SCORE_CONTRACT = "KOMPAS_LIVE_CALIBRATION_SCORE_v1"
FLOOR_CONTRACT = "KOMPAS_LIVE_CALIBRATION_FLOOR_v1"
SUMMARY_CONTRACT = "KOMPAS_LIVE_CALIBRATION_SUMMARY_v1"
LABEL = "research calibration, not authority"
DECISION_SOURCE = "OWNER_DECISION_2026_11_30_BRIDGE_173_COMMENT_7285143735"
REGISTRY = "06_RESEARCH_LAB/forward_tests/2026-07-10__active-test-registry__canonical.md"
SCORE_DIR = K.MEMORY_DIR + "/calibration"
FLOOR_PATH = SCORE_DIR + "/REGISTRATION_FLOOR.json"
SETTLEMENT_PATH = SCORE_DIR + "/SETTLEMENT.jsonl"
SETTLEMENT_CONTRACT = "KOMPAS_LIVE_CALIBRATION_SETTLEMENT_v1"
SCORE_GENESIS = "0" * 64
GRACE = A.SCORE_FIRST_MATURITY_GRACE
MIN_BARS = A.PARAMS["min_scored_bars_per_day"]
BASELINE_BRIER = B.PARAMS["baseline_brier"]
INTERVAL_ALPHA = 0.5  # the live frame is Challenger A's range family at q = 0.5, a nominal 50 % band
SCAN_BACK = (K.MAX_HORIZON_DAYS + 1) * K.DAY + GRACE  # outcome-bar window only; never a work bound
MIN_N = {"week_clusters": B.DECISION["confirmatory_week_clusters"], "distinct_target_asset_days": 100}
REQUIRED_REGISTRY_TOKENS = (
    f"test_id: {TEST_ID}",
    "status: REGISTERED_RETROSPECTIVE_CALIBRATION",
    "start: FIRST_MEMORY_SNAPSHOT_AT_OR_AFTER_THE_REGISTRATION_FLOOR_NO_BACKFILL",
    "benchmark: NO_SKILL_DIRECTION_PROBABILITY_0_50_BRIER_0_25",
    "secondary_benchmark: FROZEN_WEEKLY_FORECAST_DAY_DIRECTION_SAME_ASSET_DAY",
    "memory_ledger: 05_CYCLE_NAVIGATOR/kompas_live_week_memory/",
    "score_ledger: 05_CYCLE_NAVIGATOR/kompas_live_week_memory/calibration/",
    "validator_path: scripts/cycle_navigator/kompas_live_calibration.py",
    "scorer_path: scripts/research/task2_challenger_b_kompas_tilt_v1.py",
    "authority: RESEARCH_CALIBRATION_ONLY_NO_DECISION_NO_TRADING_NO_PROMOTION",
)
SCORED = "SCORED"
ABSTAIN_SHORT = "ABSTAIN_SHORT_FIRST_DAY"
ABSTAIN_LATE = "ABSTAIN_NOT_SCORED_WITHIN_GRACE"
NO_PROBABILITY = "NO_MODEL_PROBABILITY"
TIE = "TIE_CLOSE_AT_P0"
STATUSES = (SCORED, ABSTAIN_SHORT, ABSTAIN_LATE, NO_PROBABILITY, TIE)
AUTHORITY = {"research_calibration_only": True, "decision_authority": False, "trading": False,
             "promotion": False, "official_forecast": False, "label": LABEL}


class CalibrationRejected(Exception):
    """A registration, ledger or point-in-time rule is broken; nothing is written."""


def utc(value: Any) -> dt.datetime:
    try:
        return K.utc(value)
    except (ValueError, TypeError):
        raise CalibrationRejected("ROW_CLOCK") from None


def ceil_hour(t: dt.datetime) -> dt.datetime:
    f = t.replace(minute=0, second=0, microsecond=0)
    return f if f == t else f + K.HOUR


def row_sha(row: dict) -> str:
    return K.digest({k: v for k, v in row.items() if k != "row_sha256"})


def score_path(root: Path, week_of: dt.datetime) -> Path:
    """One score file per memory week file, same name: scores of the snapshots remembered that week."""
    year, week, _ = week_of.isocalendar()
    return Path(root) / SCORE_DIR / f"{year}" / f"W{week:02d}.jsonl"


# ------------------------------------------------------------- registration

def validate_registry_text(text: str) -> str:
    blocks = [b for b in re.findall(r"```yaml\s*\n(.*?)```", text, re.S)
              if re.search(rf"^test_id: {TEST_ID}\s*$", b, re.M)]
    if len(blocks) != 1:
        raise CalibrationRejected("NOT_REGISTERED:BINDING_MISSING_OR_AMBIGUOUS")
    for token in REQUIRED_REGISTRY_TOKENS:
        if token not in blocks[0]:
            raise CalibrationRejected("NOT_REGISTERED:TOKEN_MISSING:" + token.split(":")[0])
    return blocks[0]


def validate_registry(root: Path) -> str:
    path = Path(root) / REGISTRY
    if not path.is_file():
        raise CalibrationRejected("NOT_REGISTERED:REGISTRY_MISSING")
    return validate_registry_text(path.read_text(encoding="utf-8"))


def read_floor(root: Path) -> dict | None:
    path = Path(root) / FLOOR_PATH
    if not path.is_file():
        return None
    try:
        floor = json.loads(path.read_text(encoding="utf-8"))
        ok = (floor.get("contract") == FLOOR_CONTRACT and floor.get("test_id") == TEST_ID
              and floor.get("floor_sha256") == K.digest({k: v for k, v in floor.items() if k != "floor_sha256"}))
        K.utc(floor["eligible_from_utc"])
    except (ValueError, KeyError, TypeError, AttributeError):
        ok = False
    if not ok:
        raise CalibrationRejected("FLOOR_INVALID")
    return floor


def new_floor(now: dt.datetime, binding: str) -> dict:
    floor = {"contract": FLOOR_CONTRACT, "test_id": TEST_ID, "decision_source": DECISION_SOURCE,
             "eligible_from_utc": K.iso(now), "registry_path": REGISTRY,
             "registry_binding_sha256": K.sha256_bytes(binding.encode("utf-8")),
             "rule": "memory snapshots issued before eligible_from_utc are never scored (no backfill)",
             "authority": AUTHORITY}
    floor["floor_sha256"] = K.digest(floor)
    return floor


# ------------------------------------------------------------- outcome data

def load_bars(root: Path, now: dt.datetime) -> dict:
    """Challenger A's own hourly census for the scoring window, restricted to bars closed by `now`."""
    try:
        bars = A.load_hourly(Path(root), now - SCAN_BACK - 2 * K.DAY, now)
    except ValueError as exc:
        raise CalibrationRejected("HOURLY_SOURCE_INVALID:" + str(exc)[:80]) from None
    return {t: r for t, r in bars.items() if t + K.HOUR <= now}


def b_brier(week: str, items: list[tuple[str, float, dt.datetime, dt.datetime, float]], bars: dict) -> dict:
    """{asset: (status, up, brier)} from the registered Challenger B scorer, B.score, unchanged.

    items: (asset, P0, scored_from, end, probability). The probability is placed in B's own issuance
    shape (one day per asset) so the score is B's arithmetic and B's abstention rules, not a copy.
    """
    issuance = {"contract": B.CONTRACT, "week": week,
                "assets": {asset: {"P0": p0, "days": [{"day": 1, "scored_from_utc": K.iso(start),
                                                       "end_utc": K.iso(end), "p_up": p}]}
                           for asset, p0, start, end, p in items}}
    issuance["issuance_sha256"] = B._digest(issuance)
    scored = B.score(issuance, bars)
    out = {r["asset"]: (SCORED, r["up"], r["brier"]) for r in scored["rows"]}
    out.update({r["asset"]: (r["status"], None, None) for r in scored["abstentions"]})
    return out


def freeze_for(root: Path, end: dt.datetime, cache: dict) -> tuple[dict | None, dict, int]:
    """The frozen weekly forecast of the target day's ISO week, its provenance and the day index (1..7).

    Provenance is Challenger A's own A.first_in_main: the path's single first-parent introduction on
    local main (complete history), unchanged since, with the working bytes equal to those first-main
    bytes. Anything else is FROZEN_PROVENANCE_UNVERIFIED and never compared. Codex 4745111881.
    """
    start = end - K.DAY
    year, week, weekday = start.isocalendar()
    if (year, week) not in cache:
        rel = A.FREEZE_PATH.format(year=year, week=week)
        path = Path(root) / rel
        doc, info = None, {"status": "NO_FROZEN_WEEKLY_FORECAST"}
        if path.is_file():
            info = {"status": "FROZEN_PROVENANCE_UNVERIFIED"}
            try:
                proof = A.first_in_main(Path(root), rel)
                original = subprocess.run(["git", "-C", str(root), "show", proof["first_main_commit"] + ":" + rel],
                                          check=True, capture_output=True).stdout
                if proof["current_main_blob_sha"] == proof["first_main_blob_sha"] and path.read_bytes() == original:
                    parsed = json.loads(original)
                    if isinstance(parsed, dict):
                        doc = parsed
                        info = {"status": "VERIFIED", "sha256": K.sha256_bytes(original),
                                "first_main_commit": proof["first_main_commit"],
                                "first_main_utc": proof["first_main_utc"]}
            except (ValueError, OSError, subprocess.CalledProcessError):
                doc = None
        cache[(year, week)] = (doc, info)
    doc, info = cache[(year, week)]
    return doc, info, weekday


def frozen_point(freeze: dict | None, info: dict, start: dt.datetime, asset: str,
                 day: int) -> tuple[str, float | None, tuple | None]:
    if freeze is None:
        return info["status"], None, None
    if utc(info["first_main_utc"]) >= start:  # must exist on main before the scored window opens
        return "FROZEN_PUBLISHED_AFTER_WINDOW_START", None, None
    if (freeze.get("price_quote") or {}).get(asset) != K.QUOTE:
        return "NOT_COMPARABLE_QUOTE", None, None
    points = ((freeze.get("daily_price_path") or {}).get(asset) or {}).get("points") or []
    close = next((K.positive(p.get("expected_close")) for p in points if p.get("day") == day), None)
    if close is None:
        return "NO_FROZEN_DAY", None, None
    return "COMPARED", close, A.cn_bands(freeze, asset).get(day)


def frozen_direction(expected_close: float, p0: float) -> float:
    return 1.0 if expected_close > p0 else (0.0 if expected_close < p0 else 0.5)


def live_interval(day: dict, p0: float, close: float, low: float, high: float) -> dict:
    lo, hi = K.positive(day.get("lo")), K.positive(day.get("hi"))
    if lo is None or hi is None or lo > hi:
        return {"interval_score": None, "range_covered": None}
    return {"interval_score": round(A.interval_score(lo, hi, close, INTERVAL_ALPHA) / p0, 8),
            "range_covered": int(lo <= low and high <= hi)}


def snapshot_day(snap: dict, asset: str, end: str) -> dict | None:
    return next((d for d in snap["assets"][asset]["days"] if d["end_utc"] == end), None)


def target_ends(snap: dict) -> list[str]:
    return sorted({d["end_utc"] for a in snap["assets"].values() for d in a["days"]})


# ------------------------------------------------------------- scoring one key

def score_key(root: Path, snap: dict, end_s: str, now: dt.datetime, bars: dict, cache: dict) -> dict | None:
    """The score row of one (snapshot, target day), or None while the census is pending inside grace."""
    end, issued = utc(end_s), utc(snap["issued_at_utc"])
    start = max(end - K.DAY, ceil_hour(issued))
    late = now > end + GRACE
    freeze, freeze_info, k = freeze_for(root, end, cache)
    assets: dict[str, dict] = {}
    to_brier, frozen_brier = [], []
    for asset in sorted(snap["assets"]):
        a = snap["assets"][asset]
        day = snapshot_day(snap, asset, end_s)
        if day is None:
            continue
        if late:
            assets[asset] = {"status": ABSTAIN_LATE}
            continue
        if (end - start) / K.HOUR < MIN_BARS:
            assets[asset] = {"status": ABSTAIN_SHORT}
            continue
        real = A.realized(bars, asset, start, end)
        if real is None:
            return None  # the census may still complete inside the grace window; never a partial day
        p0 = a["p0"]
        entry = {"status": NO_PROBABILITY, "close": real["close"], "low": real["low"], "high": real["high"]}
        entry.update(live_interval(day, p0, real["close"], real["low"], real["high"]))
        status, expected, band = frozen_point(freeze, freeze_info, start, asset, k)
        fz: dict[str, Any] = {"status": status}
        if status == "COMPARED":
            fz["expected_close"] = expected
            direction = frozen_direction(expected, p0)
            fz["direction"] = direction
            frozen_brier.append((asset, p0, start, end, direction))
            if band:
                fz["band"] = [band[0], band[1]]
                fz["interval_score"] = round(A.interval_score(band[0], band[1], real["close"], INTERVAL_ALPHA) / p0, 8)
        entry["frozen_weekly"] = fz
        if day.get("challenger_b_p_up") is not None:
            to_brier.append((asset, p0, start, end, day["challenger_b_p_up"]))
        assets[asset] = entry
    if not assets:
        return None
    for asset, (status, up, brier) in (b_brier(snap["iso_week"], to_brier, bars) if to_brier else {}).items():
        assets[asset]["status"] = status
        if status == SCORED:
            assets[asset].update(up=up, brier=brier)
    for asset, (status, _up, brier) in (b_brier(snap["iso_week"], frozen_brier, bars) if frozen_brier else {}).items():
        if status == SCORED:
            assets[asset]["frozen_weekly"]["brier"] = brier
    return {"contract": SCORE_CONTRACT, "test_id": TEST_ID,
            "snapshot": {"iso_week": snap["iso_week"], "issue_hour_utc": snap["issue_hour_utc"],
                         "issued_at_utc": snap["issued_at_utc"], "row_sha256": snap["row_sha256"]},
            "target_end_utc": end_s, "scored_from_utc": K.iso(start), "scored_at_utc": K.iso(now),
            "frozen_weekly_day": k if freeze is not None else None,
            "frozen_weekly_sha256": freeze_info.get("sha256"),
            "frozen_weekly_first_main_commit": freeze_info.get("first_main_commit"),
            "frozen_weekly_first_main_utc": freeze_info.get("first_main_utc"),
            "assets": assets}


# ------------------------------------------------------------- verification

def _close(a: Any, b: Any) -> bool:
    return isinstance(a, (int, float)) and isinstance(b, (int, float)) and abs(a - b) <= 1e-9


def _verify_asset(e: dict, day: dict, p0: float, end: dt.datetime, start: dt.datetime, at: dt.datetime) -> None:
    status = e.get("status")
    if status not in STATUSES:
        raise CalibrationRejected("ROW_STATUS")
    if status == ABSTAIN_LATE:
        if at <= end + GRACE:
            raise CalibrationRejected("ABSTAIN_BEFORE_GRACE")
        return
    if at > end + GRACE:
        raise CalibrationRejected("LATE_SCORE")
    if status == ABSTAIN_SHORT:
        if (end - start) / K.HOUR >= MIN_BARS:
            raise CalibrationRejected("ABSTAIN_NOT_MECHANICAL")
        return
    close, low, high = e.get("close"), e.get("low"), e.get("high")
    if not all(isinstance(x, (int, float)) and x > 0 for x in (close, low, high)) or not low <= close <= high:
        raise CalibrationRejected("SCORE_ARITHMETIC")
    p = day.get("challenger_b_p_up")
    if status == NO_PROBABILITY and p is not None:
        raise CalibrationRejected("ABSTAIN_NOT_MECHANICAL")
    if status == TIE and (p is None or close != p0):
        raise CalibrationRejected("ABSTAIN_NOT_MECHANICAL")
    if status == SCORED:
        if p is None or close == p0:
            raise CalibrationRejected("SCORE_ARITHMETIC")
        up = 1 if close > p0 else 0
        # B's registered arithmetic, re-checked on the stored outcome (B.score produced the number).
        if e.get("up") != up or not _close(e.get("brier"), round((p - up) ** 2, 8)):
            raise CalibrationRejected("SCORE_ARITHMETIC")
    want = live_interval(day, p0, close, low, high)
    if want["range_covered"] != e.get("range_covered") or not (
            want["interval_score"] == e.get("interval_score") or _close(want["interval_score"], e.get("interval_score"))):
        raise CalibrationRejected("SCORE_ARITHMETIC")
    fz = e.get("frozen_weekly") or {}
    if fz.get("status") == "COMPARED":
        expected = fz.get("expected_close")
        if not isinstance(expected, (int, float)) or fz.get("direction") != frozen_direction(expected, p0):
            raise CalibrationRejected("SCORE_ARITHMETIC")
        if "brier" in fz:
            if close == p0 or not _close(fz["brier"], round((fz["direction"] - (1 if close > p0 else 0)) ** 2, 8)):
                raise CalibrationRejected("SCORE_ARITHMETIC")
        if "band" in fz:
            lo, hi = fz["band"]
            if not _close(fz.get("interval_score"), round(A.interval_score(lo, hi, close, INTERVAL_ALPHA) / p0, 8)):
                raise CalibrationRejected("SCORE_ARITHMETIC")


def verify_scores(rows: list[dict], iso_week: str, memory_rows: list[dict], eligible_from: dt.datetime) -> None:
    """Raise CalibrationRejected unless rows are one untampered, forward, exactly-once, point-in-time chain."""
    memory = {m["row_sha256"]: m for m in memory_rows}
    prev_sha, prev_at, seen = SCORE_GENESIS, None, set()
    for i, row in enumerate(rows):
        if not isinstance(row, dict) or row.get("contract") != SCORE_CONTRACT or row.get("test_id") != TEST_ID:
            raise CalibrationRejected("ROW_CONTRACT")
        if row.get("seq") != i or row.get("prev_row_sha256") != prev_sha or row.get("row_sha256") != row_sha(row):
            raise CalibrationRejected("CHAIN_BROKEN")
        snap = row.get("snapshot") or {}
        if snap.get("iso_week") != iso_week:
            raise CalibrationRejected("ROW_WEEK")
        m = memory.get(snap.get("row_sha256"))
        if m is None:
            raise CalibrationRejected("UNKNOWN_SNAPSHOT")
        if (m["issue_hour_utc"], m["issued_at_utc"]) != (snap.get("issue_hour_utc"), snap.get("issued_at_utc")):
            raise CalibrationRejected("SNAPSHOT_MISMATCH")
        issued, end, at = utc(snap["issued_at_utc"]), utc(row.get("target_end_utc")), utc(row.get("scored_at_utc"))
        if issued < eligible_from:
            raise CalibrationRejected("PRE_REGISTRATION_SNAPSHOT")
        if issued >= end:
            raise CalibrationRejected("LATE_SNAPSHOT")
        if at < end:
            raise CalibrationRejected("PREMATURE_SCORE")
        key = (snap["row_sha256"], row["target_end_utc"])
        if key in seen:
            raise CalibrationRejected("DUPLICATE_SCORE")
        if prev_at is not None and at < prev_at:
            raise CalibrationRejected("NOT_FORWARD")
        start = max(end - K.DAY, ceil_hour(issued))
        if row.get("scored_from_utc") != K.iso(start):
            raise CalibrationRejected("SCORE_WINDOW")
        expected_assets = {a for a in m["assets"] if snapshot_day(m, a, row["target_end_utc"]) is not None}
        if not expected_assets or set(row.get("assets") or {}) != expected_assets:
            raise CalibrationRejected("ASSET_SET")
        compared = any((e.get("frozen_weekly") or {}).get("status") == "COMPARED"
                       for e in (row.get("assets") or {}).values() if isinstance(e, dict))
        if compared:
            try:
                first_main = K.utc(row.get("frozen_weekly_first_main_utc"))
            except (ValueError, TypeError):
                raise CalibrationRejected("FROZEN_NOT_PRE_OUTCOME") from None
            if first_main >= start or not row.get("frozen_weekly_first_main_commit") or not row.get("frozen_weekly_sha256"):
                raise CalibrationRejected("FROZEN_NOT_PRE_OUTCOME")
        for asset in sorted(expected_assets):
            _verify_asset(row["assets"][asset], snapshot_day(m, asset, row["target_end_utc"]),
                          m["assets"][asset]["p0"], end, start, at)
        seen.add(key)
        prev_sha, prev_at = row["row_sha256"], at


def read_scores(path: Path, iso_week: str, memory_rows: list[dict], eligible_from: dt.datetime) -> list[dict]:
    if not path.is_file():
        return []
    try:
        rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    except (ValueError, UnicodeDecodeError):
        raise CalibrationRejected("SCORE_LEDGER_UNPARSABLE") from None
    verify_scores(rows, iso_week, memory_rows, eligible_from)
    return rows


def read_memory(root: Path, monday: dt.datetime) -> tuple[str, list[dict]]:
    year, week, _ = monday.isocalendar()
    iso_week = f"{year}-W{week:02d}"
    try:
        return iso_week, K.read_memory(K.memory_path(Path(root), monday), iso_week)
    except K.MemoryRejected as exc:
        raise CalibrationRejected("MEMORY_INVALID:" + str(exc)) from None


# ------------------------------------------------------------- settlement (resume from ledger state)

def unresolved_keys(memory_rows: list[dict], rows: list[dict], eligible_from: dt.datetime) -> list[tuple[str, str]]:
    """Eligible (snapshot, target day) keys with neither a score nor a mechanical abstention yet.

    A key of a snapshot issued at or after its target close is refused, never scored, so it is not open."""
    done = {(r["snapshot"]["row_sha256"], r["target_end_utc"]) for r in rows}
    out = []
    for snap in memory_rows:
        issued = utc(snap["issued_at_utc"])
        if issued < eligible_from:
            continue
        for end_s in target_ends(snap):
            if (snap["row_sha256"], end_s) not in done and issued < utc(end_s):
                out.append((snap["row_sha256"], end_s))
    return out


def read_settlement(root: Path) -> list[dict]:
    """Append-only, hash-chained log of memory weeks whose every key is resolved. Codex 4745725658."""
    path = Path(root) / SETTLEMENT_PATH
    if not path.is_file():
        return []
    try:
        rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    except (ValueError, UnicodeDecodeError):
        raise CalibrationRejected("SETTLEMENT_CHAIN_BROKEN") from None
    prev, weeks = SCORE_GENESIS, set()
    for i, row in enumerate(rows):
        if (not isinstance(row, dict) or row.get("contract") != SETTLEMENT_CONTRACT or row.get("test_id") != TEST_ID
                or row.get("seq") != i or row.get("prev_row_sha256") != prev or row.get("row_sha256") != row_sha(row)
                or not re.fullmatch(r"\d{4}-W\d{2}", str(row.get("iso_week"))) or row["iso_week"] in weeks):
            raise CalibrationRejected("SETTLEMENT_CHAIN_BROKEN")
        weeks.add(row["iso_week"])
        prev = row["row_sha256"]
    return rows


def settlement_row(prev: list[dict], iso_week: str, rows: list[dict], now: dt.datetime) -> dict:
    row = {"contract": SETTLEMENT_CONTRACT, "test_id": TEST_ID, "seq": len(prev),
           "prev_row_sha256": prev[-1]["row_sha256"] if prev else SCORE_GENESIS, "iso_week": iso_week,
           "settled_at_utc": K.iso(now), "score_rows": len(rows),
           "score_head_sha256": rows[-1]["row_sha256"] if rows else None}
    row["row_sha256"] = row_sha(row)
    return row


def verify_settlement_claim(claim: dict, memory_rows: list[dict], rows: list[dict], eligible_from: dt.datetime) -> None:
    head = rows[-1]["row_sha256"] if rows else None
    if (unresolved_keys(memory_rows, rows, eligible_from) or claim["score_rows"] != len(rows)
            or claim["score_head_sha256"] != head):
        raise CalibrationRejected("SETTLEMENT_FALSE:" + claim["iso_week"])


# ------------------------------------------------------------- the writer (--remember run only)

def score_pending(root: Path, now: dt.datetime) -> dict:
    """Append every newly matured (snapshot, target day) score once. Refuses the whole run on any violation."""
    root = Path(root)
    binding = validate_registry(root)
    floor = read_floor(root)
    floor_created = floor is None
    if floor is None:
        floor = new_floor(now, binding)
    eligible_from = utc(floor["eligible_from_utc"])
    result = {"calibration": "OK", "test_id": TEST_ID, "floor_created": floor_created, "appended": 0,
              "pending": 0, "refused_late_snapshot_days": 0, "settled_weeks": []}
    plans: list[tuple[Path, list[dict], list[dict]]] = []
    settlement = read_settlement(root)
    settled = {r["iso_week"] for r in settlement}
    new_settlements: list[dict] = []
    bars: dict | None = None
    cache: dict = {}
    # Resume from ledger state, not a clock window: every memory week since the floor stays open until
    # all its keys are scored or mechanically abstained, and only then is it settled and skipped.
    monday = K.week_monday(eligible_from)
    while monday <= now:
        year, week, _ = monday.isocalendar()
        if f"{year}-W{week:02d}" in settled:
            monday += 7 * K.DAY
            continue
        iso_week, memory_rows = read_memory(root, monday)
        path = score_path(root, monday)
        existing = read_scores(path, iso_week, memory_rows, eligible_from)
        done = {(r["snapshot"]["row_sha256"], r["target_end_utc"]) for r in existing}
        new: list[dict] = []
        for snap in memory_rows:
            issued = utc(snap["issued_at_utc"])
            if issued < eligible_from or issued > now:
                continue
            for end_s in target_ends(snap):
                if (snap["row_sha256"], end_s) in done:
                    continue
                end = utc(end_s)
                if issued >= end:
                    result["refused_late_snapshot_days"] += 1
                    continue
                if now < end:
                    continue
                if bars is None:
                    bars = load_bars(root, now)
                row = score_key(root, snap, end_s, now, bars, cache)
                if row is None:
                    result["pending"] += 1
                    continue
                new.append(row)
        if new:
            new.sort(key=lambda r: (r["target_end_utc"], r["snapshot"]["issue_hour_utc"]))
            prev = existing[-1]["row_sha256"] if existing else SCORE_GENESIS
            for i, row in enumerate(new, start=len(existing)):
                row["seq"], row["prev_row_sha256"] = i, prev
                row["row_sha256"] = row_sha(row)
                prev = row["row_sha256"]
            verify_scores(existing + new, iso_week, memory_rows, eligible_from)
            plans.append((path, existing, new))
        if monday + 7 * K.DAY <= now and not unresolved_keys(memory_rows, existing + new, eligible_from):
            new_settlements.append(settlement_row(settlement + new_settlements, iso_week, existing + new, now))
        monday += 7 * K.DAY
    if floor_created:
        target = root / FLOOR_PATH
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("x", encoding="utf-8", newline="\n") as fh:  # create-only: a floor never moves
            fh.write(json.dumps(floor, sort_keys=True, indent=1, ensure_ascii=False) + "\n")
    for path, _existing, new in plans:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8", newline="\n") as fh:
            for row in new:
                fh.write(json.dumps(row, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n")
        result["appended"] += len(new)
    if new_settlements:  # after the score rows they summarize, in the same run
        target = root / SETTLEMENT_PATH
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("a", encoding="utf-8", newline="\n") as fh:
            for row in new_settlements:
                fh.write(json.dumps(row, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n")
        result["settled_weeks"] = [r["iso_week"] for r in new_settlements]
    return result


# ------------------------------------------------------------- the public projection (Pages, read only)

def _mean(values: list[float]) -> float | None:
    return round(sum(values) / len(values), 6) if values else None


def _by_day_mean(items: list[tuple[tuple, float]]) -> float | None:
    groups: dict[tuple, list[float]] = {}
    for key, value in items:
        groups.setdefault(key, []).append(value)
    return _mean([sum(v) / len(v) for v in groups.values()])


def _diff(a: float | None, b: float | None) -> float | None:
    return None if a is None or b is None else round(a - b, 6)


def week_cluster(end_s: str) -> tuple[str, dt.datetime]:
    """The ISO week of the target day (end - 1 day) and the instant that week closes."""
    start = utc(end_s) - K.DAY
    year, week, _ = start.isocalendar()
    return f"{year}-W{week:02d}", K.week_monday(start) + 7 * K.DAY


def min_n_reached(total: dict) -> bool:
    """T14 minimum N, counted on MATURED (closed) ISO-week clusters only. Codex 4745112011."""
    return (total["n_matured_week_clusters"] >= MIN_N["week_clusters"]
            and total["n_target_asset_days_matured"] >= MIN_N["distinct_target_asset_days"])


def aggregate(entries: list[tuple[str, str, dict]], now: dt.datetime) -> dict:
    """entries: (target_end_utc, asset, asset entry). Aggregates only; no per-row probability leaves.

    A week cluster is matured once its ISO week has closed at the projection clock `now`."""
    scored = [(end, asset, e) for end, asset, e in entries if e["status"] == SCORED]
    by_day = _by_day_mean([((end, asset), e["brier"]) for end, asset, e in scored])
    paired = [(end, asset, e) for end, asset, e in scored if "brier" in (e.get("frozen_weekly") or {})]
    intervals = [(end, asset, e) for end, asset, e in entries if e.get("interval_score") is not None]
    both = [(end, asset, e) for end, asset, e in intervals
            if (e.get("frozen_weekly") or {}).get("interval_score") is not None]
    clusters = {week_cluster(end) for end, _a, _e in scored}
    matured = {label for label, closes in clusters if closes <= now}
    matured_days = {(end, asset) for end, asset, _e in scored if week_cluster(end)[0] in matured}
    live_paired = _by_day_mean([((end, asset), e["brier"]) for end, asset, e in paired])
    frozen_paired = _by_day_mean([((end, asset), e["frozen_weekly"]["brier"]) for end, asset, e in paired])
    return {
        "n_scored_snapshot_days": len(scored),
        "n_target_asset_days": len({(end, asset) for end, asset, _e in scored}),
        "n_week_clusters": len(clusters),
        "n_matured_week_clusters": len(matured),
        "n_target_asset_days_matured": len(matured_days),
        "brier_live_by_target_day": by_day,
        "brier_live_by_snapshot": _mean([e["brier"] for _end, _a, e in scored]),
        "brier_baseline": BASELINE_BRIER,
        "difference_vs_baseline": _diff(by_day, BASELINE_BRIER),
        "frozen_weekly": {
            "n_paired_snapshot_days": len(paired),
            "n_paired_target_asset_days": len({(end, asset) for end, asset, _e in paired}),
            "brier_live_paired_by_target_day": live_paired,
            "brier_frozen_paired_by_target_day": frozen_paired,
            "difference_live_minus_frozen": _diff(live_paired, frozen_paired),
            "direction_rule": "frozen expected close against the same snapshot P0, hard 0/1"},
        "interval": {
            "alpha": INTERVAL_ALPHA, "n": len(intervals),
            "interval_score_live_mean": _mean([e["interval_score"] for _end, _a, e in intervals]),
            "range_coverage_live": _mean([e["range_covered"] for _end, _a, e in intervals]),
            "range_coverage_nominal": 0.5,
            "n_paired": len(both),
            "interval_score_live_paired_mean": _mean([e["interval_score"] for _end, _a, e in both]),
            "interval_score_frozen_paired_mean": _mean([e["frozen_weekly"]["interval_score"] for _end, _a, e in both])},
        "abstentions": dict(sorted(Counter(e["status"] for _end, _a, e in entries if e["status"] != SCORED).items())),
    }


def public_summary(root: Path, now: dt.datetime) -> dict:
    """Aggregate calibration for kompas-live-week.json: verified rows written at or before `now` only."""
    root = Path(root)
    doc: dict[str, Any] = {"contract": SUMMARY_CONTRACT, "test_id": TEST_ID, "label": LABEL,
                           "decision_source": DECISION_SOURCE, "status": "NOT_STARTED",
                           "reason": "NO_REGISTERED_SCORE_YET",
                           "authority": {"decision_authority": False, "trading": False, "promotion": False,
                                         "official_forecast": False}}
    try:
        floor = read_floor(root)
        if floor is None:
            return doc
        eligible_from = utc(floor["eligible_from_utc"])
        entries: list[tuple[str, str, dict]] = []
        for path in sorted((root / SCORE_DIR).glob("*/W*.jsonl")):
            match = re.fullmatch(r"(\d{4})/W(\d{2})\.jsonl", f"{path.parent.name}/{path.name}")
            if not match:
                raise CalibrationRejected("SCORE_FILE_NAME")
            monday = dt.datetime.fromisocalendar(int(match[1]), int(match[2]), 1).replace(tzinfo=dt.timezone.utc)
            iso_week, memory_rows = read_memory(root, monday)
            for row in read_scores(path, iso_week, memory_rows, eligible_from):
                if utc(row["scored_at_utc"]) <= now:
                    entries += [(row["target_end_utc"], asset, e) for asset, e in row["assets"].items()]
        # A settled week is never reopened by the writer, so every settlement claim is re-proven here.
        for claim in read_settlement(root):
            year, week = (int(x) for x in claim["iso_week"].split("-W"))
            monday = dt.datetime.fromisocalendar(year, week, 1).replace(tzinfo=dt.timezone.utc)
            iso_week, memory_rows = read_memory(root, monday)
            verify_settlement_claim(claim, memory_rows,
                                    read_scores(score_path(root, monday), iso_week, memory_rows, eligible_from),
                                    eligible_from)
    except CalibrationRejected as exc:
        doc.update(status="INVALID", reason=str(exc))
        return doc
    total = aggregate(entries, now)
    reached = min_n_reached(total)
    doc.update(
        status="OK" if entries else "PENDING", reason=None if entries else "NO_TARGET_DAY_SCORED_YET",
        eligible_from_utc=floor["eligible_from_utc"],
        claim={"allowed": False, "min_n": MIN_N, "min_n_reached": reached,
               "note": "Descriptive calibration. Hourly snapshots overlap heavily; the claim unit is the target "
                       "asset-day, clustered by ISO week; only closed weeks count toward the minimum N. "
                       "No claim before the minimum N, and never decision authority."},
        all=total,
        by_asset={asset: aggregate([x for x in entries if x[1] == asset], now) for asset in K.ASSETS})
    return doc


def _historical_projection(iso_week: str, monday: dt.datetime, now: dt.datetime,
                           memory_rows: list[dict], score_rows: list[dict],
                           eligible_from: dt.datetime, series: dict) -> dict:
    """Pure presentation of an already verified issuing-week ledger; no scoring or writes."""
    rows = [r for r in memory_rows if utc(r["issued_at_utc"]) <= now]
    visible = {r["row_sha256"] for r in rows}
    evaluated = {}
    entries = []
    for row in score_rows:
        key = row["snapshot"]["row_sha256"]
        if key not in visible or utc(row["scored_at_utc"]) > now:
            continue
        end = row["target_end_utc"]
        for asset, entry in row["assets"].items():
            evaluated[(key, end, asset)] = entry["status"]
            entries.append((end, asset, entry))
    states: Counter = Counter()
    assets = {}
    latest_end = max((utc(end) for row in rows for end in target_ends(row)), default=monday)
    cutoff = min(now, latest_end)
    for asset in K.ASSETS:
        snapshots = []
        for row in rows:
            if asset not in row["assets"]:
                continue
            issued = utc(row["issued_at_utc"])
            source = row["assets"][asset]
            days = []
            for day in source["days"]:
                end = day["end_utc"]
                if issued < eligible_from:
                    state = "PRE_REGISTRATION_NOT_SCORED"
                elif issued >= utc(end):
                    state = "NOT_ELIGIBLE_LATE_ISSUE"
                else:
                    state = evaluated.get((row["row_sha256"], end, asset))
                    if state is None:
                        state = "FUTURE" if utc(end) > now else "PENDING"
                states[state] += 1
                days.append([end, day["centre"], day["lo"], day["hi"], state])
            snapshots.append({"snapshot_id": row["row_sha256"], "issue_hour_utc": row["issue_hour_utc"],
                              "issued_at_utc": row["issued_at_utc"], "line": row["line"],
                              "p0": source["p0"], "days": days})
        actual = [[K.iso(t), c] for t, c in series.get(asset, []) if monday <= t <= cutoff]
        assets[asset] = {"quote": K.QUOTE, "actual": actual, "snapshots": snapshots}
    return {
        "contract": "KOMPAS_LIVE_HISTORICAL_WEEK_PROJECTION_v1",
        "status": "OK" if rows else "EMPTY",
        "generated_at_utc": K.iso(now),
        "week": {"iso_week": iso_week, "start_utc": K.iso(monday),
                 "end_utc": K.iso(monday + 7 * K.DAY), "target_through_utc": K.iso(latest_end)},
        "memory": {"snapshots": len(rows),
                   "head_row_sha256": rows[-1]["row_sha256"] if rows else None},
        "target_asset_snapshot_status_counts": dict(sorted(states.items())),
        "score": {"test_id": TEST_ID, "label": LABEL, "claim_allowed": False,
                  "scope": "ISSUANCE_WEEK_ONLY_MAY_INCLUDE_LATER_TARGET_WEEKS",
                  "all": aggregate(entries, now),
                  "by_asset": {a: aggregate([x for x in entries if x[1] == a], now) for a in K.ASSETS}},
        "actual_overlay": {"status": "EX_POST_OBSERVATION_CLOCK_ONLY",
                           "first_known_proven": False,
                           "as_of_source_availability_proven": False},
        "assets": assets,
        "authority": {**AUTHORITY, "site_synthesis": False},
    }


def historical_week_document(root: Path, now: dt.datetime, year: int, week: int) -> dict:
    """Read-only archive for one issuing week; current week_document is unchanged."""
    if type(year) is not int or type(week) is not int or now.utcoffset() is None:
        raise CalibrationRejected("HISTORY_WEEK_OR_CLOCK")
    try:
        monday = dt.datetime.fromisocalendar(year, week, 1).replace(tzinfo=dt.timezone.utc)
    except ValueError:
        raise CalibrationRejected("HISTORY_WEEK_OR_CLOCK") from None
    if monday > now:
        raise CalibrationRejected("HISTORY_FUTURE_WEEK")
    root = Path(root)
    floor = read_floor(root)
    if floor is None:
        raise CalibrationRejected("HISTORY_REGISTRATION_FLOOR_MISSING")
    eligible_from = utc(floor["eligible_from_utc"])
    iso_week, memory_rows = read_memory(root, monday)
    scores = read_scores(score_path(root, monday), iso_week, memory_rows, eligible_from)
    for claim in read_settlement(root):
        if claim["iso_week"] == iso_week:
            verify_settlement_claim(claim, memory_rows, scores, eligible_from)
    visible = [r for r in memory_rows if utc(r["issued_at_utc"]) <= now]
    end = max((utc(d) for row in visible for d in target_ends(row)), default=monday)
    series, _ = K.load_hourly(root, monday - 2 * K.HOUR, min(now, end))
    return _historical_projection(iso_week, monday, now, memory_rows, scores, eligible_from, series)

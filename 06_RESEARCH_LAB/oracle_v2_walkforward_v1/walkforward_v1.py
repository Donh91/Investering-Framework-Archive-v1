#!/usr/bin/env python3
"""ORACLE Mission C slice 1: walk-forward of the issued strategic v2 path against simple baselines.

Research only. It imports the issuer's path functions read-only and reimplements none of them. It reads one closed
Round 1/2 price file, makes no network call, writes no outcome row and changes no producer. The pre-registration is
PREREGISTRATION.md in this directory; every constant below is fixed there.

Usage: python 06_RESEARCH_LAB/oracle_v2_walkforward_v1/walkforward_v1.py [--check]

Reproduction binding: the official run (`run()`, so both `--check` and the default write of RESULTS.json) refuses to
start, exit code 2, unless the tape is the pre-registered file (path, sha256 and blob from PREREGISTRATION.md section 2)
and the imported issuer is the pre-registered blob (PREREGISTRATION.md section 1). Synthetic fixtures go through
`evaluate()` only and can never produce official RESULTS.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import importlib.util
import json
import math
import sys
from bisect import bisect_left
from datetime import datetime, timedelta, timezone
from pathlib import Path
from statistics import NormalDist

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

HERE = Path(__file__).resolve().parent
DATA = ROOT / "06_RESEARCH_LAB/historical_altseason_pullback_v1/artifacts/hourly_features.csv.gz"
ISSUER = ROOT / "scripts/cycle_navigator/weekly_offline_issuer.py"
OUT = HERE / "RESULTS.json"
CONTRACT = "ORACLE_V2_WALKFORWARD_RESULTS_v1"
PREREG_COMMIT = "b1a6b2adb71e5492047839db5c12bc8c6aa4f64d"
BASE_COMMIT = "67e0644689934f9035dfcd594e89ddb05e9baa5d"
DATA_SHA256 = "f3adc5716343c3a6e7dca812f4ca2d607abb5dd37495a7fa268ab41e5e889bd8"
DATA_GIT_BLOB = "9df69fa3a5675c46d529a277ecd5a7a73693b1e2"      # PREREGISTRATION.md section 2
ISSUER_GIT_BLOB = "79e65245975d22496d637edc4b57e6722907d759"    # PREREGISTRATION.md section 1
TAPE_STATUS = "TAPE_CLOSED_FOR_ORACLE_TUNING"                    # RESULTS.md: no further ORACLE band/centre tuning

# Historical strategic dependency closure at BASE_COMMIT. The legacy weekly
# calibration import is outside this research's strategic evaluation scope and
# cannot silently fall back to the current production package.
ISSUER_MODULE = "scripts.cycle_navigator.weekly_offline_issuer"
DAILY_MODULE = "scripts.cycle_navigator.daily_price_journey"
PRICE_MODULE = "scripts.cycle_navigator.price_input_attestation"
_loader_spec = importlib.util.spec_from_file_location("_oracle_v2_historical_loader", HERE / "pinned_issuer.py")
_pinned_loader = importlib.util.module_from_spec(_loader_spec)
_loader_spec.loader.exec_module(_pinned_loader)
BindingError = _pinned_loader.BindingError


def issuer_pins():
    return {
        ISSUER_MODULE: ISSUER_GIT_BLOB,
        DAILY_MODULE: "f0ac7bb1bbf607d28c4bfc4c4f253f635e82dbf4",
        PRICE_MODULE: "19601766f63179d1a108bcab112078bae2958a4a",
    }


try:
    PINNED_MODULES, _PINNED_SOURCES = _pinned_loader.load_modules(ROOT, BASE_COMMIT, issuer_pins())
except BindingError as exc:
    if __name__ == "__main__":
        print(f"REFUSED: {exc}", file=sys.stderr)
        raise SystemExit(2) from exc
    raise

_pinned_issuer = PINNED_MODULES[ISSUER_MODULE]
STRATEGIC_METHOD_V2 = _pinned_issuer.STRATEGIC_METHOD_V2
STRATEGIC_TARGET_DAYS = _pinned_issuer.STRATEGIC_TARGET_DAYS
_asset_path = _pinned_issuer._asset_path
_cross = _pinned_issuer._cross
_direction = _pinned_issuer._direction
build_strategic_target_clock = _pinned_issuer.build_strategic_target_clock

H = 3600
DAY = 86400
WEEK_HOURS = 168
GEN_OFFSET_S = 37861            # Monday 10:31:01Z, the observed W50 freeze clock
TRAIL_DAYS = 28
TRAIL_RETURNS = TRAIL_DAYS * 24
MIN_TRAIL_RETURNS = 605
Z50, Z80 = 0.674490, 1.281552
ASSETS = ("BTC", "ETH", "ETHBTC")
HORIZONS = tuple(STRATEGIC_TARGET_DAYS)
FAMILY = len(ASSETS) * len(HORIZONS)
ALPHA = 0.05
ALPHA_ADJ = ALPHA / FAMILY
MIN_NEFF = 10
ERA_LABEL = "RETROSPECTIVE_ERA_LABEL_NOT_A_FORECAST_INPUT"


class LookaheadError(RuntimeError):
    """A forecast tried to read a price after its information cutoff."""


def git_blob(raw):
    """The object id the repository stores for these bytes (sha1 over "blob <size>\\0" + bytes)."""
    return hashlib.sha1(b"blob %d\0" % len(raw) + raw).hexdigest()


def verify_binding(data=DATA):
    """Refuse unless `data` is the pinned tape and the imported issuer is the pinned blob. Returns the binding record
    stored in RESULTS.json meta. Called before any computation, so a refused run writes and prints no result."""
    path = Path(data).resolve()
    if path != DATA.resolve():
        raise BindingError(f"official reproduction reads only the pre-registered tape {DATA.relative_to(ROOT)}, not {data}")
    raw = path.read_bytes()
    sha, blob = hashlib.sha256(raw).hexdigest(), git_blob(raw)
    if (sha, blob) != (DATA_SHA256, DATA_GIT_BLOB):
        raise BindingError(f"tape hash mismatch: sha256 {sha} blob {blob}; pre-registered sha256 {DATA_SHA256} blob {DATA_GIT_BLOB}")
    sources = _pinned_loader.read_sources(ROOT, BASE_COMMIT, issuer_pins())
    if sources != _PINNED_SOURCES:
        raise BindingError("historical dependency bytes changed since import")
    for name in ("_asset_path", "_cross", "_direction", "build_strategic_target_clock"):
        if globals()[name] is not getattr(_pinned_issuer, name):
            raise BindingError("historical issuer function binding changed")
    issuer_raw = sources[ISSUER_MODULE]
    issuer_blob = git_blob(issuer_raw)
    if issuer_blob != ISSUER_GIT_BLOB:
        raise BindingError(f"issuer blob {issuer_blob} is not the pre-registered {ISSUER_GIT_BLOB}")
    return {"status": "BOUND_TO_PREREGISTRATION", "tape_path": str(DATA.relative_to(ROOT)), "tape_sha256": sha,
            "tape_git_blob": blob, "issuer_path": str(ISSUER.relative_to(ROOT)), "issuer_git_blob": issuer_blob,
            "issuer_sha256": hashlib.sha256(issuer_raw).hexdigest(), "issuer_use": "IMPORTED_READ_ONLY_NOT_REPLICATED",
            "tape_status": TAPE_STATUS}


class Known:
    """Read-only view of one window's prices that refuses any instant after the cutoff."""

    def __init__(self, prices, cutoff):
        self._p, self.cutoff = prices, cutoff

    def get(self, t):
        if t > self.cutoff:
            raise LookaheadError(f"read at {t} > cutoff {self.cutoff}")
        return self._p.get(t)


# ------------------------------------------------------------------------------------------------------------ data
def load_windows(path=DATA):
    """{window_id: {close_instant_unix: (btc_usdt, eth_usdt)}}. timestamp_ms is the 1h kline open, so the close is
    known at open + 1h. Only timestamp_ms, research_window_id, btc_usdt and eth_usdt are read."""
    windows = {}
    with gzip.open(path, "rt", encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            t = int(row["timestamp_ms"]) // 1000 + H
            btc, eth = float(row["btc_usdt"]), float(row["eth_usdt"])
            if not (math.isfinite(btc) and math.isfinite(eth) and btc > 0 and eth > 0):
                continue
            windows.setdefault(row["research_window_id"], {})[t] = (btc, eth)
    return windows


def price(v, asset):
    if v is None:
        return None
    return v[0] if asset == "BTC" else v[1] if asset == "ETH" else v[1] / v[0]


# ------------------------------------------------------------------------------------------------------- forecasts
def week_ohlc(known, monday, asset):
    """Close-only adapter for the completed week [monday-7d, monday): the {open, high, low, close} dict _asset_path
    consumes. open = prior close p(M-7d); high/low over it and the 168 hourly closes; close = p(M)."""
    pts = [price(known.get(monday - k * H), asset) for k in range(WEEK_HOURS, -1, -1)]
    if any(p is None for p in pts):
        return None
    return {"open": pts[0], "high": max(pts), "low": min(pts), "close": pts[-1]}


def trailing(known, monday, asset):
    ref, past = price(known.get(monday), asset), price(known.get(monday - TRAIL_DAYS * DAY), asset)
    rets = []
    for k in range(TRAIL_RETURNS):
        a, b = price(known.get(monday - (k + 1) * H), asset), price(known.get(monday - k * H), asset)
        if a is not None and b is not None:
            rets.append(math.log(b / a))
    if ref is None or past is None or len(rets) < MIN_TRAIL_RETURNS:
        return None
    mean = sum(rets) / len(rets)
    sigma = math.sqrt(sum((r - mean) ** 2 for r in rets) / (len(rets) - 1))
    return {"r28": math.log(ref / past), "sigma_h": sigma, "n_returns": len(rets)}


def _sign(x):
    return 1 if x > 0 else -1 if x < 0 else None


def forecast_issue(prices, monday, issue_number=1):
    """Every model's forecast for one Monday issue, from prices known at or before `monday` only (the Known view
    raises otherwise). Returns (forecast, None) or (None, exclusion_reason)."""
    known = Known(prices, monday)
    ohlc = {a: week_ohlc(known, monday, a) for a in ("BTC", "ETH")}
    if any(v is None for v in ohlc.values()):
        return None, "SOURCE_WEEK_INCOMPLETE"
    trail = {a: trailing(known, monday, a) for a in ASSETS}
    if any(v is None for v in trail.values()):
        return None, "TRAILING_CONTEXT_INCOMPLETE"
    paths = {a: _asset_path(ohlc[a]) for a in ("BTC", "ETH")}
    paths["ETHBTC"] = _cross(paths["BTC"], paths["ETH"])
    clock = build_strategic_target_clock(monday + GEN_OFFSET_S, issue_number)
    out = {"monday": monday, "clock": clock, "assets": {}}
    for a in ASSETS:
        ref, points, _momentum = paths[a]
        ref_series = price(known.get(monday), a)
        r1w = math.log(ref_series / price(known.get(monday - 7 * DAY), a))
        tr = trail[a]
        models = {}
        for d in HORIZONS:
            p = points[d - 1]
            dv2 = _direction(p["base"], ref)
            w = (math.log(p["bull"]) - math.log(p["bear"])) / 2
            s50, s80 = Z50 * tr["sigma_h"] * math.sqrt(24 * d), Z80 * tr["sigma_h"] * math.sqrt(24 * d)
            models[d] = {
                "V2": {"point": p["base"], "dir": {"UP": 1, "DOWN": -1}.get(dv2), "lo": p["bear"], "hi": p["bull"]},
                "NC": {"point": ref_series, "dir": None},
                "DRIFT": {"point": ref_series * math.exp(tr["r28"] * d / TRAIL_DAYS), "dir": _sign(tr["r28"])},
                "MOM": {"point": ref_series * math.exp(r1w * d / 7), "dir": _sign(r1w)},
                "VOL50": {"point": ref_series, "dir": None, "lo": ref_series * math.exp(-s50), "hi": ref_series * math.exp(s50)},
                "VOL80": {"point": ref_series, "dir": None, "lo": ref_series * math.exp(-s80), "hi": ref_series * math.exp(s80)},
                "EQW": {"point": ref_series, "dir": None, "lo": ref_series * math.exp(-w), "hi": ref_series * math.exp(w)},
            }
        out["assets"][a] = {"ref": ref, "ref_series": ref_series, "path": points, "models": models}
    return out, None


def mondays(prices):
    first, last = min(prices), max(prices)
    d0 = datetime.fromtimestamp(first, timezone.utc)
    m = datetime(d0.year, d0.month, d0.day, tzinfo=timezone.utc) + timedelta(days=(7 - d0.weekday()) % 7)
    t = int(m.timestamp())
    while t <= last:
        yield t
        t += 7 * DAY


def build_issues(windows):
    issues, excluded = [], {}
    n = 0
    for wid in sorted(windows):
        prices = windows[wid]
        for m in mondays(prices):
            n += 1
            fc, why = forecast_issue(prices, m, n)
            if fc is None:
                excluded[why] = excluded.get(why, 0) + 1
                continue
            fc["window"] = wid
            fc["realized"] = {}
            for d in HORIZONS:
                v = prices.get(fc["clock"]["target_unix"][str(d)])
                fc["realized"][d] = None if v is None else {a: price(v, a) for a in ASSETS}
            issues.append(fc)
    return issues, excluded


# ----------------------------------------------------------------------------------------------------- statistics
def _betacf(a, b, x):
    tiny, c, d = 1e-300, 1.0, 1.0 - (a + b) * x / (a + 1)
    d = 1 / (d if abs(d) > tiny else tiny)
    h = d
    for m in range(1, 400):
        m2 = 2 * m
        for aa in (m * (b - m) * x / ((a + m2 - 1) * (a + m2)), -(a + m) * (a + b + m) * x / ((a + m2) * (a + m2 + 1))):
            d = 1 + aa * d
            d = 1 / (d if abs(d) > tiny else tiny)
            c = 1 + aa / c
            c = c if abs(c) > tiny else tiny
            h *= d * c
        if abs(d * c - 1) < 1e-15:
            break
    return h


def _ibeta(a, b, x):
    if x <= 0:
        return 0.0
    if x >= 1:
        return 1.0
    lb = math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b) + a * math.log(x) + b * math.log(1 - x)
    if x < (a + 1) / (a + b + 2):
        return math.exp(lb) * _betacf(a, b, x) / a
    return 1 - math.exp(lb) * _betacf(b, a, 1 - x) / b


def t_cdf(t, df):
    p = 0.5 * _ibeta(df / 2, 0.5, df / (df + t * t))
    return 1 - p if t >= 0 else p


def t_quantile(q, df):
    """Two-sided critical value: the t with P(T <= t) = q, q > 0.5."""
    lo, hi = 0.0, 1e4
    for _ in range(200):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if t_cdf(mid, df) < q else (lo, mid)
    return (lo + hi) / 2


def wilson(p, n, alpha):
    if n <= 0:
        return None
    z = NormalDist().inv_cdf(1 - alpha / 2)
    den = 1 + z * z / n
    c = (p + z * z / (2 * n)) / den
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return [c - h, c + h]


def mean_ci(xs, n_eff, alpha):
    """Mean over all (overlapping) values; interval uses sd/sqrt(n_eff) and n_eff-1 degrees of freedom."""
    if len(xs) < 2 or n_eff < 2:
        return None, None
    m = sum(xs) / len(xs)
    sd = math.sqrt(sum((x - m) ** 2 for x in xs) / (len(xs) - 1))
    half = t_quantile(1 - alpha / 2, n_eff - 1) * sd / math.sqrt(n_eff)
    return m, [m - half, m + half]


def greedy_nonoverlap(rows, d):
    """Per window, in time order: take an issue when its reference instant is at or after the last taken target."""
    picked, last = [], {}
    for r in sorted(rows, key=lambda r: (r["window"], r["monday"])):
        if r["monday"] >= last.get(r["window"], -1):
            picked.append(r)
            last[r["window"]] = r["clock"]["target_unix"][str(d)]
    return picked


def weeks_per_independent_issue(d):
    return math.ceil((d + 11 / 24) / 7)


# -------------------------------------------------------------------------------------------------------- scoring
def score_row(issue, a, d):
    y = issue["realized"][d][a]
    ref = issue["assets"][a]["ref_series"]
    real = _sign(math.log(y / ref))
    out = {}
    for name, m in issue["assets"][a]["models"][d].items():
        s = {"err": abs(m["point"] / y - 1) * 100}
        if m.get("dir") is not None and real is not None:
            s["hit"] = 1 if m["dir"] == real else 0
        if "lo" in m:
            lo, hi, yy = m["lo"] / ref * 100, m["hi"] / ref * 100, y / ref * 100
            s["cover"] = 1 if m["lo"] <= y <= m["hi"] else 0
            s["width"] = hi - lo
            for alpha in (0.5, 0.2):
                s[f"is{alpha}"] = (hi - lo) + (2 / alpha) * max(lo - yy, 0) + (2 / alpha) * max(yy - hi, 0)
        out[name] = s
    return out


def _r(x, k=6):
    if x is None:
        return None
    if isinstance(x, list):
        return [_r(v, k) for v in x]
    return round(x, k)


def summarize(scored, n_eff):
    """All metrics for one set of scored rows; intervals use n_eff."""
    res = {"n": len(scored), "n_eff": n_eff}
    if not scored:
        return res
    models = sorted(scored[0])
    for name in models:
        rows = [s[name] for s in scored]
        mae = sum(r["err"] for r in rows) / len(rows)
        entry = {"mae_pct": _r(mae)}
        hits = [r["hit"] for r in rows if "hit" in r]
        if hits:
            p = sum(hits) / len(hits)
            ne = n_eff * len(hits) / len(rows)
            entry.update(hit_rate=_r(p), n_dir=len(hits), hit_ci95=_r(wilson(p, ne, ALPHA)),
                         hit_ci_adj=_r(wilson(p, ne, ALPHA_ADJ)))
        if "cover" in rows[0]:
            c = sum(r["cover"] for r in rows) / len(rows)
            entry.update(coverage=_r(c), coverage_ci95=_r(wilson(c, n_eff, ALPHA)),
                         mean_width_pct=_r(sum(r["width"] for r in rows) / len(rows)),
                         is50=_r(sum(r["is0.5"] for r in rows) / len(rows)),
                         is20=_r(sum(r["is0.2"] for r in rows) / len(rows)))
        res[name] = entry
    nc = res["NC"]["mae_pct"]
    res["V2"]["mae_skill_vs_nc"] = _r(1 - res["V2"]["mae_pct"] / nc) if nc else None
    paired = {}
    for other in ("NC", "DRIFT", "MOM"):
        m, ci = mean_ci([s["V2"]["err"] - s[other]["err"] for s in scored], n_eff, ALPHA)
        _, ci_adj = mean_ci([s["V2"]["err"] - s[other]["err"] for s in scored], n_eff, ALPHA_ADJ)
        paired[f"err_diff_v2_minus_{other}"] = {"mean": _r(m), "ci95": _r(ci), "ci_adj": _r(ci_adj)}
    for other in ("MOM", "DRIFT"):
        both = [s for s in scored if "hit" in s["V2"] and "hit" in s[other]]
        ne = n_eff * len(both) / len(scored)
        xs = [s["V2"]["hit"] - s[other]["hit"] for s in both]
        m, ci = mean_ci(xs, ne, ALPHA)
        _, ci_adj = mean_ci(xs, ne, ALPHA_ADJ)
        paired[f"hit_diff_v2_minus_{other}"] = {"n": len(both), "mean": _r(m), "ci95": _r(ci), "ci_adj": _r(ci_adj)}
    for key, other, alpha in (("is50_diff_v2_minus_VOL50", "VOL50", "is0.5"), ("is20_diff_v2_minus_VOL80", "VOL80", "is0.2"),
                              ("is50_diff_v2_minus_EQW", "EQW", "is0.5"), ("is20_diff_v2_minus_EQW", "EQW", "is0.2")):
        xs = [s["V2"][alpha] - s[other][alpha] for s in scored]
        m, ci = mean_ci(xs, n_eff, ALPHA)
        _, ci_adj = mean_ci(xs, n_eff, ALPHA_ADJ)
        paired[key] = {"mean": _r(m), "ci95": _r(ci), "ci_adj": _r(ci_adj)}
    res["paired"] = paired
    return res


def verdicts(cell, eras):
    v = []
    if cell["n_eff"] < MIN_NEFF:
        return ["INSUFFICIENT_EVIDENCE"]
    s, p = cell["V2"], cell["paired"]

    def era_sign(fn):
        signs = {e: fn(x) for e, x in eras.items() if x.get("n")}
        vals = [x for x in signs.values() if x is not None and x != 0]
        return len(vals) == len(signs) and len({x > 0 for x in vals}) == 1

    if s.get("hit_ci_adj") and s["hit_ci_adj"][0] > 0.5:
        v.append("DIRECTIONAL_SKILL_VS_COIN" + ("" if era_sign(lambda e: e["V2"].get("hit_rate", 0.5) - 0.5) else "+ERA_UNSTABLE"))
    for m in ("MOM", "DRIFT"):
        ci = p[f"hit_diff_v2_minus_{m}"]["ci_adj"]
        if ci and ci[0] > 0:
            v.append(f"DIRECTIONAL_SKILL_VS_BASELINE[{m}]")
    ci = p["err_diff_v2_minus_NC"]["ci_adj"]
    if ci and ci[1] < 0:
        v.append("POINT_SKILL_VS_NC" + ("" if era_sign(lambda e: None if e["paired"]["err_diff_v2_minus_NC"]["mean"] is None
                                                       else -e["paired"]["err_diff_v2_minus_NC"]["mean"]) else "+ERA_UNSTABLE"))
    if ci and ci[0] > 0:
        v.append("POINT_HARM_VS_NC")
    cov = s["coverage_ci95"]
    if cov[0] <= 0.5 <= cov[1]:
        v.append("BAND_CONSISTENT_WITH_50")
    if cov[0] <= 0.8 <= cov[1]:
        v.append("BAND_CONSISTENT_WITH_80")
    for key, tag in (("is50_diff_v2_minus_VOL50", "VOL50"), ("is20_diff_v2_minus_VOL80", "VOL80")):
        ci = p[key]["ci_adj"]
        if ci and ci[1] < 0:
            v.append(f"BAND_BEATS_{tag}")
        if ci and ci[0] > 0:
            v.append(f"BAND_LOSES_TO_{tag}")
    return v


def evaluate(windows):
    issues, excluded = build_issues(windows)
    cells, target_missing, neff = {}, {}, {}
    for d in HORIZONS:
        rows = [i for i in issues if i["realized"][d] is not None]
        target_missing[str(d)] = len(issues) - len(rows)
        picked = greedy_nonoverlap(rows, d)
        picked_ids = {(r["window"], r["monday"]) for r in picked}
        neff[str(d)] = {"n_all": len(rows), "n_eff": len(picked), "weeks_per_independent_issue": weeks_per_independent_issue(d),
                        "design_effect": _r(len(rows) / len(picked)) if picked else None,
                        "by_window": {w: {"n_all": sum(r["window"] == w for r in rows), "n_eff": sum(r["window"] == w for r in picked)}
                                      for w in sorted({r["window"] for r in rows})}}
        for a in ASSETS:
            scored = [score_row(r, a, d) for r in rows]
            cell = summarize(scored, len(picked))
            eras = {}
            for w, cnt in neff[str(d)]["by_window"].items():
                sub = [score_row(r, a, d) for r in rows if r["window"] == w]
                eras[w] = summarize(sub, cnt["n_eff"])
            cell["eras"] = {w: {"label": ERA_LABEL, "n": e["n"], "n_eff": e["n_eff"],
                                "v2_hit_rate": e["V2"].get("hit_rate"), "v2_mae_pct": e["V2"]["mae_pct"], "nc_mae_pct": e["NC"]["mae_pct"],
                                "err_diff_v2_minus_NC": e["paired"]["err_diff_v2_minus_NC"]["mean"],
                                "v2_coverage": e["V2"]["coverage"], "vol50_coverage": e["VOL50"]["coverage"], "vol80_coverage": e["VOL80"]["coverage"]}
                            for w, e in eras.items() if e["n"]}
            non = [score_row(r, a, d) for r in rows if (r["window"], r["monday"]) in picked_ids]
            ns = summarize(non, len(non))
            cell["nonoverlap_crosscheck"] = {"n": ns["n"], "v2_hit_rate": ns["V2"].get("hit_rate"), "v2_hit_ci95": ns["V2"].get("hit_ci95"),
                                             "err_diff_v2_minus_NC": ns["paired"]["err_diff_v2_minus_NC"],
                                             "v2_coverage": ns["V2"]["coverage"], "v2_coverage_ci95": ns["V2"]["coverage_ci95"]}
            cell["verdicts"] = verdicts(cell, eras)
            cells[f"{a}|{d}"] = cell
    allv = [v for c in cells.values() for v in c["verdicts"]]
    skill = [k for k, c in cells.items() if any(v.startswith(("DIRECTIONAL_SKILL_VS_COIN", "POINT_SKILL_VS_NC")) for v in c["verdicts"])]
    head = ["NO_SKILL_DETECTED_AT_THIS_POWER"] if not skill else [f"SKILL_CANDIDATE_FORWARD_TEST_ONLY:{k}" for k in skill]
    harm = [k for k, c in cells.items() if "POINT_HARM_VS_NC" in c["verdicts"]]
    if harm:
        head.append("POINT_HARM_VS_NC:" + ",".join(harm))
    scorable = [c for c in cells.values() if "INSUFFICIENT_EVIDENCE" not in c["verdicts"]]
    if scorable and sum("BAND_CONSISTENT_WITH_50" not in c["verdicts"] and "BAND_CONSISTENT_WITH_80" not in c["verdicts"] for c in scorable) > len(scorable) / 2:
        head.append("BAND_NOT_INTERPRETABLE_AS_A_NOMINAL_INTERVAL")
    if scorable and sum(any(v.startswith("BAND_LOSES_TO_") for v in c["verdicts"]) for c in scorable) > len(scorable) / 2:
        head.append("BAND_DOMINATED_BY_TRAILING_VOL")
    return {"issues_eligible": len(issues), "mondays_excluded": dict(sorted(excluded.items())),
            "target_missing": target_missing, "effective_n": neff, "cells": cells, "headline": head,
            "verdict_counts": {k: allv.count(k) for k in sorted(set(allv))}}


def run(data=DATA):
    """The official reproduction. Refuses (BindingError) unless the tape and issuer are the pre-registered ones."""
    binding = verify_binding(data)
    raw = Path(data).read_bytes()
    result = evaluate(load_windows(data))
    result["meta"] = {
        "contract": CONTRACT, "method": STRATEGIC_METHOD_V2, "prereg_commit": PREREG_COMMIT, "base_commit": BASE_COMMIT,
        "data_path": str(Path(data).resolve().relative_to(ROOT)) if Path(data).resolve().is_relative_to(ROOT) else "EXTERNAL",
        "data_sha256": hashlib.sha256(raw).hexdigest(), "issuer_sha256": binding["issuer_sha256"],
        "horizons_days": list(HORIZONS), "assets": list(ASSETS), "generated_offset_s": GEN_OFFSET_S,
        "family_size": FAMILY, "alpha": ALPHA, "alpha_adjusted": _r(ALPHA_ADJ, 8), "min_n_eff": MIN_NEFF,
        "adapter": "CLOSE_ONLY_RANGE_PROXY_NARROWER_THAN_PRODUCTION_HIGH_LOW",
        "authority": {"research_only": True, "producer_change": False, "activation": False, "settlement": False,
                      "promotion": False, "maximum_classification": "FORWARD_TEST"},
        "reproduction_binding": binding,
    }
    return result


def dumps(result):
    """Canonical RESULTS.json text: sorted keys, no wall-clock time, one line per top-level key and one per cell.
    The same JSON as before; the indented 3,065-line form got no patch from GitHub's API, so a reviewer (and S1's
    brief) could not read the diff."""
    def one(value):
        return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(", ", ": "))
    lines = []
    for key in sorted(result):
        value = result[key]
        if key == "cells" and isinstance(value, dict) and value:
            cells = [f"  {one(name)}: {one(value[name])}" for name in sorted(value)]
            lines.append(f" {one(key)}: {{\n" + ",\n".join(cells) + "\n }")
        else:
            lines.append(f" {one(key)}: {one(value)}")
    return "{\n" + ",\n".join(lines) + "\n}\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data", default=str(DATA))
    ap.add_argument("--out", default=str(OUT))
    ap.add_argument("--check", action="store_true", help="fail unless --out already holds this exact output")
    args = ap.parse_args(argv)
    try:
        text = dumps(run(args.data))
    except BindingError as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 2
    if args.check:
        same = Path(args.out).is_file() and Path(args.out).read_text(encoding="utf-8") == text
        print("REPRODUCED" if same else "MISMATCH")
        return 0 if same else 1
    Path(args.out).write_text(text, encoding="utf-8")
    print(args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

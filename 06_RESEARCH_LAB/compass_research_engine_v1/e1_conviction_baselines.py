#!/usr/bin/env python3
"""COMPASS-E1a: deterministic baseline bar and power study for 1_3d / 5_7d / 14_20d direction (research only).

Every constant below is fixed in E1_CONVICTION_PREREGISTRATION_v1.md in this directory. The harness reads one closed
Round 1/2 price file, pinned by sha256, refuses any bar after 2026-07-31 and any other path, makes no network call and
changes no producer, scorer or display. Results are UNCALIBRATED research outcomes on a closed tape; neither O1 nor O2
is the ratified live target. Maximum classification: FORWARD_TEST.

Usage: python 06_RESEARCH_LAB/compass_research_engine_v1/e1_conviction_baselines.py [--check]
"""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import math
import sys
from datetime import datetime, timezone
from pathlib import Path
from statistics import NormalDist

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from forward_conviction_preflight import WINDOWS  # noqa: E402  (merged CRE horizon contract, read-only)
from persistence_baseline import DOWN, UP, sign as persistence_sign  # noqa: E402  (merged CRE sign, read-only)

DATA_REL = "06_RESEARCH_LAB/historical_altseason_pullback_v1/artifacts/hourly_features.csv.gz"
DATA = ROOT / DATA_REL
DATA_SHA256 = "f3adc5716343c3a6e7dca812f4ca2d607abb5dd37495a7fa268ab41e5e889bd8"
DATA_BLOB = "9df69fa3a5675c46d529a277ecd5a7a73693b1e2"
COLUMNS = ("timestamp_ms", "research_window_id", "btc_usdt", "eth_usdt")
FIREWALL_LAST_BAR_OPEN_S = 1785538800          # 2026-07-31T23:00:00Z, the last admitted bar open (Round 3 firewall)
OUT = HERE / "E1_CONVICTION_RESULTS_v1.json"
CONTRACT = "COMPASS_E1A_CONVICTION_BASELINES_RESULTS_v1"
PREREG_ID = "COMPASS-E1A-CONVICTION-BASELINES-PREREG-v1"
PREREG_COMMIT = "7af7116093ecd0bdc5fb175dfb5da9dd6b127c36"
BASE_COMMIT = "e005121af6fca3736e097abf51d29f77c68503b9"

H = 3600
DAY = 86400
HORIZON_KEYS = ("1_3d", "5_7d", "14_20d")
HORIZONS = {k: WINDOWS[k][1] * 24 for k in HORIZON_KEYS}   # end hour from the issue: 72, 168, 480
ASSETS = ("BTC", "ETH")
OUTCOMES = ("O1", "O2")
DIRECTIONAL = ("B1", "B2", "B3")
CHALLENGERS = ("B2", "B3")
CLIM_DAYS = 180
CLIM_MIN_EVENTS = 20
DRIFT_DAYS = 28
TRAIL_RETURNS = 28 * 24
MIN_TRAIL_RETURNS = 605
BANDS = {"VOL50": (0.674490, 0.5, 50), "VOL80": (1.281552, 0.2, 80)}   # z, interval-score alpha, nominal %
ALPHA = 0.05
FAMILY = 12
ALPHA_ADJ = ALPHA / FAMILY
ALPHA_K24 = ALPHA / 24
MIN_NE = 10
K2_ERA_NEFF = 30
K2_MDE = 0.65
SHADOW_MDE_WEEKS = 26
OUTCOME_LABEL = "RESEARCH_OUTCOME_ON_CLOSED_TAPE_NOT_THE_RATIFIED_LIVE_TARGET"
ERA_LABEL = "RETROSPECTIVE_ERA_LABEL_NOT_A_FORECAST_INPUT"


class FirewallError(RuntimeError):
    """The data pin, admitted path or Round 3 firewall refused the input."""


class LookaheadError(RuntimeError):
    """An issue-time quantity tried to read a price after its issue instant."""


class Known:
    """Read-only view of one window's prices that refuses any instant after the cutoff."""

    def __init__(self, prices, cutoff):
        self._p, self.cutoff = prices, cutoff

    def get(self, t, asset):
        if t > self.cutoff:
            raise LookaheadError(f"read at {t} > cutoff {self.cutoff}")
        v = self._p.get(t)
        return None if v is None else v[asset]


# ------------------------------------------------------------------------------------------------------------ data
def read_tape(path):
    """{window_id: {price_instant_unix: (btc, eth)}}. timestamp_ms is the 1h kline open; its close is known at open + 1h.
    Only COLUMNS are read. A bar opened after the firewall instant raises; it is never skipped."""
    windows = {}
    with gzip.open(path, "rt", encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            open_s = int(row["timestamp_ms"]) // 1000
            if open_s > FIREWALL_LAST_BAR_OPEN_S:
                raise FirewallError("ROUND3_FIREWALL_BAR_AFTER_2026_07_31")
            btc, eth = float(row["btc_usdt"]), float(row["eth_usdt"])
            if not (math.isfinite(btc) and math.isfinite(eth) and btc > 0 and eth > 0):
                continue
            prices = windows.setdefault(row["research_window_id"], {})
            t = open_s + H
            if t in prices:
                raise FirewallError("DUPLICATE_PRICE_INSTANT")
            prices[t] = (btc, eth)
    return windows


def load_admitted(path=DATA, expected_sha256=DATA_SHA256):
    """The only entry point to real data: exactly the admitted path, exactly the pinned bytes."""
    if Path(path).resolve() != DATA.resolve():
        raise FirewallError("NON_ADMITTED_PATH")
    digest = hashlib.sha256(Path(path).read_bytes()).hexdigest()
    if digest != expected_sha256:
        raise FirewallError("DATA_SHA256_MISMATCH")
    return read_tape(path), digest


# ---------------------------------------------------------------------------------------------- cohort and N_eff
def cohort(prices, h):
    """Daily 00:00Z issues with the reference and the complete hourly grid D+1h .. D+h present in this window."""
    if not prices:
        return []
    out, d, last = [], min(prices) // DAY * DAY, max(prices)
    while d + h * H <= last:
        if d in prices and all(d + k * H in prices for k in range(1, h + 1)):
            out.append(d)
        d += DAY
    return out


def greedy_pick(issues, h):
    """In time order, take an issue when it is at or after the previously taken issue's end."""
    picked, nxt = [], None
    for d in sorted(issues):
        if nxt is None or d >= nxt:
            picked.append(d)
            nxt = d + h * H
    return picked


def effective_n(issues, h):
    return len(greedy_pick(issues, h))


# ------------------------------------------------------------------------------------------------------ outcomes
def _sgn(x):
    return 1 if x > 0 else -1 if x < 0 else 0


def outcomes(prices, d, h, asset):
    """O1 PATH_FROM_ISSUE and O2 TERMINAL_AT_WINDOW_END as signs (+1, -1, 0 = TIE). Not issue-time quantities."""
    ref = prices[d][asset]
    levels = [math.log(prices[d + k * H][asset] / ref) for k in range(1, h + 1)]
    return {"O1": _sgn(math.fsum(levels) / len(levels)), "O2": _sgn(levels[-1])}


# ----------------------------------------------------------------------------------------------------- baselines
def _dir(log_return):
    s = persistence_sign(log_return)
    return 1 if s == UP else -1 if s == DOWN else None


def momentum(known, d, h, asset):
    """B2: sign of the trailing return over the window-end length."""
    ref, past = known.get(d, asset), known.get(d - h * H, asset)
    return None if ref is None or past is None else _dir(math.log(ref / past))


def drift28(known, d, asset):
    """B3: sign of the trailing 28-day return (as #2477)."""
    ref, past = known.get(d, asset), known.get(d - DRIFT_DAYS * DAY, asset)
    return None if ref is None or past is None else _dir(math.log(ref / past))


def trailing_sigma(known, d, asset):
    """Sample sd of the trailing 1h log returns over (d - 28d, d]; None below MIN_TRAIL_RETURNS."""
    rets = []
    for k in range(TRAIL_RETURNS):
        a, b = known.get(d - (k + 1) * H, asset), known.get(d - k * H, asset)
        if a is not None and b is not None:
            rets.append(math.log(b / a))
    if len(rets) < MIN_TRAIL_RETURNS:
        return None
    mean = math.fsum(rets) / len(rets)
    return math.sqrt(math.fsum((r - mean) ** 2 for r in rets) / (len(rets) - 1))


def climatology(events, d, h):
    """B1 from (issue, sign) events of the same window/asset/horizon/outcome: origin within 180 days before d and the
    whole realized horizon strictly before d. Returns (q_up, n_events) or (None, n_events) below 20 non-tie events."""
    up = down = 0
    for e, s in events:
        if d - CLIM_DAYS * DAY <= e and e + h * H < d and s != 0:
            if s > 0:
                up += 1
            else:
                down += 1
    n = up + down
    return (up / n if n >= CLIM_MIN_EVENTS else None), n


def _clim_dir(q):
    return None if q is None or q == 0.5 else (1 if q > 0.5 else -1)


def build_rows(windows):
    """{(window, horizon): [row]}: every cohort issue with its issue-time baselines and its realized outcomes."""
    out = {}
    for wid in sorted(windows):
        prices = windows[wid]
        sig_cache = {}
        for hk in HORIZON_KEYS:
            h = HORIZONS[hk]
            issues = cohort(prices, h)
            realized = {d: {a: outcomes(prices, d, h, ai) for ai, a in enumerate(ASSETS)} for d in issues}
            events = {(a, o): [(d, realized[d][a][o]) for d in issues] for a in ASSETS for o in OUTCOMES}
            rows = []
            for d in issues:
                known = Known(prices, d)
                base = {}
                for ai, a in enumerate(ASSETS):
                    if (d, ai) not in sig_cache:
                        sig_cache[(d, ai)] = (trailing_sigma(known, d, ai), drift28(known, d, ai))
                    sigma, b3 = sig_cache[(d, ai)]
                    ref = known.get(d, ai)
                    clim = {}
                    for o in OUTCOMES:
                        q, n = climatology(events[(a, o)], d, h)
                        clim[o] = {"q": q, "n_events": n, "dir": _clim_dir(q)}
                    bands = None
                    if sigma is not None:
                        bands = {name: (ref * math.exp(-z * sigma * math.sqrt(h)), ref * math.exp(z * sigma * math.sqrt(h)))
                                 for name, (z, _alpha, _lvl) in BANDS.items()}
                    base[a] = {"ref": ref, "B1": clim, "B2": momentum(known, d, h, ai), "B3": b3, "bands": bands}
                rows.append({"window": wid, "d": d, "baseline": base, "outcome": realized[d],
                             "y": {a: prices[d + h * H][ai] for ai, a in enumerate(ASSETS)}})
            out[(wid, hk)] = rows
    return out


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
    """The t with P(T <= t) = q, for q > 0.5."""
    lo, hi = 0.0, 1e4
    for _ in range(200):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if t_cdf(mid, df) < q else (lo, mid)
    return (lo + hi) / 2


def wilson(p, n, alpha):
    if p is None or n <= 0:
        return None
    z = NormalDist().inv_cdf(1 - alpha / 2)
    den = 1 + z * z / n
    c = (p + z * z / (2 * n)) / den
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return [c - half, c + half]


def mean_ci(xs, ne, alpha):
    """Mean over all (overlapping) values; the interval uses sd/sqrt(ne) and ne - 1 degrees of freedom."""
    if len(xs) < 2 or ne < 2:
        return (math.fsum(xs) / len(xs) if xs else None), None
    m = math.fsum(xs) / len(xs)
    sd = math.sqrt(math.fsum((x - m) ** 2 for x in xs) / (len(xs) - 1))
    half = t_quantile(1 - alpha / 2, ne - 1) * sd / math.sqrt(ne)
    return m, [m - half, m + half]


def binom_two_sided(b, c):
    """Exact two-sided McNemar p-value on b and c discordant pairs (null p = 0.5)."""
    n = b + c
    if n == 0:
        return None
    k = min(b, c)
    tail = math.fsum(math.comb(n, i) for i in range(k + 1)) / 2 ** n
    return min(1.0, 2 * tail)


def mde(n, alpha, power=0.8):
    """Smallest hit rate p > 0.5 detectable against 0.5 with n units (two-sided alpha, normal approximation)."""
    if n <= 0:
        return None
    za, zb = NormalDist().inv_cdf(1 - alpha / 2), NormalDist().inv_cdf(power)
    lo, hi = 0.5, 1.0
    for _ in range(200):
        p = (lo + hi) / 2
        need = (za * 0.5 + zb * math.sqrt(p * (1 - p))) ** 2 / (p - 0.5) ** 2
        lo, hi = (p, hi) if need > n else (lo, p)
    return hi


def units_for(p, alpha, power=0.8):
    za, zb = NormalDist().inv_cdf(1 - alpha / 2), NormalDist().inv_cdf(power)
    return (za * 0.5 + zb * math.sqrt(p * (1 - p))) ** 2 / (p - 0.5) ** 2


def _r(x, k=6):
    if x is None:
        return None
    if isinstance(x, list):
        return [_r(v, k) for v in x]
    return round(x, k)


# -------------------------------------------------------------------------------------------------------- scoring
def _direction(row, asset, m, o):
    b = row["baseline"][asset]
    return b["B1"][o]["dir"] if m == "B1" else b[m]


def score_directional(rows, asset, o, m, n_eff):
    """Counts and metrics of one directional baseline in one cell. Nothing is dropped: every row is counted."""
    n_rows = len(rows)
    abstain = directed_tie = 0
    scored, ds = [], []
    up_hits = up_n = down_hits = down_n = 0
    for r in rows:
        f, s = _direction(r, asset, m, o), r["outcome"][asset][o]
        if f is None:
            abstain += 1
            continue
        if s == 0:
            directed_tie += 1
            continue
        hit = 1 if f == s else 0
        scored.append(hit)
        if s > 0:
            up_n, up_hits = up_n + 1, up_hits + hit
        else:
            down_n, down_hits = down_n + 1, down_hits + hit
        q = r["baseline"][asset]["B1"][o]["q"]
        if q is not None:
            ds.append(hit - (q if f > 0 else 1 - q))
    n = len(scored)
    p = sum(scored) / n if n else None
    ne = n_eff * n / n_rows if n_rows else 0
    ne_d = n_eff * len(ds) / n_rows if n_rows else 0
    mean_d, d95 = mean_ci(ds, ne_d, ALPHA)
    _, dadj = mean_ci(ds, ne_d, ALPHA_ADJ)
    _, dk24 = mean_ci(ds, ne_d, ALPHA_K24)
    bal = 0.5 * (up_hits / up_n + down_hits / down_n) if up_n and down_n else None
    return {"n_rows": n_rows, "n_abstain": abstain, "n_directed_on_tie": directed_tie, "n_scored": n,
            "coverage": _r((n_rows - abstain) / n_rows) if n_rows else None, "hits": sum(scored), "hit_rate": _r(p),
            "ne_hit": _r(ne), "hit_ci95": _r(wilson(p, ne, ALPHA)), "hit_ci_adj": _r(wilson(p, ne, ALPHA_ADJ)),
            "balanced_accuracy": _r(bal), "n_d": len(ds), "ne_d": _r(ne_d), "mean_d": _r(mean_d), "d_ci95": _r(d95),
            "d_ci_adj": _r(dadj), "d_ci_k24": _r(dk24)}


def paired_hits(rows, asset, o, a_model, b_model, n_eff):
    xs = []
    for r in rows:
        fa, fb, s = _direction(r, asset, a_model, o), _direction(r, asset, b_model, o), r["outcome"][asset][o]
        if fa is not None and fb is not None and s != 0:
            xs.append((1 if fa == s else 0) - (1 if fb == s else 0))
    ne = n_eff * len(xs) / len(rows) if rows else 0
    m, c95 = mean_ci(xs, ne, ALPHA)
    _, cadj = mean_ci(xs, ne, ALPHA_ADJ)
    _, ck24 = mean_ci(xs, ne, ALPHA_K24)
    return {"n": len(xs), "ne": _r(ne), "mean": _r(m), "ci95": _r(c95), "ci_adj": _r(cadj), "ci_k24": _r(ck24)}


def mcnemar(rows, nonoverlap, asset, o, a_model, b_model):
    def counts(rs):
        b = c = 0
        for r in rs:
            fa, fb, s = _direction(r, asset, a_model, o), _direction(r, asset, b_model, o), r["outcome"][asset][o]
            if fa is None or fb is None or s == 0:
                continue
            ha, hb = fa == s, fb == s
            b += ha and not hb
            c += hb and not ha
        return b, c
    b, c = counts(rows)
    nb, nc = counts(nonoverlap)
    return {"a_only_correct": b, "b_only_correct": c, "nonoverlap_a_only_correct": nb, "nonoverlap_b_only_correct": nc,
            "exact_p_nonoverlap": _r(binom_two_sided(nb, nc)), "use": "DESCRIPTIVE_NOT_A_KILL_INPUT"}


def score_band(rows, asset, name, n_eff):
    _z, alpha, level = BANDS[name]
    n_rows = len(rows)
    cover, widths, scores = [], [], []
    for r in rows:
        band = r["baseline"][asset]["bands"]
        if band is None:
            continue
        lo, hi = band[name]
        ref, y = r["baseline"][asset]["ref"], r["y"][asset]
        lp, hp, yp = lo / ref * 100, hi / ref * 100, y / ref * 100
        cover.append(1 if lo <= y <= hi else 0)
        widths.append(hp - lp)
        scores.append((hp - lp) + (2 / alpha) * max(lp - yp, 0) + (2 / alpha) * max(yp - hp, 0))
    n = len(cover)
    c = sum(cover) / n if n else None
    ne = n_eff * n / n_rows if n_rows else 0
    return {"nominal": level / 100, "n_rows": n_rows, "n_band": n, "n_no_band": n_rows - n, "ne": _r(ne),
            "coverage": _r(c), "coverage_ci95": _r(wilson(c, ne, ALPHA)), "coverage_ci_adj": _r(wilson(c, ne, ALPHA_ADJ)),
            "mean_width_pct": _r(math.fsum(widths) / n) if n else None,
            "interval_score": _r(math.fsum(scores) / n) if n else None, "interval_score_alpha": alpha}


def directional_verdicts(cell):
    out = {}
    for m in CHALLENGERS:
        s, p = cell["baselines"][m], cell["paired"][f"{m}_minus_B1"]
        if s["ne_d"] is None or s["ne_d"] < MIN_NE or s["d_ci_adj"] is None:
            out[m] = ["INSUFFICIENT_EVIDENCE"]
            continue
        v = []
        eras = [e["baselines"][m]["mean_d"] for e in cell["eras"].values() if e["baselines"][m]["n_d"]]
        flip = len(eras) >= 2 and all(x not in (None, 0) for x in eras) and len({x > 0 for x in eras}) > 1
        if flip:
            v.append("REGIME_FLIP")
        if s["d_ci_adj"][0] > 0 and p["ci_adj"] is not None and p["ci_adj"][0] > 0 and not flip:
            v.append("BEATS_B1")
            if s["d_ci_k24"][0] > 0 and p["ci_k24"][0] > 0:
                v.append("BEATS_B1_SURVIVES_K24")
        if s["d_ci_adj"][1] < 0:
            v.append("HARM_VS_B1")
            if s["d_ci_k24"][1] < 0:
                v.append("HARM_VS_B1_SURVIVES_K24")
        out[m] = v
    return out


def band_verdicts(entry):
    lvl = int(round(entry["nominal"] * 100))
    v = []
    if entry["coverage_ci95"] and entry["coverage_ci95"][0] <= entry["nominal"] <= entry["coverage_ci95"][1]:
        v.append(f"CONSISTENT_WITH_{lvl}")
    if entry["coverage_ci_adj"] and not entry["coverage_ci_adj"][0] <= entry["nominal"] <= entry["coverage_ci_adj"][1]:
        v.append(f"MISCALIBRATED_ADJ_{lvl}")
    return v


def evaluate(windows):
    built = build_rows(windows)
    eras = sorted(windows)
    neff, cells, bands = {}, {}, {}
    for hk in HORIZON_KEYS:
        h = HORIZONS[hk]
        by_era = {w: built[(w, hk)] for w in eras}
        era_neff = {w: effective_n([r["d"] for r in by_era[w]], h) for w in eras}
        n_eff = sum(era_neff.values())
        rows = [r for w in eras for r in by_era[w]]
        picked = {(w, d) for w in eras for d in greedy_pick([r["d"] for r in by_era[w]], h)}
        nonoverlap = [r for r in rows if (r["window"], r["d"]) in picked]
        neff[hk] = {"end_hours": h, "n_rows": len(rows), "n_eff": n_eff,
                    "by_era": {w: {"n_rows": len(by_era[w]), "n_eff": era_neff[w]} for w in eras}}
        for a in ASSETS:
            for o in OUTCOMES:
                cell = {"asset": a, "horizon": hk, "outcome": o, "outcome_label": OUTCOME_LABEL, "n_rows": len(rows),
                        "n_outcome_tie": sum(r["outcome"][a][o] == 0 for r in rows),
                        "n_outcome_up": sum(r["outcome"][a][o] > 0 for r in rows), "n_eff": n_eff,
                        "baselines": {m: score_directional(rows, a, o, m, n_eff) for m in DIRECTIONAL},
                        "paired": {f"{m}_minus_B1": paired_hits(rows, a, o, m, "B1", n_eff) for m in CHALLENGERS},
                        "mcnemar": {"B2_vs_B1": mcnemar(rows, nonoverlap, a, o, "B2", "B1"),
                                    "B3_vs_B1": mcnemar(rows, nonoverlap, a, o, "B3", "B1"),
                                    "B2_vs_B3": mcnemar(rows, nonoverlap, a, o, "B2", "B3")},
                        "eras": {}}
                cell["baselines"]["B0"] = {"n_rows": len(rows), "n_abstain": len(rows), "coverage": 0.0,
                                           "note": "ABSTAIN_ALWAYS_NULL"}
                for w in eras:
                    sub = by_era[w]
                    es = {m: score_directional(sub, a, o, m, era_neff[w]) for m in DIRECTIONAL}
                    cell["eras"][w] = {"label": ERA_LABEL, "n_rows": len(sub), "n_eff": era_neff[w],
                                       "baselines": {m: {k: es[m][k] for k in ("n_scored", "hit_rate", "n_d", "mean_d")}
                                                     for m in DIRECTIONAL}}
                cell["verdicts"] = directional_verdicts(cell)
                cells[f"{a}|{hk}|{o}"] = cell
            for name in BANDS:
                entry = score_band(rows, a, name, n_eff)
                entry["eras"] = {w: {"label": ERA_LABEL, "coverage": score_band(by_era[w], a, name, era_neff[w])["coverage"]}
                                 for w in eras}
                entry["verdicts"] = band_verdicts(entry)
                bands[f"{a}|{hk}|{name}"] = entry
    return {"effective_n": neff, "cells": cells, "bands": bands, "power": power(neff, eras),
            "kill_rules": kill_rules(cells, bands, neff, eras)}


def power(neff, eras):
    out = {}
    for hk in HORIZON_KEYS:
        h, ne = HORIZONS[hk], neff[hk]
        units_week = 7 / (h / 24)
        n60 = units_for(0.6, ALPHA)
        out[hk] = {"pooled_n_eff": ne["n_eff"], "mde_k1": _r(mde(ne["n_eff"], ALPHA)), "mde_k12": _r(mde(ne["n_eff"], ALPHA_ADJ)),
                   "by_era": {w: {"n_eff": ne["by_era"][w]["n_eff"], "mde_k1": _r(mde(ne["by_era"][w]["n_eff"], ALPHA))}
                              for w in eras},
                   "forward_shadow": {"units_per_week_daily_issues": _r(units_week),
                                      "units_for_hit_0p6_vs_0p5_k1": _r(n60, 2),
                                      "weeks_for_hit_0p6_vs_0p5_k1": _r(n60 / units_week, 1),
                                      f"mde_k1_after_{SHADOW_MDE_WEEKS}_weeks": _r(mde(SHADOW_MDE_WEEKS * units_week, ALPHA))},
                   "approximation": "NORMAL_VS_0p5_TWO_SIDED_POWER_0p8_REAL_NULL_IS_CLIMATOLOGY"}
    return out


def kill_rules(cells, bands, neff, eras):
    beats = sorted(f"{k}|{m}" for k, c in cells.items() for m in CHALLENGERS if "BEATS_B1" in c["verdicts"][m])
    harm = sorted(f"{k}|{m}" for k, c in cells.items() for m in CHALLENGERS if "HARM_VS_B1" in c["verdicts"][m])
    flips = sorted(f"{k}|{m}" for k, c in cells.items() for m in CHALLENGERS if "REGIME_FLIP" in c["verdicts"][m])
    insufficient = sorted(f"{k}|{m}" for k, c in cells.items() for m in CHALLENGERS
                          if "INSUFFICIENT_EVIDENCE" in c["verdicts"][m])
    long = neff["14_20d"]
    era_small = all(long["by_era"][w]["n_eff"] < K2_ERA_NEFF for w in eras)
    long_mde = mde(long["n_eff"], ALPHA)
    k3 = {}
    for hk in HORIZON_KEYS:
        for name, (_z, _a, lvl) in BANDS.items():
            ok = all(f"CONSISTENT_WITH_{lvl}" in bands[f"{a}|{hk}|{name}"]["verdicts"] for a in ASSETS)
            k3[f"{hk}|{name}"] = {"fired": ok, "assets_consistent": [a for a in ASSETS
                                                                     if f"CONSISTENT_WITH_{lvl}" in bands[f"{a}|{hk}|{name}"]["verdicts"]]}
    return {
        "K0_INVALID": {"fired": False, "code_enforced": ["DATA_SHA256_PIN", "ADMITTED_PATH_ONLY", "ROUND3_FIREWALL_BAR_OPEN_LE_2026_07_31T23Z"],
                       "test_enforced": ["CHECK_RERUN_BYTE_IDENTICAL"],
                       "reviewer_check": f"PREREG_{PREREG_COMMIT}_ANCESTOR_AND_EARLIER_THAN_FIRST_METRIC_CODE"},
        "K1_NO_BAR_ABOVE_CLIMATOLOGY": {"fired": not beats, "beating_cells": beats, "insufficient_cells": insufficient},
        "K2_14_20D_NOT_VALIDATABLE": {"fired": era_small and long_mde > K2_MDE,
                                      "era_n_eff": {w: long["by_era"][w]["n_eff"] for w in eras},
                                      "pooled_n_eff": long["n_eff"], "pooled_mde_k1": _r(long_mde),
                                      "pre_known_from_outcome_blind_census": True},
        "K3_VOL_BAND_IS_THE_BAR": k3,
        "K4_HARM": {"fired": bool(harm), "cells": harm},
        "K5_REGIME_FLIP": {"fired": bool(flips), "cells": flips},
    }


def headline(result):
    k = result["kill_rules"]
    out = ["K1_NO_BAR_ABOVE_CLIMATOLOGY" if k["K1_NO_BAR_ABOVE_CLIMATOLOGY"]["fired"]
           else "BAR_CANDIDATES_FORWARD_TEST_ONLY:" + ",".join(k["K1_NO_BAR_ABOVE_CLIMATOLOGY"]["beating_cells"])]
    if k["K2_14_20D_NOT_VALIDATABLE"]["fired"]:
        out.append("K2_14_20D_NOT_VALIDATABLE")
    fired3 = [key for key, v in k["K3_VOL_BAND_IS_THE_BAR"].items() if v["fired"]]
    if fired3:
        out.append("K3_VOL_BAND_IS_THE_BAR:" + ",".join(fired3))
    if k["K4_HARM"]["fired"]:
        out.append("K4_HARM:" + ",".join(k["K4_HARM"]["cells"]))
    if k["K5_REGIME_FLIP"]["fired"]:
        out.append("K5_REGIME_FLIP:" + ",".join(k["K5_REGIME_FLIP"]["cells"]))
    return out


def run(data=DATA):
    windows, digest = load_admitted(data)
    result = evaluate(windows)
    result["headline"] = headline(result)
    last_open = max(t for p in windows.values() for t in p) - H
    result["meta"] = {
        "contract": CONTRACT, "preregistration_id": PREREG_ID, "prereg_commit": PREREG_COMMIT, "base_commit": BASE_COMMIT,
        "data_path": DATA_REL, "data_sha256": digest, "data_blob": DATA_BLOB, "columns_read": list(COLUMNS),
        "last_bar_open_utc": datetime.fromtimestamp(last_open, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "firewall_last_bar_open_utc": "2026-07-31T23:00:00Z",
        "horizons_end_hours": dict(HORIZONS), "assets": list(ASSETS), "outcomes": {
            "O1": "PATH_FROM_ISSUE: sign of mean ln(p(D+k h)/p(D)), k=1..end", "O2": "TERMINAL_AT_WINDOW_END: sign of ln(p(D+end)/p(D))"},
        "outcome_status": OUTCOME_LABEL, "alpha": ALPHA, "family_size": FAMILY, "alpha_adjusted": _r(ALPHA_ADJ, 8),
        "alpha_k24_sensitivity": _r(ALPHA_K24, 8), "min_ne": MIN_NE,
        "not_replayable": ["PAID_LLM_CONVICTION_1_99", "OFFICIAL_COARSE_BULL_BEAR_MAPPING"],
        "data_reuse": "THIRD_USE_OF_TAPE_AFTER_2477_AND_2481_14_20D_O2_AND_BANDS_SELECTION_EXPOSED",
        "calibration": "UNCALIBRATED",
        "authority": {"research_only": True, "producer_change": False, "scorer_change": False, "display_change": False,
                      "activation": False, "promotion": False, "edge_ledger_entry": False,
                      "maximum_classification": "FORWARD_TEST"},
    }
    return result


def dumps(result):
    return json.dumps(result, sort_keys=True, indent=1, ensure_ascii=False) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", default=str(OUT))
    ap.add_argument("--check", action="store_true", help="fail unless --out already holds this exact output")
    args = ap.parse_args(argv)
    text = dumps(run())
    if args.check:
        same = Path(args.out).is_file() and Path(args.out).read_text(encoding="utf-8") == text
        print("REPRODUCED" if same else "MISMATCH")
        return 0 if same else 1
    Path(args.out).write_text(text, encoding="utf-8")
    print(args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""ORACLE challenger v2.1: no-change centre with an empirical-quantile band, against the v2 band and the trailing-vol band.

Research only. The #2477 harness (06_RESEARCH_LAB/oracle_v2_walkforward_v1/walkforward_v1.py) is imported for data
loading, the issue schedule, the look-ahead-refusing view, scoring, Wilson/t intervals and effective N; none of it is
copied. The only new code is the challenger band and its summaries. One closed Round 1/2 price file, no network, no
outcome row, no producer change. Every constant is fixed in PREREGISTRATION.md in this directory.

Usage: python 06_RESEARCH_LAB/oracle_challenger_v21/challenger_v21.py [--check]

Reproduction binding: the official run (`run()`, so both `--check` and the default write of RESULTS.json) refuses to
start, exit code 2, unless the tape and the issuer pass the #2477 harness's `verify_binding` (pre-registered path,
sha256 and blob) and the imported harness is the pinned blob. Synthetic fixtures reach `evaluate()` only.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
HARNESS = ROOT / "06_RESEARCH_LAB/oracle_v2_walkforward_v1/walkforward_v1.py"
_spec = importlib.util.spec_from_file_location("oracle_v2_walkforward_v1_harness", HARNESS)
wf = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = wf
_spec.loader.exec_module(wf)

DATA = wf.DATA
OUT = HERE / "RESULTS.json"
CONTRACT = "ORACLE_CHALLENGER_V21_RESULTS_v1"
PREREG_COMMIT = "f363dd3b9ac7ccc10474680c871053bfec1253c2"
BASE_COMMIT = "e60fe55b5407b5d6544c90684dd8c5643bfe884c"   # PR #2477 head (stacked base)
# The harness this study was run with (sha256 d778aa1a..., blob 6f6dcb50... at BASE_COMMIT) gained only the
# reproduction-binding gate afterwards; the bound harness below gives byte-identical metrics.
HARNESS_SHA256_ORIGINAL_RUN = "d778aa1ae53e32824d9238572fdad77e3ce41d6c3ff3c5470b2d82c5831a8019"
HARNESS_GIT_BLOB_ORIGINAL_RUN = "6f6dcb5075d30845e7904d129cbd1b77d62dacd9"
# The harness blob NEXUS reviewed this stack against (#2477 at 4ef2a580). #2477 then changed only `dumps`, the
# canonical RESULTS.json text (one line per top-level key and per cell, same JSON), and merged as 3d3a0ba2.
HARNESS_GIT_BLOB_REVIEWED_STACK = "63309a5c83e94f763891c467a37680e23f97b8ad"
# The merged #2477 harness (3d3a0ba2). #2509 (cd9b0cee) then changed only how it loads the pre-registered issuer:
# from git objects at its BASE_COMMIT instead of the live file. Same issuer bytes, same metrics.
HARNESS_GIT_BLOB_PRE_HISTORICAL_LOAD = "5891bd13bae444c495121e1ea9602f1affd382b8"
HARNESS_GIT_BLOB = "fb6340f76fbdc939d5e55f9188348304e2e82459"   # harness on main after #2509

DAY = wf.DAY
N_MIN = 10
LEVELS = {50: (0.25, 0.75), 80: (0.10, 0.90)}
QUANTILE_PS = (0.10, 0.25, 0.75, 0.90)
ASSETS, HORIZONS = wf.ASSETS, wf.HORIZONS
ALPHA = wf.ALPHA
FAMILY_H1 = len(ASSETS) * len(HORIZONS) * len(LEVELS)      # 24: 12 cells x 2 levels
FAMILY_IS = len(ASSETS) * len(HORIZONS)                    # 12 per comparison and level, as in #2477
ALPHA_H1_ADJ = ALPHA / FAMILY_H1
ALPHA_IS_ADJ = ALPHA / FAMILY_IS
MIN_NEFF = wf.MIN_NEFF
COMPARISONS = (  # key, challenger, comparator, IS column
    ("is50_CH50_minus_V2", "CH50", "V2", "is0.5"),
    ("is20_CH80_minus_V2", "CH80", "V2", "is0.2"),
    ("is50_CH50_minus_VOL50", "CH50", "VOL50", "is0.5"),
    ("is20_CH80_minus_VOL80", "CH80", "VOL80", "is0.2"),
)
_r = wf._r


# ------------------------------------------------------------------------------------------------------ challenger
def quantile6(xs, p):
    """Hyndman-Fan type 6 quantile of an ascending list: h = (n+1)p, linear between order statistics."""
    n = len(xs)
    h = (n + 1) * p
    if n == 0 or h < 1 or h > n:
        raise ValueError(f"type 6 quantile undefined for n={n}, p={p}")
    lo = math.floor(h)
    if lo >= n:
        return xs[n - 1]
    return xs[lo - 1] + (h - lo) * (xs[lo] - xs[lo - 1])


def window_returns(windows, cutoff, k, asset):
    """Log returns of every completed non-overlapping k-day window on the epoch-anchored grid [j*k*DAY, (j+1)*k*DAY]
    whose end is <= cutoff and whose two endpoints are present in the same research window. Every research window is
    pooled. All price reads go through the harness's Known view, which refuses any instant after the cutoff."""
    step = k * DAY
    out = []
    for wid in sorted(windows):
        prices = windows[wid]
        first = min(prices)                  # earliest instant of the window: a past fact whenever first <= cutoff
        if first > cutoff:
            continue
        known = wf.Known(prices, cutoff)
        j = -(-first // step)
        while (j + 1) * step <= cutoff:
            a, b = wf.price(known.get(j * step), asset), wf.price(known.get((j + 1) * step), asset)
            if a is not None and b is not None:
                out.append((j * step, math.log(b / a)))
            j += 1
    return sorted(out)


def challenger_band(windows, cutoff, ref, k, asset):
    """CH50 / CH80 around the no-change centre ref, or an abstention when fewer than N_MIN windows are known."""
    rets = window_returns(windows, cutoff, k, asset)
    if len(rets) < N_MIN:
        return {"abstain": True, "n_hist": len(rets)}
    xs = sorted(r for _, r in rets)
    q = {p: quantile6(xs, p) for p in QUANTILE_PS}
    out = {"abstain": False, "n_hist": len(rets), "q": q}
    for level, (pl, ph) in LEVELS.items():
        out[f"CH{level}"] = {"point": ref, "dir": None, "lo": ref * math.exp(q[pl]), "hi": ref * math.exp(q[ph])}
    return out


def attach_challenger(windows, issues):
    """Add CH50/CH80 to each issue's model table (same reference, cutoff and clock as #2477); record abstentions."""
    for issue in issues:
        issue["ch_n_hist"], issue["ch_abstain"] = {}, {}
        for d in HORIZONS:
            for a in ASSETS:
                band = challenger_band(windows, issue["monday"], issue["assets"][a]["ref_series"], d, a)
                issue["ch_n_hist"][d] = band["n_hist"]
                issue["ch_abstain"].setdefault(d, {})[a] = band["abstain"]
                if not band["abstain"]:
                    issue["assets"][a]["models"][d]["CH50"] = band["CH50"]
                    issue["assets"][a]["models"][d]["CH80"] = band["CH80"]
    return issues


# --------------------------------------------------------------------------------------------------------- summary
def band_stats(scored, name, n_eff):
    rows = [s[name] for s in scored]
    c = sum(r["cover"] for r in rows) / len(rows)
    return {"coverage": _r(c), "coverage_ci95": _r(wf.wilson(c, n_eff, ALPHA)),
            "coverage_ci_adj24": _r(wf.wilson(c, n_eff, ALPHA_H1_ADJ)),
            "mean_width_pct": _r(sum(r["width"] for r in rows) / len(rows)),
            "is50": _r(sum(r["is0.5"] for r in rows) / len(rows)), "is20": _r(sum(r["is0.2"] for r in rows) / len(rows))}


def summarize(scored, n_eff):
    res = {"n": len(scored), "n_eff": n_eff}
    if not scored:
        return res
    for name in ("CH50", "CH80", "V2", "VOL50", "VOL80"):
        res[name] = band_stats(scored, name, n_eff)
    paired = {}
    for key, ch, other, col in COMPARISONS:
        xs = [s[ch][col] - s[other][col] for s in scored]
        m, ci = wf.mean_ci(xs, n_eff, ALPHA)
        _, ci_adj = wf.mean_ci(xs, n_eff, ALPHA_IS_ADJ)
        paired[key] = {"mean": _r(m), "ci95": _r(ci), "ci_adj12": _r(ci_adj)}
    res["paired"] = paired
    return res


def cell_verdicts(cell):
    if cell["n_eff"] < MIN_NEFF:
        return ["INSUFFICIENT_EVIDENCE"]
    v = []
    for level in LEVELS:
        s, nominal = cell[f"CH{level}"], level / 100
        lo, hi = s["coverage_ci95"]
        v.append(f"CALIBRATED_{level}" if lo <= nominal <= hi else f"UNDER_COVERS_{level}" if hi < nominal else f"OVER_COVERS_{level}")
        alo, ahi = s["coverage_ci_adj24"]
        if not alo <= nominal <= ahi:
            v.append(f"MISCALIBRATED_ADJ_{level}")
    for key, ch, other, _col in COMPARISONS:
        level, tag = ch[2:], "V2" if other == "V2" else "VOL"
        ci = cell["paired"][key]["ci_adj12"]
        if ci and ci[1] < 0:
            v.append(f"BEATS_{tag}_{level}")
        if ci and ci[0] > 0:
            v.append(f"LOSES_TO_{tag}_{level}")
    return v


def global_verdicts(cells, abstention):
    scorable = {k: c for k, c in cells.items() if "INSUFFICIENT_EVIDENCE" not in c["verdicts"]}
    n_s = len(scorable)
    vs = {k: set(c["verdicts"]) for k, c in scorable.items()}
    # H1
    checks = [(k, L) for k in scorable for L in LEVELS]
    n_cal = sum(f"CALIBRATED_{L}" in vs[k] for k, L in checks)
    adj = sorted(f"{k}@{L}" for k, L in checks if f"MISCALIBRATED_ADJ_{L}" in vs[k])
    if n_s < len(cells) / 2:
        h1 = "INSUFFICIENT_EVIDENCE"
    elif adj or (len(checks) - n_cal) > len(checks) / 2:
        h1 = "REJECTED"
    elif n_cal == len(checks):
        h1 = "SUPPORTED"
    else:
        h1 = "PARTIAL"
    # H2 and the secondary VOL comparison
    per_level, reversed_any = {}, False
    for L in LEVELS:
        beats = sum(f"BEATS_V2_{L}" in x for x in vs.values())
        loses = sum(f"LOSES_TO_V2_{L}" in x for x in vs.values())
        rev = loses > n_s / 2
        reversed_any |= rev
        per_level[str(L)] = {"beats": beats, "loses": loses, "scorable": n_s,
                             "verdict": "SUPPORTED" if n_s and beats > n_s / 2 and loses == 0 else "REVERSED" if rev else "NOT_SUPPORTED"}
    n_sup = sum(x["verdict"] == "SUPPORTED" for x in per_level.values())
    h2 = "INSUFFICIENT_EVIDENCE" if n_s < len(cells) / 2 else ("SUPPORTED" if n_sup == 2 else "PARTIAL" if n_sup == 1 else "NOT_SUPPORTED")
    if reversed_any and h2 != "INSUFFICIENT_EVIDENCE":
        h2 += "+REVERSED"
    vol = {str(L): {"beats": sum(f"BEATS_VOL_{L}" in x for x in vs.values()), "loses": sum(f"LOSES_TO_VOL_{L}" in x for x in vs.values()),
                    "scorable": n_s} for L in LEVELS}
    head = []
    if h1 == "REJECTED":
        head.append("KC1:EMPIRICAL_BAND_NOT_CALIBRATED")
    if (h2.startswith("NOT_SUPPORTED") or "REVERSED" in h2) and not any(vol[str(L)]["beats"] for L in LEVELS):
        head.append("KC2:NO_GAIN_OVER_EXISTING_BANDS")
    if abstention["pooled_rate"] is not None and abstention["pooled_rate"] > 0.5:
        head.append("KC3:ABSTENTION_DOMINATED")
    harm = sorted(f"{k}:{t}" for k, x in vs.items() for t in x if t.startswith("LOSES_TO_"))
    if harm:
        head.append("KC4:HARM:" + ",".join(harm))
    if h1 in ("SUPPORTED", "PARTIAL") and h2.split("+")[0] in ("SUPPORTED", "PARTIAL"):
        head.insert(0, "FORWARD_TEST_CANDIDATE_ONLY")
    if not head:
        head.append("NO_KILL_CRITERION_FIRED_NO_POSITIVE_OUTCOME")
    return {"H1": h1, "H1_calibrated_checks": n_cal, "H1_total_checks": len(checks), "H1_miscalibrated_adj": adj,
            "H2": h2, "H2_by_level": per_level, "vol_comparison_by_level": vol, "scorable_cells": n_s, "headline": head}


def evaluate(windows):
    issues, excluded = wf.build_issues(windows)
    attach_challenger(windows, issues)
    cells, neff, abst_rows = {}, {}, {}
    tot_target = tot_abstain = 0
    for d in HORIZONS:
        target = [i for i in issues if i["realized"][d] is not None]
        issued = [i for i in target if not i["ch_abstain"][d]["BTC"]]
        picked = wf.greedy_nonoverlap(issued, d)
        picked_ids = {(r["window"], r["monday"]) for r in picked}
        hist = sorted(i["ch_n_hist"][d] for i in issued)
        neff[str(d)] = {"n_target": len(target), "n_issued": len(issued), "n_abstain": len(target) - len(issued),
                        "n_eff": len(picked), "n_eff_full_sample_2477": len(wf.greedy_nonoverlap(target, d)),
                        "history_windows_min_median_max": [hist[0], hist[len(hist) // 2], hist[-1]] if hist else None,
                        "by_window": {w: {"n_target": sum(r["window"] == w for r in target), "n_issued": sum(r["window"] == w for r in issued),
                                          "n_eff": sum(r["window"] == w for r in picked)} for w in sorted({r["window"] for r in target})}}
        for a in ASSETS:
            if any(i["ch_abstain"][d][a] != i["ch_abstain"][d]["BTC"] for i in target):
                raise AssertionError("abstention must not depend on the asset")
            n_t, n_i = len(target), len(issued)
            tot_target += n_t
            tot_abstain += n_t - n_i
            scored = [wf.score_row(r, a, d) for r in issued]
            cell = summarize(scored, len(picked))
            cell["abstention"] = {"n_target": n_t, "n_abstain": n_t - n_i, "rate": _r((n_t - n_i) / n_t) if n_t else None,
                                  "flag": "ABSTENTION_HIGH" if n_t and (n_t - n_i) / n_t > 0.5 else None}
            eras = {}
            for w, cnt in neff[str(d)]["by_window"].items():
                sub = [wf.score_row(r, a, d) for r in issued if r["window"] == w]
                e = {"label": wf.ERA_LABEL, "n_target": cnt["n_target"], "n_issued": cnt["n_issued"], "n_eff": cnt["n_eff"],
                     "abstention_rate": _r(1 - cnt["n_issued"] / cnt["n_target"]) if cnt["n_target"] else None}
                if sub:
                    for name in ("CH50", "CH80", "V2", "VOL50", "VOL80"):
                        e[f"{name.lower()}_coverage"] = _r(sum(s[name]["cover"] for s in sub) / len(sub))
                eras[w] = e
            cell["eras"] = eras
            non = [wf.score_row(r, a, d) for r in issued if (r["window"], r["monday"]) in picked_ids]
            ns = summarize(non, len(non))
            cell["nonoverlap_crosscheck"] = {"n": ns["n"]} if not non else {
                "n": ns["n"], "ch50_coverage": ns["CH50"]["coverage"], "ch50_coverage_ci95": ns["CH50"]["coverage_ci95"],
                "ch80_coverage": ns["CH80"]["coverage"], "ch80_coverage_ci95": ns["CH80"]["coverage_ci95"],
                "paired_ci95": {k: v["ci95"] for k, v in ns["paired"].items()}}
            cell["verdicts"] = cell_verdicts(cell) if scored else ["INSUFFICIENT_EVIDENCE"]
            cells[f"{a}|{d}"] = cell
        abst_rows[str(d)] = neff[str(d)]["n_abstain"]
    abstention = {"pooled_n_target": tot_target, "pooled_n_abstain": tot_abstain,
                  "pooled_rate": _r(tot_abstain / tot_target) if tot_target else None, "by_horizon_n_abstain": abst_rows}
    allv = [v for c in cells.values() for v in c["verdicts"]]
    out = {"issues_eligible": len(issues), "mondays_excluded": dict(sorted(excluded.items())), "effective_n": neff,
           "abstention": abstention, "cells": cells, "verdict_counts": {k: allv.count(k) for k in sorted(set(allv))}}
    out.update(global_verdicts(cells, abstention))
    return out


def verify_binding(data=DATA):
    """The #2477 tape and issuer binding, plus the pinned harness blob. Raises wf.BindingError before any computation."""
    binding = wf.verify_binding(data)
    harness_raw = HARNESS.read_bytes()
    blob = wf.git_blob(harness_raw)
    if blob != HARNESS_GIT_BLOB:
        raise wf.BindingError(f"harness blob {blob} is not the pinned {HARNESS_GIT_BLOB}")
    binding.update(harness_path=str(HARNESS.relative_to(ROOT)), harness_git_blob=blob,
                   harness_sha256=hashlib.sha256(harness_raw).hexdigest(),
                   harness_git_blob_original_run=HARNESS_GIT_BLOB_ORIGINAL_RUN,
                   harness_sha256_original_run=HARNESS_SHA256_ORIGINAL_RUN,
                   harness_git_blob_reviewed_stack=HARNESS_GIT_BLOB_REVIEWED_STACK,
                   harness_git_blob_pre_historical_load=HARNESS_GIT_BLOB_PRE_HISTORICAL_LOAD,
                   harness_change_since_original_run="REPRODUCTION_BINDING_GATE_CANONICAL_RESULTS_TEXT_AND_HISTORICAL_ISSUER_LOAD_ONLY_METRICS_IDENTICAL")
    return binding


def run(data=DATA):
    """The official reproduction. Refuses (wf.BindingError) unless tape, issuer and harness are the pinned ones."""
    binding = verify_binding(data)
    raw = Path(data).read_bytes()
    result = evaluate(wf.load_windows(data))
    result["meta"] = {
        "contract": CONTRACT, "prereg_commit": PREREG_COMMIT, "base_commit": BASE_COMMIT,
        "data_path": str(Path(data).resolve().relative_to(ROOT)) if Path(data).resolve().is_relative_to(ROOT) else "EXTERNAL",
        "data_sha256": hashlib.sha256(raw).hexdigest(), "harness_sha256": hashlib.sha256(HARNESS.read_bytes()).hexdigest(),
        "challenger": {"centre": "NO_CHANGE_REF_P_M", "band": "EMPIRICAL_QUANTILES_OWN_PAST_K_DAY_LOG_RETURNS",
                       "quantile": "HYNDMAN_FAN_TYPE_6", "grid_anchor": "UNIX_EPOCH", "window": "EXPANDING_POOLED_ALL_RESEARCH_WINDOWS",
                       "n_min": N_MIN, "levels": {str(k): list(v) for k, v in LEVELS.items()}, "ethbtc": "RATIO_SERIES_OWN_RETURNS"},
        "horizons_days": list(HORIZONS), "assets": list(ASSETS), "alpha": ALPHA,
        "family_h1": FAMILY_H1, "alpha_h1_adjusted": _r(ALPHA_H1_ADJ, 8), "family_is": FAMILY_IS, "alpha_is_adjusted": _r(ALPHA_IS_ADJ, 8),
        "min_n_eff": MIN_NEFF, "data_reuse": "SECOND_USE_AFTER_PR_2477_CHALLENGER_CHOSEN_AFTER_ITS_RESULTS",
        "authority": {"research_only": True, "producer_change": False, "activation": False, "settlement": False,
                      "promotion": False, "maximum_classification": "FORWARD_TEST"},
        "reproduction_binding": binding,
    }
    return result


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data", default=str(DATA))
    ap.add_argument("--out", default=str(OUT))
    ap.add_argument("--check", action="store_true", help="fail unless --out already holds this exact output")
    args = ap.parse_args(argv)
    try:
        text = wf.dumps(run(args.data))
    except wf.BindingError as exc:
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

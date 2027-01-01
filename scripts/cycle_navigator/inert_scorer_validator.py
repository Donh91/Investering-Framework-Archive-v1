#!/usr/bin/env python3
"""Inert-scorer validator for the weekly Cycle Navigator (CN repair item 6, Reform 3).

Over the last N Cycle Navigator issues (default 4) it flags every scorer whose forecast
input is constant, or identical to its comparator, and every coverage label that counts
unscored parameters as covered. A flagged scorer passes only when it is labelled in two
places:

1. the label register ``05_CYCLE_NAVIGATOR/INERT_SCORER_LABELS_v1.json``. Historical
   artifacts stay byte-identical, so the register is where their label lives;
2. its producer, so every new artifact carries the label itself.

The validator computes each flag from the stored artifacts on its own; it does not trust
the producer or the register for the flag. It only reads files: no write, no network,
no score, band or forecast change. A label for a scorer that is no longer flagged is
reported as STALE_LABEL, a warning, so fixing a scorer never breaks this check. A flagged
scorer that no label rule covers (for the Strategic Compass: a constant input that is not
the hard-coded call of a constant-rule CN issuer method, e.g. an API-issued week) is
reported as FLAGGED_NO_LABEL_RULE_WARNING, also a warning, so a legitimate future week
never fails the check.

CLI: inert_scorer_validator.py [--repo-root DIR] [--issues N] [--until YYYY-Www]; exit 1
when a flagged scorer that needs a label is unlabelled.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

CONTRACT = "CN_INERT_SCORER_AUDIT_v1"
REGISTER_PATH = "05_CYCLE_NAVIGATOR/INERT_SCORER_LABELS_v1.json"
REGISTER_CONTRACT = "CN_INERT_SCORER_LABELS_v1"
WEEKLY = "05_CYCLE_NAVIGATOR/weekly"
AUTOCAL = "05_CYCLE_NAVIGATOR/autonomous_calibration_v1"
STRATEGIC_ANCHORS = "04_MARKET_LEARNING/handlekompas/strategic/anchors"

STRATEGIC = "strategic_compass_21_30d_outcomes"
V2_EDGE = "cn_v2_edge_freeze"
BASELINE = "deterministic_baseline_vs_cn_weekly_range"
AUTOCAL_LOOP = "cn_autonomous_calibration_loop"
COVERAGE = "cn_internal_precision_coverage_label"

# The validator's own copy of the producer's constant-rule contract (it does not trust the
# producer for the flag). A test pins both copies equal. The set names the CN issuer METHOD whose
# 21-30d call is the hard-coded constant below; a data-driven call must use a new method name.
CONSTANT_RULE_ISSUER_METHODS = frozenset({"CN_OWNER_AUTHORIZED_API_FREE_SEVEN_DAY_v1"})
STRATEGIC_INPUT_FIELDS = ("direction", "btc_direction", "eth_direction", "ethbtc_direction")
CONSTANT_RULE_INPUT = ("NO_EDGE", "NO_EDGE", "NO_EDGE", "NO_EDGE")
SOURCE_MANIFEST = "CYCLE_NAVIGATOR_SOURCE_MANIFEST.json"

# A flagged scorer that no label rule covers (e.g. an API-issued constant call): reported as a
# warning so a legitimate future week never turns CI red, but never silently dropped.
FLAGGED_WARNING = "FLAGGED_NO_LABEL_RULE_WARNING"
WARNING_STATUSES = frozenset({FLAGGED_WARNING, "STALE_LABEL"})

REQUIRED_LABEL = {
    STRATEGIC: "ABSTAIN_BY_CONSTANT_ISSUER_RULE",
    V2_EDGE: "ALL_ABSTAIN_NO_SCORABLE_CLAIM",
    BASELINE: "DEGENERATE_IDENTICAL",
    AUTOCAL_LOOP: "ARCHIVED_INERT",
    COVERAGE: "SCORED_COVERAGE_SHOWN",
}


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _module(name: str) -> Any:
    """Static imports only (no dynamic load), so the S1 closure derivation resolves every edge.
    An unimportable producer emits no label."""
    try:
        if name == "strategic":
            from scripts.learning import strategic_compass_outcomes as mod
        elif name == "v2_edge":
            from scripts.cycle_navigator import build_v2_edge_forecast_freeze as mod
        elif name == "mm_context":
            from scripts.api_agent import build_weekly_calibration_context as mod
        elif name == "autocal":
            from scripts.research import cycle_navigator_calibration_controller as mod
        elif name == "precision":
            from scripts.cycle_navigator import build_internal_precision as mod
        else:
            return None
    except Exception:
        return None
    return mod


def _hook(module: str, attr: str) -> Callable[..., Any] | None:
    mod = _module(module)
    fn = getattr(mod, attr, None) if mod is not None else None
    return fn if callable(fn) else None


def week_id(year: int, week: int) -> str:
    return f"{year:04d}-W{week:02d}"


def last_issue_weeks(repo: Path, n: int, until: tuple[int, int] | None = None) -> list[tuple[int, int]]:
    """The last n ISO weeks, at or before `until` (default: the LATEST pointer), that hold a CN machine package."""
    ptr = _read_json(repo / "05_CYCLE_NAVIGATOR/LATEST_CYCLE_NAVIGATOR_POINTER.json") or {}
    try:
        limit = until or (int(ptr["iso_year"]), int(ptr["iso_week"]))
    except (KeyError, TypeError, ValueError):
        limit = (9999, 99)
    weeks: list[tuple[int, int]] = []
    for path in (repo / WEEKLY).glob("*/W*/CYCLE_NAVIGATOR_MACHINE_PACKAGE.json"):
        m = re.fullmatch(r"W(\d{2})", path.parent.name)
        if m and path.parent.parent.name.isdigit():
            key = (int(path.parent.parent.name), int(m.group(1)))
            if key <= limit:
                weeks.append(key)
    return sorted(weeks)[-n:] if n > 0 else []


def week_dir(year: int, week: int) -> str:
    return f"{WEEKLY}/{year:04d}/W{week:02d}"


# ---------------------------------------------------------------- scorer checks
def issuer_method(repo: Path, year: int, week: int) -> str | None:
    """The issuer method in the week's CN source manifest: the file the producer reads, next to the
    bound machine package. API-issued weeks have no manifest and read None."""
    manifest = _read_json(repo / week_dir(year, week) / SOURCE_MANIFEST)
    method = manifest.get("issuer_method") if isinstance(manifest, dict) else None
    return method if isinstance(method, str) else None


def check_strategic(repo: Path, weeks: list[tuple[int, int]]) -> dict[str, Any]:
    """Strategic Compass 21-30d outcomes score the frozen 21-30d directions of anchors bound to CN.

    Constant inputs over >= 2 issues are flagged. The ABSTAIN_BY_CONSTANT_ISSUER_RULE label is
    required only when EVERY anchor in the window is bound to a constant-rule issuer method and the
    constant is that rule's hard-coded call. Any other constant window (API-issued, or mixed
    issuers) is a non-failing warning: no label rule covers it, and the producer labels by issuer.
    """
    bound: dict[str, tuple[int, int]] = {f"{week_dir(y, w)}/CYCLE_NAVIGATOR_MACHINE_PACKAGE.json": (y, w) for y, w in weeks}
    anchors: list[tuple[tuple[int, int], dict[str, Any]]] = []
    for path in sorted((repo / STRATEGIC_ANCHORS).rglob("SC-*.json")):
        anchor = _read_json(path)
        if not isinstance(anchor, dict):
            continue
        cn = ((anchor.get("source_bindings") or {}).get("cycle_navigator") or {}).get("path")
        if cn in bound:
            anchors.append((bound[cn], anchor))
    inputs = {}
    methods = {}
    for key, anchor in anchors:
        f = anchor.get("strategic_21_30d") or {}
        inputs[anchor.get("anchor_id")] = tuple(str(f.get(k) or "UNAVAILABLE") for k in STRATEGIC_INPUT_FIELDS)
        methods[str(anchor.get("anchor_id"))] = issuer_method(repo, *key)
    covered = sorted({key for key, _ in anchors})
    distinct = set(inputs.values())
    flagged = len(covered) >= 2 and len(distinct) == 1
    constant = next(iter(distinct)) if len(distinct) == 1 else None
    by_constant_rule = bool(methods) and all(m in CONSTANT_RULE_ISSUER_METHODS for m in methods.values())
    required = REQUIRED_LABEL[STRATEGIC] if flagged and by_constant_rule and constant == CONSTANT_RULE_INPUT else None
    warning = None
    if flagged and required is None:
        warning = ("CONSTANT_INPUT_NOT_FROM_A_CONSTANT_ISSUER_RULE: the frozen 21-30d inputs are constant, but not every "
                   "anchor is bound to a constant-rule issuer method with its hard-coded call; review, no label required.")
    producer = None
    if required:
        mod = _module("strategic")
        label_fn = getattr(mod, "abstention_label", None) if mod else None
        score_fn = getattr(mod, "asset_direction_scores", None) if mod else None
        if callable(label_fn) and callable(score_fn):
            labels = []
            for _, anchor in anchors:
                accuracy = score_fn(anchor.get("strategic_21_30d") or {}, "21_30d", None, None, None)
                got = label_fn(repo, anchor, "21_30d", accuracy)
                labels.append(got.get("label") if isinstance(got, dict) else None)
            producer = labels[0] if labels and len(set(labels)) == 1 else None
    return {
        "scorer_id": STRATEGIC,
        "flagged": flagged,
        "flag": "CONSTANT_FORECAST_INPUT" if flagged else None,
        "required_label": required,
        "producer_label": producer,
        "warning": warning,
        "evidence": {
            "issues_covered": [week_id(*k) for k in covered],
            "anchors": sorted(str(a) for a in inputs),
            "frozen_21_30d_inputs": sorted({"/".join(v) for v in distinct}),
            "issuer_methods": dict(sorted(methods.items())),
        },
    }


def check_v2_edge(repo: Path, weeks: list[tuple[int, int]]) -> dict[str, Any]:
    """CN v2 edge freeze: the forecast input is each claim's declared state."""
    per_week = {}
    claim_sets = []
    for y, w in weeks:
        bundle = _read_json(repo / week_dir(y, w) / "CYCLE_NAVIGATOR_V2_EDGE_FREEZE.json")
        claims = bundle.get("claims") if isinstance(bundle, dict) else None
        if not isinstance(claims, list):
            per_week[week_id(y, w)] = None
            continue
        eligible = sum(1 for c in claims if isinstance(c, dict) and c.get("declared_state") == "ELIGIBLE")
        per_week[week_id(y, w)] = {"claims": len(claims), "eligible": eligible}
        claim_sets.append(claims)
    flagged = len(weeks) >= 2 and len(claim_sets) == len(weeks) and all(
        v and v["claims"] > 0 and v["eligible"] == 0 for v in per_week.values())
    producer = None
    if flagged:
        fn = _hook("v2_edge", "week_claim_label")
        if fn:
            labels = {(fn(c) or {}).get("label") for c in claim_sets}
            producer = labels.pop() if len(labels) == 1 else None
    return {
        "scorer_id": V2_EDGE,
        "flagged": flagged,
        "flag": "CONSTANT_FORECAST_INPUT" if flagged else None,
        "required_label": REQUIRED_LABEL[V2_EDGE] if flagged else None,
        "producer_label": producer,
        "evidence": {"per_week": per_week},
    }


def _cn_band(repo: Path, y: int, w: int) -> dict[str, tuple[Any, Any]] | None:
    freeze = _read_json(repo / week_dir(y, w) / "CYCLE_NAVIGATOR_FORECAST_FREEZE.json")
    if not isinstance(freeze, dict):
        return None
    return {a: (freeze.get(f"{a.lower()}_range_low"), freeze.get(f"{a.lower()}_range_high")) for a in ("BTC", "ETH")}


def _baseline_band(repo: Path, y: int, w: int) -> dict[str, tuple[Any, Any]] | None:
    value = _read_json(repo / f"05_CYCLE_NAVIGATOR/range_baselines/forecasts/{y:04d}/W{w:02d}.json")
    assets = value.get("assets") if isinstance(value, dict) else None
    if not isinstance(assets, dict):
        return None
    return {a: ((assets.get(a) or {}).get("low"), (assets.get(a) or {}).get("high")) for a in ("BTC", "ETH")}


def bands_identical(cn: dict[str, tuple[Any, Any]] | None, base: dict[str, tuple[Any, Any]] | None) -> bool | None:
    """True when the CN weekly band equals the baseline band at the CN freeze's cent precision."""
    if cn is None or base is None:
        return None
    for asset in ("BTC", "ETH"):
        pair = cn[asset] + base[asset]
        if not all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in pair):
            return None
        if round(float(base[asset][0]), 2) != float(cn[asset][0]) or round(float(base[asset][1]), 2) != float(cn[asset][1]):
            return False
    return True


def identical_since(repo: Path, last: tuple[int, int]) -> str | None:
    """Earliest week of the unbroken run of identical weeks that ends at `last`."""
    all_weeks = last_issue_weeks(repo, 10_000, last)
    since = None
    for y, w in reversed(all_weeks):
        if bands_identical(_cn_band(repo, y, w), _baseline_band(repo, y, w)) is True:
            since = week_id(y, w)
        else:
            break
    return since


def check_baseline(repo: Path, weeks: list[tuple[int, int]]) -> dict[str, Any]:
    """Deterministic range baseline vs Official CN weekly range: the comparator."""
    per_week = {week_id(y, w): bands_identical(_cn_band(repo, y, w), _baseline_band(repo, y, w)) for y, w in weeks}
    flagged = len(weeks) >= 2 and all(v is True for v in per_week.values())
    since = identical_since(repo, weeks[-1]) if flagged else None
    producer = None
    if flagged:
        fn = _hook("mm_context", "load_deterministic_range_learning")
        if fn:
            y, w = weeks[-1]
            out = fn(repo, y, w, 0)
            window = {week_id(y2, w2) for y2, w2 in weeks}
            statuses = {r.get("cn_comparison_status") for r in out.get("recent_scores", [])
                        if week_id(r.get("target_iso_year", 0), r.get("target_iso_week", 0)) in window}
            # A week the calibration cohort gate excludes has no row; its label is the producer's CN_COMPARISON_* reason.
            for entry in (out.get("cohort") or {}).get("excluded_weeks", []):
                if isinstance(entry, dict) and entry.get("week") in window:
                    statuses |= {r[len("CN_COMPARISON_"):] for r in entry.get("reasons", [])
                                 if isinstance(r, str) and r.startswith("CN_COMPARISON_")}
            producer = statuses.pop() if len(statuses) == 1 else None
    return {
        "scorer_id": BASELINE,
        "flagged": flagged,
        "flag": "IDENTICAL_TO_COMPARATOR" if flagged else None,
        "required_label": REQUIRED_LABEL[BASELINE] if flagged else None,
        "required_since": since,
        "producer_label": producer,
        "evidence": {"per_week_identical": per_week, "identical_since": since},
    }


def check_autocal(repo: Path, weeks: list[tuple[int, int]]) -> dict[str, Any]:
    """The autonomous calibration loop scores eligible verified rows; it has none."""
    state = _read_json(repo / AUTOCAL / "STATE.json")
    rows: list[dict[str, str]] = []
    try:
        with (repo / AUTOCAL / "ACTION_LEDGER.csv").open(newline="", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
    except OSError:
        rows = []
    state_n = state.get("eligible_verified_row_n") if isinstance(state, dict) else None
    ledger_n = [r.get("eligible_row_n") for r in rows]
    flagged = state_n == 0 and bool(rows) and all(str(n).strip() == "0" for n in ledger_n)
    producer = None
    if flagged:
        fn = _hook("autocal", "archive_status")
        if fn:
            got = fn(repo / AUTOCAL)
            producer = got.get("status") if isinstance(got, dict) else None
    return {
        "scorer_id": AUTOCAL_LOOP,
        "flagged": flagged,
        "flag": "NO_ELIGIBLE_INPUT" if flagged else None,
        "required_label": REQUIRED_LABEL[AUTOCAL_LOOP] if flagged else None,
        "producer_label": producer,
        "evidence": {
            "state_eligible_verified_row_n": state_n,
            "ledger_eligible_row_n": ledger_n,
            "excluded": ((state or {}).get("retained_outcome_join") or {}).get("excluded") if isinstance(state, dict) else None,
        },
    }


def check_coverage(repo: Path, weeks: list[tuple[int, int]]) -> dict[str, Any]:
    """The internal precision box must not show unscored (NOT_EVALUABLE) parameters as coverage."""
    per_week = {}
    cards = []
    for y, w in weeks:
        card = _read_json(repo / week_dir(y, w) / "CYCLE_NAVIGATOR_INTERNAL_PRECISION_SCORECARD.json")
        if not isinstance(card, dict):
            per_week[week_id(y, w)] = None
            continue
        per_week[week_id(y, w)] = {k: card.get(k) for k in ("mature_parameter_count", "accounted_parameter_count", "scored_parameter_count")}
        cards.append(card)
    flagged = bool(cards) and any(
        isinstance(c.get("scored_parameter_count"), int) and isinstance(c.get("accounted_parameter_count"), int)
        and c["scored_parameter_count"] < c["accounted_parameter_count"] for c in cards)
    producer = None
    if flagged:
        fn = _hook("precision", "build_box")
        if fn:
            ok = True
            for card in cards:
                try:
                    line = fn(card, {}, {"status": "UNAVAILABLE"}, 0).splitlines()[1]
                except Exception:
                    ok = False
                    break
                if f"Scored {card.get('scored_parameter_count')}/{card.get('mature_parameter_count')}" not in line:
                    ok = False
            producer = REQUIRED_LABEL[COVERAGE] if ok else None
    return {
        "scorer_id": COVERAGE,
        "flagged": flagged,
        "flag": "COVERAGE_LABEL_COUNTS_UNSCORED" if flagged else None,
        "required_label": REQUIRED_LABEL[COVERAGE] if flagged else None,
        "producer_label": producer,
        "evidence": {"per_week": per_week},
    }


CHECKS = (check_strategic, check_v2_edge, check_baseline, check_autocal, check_coverage)


def audit(repo: Path, n: int = 4, until: tuple[int, int] | None = None) -> dict[str, Any]:
    repo = Path(repo).resolve()
    weeks = last_issue_weeks(repo, n, until)
    register = _read_json(repo / REGISTER_PATH)
    labels = (register.get("scorers") or {}) if isinstance(register, dict) and register.get("contract") == REGISTER_CONTRACT else {}
    results = []
    for check in CHECKS:
        r = check(repo, weeks)
        entry = labels.get(r["scorer_id"]) if isinstance(labels.get(r["scorer_id"]), dict) else {}
        r["register_label"] = entry.get("label")
        problems = []
        if r["flagged"] and r["required_label"]:
            if r["register_label"] != r["required_label"]:
                problems.append("REGISTER_LABEL_MISSING_OR_WRONG")
            if r["producer_label"] != r["required_label"]:
                problems.append("PRODUCER_LABEL_MISSING_OR_WRONG")
            if r["scorer_id"] == BASELINE and entry.get("identical_since_iso_week") != r.get("required_since"):
                problems.append("REGISTER_SINCE_WEEK_WRONG")
            r["status"] = "UNLABELLED" if problems else "LABELLED"
        elif r["flagged"]:
            r["status"] = FLAGGED_WARNING
        else:
            r["status"] = "STALE_LABEL" if r["register_label"] else "NOT_FLAGGED"
        r["problems"] = problems
        results.append(r)
    unlabelled = [r["scorer_id"] for r in results if r["status"] == "UNLABELLED"]
    warnings = [{"scorer_id": r["scorer_id"], "status": r["status"],
                 "reason": r.get("warning") or "Labelled in the register but no longer flagged in this window."}
                for r in results if r["status"] in WARNING_STATUSES]
    return {
        "contract": CONTRACT,
        "authority": "READ_ONLY_LABEL_AUDIT_NO_SCORE_OR_FORECAST_CHANGE",
        "issues_audited": [week_id(*k) for k in weeks],
        "register_path": REGISTER_PATH,
        "status": "FAIL" if unlabelled else "PASS",
        "flagged": [r["scorer_id"] for r in results if r["flagged"]],
        "unlabelled": unlabelled,
        "warnings": warnings,
        "scorers": results,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--repo-root", type=Path, default=ROOT)
    ap.add_argument("--issues", type=int, default=4)
    ap.add_argument("--until", help="last ISO week to audit, YYYY-Www (default: the LATEST pointer)")
    args = ap.parse_args(argv)
    until = None
    if args.until:
        m = re.fullmatch(r"(\d{4})-W(\d{2})", args.until)
        if not m:
            raise SystemExit("invalid --until; expected YYYY-Www")
        until = (int(m.group(1)), int(m.group(2)))
    result = audit(args.repo_root, args.issues, until)
    print(json.dumps(result, indent=2, sort_keys=True, default=str))
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())

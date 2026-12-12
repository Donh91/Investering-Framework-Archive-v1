"""Scoreboard #1596 runner: one locked registration plus committed inputs gives one verdict document.

Deterministic and offline. ``now`` is always injected (the CLI requires
``--now``); nothing reads the clock, the network or git, and nothing is
written: the CLI prints the verdict bytes to stdout. Not wired to any
workflow (WO-CN2-04 does the wiring).

Input contract for ``committed_at_utc`` (first main commit time of the
record), which a loader must fill from git, never from the record itself:
  * F-INT rows: the commit that first holds the row's outcome y (the 23:00Z
    y bar). The arrival guard compares it with the y close plus the grace; a
    loader that stamps the forecast's issue commit instead would disable it.
  * F-PRB rows: the commit that first holds the day's forecast state. The
    knowledge guard compares it with forecast_clock_utc; a loader that stamps
    the scoring commit instead would make every row LATE_FORECAST_COMMIT, and
    one that copies forecast_clock_utc would disable the guard.
  * Bars (F-EVT and F-PRB): the commit that first holds the bar.
  * F-EVT receipts and ledger rows: the commit that first holds the record.

Usage:
    python -m scripts.research.scoreboard_1596.runner --registration <json> --inputs <json> \
        --now <ISO-UTC> --lock-commit-utc <ISO-UTC>
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.research.scoreboard_1596 import (  # noqa: E402
    event_family,
    interval_family,
    probability_family,
    schema,
    verdict,
)


def _base(registration: Mapping[str, Any], registration_sha256: str, now: datetime, inputs: Mapping[str, Any]) -> dict:
    return {
        "contract": schema.VERDICT_CONTRACT,
        "registration_id": registration.get("id") if isinstance(registration, Mapping) else None,
        "registration_sha256": registration_sha256,
        "prereg_sha256": registration.get("prereg_sha256") if isinstance(registration, Mapping) else None,
        "family": registration.get("family") if isinstance(registration, Mapping) else None,
        "evaluated_at_utc": schema.iso(now),
        "inputs_sha256": schema.sha256_bytes(schema.canonical_bytes(_canonical_inputs(inputs))),
        "authority": {"research_only": True, "verdict_is_record_not_action": True, "dispatch": False,
                      "trading": False, "paid_call": False},
    }


RECORD_LISTS = ("rows", "bars", "receipts", "ledger")


def _finite_only(value: Any) -> Any:
    """A copy where every NaN or infinite float becomes the string "NaN", "Infinity" or "-Infinity".

    Strict JSON has no such numbers; as strings they are non-numeric, so a price,
    band or outcome carrying one is missing (UNTESTABLE), never a crash or a pass.
    """
    if isinstance(value, float) and not math.isfinite(value):
        return "NaN" if math.isnan(value) else ("Infinity" if value > 0 else "-Infinity")
    if isinstance(value, Mapping):
        return {k: _finite_only(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_finite_only(v) for v in value]
    return value


def normalize_inputs(inputs: Any) -> dict:
    """Inputs as read by the families: non-finite floats as strings, and each record list a list.

    A record list given as anything but a list is read as a one-record list, so
    a malformed value is one malformed record (excluded or UNTESTABLE), never
    silently iterated. Inputs that are not an object are kept under
    ``inputs_not_an_object`` and nothing else is read.
    """
    if not isinstance(inputs, Mapping):
        return {"inputs_not_an_object": _finite_only(inputs)}
    out = _finite_only(dict(inputs))
    for key in RECORD_LISTS:
        if key in out and out[key] is not None and not isinstance(out[key], list):
            out[key] = [out[key]]
    return out


def _canonical_inputs(inputs: Mapping[str, Any]) -> dict:
    """Inputs with every list sorted by canonical bytes, so input order never changes a digest."""
    def norm(value: Any) -> Any:
        if isinstance(value, Mapping):
            return {k: norm(v) for k, v in value.items()}
        if isinstance(value, list):
            return sorted((norm(v) for v in value), key=schema.canonical_bytes)
        return value
    return norm(dict(inputs))


def _bars(records: Sequence[Mapping[str, Any]], now: datetime) -> dict[datetime, dict[str, Any]]:
    """Admitted hourly bars with their first main commit.

    The earliest committed record with a finite close > 0 holds a bar. A record
    without one holds nothing, so a valid backfill may fill the bar; barrier_outcome
    ignores it when it was committed after the row's cutoff. A held record whose
    low is missing is not repaired by a later record: its full bar stays missing
    (UNTESTABLE), never quiet.
    """
    admitted, _ = schema.split_admitted(records, now)
    ordered = sorted(admitted, key=lambda r: (schema.committed_at(r), schema.canonical_bytes(r.get("doc"))))
    out: dict[datetime, dict[str, Any]] = {}
    for record in ordered:
        doc = record.get("doc") if isinstance(record.get("doc"), Mapping) else {}
        t = schema.parse_utc(doc.get("bar_open_utc"))
        if t is not None and t not in out and probability_family.observed(doc, False) is not None:
            out[t] = {"close": doc.get("close"), "low": doc.get("low"), "committed_at": schema.committed_at(record)}
    return out


def run_interval(registration: Mapping[str, Any], inputs: Mapping[str, Any], now: datetime) -> dict[str, Any]:
    inputs = normalize_inputs(inputs)
    p = interval_family.family_params(registration)
    subject, comparators = p["subject"], p["comparators"]
    derived = [c for c in comparators if p["constructions"][c] == interval_family.EQUAL_WIDTH_AROUND_P0]
    rows = []
    for row in inputs.get("rows") or []:
        if not isinstance(row, Mapping):
            rows.append(row)  # score_rows excludes it (EXCLUDED_PROVENANCE_MISSING)
            continue
        row = dict(row)
        forecasts = dict(row["forecasts"]) if isinstance(row.get("forecasts"), Mapping) else {}
        clocks = dict(row["issue_clocks"]) if isinstance(row.get("issue_clocks"), Mapping) else {}
        # An equal-width comparator is built from the row: the subject's own width around the row's P0,
        # known when the subject is. It is never read from the inputs.
        for cid in derived:
            forecasts[cid] = interval_family.eqw_band(row.get("p0"), forecasts.get(subject))
            clocks[cid] = clocks.get(subject)
        row["forecasts"], row["issue_clocks"] = forecasts, clocks
        rows.append(row)
    calendar = set(verdict.calendar_weeks(registration))
    # arrival_rule: a week is scored only after its end plus the grace.
    rows = [r for r in rows if not isinstance(r, Mapping)
            or (isinstance(r.get("week"), str) and r["week"] in calendar
                and schema.week_end(r["week"]) + p["grace"] <= now)]
    scored, excluded = interval_family.score_rows(rows, [subject, *comparators], p["alpha"], now,
                                                  require_issue_clocks=True, grace=p["grace"],
                                                  assets=p["assets"] or None)
    weeks = interval_family.week_table(scored, subject, comparators, p["min_rows"], p["tie_epsilon"])
    decision = verdict.decide_looks(weeks, registration, now, subject=subject,
                                    method_changed=inputs.get("method_changed") is True)
    # Unrounded means stay internal; the record carries them to 6 decimals.
    public_weeks = [{k: v for k, v in w.items() if k != "mean_interval_score"} for w in weeks]
    return {**decision, "weeks": public_weeks, "rows": scored, "excluded": excluded,
            "parameters": {"alpha": p["alpha"], "tie_epsilon": p["tie_epsilon"], "min_rows": p["min_rows"]}}


def run_probability(registration: Mapping[str, Any], inputs: Mapping[str, Any], now: datetime, *,
                    vdr_verdict: Any = None) -> dict[str, Any]:
    inputs = normalize_inputs(inputs)
    p = probability_family.params(registration)
    bars = _bars(inputs.get("bars") or [], now)
    calendar = set(verdict.calendar_weeks(registration))
    rows = []
    for row in inputs.get("rows") or []:
        if not isinstance(row, Mapping):
            rows.append(row)  # score_rows excludes it (EXCLUDED_PROVENANCE_MISSING)
            continue
        if not isinstance(row.get("week"), str) or row["week"] not in calendar \
                or schema.week_end(row["week"]) + p["grace"] > now:
            continue
        outcome = probability_family.barrier_outcome(row.get("start_price"), schema.parse_utc(row.get("forecast_clock_utc")),
                                                     bars, p["horizon_hours"], p["level_pct"], now, p["grace"])
        rows.append({**row, "outcome": outcome})
    keys: dict = {}
    scored, excluded = probability_family.score_rows(rows, p, now, keys=keys)
    pair_keys = probability_family.week_pair_keys(scored, keys)
    comparators = list(p["comparators"])
    weeks = probability_family.week_table(scored, comparators, p["min_rows"], p["tie_epsilon"])
    decision = verdict.decide_looks(weeks, registration, now, method_changed=inputs.get("method_changed") is True)
    if p["kill_kind"] == probability_family.CONSTANT_STATE_SHARE:
        kill = {"constant_state_kill": probability_family.constant_state_kill(weeks, p["kill_rule"]),
                "subject_weeks": probability_family.subject_weeks(weeks, pair_keys)}
    else:
        # The VDR_v1 second comparator comes only from a verdict passed by code (vdr_verdict), read at this
        # evaluation time; a raw inputs map is refused (declared identity is not proof of origin). No caller
        # passes one yet: the WO-CN2-04 loader must first prove the verdict's first main commit and custody.
        vdr_weeks = None if vdr_verdict is None else probability_family.vdr_weeks_from_verdict(vdr_verdict, as_of=now)
        renewal = probability_family.renewal_kill(weeks, p, vdr_weeks=vdr_weeks, pair_keys=pair_keys)
        if vdr_verdict is not None and not vdr_weeks:
            renewal = {**renewal, "vdr_pairing": {"status": "UNPAIRED", "reason": "VDR_VERDICT_REJECTED"}}
        elif vdr_verdict is None and "vdr_weeks" in inputs:
            renewal = {**renewal, "vdr_pairing": {"status": "DISABLED", "reason": "RAW_VDR_MAP_REFUSED"}}
        kill = {"renewal_kill": renewal}
    public_weeks = [{k: v for k, v in w.items() if k != "mean_brier"} for w in weeks]
    return {**decision, **kill, "weeks": public_weeks, "rows": scored, "excluded": excluded}


def run(registration: Any, inputs: Mapping[str, Any], now: datetime, *, registration_sha256: str,
        lock_commit_utc: datetime | None, vdr_verdict: Any = None) -> dict[str, Any]:
    """One verdict. ``vdr_verdict`` (code only, never from the inputs or the CLI) is the RISK_VDR_v1 verdict
    for RISK_STATE_BRIER_v1's renewal kill; see run_probability.

    A supplied verdict is evidence the result depends on, so the record binds it as ``vdr_verdict_sha256``
    (sha256 of its canonical bytes) next to ``inputs_sha256``, and the comparator reads exactly those bytes
    parsed back, never the caller's object: one digest always means one result. A verdict with no canonical
    JSON form gets ``None`` and pairs nothing (CLIMATOLOGY). Without a verdict the record is unchanged."""
    inputs = normalize_inputs(inputs)
    doc = _base(registration if isinstance(registration, Mapping) else {}, registration_sha256, now, inputs)
    if vdr_verdict is not None:
        try:
            canonical = schema.canonical_bytes(vdr_verdict)
        except (TypeError, ValueError, RecursionError):
            doc["vdr_verdict_sha256"] = None
            vdr_verdict = {}  # not reproducible, so never a comparator: vdr_weeks_from_verdict rejects it
        else:
            doc["vdr_verdict_sha256"] = schema.sha256_bytes(canonical)
            vdr_verdict = json.loads(canonical)  # score what was hashed (a tuple becomes the list it is written as)
    errors = schema.validate_registration(registration, lock_commit_utc=lock_commit_utc)
    if errors:
        return {**doc, "verdict": schema.INVALID_REGISTRATION, "errors": errors}
    family = registration["family"]
    if family == "F-INT":
        detail = run_interval(registration, inputs, now)
    elif family == "F-PRB":
        detail = run_probability(registration, inputs, now, vdr_verdict=vdr_verdict)
    elif registration["metric"].get("name") == "EVENT_GATE":
        detail = event_family.evaluate_p1_gate(registration, inputs, now)
    elif registration["metric"].get("name") == "EVENT_KILL":
        detail = event_family.evaluate_p1_kill(registration, inputs, now)
    else:
        return {**doc, "verdict": schema.INVALID_REGISTRATION, "errors": ["UNKNOWN_EVENT_METRIC"]}
    out = {**doc, **detail, "errors": []}
    if out["verdict"] not in schema.VERDICTS:
        raise AssertionError("verdict outside the enum: " + str(out["verdict"]))
    return out


def render(doc: Mapping[str, Any]) -> bytes:
    return schema.render(doc)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--registration", required=True, type=Path)
    parser.add_argument("--inputs", required=True, type=Path)
    parser.add_argument("--now", required=True, help="evaluation time, ISO 8601 with an offset (UTC)")
    parser.add_argument("--lock-commit-utc", required=True,
                        help="first main commit time holding the registration blob")
    args = parser.parse_args(argv)
    now = schema.parse_utc(args.now)
    if now is None:
        parser.error("--now must be an ISO timestamp with an offset")
    registration, digest = schema.load_registration(args.registration)
    inputs = json.loads(args.inputs.read_text(encoding="utf-8"))
    doc = run(registration, inputs, now, registration_sha256=digest,
              lock_commit_utc=schema.parse_utc(args.lock_commit_utc))
    sys.stdout.buffer.write(render(doc))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

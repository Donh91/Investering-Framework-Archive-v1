"""Scoreboard #1596 runner: one locked registration plus committed inputs gives one verdict document.

Deterministic and offline. ``now`` is always injected (the CLI requires
``--now``); nothing reads the clock, the network or git, and nothing is
written: the CLI prints the verdict bytes to stdout. Not wired to any
workflow (WO-CN2-04 does the wiring).

Usage:
    python -m scripts.research.scoreboard_1596.runner --registration <json> --inputs <json> \
        --now <ISO-UTC> --lock-commit-utc <ISO-UTC>
"""
from __future__ import annotations

import argparse
import json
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
    """Admitted hourly bars with their first main commit; the earliest committed record of a bar holds it."""
    admitted, _ = schema.split_admitted(records, now)
    ordered = sorted(admitted, key=lambda r: (schema.committed_at(r), schema.canonical_bytes(r.get("doc"))))
    out: dict[datetime, dict[str, Any]] = {}
    for record in ordered:
        doc = record.get("doc") if isinstance(record.get("doc"), Mapping) else {}
        t = schema.parse_utc(doc.get("bar_open_utc"))
        if t is not None and t not in out:
            out[t] = {"close": doc.get("close"), "low": doc.get("low"), "committed_at": schema.committed_at(record)}
    return out


def run_interval(registration: Mapping[str, Any], inputs: Mapping[str, Any], now: datetime) -> dict[str, Any]:
    p = interval_family.family_params(registration)
    subject, comparators = p["subject"], p["comparators"]
    derived = [c for c in comparators if p["constructions"][c] == interval_family.EQUAL_WIDTH_AROUND_P0]
    rows = []
    for row in inputs.get("rows") or []:
        row = dict(row)
        forecasts = dict(row.get("forecasts") or {})
        clocks = dict(row.get("issue_clocks") or {})
        # An equal-width comparator is built from the row: the subject's own width around the row's P0,
        # known when the subject is. It is never read from the inputs.
        for cid in derived:
            forecasts[cid] = interval_family.eqw_band(row.get("p0"), forecasts.get(subject))
            clocks[cid] = clocks.get(subject)
        row["forecasts"], row["issue_clocks"] = forecasts, clocks
        rows.append(row)
    calendar = set(verdict.calendar_weeks(registration))
    # arrival_rule: a week is scored only after its end plus the grace.
    rows = [r for r in rows if r.get("week") in calendar and schema.week_end(str(r["week"])) + p["grace"] <= now]
    scored, excluded = interval_family.score_rows(rows, [subject, *comparators], p["alpha"], now,
                                                  require_issue_clocks=True, grace=p["grace"])
    weeks = interval_family.week_table(scored, subject, comparators, p["min_rows"], p["tie_epsilon"])
    decision = verdict.decide_looks(weeks, registration, now, subject=subject,
                                    method_changed=bool(inputs.get("method_changed")))
    # Unrounded means stay internal; the record carries them to 6 decimals.
    public_weeks = [{k: v for k, v in w.items() if k != "mean_interval_score"} for w in weeks]
    return {**decision, "weeks": public_weeks, "rows": scored, "excluded": excluded,
            "parameters": {"alpha": p["alpha"], "tie_epsilon": p["tie_epsilon"], "min_rows": p["min_rows"]}}


def run_probability(registration: Mapping[str, Any], inputs: Mapping[str, Any], now: datetime) -> dict[str, Any]:
    p = probability_family.params(registration)
    bars = _bars(inputs.get("bars") or [], now)
    calendar = set(verdict.calendar_weeks(registration))
    rows = []
    for row in inputs.get("rows") or []:
        if row.get("week") not in calendar or schema.week_end(str(row["week"])) + p["grace"] > now:
            continue
        outcome = probability_family.barrier_outcome(row.get("start_price"), schema.parse_utc(row.get("forecast_clock_utc")),
                                                     bars, p["horizon_hours"], p["level_pct"], now, p["grace"])
        rows.append({**row, "outcome": outcome})
    scored, excluded = probability_family.score_rows(rows, p, now)
    comparators = list(p["comparators"])
    weeks = probability_family.week_table(scored, comparators, p["min_rows"], p["tie_epsilon"])
    decision = verdict.decide_looks(weeks, registration, now, method_changed=bool(inputs.get("method_changed")))
    kill = probability_family.renewal_kill(weeks, p, vdr_weeks=inputs.get("vdr_weeks"))
    public_weeks = [{k: v for k, v in w.items() if k != "mean_brier"} for w in weeks]
    return {**decision, "renewal_kill": kill, "weeks": public_weeks, "rows": scored, "excluded": excluded}


def run(registration: Any, inputs: Mapping[str, Any], now: datetime, *, registration_sha256: str,
        lock_commit_utc: datetime | None) -> dict[str, Any]:
    doc = _base(registration if isinstance(registration, Mapping) else {}, registration_sha256, now, inputs)
    errors = schema.validate_registration(registration, lock_commit_utc=lock_commit_utc)
    if errors:
        return {**doc, "verdict": schema.INVALID_REGISTRATION, "errors": errors}
    family = registration["family"]
    if family == "F-INT":
        detail = run_interval(registration, inputs, now)
    elif family == "F-PRB":
        detail = run_probability(registration, inputs, now)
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

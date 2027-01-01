#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import json
import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

UTC = timezone.utc


def scientific_eligible(row: dict[str, Any]) -> int:
    """Physical maturity cannot substitute for verified scientific eligibility."""
    value, physical = row.get("scientific_score_eligible_outcome_count"), row.get("matured_outcome_count")
    return value if type(value) is int and value >= 0 and type(physical) is int and value <= physical else 0


def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text())
    except Exception:
        return default


def candidate_action(row: dict[str, Any], admission: dict[str, Any] | None) -> dict[str, Any]:
    admission_status = (admission or {}).get("status") or row.get("scientific_admission_status") or "UNAVAILABLE"
    state = str(row.get("state") or "UNKNOWN")
    eligible_count = scientific_eligible(row)
    if admission_status == "SEMANTIC_DUPLICATE_KEEP_SHADOW":
        action, reason = "ARCHIVE_ONLY_DUPLICATE", "semantic duplicate, preserve history but do not spend new prospective execution"
    elif admission_status in {"TARGET_UNIT_QUARANTINED", "BLOCKED_INVALID_TARGET", "KEEP_SHADOW_INSUFFICIENT_COMBINATION"}:
        action, reason = "KEEP_QUARANTINED", "scientific admission did not permit forward execution"
    elif admission_status == "WAITING_FOR_MAPPING" or state == "WAITING_FOR_MAPPING":
        action, reason = "WAIT_FOR_MAPPING", "candidate is not machine-mappable yet"
    elif state in {"WAITING_FOR_DATA", "PROPOSED", "INCUBATING", "FIRED_NO_TARGET", "WAITING_FOR_MATURITY"}:
        action, reason = "WAIT_FOR_MORE_PROSPECTIVE_EVIDENCE", "insufficient mature prospective evidence for lifecycle escalation"
    elif state in {"MATURED_SUPPORTED", "MATURED_NOT_SUPPORTED"} and eligible_count == 0:
        action, reason = "WAIT_FOR_MORE_PROSPECTIVE_EVIDENCE", "no independently score-eligible outcomes"
    elif state == "MATURED_SUPPORTED":
        action, reason = "RUN_INCREMENTAL_VALUE_AND_ADVERSARIAL_REVIEW", "supportive outcome exists, but promotion still requires baseline, controls, regime and complexity review"
    elif state == "MATURED_NOT_SUPPORTED":
        action, reason = "RUN_FAILURE_AND_RETIREMENT_REVIEW", "negative prospective evidence exists, retirement requires evidence-aware review rather than age expiry"
    elif state == "MATURED_INCONCLUSIVE":
        action, reason = "KEEP_SHADOW_INCONCLUSIVE", "matured evidence is inconclusive"
    elif state == "TARGET_UNIT_QUARANTINED":
        action, reason = "KEEP_QUARANTINED", "legacy target-unit ambiguity"
    else:
        action, reason = "CONTINUE_OBSERVING", "no stronger lifecycle transition is justified"
    return {
        "candidate_id": row.get("candidate_id"),
        "title": row.get("title"),
        "kind": row.get("kind"),
        "lifecycle_state": state,
        "scientific_admission_status": admission_status,
        "matured_outcome_count": row.get("matured_outcome_count", 0),
        "scientific_score_eligible_outcome_count": eligible_count,
        "replication_receipts": row.get("replication_receipts", []),
        "selected_action": action,
        "reason": reason,
        "canonical_effect": False,
        "portfolio_execution": False,
    }


# Reporting only. Never feed counts into decisions, model summaries or the escalation queue.
FIRST_REFUSALS = frozenset({
    "FORECAST_SOURCE_ANCHOR_REJECTED", "SETTLEMENT_SOURCE_ANCHOR_REJECTED",
    "BINDING_OR_OTHER_VALIDATION_REJECTED", "OUTCOME_PREREQUISITE_NOT_MET",
})


def _roster(rows):
    if not isinstance(rows, list) or not rows:
        raise ValueError("missing roster")
    result = {}
    for row in rows:
        cid = row["candidate_id"]
        if not re.fullmatch(r"EC-[0-9a-f]{20}", cid) or cid in result:
            raise ValueError("invalid or duplicate candidate")
        result[cid] = row
    return result


def nonadmission_diagnostic(lifecycle, admissions, actions, generated_at):
    """Explain first refusals for MATURED_INCONCLUSIVE only. Unknown is never zero."""
    unavailable = {"status": "UNAVAILABLE"}
    try:
        if (lifecycle["contract"] != "EXPERIMENT_LIFECYCLE_REGISTRY_v1"
                or lifecycle["outcome_count_contract"] != "EXPERIMENT_OUTCOME_COUNTS_v2"
                or admissions["contract"] != "EXPERIMENT_SCIENTIFIC_ADMISSION_REGISTRY_v1"):
            return unavailable
        stamp = lifecycle["generated_at_utc"]
        if (stamp != admissions["generated_at_utc"]
                or lifecycle["authority"] != "SHADOW_ONLY_NO_AUTOMATIC_PROMOTION"
                or admissions["authority"] != "RESEARCH_ONLY_NON_CANONICAL"):
            return unavailable
        fmt = "%Y-%m-%dT%H:%M:%SZ"
        if datetime.strptime(stamp, fmt) > datetime.strptime(generated_at, fmt):
            return unavailable
        registry = _roster(lifecycle["candidates"])
        admitted = _roster(admissions["candidates"])
        weekly = _roster(actions)
        for source in (lifecycle, admissions):
            if type(source["candidate_count"]) is not int or source["candidate_count"] != len(registry):
                return unavailable
        if registry.keys() != admitted.keys() or registry.keys() != weekly.keys():
            return unavailable

        groups, refusals = Counter(), Counter()
        by_candidate = {}
        missing_rule = 0
        for cid, row in registry.items():
            action = weekly[cid]
            status = admitted[cid]["status"]
            if (not isinstance(status, str) or not status or not isinstance(row["state"], str)
                    or status != row["scientific_admission_status"]
                    or not re.fullmatch(r"[a-f0-9]{64}", row["semantic_fingerprint"])
                    or admitted[cid]["semantic_fingerprint"] != row["semantic_fingerprint"]
                    or action != candidate_action(row, admitted[cid])
                    or action["canonical_effect"] is not False or action["portfolio_execution"] is not False):
                return unavailable
            for key in ("matured_outcome_count", "scientific_score_eligible_outcome_count"):
                if type(row[key]) is not int or type(action[key]) is not int or row[key] != action[key]:
                    return unavailable
            mature = row["matured_outcome_count"]
            eligible = row["scientific_score_eligible_outcome_count"]
            if not 0 <= eligible <= mature:
                return unavailable
            if row["state"] != "MATURED_INCONCLUSIVE":
                continue

            counts = row["scientific_score_nonadmission_counts_v1"]
            if (not mature or not isinstance(counts, dict) or not counts.keys() <= FIRST_REFUSALS
                    or any(type(n) is not int or n <= 0 for n in counts.values())
                    or sum(counts.values()) != mature - eligible):
                return unavailable
            # R0 is a separate candidate-level restriction, never another rejected outcome.
            rule = row["matured_state_reason_v1"]
            if rule != ("NO_PREREGISTERED_DECISION_RULE" if eligible else None):
                return unavailable
            missing_rule += int(bool(eligible))
            group = "MIXED" if len(counts) > 1 else next(iter(counts), "ALL_ELIGIBLE")
            groups[group] += 1
            refusals.update(counts)
            by_candidate[cid] = counts.copy()
        # Bind the full pair of inputs, even when two snapshots have identical totals.
        inputs = json.dumps([lifecycle, admissions], sort_keys=True, separators=(",", ":"), allow_nan=False)
    except (KeyError, TypeError, ValueError):
        return unavailable

    return {
        "status": "RECONCILED", "scope": "MATURED_INCONCLUSIVE",
        "registry_generated_at_utc": stamp, "adjudication_generated_at_utc": generated_at,
        "inputs_sha256": hashlib.sha256(inputs.encode()).hexdigest(),
        "registry_candidate_count": len(registry), "candidate_groups": dict(groups),
        "first_refusal_outcome_counts": dict(refusals),
        "candidates_reaching_no_rule_gate": missing_rule,
        "first_refusals_by_candidate": by_candidate,
    }


def build(lifecycle: dict[str, Any], admissions: dict[str, Any], shadow: dict[str, Any], tournament: dict[str, Any], generated_at: str) -> dict[str, Any]:
    admission_map = {row.get("candidate_id"): row for row in admissions.get("candidates", []) if isinstance(row, dict)}
    actions = [candidate_action(row, admission_map.get(row.get("candidate_id"))) for row in lifecycle.get("candidates", []) if isinstance(row, dict)]
    counts: dict[str, int] = {}
    for row in actions:
        counts[row["selected_action"]] = counts.get(row["selected_action"], 0) + 1
    escalations = [row for row in actions if row["selected_action"] in {"RUN_INCREMENTAL_VALUE_AND_ADVERSARIAL_REVIEW", "RUN_FAILURE_AND_RETIREMENT_REVIEW"}]
    return {
        "contract": "UNIFIED_EXPERIMENTAL_LIFECYCLE_ADJUDICATION_v1",
        "generated_at_utc": generated_at,
        "authority": "RESEARCH_ONLY_NON_CANONICAL",
        "canonical_effect": False,
        "portfolio_execution": False,
        "automatic_threshold_change": False,
        "automatic_weight_change": False,
        "automatic_market_rule_change": False,
        "inputs": {
            "experiment_lifecycle_contract": lifecycle.get("contract"),
            "scientific_admission_contract": admissions.get("contract"),
            "shadow_registry_contract": shadow.get("contract") if isinstance(shadow, dict) else None,
            "shared_row_tournament_contract": tournament.get("contract") if isinstance(tournament, dict) else None,
        },
        "summary": {
            "candidate_count": len(actions),
            "action_counts": counts,
            "escalation_review_count": len(escalations),
            "shadow_registry_available": bool(shadow and shadow.get("contract")),
            "shared_row_tournament_available": bool(tournament and tournament.get("contract")),
        },
        "nonadmission_diagnostic_v1": nonadmission_diagnostic(lifecycle, admissions, actions, generated_at),
        "candidate_actions": actions,
        "escalation_queue": escalations,
        "shadow_registry_snapshot": {"week": shadow.get("week") if isinstance(shadow, dict) else None, "generated_at_utc": shadow.get("generated_at_utc") if isinstance(shadow, dict) else None, "expected_week": _iso_week(generated_at), "current": bool(isinstance(shadow, dict) and shadow.get("week") is not None and shadow.get("week") == _iso_week(generated_at)), "summary": shadow.get("summary") if isinstance(shadow, dict) else None},
        "shared_row_tournament_snapshot": {"status": tournament.get("status") if isinstance(tournament, dict) else None, "relevance_state": tournament.get("relevance_state") if isinstance(tournament, dict) else None},
        "decision_rule": "Qualification and lifecycle escalation are separate. Supportive outcomes trigger incremental-value and adversarial review, not automatic promotion. Negative outcomes trigger failure/retirement review, not age-based deletion.",
        "method_reference": "06_RESEARCH_LAB/protocols/README.md",
    }


def _iso_week(stamp):
    try:
        y, w, _ = datetime.fromisoformat(str(stamp).replace("Z", "+00:00")).isocalendar()
    except ValueError:
        return None
    return f"{y}-W{w:02d}"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--lifecycle-registry", type=Path, required=True)
    ap.add_argument("--admission-registry", type=Path, required=True)
    ap.add_argument("--shadow-registry", type=Path, required=True)
    ap.add_argument("--shared-row-latest", type=Path, required=True)
    ap.add_argument("--output", type=Path, required=True)
    args = ap.parse_args()
    lifecycle = read_json(args.lifecycle_registry, {})
    admissions = read_json(args.admission_registry, {})
    if lifecycle.get("contract") != "EXPERIMENT_LIFECYCLE_REGISTRY_v1":
        raise SystemExit("invalid experiment lifecycle registry")
    if admissions.get("contract") != "EXPERIMENT_SCIENTIFIC_ADMISSION_REGISTRY_v1":
        raise SystemExit("invalid scientific admission registry")
    shadow = read_json(args.shadow_registry, {})
    tournament = read_json(args.shared_row_latest, {})
    out = build(lifecycle, admissions, shadow, tournament, datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z"))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(out, indent=2, sort_keys=True) + "\n")
    print(json.dumps(out["summary"], sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

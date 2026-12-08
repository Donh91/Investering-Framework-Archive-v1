#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
from datetime import datetime
from pathlib import Path
from typing import Any

HISTORY_CONTRACT = "AUTOMATION_HEALTH_RUN_STATUS_v1"
RESOLUTION_CONTRACT = "SOURCE_QA_INCIDENT_RESOLUTION_v1"
HEALTH_SOURCE = "research/architecture_health/LATEST_AUTOMATION_HEALTH.json"


def canonical_hash(value: Any) -> str:
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def write_new_json(path: Path, value: dict[str, Any]) -> bool:
    body = json.dumps(value, indent=2, sort_keys=True) + "\n"
    if path.exists():
        if path.read_text(encoding="utf-8") == body:
            return False
        raise ValueError(f"IMMUTABLE_EVIDENCE_CONFLICT:{path.as_posix()}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")
    return True


def record_status(repo_root: Path, run_id: int, run_attempt: int, head_sha: str = "", run_event: str | None = None) -> Path:
    health_path = repo_root / HEALTH_SOURCE
    health = read_json(health_path)
    if not health or not health.get("generated_at_utc"):
        raise ValueError("AUTOMATION_HEALTH_UNAVAILABLE")
    compact_findings = sorted({
        f"{str(row.get('workflow') or '').strip()}:{str(finding).strip()}"
        for row in health.get("workflows", [])
        if isinstance(row, dict) and str(row.get("workflow") or "").strip()
        for finding in row.get("findings", [])
        if str(finding).strip()
    })
    # The runtime classifier demotes some findings to observations (for example
    # RECOVERING_AFTER_RECENT_FAILURES on a workflow that is neither scheduled
    # nor a main writer). Blocker-bound recovery must see them.
    compact_observations = sorted({
        f"{str(row.get('workflow') or '').strip()}:{str(item).strip()}"
        for row in health.get("workflows", [])
        if isinstance(row, dict) and str(row.get("workflow") or "").strip()
        for item in (row.get("observations") or [])
        if str(item).strip()
    })
    receipt: dict[str, Any] = {
        "contract": HISTORY_CONTRACT,
        "run_id": run_id,
        "run_attempt": run_attempt,
        "run_event": run_event if run_event is not None else os.environ.get("GITHUB_EVENT_NAME", "UNKNOWN"),
        "head_sha": str(head_sha or "").strip(),
        "generated_at_utc": health.get("generated_at_utc"),
        "status": health.get("status"),
        "red_count": int(health.get("red_count") or 0),
        "amber_count": int(health.get("amber_count") or 0),
        "workflow_count": int(health.get("workflow_count") or 0),
        "registered_workflow_count": int(health.get("registered_workflow_count") or 0),
        "scheduled_workflow_count": int(health.get("scheduled_workflow_count") or 0),
        "api_error": health.get("api_error"),
        "warnings": sorted(str(item) for item in health.get("warnings", []) if str(item)),
        "findings": compact_findings,
        "observations": compact_observations,
        "orphaned_registered_workflows": sorted(
            str(item) for item in health.get("orphaned_registered_workflows", []) if str(item)
        ),
        "source_path": HEALTH_SOURCE,
        "source_sha256": hashlib.sha256(health_path.read_bytes()).hexdigest(),
    }
    receipt["receipt_sha256"] = canonical_hash({k: v for k, v in receipt.items() if k != "receipt_sha256"})
    out = repo_root / "research/architecture_health/history" / f"{run_id}-attempt-{run_attempt}.json"
    write_new_json(out, receipt)
    return out


def valid_history(path: Path) -> dict[str, Any] | None:
    data = read_json(path)
    if data.get("contract") != HISTORY_CONTRACT:
        return None
    declared = str(data.get("receipt_sha256") or "")
    actual = canonical_hash({k: v for k, v in data.items() if k != "receipt_sha256"})
    if not declared or declared != actual:
        return None
    return data


def resolved_incidents(repo_root: Path) -> set[str]:
    root = repo_root / "09_SOURCE_QA/incidents/resolutions"
    resolved: set[str] = set()
    for path in sorted(root.glob("*.json")) if root.exists() else []:
        data = read_json(path)
        if data.get("contract") == RESOLUTION_CONTRACT and data.get("incident_path"):
            resolved.add(str(data["incident_path"]))
    return resolved


def qualified_natural_fleet_recovery(row: dict[str, Any]) -> bool:
    """Full-fleet scheduled health, not just a green job or zero red-count.

    Recovery of an individual source/consumer is NOT proven by this report.
    Manual dispatch, incomplete API census, AMBER warning and missing SHA
    cannot silently mark a source incident healed.
    """
    return (
        row.get("run_event") == "schedule"
        and row.get("status") == "GREEN"
        and type(row.get("red_count")) is int and row["red_count"] == 0
        and type(row.get("amber_count")) is int and row["amber_count"] == 0
        and type(row.get("workflow_count")) is int and row["workflow_count"] > 0
        and type(row.get("scheduled_workflow_count")) is int and row["scheduled_workflow_count"] > 0
        and row.get("api_error") is None
        and row.get("warnings") == []
        and row.get("findings") == []
        and row.get("orphaned_registered_workflows") == []
        and isinstance(row.get("source_sha256"), str)
        and re.fullmatch(r"[0-9a-f]{64}", row["source_sha256"]) is not None
        and isinstance(row.get("head_sha"), str)
        and re.fullmatch(r"[0-9a-f]{40}", row["head_sha"]) is not None
    )


# Findings that make a workflow RED: the `critical` set of
# build_automation_health.classify plus the runtime-only WRITE_TARGET_UNKNOWN.
# The resolution test module's drift guard fails when the classifier gains a
# critical finding that is missing here.
BLOCKING_FINDINGS = frozenset({
    "PR_TARGET_WITH_WRITE_OR_SECRET",
    "LATEST_RUN_FAILED",
    "REPEATED_CONSECUTIVE_FAILURES",
    "NON_GLOBAL_WRITER_LOCK",
    "MAIN_WRITER_WITHOUT_MAX_QUEUE",
    "MAIN_WRITER_QUEUE_CANCEL_CONFLICT",
    "NO_MAIN_READBACK",
    "INVALID_LIFECYCLE_STATE",
    "EXPECTED_BLOCK_HAS_SCHEDULE",
    "EXPECTED_BLOCK_SINCE_INVALID",
    "EXPECTED_BLOCK_REASON_MISSING",
    "EXPECTED_BLOCK_EXIT_CODE_INVALID",
    "EXPECTED_BLOCK_EXIT_CONTRACT_MISSING",
    "EXPECTED_BLOCK_UNEXPECTED_SUCCESS",
    "RETIRED_WORKFLOW_STILL_SCHEDULED",
    "WRITE_TARGET_UNKNOWN",
})

# Native schedule-delivery observations. They say when GitHub created schedule
# events, not whether the workflow executes correctly, so they do not keep an
# execution incident open. This is an allowlist: every other finding on an
# origin blocker, including one this module has never heard of, keeps it open.
CADENCE_ONLY_FINDINGS = frozenset({
    "SCHEDULE_STALE",
    "SCHEDULE_WITHOUT_EXPLICIT_TIMEZONE",
    "HOURLY_SCHEDULE_EVENT_CREATION_GAP_24H",
})


# The classifier's own threshold for "out of recovery" (strict successes in a
# row). Kept local so this writer-job module imports nothing new; the
# resolution test module pins it to the classifier's constant.
RECOVERY_SUCCESS_STREAK_REQUIRED = 3

# Run events that count as a production execution of a blocker: the runtime's
# production events for a scheduled workflow (main only, forks dropped). The
# resolution test module pins this to the runtime's PRODUCTION_EVENTS.
RECOVERY_RUN_EVENTS = frozenset({"schedule", "workflow_dispatch", "workflow_run"})

# The runtime scopes a live view to the default branch only for scheduled
# workflows. Every other live view mixes all branches, pull requests and fork
# runs, and its run views carry no branch, so it is not production evidence.
PRODUCTION_SCOPE_PREFIX = "default_branch:"


def findings_by_workflow(row: dict[str, Any], key: str = "findings") -> dict[str, set[str]] | None:
    """Parse a compact `workflow:ITEM` list (findings or observations) of a history receipt.

    Returns None when the list is missing or malformed, so callers fail closed.
    """
    raw = row.get(key)
    if not isinstance(raw, list):
        return None
    grouped: dict[str, set[str]] = {}
    for item in raw:
        if not isinstance(item, str) or ":" not in item:
            return None
        workflow, finding = item.split(":", 1)
        if not workflow or not finding:
            return None
        grouped.setdefault(workflow, set()).add(finding)
    return grouped


def qualified_natural_census(row: dict[str, Any]) -> bool:
    """A complete, naturally scheduled census in which no workflow is RED.

    Weaker than qualified_natural_fleet_recovery on purpose: unrelated AMBER
    rows, warnings and orphaned registrations are allowed here. It proves
    nothing about one incident by itself; blocker_bound_recovery adds the
    per-incident evidence. Manual dispatch, an incomplete API census, a RED
    workflow or a missing SHA still disqualify the run.
    """
    return (
        row.get("run_event") == "schedule"
        # A re-run attempt is a person choosing when the census happens.
        and type(row.get("run_attempt")) is int and row["run_attempt"] == 1
        and row.get("status") in {"GREEN", "AMBER"}
        and type(row.get("red_count")) is int and row["red_count"] == 0
        and type(row.get("amber_count")) is int and row["amber_count"] >= 0
        and type(row.get("workflow_count")) is int and row["workflow_count"] > 0
        and type(row.get("scheduled_workflow_count")) is int and row["scheduled_workflow_count"] > 0
        and row.get("api_error") is None
        and isinstance(row.get("warnings"), list)
        and isinstance(row.get("orphaned_registered_workflows"), list)
        and findings_by_workflow(row) is not None
        # Receipts written before observations were recorded never qualify.
        and findings_by_workflow(row, "observations") is not None
        and isinstance(row.get("source_sha256"), str)
        and re.fullmatch(r"[0-9a-f]{64}", row["source_sha256"]) is not None
        and isinstance(row.get("head_sha"), str)
        and re.fullmatch(r"[0-9a-f]{40}", row["head_sha"]) is not None
    )


def parse_utc(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.endswith("Z"):
        return None
    try:
        return datetime.fromisoformat(value[:-1] + "+00:00")
    except ValueError:
        return None


def succeeded_after(run: Any, since: datetime, events: frozenset[str]) -> bool:
    """A completed, successful production run created after `since`."""
    if not isinstance(run, dict) or type(run.get("id")) is not int:
        return False
    created = parse_utc(run.get("created_at"))
    return (
        run.get("status") == "completed"
        and run.get("conclusion") == "success"
        and run.get("event") in events
        and created is not None
        and created > since
    )


def bound_latest_report(repo_root: Path, latest: dict[str, Any]) -> dict[str, Any] | None:
    """The full report of the latest census, only if its bytes match the receipt."""
    path = repo_root / HEALTH_SOURCE
    try:
        raw = path.read_bytes()
    except OSError:
        return None
    if hashlib.sha256(raw).hexdigest() != latest.get("source_sha256"):
        return None
    report = read_json(path)
    if report.get("generated_at_utc") != latest.get("generated_at_utc"):
        return None
    return report


def blocker_run_evidence(row: Any, since: datetime) -> dict[str, Any] | None:
    """Positive production evidence, from the latest census row, that one blocker recovered.

    Absence of a finding is not enough. The workflow must be ACTIVE and
    registered, carry no observation and only cadence findings, and still be
    scheduled with a live view scoped to the default branch: only that view is
    built from main runs alone. A workflow that is not scheduled (or whose
    schedule was removed) has a view mixing branches and pull requests with no
    branch on its runs, so it never closes here. It must have reached the
    classifier's recovery streak, its latest production run must be a success
    created after the incident's census, and so must its latest scheduled run:
    a workflow that no longer runs on schedule has not recovered.
    """
    if not isinstance(row, dict) or row.get("lifecycle_state") != "ACTIVE":
        return None
    findings = row.get("findings")
    if not isinstance(findings, list) or not all(
        isinstance(item, str) and item in CADENCE_ONLY_FINDINGS for item in findings
    ):
        return None
    if row.get("observations") != []:
        return None
    if row.get("scheduled") is not True:
        return None
    live = row.get("live")
    if not isinstance(live, dict) or live.get("state") != "active":
        return None
    scope = live.get("production_scope")
    if not isinstance(scope, str) or not scope.startswith(PRODUCTION_SCOPE_PREFIX):
        return None
    streak = live.get("expected_success_streak")
    if type(streak) is not int or streak < RECOVERY_SUCCESS_STREAK_REQUIRED:
        return None
    latest = live.get("latest_run")
    latest_scheduled = live.get("latest_scheduled_run")
    if not succeeded_after(latest, since, RECOVERY_RUN_EVENTS):
        return None
    if not succeeded_after(latest_scheduled, since, frozenset({"schedule"})):
        return None
    return {
        "production_scope": scope,
        "latest_run_id": latest["id"],
        "latest_run_event": latest["event"],
        "latest_run_created_at": latest["created_at"],
        "latest_scheduled_run_id": latest_scheduled["id"],
        "latest_scheduled_run_created_at": latest_scheduled["created_at"],
        "expected_success_streak": streak,
    }


def blocker_bound_recovery(
    origin: dict[str, Any] | None,
    recent: list[dict[str, Any]],
    report: dict[str, Any] | None,
) -> dict[str, Any] | None:
    """Evidence that the workflows which made the origin run RED have recovered.

    `origin` is the hash-verified history receipt of the incident's own run and
    `report` the full report of the latest census, bound to recent[-1] by hash.
    Returns the evidence for the resolution receipt, or None when recovery is
    not proven. Unknown origin, an origin that was not RED or whose RED rows
    are not all named, a blocker that carries any non-cadence finding or any
    observation in either census, a blocker that is orphaned, absent, not
    ACTIVE, not scheduled on the default branch, or without a successful
    scheduled run since the incident all leave the incident open.
    """
    if not origin or origin.get("status") != "RED":
        return None
    if type(origin.get("red_count")) is not int or origin["red_count"] <= 0:
        return None
    since = parse_utc(origin.get("generated_at_utc"))
    if since is None:
        return None
    origin_findings = findings_by_workflow(origin)
    if origin_findings is None:
        return None
    blockers = sorted(
        f"{workflow}:{finding}"
        for workflow, findings in origin_findings.items()
        for finding in findings
        if finding in BLOCKING_FINDINGS
    )
    blocker_workflows = sorted({item.split(":", 1)[0] for item in blockers})
    # Every RED row of the origin must be named; a RED cause this module does
    # not know would otherwise be skipped silently.
    if not blocker_workflows or len(blocker_workflows) != origin["red_count"]:
        return None
    residual: set[str] = set()
    for row in recent:
        if not qualified_natural_census(row):
            return None
        current = findings_by_workflow(row)
        observed = findings_by_workflow(row, "observations")
        if current is None or observed is None:
            return None
        orphaned = {str(item) for item in row["orphaned_registered_workflows"]}
        for workflow in blocker_workflows:
            if workflow in orphaned or observed.get(workflow):
                return None
            findings = current.get(workflow, set())
            if findings - CADENCE_ONLY_FINDINGS:
                return None
            residual.update(f"{workflow}:{finding}" for finding in findings)
    if not isinstance(report, dict) or not isinstance(report.get("workflows"), list):
        return None
    rows: dict[str, Any] = {}
    for item in report["workflows"]:
        name = item.get("workflow") if isinstance(item, dict) else None
        if not isinstance(name, str) or name in rows:
            return None
        rows[name] = item
    recovery: dict[str, Any] = {}
    for workflow in blocker_workflows:
        # A blocker that is not in the census (deleted, renamed, unregistered)
        # is not recovered.
        evidence = blocker_run_evidence(rows.get(workflow), since)
        if evidence is None:
            return None
        recovery[workflow] = evidence
    return {
        "origin_blockers": blockers,
        "origin_blocker_workflows": blocker_workflows,
        "residual_cadence_findings": sorted(residual),
        "blocker_recovery_evidence": recovery,
        "bound_report_sha256": recent[-1]["source_sha256"],
    }


def resolve_recovered(repo_root: Path, run_id: int) -> list[str]:
    history_root = repo_root / "research/architecture_health/history"
    rows: list[dict[str, Any]] = []
    for path in sorted(history_root.glob("*.json")) if history_root.exists() else []:
        data = valid_history(path)
        if data:
            rows.append(data)
    rows.sort(key=lambda x: (str(x.get("generated_at_utc") or ""), int(x.get("run_id") or 0), int(x.get("run_attempt") or 0)))
    latest_by_run: dict[int, dict[str, Any]] = {}
    for row in rows:
        row_run_id = int(row.get("run_id") or 0)
        if row_run_id > 0:
            latest_by_run[row_run_id] = row
    distinct_rows = sorted(
        latest_by_run.values(),
        key=lambda x: (str(x.get("generated_at_utc") or ""), int(x.get("run_id") or 0), int(x.get("run_attempt") or 0)),
    )
    if len(distinct_rows) < 2:
        return []
    recent = distinct_rows[-2:]
    if int(recent[-1].get("run_id") or 0) != run_id:
        return []
    # Two ways to close, both on the two latest distinct natural runs:
    # 1. the whole fleet is GREEN with nothing to report (closes every older
    #    health incident, as before);
    # 2. no workflow is RED and the incident's own origin blockers have
    #    recovered (closes that incident only).
    # Path 1 alone never fired in production: EXPECTED_BLOCK workflows are
    # AMBER by lifecycle and deleted workflows stay registered at GitHub, so
    # a census with zero AMBER, zero warnings and zero orphans does not occur
    # and every RED run left an incident that could not close.
    fleet_green = all(qualified_natural_fleet_recovery(row) for row in recent)
    if not fleet_green and not all(qualified_natural_census(row) for row in recent):
        return []
    bound_report = None if fleet_green else bound_latest_report(repo_root, recent[-1])
    incident_root = repo_root / "09_SOURCE_QA/incidents"
    already = resolved_incidents(repo_root)
    created: list[str] = []
    resolved_at = str(recent[-1].get("generated_at_utc") or "")
    for incident in sorted(incident_root.glob("INCIDENT_automation-production-health-*.md")) if incident_root.exists() else []:
        rel = incident.relative_to(repo_root).as_posix()
        if rel in already:
            continue
        # Both healthy natural runs must occur strictly AFTER the original
        # incident's own run. A stale pair of earlier green runs cannot close
        # a newly discovered RED incident. Unknown legacy names stay open.
        match = re.fullmatch(
            r"INCIDENT_automation-production-health-([1-9][0-9]*)(?:-attempt-([1-9][0-9]*))?\.md",
            incident.name,
        )
        if match is None:
            continue
        incident_run_id = int(match.group(1))
        if any(int(row["run_id"]) <= incident_run_id for row in recent):
            continue
        receipt = {
            "contract": RESOLUTION_CONTRACT,
            "incident_path": rel,
            "incident_origin_run_id": incident_run_id,
            "owner": "automation-production-health",
            "successful_run_id": run_id,
            "successful_run_conclusion": "success",
            "run_event": "schedule",
            "original_consumer_verified": False,
            "data_source_first_known_verified": False,
            "incident_repaired_or_merged_by_this_receipt": False,
            "resolved_at_utc": resolved_at,
        }
        if fleet_green:
            receipt["fleet_green_run_ids"] = [int(row["run_id"]) for row in recent]
            receipt["evidence_scope"] = "FLEET_HEALTH_ONLY"
        else:
            # The origin receipt must be the incident's own run and attempt.
            # A legacy name without an attempt binds to the latest attempt.
            if match.group(2) is not None:
                origin = next(
                    (
                        row for row in rows
                        if int(row.get("run_id") or 0) == incident_run_id
                        and int(row.get("run_attempt") or 0) == int(match.group(2))
                    ),
                    None,
                )
            else:
                origin = latest_by_run.get(incident_run_id)
            evidence = blocker_bound_recovery(origin, recent, bound_report)
            if evidence is None:
                continue
            receipt.update(evidence)
            receipt["fleet_not_red_run_ids"] = [int(row["run_id"]) for row in recent]
            receipt["fleet_amber_counts"] = [int(row["amber_count"]) for row in recent]
            receipt["evidence_scope"] = "ORIGIN_BLOCKERS_RECOVERED_FLEET_NOT_RED"
        out = incident_root / "resolutions" / f"{incident.stem}.json"
        if write_new_json(out, receipt):
            created.append(out.relative_to(repo_root).as_posix())
    return created


def main() -> None:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    rec = sub.add_parser("record")
    rec.add_argument("--repo-root", type=Path, default=Path("."))
    rec.add_argument("--run-id", type=int, required=True)
    rec.add_argument("--run-attempt", type=int, required=True)
    rec.add_argument("--head-sha", default="")
    res = sub.add_parser("resolve")
    res.add_argument("--repo-root", type=Path, default=Path("."))
    res.add_argument("--run-id", type=int, required=True)
    args = parser.parse_args()
    if args.command == "record":
        path = record_status(args.repo_root, args.run_id, args.run_attempt, args.head_sha)
        print(json.dumps({"status": "RECORDED", "path": path.relative_to(args.repo_root).as_posix()}, sort_keys=True))
    else:
        created = resolve_recovered(args.repo_root, args.run_id)
        print(json.dumps({"status": "RESOLVED" if created else "NOOP", "created": created}, sort_keys=True))


if __name__ == "__main__":
    main()

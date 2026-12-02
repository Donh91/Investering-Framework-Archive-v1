from __future__ import annotations

import json
from pathlib import Path

from scripts.health.automation_health_resolution import record_status, resolve_recovered


def write_health(root: Path, generated: str, red: int, amber: int = 0):
    path = root / "research/architecture_health/LATEST_AUTOMATION_HEALTH.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({
        "generated_at_utc": generated,
        "status": "AMBER" if amber else "GREEN",
        "red_count": red,
        "amber_count": amber,
        "workflow_count": 178,
        "registered_workflow_count": 202,
        "scheduled_workflow_count": 41,
        "api_error": None,
        "warnings": [],
        "orphaned_registered_workflows": [],
        "workflows": [
            {"workflow": "cycle-navigator-autonomous-calibration-loop.yml", "findings": []},
            {"workflow": "situation-room-daily-static.yml", "findings": ["RECOVERING_AFTER_RECENT_FAILURES"] if amber else []},
        ],
    }) + "\n")


def test_record_status_preserves_compact_machine_verification_evidence(tmp_path):
    write_health(tmp_path, "2026-09-24T10:00:00Z", 0, 1)
    path = record_status(tmp_path, 10, 1, "abc123")
    row = json.loads(path.read_text())
    assert row["head_sha"] == "abc123"
    assert row["workflow_count"] == 178
    assert row["registered_workflow_count"] == 202
    assert row["scheduled_workflow_count"] == 41
    assert row["api_error"] is None
    assert row["warnings"] == []
    assert row["findings"] == [
        "situation-room-daily-static.yml:RECOVERING_AFTER_RECENT_FAILURES"
    ]


def test_two_zero_red_runs_resolve_health_incidents_without_mutation(tmp_path):
    incident = tmp_path / "09_SOURCE_QA/incidents/INCIDENT_automation-production-health-1.md"
    incident.parent.mkdir(parents=True)
    incident.write_text("# old red\n")
    original = incident.read_bytes()

    write_health(tmp_path, "2026-09-24T10:00:00Z", 0)
    record_status(tmp_path, 10, 1, "a" * 40, "schedule")
    assert resolve_recovered(tmp_path, 10) == []

    write_health(tmp_path, "2026-09-24T18:00:00Z", 0)
    record_status(tmp_path, 11, 1, "a" * 40, "schedule")
    created = resolve_recovered(tmp_path, 11)
    assert len(created) == 1
    assert incident.read_bytes() == original
    receipt = json.loads((tmp_path / created[0]).read_text())
    assert receipt["incident_path"].endswith("INCIDENT_automation-production-health-1.md")
    assert receipt["successful_run_id"] == 11


def test_recent_red_run_blocks_resolution(tmp_path):
    incident = tmp_path / "09_SOURCE_QA/incidents/INCIDENT_automation-production-health-1.md"
    incident.parent.mkdir(parents=True)
    incident.write_text("# old red\n")
    write_health(tmp_path, "2026-09-24T10:00:00Z", 0)
    record_status(tmp_path, 10, 1, "a" * 40, "schedule")
    write_health(tmp_path, "2026-09-24T18:00:00Z", 1)
    record_status(tmp_path, 11, 1, "a" * 40, "schedule")
    assert resolve_recovered(tmp_path, 11) == []


def test_two_attempts_of_same_run_do_not_count_as_two_recovery_runs(tmp_path):
    incident = tmp_path / "09_SOURCE_QA/incidents/INCIDENT_automation-production-health-1.md"
    incident.parent.mkdir(parents=True)
    incident.write_text("# old red\n")
    write_health(tmp_path, "2026-09-24T10:00:00Z", 0)
    record_status(tmp_path, 10, 1, "a" * 40, "schedule")
    write_health(tmp_path, "2026-09-24T10:05:00Z", 0)
    record_status(tmp_path, 10, 2, "a" * 40, "schedule")
    assert resolve_recovered(tmp_path, 10) == []


def test_resolution_requires_current_run_to_be_latest_recovery_evidence(tmp_path):
    incident = tmp_path / "09_SOURCE_QA/incidents/INCIDENT_automation-production-health-1.md"
    incident.parent.mkdir(parents=True)
    incident.write_text("# old red\n")
    write_health(tmp_path, "2026-09-24T10:00:00Z", 0)
    record_status(tmp_path, 10, 1, "a" * 40, "schedule")
    write_health(tmp_path, "2026-09-24T18:00:00Z", 0)
    record_status(tmp_path, 11, 1, "a" * 40, "schedule")
    assert resolve_recovered(tmp_path, 10) == []
    created = resolve_recovered(tmp_path, 11)
    assert len(created) == 1


def test_manual_success_is_not_automatic_recovery(tmp_path):
    incident = tmp_path / "09_SOURCE_QA/incidents/INCIDENT_automation-production-health-1.md"
    incident.parent.mkdir(parents=True)
    incident.write_text("# real health error\n")
    write_health(tmp_path, "2026-09-24T10:00:00Z", 0)
    record_status(tmp_path, 10, 1, "a" * 40, "workflow_dispatch")
    write_health(tmp_path, "2026-09-24T18:00:00Z", 0)
    record_status(tmp_path, 11, 1, "a" * 40, "workflow_dispatch")
    assert resolve_recovered(tmp_path, 11) == []


def test_amber_zero_red_does_not_close_incident(tmp_path):
    incident = tmp_path / "09_SOURCE_QA/incidents/INCIDENT_automation-production-health-1.md"
    incident.parent.mkdir(parents=True)
    incident.write_text("# real health error\n")
    write_health(tmp_path, "2026-09-24T10:00:00Z", 0, 1)
    record_status(tmp_path, 10, 1, "a" * 40, "schedule")
    write_health(tmp_path, "2026-09-24T18:00:00Z", 0)
    record_status(tmp_path, 11, 1, "a" * 40, "schedule")
    assert resolve_recovered(tmp_path, 11) == []


def test_incomplete_health_api_does_not_close_incident(tmp_path):
    incident = tmp_path / "09_SOURCE_QA/incidents/INCIDENT_automation-production-health-1.md"
    incident.parent.mkdir(parents=True)
    incident.write_text("# real health error\n")
    write_health(tmp_path, "2026-09-24T10:00:00Z", 0)
    report = tmp_path / "research/architecture_health/LATEST_AUTOMATION_HEALTH.json"
    raw = json.loads(report.read_text())
    raw["api_error"] = "UPSTREAM_SOURCE_UNAVAILABLE"
    report.write_text(json.dumps(raw) + "\n")
    record_status(tmp_path, 10, 1, "a" * 40, "schedule")
    write_health(tmp_path, "2026-09-24T18:00:00Z", 0)
    record_status(tmp_path, 11, 1, "a" * 40, "schedule")
    assert resolve_recovered(tmp_path, 11) == []


def test_unknown_legacy_event_and_sha_do_not_close_incident(tmp_path):
    incident = tmp_path / "09_SOURCE_QA/incidents/INCIDENT_automation-production-health-1.md"
    incident.parent.mkdir(parents=True)
    incident.write_text("# real health error\n")
    write_health(tmp_path, "2026-09-24T10:00:00Z", 0)
    record_status(tmp_path, 10, 1)
    write_health(tmp_path, "2026-09-24T18:00:00Z", 0)
    record_status(tmp_path, 11, 1, "a" * 40, "schedule")
    assert resolve_recovered(tmp_path, 11) == []


def test_prior_green_health_does_not_auto_close_new_incident(tmp_path):
    incident = tmp_path / "09_SOURCE_QA/incidents/INCIDENT_automation-production-health-20-attempt-1.md"
    incident.parent.mkdir(parents=True)
    incident.write_text("# later RED incident\n")
    for run_id, moment in ((10, "10:00"), (11, "18:00")):
        write_health(tmp_path, f"2026-09-24T{moment}:00Z", 0)
        record_status(tmp_path, run_id, 1, "a" * 40, "schedule")
    assert resolve_recovered(tmp_path, 11) == []
    write_health(tmp_path, "2026-09-25T10:00:00Z", 0)
    record_status(tmp_path, 21, 1, "a" * 40, "schedule")
    assert resolve_recovered(tmp_path, 21) == []
    write_health(tmp_path, "2026-09-25T18:00:00Z", 0)
    record_status(tmp_path, 22, 1, "a" * 40, "schedule")
    produced = resolve_recovered(tmp_path, 22)
    assert len(produced) == 1
    receipt = json.loads((tmp_path / produced[0]).read_text())
    assert receipt["incident_origin_run_id"] == 20
    assert receipt["fleet_green_run_ids"] == [21, 22]
    assert receipt["original_consumer_verified"] is False


def test_unverifiable_incident_filename_does_not_get_auto_closed(tmp_path):
    incident = tmp_path / "09_SOURCE_QA/incidents/INCIDENT_automation-production-health-unverified.md"
    incident.parent.mkdir(parents=True)
    incident.write_text("# unknown origin\n")
    for run_id, moment in ((10, "10:00"), (11, "18:00")):
        write_health(tmp_path, f"2026-09-24T{moment}:00Z", 0)
        record_status(tmp_path, run_id, 1, "a" * 40, "schedule")
    assert resolve_recovered(tmp_path, 11) == []


def test_fleet_receipt_never_claims_consumer_success(tmp_path):
    incident = tmp_path / "09_SOURCE_QA/incidents/INCIDENT_automation-production-health-1.md"
    incident.parent.mkdir(parents=True)
    incident.write_text("# old red\n")
    write_health(tmp_path, "2026-09-24T10:00:00Z", 0)
    record_status(tmp_path, 10, 1, "a" * 40, "schedule")
    write_health(tmp_path, "2026-09-24T18:00:00Z", 0)
    record_status(tmp_path, 11, 1, "a" * 40, "schedule")
    receipt = json.loads((tmp_path / resolve_recovered(tmp_path, 11)[0]).read_text())
    assert receipt["evidence_scope"] == "FLEET_HEALTH_ONLY"
    assert receipt["fleet_green_run_ids"] == [10, 11]
    assert receipt["original_consumer_verified"] is False
    assert receipt["data_source_first_known_verified"] is False
    assert receipt["incident_repaired_or_merged_by_this_receipt"] is False


# --- Blocker-bound recovery -------------------------------------------------
# A census with zero AMBER, zero warnings and zero orphaned registrations does
# not occur in production (EXPECTED_BLOCK workflows are AMBER by lifecycle),
# so the full-fleet-GREEN rule alone left every RED-run incident open forever.
# These tests pin the second path: an incident closes when no workflow is RED
# in two natural runs AND its own origin blockers carry no finding beyond
# native schedule-delivery observations.

from datetime import datetime, timedelta  # noqa: E402

from scripts.health import automation_health_resolution as resolution  # noqa: E402

UNRELATED_AMBER = {
    "pdlt-maturation.yml": ["EXPECTED_BLOCK"],
    "compass-outcomes.yml": ["SCHEDULE_STALE"],
}
ORPHANS = ["cfgi-live-smoke-temp.yml"]


MAIN_SCOPE = "default_branch:main;events:schedule,workflow_dispatch,workflow_run"


def iso_before(generated: str, hours: int = 1) -> str:
    moment = datetime.fromisoformat(generated.replace("Z", "+00:00")) - timedelta(hours=hours)
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def run_view(run_id: int, created_at: str, *, event: str = "workflow_dispatch", conclusion: str | None = "success",
             status: str = "completed") -> dict:
    return {"id": run_id, "event": event, "status": status, "conclusion": conclusion,
            "created_at": created_at, "updated_at": created_at, "run_attempt": 1}


def workflow_row(name: str, items: list[str], generated: str, override: dict | None = None) -> dict:
    """A census row as the runtime classifier writes it.

    The default is positive evidence of health: an ACTIVE, registered,
    scheduled workflow whose live view is scoped to the default branch (as the
    runtime builds it for scheduled workflows) and whose latest run, a
    scheduled run on main, succeeded an hour before the census, with a long
    strict success streak. `override` replaces top-level keys; its `live` dict
    is merged into the default live view. NOT_SCHEDULED gives the view the
    runtime builds for every other workflow: all registered runs, any branch.
    """
    red = bool(resolution.BLOCKING_FINDINGS.intersection(items))
    latest = run_view(9000 + len(name), iso_before(generated), event="schedule")
    row = {
        "workflow": name,
        "findings": list(items),
        "observations": [],
        "status": "RED" if red else ("AMBER" if items else "GREEN"),
        "lifecycle_state": "ACTIVE",
        "scheduled": True,
        "writes_main": False,
        "live": {
            "state": "active",
            "production_scope": MAIN_SCOPE,
            "failure_streak": 0,
            "success_streak": 10,
            "expected_success_streak": 10,
            "recent_failure_count": 0,
            "latest_run": latest,
            "latest_scheduled_run": dict(latest),
        },
    }
    override = dict(override or {})
    live = override.pop("live", None)
    row.update(override)
    if live:
        row["live"] = {**row["live"], **live}
    return row


def write_fleet(root: Path, generated: str, findings: dict[str, list[str]], *, orphaned=ORPHANS, api_error=None,
                status=None, red_count=None, rows: dict[str, dict] | None = None):
    """Write a health report whose status follows the classifier's rule.

    `status` and `red_count` override the derived values to build receipts
    that contradict themselves. `rows` overrides single workflow rows.
    """
    red = sum(bool(resolution.BLOCKING_FINDINGS.intersection(items)) for items in findings.values())
    amber = sum(bool(items) and not resolution.BLOCKING_FINDINGS.intersection(items) for items in findings.values())
    rows = rows or {}
    path = root / "research/architecture_health/LATEST_AUTOMATION_HEALTH.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({
        "generated_at_utc": generated,
        "status": status or ("RED" if red else ("AMBER" if amber or api_error else "GREEN")),
        "red_count": red if red_count is None else red_count,
        "amber_count": amber,
        "workflow_count": 207,
        "registered_workflow_count": 236,
        "scheduled_workflow_count": 58,
        "api_error": api_error,
        "warnings": [f"REGISTERED_WITHOUT_LOCAL_FILE:{name}" for name in orphaned],
        "orphaned_registered_workflows": list(orphaned),
        "workflows": [
            workflow_row(name, items, generated, rows.get(name)) for name, items in sorted(findings.items())
        ],
    }) + "\n")


def red_origin(root: Path, run_id: int = 20, blockers: dict[str, list[str]] | None = None, event: str = "schedule") -> Path:
    blockers = blockers or {"weekly-sol-adversarial-review.yml": ["LATEST_RUN_FAILED"]}
    write_fleet(root, "2026-12-01T22:55:00Z", {**UNRELATED_AMBER, **blockers})
    record_status(root, run_id, 1, "b" * 40, event)
    incident = root / f"09_SOURCE_QA/incidents/INCIDENT_automation-production-health-{run_id}-attempt-1.md"
    incident.parent.mkdir(parents=True, exist_ok=True)
    incident.write_text("# Automation Production Health\nStatus: **RED**\n")
    return incident


def later_runs(root: Path, first: dict[str, list[str]], second: dict[str, list[str]], *, events=("schedule", "schedule"), ids=(21, 22), **kwargs):
    # Run ids double as the day of month so later pairs sort after earlier ones.
    write_fleet(root, f"2026-12-{ids[0]:02d}T05:00:00Z", {**UNRELATED_AMBER, **first}, **kwargs)
    record_status(root, ids[0], 1, "c" * 40, events[0])
    write_fleet(root, f"2026-12-{ids[1]:02d}T05:00:00Z", {**UNRELATED_AMBER, **second}, **kwargs)
    record_status(root, ids[1], 1, "d" * 40, events[1])
    return resolve_recovered(root, ids[1])


# The default origin blocker, present in the census and healthy.
HEALTHY = {"weekly-sol-adversarial-review.yml": []}


def test_recovered_origin_blocker_closes_incident_despite_unrelated_amber_and_orphans(tmp_path):
    incident = red_origin(tmp_path)
    original = incident.read_bytes()
    created = later_runs(tmp_path, HEALTHY, HEALTHY)
    assert created == ["09_SOURCE_QA/incidents/resolutions/INCIDENT_automation-production-health-20-attempt-1.json"]
    assert incident.read_bytes() == original
    receipt = json.loads((tmp_path / created[0]).read_text())
    assert receipt["evidence_scope"] == "ORIGIN_BLOCKERS_RECOVERED_FLEET_NOT_RED"
    assert receipt["origin_blockers"] == ["weekly-sol-adversarial-review.yml:LATEST_RUN_FAILED"]
    assert receipt["origin_blocker_workflows"] == ["weekly-sol-adversarial-review.yml"]
    assert receipt["fleet_not_red_run_ids"] == [21, 22]
    assert receipt["fleet_amber_counts"] == [2, 2]
    assert receipt["residual_cadence_findings"] == []
    assert "fleet_green_run_ids" not in receipt
    assert receipt["incident_origin_run_id"] == 20
    assert receipt["successful_run_id"] == 22
    assert receipt["successful_run_conclusion"] == "success"
    assert receipt["owner"] == "automation-production-health"
    assert receipt["original_consumer_verified"] is False
    assert receipt["data_source_first_known_verified"] is False
    assert receipt["incident_repaired_or_merged_by_this_receipt"] is False


def test_origin_blocker_still_recovering_keeps_incident_open(tmp_path):
    red_origin(tmp_path, blockers={"adaptive-evidence-gap.yml": ["LATEST_RUN_FAILED", "REPEATED_CONSECUTIVE_FAILURES"]})
    recovering = {"adaptive-evidence-gap.yml": ["RECOVERING_AFTER_RECENT_FAILURES"]}
    assert later_runs(tmp_path, recovering, recovering) == []


def test_origin_blocker_must_be_clean_in_both_runs(tmp_path):
    red_origin(tmp_path)
    recovering = {"weekly-sol-adversarial-review.yml": ["RECOVERING_AFTER_RECENT_FAILURES"]}
    assert later_runs(tmp_path, recovering, HEALTHY) == []


def test_any_red_workflow_in_a_later_run_keeps_every_incident_open(tmp_path):
    red_origin(tmp_path)
    other_red = {"daily-director-shadow.yml": ["LATEST_RUN_FAILED"]}
    assert later_runs(tmp_path, HEALTHY, {**HEALTHY, **other_red}) == []
    assert not (tmp_path / "09_SOURCE_QA/incidents/resolutions").exists()


def test_one_of_two_origin_blockers_unrecovered_keeps_incident_open(tmp_path):
    red_origin(tmp_path, blockers={
        "adaptive-evidence-gap.yml": ["LATEST_RUN_FAILED"],
        "research-execution-coordinator.yml": ["LATEST_RUN_FAILED"],
    })
    half = {"adaptive-evidence-gap.yml": [], "research-execution-coordinator.yml": ["RECOVERING_AFTER_RECENT_FAILURES"]}
    assert later_runs(tmp_path, half, half) == []


def test_schedule_delivery_finding_on_blocker_is_recorded_not_blocking(tmp_path):
    red_origin(tmp_path, blockers={"daily-director-shadow.yml": ["LATEST_RUN_FAILED"]})
    stale = {"daily-director-shadow.yml": ["SCHEDULE_STALE"]}
    # Late by one slot, but its latest scheduled run succeeded after the incident.
    scheduled_ok = {"daily-director-shadow.yml": {"scheduled": True, "live": {
        "latest_scheduled_run": run_view(7001, "2026-12-15T06:35:00Z", event="schedule"),
        "latest_run": run_view(7001, "2026-12-15T06:35:00Z", event="schedule"),
    }}}
    created = later_runs(tmp_path, stale, {"daily-director-shadow.yml": []}, rows=scheduled_ok)
    assert len(created) == 1
    receipt = json.loads((tmp_path / created[0]).read_text())
    assert receipt["residual_cadence_findings"] == ["daily-director-shadow.yml:SCHEDULE_STALE"]


def test_unknown_finding_on_blocker_fails_closed(tmp_path):
    red_origin(tmp_path)
    unknown = {"weekly-sol-adversarial-review.yml": ["SOME_FUTURE_FINDING"]}
    assert later_runs(tmp_path, unknown, unknown) == []
    cancelled = {"weekly-sol-adversarial-review.yml": ["LATEST_RUN_CANCELLED"]}
    assert later_runs(tmp_path, cancelled, cancelled, ids=(23, 24)) == []


def test_manual_dispatch_does_not_count_for_blocker_bound_recovery(tmp_path):
    red_origin(tmp_path)
    assert later_runs(tmp_path, HEALTHY, HEALTHY, events=("schedule", "workflow_dispatch")) == []
    assert later_runs(tmp_path, HEALTHY, HEALTHY, events=("workflow_dispatch", "schedule"), ids=(23, 24)) == []


def test_incomplete_census_does_not_count_for_blocker_bound_recovery(tmp_path):
    red_origin(tmp_path)
    assert later_runs(tmp_path, HEALTHY, HEALTHY, api_error="HTTPError:HTTP Error 502: Bad Gateway") == []


def test_blocker_removed_locally_but_still_registered_stays_open(tmp_path):
    red_origin(tmp_path)
    orphaned = [*ORPHANS, "weekly-sol-adversarial-review.yml"]
    assert later_runs(tmp_path, {}, {}, orphaned=orphaned) == []
    # Even a census row that looks healthy does not outweigh the orphaned registration.
    assert later_runs(tmp_path, HEALTHY, HEALTHY, orphaned=orphaned, ids=(23, 24)) == []


def test_incident_without_origin_receipt_stays_open_under_amber_fleet(tmp_path):
    incident = tmp_path / "09_SOURCE_QA/incidents/INCIDENT_automation-production-health-20-attempt-1.md"
    incident.parent.mkdir(parents=True)
    incident.write_text("# RED run whose history receipt is missing\n")
    assert later_runs(tmp_path, HEALTHY, HEALTHY) == []


def test_origin_attempt_must_match_incident_attempt(tmp_path):
    red_origin(tmp_path)  # history and incident for run 20 attempt 1
    other = tmp_path / "09_SOURCE_QA/incidents/INCIDENT_automation-production-health-20-attempt-2.md"
    other.write_text("# attempt 2 has no history receipt\n")
    created = later_runs(tmp_path, HEALTHY, HEALTHY)
    assert created == ["09_SOURCE_QA/incidents/resolutions/INCIDENT_automation-production-health-20-attempt-1.json"]


def test_origin_that_was_not_red_cannot_be_bound(tmp_path):
    write_fleet(tmp_path, "2026-12-01T22:55:00Z", dict(UNRELATED_AMBER))
    record_status(tmp_path, 20, 1, "b" * 40, "schedule")
    incident = tmp_path / "09_SOURCE_QA/incidents/INCIDENT_automation-production-health-20-attempt-1.md"
    incident.parent.mkdir(parents=True)
    incident.write_text("# incident file without a RED origin\n")
    assert later_runs(tmp_path, HEALTHY, HEALTHY) == []


def test_self_contradicting_origin_cannot_be_bound(tmp_path):
    blockers = {"weekly-sol-adversarial-review.yml": ["LATEST_RUN_FAILED"]}
    for run_id, override in ((18, {"status": "AMBER"}), (19, {"red_count": 0})):
        write_fleet(tmp_path, f"2026-12-01T{run_id}:00:00Z", {**UNRELATED_AMBER, **blockers}, **override)
        record_status(tmp_path, run_id, 1, "b" * 40, "schedule")
        incident = tmp_path / f"09_SOURCE_QA/incidents/INCIDENT_automation-production-health-{run_id}-attempt-1.md"
        incident.parent.mkdir(parents=True, exist_ok=True)
        incident.write_text("# origin receipt contradicts itself\n")
    assert later_runs(tmp_path, HEALTHY, HEALTHY) == []


def test_later_run_that_reports_a_red_count_does_not_count(tmp_path):
    red_origin(tmp_path)
    write_fleet(tmp_path, "2026-12-21T05:00:00Z", {**UNRELATED_AMBER, **HEALTHY}, red_count=1)
    record_status(tmp_path, 21, 1, "c" * 40, "schedule")
    write_fleet(tmp_path, "2026-12-22T05:00:00Z", {**UNRELATED_AMBER, **HEALTHY})
    record_status(tmp_path, 22, 1, "d" * 40, "schedule")
    assert resolve_recovered(tmp_path, 22) == []


def test_later_run_that_reports_status_red_does_not_count(tmp_path):
    red_origin(tmp_path)
    write_fleet(tmp_path, "2026-12-21T05:00:00Z", {**UNRELATED_AMBER, **HEALTHY})
    record_status(tmp_path, 21, 1, "c" * 40, "schedule")
    write_fleet(tmp_path, "2026-12-22T05:00:00Z", {**UNRELATED_AMBER, **HEALTHY}, status="RED")
    record_status(tmp_path, 22, 1, "d" * 40, "schedule")
    assert resolve_recovered(tmp_path, 22) == []


def test_red_origin_without_identifiable_blocker_stays_open(tmp_path):
    unknown_red = {"some-workflow.yml": ["RED_FINDING_UNKNOWN_TO_THE_RESOLVER"]}
    write_fleet(tmp_path, "2026-12-01T22:55:00Z", {**UNRELATED_AMBER, **unknown_red}, status="RED", red_count=1)
    record_status(tmp_path, 20, 1, "b" * 40, "schedule")
    incident = tmp_path / "09_SOURCE_QA/incidents/INCIDENT_automation-production-health-20-attempt-1.md"
    incident.parent.mkdir(parents=True)
    incident.write_text("# RED for a reason the resolver cannot name\n")
    assert later_runs(tmp_path, {"some-workflow.yml": []}, {"some-workflow.yml": []}) == []


def test_tampered_origin_receipt_cannot_be_bound(tmp_path):
    # The real blocker is still recovering. Rewriting the origin receipt to
    # name a healthy workflow instead must not close the incident.
    red_origin(tmp_path, blockers={"adaptive-evidence-gap.yml": ["LATEST_RUN_FAILED"]})
    origin = tmp_path / "research/architecture_health/history/20-attempt-1.json"
    data = json.loads(origin.read_text())
    data["findings"] = [
        item.replace("adaptive-evidence-gap.yml", "healthy-workflow.yml") for item in data["findings"]
    ]
    origin.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")
    recovering = {"adaptive-evidence-gap.yml": ["RECOVERING_AFTER_RECENT_FAILURES"], "healthy-workflow.yml": []}
    assert later_runs(tmp_path, recovering, recovering) == []


def test_later_runs_must_follow_the_incident_run(tmp_path):
    red_origin(tmp_path, run_id=22)
    write_fleet(tmp_path, "2026-12-02T05:00:00Z", {**UNRELATED_AMBER, **HEALTHY})
    record_status(tmp_path, 21, 1, "c" * 40, "schedule")
    write_fleet(tmp_path, "2026-12-02T17:00:00Z", {**UNRELATED_AMBER, **HEALTHY})
    record_status(tmp_path, 23, 1, "d" * 40, "schedule")
    assert resolve_recovered(tmp_path, 23) == []


def test_each_incident_is_judged_on_its_own_blockers(tmp_path):
    red_origin(tmp_path, run_id=18, blockers={"cycle-navigator-pages.yml": ["REPEATED_CONSECUTIVE_FAILURES"]})
    red_origin(tmp_path, run_id=20, blockers={"adaptive-evidence-gap.yml": ["LATEST_RUN_FAILED"]})
    recovering = {"adaptive-evidence-gap.yml": ["RECOVERING_AFTER_RECENT_FAILURES"], "cycle-navigator-pages.yml": []}
    created = later_runs(tmp_path, recovering, recovering)
    assert created == ["09_SOURCE_QA/incidents/resolutions/INCIDENT_automation-production-health-18-attempt-1.json"]
    both = {"adaptive-evidence-gap.yml": [], "cycle-navigator-pages.yml": []}
    assert later_runs(tmp_path, both, both, ids=(23, 24)) == [
        "09_SOURCE_QA/incidents/resolutions/INCIDENT_automation-production-health-20-attempt-1.json"
    ]


def test_full_fleet_green_path_keeps_its_receipt_shape(tmp_path):
    red_origin(tmp_path)
    for run_id in (21, 22):
        write_health(tmp_path, f"2026-12-{run_id:02d}T05:00:00Z", 0)
        record_status(tmp_path, run_id, 1, "c" * 40, "schedule")
    receipt = json.loads((tmp_path / resolve_recovered(tmp_path, 22)[0]).read_text())
    assert receipt["evidence_scope"] == "FLEET_HEALTH_ONLY"
    assert receipt["fleet_green_run_ids"] == [21, 22]
    assert "origin_blockers" not in receipt and "fleet_not_red_run_ids" not in receipt


# --- Positive evidence of recovery (review of 801d4d29, F1 to F3) -----------
# "No finding in the compact receipt" is not recovery: the runtime classifier
# demotes RECOVERING_AFTER_RECENT_FAILURES, PR_GATE_REJECTION and RETIRED to
# observations, a workflow that stopped running shows only SCHEDULE_STALE, and
# a workflow that is gone has no row at all. Each case below is a census row as
# the real classifier writes it (checked in test_fixture_rows_match_the_runtime_classifier).

import pytest  # noqa: E402

ORIGIN_AT = "2026-12-01T22:55:00Z"  # red_origin's census time
AFTER = "2026-12-20T10:00:00Z"
BEFORE = "2026-11-30T06:00:00Z"
NAV = "cycle-navigator-pages.yml"     # not scheduled, not a main writer
SCHED = "blocker-sched.yml"           # scheduled daily at 06:00 UTC

def sched_origin(root: Path) -> None:
    red_origin(root, blockers={SCHED: ["LATEST_RUN_FAILED"]})


def sched_row(latest_scheduled: dict | None, latest: dict | None, **live) -> dict:
    return {"scheduled": True, "live": {"latest_scheduled_run": latest_scheduled, "latest_run": latest, **live}}


NOT_SCHEDULED = {"scheduled": False, "live": {"production_scope": "all_registered_runs", "latest_scheduled_run": None}}


def nav(override: dict) -> dict:
    """A row the runtime built from every registered run (any branch, any event)."""
    merged = {**NOT_SCHEDULED, **override}
    merged["live"] = {**NOT_SCHEDULED["live"], **override.get("live", {})}
    return merged


# workflow -> (findings in both later censuses, row override); realistic rows of
# a workflow that is not scheduled (checked against the real classifier).
STAYS_OPEN_NOT_SCHEDULED = {
    "three_failures_in_a_row_no_success": ([], nav({
        "observations": ["PR_GATE_REJECTION", "RECOVERING_AFTER_RECENT_FAILURES"],
        "live": {"latest_run": run_view(801, AFTER, event="pull_request", conclusion="failure"),
                 "success_streak": 0, "expected_success_streak": 0, "recent_failure_count": 2,
                 "pr_gate_rejection_streak": 1}})),
    "skipped_dispatch_after_failures": ([], nav({
        "observations": ["RECOVERING_AFTER_RECENT_FAILURES"],
        "live": {"latest_run": run_view(802, AFTER, conclusion="skipped"),
                 "success_streak": 1, "expected_success_streak": 0, "recent_failure_count": 2}})),
    "success_only_on_a_pull_request": ([], nav({
        "observations": ["RECOVERING_AFTER_RECENT_FAILURES"],
        "live": {"latest_run": run_view(803, AFTER, event="pull_request"),
                 "success_streak": 1, "expected_success_streak": 1, "recent_failure_count": 2}})),
    "one_success_on_main_after_failures": ([], nav({
        "observations": ["RECOVERING_AFTER_RECENT_FAILURES"],
        "live": {"latest_run": run_view(804, AFTER, event="push"),
                 "success_streak": 1, "expected_success_streak": 1, "recent_failure_count": 2}})),
    "run_history_empty": ([], nav({
        "live": {"latest_run": None, "success_streak": 0, "expected_success_streak": 0}})),
    "retired_inventory_only": ([], nav({"lifecycle_state": "RETIRED", "observations": ["RETIRED_WORKFLOW_LOCAL_FILE_PRESENT"]})),
    # N1: these three look exactly like three successes on main, because the run
    # view of a workflow that is not scheduled carries no branch.
    "three_dispatch_successes_on_a_branch": ([], nav({
        "live": {"latest_run": run_view(820, AFTER), "success_streak": 3, "expected_success_streak": 3,
                 "recent_failure_count": 2}})),
    "three_push_successes_on_a_branch": ([], nav({
        "live": {"latest_run": run_view(821, AFTER, event="push"), "success_streak": 3, "expected_success_streak": 3,
                 "recent_failure_count": 2}})),
    "two_pull_request_successes_then_one_main_push": ([], nav({
        "live": {"latest_run": run_view(822, AFTER, event="push"), "success_streak": 3, "expected_success_streak": 3,
                 "recent_failure_count": 2}})),
    # Control: even three real successes on main stay open for this class.
    "three_dispatch_successes_on_main": ([], nav({
        "live": {"latest_run": run_view(823, AFTER), "success_streak": 3, "expected_success_streak": 3,
                 "recent_failure_count": 2}})),
}


def nav_origin(root: Path) -> None:
    red_origin(root, blockers={NAV: ["REPEATED_CONSECUTIVE_FAILURES"]})


@pytest.mark.parametrize("case", sorted(STAYS_OPEN_NOT_SCHEDULED))
def test_blocker_without_production_evidence_of_recovery_stays_open(tmp_path, case):
    nav_origin(tmp_path)
    findings, override = STAYS_OPEN_NOT_SCHEDULED[case]
    later = {NAV: findings}
    assert later_runs(tmp_path, later, later, rows={NAV: override}) == []


# One guard each on a scheduled, main-scoped blocker; everything else healthy.
GUARD_CASES = {
    "latest_run_skipped": {"live": {"latest_run": run_view(805, AFTER, conclusion="skipped")}},
    "latest_run_on_a_pull_request": {"live": {"latest_run": run_view(806, AFTER, event="pull_request")}},
    "latest_run_is_a_push": {"live": {"latest_run": run_view(813, AFTER, event="push")}},
    "latest_run_in_progress": {"live": {"latest_run": run_view(807, AFTER, status="in_progress", conclusion=None)}},
    "latest_run_success_but_not_completed": {"live": {"latest_run": run_view(812, AFTER, status="in_progress")}},
    "latest_success_older_than_the_incident": {"live": {"latest_run": run_view(808, "2026-12-01T20:00:00Z")}},
    "latest_run_time_unreadable": {"live": {"latest_run": run_view(809, "yesterday")}},
    "latest_run_without_id": {"live": {"latest_run": {**run_view(810, AFTER), "id": None}}},
    "fewer_successes_than_the_classifier_recovery_streak": {"live": {"expected_success_streak": 2}},
    "success_streak_not_an_int": {"live": {"expected_success_streak": "10"}},
    "workflow_disabled": {"live": {"state": "disabled_manually"}},
    "retired_without_observation": {"lifecycle_state": "RETIRED"},
    "pending_first_expected_run": {"lifecycle_state": "PENDING_FIRST_EXPECTED_RUN"},
    "observations_missing_from_the_row": {"observations": None},
    "observation_on_the_row": {"observations": ["RECOVERING_AFTER_RECENT_FAILURES"]},
    "scheduled_flag_a_truthy_string": {"scheduled": "yes"},
    "scheduled_flag_none": {"scheduled": None},
    "scheduled_flag_one": {"scheduled": 1},
    "scope_all_registered_runs": {"live": {"production_scope": "all_registered_runs"}},
    "scope_missing": {"live": {"production_scope": None}},
    "scope_not_a_string": {"live": {"production_scope": ["default_branch:main"]}},
    "row_findings_with_an_empty_item": {"findings": [""]},
}


@pytest.mark.parametrize("case", sorted(GUARD_CASES))
def test_blocker_without_positive_evidence_of_recovery_stays_open(tmp_path, case):
    sched_origin(tmp_path)
    assert later_runs(tmp_path, {SCHED: []}, {SCHED: []}, rows={SCHED: GUARD_CASES[case]}) == []


def test_bound_row_without_a_findings_list_stays_open(tmp_path):
    # The classifier always writes a findings list; only a hand-built report
    # lacks one. The receipt then records nothing for the blocker.
    sched_origin(tmp_path)
    write_fleet(tmp_path, "2026-12-21T05:00:00Z", {**UNRELATED_AMBER, SCHED: []})
    record_status(tmp_path, 21, 1, "c" * 40, "schedule")
    write_fleet(tmp_path, "2026-12-22T05:00:00Z", {**UNRELATED_AMBER, SCHED: []})
    report = tmp_path / "research/architecture_health/LATEST_AUTOMATION_HEALTH.json"
    data = json.loads(report.read_text())
    for row in data["workflows"]:
        if row["workflow"] == SCHED:
            del row["findings"]
    report.write_text(json.dumps(data) + "\n")
    record_status(tmp_path, 22, 1, "d" * 40, "schedule")
    assert resolve_recovered(tmp_path, 22) == []


def test_guard_cases_are_open_only_because_of_their_guard(tmp_path):
    # Control for the guard cases: the same blocker with no override closes.
    sched_origin(tmp_path)
    assert len(later_runs(tmp_path, {SCHED: []}, {SCHED: []})) == 1


def test_blocker_with_live_view_absent_stays_open(tmp_path):
    nav_origin(tmp_path)
    write_fleet(tmp_path, "2026-12-21T05:00:00Z", {**UNRELATED_AMBER, NAV: []})
    record_status(tmp_path, 21, 1, "c" * 40, "schedule")
    write_fleet(tmp_path, "2026-12-22T05:00:00Z", {**UNRELATED_AMBER, NAV: []})
    report = tmp_path / "research/architecture_health/LATEST_AUTOMATION_HEALTH.json"
    data = json.loads(report.read_text())
    for row in data["workflows"]:
        if row["workflow"] == NAV:
            del row["live"]
    report.write_text(json.dumps(data) + "\n")
    record_status(tmp_path, 22, 1, "d" * 40, "schedule")
    assert resolve_recovered(tmp_path, 22) == []


def test_healthy_scheduled_blocker_closes_with_its_run_evidence(tmp_path):
    sched_origin(tmp_path)
    rows = {SCHED: sched_row(run_view(811, AFTER, event="schedule"), run_view(814, "2026-12-20T11:00:00Z"),
                             expected_success_streak=3)}
    created = later_runs(tmp_path, {SCHED: []}, {SCHED: []}, rows=rows)
    assert len(created) == 1
    receipt = json.loads((tmp_path / created[0]).read_text())
    assert receipt["blocker_recovery_evidence"] == {
        SCHED: {"expected_success_streak": 3, "latest_run_created_at": "2026-12-20T11:00:00Z",
                "latest_run_event": "workflow_dispatch", "latest_run_id": 814,
                "latest_scheduled_run_created_at": AFTER, "latest_scheduled_run_id": 811,
                "production_scope": MAIN_SCOPE},
    }
    report = tmp_path / "research/architecture_health/LATEST_AUTOMATION_HEALTH.json"
    import hashlib
    assert receipt["bound_report_sha256"] == hashlib.sha256(report.read_bytes()).hexdigest()


def test_recovering_observation_in_the_earlier_census_keeps_incident_open(tmp_path):
    # The bound report of the latest run is clean; the earlier run carried the
    # demoted RECOVERING observation, which only the history receipt remembers.
    sched_origin(tmp_path)
    write_fleet(tmp_path, "2026-12-21T05:00:00Z", {**UNRELATED_AMBER, SCHED: []},
                rows={SCHED: {"observations": ["RECOVERING_AFTER_RECENT_FAILURES"]}})
    record_status(tmp_path, 21, 1, "c" * 40, "schedule")
    write_fleet(tmp_path, "2026-12-22T05:00:00Z", {**UNRELATED_AMBER, SCHED: []})
    record_status(tmp_path, 22, 1, "d" * 40, "schedule")
    assert resolve_recovered(tmp_path, 22) == []


def test_replay_of_incident_45023782598_at_run_45316179023_stays_open(tmp_path):
    """The reviewer's replay on committed history, reduced to the blocker row.

    Values are copied from the full reports whose sha256 equal the history
    receipts' source_sha256: the census was AMBER, the blocker GREEN with no
    finding, but the classifier had demoted RECOVERING_AFTER_RECENT_FAILURES to
    an observation (4 failures in the last 10 runs, strict success streak 2).
    Twelve hours later the same workflow was RED again.
    """
    write_fleet(tmp_path, "2026-11-22T12:44:28.309709Z", {**UNRELATED_AMBER, NAV: ["REPEATED_CONSECUTIVE_FAILURES"]})
    record_status(tmp_path, 45023782598, 1, "b" * 40, "schedule")
    incident = tmp_path / "09_SOURCE_QA/incidents/INCIDENT_automation-production-health-45023782598-attempt-1.md"
    incident.parent.mkdir(parents=True, exist_ok=True)
    incident.write_text("# Automation Production Health\nStatus: **RED**\n")
    write_fleet(tmp_path, "2026-11-23T15:04:20.061378Z", {**UNRELATED_AMBER, NAV: []}, rows={NAV: nav({"live": {
        "latest_run": run_view(45193377714, "2026-11-23T14:21:46Z"),
        "success_streak": 10, "expected_success_streak": 10, "recent_failure_count": 0}})})
    record_status(tmp_path, 45200895051, 1, "c" * 40, "schedule")
    write_fleet(tmp_path, "2026-11-24T02:59:07.327352Z", {**UNRELATED_AMBER, NAV: []}, rows={NAV: nav({
        "observations": ["RECOVERING_AFTER_RECENT_FAILURES"],
        "live": {"latest_run": run_view(45311792752, "2026-11-24T02:21:41Z"),
                 "success_streak": 2, "expected_success_streak": 2, "recent_failure_count": 4}})})
    record_status(tmp_path, 45316179023, 1, "d" * 40, "schedule")
    assert resolve_recovered(tmp_path, 45316179023) == []


# --- F2: a scheduled blocker must have run on schedule since the incident ----

FAILED_SCHEDULE = run_view(901, BEFORE, event="schedule", conclusion="failure")
STAYS_OPEN_SCHEDULED = {
    "failed_schedule_then_one_successful_dispatch": sched_row(
        FAILED_SCHEDULE, run_view(902, AFTER), expected_success_streak=0, recent_failure_count=1),
    "failed_schedule_then_one_skipped_dispatch": sched_row(
        FAILED_SCHEDULE, run_view(903, AFTER, conclusion="skipped"), expected_success_streak=0, recent_failure_count=1),
    "scheduled_successes_all_before_the_incident": sched_row(
        run_view(904, BEFORE, event="schedule"), run_view(905, AFTER), expected_success_streak=3),
    "no_scheduled_run_in_view": sched_row(None, run_view(906, AFTER), expected_success_streak=3),
    "latest_scheduled_run_is_a_dispatch": sched_row(
        run_view(907, AFTER), run_view(907, AFTER), expected_success_streak=3),
}


@pytest.mark.parametrize("case", sorted(STAYS_OPEN_SCHEDULED))
def test_scheduled_blocker_that_has_not_run_on_schedule_since_the_incident_stays_open(tmp_path, case):
    sched_origin(tmp_path)
    stale = {SCHED: ["SCHEDULE_STALE"]}
    assert later_runs(tmp_path, stale, stale, rows={SCHED: STAYS_OPEN_SCHEDULED[case]}) == []


@pytest.mark.parametrize("finding", ["RECOVERING_AFTER_RECENT_FAILURES", "LATEST_RUN_CANCELLED", "SOME_FUTURE_FINDING"])
def test_non_cadence_finding_in_the_earlier_census_outweighs_perfect_run_evidence(tmp_path, finding):
    # The bound latest row is perfect, including a scheduled success since the
    # incident; only the earlier census still reported the finding.
    sched_origin(tmp_path)
    ok = sched_row(run_view(910, AFTER, event="schedule"), run_view(910, AFTER, event="schedule"), expected_success_streak=3)
    assert later_runs(tmp_path, {SCHED: [finding]}, {SCHED: []}, rows={SCHED: ok}) == []


def test_scheduled_blocker_with_a_scheduled_success_since_the_incident_closes(tmp_path):
    sched_origin(tmp_path)
    stale = {SCHED: ["SCHEDULE_STALE"]}
    ok = sched_row(run_view(908, AFTER, event="schedule"), run_view(909, "2026-12-20T11:00:00Z"), expected_success_streak=3)
    created = later_runs(tmp_path, stale, stale, rows={SCHED: ok})
    assert len(created) == 1
    receipt = json.loads((tmp_path / created[0]).read_text())
    assert receipt["residual_cadence_findings"] == [f"{SCHED}:SCHEDULE_STALE"]
    assert receipt["blocker_recovery_evidence"][SCHED]["latest_scheduled_run_id"] == 908


def test_cadence_finding_requires_a_scheduled_success_even_if_the_row_says_unscheduled(tmp_path):
    # The earlier census saw SCHEDULE_STALE; the latest row claims the workflow
    # is no longer scheduled. Without a scheduled success the incident stays open.
    sched_origin(tmp_path)
    unscheduled = {"scheduled": False, "live": {"latest_scheduled_run": None}}
    assert later_runs(tmp_path, {SCHED: ["SCHEDULE_STALE"]}, {SCHED: []}, rows={SCHED: unscheduled}) == []


def test_blocker_whose_schedule_was_removed_after_the_incident_stays_open(tmp_path):
    # N2: the origin finding LATEST_RUN_FAILED is emitted only for scheduled
    # rows. The schedule was then removed and three dispatches on main
    # succeeded; there is no scheduled success after the incident.
    sched_origin(tmp_path)
    removed = nav({"live": {"latest_run": run_view(930, AFTER), "success_streak": 3, "expected_success_streak": 3,
                            "recent_failure_count": 1}})
    assert later_runs(tmp_path, {SCHED: []}, {SCHED: []}, rows={SCHED: removed}) == []


def test_scheduled_blocker_without_cadence_finding_still_needs_a_scheduled_success(tmp_path):
    # M20: a weekly workflow, on time (no cadence finding). The incident came
    # from a failed dispatch; a dispatch then succeeded. Its last scheduled
    # success predates the incident, so recovery on schedule is not shown.
    sched_origin(tmp_path)
    row = sched_row(run_view(931, BEFORE, event="schedule"), run_view(932, AFTER), expected_success_streak=3)
    assert later_runs(tmp_path, {SCHED: []}, {SCHED: []}, rows={SCHED: row}) == []


# --- F3: a blocker that is not in the census is not recovered -------------------

def test_blocker_absent_from_the_census_stays_open(tmp_path):
    red_origin(tmp_path)
    assert later_runs(tmp_path, {}, {}) == []


def test_blocker_absent_from_the_latest_census_stays_open(tmp_path):
    red_origin(tmp_path)
    assert later_runs(tmp_path, HEALTHY, {}) == []


def test_bound_report_must_be_the_latest_census(tmp_path):
    red_origin(tmp_path)
    write_fleet(tmp_path, "2026-12-21T05:00:00Z", {**UNRELATED_AMBER, **HEALTHY})
    record_status(tmp_path, 21, 1, "c" * 40, "schedule")
    write_fleet(tmp_path, "2026-12-22T05:00:00Z", {**UNRELATED_AMBER, **HEALTHY})
    record_status(tmp_path, 22, 1, "d" * 40, "schedule")
    report = tmp_path / "research/architecture_health/LATEST_AUTOMATION_HEALTH.json"
    report.write_text(report.read_text().replace('"expected_success_streak": 10', '"expected_success_streak": 11'))
    assert resolve_recovered(tmp_path, 22) == []
    report.unlink()
    assert resolve_recovered(tmp_path, 22) == []


def test_bound_report_time_must_equal_the_latest_receipt(tmp_path):
    # A receipt rewritten (and rehashed) to another time no longer describes
    # the report on disk, even though the report's bytes still match.
    red_origin(tmp_path)
    write_fleet(tmp_path, "2026-12-21T05:00:00Z", {**UNRELATED_AMBER, **HEALTHY})
    record_status(tmp_path, 21, 1, "c" * 40, "schedule")
    write_fleet(tmp_path, "2026-12-22T05:00:00Z", {**UNRELATED_AMBER, **HEALTHY})
    record_status(tmp_path, 22, 1, "d" * 40, "schedule")
    rewrite_receipt(tmp_path / "research/architecture_health/history/22-attempt-1.json",
                    generated_at_utc="2026-12-22T06:00:00Z")
    assert resolve_recovered(tmp_path, 22) == []


def test_origin_with_an_unreadable_time_cannot_be_bound(tmp_path):
    red_origin(tmp_path)
    rewrite_receipt(tmp_path / "research/architecture_health/history/20-attempt-1.json",
                    generated_at_utc="2026-12-01T22:55:00")
    assert later_runs(tmp_path, HEALTHY, HEALTHY) == []


def test_duplicate_blocker_rows_fail_closed(tmp_path):
    red_origin(tmp_path)
    write_fleet(tmp_path, "2026-12-21T05:00:00Z", {**UNRELATED_AMBER, **HEALTHY})
    record_status(tmp_path, 21, 1, "c" * 40, "schedule")
    write_fleet(tmp_path, "2026-12-22T05:00:00Z", {**UNRELATED_AMBER, **HEALTHY})
    report = tmp_path / "research/architecture_health/LATEST_AUTOMATION_HEALTH.json"
    data = json.loads(report.read_text())
    sick = workflow_row("weekly-sol-adversarial-review.yml", [], "2026-12-22T05:00:00Z",
                        {"live": {"latest_run": None}})
    data["workflows"].insert(0, sick)  # the healthy duplicate comes last
    report.write_text(json.dumps(data) + "\n")
    record_status(tmp_path, 22, 1, "d" * 40, "schedule")
    assert resolve_recovered(tmp_path, 22) == []


# --- F5: every census guard of the new path has a test --------------------------

def rewrite_receipt(path: Path, **changes) -> None:
    data = json.loads(path.read_text())
    data.update(changes)
    data["receipt_sha256"] = resolution.canonical_hash({k: v for k, v in data.items() if k != "receipt_sha256"})
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")


@pytest.mark.parametrize("changes", [
    {"head_sha": ""},
    {"head_sha": "not-a-sha"},
    {"source_sha256": ""},
    {"source_sha256": "f" * 63},
    {"workflow_count": 0},
    {"scheduled_workflow_count": 0},
    {"findings": ["pdlt-maturation.yml:EXPECTED_BLOCK", "no-colon-item"]},
    {"findings": ["pdlt-maturation.yml:EXPECTED_BLOCK", 7]},
    {"observations": ["no-colon-item"]},
    {"observations": None},
    {"run_attempt": 2},
])
def test_earlier_census_with_a_broken_field_does_not_count(tmp_path, changes):
    red_origin(tmp_path)
    write_fleet(tmp_path, "2026-12-21T05:00:00Z", {**UNRELATED_AMBER, **HEALTHY})
    record_status(tmp_path, 21, 1, "c" * 40, "schedule")
    rewrite_receipt(tmp_path / "research/architecture_health/history/21-attempt-1.json", **changes)
    write_fleet(tmp_path, "2026-12-22T05:00:00Z", {**UNRELATED_AMBER, **HEALTHY})
    record_status(tmp_path, 22, 1, "d" * 40, "schedule")
    assert resolve_recovered(tmp_path, 22) == []


def test_unbroken_earlier_census_rewritten_the_same_way_still_closes(tmp_path):
    # Control for the test above: rewriting the receipt with its own values
    # changes nothing, so each broken field is what keeps the incident open.
    red_origin(tmp_path)
    write_fleet(tmp_path, "2026-12-21T05:00:00Z", {**UNRELATED_AMBER, **HEALTHY})
    record_status(tmp_path, 21, 1, "c" * 40, "schedule")
    rewrite_receipt(tmp_path / "research/architecture_health/history/21-attempt-1.json")
    write_fleet(tmp_path, "2026-12-22T05:00:00Z", {**UNRELATED_AMBER, **HEALTHY})
    record_status(tmp_path, 22, 1, "d" * 40, "schedule")
    assert len(resolve_recovered(tmp_path, 22)) == 1


# --- F6: fail-closed gaps --------------------------------------------------------

def test_origin_whose_red_count_exceeds_its_named_blockers_stays_open(tmp_path):
    # Two RED rows, only one of them nameable: a RED cause the resolver does not
    # know would otherwise be skipped silently.
    write_fleet(tmp_path, ORIGIN_AT, {**UNRELATED_AMBER, **{"weekly-sol-adversarial-review.yml": ["LATEST_RUN_FAILED"]}},
                red_count=2)
    record_status(tmp_path, 20, 1, "b" * 40, "schedule")
    incident = tmp_path / "09_SOURCE_QA/incidents/INCIDENT_automation-production-health-20-attempt-1.md"
    incident.parent.mkdir(parents=True)
    incident.write_text("# RED\n")
    assert later_runs(tmp_path, HEALTHY, HEALTHY) == []


@pytest.mark.parametrize("red_count", [True, 1.0])
def test_origin_red_count_of_the_wrong_type_cannot_be_bound(tmp_path, red_count):
    # record_status always writes an int; only a hand-built receipt can do this.
    red_origin(tmp_path)
    rewrite_receipt(tmp_path / "research/architecture_health/history/20-attempt-1.json", red_count=red_count)
    assert later_runs(tmp_path, HEALTHY, HEALTHY) == []


def test_rerun_attempt_of_a_health_run_does_not_count_as_a_natural_census(tmp_path):
    red_origin(tmp_path)
    write_fleet(tmp_path, "2026-12-21T05:00:00Z", {**UNRELATED_AMBER, **HEALTHY})
    record_status(tmp_path, 21, 1, "c" * 40, "schedule")
    write_fleet(tmp_path, "2026-12-22T05:00:00Z", {**UNRELATED_AMBER, **HEALTHY})
    record_status(tmp_path, 22, 2, "d" * 40, "schedule")
    assert resolve_recovered(tmp_path, 22) == []


def test_record_status_keeps_the_observations_the_classifier_demoted(tmp_path):
    write_fleet(tmp_path, "2026-12-21T05:00:00Z", {**UNRELATED_AMBER, NAV: []},
                rows={NAV: {"observations": ["RECOVERING_AFTER_RECENT_FAILURES", "PR_GATE_REJECTION"]}})
    row = json.loads(record_status(tmp_path, 21, 1, "c" * 40, "schedule").read_text())
    assert row["observations"] == [f"{NAV}:PR_GATE_REJECTION", f"{NAV}:RECOVERING_AFTER_RECENT_FAILURES"]
    assert resolution.valid_history(tmp_path / "research/architecture_health/history/21-attempt-1.json") == row


def test_receipts_without_observations_never_qualify_for_blocker_bound_recovery(tmp_path):
    # History written before observations were recorded cannot prove that a
    # blocker was out of recovery.
    red_origin(tmp_path)
    write_fleet(tmp_path, "2026-12-21T05:00:00Z", {**UNRELATED_AMBER, **HEALTHY})
    record_status(tmp_path, 21, 1, "c" * 40, "schedule")
    path = tmp_path / "research/architecture_health/history/21-attempt-1.json"
    data = json.loads(path.read_text())
    del data["observations"]
    data["receipt_sha256"] = resolution.canonical_hash({k: v for k, v in data.items() if k != "receipt_sha256"})
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")
    write_fleet(tmp_path, "2026-12-22T05:00:00Z", {**UNRELATED_AMBER, **HEALTHY})
    record_status(tmp_path, 22, 1, "d" * 40, "schedule")
    assert resolve_recovered(tmp_path, 22) == []


def test_fixture_rows_match_the_runtime_classifier():
    """The rows above are what production writes, not a guess.

    Each constructed row goes through the real runtime classifier at the
    second census time and must come out with the findings, observations and
    status the tests feed to the resolver.
    """
    from scripts.health import build_automation_health_runtime as runtime

    now = datetime.fromisoformat("2026-12-22T05:00:00+00:00")
    static = {"static_risks": [], "cron_expressions": [], "schedule_timezone": "UTC", "lifecycle_since": None,
              "write_target_class": "NO_REPO_WRITE"}
    checked = 0
    realistic = {k: v for k, v in STAYS_OPEN_NOT_SCHEDULED.items() if k in {
        "three_failures_in_a_row_no_success", "skipped_dispatch_after_failures",
        "success_only_on_a_pull_request", "one_success_on_main_after_failures", "run_history_empty",
        "retired_inventory_only", "three_dispatch_successes_on_a_branch", "three_push_successes_on_a_branch",
        "two_pull_request_successes_then_one_main_push"}}
    for name, (findings, override) in realistic.items():
        row = {**static, **workflow_row(NAV, findings, "2026-12-22T05:00:00Z", override)}
        expected = (row["status"], row["findings"], row["observations"])
        row["observations"] = []
        status, got = runtime.classify(row, now)
        assert (status, got, row["observations"]) == expected, name
        checked += 1
    for name in ("failed_schedule_then_one_successful_dispatch", "failed_schedule_then_one_skipped_dispatch"):
        row = {**static, "cron_expressions": ["0 6 * * *"],
               **workflow_row(SCHED, ["SCHEDULE_STALE"], "2026-12-22T05:00:00Z", STAYS_OPEN_SCHEDULED[name])}
        expected = (row["status"], row["findings"], row["observations"])
        status, got = runtime.classify(row, now)
        assert (status, got, row["observations"]) == expected, name
        checked += 1
    assert checked == 11


def test_recovery_run_events_match_the_runtime_production_events():
    from scripts.health import build_automation_health_runtime as runtime

    assert resolution.RECOVERY_RUN_EVENTS == runtime.PRODUCTION_EVENTS


def test_recovery_streak_matches_the_classifier():
    from scripts.health import build_automation_health as base

    assert resolution.RECOVERY_SUCCESS_STREAK_REQUIRED == base.RECOVERY_SUCCESS_STREAK_REQUIRED


def test_blocking_findings_cover_the_classifier_critical_set():
    """Drift guard: a new RED finding in the classifier must be added here."""
    import ast
    import inspect

    from scripts.health import build_automation_health as base

    critical = None
    for node in ast.walk(ast.parse(inspect.getsource(base.classify))):
        if isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == "critical" for target in node.targets
        ):
            critical = set(ast.literal_eval(node.value))
    assert critical, "critical set not found in build_automation_health.classify"
    assert critical <= resolution.BLOCKING_FINDINGS
    assert resolution.BLOCKING_FINDINGS - critical == {"WRITE_TARGET_UNKNOWN"}
    assert not resolution.BLOCKING_FINDINGS & resolution.CADENCE_ONLY_FINDINGS

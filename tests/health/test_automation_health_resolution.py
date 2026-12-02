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

from scripts.health import automation_health_resolution as resolution  # noqa: E402

UNRELATED_AMBER = {
    "pdlt-maturation.yml": ["EXPECTED_BLOCK"],
    "compass-outcomes.yml": ["SCHEDULE_STALE"],
}
ORPHANS = ["cfgi-live-smoke-temp.yml"]


def write_fleet(root: Path, generated: str, findings: dict[str, list[str]], *, orphaned=ORPHANS, api_error=None,
                status=None, red_count=None):
    """Write a health report whose status follows the classifier's rule.

    `status` and `red_count` override the derived values to build receipts
    that contradict themselves.
    """
    red = sum(bool(resolution.BLOCKING_FINDINGS.intersection(items)) for items in findings.values())
    amber = sum(bool(items) and not resolution.BLOCKING_FINDINGS.intersection(items) for items in findings.values())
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
        "workflows": [{"workflow": name, "findings": items} for name, items in sorted(findings.items())],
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


def test_recovered_origin_blocker_closes_incident_despite_unrelated_amber_and_orphans(tmp_path):
    incident = red_origin(tmp_path)
    original = incident.read_bytes()
    created = later_runs(tmp_path, {}, {})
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
    assert later_runs(tmp_path, recovering, {}) == []


def test_any_red_workflow_in_a_later_run_keeps_every_incident_open(tmp_path):
    red_origin(tmp_path)
    other_red = {"daily-director-shadow.yml": ["LATEST_RUN_FAILED"]}
    assert later_runs(tmp_path, {}, other_red) == []
    assert not (tmp_path / "09_SOURCE_QA/incidents/resolutions").exists()


def test_one_of_two_origin_blockers_unrecovered_keeps_incident_open(tmp_path):
    red_origin(tmp_path, blockers={
        "adaptive-evidence-gap.yml": ["LATEST_RUN_FAILED"],
        "research-execution-coordinator.yml": ["LATEST_RUN_FAILED"],
    })
    half = {"research-execution-coordinator.yml": ["RECOVERING_AFTER_RECENT_FAILURES"]}
    assert later_runs(tmp_path, half, half) == []


def test_schedule_delivery_finding_on_blocker_is_recorded_not_blocking(tmp_path):
    red_origin(tmp_path, blockers={"daily-director-shadow.yml": ["LATEST_RUN_FAILED"]})
    stale = {"daily-director-shadow.yml": ["SCHEDULE_STALE"]}
    created = later_runs(tmp_path, stale, {})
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
    assert later_runs(tmp_path, {}, {}, events=("schedule", "workflow_dispatch")) == []
    assert later_runs(tmp_path, {}, {}, events=("workflow_dispatch", "schedule"), ids=(23, 24)) == []


def test_incomplete_census_does_not_count_for_blocker_bound_recovery(tmp_path):
    red_origin(tmp_path)
    assert later_runs(tmp_path, {}, {}, api_error="HTTPError:HTTP Error 502: Bad Gateway") == []


def test_blocker_removed_locally_but_still_registered_stays_open(tmp_path):
    red_origin(tmp_path)
    assert later_runs(tmp_path, {}, {}, orphaned=[*ORPHANS, "weekly-sol-adversarial-review.yml"]) == []


def test_incident_without_origin_receipt_stays_open_under_amber_fleet(tmp_path):
    incident = tmp_path / "09_SOURCE_QA/incidents/INCIDENT_automation-production-health-20-attempt-1.md"
    incident.parent.mkdir(parents=True)
    incident.write_text("# RED run whose history receipt is missing\n")
    assert later_runs(tmp_path, {}, {}) == []


def test_origin_attempt_must_match_incident_attempt(tmp_path):
    red_origin(tmp_path)  # history and incident for run 20 attempt 1
    other = tmp_path / "09_SOURCE_QA/incidents/INCIDENT_automation-production-health-20-attempt-2.md"
    other.write_text("# attempt 2 has no history receipt\n")
    created = later_runs(tmp_path, {}, {})
    assert created == ["09_SOURCE_QA/incidents/resolutions/INCIDENT_automation-production-health-20-attempt-1.json"]


def test_origin_that_was_not_red_cannot_be_bound(tmp_path):
    write_fleet(tmp_path, "2026-12-01T22:55:00Z", dict(UNRELATED_AMBER))
    record_status(tmp_path, 20, 1, "b" * 40, "schedule")
    incident = tmp_path / "09_SOURCE_QA/incidents/INCIDENT_automation-production-health-20-attempt-1.md"
    incident.parent.mkdir(parents=True)
    incident.write_text("# incident file without a RED origin\n")
    assert later_runs(tmp_path, {}, {}) == []


def test_self_contradicting_origin_cannot_be_bound(tmp_path):
    blockers = {"weekly-sol-adversarial-review.yml": ["LATEST_RUN_FAILED"]}
    for run_id, override in ((18, {"status": "AMBER"}), (19, {"red_count": 0})):
        write_fleet(tmp_path, f"2026-12-01T{run_id}:00:00Z", {**UNRELATED_AMBER, **blockers}, **override)
        record_status(tmp_path, run_id, 1, "b" * 40, "schedule")
        incident = tmp_path / f"09_SOURCE_QA/incidents/INCIDENT_automation-production-health-{run_id}-attempt-1.md"
        incident.parent.mkdir(parents=True, exist_ok=True)
        incident.write_text("# origin receipt contradicts itself\n")
    assert later_runs(tmp_path, {}, {}) == []


def test_later_run_that_reports_a_red_count_does_not_count(tmp_path):
    red_origin(tmp_path)
    write_fleet(tmp_path, "2026-12-21T05:00:00Z", dict(UNRELATED_AMBER), red_count=1)
    record_status(tmp_path, 21, 1, "c" * 40, "schedule")
    write_fleet(tmp_path, "2026-12-22T05:00:00Z", dict(UNRELATED_AMBER))
    record_status(tmp_path, 22, 1, "d" * 40, "schedule")
    assert resolve_recovered(tmp_path, 22) == []


def test_later_run_that_reports_status_red_does_not_count(tmp_path):
    red_origin(tmp_path)
    write_fleet(tmp_path, "2026-12-21T05:00:00Z", dict(UNRELATED_AMBER))
    record_status(tmp_path, 21, 1, "c" * 40, "schedule")
    write_fleet(tmp_path, "2026-12-22T05:00:00Z", dict(UNRELATED_AMBER), status="RED")
    record_status(tmp_path, 22, 1, "d" * 40, "schedule")
    assert resolve_recovered(tmp_path, 22) == []


def test_red_origin_without_identifiable_blocker_stays_open(tmp_path):
    unknown_red = {"some-workflow.yml": ["RED_FINDING_UNKNOWN_TO_THE_RESOLVER"]}
    write_fleet(tmp_path, "2026-12-01T22:55:00Z", {**UNRELATED_AMBER, **unknown_red}, status="RED", red_count=1)
    record_status(tmp_path, 20, 1, "b" * 40, "schedule")
    incident = tmp_path / "09_SOURCE_QA/incidents/INCIDENT_automation-production-health-20-attempt-1.md"
    incident.parent.mkdir(parents=True)
    incident.write_text("# RED for a reason the resolver cannot name\n")
    assert later_runs(tmp_path, {}, {}) == []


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
    recovering = {"adaptive-evidence-gap.yml": ["RECOVERING_AFTER_RECENT_FAILURES"]}
    assert later_runs(tmp_path, recovering, recovering) == []


def test_later_runs_must_follow_the_incident_run(tmp_path):
    red_origin(tmp_path, run_id=22)
    write_fleet(tmp_path, "2026-12-02T05:00:00Z", dict(UNRELATED_AMBER))
    record_status(tmp_path, 21, 1, "c" * 40, "schedule")
    write_fleet(tmp_path, "2026-12-02T17:00:00Z", dict(UNRELATED_AMBER))
    record_status(tmp_path, 23, 1, "d" * 40, "schedule")
    assert resolve_recovered(tmp_path, 23) == []


def test_each_incident_is_judged_on_its_own_blockers(tmp_path):
    red_origin(tmp_path, run_id=18, blockers={"cycle-navigator-pages.yml": ["REPEATED_CONSECUTIVE_FAILURES"]})
    red_origin(tmp_path, run_id=20, blockers={"adaptive-evidence-gap.yml": ["LATEST_RUN_FAILED"]})
    recovering = {"adaptive-evidence-gap.yml": ["RECOVERING_AFTER_RECENT_FAILURES"]}
    created = later_runs(tmp_path, recovering, recovering)
    assert created == ["09_SOURCE_QA/incidents/resolutions/INCIDENT_automation-production-health-18-attempt-1.json"]
    assert later_runs(tmp_path, {}, {}, ids=(23, 24)) == [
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

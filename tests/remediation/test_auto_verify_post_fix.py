from __future__ import annotations

import json
import subprocess
from pathlib import Path
from unittest.mock import patch

from scripts.remediation.auto_verify_post_fix import verify, evaluate_predicate
from scripts.health.automation_health_resolution import record_status


def git(root: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(root), *args], check=True, text=True, capture_output=True).stdout.strip()


def test_auto_verifier_writes_completion_only_when_all_predicates_pass(tmp_path: Path):
    git(tmp_path, "init")
    git(tmp_path, "config", "user.name", "test")
    git(tmp_path, "config", "user.email", "test@example.com")
    marker = tmp_path / "marker.txt"
    marker.write_text("base\n")
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-m", "base")
    merge_sha = git(tmp_path, "rev-parse", "HEAD")

    candidate_id = "candidate-a"
    task = {
        "candidate_id": candidate_id,
        "source_type": "RESEARCH_INTAKE",
        "state": "POST_FIX_OBSERVATION",
        "signature": "abc",
        "candidate_sha256": "candidate-sha",
        "task_contract_sha256": "task-sha",
        "post_fix_gate": "TEST_GATE",
        "merge_commit_sha": merge_sha,
        "pr_number": 7,
    }
    (tmp_path / "LATEST_CODEX_EXECUTION_STATE.json").write_text(json.dumps({"tasks": [task]}))
    merge_path = tmp_path / "research/codex/merges" / f"{candidate_id}.json"
    merge_path.parent.mkdir(parents=True)
    merge_path.write_text("{}\n")
    specs = {
        "contract": "CODEX_POST_FIX_VERIFICATION_SPECS_v1",
        "candidates": [{
            "candidate_id": candidate_id,
            "predicates": [
                {"kind": "N_CONSECUTIVE_SUCCESSFUL_RUNS", "workflow": "x.yml", "count": 2},
                {"kind": "NO_MERGED_RESEARCH_ZOMBIES"},
            ],
        }],
    }
    spec_path = tmp_path / "specs.json"
    spec_path.write_text(json.dumps(specs))
    runs = [
        {"id": 2, "status": "completed", "conclusion": "success", "head_sha": merge_sha, "created_at": "2026-09-24T12:00:00Z"},
        {"id": 1, "status": "completed", "conclusion": "success", "head_sha": merge_sha, "created_at": "2026-09-24T11:00:00Z"},
    ]
    with patch("scripts.remediation.auto_verify_post_fix.completion_requires_convergence", return_value=False):
        report = verify(tmp_path, spec_path, lambda workflow: runs)
    assert [row["candidate_id"] for row in report["verified"]] == [candidate_id]
    completion = json.loads((tmp_path / "research/codex/completions/candidate-a.json").read_text())
    assert completion["status"] == "VERIFIED"
    assert completion["merge_commit_sha"] == merge_sha


def test_auto_verifier_evidence_floor_excludes_pre_repair_runs(tmp_path: Path):
    git(tmp_path, "init")
    git(tmp_path, "config", "user.name", "test")
    git(tmp_path, "config", "user.email", "test@example.com")
    marker = tmp_path / "marker.txt"
    marker.write_text("base\n")
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-m", "base")
    merge_sha = git(tmp_path, "rev-parse", "HEAD")
    marker.write_text("repair\n")
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-m", "repair")
    repair_sha = git(tmp_path, "rev-parse", "HEAD")
    task = {
        "candidate_id": "candidate-floor", "source_type": "RESEARCH_INTAKE", "state": "POST_FIX_OBSERVATION",
        "signature": "floor", "candidate_sha256": "c", "task_contract_sha256": "t",
        "post_fix_gate": "TWO_RUNS", "merge_commit_sha": merge_sha, "pr_number": 11,
    }
    (tmp_path / "LATEST_CODEX_EXECUTION_STATE.json").write_text(json.dumps({"tasks": [task]}))
    spec_path = tmp_path / "specs.json"
    spec_path.write_text(json.dumps({"contract": "CODEX_POST_FIX_VERIFICATION_SPECS_v1", "candidates": [{
        "candidate_id": "candidate-floor",
        "predicates": [{"kind": "N_CONSECUTIVE_SUCCESSFUL_RUNS", "workflow": "x.yml", "count": 2, "after_sha": repair_sha}],
    }]}))
    runs = [
        {"id": 3, "status": "completed", "conclusion": "success", "head_sha": repair_sha, "created_at": "2026-09-24T13:00:00Z"},
        {"id": 2, "status": "completed", "conclusion": "success", "head_sha": merge_sha, "created_at": "2026-09-24T12:00:00Z"},
        {"id": 1, "status": "completed", "conclusion": "success", "head_sha": merge_sha, "created_at": "2026-09-24T11:00:00Z"},
    ]
    report = verify(tmp_path, spec_path, lambda workflow: runs, write=False)
    assert report["verified"] == []
    check = report["blocked"][0]["checks"][0]
    assert check["pass"] is False
    assert f"evidence_floor={repair_sha}" in check["evidence"]
    assert "successful_runs=1/2" in check["evidence"]


def _write_health_probe(root: Path, *, generated: str, findings: list[str] | None = None, workflow_count: int = 178, registered: int = 202, api_error=None):
    path = root / "research/architecture_health/LATEST_AUTOMATION_HEALTH.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({
        "generated_at_utc": generated,
        "status": "AMBER",
        "red_count": 0,
        "amber_count": 1,
        "workflow_count": workflow_count,
        "registered_workflow_count": registered,
        "scheduled_workflow_count": 41,
        "api_error": api_error,
        "warnings": [],
        "orphaned_registered_workflows": [],
        "workflows": [
            {"workflow": "cycle-navigator-autonomous-calibration-loop.yml", "findings": findings or []}
        ],
    }))


def test_auto_verifier_matches_two_distinct_immutable_health_runs(tmp_path: Path):
    git(tmp_path, "init")
    git(tmp_path, "config", "user.name", "test")
    git(tmp_path, "config", "user.email", "test@example.com")
    (tmp_path / "marker.txt").write_text("base\n")
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-m", "base")
    merge_sha = git(tmp_path, "rev-parse", "HEAD")
    task = {
        "candidate_id": "candidate-health",
        "source_type": "RESEARCH_INTAKE",
        "state": "POST_FIX_OBSERVATION",
        "signature": "health",
        "candidate_sha256": "c",
        "task_contract_sha256": "t",
        "post_fix_gate": "TWO_HEALTH_RUNS",
        "merge_commit_sha": merge_sha,
        "pr_number": 13,
    }
    (tmp_path / "LATEST_CODEX_EXECUTION_STATE.json").write_text(json.dumps({"tasks": [task]}))
    _write_health_probe(tmp_path, generated="2026-09-24T10:00:00Z")
    record_status(tmp_path, 100, 1, merge_sha)
    _write_health_probe(tmp_path, generated="2026-09-24T18:00:00Z")
    record_status(tmp_path, 101, 1, merge_sha)
    spec_path = tmp_path / "specs.json"
    spec_path.write_text(json.dumps({
        "contract": "CODEX_POST_FIX_VERIFICATION_SPECS_v1",
        "candidates": [{
            "candidate_id": "candidate-health",
            "predicates": [{
                "kind": "N_HEALTH_HISTORY_MATCH",
                "count": 2,
                "min_workflow_count": 101,
                "min_registered_workflow_count": 101,
                "require_api_error_none": True,
                "forbidden_findings": ["cycle-navigator-autonomous-calibration-loop.yml:SCHEDULE_STALE"],
            }],
        }],
    }))
    with patch("scripts.remediation.auto_verify_post_fix.completion_requires_convergence", return_value=False):
        report = verify(tmp_path, spec_path, lambda workflow: [], write=False)
    assert [row["candidate_id"] for row in report["verified"]] == ["candidate-health"]
    assert "matched=2/2" in report["verified"][0]["checks"][0]["evidence"]


def test_auto_verifier_health_history_fails_closed_on_forbidden_finding(tmp_path: Path):
    git(tmp_path, "init")
    git(tmp_path, "config", "user.name", "test")
    git(tmp_path, "config", "user.email", "test@example.com")
    (tmp_path / "marker.txt").write_text("base\n")
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-m", "base")
    merge_sha = git(tmp_path, "rev-parse", "HEAD")
    task = {
        "candidate_id": "candidate-health-bad",
        "source_type": "RESEARCH_INTAKE",
        "state": "POST_FIX_OBSERVATION",
        "signature": "health-bad",
        "candidate_sha256": "c",
        "task_contract_sha256": "t",
        "post_fix_gate": "TWO_HEALTH_RUNS",
        "merge_commit_sha": merge_sha,
        "pr_number": 14,
    }
    (tmp_path / "LATEST_CODEX_EXECUTION_STATE.json").write_text(json.dumps({"tasks": [task]}))
    _write_health_probe(tmp_path, generated="2026-09-24T10:00:00Z")
    record_status(tmp_path, 100, 1, merge_sha)
    _write_health_probe(
        tmp_path,
        generated="2026-09-24T18:00:00Z",
        findings=["SCHEDULE_STALE"],
    )
    record_status(tmp_path, 101, 1, merge_sha)
    spec_path = tmp_path / "specs.json"
    spec_path.write_text(json.dumps({
        "contract": "CODEX_POST_FIX_VERIFICATION_SPECS_v1",
        "candidates": [{
            "candidate_id": "candidate-health-bad",
            "predicates": [{
                "kind": "N_HEALTH_HISTORY_MATCH",
                "count": 2,
                "forbidden_findings": ["cycle-navigator-autonomous-calibration-loop.yml:SCHEDULE_STALE"],
            }],
        }],
    }))
    report = verify(tmp_path, spec_path, lambda workflow: [], write=False)
    assert report["verified"] == []
    evidence = report["blocked"][0]["checks"][0]["evidence"]
    assert "forbidden_findings=cycle-navigator-autonomous-calibration-loop.yml:SCHEDULE_STALE" in evidence


def test_auto_verifier_rejects_evidence_floor_outside_task_lineage(tmp_path: Path):
    git(tmp_path, "init")
    git(tmp_path, "config", "user.name", "test")
    git(tmp_path, "config", "user.email", "test@example.com")
    (tmp_path / "base.txt").write_text("base\n")
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-m", "base")
    merge_sha = git(tmp_path, "rev-parse", "HEAD")
    git(tmp_path, "checkout", "--orphan", "other")
    (tmp_path / "base.txt").write_text("other\n")
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-m", "other")
    other_sha = git(tmp_path, "rev-parse", "HEAD")
    task = {
        "candidate_id": "candidate-floor-invalid", "source_type": "RESEARCH_INTAKE", "state": "POST_FIX_OBSERVATION",
        "signature": "floor-invalid", "candidate_sha256": "c", "task_contract_sha256": "t",
        "post_fix_gate": "ONE_RUN", "merge_commit_sha": merge_sha, "pr_number": 12,
    }
    (tmp_path / "LATEST_CODEX_EXECUTION_STATE.json").write_text(json.dumps({"tasks": [task]}))
    spec_path = tmp_path / "specs.json"
    spec_path.write_text(json.dumps({"contract": "CODEX_POST_FIX_VERIFICATION_SPECS_v1", "candidates": [{
        "candidate_id": "candidate-floor-invalid",
        "predicates": [{"kind": "N_CONSECUTIVE_SUCCESSFUL_RUNS", "workflow": "x.yml", "count": 1, "after_sha": other_sha}],
    }]}))
    report = verify(tmp_path, spec_path, lambda workflow: [], write=False)
    assert report["verified"] == []
    assert "INVALID_EVIDENCE_FLOOR" in report["blocked"][0]["checks"][0]["evidence"]


def test_auto_verifier_does_not_write_on_failed_predicate(tmp_path: Path):
    git(tmp_path, "init")
    git(tmp_path, "config", "user.name", "test")
    git(tmp_path, "config", "user.email", "test@example.com")
    (tmp_path / "marker.txt").write_text("base\n")
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-m", "base")
    merge_sha = git(tmp_path, "rev-parse", "HEAD")
    task = {
        "candidate_id": "candidate-b", "source_type": "RESEARCH_INTAKE", "state": "POST_FIX_OBSERVATION",
        "signature": "def", "candidate_sha256": "c", "task_contract_sha256": "t",
        "post_fix_gate": "TEST_GATE", "merge_commit_sha": merge_sha, "pr_number": 8,
    }
    (tmp_path / "LATEST_CODEX_EXECUTION_STATE.json").write_text(json.dumps({"tasks": [task]}))
    specs = {"contract": "CODEX_POST_FIX_VERIFICATION_SPECS_v1", "candidates": [{
        "candidate_id": "candidate-b",
        "predicates": [{"kind": "N_CONSECUTIVE_SUCCESSFUL_RUNS", "workflow": "x.yml", "count": 2}],
    }]}
    spec_path = tmp_path / "specs.json"
    spec_path.write_text(json.dumps(specs))
    runs = [{"id": 1, "status": "completed", "conclusion": "success", "head_sha": merge_sha, "created_at": "2026-09-24T11:00:00Z"}]
    report = verify(tmp_path, spec_path, lambda workflow: runs)
    assert report["blocked"]
    assert not (tmp_path / "research/codex/completions/candidate-b.json").exists()


def test_auto_verifier_accepts_valid_required_convergence(tmp_path: Path):
    git(tmp_path, "init")
    git(tmp_path, "config", "user.name", "test")
    git(tmp_path, "config", "user.email", "test@example.com")
    (tmp_path / "marker.txt").write_text("base\\n")
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-m", "base")
    merge_sha = git(tmp_path, "rev-parse", "HEAD")
    task = {
        "candidate_id": "candidate-converged", "source_type": "RESEARCH_INTAKE", "state": "POST_FIX_OBSERVATION",
        "signature": "conv", "candidate_sha256": "c", "task_contract_sha256": "t",
        "post_fix_gate": "TEST_GATE", "merge_commit_sha": merge_sha, "pr_number": 10,
    }
    (tmp_path / "LATEST_CODEX_EXECUTION_STATE.json").write_text(json.dumps({"tasks": [task]}))
    spec_path = tmp_path / "specs.json"
    spec_path.write_text(json.dumps({"contract": "CODEX_POST_FIX_VERIFICATION_SPECS_v1", "candidates": [{
        "candidate_id": "candidate-converged",
        "predicates": [{"kind": "N_CONSECUTIVE_SUCCESSFUL_RUNS", "workflow": "x.yml", "count": 1}],
    }]}))
    runs = [{"id": 1, "status": "completed", "conclusion": "success", "head_sha": merge_sha, "created_at": "2026-09-24T11:00:00Z"}]
    with (
        patch("scripts.remediation.auto_verify_post_fix.completion_requires_convergence", return_value=True),
        patch("scripts.remediation.auto_verify_post_fix.validate_convergence_receipt", return_value={"receipt_sha256": "abc"}),
    ):
        report = verify(tmp_path, spec_path, lambda workflow: runs)
    assert [row["candidate_id"] for row in report["verified"]] == ["candidate-converged"]
    assert report["verified"][0]["checks"][-1] == {
        "kind": "MISSION_CONVERGENCE", "pass": True, "evidence": "receipt_sha256=abc"
    }
    assert (tmp_path / "research/codex/completions/candidate-converged.json").exists()


def test_auto_verifier_blocks_machine_gate_without_required_convergence(tmp_path: Path):
    git(tmp_path, "init")
    git(tmp_path, "config", "user.name", "test")
    git(tmp_path, "config", "user.email", "test@example.com")
    (tmp_path / "marker.txt").write_text("base\n")
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-m", "base")
    merge_sha = git(tmp_path, "rev-parse", "HEAD")
    task = {
        "candidate_id": "candidate-c", "source_type": "RESEARCH_INTAKE", "state": "POST_FIX_OBSERVATION",
        "signature": "ghi", "candidate_sha256": "c", "task_contract_sha256": "t",
        "post_fix_gate": "TEST_GATE", "merge_commit_sha": merge_sha, "pr_number": 9,
    }
    (tmp_path / "LATEST_CODEX_EXECUTION_STATE.json").write_text(json.dumps({"tasks": [task]}))
    specs = {"contract": "CODEX_POST_FIX_VERIFICATION_SPECS_v1", "candidates": [{
        "candidate_id": "candidate-c",
        "predicates": [{"kind": "N_CONSECUTIVE_SUCCESSFUL_RUNS", "workflow": "x.yml", "count": 1}],
    }]}
    spec_path = tmp_path / "specs.json"
    spec_path.write_text(json.dumps(specs))
    runs = [{"id": 1, "status": "completed", "conclusion": "success", "head_sha": merge_sha, "created_at": "2026-09-24T11:00:00Z"}]
    with patch("scripts.remediation.auto_verify_post_fix.completion_requires_convergence", return_value=True), \
         patch("scripts.remediation.auto_verify_post_fix.validate_convergence_receipt", return_value=None):
        report = verify(tmp_path, spec_path, lambda workflow: runs)
    assert report["verified"] == []
    assert report["blocked"][0]["checks"][-1] == {
        "kind": "MISSION_CONVERGENCE",
        "pass": False,
        "evidence": "MISSION_CONVERGENCE_REQUIRED",
    }
    assert not (tmp_path / "research/codex/completions/candidate-c.json").exists()


def test_auto_verifier_surfaces_unconfigured_post_fix_debt(tmp_path: Path):
    tasks = [
        {
            "candidate_id": "configured",
            "state": "POST_FIX_OBSERVATION",
            "post_fix_gate": "ONE_RUN",
        },
        {
            "candidate_id": "semantic-only",
            "state": "POST_FIX_OBSERVATION",
            "post_fix_gate": "TEN_NATURAL_ROWS_PLUS_SEMANTIC_REVIEW",
        },
        {
            "candidate_id": "done",
            "state": "RESOLVED",
            "post_fix_gate": "DONE",
        },
    ]
    (tmp_path / "LATEST_CODEX_EXECUTION_STATE.json").write_text(json.dumps({"tasks": tasks}))
    spec_path = tmp_path / "specs.json"
    spec_path.write_text(json.dumps({
        "contract": "CODEX_POST_FIX_VERIFICATION_SPECS_v1",
        "candidates": [{
            "candidate_id": "configured",
            "predicates": [{"kind": "JSON_PATH_EQUALS", "path": "probe.json", "field": "ok", "value": True}],
        }],
    }))
    (tmp_path / "probe.json").write_text(json.dumps({"ok": False}))
    report = verify(tmp_path, spec_path, lambda workflow: [], write=False)
    assert report["coverage"] == {
        "post_fix_total": 2,
        "machine_spec_configured": 1,
        "machine_spec_unconfigured": 1,
    }
    assert report["unconfigured"] == [{
        "candidate_id": "semantic-only",
        "post_fix_gate": "TEN_NATURAL_ROWS_PLUS_SEMANTIC_REVIEW",
        "reason": "NO_MACHINE_VERIFICATION_SPEC",
    }]
    assert report["blocked"][0]["candidate_id"] == "configured"


def test_natural_scheduled_postfix_rejects_manual_rerun_branch_and_latest_failure(tmp_path: Path):
    git(tmp_path, "init")
    git(tmp_path, "config", "user.name", "test")
    git(tmp_path, "config", "user.email", "test@example.com")
    (tmp_path / "probe.txt").write_text("base")
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-m", "base")
    merge_sha = git(tmp_path, "rev-parse", "HEAD")
    task = {"merge_commit_sha": merge_sha}
    spec = {"kind": "N_NATURAL_SCHEDULED_SUCCESSFUL_RUNS",
            "workflow": "situation-room-daily-static.yml", "count": 1}
    good = {"id": 42, "event": "schedule", "run_attempt": 1,
            "head_branch": "main", "head_sha": merge_sha,
            "status": "completed", "conclusion": "success",
            "created_at": "2026-11-09T08:20:00Z"}

    def assess(rows, selected=spec):
        return evaluate_predicate(tmp_path, task, selected, lambda _workflow: rows)

    assert assess([good])[0] is True
    for delta in (
        {"event": "workflow_dispatch"}, {"event": "workflow_run"}, {"event": None},
        {"run_attempt": 2}, {"run_attempt": True}, {"run_attempt": None},
        {"head_branch": "research"}, {"head_sha": "0" * 40},
        {"status": "queued"}, {"id": None}, {"id": True},
        {"conclusion": "failure"},
    ):
        assert assess([{**good, **delta}])[0] is False, delta
    failed_later = {**good, "id": 43, "conclusion": "failure",
                    "created_at": "2026-11-09T09:20:00Z"}
    assert assess([good, failed_later])[0] is False
    assert assess([good, good], {**spec, "count": 2})[0] is False
    assert assess([good], {**spec, "count": 0})[0] is False


def test_natural_scheduled_postfix_rejects_invalid_evidence_floor(tmp_path: Path):
    git(tmp_path, "init")
    git(tmp_path, "config", "user.name", "test")
    git(tmp_path, "config", "user.email", "test@example.com")
    (tmp_path / "probe.txt").write_text("base")
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-m", "base")
    task = {"merge_commit_sha": git(tmp_path, "rev-parse", "HEAD")}
    spec = {"kind": "N_NATURAL_SCHEDULED_SUCCESSFUL_RUNS",
            "workflow": "x.yml", "count": 1, "after_sha": "0" * 40}
    valid, evidence = evaluate_predicate(tmp_path, task, spec, lambda _workflow: [])
    assert valid is False
    assert "INVALID_EVIDENCE_FLOOR" in evidence


def test_natural_scheduled_rerun_masks_latest_run_never_passes(tmp_path: Path):
    """GitHub lists latest attempt per run id, not each first-attempt outcome."""
    git(tmp_path, "init")
    git(tmp_path, "config", "user.name", "test")
    git(tmp_path, "config", "user.email", "test@example.com")
    (tmp_path / "probe.txt").write_text("base")
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-m", "base")
    sha = git(tmp_path, "rev-parse", "HEAD")
    task = {"merge_commit_sha": sha}
    spec = {"kind": "N_NATURAL_SCHEDULED_SUCCESSFUL_RUNS",
            "workflow": "situation-room-daily-static.yml", "count": 1}
    good = {"id": 42, "event": "schedule", "run_attempt": 1,
            "head_branch": "main", "head_sha": sha, "status": "completed",
            "conclusion": "success", "created_at": "2026-11-08T07:20:00Z"}
    for attempt, conclusion in ((2, "success"), (3, "failure")):
        later = {**good, "id": 43, "run_attempt": attempt,
                 "conclusion": conclusion, "created_at": "2026-11-09T07:20:00Z"}
        allowed, receipt = evaluate_predicate(tmp_path, task, spec, lambda _: [good, later])
        assert allowed is False
        assert f"43#{attempt}" in receipt


def test_natural_scheduled_rerun_between_two_successes_blocks_count_two(tmp_path: Path):
    git(tmp_path, "init")
    git(tmp_path, "config", "user.name", "test")
    git(tmp_path, "config", "user.email", "test@example.com")
    (tmp_path / "probe.txt").write_text("base")
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-m", "base")
    sha = git(tmp_path, "rev-parse", "HEAD")
    task = {"merge_commit_sha": sha}
    spec = {"kind": "N_NATURAL_SCHEDULED_SUCCESSFUL_RUNS",
            "workflow": "situation-room-daily-static.yml", "count": 2}
    first = {"id": 42, "event": "schedule", "run_attempt": 1,
             "head_branch": "main", "head_sha": sha, "status": "completed",
             "conclusion": "success", "created_at": "2026-11-08T07:20:00Z"}
    middle = {**first, "id": 43, "run_attempt": 2,
              "created_at": "2026-11-09T07:20:00Z"}
    latest = {**first, "id": 44, "created_at": "2026-11-10T07:20:00Z"}
    assert evaluate_predicate(tmp_path, task, spec, lambda _: [first, middle, latest])[0] is False
    spec["count"] = 1
    assert evaluate_predicate(tmp_path, task, spec, lambda _: [first, middle, latest])[0] is True


def test_natural_scheduled_old_rerun_outside_sample_and_dispatch_ignored(tmp_path: Path):
    git(tmp_path, "init")
    git(tmp_path, "config", "user.name", "test")
    git(tmp_path, "config", "user.email", "test@example.com")
    (tmp_path / "probe.txt").write_text("base")
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-m", "base")
    sha = git(tmp_path, "rev-parse", "HEAD")
    task = {"merge_commit_sha": sha}
    spec = {"kind": "N_NATURAL_SCHEDULED_SUCCESSFUL_RUNS",
            "workflow": "situation-room-daily-static.yml", "count": 1}
    latest = {"id": 43, "event": "schedule", "run_attempt": 1,
              "head_branch": "main", "head_sha": sha, "status": "completed",
              "conclusion": "success", "created_at": "2026-11-10T07:20:00Z"}
    older = {**latest, "id": 42, "run_attempt": 2,
             "created_at": "2026-11-09T07:20:00Z"}
    dispatch = {**latest, "id": 44, "event": "workflow_dispatch",
                "created_at": "2026-11-11T07:20:00Z"}
    pre_floor = {**latest, "id": 45, "head_sha": "0" * 40,
                 "created_at": "2026-11-12T07:20:00Z"}
    assert evaluate_predicate(tmp_path, task, spec, lambda _: [older, latest, dispatch, pre_floor])[0] is True


# --- #562: natural schedule runs bound to their own dashboard snapshot -------

BOT = "framework-operations-bot"
SNAPSHOT_FIELDS = {
    "consumer_receipt.status": "PASS",
    "source_status.latest_handoff": "PASS",
    "source_status.automation_health": "PASS",
}
SNAPSHOT_SPEC = {
    "kind": "N_NATURAL_SCHEDULED_RUN_SNAPSHOTS",
    "workflow": "operations-dashboard.yml",
    "count": 2,
    "snapshot_path": "LATEST_OPERATIONS_DASHBOARD.json",
    "snapshot_commit_subject": "ops: refresh operations dashboard {run_id}",
    "snapshot_commit_author": BOT,
    "snapshot_fields": SNAPSHOT_FIELDS,
}


def _dashboard(status: str = "PASS", *, handoff: str | None = None) -> dict:
    return {
        "consumer_receipt": {"status": status},
        "source_status": {"latest_handoff": handoff or status, "automation_health": status},
    }


def _snapshot_repo(root: Path) -> str:
    git(root, "init", "-b", "main")
    git(root, "config", "user.name", "test")
    git(root, "config", "user.email", "test@example.com")
    (root / "probe.txt").write_text("base")
    git(root, "add", ".")
    git(root, "commit", "-m", "base")
    return git(root, "rev-parse", "HEAD")


def _publish(root: Path, run_id: int, dashboard: dict | None, *, author: str = BOT, subject: str | None = None) -> str:
    """Commit the way operations-dashboard.yml does: one bot commit per run."""
    if dashboard is None:
        (root / "other.txt").write_text(f"{run_id}\n")
    else:
        # Like the real dashboard, every refresh differs (generated_at_utc).
        (root / "LATEST_OPERATIONS_DASHBOARD.json").write_text(json.dumps({**dashboard, "generated_at_utc": f"run-{run_id}-{author}"}))
    git(root, "add", ".")
    git(root, "-c", f"user.name={author}", "commit", "-m", subject or f"ops: refresh operations dashboard {run_id}")
    return git(root, "rev-parse", "HEAD")


def _run(run_id: int, head_sha: str, created_at: str, **delta) -> dict:
    row = {"id": run_id, "event": "schedule", "run_attempt": 1, "head_branch": "main",
           "head_sha": head_sha, "status": "completed", "conclusion": "success",
           "created_at": created_at}
    row.update(delta)
    return row


def _two_natural_runs(root: Path, *, first: dict | None = None, second: dict | None = None):
    merge_sha = _snapshot_repo(root)
    head_a = git(root, "rev-parse", "HEAD")
    _publish(root, 101, _dashboard() if first is None else first)
    head_b = git(root, "rev-parse", "HEAD")
    _publish(root, 102, _dashboard() if second is None else second)
    runs = [_run(101, head_a, "2026-12-09T18:00:00Z"), _run(102, head_b, "2026-12-10T06:00:00Z")]
    return {"merge_commit_sha": merge_sha}, runs


def _assess(root: Path, task: dict, runs: list[dict], spec: dict | None = None):
    return evaluate_predicate(root, task, spec or SNAPSHOT_SPEC, lambda _workflow: runs)


def test_run_snapshots_pass_when_each_natural_run_has_its_own_passing_snapshot(tmp_path: Path):
    task, runs = _two_natural_runs(tmp_path)
    # A later manual dispatch leaves a FAILING floating LATEST behind.
    _publish(tmp_path, 103, _dashboard("FAIL"))
    runs.append(_run(103, git(tmp_path, "rev-parse", "HEAD~1"), "2026-12-10T09:00:00Z", event="workflow_dispatch"))
    ok, evidence = _assess(tmp_path, task, runs)
    assert ok is True, evidence
    assert "bound=2/2" in evidence and "checks=PASS" in evidence
    assert "102#1@" in evidence and "101#1@" in evidence


def test_floating_latest_cannot_stand_in_for_a_failing_run_snapshot(tmp_path: Path):
    """Reproduces the #562 spec defect: the floating LATEST hides a failing natural run."""
    task, runs = _two_natural_runs(tmp_path, first=_dashboard("FAIL"))
    # A later dispatch refresh makes the floating file PASS again.
    _publish(tmp_path, 103, _dashboard())
    runs.append(_run(103, git(tmp_path, "rev-parse", "HEAD~1"), "2026-12-10T09:00:00Z", event="workflow_dispatch"))
    old_spec = [
        {"kind": "N_CONSECUTIVE_SUCCESSFUL_RUNS", "workflow": "operations-dashboard.yml", "count": 2},
        *({"kind": "JSON_PATH_EQUALS", "path": "LATEST_OPERATIONS_DASHBOARD.json", "field": field, "value": value}
          for field, value in SNAPSHOT_FIELDS.items()),
    ]
    assert all(_assess(tmp_path, task, runs, spec)[0] for spec in old_spec)
    ok, evidence = _assess(tmp_path, task, runs)
    assert ok is False
    assert "101:" in evidence and "consumer_receipt.status='FAIL'" in evidence


def test_run_snapshots_ignore_dispatch_and_reject_a_retry(tmp_path: Path):
    task, runs = _two_natural_runs(tmp_path)
    dispatch_head = git(tmp_path, "rev-parse", "HEAD")
    _publish(tmp_path, 103, _dashboard())
    dispatch = _run(103, dispatch_head, "2026-12-10T09:00:00Z", event="workflow_dispatch")
    # Dispatch is never natural evidence: one natural run plus one dispatch is not two.
    assert _assess(tmp_path, task, [runs[1], dispatch])[0] is False
    assert _assess(tmp_path, task, [runs[1], dispatch], {**SNAPSHOT_SPEC, "count": 1})[0] is True
    # A rerun keeps its slot and is never counted, even when it succeeded.
    retried = {**runs[1], "run_attempt": 2}
    ok, evidence = _assess(tmp_path, task, [runs[0], retried])
    assert ok is False and "102#2:success" in evidence


def test_run_snapshot_must_descend_from_the_run_head(tmp_path: Path):
    task, runs = _two_natural_runs(tmp_path)
    git(tmp_path, "switch", "-q", "-c", "side", "HEAD~1")
    (tmp_path / "side.txt").write_text("side\n")
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-m", "side")
    side_head = git(tmp_path, "rev-parse", "HEAD")
    git(tmp_path, "switch", "-q", "main")
    wrong_head = {**runs[1], "head_sha": side_head}
    ok, evidence = _assess(tmp_path, task, [runs[0], wrong_head])
    assert ok is False and "102:SNAPSHOT_NOT_FROM_RUN_HEAD" in evidence


def test_run_snapshot_missing_unmerged_ambiguous_or_foreign_fails_closed(tmp_path: Path):
    task, runs = _two_natural_runs(tmp_path)
    # Missing: no commit for the run id (a longer id sharing the prefix must not match).
    _publish(tmp_path, 1040, _dashboard())
    late = _run(104, git(tmp_path, "rev-parse", "HEAD"), "2026-12-10T18:00:00Z")
    ok, evidence = _assess(tmp_path, task, [runs[1], late])
    assert ok is False and "104:SNAPSHOT_COMMIT_MISSING" in evidence
    # Ambiguous: two commits claim the same run id.
    _publish(tmp_path, 102, _dashboard())
    ok, evidence = _assess(tmp_path, task, runs)
    assert ok is False and "102:SNAPSHOT_COMMIT_AMBIGUOUS=2" in evidence


def test_run_snapshot_rejects_foreign_author_unwritten_path_and_unmerged_commit(tmp_path: Path):
    merge_sha = _snapshot_repo(tmp_path)
    task = {"merge_commit_sha": merge_sha}
    head = git(tmp_path, "rev-parse", "HEAD")
    _publish(tmp_path, 201, _dashboard(), author="someone-else")
    _publish(tmp_path, 202, None)
    git(tmp_path, "switch", "-q", "-c", "unmerged")
    _publish(tmp_path, 203, _dashboard())
    git(tmp_path, "switch", "-q", "main")
    for run_id, reason in ((201, "SNAPSHOT_AUTHOR=someone-else"), (202, "SNAPSHOT_PATH_NOT_WRITTEN"), (203, "SNAPSHOT_COMMIT_MISSING")):
        ok, evidence = _assess(tmp_path, task, [_run(run_id, head, "2026-12-10T06:00:00Z")], {**SNAPSHOT_SPEC, "count": 1})
        assert ok is False and f"{run_id}:{reason}" in evidence, evidence


def test_run_snapshot_rejects_missing_fields_invalid_spec_and_bad_floor(tmp_path: Path):
    task, runs = _two_natural_runs(tmp_path, second={"consumer_receipt": {"status": "PASS"}})
    ok, evidence = _assess(tmp_path, task, runs)
    assert ok is False and "source_status.latest_handoff=<missing>" in evidence
    for broken in ({"snapshot_fields": {}}, {"snapshot_commit_subject": "ops: refresh"},
                   {"snapshot_commit_author": ""}, {"snapshot_path": ""}):
        ok, evidence = _assess(tmp_path, task, runs, {**SNAPSHOT_SPEC, **broken})
        assert ok is False and "INVALID_SNAPSHOT_SPEC" in evidence, broken
    ok, evidence = _assess(tmp_path, task, runs, {**SNAPSHOT_SPEC, "after_sha": "0" * 40})
    assert ok is False and "INVALID_EVIDENCE_FLOOR" in evidence
    assert _assess(tmp_path, task, runs, {**SNAPSHOT_SPEC, "count": 0})[0] is False


def test_natural_scheduled_receipt_text_is_unchanged_by_the_shared_selection(tmp_path: Path):
    task, runs = _two_natural_runs(tmp_path)
    spec = {"kind": "N_NATURAL_SCHEDULED_SUCCESSFUL_RUNS", "workflow": "operations-dashboard.yml", "count": 2}
    floor = task["merge_commit_sha"]
    assert _assess(tmp_path, task, runs, spec) == (
        True,
        f"operations-dashboard.yml: first_attempt_schedule_only evidence_floor={floor} "
        "successful_runs=2/2 sampled_runs=102#1:success,101#1:success",
    )


def test_pointer_truth_spec_binds_natural_runs_to_their_own_snapshots():
    root = Path(__file__).resolve().parents[2]
    spec = json.loads((root / "research/codex/post_fix_verification_specs_v1.json").read_text())
    entry = next(row for row in spec["candidates"] if row["candidate_id"] == "codex-operational-observability-pointer-truth-v1")
    kinds = [row["kind"] for row in entry["predicates"]]
    assert kinds[0] == "N_NATURAL_SCHEDULED_RUN_SNAPSHOTS"
    bound = entry["predicates"][0]
    assert bound["workflow"] == "operations-dashboard.yml" and bound["count"] == 2
    assert bound["after_sha"] == "59cebf63bf6bdc44f00358346d5c1b4b7f3a64d5"
    assert bound["snapshot_fields"] == SNAPSHOT_FIELDS
    # Every earlier gate is kept unchanged as an extra condition.
    assert entry["predicates"][1:] == [
        {"kind": "N_CONSECUTIVE_SUCCESSFUL_RUNS", "workflow": "operations-dashboard.yml", "count": 2,
         "after_sha": "59cebf63bf6bdc44f00358346d5c1b4b7f3a64d5"},
        *({"kind": "JSON_PATH_EQUALS", "path": "LATEST_OPERATIONS_DASHBOARD.json", "field": field, "value": value}
          for field, value in SNAPSHOT_FIELDS.items()),
    ]

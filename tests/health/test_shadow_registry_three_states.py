"""Shadow Registry Weekly: execution health vs. promotion vs. pointer freshness.

Replays run 47908236151 (attempt 1 failed on a gate-proof race, attempt 2
succeeded) through the real automation-health builder with trimmed read-only
GitHub API fixtures captured 2026-12-08, and checks that the operations
dashboard declares a freshness lane for the reviewed main pointer.

State (a), workflow execution, is attempt-aware and carries no PR/main
promotion semantics. State (c), a stale main pointer, is visible in the
advisory source-coverage observer without changing overall dashboard status.
"""
from __future__ import annotations

import copy
import importlib.util
import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = Path(__file__).with_name("fixtures") / "shadow_registry_weekly_rerun_20261208"
REPO = "Donh91/Investering-Framework-Archive-v1"
WORKFLOW = "shadow-registry-weekly.yml"
RUN_ID = 47908236151


def _load(name: str, rel: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(module)
    return module


runtime = _load("shadow_three_states_health_runtime", "scripts/health/build_automation_health_runtime.py")
dashboard = _load("shadow_three_states_dashboard", "scripts/health/build_operations_dashboard.py")


def _fixture(name: str):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def _as_attempt1_view(runs: dict, attempt1: dict) -> dict:
    """What the ordinary runs list returned before the rerun (attempt 1 current)."""
    out = copy.deepcopy(runs)
    out["workflow_runs"] = [attempt1 if r["id"] == RUN_ID else r for r in out["workflow_runs"]]
    return out


class ShadowRegistryExecutionHealthTests(unittest.TestCase):
    def health_row(self, runs_main: dict, runs_schedule: dict, attempt1: dict | None, now: datetime):
        workflow = _fixture("workflow.json")

        def fake_api(url: str, token: str):
            if url.endswith(f"/repos/{REPO}"):
                return {"default_branch": "main"}
            if "/actions/workflows?per_page=100" in url:
                return {"workflows": [workflow]}
            if "/runs?event=schedule&branch=main" in url:
                return runs_schedule
            if "/runs?branch=main&per_page=20" in url:
                return runs_main
            if url.endswith(f"/actions/runs/{RUN_ID}/attempts/1"):
                if attempt1 is None:
                    raise OSError("no prior attempt")
                return attempt1
            raise AssertionError("unexpected url " + url)

        original = runtime.base.api_json
        runtime.base.api_json = fake_api
        self.addCleanup(setattr, runtime.base, "api_json", original)
        live = runtime.live_workflows(REPO, "offline-fixture", {WORKFLOW})
        row = runtime.workflow_static(ROOT / ".github/workflows" / WORKFLOW)
        row["live"] = live[WORKFLOW]
        status, findings = runtime.classify(row, now)
        return status, findings, row

    def test_before_rerun_latest_attempt_failure_is_red(self):
        attempt1 = _fixture("attempt1.json")
        now = datetime(2026, 12, 8, 5, 17, tzinfo=timezone.utc)
        status, findings, row = self.health_row(
            _as_attempt1_view(_fixture("runs_main.json"), attempt1),
            _as_attempt1_view(_fixture("runs_schedule.json"), attempt1),
            None,
            now,
        )
        self.assertEqual(status, "RED")
        self.assertIn("LATEST_RUN_FAILED", findings)
        self.assertEqual(row["live"]["latest_run"]["run_attempt"], 1)

    def test_after_rerun_health_keys_off_latest_attempt_and_keeps_history(self):
        now = datetime(2026, 12, 8, 16, 30, tzinfo=timezone.utc)
        status, findings, row = self.health_row(
            _fixture("runs_main.json"), _fixture("runs_schedule.json"), _fixture("attempt1.json"), now)
        latest = row["live"]["latest_run"]
        self.assertEqual((latest["run_attempt"], latest["conclusion"]), (2, "success"))
        self.assertNotIn("LATEST_RUN_FAILED", findings)
        self.assertEqual(status, "GREEN", findings)
        # The failed attempt stays in history as exactly one failure.
        self.assertEqual(row["live"]["recent_failure_count"], 1)
        self.assertEqual(row["live"]["recent_conclusions"][:2], ["success", "failure"])

    def test_execution_health_carries_no_promotion_or_pointer_semantics(self):
        now = datetime(2026, 12, 8, 16, 30, tzinfo=timezone.utc)
        _, _, row = self.health_row(
            _fixture("runs_main.json"), _fixture("runs_schedule.json"), _fixture("attempt1.json"), now)
        # Scan values and keys only, never the checkout path (a worktree named
        # "...merged..." must not fail this test).
        scrubbed = json.loads(json.dumps(row).replace(str(ROOT), "<repo>"))
        blob = json.dumps(scrubbed)
        for token in ("merged", "pull_request_state", "CLOSED_UNMERGED", "LATEST.json", "2026-W48"):
            self.assertNotIn(token, blob)


class ShadowRegistryFreshnessLaneTests(unittest.TestCase):
    LANE_PATH = "04_MARKET_LEARNING/shadow_registry/LATEST.json"

    def write_pointer(self, root: Path, generated_at_utc: str, week: str = "2026-W48") -> None:
        target = root / self.LANE_PATH
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps({
            "contract": "SHADOW_WEEKLY_RELEVANCE_SNAPSHOT_v1",
            "authority": "RESEARCH_ONLY_NON_CANONICAL",
            "portfolio_execution": False,
            "week": week,
            "generated_at_utc": generated_at_utc,
        }) + "\n", encoding="utf-8")

    def lane_row(self, root: Path, reference: datetime, automation: dict | None = None) -> dict:
        snap = dashboard.source_coverage_snapshot(root, reference, automation or {})
        self.assertEqual(snap["authority"], "READ_ONLY_ADVISORY_NO_MODEL_OR_RELEASE_AUTHORITY")
        return next(r for r in snap["rows"] if r["lane"] == "shadow_registry_weekly")

    def test_dashboard_declares_shadow_registry_lane(self):
        paths = [lane[3] for lane in dashboard.SOURCE_COVERAGE_LANES]
        self.assertIn(self.LANE_PATH, paths)

    def test_schedule_success_does_not_hide_multi_cycle_stale_pointer(self):
        automation = {"workflows": [{"workflow": WORKFLOW, "live": {
            "latest_scheduled_run": {"event": "schedule", "conclusion": "success", "run_attempt": 2}}}]}
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self.write_pointer(root, "2026-11-23T18:43:42.637499+00:00")
            row = self.lane_row(root, datetime(2026, 12, 8, 17, 0, tzinfo=timezone.utc), automation)
        self.assertEqual(row["last_native_schedule_state"], "LAST_SCHEDULE_SUCCESS_NOT_COVERAGE")
        self.assertEqual(row["source_state"], "DELAYED_SOURCE")
        self.assertEqual(row["reason"], "BEYOND_OBSERVATIONAL_AGE_WINDOW")
        self.assertGreater(row["source_age_hours"], 24 * 14)

    def test_pointer_inside_one_weekly_cycle_is_observed(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self.write_pointer(root, "2026-12-07T20:12:00Z", week="2026-W50")
            row = self.lane_row(root, datetime(2026, 12, 8, 17, 0, tzinfo=timezone.utc))
        self.assertEqual(row["source_state"], "OBSERVED_SOURCE")
        self.assertEqual(row["last_native_schedule_state"], "NATIVE_SCHEDULE_UNVERIFIED")

    def test_missing_pointer_never_looks_green(self):
        with tempfile.TemporaryDirectory() as td:
            row = self.lane_row(Path(td), datetime(2026, 12, 8, 17, 0, tzinfo=timezone.utc))
        self.assertEqual(row["source_state"], "MISSING_OR_DEGRADED")


if __name__ == "__main__":
    unittest.main()

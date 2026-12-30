"""Owner-counterexamples plus identity, boundary and missing-evidence controls."""
import unittest
from datetime import datetime, timezone

from scripts.ops.false_success.historical_truth import UNKNOWN
from scripts.ops.false_success.reconcile import (
    PRODUCER, attempts, at_publication, local_day, outcome, verdict,
)
from scripts.ops.false_success.weekly_audit import capacity, link_native

STAMP = "2026-12-25T23:26:08Z"
CUTOFF = datetime(2026, 12, 27, 3, 0, tzinfo=timezone.utc)
FAIL = dict(id=51864044398, event="schedule", workflow_id=337795860, head_sha="a"*40,
            run_attempt=1, created_at=STAMP, run_started_at=STAMP,
            updated_at="2026-12-25T23:27:54Z", status="completed", conclusion="failure")
GREEN = dict(FAIL, path=PRODUCER, conclusion="success",
             run_started_at="2026-12-27T02:59:00Z", updated_at="2026-12-27T03:01:00Z")


class ReconcileTests(unittest.TestCase):
    def test_dec26_and_later_repair(self):
        later = dict(FAIL, run_attempt=2, conclusion="success", previous=[FAIL],
                     run_started_at="2026-12-27T03:01:00Z", updated_at="2026-12-27T03:02:00Z")
        self.assertEqual(local_day(STAMP), "2026-12-26")
        self.assertEqual(outcome(at_publication(attempts(later), CUTOFF)), "failure")
        self.assertEqual(outcome(at_publication(attempts(dict(later, previous=[])), CUTOFF)), UNKNOWN)
        with self.assertRaises(ValueError):
            attempts(dict(later, previous=[dict(FAIL, head_sha="b"*40)]))

    def test_incomplete_original_never_green(self):
        saved = dict(counts=[2500]*10+[0], workflow_runs=[{}]*1000)
        self.assertEqual(verdict(GREEN, "2026-12-26", CUTOFF, 0, saved), "FALSE_GREEN_INCOMPLETE")
        self.assertEqual(verdict(GREEN, "2026-12-26", CUTOFF, 85, None), "FALSE_GREEN_INCOMPLETE")
        self.assertEqual(verdict(GREEN, "2026-12-26", CUTOFF, 0, None), UNKNOWN)
        self.assertEqual(verdict(None, "2026-12-26", CUTOFF, 85, saved), UNKNOWN)

    def test_use_and_freshness_separate(self):
        saved = dict(counts=[1], workflow_runs=[{}])
        self.assertEqual(verdict(GREEN, "2026-12-25", CUTOFF, 0, saved), "FALSE_GREEN_STALE_OR_EARLY")
        self.assertEqual(verdict(GREEN, "2026-12-26", CUTOFF, 0, saved), "USE_UNKNOWN")
        self.assertEqual(verdict(GREEN, "2026-12-26", CUTOFF, 0, saved, False), "GREEN_WITH_CONFIRMED_NONUSE")

    def test_no_truncated_week_or_merge_substitution(self):
        with self.assertRaises(ValueError):
            capacity([], CUTOFF.date())
        import tempfile
        from pathlib import Path
        import json
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            (folder/"1.json").write_text(json.dumps(dict(pr=1, base="main", merge="old")))
            task = dict(pr=1, merge_on_lineage="new")
            flow = dict(lineage=[task])
            link_native(flow, folder, CUTOFF)
            self.assertNotIn("native", task)
            self.assertEqual(flow["native_pr_evidence"]["merge_matches"], 0)


class RejectedAttempts(unittest.TestCase):
    def test_skip_preserves_earlier_failure_and_duplicate_is_rejected(self):
        from datetime import date, timedelta
        from scripts.ops.false_success.historical_truth import REPO, ZONE
        from scripts.ops.false_success.run_census import collect_runs
        first = datetime(2026, 12, 26, tzinfo=ZONE)
        r = dict(FAIL, repository={"full_name":REPO})
        last = dict(r, run_attempt=2, conclusion="skipped", run_started_at="2026-12-26T00:00:00Z",
                    updated_at="2026-12-26T00:01:00Z")
        week = []
        for i in range(7):
            start = first + timedelta(days=i-6)
            def fetch(path, **kw):
                if "attempts" in path:
                    return r
                return dict(total_count=int(i==6), workflow_runs=[last] if i==6 else [])
            week.append(collect_runs(REPO, start, start+timedelta(days=1), fetch=fetch))
        result = capacity(week, date(2026,12,20))
        self.assertEqual(result["totals"]["failed_attempts"], 1)
        self.assertEqual(result["totals"]["failed_s"], 106)
        week[-1]["attempts"] *= 2
        with self.assertRaises(ValueError):
            capacity(week, date(2026,12,20))


class IncompleteHistory(unittest.TestCase):
    def test_receipt_gap_never_drops_native_evidence_or_claims_a_rate(self):
        import json
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        from scripts.ops.false_success.reconcile import reconcile, summarize
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            (folder/"producer.json").write_text(json.dumps({"row":dict(GREEN, id=1)}))
            (folder/"schedule_1.json").write_text(json.dumps(dict(
                start="2026-12-23T23:00:00Z", end="2026-12-27T23:00:00Z",
                event="schedule", total_count=1, sources=["native"],
                workflow_runs=[dict(FAIL, path="example.yml")])))
            days = [dict(day="2026-12-26", first_receipt_commit=UNKNOWN, receipt_blob=UNKNOWN),
                    dict(day="2026-12-27", first_receipt_commit="a"*40, receipt_blob="b"*40)]
            with patch("subprocess.check_output", return_value="{}") as git:
                daily, runs, exceptions = reconcile(folder, folder, days, [])
            self.assertTrue(all(UNKNOWN not in call.args[0] for call in git.call_args_list))
            self.assertFalse(exceptions)
            self.assertEqual(len(daily), 2)
            self.assertEqual(runs[0]["first"], "failure")
            self.assertEqual(runs[0]["at_publication"], UNKNOWN)
            for day in daily:
                for key in ("reported", "false_100", "missing_floor", "verdict", "observed_pct"):
                    self.assertEqual(day[key], UNKNOWN)
            summary = summarize("a"*40, daily, exceptions)
            self.assertEqual(summary["unknown_receipt_days"], ["2026-12-26","2026-12-27"])
            self.assertEqual(summary["observed_first_starts"], 1)
            self.assertEqual(summary["first_attempt_failed"], 1)
            self.assertEqual(summary["unknown"], 1)
            self.assertEqual(summary["reported"], UNKNOWN)


class ApprovalHolds(unittest.TestCase):
    def test_action_required_has_no_execution_credit_or_failure_charge(self):
        from datetime import date, timedelta
        from scripts.ops.false_success.historical_truth import REPO, ZONE
        from scripts.ops.false_success.run_census import collect_runs
        first = datetime(2026, 12, 20, tzinfo=ZONE)
        held = dict(FAIL, event="pull_request", conclusion="action_required",
                    repository={"full_name":REPO})
        days = []
        for i in range(7):
            start = first + timedelta(days=i)
            def fetch(path, **kw):
                rows = [held] if i == 6 and not kw.get("event") else []
                return dict(total_count=len(rows), workflow_runs=rows)
            days.append(collect_runs(REPO, start, start + timedelta(days=1), fetch=fetch))
        totals = capacity(days, date(2026, 12, 20))["totals"]
        self.assertEqual(totals["action_required_attempts"], 1)
        self.assertEqual(totals["runs"], 1)
        self.assertEqual(totals.get("failed_attempts", 0), 0)
        self.assertEqual(totals.get("elapsed_s", 0), 0)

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

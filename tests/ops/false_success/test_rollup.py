import hashlib
import json
import unittest
from datetime import date

from scripts.ops.false_success.rollup import V2, prior_day, summarize


class RollupTests(unittest.TestCase):
    def test_require_exact_hash_date_and_v2(self):
        day = date(2026, 12, 26)
        data = dict(contract=V2, authority="OPERATIONAL_OBSERVABILITY_ONLY", status="PASS",
                    census_collected_at="2026-12-26T23:59:00Z",
                    generated_at_utc="2026-12-27T00:01:00Z",
                    window=dict(local_date=str(day), timezone="Europe/Copenhagen", closed_window=True,
                                start_utc="2026-12-25T23:00:00Z", end_utc="2026-12-26T23:00:00Z"),
                    workflow_activity={"runs_created": 5020})
        data["receipt_sha256"] = hashlib.sha256(
            json.dumps(data, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        self.assertEqual(prior_day(data, day)["runs_created"], 5020)
        with self.assertRaises(ValueError):
            prior_day(data, date(2026, 12, 25))
        for wrong in ("2001-01-01T00:00:00Z", "2099-01-01T00:00:00Z"):
            changed = dict(data, generated_at_utc=wrong, census_collected_at=wrong)
            del changed["receipt_sha256"]
            changed["receipt_sha256"] = hashlib.sha256(
                json.dumps(changed, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
            with self.assertRaises(ValueError):
                prior_day(changed, day)
        data["workflow_activity"]["runs_created"] = 1000
        with self.assertRaises(ValueError):
            prior_day(data, day)

    def test_no_partial_capacity(self):
        with self.assertRaises(ValueError):
            summarize({}, [{}]*6)
        with self.assertRaises(ValueError):
            summarize({}, [{"coverage":"UNKNOWN"}]*7)


class FailureSignals(unittest.TestCase):
    def test_duplicates_across_days_are_one_revision_and_missing_is_unknown(self):
        from scripts.ops.false_success.rollup import recurring_pr_failures
        m = {"by_workflow_id":{"7":{"runs":2,"latest_pr_failures":2}},
             "by_event":{"pull_request":2},"failed_runs":2,"by_conclusion":{"failure":2},
             "failed_pr_heads":{"7":["a"*40, "b"*40]}}
        tally = recurring_pr_failures([m]*7)
        self.assertEqual(tally["by_distinct_failed_revision"], [("7", 2)])
        self.assertIsNone(tally["currently_blocked_prs"])
        for bad in (None, {"7":["a"*40, "a"*40]}, {"8":["b"*40]}, {"7":[""]}):
            self.assertIsNone(recurring_pr_failures([m]*6+[dict(m, failed_pr_heads=bad)]))

    def test_schedule_only_success_cannot_turn_into_pr_failure_advice(self):
        day = {"coverage":"COMPLETE","outcome_coverage":"COMPLETE","faults":[],
               "runs_created":2,"failed_runs":0,"by_event":{"schedule":2},
               "by_conclusion":{"success":2},"by_workflow_id":{"7":{"runs":2}},
               "failed_pr_heads":{}}
        forged = dict(day, failed_pr_heads={"7":["a"*40, "b"*40]})
        from collections import defaultdict
        week = defaultdict(lambda: defaultdict(int))
        week["research"] = {"nonadmission_affected_candidates_nonexclusive":{}}
        actual = summarize(week, [forged]+[day]*6)
        self.assertEqual(actual["coverage"], "UNKNOWN")
        self.assertNotIn("next_check", actual)

    def test_require_matching_workflow_event_and_latest_outcome_counts(self):
        from scripts.ops.false_success.rollup import recurring_pr_failures
        day = {"by_workflow_id":{"7":{"runs":2, "latest_pr_failures":2}},
               "failed_pr_heads":{"7":["a"*40]}, "failed_runs":2,
               "by_event":{"pull_request":2}, "by_conclusion":{"failure":2}}
        self.assertEqual(recurring_pr_failures([day]*7)["by_distinct_failed_revision"], [("7",1)])
        for change in ({"by_event":{"schedule":2}}, {"failed_runs":1}, {"by_conclusion":{"success":2}},
                       {"failed_pr_heads":{}}, {"failed_runs":True}, {"by_conclusion":{}},
                       {"by_workflow_id":{"7":{"runs":1, "latest_pr_failures":2}}}):
            self.assertIsNone(recurring_pr_failures([day]*6 + [dict(day, **change)]))

    def test_holds_are_reported_separately_and_cannot_explain_failures(self):
        from scripts.ops.false_success.rollup import recurring_pr_failures
        held = {"by_workflow_id":{"7":{"runs":1,"pr_action_required":1}},
                "failed_pr_heads":{}, "failed_runs":1, "by_event":{"pull_request":1},
                "by_conclusion":{"action_required":1}}
        result = recurring_pr_failures([held]*7)
        self.assertEqual(result["by_distinct_failed_revision"], [])
        self.assertEqual(result["action_required_runs_by_workflow"], {"7":7})
        fake = dict(held, by_workflow_id={"7":{"runs":1,"latest_pr_failures":1}},
                    failed_pr_heads={"7":["b"*40]})
        self.assertIsNone(recurring_pr_failures([held]*6 + [fake]))

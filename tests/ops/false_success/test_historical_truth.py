"""Offline adversarial controls for the historical readback."""
import hashlib
import json
import unittest
from collections import defaultdict
from datetime import date

from scripts.ops.false_success import historical_truth as truth


DAY = date(2026, 10, 25)  # 25-hour local day
SHA = "1" * 40


def publication(**changes):
    report = dict(contract="DAILY_MACHINE_THROUGHPUT_RECEIPT_v1",
                  window=dict(closed_window=True, timezone=truth.ZONE.key, local_date=str(DAY),
                              start_utc="2026-10-24T22:00:00Z", end_utc="2026-10-25T23:00:00Z"),
                  generated_at_utc="2026-10-26T01:00:00Z",
                  workflow_activity=dict(runs_started=1000, scheduled_runs=1,
                                         scheduled_failed_runs=0, scheduled_success_rate_pct=100))
    report.update(changes)
    data = json.dumps(report, sort_keys=True, separators=(",", ":")).encode()
    report["receipt_sha256"] = hashlib.sha256(data).hexdigest()
    return [(SHA, "b" * 40, report)]


def run(rid=1, **changes):
    row = dict(id=rid, run_attempt=1, status="completed", conclusion="failure",
               created_at="2026-10-24T22:00:00Z", updated_at="2026-10-25T22:59:59Z",
               event="schedule", html_url=f"https://github.com/{truth.REPO}/actions/runs/{rid}",
               head_sha=SHA)
    row.update(changes)
    return row


def observations(*rows):
    data = defaultdict(lambda: defaultdict(list))
    for i, row in enumerate(rows):
        live = dict(latest_scheduled_run=row, latest_run=row)
        snapshot = dict(repository=truth.REPO, contract="AUTOMATION_PRODUCTION_HEALTH_v2_1",
                        workflow_count=1, workflows=[dict(live=live, workflow="health.yml")])
        truth.witnesses(snapshot, f"{i:040x}", {str(DAY)}, data)
    return data


class HistoricalTruth(unittest.TestCase):
    def test_dst_half_open_and_unknown_start(self):
        rows = list(truth.reconcile(observations(
            run(), run(2, updated_at="2026-10-25T23:00:00Z"),
            run(3, created_at="2026-10-25T23:00:00Z"),
            run(4, conclusion=None, status="pending"), run(5, conclusion="cancelled"))))
        day = truth.compare(DAY, publication(), rows)
        self.assertEqual(day["created_ids"], 4)
        self.assertEqual(day["start_floor"], 1)
        self.assertEqual(day["completed_including_cancelled"], 2)
        self.assertEqual(day["false_perfect"], "PROVEN")
        self.assertEqual(day["actual_success_pct"], "UNKNOWN")
        self.assertEqual(rows[2]["conclusion"], "UNKNOWN")
        with self.assertRaises(ValueError):
            truth.local_day("2026-10-25T00:00:00")

    def test_overlap_retries_and_gaps(self):
        data = observations(run(), run(), run(run_attempt=3, conclusion="success"),
                            run(2, conclusion="success"))
        rows = list(truth.reconcile(data))
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[0]["observations"], 4)
        self.assertEqual(next(truth.attempt_gaps(data))["run_attempt"], 2)
        day = truth.compare(DAY, publication(), rows)
        self.assertEqual(day["missing_floor"], 1)
        self.assertEqual(day["retried_failure_ids"], "1")
        self.assertEqual(day["false_perfect"], "UNKNOWN")
        self.assertEqual(day["failure_floor"], 1)

    def test_conflict_pending_and_wrong_repository(self):
        with self.assertRaises(ValueError):
            observations(run(html_url="https://example.org/runs/1"))
        data = observations(run(), run(conclusion="success"), run(2, event="push"),
                            run(3), run(3, head_sha="a" * 40))
        rows = list(truth.reconcile(data))
        self.assertEqual([r["status"] for r in rows], ["CONFLICT", "CONFLICT"])
        self.assertEqual(truth.compare(DAY, publication(), rows)["start_floor"], 0)

    def test_missing_corrupt_or_later_publication_never_repairs_original(self):
        corrupted = publication()
        corrupted[0][2]["workflow_activity"]["scheduled_runs"] = 0
        early = publication(generated_at_utc="2026-10-25T22:59:59Z")
        rows = list(truth.reconcile(observations(run())))
        for docs in ([], corrupted + publication(), early):
            day = truth.compare(DAY, docs, rows)
            self.assertEqual(day["reported_scheduled"], "UNKNOWN")
            self.assertEqual(day["missing_floor"], "UNKNOWN")
            self.assertEqual(day["false_perfect"], "UNKNOWN")


if __name__ == "__main__":
    unittest.main()

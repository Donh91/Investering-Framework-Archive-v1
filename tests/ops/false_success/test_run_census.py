"""Contract probes for the created-time cohort. No credentials, writes or live traffic."""
import json
import unittest
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from scripts.ops.false_success.run_census import collect_runs, job_metrics, workflow_metrics


START = datetime(2026, 12, 23, 23, tzinfo=timezone.utc)
END = START + timedelta(days=1)


def run(i=1, created=START, outcome="success", attempt=1, event="schedule"):
    return dict(id=i, workflow_id=7, event=event, run_attempt=attempt, status="completed",
                created_at=created.isoformat(), run_started_at=(created + timedelta(seconds=5)).isoformat(),
                updated_at=(created + timedelta(seconds=25)).isoformat(), conclusion=outcome,
                repository={"full_name": "org/repo"}, head_commit={"message": "discard me"})


def page(rows, total=None):
    return dict(total_count=len(rows) if total is None else total, workflow_runs=rows)


class CensusTests(unittest.TestCase):
    def collect(self, *answers, start=START, end=END, max_calls=64, schedule=None):
        self.requests = []
        responses = iter(answers)
        if schedule is None:
            expected = [r for p in answers if isinstance(p, dict) for r in p.get("workflow_runs", [])
                        if isinstance(r, dict) and r.get("event") == "schedule"]
            schedule = [page(expected)]
        verification = iter(schedule)

        def fetch(path, **params):
            self.requests.append((path, params))
            answer = next(verification if params.get("event") == "schedule" else responses)
            if isinstance(answer, Exception):
                raise answer
            return answer

        self.payload = collect_runs("org/repo", start, end, fetch=fetch, max_calls=max_calls)
        self.assertNotIn("discard me", json.dumps(self.payload))
        return workflow_metrics(self.payload, start, end)

    def test_exact_cap_forces_split_and_probe_reuse_is_not_double_counting(self):
        for count in (1000, 1001):
            rows = [run(i+1, START + timedelta(seconds=i * 86)) for i in range(count)]
            # Split at noon UTC relative to start, with an inclusive second-level REST upper bound.
            pivot = next(i for i, row in enumerate(rows)
                         if datetime.fromisoformat(row['created_at']) >= START + timedelta(hours=12))
            pages = [page(rows[:100], 1000)]
            for half in (rows[:pivot], rows[pivot:]):
                pages.extend(page(half[i:i+100], len(half)) for i in range(0, len(half), 100))
            result = self.collect(*pages, schedule=pages)
            self.assertEqual(result["coverage"], "COMPLETE")
            self.assertEqual(result["scheduled_runs"], count)
            self.assertEqual(result["scheduled_success_rate_pct"], 100)
            self.assertEqual(self.requests[1][1]["created"],
                             "2026-12-23T23:00:00Z..2026-12-24T10:59:59Z")
            self.assertEqual(self.requests[7][1]["created"],
                             "2026-12-24T11:00:00Z..2026-12-24T22:59:59Z")
            self.assertEqual(len(self.requests), 2 * len(pages))

    def test_single_second_saturation_stays_unknown(self):
        result = self.collect(page([run(i+1) for i in range(100)], 1000),
                              end=START + timedelta(seconds=1))
        self.assertEqual(result["coverage"], "UNKNOWN")
        self.assertIsNone(result["scheduled_success_rate_pct"])

    def test_saturated_parent_total_2500_is_a_lower_bound_not_an_exact_count(self):
        rows = [run(i+1, START + timedelta(seconds=i * 27), event="push") for i in range(3200)]
        pages = [page(rows[:100], 2500)]
        for half in (rows[:1600], rows[1600:]):
            pages.append(page(half[:100], 1600))
            pages.extend(page(half[i:i+100], 800) for i in range(0, len(half), 100))
        result = self.collect(*pages)
        self.assertEqual(result["coverage"], "COMPLETE")
        self.assertEqual(result["runs_created"], 3200)
        self.payload["segments"][0]["total_count"] = 3201
        self.assertEqual(workflow_metrics(self.payload, START, END)["coverage"], "UNKNOWN")

    def test_duplicate_conflict_short_or_drifting_pages_do_not_certify(self):
        hundred = [run(i+1) for i in range(100)]
        for pages in [
            [page([run(), run()])], [page([run(), run(outcome="failure")])],
            [page([run()], 2)], [page(hundred, 101), page([run()], 101)],
            [page(hundred, 101), page([run(101)], 102)], [page([run()], True)],
            [page([run(), None])], [page([run(id_) for id_ in (0, 1)])],
            [page([run(), run(2, END)])], [page([run(), dict(run(2), created_at="2026-12-24")])],
            [page([run(), dict(run(2), repository={"full_name": "wrong/repo"})])],
            [{"workflow_runs": [run()]}], [{"total_count": 1}], [None],
        ]:
            with self.subTest(case=str(pages)[-40:]):
                result = self.collect(*pages)
                self.assertEqual(result["coverage"], "UNKNOWN")
                self.assertIsNone(result["scheduled_success_rate_pct"])
        self.assertEqual(self.collect(page([run(), run()]))["runs_created"], 1)

    def test_request_budget_and_429_keep_remaining_evidence(self):
        rows = [run(i+1) for i in range(100)]
        for args in [(page(rows, 101),), (page(rows, 101), OSError("429: discard me"))]:
            result = self.collect(*args, max_calls=len(args))
            self.assertEqual(len(self.requests), len(args))
            self.assertEqual(result["runs_created"], 100)
            self.assertIsNone(result["scheduled_success_rate_pct"])

    def test_wide_day_larger_than_64_calls_still_has_a_hard_budget(self):
        requests = []

        def wide(path, *, created, page, per_page, event=None):
            requests.append(created)
            a, b = map(datetime.fromisoformat, created.split(".."))
            total = 0 if event else int((b - a).total_seconds() + 1) // 15
            offset = (page - 1) * per_page
            rows = [run(int(a.timestamp()) + i, a + timedelta(seconds=i*15), event="push")
                    for i in range(offset, min(offset + per_page, total))]
            return {"total_count": min(2500, total), "workflow_runs": rows}

        payload = collect_runs("org/repo", START, END, fetch=wide)
        metrics = workflow_metrics(payload, START, END)
        self.assertEqual(len(requests), 72)
        self.assertEqual(metrics["runs_created"], 5760)
        self.assertEqual(metrics["coverage"], "COMPLETE")

    def test_clock_and_dst(self):
        cph = ZoneInfo("Europe/Copenhagen")
        for month, day, hours in [(3, 29, 23), (10, 25, 25)]:
            start = datetime(2026, month, day, tzinfo=cph)
            end = start + timedelta(days=1)
            created = end.astimezone(timezone.utc) - timedelta(seconds=1)
            result = self.collect(page([run(1, start), run(2, created)]), start=start, end=end)
            self.assertEqual(result["runs_created"], 2)
            self.assertEqual(result["first_starts_in_window_observed"], 1)
            self.assertEqual(result["first_starts_after_window"], 1)
            request = self.requests[0][1]["created"].split("..")
            self.assertEqual(datetime.fromisoformat(request[1]) - datetime.fromisoformat(request[0]),
                             timedelta(hours=hours, seconds=-1))
        with self.assertRaises(ValueError):
            self.collect(start=START.replace(tzinfo=None))

    def test_recovery_does_not_erase_original_or_middle_failure(self):
        for failed in (1, 2):
            result = self.collect(page([run(attempt=3)]),
                                  *(run(attempt=i, outcome="failure" if i == failed else "success")
                                    for i in (1, 2)))
            self.assertEqual(self.requests[2][0], "/repos/org/repo/actions/runs/1/attempts/1")
            self.assertEqual(result["scheduled_success_rate_pct"], 0)
            self.assertEqual(result["scheduled_latest_success_rate_pct"], 100)
            self.assertEqual(result["scheduled_first_success_rate_pct"], 0 if failed == 1 else 100)
            self.assertEqual(result["scheduled_failed_runs"], 1)
            self.assertEqual(result["runs_created"], 1)
            self.assertEqual(result["by_workflow_id"]["7"]["run_start_lag_seconds"], 5)
            self.assertEqual(result["by_workflow_id"]["7"]["elapsed_seconds"], 60)

    def test_unknown_attempt_does_not_become_success(self):
        for answer in (None, run(2), run(attempt=2), run(event="push"), dict(run(), workflow_id=9)):
            result = self.collect(page([run(attempt=2)]), answer)
            self.assertEqual(result["outcome_coverage"], "UNKNOWN")
            self.assertIsNone(result["scheduled_success_rate_pct"])

    def test_middle_attempt_creation_is_not_the_original_run_clock(self):
        middle = dict(run(attempt=2), created_at=(START + timedelta(seconds=9)).isoformat())
        self.assertEqual(self.collect(page([run(attempt=3)]), run(), middle)["outcome_coverage"], "COMPLETE")
        for bad in (dict(middle, head_sha="different"),
                    dict(middle, created_at="2099-01-01T00:00:00Z"),
                    dict(middle, created_at=None),
                    dict(middle, run_started_at=(START+timedelta(seconds=7)).isoformat())):
            result = self.collect(page([run(attempt=3)]), run(), bad)
            self.assertIsNone(result["scheduled_success_rate_pct"])

    def test_incomplete_or_invalid_outcomes(self):
        for update in ({"run_attempt": 0}, {"conclusion": None}, {"conclusion": "unknown"},
                       {"status": "in_progress"}, {"conclusion": []}):
            result = self.collect(page([dict(run(), **update)]))
            self.assertIsNone(result["scheduled_success_rate_pct"])

    def test_legacy_pages_stale_payload_and_missing_slices_never_green(self):
        self.collect(page([run()]))
        for data in ([page([run()])], dict(self.payload, segments=[]), None,
                     dict(self.payload, start=END.isoformat())):
            self.assertIsNone(workflow_metrics(data, START, END)["scheduled_success_rate_pct"])
        self.payload["segments"][0]["workflow_runs"].clear()
        self.assertEqual(workflow_metrics(self.payload, START, END)["coverage"], "UNKNOWN")

    def test_denominator_includes_non_success_and_excludes_other_events(self):
        result = self.collect(page([run(), run(2, outcome="cancelled"), run(3, outcome="timed_out"),
                                    run(4, outcome="failure", event="push")]))
        self.assertEqual(result["failed_runs"], 2)
        self.assertEqual(result["scheduled_failed_runs"], 1)
        self.assertEqual(result["cancelled_runs"], 1)
        self.assertEqual(result["scheduled_success_rate_pct"], 33.333)
        self.assertIsNone(self.collect(page([]))["scheduled_success_rate_pct"])

    def test_schedule_countercheck_catches_omitted_failure_even_with_consistent_page_count(self):
        result = self.collect(page([run()]), schedule=[page([run(), run(2, outcome="failure")])])
        self.assertIn("SCHEDULE_DISAGREES", result["faults"])
        self.assertEqual(result["scheduled_runs"], 2)
        self.assertEqual(result["scheduled_failed_runs"], 1)
        self.assertIsNone(result["scheduled_success_rate_pct"])

    def test_input_binds_repo_and_cannot_replay_older_or_future_success(self):
        self.collect(page([run()]))
        result = workflow_metrics(self.payload, START, END, repo="someone/else")
        self.assertIsNone(result["scheduled_success_rate_pct"])
        for update in ({"run_started_at": None}, {"updated_at": START.isoformat()},
                       {"updated_at": "2099-01-01T00:00:00Z"}):
            result = self.collect(page([dict(run(), **update)]))
            self.assertIsNone(result["scheduled_success_rate_pct"])
        for status in ("cancelled", "skipped"):
            result = self.collect(page([dict(run(outcome=status), run_started_at=None)]))
            self.assertEqual(result["scheduled_success_rate_pct"], 0)

    def test_job_clock_distinguishes_run_lag_and_checks_attempt_identity(self):
        row = dict(run(), head_sha="a"*40, path="example.yml")
        job = dict(id=9, run_id=1, run_attempt=1, head_sha=row["head_sha"],
                   created_at=(START+timedelta(seconds=10)).isoformat(),
                   started_at=(START+timedelta(seconds=12)).isoformat(),
                   completed_at=row["updated_at"], status="completed", conclusion="success")
        sample = dict(run=row, jobs=[job], total_count=1, read_at=END.isoformat(), jobs_sha256="b"*64,
                      jobs_url="https://api.github.com/repos/org/repo/actions/runs/1/attempts/1/jobs?per_page=100")
        result, = job_metrics([sample], repo="org/repo")
        self.assertEqual(result["run_start_lag_seconds"], 5)
        self.assertEqual(result["first_job_start_lag_seconds"], 12)
        self.assertEqual(result["job_creation_to_start_seconds"], 2)
        self.assertEqual(result["job_elapsed_seconds"], 13)
        for invalid in (dict(sample, total_count=2), dict(sample, jobs=[dict(job, run_id=2)]),
                        dict(sample, jobs=[dict(job, started_at=END.isoformat())]),
                        dict(sample, jobs=[dict(job, head_sha="c"*40)]),
                        dict(sample, total_count=2, jobs=[job,job])):
            with self.assertRaises(ValueError):
                job_metrics([invalid], repo="org/repo")


if __name__ == "__main__":
    unittest.main()


class MalformedSegment(unittest.TestCase):
    def test_non_boolean_split_marker_cannot_hide_a_failure(self):
        payload = collect_runs("org/repo", START, END, fetch=lambda *a, **k: page([run(outcome="failure")]))
        for marker in (1, 0, "false", None):
            payload["segments"][0]["split"] = marker
            self.assertEqual(workflow_metrics(payload, START, END)["coverage"], "UNKNOWN")


class RevisionSignals(unittest.TestCase):
    def test_missing_head_and_retry_recovery_do_not_manufacture_blockers(self):
        def measured(item, previous=None):
            def fetch(path, **kw):
                if "attempts" in path:
                    return previous
                return page([] if kw.get("event") else [item])
            return workflow_metrics(collect_runs("org/repo", START, END, fetch=fetch), START, END)
        failed = run(event="pull_request", outcome="failure")
        self.assertIsNone(measured(failed)["failed_pr_heads"])
        failed["head_sha"] = "b"*40
        self.assertEqual(measured(failed)["failed_pr_heads"], {"7":["b"*40]})
        recovered = dict(failed, run_attempt=2, conclusion="success")
        self.assertEqual(measured(recovered, failed)["failed_pr_heads"], {})
        self.assertIsNone(measured(recovered)["failed_pr_heads"])


class CommandStatus(unittest.TestCase):
    def test_population_and_outcome_gaps_preserve_evidence_and_exit_nonzero(self):
        import contextlib
        from io import StringIO
        from unittest.mock import patch
        from scripts.ops.false_success.run_census import main
        argv = ["run_census", "--repo", "org/repo",
                "--start", START.isoformat(), "--end", END.isoformat()]

        def execute(payload, metrics=False):
            out = StringIO()
            args = argv + (["--metrics"] if metrics else [])
            with patch("sys.argv", args), contextlib.redirect_stdout(out), patch(
                "scripts.ops.false_success.run_census.collect_runs", return_value=payload
            ):
                code = main()
            return code, json.loads(out.getvalue())

        for result, status, expected in (("success","completed",0), ("failure","completed",0),
                                          (None,"in_progress",3)):
            row = dict(run(outcome=result), status=status)
            payload = collect_runs("org/repo", START, END, fetch=lambda *a, **k: page([row]))
            self.assertEqual(execute(payload), (expected, payload))
            code, metrics = execute(payload, metrics=True)
            self.assertEqual(code, expected)
            self.assertEqual(metrics["runs_created"], 1)
            if expected:
                self.assertIsNone(metrics["scheduled_success_rate_pct"])
                self.assertEqual(metrics["unresolved_run_ids"], [1])
            payload["scheduled_segments"] = []
            self.assertEqual(execute(payload), (2, payload))

    def test_malformed_json_is_an_input_error(self):
        import contextlib
        from io import StringIO
        from unittest.mock import patch
        from scripts.ops.false_success.run_census import main
        argv = ["run_census", "--input", "bad.json", "--start", START.isoformat(), "--end", END.isoformat()]
        with patch("sys.argv", argv), patch("pathlib.Path.read_text", return_value="{"), \
                contextlib.redirect_stderr(StringIO()), self.assertRaises(SystemExit) as result:
            main()
        self.assertEqual(result.exception.code, 2)

    def test_action_required_does_not_prove_a_failed_pr_job(self):
        item = dict(run(event="pull_request", outcome="action_required"), head_sha="a"*40)
        payload = collect_runs("org/repo", START, END,
                               fetch=lambda *a, **k: page([] if k.get("event") else [item]))
        result = workflow_metrics(payload, START, END)
        self.assertEqual(result["failed_pr_heads"], {})
        self.assertEqual(result["by_workflow_id"]["7"]["pr_action_required"], 1)
        self.assertEqual(result["by_conclusion"]["action_required"], 1)

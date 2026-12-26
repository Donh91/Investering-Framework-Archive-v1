"""R2/R3 production-entry controls; real local output, no provider calls."""
from __future__ import annotations

import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from scripts.oracle import production_runner_v1 as runner
from scripts.oracle import settlement_producer_v1 as sp
from scripts.oracle import custody_receipt_v1 as custody


class ProductionRunnerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.repo = self.root / "checkout"
        self.repo.mkdir()
        self.out = self.root / "oracle-settlement-produced-123-1.json"
        self.now = datetime(2026, 12, 17, 12, tzinfo=timezone.utc)
        self.args = SimpleNamespace(repo_root=str(self.repo), produced=str(self.out),
                                    now_utc="2026-12-17T11:59:59Z", run_id=123, run_attempt=1)
        e = custody.COMPASS_OUTCOMES_RECEIPTS
        self.env = {"CN_ORACLE_RECEIPT_FOLLOWUP": "1", "GITHUB_ACTIONS": "true",
                    "GITHUB_REPOSITORY": e.repository, "GITHUB_WORKFLOW": e.workflow_name,
                    "GITHUB_WORKFLOW_REF": e.repository + "/" + e.workflow_path + "@refs/heads/main",
                    "GITHUB_JOB": e.job_name, "GITHUB_REF": "refs/heads/main",
                    "GITHUB_EVENT_NAME": "schedule", "GITHUB_RUN_ID": "123", "GITHUB_RUN_ATTEMPT": "1",
                    "GITHUB_WORKSPACE": str(self.repo), "RUNNER_TEMP": str(self.root), "GITHUB_SHA": "a" * 40}
        self.comments = [{"fixture": True}]
        self.result = {"created": [], "errors": {}, "statuses": {}}
        for name, patcher in (
                ("snapshot", mock.patch.object(runner.readers, "LocalMainSnapshot")),
                ("census", mock.patch.object(runner.outcomes, "_receipt_documents", return_value=self.comments)),
                ("produce", mock.patch.object(runner.targets, "produce_from_receipts", return_value=self.result)),
                ("clock", mock.patch.object(runner, "_utcnow", return_value=self.now))):
            setattr(self, name, patcher.start())
            self.addCleanup(patcher.stop)

    def call(self):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.dict(os.environ, self.env, clear=True), redirect_stdout(out), redirect_stderr(err):
            result = runner.run(self.args)
        return result, out.getvalue(), err.getvalue()

    def rejected(self):
        self.assertEqual(self.call()[0], 2)
        self.snapshot.assert_not_called()
        self.census.assert_not_called()
        self.produce.assert_not_called()
        self.assertFalse(self.out.exists())

    def test_good_call_real_manifest_and_shared_clock(self):
        status, out, err = self.call()
        self.assertEqual((status, err), (0, ""))
        self.assertEqual(json.loads(out), self.result)
        self.assertEqual(custody.parse_produced(self.out.read_bytes(), run_id=123, run_attempt=1), [])
        self.snapshot.assert_called_once_with(self.repo, "a" * 40, expected=custody.COMPASS_OUTCOMES_RECEIPTS)
        self.census.assert_called_once_with()
        self.produce.assert_called_once()
        positional, kw = self.produce.call_args
        self.assertEqual(positional, (self.repo, self.comments))
        self.assertIsInstance(kw["clock"], sp.AcquisitionClock)
        self.assertEqual(kw["clock"].sample(), self.now)
        self.assertLess(kw["cutoff"], self.now)

    def test_off(self):
        self.env["CN_ORACLE_RECEIPT_FOLLOWUP"] = "0"
        self.rejected()

    def test_missing_switch(self):
        del self.env["CN_ORACLE_RECEIPT_FOLLOWUP"]
        self.rejected()

    def test_wrong_context(self):
        for key in ("GITHUB_ACTIONS", "GITHUB_REPOSITORY", "GITHUB_WORKFLOW", "GITHUB_WORKFLOW_REF",
                    "GITHUB_JOB", "GITHUB_REF", "GITHUB_EVENT_NAME", "GITHUB_RUN_ID", "GITHUB_RUN_ATTEMPT"):
            with self.subTest(key=key):
                value = self.env[key]
                self.env[key] = "wrong"
                self.rejected()
                self.env[key] = value

    def test_attempt_two_even_if_matching_env(self):
        self.args.run_attempt = 2
        self.env["GITHUB_RUN_ATTEMPT"] = "2"
        self.out = self.root / "oracle-settlement-produced-123-2.json"
        self.args.produced = str(self.out)
        self.rejected()

    def test_bool_attempt(self):
        self.args.run_attempt = True
        self.rejected()

    def test_zero_id(self):
        self.args.run_id = 0
        self.env["GITHUB_RUN_ID"] = "0"
        self.rejected()

    def test_workspace_mismatch(self):
        self.env["GITHUB_WORKSPACE"] = str(self.root)
        self.rejected()

    def test_wrong_output_name(self):
        self.args.produced = str(self.root / "arbitrary.json")
        self.rejected()

    def test_relative_output(self):
        self.args.produced = self.out.name
        self.rejected()

    def test_wrong_output_parent(self):
        self.args.produced = str(self.repo / self.out.name)
        self.rejected()

    def test_naive_cutoff(self):
        self.args.now_utc = "2026-12-17T11:59:59"
        self.rejected()

    def test_future_cutoff(self):
        self.args.now_utc = "2026-12-17T12:00:01Z"
        self.rejected()

    def test_stale_manifest_refused_not_overwritten(self):
        self.out.write_bytes(b"old")
        self.assertEqual(self.call()[0], 2)
        self.census.assert_not_called()
        self.produce.assert_not_called()
        self.assertEqual(self.out.read_bytes(), b"old")

    def test_dangling_symlink_refused(self):
        target = self.root / "absent"
        self.out.symlink_to(target)
        self.assertEqual(self.call()[0], 2)
        self.census.assert_not_called()
        self.produce.assert_not_called()
        self.assertFalse(target.exists())

    def test_snapshot_rejection_precedes_census(self):
        self.snapshot.side_effect = custody.CustodyError("ORACLE_CUSTODY_SNAPSHOT_EVENT_DRIFT")
        self.assertEqual(self.call()[0], 2)
        self.census.assert_not_called()
        self.produce.assert_not_called()
        self.assertFalse(self.out.exists())

    def test_census_error_is_not_partial_success(self):
        self.census.side_effect = RuntimeError("private path not for output")
        status, out, err = self.call()
        self.assertEqual((status, out, err), (2, "", "ORACLE_PRODUCER_RECEIPT_CENSUS_FAILED\n"))
        self.produce.assert_not_called()
        self.assertFalse(self.out.exists())

    def test_census_transport_or_page_failure_is_never_misreported(self):
        # Without its own code a page error read as ARGUMENT_INVALID and a network error as WRITE_FAILED.
        from urllib.error import URLError
        for exc in (ValueError("ORACLE_RECEIPT_PAGE_INVALID"), URLError("private host"),
                    TimeoutError("private"), KeyError("private")):
            with self.subTest(exc=type(exc).__name__):
                self.census.side_effect = exc
                status, out, err = self.call()
                self.assertEqual((status, out, err), (2, "", "ORACLE_PRODUCER_RECEIPT_CENSUS_FAILED\n"))
                self.produce.assert_not_called()
                self.assertFalse(self.out.exists())

    def test_partial_error_keeps_valid_manifest(self):
        self.result["errors"] = {"fixture": "FAIL"}
        key = "CN39-" + "a" * 64 + "-BTC-14d"
        self.result["created"] = [key]
        self.assertEqual(self.call()[0], 2)
        self.assertEqual(custody.parse_produced(self.out.read_bytes(), run_id=123, run_attempt=1), [key])

    def test_output_race_does_not_replace_bytes(self):
        def race(*args, **kwargs):
            self.out.write_bytes(b"other writer")
            return self.result
        self.produce.side_effect = race
        self.assertEqual(self.call()[0], 2)
        self.assertEqual(self.out.read_bytes(), b"other writer")

    def test_invalid_result_never_writes(self):
        self.result["created"] = ["not-a-target"]
        self.assertEqual(self.call()[0], 2)
        self.assertFalse(self.out.exists())

    def test_workflow_dispatch_is_existing_allowed_event(self):
        self.env["GITHUB_EVENT_NAME"] = "workflow_dispatch"
        self.assertEqual(self.call()[0], 0)

    def cli(self):
        argv = ["produce", "--repo-root", self.args.repo_root, "--now-utc", self.args.now_utc,
                "--run-id", str(self.args.run_id), "--run-attempt", str(self.args.run_attempt),
                "--produced", self.args.produced]
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.dict(os.environ, self.env, clear=True), redirect_stdout(out), redirect_stderr(err):
            status = sp.main(argv)
        return status, out.getvalue(), err.getvalue()

    def test_existing_cli_connects_reviewed_caller(self):
        self.assertEqual(self.cli()[0], 0)
        self.produce.assert_called_once()
        self.assertTrue(self.out.is_file())

    def test_existing_cli_stays_off(self):
        self.env["CN_ORACLE_RECEIPT_FOLLOWUP"] = "0"
        self.assertEqual(self.cli(), (2, "", "ORACLE_PRODUCER_PRODUCTION_SOURCE_NOT_WIRED\n"))
        self.census.assert_not_called()
        self.produce.assert_not_called()

    def test_existing_cli_wrong_job_is_refused_before_census(self):
        self.env["GITHUB_JOB"] = "other"
        self.assertEqual(self.cli(), (2, "", "ORACLE_PRODUCER_ARGUMENT_INVALID\n"))
        self.census.assert_not_called()
        self.produce.assert_not_called()


if __name__ == "__main__":
    unittest.main()

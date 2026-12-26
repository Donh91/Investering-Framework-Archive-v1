import io
import json
import sys
import tempfile
import unittest
import zipfile
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from backtest_engine import cli


class EngineeringEvidenceTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.package = self.root / "fixture.zip"
        with zipfile.ZipFile(self.package, "w") as archive:
            archive.writestr("payload.txt", b"fixture")
        # Use the historical signature register only to identify the ten native checks.
        register = (Path(__file__).resolve().parents[2]
                    / "04_MARKET_LEARNING/backtests/framework_backtest_readiness_build_v1"
                    / "engineering/2026-07-27__W30-replay-signatures.json")
        self.checks = [
            {"check_id": key, "status": "PASS", "rows": spec["rows"]}
            for key, spec in json.loads(register.read_bytes())["signatures"].items()
        ]

    def invoke(self, replay, continuation=None):
        args = ["backtest-engine", "run-engineering-gates", str(self.root), str(self.package)]
        if continuation:
            args.extend(["--continuation-package", str(continuation)])
        output = io.StringIO()
        with patch.object(sys, "argv", args), redirect_stdout(output):
            with patch("backtest_engine.readiness.replay_w30", return_value=replay):
                code = cli.main()
        report = json.loads(output.getvalue())
        self.assertEqual(report["readiness_gate_G20"], "NO")
        self.assertIs(report["economic_backtest_executed"], False)
        return code, report

    def test_invalid_replay_evidence(self):
        checks = self.checks
        for label, replay in {
            "absent": {"status": "PASS"},
            "empty": {"status": "PASS", "checks": []},
            "missing": {"status": "PASS", "checks": checks[1:]},
            "extra": {"status": "PASS", "checks": checks + checks[:1]},
            "duplicate": {"status": "PASS", "checks": checks[:-1] + checks[:1]},
            "foreign": {"status": "PASS", "checks": checks[:-1] + [{"check_id": "other", "status": "PASS"}]},
            "failed check": {"status": "PASS", "checks": checks[:-1] + [dict(checks[-1], status="FAIL")]},
            "partial pass": {"status": "PASS", "checks": checks[:-1] + [dict(checks[-1], status="PASS_PARTIAL")]},
            "failed replay": {"status": "FAIL", "checks": checks},
        }.items():
            with self.subTest(label=label):
                code, report = self.invoke(replay)
                gates = {row["gate"]: row["status"] for row in report["gates"]}
                self.assertEqual(gates["E09_W30_GOLDEN_REPLAY"], "FAIL")
                self.assertEqual(code, 1)

    def test_replay_requires_native_row_counts(self):
        for check in self.checks:
            rows = check["rows"]
            for bad in (None, 0, -1, True, float(rows), str(rows), rows - 1, rows + 1):
                with self.subTest(check=check["check_id"], bad=bad):
                    altered = dict(check, rows=bad)
                    if bad is None:
                        del altered["rows"]
                    checks = [altered if item is check else item for item in self.checks]
                    code, report = self.invoke({"status": "PASS", "checks": checks})
                    gates = {row["gate"]: row["status"] for row in report["gates"]}
                    self.assertEqual(gates["E09_W30_GOLDEN_REPLAY"], "FAIL")
                    self.assertEqual(code, 1)

    def test_complete_replay_cannot_substitute_for_continuation(self):
        replay = {"status": "PASS", "checks": self.checks}
        for continuation in (None, self.root / "absent.zip", self.package):
            with self.subTest(continuation=continuation):
                code, report = self.invoke(replay, continuation)
                gates = {row["gate"]: row["status"] for row in report["gates"]}
                self.assertEqual(gates["E09_W30_GOLDEN_REPLAY"], "PASS")
                self.assertEqual(gates["E10_CONTINUATION_RESUME"], "NOT_PROVEN")
                self.assertEqual(report["engineering_status"], "FAIL")
                self.assertEqual(code, 1)

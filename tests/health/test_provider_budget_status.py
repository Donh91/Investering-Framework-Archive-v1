from __future__ import annotations

import unittest
import contextlib
import copy
import hashlib
import io
import json
from unittest import mock
from datetime import datetime, timezone

from scripts.health import provider_budget_status as status
from scripts.health.provider_budget_status import build, cfgi_status


class ProviderBudgetStatusTests(unittest.TestCase):
    def test_cfgi_pass_preserves_provider_reported_credits(self) -> None:
        receipt = {
            "status": "PASS",
            "retrieved_at_utc": "2026-09-08T19:25:38Z",
            "billing": {"credits_used": 30, "credits_remaining": 500, "expected_credits": 30},
        }
        row = cfgi_status(receipt)
        self.assertEqual(row["status"], "PASS")
        self.assertEqual(row["credits_remaining"], 500)
        self.assertEqual(row["current_standard_call_expected_credits"], 30)

    def test_cfgi_low_and_exhausted_are_degraded(self) -> None:
        low = build(
            {"status": "PASS", "billing": {"credits_remaining": 10, "expected_credits": 30}},
            "gh-1",
            now=datetime(2026, 9, 8, tzinfo=timezone.utc),
        )
        self.assertEqual(low["status"], "DEGRADED")
        self.assertEqual(low["providers"]["CFGI"]["status"], "LOW_INSUFFICIENT_FOR_NEXT_STANDARD_CALL")
        exhausted = build(
            {"status": "PASS", "billing": {"credits_remaining": 0, "expected_credits": 30}},
            "gh-2",
            now=datetime(2026, 9, 8, tzinfo=timezone.utc),
        )
        self.assertEqual(exhausted["status"], "DEGRADED")
        self.assertEqual(exhausted["providers"]["CFGI"]["status"], "EXHAUSTED")

    def test_absent_credit_header_is_unknown_not_zero(self) -> None:
        packet = build(
            {"status": "PASS", "billing": {"credits_remaining": None, "expected_credits": 30}},
            "gh-3",
            now=datetime(2026, 9, 8, tzinfo=timezone.utc),
        )
        self.assertEqual(packet["status"], "UNKNOWN")
        self.assertEqual(packet["providers"]["CFGI"]["status"], "UNKNOWN_CREDIT_HEADER_ABSENT")
        self.assertIsNone(packet["providers"]["CFGI"]["credits_remaining"])
        self.assertFalse(packet["authority"]["portfolio_execution"])

    def test_bad_numeric_and_nonpass_cannot_claim_current_pass_or_exhausted(self):
        for receipt_status, rem, used, expected in [
            ("FAIL", 500, 30, 30), ("DEGRADED", 500, 30, 30),
            ("PASS", -1, 30, 30), ("PASS", 31.7, 30, 30),
            ("PASS", "500", 30, 30), ("PASS", True, 30, 30),
            ("PASS", 500, -1, 30), ("PASS", 500, 30, 0),
            ("PASS", 500, 30, 30.5), ("PASS", 500, 30, None),
        ]:
            with self.subTest(receipt_status=receipt_status, remaining=rem, used=used, expected=expected):
                row = cfgi_status({"status": receipt_status, "billing": {
                    "credits_remaining": rem, "credits_used": used, "expected_credits": expected}})
                self.assertEqual(row["status"], "UNKNOWN_CREDIT_HEADER_ABSENT")
                self.assertIsNone(row["credits_remaining"])

    def test_degraded_receipt_observed_headers_are_not_credit_gate(self):
        receipt = self.v3_receipt()
        receipt["status"] = "DEGRADED"
        row = cfgi_status(receipt)
        self.assertEqual(row["status"], "UNKNOWN_CREDIT_HEADER_ABSENT")
        self.assertIsNone(row["credits_remaining"])
        self.assertEqual(row["observed_degraded_headers"]["credits_remaining"], 45271)
        self.assertEqual(row["observed_degraded_headers"]["semantics"],
                         "REPORTED_HEADERS_FROM_DEGRADED_OWNER_NOT_GATE_PASS")

    @staticmethod
    def v3_receipt():
        return {"contract": "CFGI_OWNER_RECEIPT_v3", "status": "PASS",
                "retrieved_at_utc": "2026-12-24T12:22:19Z",
                "billing": {"credits_remaining": 45271, "credits_used": 30, "expected_credits": 30,
                    "attempt_count": 2, "provider_credit_header_observations": [
                    {"attempt": 1, "credits_used_header": 30, "credits_remaining_header": 45301},
                    {"attempt": 2, "credits_used_header": 30, "credits_remaining_header": 45271}]}}

    def test_v3_headers_positive_and_none_are_literal(self):
        receipt = self.v3_receipt()
        row = cfgi_status(receipt)
        self.assertEqual(row["status"], "PASS")
        self.assertEqual(row["credits_remaining"], 45271)
        billing = receipt["billing"]
        billing["credits_remaining"] = None
        billing["provider_credit_header_observations"][-1]["credits_remaining_header"] = None
        self.assertEqual(cfgi_status(receipt)["status"], "UNKNOWN_CREDIT_HEADER_ABSENT")

    def test_v3_missing_or_malformed_observations_fail_closed(self):
        def mutate(key, val):
            r = self.v3_receipt()
            r["billing"][key] = val
            return r
        r = self.v3_receipt()
        del r["billing"]["provider_credit_header_observations"]
        cases = [r, mutate("attempt_count", True), mutate("attempt_count", 1),
                 mutate("attempt_count", 4), mutate("credits_remaining", 999999),
                 mutate("credits_used", True), mutate("credits_remaining", 45271.0),
                 mutate("provider_credit_header_observations", None),
                 mutate("provider_credit_header_observations", {})]
        for field, val in (("attempt", 1), ("attempt", 2.0), ("credits_remaining_header", "45271"),
                           ("credits_remaining_header", -1), ("credits_remaining_header", True),
                           ("credits_used_header", 29), ("credits_used_header", 30.0),
                           ("unexpected", "x")):
            r = self.v3_receipt()
            r["billing"]["provider_credit_header_observations"][1][field] = val
            cases.append(r)
        r = self.v3_receipt()
        r["billing"]["provider_credit_header_observations"].reverse()
        cases.append(r)
        r = self.v3_receipt()
        del r["billing"]["credits_used"]
        cases.append(r)
        for i, malformed in enumerate(cases):
            with self.subTest(case=i):
                for receipt_status in ("PASS", "DEGRADED"):
                    malformed["status"] = receipt_status
                    row = cfgi_status(malformed)
                    self.assertEqual(row["status"], "UNKNOWN_CREDIT_HEADER_ABSENT")
                    self.assertEqual(row["reason"], "CFGI_OWNER_HEADER_OBSERVATIONS_UNVERIFIED")
                    self.assertIsNone(row["credits_remaining"])
                    self.assertNotIn("observed_degraded_headers", row)

    def test_native_receipt_cli_rejects_legacy_unknown_and_duplicate_json(self):
        argv = ["provider_budget_status.py", "--cfgi-receipt", "receipt.json",
                "--source-run-id", "gh-51653131398", "--no-write"]
        buf = io.StringIO()
        with mock.patch("sys.argv", argv), mock.patch.object(status.Path,"read_text",
                return_value=json.dumps(self.v3_receipt())), contextlib.redirect_stdout(buf):
            status.main()
        self.assertEqual(json.loads(buf.getvalue())["status"], "PASS")
        for raw in ('{"status":"PASS","billing":{"credits_remaining":99,"expected_credits":30}}',
                '{"contract":"unknown","status":"PASS","billing":{"credits_remaining":99,"expected_credits":30}}',
                '{"contract":"CFGI_OWNER_RECEIPT_v3","status":"PASS","status":"FAIL"}',
                '{"contract":"CFGI_OWNER_RECEIPT_v3","billing":{"credits_remaining":NaN}}'):
            with self.subTest(raw=raw), mock.patch("sys.argv", argv), mock.patch.object(
                    status.Path, "read_text", return_value=raw):
                with self.assertRaises(ValueError):
                    status.main()

    @staticmethod
    def capture():
        plan = {"contract": "DAILY_LIVE_ANCHOR_EXECUTION_PLAN_v2", "run_id": "gh-51653131398-1",
                "trigger": "schedule", "planned_at_utc": "2026-12-24T19:31:28Z",
                "intent_basis": "WORKFLOW_TRIGGER_AND_SLOW_MACRO_DECISION_ONLY",
                "expected_owner_statuses": {"cfgi_sentiment": "PASS"},
                "frozen_before_owner_execution": True, "outcome_independent": True}
        plan["plan_sha256"] = hashlib.sha256(status.canon(plan)).hexdigest()
        return {"contract": "DAILY_LIVE_ANCHOR_INDEX_v3", "run_id": "gh-51653131398-1",
                "trigger": "schedule", "captured_at_utc": "2026-12-24T19:32:34Z",
                "execution_plan": plan, "owners": [{"owner_id": "cfgi_sentiment",
                    "owner_class": "DAILY_CONTEXT", "status": "FAIL", "collector_exit_code": 1,
                    "file_count": 0, "total_bytes": 0, "files": []}]}

    def from_capture(self, c, run="gh-51653131398-1"):
        raw = status.canon(c)
        return status.build_failed_capture(raw, run, hashlib.sha256(raw).hexdigest(),
            now=datetime(2026, 12, 24, 19, 34, 35, tzinfo=timezone.utc))

    def test_failed_attempt_is_new_unknown_not_synthetic_receipt(self):
        packet = self.from_capture(self.capture())
        self.assertEqual(packet["status"], "UNKNOWN")
        self.assertEqual(packet["providers"]["CFGI"]["owner_receipt_status"], "MISSING")
        for field in ("credits_used", "credits_remaining", "retrieved_at_utc"):
            self.assertIsNone(packet["providers"]["CFGI"][field])
        att = packet["failed_attempt"]
        self.assertEqual(att["contract"], "CFGI_OWNER_ATTEMPT_NONPASS_v1")
        self.assertEqual(att["provider_response"], "UNPROVEN")
        self.assertEqual(att["cause"], "UNKNOWN")
        self.assertNotIn("raw_response_sha256", att)
        self.assertEqual(att["source_run_id"], "gh-51653131398-1")
        self.assertEqual(packet["status_sha256"], hashlib.sha256(status.canon({
            k: v for k, v in packet.items() if k != "status_sha256"})).hexdigest())
        self.assertFalse(packet["authority"]["provider_retry_authority"])
        self.assertFalse(packet["exact_monthly_spend_available"])

    def test_failed_attempt_rejects_bad_owner_and_source(self):
        for change in ({"collector_exit_code": 78}, {"collector_exit_code": True},
                       {"collector_exit_code": 0}, {"status": "PASS"},
                       {"file_count": 1}, {"files": ["receipt.json"]},
                       {"total_bytes": False}, {"owner_class": "CORE"}):
            with self.subTest(change=change):
                c = self.capture()
                c["owners"][0].update(change)
                with self.assertRaises(ValueError):
                    self.from_capture(c)
        c = self.capture()
        c["owners"].append(copy.deepcopy(c["owners"][0]))
        with self.assertRaises(ValueError):
            self.from_capture(c)
        with self.assertRaises(ValueError):
            self.from_capture(self.capture(), "gh-51653131398-2")
        c = self.capture()
        c["execution_plan"]["frozen_before_owner_execution"] = False
        with self.assertRaises(ValueError):
            self.from_capture(c)
        c = self.capture()
        c["captured_at_utc"] = "2026-12-24T20:00:00Z"
        with self.assertRaises(ValueError):
            self.from_capture(c)
        raw = status.canon(self.capture())
        with self.assertRaises(ValueError):
            status.build_failed_capture(raw, "gh-51653131398-1", "f"*64)

    def test_cli_fails_closed_and_distinct_no_write_entrypoint(self):
        raw = status.canon(self.capture())
        args = ["provider_budget_status.py", "--cfgi-failed-capture", "source.json",
                "--capture-sha256", hashlib.sha256(raw).hexdigest(),
                "--source-run-id", "gh-51653131398-1", "--no-write"]
        buf = io.StringIO()
        with mock.patch("sys.argv", args), mock.patch.object(status.Path,"read_bytes",return_value=raw), \
                mock.patch.object(status.Path, "write_bytes") as writer, contextlib.redirect_stdout(buf), \
                mock.patch.object(status, "datetime", wraps=datetime) as clock:
            clock.now.return_value = datetime(2026, 12, 24, 19, 34, 35, tzinfo=timezone.utc)
            status.main()
            writer.assert_not_called()
        p = json.loads(buf.getvalue())
        self.assertEqual(p["status"], "UNKNOWN")
        self.assertEqual(p["failed_attempt"]["timeframe"], "4h")
        with mock.patch("sys.argv", [x for x in args if x != "--no-write"] + ["--cfgi-receipt", "x"]), \
                contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit):
                status.main()


if __name__ == "__main__":
    unittest.main()

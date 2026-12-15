"""Weekly calibration budget reconciliation: returned usage must agree with the reservation and the provider count.

Chief counter-review on #2492 (766ab79a): a valid model output with missing or malformed provider usage was priced at
USD 0 and published as PASS/READY. Here every live weekly response is reconciled against the facts the gateway already
holds, kept separately in the receipt: the reservation proof, the provider-counted input, the usage exactly as returned
and the response id. Anything that does not reconcile keeps the reserved exposure, is never PASS, USD 0 or READY, and
triggers no second model call. The budget scripts account an unreconciled receipt at its held exposure, never lower.
Offline: the model listing, the count endpoint and the POST are replaced in-process; any real network call fails.
"""
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
TESTS = Path(__file__).resolve().parent


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


sol = _load("weekly_sol_route_harness_for_usage_v1", TESTS / "test_weekly_sol_route_v1.py")
g = sol.g
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))
lane = _load("check_api_lane_budget_usage_v1", ROOT / "scripts/api_agent/check_api_lane_budget.py")
monthly = _load("check_monthly_cost_guard_usage_v1", ROOT / "scripts/api_agent/check_monthly_cost_guard.py")
evidence_io = importlib.import_module("lib.evidence_io")

MODEL = "gpt-6.2-sol"
COUNTED = 5000


def _weekly_ready() -> dict:
    section = {"status": "READY", "summary": "ok", "evidence_keys": ["daily_director_rows"]}
    return {"status": "READY", "summary": "weekly", "evidence_for": [], "evidence_against": [], "uncertainties": [],
            "hypotheses": [], "forecast_candidates": [], "scorecard": dict(section), "operational_translation": dict(section)}


def _response(usage=..., rid="resp-1") -> dict:
    value = {"output_text": json.dumps(_weekly_ready())}
    if rid is not ...:
        value["id"] = rid
    if usage is not ...:
        value["usage"] = usage
    return value


def _ok_usage(i=COUNTED, o=3000, **extra) -> dict:
    return {"input_tokens": i, "output_tokens": o, **extra}


def _has_ready(value) -> bool:
    if isinstance(value, dict):
        return value.get("status") == "READY" or any(_has_ready(v) for v in value.values())
    if isinstance(value, list):
        return any(_has_ready(v) for v in value)
    return False


class WeeklyUsageReconciliationTests(unittest.TestCase):
    _files = sol.GatewayMainTests._files
    _main = sol.GatewayMainTests._main
    _reserve = sol.GatewayMainTests._reserve

    def setUp(self):
        no_network = mock.patch.object(g.urllib.request, "urlopen", side_effect=AssertionError("no network in tests"))
        no_network.start()
        self.addCleanup(no_network.stop)

    def _live(self, response, counted=COUNTED):
        """One reserved live weekly run whose single POST returns `response`. Returns receipt, output, posts, exit."""
        posts = []

        def fake_post(api_key, payload, timeout_seconds=180):
            posts.append(payload)
            return json.loads(json.dumps(response))

        with tempfile.TemporaryDirectory() as raw, sol._env(OPENAI_API_KEY="mock-key"), \
                mock.patch.object(g, "fetch_available_models", return_value=[MODEL]), \
                mock.patch.object(g, "count_input_tokens", return_value=counted), \
                mock.patch.object(g, "call_api", side_effect=fake_post):
            tmp = Path(raw)
            argv = self._files(tmp, sol._context())
            extra, reservation_path = self._reserve(argv)
            reservation = json.loads(reservation_path.read_text())
            exit_reason = None
            try:
                self._main([*argv, *extra])
            except SystemExit as exc:
                exit_reason = str(exc)
            receipt = json.loads((tmp / "out/receipt.json").read_text())
            output = json.loads((tmp / "out/output.json").read_text())
        return receipt, output, posts, exit_reason, reservation

    def _assert_held(self, response, reason, counted=COUNTED):
        receipt, output, posts, exit_reason, reservation = self._live(response, counted)
        reserved = reservation["reserved_usd"]
        self.assertGreater(reserved, 0)
        self.assertEqual(len(posts), 1, "exactly one model call; an unreconciled response is never retried")
        self.assertNotEqual(receipt["status"], "PASS")
        self.assertEqual(receipt["status"], "BLOCKED_USAGE_UNRECONCILED")
        self.assertEqual(exit_reason, "USAGE_UNRECONCILED", "non-zero exit, so the workflow records api_status failure")
        self.assertGreaterEqual(receipt["estimated_cost_usd"], reserved, "unreconciled usage keeps the reserved exposure")
        self.assertFalse(_has_ready(output), "no READY section is published from an unreconciled call")
        recon = receipt["usage_reconciliation"]
        self.assertEqual(recon["result"], "UNRECONCILED")
        self.assertIn(reason, recon["reasons"])
        self.assertEqual(recon["held_exposure_usd"], receipt["estimated_cost_usd"])
        # The four facts stay separate: reservation proof, provider count, returned usage, response id.
        self.assertEqual(receipt["reservation_check"]["reserved_usd"], reserved)
        self.assertEqual(receipt["token_count"]["input_tokens"], counted)
        self.assertEqual(receipt["provider_usage"], [{"response_id": response.get("id"), "usage": response.get("usage")}])
        # Budget accounting never prices it below the held exposure.
        for module in (lane, monthly):
            cost, _, error = module.effective_cost(receipt)
            self.assertIsNone(error)
            self.assertGreaterEqual(cost, reserved)
        package = {"contract": "MASTER_MONDAY_MACHINE_PACKAGE_v1", "api_status": "failure", "api_receipt": receipt}
        self.assertGreaterEqual(lane.effective_cost(evidence_io.budget_receipt(package))[0], reserved)
        return receipt

    # Negative cases: valid model output, unusable usage.
    def test_missing_usage(self):
        self._assert_held(_response(), "USAGE_MISSING")

    def test_usage_not_an_object(self):
        self._assert_held(_response(usage=[1000, 50]), "USAGE_MISSING")

    def test_boolean_usage(self):
        self._assert_held(_response(usage=_ok_usage(i=True)), "USAGE_INPUT_TOKENS_INVALID")
        self._assert_held(_response(usage=_ok_usage(o=False)), "USAGE_OUTPUT_TOKENS_INVALID")

    def test_text_usage(self):
        self._assert_held(_response(usage=_ok_usage(i=str(COUNTED))), "USAGE_INPUT_TOKENS_INVALID")
        self._assert_held(_response(usage=_ok_usage(o="3000")), "USAGE_OUTPUT_TOKENS_INVALID")

    def test_fractional_usage(self):
        self._assert_held(_response(usage=_ok_usage(i=4999.5)), "USAGE_INPUT_TOKENS_INVALID")
        self._assert_held(_response(usage=_ok_usage(o=1.5)), "USAGE_OUTPUT_TOKENS_INVALID")

    def test_zero_input(self):
        self._assert_held(_response(usage=_ok_usage(i=0)), "USAGE_INPUT_TOKENS_ZERO")

    def test_negative_usage(self):
        self._assert_held(_response(usage=_ok_usage(o=-1)), "USAGE_OUTPUT_TOKENS_INVALID")

    def test_billed_input_above_the_counted_input(self):
        receipt = self._assert_held(_response(usage=_ok_usage(i=COUNTED + 1)), "USAGE_INPUT_ABOVE_COUNTED")
        # The valid but larger usage is still accounted at its full price if that exceeds the reservation.
        self.assertGreaterEqual(receipt["estimated_cost_usd"], g.estimate_cost(MODEL, COUNTED + 1, 3000))

    def test_output_above_max_output_tokens(self):
        receipt = self._assert_held(_response(usage=_ok_usage(o=8001)), "USAGE_OUTPUT_ABOVE_MAX_OUTPUT_TOKENS")
        self.assertGreaterEqual(receipt["estimated_cost_usd"], g.estimate_cost(MODEL, COUNTED, 8001))

    def test_invalid_cached_tokens(self):
        self._assert_held(_response(usage=_ok_usage(input_tokens_details={"cached_tokens": COUNTED + 1})),
                          "USAGE_CACHED_TOKENS_INVALID")
        self._assert_held(_response(usage=_ok_usage(input_tokens_details={"cached_tokens": True})),
                          "USAGE_CACHED_TOKENS_INVALID")

    def test_missing_response_id(self):
        self._assert_held(_response(usage=_ok_usage(), rid=...), "RESPONSE_ID_MISSING")
        self._assert_held(_response(usage=_ok_usage(), rid=""), "RESPONSE_ID_MISSING")

    # Positive controls.
    def test_correct_usage_passes_at_actual_cost(self):
        receipt, output, posts, exit_reason, _ = self._live(_response(usage=_ok_usage()))
        self.assertIsNone(exit_reason)
        self.assertEqual(len(posts), 1)
        self.assertEqual(receipt["status"], "PASS")
        self.assertEqual((receipt["input_tokens"], receipt["output_tokens"]), (COUNTED, 3000))
        self.assertEqual(receipt["estimated_cost_usd"], g.estimate_cost(MODEL, COUNTED, 3000))
        self.assertEqual(receipt["usage_reconciliation"]["result"], "RECONCILED")
        self.assertEqual(receipt["response_id"], "resp-1")
        self.assertTrue(_has_ready(output))
        self.assertEqual(lane.effective_cost(receipt), (receipt["estimated_cost_usd"], False, None))
        self.assertEqual(monthly.effective_cost(receipt), (receipt["estimated_cost_usd"], False, None))

    def test_cached_tokens_reconcile(self):
        usage = _ok_usage(input_tokens_details={"cached_tokens": 4000}, output_tokens_details={"reasoning_tokens": 2000})
        receipt, _, _, exit_reason, _ = self._live(_response(usage=usage))
        self.assertIsNone(exit_reason)
        self.assertEqual(receipt["status"], "PASS")
        self.assertEqual(receipt["usage_reconciliation"]["cached_input_tokens"], 4000)
        # Cache is never assumed to lower the accounted cost.
        self.assertEqual(receipt["estimated_cost_usd"], g.estimate_cost(MODEL, COUNTED, 3000))

    def test_usage_exactly_at_the_counted_bound_passes(self):
        receipt, _, posts, exit_reason, reservation = self._live(_response(usage=_ok_usage(i=COUNTED, o=8000)))
        self.assertIsNone(exit_reason)
        self.assertEqual((receipt["status"], len(posts)), ("PASS", 1))
        self.assertEqual(receipt["estimated_cost_usd"], receipt["token_count"]["upper_usd"])
        self.assertLessEqual(receipt["estimated_cost_usd"], reservation["reserved_usd"])

    def test_count_above_three_dollars_means_zero_inference(self):
        posts = []
        with tempfile.TemporaryDirectory() as raw, sol._env(OPENAI_API_KEY="mock-key"), \
                mock.patch.object(g, "fetch_available_models", return_value=[MODEL]), \
                mock.patch.object(g, "count_input_tokens", return_value=400_000), \
                mock.patch.object(g, "call_api", side_effect=lambda *a, **k: posts.append(a) or _response(usage=_ok_usage())):
            tmp = Path(raw)
            argv = self._files(tmp, sol._context())
            extra, _ = self._reserve(argv)
            with self.assertRaisesRegex(SystemExit, "TOKEN_COUNT_UPPER_ABOVE_CAP"):
                self._main([*argv, *extra])
            receipt = json.loads((tmp / "out/receipt.json").read_text())
        self.assertEqual(posts, [])
        self.assertEqual((receipt["attempt_count"], receipt["estimated_cost_usd"]), (0, 0.0))
        self.assertNotIn("usage_reconciliation", receipt)

    # Transport failure after the POST was sent: usage is unknown, so the reserved exposure is held.
    def _post_raises(self, error):
        posts = []

        def fake_post(api_key, payload, timeout_seconds=180):
            posts.append(payload)
            raise error

        with tempfile.TemporaryDirectory() as raw, sol._env(OPENAI_API_KEY="mock-key"), \
                mock.patch.object(g, "fetch_available_models", return_value=[MODEL]), \
                mock.patch.object(g, "count_input_tokens", return_value=COUNTED), \
                mock.patch.object(g, "call_api", side_effect=fake_post):
            tmp = Path(raw)
            argv = self._files(tmp, sol._context())
            extra, reservation_path = self._reserve(argv)
            reserved = json.loads(reservation_path.read_text())["reserved_usd"]
            raised = None
            try:
                self._main([*argv, *extra])
            except BaseException as exc:  # noqa: BLE001 - the test inspects what the gateway left behind
                raised = exc
            receipt = json.loads((tmp / "out/receipt.json").read_text()) if (tmp / "out/receipt.json").exists() else None
            output = json.loads((tmp / "out/output.json").read_text()) if (tmp / "out/output.json").exists() else None
        return receipt, output, posts, raised, reserved

    def _assert_transport_held(self, receipt, output, posts, reserved, reason):
        self.assertEqual(len(posts), 1, "no retry after a transport failure")
        self.assertEqual(receipt["attempt_count"], 1, "the sent POST counts as an attempt")
        self.assertIsNotNone(receipt, "a receipt must exist even when the POST never returned")
        self.assertEqual(receipt["status"], "BLOCKED_USAGE_UNRECONCILED")
        self.assertGreaterEqual(receipt["estimated_cost_usd"], reserved)
        self.assertIn(reason, receipt["usage_reconciliation"]["reasons"])
        self.assertEqual(receipt["reservation_check"]["result"], "VERIFIED")
        self.assertEqual(receipt["token_count"]["input_tokens"], COUNTED)
        self.assertFalse(_has_ready(output))
        for module in (lane, monthly):
            cost, _, error = module.effective_cost(receipt)
            self.assertIsNone(error)
            self.assertGreaterEqual(cost, reserved)

    def test_transport_error_after_post_holds_the_reservation(self):
        for error in (RuntimeError("openai_http_500:upstream"), TimeoutError("read timed out"), OSError("reset")):
            receipt, output, posts, raised, reserved = self._post_raises(error)
            self.assertIsInstance(raised, SystemExit)
            self.assertEqual(str(raised), "USAGE_UNRECONCILED")
            self._assert_transport_held(receipt, output, posts, reserved, "POST_TRANSPORT_FAILED")
            self.assertIn(type(error).__name__, receipt["usage_reconciliation"]["transport_error"])

    def test_process_killed_mid_post_leaves_a_write_ahead_receipt(self):
        receipt, output, posts, raised, reserved = self._post_raises(KeyboardInterrupt())
        self.assertIsInstance(raised, KeyboardInterrupt)  # not swallowed
        self._assert_transport_held(receipt, output, posts, reserved, "POST_IN_FLIGHT_NO_RESPONSE")

    # Budget scripts: the held exposure cannot be talked down.
    def test_budget_rejects_an_unreconciled_receipt_without_held_exposure(self):
        base = {"contract": "API_AGENT_RECEIPT_v3", "task": "WEEKLY_CALIBRATION_SHADOW", "model": MODEL,
                "input_tokens": None, "output_tokens": None, "estimated_cost_usd": 0.0}
        for recon in ({"result": "UNRECONCILED"}, {"result": "UNRECONCILED", "held_exposure_usd": 0.5},
                      {"result": "UNRECONCILED", "held_exposure_usd": True}, {"result": "MAYBE"}, "UNRECONCILED"):
            for module in (lane, monthly):
                cost, _, error = module.effective_cost({**base, "usage_reconciliation": recon})
                self.assertIsNone(cost, recon)
                self.assertIsNotNone(error, recon)

    def test_receipts_without_the_marker_keep_their_existing_pricing(self):
        receipt = {"contract": "API_AGENT_RECEIPT_v3", "task": "ADVERSARIAL", "model": MODEL,
                   "input_tokens": 1000, "output_tokens": 50, "estimated_cost_usd": 0.0}
        for module in (lane, monthly):
            self.assertEqual(module.effective_cost(receipt), (g.estimate_cost(MODEL, 1000, 50), True, None))


if __name__ == "__main__":
    unittest.main()

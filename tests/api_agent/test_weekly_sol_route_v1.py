"""Owner decision 2026-12-15: weekly analyses on GPT-6.2 Sol High, auto-upgrade to newer priced Sol, USD 15 MM lane.

Covers the model route (newest listed AND priced Sol at or above the floor), the compact weekly wire, the
no-network quote the budget step reserves, and the pre-POST block at the unchanged USD 3 single-request cap.
Offline: the OpenAI calls are replaced in-process; no key, no network.
"""
from __future__ import annotations

import contextlib
import hashlib
import importlib.util
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
GATEWAY = ROOT / "scripts/api_agent/api_gateway.py"
REGISTRY = ROOT / "research/api_agent/API_TASK_REGISTRY_v1.json"
POLICY = ROOT / "research/api_agent/API_INTELLIGENCE_POLICY_v2.json"
WORKFLOW = ROOT / ".github/workflows/weekly-api-calibration-shadow.yml"
ROUTE = {"family": "sol", "floor": "gpt-6.2-sol", "auto_upgrade": "NEWEST_AVAILABLE_PRICED"}
TASK = "WEEKLY_CALIBRATION_SHADOW"
PREFIX = "research/api_agent/outputs/weekly/"
DIGEST = hashlib.sha256(b"provenance").hexdigest()


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


g = _load("api_gateway_weekly_sol_route_v1", GATEWAY)
wire = _load("weekly_wire_compact_v1_test", GATEWAY.with_name("weekly_wire_compact_v1.py"))


def _canon_sha(value) -> str:
    return hashlib.sha256((json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode()).hexdigest()


def _task(**override):
    cfg = {"model": "gpt-6.2-sol", "reasoning_effort": "high", "max_output_tokens": 8000, "max_attempts": 1,
           "allowed_write_prefix": PREFIX, "model_route": dict(ROUTE), "wire_contract": "WEEKLY_WIRE_COMPACT_v1"}
    cfg.update(override)
    return cfg


def _registry(tmp: Path, **override) -> Path:
    path = tmp / "registry.json"
    path.write_text(json.dumps({"contract": "API_TASK_REGISTRY_v1", "status": "ACTIVE_SHADOW_ONLY",
                                "monthly_hard_stop_usd": 40, "single_run_hard_stop_usd": 3,
                                "authority": {"portfolio_action": False}, "tasks": {TASK: _task(**override)}}))
    return path


def _context(filler_chars: int = 0) -> dict:
    rows = [{"day": f"2026-12-0{i}", "close": 100.123456789 + i, "sha256": DIGEST,
             "source": {"path": "research/api_agent/outputs/daily", "lane": "daily", "n": i}} for i in range(1, 7)]
    context = {"daily_director_count": 6, "daily": rows, "freeze_sha256": DIGEST, "note": "keep me"}
    if filler_chars:
        context["long_notes"] = "lorem ipsum " * (filler_chars // 12)
    return context


class RouteTests(unittest.TestCase):
    def test_version_order_is_numeric_and_family_bound(self):
        ids = ["gpt-6.10-sol", "gpt-7.1-sol", "gpt-6.4-sol", "gpt-6.2-sol", "gpt-6.1-sol", "gpt-6.3-terra",
               "gpt-6.3-sol-2026-12-01", "gpt-6.3-astra", "gpt-7-sol", None, 7]
        self.assertEqual(g.route_candidates(ROUTE, ids),
                         ["gpt-6.2-sol", "gpt-6.4-sol", "gpt-6.10-sol", "gpt-7-sol", "gpt-7.1-sol"])

    def test_resolves_newest_listed_and_priced_and_reports_newer_unpriced(self):
        prices = {**g.PRICES_PER_MILLION, "gpt-6.3-sol": {"input": 2.0, "output": 10.0}}
        with mock.patch.object(g, "PRICES_PER_MILLION", prices):
            model, evidence = g.resolve_model_route(_task(), ["gpt-6.2-sol", "gpt-6.3-sol", "gpt-6.4-sol", "gpt-6.5-terra"])
        self.assertEqual(model, "gpt-6.3-sol")
        self.assertEqual(evidence["state"], "NEWEST_AVAILABLE_PRICED")
        self.assertEqual(evidence["newer_unpriced"], ["gpt-6.4-sol"])
        self.assertEqual(evidence["available_family"], ["gpt-6.2-sol", "gpt-6.3-sol", "gpt-6.4-sol"])

    def test_listed_but_unpriced_newer_model_is_never_called(self):
        model, evidence = g.resolve_model_route(_task(), ["gpt-6.2-sol", "gpt-9-sol"])
        self.assertEqual(model, "gpt-6.2-sol")
        self.assertEqual(evidence["newer_unpriced"], ["gpt-9-sol"])

    def test_unread_or_missing_listing_stays_on_floor(self):
        self.assertEqual(g.resolve_model_route(_task(), None)[1]["state"], "AVAILABILITY_UNREAD_FLOOR")
        model, evidence = g.resolve_model_route(_task(), ["gpt-6.1-sol"])
        self.assertEqual((model, evidence["state"]), ("gpt-6.2-sol", "FLOOR_NOT_LISTED"))

    def test_task_without_route_is_unchanged(self):
        self.assertEqual(g.resolve_model_route({"model": "gpt-6.1-terra"}, ["gpt-9-sol"]), ("gpt-6.1-terra", None))

    def test_invalid_routes_fail_closed(self):
        bad = [
            _task(model_route={**ROUTE, "extra": 1}),
            _task(model_route={**ROUTE, "family": "astra", "floor": "gpt-6.2-astra"}, model="gpt-6.2-astra"),
            _task(model_route={**ROUTE, "auto_upgrade": "ANY"}),
            _task(model="gpt-6.1-sol"),
            _task(model_route={**ROUTE, "floor": "gpt-9-sol"}, model="gpt-9-sol"),
            _task(model_route={**ROUTE, "floor": "gpt-6.1-terra"}, model="gpt-6.1-terra"),
            _task(model_route="sol"),
        ]
        for cfg in bad:
            with self.subTest(cfg=cfg["model_route"]), self.assertRaisesRegex(ValueError, "MODEL_ROUTE_INVALID"):
                g.resolve_model_route(cfg, ["gpt-6.2-sol"])

    def test_upgraded_models_keep_the_v62_wire_and_conservative_pricing(self):
        for model, expected in (("gpt-6.3-sol", True), ("gpt-7-sol", True), ("gpt-6.2-astra", True),
                                ("gpt-6.1-sol", False), ("gpt-6.2-terra", False), ("gpt-6-sol", False)):
            self.assertIs(g.uses_v62_wire(model), expected, model)
        prices = {**g.PRICES_PER_MILLION, "gpt-6.3-sol": {"input": 2.0, "output": 10.0}}
        with mock.patch.object(g, "PRICES_PER_MILLION", prices):
            request = g.build_request(TASK, _task(model="gpt-6.3-sol"), "p", {"a": 1})
            self.assertEqual(request["input"][0]["role"], "developer")
            self.assertEqual(request["reasoning"], {"effort": "high"})
            self.assertEqual(g.estimate_cost("gpt-6.3-sol", 300_000, 8000),
                             round((300_000 * 2.0 * 2.5 * 2 + 8000 * 10.0 * 1.5) / 1_000_000, 8))

    def test_pre_post_bound_counts_a_retry_attempt(self):
        payload = {"x": "y" * 3100}
        one = g.request_upper_usd("gpt-6.2-sol", payload, _task(max_attempts=1))
        two = g.request_upper_usd("gpt-6.2-sol", payload, _task(max_attempts=2))
        tokens = g.estimate_input_tokens(payload)
        self.assertEqual(one, g.estimate_cost("gpt-6.2-sol", tokens, 8000))
        self.assertEqual(two, g.estimate_cost("gpt-6.2-sol", 2 * tokens, 8000 + g.retry_output_token_limit(_task())))


class WireTests(unittest.TestCase):
    def test_wire_is_lossless_except_offloaded_provenance_and_float_rounding(self):
        context = _context()
        compact, manifest = wire.compact(context)
        # Every lane key survives; only a top-level digest (provenance, not a lane) is moved to the manifest.
        self.assertEqual(set(compact), set(context) - {"freeze_sha256"} | {"wire"})
        self.assertEqual(compact["wire"]["full_context_sha256"], _canon_sha(context))
        self.assertEqual(manifest["full_context_sha256"], _canon_sha(context))
        body = {k: v for k, v in compact.items() if k != "wire"}
        self.assertNotIn(DIGEST, json.dumps(body))
        self.assertNotIn("research/api_agent/outputs/daily", json.dumps(body))
        expected = wire.offload(context, [])
        self.assertEqual(wire.decode_tree(body), expected)
        self.assertEqual(expected["daily"][0]["close"], 101.123)
        self.assertEqual(expected["note"], "keep me")
        pointers = {row["pointer"] for row in manifest["offloaded"]}
        self.assertIn("/freeze_sha256", pointers)
        self.assertIn("/daily/0/source/path", pointers)
        table = compact["daily"]
        self.assertEqual(table["encoding"], "COLUMNS_v1")
        self.assertEqual(table["constant"], {"source.lane": "daily"})
        self.assertEqual(table["columns"], ["close", "day", "source.n"])
        self.assertIs(compact["wire"]["tables"], True)

    def test_tables_are_exact_or_not_used(self):
        self.assertEqual(wire.encode_rows([{"a": 1}, {"a": 1}]), [{"a": 1}, {"a": 1}])
        dotted = [{"a.b": i} for i in range(5)]
        self.assertEqual(wire.encode_rows(dotted), dotted)
        marker = [{"a": wire.ABSENT}] + [{"a": i} for i in range(4)]
        self.assertEqual(wire.encode_rows(marker), marker)
        ragged = [{"a": {"x": 1}}, {"a": 2}, {"b": None}, {"a": {}}, {"a": {"x": {"y": [1]}}}]
        encoded = wire.encode_rows(ragged)
        self.assertEqual(encoded["encoding"], "COLUMNS_v1")
        self.assertEqual(wire.decode_rows(encoded), ragged)

    def test_source_data_that_looks_like_a_table_is_sent_unencoded(self):
        lookalike = {"lane": {"encoding": "COLUMNS_v1", "constant": {}, "columns": [], "rows": []},
                     "rows": [{"a": i} for i in range(5)]}
        compact, _ = wire.compact(lookalike)
        self.assertIs(compact["wire"]["tables"], False)
        self.assertEqual({k: v for k, v in compact.items() if k != "wire"}, lookalike)


@contextlib.contextmanager
def _env(**values):
    keep = {k: os.environ.get(k) for k in ("OPENAI_API_KEY", "GITHUB_WORKFLOW", "GITHUB_RUN_ATTEMPT", *values)}
    for key in keep:
        os.environ.pop(key, None)
    os.environ.update(values)
    try:
        yield
    finally:
        for key, value in keep.items():
            os.environ.pop(key, None)
            if value is not None:
                os.environ[key] = value


class GatewayMainTests(unittest.TestCase):
    def _files(self, tmp: Path, context: dict, **override):
        (tmp / "context.json").write_text(json.dumps(context))
        (tmp / "prompt.txt").write_text("weekly prompt")
        return ["--task", TASK, "--registry", str(_registry(tmp, **override)), "--prompt-file", str(tmp / "prompt.txt"),
                "--context-file", str(tmp / "context.json"), "--output-dir", str(tmp / "out"),
                "--intended-write-prefix", PREFIX]

    def _main(self, argv):
        with mock.patch.object(sys, "argv", ["api_gateway.py", *argv]), contextlib.redirect_stdout(io.StringIO()):
            g.main()

    def test_quote_only_needs_no_key_and_bounds_every_priced_route_candidate(self):
        with tempfile.TemporaryDirectory() as raw:
            tmp = Path(raw)
            env = {k: v for k, v in os.environ.items() if k != "OPENAI_API_KEY"}
            run = subprocess.run([sys.executable, str(GATEWAY), *self._files(tmp, _context()), "--quote-only"],
                                 capture_output=True, text=True, env=env, cwd=raw)
            self.assertEqual(run.returncode, 0, run.stderr)
            quote = json.loads((tmp / "out/quote.json").read_text())
            self.assertEqual(sorted(quote["per_model_upper_usd"]), g.route_candidates(ROUTE, g.PRICES_PER_MILLION))
            self.assertEqual(quote["upper_usd"], max(quote["per_model_upper_usd"].values()))
            self.assertAlmostEqual(float(run.stdout.strip()), quote["upper_usd"], places=7)
            self.assertEqual(quote["context_hash"], _canon_sha(_context()))
            self.assertFalse((tmp / "out/receipt.json").exists())

    def test_quote_only_fails_closed_above_the_single_request_cap(self):
        with tempfile.TemporaryDirectory() as raw:
            tmp = Path(raw)
            run = subprocess.run([sys.executable, str(GATEWAY), *self._files(tmp, _context(1_000_000)), "--quote-only"],
                                 capture_output=True, text=True, cwd=raw)
            self.assertNotEqual(run.returncode, 0)
            self.assertIn("PRE_POST_COST_BOUND_EXCEEDED", run.stderr)
            self.assertGreater(float(run.stdout.strip()), 3.0)

    def test_live_run_above_the_cap_is_blocked_before_any_post(self):
        with tempfile.TemporaryDirectory() as raw, _env(OPENAI_API_KEY="placeholder-not-a-key"):
            tmp = Path(raw)
            argv = self._files(tmp, _context(1_000_000))
            with mock.patch.object(g, "fetch_available_models", return_value=["gpt-6.2-sol"]), \
                    mock.patch.object(g, "call_api", side_effect=AssertionError("POST must not happen")) as post, \
                    self.assertRaisesRegex(SystemExit, "PRE_POST_COST_BOUND_EXCEEDED"):
                self._main(argv)
            post.assert_not_called()
            receipt = json.loads((tmp / "out/receipt.json").read_text())
            self.assertEqual(receipt["status"], "BLOCKED_PRE_POST_COST_BOUND")
            self.assertEqual((receipt["input_tokens"], receipt["output_tokens"], receipt["estimated_cost_usd"]), (0, 0, 0.0))
            self.assertEqual(receipt["attempt_count"], 0)
            self.assertGreater(receipt["pre_post_upper_usd"], 3.0)
            self.assertIn("PRE_POST_COST_BOUND_EXCEEDED", json.loads((tmp / "out/output.json").read_text())["uncertainties"])

    def test_live_run_calls_the_resolved_model_and_binds_full_context(self):
        sent = []

        def fake_post(api_key, payload, timeout_seconds=180):
            sent.append((payload, timeout_seconds))
            return {"id": "resp-1", "usage": {"input_tokens": 1000, "output_tokens": 50}, "output_text": "{}"}

        prices = {**g.PRICES_PER_MILLION, "gpt-6.3-sol": {"input": 2.0, "output": 10.0}}
        context = _context()
        with tempfile.TemporaryDirectory() as raw, _env(OPENAI_API_KEY="placeholder-not-a-key"), \
                mock.patch.object(g, "PRICES_PER_MILLION", prices), \
                mock.patch.object(g, "fetch_available_models", return_value=["gpt-6.2-sol", "gpt-6.3-sol", "gpt-6.4-sol"]), \
                mock.patch.object(g, "call_api", side_effect=fake_post):
            tmp = Path(raw)
            self._main(self._files(tmp, context, request_timeout_seconds=480))
            receipt = json.loads((tmp / "out/receipt.json").read_text())
            manifest_bytes = (tmp / "out/wire_manifest.json").read_bytes()
            expected_cost = g.estimate_cost("gpt-6.3-sol", 1000, 50)
        self.assertEqual(len(sent), 1)
        payload, timeout = sent[0]
        self.assertEqual((payload["model"], timeout), ("gpt-6.3-sol", 480))
        envelope = json.loads(payload["input"][1]["content"][0]["text"])
        self.assertEqual(envelope["context_data"]["wire"]["contract"], "WEEKLY_WIRE_COMPACT_v1")
        self.assertNotIn(DIGEST, json.dumps({k: v for k, v in envelope["context_data"].items() if k != "wire"}))
        self.assertEqual(receipt["model"], "gpt-6.3-sol")
        self.assertEqual(receipt["model_route"]["resolved"], "gpt-6.3-sol")
        self.assertEqual(receipt["model_route"]["newer_unpriced"], ["gpt-6.4-sol"])
        self.assertEqual(receipt["context_hash"], _canon_sha(context))
        self.assertEqual(receipt["wire_context_hash"], _canon_sha(envelope["context_data"]))
        self.assertEqual(receipt["wire_manifest_sha256"], hashlib.sha256(manifest_bytes).hexdigest())
        self.assertEqual(receipt["estimated_cost_usd"], expected_cost)
        self.assertEqual(receipt["status"], "API_OUTPUT_INVALID")

    def test_dry_run_reads_no_model_list_and_stays_on_floor(self):
        with tempfile.TemporaryDirectory() as raw, _env(OPENAI_API_KEY="placeholder-not-a-key"), \
                mock.patch.object(g, "fetch_available_models", side_effect=AssertionError("no network in dry run")):
            tmp = Path(raw)
            self._main([*self._files(tmp, _context()), "--dry-run"])
            receipt = json.loads((tmp / "out/receipt.json").read_text())
        self.assertEqual(receipt["model"], "gpt-6.2-sol")
        self.assertEqual(receipt["model_route"]["state"], "AVAILABILITY_UNREAD_FLOOR")

    def test_background_gate_checks_the_resolved_model(self):
        prices = {**g.PRICES_PER_MILLION, "gpt-6.3-sol": {"input": 2.0, "output": 10.0}}
        context = {**_context(), "private_data_included": False, "public_source_only": True, "authority": "ADVISORY_READ_ONLY"}
        with tempfile.TemporaryDirectory() as raw, _env(OPENAI_API_KEY="placeholder-not-a-key"), \
                mock.patch.object(g, "PRICES_PER_MILLION", prices), \
                mock.patch.object(g, "fetch_available_models", return_value=["gpt-6.2-sol", "gpt-6.3-sol"]), \
                mock.patch.object(g, "call_api", side_effect=AssertionError("no POST")):
            argv = self._files(Path(raw), context, reasoning_effort="max", recoverable_background=True,
                               public_background_storage_authorized=True)
            with self.assertRaisesRegex(SystemExit, "BACKGROUND_PUBLIC_SOURCE_OR_OWNER_GATE_FAILED"):
                self._main(argv)


class OwnerDecisionWiringTests(unittest.TestCase):
    def test_weekly_tasks_run_sol_62_high_with_the_auto_upgrade_route(self):
        tasks = json.loads(REGISTRY.read_text())["tasks"]
        for name in ("WEEKLY_CALIBRATION_SHADOW", "WEEKLY_ADVERSARIAL_REVIEW", "MASTER_MONDAY_PREP_SHADOW"):
            with self.subTest(name):
                self.assertEqual((tasks[name]["model"], tasks[name]["reasoning_effort"]), ("gpt-6.2-sol", "high"))
                self.assertEqual(tasks[name]["model_route"], ROUTE)
                self.assertEqual(g.validate_route(tasks[name]), ROUTE)
        weekly = tasks[TASK]
        self.assertEqual((weekly["max_output_tokens"], weekly["max_attempts"]), (8000, 1))
        self.assertEqual(weekly["wire_contract"], "WEEKLY_WIRE_COMPACT_v1")
        self.assertEqual(weekly["request_timeout_seconds"], 480)

    def test_mm_lane_is_15_and_global_caps_are_unchanged(self):
        policy = json.loads(POLICY.read_text())
        registry = json.loads(REGISTRY.read_text())
        self.assertEqual(policy["lane_caps_usd"][TASK], 15.0)
        self.assertEqual((registry["monthly_hard_stop_usd"], registry["single_run_hard_stop_usd"]), (40, 3))

    def test_budget_step_quotes_the_same_request_the_api_step_sends(self):
        text = WORKFLOW.read_text()
        quote_step = text.split("      - name: Quote the exact weekly request and read the lane cap", 1)[1].split("      - name:", 1)[0]
        budget = text.split("      - name: Enforce weekly calibration lane and global budgets", 1)[1].split("      - name:", 1)[0]
        api = text.split("      - name: Run Sol calibration", 1)[1].split("      - name:", 1)[0]
        quote = re.search(r"api_gateway\.py (.*?) --quote-only", " ".join(quote_step.split())).group(1)
        call = re.search(r"api_gateway\.py (.*)", " ".join(api.split())).group(1)
        strip_out = lambda s: re.sub(r"--output-dir \S+", "", s).split()
        self.assertEqual(strip_out(quote), strip_out(call))
        self.assertIn("API_INTELLIGENCE_POLICY_v2.json", quote_step)
        # Assign first, then write the output: a failing quote fails the step (bash -e), skipping budget and API.
        self.assertIn('request_upper_usd="$(python scripts/api_agent/api_gateway.py', quote_step)
        self.assertIn("REQUEST_UPPER_USD: ${{ steps.quote.outputs.request_upper_usd }}", budget)
        self.assertIn("POLICY_LANE_CAP_USD: ${{ steps.quote.outputs.lane_cap_usd }}", budget)
        self.assertNotIn("lane_cap_usd=2.50", budget)
        self.assertIn('--reserve-usd "$REQUEST_UPPER_USD"', budget)
        self.assertIn('--new-request-upper-usd "$REQUEST_UPPER_USD"', budget)
        order = [text.index(n) for n in ("name: Quote the exact weekly request", "name: Enforce weekly calibration lane",
                                         "name: Run Sol calibration")]
        self.assertEqual(order, sorted(order))

    def test_quote_step_reads_the_policy_lane_cap(self):
        text = WORKFLOW.read_text()
        line = next(l for l in text.splitlines() if l.strip().startswith('lane_cap_usd="$(python -c'))
        command = line.strip()[len('lane_cap_usd="$('):-2]
        self.assertTrue(command.startswith("python -c "))
        code = command[len("python -c "):].strip('"')
        out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, check=True).stdout
        self.assertEqual(out.strip(), "15.0")


if __name__ == "__main__":
    unittest.main()

"""Owner decision 2026-12-15: weekly analyses on GPT-6.2 Sol High, auto-upgrade to newer priced Sol, USD 15 MM lane.

Covers the model route (newest listed AND priced Sol at or above the floor), the lossless compact weekly wire
(negative controls on the serialized request), the reservation the budget step reserves and the live call must
match (zero POST on a missing or different binding), the exact provider input-token count of the finished request
for the chosen model (owner option A, weekly calibration only: no inference when the count fails, the request
changes or the counted upper exceeds the reservation or USD 3), the documented bound (the calibrated estimate never
gates), and the routed pre-POST block at the unchanged USD 3 single-request cap. Offline: the count endpoint,
model listing and POST are replaced in-process and any real network call fails the test.
Offline: the OpenAI calls are replaced in-process; no key, no network.
"""
from __future__ import annotations

import contextlib
import hashlib
import http.client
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
import urllib.error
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
           "allowed_write_prefix": PREFIX, "model_route": dict(ROUTE), "wire_contract": "WEEKLY_WIRE_COMPACT_v1",
           "reservation_required": True}
    cfg.update(override)
    return {k: v for k, v in cfg.items() if v is not None}


def _registry(tmp: Path, **override) -> Path:
    path = tmp / "registry.json"
    path.write_text(json.dumps({"contract": "API_TASK_REGISTRY_v1", "status": "ACTIVE_SHADOW_ONLY",
                                "monthly_hard_stop_usd": 40, "single_run_hard_stop_usd": 3,
                                "authority": {"portfolio_action": False}, "tasks": {TASK: _task(**override)}}))
    return path


def _context(filler_chars: int = 0) -> dict:
    rows = [{"day": f"2026-12-0{i}", "close": 100.123456789 + i, "source_sha256": DIGEST, "instrument": "BTC/USD/1h",
             "source": {"path": "research/api_agent/outputs/daily", "lane": "daily", "n": i}} for i in range(1, 7)]
    context = {"daily_director_count": 6, "daily": rows, "freeze_sha256": DIGEST, "note": "keep me"}
    if filler_chars:
        context["long_notes"] = "lorem ipsum " * (filler_chars // 12)
    return context


def _sent_text(context: dict) -> str:
    """The data text exactly as the gateway puts it into the request."""
    compact, _ = wire.compact(context)
    payload = g.build_request(TASK, _task(), "p", compact)
    return payload["input"][1]["content"][0]["text"]


def _sent_context(context: dict) -> dict:
    """What the model receives, parsed back from the serialized request and decoded, without the wire header."""
    sent = json.loads(_sent_text(context))["context_data"]
    decoded = wire.decode_tree(sent) if sent[wire.HEADER]["tables"] else sent  # the header says whether to decode
    return {k: v for k, v in decoded.items() if k != wire.HEADER}


def _restore(decoded: dict, manifest: dict) -> dict:
    """Put every offloaded provenance value back at its JSON pointer."""
    out = json.loads(json.dumps(decoded))
    for item in manifest["offloaded"]:
        *parents, leaf = (part.replace("~1", "/").replace("~0", "~")
                          for part in item["pointer"].split("/")[1:])
        node = out
        for part in parents:
            node = node[int(part)] if isinstance(node, list) else node[part]
        node[leaf] = item["value"]
    return out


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
        tokens = g.input_token_bound(payload)
        self.assertEqual(one, g.estimate_cost("gpt-6.2-sol", tokens, 8000))
        self.assertEqual(two, g.estimate_cost("gpt-6.2-sol", 2 * tokens, 8000 + g.retry_output_token_limit(_task())))


class BoundTests(unittest.TestCase):
    def test_bound_counts_every_utf8_byte_of_the_data_text_plus_the_rest_of_the_request(self):
        context = {"text": "æøå" * 1000, "hex": DIGEST * 100}
        payload = g.build_request(TASK, _task(), "p", context)
        text = payload["input"][1]["content"][0]["text"]
        rest = json.dumps({**payload, "input": [payload["input"][0], {"role": "user", "content": [{"type": "input_text", "text": ""}]}]},
                          sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
        self.assertEqual(g.input_token_bound(payload), len(text.encode()) + len(rest) + g.INPUT_BOUND_FRAMING_TOKENS)
        self.assertGreater(len(text.encode()), len(text))  # UTF-8 bytes are counted, not characters

    def test_the_calibrated_estimate_never_gates(self):
        small, large = _context(), _context(1_000_000)
        with tempfile.TemporaryDirectory() as raw:
            tmp = Path(raw)
            for context, estimate, expected in ((small, 10**9, "DOCUMENTED_BOUND"), (large, 1, "SINGLE_REQUEST_CAP_PENDING_EXACT_COUNT")):
                with self.subTest(expected=expected), mock.patch.object(g, "estimate_input_tokens", return_value=estimate):
                    (tmp / "context.json").write_text(json.dumps(context))
                    (tmp / "prompt.txt").write_text("weekly prompt")
                    argv = ["--task", TASK, "--registry", str(_registry(tmp)), "--prompt-file", str(tmp / "prompt.txt"),
                            "--context-file", str(tmp / "context.json"), "--output-dir", str(tmp / "q"),
                            "--intended-write-prefix", PREFIX, "--quote-only"]
                    with mock.patch.object(sys, "argv", ["api_gateway.py", *argv]), contextlib.redirect_stdout(io.StringIO()), \
                            contextlib.suppress(SystemExit):
                        g.main()
                    quote = json.loads((tmp / "q/quote.json").read_text())
                    self.assertEqual((quote["status"], quote["reserved_basis"]), ("RESERVED", expected))
                    self.assertEqual(quote["reserved_usd"], min(quote["documented_upper_usd"], 3.0))


class WireTests(unittest.TestCase):
    """Negative controls on the data text the gateway actually serializes into the request."""

    def test_threshold_comparison_survives_exactly(self):
        single = {"threshold": 1.0, "observed": 1.0000001}
        table = [{"threshold": 1.0, "observed": 1.0000001, "n": i} for i in range(6)]
        context = {"check": single, "checks": table}
        text = _sent_text(context)
        self.assertIn("1.0000001", text)
        sent = _sent_context(context)
        self.assertGreater(sent["check"]["observed"], sent["check"]["threshold"])
        self.assertTrue(all(r["observed"] > r["threshold"] for r in sent["checks"]))
        self.assertEqual(sent, context)
        self.assertEqual(json.loads(text)["context_data"]["checks"][wire.MARKER], wire.TABLE)

    def test_instrument_and_unlisted_hashes_stay_on_the_wire(self):
        context = {"instrument": "BTC/USD/1h", "path": "research/a/b.json", "row_signature_sha256": DIGEST,
                   "source_hashes_first": {"BTC": DIGEST}, "source_path": "research/a/b.json", "freeze_sha256": DIGEST,
                   "source_sha256": "not-a-digest"}
        compact, manifest = wire.compact(context)
        sent = _sent_context(context)
        self.assertEqual(sent["instrument"], "BTC/USD/1h")
        self.assertEqual(sent["path"], "research/a/b.json")
        self.assertEqual(sent["row_signature_sha256"], DIGEST)
        self.assertEqual(sent["source_hashes_first"], {"BTC": DIGEST})
        self.assertEqual(sent["source_sha256"], "not-a-digest")
        self.assertEqual({i["pointer"] for i in manifest["offloaded"]}, {"/source_path", "/freeze_sha256"})
        self.assertEqual(_restore(sent, manifest), context)

    def test_plain_objects_that_name_the_table_format_do_not_crash_and_survive(self):
        # Chief's case: a plain object tagged with the old format name and no rows. It is ordinary data now.
        chief = {"meta": {"encoding": "COLUMNS_v1"}, "rows": [{"a": i} for i in range(5)]}
        self.assertEqual(_sent_context(chief), chief)
        self.assertEqual(_sent_context({"encoding": "COLUMNS_v1"}), {"encoding": "COLUMNS_v1"})
        cases = [
            {"meta": {wire.MARKER: wire.TABLE}, "rows": [{"a": i} for i in range(5)]},
            {"meta": {wire.MARKER: wire.TABLE, "constant": {}, "columns": ["a"], "rows": [[1, 2]]}},
            {"meta": {wire.MARKER: wire.TABLE, "constant": {"a": 1}, "columns": ["a"], "rows": [[2]]}},
            {"meta": [{wire.MARKER: "x"}] * 5},
            {"meta": {wire.MARKER: wire.TABLE, "constant": {}, "columns": ["a"], "rows": [[1]]}},
        ]
        for context in cases:
            with self.subTest(context=context):
                compact, _ = wire.compact(context)
                self.assertIs(compact[wire.HEADER]["tables"], False)
                self.assertEqual(compact[wire.HEADER]["how_to_read"], wire.HOW_TO_READ_NO_TABLES)
                self.assertEqual(_sent_context(context), context)

    def test_values_keep_their_json_type(self):
        rows = [{"v": 1}, {"v": 1.0}, {"v": True}, {"v": "1"}, {"v": None}]
        context = {"rows": rows, "same": [{"v": 1.0}] * 5}
        sent = _sent_context(context)
        self.assertEqual(json.dumps(sent, sort_keys=True), json.dumps(context, sort_keys=True))
        self.assertEqual([type(r["v"]) for r in sent["rows"]], [int, float, bool, str, type(None)])

    def test_full_context_is_restored_from_wire_plus_manifest(self):
        context = _context()
        compact, manifest = wire.compact(context)
        self.assertEqual(manifest["full_context_sha256"], _canon_sha(context))
        self.assertEqual(compact[wire.HEADER]["full_context_sha256"], _canon_sha(context))
        self.assertIs(compact[wire.HEADER]["tables"], True)
        sent = _sent_context(context)
        self.assertNotIn(DIGEST, json.dumps(sent))
        self.assertEqual(_canon_sha(_restore(sent, manifest)), _canon_sha(context))
        self.assertEqual({r["instrument"] for r in sent["daily"]}, {"BTC/USD/1h"})

    def test_manifest_paths_round_trip_literal_slash_tilde_and_list_index(self):
        a,b,c,d = ("a"*64,"b"*64,"c"*64,"d"*64)
        context = {
            "a": {"b": {"commit": a}},
            "a/b": {"commit": b},
            "a~1b": {"commit": c},
            "rows": [{"": {"source_sha256": d}}],
        }
        _, manifest = wire.compact(context)
        sent = _sent_context(context)
        self.assertEqual(len({entry["pointer"] for entry in manifest["offloaded"]}), 4)
        self.assertEqual(
            {entry["pointer"] for entry in manifest["offloaded"]},
            {"/a/b/commit", "/a~1b/commit", "/a~01b/commit", "/rows/0//source_sha256"},
        )
        self.assertEqual(_canon_sha(_restore(sent, manifest)), _canon_sha(context))

    def test_header_collision_fails_closed(self):
        with self.assertRaisesRegex(ValueError, "WIRE_HEADER_COLLISION"):
            wire.compact({wire.HEADER: 1})

    def test_tables_are_exact_or_not_used(self):
        self.assertEqual(wire.encode_rows([{"a": 1}, {"a": 1}]), [{"a": 1}, {"a": 1}])
        dotted = [{"a.b": i} for i in range(5)]
        self.assertEqual(wire.encode_rows(dotted), dotted)
        marker = [{"a": wire.ABSENT}] + [{"a": i} for i in range(4)]
        self.assertEqual(wire.encode_rows(marker), marker)
        ragged = [{"a": {"x": 1}}, {"a": 2}, {"b": None}, {"a": {}}, {"a": {"x": {"y": [1]}}}]
        encoded = wire.encode_rows(ragged)
        self.assertEqual(encoded[wire.MARKER], wire.TABLE)
        self.assertEqual(wire.decode_rows(encoded), ragged)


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


def _post_ok(sent):
    def fake_post(api_key, payload, timeout_seconds=180):
        sent.append((payload, timeout_seconds))
        return {"id": f"resp-{len(sent)}", "usage": {"input_tokens": 1000, "output_tokens": 50}, "output_text": "{}"}
    return fake_post


class GatewayMainTests(unittest.TestCase):
    def setUp(self):
        no_network = mock.patch.object(g.urllib.request, "urlopen", side_effect=AssertionError("no network in tests"))
        no_network.start()
        self.addCleanup(no_network.stop)

    def _files(self, tmp: Path, context: dict, **override):
        (tmp / "context.json").write_text(json.dumps(context))
        (tmp / "prompt.txt").write_text("weekly prompt")
        return ["--task", TASK, "--registry", str(_registry(tmp, **override)), "--prompt-file", str(tmp / "prompt.txt"),
                "--context-file", str(tmp / "context.json"), "--output-dir", str(tmp / "out"),
                "--intended-write-prefix", PREFIX]

    def _main(self, argv):
        out = io.StringIO()
        with mock.patch.object(sys, "argv", ["api_gateway.py", *argv]), contextlib.redirect_stdout(out):
            g.main()
        return out.getvalue()

    def _reserve(self, argv):
        """Run the quote step the way the workflow does; return the live-call arguments the workflow adds."""
        quote_argv = [*argv[:argv.index("--output-dir")], "--output-dir", str(Path(argv[argv.index("--output-dir") + 1]).parent / "quote"),
                      *argv[argv.index("--intended-write-prefix"):], "--quote-only"]
        reserved = self._main(quote_argv).strip()
        reservation = Path(quote_argv[quote_argv.index("--output-dir") + 1]) / "quote.json"
        return ["--reservation", str(reservation), "--reserved-usd", reserved], reservation

    def _blocked(self, argv, reason, tmp):
        """Live run that must end before any network call: no model listing and no POST."""
        with _env(OPENAI_API_KEY="mock-key"), \
                mock.patch.object(g, "fetch_available_models", side_effect=AssertionError("no listing")) as listing, \
                mock.patch.object(g, "count_input_tokens", side_effect=AssertionError("no count")) as count, \
                mock.patch.object(g, "call_api", side_effect=AssertionError("POST must not happen")) as post, \
                self.assertRaisesRegex(SystemExit, re.escape(reason)):
            self._main(argv)
        post.assert_not_called()
        listing.assert_not_called()
        count.assert_not_called()
        receipt = json.loads((tmp / "out/receipt.json").read_text())
        self.assertEqual((receipt["input_tokens"], receipt["output_tokens"], receipt["estimated_cost_usd"]), (0, 0, 0.0))
        self.assertEqual((receipt["attempt_count"], receipt["response_ids"]), (0, []))
        self.assertEqual(receipt["blocked_reason"], reason)
        self.assertIn(reason, json.loads((tmp / "out/output.json").read_text())["uncertainties"])
        return receipt

    def test_quote_only_needs_no_key_and_reserves_every_priced_route_candidate(self):
        with tempfile.TemporaryDirectory() as raw:
            tmp = Path(raw)
            env = {k: v for k, v in os.environ.items() if k != "OPENAI_API_KEY"}
            run = subprocess.run([sys.executable, str(GATEWAY), *self._files(tmp, _context()), "--quote-only"],
                                 capture_output=True, text=True, env=env, cwd=raw)
            self.assertEqual(run.returncode, 0, run.stderr)
            quote = json.loads((tmp / "out/quote.json").read_text())
            self.assertEqual(quote["contract"], "API_REQUEST_RESERVATION_v1")
            self.assertEqual(quote["status"], "RESERVED")
            self.assertEqual(sorted(quote["requests"]), g.route_candidates(ROUTE, g.PRICES_PER_MILLION))
            self.assertEqual(quote["documented_upper_usd"], max(r["upper_usd"] for r in quote["requests"].values()))
            self.assertEqual(quote["reserved_usd"], quote["documented_upper_usd"])
            self.assertEqual((quote["reserved_basis"], quote["call_time_gate"]), ("DOCUMENTED_BOUND", "PROVIDER_INPUT_TOKENS_COUNT_v1"))
            self.assertEqual(run.stdout.strip(), f"{quote['reserved_usd']:.8f}")
            self.assertEqual(quote["context_sha256"], _canon_sha(_context()))
            self.assertEqual(quote["bound_method"], "UTF8_BYTES_PLUS_FRAMING_v1")
            self.assertEqual(quote["bound_basis"]["framing_allowance_basis"], "ENGINEERING_MARGIN_NOT_PROVIDER_PUBLISHED")
            self.assertEqual(quote["estimate_usd_is"], "CALIBRATED_ESTIMATE_NOT_A_BOUND_NEVER_GATES")
            self.assertFalse((tmp / "out/receipt.json").exists())

    def test_above_cap_bound_reserves_the_cap_and_leaves_the_decision_to_the_exact_count(self):
        with tempfile.TemporaryDirectory() as raw:
            tmp = Path(raw)
            run = subprocess.run([sys.executable, str(GATEWAY), *self._files(tmp, _context(1_000_000)), "--quote-only"],
                                 capture_output=True, text=True, cwd=raw)
            self.assertEqual(run.returncode, 0, run.stderr)
            quote = json.loads((tmp / "out/quote.json").read_text())
            self.assertGreater(quote["documented_upper_usd"], 3.0)
            self.assertEqual((quote["status"], quote["reserved_usd"]), ("RESERVED", 3.0))
            self.assertEqual(quote["reserved_basis"], "SINGLE_REQUEST_CAP_PENDING_EXACT_COUNT")
            self.assertEqual(run.stdout.strip(), "3.00000000")

    def test_routed_task_without_reservation_still_abstains_on_the_documented_bound(self):
        with tempfile.TemporaryDirectory() as raw:
            tmp = Path(raw)
            run = subprocess.run([sys.executable, str(GATEWAY), *self._files(tmp, _context(1_000_000), reservation_required=None),
                                  "--quote-only"], capture_output=True, text=True, cwd=raw)
            self.assertNotEqual(run.returncode, 0)
            self.assertIn("PAID_MODE_ABSTAINS_DOCUMENTED_UPPER_ABOVE_CAP", run.stderr)
            self.assertEqual(json.loads((tmp / "out/quote.json").read_text())["status"], "ABSTAIN_UPPER_ABOVE_SINGLE_REQUEST_CAP")

    def test_live_run_with_its_reservation_calls_the_resolved_model_and_binds_full_context(self):
        sent = []
        prices = {**g.PRICES_PER_MILLION, "gpt-6.3-sol": {"input": 2.0, "output": 10.0}}
        context = _context()
        with tempfile.TemporaryDirectory() as raw, _env(OPENAI_API_KEY="mock-key"), \
                mock.patch.object(g, "PRICES_PER_MILLION", prices), \
                mock.patch.object(g, "fetch_available_models", return_value=["gpt-6.2-sol", "gpt-6.3-sol", "gpt-6.4-sol"]), \
                mock.patch.object(g, "count_input_tokens", return_value=1234) as count, \
                mock.patch.object(g, "call_api", side_effect=_post_ok(sent)):
            tmp = Path(raw)
            argv = self._files(tmp, context, request_timeout_seconds=480)
            extra, reservation_path = self._reserve(argv)
            reservation = json.loads(reservation_path.read_text())
            self._main([*argv, *extra])
            receipt = json.loads((tmp / "out/receipt.json").read_text())
            manifest_bytes = (tmp / "out/wire_manifest.json").read_bytes()
            expected_cost = g.estimate_cost("gpt-6.3-sol", 1000, 50)
            expected_count_upper = g.estimate_cost("gpt-6.3-sol", 1234, 8000)
        self.assertEqual(len(sent), 1)
        payload, timeout = sent[0]
        self.assertEqual((payload["model"], timeout), ("gpt-6.3-sol", 480))
        self.assertEqual(g.sha256_bytes(g.canonical_bytes(payload)), reservation["requests"]["gpt-6.3-sol"]["request_sha256"])
        envelope = json.loads(payload["input"][1]["content"][0]["text"])
        self.assertEqual(envelope["context_data"][wire.HEADER]["contract"], "WEEKLY_WIRE_COMPACT_v1")
        self.assertEqual(count.call_count, 1)
        count_body = count.call_args.args[1]
        self.assertEqual(count_body["model"], "gpt-6.3-sol")  # counted for the model actually chosen
        self.assertEqual(count_body, {k: v for k, v in payload.items() if k not in ("max_output_tokens", "store")})
        self.assertEqual(receipt["token_count"]["input_tokens"], 1234)
        self.assertEqual(receipt["token_count"]["upper_usd"], expected_count_upper)
        self.assertEqual(receipt["token_count"]["request_sha256"], receipt["request_hash"])
        self.assertEqual(receipt["token_count"]["reserved_usd"], reservation["reserved_usd"])
        self.assertEqual(receipt["token_count"]["billed_input_tokens"], 1000)
        self.assertEqual(receipt["reservation_check"]["result"], "VERIFIED")
        self.assertEqual(receipt["reservation_check"]["reserved_usd"], reservation["reserved_usd"])
        self.assertEqual(receipt["model"], "gpt-6.3-sol")
        self.assertEqual(receipt["model_route"]["resolved"], "gpt-6.3-sol")
        self.assertEqual(receipt["model_route"]["newer_unpriced"], ["gpt-6.4-sol"])
        self.assertEqual(receipt["context_hash"], _canon_sha(context))
        self.assertEqual(receipt["wire_context_hash"], _canon_sha(envelope["context_data"]))
        self.assertEqual(receipt["wire_manifest_sha256"], hashlib.sha256(manifest_bytes).hexdigest())
        self.assertEqual(receipt["estimated_cost_usd"], expected_cost)
        self.assertEqual(receipt["status"], "API_OUTPUT_INVALID")

    def test_data_changed_after_reservation_is_blocked_even_when_the_new_price_is_under_3(self):
        with tempfile.TemporaryDirectory() as raw:
            tmp = Path(raw)
            argv = self._files(tmp, _context())
            extra, reservation_path = self._reserve(argv)
            changed = _context()
            changed["daily"][0]["close"] = 99.0  # one analytical value differs from what was reserved
            changed["note"] = "keep me, but longer than before"
            (tmp / "context.json").write_text(json.dumps(changed))
            receipt = self._blocked([*argv, *extra], "RESERVATION_MISMATCH:context_sha256", tmp)
            self.assertEqual(receipt["status"], "BLOCKED_RESERVATION_MISMATCH")
            self.assertLess(receipt["pre_post_upper_usd"], 3.0)
            self.assertNotEqual(receipt["pre_post_upper_usd"], json.loads(reservation_path.read_text())["reserved_usd"])

    def test_missing_or_foreign_reservation_is_blocked_with_zero_post(self):
        with tempfile.TemporaryDirectory() as raw:
            tmp = Path(raw)
            argv = self._files(tmp, _context())
            self.assertEqual(self._blocked(argv, "RESERVATION_MISSING", tmp)["status"], "BLOCKED_RESERVATION_MISSING")
            extra, reservation_path = self._reserve(argv)
            reserved = extra[-1]
            original = reservation_path.read_text()

            def run(reason, *, prompt=None, registry_override=None, reservation_edit=None, reserved_usd=reserved, prices=None):
                reservation_path.write_text(original)
                (tmp / "prompt.txt").write_text(prompt or "weekly prompt")
                live = list(argv)
                if registry_override:
                    sub = tmp / "other"
                    sub.mkdir(exist_ok=True)
                    live[live.index("--registry") + 1] = str(_registry(sub, **registry_override))
                if reservation_edit:
                    value = json.loads(original)
                    reservation_edit(value)
                    reservation_path.write_text(json.dumps(value))
                with mock.patch.object(g, "PRICES_PER_MILLION", prices or g.PRICES_PER_MILLION):
                    return self._blocked([*live, "--reservation", str(reservation_path), "--reserved-usd", reserved_usd], reason, tmp)

            run("RESERVATION_MISMATCH:prompt_sha256", prompt="a different prompt")
            run("RESERVATION_MISMATCH:registry_sha256", registry_override={"max_output_tokens": 7000})
            run("RESERVATION_MISMATCH:pricing_sha256", prices={**g.PRICES_PER_MILLION, "gpt-6.2-sol": {"input": 1.0, "output": 5.0}})
            run("RESERVATION_MISMATCH:budget_reserved_usd", reserved_usd="0.01")
            run("RESERVATION_MISMATCH:budget_reserved_usd", reserved_usd="not-a-number")
            run("RESERVATION_MISMATCH:status", reservation_edit=lambda r: r.update(status="ABSTAIN_UPPER_ABOVE_SINGLE_REQUEST_CAP"))
            run("RESERVATION_MISMATCH:task", reservation_edit=lambda r: r.update(task="WEEKLY_ADVERSARIAL_REVIEW"))
            run("RESERVATION_MISMATCH:wire_sha256", reservation_edit=lambda r: r.update(wire_sha256="0" * 64))
            run("RESERVATION_MISMATCH:contract", reservation_edit=lambda r: r.update(contract="API_REQUEST_QUOTE_v1"))
            reservation_path.write_text("[]")
            self._blocked([*argv, *extra], "RESERVATION_MISMATCH:unreadable", tmp)

    def test_reserved_request_digest_and_model_must_match_the_post(self):
        with tempfile.TemporaryDirectory() as raw:
            tmp = Path(raw)
            argv = self._files(tmp, _context())
            extra, reservation_path = self._reserve(argv)
            original = json.loads(reservation_path.read_text())
            for reason, edit in (("RESERVATION_MISMATCH:request_sha256", lambda r: r["requests"]["gpt-6.2-sol"].update(request_sha256="0" * 64)),
                                 ("RESERVATION_MISMATCH:model_not_reserved", lambda r: r.update(requests={}))):
                with self.subTest(reason):
                    value = json.loads(json.dumps(original))
                    edit(value)
                    reservation_path.write_text(json.dumps(value))
                    with _env(OPENAI_API_KEY="mock-key"), \
                            mock.patch.object(g, "fetch_available_models", return_value=["gpt-6.2-sol"]), \
                            mock.patch.object(g, "count_input_tokens", side_effect=AssertionError("no count")) as count, \
                            mock.patch.object(g, "call_api", side_effect=AssertionError("POST must not happen")) as post, \
                            self.assertRaisesRegex(SystemExit, re.escape(reason)):
                        self._main([*argv, *extra])
                    post.assert_not_called()
                    count.assert_not_called()
                    receipt = json.loads((tmp / "out/receipt.json").read_text())
                    self.assertEqual((receipt["status"], receipt["attempt_count"]), ("BLOCKED_RESERVATION_MISMATCH", 0))

    def _counted_run(self, tmp, argv, extra, count):
        """Live run with a valid reservation; the count stub decides. Returns (receipt, POSTs)."""
        sent = []
        with _env(OPENAI_API_KEY="mock-key"), \
                mock.patch.object(g, "fetch_available_models", return_value=["gpt-6.2-sol"]), \
                mock.patch.object(g, "count_input_tokens", **count) as counter, \
                mock.patch.object(g, "call_api", side_effect=_post_ok(sent)), \
                contextlib.suppress(SystemExit):
            self._main([*argv, *extra])
        return json.loads((tmp / "out/receipt.json").read_text()), sent, counter

    def test_no_inference_when_the_count_fails(self):
        failures = [urllib.error.URLError("down"), TimeoutError("slow"), OSError("reset"),
                    ValueError("TOKEN_COUNT_RESPONSE_INVALID"), http.client.IncompleteRead(b""), RuntimeError("x")]
        with tempfile.TemporaryDirectory() as raw:
            tmp = Path(raw)
            argv = self._files(tmp, _context())
            extra, _ = self._reserve(argv)
            for exc in failures:
                with self.subTest(exc=type(exc).__name__):
                    receipt, sent, counter = self._counted_run(tmp, argv, extra, {"side_effect": exc})
                    self.assertEqual(sent, [])
                    self.assertEqual(counter.call_count, 1)
                    self.assertEqual(receipt["status"], "BLOCKED_TOKEN_COUNT")
                    self.assertEqual(receipt["blocked_reason"], f"TOKEN_COUNT_FAILED:{type(exc).__name__}")
                    self.assertEqual((receipt["input_tokens"], receipt["attempt_count"]), (0, 0))
                    self.assertNotIn("input_tokens", receipt["token_count"])

    def test_no_inference_when_the_counted_amount_exceeds_3_or_the_reservation(self):
        with tempfile.TemporaryDirectory() as raw:
            tmp = Path(raw)
            # Large data: the documented bound is above USD 3, so the reservation is the USD 3 cap.
            argv = self._files(tmp, _context(1_000_000))
            extra, reservation_path = self._reserve(argv)
            self.assertEqual(json.loads(reservation_path.read_text())["reserved_usd"], 3.0)
            above_cap = 290_000  # long-context rates: 290k at 10/M + 8000 at 15/M > USD 3
            self.assertGreater(g.estimate_cost("gpt-6.2-sol", above_cap, 8000), 3.0)
            receipt, sent, _ = self._counted_run(tmp, argv, extra, {"return_value": above_cap})
            self.assertEqual((sent, receipt["blocked_reason"]), ([], "TOKEN_COUNT_UPPER_ABOVE_CAP"))
            self.assertEqual(receipt["token_count"]["input_tokens"], above_cap)
            fits = 180_000
            receipt, sent, _ = self._counted_run(tmp, argv, extra, {"return_value": fits})
            self.assertEqual(len(sent), 1)
            self.assertEqual(receipt["token_count"]["upper_usd"], g.estimate_cost("gpt-6.2-sol", fits, 8000))
            self.assertLessEqual(receipt["token_count"]["upper_usd"], 3.0)
        with tempfile.TemporaryDirectory() as raw:
            tmp = Path(raw)
            # Small data: the reservation is the documented bound, far below USD 3; a count above it is refused.
            argv = self._files(tmp, _context())
            extra, reservation_path = self._reserve(argv)
            reserved = json.loads(reservation_path.read_text())["reserved_usd"]
            self.assertLess(reserved, 1.0)
            tokens = 120_000
            self.assertGreater(g.estimate_cost("gpt-6.2-sol", tokens, 8000), reserved)
            receipt, sent, _ = self._counted_run(tmp, argv, extra, {"return_value": tokens})
            self.assertEqual((sent, receipt["blocked_reason"]), ([], "TOKEN_COUNT_UPPER_ABOVE_RESERVATION"))

    def test_no_inference_when_the_request_changes_after_the_count(self):
        def mutate(api_key, body, timeout_seconds=60):
            body["input"][1]["content"][0]["text"] += " "  # the counted request object is altered
            return 1000

        with tempfile.TemporaryDirectory() as raw:
            tmp = Path(raw)
            argv = self._files(tmp, _context())
            extra, _ = self._reserve(argv)
            receipt, sent, _ = self._counted_run(tmp, argv, extra, {"side_effect": mutate})
        self.assertEqual((sent, receipt["blocked_reason"]), ([], "REQUEST_CHANGED_AFTER_COUNT"))
        self.assertEqual(receipt["status"], "BLOCKED_TOKEN_COUNT")

    def test_count_body_rejects_unknown_fields_and_the_count_answer_is_strict(self):
        payload = g.build_request(TASK, _task(), "p", {"a": 1})
        self.assertEqual(set(g.token_count_body(payload)), {"model", "input", "reasoning", "text"})
        with self.assertRaisesRegex(ValueError, "TOKEN_COUNT_FIELD_UNHANDLED:background"):
            g.token_count_body({**payload, "background": True})

        class Reply:
            def __init__(self, value): self.value = value
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def read(self): return json.dumps(self.value).encode()

        good = {"object": "response.input_tokens", "input_tokens": 4321}
        bad = [{"object": "response.input_tokens", "input_tokens": 0}, {"object": "response.input_tokens", "input_tokens": True},
               {"object": "response.input_tokens", "input_tokens": "4321"}, {"object": "response.input_tokens", "input_tokens": 4.0},
               {"object": "response", "input_tokens": 4321}, {"input_tokens": 4321}, [4321]]
        seen = []

        def opener(request, timeout):
            seen.append((request.full_url, request.get_method(), json.loads(request.data), timeout))
            return Reply(answer)

        with mock.patch.object(g.urllib.request, "urlopen", side_effect=opener):
            answer = good
            self.assertEqual(g.count_input_tokens("mock-key", {"model": "gpt-6.2-sol"}), 4321)
            for answer in bad:
                with self.subTest(answer=answer), self.assertRaisesRegex(ValueError, "TOKEN_COUNT_RESPONSE_INVALID"):
                    g.count_input_tokens("mock-key", {"model": "gpt-6.2-sol"})
        self.assertEqual(seen[0][:3], ("https://api.openai.com/v1/responses/input_tokens", "POST", {"model": "gpt-6.2-sol"}))

    def test_routed_task_without_reservation_is_blocked_above_the_cap_before_any_post(self):
        with tempfile.TemporaryDirectory() as raw, _env(OPENAI_API_KEY="mock-key"):
            tmp = Path(raw)
            argv = self._files(tmp, _context(1_000_000), reservation_required=None)
            with mock.patch.object(g, "fetch_available_models", return_value=["gpt-6.2-sol"]), \
                    mock.patch.object(g, "call_api", side_effect=AssertionError("POST must not happen")) as post, \
                    self.assertRaisesRegex(SystemExit, "PRE_POST_COST_BOUND_EXCEEDED"):
                self._main(argv)
            post.assert_not_called()
            receipt = json.loads((tmp / "out/receipt.json").read_text())
            self.assertEqual(receipt["status"], "BLOCKED_PRE_POST_COST_BOUND")
            self.assertEqual((receipt["input_tokens"], receipt["output_tokens"], receipt["attempt_count"]), (0, 0, 0))
            self.assertGreater(receipt["pre_post_upper_usd"], 3.0)
            self.assertNotIn("reservation_check", receipt)

    def test_task_without_route_keeps_its_earlier_behaviour(self):
        sent = []
        with tempfile.TemporaryDirectory() as raw, _env(OPENAI_API_KEY="mock-key"), \
                mock.patch.object(g, "fetch_available_models", side_effect=AssertionError("no listing without a route")), \
                mock.patch.object(g, "call_api", side_effect=_post_ok(sent)):
            tmp = Path(raw)
            self._main(self._files(tmp, _context(400_000), model="gpt-6.1-terra", model_route=None,
                                   reservation_required=None, wire_contract=None))
            receipt = json.loads((tmp / "out/receipt.json").read_text())
        self.assertEqual(len(sent), 1)
        self.assertEqual(receipt["model"], "gpt-6.1-terra")
        self.assertNotIn("pre_post_upper_usd", receipt)
        self.assertNotIn("reservation_check", receipt)

    def test_dry_run_reads_no_model_list_and_stays_on_floor(self):
        with tempfile.TemporaryDirectory() as raw, _env(OPENAI_API_KEY="mock-key"), \
                mock.patch.object(g, "fetch_available_models", side_effect=AssertionError("no network in dry run")):
            tmp = Path(raw)
            self._main([*self._files(tmp, _context()), "--dry-run"])
            receipt = json.loads((tmp / "out/receipt.json").read_text())
        self.assertEqual(receipt["model"], "gpt-6.2-sol")
        self.assertEqual(receipt["model_route"]["state"], "AVAILABILITY_UNREAD_FLOOR")

    def test_reservation_cannot_be_combined_with_background_or_be_malformed(self):
        for override in ({"recoverable_background": True}, {"reservation_required": "yes"}, {"max_attempts": 2}):
            with self.subTest(override=override), tempfile.TemporaryDirectory() as raw, \
                    mock.patch.object(g, "call_api", side_effect=AssertionError("no POST")), \
                    self.assertRaisesRegex(SystemExit, "RESERVATION_CONFIG_INVALID"):
                self._main(self._files(Path(raw), _context(), **override))

    def test_background_gate_checks_the_resolved_model(self):
        prices = {**g.PRICES_PER_MILLION, "gpt-6.3-sol": {"input": 2.0, "output": 10.0}}
        context = {**_context(), "private_data_included": False, "public_source_only": True, "authority": "ADVISORY_READ_ONLY"}
        with tempfile.TemporaryDirectory() as raw, _env(OPENAI_API_KEY="mock-key"), \
                mock.patch.object(g, "PRICES_PER_MILLION", prices), \
                mock.patch.object(g, "fetch_available_models", return_value=["gpt-6.2-sol", "gpt-6.3-sol"]), \
                mock.patch.object(g, "call_api", side_effect=AssertionError("no POST")):
            argv = self._files(Path(raw), context, reasoning_effort="max", recoverable_background=True,
                               public_background_storage_authorized=True, reservation_required=None)
            with self.assertRaisesRegex(SystemExit, "BACKGROUND_PUBLIC_SOURCE_OR_OWNER_GATE_FAILED"):
                self._main(argv)


class OwnerDecisionWiringTests(unittest.TestCase):
    def test_only_the_weekly_calibration_runs_sol_62_high_with_the_auto_upgrade_route(self):
        tasks = json.loads(REGISTRY.read_text())["tasks"]
        weekly = tasks[TASK]
        self.assertEqual((weekly["model"], weekly["reasoning_effort"]), ("gpt-6.2-sol", "high"))
        self.assertEqual(weekly["model_route"], ROUTE)
        self.assertEqual(g.validate_route(weekly), ROUTE)
        self.assertIs(weekly["reservation_required"], True)
        # Owner 2026-12-15 (option A): adversarial and MM-prep stay exactly as on main; CN is untouched.
        self.assertEqual(tasks["WEEKLY_ADVERSARIAL_REVIEW"], {
            "model": "gpt-6-sol", "reasoning_effort": "high", "max_output_tokens": 3500, "manual_only": False,
            "outcome_access": True, "allowed_write_prefix": "research/api_agent/outputs/weekly_red_team/"})
        self.assertEqual(tasks["MASTER_MONDAY_PREP_SHADOW"], {
            "model": "gpt-6-sol", "reasoning_effort": "high", "max_output_tokens": 4500, "manual_only": True,
            "outcome_access": True, "allowed_write_prefix": "research/api_agent/outputs/master_monday/"})
        routed = sorted(name for name, cfg in tasks.items() if "model_route" in cfg or "reservation_required" in cfg)
        self.assertEqual(routed, [TASK])
        self.assertEqual((weekly["max_output_tokens"], weekly["max_attempts"]), (8000, 1))
        self.assertEqual(weekly["wire_contract"], "WEEKLY_WIRE_COMPACT_v1")
        self.assertEqual(weekly["request_timeout_seconds"], 480)

    def test_mm_lane_is_15_and_global_caps_are_unchanged(self):
        policy = json.loads(POLICY.read_text())
        registry = json.loads(REGISTRY.read_text())
        self.assertEqual(policy["lane_caps_usd"][TASK], 15.0)
        self.assertEqual((registry["monthly_hard_stop_usd"], registry["single_run_hard_stop_usd"]), (40, 3))

    def test_selector_quotes_counts_and_reserves_the_same_request_the_api_step_sends(self):
        text = WORKFLOW.read_text()
        step = lambda name: text.split("      - name: " + name, 1)[1].split("      - name:", 1)[0]
        select = " ".join(step("Select one priced offer within the weekly lane and global budgets").split())
        api = step("Run the one selected weekly inference")
        call = " ".join(api.split())
        for flag in ("--registry", "--prompt-file", "--context-file"):
            self.assertEqual(re.search(flag + r" (\S+)", select).group(1), re.search(flag + r" (\S+)", call).group(1), flag)
        self.assertIn("--intended-write-prefix research/api_agent/outputs/weekly/", call)
        self.assertTrue(call.endswith('--offer "$OFFER" --offer-decision runtime/weekly-calibration/offer/OFFER_DECISION.json '
                                      '--reservation "$RESERVATION" --reserved-usd "$RESERVED_USD" '
                                      '--write-ahead-marker "$RUNNER_TEMP/main-writer/$MARKER"'), call)
        for env in ("OFFER: ${{ steps.select.outputs.offer }}", "RESERVATION: ${{ steps.select.outputs.reservation }}",
                    "RESERVED_USD: ${{ steps.select.outputs.reserved_usd }}", "MARKER: ${{ steps.marker.outputs.marker }}"):
            self.assertIn(env, api)
        self.assertIn("if: steps.marker.outcome == 'success'", api)
        self.assertIn("API_INTELLIGENCE_POLICY_v2.json", select)
        self.assertIn("set -euo pipefail", select)
        order = [text.index(n) for n in ("name: Select one priced offer", "name: Commit the durable inference write-ahead marker",
                                         "name: Run the one selected weekly inference")]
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

"""D4 pre-POST model route guard: offline tests.

Every test runs with sockets disabled: socket.socket, socket.create_connection and urllib.request.urlopen are
patched to raise for the whole module, so a test that reached the network would fail loudly.

Covers:
  * every reason code, positive and negative, on a synthetic policy tree;
  * the NEXUS review 6248703270 controls (red first): a verification date in the future, a non-strict date string,
    and boolean, negative, zero, non-finite or non-numeric price rates are all rejected with a typed reason;
  * the modes: OFF by default (no file read, no output), WARN (stderr only, payload untouched, never raises),
    ENFORCE (raises before the transport is called; reachable only by the exact env value);
  * the real policy files on main (registry, routing policy, Sol MAX policy, gateway price table, pins);
  * a static inventory of every model POST site under scripts/: a new unguarded site fails the test, and the list
    of known unguarded sites may only shrink.
"""
from __future__ import annotations

import ast
import copy
import hashlib
import importlib.util
import io
import json
import os
import socket
import sys
import tempfile
import unittest
import urllib.request
from contextlib import redirect_stderr
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
GUARD_PATH = ROOT / "scripts/model_guard/model_route_guard_v1.py"
PINS_PATH = ROOT / "scripts/model_guard/MODEL_ROUTE_PINS_V1.json"


def _load_guard():
    spec = importlib.util.spec_from_file_location("model_route_guard_v1", GUARD_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


guard = _load_guard()


class NetworkForbidden(AssertionError):
    pass


def _no_network(*args, **kwargs):
    raise NetworkForbidden("network access attempted in an offline test")


_PATCHES = [
    mock.patch.object(socket, "socket", _no_network),
    mock.patch.object(socket, "create_connection", _no_network),
    mock.patch.object(urllib.request, "urlopen", _no_network),
]


def setUpModule():
    for p in _PATCHES:
        p.start()


def tearDownModule():
    for p in reversed(_PATCHES):
        p.stop()


def canonical_sha(value) -> str:
    return hashlib.sha256((json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode()).hexdigest()


VERIFIED = "2026-09-30"
TODAY = date(2026, 12, 8)
SITE_GW = "scripts/api_agent/api_gateway.py"
SITE_BG = "scripts/api_agent/recoverable_responses_v1.py"
SITE_DIRECT = "scripts/api_agent/some_direct_transport.py"
SOL_MAX = {"task": guard.SOL_MAX_RESEARCH_TASK, "override": guard.SOL_MAX_SELECTION, "reasoning_effort": "max"}


def synthetic_tree(tmp: Path, *, pins_extra=None, price_source=None, registry_date=VERIFIED, sol_date="2026-11-18") -> Path:
    """A minimal policy tree with synthetic model ids (no real catalog ids needed)."""
    files = {
        "research/api_agent/API_TASK_REGISTRY_v1.json": {
            "status": "ACTIVE_SHADOW_ONLY",
            "tasks": {"TASK_CUR": {"model": "m-cur"}, "RESEARCH_LAB_SOL_ANALYSIS": {"model": "m-sol"}, "TASK_LEGACY": {"model": "m-legacy"}},
            "model_refresh": {"verified_at_utc_date": registry_date,
                              "latest_verified_ids": {"luna": "m-cur", "sol": "m-sol", "astra": "m-astra", "x": "m-unpriced"}},
        },
        "research/api_agent/CAPABILITY_ROUTING_POLICY_v1.json": {
            "models": {
                "m-cur": {"api_eligible": True},
                "m-sol": {"api_eligible": True},
                "m-unpriced": {"api_eligible": True},
                "m-legacy": {"api_eligible": False, "routing_note": "COMPAT_READBACK_ONLY_SUPERSEDED_BY_m-cur"},
                "m-astra": {"api_eligible": False, "automatic_selection_forbidden": True},
                "m-compat": {"api_eligible": True, "routing_note": "COMPAT_READBACK_ONLY"},
            }
        },
        "research/api_agent/coordination/SOL_MAX_SHARED_MODEL_POLICY_V1.json": {
            "forbidden_auto_models": ["m-astra"],
            "required_new_max_model": "m-max",
            "required_new_research_effort": "max",
            "allow_model_fallback_for_new_max": False,
            "available_verified_sol_models": [
                {"id": "m-max", "verified_available": True, "verified_utc_date": sol_date},
                {"id": "m-astra", "verified_available": True, "verified_utc_date": sol_date},
            ],
        },
        "scripts/model_guard/MODEL_ROUTE_PINS_V1.json": {
            "max_verification_age_days": 90,
            "sources": {
                "task_registry": "research/api_agent/API_TASK_REGISTRY_v1.json",
                "routing_policy": "research/api_agent/CAPABILITY_ROUTING_POLICY_v1.json",
                "sol_max_policy": "research/api_agent/coordination/SOL_MAX_SHARED_MODEL_POLICY_V1.json",
                "price_table_source": "scripts/api_agent/api_gateway.py",
            },
            "sol_max_policy_sites": [SITE_GW, SITE_BG],
            "pins": [{"site": SITE_DIRECT, "model": "m-legacy", "reason": "FROZEN_EXPERIMENT", "review_by_utc": "2027-01-31"}]
                    + list(pins_extra or []),
        },
    }
    for rel, value in files.items():
        path = tmp / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value))
    gw = tmp / "scripts/api_agent/api_gateway.py"
    gw.parent.mkdir(parents=True, exist_ok=True)
    gw.write_text(price_source if price_source is not None else (
        "PRICES_PER_MILLION = {\n"
        "    'm-cur': {'input': 0.1, 'output': 0.5},\n"
        "    'm-sol': {'input': 2.0, 'output': 10.0},\n"
        "    'm-max': {'input': 2.0, 'output': 10.0},\n"
        "    'm-legacy': {'input': 2.0, 'output': 12.0},\n"
        "    'm-astra': {'input': 10.0, 'output': 50.0},\n"
        "    'm-compat': {'input': 1.0, 'output': 1.0},\n"
        "}\n"))
    return tmp


class SyntheticBase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = synthetic_tree(Path(self._tmp.name))
        self.sources = guard.load_sources(self.root)

    def tearDown(self):
        self._tmp.cleanup()

    def ev(self, site, model, **kw):
        kw.setdefault("today", TODAY)
        return guard.evaluate(site, model, sources=self.sources, **kw)


class OfflineHarnessTest(unittest.TestCase):
    def test_sockets_are_disabled(self):
        with self.assertRaises(NetworkForbidden):
            socket.create_connection(("127.0.0.1", 9))
        with self.assertRaises(NetworkForbidden):
            socket.socket()
        with self.assertRaises(NetworkForbidden):
            urllib.request.urlopen("https://example.invalid/")


class ReasonCodeTest(SyntheticBase):
    def test_current_qualified_model_is_allowed(self):
        d = self.ev(SITE_DIRECT, "m-cur")
        self.assertEqual((d["verdict"], d["reasons"]), ("ALLOW", []))
        d = self.ev(SITE_GW, "m-cur", task="TASK_CUR")
        self.assertEqual((d["verdict"], d["reasons"]), ("ALLOW", []))

    def test_unknown_model(self):
        d = self.ev(SITE_DIRECT, "m-nobody-knows")
        self.assertEqual(d["verdict"], "BLOCK")
        self.assertIn(guard.UNKNOWN_MODEL, d["reasons"])
        self.assertIn(guard.NO_PRICING_PROFILE, d["reasons"])
        for bad in (None, "", 7, {"x": 1}):
            d = self.ev(SITE_DIRECT, bad)
            self.assertEqual(d["verdict"], "BLOCK")
            self.assertIn(guard.UNKNOWN_MODEL, d["reasons"])
        self.assertNotIn(guard.UNKNOWN_MODEL, self.ev(SITE_DIRECT, "m-cur")["reasons"])

    def test_no_pricing_profile_alone(self):
        d = self.ev(SITE_DIRECT, "m-unpriced")
        self.assertEqual((d["verdict"], d["reasons"]), ("BLOCK", [guard.NO_PRICING_PROFILE]))

    def test_malformed_price_row_has_no_pricing_profile(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = synthetic_tree(Path(tmp), price_source="PRICES_PER_MILLION = {'m-cur': {'input': 'free'}}\n")
            d = guard.evaluate(SITE_DIRECT, "m-cur", today=TODAY, sources=guard.load_sources(root))
        self.assertEqual(d["reasons"], [guard.NO_PRICING_PROFILE])

    def test_unqualified_route(self):
        for model in ("m-legacy", "m-astra", "m-compat"):
            d = self.ev(SITE_GW, model)
            self.assertEqual(d["verdict"], "BLOCK", model)
            self.assertIn(guard.UNQUALIFIED_ROUTE, d["reasons"], model)
        d = self.ev(SITE_GW, "m-cur", task="TASK_NOT_IN_REGISTRY")
        self.assertIn(guard.UNQUALIFIED_ROUTE, d["reasons"])
        # A Sol MAX model qualifies only when declared, and only at a listed Sol MAX site, never at a direct transport.
        self.assertEqual(self.ev(SITE_BG, "m-max", **SOL_MAX)["verdict"], "ALLOW")
        self.assertIn(guard.UNQUALIFIED_ROUTE, self.ev(SITE_DIRECT, "m-max")["reasons"])
        # Astra stays forbidden even at a Sol MAX site.
        self.assertIn(guard.UNQUALIFIED_ROUTE, self.ev(SITE_BG, "m-astra")["reasons"])

    def test_expired_route_registry_window(self):
        verified = date.fromisoformat(VERIFIED)
        self.assertEqual(self.ev(SITE_DIRECT, "m-cur", today=verified + timedelta(days=90))["verdict"], "ALLOW")
        d = self.ev(SITE_DIRECT, "m-cur", today=verified + timedelta(days=91))
        self.assertEqual((d["verdict"], d["reasons"]), ("BLOCK", [guard.EXPIRED_ROUTE]))

    def test_expired_route_unparseable_verification_date(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = synthetic_tree(Path(tmp), registry_date="unknown")
            d = guard.evaluate(SITE_DIRECT, "m-cur", today=TODAY, sources=guard.load_sources(root))
        self.assertEqual(d["reasons"], [guard.EXPIRED_ROUTE])

    def test_expired_route_sol_max_window(self):
        sol = date(2026, 11, 18)
        self.assertEqual(self.ev(SITE_BG, "m-max", today=sol + timedelta(days=90), **SOL_MAX)["verdict"], "ALLOW")
        self.assertEqual(self.ev(SITE_BG, "m-max", today=sol + timedelta(days=91), **SOL_MAX)["reasons"], [guard.EXPIRED_ROUTE])

    def test_expired_route_pins(self):
        self.assertEqual(self.ev(SITE_DIRECT, "m-legacy", today=date(2027, 1, 31))["verdict"], "ALLOW")
        d = self.ev(SITE_DIRECT, "m-legacy", today=date(2027, 2, 1))
        self.assertEqual((d["verdict"], d["reasons"]), ("BLOCK", [guard.PINNED_LEGACY, guard.EXPIRED_ROUTE]))
        with tempfile.TemporaryDirectory() as tmp:
            root = synthetic_tree(Path(tmp), pins_extra=[
                {"site": "a.py", "model": "m-legacy", "reason": "OWNER_MANUAL", "review_by_utc": None},
                {"site": "b.py", "model": "m-legacy", "reason": "HISTORICAL_READBACK", "review_by_utc": None},
                {"site": "c.py", "model": "m-legacy", "reason": "BECAUSE", "review_by_utc": "2099-01-01"},
            ])
            src = guard.load_sources(root)
            self.assertIn(guard.EXPIRED_ROUTE, guard.evaluate("a.py", "m-legacy", today=TODAY, sources=src)["reasons"])
            self.assertEqual(guard.evaluate("b.py", "m-legacy", today=TODAY, sources=src)["verdict"], "ALLOW")
            self.assertIn(guard.UNQUALIFIED_ROUTE, guard.evaluate("c.py", "m-legacy", today=TODAY, sources=src)["reasons"])

    def test_pinned_legacy(self):
        d = self.ev(SITE_DIRECT, "m-legacy")
        self.assertEqual((d["verdict"], d["reasons"]), ("ALLOW", [guard.PINNED_LEGACY]))
        # The pin is per site: the same model elsewhere is unqualified.
        self.assertIn(guard.UNQUALIFIED_ROUTE, self.ev("scripts/other.py", "m-legacy")["reasons"])

    def test_hidden_fallback_against_registry_task(self):
        d = self.ev(SITE_GW, "m-sol", task="TASK_CUR")
        self.assertEqual((d["verdict"], d["reasons"]), ("BLOCK", [guard.HIDDEN_FALLBACK]))
        self.assertEqual(d["expected_model"], "m-cur")

    def test_hidden_fallback_against_declared_default(self):
        # A direct transport whose env/CLI override replaces its declared default.
        d = self.ev(SITE_DIRECT, "m-sol", declared_model="m-cur")
        self.assertEqual((d["verdict"], d["reasons"]), ("BLOCK", [guard.HIDDEN_FALLBACK]))
        self.assertEqual(self.ev(SITE_DIRECT, "m-cur", declared_model="m-cur")["verdict"], "ALLOW")

    def test_registry_baseline_is_authoritative_even_with_declared_default(self):
        d = self.ev(SITE_GW, "m-cur", task="TASK_CUR", declared_model="m-sol")
        self.assertEqual((d["verdict"], d["expected_model"]), ("ALLOW", "m-cur"))

    def test_capability_label_does_not_count_as_verified_override_evidence(self):
        d = self.ev(SITE_GW, "m-sol", task="TASK_CUR", override=guard.CAPABILITY_OVERRIDE)
        self.assertEqual((d["verdict"], d["reasons"]), ("BLOCK", [guard.HIDDEN_FALLBACK]))

    def test_sol_max_override_requires_policy_site_and_model(self):
        d = self.ev(SITE_GW, "m-max", task=guard.SOL_MAX_RESEARCH_TASK, override=guard.SOL_MAX_SELECTION,
                    reasoning_effort="max")
        self.assertEqual((d["verdict"], d["reasons"]), ("ALLOW", []))
        # The Sol MAX declaration does not cover a non-Sol-MAX model or an unlisted site.
        self.assertIn(guard.HIDDEN_FALLBACK, self.ev(SITE_GW, "m-cur", task=guard.SOL_MAX_RESEARCH_TASK, override=guard.SOL_MAX_SELECTION)["reasons"])
        d = self.ev(SITE_DIRECT, "m-max", declared_model="m-sol", override=guard.SOL_MAX_SELECTION)
        self.assertIn(guard.HIDDEN_FALLBACK, d["reasons"])
        self.assertIn(guard.UNQUALIFIED_ROUTE, d["reasons"])
        # An undeclared label is not an override.
        self.assertIn(guard.HIDDEN_FALLBACK, self.ev(SITE_GW, "m-sol", task="TASK_CUR", override="TRUST_ME")["reasons"])

    def test_sol_max_model_needs_the_full_declaration_to_be_qualified(self):
        # Chief 7946209555 finding 1: without task or override the selected model was allowed on an approved site.
        self.assertEqual(self.ev(SITE_GW, "m-max", **SOL_MAX)["verdict"], "ALLOW")
        for site in (SITE_GW, SITE_BG):
            for kw in ({}, {"reasoning_effort": "max"}, {"declared_model": "m-max"}, {**SOL_MAX, "task": None},
                       {**SOL_MAX, "override": None}, {**SOL_MAX, "reasoning_effort": None}):
                with self.subTest(site=site, **kw):
                    d = self.ev(site, "m-max", **kw)
                    self.assertEqual(d["verdict"], "BLOCK")
                    self.assertIn(guard.UNQUALIFIED_ROUTE, d["reasons"])

    def test_every_reason_code_is_exercised_and_classified(self):
        self.assertEqual(guard.BLOCKING_REASONS & guard.INFO_REASONS, frozenset())
        self.assertEqual(guard.ALL_REASONS, {
            "UNKNOWN_MODEL", "NO_PRICING_PROFILE", "INVALID_PRICING_PROFILE", "UNQUALIFIED_ROUTE", "EXPIRED_ROUTE",
            "FUTURE_VERIFICATION_DATE", "HIDDEN_FALLBACK", "GUARD_ERROR", "PINNED_LEGACY", "INVALID_GUARD_MODE"})
        self.assertIn(guard.INVALID_PRICING_PROFILE, guard.BLOCKING_REASONS)
        self.assertIn(guard.FUTURE_VERIFICATION_DATE, guard.BLOCKING_REASONS)

    def test_evaluate_is_pure_given_sources(self):
        before = copy.deepcopy(self.sources)
        self.ev(SITE_GW, "m-sol", task="TASK_CUR")
        self.assertEqual(self.sources, before)


class ModeTest(SyntheticBase):
    def payload(self, model):
        return {"model": model, "input": [{"role": "user", "content": "x"}], "max_output_tokens": 10}

    def test_mode_resolution(self):
        self.assertEqual(guard.resolve_mode({}), ("OFF", True))
        self.assertEqual(guard.resolve_mode({guard.ENV_MODE: ""}), ("OFF", True))
        self.assertEqual(guard.resolve_mode({guard.ENV_MODE: "WARN"}), ("WARN", True))
        self.assertEqual(guard.resolve_mode({guard.ENV_MODE: "ENFORCE"}), ("ENFORCE", True))
        for raw in ("enforce", "Enforce", "ENFORCE ", "1", "true", "BLOCK", "on"):
            self.assertEqual(guard.resolve_mode({guard.ENV_MODE: raw}), ("WARN", False), raw)

    def test_off_by_default_reads_nothing_and_prints_nothing(self):
        missing = Path(self._tmp.name) / "does-not-exist"
        err = io.StringIO()
        with mock.patch.dict(os.environ, {}, clear=True), redirect_stderr(err), \
                mock.patch.object(guard, "load_sources", side_effect=AssertionError("OFF must not read")):
            d = guard.guard_post(SITE_DIRECT, self.payload("m-nobody-knows"), root=missing)
        self.assertEqual((d["mode"], d["action"]), ("OFF", "ALLOW"))
        self.assertEqual(err.getvalue(), "")

    def test_warn_logs_only_and_never_changes_payload(self):
        for model in ("m-cur", "m-nobody-knows", None):
            payload = self.payload(model)
            before, sha = copy.deepcopy(payload), canonical_sha(payload)
            err = io.StringIO()
            d = guard.guard_post(SITE_DIRECT, payload, mode="WARN", today=TODAY, root=self.root, stream=err)
            self.assertEqual(payload, before)
            self.assertEqual(canonical_sha(payload), sha)
            lines = err.getvalue().splitlines()
            self.assertEqual(len(lines), 1)
            self.assertTrue(lines[0].startswith("MODEL_ROUTE_GUARD_V1 "))
            logged = json.loads(lines[0].split(" ", 1)[1])
            self.assertEqual(logged["action"], "ALLOW" if model == "m-cur" else "WARN")
            self.assertEqual(d["action"], logged["action"])

    def test_warn_swallows_internal_errors(self):
        err = io.StringIO()
        d = guard.guard_post(SITE_DIRECT, self.payload("m-cur"), mode="WARN", root=Path(self._tmp.name) / "nope", stream=err)
        self.assertEqual((d["action"], d["reasons"]), ("WARN", [guard.GUARD_ERROR]))

    def test_enforce_blocks_before_transport(self):
        calls = []

        def fake_transport(payload):
            calls.append(payload)
            return {"ok": True}

        def send(model, **kw):
            payload = self.payload(model)
            guard.guard_post(SITE_GW, payload, mode="ENFORCE", today=TODAY, root=self.root, stream=io.StringIO(), **kw)
            return fake_transport(payload)

        cases = [("m-nobody-knows", {}, guard.UNKNOWN_MODEL), ("m-unpriced", {}, guard.NO_PRICING_PROFILE),
                 ("m-legacy", {}, guard.UNQUALIFIED_ROUTE), ("m-sol", {"task": "TASK_CUR"}, guard.HIDDEN_FALLBACK)]
        for model, kw, reason in cases:
            with self.assertRaises(guard.ModelRouteBlocked) as ctx:
                send(model, **kw)
            self.assertIn(reason, ctx.exception.decision["reasons"])
            self.assertEqual(ctx.exception.decision["action"], "BLOCK")
        with self.assertRaises(guard.ModelRouteBlocked) as ctx:
            guard.guard_post(SITE_DIRECT, self.payload("m-cur"), mode="ENFORCE", today=date(2027, 6, 1), root=self.root, stream=io.StringIO())
        self.assertIn(guard.EXPIRED_ROUTE, ctx.exception.decision["reasons"])
        self.assertEqual(calls, [])
        self.assertEqual(send("m-cur", task="TASK_CUR"), {"ok": True})
        self.assertEqual(len(calls), 1)

    def test_sol_max_effort_is_read_from_the_outgoing_payload(self):
        # Chief 7946209555 finding 2: the caller's argument was trusted although the request said something else.
        def post(reasoning, effort="max", mode="ENFORCE", **kw):
            payload = self.payload("m-max")
            if reasoning is not None:
                payload["reasoning"] = reasoning
            kw = kw or {"task": guard.SOL_MAX_RESEARCH_TASK, "override": guard.SOL_MAX_SELECTION}
            before = copy.deepcopy(payload)
            try:
                return guard.guard_post(SITE_GW, payload, mode=mode, today=TODAY, root=self.root,
                                        stream=io.StringIO(), reasoning_effort=effort, **kw)
            finally:
                self.assertEqual(payload, before)

        self.assertEqual(post({"effort": "max"})["action"], "ALLOW")
        self.assertEqual(post({"effort": "max", "context": "current_turn"})["action"], "ALLOW")
        for reasoning, effort in ((None, "max"), ({}, "max"), ({"effort": "low"}, "max"), ({"effort": None}, "max"),
                                  ({"effort": ["max"]}, "max"), ("max", "max"), (["max"], "max"),
                                  ({"effort": "MAX"}, "max"), ({"effort": "max"}, None), ({"effort": "max"}, "low"),
                                  ({"effort": "low"}, "low"), (None, None)):
            with self.subTest(reasoning=reasoning, effort=effort):
                with self.assertRaises(guard.ModelRouteBlocked) as ctx:
                    post(reasoning, effort)
                self.assertIn(guard.UNQUALIFIED_ROUTE, ctx.exception.decision["reasons"])
                self.assertEqual(post(reasoning, effort, mode="WARN")["action"], "WARN")

    def test_ordinary_registry_route_does_not_need_an_effort_match(self):
        payload = {**self.payload("m-cur"), "reasoning": {"effort": "low"}}
        d = guard.guard_post(SITE_GW, payload, task="TASK_CUR", reasoning_effort="high", mode="ENFORCE", today=TODAY,
                             root=self.root, stream=io.StringIO())
        self.assertEqual((d["action"], d["reasons"]), ("ALLOW", []))

    def test_enforce_fails_closed_on_internal_error(self):
        with self.assertRaises(guard.ModelRouteBlocked) as ctx:
            guard.guard_post(SITE_DIRECT, self.payload("m-cur"), mode="ENFORCE", root=Path(self._tmp.name) / "nope", stream=io.StringIO())
        self.assertEqual(ctx.exception.decision["reasons"], [guard.GUARD_ERROR])

    def test_enforce_needs_the_exact_env_value(self):
        for raw in ("enforce", "ENFORCE ", "1"):
            err = io.StringIO()
            with mock.patch.dict(os.environ, {guard.ENV_MODE: raw}, clear=True):
                d = guard.guard_post(SITE_DIRECT, self.payload("m-nobody-knows"), today=TODAY, root=self.root, stream=err)
            self.assertEqual(d["action"], "WARN", raw)
            self.assertIn(guard.INVALID_GUARD_MODE, d["reasons"])
        with mock.patch.dict(os.environ, {guard.ENV_MODE: "ENFORCE"}, clear=True), self.assertRaises(guard.ModelRouteBlocked):
            guard.guard_post(SITE_DIRECT, self.payload("m-nobody-knows"), today=TODAY, root=self.root, stream=io.StringIO())
        # An explicit invalid mode argument is also never ENFORCE.
        d = guard.guard_post(SITE_DIRECT, self.payload("m-nobody-knows"), mode="HARD", today=TODAY, root=self.root, stream=io.StringIO())
        self.assertEqual(d["action"], "WARN")

    def test_misspelled_enforce_is_visible_on_every_decision(self):
        # A deployment that meant ENFORCE but misspelled it is not silent: every decision line names the
        # effective mode and carries INVALID_GUARD_MODE, even when the route itself is allowed.
        for model in ("m-cur", "m-nobody-knows"):
            err = io.StringIO()
            with mock.patch.dict(os.environ, {guard.ENV_MODE: "Enforce"}, clear=True):
                guard.guard_post(SITE_DIRECT, self.payload(model), today=TODAY, root=self.root, stream=err)
            logged = json.loads(err.getvalue().splitlines()[0].split(" ", 1)[1])
            self.assertEqual(logged["mode"], "WARN", model)
            self.assertIn(guard.INVALID_GUARD_MODE, logged["reasons"], model)


# ------------------------------------------------------------------------------- NEXUS review 6248703270 findings
# Red-first controls for the exact-head review of 15a947ec: a verification date in the future, and boolean,
# negative, zero or non-finite price rates, all returned ALLOW. They must be rejected with a typed reason.
PRICE_TABLE_TEMPLATE = (
    "PRICES_PER_MILLION = {\n"
    "    'm-cur': {'input': %s, 'output': %s},\n"
    "    'm-sol': {'input': 2.0, 'output': 10.0},\n"
    "    'm-max': {'input': 2.0, 'output': 10.0},\n"
    "    'm-legacy': {'input': 2.0, 'output': 12.0},\n"
    "}\n")


class ReviewFindingsTest(SyntheticBase):
    def tree(self, tmp, **kw):
        return guard.load_sources(synthetic_tree(Path(tmp), **kw))

    def test_future_date_tolerance_is_explicit(self):
        # The verification fields are UTC calendar dates, so the tolerance is whole days. Zero: a date after
        # today's UTC date is rejected; today's date itself is accepted.
        self.assertEqual(guard.FUTURE_DATE_TOLERANCE_DAYS, 0)

    def test_future_registry_verification_date_is_rejected(self):
        for ahead in (1, 2, 400):
            with tempfile.TemporaryDirectory() as tmp:
                src = self.tree(tmp, registry_date=(TODAY + timedelta(days=ahead)).isoformat())
                d = guard.evaluate(SITE_DIRECT, "m-cur", today=TODAY, sources=src)
            self.assertEqual((d["verdict"], d["reasons"]), ("BLOCK", [guard.FUTURE_VERIFICATION_DATE]), ahead)
            self.assertTrue(any("verified_at_utc_date" in x for x in d["details"]), d["details"])
        with tempfile.TemporaryDirectory() as tmp:
            src = self.tree(tmp, registry_date=TODAY.isoformat())
            d = guard.evaluate(SITE_DIRECT, "m-cur", today=TODAY, sources=src)
        self.assertEqual((d["verdict"], d["reasons"]), ("ALLOW", []))

    def test_future_sol_max_verification_date_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = self.tree(tmp, sol_date=(TODAY + timedelta(days=1)).isoformat())
            d = guard.evaluate(SITE_BG, "m-max", today=TODAY, sources=src, **SOL_MAX)
        self.assertEqual((d["verdict"], d["reasons"]), ("BLOCK", [guard.FUTURE_VERIFICATION_DATE]))
        self.assertTrue(any("verified_utc_date" in x for x in d["details"]), d["details"])

    def test_verification_date_must_be_a_strict_iso_calendar_date(self):
        # Only the exact YYYY-MM-DD form is a verification date; timestamps, trailing text, the ISO basic form
        # and non-strings are unverifiable and count as expired.
        for bad in ("2026-09-30T00:00:00Z", "2026-09-30junk", "20260930", " 2026-09-30", "2026-9-30", "2026-02-30", 20260930, True, None):
            with tempfile.TemporaryDirectory() as tmp:
                src = self.tree(tmp, registry_date=bad)
                d = guard.evaluate(SITE_DIRECT, "m-cur", today=TODAY, sources=src)
            self.assertEqual((d["verdict"], d["reasons"]), ("BLOCK", [guard.EXPIRED_ROUTE]), repr(bad))
        # A pin review date follows the same rule.
        with tempfile.TemporaryDirectory() as tmp:
            src = self.tree(tmp, pins_extra=[{"site": "p.py", "model": "m-legacy", "reason": "OWNER_MANUAL", "review_by_utc": "2027-01-31T00:00:00Z"}])
            d = guard.evaluate("p.py", "m-legacy", today=TODAY, sources=src)
        self.assertEqual((d["verdict"], d["reasons"]), ("BLOCK", [guard.PINNED_LEGACY, guard.EXPIRED_ROUTE]))

    def test_bool_price_rates_are_rejected(self):
        # bool is an int subclass, so True/False passed an isinstance(int, float) check.
        for inp, out in (("True", "-1.0"), ("True", "0.5"), ("0.1", "False"), ("False", "False")):
            with tempfile.TemporaryDirectory() as tmp:
                src = self.tree(tmp, price_source=PRICE_TABLE_TEMPLATE % (inp, out))
                d = guard.evaluate(SITE_DIRECT, "m-cur", today=TODAY, sources=src)
            self.assertEqual((d["verdict"], d["reasons"]), ("BLOCK", [guard.INVALID_PRICING_PROFILE]), (inp, out))
            self.assertTrue(d["details"], (inp, out))

    def test_negative_zero_and_non_finite_price_rates_are_rejected(self):
        # 1e999 is a Python literal that evaluates to inf, so it can come from the gateway source text.
        for inp, out in (("-0.1", "0.5"), ("0.1", "-0.5"), ("0", "0.5"), ("0.1", "0.0"), ("0.0", "0.0"), ("-0.0", "0.5"),
                         ("1e999", "0.5"), ("0.1", "-1e999"), ("'0.1'", "0.5"), ("None", "0.5"), ("[0.1]", "0.5")):
            with tempfile.TemporaryDirectory() as tmp:
                src = self.tree(tmp, price_source=PRICE_TABLE_TEMPLATE % (inp, out))
                d = guard.evaluate(SITE_DIRECT, "m-cur", today=TODAY, sources=src)
            self.assertEqual((d["verdict"], d["reasons"]), ("BLOCK", [guard.INVALID_PRICING_PROFILE]), (inp, out))
        # NaN cannot be written as a literal; it can reach evaluate() through an in-memory sources dict.
        for bad in (float("nan"), float("inf"), -float("inf")):
            src = copy.deepcopy(self.sources)
            src["prices"]["m-cur"] = {"input": bad, "output": 0.5}
            d = guard.evaluate(SITE_DIRECT, "m-cur", today=TODAY, sources=src)
            self.assertEqual((d["verdict"], d["reasons"]), ("BLOCK", [guard.INVALID_PRICING_PROFILE]), bad)
        # Positive int and float rates stay valid.
        with tempfile.TemporaryDirectory() as tmp:
            src = self.tree(tmp, price_source=PRICE_TABLE_TEMPLATE % ("1", "0.5"))
            self.assertEqual(guard.evaluate(SITE_DIRECT, "m-cur", today=TODAY, sources=src)["verdict"], "ALLOW")

    def test_unrepresentable_integer_rates_fail_before_the_transport(self):
        # An integer AST literal can exceed float range. The existing gateway estimator
        # cannot divide such a rate into a finite invoice, even with one token.
        giant = "1" + ("0" * 400)
        payload = {"model": "m-cur", "input": "fixture"}
        orig = canonical_sha(payload)
        for inp, out in ((giant, "0.5"), ("0.1", giant)):
            with self.subTest(field="input" if inp == giant else "output"):
                with tempfile.TemporaryDirectory() as tmp:
                    root = synthetic_tree(Path(tmp), price_source=PRICE_TABLE_TEMPLATE % (inp, out))
                    stream = io.StringIO()
                    d = guard.guard_post(SITE_DIRECT, payload, mode="WARN", today=TODAY, root=root, stream=stream)
                    self.assertEqual((d["verdict"], d["action"], d["reasons"]),
                                     ("BLOCK", "WARN", [guard.INVALID_PRICING_PROFILE]))
                    self.assertEqual(len(stream.getvalue().splitlines()), 1)
                    with self.assertRaises(guard.ModelRouteBlocked) as ctx:
                        guard.guard_post(SITE_DIRECT, payload, mode="ENFORCE", today=TODAY, root=root, stream=io.StringIO())
                    self.assertEqual(ctx.exception.decision["reasons"], [guard.INVALID_PRICING_PROFILE])
        self.assertEqual(canonical_sha(payload), orig)

    def test_missing_rate_is_still_no_pricing_profile(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = self.tree(tmp, price_source="PRICES_PER_MILLION = {'m-cur': {'output': 0.5}}\n")
            d = guard.evaluate(SITE_DIRECT, "m-cur", today=TODAY, sources=src)
        self.assertEqual(d["reasons"], [guard.NO_PRICING_PROFILE])

    def test_new_rejections_are_visible_in_warn_and_block_in_enforce(self):
        calls = []
        payload = {"model": "m-cur", "input": "x"}
        cases = (
            (dict(registry_date=(TODAY + timedelta(days=3)).isoformat()), guard.FUTURE_VERIFICATION_DATE),
            (dict(price_source=PRICE_TABLE_TEMPLATE % ("True", "-1.0")), guard.INVALID_PRICING_PROFILE),
        )
        for kw, reason in cases:
            with tempfile.TemporaryDirectory() as tmp:
                root = synthetic_tree(Path(tmp), **kw)
                err = io.StringIO()
                d = guard.guard_post(SITE_DIRECT, payload, mode="WARN", today=TODAY, root=root, stream=err)
                logged = json.loads(err.getvalue().splitlines()[0].split(" ", 1)[1])
                self.assertEqual((d["action"], logged["action"]), ("WARN", "WARN"), reason)
                self.assertIn(reason, logged["reasons"])
                self.assertTrue(logged["details"], reason)
                with self.assertRaises(guard.ModelRouteBlocked) as ctx:
                    guard.guard_post(SITE_DIRECT, payload, mode="ENFORCE", today=TODAY, root=root, stream=io.StringIO())
                    calls.append(payload)
                self.assertIn(reason, str(ctx.exception))
                self.assertEqual(ctx.exception.decision["action"], "BLOCK")
        self.assertEqual(calls, [])


class RealPolicyTest(unittest.TestCase):
    """The guard against the policy files that are on main today."""

    @classmethod
    def setUpClass(cls):
        cls.sources = guard.load_sources()
        cls.registry = json.loads((ROOT / "research/api_agent/API_TASK_REGISTRY_v1.json").read_text())
        cls.verified = date.fromisoformat(cls.registry["model_refresh"]["verified_at_utc_date"])

    def test_pins_file_contract(self):
        pins = json.loads(PINS_PATH.read_text())
        self.assertEqual(pins["contract"], "MODEL_ROUTE_PINS_V1")
        self.assertEqual(pins["max_verification_age_days"], 90)
        for rel in pins["sources"].values():
            self.assertTrue((ROOT / rel).is_file(), rel)
        for pin in pins["pins"]:
            self.assertIn(pin["reason"], pins["pin_reasons"])
            self.assertTrue((ROOT / pin["site"]).is_file(), pin["site"])
        self.assertEqual(set(pins["pin_reasons"]), set(guard.PIN_REASONS))

    def test_price_table_matches_gateway_and_ignores_monkeypatch(self):
        spec = importlib.util.spec_from_file_location("api_gateway_for_guard_test", ROOT / "scripts/api_agent/api_gateway.py")
        gw = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(gw)
        self.assertEqual(self.sources["prices"], gw.PRICES_PER_MILLION)
        with mock.patch.dict(gw.PRICES_PER_MILLION, {"m-injected": {"input": 0.0, "output": 0.0}}):
            d = guard.evaluate(SITE_DIRECT, "m-injected", today=self.verified, sources=guard.load_sources())
        self.assertIn(guard.NO_PRICING_PROFILE, d["reasons"])

    def test_every_registry_task_is_allowed_inside_the_window(self):
        today = self.verified + timedelta(days=69)  # 2026-12-08
        for task, cfg in self.registry["tasks"].items():
            d = guard.evaluate(SITE_GW, cfg["model"], task=task, today=today, sources=self.sources)
            self.assertEqual((d["verdict"], d["reasons"]), ("ALLOW", []), task)

    def test_every_registry_route_expires_after_90_days(self):
        today = self.verified + timedelta(days=91)  # 2026-12-30
        for task, cfg in self.registry["tasks"].items():
            d = guard.evaluate(SITE_GW, cfg["model"], task=task, today=today, sources=self.sources)
            self.assertIn(guard.EXPIRED_ROUTE, d["reasons"], task)

    def test_legacy_readback_ids_are_unqualified_for_new_posts(self):
        latest = set(self.registry["model_refresh"]["latest_verified_ids"].values())
        legacy = [m for m in self.sources["prices"] if m not in latest and m not in
                  {r["id"] for r in self.sources["sol_max"]["available_verified_sol_models"]}]
        self.assertTrue(legacy)
        for model in legacy:
            d = guard.evaluate(SITE_DIRECT, model, today=self.verified, sources=self.sources)
            self.assertIn(guard.UNQUALIFIED_ROUTE, d["reasons"], model)

    def test_sol_max_selection_at_gateway_is_declared_not_hidden(self):
        task = guard.SOL_MAX_RESEARCH_TASK
        selected = self.sources["sol_max"]["required_new_max_model"]
        historical = self.registry["tasks"][task]["model"]
        today = date(2026, 12, 8)
        cases = [
            (selected, task, "max", True, "ALLOW"),
            (historical, task, "max", True, "BLOCK"),
            (selected, "SENIOR_REPAIR_AUDIT", "max", True, "BLOCK"),
            (selected, None, "max", True, "BLOCK"),
            (selected, task, None, True, "BLOCK"),
            (historical, task, "high", False, "ALLOW"),
        ]
        for model, case_task, effort, override, verdict in cases:
            with self.subTest(model=model, task=case_task, effort=effort):
                d = guard.evaluate(
                    SITE_GW, model, task=case_task, declared_model=historical,
                    override=guard.SOL_MAX_SELECTION if override else None,
                    reasoning_effort=effort, today=today, sources=self.sources,
                )
                self.assertEqual(d["verdict"], verdict)
                if verdict == "BLOCK":
                    self.assertIn(guard.UNQUALIFIED_ROUTE, d["reasons"])

    def test_nexus_review_controls_on_real_policy_files(self):
        # The two offline controls from NEXUS review 6248703270, on a copy of the real sources: each was ALLOW.
        task, cfg = next(iter(self.registry["tasks"].items()))
        today = self.verified + timedelta(days=69)  # 2026-12-08
        self.assertEqual(guard.evaluate(SITE_GW, cfg["model"], task=task, today=today, sources=self.sources)["verdict"], "ALLOW")
        future = copy.deepcopy(self.sources)
        future["registry"]["model_refresh"]["verified_at_utc_date"] = (today + timedelta(days=30)).isoformat()
        d = guard.evaluate(SITE_GW, cfg["model"], task=task, today=today, sources=future)
        self.assertEqual((d["verdict"], d["reasons"]), ("BLOCK", [guard.FUTURE_VERIFICATION_DATE]))
        rates = copy.deepcopy(self.sources)
        rates["prices"][cfg["model"]] = {"input": True, "output": -1.0}
        d = guard.evaluate(SITE_GW, cfg["model"], task=task, today=today, sources=rates)
        self.assertEqual((d["verdict"], d["reasons"]), ("BLOCK", [guard.INVALID_PRICING_PROFILE]))

    def test_every_real_price_rate_is_a_finite_positive_number(self):
        for model, row in self.sources["prices"].items():
            for key in ("input", "output"):
                self.assertIn(type(row[key]), (int, float), (model, key))
                self.assertGreater(row[key], 0, (model, key))
            self.assertIsNone(guard._price_problem(row), model)

    def test_known_findings_are_caught(self):
        today = date(2026, 12, 8)
        # openai_sol_token_benchmark.py default id is not a catalog class id and has no price.
        d = guard.evaluate("scripts/api_agent/openai_sol_token_benchmark.py", "gpt-5.6", today=today, sources=self.sources)
        self.assertEqual(d["verdict"], "BLOCK")
        self.assertIn(guard.UNKNOWN_MODEL, d["reasons"])
        # api_gateway.py prices after the POST: an unknown task model is now classified before it.
        d = guard.evaluate(SITE_GW, "gpt-9-luna", task="DAILY_DIRECTOR_SHADOW", today=today, sources=self.sources)
        self.assertEqual(d["verdict"], "BLOCK")
        self.assertTrue({guard.UNKNOWN_MODEL, guard.NO_PRICING_PROFILE, guard.HIDDEN_FALLBACK} <= set(d["reasons"]))
        # meme_alpha_runtime.py prices an unknown model at 0.0; the guard reports it unpriced.
        d = guard.evaluate("scripts/api_agent/meme_alpha_runtime.py", "gpt-9-luna", today=today, sources=self.sources)
        self.assertIn(guard.NO_PRICING_PROFILE, d["reasons"])
        # PDLT's frozen model is pinned until its review date, then expires.
        pdlt = "scripts/api_agent/pdlt_gateway.py"
        model = json.loads((ROOT / "research/experiments/pdlt_v1_1/PDLT_CONFIG_v1_1.json").read_text())["openai"]["forward_model"]
        self.assertEqual(guard.evaluate(pdlt, model, today=today, sources=self.sources)["reasons"], [guard.PINNED_LEGACY])
        self.assertIn(guard.EXPIRED_ROUTE, guard.evaluate(pdlt, model, today=date(2027, 3, 9), sources=self.sources)["reasons"])


class GuardModuleHygieneTest(unittest.TestCase):
    def test_stdlib_only_and_no_network_imports(self):
        tree = ast.parse(GUARD_PATH.read_text())
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported |= {a.name.split(".")[0] for a in node.names}
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module.split(".")[0])
        imported.discard("__future__")
        self.assertTrue(imported <= set(sys.stdlib_module_names), imported)
        self.assertFalse(imported & {"socket", "urllib", "http", "ssl", "requests", "subprocess"}, imported)

    def test_no_model_ids_in_guard_source(self):
        spec = importlib.util.spec_from_file_location("d2_ratchet", ROOT / "tests/api_agent/test_hardcoded_model_id_ratchet.py")
        d2 = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(d2)
        text = GUARD_PATH.read_text()
        self.assertEqual(d2.ids_in_text(text), set())
        self.assertEqual(d2.legacy_tokens_in_text(text), set())


# ------------------------------------------------------------------------------------------------ POST inventory
# A model POST site is a scripts/**/*.py file that names api.openai.com and builds a urllib Request with a body
# (data= or a second positional argument), or calls a .post(...) / HTTPSConnection client. GET-only readers
# (catalog, response collection) are not POST sites.
POST_SITE_BASELINE = 19
EXPECTED_POST_SITES = frozenset({
    "scripts/api_agent/adaptive_decision_miss_auditor.py",
    "scripts/api_agent/adaptive_evidence_gap_auditor.py",
    "scripts/api_agent/api_gateway.py",
    "scripts/api_agent/evidence_gap_validation_auditor.py",
    "scripts/api_agent/manual_astra_task2_high_v1.py",
    "scripts/api_agent/manual_astra_task2_realdata_v2.py",
    "scripts/api_agent/mcp_research_gateway.py",
    "scripts/api_agent/meme_alpha_moonshot_sentinel.py",
    "scripts/api_agent/meme_alpha_runtime.py",
    "scripts/api_agent/openai_sol_token_benchmark.py",
    "scripts/api_agent/pdlt_gateway.py",
    "scripts/api_agent/recoverable_responses_v1.py",
    "scripts/api_agent/s1_sol_max_patch_execution.py",
    "scripts/api_agent/sol_max_elite_transport.py",
    "scripts/cycle_navigator/build_internal_precision.py",
    "scripts/cycle_navigator/build_weekly_cycle_navigator.py",
    "scripts/cycle_navigator/daily_path_recovery.py",
    "scripts/experiments/ai_compiler_vs_policy_e2.py",
    "scripts/learning/shadow_compass_v2.py",
})
# Shrink-only: remove a site here in the same PR that wires the guard into it. A new unguarded site fails.
KNOWN_UNGUARDED_POST_SITES = frozenset(EXPECTED_POST_SITES)
GUARD_CALL_MARKERS = ("model_route_guard_v1", "guard_post")


def post_sites(root: Path) -> set[str]:
    found = set()
    for path in sorted((root / "scripts").glob("**/*.py")):
        text = path.read_text(errors="replace")
        if "api.openai.com" not in text:
            continue
        try:
            tree = ast.parse(text)
        except SyntaxError:
            found.add(path.relative_to(root).as_posix())  # unreadable: treat as a site, fail closed
            continue
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            f = node.func
            name = f.attr if isinstance(f, ast.Attribute) else (f.id if isinstance(f, ast.Name) else None)
            body = len(node.args) >= 2 or any(k.arg == "data" for k in node.keywords)
            if (name == "Request" and body) or name in ("post", "HTTPSConnection") or (name == "urlopen" and body):
                found.add(path.relative_to(root).as_posix())
                break
    return found


def guarded(root: Path, rel: str) -> bool:
    text = (root / rel).read_text(errors="replace")
    return all(marker in text for marker in GUARD_CALL_MARKERS)


class PostSiteInventoryTest(unittest.TestCase):
    def test_inventory_matches_main(self):
        sites = post_sites(ROOT)
        self.assertTrue(EXPECTED_POST_SITES <= sites, sorted(EXPECTED_POST_SITES - sites))
        unguarded = {s for s in sites if not guarded(ROOT, s)}
        self.assertEqual(sorted(unguarded - KNOWN_UNGUARDED_POST_SITES), [],
                         "new unguarded model POST site: call model_route_guard_v1.guard_post before the POST")
        self.assertEqual(sorted(KNOWN_UNGUARDED_POST_SITES - unguarded), [],
                         "stale entry: the site is guarded or gone, remove it from KNOWN_UNGUARDED_POST_SITES")
        self.assertLessEqual(len(KNOWN_UNGUARDED_POST_SITES), POST_SITE_BASELINE)
        self.assertTrue(KNOWN_UNGUARDED_POST_SITES <= EXPECTED_POST_SITES)

    def test_detector_flags_a_new_unguarded_site_and_skips_get_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "scripts/x").mkdir(parents=True)
            (root / "scripts/x/new_post.py").write_text(
                "import urllib.request\nreq = urllib.request.Request('https://api.openai.com/v1/responses', data=b'{}', method='POST')\n")
            (root / "scripts/x/get_only.py").write_text(
                "import urllib.request\nreq = urllib.request.Request('https://api.openai.com/v1/models', headers={})\n")
            (root / "scripts/x/client_post.py").write_text("import requests\nrequests.post('https://api.openai.com/v1/responses')\n")
            (root / "scripts/x/guarded_post.py").write_text(
                "import urllib.request\nmodel_route_guard_v1 = None\nmodel_route_guard_v1.guard_post('s', {})\n"
                "req = urllib.request.Request('https://api.openai.com/v1/responses', b'{}')\n")
            sites = post_sites(root)
            self.assertEqual(sites, {"scripts/x/new_post.py", "scripts/x/client_post.py", "scripts/x/guarded_post.py"})
            self.assertEqual({s for s in sites if not guarded(root, s)}, {"scripts/x/new_post.py", "scripts/x/client_post.py"})


if __name__ == "__main__":
    unittest.main()

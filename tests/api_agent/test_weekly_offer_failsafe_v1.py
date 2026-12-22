"""Chief #212/7750519932: Sol first, Terra only after a Sol refusal proven before any POST, otherwise no inference.

At most one inference and one publication per frozen week. Covers the offer selector (cohort gate, both budget fences,
exact counts, the two admitted fallback triggers and every no-inference path), the live gateway's decision binding
(zero POST without the decision, on a tampered decision, a reused Sol reservation or drift), the durable write-ahead
marker on main (counted by both guards, re-checked against main, released only for the same run and exact request),
the honest no-inference receipt and publication status, and the force-reissue and publication guards.
Offline: the provider count, model listing and POST are replaced in-process; any real network call fails the test.
"""
from __future__ import annotations

import contextlib
import hashlib
import importlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"
REGISTRY = ROOT / "research/api_agent/API_TASK_REGISTRY_v1.json"
WORKFLOW = ROOT / ".github/workflows/weekly-api-calibration-shadow.yml"
TASK = "WEEKLY_CALIBRATION_SHADOW"
WEEK_DIR = "research/master_monday_preflight/frozen/2026/W51"
FREEZE_SHA = "ab" * 32
COHORT = {"contract": "CALIBRATION_COHORT_ELIGIBILITY_v1", "status": "APPLIED", "filter_applied": True,
          "lanes": {"compass_learning": {"status": "EVALUABLE", "admitted_row_count": 3}}}
for path in (str(SCRIPTS), str(SCRIPTS / "master_monday")):
    if path not in sys.path:
        sys.path.insert(0, path)
import weekly_publication_idempotency as I  # noqa: E402


def _sel():
    return importlib.import_module("api_agent.weekly_offer_selector_v1")


def _canon(value) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode()


def _post_ok(sent):
    def fake_post(api_key, payload, timeout_seconds=180):
        sent.append(payload)
        return {"id": f"resp-{len(sent)}", "usage": {"input_tokens": 900, "output_tokens": 50}, "output_text": "{}"}
    return fake_post


def _counter(sol_tokens=1000, terra_tokens=1000, fail_for=()):
    calls = []

    def count(api_key, body, timeout_seconds=60):
        calls.append(body["model"])
        if body["model"] in fail_for:
            raise OSError("count endpoint unavailable")
        return sol_tokens if "sol" in body["model"] else terra_tokens
    return count, calls


class Fixture:
    """A repository root with its own receipts and liability ledger, plus the frozen inputs the workflow builds."""

    def __init__(self, tmp: Path, context: dict | None = None, ledger_rows=None):
        self.root = tmp / "repo"
        (self.root / "research/api_agent/outputs/weekly").mkdir(parents=True)
        (self.root / "research/api_agent/coordination").mkdir(parents=True)
        shutil.copy(REGISTRY, self.root / "research/api_agent/API_TASK_REGISTRY_v1.json")
        self.ledger(ledger_rows or [])
        self.run = tmp / "runtime"
        self.run.mkdir()
        self.registry = self.root / "research/api_agent/API_TASK_REGISTRY_v1.json"
        self.prompt = self.run / "prompt.txt"
        self.prompt.write_text("weekly prompt")
        self.context = self.run / "context.json"
        self.context.write_text(json.dumps(context if context is not None else
                                           {"daily_director_count": 6, "calibration_cohort": COHORT, "note": "w51",
                                            "freeze_sha256": FREEZE_SHA}))
        self.freeze = self.run / "freeze.json"
        self.freeze.write_text(json.dumps({"iso_year": 2026, "iso_week": 51, "freeze_sha256": FREEZE_SHA}))
        self.offer = self.run / "offer"
        self.pending = tmp / "no-pending-root"

    def ledger(self, rows):
        (self.root / "research/api_agent/coordination/API_PENDING_BILLING_RISK_V1.json").write_text(json.dumps({
            "contract": "API_PENDING_BILLING_RISK_V1", "no_retry_original_ids": True,
            "requires_reconciliation_before_releasing_reserve": True, "unresolved": rows}))

    def spend(self, name: str, usd: float, task: str = TASK):
        """A priced, reconciled weekly receipt in the current month (Terra output tokens at USD 5 per million)."""
        tokens = round(usd / 5.0 * 1_000_000)
        (self.root / "research/api_agent/outputs" / name).write_text(json.dumps({
            "contract": "API_AGENT_RECEIPT_v3", "task": task, "model": "gpt-6.1-terra", "request_hash": "c" * 64,
            "response_id": f"resp-{name}", "response_ids": [f"resp-{name}"], "input_tokens": 0, "output_tokens": tokens,
            "estimated_cost_usd": tokens * 5.0 / 1_000_000, "created_unix": int(time.time()), "status": "PASS"}))

    def select_argv(self, lane="15.0", monthly="40"):
        return ["select", "--registry", str(self.registry), "--prompt-file", str(self.prompt),
                "--context-file", str(self.context), "--freeze-file", str(self.freeze), "--output-dir", str(self.offer),
                "--repo-root", str(self.root), "--pending-ledger-root", str(self.pending),
                "--lane-cap-usd", lane, "--monthly-hard-stop-usd", monthly]

    def decision(self) -> dict:
        return json.loads((self.offer / "OFFER_DECISION.json").read_text())

    def week(self) -> Path:
        return self.root / "research/api_agent/outputs/weekly/2026/W51"


class SelectorBase(unittest.TestCase):
    def setUp(self):
        self.sel = _sel()
        self.g = self.sel.gateway
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        patches = [
            mock.patch.object(self.g.urllib.request, "urlopen", side_effect=AssertionError("no network in tests")),
            mock.patch.object(self.g, "fetch_available_models", return_value=["gpt-6.2-sol", "gpt-6.1-terra"]),
            mock.patch.dict(os.environ, {"OPENAI_API_KEY": "test-placeholder"}),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        for key in ("GITHUB_ACTIONS", "GITHUB_RUN_ATTEMPT", "GITHUB_RUN_ID", "GITHUB_WORKFLOW"):
            os.environ.pop(key, None)
        # One run: the selector, the marker and the live gateway all see the same run id and first attempt.
        os.environ.update({"GITHUB_RUN_ID": "777", "GITHUB_RUN_ATTEMPT": "1"})
        self.post = mock.patch.object(self.g, "call_api", side_effect=AssertionError("POST must not happen"))
        self.post_mock = self.post.start()
        self.addCleanup(self.post.stop)

    def fixture(self, **kw) -> Fixture:
        return Fixture(self.tmp, **kw)

    def select(self, f: Fixture, count=None, **caps) -> dict:
        counter, calls = count or _counter()
        out = io.StringIO()
        with mock.patch.object(self.g, "count_input_tokens", side_effect=counter), contextlib.redirect_stdout(out):
            self.sel.main(f.select_argv(**caps))
        outputs = dict(line.split("=", 1) for line in out.getvalue().splitlines() if "=" in line)
        return {"outputs": outputs, "decision": f.decision(), "counted": calls}

    def reserve_of(self, f: Fixture, offer: str) -> float:
        out_dir = self.tmp / f"quote-{offer}"
        ok, _, reason = self.sel.run_main(self.g.main, ["--task", TASK, "--registry", f.registry, "--prompt-file", f.prompt,
                                                        "--context-file", f.context, "--output-dir", out_dir,
                                                        "--intended-write-prefix", "research/api_agent/outputs/weekly/",
                                                        "--offer", offer, "--quote-only"])
        self.assertTrue(ok, reason)
        return json.loads((out_dir / "quote.json").read_text())["reserved_usd"]

    def bind_marker(self, decision: Path, run_id="777", run_attempt="1", **override) -> Path:
        """A durable write-ahead marker exactly as the selector's marker step writes it, bound to these decision bytes.
        Keyword overrides replace single durable_write_ahead fields, to isolate each binding."""
        raw = decision.read_bytes()
        d = json.loads(raw)
        chosen = d.get("chosen") if isinstance(d.get("chosen"), dict) else {}
        ahead = {"contract": "WEEKLY_INFERENCE_WRITE_AHEAD_v1", "week": d.get("week"), "run_id": run_id,
                 "run_attempt": run_attempt, "freeze_sha256": d.get("freeze_sha256"),
                 "decision_sha256": hashlib.sha256(raw).hexdigest(), "reservation_sha256": chosen.get("reservation_sha256")}
        ahead.update(override)
        path = self.tmp / f"marker-{len(list(self.tmp.iterdir()))}.json"
        path.write_bytes(_canon({"contract": "API_AGENT_RECEIPT_v3", "task": TASK, "model": chosen.get("model"),
                                 "offer": chosen.get("offer"), "request_hash": chosen.get("request_sha256"),
                                 "status": "BLOCKED_USAGE_UNRECONCILED", "durable_write_ahead": ahead}))
        return path

    def live(self, f: Fixture, offer: str, reservation: Path, reserved: str, decision: Path | None, sent: list,
             marker: Path | str | None = "bound"):
        out = self.tmp / f"api-{offer}-{len(list(self.tmp.iterdir()))}"
        argv = ["--task", TASK, "--registry", f.registry, "--prompt-file", f.prompt, "--context-file", f.context,
                "--output-dir", out, "--intended-write-prefix", "research/api_agent/outputs/weekly/", "--offer", offer,
                "--reservation", reservation, "--reserved-usd", reserved]
        if decision is not None:
            argv += ["--offer-decision", decision]
        if marker == "bound":
            marker = self.bind_marker(decision) if decision is not None and decision.is_file() else None
        if marker is not None:
            argv += ["--write-ahead-marker", marker]
        counter, _ = _counter()
        with mock.patch.object(self.g, "count_input_tokens", side_effect=counter), \
                mock.patch.object(self.g, "call_api", side_effect=_post_ok(sent)):
            self.sel.run_main(self.g.main, argv)  # a blocked run exits non-zero after writing its receipt
        return json.loads((out / "receipt.json").read_text())


class SelectorTests(SelectorBase):
    def test_sol_that_fits_is_the_one_selected_offer(self):
        f = self.fixture()
        r = self.select(f)
        d = r["decision"]
        self.assertEqual((d["decision"], r["outputs"]["offer"]), ("PRIMARY", "primary"))
        self.assertEqual(d["chosen"]["model"], "gpt-6.2-sol")
        self.assertEqual(r["counted"], ["gpt-6.2-sol"])  # Terra is never even counted
        self.assertIsNone(d["fallback"])
        self.assertEqual(self.post_mock.call_count, 0)  # selection is never an inference
        self.assertEqual(d["chosen"]["reservation_sha256"], hashlib.sha256(Path(d["chosen"]["reservation_path"]).read_bytes()).hexdigest())

    def test_a_valid_sol_count_above_the_cap_selects_terra_with_zero_post(self):
        f = self.fixture()
        r = self.select(f, count=_counter(sol_tokens=5_000_000))
        d = r["decision"]
        self.assertEqual(d["decision"], "FALLBACK")
        self.assertEqual(d["primary"]["trigger"], "PRIMARY_COUNT_ABOVE_SINGLE_REQUEST_CAP")
        self.assertIs(d["primary"]["post_attempted"], False)
        self.assertEqual(d["chosen"]["model"], "gpt-6.1-terra")
        self.assertNotEqual(d["chosen"]["reservation_sha256"], d["primary"]["reservation_sha256"])
        self.assertEqual(r["counted"], ["gpt-6.2-sol", "gpt-6.1-terra"])
        self.assertEqual(d["fallback"]["fence"]["status"], "PASS")  # Terra passed both fences again
        self.assertEqual(self.post_mock.call_count, 0)

    def test_a_clean_budget_refusing_only_the_sol_reservation_size_selects_terra(self):
        f = self.fixture()
        sol, terra = self.reserve_of(f, "primary"), self.reserve_of(f, "fallback")
        self.assertLess(terra, sol)
        lane = f"{(sol + terra) / 2:.8f}"
        d = self.select(f, lane=lane)["decision"]
        self.assertEqual(d["decision"], "FALLBACK")
        self.assertEqual(d["primary"]["trigger"], "PRIMARY_RESERVATION_ABOVE_REMAINING_BUDGET")
        self.assertEqual(d["primary"]["fence"]["status"], "SIZE_ONLY")
        self.assertEqual(d["fallback"]["fence"]["status"], "PASS")
        self.assertNotIn("count_result", d["primary"])  # a refused reservation is never counted

    def test_unknown_or_conflicting_spend_is_no_inference_never_a_fallback(self):
        cases = {
            "unreadable receipt": lambda f: (f.root / "research/api_agent/outputs/bad.json").write_text("{not json"),
            "invalid cost": lambda f: (f.root / "research/api_agent/outputs/bad.json").write_text(json.dumps(
                {"contract": "API_AGENT_RECEIPT_v3", "task": TASK, "estimated_cost_usd": "unknown", "created_unix": 1})),
            "unattributed native liability": lambda f: f.ledger([{
                "run_id": "41870364609", "created_month_utc": "2026-12", "status": "POST_OUTCOME_UNKNOWN",
                "lower_usd": 0, "upper_usd": 3, "basis": "Native original per-request governed USD3 ceiling, never retry.",
                "source": "https://github.com/Donh91/Investering-Framework-Archive-v1/actions/runs/41870364609"}]),
        }
        for name, damage in cases.items():
            with self.subTest(name):
                shutil.rmtree(self.tmp)
                self.tmp.mkdir()
                f = self.fixture()
                damage(f)
                r = self.select(f, count=_counter(sol_tokens=5_000_000))
                d = r["decision"]
                self.assertEqual(d["decision"], "NO_INFERENCE")
                self.assertEqual(d["reasons"], ["BUDGET_EVIDENCE_BLOCKED_AT_ZERO_RESERVE"])
                self.assertEqual((r["counted"], d["fallback"]), ([], None))

    def test_a_failed_count_a_missing_key_or_an_unexplained_refusal_is_no_inference(self):
        def above_reservation(f):
            sol = self.reserve_of(f, "primary")
            price = self.g.PRICES_PER_MILLION["gpt-6.2-sol"]["input"]
            return _counter(sol_tokens=int((sol + 0.05) / price * 1_000_000))
        cases = {
            "count failed": (lambda f: _counter(fail_for=("gpt-6.2-sol",)), {}, "PRIMARY_TOKEN_COUNT_FAILED:OSError"),
            "no key": (lambda f: _counter(), {"OPENAI_API_KEY": ""}, "PRIMARY_TOKEN_COUNT_FAILED:OPENAI_API_KEY_missing"),
            "above reservation, not above cap": (above_reservation, {}, "PRIMARY_TOKEN_COUNT_UPPER_ABOVE_RESERVATION"),
        }
        for name, (count, env, reason) in cases.items():
            with self.subTest(name):
                shutil.rmtree(self.tmp)
                self.tmp.mkdir()
                f = self.fixture()
                with mock.patch.dict(os.environ, env):
                    if env.get("OPENAI_API_KEY") == "":
                        del os.environ["OPENAI_API_KEY"]
                    d = self.select(f, count=count(f))["decision"]
                self.assertEqual((d["decision"], d["reasons"]), ("NO_INFERENCE", [reason]))
                self.assertIsNone(d["fallback"])

    def test_a_refused_terra_is_no_inference(self):
        f = self.fixture()
        terra = self.reserve_of(f, "fallback")
        d = self.select(f, lane=f"{terra / 2:.8f}")["decision"]  # clean evidence, both reservations too large
        self.assertEqual(d["decision"], "NO_INFERENCE")
        self.assertEqual(d["reasons"], ["PRIMARY_RESERVATION_ABOVE_REMAINING_BUDGET", "FALLBACK_BUDGET_REFUSED"])
        shutil.rmtree(self.tmp)
        self.tmp.mkdir()
        f = self.fixture()
        d = self.select(f, count=_counter(sol_tokens=5_000_000, fail_for=("gpt-6.1-terra",)))["decision"]
        self.assertEqual(d["reasons"], ["PRIMARY_COUNT_ABOVE_SINGLE_REQUEST_CAP", "FALLBACK_TOKEN_COUNT_FAILED:OSError"])
        self.assertIsNone(d["chosen"])

    def test_an_unapproved_cohort_is_no_inference_before_any_quote(self):
        cases = {"COHORT_GATE_ABSENT": {}, "COHORT_NOT_APPLIED": {**COHORT, "status": "REGISTRY_INVALID_FAIL_CLOSED"},
                 "COHORT_EMPTY": {**COHORT, "lanes": {"compass_learning": {"status": "NOT_EVALUABLE"}}}}
        for reason, cohort in cases.items():
            with self.subTest(reason):
                shutil.rmtree(self.tmp)
                self.tmp.mkdir()
                context = {"daily_director_count": 6, **({"calibration_cohort": cohort} if cohort else {})}
                f = self.fixture(context=context)
                r = self.select(f)
                self.assertEqual((r["decision"]["decision"], r["decision"]["reasons"]), ("NO_INFERENCE", [reason]))
                self.assertEqual(r["counted"], [])
                self.assertFalse((f.offer / "primary").exists())

    def test_a_prior_marker_or_a_rerun_attempt_is_no_inference(self):
        f = self.fixture()
        f.week().mkdir(parents=True)
        (f.week() / "INFERENCE_WRITE_AHEAD_RECEIPT.json").write_text("{}")
        self.assertEqual(self.select(f)["decision"]["reasons"], ["PRIOR_INFERENCE_MARKER_PRESENT"])
        (f.week() / "INFERENCE_WRITE_AHEAD_RECEIPT.json").unlink()
        with mock.patch.dict(os.environ, {"GITHUB_ACTIONS": "true", "GITHUB_RUN_ATTEMPT": "2"}):
            r = self.select(f)
        self.assertEqual(r["decision"]["reasons"], ["RUN_ATTEMPT_NOT_FIRST_PRIOR_ATTEMPT_MAY_HAVE_SENT"])
        self.assertEqual(r["counted"], [])


class LiveGatewayTests(SelectorBase):
    def _fallback(self):
        f = self.fixture()
        d = self.select(f, count=_counter(sol_tokens=5_000_000))["decision"]
        return f, d

    def test_terra_posts_once_only_with_the_decision_that_proves_sol_was_never_sent(self):
        f, d = self._fallback()
        chosen = d["chosen"]
        sent: list = []
        receipt = self.live(f, "fallback", Path(chosen["reservation_path"]), chosen["reserved_usd"], f.offer / "OFFER_DECISION.json", sent)
        self.assertEqual((len(sent), sent[0]["model"]), (1, "gpt-6.1-terra"))
        self.assertEqual((receipt["response_ids"], receipt["offer"], receipt["request_hash"]), (["resp-1"], "fallback", chosen["request_sha256"]))
        self.assertEqual(receipt["reservation_check"]["result"], "VERIFIED")
        self.assertEqual(sent[0]["reasoning"]["effort"], "medium")
        self.assertEqual(sent[0]["max_output_tokens"], 3000)

    def test_terra_without_a_valid_fallback_decision_sends_nothing(self):
        f, d = self._fallback()
        chosen = d["chosen"]
        path = f.offer / "OFFER_DECISION.json"
        good = json.loads(path.read_text())
        tampered = {
            "OFFER_DECISION_MISSING": None,
            "OFFER_DECISION_NOT_FALLBACK": {**good, "decision": "PRIMARY"},
            "OFFER_DECISION_PRIMARY_NOT_PROVEN_UNSENT": {**good, "primary": {**good["primary"], "post_attempted": True}},
            "OFFER_DECISION_PRIMARY_NOT_PROVEN_UNSENT ": {**good, "primary": {**good["primary"], "trigger": "TRANSPORT_TIMEOUT"}},
            "OFFER_DECISION_BINDING_MISMATCH": {**good, "bindings": {**good["bindings"], "context_sha256": "0" * 64}},
            "OFFER_DECISION_RESERVATION_MISMATCH": {**good, "chosen": {**chosen, "reservation_sha256": "0" * 64}},
            "OFFER_DECISION_REQUEST_MISMATCH": {**good, "chosen": {**chosen, "request_sha256": "0" * 64}},
        }
        for reason, value in tampered.items():
            with self.subTest(reason.strip()):
                bad = f.offer / "tampered.json"
                if value is not None:
                    bad.write_text(json.dumps(value))
                sent: list = []
                receipt = self.live(f, "fallback", Path(chosen["reservation_path"]), chosen["reserved_usd"],
                                    bad if value is not None else None, sent)
                self.assertEqual(sent, [])
                self.assertEqual(receipt["blocked_reason"], reason.strip())
                self.assertEqual(receipt["estimated_cost_usd"], 0.0)

    def test_a_sol_reservation_can_never_be_spent_by_terra_and_drift_blocks(self):
        f, d = self._fallback()
        primary_quote = f.offer / "primary/quote.json"
        sent: list = []
        receipt = self.live(f, "fallback", primary_quote, d["primary"]["reserved_usd"], f.offer / "OFFER_DECISION.json", sent)
        self.assertEqual((sent, receipt["blocked_reason"]), ([], "RESERVATION_MISMATCH:offer"))
        chosen = d["chosen"]
        f.context.write_text(json.dumps({"daily_director_count": 6, "calibration_cohort": COHORT, "note": "changed"}))
        receipt = self.live(f, "fallback", Path(chosen["reservation_path"]), chosen["reserved_usd"], f.offer / "OFFER_DECISION.json", sent)
        self.assertEqual((sent, receipt["blocked_reason"]), ([], "RESERVATION_MISMATCH:context_sha256"))

    def test_the_primary_decision_binds_the_exact_request_too(self):
        f = self.fixture()
        d = self.select(f)["decision"]
        chosen = d["chosen"]
        path = f.offer / "OFFER_DECISION.json"
        sent: list = []
        receipt = self.live(f, "primary", Path(chosen["reservation_path"]), chosen["reserved_usd"], path, sent)
        self.assertEqual((len(sent), receipt["offer"], receipt["model"]), (1, "primary", "gpt-6.2-sol"))
        path.write_text(json.dumps({**d, "chosen": {**chosen, "model": "gpt-6.3-sol"}}))
        sent = []
        receipt = self.live(f, "primary", Path(chosen["reservation_path"]), chosen["reserved_usd"], path, sent)
        self.assertEqual((sent, receipt["blocked_reason"]), ([], "OFFER_DECISION_REQUEST_MISMATCH"))

    def test_a_transport_failure_holds_the_reservation_and_never_sends_again(self):
        f = self.fixture()
        chosen = self.select(f)["decision"]["chosen"]
        attempts = []

        def boom(api_key, payload, timeout_seconds=180):
            attempts.append(payload)
            raise TimeoutError("read timed out")
        out = self.tmp / "api-timeout"
        argv = ["--task", TASK, "--registry", f.registry, "--prompt-file", f.prompt, "--context-file", f.context,
                "--output-dir", out, "--intended-write-prefix", "research/api_agent/outputs/weekly/",
                "--reservation", chosen["reservation_path"], "--reserved-usd", chosen["reserved_usd"],
                "--offer-decision", f.offer / "OFFER_DECISION.json",
                "--write-ahead-marker", self.bind_marker(f.offer / "OFFER_DECISION.json")]
        counter, _ = _counter()
        with mock.patch.object(self.g, "count_input_tokens", side_effect=counter), \
                mock.patch.object(self.g, "call_api", side_effect=boom):
            self.sel.run_main(self.g.main, argv)
        receipt = json.loads((out / "receipt.json").read_text())
        self.assertEqual(len(attempts), 1)
        self.assertEqual(receipt["usage_reconciliation"]["held_exposure_usd"], float(chosen["reserved_usd"]))


class LiveBoundaryBindingTests(SelectorBase):
    """Archive #2492/7786582610 fix 1 (review #212/7786119141): at the live boundary the decision must be this run's,
    its primary refusal must be substantively proven, and it must be the exact decision the durable marker holds.
    Each failure sends nothing and costs nothing; the one-fallback and held-liability controls stay positive."""

    def fixture(self, **kw) -> Fixture:
        return Fixture(Path(tempfile.mkdtemp(dir=self.tmp)), **kw)  # several independent weeks in one test

    def _size_only(self):
        f = self.fixture()
        sol, terra = self.reserve_of(f, "primary"), self.reserve_of(f, "fallback")
        d = self.select(f, lane=f"{(sol + terra) / 2:.8f}")["decision"]
        self.assertEqual(d["primary"]["trigger"], "PRIMARY_RESERVATION_ABOVE_REMAINING_BUDGET")
        return f, d

    def _refused(self, f, d, value, expected, offer="fallback", marker="bound", env=None):
        path = f.offer / "tampered.json"
        path.write_bytes(_canon(value))
        chosen = d["chosen"]
        sent: list = []
        with mock.patch.dict(os.environ, env or {}):
            receipt = self.live(f, offer, Path(chosen["reservation_path"]), chosen["reserved_usd"], path, sent, marker=marker)
        self.assertEqual(sent, [])
        self.assertEqual(receipt["blocked_reason"], expected)
        self.assertEqual(receipt["estimated_cost_usd"], 0.0)

    def test_both_admitted_fallback_triggers_still_post_exactly_once(self):
        for name, make in (("count above cap", lambda: self._fallback_count()), ("size only", self._size_only)):
            with self.subTest(name):
                f, d = make()
                chosen = d["chosen"]
                sent: list = []
                receipt = self.live(f, "fallback", Path(chosen["reservation_path"]), chosen["reserved_usd"],
                                    f.offer / "OFFER_DECISION.json", sent)
                self.assertEqual((len(sent), receipt["offer"], receipt["request_hash"]), (1, "fallback", chosen["request_sha256"]))

    def _fallback_count(self):
        f = self.fixture()
        return f, self.select(f, count=_counter(sol_tokens=5_000_000))["decision"]

    def test_a_count_trigger_without_its_substantive_primary_proof_sends_nothing(self):
        f, d = self._fallback_count()
        p = d["primary"]
        count_path = f.offer / "primary/count.json"
        count = json.loads(count_path.read_text())
        cases = {
            "count digest removed": {**d, "primary": {k: v for k, v in p.items() if k != "count_sha256"}},
            "count result rewritten": {**d, "primary": {**p, "count_result": "FITS"}},
            "count digest foreign": {**d, "primary": {**p, "count_sha256": "0" * 64}},
            "primary fence removed": {**d, "primary": {k: v for k, v in p.items() if k != "fence"}},
            "primary fence not passed": {**d, "primary": {**p, "fence": {**p["fence"], "status": "BLOCKED"}}},
            "primary reservation removed": {**d, "primary": {k: v for k, v in p.items() if k != "reservation_sha256"}},
        }
        for name, value in cases.items():
            with self.subTest(name):
                self._refused(f, d, value, "OFFER_DECISION_PRIMARY_EVIDENCE_MISSING")
        # The count file itself must prove the refusal: priced at or under the cap, errored, sent, or another request.
        tc = count["token_count"]
        for name, changed in {
            "count at the cap": {**count, "token_count": {**tc, "upper_usd": count["single_request_cap_usd"]}},
            "count errored": {**count, "token_count": {**tc, "error": "OSError:x"}},
            "count posted": {**count, "post_attempted": True},
            "count for another request": {**count, "request_sha256": "0" * 64},
            "count for another reservation": {**count, "reservation_sha256": "0" * 64},
            "count for other bindings": {**count, "bindings": {**count["bindings"], "context_sha256": "0" * 64}},
        }.items():
            with self.subTest(name):
                count_path.write_bytes(_canon(changed))
                digest = hashlib.sha256(count_path.read_bytes()).hexdigest()
                self._refused(f, d, {**d, "primary": {**p, "count_sha256": digest}}, "OFFER_DECISION_PRIMARY_EVIDENCE_MISSING")

    def test_a_size_only_trigger_without_its_clean_fence_proof_sends_nothing(self):
        f, d = self._size_only()
        p = d["primary"]
        fence = p["fence"]
        unclean = [dict(r) for r in fence["guards"]]
        blocked = next(r for r in unclean if not r["passed"])
        blocked["clean_evidence"] = False
        cases = {
            "fence removed": {**d, "primary": {k: v for k, v in p.items() if k != "fence"}},
            "fence passed": {**d, "primary": {**p, "fence": {**fence, "status": "PASS"}}},
            "refusal not clean": {**d, "primary": {**p, "fence": {**fence, "guards": unclean}}},
            "a guard missing": {**d, "primary": {**p, "fence": {**fence, "guards": fence["guards"][:1]}}},
            "another reserve": {**d, "primary": {**p, "fence": {**fence, "reserve_usd": 0.01}}},
            "primary was counted": {**d, "primary": {**p, "count_result": "TOKEN_COUNT_UPPER_ABOVE_CAP"}},
        }
        for name, value in cases.items():
            with self.subTest(name):
                self._refused(f, d, value, "OFFER_DECISION_PRIMARY_EVIDENCE_MISSING")

    def test_a_stale_or_foreign_run_decision_is_never_replayed(self):
        for offer, make in (("fallback", self._fallback_count), ("primary", lambda: (lambda f: (f, self.select(f)["decision"]))(self.fixture()))):
            f, d = make()
            for name, env in {"later run": {"GITHUB_RUN_ID": "778"}, "rerun attempt": {"GITHUB_RUN_ATTEMPT": "2"},
                              "no run": {"GITHUB_RUN_ID": ""}}.items():
                with self.subTest(offer=offer, case=name):
                    path = f.offer / "tampered.json"
                    path.write_bytes(_canon(d))
                    marker = self.bind_marker(path, run_id=env.get("GITHUB_RUN_ID", "777"),
                                              run_attempt=env.get("GITHUB_RUN_ATTEMPT", "1"))
                    self._refused(f, d, d, "OFFER_DECISION_RUN_MISMATCH", offer=offer, marker=marker, env=env)
            with self.subTest(offer=offer, case="another freeze"):
                self._refused(f, d, {**d, "freeze_sha256": "cd" * 32}, "OFFER_DECISION_FREEZE_MISMATCH", offer=offer)

    def test_the_decision_must_be_the_one_the_durable_marker_holds(self):
        for offer, make in (("fallback", self._fallback_count), ("primary", lambda: (lambda f: (f, self.select(f)["decision"]))(self.fixture()))):
            f, d = make()
            path = f.offer / "tampered.json"
            path.write_bytes(_canon(d))
            junk = self.tmp / "junk-marker.json"
            junk.write_text("{not json")
            cases = {
                "WRITE_AHEAD_MARKER_MISSING": [None, junk],
                "WRITE_AHEAD_MARKER_MISMATCH": [
                    self.bind_marker(path, run_id="778"), self.bind_marker(path, run_attempt="2"),
                    self.bind_marker(path, freeze_sha256="cd" * 32), self.bind_marker(path, week="2026/W52"),
                    self.bind_marker(path, reservation_sha256="0" * 64), self.bind_marker(path, decision_sha256="0" * 64),
                    self.bind_marker(path, contract="OTHER")],
            }
            for expected, markers in cases.items():
                for i, marker in enumerate(markers):
                    with self.subTest(offer=offer, expected=expected, case=i):
                        self._refused(f, d, d, expected, offer=offer, marker=marker)
            with self.subTest(offer=offer, case="decision changed after the marker"):
                marker = self.bind_marker(path)
                self._refused(f, d, {**d, "reasons": d["reasons"] + ["EDITED_AFTER_MARKER"]},
                              "WRITE_AHEAD_MARKER_MISMATCH", offer=offer, marker=marker)

    def test_the_real_marker_step_output_is_what_the_gateway_admits(self):
        for offer, make in (("fallback", self._fallback_count), ("primary", lambda: (lambda f: (f, self.select(f)["decision"]))(self.fixture()))):
            with self.subTest(offer):
                f, d = make()
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    self.sel.main(["marker", "--decision", str(f.offer / "OFFER_DECISION.json"), "--repo-root", str(f.root),
                                   "--pending-ledger-root", str(f.pending), "--force-reissue", "false"])
                marker = f.week() / "INFERENCE_WRITE_AHEAD_RECEIPT.json"
                chosen = d["chosen"]
                sent: list = []
                receipt = self.live(f, offer, Path(chosen["reservation_path"]), chosen["reserved_usd"],
                                    f.offer / "OFFER_DECISION.json", sent, marker=marker)
                self.assertEqual((len(sent), receipt["offer"]), (1, offer))
                self.assertEqual(receipt["usage_reconciliation"]["result"], "RECONCILED")


    def test_the_live_entrypoint_reads_the_decision_once_and_posts_only_for_its_marker(self):
        """Archive #2492/7817284842 (1): parse, marker digest and the final request/model check bind to one read of
        the decision file; a correct marker gives exactly one POST, a mismatched marker none."""
        real_bytes, real_text = Path.read_bytes, Path.read_text
        for offer, make in (("fallback", self._fallback_count), ("primary", lambda: (lambda f: (f, self.select(f)["decision"]))(self.fixture()))):
            f, d = make()
            path = f.offer / "OFFER_DECISION.json"
            chosen = d["chosen"]
            for name, marker, posts in (("bound", self.bind_marker(path), 1),
                                        ("mismatched", self.bind_marker(path, decision_sha256="0" * 64), 0)):
                with self.subTest(offer=offer, marker=name):
                    reads: list = []

                    def counting_bytes(p, *a, **k):
                        if Path(p) == path:
                            reads.append("bytes")
                        return real_bytes(p, *a, **k)

                    def counting_text(p, *a, **k):
                        if Path(p) == path:
                            reads.append("text")
                        return real_text(p, *a, **k)

                    sent: list = []
                    with mock.patch.object(Path, "read_bytes", counting_bytes), \
                            mock.patch.object(Path, "read_text", counting_text):
                        receipt = self.live(f, offer, Path(chosen["reservation_path"]), chosen["reserved_usd"], path,
                                            sent, marker=marker)
                    self.assertEqual(len(reads), 1, reads)
                    self.assertEqual(len(sent), posts)
                    if posts:
                        self.assertEqual((receipt["offer"], receipt["request_hash"]), (offer, chosen["request_sha256"]))
                    else:
                        self.assertEqual(receipt["blocked_reason"], "WRITE_AHEAD_MARKER_MISMATCH")
                        self.assertEqual(receipt["estimated_cost_usd"], 0.0)


class MarkerTests(SelectorBase):
    def _marker(self, f: Fixture, run_id="777", force="false"):
        with mock.patch.dict(os.environ, {"GITHUB_RUN_ID": run_id, "GITHUB_RUN_ATTEMPT": "1"}):
            return self._call(["marker", "--decision", str(f.offer / "OFFER_DECISION.json"), "--repo-root", str(f.root),
                               "--pending-ledger-root", str(f.pending), "--force-reissue", force])

    def _call(self, argv):
        out = io.StringIO()
        try:
            with contextlib.redirect_stdout(out):
                self.sel.main(argv)
        except SystemExit as exc:
            return False, str(exc.code)
        return True, out.getvalue()

    def _lane(self, f: Fixture, reserve="0"):
        sel = self.sel
        return sel.guard("lane", f.root, f.pending, float(reserve), (15.0, 40.0))["result"]

    def test_the_marker_is_held_by_both_guards_and_refuses_a_second_inference(self):
        f = self.fixture()
        chosen = self.select(f)["decision"]["chosen"]
        ok, out = self._marker(f)
        self.assertTrue(ok, out)
        marker = json.loads((f.week() / "INFERENCE_WRITE_AHEAD_RECEIPT.json").read_text())
        self.assertEqual((marker["estimated_cost_usd"], marker["request_hash"]), (float(chosen["reserved_usd"]), chosen["request_sha256"]))
        self.assertEqual(marker["durable_write_ahead"]["run_id"], "777")
        lane = self._lane(f)
        self.assertAlmostEqual(lane["spent_usd"], float(chosen["reserved_usd"]))
        monthly = self.sel.guard("monthly", f.root, f.pending, 0.0, (15.0, 40.0))["result"]
        self.assertAlmostEqual(monthly["spent_usd"], float(chosen["reserved_usd"]))
        self.assertEqual(self._marker(f), (False, "PRIOR_INFERENCE_MARKER_PRESENT"))
        self.assertEqual(self.select(f)["decision"]["reasons"], ["PRIOR_INFERENCE_MARKER_PRESENT"])

    def test_marker_binds_the_original_decision_bytes_when_the_file_changes_during_fence(self):
        f = self.fixture()
        chosen = self.select(f)["decision"]["chosen"]
        path = f.offer / self.sel.DECISION_NAME
        original = path.read_bytes()
        replacement = dict(json.loads(original), freeze_sha256="ba" * 32)
        real_fence = self.sel.fence

        def replace_then_check(*args):
            path.write_bytes(_canon(replacement))
            return real_fence(*args)

        with mock.patch.object(self.sel, "fence", side_effect=replace_then_check):
            ok, out = self._marker(f)
        self.assertTrue(ok, out)
        marker = json.loads((f.week() / self.sel.MARKER_NAME).read_text())
        ahead = marker["durable_write_ahead"]
        self.assertEqual(ahead["decision_sha256"], hashlib.sha256(original).hexdigest())
        self.assertNotEqual(ahead["decision_sha256"], hashlib.sha256(path.read_bytes()).hexdigest())
        self.assertEqual(ahead["freeze_sha256"], FREEZE_SHA)
        self.assertEqual(ahead["reservation_sha256"], chosen["reservation_sha256"])
        self.assertEqual(marker["usage_reconciliation"]["held_exposure_usd"], float(chosen["reserved_usd"]))
        self.post_mock.assert_not_called()

    def test_marker_refuses_a_decision_with_lower_exposure_than_the_bound_quote(self):
        f = self.fixture()
        decision = self.select(f)["decision"]
        path = f.offer / self.sel.DECISION_NAME
        self.assertGreater(float(decision["chosen"]["reserved_usd"]), 0.01)
        decision["chosen"]["reserved_usd"] = "0.01000000"  # leave reservation hash and bytes unchanged
        path.write_bytes(_canon(decision))
        with mock.patch.object(self.sel, "fence", wraps=self.sel.fence) as fence:
            self.assertEqual(self._marker(f), (False, "MARKER_RESERVATION_MISMATCH"))
        fence.assert_not_called()
        self.assertFalse((f.week() / self.sel.MARKER_NAME).exists())
        self.post_mock.assert_not_called()

    def test_the_marker_rechecks_both_fences_against_current_main(self):
        f = self.fixture()
        self.select(f)
        f.spend("landed-meanwhile.json", 14.99)  # another weekly charge reached main after selection
        self.assertEqual(self._marker(f), (False, "MARKER_FENCE_REFUSED_ON_MAIN"))
        self.assertFalse((f.week() / "INFERENCE_WRITE_AHEAD_RECEIPT.json").exists())

    def test_only_this_runs_matching_published_receipt_releases_the_marker(self):
        f = self.fixture()
        chosen = self.select(f)["decision"]["chosen"]
        sent: list = []
        receipt = self.live(f, "primary", Path(chosen["reservation_path"]), chosen["reserved_usd"], f.offer / "OFFER_DECISION.json", sent)
        path = self.tmp / "receipt.json"
        cases = {
            "KEPT_FOREIGN_RUN": ("999", receipt),
            "KEPT_RECEIPT_NOT_PROVEN": ("777", {**receipt, "request_hash": "0" * 64}),
            "KEPT_RECEIPT_NOT_PROVEN ": ("777", {**receipt, "status": "BLOCKED_NO_INFERENCE"}),
            "KEPT_RECEIPT_NOT_PROVEN  ": ("777", None),
            "RELEASED_TO_PUBLISHED_RECEIPT": ("777", receipt),
        }
        for expected, (run_id, value) in cases.items():
            with self.subTest(expected.strip()):
                if not (f.week() / "INFERENCE_WRITE_AHEAD_RECEIPT.json").exists():
                    self.assertTrue(self._marker(f)[0])
                if value is None:
                    path.unlink(missing_ok=True)
                else:
                    path.write_text(json.dumps(value))
                ok, out = self._call(["release-marker", "--repo-root", str(f.root), "--week", "2026/W51",
                                      "--run-id", run_id, "--api-receipt", str(path)])
                self.assertEqual(out.strip(), "marker_release=" + expected.strip())
                self.assertEqual((f.week() / "INFERENCE_WRITE_AHEAD_RECEIPT.json").exists(), expected.startswith("KEPT"))

    def test_once_released_the_published_receipt_is_counted_once(self):
        f = self.fixture()
        chosen = self.select(f)["decision"]["chosen"]
        self.assertTrue(self._marker(f)[0])
        sent: list = []
        receipt = self.live(f, "primary", Path(chosen["reservation_path"]), chosen["reserved_usd"], f.offer / "OFFER_DECISION.json", sent)
        (f.week() / "MASTER_MONDAY_MACHINE_PACKAGE.json").write_text(json.dumps(
            {"contract": "MASTER_MONDAY_MACHINE_PACKAGE_v1", "api_status": "success", "api_receipt": receipt}))
        both = self._lane(f)["spent_usd"]
        self.assertAlmostEqual(both, float(chosen["reserved_usd"]) + receipt["estimated_cost_usd"])  # conservative until released
        path = self.tmp / "receipt.json"
        path.write_text(json.dumps(receipt))
        self._call(["release-marker", "--repo-root", str(f.root), "--week", "2026/W51", "--run-id", "777", "--api-receipt", str(path)])
        self.assertAlmostEqual(self._lane(f)["spent_usd"], receipt["estimated_cost_usd"])

    def test_the_no_inference_receipt_is_zero_cost_and_counts_cleanly(self):
        f = self.fixture()
        out = self.tmp / "no-inference"
        ok, _ = self._call(["no-inference", "--registry", str(f.registry), "--context-file", str(f.context),
                            "--output-dir", str(out), "--reason", "COHORT_EMPTY"])
        self.assertTrue(ok)
        receipt = json.loads((out / "receipt.json").read_text())
        self.assertEqual((receipt["status"], receipt["estimated_cost_usd"], receipt["attempt_count"]), ("BLOCKED_NO_INFERENCE", 0.0, 0))
        self.assertEqual(json.loads((out / "output.json").read_text())["status"], "BLOCKED")
        f.week().mkdir(parents=True)
        for name, package in (("a", receipt), ("b", {})):
            (f.week() / f"{name}.json").write_text(json.dumps(
                {"contract": "MASTER_MONDAY_MACHINE_PACKAGE_v1", "api_status": "no_inference", "api_receipt": package}))
        lane = self._lane(f)
        self.assertEqual((lane["status"], lane["spent_usd"], lane["cost_evidence_errors"]), ("PASS", 0.0, []))


class PublicationTests(unittest.TestCase):
    def test_freeze_report_and_calibration_are_separate_status_steps(self):
        sys.path.insert(0, str(ROOT))
        pub = importlib.import_module("scripts.master_monday.publish_master_monday_outputs")
        freeze = {"freeze_sha256": "ab" * 32}
        self.assertEqual(pub.status_steps(freeze, "no_inference", {}),
                         {"freeze": "FROZEN", "report": "PUBLISHED_DETERMINISTIC", "calibration": "NO_INFERENCE"})
        self.assertEqual(pub.status_steps(freeze, "success", {})["calibration"], "AI_ANALYSIS_DELIVERED")
        self.assertEqual(pub.status_steps(freeze, "failure", {})["calibration"], "AI_ANALYSIS_UNAVAILABLE_API_FAILURE")
        self.assertEqual(pub.analytical_translation({}, freeze, {}, {}, "no_inference")["reason"], "NO_INFERENCE")
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "d.json"
            path.write_text(json.dumps({"contract": "WEEKLY_OFFER_DECISION_v1", "decision": "NO_INFERENCE",
                                        "reasons": ["COHORT_EMPTY"], "chosen": None, "primary": {"trigger": None}}))
            record = pub.inference_decision_record(path)
        self.assertEqual((record["decision"], record["reasons"]), ("NO_INFERENCE", ["COHORT_EMPTY"]))
        source = (ROOT / "scripts/master_monday/publish_master_monday_outputs.py").read_text()
        self.assertIn("'READY_WITHOUT_AI_ANALYSIS' if a.api_status=='no_inference'", source)
        self.assertIn("'UNAVAILABLE_NO_INFERENCE' if a.api_status=='no_inference'", source)


def _published(root: Path, receipt: dict | None) -> None:
    out = root / "research/api_agent/outputs/weekly/2026/W51"
    out.mkdir(parents=True, exist_ok=True)
    (out / "MASTER_MONDAY_DELIVERY_POINTER.json").write_text("{}")
    (out / "MASTER_MONDAY_MACHINE_PACKAGE.json").write_text(json.dumps({"api_receipt": receipt or {}}))


class ForceAndPublicationGuardTests(unittest.TestCase):
    def test_force_never_covers_an_unreleased_marker_or_a_prior_cost_that_is_not_final(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _published(root, {"status": "BLOCKED_USAGE_UNRECONCILED", "estimated_cost_usd": 3.0,
                              "usage_reconciliation": {"result": "UNRECONCILED", "held_exposure_usd": 3.0}})
            with self.assertRaisesRegex(ValueError, "PRIOR_COST_NOT_FINAL"):
                I.decide(root, WEEK_DIR, True)
            _published(root, None)  # a failure published without any receipt: the earlier liability is unknown
            with self.assertRaisesRegex(ValueError, "PRIOR_COST_NOT_FINAL"):
                I.decide(root, WEEK_DIR, True)
            _published(root, {"status": "PASS", "usage_reconciliation": {"result": "RECONCILED"}})
            with self.assertRaisesRegex(ValueError, "PRIOR_COST_NOT_FINAL"):
                I.decide(root, WEEK_DIR, True)
            _published(root, {"contract": "API_AGENT_RECEIPT_v3", "task": "WEEKLY_CALIBRATION_SHADOW",
                              "model": "gpt-5.6-terra", "status": "BLOCKED_NO_INFERENCE",
                              "estimated_cost_usd": 0.0, "attempt_count": 0,
                              "input_tokens": 0, "output_tokens": 0, "post_attempted": False,
                              "response_id": None, "response_ids": []})
            self.assertEqual(I.decide(root, WEEK_DIR, True)["reason"], "OWNER_FORCE_REISSUE")
            (root / "research/api_agent/outputs/weekly/2026/W51/INFERENCE_WRITE_AHEAD_RECEIPT.json").write_text("{}")
            with self.assertRaisesRegex(ValueError, "MARKER_UNRELEASED"):
                I.decide(root, WEEK_DIR, True)
            self.assertEqual(I.decide(root, WEEK_DIR, False)["reason"], "WEEK_ALREADY_PUBLISHED")

    def test_an_unpublished_week_with_a_marker_refuses_and_force_adds_nothing_without_a_publication(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self.assertEqual(I.decide(root, WEEK_DIR, True)["reason"], "FIRST_PUBLICATION_FOR_WEEK")
            week = root / "research/api_agent/outputs/weekly/2026/W51"
            week.mkdir(parents=True)
            (week / "INFERENCE_WRITE_AHEAD_RECEIPT.json").write_text("{}")
            for force in (False, True):
                with self.assertRaisesRegex(ValueError, "MARKER_UNRELEASED"):
                    I.decide(root, WEEK_DIR, force)

    def _git(self, root: Path, *args):
        subprocess.run(["git", *args], cwd=root, check=True, capture_output=True,
                       env={**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@x", "GIT_COMMITTER_NAME": "t",
                            "GIT_COMMITTER_EMAIL": "t@x"})

    def _commit(self, root: Path, path: str, message: str):
        p = root / path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(message)
        self._git(root, "add", path)
        self._git(root, "commit", "-q", "-m", message)

    def test_force_requires_the_latest_freeze_to_be_published_and_publication_happens_once(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._git(root, "init", "-q")
            pointer = "research/api_agent/outputs/weekly/2026/W51/MASTER_MONDAY_DELIVERY_POINTER.json"
            self._commit(root, WEEK_DIR + "/WEEKLY_EVIDENCE_FREEZE.json", "freeze: deterministic weekly evidence 100")
            self._commit(root, pointer, "ai: publish weekly calibration 100")
            I.guard_force_freeze_published(root, WEEK_DIR)
            self._commit(root, WEEK_DIR + "/WEEKLY_EVIDENCE_FREEZE.json", "freeze: deterministic weekly evidence 200")
            with self.assertRaisesRegex(ValueError, "FREEZE_NOT_PUBLISHED"):
                I.guard_force_freeze_published(root, WEEK_DIR)  # run 200 froze, maybe paid, never published
            with self.assertRaisesRegex(ValueError, "WEEK_ALREADY_PUBLISHED"):
                I.publish_guard(root, WEEK_DIR, False, "300", True)
            with self.assertRaisesRegex(ValueError, "ALREADY_PUBLISHED_BY_THIS_RUN"):
                I.publish_guard(root, WEEK_DIR, True, "100", True)
            self.assertEqual(I.publish_guard(root, WEEK_DIR, True, "300", True), "PUBLISH_ALLOWED")
            (root / pointer).unlink()
            self.assertEqual(I.publish_guard(root, WEEK_DIR, False, "300", True), "PUBLISH_ALLOWED")


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.text = WORKFLOW.read_text()

    def step(self, name: str) -> str:
        return self.text.split("      - name: " + name, 1)[1].split("      - name:", 1)[0]

    def test_select_then_durable_marker_then_one_call_else_an_honest_no_inference_receipt(self):
        names = ["Select one priced offer within the weekly lane and global budgets",
                 "Commit the durable inference write-ahead marker on main", "Run the one selected weekly inference",
                 "Write zero-cost no-inference receipt", "Write zero-cost no-eligible-input receipt", "Record API result"]
        order = [self.text.index("      - name: " + n) for n in names]
        self.assertEqual(order, sorted(order))
        self.assertIn("if: steps.select.outputs.decision == 'PRIMARY' || steps.select.outputs.decision == 'FALLBACK'",
                      self.step(names[1]))
        marker = self.step(names[1])
        for line in ('git -C "$wt" commit -m "cost: weekly inference write-ahead ${GITHUB_RUN_ID}"', "git worktree add --detach",
                     'git merge-base --is-ancestor "$(git -C "$wt" rev-parse HEAD)" origin/main',
                     'git cat-file -p "origin/main:$marker" | sha256sum', "set -euo pipefail"):
            self.assertIn(line, marker)
        self.assertNotIn("--force", marker.replace("--force-reissue", ""))
        api = self.step(names[2])
        self.assertIn("if: steps.marker.outcome == 'success'", api)
        # The live gateway reads this run's marker from the same main worktree the marker step read back.
        self.assertIn('wt="$RUNNER_TEMP/main-writer"', marker)
        self.assertIn("MARKER: ${{ steps.marker.outputs.marker }}", api)
        self.assertIn('--write-ahead-marker "$RUNNER_TEMP/main-writer/$MARKER"', " ".join(api.split()))
        self.assertIn("continue-on-error: true", api)
        self.assertIn("if: ${{ !cancelled() && steps.eligibility.outputs.eligible == 'true' && steps.api.outcome == 'skipped' }}",
                      self.step(names[3]))
        record = self.step(names[5])
        self.assertIn("if: ${{ !cancelled() }}", record)
        self.assertIn('elif [[ "$API_OUTCOME" == "skipped" || -z "$API_OUTCOME" ]]; then status=no_inference;', record)

    def test_publication_is_guarded_and_releases_only_this_runs_marker_in_its_own_commit(self):
        guard = self.step("One publication per week and per run")
        self.assertIn('--publish-guard --run-id "$GITHUB_RUN_ID"', " ".join(guard.split()).replace("\\ ", ""))
        publish = self.step("Publish analysis, translation and API-failure-safe delivery")
        self.assertIn("--inference-decision runtime/weekly-calibration/offer/OFFER_DECISION.json", publish)
        self.assertIn('release-marker --week "${OUT#research/api_agent/outputs/weekly/}" --run-id "$GITHUB_RUN_ID"', publish)
        order = [self.text.index(n) for n in ("name: One publication per week and per run", "name: Publish analysis",
                                              "name: Commit publication")]
        self.assertEqual(order, sorted(order))
        commit = self.step("Commit publication")
        self.assertIn("INFERENCE_WRITE_AHEAD_RECEIPT.json", commit)

    def test_caps_are_unchanged(self):
        select = self.step("Select one priced offer within the weekly lane and global budgets")
        self.assertIn("monthly_hard_stop_usd=40", select)
        self.assertIn("lane_cap_usd=5.50", select)
        self.assertEqual(_sel().MONTHLY_RESERVE_USD, 4.0)
        registry = json.loads(REGISTRY.read_text())
        self.assertEqual((registry["single_run_hard_stop_usd"], registry["monthly_hard_stop_usd"]), (3, 40))
        policy = json.loads((ROOT / "research/api_agent/API_INTELLIGENCE_POLICY_v2.json").read_text())
        self.assertEqual(policy["lane_caps_usd"][TASK], 15.0)
        weekly = registry["tasks"][TASK]
        self.assertEqual((weekly["model"], weekly["reasoning_effort"], weekly["max_attempts"]), ("gpt-6.2-sol", "high", 1))
        self.assertEqual(weekly["fallback_offer"], {"name": "TERRA", "model": "gpt-6.1-terra", "reasoning_effort": "medium",
                                                    "max_output_tokens": 3000})


if __name__ == "__main__":
    unittest.main()

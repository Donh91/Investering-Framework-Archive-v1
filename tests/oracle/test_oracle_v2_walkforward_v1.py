"""ORACLE Mission C slice 1: offline, deterministic tests of the v2 walk-forward harness.

Covers fidelity to the issuer, look-ahead, the effective-N arithmetic, a random walk (no skill), a mean-reverting
positive control (the harness can see skill when it exists), the interval helpers and byte-identical reproduction of
the committed RESULTS.json. No network: every test that runs the harness does so under a socket tripwire.
"""
import copy
import hashlib
import importlib.util
import math
import random
import socket
import unittest
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "06_RESEARCH_LAB/oracle_v2_walkforward_v1/walkforward_v1.py"
_spec = importlib.util.spec_from_file_location("oracle_v2_walkforward_v1", SCRIPT)
wf = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(wf)

from scripts.cycle_navigator.price_input_attestation import OriginalSpotPriceProof, _canonical  # noqa: E402
from scripts.cycle_navigator.weekly_offline_issuer import CLOCK, FIELD, METHOD, finalize_strategic  # noqa: E402

H, DAY = 3600, 86400
START = int(datetime(2031, 1, 6, tzinfo=timezone.utc).timestamp())   # a Monday 00:00 UTC


@contextmanager
def no_network():
    def refuse(*_a, **_k):
        raise AssertionError("network access attempted")
    with mock.patch.object(socket.socket, "connect", refuse), mock.patch.object(socket, "create_connection", refuse), \
            mock.patch.object(socket, "getaddrinfo", refuse):
        yield


def random_walk(seed, weeks=90, sigma=0.007, start=START):
    rng = random.Random(seed)
    out = {}
    t0 = start - 35 * DAY
    xb, xe = math.log(30000.0), math.log(2000.0)
    for k in range((weeks * 7 + 35) * 24):
        zb = rng.gauss(0, 1)
        ze = 0.8 * zb + 0.6 * rng.gauss(0, 1)
        xb += sigma * zb
        xe += 1.2 * sigma * ze
        out[t0 + k * H] = (math.exp(xb), math.exp(xe))
    return out


def mean_reverting(seed, weeks=90, start=START):
    """Log price is an Ornstein-Uhlenbeck process with a 3-day half-life around a constant level."""
    rng = random.Random(seed)
    out = {}
    t0 = start - 35 * DAY
    kappa, sigma = math.log(2) / 72, 0.01
    mb, me = math.log(30000.0), math.log(2000.0)
    xb, xe = mb + 0.1, me - 0.1
    for k in range((weeks * 7 + 35) * 24):
        xb += kappa * (mb - xb) + sigma * rng.gauss(0, 1)
        xe += kappa * (me - xe) + sigma * rng.gauss(0, 1)
        out[t0 + k * H] = (math.exp(xb), math.exp(xe))
    return out


def first_eligible(prices):
    for m in wf.mondays(prices):
        fc, _ = wf.forecast_issue(prices, m)
        if fc is not None:
            return m, fc
    raise AssertionError("no eligible issue")


class AdapterAndFidelityTests(unittest.TestCase):
    def test_close_only_adapter_reads_the_completed_week_exactly(self):
        m = START + 70 * DAY
        prices = {m - k * H: (100.0 + k, 10.0) for k in range(0, 169)}
        prices[m - 50 * H] = (500.0, 10.0)
        prices[m - 3 * H] = (20.0, 10.0)
        prices[m + H] = (9999.0, 10.0)                       # after the cutoff: never part of the week
        ohlc = wf.week_ohlc(wf.Known(prices, m), m, "BTC")
        self.assertEqual(ohlc, {"open": 268.0, "high": 500.0, "low": 20.0, "close": 100.0})
        del prices[m - 100 * H]
        self.assertIsNone(wf.week_ohlc(wf.Known(prices, m), m, "BTC"))

    def test_identical_to_issuer_finalize_strategic_on_fixture(self):
        prices = random_walk(7, weeks=12)
        m, fc = first_eligible(prices)
        known = wf.Known(prices, m)
        ohlc = {a: wf.week_ohlc(known, m, a) for a in ("BTC", "ETH")}
        prior = (datetime.fromtimestamp(m, timezone.utc) - timedelta(days=7)).isocalendar()
        target = datetime.fromtimestamp(m, timezone.utc).isocalendar()
        capture = {"contract": "WEEKLY_RAW_CALIBRATION_PACK_v3", "readiness": "READY",
                   "iso_year": prior.year, "iso_week": prior.week,
                   "hourly_gap_diagnostics": {"observed_hours": 168, "missing_hour_count": 0},
                   "source_capture_paths": ["synthetic-only"],
                   "hourly_sequence": {"btc": {"week_range": ohlc["BTC"]}, "eth": {"week_range": ohlc["ETH"]}}}
        proof = OriginalSpotPriceProof(
            completed_week=f"{prior.year:04d}-W{prior.week:02d}",
            completed_capture_sha256=hashlib.sha256(_canonical(capture)).hexdigest(),
            weekly_ohlc_sha256="a" * 64, verified_assets=("BTC", "ETH"), source_run_ids=(1,),
            attested_at_utc=datetime.fromtimestamp(m + 3600, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
        value = {"issue_number": 1, "public_issue_number": 1, "issuer_method": METHOD,
                 "forecast_freeze": {}, "status": "READY", "status_reason_codes": [],
                 "decision_projection": {"issuer_method": METHOD}}
        issued = finalize_strategic(value, capture, proof, generated_unix=m + wf.GEN_OFFSET_S,
                                    target_year=target.year, target_week=target.week)
        freeze = issued["forecast_freeze"]
        self.assertEqual(freeze[FIELD]["status"], "EXPERIMENTAL")
        self.assertEqual(freeze[CLOCK]["target_unix"], fc["clock"]["target_unix"])
        for a in wf.ASSETS:
            row = freeze[FIELD]["assets"][a]
            self.assertEqual(row["status"], "EXPERIMENTAL")
            self.assertEqual(row["source_reference"], fc["assets"][a]["ref"])
            for got, want in zip(fc["assets"][a]["path"], row["path"]):
                for k in ("day", "base", "bull", "bear"):
                    self.assertEqual(got[k], want[k], (a, got["day"], k))
            for d in wf.HORIZONS:
                t, v2 = row["targets"][str(d)], fc["assets"][a]["models"][d]["V2"]
                self.assertEqual((v2["point"], v2["lo"], v2["hi"]), (t["base"], t["bear"], t["bull"]))
                self.assertEqual(v2["dir"], {"UP": 1, "DOWN": -1}.get(t["direction"]))
                self.assertEqual(fc["assets"][a]["ref_series"], t["flat_baseline"])


class LookaheadTests(unittest.TestCase):
    def test_future_bars_cannot_change_any_forecast(self):
        prices = random_walk(11, weeks=12)
        m, before = first_eligible(prices)
        future = copy.deepcopy(prices)
        for t in future:
            if t > m:
                future[t] = (future[t][0] * 1.7, future[t][1] * 0.4)
        for t in list(future):
            if t > m + 20 * DAY:
                del future[t]
        after, _ = wf.forecast_issue(future, m)
        self.assertEqual(before, after)

    def test_a_past_bar_does_change_the_forecast(self):
        prices = random_walk(11, weeks=12)
        m, before = first_eligible(prices)
        past = dict(prices)
        past[m - 30 * H] = (past[m - 30 * H][0] * 1.3, past[m - 30 * H][1])
        after, _ = wf.forecast_issue(past, m)
        self.assertNotEqual(before["assets"]["BTC"]["path"], after["assets"]["BTC"]["path"])

    def test_known_view_refuses_reads_after_cutoff(self):
        k = wf.Known({START: (1.0, 1.0), START + H: (2.0, 2.0)}, START)
        self.assertEqual(k.get(START), (1.0, 1.0))
        with self.assertRaises(wf.LookaheadError):
            k.get(START + H)

    def test_realized_target_is_strictly_after_issue(self):
        prices = random_walk(3, weeks=12)
        m, fc = first_eligible(prices)
        for d in wf.HORIZONS:
            self.assertGreater(fc["clock"]["target_unix"][str(d)], m + wf.GEN_OFFSET_S)
            self.assertEqual(fc["clock"]["target_unix"][str(d)], m + 11 * H + d * DAY)


class EffectiveNTests(unittest.TestCase):
    @staticmethod
    def rows(n, window="W", start=START, skip=()):
        out = []
        for i in range(n):
            if i in skip:
                continue
            m = start + i * 7 * DAY
            out.append({"window": window, "monday": m,
                        "clock": {"target_unix": {str(d): m + 11 * H + d * DAY for d in wf.HORIZONS}}})
        return out

    def test_weeks_per_independent_issue(self):
        self.assertEqual([wf.weeks_per_independent_issue(d) for d in wf.HORIZONS], [3, 4, 5, 5])

    def test_contiguous_run_gives_ceil_n_over_k(self):
        for d in wf.HORIZONS:
            k = wf.weeks_per_independent_issue(d)
            for n in range(1, 40):
                picked = wf.greedy_nonoverlap(self.rows(n), d)
                self.assertEqual(len(picked), math.ceil(n / k), (d, n))
                for a, b in zip(picked, picked[1:]):
                    self.assertGreaterEqual(b["monday"], a["clock"]["target_unix"][str(d)])

    def test_windows_are_counted_separately_and_gaps_reset(self):
        both = self.rows(10, "A") + self.rows(10, "B", start=START + 1000 * DAY)
        self.assertEqual(len(wf.greedy_nonoverlap(both, 28)), 2 * math.ceil(10 / 5))
        gapped = self.rows(12, skip=(1, 2, 3, 4, 5))       # issues 0, 6..11 -> picks 0, 6, 11
        self.assertEqual([r["monday"] for r in wf.greedy_nonoverlap(gapped, 28)],
                         [START, START + 42 * DAY, START + 77 * DAY])


class SkillDetectionTests(unittest.TestCase):
    def test_random_walk_shows_no_skill_within_its_interval(self):
        with no_network():
            res = wf.evaluate({"RW1": random_walk(20261208), "RW2": random_walk(5, start=START + 2000 * DAY)})
        self.assertEqual(res["headline"][0], "NO_SKILL_DETECTED_AT_THIS_POWER")
        for key, cell in res["cells"].items():
            self.assertGreaterEqual(cell["n_eff"], wf.MIN_NEFF, key)
            lo, hi = cell["V2"]["hit_ci_adj"]
            self.assertLessEqual(lo, 0.5, key)
            self.assertGreaterEqual(hi, 0.5, key)
            self.assertGreaterEqual(cell["paired"]["err_diff_v2_minus_NC"]["ci_adj"][1], 0.0, key)
            self.assertFalse(any(v.startswith(("DIRECTIONAL_SKILL", "POINT_SKILL")) for v in cell["verdicts"]), key)

    def test_mean_reverting_positive_control_is_detected(self):
        with no_network():
            res = wf.evaluate({"OU": mean_reverting(1), "OU2": mean_reverting(2, start=START + 2000 * DAY)})
        skill = [k for k, c in res["cells"].items() if "DIRECTIONAL_SKILL_VS_COIN" in c["verdicts"]]
        self.assertTrue(skill, res["headline"])
        self.assertTrue(res["headline"][0].startswith("SKILL_CANDIDATE_FORWARD_TEST_ONLY:"))
        for key, cell in res["cells"].items():
            self.assertLess(cell["V2"]["mae_pct"], cell["NC"]["mae_pct"], key)
            self.assertGreater(cell["V2"]["hit_rate"], 0.5, key)


class IntervalHelperTests(unittest.TestCase):
    def test_t_quantiles(self):
        for df, want in ((1, 12.706205), (10, 2.228139), (26, 2.055529), (1000, 1.962339)):
            self.assertAlmostEqual(wf.t_quantile(0.975, df), want, places=5)

    def test_wilson(self):
        lo, hi = wf.wilson(0.5, 25, 0.05)
        self.assertAlmostEqual(lo, 0.317522, places=5)      # hand-computed Wilson score interval, z = 1.959964
        self.assertAlmostEqual(hi, 0.682478, places=5)
        self.assertIsNone(wf.wilson(0.5, 0, 0.05))


class ReproductionTests(unittest.TestCase):
    def test_committed_results_reproduce_byte_identically(self):
        out = SCRIPT.parent / "RESULTS.json"
        with no_network():
            text = wf.dumps(wf.run(wf.DATA))
        self.assertEqual(text, out.read_text(encoding="utf-8"))
        self.assertIn('"data_sha256": "' + wf.DATA_SHA256 + '"', text)


if __name__ == "__main__":
    unittest.main()

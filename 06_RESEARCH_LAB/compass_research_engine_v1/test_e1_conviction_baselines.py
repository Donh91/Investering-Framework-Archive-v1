"""COMPASS-E1a: offline, deterministic tests of the conviction baseline harness (plan section 5.4).

Covers the data pin and Round 3 firewall, look-ahead invariance and strict climatology maturity, the frozen effective-N
identity, the O1/O2 counterexample, tie and abstention accounting, a byte-identical re-run, runtime, positive and
negative synthetic controls, and guard-removal mutants that must fail. Every harness run is under a socket tripwire.
"""
import copy
import gzip
import math
import random
import socket
import sys
import tempfile
import time
import types
import unittest
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import e1_conviction_baselines as e1  # noqa: E402
from forward_conviction_preflight import synthetic_path_geometry  # noqa: E402

H, DAY = 3600, 86400
START = int(datetime(2031, 3, 3, tzinfo=timezone.utc).timestamp())   # synthetic, far from any real bar
FROZEN_NEFF = {"1_3d": {"ALTSEASON_2020_2021": 155, "MODERN_ANALOGUE_2025_2026": 192},
               "5_7d": {"ALTSEASON_2020_2021": 63, "MODERN_ANALOGUE_2025_2026": 82},
               "14_20d": {"ALTSEASON_2020_2021": 21, "MODERN_ANALOGUE_2025_2026": 28}}
_REAL = {}


@contextmanager
def no_network():
    def refuse(*_a, **_k):
        raise AssertionError("network access attempted")
    with mock.patch.object(socket.socket, "connect", refuse), mock.patch.object(socket, "create_connection", refuse), \
            mock.patch.object(socket, "getaddrinfo", refuse):
        yield


def real_windows():
    if "w" not in _REAL:
        with no_network():
            _REAL["w"], _REAL["sha"] = e1.load_admitted()
    return _REAL["w"]


def walk(seed, days, start=START, sigma=0.006, regime=None):
    """Hourly (btc, eth) closes. regime: drift switching sign every ~`regime` days (a persistent-trend positive control)."""
    rng = random.Random(seed)
    xb, xe, mu, out = math.log(30000.0), math.log(2000.0), 0.0, {}
    for k in range(days * 24 + 1):
        if regime and k % (regime * 24) == 0:
            mu = rng.choice((-1, 1)) * 3 * sigma
        zb = rng.gauss(0, 1)
        xb += mu + sigma * zb
        xe += mu + sigma * (0.8 * zb + 0.6 * rng.gauss(0, 1))
        out[start + k * H] = (math.exp(xb), math.exp(xe))
    return out


def write_tape(path, rows):
    with gzip.open(path, "wt", encoding="utf-8", newline="") as fh:
        fh.write("timestamp_ms,research_window_id,btc_usdt,eth_usdt\n")
        for ts_open, wid, b, e in rows:
            fh.write(f"{ts_open * 1000},{wid},{b},{e}\n")


# ------------------------------------------------------------------------------------------- property checks
def firewall_refuses(mod):
    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp) / "t.csv.gz"
        write_tape(p, [(mod.FIREWALL_LAST_BAR_OPEN_S, "W", 1.0, 1.0), (mod.FIREWALL_LAST_BAR_OPEN_S + H, "W", 1.0, 1.0)])
        try:
            mod.read_tape(p)
        except mod.FirewallError:
            return True
        return False


def lookahead_invariant(mod, prices, cut):
    """Every issue-time baseline value at issues <= cut is identical after every bar after cut is changed."""
    mutated = {t: (v if t <= cut else (v[0] * 1.37, v[1] * 0.61)) for t, v in prices.items()}
    a, b = mod.build_rows({"W": prices}), mod.build_rows({"W": mutated})
    for key in a:
        ra = {r["d"]: r["baseline"] for r in a[key] if r["d"] <= cut}
        rb = {r["d"]: r["baseline"] for r in b[key] if r["d"] <= cut}
        if not ra or ra != rb:
            return False
    return True


def neff_matches_frozen(mod, windows):
    for hk, eras in FROZEN_NEFF.items():
        for w, want in eras.items():
            if mod.effective_n(mod.cohort(windows[w], mod.HORIZONS[hk]), mod.HORIZONS[hk]) != want:
                return False
    return True


def mutant(replacements):
    src = Path(e1.__file__).read_text(encoding="utf-8")
    for old, new in replacements:
        assert src.count(old) == 1, old
        src = src.replace(old, new)
    mod = types.ModuleType("e1_mutant")
    mod.__file__ = e1.__file__
    exec(compile(src, "e1_mutant", "exec"), mod.__dict__)
    return mod


# ------------------------------------------------------------------------------------------------------- tests
class PinAndFirewallTests(unittest.TestCase):
    def test_wrong_sha256_is_refused(self):
        with self.assertRaisesRegex(e1.FirewallError, "DATA_SHA256_MISMATCH"):
            e1.load_admitted(e1.DATA, expected_sha256="0" * 64)

    def test_any_second_data_path_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "hourly_features.csv.gz"
            p.write_bytes(e1.DATA.read_bytes())          # identical bytes, different path: still refused
            with self.assertRaisesRegex(e1.FirewallError, "NON_ADMITTED_PATH"):
                e1.load_admitted(p)

    def test_bar_after_2026_07_31_is_refused_not_skipped(self):
        self.assertEqual(e1.FIREWALL_LAST_BAR_OPEN_S, int(datetime(2026, 7, 31, 23, tzinfo=timezone.utc).timestamp()))
        self.assertTrue(firewall_refuses(e1))

    def test_last_admitted_bar_is_accepted_and_close_instant_is_open_plus_one_hour(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "t.csv.gz"
            write_tape(p, [(e1.FIREWALL_LAST_BAR_OPEN_S, "W", 2.0, 3.0)])
            self.assertEqual(e1.read_tape(p), {"W": {e1.FIREWALL_LAST_BAR_OPEN_S + H: (2.0, 3.0)}})

    def test_real_tape_pin_and_bounds(self):
        w = real_windows()
        self.assertEqual(_REAL["sha"], e1.DATA_SHA256)
        self.assertEqual(sorted(w), ["ALTSEASON_2020_2021", "MODERN_ANALOGUE_2025_2026"])
        self.assertEqual(sum(len(p) for p in w.values()), 25506)
        self.assertEqual(max(t for p in w.values() for t in p) - H, e1.FIREWALL_LAST_BAR_OPEN_S)


class LookaheadTests(unittest.TestCase):
    def test_mutating_every_bar_after_the_issue_leaves_all_baselines_unchanged(self):
        prices = walk(3, 260)
        for cut in (START + 200 * DAY, START + 230 * DAY):
            self.assertTrue(lookahead_invariant(e1, prices, cut))

    def test_known_view_refuses_a_future_read(self):
        k = e1.Known({START: (1.0, 1.0), START + H: (2.0, 2.0)}, START)
        self.assertEqual(k.get(START, 0), 1.0)
        with self.assertRaises(e1.LookaheadError):
            k.get(START + H, 0)

    def test_climatology_uses_only_windows_that_ended_strictly_before_the_issue(self):
        d, h = START + 300 * DAY, 72
        matured = [(d - (3 + j) * DAY - DAY, 1) for j in range(20)]       # ends at d - 1d - j: strictly before d
        self.assertEqual(e1.climatology(matured, d, h), (1.0, 20))
        boundary = matured[1:] + [(d - 3 * DAY, -1)]                      # ends exactly at d: not yet matured
        self.assertEqual(e1.climatology(boundary, d, h), (None, 19))
        too_old = [(d - 181 * DAY, -1)] + matured                         # origin outside 180 days
        self.assertEqual(e1.climatology(too_old, d, h), (1.0, 20))
        ties = matured[:19] + [(d - 30 * DAY, 0)]                         # a tie is not an event
        self.assertEqual(e1.climatology(ties, d, h), (None, 19))

    def test_climatology_events_in_the_harness_respect_maturity(self):
        built = e1.build_rows({"W": walk(5, 260)})
        rows = built[("W", "5_7d")]
        by_d = {r["d"]: r for r in rows}
        for r in rows:
            q, n = r["baseline"]["BTC"]["B1"]["O2"]["q"], r["baseline"]["BTC"]["B1"]["O2"]["n_events"]
            ev = [(d, x["outcome"]["BTC"]["O2"]) for d, x in by_d.items()
                  if r["d"] - 180 * DAY <= d and d + 168 * H < r["d"] and x["outcome"]["BTC"]["O2"] != 0]
            self.assertEqual(n, len(ev))
            if n >= 20:
                self.assertAlmostEqual(q, sum(s > 0 for _, s in ev) / n)
            else:
                self.assertIsNone(q)


class EffectiveNTests(unittest.TestCase):
    def test_frozen_outcome_blind_effective_n_on_the_real_tape(self):
        w = real_windows()
        for hk, eras in FROZEN_NEFF.items():
            for era, want in eras.items():
                with self.subTest(hk=hk, era=era):
                    self.assertEqual(e1.effective_n(e1.cohort(w[era], e1.HORIZONS[hk]), e1.HORIZONS[hk]), want)

    def test_contiguous_run_gives_ceil_n_over_days(self):
        for h, n in ((72, 10), (168, 15), (480, 41)):
            issues = [START + i * DAY for i in range(n)]
            self.assertEqual(e1.effective_n(issues, h), math.ceil(n / (h // 24)))

    def test_horizons_come_from_the_merged_windows(self):
        self.assertEqual(e1.HORIZONS, {"1_3d": 72, "5_7d": 168, "14_20d": 480})

    def test_cohort_requires_the_complete_hourly_grid(self):
        prices = walk(9, 12)
        d = START + DAY
        self.assertIn(d, e1.cohort(prices, 72))
        del prices[d + 40 * H]
        self.assertNotIn(d, e1.cohort(prices, 72))


class OutcomeTests(unittest.TestCase):
    def test_71_hours_above_then_below_gives_o1_up_and_o2_down(self):
        prices = {START: (100.0, 100.0)}
        for k in range(1, 72):
            prices[START + k * H] = (110.0, 110.0)
        prices[START + 72 * H] = (90.0, 90.0)
        self.assertEqual(e1.outcomes(prices, START, 72, 0), {"O1": 1, "O2": -1})
        iso = lambda t: datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        geo = synthetic_path_geometry(
            {"venue": "SYNTHETIC", "asset": "BTC", "quote": "USD", "issue_at": iso(START), "reference_at": iso(START),
             "reference_price": 100.0, "hours": 72},
            [{"end_utc": iso(START + k * H), "close": prices[START + k * H][0], "source": "SYNTHETIC"} for k in range(1, 73)])
        self.assertGreater(geo["mean_log_level"], 0)               # same sign as the merged CRE path geometry
        self.assertLess(geo["terminal_log_level"], 0)

    def test_ties_and_abstentions_are_counted_never_dropped(self):
        prices = {START + k * H: (100.0, 50.0) for k in range(0, 260 * 24)}    # ETH flat: every ETH outcome a tie
        for k in range(0, 100 * 24):
            prices[START + k * H] = (100.0 + (k % 7), 50.0)
        with no_network():
            res = e1.evaluate({"W": prices})
        for key, cell in res["cells"].items():
            for m in e1.DIRECTIONAL:
                s = cell["baselines"][m]
                with self.subTest(cell=key, m=m):
                    self.assertEqual(s["n_abstain"] + s["n_directed_on_tie"] + s["n_scored"], cell["n_rows"])
        eth = res["cells"]["ETH|1_3d|O2"]
        self.assertEqual(eth["n_outcome_tie"], eth["n_rows"])
        self.assertEqual(eth["baselines"]["B2"]["n_scored"], 0)
        self.assertEqual(eth["baselines"]["B2"]["n_abstain"], eth["n_rows"])     # zero trailing return: abstain
        self.assertGreater(res["cells"]["BTC|1_3d|O2"]["n_outcome_tie"], 0)


class ControlTests(unittest.TestCase):
    def test_random_walk_shows_no_bar_above_climatology(self):
        with no_network():
            res = e1.evaluate({"A": walk(11, 500), "B": walk(12, 500, start=START + 900 * DAY)})
        self.assertTrue(res["kill_rules"]["K1_NO_BAR_ABOVE_CLIMATOLOGY"]["fired"])

    def test_persistent_trend_positive_control_is_detected(self):
        with no_network():
            res = e1.evaluate({"A": walk(21, 700, regime=40), "B": walk(22, 700, start=START + 900 * DAY, regime=40)})
        self.assertFalse(res["kill_rules"]["K1_NO_BAR_ABOVE_CLIMATOLOGY"]["fired"])
        self.assertIn("BEATS_B1", res["cells"]["BTC|1_3d|O1"]["verdicts"]["B2"])

    def test_interval_helpers(self):
        lo, hi = e1.wilson(0.5, 100, 0.05)
        self.assertAlmostEqual(lo, 0.403832, places=5)
        self.assertAlmostEqual(hi, 0.596168, places=5)
        self.assertAlmostEqual(e1.t_quantile(0.975, 10), 2.228139, places=5)
        self.assertAlmostEqual(e1.binom_two_sided(0, 6), 0.03125)
        self.assertAlmostEqual(e1.mde(194, 0.05), 0.6, places=2)


class ReproductionTests(unittest.TestCase):
    def test_check_rerun_is_byte_identical_and_fast(self):
        t0 = time.monotonic()
        with no_network():
            text = e1.dumps(e1.run())
        elapsed = time.monotonic() - t0
        self.assertEqual(text, e1.OUT.read_text(encoding="utf-8"))
        self.assertLess(elapsed, 60.0)

    def test_results_record_the_preregistration_and_authority(self):
        import json
        res = json.loads(e1.OUT.read_text(encoding="utf-8"))
        self.assertEqual(res["meta"]["prereg_commit"], e1.PREREG_COMMIT)
        self.assertEqual(res["meta"]["data_sha256"], e1.DATA_SHA256)
        self.assertEqual(res["meta"]["calibration"], "UNCALIBRATED")
        self.assertEqual(res["meta"]["authority"]["maximum_classification"], "FORWARD_TEST")
        self.assertLessEqual(res["meta"]["last_bar_open_utc"], "2026-07-31T23:00:00Z")


class GuardRemovalMutantTests(unittest.TestCase):
    """Each guard is removed in a copy of the module; the property that guard protects must then fail."""

    def test_firewall_removed_is_detected(self):
        m = mutant([("if open_s > FIREWALL_LAST_BAR_OPEN_S:", "if False:")])
        self.assertFalse(firewall_refuses(m))

    def test_future_read_is_caught_by_the_known_view(self):
        m = mutant([("past = known.get(d, asset), known.get(d - h * H, asset)",
                     "past = known.get(d, asset), known.get(d + h * H, asset)")])
        with self.assertRaises(m.LookaheadError):
            lookahead_invariant(m, walk(3, 260), START + 200 * DAY)

    def test_future_read_with_the_known_view_removed_is_caught_by_invariance(self):
        m = mutant([("past = known.get(d, asset), known.get(d - h * H, asset)",
                     "past = known.get(d, asset), known.get(d + h * H, asset)"),
                    ("if t > self.cutoff:", "if False:")])
        self.assertFalse(lookahead_invariant(m, walk(3, 260), START + 200 * DAY))

    def test_effective_n_replaced_by_n_is_detected(self):
        m = mutant([("return len(greedy_pick(issues, h))", "return len(issues)")])
        self.assertFalse(neff_matches_frozen(m, real_windows()))
        self.assertTrue(neff_matches_frozen(e1, real_windows()))


if __name__ == "__main__":
    unittest.main()

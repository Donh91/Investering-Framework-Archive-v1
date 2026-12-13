"""ORACLE challenger v2.1: offline, deterministic tests of the empirical-quantile challenger.

Covers no look-ahead, abstention below the minimum history, the type 6 quantile arithmetic, near-nominal coverage on an
i.i.d. fixture, the ETH/BTC ratio construction, reuse of the #2477 harness, byte-identical reproduction of the
committed RESULTS.json and its binding to the pre-registered tape, issuer and harness. Every test that runs the
evaluation does so under a socket tripwire.

Synthetic price paths live in tests/oracle/fixtures/SYNTHETIC_oracle_price_paths.py and are referenced as SYNTHETIC.*.
"""
import copy
import importlib.util
import json
import math
import shutil
import socket
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "06_RESEARCH_LAB/oracle_challenger_v21/challenger_v21.py"
_spec = importlib.util.spec_from_file_location("oracle_challenger_v21", SCRIPT)
ch = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ch)
wf = ch.wf
_fx = importlib.util.spec_from_file_location("SYNTHETIC_oracle_price_paths",
                                             ROOT / "tests/oracle/fixtures/SYNTHETIC_oracle_price_paths.py")
SYNTHETIC = importlib.util.module_from_spec(_fx)
_fx.loader.exec_module(SYNTHETIC)

H, DAY = SYNTHETIC.H, SYNTHETIC.DAY
START = SYNTHETIC.START                                              # a Monday 00:00 UTC in 2031: synthetic only
iid_walk, grid_fixture = SYNTHETIC.iid_walk, SYNTHETIC.grid_fixture


@contextmanager
def no_network():
    def refuse(*_a, **_k):
        raise AssertionError("network access attempted")
    with mock.patch.object(socket.socket, "connect", refuse), mock.patch.object(socket, "create_connection", refuse), \
            mock.patch.object(socket, "getaddrinfo", refuse):
        yield


class QuantileTests(unittest.TestCase):
    def test_type6_on_fixture(self):
        xs = [i / 100 for i in range(1, 11)]                  # 0.01 .. 0.10, n = 10
        self.assertAlmostEqual(ch.quantile6(xs, 0.10), 0.011, places=12)   # h = 1.1
        self.assertAlmostEqual(ch.quantile6(xs, 0.25), 0.0275, places=12)  # h = 2.75
        self.assertAlmostEqual(ch.quantile6(xs, 0.75), 0.0825, places=12)  # h = 8.25
        self.assertAlmostEqual(ch.quantile6(xs, 0.90), 0.099, places=12)   # h = 9.9
        self.assertEqual(ch.quantile6(xs[:9], 0.90), 0.09)                  # h = n exactly -> x_(n)
        self.assertEqual(ch.quantile6(xs[:9], 0.10), 0.01)                  # h = 1 exactly -> x_(1)
        with self.assertRaises(ValueError):
            ch.quantile6(xs[:8], 0.10)                                     # h = 0.9 < 1: undefined

    def test_band_is_quantiles_of_log_returns_around_no_change(self):
        prices, end = grid_fixture(12, 14)
        windows = {"W": prices}
        rets = [r for _, r in ch.window_returns(windows, end, 14, "BTC")]
        self.assertEqual(len(rets), 12)
        xs = sorted(rets)
        ref = 123.0
        band = ch.challenger_band(windows, end, ref, 14, "BTC")
        self.assertFalse(band["abstain"])
        self.assertAlmostEqual(band["CH50"]["lo"], ref * math.exp(ch.quantile6(xs, 0.25)), places=9)
        self.assertAlmostEqual(band["CH50"]["hi"], ref * math.exp(ch.quantile6(xs, 0.75)), places=9)
        self.assertAlmostEqual(band["CH80"]["lo"], ref * math.exp(ch.quantile6(xs, 0.10)), places=9)
        self.assertAlmostEqual(band["CH80"]["hi"], ref * math.exp(ch.quantile6(xs, 0.90)), places=9)
        self.assertEqual(band["CH50"]["point"], ref)


class AbstentionTests(unittest.TestCase):
    def test_abstains_below_minimum_history_and_issues_at_it(self):
        for k in wf.HORIZONS:
            prices, end = grid_fixture(ch.N_MIN, k, extra_hours=5)
            windows = {"W": prices}
            self.assertEqual(len(ch.window_returns(windows, end, k, "ETH")), ch.N_MIN)
            self.assertFalse(ch.challenger_band(windows, end, 1.0, k, "ETH")["abstain"])
            short = ch.challenger_band(windows, end - H, 1.0, k, "ETH")     # last window not yet complete
            self.assertTrue(short["abstain"])
            self.assertEqual(short["n_hist"], ch.N_MIN - 1)
            self.assertNotIn("CH50", short)

    def test_missing_endpoint_drops_a_window(self):
        prices, end = grid_fixture(ch.N_MIN, 21)
        del prices[end - 21 * DAY]                                          # an interior grid endpoint
        self.assertEqual(len(ch.window_returns({"W": prices}, end, 21, "BTC")), ch.N_MIN - 2)

    def test_evaluation_counts_abstentions_and_excludes_them_from_scoring(self):
        with no_network():
            res = ch.evaluate({"A": iid_walk(4, 60, START)})
        for d in wf.HORIZONS:
            e = res["effective_n"][str(d)]
            self.assertGreater(e["n_abstain"], 0, d)                      # the first weeks have < N_MIN windows
            self.assertEqual(e["n_target"], e["n_issued"] + e["n_abstain"])
            for a in wf.ASSETS:
                cell = res["cells"][f"{a}|{d}"]
                self.assertEqual(cell["n"], e["n_issued"])
                self.assertEqual(cell["abstention"]["n_abstain"], e["n_abstain"])
        self.assertEqual(res["abstention"]["pooled_n_abstain"], 3 * sum(res["effective_n"][str(d)]["n_abstain"] for d in wf.HORIZONS))


class LookaheadTests(unittest.TestCase):
    def test_future_bars_do_not_change_the_band(self):
        windows = {"A": iid_walk(11, 40, START), "B": iid_walk(12, 40, START + 600 * DAY)}
        m = START + 600 * DAY + 21 * DAY                                     # inside B; A is entirely in the past
        before = {(d, a): ch.challenger_band(windows, m, 1.0, d, a) for d in wf.HORIZONS for a in wf.ASSETS}
        future = copy.deepcopy(windows)
        for w in future.values():
            for t in list(w):
                if t > m:
                    w[t] = (w[t][0] * 1.7, w[t][1] * 0.4)
                if t > m + 9 * DAY:
                    del w[t]
        future["C"] = iid_walk(13, 10, m + 30 * DAY)                         # a whole later research window
        after = {(d, a): ch.challenger_band(future, m, 1.0, d, a) for d in wf.HORIZONS for a in wf.ASSETS}
        self.assertEqual(before, after)
        self.assertTrue(any(not b["abstain"] for b in before.values()))

    def test_a_past_grid_endpoint_does_change_the_band(self):
        prices, end = grid_fixture(15, 14)
        base = ch.challenger_band({"W": prices}, end, 1.0, 14, "BTC")
        t = end - 7 * 14 * DAY
        changed = dict(prices)
        changed[t] = (changed[t][0] * 1.5, changed[t][1])
        self.assertNotEqual(base["q"], ch.challenger_band({"W": changed}, end, 1.0, 14, "BTC")["q"])

    def test_every_read_goes_through_the_cutoff_view(self):
        prices, end = grid_fixture(12, 28)
        seen = []
        real = wf.Known.get

        def spy(self, t):
            seen.append((t, self.cutoff))
            return real(self, t)
        with mock.patch.object(wf.Known, "get", spy):
            ch.challenger_band({"W": prices}, end, 1.0, 28, "ETHBTC")
        self.assertTrue(seen)
        self.assertTrue(all(t <= c for t, c in seen))

    def test_issue_cutoff_is_the_2477_monday(self):
        with no_network():
            issues, _ = wf.build_issues({"A": iid_walk(4, 60, START)})
        sample = issues[30]
        ch.attach_challenger({"A": iid_walk(4, 60, START)}, [sample])
        for d in wf.HORIZONS:
            self.assertEqual(sample["ch_n_hist"][d],
                             len(ch.window_returns({"A": iid_walk(4, 60, START)}, sample["monday"], d, "BTC")))


class RatioTests(unittest.TestCase):
    def test_ethbtc_band_comes_from_the_ratio_series_not_the_legs(self):
        prices, end = grid_fixture(20, 30)
        windows = {"W": prices}
        step = 30 * DAY
        j0 = -(-START // step)
        ratio = [math.log((prices[(j + 1) * step][1] / prices[(j + 1) * step][0]) / (prices[j * step][1] / prices[j * step][0]))
                 for j in range(j0, j0 + 20)]
        xs = sorted(ratio)
        band = ch.challenger_band(windows, end, 1.0, 30, "ETHBTC")
        for p in ch.QUANTILE_PS:
            self.assertAlmostEqual(band["q"][p], ch.quantile6(xs, p), places=12)
        eth = ch.challenger_band(windows, end, 1.0, 30, "ETH")["q"]
        btc = ch.challenger_band(windows, end, 1.0, 30, "BTC")["q"]
        leg_diff = {p: eth[p] - btc[p] for p in ch.QUANTILE_PS}
        cross = (eth[0.90] - btc[0.10], eth[0.10] - btc[0.90])               # the _cross-style stacking of the legs
        self.assertNotAlmostEqual(band["q"][0.25], leg_diff[0.25], places=6)
        self.assertLess(band["q"][0.90] - band["q"][0.10], cross[0] - cross[1])


class CalibrationOnIidFixtureTests(unittest.TestCase):
    def test_coverage_is_close_to_nominal_on_iid_returns(self):
        with no_network():
            res = ch.evaluate({"A": iid_walk(20261208, 200, START), "B": iid_walk(7, 200, START + 2000 * DAY)})
        pooled = {50: [], 80: []}
        for key, cell in res["cells"].items():
            self.assertGreaterEqual(cell["n_eff"], wf.MIN_NEFF, key)
            for level in (50, 80):
                cov = cell[f"CH{level}"]["coverage"]
                pooled[level].append(cov)
                self.assertLess(abs(cov - level / 100), 0.15, (key, level, cov))
                self.assertNotIn(f"MISCALIBRATED_ADJ_{level}", cell["verdicts"], key)
        for level, covs in pooled.items():
            self.assertLess(abs(sum(covs) / len(covs) - level / 100), 0.06, (level, covs))
        self.assertNotEqual(res["H1"], "REJECTED")


class HarnessReuseTests(unittest.TestCase):
    def test_imports_rather_than_copies_the_2477_harness(self):
        src = SCRIPT.read_text(encoding="utf-8")
        for name in ("def load_windows", "def build_issues", "def greedy_nonoverlap", "def wilson", "def mean_ci",
                     "def score_row", "class Known", "def forecast_issue"):
            self.assertNotIn(name, src)
        self.assertIs(ch.wf.greedy_nonoverlap, wf.greedy_nonoverlap)
        self.assertEqual(ch.DATA, wf.DATA)


class ReproductionTests(unittest.TestCase):
    def test_committed_results_reproduce_byte_identically(self):
        out = SCRIPT.parent / "RESULTS.json"
        with no_network():
            text = wf.dumps(ch.run(ch.DATA))
        self.assertEqual(text, out.read_text(encoding="utf-8"))
        self.assertIn('"data_sha256": "' + wf.DATA_SHA256 + '"', text)
        self.assertIn('"prereg_commit": "' + ch.PREREG_COMMIT + '"', text)

    def test_committed_results_stay_reviewable_in_a_pull_request(self):
        """The merged #2477 harness writes one line per top-level key and per cell (#2477 commit 2892fd3b), because
        GitHub's API returns no patch for a ~3,000-line indented RESULTS.json and S1's brief then marks the PR
        no_patch. The challenger writes through the same dumps, so its committed file must be in that form too."""
        text = (SCRIPT.parent / "RESULTS.json").read_text(encoding="utf-8")
        self.assertLessEqual(text.count("\n"), 200)
        self.assertEqual(text, wf.dumps(json.loads(text)))

    def test_harness_change_since_the_reviewed_run_is_declared(self):
        """Rebinding to the merged harness is honest only if the binding says what changed: the reproduction gate and
        the canonical RESULTS.json text, never a metric."""
        b = ch.verify_binding()
        self.assertEqual(b["harness_change_since_original_run"],
                         "REPRODUCTION_BINDING_GATE_CANONICAL_RESULTS_TEXT_AND_HISTORICAL_ISSUER_LOAD_ONLY_METRICS_IDENTICAL")
        self.assertEqual(b["harness_git_blob_reviewed_stack"], "63309a5c83e94f763891c467a37680e23f97b8ad")
        self.assertEqual(b["harness_git_blob_pre_historical_load"], "5891bd13bae444c495121e1ea9602f1affd382b8")


class ReproductionBindingTests(unittest.TestCase):
    def test_preregistration_cites_the_pinned_tape(self):
        text = (SCRIPT.parent / "PREREGISTRATION.md").read_text(encoding="utf-8")
        self.assertIn(f"`{wf.DATA.relative_to(ROOT)}`, sha256 `{wf.DATA_SHA256}`", text)
        self.assertIn(ch.BASE_COMMIT, text)

    def test_binding_covers_tape_issuer_and_harness(self):
        b = ch.verify_binding()
        self.assertEqual(b["status"], "BOUND_TO_PREREGISTRATION")
        self.assertEqual((b["tape_sha256"], b["tape_git_blob"]), (wf.DATA_SHA256, wf.DATA_GIT_BLOB))
        self.assertEqual(b["issuer_git_blob"], wf.ISSUER_GIT_BLOB)
        self.assertEqual(b["harness_git_blob"], wf.git_blob(ch.HARNESS.read_bytes()))
        self.assertEqual(b["harness_git_blob"], ch.HARNESS_GIT_BLOB)
        meta = json.loads((SCRIPT.parent / "RESULTS.json").read_text(encoding="utf-8"))["meta"]
        self.assertEqual(meta["reproduction_binding"], b)
        self.assertEqual(meta["harness_sha256"], b["harness_sha256"])
        self.assertEqual(meta["data_path"], str(wf.DATA.relative_to(ROOT)))

    def test_tampered_pins_refuse_before_any_computation(self):
        for mod, name, bad in ((wf, "DATA_SHA256", "0" * 64), (wf, "DATA_GIT_BLOB", "0" * 40),
                               (wf, "ISSUER_GIT_BLOB", "0" * 40), (ch, "HARNESS_GIT_BLOB", "0" * 40)):
            with mock.patch.object(mod, name, bad), mock.patch.object(ch, "evaluate", side_effect=AssertionError("computed")):
                with self.assertRaises(wf.BindingError, msg=name):
                    ch.run()
                with tempfile.TemporaryDirectory() as tmp:
                    out = Path(tmp) / "RESULTS.json"
                    for extra in ([], ["--check"]):
                        self.assertEqual(ch.main(["--out", str(out)] + extra), 2, name)
                        self.assertFalse(out.exists(), name)

    def test_official_results_never_come_from_a_fixture_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            fixture = Path(tmp) / "SYNTHETIC_tape.csv.gz"
            shutil.copyfile(wf.DATA, fixture)                            # right bytes, wrong (fixture) path
            out = Path(tmp) / "out.json"
            with mock.patch.object(ch, "evaluate", side_effect=AssertionError("computed")):
                with self.assertRaises(wf.BindingError):
                    ch.run(fixture)
                for extra in ([], ["--check"]):
                    self.assertEqual(ch.main(["--data", str(fixture), "--out", str(out)] + extra), 2)
                    self.assertFalse(out.exists())

    def test_results_declare_the_tape_closure(self):
        text = (SCRIPT.parent / "RESULTS.md").read_text(encoding="utf-8")
        self.assertIn("TAPE_CLOSED_FOR_ORACLE_TUNING", text)
        self.assertIn("#2477", text)
        self.assertIn("#2481", text)


if __name__ == "__main__":
    unittest.main()

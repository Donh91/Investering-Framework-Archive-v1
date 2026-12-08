"""F-INT scorer and E1 runner tests (WO-CN2-02).

The Challenger A reproduction uses committed Archive files only: the W47/W48
fixture holds the scorer inputs, and each test checks them against the
committed issuance, freeze, hourly tape and scored records.
"""
import contextlib
import copy
import datetime as dt
import hashlib
import io
import json
import random
import runpy
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from scripts.research import task2_challenger_a_sqrt_t_vol_band_v1 as challenger_a  # noqa: E402
from scripts.research.scoreboard_1596 import interval_family, runner, schema, verdict  # noqa: E402
from tests.research.scoreboard_1596 import scoreboard_support as sup  # noqa: E402

FIXTURE = json.loads((sup.FIXTURES / "challenger_a_w47_w48.json").read_text())
E1 = "E1_CN_DAILY_CLOSE_BAND_v1"
SUBJECT, RW = "CN_OFFICIAL_DAILY_BAND", "B_RW"


def challenger_rows(week):
    rows = []
    for row in FIXTURE["weeks"][week]["rows"]:
        row = copy.deepcopy(row)
        row["forecasts"]["EQW_PRIOR"] = interval_family.eqw_band(row["prior_week_close"], row["forecasts"]["CN"])
        rows.append(row)
    return rows


class ChallengerAReproductionTests(unittest.TestCase):
    """W47 A 0.171928 / CN 0.311269 and W48 A 0.15665 / CN 0.069263, exactly."""

    def score(self, week):
        reg, _ = sup.registration(E1)
        alpha = interval_family.family_params(reg)["alpha"]
        scored, excluded = interval_family.score_rows(challenger_rows(week), ["A", "CN", "EQW_PRIOR"], alpha,
                                                      sup.utc("2026-12-03T00:00:00Z"))
        return scored, excluded

    def test_every_row_reproduces_the_committed_score_exactly(self):
        for week in ("2026-W47", "2026-W48"):
            scored, excluded = self.score(week)
            self.assertEqual(sum(excluded.values()), 0)
            self.assertEqual(len(scored), 14)
            expected = {(r["asset"], r["day"]): r["expected_committed_row"] for r in FIXTURE["weeks"][week]["rows"]}
            for row in scored:
                want = expected[(row["asset"], row["day"])]
                for fid in ("A", "CN", "EQW_PRIOR"):
                    self.assertEqual(row["forecasts"][fid]["interval_score"], want[f"{fid}_interval_score"],
                                     (week, row["asset"], row["day"], fid))
                self.assertEqual(row["forecasts"]["A"]["covered"], want["A_close_0.8_covered"])
                self.assertEqual(row["forecasts"]["CN"]["covered"], want["CN_close_covered"])
                self.assertEqual(row["forecasts"]["EQW_PRIOR"]["covered"], want["EQW_PRIOR_close_covered"])

    def test_week_means_reproduce_the_committed_aggregates(self):
        published = {"2026-W47": {"A": 0.171928, "CN": 0.311269, "winner": "A"},
                     "2026-W48": {"A": 0.15665, "CN": 0.069263, "winner": "CN"}}
        for week, want in published.items():
            scored, _ = self.score(week)
            [table] = interval_family.week_table(scored, "A", ["CN", "EQW_PRIOR"], 8, 0.0)
            means6 = table["mean_interval_score_6"]
            self.assertEqual(means6["A"], want["A"])
            self.assertEqual(means6["CN"], want["CN"])
            agg = FIXTURE["weeks"][week]["expected_aggregate_mean_6"]
            self.assertEqual(means6, {"A": agg["A_interval_score"], "CN": agg["CN_interval_score"],
                                      "EQW_PRIOR": agg["EQW_PRIOR_interval_score"]})
            self.assertTrue(table["valid"])
            winner = "A" if table["results"]["CN"] == interval_family.WIN else "CN"
            self.assertEqual(winner, want["winner"])
            self.assertEqual(winner, FIXTURE["weeks"][week]["expected_week_winner"])

    def test_expected_rows_are_the_committed_scored_rows(self):
        for week, info in FIXTURE["weeks"].items():
            year, wk = week.split("-W")
            scored = json.loads((sup.REPO_ROOT / f"06_RESEARCH_LAB/task2_challenger_a/scored/{year}/W{wk}/"
                                 "CHALLENGER_A_FIRST_MATURE_SCORE.json").read_text())
            committed = {(r["asset"], r["day"]): r for r in scored["rows"]}
            self.assertEqual(len(committed), len(info["rows"]))
            for row in info["rows"]:
                want = committed[(row["asset"], row["day"])]
                for key, value in row["expected_committed_row"].items():
                    self.assertEqual(want[key], value, (week, row["asset"], row["day"], key))

    def test_fixture_inputs_are_the_committed_sources(self):
        for week, info in FIXTURE["weeks"].items():
            for rel, digest in info["sources"].items():
                self.assertEqual(hashlib.sha256((sup.REPO_ROOT / rel).read_bytes()).hexdigest(), digest, rel)
            year, wk = week.split("-W")
            issuance = json.loads((sup.REPO_ROOT / f"06_RESEARCH_LAB/task2_challenger_a/issued/{year}/W{wk}/"
                                   "CHALLENGER_A_FROZEN_ISSUANCE.json").read_text())
            freeze = json.loads((sup.REPO_ROOT / f"05_CYCLE_NAVIGATOR/weekly/{year}/W{wk}/"
                                 "CYCLE_NAVIGATOR_FORECAST_FREEZE.json").read_text())
            scored = json.loads((sup.REPO_ROOT / f"06_RESEARCH_LAB/task2_challenger_a/scored/{year}/W{wk}/"
                                 "CHALLENGER_A_FIRST_MATURE_SCORE.json").read_text())
            self.assertEqual(info["hourly_bars_commit_sha"], scored["hourly_bars_commit_sha"])
            for row in info["rows"]:
                asset = issuance["assets"][row["asset"]]
                day = next(d for d in asset["days"] if d["day"] == row["day"])
                self.assertEqual(row["forecasts"]["A"], day["band"]["close"]["0.8"])
                self.assertEqual(tuple(row["forecasts"]["CN"]), challenger_a.cn_bands(freeze, row["asset"])[row["day"]])
                self.assertEqual(row["p0"], asset["P0"])
                self.assertEqual(row["prior_week_close"], asset["prior_week_close"])
                self.assertEqual(row["source_sha256"], info["sources"][
                    f"06_RESEARCH_LAB/task2_challenger_a/scored/{year}/W{wk}/CHALLENGER_A_FIRST_MATURE_SCORE.json"])

    def test_outcome_is_the_last_hourly_close_of_each_day_on_the_committed_tape(self):
        for week, info in FIXTURE["weeks"].items():
            year, wk = week.split("-W")
            issuance = json.loads((sup.REPO_ROOT / f"06_RESEARCH_LAB/task2_challenger_a/issued/{year}/W{wk}/"
                                   "CHALLENGER_A_FROZEN_ISSUANCE.json").read_text())
            monday = challenger_a.week_monday(int(year), int(wk))
            bars = challenger_a.load_hourly(sup.REPO_ROOT, monday, monday + dt.timedelta(days=7))
            for row in info["rows"]:
                day = next(d for d in issuance["assets"][row["asset"]]["days"] if d["day"] == row["day"])
                realized = challenger_a.realized(bars, row["asset"], challenger_a.utc(day["scored_from_utc"]),
                                                 challenger_a.utc(day["end_utc"]))
                self.assertIsNotNone(realized, (week, row["asset"], row["day"]))
                self.assertEqual(realized["close"], row["y"])
                self.assertEqual(realized["bars"], row["y_bars"])

    def test_the_interval_score_is_the_shared_challenger_a_formula(self):
        self.assertEqual(interval_family.interval_score(99.0, 101.0, 100.0, 0.2), 2.0)
        self.assertAlmostEqual(interval_family.interval_score(99.0, 101.0, 102.0, 0.2), 2.0 + 10.0)
        self.assertAlmostEqual(interval_family.interval_score(99.0, 101.0, 98.5, 0.2), 2.0 + 5.0)
        with self.assertRaises(ValueError):
            interval_family.interval_score(101.0, 99.0, 100.0, 0.2)


# --------------------------------------------------------------------------- synthetic E1 rows
def e1_rows(week, *, cn=(99.5, 101.5), rw=(96.0, 104.0), ys=None):
    """14 asset-days. Default: CN covers 12/14 and beats both baselines."""
    ys = ys if ys is not None else [101.2] * 12 + [102.0] * 2
    start = schema.week_start(week)
    rows = []
    for i, (asset, day) in enumerate((a, d) for a in ("BTC", "ETH") for d in range(1, 8)):
        y_bar = start + dt.timedelta(days=day - 1, hours=23)
        clock = sup.z(start - dt.timedelta(hours=16))
        rows.append({
            "week": week, "asset": asset, "day": day, "y": ys[i], "y_bar_open_utc": sup.z(y_bar), "p0": 100.0,
            "forecasts": {SUBJECT: list(cn), RW: list(rw)},
            "issue_clocks": {SUBJECT: clock, RW: clock},
            "source_commit": sup.COMMIT, "source_sha256": "d" * 64,
            # committed 10 minutes after the 23:00Z bar closes, so day 7 lands in the next ISO week
            "committed_at_utc": sup.z(y_bar + dt.timedelta(hours=1, minutes=10)),
        })
    return rows


def run_e1(rows, now, **kw):
    reg, digest = sup.registration(E1)
    return runner.run(reg, {"rows": rows, **kw}, sup.utc(now), registration_sha256=digest, lock_commit_utc=sup.LOCK)


WEEKS8 = schema.weeks_from("2026-W50", 8)


class E1RunnerTests(unittest.TestCase):
    def test_pass_at_l1_after_eight_decisive_weeks(self):
        rows = [r for w in WEEKS8 for r in e1_rows(w)]
        doc = run_e1(rows, "2027-02-01T07:00:00Z")
        self.assertEqual(doc["verdict"], schema.PASS, doc["looks"])
        [look] = doc["looks"]
        self.assertEqual(look["look"], "L1")
        self.assertEqual(look["wins"], {"B_EQW": 8, "B_RW": 8})
        self.assertEqual(look["sign_test_p"]["B_RW"], 1 / 256)
        self.assertEqual(look["pooled_covered"], 96)
        self.assertEqual(look["pooled_paired"], 112)
        self.assertEqual(doc["parameters"]["alpha"], 0.2)
        self.assertEqual(doc["weeks"][0]["mean_interval_score_6"],
                         {SUBJECT: round((12 * 0.02 + 2 * 0.07) / 14, 6),
                          "B_EQW": round((12 * 0.04 + 2 * 0.12) / 14, 6), RW: 0.08})

    def test_a_week_is_scored_only_after_its_end_plus_the_grace(self):
        # Day 7 rows reach main at 00:10Z, after the week end: before the cutoff nothing is scored.
        self.assertEqual(run_e1(e1_rows(WEEKS8[0]), "2026-12-14T05:59:59Z")["weeks"], [])
        doc = run_e1(e1_rows(WEEKS8[0]), "2026-12-14T06:00:00Z")
        self.assertEqual(doc["weeks"][0]["paired_rows"], 14)

    def test_an_outcome_committed_after_its_arrival_cutoff_is_untestable(self):
        rows = e1_rows(WEEKS8[0])
        y_close = sup.utc(rows[0]["y_bar_open_utc"]) + dt.timedelta(hours=1)
        rows[0]["committed_at_utc"] = sup.z(y_close + dt.timedelta(hours=6))  # at the cutoff: read
        rows[1]["committed_at_utc"] = sup.z(sup.utc(rows[1]["y_bar_open_utc"]) + dt.timedelta(hours=7, seconds=1))
        doc = run_e1(rows, "2026-12-14T07:00:00Z")
        reasons = {(r["asset"], r["day"]): r["reason"] for r in doc["rows"] if r["status"] == schema.UNTESTABLE}
        self.assertEqual(reasons, {("BTC", 2): "OUTCOME_COMMITTED_AFTER_ARRIVAL_CUTOFF"})

    def test_an_unknown_y_bar_is_untestable_under_each_guard(self):
        # Round-2 review N38: each guard refuses a row whose y bar is unknown on its own.
        base = e1_rows(WEEKS8[0])[0]
        ids = list(base["forecasts"])
        for bad in (None, "garbage", "2026-12-07T23:00:00"):
            row = {**base, "y_bar_open_utc": bad}
            for clocks, grace in ((True, None), (False, dt.timedelta(hours=6)), (True, dt.timedelta(hours=6))):
                with self.subTest(y_bar=bad, issue_clocks=clocks, grace=grace):
                    out = interval_family.score_row(row, ids, 0.2, require_issue_clocks=clocks, grace=grace)
                    self.assertEqual((out["status"], out["reason"]), (schema.UNTESTABLE, "OUTCOME_BAR_UNKNOWN"))

    def test_probe_d3_reissued_or_late_rows_never_change_a_given_pass(self):
        # Round-3 review MAJOR (F-INT): an L1 PASS used to become RUNNING after re-issued rows arrived.
        rows = [r for w in WEEKS8 for r in e1_rows(w)]
        given = run_e1(rows, "2027-02-01T07:00:00Z")
        self.assertEqual((given["verdict"], len(given["decisive_weeks"])), (schema.PASS, 8))
        late = []
        for r in e1_rows(WEEKS8[0])[:7]:
            reissued = copy.deepcopy(r)
            reissued["forecasts"][SUBJECT] = [95.0, 105.0]
            reissued["issue_clocks"][SUBJECT] = "2027-02-02T09:00:00Z"  # ISSUED_AFTER_OUTCOME_BAR on its own
            late.append(reissued)
        for r in e1_rows(WEEKS8[1])[7:]:
            backfill = dict(r, y=90.0, committed_at_utc="2027-02-02T09:00:00Z")  # after its arrival cutoff
            late.append(backfill)
        for r in e1_rows(WEEKS8[2])[:2]:
            late.append(dict(r, week=WEEKS8[3]))  # its y bar is not a bar of that week
        doc = run_e1(rows + late, "2027-02-02T10:00:00Z")
        self.assertEqual((doc["verdict"], doc["decisive_weeks"]), (schema.PASS, given["decisive_weeks"]))
        self.assertEqual([lk["wins"] for lk in doc["looks"]], [lk["wins"] for lk in given["looks"]])
        reasons = sorted(r["reason"] for r in doc["rows"] if r["status"] == schema.UNTESTABLE)
        self.assertEqual(reasons, sorted(["ISSUED_AFTER_OUTCOME_BAR"] * 7
                                         + ["OUTCOME_COMMITTED_AFTER_ARRIVAL_CUTOFF"] * 7
                                         + ["OUTCOME_BAR_NOT_ROW_DAY"] * 2))

    def test_the_y_bar_must_be_the_23z_bar_of_the_rows_week_and_day(self):
        base = e1_rows(WEEKS8[0])[2]  # BTC day 3
        ids = list(base["forecasts"])
        bar = sup.utc(base["y_bar_open_utc"])
        grace = dt.timedelta(hours=6)
        for label, change, reason in (
                ("own_bar", {}, None),
                ("next_day_bar", {"y_bar_open_utc": sup.z(bar + dt.timedelta(days=1)),
                                  "committed_at_utc": sup.z(bar + dt.timedelta(days=1, hours=2))},
                 "OUTCOME_BAR_NOT_ROW_DAY"),
                ("22z_bar", {"y_bar_open_utc": sup.z(bar - dt.timedelta(hours=1))}, "OUTCOME_BAR_NOT_ROW_DAY"),
                # day 8 and True each carry the bar they would name (next Monday, this Monday)
                ("day_out_of_range", {"day": 8, "y_bar_open_utc": sup.z(bar + dt.timedelta(days=5)),
                                      "committed_at_utc": sup.z(bar + dt.timedelta(days=5, hours=2))},
                 "OUTCOME_BAR_NOT_ROW_DAY"),
                ("day_is_a_bool", {"day": True, "y_bar_open_utc": sup.z(bar - dt.timedelta(days=2)),
                                   "committed_at_utc": sup.z(bar - dt.timedelta(days=2) + dt.timedelta(hours=2))},
                 "OUTCOME_BAR_NOT_ROW_DAY"),
                ("day_is_a_string", {"day": "3"}, "OUTCOME_BAR_NOT_ROW_DAY"),
                ("week_malformed", {"week": "2026-50"}, "OUTCOME_BAR_NOT_ROW_DAY"),
                ("week_not_a_string", {"week": None}, "OUTCOME_BAR_NOT_ROW_DAY")):
            with self.subTest(label=label):
                out = interval_family.score_row({**base, **change}, ids, 0.2, require_issue_clocks=True, grace=grace)
                want = (schema.SCORED, None) if reason is None else (schema.UNTESTABLE, reason)
                self.assertEqual((out["status"], out["reason"]), want)

    def test_an_asset_outside_the_unit_is_untestable_never_an_extra_row(self):
        # Round-4 review: a "btc" twin used to turn a 7-row invalid week into a valid 8-row week.
        rows = e1_rows(WEEKS8[0])[:7]
        self.assertFalse(run_e1(rows, "2026-12-14T07:00:00Z")["weeks"][0]["valid"])
        for asset in ("btc", " BTC", "BTC ", "SOL", None, ["BTC"]):
            with self.subTest(asset=asset):
                # Two twins: an out-of-unit row keeps its own reason and never counts as a duplicate.
                doc = run_e1(rows + [dict(rows[0], asset=asset), dict(rows[0], asset=asset)], "2026-12-14T07:00:00Z")
                week = doc["weeks"][0]
                self.assertEqual((week["paired_rows"], week["valid"]), (7, False))
                self.assertEqual([r["reason"] for r in doc["rows"] if r["asset"] == asset], ["ASSET_OUTSIDE_UNIT"] * 2)
        doc = run_e1(rows + [copy.deepcopy(rows[0])], "2026-12-14T07:00:00Z")  # a true twin is a duplicate
        self.assertEqual(doc["weeks"][0]["paired_rows"], 6)

    def test_malformed_fields_and_method_flags_never_crash_or_end_the_registration(self):
        rows = [r for w in WEEKS8 for r in e1_rows(w)]
        bad = [dict(rows[0], forecasts="x"), dict(rows[1], issue_clocks=5), dict(rows[2], week=["2026-W50"]),
               *rows[3:]]
        doc = run_e1(bad, "2027-02-01T07:00:00Z")
        reasons = {(r["asset"], r["day"], str(r["week"])): r["reason"] for r in doc["rows"]
                   if r["status"] == schema.UNTESTABLE}
        self.assertEqual(reasons, {("BTC", 2, WEEKS8[0]): "ISSUE_CLOCK_UNKNOWN"})
        self.assertEqual([r["reason"] for r in doc["rows"] if (r["asset"], r["day"]) == ("BTC", 1)
                          and r["week"] == WEEKS8[0]], ["FORECAST_MISSING"])
        for flag in ("false", 0, 1, 1.0, None, [0], float("nan")):
            with self.subTest(flag=repr(flag)):
                self.assertEqual(run_e1(rows, "2027-02-01T07:00:00Z", method_changed=flag)["verdict"], schema.PASS)
        self.assertEqual(run_e1(rows, "2027-02-01T07:00:00Z", method_changed=True)["verdict"],
                         schema.ENDED_METHOD_CHANGED)

    def test_a_late_row_keeps_its_own_reason_beside_an_on_time_duplicate(self):
        rows = e1_rows(WEEKS8[0])
        late = dict(rows[0], committed_at_utc="2027-01-02T00:00:00Z")
        doc = run_e1(rows + [copy.deepcopy(rows[0]), late], "2027-01-03T00:00:00Z")
        reasons = sorted(r["reason"] for r in doc["rows"] if (r["asset"], r["day"]) == ("BTC", 1))
        self.assertEqual(reasons, sorted([schema.DUPLICATE_ROW] * 2 + ["OUTCOME_COMMITTED_AFTER_ARRIVAL_CUTOFF"]))

    def test_malformed_rows_and_non_finite_numbers_never_crash_or_pass(self):
        rows = e1_rows(WEEKS8[0])
        good = run_e1(rows, "2026-12-14T07:00:00Z")
        for junk in ("garbage", 7, None, ["x"]):
            with self.subTest(junk=junk):
                out = run_e1(rows + [junk], "2026-12-14T07:00:00Z")
                self.assertEqual((out["rows"], out["excluded"][schema.EXCLUDED_PROVENANCE]), (good["rows"], 1))
        for value in (float("nan"), float("inf")):
            with self.subTest(value=value):
                bad = copy.deepcopy(rows)
                bad[0]["y"] = value
                bad[1]["forecasts"][SUBJECT] = [value, 101.5]
                out = run_e1(bad, "2026-12-14T07:00:00Z")
                reasons = {(r["asset"], r["day"]): r["reason"] for r in out["rows"]}
                self.assertEqual((reasons[("BTC", 1)], reasons[("BTC", 2)]), ("OUTCOME_MISSING", "FORECAST_MISSING"))
                self.assertEqual(out["weeks"][0]["paired_rows"], 12)
        out = run_e1("not-a-list", "2026-12-14T07:00:00Z")
        self.assertEqual((out["verdict"], out["rows"]), (schema.RUNNING, []))

    def test_duplicate_asset_days_are_untestable_never_extra_rows(self):
        # Probe P5: 4 asset-days, each twice, used to give paired_rows=8 and a valid week.
        rows = e1_rows(WEEKS8[0])[:4]
        doc = run_e1(rows + copy.deepcopy(rows), "2026-12-14T07:00:00Z")
        week = doc["weeks"][0]
        self.assertEqual((week["paired_rows"], week["untestable_rows"], week["valid"]), (0, 8, False))
        self.assertEqual({r["reason"] for r in doc["rows"]}, {schema.DUPLICATE_ROW})
        rows = e1_rows(WEEKS8[0])
        doc = run_e1(rows + copy.deepcopy(rows[:1]), "2026-12-14T07:00:00Z")
        self.assertEqual((doc["weeks"][0]["paired_rows"], doc["weeks"][0]["untestable_rows"]), (13, 2))

    def test_a_week_is_decisive_only_against_every_comparator(self):
        # CN centred on P0 with the B_EQW width ties B_EQW exactly, while it beats B_RW.
        rows = e1_rows(WEEKS8[0], cn=(99.0, 101.0), rw=(96.0, 104.0), ys=[100.5] * 14)
        doc = run_e1(rows, "2026-12-14T07:00:00Z")
        week = doc["weeks"][0]
        self.assertEqual(week["results"], {"B_EQW": interval_family.TIE, "B_RW": interval_family.WIN})
        self.assertFalse(week["decisive"])
        self.assertEqual(doc["decisive_weeks"], [])

    def test_the_equal_width_comparator_is_built_by_its_registered_construction(self):
        reg, _ = sup.registration(E1)
        p = interval_family.family_params(reg)
        self.assertEqual(p["constructions"], {"B_EQW": interval_family.EQUAL_WIDTH_AROUND_P0, "B_RW": "FROZEN_FORECAST_BAND"})
        rows = e1_rows(WEEKS8[0])
        for r in rows:
            r["forecasts"]["B_EQW"] = [1.0, 1000.0]  # a supplied band is never used
        doc = run_e1(rows, "2026-12-14T07:00:00Z")
        self.assertEqual(doc["rows"][0]["forecasts"]["B_EQW"]["low"], 99.0)
        self.assertEqual(doc["rows"][0]["forecasts"]["B_EQW"]["high"], 101.0)

    def test_running_until_the_eighth_week_is_complete_plus_the_grace(self):
        rows = [r for w in WEEKS8 for r in e1_rows(w)]
        doc = run_e1(rows, "2027-02-01T05:59:59Z")
        self.assertEqual(doc["verdict"], schema.RUNNING)
        self.assertEqual(doc["decisive_weeks"], WEEKS8[:7])
        self.assertEqual(run_e1(rows, "2027-02-01T06:00:00Z")["verdict"], schema.PASS)

    def test_coverage_outside_the_band_blocks_pass(self):
        rows = [r for w in WEEKS8 for r in e1_rows(w, ys=[101.2] * 14)]  # CN covers 14/14 = 1.0
        doc = run_e1(rows, "2027-02-01T07:00:00Z")
        self.assertEqual(doc["looks"][0]["pooled_coverage"], 1.0)
        self.assertFalse(doc["looks"][0]["coverage_ok"])
        self.assertEqual(doc["verdict"], schema.INCONCLUSIVE)

    def test_reversed_when_the_random_walk_band_wins_seven(self):
        bad = dict(cn=(99.5, 101.5), rw=(100.0, 102.0), ys=[101.0] * 12 + [103.0] * 2)
        rows = [r for w in WEEKS8[:7] for r in e1_rows(w, **bad)] + e1_rows(WEEKS8[7])
        doc = run_e1(rows, "2027-02-01T07:00:00Z")
        self.assertEqual(doc["looks"][0]["losses"]["B_RW"], 7)
        self.assertEqual(doc["looks"][0]["reversed_by"], ["B_RW"])
        self.assertEqual(doc["verdict"], schema.REVERSED)

    def test_a_tied_week_is_skipped_for_every_comparator(self):
        tie = e1_rows(WEEKS8[0], cn=(96.0, 104.0), rw=(96.0, 104.0))
        doc = run_e1(tie + e1_rows(WEEKS8[1]), "2026-12-21T07:00:00Z")
        self.assertEqual(doc["weeks"][0]["results"]["B_RW"], interval_family.TIE)
        self.assertFalse(doc["weeks"][0]["decisive"])
        self.assertEqual(doc["decisive_weeks"], [WEEKS8[1]])

    def test_week_validity_needs_eight_paired_asset_days(self):
        for observed, valid in ((7, False), (8, True)):
            ys = [101.2] * observed + [None] * (14 - observed)
            doc = run_e1(e1_rows(WEEKS8[0], ys=ys), "2026-12-14T07:00:00Z")
            week = doc["weeks"][0]
            self.assertEqual((week["paired_rows"], week["untestable_rows"]), (observed, 14 - observed))
            self.assertEqual(week["valid"], valid, observed)

    def test_a_missing_close_candle_is_untestable_never_a_pass(self):
        ys = [None] + [101.2] * 13
        doc = run_e1(e1_rows(WEEKS8[0], ys=ys), "2026-12-14T07:00:00Z")
        bad = [r for r in doc["rows"] if r["status"] == schema.UNTESTABLE]
        self.assertEqual([(r["asset"], r["day"], r["reason"]) for r in bad], [("BTC", 1, "OUTCOME_MISSING")])

    def test_a_row_committed_after_the_evaluation_is_excluded(self):
        rows = e1_rows(WEEKS8[0])
        rows[0]["committed_at_utc"] = "2026-12-14T07:00:01Z"
        doc = run_e1(rows, "2026-12-14T07:00:00Z")
        self.assertEqual(doc["excluded"][schema.EXCLUDED_LATE], 1)
        self.assertEqual(len(doc["rows"]), 13)
        del rows[1]["source_sha256"]
        doc = run_e1(rows, "2026-12-14T07:00:00Z")
        self.assertEqual(doc["excluded"][schema.EXCLUDED_PROVENANCE], 1)

    def test_a_forecast_issued_after_the_outcome_bar_is_untestable(self):
        rows = e1_rows(WEEKS8[0])
        rows[0]["issue_clocks"][RW] = rows[0]["y_bar_open_utc"]
        rows[1]["issue_clocks"].pop(SUBJECT)
        doc = run_e1(rows, "2026-12-14T07:00:00Z")
        reasons = {(r["asset"], r["day"]): r["reason"] for r in doc["rows"] if r["status"] == schema.UNTESTABLE}
        self.assertEqual(reasons, {("BTC", 1): "ISSUED_AFTER_OUTCOME_BAR", ("BTC", 2): "ISSUE_CLOCK_UNKNOWN"})

    def test_every_output_row_cites_its_commit_and_sha256(self):
        doc = run_e1(e1_rows(WEEKS8[0]), "2026-12-14T07:00:00Z")
        for row in doc["rows"]:
            self.assertEqual(row["provenance"]["source_commit"], sup.COMMIT)
            self.assertEqual(len(row["provenance"]["source_sha256"]), 64)
            self.assertIsNotNone(schema.parse_utc(row["provenance"]["committed_at_utc"]))

    def test_rerun_is_byte_identical_and_input_order_free(self):
        rows = [r for w in WEEKS8[:3] for r in e1_rows(w)]
        first = runner.render(run_e1(rows, "2027-01-01T00:00:00Z"))
        self.assertEqual(first, runner.render(run_e1(copy.deepcopy(rows), "2027-01-01T00:00:00Z")))
        shuffled = copy.deepcopy(rows)
        random.Random(1596).shuffle(shuffled)
        self.assertEqual(first, runner.render(run_e1(shuffled, "2027-01-01T00:00:00Z")))

    def test_cli_prints_the_same_bytes_and_requires_now(self):
        rows = [r for w in WEEKS8[:2] for r in e1_rows(w)]
        expected = runner.render(run_e1(rows, "2026-12-28T00:00:00Z"))
        with tempfile.TemporaryDirectory() as tmp:
            inputs = Path(tmp) / "inputs.json"
            inputs.write_text(json.dumps({"rows": rows}))
            base = ["--registration", str(sup.REGISTRATIONS / f"{E1}.json"), "--inputs", str(inputs),
                    "--lock-commit-utc", sup.z(sup.LOCK)]
            sink = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
            with contextlib.redirect_stdout(sink):
                self.assertEqual(runner.main(base + ["--now", "2026-12-28T00:00:00Z"]), 0)
            sink.flush()
            self.assertEqual(sink.buffer.getvalue(), expected)
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                runner.main(base)
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                runner.main(base + ["--now", "2026-12-28T00:00:00"])  # no offset


class IntervalPrimitiveTests(unittest.TestCase):
    def test_registration_parameters(self):
        reg, _ = sup.registration(E1)
        p = interval_family.family_params(reg)
        self.assertEqual((p["alpha"], p["tie_epsilon"], p["min_rows"]), (0.2, 1e-9, 8))
        self.assertEqual((p["subject"], p["comparators"]), (SUBJECT, ["B_EQW", RW]))

    def test_tie_epsilon_from_the_registration(self):
        reg, _ = sup.registration(E1)
        eps = interval_family.family_params(reg)["tie_epsilon"]
        self.assertEqual(interval_family.compare(0.1, 0.1 + 5e-10, eps), interval_family.TIE)
        self.assertEqual(interval_family.compare(0.1 + 5e-10, 0.1, eps), interval_family.TIE)
        self.assertEqual(interval_family.compare(0.1, 0.1 + 2e-9, eps), interval_family.WIN)
        self.assertEqual(interval_family.compare(0.1 + 2e-9, 0.1, eps), interval_family.LOSS)

    def test_coverage_is_inclusive_at_both_edges(self):
        self.assertTrue(interval_family.covered((99.0, 101.0), 99.0))
        self.assertTrue(interval_family.covered((99.0, 101.0), 101.0))
        self.assertFalse(interval_family.covered((99.0, 101.0), 98.99))

    def test_eqw_band_uses_the_reference_width(self):
        self.assertEqual(interval_family.eqw_band(100.0, [99.5, 101.5]), (99.0, 101.0))
        self.assertIsNone(interval_family.eqw_band(None, [99.5, 101.5]))
        self.assertIsNone(interval_family.eqw_band(100.0, [101.5, 99.5]))

    def test_a_band_needs_low_strictly_below_high(self):
        self.assertEqual(interval_family.as_band([99.0, 101.0]), (99.0, 101.0))
        self.assertIsNone(interval_family.as_band([100.0, 100.0]))  # Challenger A requires lo < hi too
        self.assertIsNone(interval_family.as_band([0.0, 1.0]))
        self.assertIsNone(interval_family.as_band([1.0, float("inf")]))


class SweepIntervalTests(unittest.TestCase):
    """Round-6 exhaustive mutation sweep: F-INT primitives."""

    NOW = sup.utc("2026-12-14T07:00:00Z")

    def setUp(self):
        self.base = e1_rows(WEEKS8[0])[0]  # BTC day 1: y 101.2, P0 100, CN [99.5, 101.5]
        self.ids = list(self.base["forecasts"])

    def score(self, **change):
        return interval_family.score_row({**self.base, **change}, self.ids, 0.2)

    def test_the_published_result_labels_and_strict_comparisons(self):
        self.assertEqual((interval_family.WIN, interval_family.LOSS, interval_family.TIE), ("W", "L", "T"))
        for subject, comparator, eps in ((1.0, 1.0, 0.0), (1.0, 1.5, 0.5), (1.5, 1.0, 0.5)):
            with self.subTest(subject=subject, comparator=comparator, eps=eps):
                self.assertEqual(interval_family.compare(subject, comparator, eps), "T")

    def test_bands_below_one_are_bands(self):
        self.assertEqual(interval_family.as_band([0.5, 2.0]), (0.5, 2.0))
        self.assertEqual(interval_family.eqw_band(1.5, [1.0, 3.0]), (0.5, 2.5))
        self.assertIsNone(interval_family.eqw_band(1.0, [1.0, 3.0]))  # low at 0 is not a band
        self.assertIsNone(interval_family.eqw_band(0.5, [1.0, 3.0]))

    def test_alpha_must_lie_strictly_between_zero_and_one(self):
        reg, _ = sup.registration(E1)
        for alpha in (None, 0, 1, -0.5, 1.5, "x"):
            with self.subTest(alpha=alpha):
                bad = {**copy.deepcopy(reg), "alpha": alpha}
                with self.assertRaisesRegex(ValueError, "needs 0 < alpha < 1"):
                    interval_family.family_params(bad)
        self.assertEqual(interval_family.family_params({**copy.deepcopy(reg), "alpha": 0.5})["alpha"], 0.5)

    def test_a_comparator_without_a_construction_is_a_frozen_band(self):
        reg, _ = sup.registration(E1)
        reg = copy.deepcopy(reg)
        for c in reg["comparators"]:
            c.pop("construction", None)
        self.assertEqual(set(interval_family.family_params(reg)["constructions"].values()), {"FROZEN_FORECAST_BAND"})

    def test_malformed_issue_clocks_and_forecasts_never_crash(self):
        for clocks in (None, ["2026-12-06T08:00:00Z"], "2026-12-06T08:00:00Z"):
            with self.subTest(issue_clocks=clocks):
                out = interval_family.score_row({**self.base, "issue_clocks": clocks}, self.ids, 0.2,
                                                require_issue_clocks=True)
                self.assertEqual((out["status"], out["reason"]), (schema.UNTESTABLE, "ISSUE_CLOCK_UNKNOWN"))
        for forecasts in (None, [[99.5, 101.5]]):
            with self.subTest(forecasts=forecasts):
                out = self.score(forecasts=forecasts)
                self.assertEqual((out["status"], out["reason"], out["paired"]), (schema.SCORED, "FORECAST_MISSING", False))
                self.assertEqual(out["forecasts"], {fid: None for fid in self.ids})

    def test_day_zero_has_no_bar(self):
        self.assertIsNone(interval_family.row_day_bar({"day": 0, "week": WEEKS8[0]}))
        self.assertEqual(interval_family.row_day_bar({"day": 1, "week": WEEKS8[0]}), sup.utc("2026-12-07T23:00:00Z"))

    def test_score_row_needs_no_issue_clocks_by_default(self):
        out = self.score(issue_clocks={})
        self.assertEqual((out["status"], out["reason"], out["paired"]), (schema.SCORED, None, True))

    def test_outcome_and_normaliser_must_be_positive(self):
        cases = [("y", None, "OUTCOME_MISSING"), ("y", 0, "OUTCOME_MISSING"), ("y", -0.5, "OUTCOME_MISSING"),
                 ("y", 0.5, None), ("p0", None, "NORMALIZER_MISSING"), ("p0", 0, "NORMALIZER_MISSING"),
                 ("p0", -0.5, "NORMALIZER_MISSING"), ("p0", 0.5, None)]
        for field, value, reason in cases:
            with self.subTest(field=field, value=value):
                out = self.score(**{field: value})
                if reason is None:
                    self.assertEqual((out["status"], out["paired"]), (schema.SCORED, True))
                else:
                    self.assertEqual((out["status"], out["reason"], out["paired"], out["forecasts"]),
                                     (schema.UNTESTABLE, reason, False, {}))

    def test_width_is_the_band_width_over_p0(self):
        out = self.score()
        self.assertAlmostEqual(out["forecasts"][SUBJECT]["width"], 0.02, places=12)
        self.assertAlmostEqual(out["forecasts"][RW]["width"], 0.08, places=12)

    def test_duplicate_rows_are_unpaired_and_rows_sort_by_padded_day(self):
        scored, _ = interval_family.score_rows([self.base, copy.deepcopy(self.base)], self.ids, 0.2, self.NOW)
        self.assertEqual([(r["reason"], r["paired"]) for r in scored], [(schema.DUPLICATE_ROW, False)] * 2)
        rows = [{**self.base, "day": d} for d in (1000, "abcd", 10000, "abc")]
        scored, _ = interval_family.score_rows(rows, self.ids, 0.2, self.NOW)
        self.assertEqual([r["day"] for r in scored], ["abc", 1000, 10000, "abcd"])


class SweepRunnerTests(unittest.TestCase):
    """Round-6 exhaustive mutation sweep: the runner's digest and module entry point."""

    def test_the_inputs_digest_changes_with_the_inputs(self):
        rows = e1_rows(WEEKS8[0])
        first = run_e1(rows, "2026-12-14T07:00:00Z")["inputs_sha256"]
        changed = copy.deepcopy(rows)
        changed[0]["y"] = 101.3
        self.assertNotEqual(first, run_e1(changed, "2026-12-14T07:00:00Z")["inputs_sha256"])
        self.assertEqual(first, run_e1(list(reversed(rows)), "2026-12-14T07:00:00Z")["inputs_sha256"])

    def test_the_module_entry_point_prints_the_verdict(self):
        rows = e1_rows(WEEKS8[0])
        expected = runner.render(run_e1(rows, "2026-12-14T07:00:00Z"))
        with tempfile.TemporaryDirectory() as tmp:
            inputs = Path(tmp) / "inputs.json"
            inputs.write_text(json.dumps({"rows": rows}))
            argv = ["runner", "--registration", str(sup.REGISTRATIONS / f"{E1}.json"), "--inputs", str(inputs),
                    "--now", "2026-12-14T07:00:00Z", "--lock-commit-utc", sup.z(sup.LOCK)]
            sink = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
            with mock.patch.object(sys, "argv", argv), mock.patch.dict(sys.modules), \
                    contextlib.redirect_stdout(sink), self.assertRaises(SystemExit) as done:
                sys.modules.pop("scripts.research.scoreboard_1596.runner", None)  # run it fresh, as python -m does
                runpy.run_module("scripts.research.scoreboard_1596.runner", run_name="__main__")
            sink.flush()
        self.assertEqual((done.exception.code, sink.buffer.getvalue()), (0, expected))

    def test_non_finite_numbers_become_strings_and_a_non_object_is_kept_aside(self):
        inputs = {"rows": [{"y": float("nan"), "p0": float("inf"), "forecasts": {"X": [float("-inf"), 1.0]}}]}
        self.assertEqual(runner.normalize_inputs(inputs),
                         {"rows": [{"y": "NaN", "p0": "Infinity", "forecasts": {"X": ["-Infinity", 1.0]}}]})
        self.assertEqual(runner.normalize_inputs([1, float("nan")]), {"inputs_not_an_object": [1, "NaN"]})

    def test_the_record_header_cites_the_preregistration_and_denies_any_action(self):
        reg, _ = sup.registration(E1)
        doc = run_e1(e1_rows(WEEKS8[0]), "2026-12-14T07:00:00Z")
        self.assertEqual((doc["prereg_sha256"], doc["family"]), (reg["prereg_sha256"], "F-INT"))
        self.assertEqual(doc["authority"], {"research_only": True, "verdict_is_record_not_action": True,
                                            "dispatch": False, "trading": False, "paid_call": False})

    def test_a_verdict_outside_the_enum_is_refused(self):
        reg, digest = sup.registration(E1)
        with mock.patch.object(runner, "run_interval", return_value={"verdict": "BOGUS"}):
            with self.assertRaisesRegex(AssertionError, "verdict outside the enum: BOGUS"):
                runner.run(reg, {"rows": []}, sup.utc("2026-12-14T07:00:00Z"), registration_sha256=digest,
                           lock_commit_utc=sup.LOCK)

    def test_a_registration_that_is_not_an_object_is_invalid_never_a_crash(self):
        for reg in (None, ["x"]):
            with self.subTest(reg=reg):
                doc = runner.run(reg, {}, sup.utc("2026-12-14T07:00:00Z"), registration_sha256="0" * 64,
                                 lock_commit_utc=sup.LOCK)
                self.assertEqual((doc["verdict"], doc["errors"], doc["registration_id"], doc["family"]),
                                 (schema.INVALID_REGISTRATION, ["REGISTRATION_NOT_AN_OBJECT"], None, None))

    def test_unrounded_week_means_stay_internal(self):
        week = run_e1(e1_rows(WEEKS8[0]), "2026-12-14T07:00:00Z")["weeks"][0]
        self.assertNotIn("mean_interval_score", week)
        self.assertIn("mean_interval_score_6", week)

    def test_a_bar_record_without_a_document_holds_no_bar(self):
        record = {"doc": "2026-12-08T00:00:00Z", "source_commit": sup.COMMIT, "source_sha256": "e" * 64,
                  "committed_at_utc": "2026-12-08T01:10:00Z"}
        self.assertEqual(runner._bars([record], sup.utc("2026-12-09T00:00:00Z")), {})

    def test_the_cli_requires_every_argument_and_describes_itself(self):
        full = {"--registration": "r.json", "--inputs": "i.json", "--now": "2026-12-14T07:00:00Z",
                "--lock-commit-utc": "2026-12-01T00:00:00Z"}
        for flag in full:
            with self.subTest(missing=flag):
                argv = [x for k, v in full.items() if k != flag for x in (k, v)]
                err = io.StringIO()
                with contextlib.redirect_stderr(err), self.assertRaises(SystemExit) as done:
                    runner.main(argv)
                self.assertEqual(done.exception.code, 2)
                self.assertIn("the following arguments are required: " + flag, err.getvalue())
        out = io.StringIO()
        with contextlib.redirect_stdout(out), self.assertRaises(SystemExit):
            runner.main(["--help"])
        self.assertIn("Scoreboard #1596 runner: one locked registration plus committed inputs", " ".join(out.getvalue().split()))


class Round7IntervalTests(unittest.TestCase):
    """Round-7 union mutation sweep: record lists and band shapes (F-INT)."""

    def test_a_malformed_first_row_is_one_excluded_record(self):
        rows = [r for w in WEEKS8 for r in e1_rows(w)]
        for first in (None, "row", 7):
            with self.subTest(first=first):
                doc = run_e1([first, *rows], "2027-02-01T07:00:00Z")
                self.assertEqual(doc["verdict"], schema.PASS)
                self.assertEqual([(lk["look"], lk["wins"]) for lk in doc["looks"]], [("L1", {"B_EQW": 8, "B_RW": 8})])
                self.assertEqual(doc["excluded"][schema.EXCLUDED_PROVENANCE], 1)

    def test_rows_before_the_first_week_are_not_scored(self):
        rows = e1_rows("2026-W48") + [r for w in WEEKS8 for r in e1_rows(w)]
        doc = run_e1(rows, "2027-02-01T07:00:00Z")
        self.assertEqual((doc["verdict"], [w["week"] for w in doc["weeks"]]), (schema.PASS, WEEKS8))

    def test_a_band_is_a_two_item_list_or_tuple(self):
        self.assertEqual(interval_family.as_band([1.0, 2.0]), (1.0, 2.0))
        self.assertEqual(interval_family.as_band((1, 2)), (1.0, 2.0))
        for value in ({0: 1.0, 1: 2.0}, 5, None, "12", [1.0], [1.0, 2.0, 3.0]):
            with self.subTest(value=value):
                self.assertIsNone(interval_family.as_band(value))


class Round7RunnerScriptTests(unittest.TestCase):
    """Round-7: runner.py run as a script file puts its own repository root first on sys.path."""

    def test_the_script_bootstrap_puts_the_repository_root_on_sys_path_once(self):
        repo = sup.REPO_ROOT.resolve()
        script = repo / "scripts/research/scoreboard_1596/runner.py"
        rows = e1_rows(WEEKS8[0])
        expected = runner.render(run_e1(rows, "2026-12-14T07:00:00Z"))

        def foreign(entry):
            return Path(entry or ".").resolve() != repo
        with tempfile.TemporaryDirectory() as tmp:
            inputs = Path(tmp) / "inputs.json"
            inputs.write_text(json.dumps({"rows": rows}), encoding="utf-8")
            argv = [str(script), "--registration", str(sup.REGISTRATIONS / f"{E1}.json"), "--inputs", str(inputs),
                    "--now", "2026-12-14T07:00:00Z", "--lock-commit-utc", sup.z(sup.LOCK)]
            for label, tail in (("root_absent", []), ("root_already_last", [str(repo)])):
                with self.subTest(sys_path=label):
                    sink = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
                    path = [entry for entry in sys.path if foreign(entry)] + tail
                    with mock.patch.object(sys, "argv", argv), mock.patch.object(sys, "path", path), \
                            mock.patch.dict(sys.modules), contextlib.redirect_stdout(sink), \
                            self.assertRaises(SystemExit) as done:
                        for name in [m for m in sys.modules if m == "scripts" or m.startswith("scripts.")]:
                            del sys.modules[name]  # nothing of this repository is importable before the bootstrap
                        runpy.run_path(str(script), run_name="__main__")
                    sink.flush()
                    self.assertEqual((done.exception.code, sink.buffer.getvalue()), (0, expected))
                    # Inserted first when absent; left alone (never duplicated) when already there.
                    self.assertEqual(path.count(str(repo)), 1)
                    self.assertEqual(path.index(str(repo)), len(path) - 1 if tail else 0)

    def test_interval_family_loaded_by_file_path_puts_the_repository_root_on_sys_path_once(self):
        repo = sup.REPO_ROOT.resolve()
        module = repo / "scripts/research/scoreboard_1596/interval_family.py"

        def foreign(entry):
            return Path(entry or ".").resolve() != repo
        for label, tail in (("root_absent", []), ("root_already_last", [str(repo)])):
            with self.subTest(sys_path=label):
                path = [entry for entry in sys.path if foreign(entry)] + tail
                with mock.patch.object(sys, "path", path), mock.patch.dict(sys.modules):
                    for name in [m for m in sys.modules if m == "scripts" or m.startswith("scripts.")]:
                        del sys.modules[name]  # nothing of this repository is importable before the bootstrap
                    loaded = runpy.run_path(str(module), run_name="_interval_family_by_path")
                self.assertEqual(Path(loaded["schema"].__file__).resolve().parent, module.parent)
                self.assertEqual(path.count(str(repo)), 1)
                self.assertEqual(path.index(str(repo)), len(path) - 1 if tail else 0)


class Round7RecordEnvelopeTests(unittest.TestCase):
    """Round-7: the verdict record's envelope fields are pinned by name and value."""

    AUTHORITY = {"research_only": True, "verdict_is_record_not_action": True, "dispatch": False,
                 "trading": False, "paid_call": False}

    def test_the_envelope_of_a_scored_record(self):
        reg, digest = sup.registration(E1)
        doc = run_e1(e1_rows(WEEKS8[0]), "2026-12-14T07:00:00Z")
        self.assertEqual(sorted(doc), ["authority", "calendar_cap_end_utc", "complete_weeks", "contract",
                                       "decisive_weeks", "errors", "evaluated_at_utc", "excluded", "family",
                                       "inputs_sha256", "looks", "parameters", "prereg_sha256", "registration_id",
                                       "registration_sha256", "rows", "unsettled_weeks", "verdict", "weeks"])
        self.assertEqual(schema.VERDICT_CONTRACT, "SCOREBOARD_1596_VERDICT_v1")
        self.assertEqual({k: doc[k] for k in ("contract", "registration_id", "registration_sha256", "prereg_sha256",
                                              "family", "evaluated_at_utc", "authority", "parameters", "errors")},
                         {"contract": "SCOREBOARD_1596_VERDICT_v1", "registration_id": reg["id"],
                          "registration_sha256": digest, "prereg_sha256": reg["prereg_sha256"], "family": "F-INT",
                          "evaluated_at_utc": "2026-12-14T07:00:00Z", "authority": self.AUTHORITY,
                          "parameters": {"alpha": reg["alpha"], "tie_epsilon": reg["tie_epsilon"], "min_rows": 8},
                          "errors": []})

    def test_the_envelope_of_an_invalid_registration(self):
        reg, digest = sup.registration(E1)
        reg = {**reg, "status": "DRAFT"}
        doc = runner.run(reg, {"rows": []}, sup.utc("2026-12-14T07:00:00Z"), registration_sha256=digest,
                         lock_commit_utc=sup.LOCK)
        self.assertEqual((doc["contract"], doc["verdict"], doc["registration_sha256"], doc["authority"]),
                         ("SCOREBOARD_1596_VERDICT_v1", schema.INVALID_REGISTRATION, digest, self.AUTHORITY))
        self.assertTrue(doc["errors"])

    def test_absent_optional_parameters_take_their_documented_defaults(self):
        reg = sup.registration(E1)[0]
        self.assertEqual(interval_family.family_params(reg)["assets"], ("BTC", "ETH"))
        for label, change, key, want in (
                ("no_tie_epsilon", lambda r: r.pop("tie_epsilon"), "tie_epsilon", 0.0),
                ("no_unit", lambda r: r.pop("unit"), "assets", ()),
                ("unit_without_assets", lambda r: r["unit"].pop("assets"), "assets", ())):
            with self.subTest(case=label):
                changed = copy.deepcopy(reg)
                change(changed)
                value = interval_family.family_params(changed)[key]
                self.assertEqual((value, type(value)), (want, type(want)))

    def test_timestamps_need_an_upper_case_z_or_an_offset(self):
        utc = dt.timezone.utc
        for text, expected in (("2026-12-08T06:00:00Z", dt.datetime(2026, 12, 8, 6, tzinfo=utc)),
                               ("2026-12-08T07:00:00+01:00", dt.datetime(2026, 12, 8, 6, tzinfo=utc)),
                               ("2026-12-08T06:00:00z", None), ("2026-12-08T06:00:00", None), ("", None)):
            with self.subTest(text=text):
                self.assertEqual(schema.parse_utc(text), expected)


class Round7IntervalMissingFieldTests(unittest.TestCase):
    """Round-7: a row missing any one field is excluded or UNTESTABLE, never a crash (F-INT)."""

    def test_every_row_field_may_be_missing(self):
        rows = [r for w in WEEKS8[:2] for r in e1_rows(w)]
        nested = {("forecasts", k) for k in rows[0]["forecasts"]} | {("issue_clocks", k) for k in rows[0]["issue_clocks"]}
        for where, key in sorted({("row", k) for k in rows[0]} | nested):
            for scope in ("every_row", "first_row"):
                with self.subTest(where=where, key=key, scope=scope):
                    changed = copy.deepcopy(rows)
                    for row in changed if scope == "every_row" else changed[:1]:
                        (row if where == "row" else row[where]).pop(key, None)
                    doc = run_e1(changed, "2026-12-30T07:00:00Z")
                    self.assertIn(doc["verdict"], schema.VERDICTS)
                    # A row without a week label is outside every calendar week, so the runner never reads it.
                    dropped = (len(rows) if scope == "every_row" else 1) if key == "week" else 0
                    self.assertEqual(len(doc["rows"]) + sum(doc["excluded"].values()), len(rows) - dropped)
        for key in ("y", "p0"):
            with self.subTest(duplicated_row_without=key):
                twin = copy.deepcopy(rows[0])
                twin.pop(key)
                changed = [twin, copy.deepcopy(twin)] + copy.deepcopy(rows[1:])
                doc = run_e1(changed, "2026-12-30T07:00:00Z")
                pair = [r for r in doc["rows"] if r["reason"] == schema.DUPLICATE_ROW]
                self.assertEqual([(r["status"], r[key]) for r in pair], [(schema.UNTESTABLE, None)] * 2)
        for absent in ("rows",):
            with self.subTest(absent=absent):
                self.assertEqual(run_e1([], "2026-12-30T07:00:00Z")["verdict"], schema.RUNNING)
                doc = runner.run_interval(sup.registration(E1)[0], {}, sup.utc("2026-12-30T07:00:00Z"))
                self.assertEqual(doc["verdict"], schema.RUNNING)


class Round8IntervalPrecisionTests(unittest.TestCase):
    """Round-8 review: prices are read exactly (no rounding) at any scale, and only finite numbers count."""

    L1_NOW = "2027-02-01T07:00:00Z"

    @staticmethod
    def scaled(rows, factor):
        out = copy.deepcopy(rows)
        for r in out:
            r["y"] *= factor
            r["p0"] *= factor
            r["forecasts"] = {fid: [band[0] * factor, band[1] * factor] for fid, band in r["forecasts"].items()}
        return out

    def test_scaling_every_price_changes_no_week_and_no_verdict(self):
        rows = [r for w in WEEKS8 for r in e1_rows(w)]
        want = run_e1(rows, self.L1_NOW)
        self.assertEqual(want["verdict"], schema.PASS)
        for factor in (4e-9, 1e6):
            with self.subTest(factor=factor):
                doc = run_e1(self.scaled(rows, factor), self.L1_NOW)
                self.assertEqual(doc["rows"][0]["p0"], 100.0 * factor)
                self.assertEqual(doc["verdict"], schema.PASS)
                self.assertEqual(doc["weeks"], want["weeks"])
                self.assertEqual((doc["looks"], doc["decisive_weeks"]), (want["looks"], want["decisive_weeks"]))
                self.assertEqual({r["status"] for r in doc["rows"]}, {schema.SCORED})

    def test_the_eqw_band_is_centred_on_the_exact_p0(self):
        # A subject band of p0 +/- 1 is exactly the EQW band, so every week ties with B_EQW and no week is decisive.
        # Centred on p0 rounded to 6 decimals (100.0), B_EQW would lose by 4e-8 > tie_epsilon every week.
        p0 = 100.0000004
        rows = [r for w in WEEKS8 for r in e1_rows(w, cn=(p0 - 1, p0 + 1), ys=[102.5] * 14)]
        for r in rows:
            r["p0"] = p0
        doc = run_e1(rows, self.L1_NOW)
        self.assertEqual(doc["verdict"], schema.RUNNING)
        self.assertEqual([w["results"] for w in doc["weeks"]], [{"B_EQW": "T", RW: "L"}] * 8)
        self.assertEqual(doc["decisive_weeks"], [])
        self.assertEqual(interval_family.eqw_band(p0, [p0 - 1, p0 + 1]), (p0 - 1, p0 + 1))
        self.assertEqual(interval_family.eqw_band(4e-7, [3e-7, 5e-7]), (3e-7, 5e-7))

    def test_a_price_that_is_not_a_finite_number_is_untestable(self):
        rows = e1_rows(WEEKS8[0])
        ids = list(rows[0]["forecasts"])
        for key, reason in (("y", "OUTCOME_MISSING"), ("p0", "NORMALIZER_MISSING")):
            for value in ("100.0", True, None, [100.0]):
                with self.subTest(key=key, value=value):
                    row = {**rows[0], key: value}
                    out = interval_family.score_row(row, ids, 0.2)
                    self.assertEqual((out["status"], out["reason"], out[key]), (schema.UNTESTABLE, reason, None))
                    doc = run_e1([row, *rows[1:]], "2026-12-14T07:00:00Z")
                    [bad] = [r for r in doc["rows"] if r["status"] == schema.UNTESTABLE]
                    self.assertEqual((bad["reason"], bad[key]), (reason, None))

    def test_an_on_time_twin_with_a_price_that_is_not_a_number_is_a_duplicate(self):
        rows = e1_rows(WEEKS8[0])
        for key in ("y", "p0"):
            for value in ("100.0", True):
                with self.subTest(key=key, value=value):
                    twin = {**rows[0], key: value}
                    doc = run_e1([*rows, twin], "2026-12-14T07:00:00Z")
                    dups = [r for r in doc["rows"] if r["reason"] == schema.DUPLICATE_ROW]
                    self.assertEqual(len(dups), 2)
                    self.assertEqual(sorted(str(r[key]) for r in dups), sorted(["None", str(float(rows[0][key]))]))

    def test_the_published_week_entry(self):
        doc = run_e1(e1_rows(WEEKS8[0]), "2026-12-14T07:00:00Z")
        self.assertEqual(doc["weeks"], [{
            "week": "2026-W50", "rows": 14, "untestable_rows": 0, "paired_rows": 14, "valid": True,
            "mean_interval_score_6": {SUBJECT: round((12 * 0.02 + 2 * 0.07) / 14, 6),
                                      "B_EQW": round((12 * 0.04 + 2 * 0.12) / 14, 6), RW: 0.08},
            "covered_count": {SUBJECT: 12, "B_EQW": 0, RW: 14},
            "coverage": {SUBJECT: round(12 / 14, 6), "B_EQW": 0.0, RW: 1.0},
            "mean_width_6": {SUBJECT: 0.02, "B_EQW": 0.02, RW: 0.08},
            "results": {"B_EQW": "W", RW: "W"}, "decisive": True}])
        self.assertEqual(doc["weeks"][0]["coverage"][SUBJECT], 0.857143)

    def test_the_duplicate_row_record(self):
        rows = e1_rows(WEEKS8[0])
        doc = run_e1([*rows, dict(rows[0])], "2026-12-14T07:00:00Z")
        dup = {"week": "2026-W50", "asset": "BTC", "day": 1,
               "provenance": {"source_commit": sup.COMMIT, "source_sha256": "d" * 64,
                              "committed_at_utc": "2026-12-08T00:10:00Z"},
               "forecasts": {}, "paired": False, "y": 101.2, "p0": 100.0,
               "status": schema.UNTESTABLE, "reason": schema.DUPLICATE_ROW}
        self.assertEqual([r for r in doc["rows"] if r["reason"] == schema.DUPLICATE_ROW], [dup, dup])

    def test_scored_rows_are_listed_by_week_asset_and_day(self):
        rows = [r for w in WEEKS8[:2] for r in e1_rows(w, ys=[101.2 - 0.1 * i for i in range(14)])]
        random.Random(8).shuffle(rows)
        doc = run_e1(rows, "2026-12-21T07:00:00Z")
        want = [(w, a, d) for w in WEEKS8[:2] for a in ("BTC", "ETH") for d in range(1, 8)]
        self.assertEqual([(r["week"], r["asset"], r["day"]) for r in doc["rows"]], want)

    def test_tuple_record_lists_read_like_lists(self):
        # Pinned, not rejected: a Python tuple of rows is read exactly like the list (JSON has no tuples).
        rows = [r for w in WEEKS8 for r in e1_rows(w)]
        self.assertEqual(run_e1(tuple(rows), self.L1_NOW), run_e1(rows, self.L1_NOW))


if __name__ == "__main__":
    unittest.main()

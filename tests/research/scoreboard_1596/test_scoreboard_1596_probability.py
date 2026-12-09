"""F-PRB scorer tests: RISK_STATE_BRIER_v1 (WO-CN2-02)."""
import copy
import sys
import unittest
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from scripts.research.scoreboard_1596 import probability_family as pf  # noqa: E402
from scripts.research.scoreboard_1596 import runner, schema  # noqa: E402
from tests.research.scoreboard_1596 import scoreboard_support as sup  # noqa: E402

H = sup.H
BRIER = "RISK_STATE_BRIER_v1"


def params():
    return pf.params(sup.registration(BRIER)[0])


def scored_week(week, states, outcomes, basis="NOT_RENEWED"):
    start = schema.week_start(week)
    rows = []
    for i, (state, outcome) in enumerate(zip(states, outcomes)):
        day = start + timedelta(days=i)
        rows.append({"week": week, "day": day.strftime("%Y-%m-%d"), "state": state, "state_basis": basis,
                     "outcome": outcome, "source_commit": sup.COMMIT, "source_sha256": "e" * 64, "start_price": 100.0,
                     "forecast_clock_utc": sup.z(day + 6 * H - timedelta(minutes=2)),
                     "committed_at_utc": sup.z(day + 6 * H)})
    return rows


def small_brier(cap=2, n=2, need=2):
    reg, _ = sup.registration(BRIER)
    small = copy.deepcopy(reg)
    small["max_calendar_weeks"] = cap
    small["looks"] = [{"look": "L1", "valid_weeks": n, "min_wins": need, "final": True}]
    return small


def daily_rows(first, nweeks, state="NORMAL"):
    start = schema.week_start(first)
    rows = []
    for d in range(7 * nweeks):
        day = start + timedelta(days=d)
        rows.append({"week": schema.week_key(day), "day": day.strftime("%Y-%m-%d"), "state": state,
                     "state_basis": "NOT_RENEWED", "start_price": 100.0,
                     "forecast_clock_utc": sup.z(day + 6 * H - timedelta(minutes=2)),
                     "source_commit": sup.COMMIT, "source_sha256": "e" * 64, "committed_at_utc": sup.z(day + 6 * H)})
    return rows


def quiet_bars(first, days):
    start = schema.week_start(first)
    return [sup.bar_record(start + i * H, 100.0, 99.0) for i in range(24 * days)]


class BrierPrimitiveTests(unittest.TestCase):
    def test_fixed_map_and_comparators(self):
        p = params()
        self.assertEqual(p["map"], {"NORMAL": 0.10, "BUILDING": 0.20, "ELEVATED": 0.35, "HIGH": 0.55, "CONFIRMED": 0.70})
        self.assertEqual(p["comparators"], {"CONSTANT_ELEVATED": 0.35, "CLIMATOLOGY": 0.14})
        self.assertEqual((p["horizon_hours"], p["level_pct"], p["min_rows"]), (168, -10.0, 6))

    def test_brier_rows(self):
        p = params()
        rows, _ = pf.score_rows(scored_week("2026-W50", ["HIGH", "NORMAL"], [1, 0]), p, sup.utc("2026-12-20T00:00:00Z"))
        self.assertAlmostEqual(rows[0]["brier"]["SUBJECT"], (0.55 - 1) ** 2)
        self.assertAlmostEqual(rows[0]["brier"]["CLIMATOLOGY"], (0.14 - 1) ** 2)
        self.assertAlmostEqual(rows[1]["brier"]["SUBJECT"], 0.01)
        self.assertAlmostEqual(rows[1]["brier"]["CONSTANT_ELEVATED"], 0.35 ** 2)

    def test_a_state_outside_the_map_or_an_untestable_outcome_is_untestable(self):
        p = params()
        rows, _ = pf.score_rows(scored_week("2026-W50", ["UNKNOWN", None, "HIGH", "HIGH"],
                                            [0, 0, pf.UNTESTABLE, pf.PENDING]), p, sup.utc("2026-12-20T00:00:00Z"))
        self.assertEqual([(r["status"], r["reason"]) for r in rows],
                         [(schema.UNTESTABLE, "STATE_OUTSIDE_MAP"), (schema.UNTESTABLE, "STATE_OUTSIDE_MAP"),
                          (schema.UNTESTABLE, "OUTCOME_UNTESTABLE"), (pf.PENDING, "OUTCOME_NOT_MATURED")])


class BarrierTests(unittest.TestCase):
    def setUp(self):
        self.k = sup.utc("2026-12-08T06:10:00Z")
        self.bars = {sup.utc("2026-12-08T06:00:00Z") + i * H: {"close": 100.0, "low": 99.0} for i in range(170)}
        self.mature = self.k + 168 * H

    def outcome(self, bars, now=None):
        return pf.barrier_outcome(100.0, self.k, bars, 168, -10.0, now or self.mature)

    def test_touch_on_a_full_bar_low(self):
        bars = copy.deepcopy(self.bars)
        bars[sup.utc("2026-12-10T12:00:00Z")]["low"] = 89.9
        self.assertEqual(self.outcome(bars, now=self.k + 60 * H), pf.TOUCHED)
        bars[sup.utc("2026-12-10T12:00:00Z")]["low"] = 90.5
        self.assertEqual(self.outcome(bars), pf.NOT_TOUCHED)

    def test_the_straddling_bar_counts_its_close_never_its_low(self):
        bars = copy.deepcopy(self.bars)
        bars[sup.utc("2026-12-08T06:00:00Z")]["low"] = 50.0
        self.assertEqual(self.outcome(bars), pf.NOT_TOUCHED)
        bars[sup.utc("2026-12-08T06:00:00Z")]["close"] = 89.0
        self.assertEqual(self.outcome(bars), pf.TOUCHED)

    def test_the_window_ends_at_168_hours(self):
        bars = copy.deepcopy(self.bars)
        bars[sup.utc("2026-12-15T06:00:00Z")]["low"] = 50.0  # closes at 07:00, after K + 168 h
        self.assertEqual(self.outcome(bars), pf.NOT_TOUCHED)
        bars[sup.utc("2026-12-15T05:00:00Z")]["low"] = 50.0  # closes at 06:00, inside
        self.assertEqual(self.outcome(bars), pf.TOUCHED)

    def test_a_missing_hour_is_untestable_and_an_open_window_is_pending(self):
        bars = copy.deepcopy(self.bars)
        del bars[sup.utc("2026-12-12T03:00:00Z")]
        self.assertEqual(self.outcome(bars), pf.UNTESTABLE)
        self.assertEqual(self.outcome(bars, now=self.mature - timedelta(seconds=1)), pf.PENDING)
        bars[sup.utc("2026-12-09T03:00:00Z")]["low"] = 80.0
        self.assertEqual(self.outcome(bars), pf.TOUCHED)

    def test_the_barrier_uses_the_m6_percentage_arithmetic(self):
        # The outcome basis is scripts/learning/m6_warning_event_outcomes.py; the touch test uses the
        # same (v / start - 1) * 100 <= level, so the scorer and the M6 records agree to the last bit.
        # (v / start - 1) * 100 never equals -10.0 exactly in binary floating point (d - 1 for d near
        # 0.9 lies on a 2**-53 grid that misses -0.1), so "<=" and "<" cannot differ at this level.
        from scripts.learning import m6_warning_event_outcomes as m6
        for start, v in ((100.0, 90.0), (100.0, 89.99999999999999), (56836.31, 51152.679), (3.0, 2.7)):
            self.assertEqual(pf.pct(start, v), m6.pct(start, v))
        bars = copy.deepcopy(self.bars)
        bars[sup.utc("2026-12-11T09:00:00Z")]["low"] = 89.99999999999999  # one ulp below 90: a touch
        self.assertEqual(self.outcome(bars), pf.TOUCHED)
        bars[sup.utc("2026-12-11T09:00:00Z")]["low"] = 90.0  # (0.9 - 1) * 100 = -9.999999999999998: no touch
        self.assertEqual(self.outcome(bars), pf.NOT_TOUCHED)

    def test_a_bar_without_finite_positive_prices_is_missing_never_quiet(self):
        # Probes P3, P3b, P3c: null, close without low, non-numeric.
        straddle = sup.utc("2026-12-08T06:00:00Z")
        for label, value in (("null", {"close": None, "low": None}), ("no_low", {"close": 100.0, "low": None}),
                             ("strings", {"close": "95", "low": "80"}), ("nan", {"close": float("nan"), "low": 99.0}),
                             ("zero_low", {"close": 100.0, "low": 0.0}), ("bool", {"close": True, "low": True}),
                             ("not_a_mapping", None)):
            with self.subTest(label=label):
                bars = copy.deepcopy(self.bars)
                bars[sup.utc("2026-12-10T12:00:00Z")] = value
                self.assertEqual(self.outcome(bars), pf.UNTESTABLE)
                everywhere = {t: copy.deepcopy(value) for t in self.bars}
                self.assertEqual(self.outcome(everywhere), pf.UNTESTABLE)
        # The straddling bar needs its close only; its low is never read.
        bars = copy.deepcopy(self.bars)
        bars[straddle] = {"close": 100.0, "low": None}
        self.assertEqual(self.outcome(bars), pf.NOT_TOUCHED)
        bars[straddle] = {"close": None, "low": 99.0}
        self.assertEqual(self.outcome(bars), pf.UNTESTABLE)

    def test_pending_until_the_window_end_plus_the_grace_and_backfills_are_ignored(self):
        grace = params()["grace"]
        self.assertEqual(grace, timedelta(hours=6))
        cutoff = self.mature + grace
        bars = {t: {**b, "committed_at": t + H + timedelta(minutes=8)} for t, b in self.bars.items()}
        out = pf.barrier_outcome(100.0, self.k, bars, 168, -10.0, cutoff - timedelta(seconds=1), grace)
        self.assertEqual(out, pf.PENDING)
        self.assertEqual(pf.barrier_outcome(100.0, self.k, bars, 168, -10.0, cutoff, grace), pf.NOT_TOUCHED)
        late = sup.utc("2026-12-12T03:00:00Z")
        bars[late] = {"close": 100.0, "low": 50.0, "committed_at": cutoff + timedelta(seconds=1)}
        self.assertEqual(pf.barrier_outcome(100.0, self.k, bars, 168, -10.0, cutoff + timedelta(days=1), grace),
                         pf.UNTESTABLE)  # the backfilled touch is ignored and its hour is missing
        bars[late]["committed_at"] = cutoff
        self.assertEqual(pf.barrier_outcome(100.0, self.k, bars, 168, -10.0, cutoff + timedelta(days=1), grace),
                         pf.TOUCHED)
        # An observed touch is final at once, before the window ends.
        bars[late]["committed_at"] = late + H + timedelta(minutes=8)
        self.assertEqual(pf.barrier_outcome(100.0, self.k, bars, 168, -10.0, late + 2 * H, grace), pf.TOUCHED)


class BrierRowRuleTests(unittest.TestCase):
    def test_a_boolean_outcome_is_untestable(self):
        rows, _ = pf.score_rows(scored_week("2026-W50", ["HIGH", "HIGH"], [True, False]), params(),
                                sup.utc("2026-12-20T00:00:00Z"))
        self.assertEqual([(r["status"], r["reason"]) for r in rows], [(schema.UNTESTABLE, "OUTCOME_UNTESTABLE")] * 2)

    def test_a_week_holding_a_pending_row_is_not_valid(self):
        p = params()
        rows, _ = pf.score_rows(scored_week("2026-W50", ["NORMAL"] * 7, [0] * 6 + [pf.PENDING]), p,
                                sup.utc("2026-12-20T00:00:00Z"))
        [week] = pf.week_table(rows, list(p["comparators"]), p["min_rows"], p["tie_epsilon"])
        self.assertEqual((week["testable_rows"], week["pending_rows"], week["valid"]), (6, 1, False))
        self.assertEqual(week["results"], {"CONSTANT_ELEVATED": None, "CLIMATOLOGY": None})

    def test_two_rows_for_one_day_are_both_untestable(self):
        rows = scored_week("2026-W50", ["NORMAL"] * 7, [0] * 7)
        out, _ = pf.score_rows(rows + [copy.deepcopy(rows[2])], params(), sup.utc("2026-12-20T00:00:00Z"))
        dup = [r for r in out if r["status"] == schema.UNTESTABLE]
        self.assertEqual([(r["day"], r["reason"]) for r in dup], [(rows[2]["day"], schema.DUPLICATE_ROW)] * 2)

    def test_a_forecast_committed_late_after_its_clock_is_untestable(self):
        p = params()
        self.assertEqual(p["knowledge_lag"], timedelta(minutes=60))
        rows = scored_week("2026-W50", ["HIGH"] * 3, [1] * 3)
        clock = sup.utc(rows[0]["forecast_clock_utc"])
        rows[0]["committed_at_utc"] = sup.z(clock + timedelta(minutes=60))  # at the limit: scored
        rows[1]["committed_at_utc"] = sup.z(clock + timedelta(days=1, minutes=61))
        rows[2]["forecast_clock_utc"] = "2026-12-09T06:00:00"  # naive clock
        out, _ = pf.score_rows(rows, p, sup.utc("2026-12-20T00:00:00Z"))
        self.assertEqual([(r["status"], r["reason"]) for r in out],
                         [(schema.SCORED, None), (schema.UNTESTABLE, "LATE_FORECAST_COMMIT"),
                          (schema.UNTESTABLE, "FORECAST_CLOCK_UNKNOWN")])


    def test_point_in_time_guards(self):
        # Round-3 review D2 and U2: the week label and the clock are checked against the day and the commit.
        p = params()
        base = scored_week("2026-W50", ["HIGH"], [1])[0]
        clock = sup.utc(base["forecast_clock_utc"])
        cases = {
            "week_of_another_day": ({"week": "2026-W51"}, "WEEK_LABEL_MISMATCH"),
            "day_not_a_date": ({"day": "2026-12-32"}, "WEEK_LABEL_MISMATCH"),
            "day_missing": ({"day": None}, "WEEK_LABEL_MISMATCH"),
            "day_not_zero_padded": ({"day": "2026-12-7"}, "WEEK_LABEL_MISMATCH"),  # would dodge DUPLICATE_ROW
            "clock_on_the_next_day": ({"forecast_clock_utc": "2026-12-08T00:00:00Z",
                                       "committed_at_utc": "2026-12-08T00:10:00Z"}, "FORECAST_CLOCK_OUTSIDE_DAY"),
            "clock_far_in_the_future": ({"forecast_clock_utc": "2099-01-01T06:00:00Z"}, "FORECAST_CLOCK_OUTSIDE_DAY"),
            "clock_on_the_day_before": ({"forecast_clock_utc": "2026-12-06T23:59:59Z"}, "FORECAST_CLOCK_OUTSIDE_DAY"),
            "clock_after_its_commit": ({"committed_at_utc": sup.z(clock - timedelta(seconds=1))},
                                       "FORECAST_CLOCK_AFTER_COMMIT"),
            "clock_at_its_commit": ({"committed_at_utc": sup.z(clock)}, None),
            "clock_at_midnight": ({"forecast_clock_utc": "2026-12-07T00:00:00Z",
                                   "committed_at_utc": "2026-12-07T00:30:00Z"}, None),
            "clock_last_second": ({"forecast_clock_utc": "2026-12-07T23:59:59Z",
                                   "committed_at_utc": "2026-12-08T00:30:00Z"}, None),
        }
        for label, (change, reason) in cases.items():
            with self.subTest(label=label):
                [row], _ = pf.score_rows([{**base, **change}], p, sup.utc("2027-01-20T00:00:00Z"))
                want = (schema.SCORED, None) if reason is None else (schema.UNTESTABLE, reason)
                self.assertEqual((row["status"], row["reason"]), want)

    def test_late_rows_never_count_as_duplicates(self):
        # Round-3 review MAJOR: a row failing a point-in-time guard never poisons an on-time row of its day.
        p = params()
        rows = scored_week("2026-W50", ["NORMAL"] * 7, [0] * 7)
        late = [dict(rows[1], state="HIGH", committed_at_utc="2027-01-02T12:00:00Z"),        # LATE_FORECAST_COMMIT
                dict(rows[2], forecast_clock_utc=None),                                       # FORECAST_CLOCK_UNKNOWN
                dict(rows[3], forecast_clock_utc="2026-12-22T06:00:00Z"),                     # outside its day
                dict(rows[4], week="2026-W51")]                                               # wrong week label
        out, _ = pf.score_rows(rows + late, p, sup.utc("2027-01-03T00:00:00Z"))
        self.assertEqual(sum(r["status"] == schema.SCORED for r in out), 7)
        self.assertEqual(sorted(r["reason"] for r in out if r["status"] == schema.UNTESTABLE),
                         sorted(["LATE_FORECAST_COMMIT", "FORECAST_CLOCK_UNKNOWN", "FORECAST_CLOCK_OUTSIDE_DAY",
                                 "WEEK_LABEL_MISMATCH"]))
        out, _ = pf.score_rows(rows + [dict(rows[1], state="HIGH")], p, sup.utc("2027-01-03T00:00:00Z"))
        self.assertEqual([r["reason"] for r in out if r["day"] == rows[1]["day"]], [schema.DUPLICATE_ROW] * 2)

    def test_only_on_time_rows_name_the_monday_state(self):
        p = params()
        rows = scored_week("2026-W50", ["NORMAL"] * 7, [0] * 7, basis=pf.RENEWAL_BASIS)
        late_monday = dict(rows[0], state="CONFIRMED", state_basis="NOT_RENEWED",
                           committed_at_utc="2027-01-02T12:00:00Z")
        out, _ = pf.score_rows(rows + [late_monday], p, sup.utc("2027-01-03T00:00:00Z"))
        [week] = pf.week_table(out, list(p["comparators"]), p["min_rows"], p["tie_epsilon"])
        self.assertEqual((week["monday_state"], week["renewal_week"]), ("NORMAL", True))
        late_only = dict(rows[0], state="CONFIRMED", committed_at_utc="2027-01-02T12:00:00Z")  # no on-time Monday
        out, _ = pf.score_rows(rows[1:] + [late_only], p, sup.utc("2027-01-03T00:00:00Z"))
        [week] = pf.week_table(out, list(p["comparators"]), p["min_rows"], p["tie_epsilon"])
        self.assertEqual((week["monday_state"], week["renewal_week"]), (None, False))

    def test_a_late_row_keeps_its_own_reason_beside_an_on_time_duplicate(self):
        # Round-4 review Q2: the guard reason comes before DUPLICATE_ROW (mirror of the F-INT test).
        rows = scored_week("2026-W50", ["NORMAL"] * 7, [0] * 7)
        late = dict(rows[0], state="HIGH", committed_at_utc="2027-01-02T12:00:00Z")
        out, _ = pf.score_rows(rows + [copy.deepcopy(rows[0]), late], params(), sup.utc("2027-01-03T00:00:00Z"))
        self.assertEqual(sorted(r["reason"] for r in out if r["day"] == rows[0]["day"]),
                         sorted([schema.DUPLICATE_ROW] * 2 + ["LATE_FORECAST_COMMIT"]))

    def test_a_day_must_round_trip_as_yyyy_mm_dd(self):
        # Round-4 review probe r4a: "2026-12- 7" passes strptime and would dodge DUPLICATE_ROW.
        p = params()
        rows = scored_week("2026-W50", ["NORMAL"] * 7, [0] * 7)
        for day in ("2026-12- 7", "2026-12-7 ", " 2026-12-7", "2026-12-07"):
            with self.subTest(day=day):
                twin = dict(rows[0], day=day)
                out, _ = pf.score_rows(rows + [twin], p, sup.utc("2027-01-03T00:00:00Z"))
                reasons = sorted(str(r["reason"]) for r in out if r is not None and r["day"] in (day, rows[0]["day"]))
                want = ([schema.DUPLICATE_ROW] * 2 if day == rows[0]["day"]
                        else sorted(["None", "WEEK_LABEL_MISMATCH"]))
                self.assertEqual(reasons, sorted(want))

    def test_malformed_fields_are_untestable_never_a_crash(self):
        # Round-4 review: a list or dict state, a list week.
        p = params()
        rows = scored_week("2026-W50", ["NORMAL"] * 3, [0] * 3)
        bad = [dict(rows[0], state=[]), dict(rows[1], state={"x": 1}), dict(rows[2], week=["2026-W50"])]
        out, _ = pf.score_rows(bad, p, sup.utc("2027-01-03T00:00:00Z"))
        self.assertEqual([r["reason"] for r in out], ["STATE_OUTSIDE_MAP", "STATE_OUTSIDE_MAP", "WEEK_LABEL_MISMATCH"])


class BrierWeekAndKillTests(unittest.TestCase):
    def test_week_validity_needs_six_testable_days(self):
        p = params()
        for testable, valid in ((6, True), (5, False)):
            outcomes = [0] * testable + [pf.UNTESTABLE] * (7 - testable)
            rows, _ = pf.score_rows(scored_week("2026-W50", ["NORMAL"] * 7, outcomes), p, sup.utc("2026-12-20T00:00:00Z"))
            [week] = pf.week_table(rows, list(p["comparators"]), p["min_rows"], p["tie_epsilon"])
            self.assertEqual((week["testable_rows"], week["valid"]), (testable, valid))
            if valid:
                self.assertEqual(week["results"], {"CONSTANT_ELEVATED": "W", "CLIMATOLOGY": "W"})

    def test_the_inherited_elevated_state_ties_the_constant_and_is_skipped(self):
        p = params()
        rows, _ = pf.score_rows(scored_week("2026-W50", ["ELEVATED"] * 7, [0] * 7), p, sup.utc("2026-12-20T00:00:00Z"))
        [week] = pf.week_table(rows, list(p["comparators"]), p["min_rows"], p["tie_epsilon"])
        self.assertEqual(week["results"]["CONSTANT_ELEVATED"], "T")
        self.assertFalse(week["decisive"])

    def kill_weeks(self, monday_states, *, subject_state="NORMAL", outcome=0):
        p = params()
        weeks = []
        self.pairs = {}  # {week: scored row identities}, the renewal kill's own side of the VDR pairing
        for i, monday in enumerate(monday_states):
            week = schema.weeks_from("2026-W50", 9)[i]
            states = [monday] + [subject_state] * 6
            keys = {}
            rows, _ = pf.score_rows(scored_week(week, states, [outcome] * 7, basis=pf.RENEWAL_BASIS), p,
                                    sup.utc("2027-03-01T00:00:00Z"), keys=keys)
            weeks += pf.week_table(rows, list(p["comparators"]), p["min_rows"], p["tie_epsilon"])
            self.pairs.update(pf.week_pair_keys(rows, keys))
        return weeks, p

    def paired(self, weeks, mean=0.0):
        return {w["week"]: {"mean_brier": mean, "pair_keys": self.pairs[w["week"]]} for w in weeks}

    def test_renewal_kill_not_evaluable_before_eight_renewal_weeks(self):
        weeks, p = self.kill_weeks(["NORMAL", "BUILDING"] * 3 + ["NORMAL"])
        self.assertEqual(pf.renewal_kill(weeks, p)["status"], "NOT_EVALUABLE")

    def test_renewal_kill_echo_and_no_gain(self):
        weeks, p = self.kill_weeks(["NORMAL", "BUILDING"] * 4)
        out = pf.renewal_kill(weeks, p)
        self.assertEqual((out["status"], out["echo_weeks"], out["second_comparator"]), ("NOT_KILLED", 0, "CLIMATOLOGY"))
        weeks, p = self.kill_weeks(["NORMAL"] * 8)
        out = pf.renewal_kill(weeks, p)
        self.assertEqual((out["status"], out["echo_weeks"], out["echo"]), ("KILLED", 7, True))
        weeks, p = self.kill_weeks(["HIGH", "CONFIRMED"] * 4, subject_state="HIGH")
        out = pf.renewal_kill(weeks, p)
        self.assertEqual((out["status"], out["no_gain"]), ("KILLED", True))

    def test_renewal_kill_waits_for_an_unsettled_week(self):
        # Round-3 review: the kill never skips a week that still holds PENDING rows (probe r3c).
        weeks, p = self.kill_weeks(["HIGH"] + ["NORMAL", "BUILDING"] * 4)
        self.assertEqual(len(weeks), 9)
        settled_kill = pf.renewal_kill(weeks, p)
        self.assertEqual(settled_kill["status"], "NOT_KILLED")
        held = copy.deepcopy(weeks)
        held[0].update(valid=False, pending_rows=1)
        self.assertEqual(pf.renewal_kill(held, p), {"status": "NOT_EVALUABLE", "renewal_weeks": 0})
        held = copy.deepcopy(weeks)
        held[4].update(valid=False, pending_rows=1)
        self.assertEqual(pf.renewal_kill(held, p)["renewal_weeks"], 4)
        self.assertEqual(pf.renewal_kill(list(reversed(weeks)), p), settled_kill)

    def test_malformed_vdr_weeks_are_ignored_never_a_crash(self):
        weeks, p = self.kill_weeks(["NORMAL", "BUILDING"] * 4)
        plain = pf.renewal_kill(weeks, p, pair_keys=self.pairs)
        self.assertEqual(pf.renewal_kill(weeks, p), plain)
        for vdr in (["not", "a", "map"], "x", 7, {}):
            with self.subTest(vdr=str(vdr)[:30]):
                self.assertEqual(pf.renewal_kill(weeks, p, vdr_weeks=vdr, pair_keys=self.pairs), plain)
        # A scalar weekly mean (the pre-pairing contract) carries no row identities: it never pairs.
        for vdr in ({w["week"]: "0.0" for w in weeks}, {w["week"]: None for w in weeks},
                    {w["week"]: [0.0] for w in weeks}, {w["week"]: 0.0 for w in weeks}):
            with self.subTest(vdr=str(vdr)[:30]):
                out = pf.renewal_kill(weeks, p, vdr_weeks=vdr, pair_keys=self.pairs)
                self.assertEqual({k: v for k, v in out.items() if k != "vdr_pairing"}, plain)
                self.assertEqual(out["vdr_pairing"], {"status": "UNPAIRED", "reason": "VDR_ENTRY_MALFORMED",
                                                      "week": weeks[0]["week"]})
        partial = self.paired(weeks)
        partial[weeks[3]["week"]]["mean_brier"] = float("nan")
        self.assertEqual(pf.renewal_kill(weeks, p, vdr_weeks=partial, pair_keys=self.pairs)["second_comparator"],
                         "CLIMATOLOGY")
        # Round-5 review S28: malformed extra entries are dropped one by one, never voiding 8 valid weeks.
        extras = self.paired(weeks)
        extras.update({"2027-W30": None, "2027-W31": "0.1", "2027-W32": float("inf"), 7: 0.0})
        self.assertEqual(pf.renewal_kill(weeks, p, vdr_weeks=extras, pair_keys=self.pairs)["second_comparator"],
                         "VDR_v1")

    def test_renewal_kill_uses_vdr_when_paired_for_all_eight_weeks(self):
        weeks, p = self.kill_weeks(["NORMAL", "BUILDING"] * 4)
        out = pf.renewal_kill(weeks, p, vdr_weeks=self.paired(weeks), pair_keys=self.pairs)
        self.assertEqual((out["second_comparator"], out["no_gain"], out["status"]), ("VDR_v1", True, "KILLED"))
        self.assertEqual(out["vdr_pairing"], {"status": "PAIRED", "weeks": 8})

    def test_vdr_pairs_only_on_identical_scored_rows(self):
        # Kompas Pro CP2 (Bridge #212/7561851019): a valid VDR week alone is not a paired week.
        weeks, p = self.kill_weeks(["NORMAL", "BUILDING"] * 4)
        w3 = weeks[3]["week"]
        cases = {
            "a day short": lambda k: k[1:],
            "a different day, same count": lambda k: k[1:] + [[pf.day_start(k[0][0]).strftime("%Y-") + "01-01",
                                                               *k[0][1:]]],
            "a clock one second later": lambda k: [[k[0][0], k[0][1][:-3] + "01Z", *k[0][2:]], *k[1:]],
            "another start price": lambda k: [[*k[0][:2], 100.5, k[0][3]], *k[1:]],
            "another outcome": lambda k: [[*k[0][:3], 1 - k[0][3]], *k[1:]],
        }
        for name, change in cases.items():
            with self.subTest(case=name):
                vdr = self.paired(weeks)
                vdr[w3]["pair_keys"] = change(copy.deepcopy(vdr[w3]["pair_keys"]))
                out = pf.renewal_kill(weeks, p, vdr_weeks=vdr, pair_keys=self.pairs)
                self.assertEqual(out["second_comparator"], "CLIMATOLOGY")
                self.assertEqual(out["vdr_pairing"]["week"], w3)
                self.assertIn(out["vdr_pairing"]["reason"], ("VDR_ROWS_MISMATCH", "VDR_ENTRY_MALFORMED"))
        # The kill's own side must name every testable row of the week.
        own = copy.deepcopy(self.pairs)
        own[w3] = own[w3][1:]
        out = pf.renewal_kill(weeks, p, vdr_weeks=self.paired(weeks), pair_keys=own)
        self.assertEqual((out["second_comparator"], out["vdr_pairing"]),
                         ("CLIMATOLOGY", {"status": "UNPAIRED", "reason": "OWN_PAIR_KEYS_MISSING", "week": w3}))
        out = pf.renewal_kill(weeks, p, vdr_weeks=self.paired(weeks))
        self.assertEqual(out["vdr_pairing"]["reason"], "OWN_PAIR_KEYS_MISSING")


class BrierRunnerTests(unittest.TestCase):
    def test_runner_scores_days_from_committed_bars(self):
        reg, digest = sup.registration(BRIER)
        start = schema.week_start("2026-W50")
        bars = []
        for i in range(24 * 16):
            t = start + i * H
            low = 85.0 if t == sup.utc("2026-12-10T12:00:00Z") else 99.5
            bars.append(sup.bar_record(t, 100.0, low))
        rows = []
        for d in range(7):
            day = start + timedelta(days=d)
            rows.append({"week": "2026-W50", "day": day.strftime("%Y-%m-%d"), "state": "HIGH" if d < 4 else "NORMAL",
                         "state_basis": "NOT_RENEWED", "start_price": 100.0,
                         "forecast_clock_utc": sup.z(day + 6 * H + timedelta(minutes=10)),
                         "source_commit": sup.COMMIT, "source_sha256": "e" * 64,
                         "committed_at_utc": sup.z(day + 6 * H + timedelta(minutes=12))})
        doc = runner.run(reg, {"rows": rows, "bars": bars}, sup.utc("2026-12-22T12:00:00Z"),
                         registration_sha256=digest, lock_commit_utc=sup.LOCK)
        self.assertEqual(doc["verdict"], schema.RUNNING)
        self.assertEqual([r["outcome"] for r in doc["rows"]], [1, 1, 1, 1, 0, 0, 0])
        [week] = doc["weeks"]
        self.assertTrue(week["decisive"])
        self.assertEqual(week["results"], {"CONSTANT_ELEVATED": "W", "CLIMATOLOGY": "W"})
        self.assertEqual(doc["renewal_kill"]["status"], "NOT_EVALUABLE")
        before_cutoff = runner.run(reg, {"rows": rows, "bars": bars}, sup.utc("2026-12-14T05:59:59Z"),
                                   registration_sha256=digest, lock_commit_utc=sup.LOCK)
        self.assertEqual((before_cutoff["rows"], before_cutoff["weeks"]), ([], []))  # week end + 6 h not reached
        early = runner.run(reg, {"rows": rows, "bars": bars}, sup.utc("2026-12-14T12:00:00Z"),
                           registration_sha256=digest, lock_commit_utc=sup.LOCK)
        self.assertEqual([r["status"] for r in early["rows"]][4:], [pf.PENDING] * 3)
        self.assertFalse(early["weeks"][0]["valid"])
        self.assertEqual(runner.render(doc), runner.render(runner.run(
            reg, {"rows": list(reversed(rows)), "bars": list(reversed(bars))}, sup.utc("2026-12-22T12:00:00Z"),
            registration_sha256=digest, lock_commit_utc=sup.LOCK)))

    def test_probe_p6_a_row_committed_days_after_its_clock_is_not_scored(self):
        reg, digest = sup.registration(BRIER)
        k = sup.utc("2026-12-07T06:00:00Z")
        row = {"day": "2026-12-07", "week": "2026-W50", "state": "HIGH", "state_basis": "NOT_RENEWED",
               "start_price": 100.0, "forecast_clock_utc": sup.z(k),
               "source_commit": sup.COMMIT, "source_sha256": "d" * 64, "committed_at_utc": "2026-12-12T06:00:00Z"}
        bars = [sup.bar_record(k + i * H, 100.0 if i < 100 else 85.0) for i in range(0, 169)]
        doc = runner.run(reg, {"rows": [row], "bars": bars}, sup.utc("2026-12-20T00:00:00Z"),
                         registration_sha256=digest, lock_commit_utc=sup.LOCK)
        self.assertEqual([(r["status"], r["reason"]) for r in doc["rows"]], [(schema.UNTESTABLE, "LATE_FORECAST_COMMIT")])

    def test_runner_ignores_a_backfilled_bar_and_the_earliest_record_holds(self):
        reg, digest = sup.registration(BRIER)
        k = sup.utc("2026-12-07T06:10:00Z")
        row = {"day": "2026-12-07", "week": "2026-W50", "state": "HIGH", "state_basis": "NOT_RENEWED",
               "start_price": 100.0, "forecast_clock_utc": sup.z(k),
               "source_commit": sup.COMMIT, "source_sha256": "d" * 64, "committed_at_utc": sup.z(k + timedelta(minutes=5))}
        opens = [sup.utc("2026-12-07T06:00:00Z") + i * H for i in range(169)]
        gap = opens[50]
        bars = [sup.bar_record(t, 100.0, 99.0) for t in opens if t != gap]
        backfill = sup.record({"bar_open_utc": sup.z(gap), "close": 100.0, "low": 80.0}, "2026-12-14T12:10:01Z")
        run = lambda extra: runner.run(reg, {"rows": [row], "bars": bars + extra}, sup.utc("2026-12-30T00:00:00Z"),
                                       registration_sha256=digest, lock_commit_utc=sup.LOCK)["rows"][0]["outcome"]
        self.assertEqual(run([backfill]), pf.UNTESTABLE)  # window end 12-14T06:10 + 6 h = 12:10 cutoff
        backfill["committed_at_utc"] = "2026-12-14T12:10:00Z"
        self.assertEqual(run([backfill]), pf.TOUCHED)
        quiet_first = sup.record({"bar_open_utc": sup.z(gap), "close": 100.0, "low": 99.0}, "2026-12-09T09:00:00Z")
        self.assertEqual(run([backfill, quiet_first]), pf.NOT_TOUCHED)  # a later conflicting record never wins

    def test_a_null_record_does_not_hold_a_bar_a_valid_backfill_within_the_cutoff_fills_it(self):
        # Round-2 review: the earliest record holds a bar only when it has an observed close.
        reg, digest = sup.registration(BRIER)
        k = sup.utc("2026-12-07T06:10:00Z")
        row = {"day": "2026-12-07", "week": "2026-W50", "state": "HIGH", "state_basis": "NOT_RENEWED",
               "start_price": 100.0, "forecast_clock_utc": sup.z(k),
               "source_commit": sup.COMMIT, "source_sha256": "d" * 64, "committed_at_utc": sup.z(k + timedelta(minutes=5))}
        opens = [sup.utc("2026-12-07T06:00:00Z") + i * H for i in range(169)]
        gap = opens[50]
        bars = [sup.bar_record(t, 100.0, 99.0) for t in opens if t != gap]
        run = lambda extra: runner.run(reg, {"rows": [row], "bars": bars + extra}, sup.utc("2026-12-30T00:00:00Z"),
                                       registration_sha256=digest, lock_commit_utc=sup.LOCK)["rows"][0]["outcome"]
        # Round-3 review M9: no close that is not finite and > 0 holds the bar (mirrors the F-EVT test).
        for close in (None, 0.0, -1.0, "100", True):
            with self.subTest(first_close=close):
                null_first = sup.record({"bar_open_utc": sup.z(gap), "close": close, "low": 99.0}, "2026-12-09T09:00:00Z")
                self.assertEqual(run([null_first]), pf.UNTESTABLE)
                fill = sup.record({"bar_open_utc": sup.z(gap), "close": 100.0, "low": 99.0}, "2026-12-14T12:10:00Z")
                self.assertEqual(run([null_first, fill]), pf.NOT_TOUCHED)  # at the cutoff: read
                fill["committed_at_utc"] = "2026-12-14T12:10:01Z"
                self.assertEqual(run([null_first, fill]), pf.UNTESTABLE)  # after the cutoff: ignored
        fill = sup.record({"bar_open_utc": sup.z(gap), "close": 100.0, "low": 99.0}, "2026-12-14T12:10:01Z")
        # A held record with a close but no low is not repaired: the full bar stays missing, never quiet.
        close_only = sup.record({"bar_open_utc": sup.z(gap), "close": 100.0, "low": None}, "2026-12-09T09:00:00Z")
        fill["committed_at_utc"] = "2026-12-10T09:00:00Z"
        self.assertEqual(run([close_only, fill]), pf.UNTESTABLE)

    def test_probe_d1_late_duplicate_rows_never_change_a_given_pass(self):
        # Round-3 review MAJOR (F-PRB): PASS used to become INSUFFICIENT_EVIDENCE after two late duplicates.
        reg, rows, bars = small_brier(), daily_rows("2026-W50", 2), quiet_bars("2026-W50", 30)
        given = runner.run_probability(reg, {"rows": rows, "bars": bars}, sup.utc("2026-12-29T07:00:00Z"))
        self.assertEqual((given["verdict"], given["decisive_weeks"]), (schema.PASS, ["2026-W50", "2026-W51"]))
        late = [dict(next(r for r in rows if r["day"] == day), state="HIGH", committed_at_utc="2027-01-02T12:00:00Z")
                for day in ("2026-12-08", "2026-12-09")]
        mislabelled = {**rows[0], "week": "2026-W50", "day": "2027-01-04", "forecast_clock_utc": "2027-01-04T06:00:00Z",
                       "committed_at_utc": "2027-01-04T06:05:00Z"}  # probe D2
        future_clock = dict(rows[13], day="2026-12-20", forecast_clock_utc="2099-01-01T06:00:00Z")  # probe U2
        for now in ("2027-01-03T00:00:00Z", "2027-01-04T07:00:00Z", "2030-01-01T00:00:00Z"):
            with self.subTest(now=now):
                out = runner.run_probability(reg, {"rows": rows + late + [mislabelled, future_clock],
                                                   "bars": quiet_bars("2026-W50", 60)}, sup.utc(now))
                self.assertEqual((out["verdict"], out["decisive_weeks"], out["unsettled_weeks"]),
                                 (schema.PASS, ["2026-W50", "2026-W51"], []))

    def test_malformed_rows_and_non_finite_numbers_never_crash_or_pass(self):
        # Round-3 review: non-object rows and NaN or Infinity inputs.
        reg, digest = sup.registration(BRIER)
        rows, bars = daily_rows("2026-W50", 1), quiet_bars("2026-W50", 16)
        run = lambda inputs: runner.run(reg, inputs, sup.utc("2026-12-22T12:00:00Z"), registration_sha256=digest,
                                        lock_commit_utc=sup.LOCK)
        good = run({"rows": rows, "bars": bars})
        self.assertEqual(sum(r["status"] == schema.SCORED for r in good["rows"]), 7)
        for junk in ("garbage", 7, None, ["x"]):
            with self.subTest(junk=junk):
                out = run({"rows": rows + [junk], "bars": bars + [junk]})
                self.assertEqual(out["rows"], good["rows"])
                self.assertEqual(out["excluded"][schema.EXCLUDED_PROVENANCE], 1)
        for value in (float("nan"), float("inf"), float("-inf")):
            with self.subTest(value=value):
                nan_rows = [dict(rows[0], start_price=value), *rows[1:]]
                nan_bars = [sup.bar_record(schema.week_start("2026-W50") + 30 * H, value, value),
                            *[b for b in bars if b["doc"]["bar_open_utc"] != sup.z(schema.week_start("2026-W50") + 30 * H)]]
                out = run({"rows": nan_rows, "bars": nan_bars})
                self.assertNotEqual(out["verdict"], schema.PASS)
                statuses = [(r["status"], r["reason"]) for r in out["rows"]]
                self.assertEqual(statuses[0], (schema.UNTESTABLE, "OUTCOME_UNTESTABLE"))
                self.assertIn((schema.UNTESTABLE, "OUTCOME_UNTESTABLE"), statuses[1:])  # a row over the NaN bar
                self.assertEqual(runner.render(out), runner.render(run({"rows": nan_rows, "bars": nan_bars})))
        out = run({"rows": "not-a-list", "bars": {"not": "a list"}})
        self.assertEqual((out["verdict"], out["rows"], out["excluded"][schema.EXCLUDED_PROVENANCE]), (schema.RUNNING, [], 1))
        out = run(["inputs", "not", "an", "object"])
        self.assertEqual((out["verdict"], out["rows"]), (schema.RUNNING, []))
        bad_week = [dict(rows[0], week=["2026-W50"]), dict(rows[1], week={"w": 1}), *rows[2:]]
        self.assertEqual(len(run({"rows": bad_week, "bars": bars})["rows"]), 5)  # outside the calendar: not read

    def test_only_method_changed_true_ends_the_registration(self):
        # Round-4 review: "false", NaN or [0] used to end the registration through bool().
        reg = small_brier()
        rows, bars = daily_rows("2026-W50", 2), quiet_bars("2026-W50", 30)
        for flag in ("false", "no", 0, 1, None, float("nan"), [], [0], {"x": 1}):
            with self.subTest(flag=repr(flag)):
                out = runner.run_probability(reg, {"rows": rows, "bars": bars, "method_changed": flag},
                                             sup.utc("2026-12-29T07:00:00Z"))
                self.assertEqual(out["verdict"], schema.PASS)
        out = runner.run_probability(reg, {"rows": rows, "bars": bars, "method_changed": True},
                                     sup.utc("2026-12-29T07:00:00Z"))
        self.assertEqual(out["verdict"], schema.ENDED_METHOD_CHANGED)

    def test_a_late_monday_row_never_names_the_monday_state_or_flips_the_kill(self):
        # Round-4 review Q17-Q19 (probe_kill_flip): a regenerated Monday compass that fails a guard must not
        # set W50's Monday state, its renewal week or the renewal kill after the fact, whatever the reason.
        reg, _ = sup.registration(BRIER)
        weeks = schema.weeks_from("2026-W50", 9)
        rows = []
        for i, week in enumerate(weeks):
            for d in range(7):
                day = schema.week_start(week) + timedelta(days=d)
                monday = d == 0
                rows.append({"week": week, "day": day.strftime("%Y-%m-%d"),
                             "state": ("BUILDING" if i == 8 else "NORMAL") if monday else "NORMAL",
                             "state_basis": pf.RENEWAL_BASIS if monday else "NOT_RENEWED", "start_price": 100.0,
                             "forecast_clock_utc": sup.z(day + 6 * H), "source_commit": sup.COMMIT,
                             "source_sha256": "e" * 64, "committed_at_utc": sup.z(day + 6 * H + timedelta(minutes=5))})
        w50_monday = rows[0]
        cases = {"A_no_on_time_monday": rows[1:],
                 "B_on_time_duplicate_monday": rows + [dict(w50_monday, state="HIGH", state_basis="NOT_RENEWED")]}
        late_variants = {
            "LATE_FORECAST_COMMIT": {"committed_at_utc": "2027-02-17T06:05:00Z"},
            "FORECAST_CLOCK_UNKNOWN": {"forecast_clock_utc": None, "committed_at_utc": "2027-02-17T06:05:00Z"},
            "FORECAST_CLOCK_OUTSIDE_DAY": {"forecast_clock_utc": "2027-02-17T06:00:00Z",
                                           "committed_at_utc": "2027-02-17T06:05:00Z"},
        }
        bars = [sup.bar_record(schema.week_start("2026-W50") + k * H, 100.0, 99.0) for k in range(24 * 80)]
        for case, base in cases.items():
            for reason, change in late_variants.items():
                with self.subTest(case=case, reason=reason):
                    late = dict(w50_monday, state="NORMAL", state_basis=pf.RENEWAL_BASIS, source_sha256="f" * 64,
                                **change)
                    seen = []
                    for now in ("2027-02-16T00:00:00Z", "2027-02-18T00:00:00Z"):
                        out = runner.run_probability(reg, {"rows": base + [late], "bars": bars}, sup.utc(now))
                        w50 = out["weeks"][0]
                        seen.append((w50["monday_state"], w50["renewal_week"], out["renewal_kill"]))
                    self.assertEqual(seen[0], seen[1])
                    self.assertEqual(seen[1][2]["status"], "NOT_KILLED")
                    late_rows = [r for r in out["rows"] if r["provenance"]["source_sha256"] == "f" * 64]
                    self.assertEqual([r["reason"] for r in late_rows], [reason])
                    if case.startswith("A"):
                        self.assertEqual(seen[1][:2], (None, False))

    def test_an_on_time_untestable_monday_still_names_the_monday_state(self):
        # Round-5 review S30/S31: only the arrival reasons stop a row naming the Monday. An on-time Monday that
        # is UNTESTABLE for another reason (outcome, state map, duplicate) still names it.
        reg, _ = sup.registration(BRIER)
        weeks = schema.weeks_from("2026-W50", 10)
        bars = [sup.bar_record(schema.week_start("2026-W50") + k * H, 100.0, 99.0) for k in range(24 * 85)]
        rows = []
        for i, week in enumerate(weeks):
            for d in range(7):
                day = schema.week_start(week) + timedelta(days=d)
                monday = d == 0
                rows.append({"week": week, "day": day.strftime("%Y-%m-%d"),
                             "state": ("BUILDING" if i == 8 else "NORMAL") if monday else "NORMAL",
                             "state_basis": pf.RENEWAL_BASIS if monday else "NOT_RENEWED", "start_price": 100.0,
                             "forecast_clock_utc": sup.z(day + 6 * H), "source_commit": sup.COMMIT,
                             "source_sha256": "e" * 64, "committed_at_utc": sup.z(day + 6 * H + timedelta(minutes=5))})
        w51_monday = rows[7]
        now = sup.utc("2027-02-28T00:00:00Z")

        def run(variant_rows):
            out = runner.run_probability(reg, {"rows": variant_rows, "bars": bars}, now)
            w51 = out["weeks"][1]
            reasons = [r["reason"] for r in out["rows"] if r["day"] == w51_monday["day"]]
            return (w51["monday_state"], w51["renewal_week"], w51["valid"]), out["renewal_kill"], reasons

        clean_week, clean_kill, _ = run(rows)
        self.assertEqual((clean_week, clean_kill["status"], clean_kill["echo_weeks"]),
                         (("NORMAL", True, True), "KILLED", 7))
        same_kill = {
            "OUTCOME_UNTESTABLE": rows[:7] + [dict(w51_monday, start_price=None)] + rows[8:],
            "DUPLICATE_ROW": rows + [dict(w51_monday, source_sha256="d" * 64)],
        }
        for reason, variant_rows in same_kill.items():
            with self.subTest(reason=reason):
                week, kill, reasons = run(variant_rows)
                self.assertIn(reason, reasons)
                self.assertEqual((week, kill), (clean_week, clean_kill))
        with self.subTest(reason="STATE_OUTSIDE_MAP"):
            # The unmapped state is named, so W51 echoes neither W50 nor W52: 7 echo weeks become 5.
            week, kill, reasons = run(rows[:7] + [dict(w51_monday, state="UNMAPPED")] + rows[8:])
            self.assertEqual(reasons, ["STATE_OUTSIDE_MAP"])
            self.assertEqual((week, kill["status"], kill["echo_weeks"]), (("UNMAPPED", True, True), "NOT_KILLED", 5))
        # NIT 6, pinned as is: of two on-time duplicate Mondays the canonically first row names the state,
        # whatever the input order. Both rows are visible when the week is first scored.
        for sha, named, status in (("d", "BUILDING", "NOT_KILLED"), ("f", "NORMAL", "KILLED")):
            twin = dict(w51_monday, state="BUILDING", source_sha256=sha * 64)
            for variant_rows in (rows + [twin], [twin] + rows):
                with self.subTest(duplicate_sha=sha, twin_first=variant_rows[0] is twin):
                    week, kill, reasons = run(variant_rows)
                    self.assertEqual(reasons, [schema.DUPLICATE_ROW] * 2)
                    self.assertEqual((week, kill["status"]), ((named, True, True), status))

    def test_probe_q5_the_calendar_cap_never_ends_a_registration_with_pending_rows(self):
        # Round-2 review MAJOR: the last calendar week stays PENDING for 168 h + grace after its days.
        reg, _ = sup.registration(BRIER)
        small = copy.deepcopy(reg)
        small["max_calendar_weeks"] = 2
        small["looks"] = [{"look": "L1", "valid_weeks": 2, "min_wins": 2, "final": True}]
        first = "2026-W50"
        start = schema.week_start(first)
        rows = []
        for d in range(14):
            day = start + timedelta(days=d)
            rows.append({"week": schema.week_key(day), "day": day.strftime("%Y-%m-%d"), "state": "NORMAL",
                         "state_basis": "NOT_RENEWED", "start_price": 100.0,
                         "forecast_clock_utc": sup.z(day + 6 * H - timedelta(minutes=2)),
                         "source_commit": sup.COMMIT, "source_sha256": "e" * 64, "committed_at_utc": sup.z(day + 6 * H)})
        bars = [sup.bar_record(start + i * H, 100.0, 99.0) for i in range(24 * 30)]
        cap_end = schema.week_end("2026-W51") + timedelta(hours=6)
        verdicts = []
        for now in (cap_end, cap_end + timedelta(days=3), cap_end + timedelta(days=7, hours=1)):
            out = runner.run_probability(small, {"rows": rows, "bars": bars}, now)
            verdicts.append(out["verdict"])
            if now == cap_end:
                self.assertEqual([(w["week"], w["pending_rows"]) for w in out["weeks"]], [("2026-W50", 0), ("2026-W51", 7)])
                self.assertEqual(out["unsettled_weeks"], ["2026-W51"])
        self.assertEqual(verdicts, [schema.RUNNING, schema.RUNNING, schema.PASS])
        self.assertNotIn(schema.INSUFFICIENT_EVIDENCE, verdicts)


class BrierRenewalScopeTests(unittest.TestCase):
    """Round-6 review T1, T4-T4e, T6: which weeks are renewal weeks, and how the echo reads null Mondays."""

    WEEKS = schema.weeks_from("2026-W50", 12)
    NOW = sup.utc("2027-03-31T00:00:00Z")

    def rows(self, monday_basis, monday_state=lambda i: "ELEVATED"):
        rows = []
        for i, week in enumerate(self.WEEKS):
            for d in range(7):
                day = schema.week_start(week) + timedelta(days=d)
                rows.append({"week": week, "day": day.strftime("%Y-%m-%d"),
                             "state": monday_state(i) if d == 0 else "ELEVATED",
                             "state_basis": monday_basis(i) if d == 0 else "NOT_RENEWED", "start_price": 100.0,
                             "forecast_clock_utc": sup.z(day + 6 * H), "source_commit": sup.COMMIT,
                             "source_sha256": "e" * 64, "committed_at_utc": sup.z(day + 6 * H + timedelta(minutes=5))})
        return rows

    def run_brier(self, rows):
        bars = [sup.bar_record(schema.week_start("2026-W50") + k * H, 100.0, 99.0) for k in range(24 * 7 * 14)]
        return runner.run_probability(sup.registration(BRIER)[0], {"rows": rows, "bars": bars}, self.NOW)

    def test_only_paid_renewal_mondays_make_renewal_weeks(self):
        # Registration: scoring the kill on inherited pre-renewal weeks would kill the renewal before it ran.
        for basis in ("NOT_RENEWED", "RENEWED_BY_DETERMINISTIC_RULE", pf.RENEWAL_BASIS.lower(), None):
            with self.subTest(basis=basis):
                out = self.run_brier(self.rows(lambda i: basis))
                self.assertTrue(all(w["valid"] for w in out["weeks"]))
                self.assertEqual([(w["monday_state"], w["renewal_week"]) for w in out["weeks"]],
                                 [("ELEVATED", False)] * len(self.WEEKS))
                self.assertEqual(out["renewal_kill"], {"status": "NOT_EVALUABLE", "renewal_weeks": 0})
        # A renewal-basis row on a day other than Monday does not make a renewal week either.
        rows = self.rows(lambda i: "NOT_RENEWED")
        for r in rows[1::7]:
            r["state_basis"] = pf.RENEWAL_BASIS
        self.assertEqual(self.run_brier(rows)["renewal_kill"], {"status": "NOT_EVALUABLE", "renewal_weeks": 0})

    def test_the_renewal_window_starts_at_the_first_paid_renewal_monday(self):
        out = self.run_brier(self.rows(lambda i: pf.RENEWAL_BASIS if i >= 4 else "NOT_RENEWED"))
        self.assertEqual([w["renewal_week"] for w in out["weeks"]], [False] * 4 + [True] * 8)
        kill = out["renewal_kill"]
        # Week 4 echoes week 3's inherited ELEVATED, so all 8 renewal weeks echo.
        self.assertEqual((kill["status"], kill["renewal_weeks"], kill["echo_weeks"]), ("KILLED", 8, 8))

    def test_an_unknown_previous_monday_never_echoes_a_null_monday(self):
        weeks = [{"week": week, "valid": True, "renewal_week": True, "pending_rows": 0,
                  "monday_state": None if i in (0, 3) else "NORMAL",
                  "mean_brier": {"SUBJECT": 0.01, "CONSTANT_ELEVATED": 0.1225, "CLIMATOLOGY": 0.0196}}
                 for i, week in enumerate(schema.weeks_from("2026-W50", 8))]
        # W50 has no previous Monday; W52 -> W53 is NORMAL -> None; W01 follows a null Monday.
        self.assertEqual(pf.renewal_kill(weeks, params())["echo_weeks"], 4)

    def test_a_null_monday_state_stays_null(self):
        out = self.run_brier(self.rows(lambda i: pf.RENEWAL_BASIS, lambda i: None if i == 5 else "ELEVATED"))
        self.assertEqual((out["weeks"][5]["monday_state"], out["weeks"][5]["renewal_week"]), (None, True))


class SweepProbabilityTests(unittest.TestCase):
    """Round-6 exhaustive mutation sweep: F-PRB primitives."""

    K = sup.utc("2026-12-08T06:00:00Z")  # on the hour: the last full bar closes exactly at K + 168 h

    def bars(self):
        return {self.K + i * H: {"close": 100.0, "low": 99.0} for i in range(168)}

    def kill_weeks(self, n, subject=0.01, constant=0.1225, climatology=0.0196):
        return [{"week": week, "valid": True, "renewal_week": True, "pending_rows": 0,
                 "monday_state": ("NORMAL", "BUILDING")[i % 2],
                 "mean_brier": {"SUBJECT": subject, "CONSTANT_ELEVATED": constant, "CLIMATOLOGY": climatology}}
                for i, week in enumerate(schema.weeks_from("2026-W50", n))]

    def test_the_published_labels(self):
        self.assertEqual((pf.UNTESTABLE, pf.PENDING, pf.RENEWAL_BASIS),
                         ("UNTESTABLE", "PENDING", "RENEWED_BY_WEEKLY_RISK_ASSESSMENT"))
        rows, _ = pf.score_rows(scored_week("2026-W50", ["HIGH"], ["PENDING"]), params(), sup.utc("2026-12-20T00:00:00Z"))
        self.assertEqual((rows[0]["status"], rows[0]["reason"]), ("PENDING", "OUTCOME_NOT_MATURED"))

    def test_the_start_price_must_be_positive(self):
        mature = self.K + 168 * H
        for start in (None, 0, -0.5, "x"):
            with self.subTest(start=start):
                self.assertEqual(pf.barrier_outcome(start, self.K, self.bars(), 168, -10.0, mature), "UNTESTABLE")
        self.assertEqual(pf.barrier_outcome(0.5, self.K, self.bars(), 168, -10.0, mature), pf.NOT_TOUCHED)
        self.assertEqual(pf.barrier_outcome(100.0, None, self.bars(), 168, -10.0, mature), "UNTESTABLE")

    def test_the_last_bar_closing_at_the_window_end_and_a_touch_at_the_level_count(self):
        mature = self.K + 168 * H
        bars = self.bars()
        bars[self.K + 167 * H]["low"] = 50.0
        self.assertEqual(pf.barrier_outcome(100.0, self.K, bars, 168, -10.0, mature), pf.TOUCHED)
        bars = self.bars()
        bars[self.K + 40 * H]["low"] = 75.0  # exactly -25 %
        self.assertEqual(pf.barrier_outcome(100.0, self.K, bars, 168, -25.0, mature), pf.TOUCHED)
        bars[self.K + 40 * H]["low"] = 75.5
        self.assertEqual(pf.barrier_outcome(100.0, self.K, bars, 168, -25.0, mature), pf.NOT_TOUCHED)

    def test_without_a_knowledge_lag_only_the_week_label_is_checked(self):
        row = scored_week("2026-W50", ["HIGH"], [1])[0]
        self.assertIsNone(pf.point_in_time_error({**row, "forecast_clock_utc": None}, None))
        self.assertEqual(pf.point_in_time_error({**row, "week": "2026-W51"}, None), "WEEK_LABEL_MISMATCH")

    def test_a_monday_failing_any_clock_guard_never_names_the_monday_state(self):
        p = params()
        base = scored_week("2026-W50", ["NORMAL"] * 7, [0] * 7, basis=pf.RENEWAL_BASIS)
        clock = sup.utc(base[0]["forecast_clock_utc"])
        cases = {"FORECAST_CLOCK_UNKNOWN": {"forecast_clock_utc": None},
                 "FORECAST_CLOCK_OUTSIDE_DAY": {"forecast_clock_utc": "2026-12-06T23:00:00Z"},
                 "FORECAST_CLOCK_AFTER_COMMIT": {"committed_at_utc": sup.z(clock - timedelta(seconds=1))},
                 "LATE_FORECAST_COMMIT": {"committed_at_utc": sup.z(clock + timedelta(minutes=61))}}
        for reason, change in cases.items():
            with self.subTest(reason=reason):
                rows = copy.deepcopy(base)
                rows[0].update(change)
                out, _ = pf.score_rows(rows, p, sup.utc("2027-01-03T00:00:00Z"))
                self.assertEqual(out[0]["reason"], reason)
                [week] = pf.week_table(out, list(p["comparators"]), p["min_rows"], p["tie_epsilon"])
                self.assertEqual((week["monday_state"], week["renewal_week"]), (None, False))

    def test_compare_is_strict_and_names_a_loss(self):
        for subject, comparator, eps, want in ((0.1, 0.1, 0.0, "T"), (1.0, 1.5, 0.5, "T"), (1.5, 1.0, 0.5, "T"),
                                               (0.2, 0.1, 0.0, "L"), (0.1, 0.2, 0.0, "W")):
            with self.subTest(subject=subject, comparator=comparator, eps=eps):
                self.assertEqual(pf.compare(subject, comparator, eps), want)

    def test_the_kill_reads_the_first_eight_renewal_weeks_only(self):
        p = params()
        weeks = self.kill_weeks(9)
        weeks[8]["mean_brier"] = {"SUBJECT": 1.0, "CONSTANT_ELEVATED": 0.1225, "CLIMATOLOGY": 0.0196}
        out = pf.renewal_kill(weeks, p)
        self.assertEqual((out["status"], out["no_gain"], out["echo_weeks"]), ("NOT_KILLED", False, 0))
        self.assertEqual(out["mean_brier_6"], {"SUBJECT": 0.01, "CONSTANT_ELEVATED": 0.1225, "CLIMATOLOGY": 0.0196})

    def test_no_gain_when_the_subject_only_ties_a_comparator(self):
        p = {**params(), "tie_epsilon": 0.0}
        for label, weeks in (("ties_the_constant", self.kill_weeks(8, subject=0.1225, climatology=0.2)),
                             ("ties_the_second", self.kill_weeks(8, subject=0.0196))):
            with self.subTest(label=label):
                out = pf.renewal_kill(weeks, p)
                self.assertEqual((out["status"], out["no_gain"]), ("KILLED", True))
        self.assertEqual(pf.renewal_kill(self.kill_weeks(8), p)["no_gain"], False)
        p = {**params(), "tie_epsilon": 0.01}  # a gain within the tie epsilon is no gain
        for label, weeks in (("within_eps_of_the_constant", self.kill_weeks(8, 0.1, 0.105, 0.5)),
                             ("within_eps_of_the_second", self.kill_weeks(8, 0.1, 0.5, 0.105))):
            with self.subTest(label=label):
                self.assertEqual(pf.renewal_kill(weeks, p)["no_gain"], True)

    def test_prices_below_one_are_observed_and_the_bar_opening_at_k_is_full(self):
        self.assertEqual(pf.observed({"close": 0.5, "low": 0.4}, True), [0.5, 0.4])
        bars = self.bars()
        bars[self.K]["low"] = 50.0
        self.assertEqual(pf.barrier_outcome(100.0, self.K, bars, 168, -10.0, self.K + 168 * H), pf.TOUCHED)

    def test_unrounded_week_means_stay_internal(self):
        inputs = {"rows": daily_rows("2026-W50", 1), "bars": quiet_bars("2026-W50", 9)}
        out = runner.run_probability(sup.registration(BRIER)[0], inputs, sup.utc("2026-12-20T00:00:00Z"))
        self.assertNotIn("mean_brier", out["weeks"][0])
        self.assertIn("mean_brier_6", out["weeks"][0])

    def test_reliability_counts_touches_per_state_and_a_week_lost_to_all_is_decisive(self):
        p = params()
        rows, _ = pf.score_rows(scored_week("2026-W50", ["HIGH", "HIGH", "NORMAL"], [1, 0, 0]), p,
                                sup.utc("2026-12-20T00:00:00Z"))
        [week] = pf.week_table(rows, list(p["comparators"]), p["min_rows"], p["tie_epsilon"])
        self.assertEqual(week["reliability"], {"HIGH": {"n": 2, "touched": 1}, "NORMAL": {"n": 1, "touched": 0}})
        rows, _ = pf.score_rows(scored_week("2026-W50", ["CONFIRMED"] * 7, [0] * 7), p, sup.utc("2026-12-20T00:00:00Z"))
        [week] = pf.week_table(rows, list(p["comparators"]), p["min_rows"], p["tie_epsilon"])
        self.assertEqual((week["results"], week["decisive"]), ({"CONSTANT_ELEVATED": "L", "CLIMATOLOGY": "L"}, True))


class Round7ProbabilityTests(unittest.TestCase):
    """Round-7 union mutation sweep: barrier clock, renewal-kill scope and runner record lists (F-PRB)."""

    K0 = sup.utc("2026-12-08T06:00:00Z")
    WEEKS = schema.weeks_from("2026-W50", 12)
    NOW = sup.utc("2027-03-31T00:00:00Z")

    def touch_bars(self):
        bars = {self.K0 + i * H: {"close": 100.0, "low": 99.0} for i in range(170)}
        bars[self.K0 + 50 * H] = {"close": 100.0, "low": 85.0}  # a touch at hour 50
        return bars

    def test_a_forecast_clock_with_seconds_or_microseconds_reads_the_hourly_bars(self):
        # Real compass clocks carry seconds (06:21:22Z): the straddling bar still opens on the hour.
        mature = self.K0 + 200 * H
        for clock in ("2026-12-08T06:21:22Z", "2026-12-08T06:21:00.250Z", "2026-12-08T06:21:00Z"):
            with self.subTest(clock=clock):
                self.assertEqual(pf.barrier_outcome(100.0, sup.utc(clock), self.touch_bars(), 168, -10.0, mature, 6 * H),
                                 pf.TOUCHED)

    def test_a_missing_or_late_hour_before_a_touch_does_not_lose_the_touch(self):
        mature = self.K0 + 200 * H
        gap = self.touch_bars()
        del gap[self.K0 + 20 * H]
        self.assertEqual(pf.barrier_outcome(100.0, self.K0, gap, 168, -10.0, mature, 6 * H), pf.TOUCHED)
        late = self.touch_bars()
        late[self.K0 + 20 * H] = {**late[self.K0 + 20 * H], "committed_at": mature + timedelta(days=30)}
        self.assertEqual(pf.barrier_outcome(100.0, self.K0, late, 168, -10.0, mature, 6 * H), pf.TOUCHED)
        # Without the touch the same gap leaves the row UNTESTABLE, never NOT_TOUCHED.
        del gap[self.K0 + 50 * H]
        self.assertEqual(pf.barrier_outcome(100.0, self.K0, gap, 168, -10.0, mature, 6 * H), pf.UNTESTABLE)

    def two_week_registration(self):
        reg = copy.deepcopy(sup.registration(BRIER)[0])
        reg["max_calendar_weeks"] = 2
        reg["looks"] = [{"look": "L1", "valid_weeks": 1, "min_wins": 1},
                        {"look": "L2", "valid_weeks": 2, "min_wins": 2, "final": True}]
        reg["prereg_sha256"] = schema.prereg_digest(reg)
        return reg

    def two_week_doc(self, clock_offset, price):
        rows = []
        for week in schema.weeks_from("2026-W50", 2):
            for d in range(7):
                day = schema.week_start(week) + timedelta(days=d)
                clock = day + clock_offset
                rows.append({"week": week, "day": day.strftime("%Y-%m-%d"), "state": "NORMAL",
                             "state_basis": "NOT_RENEWED", "start_price": price, "forecast_clock_utc": sup.z(clock),
                             "source_commit": sup.COMMIT, "source_sha256": "e" * 64,
                             "committed_at_utc": sup.z(clock + timedelta(minutes=3))})
        tape = [sup.bar_record(schema.week_start("2026-W50") + k * H, price, price - 1)
                for k in range(24 * 7 * 4)]
        return runner.run(self.two_week_registration(), {"rows": rows, "bars": tape}, sup.utc("2027-01-05T00:00:00Z"),
                          registration_sha256="0" * 64, lock_commit_utc=sup.LOCK)

    def test_clocks_with_seconds_and_integer_prices_score_through_the_runner(self):
        for label, offset, price in (("clock_with_seconds", timedelta(hours=6, seconds=37), 100.0),
                                     ("integer_prices", timedelta(hours=6), 100)):
            with self.subTest(label=label):
                doc = self.two_week_doc(offset, price)
                self.assertEqual(doc["verdict"], schema.PASS)
                self.assertEqual([(w["week"], w["valid"], w["testable_rows"]) for w in doc["weeks"]],
                                 [("2026-W50", True, 7), ("2026-W51", True, 7)])
        self.assertEqual(schema.finite(100), 100.0)

    def kill_weeks(self, n):
        return [{"week": week, "valid": True, "renewal_week": True, "pending_rows": 0,
                 "monday_state": ("NORMAL", "BUILDING")[i % 2],
                 "mean_brier": {"SUBJECT": 0.01, "CONSTANT_ELEVATED": 0.1225, "CLIMATOLOGY": 0.0196}}
                for i, week in enumerate(schema.weeks_from("2026-W50", n))]

    def test_the_tie_epsilon_is_read_from_the_registration(self):
        reg = copy.deepcopy(sup.registration(BRIER)[0])
        self.assertEqual(pf.params(reg)["tie_epsilon"], 1e-09)
        reg["tie_epsilon"] = 0.25
        self.assertEqual(pf.params(reg)["tie_epsilon"], 0.25)
        del reg["tie_epsilon"]
        self.assertEqual(pf.params(reg)["tie_epsilon"], 0.0)

    def test_an_invalid_renewal_week_is_skipped_by_the_kill(self):
        weeks = self.kill_weeks(9)
        weeks[0].update(valid=False, mean_brier={"SUBJECT": 0.5, "CONSTANT_ELEVATED": 0.1225, "CLIMATOLOGY": 0.0196})
        out = pf.renewal_kill(weeks, params())
        self.assertEqual((out["status"], out["no_gain"]), ("NOT_KILLED", False))
        self.assertEqual(out["mean_brier_6"]["SUBJECT"], 0.01)

    def rows(self, weeks, monday_state):
        rows = []
        for i, week in enumerate(weeks):
            for d in range(7):
                day = schema.week_start(week) + timedelta(days=d)
                rows.append({"week": week, "day": day.strftime("%Y-%m-%d"),
                             "state": monday_state(i) if d == 0 else "NORMAL",
                             "state_basis": pf.RENEWAL_BASIS if d == 0 else "NOT_RENEWED", "start_price": 100.0,
                             "forecast_clock_utc": sup.z(day + 6 * H), "source_commit": sup.COMMIT,
                             "source_sha256": "e" * 64, "committed_at_utc": sup.z(day + 6 * H + timedelta(minutes=5))})
        return rows

    def alternating(self):
        return self.rows(self.WEEKS, lambda i: "NORMAL" if i % 2 == 0 else "BUILDING")

    def bars_from(self, first, weeks):
        return [sup.bar_record(schema.week_start(first) + k * H, 100.0, 99.0) for k in range(24 * 7 * weeks)]

    def brier(self, inputs):
        reg, digest = sup.registration(BRIER)
        doc = runner.run(reg, inputs, self.NOW, registration_sha256=digest, lock_commit_utc=sup.LOCK)
        kill = doc["renewal_kill"]
        return doc, (doc["verdict"], kill["status"], kill.get("second_comparator"), kill.get("echo_weeks"))

    def test_vdr_weeks_reach_the_kill_through_the_runner(self):
        rows, bars = self.alternating(), self.bars_from("2026-W50", 14)
        doc, out = self.brier({"rows": rows, "bars": bars})
        self.assertEqual(out, ("PASS", "NOT_KILLED", "CLIMATOLOGY", 0))
        self.assertNotIn("vdr_pairing", doc["renewal_kill"])
        self.assertFalse(any("pair_keys" in w for w in doc["weeks"]) or any("pair_key" in r for r in doc["rows"]))
        scalar = {w: 0.0 for w in self.WEEKS}  # a weekly mean without row identities never pairs
        doc, out = self.brier({"rows": rows, "bars": bars, "vdr_weeks": scalar})
        self.assertEqual(out, ("PASS", "NOT_KILLED", "CLIMATOLOGY", 0))
        self.assertEqual(doc["renewal_kill"]["vdr_pairing"]["reason"], "VDR_ENTRY_MALFORMED")
        # A perfect VDR second comparator on the same day, clock, start price and outcome: no gain over it.
        vdr = {w: {"mean_brier": 0.0, "pair_keys": [[r["day"], r["forecast_clock_utc"], 100.0, 0]
                                                    for r in rows if r["week"] == w]} for w in self.WEEKS}
        doc, out = self.brier({"rows": rows, "bars": bars, "vdr_weeks": vdr})
        self.assertEqual(out, ("PASS", "KILLED", "VDR_v1", 0))
        self.assertEqual(doc["renewal_kill"]["vdr_pairing"], {"status": "PAIRED", "weeks": 8})

    def test_rows_before_the_first_week_never_reach_the_kill(self):
        pre = self.rows(schema.weeks_from("2026-W42", 8), lambda i: "ELEVATED")
        doc, out = self.brier({"rows": pre + self.alternating(), "bars": self.bars_from("2026-W42", 22)})
        self.assertEqual(out, ("PASS", "NOT_KILLED", "CLIMATOLOGY", 0))
        self.assertEqual([w["week"] for w in doc["weeks"]], self.WEEKS)

    def test_a_malformed_first_row_or_bar_is_one_bad_record(self):
        rows, bars = self.alternating(), self.bars_from("2026-W50", 14)
        for label, inputs in (("row", {"rows": [None, *rows], "bars": bars}),
                              ("bar", {"rows": rows, "bars": [None, *bars]})):
            with self.subTest(first=label):
                doc, out = self.brier(inputs)
                self.assertEqual(out, ("PASS", "NOT_KILLED", "CLIMATOLOGY", 0))
                self.assertEqual([w["week"] for w in doc["weeks"]], self.WEEKS)
                self.assertTrue(all(w["valid"] for w in doc["weeks"]))

    def test_bars_given_as_one_record_object_are_one_bar(self):
        rows = self.rows(["2026-W50"], lambda i: "NORMAL")
        bar = sup.bar_record(sup.utc("2026-12-07T06:00:00Z"), 100.0, 80.0)  # a touch in the first full bar
        reg, digest = sup.registration(BRIER)
        doc = runner.run(reg, {"rows": rows[:1], "bars": bar}, sup.utc("2026-12-20T00:00:00Z"),
                         registration_sha256=digest, lock_commit_utc=sup.LOCK)
        self.assertEqual([r.get("outcome") for r in doc["rows"]], [1])

    def test_twin_bar_records_at_one_commit_time_do_not_depend_on_input_order(self):
        k = sup.utc("2026-12-08T06:00:00Z")
        tape = [sup.bar_record(k + i * H, 100.0, 99.0) for i in range(170)]
        touch = copy.deepcopy(tape[50])
        touch["doc"]["low"] = 85.0
        outcomes = set()
        for label, records in (("quiet_first", [*tape, touch]), ("touch_first", [touch, *tape])):
            with self.subTest(order=label):
                bars = runner._bars(records, k + 300 * H)
                outcomes.add(pf.barrier_outcome(100.0, k, bars, 168, -10.0, k + 300 * H, 6 * H))
        self.assertEqual(len(outcomes), 1)


class Round7ProbabilityMissingFieldTests(unittest.TestCase):
    """Round-7: a row or bar missing any one field is excluded or UNTESTABLE, never a crash (F-PRB)."""

    NOW = sup.utc("2026-12-30T00:00:00Z")

    def run_brier(self, inputs):
        doc = runner.run_probability(sup.registration(BRIER)[0], inputs, self.NOW)
        self.assertIn(doc["verdict"], schema.VERDICTS)
        return doc

    def test_every_row_and_bar_field_may_be_missing(self):
        rows, bars = daily_rows("2026-W50", 2), quiet_bars("2026-W50", 21)
        rows[0]["state_basis"] = pf.RENEWAL_BASIS
        for key in sorted(rows[0]):
            for scope in ("every_row", "first_row"):
                with self.subTest(row_without=key, scope=scope):
                    changed = copy.deepcopy(rows)
                    for row in changed if scope == "every_row" else changed[:1]:
                        row.pop(key)
                    doc = self.run_brier({"rows": changed, "bars": bars})
                    # A row without a week label is outside every calendar week, so the runner never reads it.
                    dropped = (len(rows) if scope == "every_row" else 1) if key == "week" else 0
                    self.assertEqual(len(doc["rows"]) + sum(doc["excluded"].values()), len(rows) - dropped)
        fields = {("record", k) for k in bars[0]} | {("doc", k) for k in bars[0]["doc"]}
        for where, key in sorted(fields):
            with self.subTest(bar_without=key, where=where):
                changed = copy.deepcopy(bars)
                for bar in changed:
                    (bar if where == "record" else bar["doc"]).pop(key)
                doc = self.run_brier({"rows": rows, "bars": changed})
                self.assertEqual({r.get("outcome") for r in doc["rows"]} - {0, 1, "UNTESTABLE", "PENDING", None}, set())
        for absent in ("rows", "bars"):
            with self.subTest(absent=absent):
                inputs = {"rows": rows, "bars": bars}
                del inputs[absent]
                self.run_brier(inputs)


class Round7ProbabilityAbsentValueTests(unittest.TestCase):
    """Round-7 union mutation sweep: an absent value is never read as 0, '', True, False or []."""

    def test_a_scored_row_without_an_outcome_or_a_state_is_untestable(self):
        p, now = params(), sup.utc("2027-01-31T00:00:00Z")
        for key, reason in (("outcome", "OUTCOME_UNTESTABLE"), ("state", "STATE_OUTSIDE_MAP")):
            with self.subTest(absent=key):
                rows = scored_week("2026-W50", ["NORMAL"] * 7, [pf.NOT_TOUCHED] * 7)
                del rows[0][key]
                out, _ = pf.score_rows(rows, p, now)
                first = next(r for r in out if r["day"] == "2026-12-07")
                self.assertEqual((first["status"], first["reason"], first[key]), (schema.UNTESTABLE, reason, None))

    def test_the_monday_of_an_iso_week_starting_in_december_is_found(self):
        # 2025-W01 starts on Monday 2024-12-30: its Monday date carries the calendar year, not the ISO year.
        p = params()
        rows = scored_week("2025-W01", ["NORMAL"] * 7, [pf.NOT_TOUCHED] * 7, basis=pf.RENEWAL_BASIS)
        self.assertEqual(rows[0]["day"], "2024-12-30")
        out, _ = pf.score_rows(rows, p, sup.utc("2025-01-31T00:00:00Z"))
        [week] = pf.week_table(out, list(p["comparators"]), p["min_rows"], p["tie_epsilon"])
        self.assertEqual((week["monday_state"], week["renewal_week"]), ("NORMAL", True))

    def test_a_first_renewal_week_without_a_previous_monday_never_echoes(self):
        for first in (0, "", True, False, []):
            with self.subTest(first_monday_state=first):
                weeks = [{"week": week, "valid": True, "renewal_week": True, "pending_rows": 0,
                          "monday_state": first if i == 0 else ("ELEVATED" if i % 2 else "NORMAL"),
                          "mean_brier": {"SUBJECT": 0.01, "CONSTANT_ELEVATED": 0.1225, "CLIMATOLOGY": 0.0196}}
                         for i, week in enumerate(schema.weeks_from("2026-W50", 8))]
                self.assertEqual(pf.renewal_kill(weeks, params())["echo_weeks"], 0)

    def test_an_absent_tie_epsilon_is_zero(self):
        reg = copy.deepcopy(sup.registration(BRIER)[0])
        del reg["tie_epsilon"]
        self.assertEqual(pf.params(reg)["tie_epsilon"], 0.0)



class Round8ProbabilityRecordTests(unittest.TestCase):
    """Round-8 review: the published per-week Brier means."""

    def test_the_published_week_means(self):
        inputs = {"rows": daily_rows("2026-W50", 1), "bars": quiet_bars("2026-W50", 9)}
        out = runner.run_probability(sup.registration(BRIER)[0], inputs, sup.utc("2026-12-20T00:00:00Z"))
        week = out["weeks"][0]
        self.assertEqual((week["testable_rows"], week["valid"]), (2, False))
        self.assertEqual(week["mean_brier_6"], {"SUBJECT": 0.01, "CONSTANT_ELEVATED": 0.1225, "CLIMATOLOGY": 0.0196})
        p = params()
        rows, _ = pf.score_rows(scored_week("2026-W50", ["HIGH", "HIGH", "NORMAL"], [1, 0, 0]), p,
                                sup.utc("2026-12-20T00:00:00Z"))
        [scored] = pf.week_table(rows, list(p["comparators"]), p["min_rows"], p["tie_epsilon"])
        # SUBJECT maps HIGH to 0.55 and NORMAL to 0.1: (0.45^2 + 0.55^2 + 0.1^2) / 3 = 0.171666...
        expected = {"SUBJECT": (0.45 ** 2 + 0.55 ** 2 + 0.1 ** 2) / 3,
                    "CONSTANT_ELEVATED": (0.65 ** 2 + 0.35 ** 2 + 0.35 ** 2) / 3,
                    "CLIMATOLOGY": (0.86 ** 2 + 0.14 ** 2 + 0.14 ** 2) / 3}
        self.assertEqual(sorted(scored["mean_brier"]), sorted(expected))
        for fid, value in expected.items():
            self.assertAlmostEqual(scored["mean_brier"][fid], value, places=12)
        self.assertEqual(scored["mean_brier_6"], {"SUBJECT": 0.171667, "CONSTANT_ELEVATED": 0.2225, "CLIMATOLOGY": 0.2596})


    def test_the_published_week_entry(self):
        inputs = {"rows": daily_rows("2026-W50", 1), "bars": quiet_bars("2026-W50", 9)}
        out = runner.run_probability(sup.registration(BRIER)[0], inputs, sup.utc("2026-12-20T00:00:00Z"))
        self.assertEqual(out["weeks"], [{
            "week": "2026-W50", "rows": 7, "testable_rows": 2, "pending_rows": 1, "valid": False,
            "mean_brier_6": {"SUBJECT": 0.01, "CONSTANT_ELEVATED": 0.1225, "CLIMATOLOGY": 0.0196},
            "reliability": {"NORMAL": {"n": 2, "touched": 0}},
            "results": {"CONSTANT_ELEVATED": None, "CLIMATOLOGY": None}, "decisive": False,
            "renewal_week": False, "monday_state": "NORMAL"}])

    def test_the_kill_publishes_its_means_to_six_decimals(self):
        weeks = SweepProbabilityTests.kill_weeks(self, 8, subject=0.0123456789, constant=0.1234567891,
                                                 climatology=0.0234567891)
        out = pf.renewal_kill(weeks, params())
        self.assertEqual(out["mean_brier_6"], {"SUBJECT": 0.012346, "CONSTANT_ELEVATED": 0.123457, "CLIMATOLOGY": 0.023457})

    def test_scored_rows_are_listed_by_day(self):
        rows = scored_week("2026-W50", ["NORMAL", "HIGH", "NORMAL"], [0, 1, 0])
        for row, sha in zip(rows, ("f" * 64, "e" * 64, "d" * 64)):  # provenance sorts the other way round
            row["source_sha256"] = sha
        out, _ = pf.score_rows(list(reversed(rows)), params(), sup.utc("2026-12-20T00:00:00Z"))
        self.assertEqual([r["day"] for r in out], ["2026-12-07", "2026-12-08", "2026-12-09"])

    def test_the_runner_reads_the_straddling_bar_close_not_its_low(self):
        # M6 basis: the bar straddling the knowledge time (05:58Z) contributes its close only.
        # Its low of 85 is 15 % below the start, its close of 95 only 5 %: the Monday row is not touched.
        rows = daily_rows("2026-W50", 1)
        bars = quiet_bars("2026-W50", 9)
        bars[5] = sup.bar_record(schema.week_start("2026-W50") + 5 * H, 95.0, 85.0)
        out = runner.run_probability(sup.registration(BRIER)[0], {"rows": rows, "bars": bars},
                                     sup.utc("2026-12-20T00:00:00Z"))
        monday = out["rows"][0]
        self.assertEqual((monday["day"], monday["status"], monday["outcome"]), ("2026-12-07", schema.SCORED, pf.NOT_TOUCHED))
        bars[6] = sup.bar_record(schema.week_start("2026-W50") + 6 * H, 95.0, 85.0)  # a full bar: its low counts
        out = runner.run_probability(sup.registration(BRIER)[0], {"rows": rows, "bars": bars},
                                     sup.utc("2026-12-20T00:00:00Z"))
        self.assertEqual(out["rows"][0]["outcome"], pf.TOUCHED)


class Round9RunnerWeekValidityTests(unittest.TestCase):
    """Round-9 review (QRU0253): the runner passes the registration's min_rows (6) to the F-PRB week table."""

    NOW = sup.utc("2027-02-10T00:00:00Z")

    def run_brier(self, rows, days):
        reg, digest = sup.registration(BRIER)
        return runner.run(reg, {"rows": rows, "bars": quiet_bars("2026-W50", days)}, self.NOW,
                          registration_sha256=digest, lock_commit_utc=sup.LOCK)

    @staticmethod
    def with_testable_days(rows, week, testable):
        rows = [dict(r) for r in rows]
        days = [r for r in rows if r["week"] == week]
        for row in days[testable:]:
            row["start_price"] = None  # an unreadable start price: UNTESTABLE, not PENDING
        return rows

    def test_the_runner_needs_six_testable_days_for_a_valid_week(self):
        for testable, valid in ((5, False), (6, True), (7, True)):
            with self.subTest(testable=testable):
                rows = self.with_testable_days(daily_rows("2026-W50", 1), "2026-W50", testable)
                doc = self.run_brier(rows, 20)
                self.assertEqual(doc["verdict"], schema.RUNNING)
                [week] = doc["weeks"]
                self.assertEqual(week["pending_rows"], 0)
                self.assertEqual((week["testable_rows"], week["valid"], week["decisive"]), (testable, valid, valid))

    def test_a_week_with_five_testable_days_does_not_count_toward_the_look(self):
        rows = daily_rows("2026-W50", 8)
        short = self.run_brier(self.with_testable_days(rows, "2026-W52", 5), 65)
        self.assertEqual(short["verdict"], schema.RUNNING)
        self.assertEqual(short["looks"], [])
        self.assertEqual(len(short["decisive_weeks"]), 7)
        self.assertNotIn("2026-W52", short["decisive_weeks"])
        full = self.run_brier(self.with_testable_days(rows, "2026-W52", 6), 65)
        self.assertEqual(full["verdict"], schema.PASS)
        [look] = full["looks"]
        self.assertEqual(look["look"], "L1")
        self.assertEqual(look["wins"], {"CONSTANT_ELEVATED": 8, "CLIMATOLOGY": 8})
        self.assertEqual(len(full["decisive_weeks"]), 8)


if __name__ == "__main__":
    unittest.main()

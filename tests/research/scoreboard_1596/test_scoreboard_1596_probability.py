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
                     "outcome": outcome, "source_commit": sup.COMMIT, "source_sha256": "e" * 64,
                     "committed_at_utc": sup.z(day + 6 * H)})
    return rows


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
        for i, monday in enumerate(monday_states):
            week = schema.weeks_from("2026-W50", 9)[i]
            states = [monday] + [subject_state] * 6
            rows, _ = pf.score_rows(scored_week(week, states, [outcome] * 7, basis=pf.RENEWAL_BASIS), p,
                                    sup.utc("2027-03-01T00:00:00Z"))
            weeks += pf.week_table(rows, list(p["comparators"]), p["min_rows"], p["tie_epsilon"])
        return weeks, p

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

    def test_renewal_kill_uses_vdr_when_paired_for_all_eight_weeks(self):
        weeks, p = self.kill_weeks(["NORMAL", "BUILDING"] * 4)
        vdr = {w["week"]: 0.0 for w in weeks}
        out = pf.renewal_kill(weeks, p, vdr_weeks=vdr)
        self.assertEqual((out["second_comparator"], out["no_gain"], out["status"]), ("VDR_v1", True, "KILLED"))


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
        early = runner.run(reg, {"rows": rows, "bars": bars}, sup.utc("2026-12-14T12:00:00Z"),
                           registration_sha256=digest, lock_commit_utc=sup.LOCK)
        self.assertEqual([r["status"] for r in early["rows"]][4:], [pf.PENDING] * 3)
        self.assertFalse(early["weeks"][0]["valid"])
        self.assertEqual(runner.render(doc), runner.render(runner.run(
            reg, {"rows": list(reversed(rows)), "bars": list(reversed(bars))}, sup.utc("2026-12-22T12:00:00Z"),
            registration_sha256=digest, lock_commit_utc=sup.LOCK)))


if __name__ == "__main__":
    unittest.main()

"""F-PRB scorer tests: RISK_VDR_v1, the VDR_v1 shadow risk state scored on the RISK_STATE_BRIER_v1 rows.

WO-CN2-06 (CN-CRITICAL-REDESIGN-20261203 section 5) names the registration RISK_VDR_v1, first week the week
after merge, with the kill "VDR reads ELEVATED on >= 90% of days over 8 weeks". DOT's disposition on Archive
#2496 (Bridge #212/7553925346) keeps VDR in shadow; owner D2 needs 4 valid scored weeks under a locked
registration before any adjudication.

The VDR state is issued once per ISO week and carried over its days, so a row's state is committed BEFORE the
row's clock (the day's first Official Daily Compass). RISK_STATE_BRIER_v1's guard rejects that by design
(FORECAST_CLOCK_AFTER_COMMIT); the registration's unit.forecast_issue = WEEKLY_STATE_CARRIED selects a guard
that requires the state on main at or before the clock instead, and still requires the Compass that defines the
clock and start price to be on main within the knowledge lag. Red-first against main 4a6b82ac.
"""
import json
import sys
import unittest
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from scripts.research.scoreboard_1596 import probability_family as pf  # noqa: E402
from scripts.research.scoreboard_1596 import runner, schema  # noqa: E402
from tests.research.scoreboard_1596 import scoreboard_support as sup  # noqa: E402

H = sup.H
VDR, BRIER = "RISK_VDR_v1", "RISK_STATE_BRIER_v1"
VDR_COMMIT_OFFSET = 10 * H + timedelta(minutes=40)  # the weekly issue lands Monday 10:40Z, after Monday's Compass


def vdr_rows(first, nweeks, states="ELEVATED", start_price=100.0):
    """VDR rows for nweeks: the week's state committed Monday 10:40Z, each day's clock 05:58Z (Compass 06:00Z)."""
    start = schema.week_start(first)
    rows = []
    for d in range(7 * nweeks):
        day = start + timedelta(days=d)
        week = schema.week_key(day)
        state = states(week, d % 7) if callable(states) else states
        rows.append({"week": week, "day": day.strftime("%Y-%m-%d"), "state": state, "state_basis": "SHADOW_VDR_v1",
                     "state_week": week, "start_price": start_price,
                     "forecast_clock_utc": sup.z(day + 6 * H - timedelta(minutes=2)),
                     "clock_committed_at_utc": sup.z(day + 6 * H),
                     "source_commit": sup.COMMIT, "source_sha256": "e" * 64,
                     "committed_at_utc": sup.z(schema.week_start(week) + VDR_COMMIT_OFFSET)})
    return rows


def quiet_bars(first, days):
    start = schema.week_start(first)
    return [sup.bar_record(start + i * H, 100.0, 99.0) for i in range(24 * days)]


class RegistrationTests(unittest.TestCase):
    def setUp(self):
        self.reg, self.digest = sup.registration(VDR)
        self.brier = sup.registration(BRIER)[0]

    def test_valid_locked_before_its_deadline_and_indexed(self):
        self.assertEqual(schema.validate_registration(self.reg, lock_commit_utc=sup.utc("2026-12-13T23:59:59Z")), [])
        self.assertEqual(schema.validate_registration(self.reg, lock_commit_utc=sup.utc("2026-12-14T00:00:00Z")),
                         ["LOCKED_TOO_LATE"])
        self.assertEqual((self.reg["first_week"], self.reg["lock_deadline_utc"]), ("2026-W51", "2026-12-14T00:00:00Z"))
        index = json.loads((sup.REGISTRATIONS / "REGISTRY_INDEX.json").read_text())
        entry = {e["path"]: e for e in index["entries"]}[f"06_RESEARCH_LAB/scoreboard_1596/registrations/{VDR}.json"]
        self.assertEqual((entry["id"], entry["sha256"], entry["prereg_sha256"]),
                         (VDR, self.digest, schema.prereg_digest(self.reg)))
        self.assertEqual(entry["bytes"], len((sup.REGISTRATIONS / f"{VDR}.json").read_bytes()))

    def test_scored_on_the_same_rows_event_and_map_as_the_official_state(self):
        for key in ("family", "outcome", "state_probability_map", "map_rule", "comparators", "metric", "arrival_rule",
                    "looks", "decision_rule", "tie_epsilon", "max_weeks", "max_calendar_weeks", "authority"):
            self.assertEqual(self.reg[key], self.brier[key], key)
        for key in ("row", "asset", "forecast_clock", "knowledge_max_commit_lag_minutes"):
            self.assertEqual(self.reg["unit"][key], self.brier["unit"][key], key)
        self.assertEqual(self.reg["unit"]["forecast_issue"], "WEEKLY_STATE_CARRIED")
        self.assertIn("CYCLE_NAVIGATOR_RISK_SHADOW_VDR.json", self.reg["subject"]["source"])
        self.assertIn("CN_RISK_SHADOW_VDR_v1", self.reg["subject"]["source"])

    def test_the_kill_is_the_wo_cn2_06_constant_state_kill(self):
        kill = self.reg["kill_rule"]
        self.assertEqual((kill["kind"], kill["state"], kill["min_share"], kill["weeks"]),
                         ("CONSTANT_STATE_SHARE", "ELEVATED", 0.9, 8))
        promotion = self.reg["promotion_rule"]
        self.assertFalse(promotion["promotion_allowed"])
        self.assertEqual(promotion["non_e1_upgrade_calibration"]["official_output_change_min_valid_scored_weeks"], 4)


class CarriedGuardTests(unittest.TestCase):
    def setUp(self):
        self.p = pf.params(sup.registration(VDR)[0])

    def guard(self, **changes):
        row = {**vdr_rows("2026-W51", 1)[2], **changes}  # Wednesday
        return pf.point_in_time_error(row, self.p["knowledge_lag"], carried=self.p["carried"])

    def test_a_state_on_main_before_the_clock_passes(self):
        self.assertTrue(self.p["carried"])
        self.assertIsNone(self.guard())

    def test_monday_before_the_weekly_issue_is_untestable(self):
        monday = vdr_rows("2026-W51", 1)[0]
        self.assertEqual(pf.point_in_time_error(monday, self.p["knowledge_lag"], carried=True),
                         "STATE_COMMITTED_AFTER_CLOCK")

    def test_a_state_for_another_week_is_untestable(self):
        self.assertEqual(self.guard(state_week="2026-W50"), "STATE_WEEK_MISMATCH")
        self.assertEqual(self.guard(state_week=None), "STATE_WEEK_MISMATCH")

    def test_the_compass_clock_must_be_on_main_within_the_lag(self):
        clock = sup.utc(vdr_rows("2026-W51", 1)[2]["forecast_clock_utc"])
        self.assertEqual(self.guard(clock_committed_at_utc=sup.z(clock + timedelta(minutes=61))), "LATE_FORECAST_COMMIT")
        self.assertEqual(self.guard(clock_committed_at_utc=sup.z(clock - timedelta(minutes=1))),
                         "FORECAST_CLOCK_AFTER_COMMIT")
        self.assertEqual(self.guard(clock_committed_at_utc=None), "FORECAST_CLOCK_AFTER_COMMIT")

    def test_the_day_and_clock_guards_still_apply(self):
        self.assertEqual(self.guard(week="2026-W50"), "WEEK_LABEL_MISMATCH")
        self.assertEqual(self.guard(forecast_clock_utc=None), "FORECAST_CLOCK_UNKNOWN")
        self.assertEqual(self.guard(forecast_clock_utc="2026-12-18T00:30:00Z"), "FORECAST_CLOCK_OUTSIDE_DAY")

    def test_the_official_registration_keeps_its_own_guard(self):
        p = pf.params(sup.registration(BRIER)[0])
        self.assertFalse(p["carried"])
        row = vdr_rows("2026-W51", 1)[2]
        self.assertEqual(pf.point_in_time_error(row, p["knowledge_lag"]), "FORECAST_CLOCK_AFTER_COMMIT")


class VdrRunnerTests(unittest.TestCase):
    NOW = sup.utc("2027-03-01T00:00:00Z")

    def run_vdr(self, rows, bars, now=None):
        doc = runner.run_probability(sup.registration(VDR)[0], {"rows": rows, "bars": bars}, now or self.NOW)
        self.assertIn(doc["verdict"], schema.VERDICTS)
        return doc

    def test_six_carried_days_make_a_valid_week_and_monday_is_untestable(self):
        doc = self.run_vdr(vdr_rows("2026-W51", 1), quiet_bars("2026-W51", 15))
        week = doc["weeks"][0]
        self.assertEqual((week["rows"], week["testable_rows"], week["valid"]), (7, 6, True))
        monday = next(r for r in doc["rows"] if r["day"] == "2026-12-14")
        self.assertEqual((monday["status"], monday["reason"]), (schema.UNTESTABLE, "STATE_COMMITTED_AFTER_CLOCK"))
        self.assertNotIn("renewal_kill", doc)
        self.assertEqual(doc["constant_state_kill"], {"status": "NOT_EVALUABLE", "valid_weeks": 1})

    def test_four_testable_days_are_not_a_valid_week(self):
        rows = vdr_rows("2026-W51", 1)
        for row in rows[1:3]:
            row["state_week"] = "2026-W50"
        week = self.run_vdr(rows, quiet_bars("2026-W51", 15))["weeks"][0]
        self.assertEqual((week["testable_rows"], week["valid"]), (4, False))

    def test_elevated_on_ninety_percent_of_days_over_eight_weeks_kills(self):
        weeks = schema.weeks_from("2026-W51", 8)
        bars = quiet_bars("2026-W51", 8 * 7 + 8)
        all_elevated = self.run_vdr(vdr_rows("2026-W51", 8), bars)["constant_state_kill"]
        self.assertEqual(all_elevated["status"], "KILLED")
        self.assertEqual((all_elevated["valid_weeks"], all_elevated["testable_rows"], all_elevated["state_rows"]),
                         (8, 48, 48))
        # 5 of 48 rows not ELEVATED: 43/48 = 0.8958 < 0.90 is not killed; 4 of 48: 44/48 = 0.9167 is killed.
        for others, status in ((5, "NOT_KILLED"), (4, "KILLED")):
            with self.subTest(others=others):
                flips = {(weeks[i], 1) for i in range(others)}
                rows = vdr_rows("2026-W51", 8, states=lambda w, d: "HIGH" if (w, d) in flips else "ELEVATED")
                self.assertEqual(self.run_vdr(rows, bars)["constant_state_kill"]["status"], status)

    def test_the_kill_counts_only_settled_valid_weeks(self):
        weeks = schema.weeks_from("2026-W51", 9)
        bars = quiet_bars("2026-W51", 9 * 7 + 8)
        # Scored just after the 8th week: its rows are still PENDING, so only 7 valid weeks exist.
        doc = self.run_vdr(vdr_rows("2026-W51", 8), bars, now=schema.week_end(weeks[7]) + 7 * H)
        self.assertEqual(doc["constant_state_kill"], {"status": "NOT_EVALUABLE", "valid_weeks": 7})
        # A 9th week still PENDING never blocks the 8 settled weeks before it.
        doc = self.run_vdr(vdr_rows("2026-W51", 9), bars, now=schema.week_end(weeks[8]) + 7 * H)
        self.assertEqual(doc["constant_state_kill"]["status"], "KILLED")
        self.assertGreater(doc["weeks"][-1]["pending_rows"], 0)

    def test_the_official_registration_output_keeps_its_renewal_kill(self):
        doc = runner.run_probability(sup.registration(BRIER)[0], {"rows": [], "bars": []}, self.NOW)
        self.assertIn("renewal_kill", doc)
        self.assertNotIn("constant_state_kill", doc)
        self.assertNotIn("subject_weeks", doc)


class VdrWeeksTests(unittest.TestCase):
    """The VDR verdict's valid weeks are the VDR_v1 weeks of RISK_STATE_BRIER_v1's renewal kill."""
    NOW = sup.utc("2027-03-01T00:00:00Z")

    def verdict(self, rows, bars):
        reg, digest = sup.registration(VDR)
        return runner.run(reg, {"rows": rows, "bars": bars}, self.NOW, registration_sha256=digest,
                          lock_commit_utc=sup.LOCK)

    def test_valid_vdr_weeks_at_full_precision(self):
        rows = vdr_rows("2026-W51", 2)
        rows[3].update(state="HIGH", start_price=120.0)  # Thursday: the quiet tape is 16.7% below, a touch
        doc = self.verdict(rows, quiet_bars("2026-W51", 22))
        weeks = pf.vdr_weeks_from_verdict(doc)
        self.assertEqual(sorted(weeks), ["2026-W51", "2026-W52"])
        self.assertAlmostEqual(weeks["2026-W51"], (5 * 0.35 ** 2 + 0.45 ** 2) / 6, places=12)
        self.assertNotEqual(weeks["2026-W51"], round(weeks["2026-W51"], 6))  # not the 6-decimal public mean
        self.assertEqual(doc["subject_weeks"], weeks)

    def test_they_select_vdr_as_the_second_comparator_of_the_renewal_kill(self):
        p = pf.params(sup.registration(BRIER)[0])
        weeks = [{"week": w, "valid": True, "renewal_week": True, "pending_rows": 0, "monday_state": "HIGH",
                  "mean_brier": {"SUBJECT": 0.01, "CONSTANT_ELEVATED": 0.1225, "CLIMATOLOGY": 0.0196}}
                 for w in schema.weeks_from("2026-W51", 8)]
        rows = vdr_rows("2026-W51", 8)
        doc = self.verdict(rows, quiet_bars("2026-W51", 8 * 7 + 8))
        out = pf.renewal_kill(weeks, p, vdr_weeks=pf.vdr_weeks_from_verdict(doc))
        self.assertEqual(out["second_comparator"], "VDR_v1")

    def test_invalid_weeks_other_registrations_and_malformed_docs_give_nothing(self):
        rows = vdr_rows("2026-W51", 1)
        for row in rows[1:3]:
            row["state_week"] = "2026-W50"
        doc = self.verdict(rows, quiet_bars("2026-W51", 15))
        self.assertEqual(pf.vdr_weeks_from_verdict(doc), {})
        good = self.verdict(vdr_rows("2026-W51", 1), quiet_bars("2026-W51", 15))
        self.assertEqual(len(pf.vdr_weeks_from_verdict(good)), 1)
        for bad in (None, [], "x", {"subject_weeks": "x"}, {**good, "registration_id": BRIER},
                    {**good, "errors": ["LOCKED_TOO_LATE"]}, {**good, "verdict": schema.INVALID_REGISTRATION},
                    {**good, "subject_weeks": {"2026-W51": "0.1", "2026-W52": True, 7: 0.1}}):
            with self.subTest(bad=str(bad)[:40]):
                self.assertEqual(pf.vdr_weeks_from_verdict(bad), {})
        late = runner.run(sup.registration(VDR)[0], {"rows": vdr_rows("2026-W51", 1), "bars": []}, self.NOW,
                          registration_sha256=sup.registration(VDR)[1],
                          lock_commit_utc=sup.utc("2026-12-14T00:00:00Z"))
        self.assertEqual(late["verdict"], schema.INVALID_REGISTRATION)
        self.assertEqual(pf.vdr_weeks_from_verdict(late), {})


if __name__ == "__main__":
    unittest.main()

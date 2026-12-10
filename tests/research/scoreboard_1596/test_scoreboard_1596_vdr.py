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
import copy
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


def on_time(rows):
    """The same VDR rows with the weekly state on main Monday 00:30Z, before Monday's Compass."""
    return [{**r, "committed_at_utc": sup.z(schema.week_start(r["week"]) + timedelta(minutes=30))} for r in rows]


def brier_rows_like(rows):
    """RISK_STATE_BRIER_v1 rows on the same days, clocks and start prices; Mondays renewed, alternating state."""
    weeks = sorted({r["week"] for r in rows})
    out = []
    for r in rows:
        monday = r["day"] == schema.week_start(r["week"]).strftime("%Y-%m-%d")
        state = ("NORMAL", "BUILDING")[weeks.index(r["week"]) % 2] if monday else "NORMAL"
        out.append({"week": r["week"], "day": r["day"], "state": state,
                    "state_basis": pf.RENEWAL_BASIS if monday else "NOT_RENEWED", "start_price": r["start_price"],
                    "forecast_clock_utc": r["forecast_clock_utc"], "source_commit": sup.COMMIT,
                    "source_sha256": "f" * 64,
                    "committed_at_utc": sup.z(schema.parse_utc(r["forecast_clock_utc"]) + timedelta(minutes=5))})
    return out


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

    def test_valid_vdr_weeks_at_full_precision_with_their_row_identities(self):
        rows = vdr_rows("2026-W51", 2)
        rows[3].update(state="HIGH", start_price=120.0)  # Thursday: the quiet tape is 16.7% below, a touch
        doc = self.verdict(rows, quiet_bars("2026-W51", 22))
        weeks = pf.vdr_weeks_from_verdict(doc, as_of=self.NOW)
        self.assertEqual(sorted(weeks), ["2026-W51", "2026-W52"])
        w51 = weeks["2026-W51"]
        self.assertAlmostEqual(w51["mean_brier"], (5 * 0.35 ** 2 + 0.45 ** 2) / 6, places=12)
        self.assertNotEqual(w51["mean_brier"], round(w51["mean_brier"], 6))  # not the 6-decimal public mean
        # Monday's state landed after Monday's Compass: the week pairs Tuesday to Sunday only.
        self.assertEqual([k[0] for k in w51["pair_keys"]], [r["day"] for r in rows[1:7]])
        self.assertEqual(w51["pair_keys"][2], [rows[3]["day"], rows[3]["forecast_clock_utc"], 120.0, 1])
        self.assertEqual(doc["subject_weeks"], weeks)

    def test_invalid_weeks_other_registrations_and_malformed_docs_give_nothing(self):
        rows = vdr_rows("2026-W51", 1)
        for row in rows[1:3]:
            row["state_week"] = "2026-W50"
        doc = self.verdict(rows, quiet_bars("2026-W51", 15))
        self.assertEqual(pf.vdr_weeks_from_verdict(doc, as_of=self.NOW), {})
        good = self.verdict(vdr_rows("2026-W51", 1), quiet_bars("2026-W51", 15))
        self.assertEqual(len(pf.vdr_weeks_from_verdict(good, as_of=self.NOW)), 1)
        for bad in (None, [], "x", {"subject_weeks": "x"}, {**good, "registration_id": BRIER},
                    {**good, "errors": ["LOCKED_TOO_LATE"]}, {**good, "verdict": schema.INVALID_REGISTRATION},
                    {**good, "subject_weeks": {"2026-W51": "0.1", "2026-W52": True, 7: 0.1}}):
            with self.subTest(bad=str(bad)[:40]):
                self.assertEqual(pf.vdr_weeks_from_verdict(bad, as_of=self.NOW), {})
        late = runner.run(sup.registration(VDR)[0], {"rows": vdr_rows("2026-W51", 1), "bars": []}, self.NOW,
                          registration_sha256=sup.registration(VDR)[1],
                          lock_commit_utc=sup.utc("2026-12-14T00:00:00Z"))
        self.assertEqual(late["verdict"], schema.INVALID_REGISTRATION)
        self.assertEqual(pf.vdr_weeks_from_verdict(late, as_of=self.NOW), {})


class PairingTests(unittest.TestCase):
    """Kompas Pro CP2 (Bridge #212/7561851019): RISK_VDR_v1 pairs into RISK_STATE_BRIER_v1's renewal kill only on
    identical scored rows (day, forecast clock, start price, outcome) per week; otherwise CLIMATOLOGY remains."""
    NOW = sup.utc("2027-03-01T00:00:00Z")
    WEEKS = schema.weeks_from("2026-W51", 8)

    def setUp(self):
        self.bars = quiet_bars("2026-W51", 8 * 7 + 8)

    def vdr_doc(self, rows, now=None):
        reg, digest = sup.registration(VDR)
        return runner.run(reg, {"rows": rows, "bars": self.bars}, now or self.NOW, registration_sha256=digest,
                          lock_commit_utc=sup.LOCK)

    def kill(self, brier_rows, vdr_doc):
        """The official renewal kill with the VDR verdict passed by code (the only route; see runner.run)."""
        reg, digest = sup.registration(BRIER)
        doc = runner.run(reg, {"rows": brier_rows, "bars": self.bars}, self.NOW, registration_sha256=digest,
                         lock_commit_utc=sup.LOCK, vdr_verdict=vdr_doc)
        self.assertEqual(doc["verdict"], "PASS")
        return doc["renewal_kill"]

    def test_the_registration_names_the_row_identity_and_the_fallback(self):
        pairing = sup.registration(VDR)[0]["pairing"]
        self.assertEqual(pairing["row_identity"], ["day", "forecast_clock_utc", "start_price", "outcome"])
        self.assertEqual(list(pf.PAIR_KEY_FIELDS), pairing["row_identity"])
        for phrase in ("equal row counts are not enough", "CLIMATOLOGY", "evaluated_at_utc", "own shadow evaluation"):
            self.assertIn(phrase, pairing["rule"])

    def test_identical_scored_rows_pair_all_eight_weeks(self):
        vdr = on_time(vdr_rows("2026-W51", 8))
        doc = self.vdr_doc(vdr)
        self.assertEqual(sorted(pf.vdr_weeks_from_verdict(doc, as_of=self.NOW)), self.WEEKS)
        kill = self.kill(brier_rows_like(vdr), doc)
        self.assertEqual((kill["second_comparator"], kill["vdr_pairing"]), ("VDR_v1", {"status": "PAIRED", "weeks": 8}))

    def test_the_real_cadence_six_vdr_days_never_pair_seven_official_days(self):
        # The weekly VDR lands Monday 10:40Z, after Monday's Compass: Monday is STATE_COMMITTED_AFTER_CLOCK for VDR
        # (the 6 Tue-Sun versus 7 official days case of #212/7557533952). The VDR week is still valid on its own.
        vdr = vdr_rows("2026-W51", 8)
        doc = self.vdr_doc(vdr)
        self.assertEqual(doc["rows"][0]["reason"], "STATE_COMMITTED_AFTER_CLOCK")
        self.assertEqual(sorted(pf.vdr_weeks_from_verdict(doc, as_of=self.NOW)), self.WEEKS)
        kill = self.kill(brier_rows_like(vdr), doc)
        self.assertEqual((kill["second_comparator"], kill["vdr_pairing"]),
                         ("CLIMATOLOGY", {"status": "UNPAIRED", "reason": "VDR_ROWS_MISMATCH", "week": "2026-W51"}))

    def test_equal_row_counts_on_different_days_never_pair(self):
        vdr = vdr_rows("2026-W51", 8)  # Tuesday to Sunday testable
        official = [r for r in brier_rows_like(vdr) if pf.day_start(r["day"]).weekday() != 6]  # Monday to Saturday
        kill = self.kill(official, self.vdr_doc(vdr))
        self.assertEqual((kill["second_comparator"], kill["vdr_pairing"]["reason"]), ("CLIMATOLOGY", "VDR_ROWS_MISMATCH"))

    def test_an_altered_clock_or_start_price_never_pairs(self):
        base = on_time(vdr_rows("2026-W51", 8))
        clock = schema.parse_utc(base[10]["forecast_clock_utc"])
        for name, change in {"clock": {"forecast_clock_utc": sup.z(clock + timedelta(seconds=1))},
                             "start price": {"start_price": 100.5}}.items():
            with self.subTest(changed=name):
                vdr = copy.deepcopy(base)
                vdr[10].update(change)
                doc = self.vdr_doc(vdr)
                self.assertEqual(len(pf.vdr_weeks_from_verdict(doc, as_of=self.NOW)), 8)
                kill = self.kill(brier_rows_like(base), doc)
                self.assertEqual((kill["second_comparator"], kill["vdr_pairing"]),
                                 ("CLIMATOLOGY", {"status": "UNPAIRED", "reason": "VDR_ROWS_MISMATCH",
                                                  "week": base[10]["week"]}))

    def test_a_verdict_from_another_evaluation_time_pairs_nothing(self):
        vdr = on_time(vdr_rows("2026-W51", 8))
        later = self.vdr_doc(vdr, now=self.NOW + H)
        self.assertEqual(pf.vdr_weeks_from_verdict(later, as_of=self.NOW), {})
        self.assertEqual(len(pf.vdr_weeks_from_verdict(later, as_of=self.NOW + H)), 8)
        self.assertEqual(pf.vdr_weeks_from_verdict(later, as_of=None), {})

    def test_a_raw_vdr_map_in_the_inputs_is_refused(self):
        # DOT #212/7562315191: declared identity and time are not proof of origin, so the production
        # comparator takes no raw map; only code passing a verdict (a custody-checked loader) can pair.
        vdr = on_time(vdr_rows("2026-W51", 8))
        raw = pf.vdr_weeks_from_verdict(self.vdr_doc(vdr), as_of=self.NOW)
        reg, digest = sup.registration(BRIER)
        doc = runner.run(reg, {"rows": brier_rows_like(vdr), "bars": self.bars, "vdr_weeks": raw}, self.NOW,
                         registration_sha256=digest, lock_commit_utc=sup.LOCK)
        self.assertEqual((doc["renewal_kill"]["second_comparator"], doc["renewal_kill"]["vdr_pairing"]),
                         ("CLIMATOLOGY", {"status": "DISABLED", "reason": "RAW_VDR_MAP_REFUSED"}))
        self.assertNotIn("vdr", runner.main.__code__.co_names + runner.main.__code__.co_varnames)

    def test_a_rejected_verdict_is_recorded_and_pairs_nothing(self):
        vdr = on_time(vdr_rows("2026-W51", 8))
        later = self.vdr_doc(vdr, now=self.NOW + H)
        kill = self.kill(brier_rows_like(vdr), later)
        self.assertEqual((kill["second_comparator"], kill["vdr_pairing"]),
                         ("CLIMATOLOGY", {"status": "UNPAIRED", "reason": "VDR_VERDICT_REJECTED"}))

    def test_the_verdict_envelope_and_the_brier_domain_are_required(self):
        good = self.vdr_doc(on_time(vdr_rows("2026-W51", 8)))
        self.assertEqual(len(pf.vdr_weeks_from_verdict(good, as_of=self.NOW)), 8)
        for name, change in {
            "no contract": lambda d: d.pop("contract"),
            "another contract": lambda d: d.update(contract="X"),
            "no verdict": lambda d: d.pop("verdict"),
            "verdict outside the enum": lambda d: d.update(verdict="GREAT"),
            "no registration sha256": lambda d: d.pop("registration_sha256"),
            "short registration sha256": lambda d: d.update(registration_sha256="ab" * 8),
            "no prereg sha256": lambda d: d.pop("prereg_sha256"),
            "another family": lambda d: d.update(family="F-INT"),
            "negative mean": lambda d: d["subject_weeks"]["2026-W51"].update(mean_brier=-0.01),
            "mean above 1": lambda d: d["subject_weeks"]["2026-W51"].update(mean_brier=1.01),
            "unrepresentable mean": lambda d: d["subject_weeks"]["2026-W51"].update(mean_brier=10 ** 400),
            "unrepresentable price": lambda d: d["subject_weeks"]["2026-W51"]["pair_keys"][0].__setitem__(2, 10 ** 400),
        }.items():
            with self.subTest(change=name):
                bad = copy.deepcopy(good)
                change(bad)
                self.assertEqual(pf.vdr_weeks_from_verdict(bad, as_of=self.NOW), {})

    def test_the_consumer_rejects_an_impossible_mean(self):
        # DOT's 8-week example: one impossible negative mean with identical row keys must not flip the kill.
        p = pf.params(sup.registration(BRIER)[0])
        weeks = [{"week": w, "valid": True, "pending_rows": 0, "testable_rows": 7, "renewal_week": True,
                  "monday_state": ("BUILDING", "HIGH")[i % 2],
                  "mean_brier": {"SUBJECT": 0.1, "CONSTANT_ELEVATED": 0.2, "CLIMATOLOGY": 0.15}}
                 for i, w in enumerate(self.WEEKS)]
        keys = {w: [[(schema.week_start(w) + timedelta(days=d)).strftime("%Y-%m-%d"),
                     sup.z(schema.week_start(w) + timedelta(days=d, hours=6)), 100.125, 0] for d in range(7)]
                for w in self.WEEKS}
        vdr = {w: {"mean_brier": 0.17, "pair_keys": k} for w, k in keys.items()}
        self.assertEqual(pf.renewal_kill(weeks, p, vdr_weeks=vdr, pair_keys=keys)["status"], "NOT_KILLED")
        for value in (-1.0, 2.0, 10 ** 400, True):
            with self.subTest(mean=str(value)[:12]):
                bad = copy.deepcopy(vdr)
                bad[self.WEEKS[0]]["mean_brier"] = value
                out = pf.renewal_kill(weeks, p, vdr_weeks=bad, pair_keys=keys)
                self.assertEqual((out["status"], out["second_comparator"], out["vdr_pairing"]["reason"]),
                                 ("NOT_KILLED", "CLIMATOLOGY", "VDR_ENTRY_MALFORMED"))

    def official(self, brier_rows, vdr_doc=None):
        reg, digest = sup.registration(BRIER)
        kwargs = {} if vdr_doc is None else {"vdr_verdict": vdr_doc}
        return runner.run(reg, {"rows": brier_rows, "bars": self.bars}, self.NOW, registration_sha256=digest,
                          lock_commit_utc=sup.LOCK, **kwargs)

    def test_two_verdicts_on_identical_inputs_are_told_apart_by_the_output(self):
        # Codex P2 on #2498 (discussion_r4869944724): the same official rows, bars and time give opposite renewal-kill
        # results for an ELEVATED and a NORMAL VDR verdict, so the output must bind the verdict it used.
        elevated = self.vdr_doc(on_time(vdr_rows("2026-W51", 8, states="ELEVATED")))
        normal = self.vdr_doc(on_time(vdr_rows("2026-W51", 8, states="NORMAL")))
        rows = brier_rows_like(on_time(vdr_rows("2026-W51", 8, states="ELEVATED")))
        self.assertEqual(rows, brier_rows_like(on_time(vdr_rows("2026-W51", 8, states="NORMAL"))))
        a, b = self.official(rows, elevated), self.official(rows, normal)
        self.assertNotEqual(a["renewal_kill"]["status"], b["renewal_kill"]["status"])
        self.assertEqual(a["inputs_sha256"], b["inputs_sha256"])
        self.assertNotEqual(a["vdr_verdict_sha256"], b["vdr_verdict_sha256"])
        for doc, verdict in ((a, elevated), (b, normal)):
            self.assertEqual(doc["vdr_verdict_sha256"], schema.sha256_bytes(schema.canonical_bytes(verdict)))

    def test_the_same_verdict_gives_the_same_digest_and_bytes(self):
        vdr = on_time(vdr_rows("2026-W51", 8))
        verdict = self.vdr_doc(vdr)
        reordered = dict(reversed(list(json.loads(json.dumps(verdict)).items())))  # same content, other key order
        first, again = self.official(brier_rows_like(vdr), verdict), self.official(brier_rows_like(vdr), reordered)
        self.assertEqual(first["vdr_verdict_sha256"], again["vdr_verdict_sha256"])
        self.assertEqual(runner.render(first), runner.render(again))

    def test_without_a_verdict_the_output_has_no_verdict_binding(self):
        vdr = on_time(vdr_rows("2026-W51", 8))
        doc = self.official(brier_rows_like(vdr))
        self.assertNotIn("vdr_verdict_sha256", doc)
        self.assertEqual(doc["renewal_kill"]["second_comparator"], "CLIMATOLOGY")

    def test_identical_canonical_bytes_give_identical_results(self):
        # NEXUS exact-head review on #2498 8b1fcca1 (pullrequestreview-6277319874): with only errors [] -> () the
        # digest was the same but KILLED / VDR_v1 became NOT_KILLED / CLIMATOLOGY, because the original object was
        # scored. The runner must score exactly what it hashed, so one digest always means one result.
        vdr = on_time(vdr_rows("2026-W51", 8, states="NORMAL"))
        verdict = self.vdr_doc(vdr)
        base = self.official(brier_rows_like(vdr), verdict)
        self.assertEqual((base["renewal_kill"]["status"], base["renewal_kill"]["second_comparator"]),
                         ("KILLED", "VDR_v1"))
        variants = {
            "errors as a tuple": lambda d: d.update(errors=()),
            "pair keys as tuples": lambda d: d["subject_weeks"]["2026-W51"].update(
                pair_keys=[tuple(k) for k in d["subject_weeks"]["2026-W51"]["pair_keys"]]),
        }
        for name, change in variants.items():
            with self.subTest(variant=name):
                other = copy.deepcopy(verdict)
                change(other)
                self.assertEqual(schema.canonical_bytes(other), schema.canonical_bytes(verdict))
                self.assertEqual(runner.render(self.official(brier_rows_like(vdr), other)), runner.render(base))

    def test_a_rejected_verdict_is_still_bound(self):
        vdr = on_time(vdr_rows("2026-W51", 8))
        later = self.vdr_doc(vdr, now=self.NOW + H)
        doc = self.official(brier_rows_like(vdr), later)
        self.assertEqual(doc["renewal_kill"]["vdr_pairing"], {"status": "UNPAIRED", "reason": "VDR_VERDICT_REJECTED"})
        self.assertEqual(doc["vdr_verdict_sha256"], schema.sha256_bytes(schema.canonical_bytes(later)))

    def test_a_verdict_without_a_canonical_form_never_pairs(self):
        vdr = on_time(vdr_rows("2026-W51", 8))
        good = self.vdr_doc(vdr)
        for name, bad_value in {"a set": {1, 2}, "an object": object(), "nan": float("nan")}.items():
            with self.subTest(value=name):
                bad = copy.deepcopy(good)
                bad["unhashable"] = bad_value
                doc = self.official(brier_rows_like(vdr), bad)
                self.assertIsNone(doc["vdr_verdict_sha256"])
                self.assertEqual((doc["renewal_kill"]["second_comparator"], doc["renewal_kill"]["vdr_pairing"]),
                                 ("CLIMATOLOGY", {"status": "UNPAIRED", "reason": "VDR_VERDICT_REJECTED"}))
                runner.render(doc)  # the record itself stays strict JSON

    def test_the_same_rows_note_promises_the_grid_not_identical_scored_sets(self):
        note = sup.registration(VDR)[0]["notes"][0]
        self.assertIn("same eligible daily grid and event", note)
        self.assertIn("does not guarantee identical scored sets", note)

    def test_malformed_row_identities_in_a_verdict_pair_nothing(self):
        good = self.vdr_doc(on_time(vdr_rows("2026-W51", 8)))
        self.assertEqual(len(pf.vdr_weeks_from_verdict(good, as_of=self.NOW)), 8)
        key = good["subject_weeks"]["2026-W51"]["pair_keys"][0]
        other_week_day = schema.week_start("2026-W52").strftime("%Y-%m-%d")
        bad_entries = {
            "no keys": {"mean_brier": 0.1, "pair_keys": []},
            "keys missing": {"mean_brier": 0.1},
            "scalar mean": 0.1,
            "string mean": {"mean_brier": "0.1", "pair_keys": [key]},
            "bool outcome": {"mean_brier": 0.1, "pair_keys": [[*key[:3], True]]},
            "nan price": {"mean_brier": 0.1, "pair_keys": [[*key[:2], float("nan"), key[3]]]},
            "negative price": {"mean_brier": 0.1, "pair_keys": [[*key[:2], -1.0, key[3]]]},
            "outcome 2": {"mean_brier": 0.1, "pair_keys": [[*key[:3], 2]]},
            "unparsable clock": {"mean_brier": 0.1, "pair_keys": [[key[0], "monday", *key[2:]]]},
            "day of another week": {"mean_brier": 0.1, "pair_keys": [[other_week_day, *key[1:]]]},
            "a day twice": {"mean_brier": 0.1, "pair_keys": [key, [key[0], key[1], 101.0, key[3]]]},
            "three fields": {"mean_brier": 0.1, "pair_keys": [key[:3]]},
            "not a list": {"mean_brier": 0.1, "pair_keys": "x"},
        }
        for name, entry in bad_entries.items():
            with self.subTest(entry=name):
                bad = copy.deepcopy(good)
                bad["subject_weeks"]["2026-W51"] = entry
                self.assertEqual(pf.vdr_weeks_from_verdict(bad, as_of=self.NOW), {})


if __name__ == "__main__":
    unittest.main()

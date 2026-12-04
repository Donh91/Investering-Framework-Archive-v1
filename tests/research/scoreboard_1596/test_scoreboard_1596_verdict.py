"""Verdict logic, sign test and registration validation tests (WO-CN2-02)."""
import copy
import hashlib
import json
import sys
import unittest
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from scripts.research.scoreboard_1596 import schema, verdict  # noqa: E402
from tests.research.scoreboard_1596 import scoreboard_support as sup  # noqa: E402

IDS = ("E1_CN_DAILY_CLOSE_BAND_v1", "P1_GATE_4W_v1", "P1_KILL_8W_v1", "RISK_STATE_BRIER_v1")


class SignTestTests(unittest.TestCase):
    def test_exact_one_sided_tail(self):
        self.assertEqual(verdict.sign_test_p(7, 1), 0.03515625)
        self.assertEqual(verdict.sign_test_p(12, 4), 0.0384063720703125)
        self.assertEqual(verdict.sign_test_p(8, 0), 1 / 256)
        self.assertEqual(verdict.sign_test_p(0, 0), 1.0)

    def test_registered_p_values_agree(self):
        for rid in ("E1_CN_DAILY_CLOSE_BAND_v1", "RISK_STATE_BRIER_v1"):
            sign = sup.registration(rid)[0]["decision_rule"]["sign_test"]
            self.assertEqual(sign["p_7_of_8"], verdict.sign_test_p(7, 1))
            self.assertEqual(sign["p_12_of_16"], verdict.sign_test_p(12, 4))


def weeks(results, first="2026-W50"):
    """results: one dict {comparator: W|L|T} or None (invalid) per consecutive week."""
    keys = schema.weeks_from(first, len(results))
    out = []
    for week, res in zip(keys, results):
        decisive = res is not None and all(v in ("W", "L") for v in res.values())
        out.append({"week": week, "decisive": decisive, "results": res or {}})
    return out


BOTH = ("CONSTANT_ELEVATED", "CLIMATOLOGY")


def res(a, b=None):
    return {BOTH[0]: a, BOTH[1]: a if b is None else b}


class LookTests(unittest.TestCase):
    def setUp(self):
        self.reg = sup.registration("RISK_STATE_BRIER_v1")[0]
        self.late = sup.utc("2027-12-01T00:00:00Z")

    def decide(self, ws, now=None, **kw):
        return verdict.decide_looks(ws, self.reg, now or self.late, **kw)

    def test_running_before_l1(self):
        out = self.decide(weeks([res("W")] * 7), now=sup.utc("2027-01-26T00:00:00Z"))
        self.assertEqual(out["verdict"], schema.RUNNING)

    def test_pass_at_l1_with_seven_of_eight(self):
        out = self.decide(weeks([res("W")] * 7 + [res("L")]))
        self.assertEqual(out["verdict"], schema.PASS)
        self.assertEqual(out["looks"][0]["sign_test_p"][BOTH[0]], 0.03515625)

    def test_inconclusive_then_not_supported(self):
        six = [res("W")] * 6 + [res("L")] * 2
        self.assertEqual(self.decide(weeks(six), now=sup.utc("2027-02-01T05:59:59Z"))["verdict"], schema.RUNNING)
        self.assertEqual(self.decide(weeks(six), now=sup.utc("2027-02-01T06:00:00Z"))["verdict"], schema.INCONCLUSIVE)
        out = self.decide(weeks(six + [res("W")] * 5 + [res("L")] * 3))
        self.assertEqual([lk["look"] for lk in out["looks"]], ["L1", "L2"])
        self.assertEqual(out["looks"][1]["wins"][BOTH[0]], 11)
        self.assertEqual(out["verdict"], schema.NOT_SUPPORTED)

    def test_pass_at_l2_with_twelve_of_sixteen(self):
        out = self.decide(weeks([res("W")] * 6 + [res("L")] * 2 + [res("W")] * 6 + [res("L")] * 2))
        self.assertEqual(out["verdict"], schema.PASS)
        self.assertEqual(out["looks"][1]["sign_test_p"][BOTH[1]], 0.0384063720703125)

    def test_reversed_is_checked_before_pass(self):
        out = self.decide(weeks([res("W", "L")] * 7 + [res("W", "W")]))
        self.assertEqual(out["looks"][0]["wins"][BOTH[0]], 8)
        self.assertEqual(out["looks"][0]["reversed_by"], [BOTH[1]])
        self.assertEqual(out["verdict"], schema.REVERSED)

    def test_ties_and_invalid_weeks_are_skipped(self):
        ws = weeks([res("T", "W"), None] + [res("W")] * 8)
        out = self.decide(ws)
        self.assertEqual(out["looks"][0]["weeks"], [w["week"] for w in ws[2:]])
        self.assertEqual(out["verdict"], schema.PASS)

    def test_incomplete_weeks_and_weeks_outside_the_calendar_do_not_count(self):
        ws = weeks([res("W")] * 8, first="2026-W49")
        out = self.decide(ws, now=sup.utc("2027-02-08T00:00:00Z"))
        self.assertEqual(out["decisive_weeks"], [w["week"] for w in ws[1:]])  # W49 precedes first_week
        self.assertEqual(out["verdict"], schema.RUNNING)
        out = self.decide(weeks([res("W")] * 8), now=sup.utc("2027-01-31T23:59:59Z"))
        self.assertEqual(out["complete_weeks"], 7)

    def test_insufficient_evidence_at_the_calendar_cap(self):
        out = self.decide(weeks([res("W")] * 6 + [None] * 26))
        self.assertEqual(out["verdict"], schema.INSUFFICIENT_EVIDENCE)
        out = self.decide(weeks([res("W")] * 6 + [res("L")] * 2 + [None] * 24))
        self.assertEqual(out["verdict"], schema.INSUFFICIENT_EVIDENCE)  # between L1 and L2 at the cap

    def test_method_change_ends_the_registration(self):
        out = self.decide(weeks([res("W")] * 8), method_changed=True)
        self.assertEqual(out["verdict"], schema.ENDED_METHOD_CHANGED)
        self.assertEqual(out["calendar_cap_end_utc"], self.decide(weeks([res("W")] * 8))["calendar_cap_end_utc"])

    def test_an_unsettled_week_holds_itself_and_every_later_week(self):
        # Round-2 review: a week still holding PENDING rows is not settled, so no look may skip over it.
        ws = weeks([res("W")] * 9)
        ws[7].update(decisive=False, results={}, pending_rows=3)
        out = self.decide(ws)
        self.assertEqual(out["verdict"], schema.RUNNING)  # never PASS on weeks 1-7 plus week 9
        self.assertEqual(out["decisive_weeks"], [w["week"] for w in ws[:7]])
        self.assertEqual(out["unsettled_weeks"], [ws[7]["week"], ws[8]["week"]])
        settled = weeks([res("W")] * 7 + [res("L"), res("W")])
        out = self.decide(settled)
        self.assertEqual((out["verdict"], out["looks"][0]["weeks"]), (schema.PASS, [w["week"] for w in settled[:8]]))
        self.assertEqual(out["unsettled_weeks"], [])

    def test_the_calendar_cap_waits_for_pending_rows(self):
        ws = weeks([res("W")] * 6 + [None] * 26)
        ws[-1]["pending_rows"] = 1
        out = self.decide(ws)
        self.assertEqual((out["verdict"], out["unsettled_weeks"]), (schema.RUNNING, [ws[-1]["week"]]))
        ws[-1]["pending_rows"] = 0
        self.assertEqual(self.decide(ws)["verdict"], schema.INSUFFICIENT_EVIDENCE)


class CoverageLookTests(unittest.TestCase):
    def setUp(self):
        self.reg = sup.registration("E1_CN_DAILY_CLOSE_BAND_v1")[0]
        self.now = sup.utc("2027-02-01T06:00:00Z")  # W04 end plus the 6 h arrival grace

    def decide(self, covered):
        ws = []
        for i, week in enumerate(schema.weeks_from("2026-W50", 8)):
            ws.append({"week": week, "decisive": True, "results": {"B_EQW": "W", "B_RW": "W"}, "paired_rows": 10,
                       "covered_count": {"CN_OFFICIAL_DAILY_BAND": covered[i]}})
        return verdict.decide_looks(ws, self.reg, self.now, subject="CN_OFFICIAL_DAILY_BAND")

    def test_pooled_coverage_bounds_are_inclusive(self):
        for covered, want in (([7] * 8, schema.PASS),          # 56/80 = 0.70
                              ([9] * 8, schema.PASS),          # 72/80 = 0.90
                              ([7] * 7 + [6], schema.INCONCLUSIVE),   # 55/80
                              ([9] * 7 + [10], schema.INCONCLUSIVE)):  # 73/80
            with self.subTest(covered=sum(covered)):
                out = self.decide(covered)
                self.assertEqual(out["looks"][0]["pooled_coverage"], sum(covered) / 80)
                self.assertEqual(out["verdict"], want)

    def test_the_calendar_cap_ends_at_the_last_week_end_plus_the_grace(self):
        # Round-2 review N43: between the last week's end and end + grace the cap has not been reached.
        cal = verdict.calendar_weeks(self.reg)
        ws = []
        for i, week in enumerate(cal):
            r = ("L" if i < 2 else "W") if i < 15 or i == len(cal) - 1 else "T"
            ws.append({"week": week, "decisive": r != "T", "results": {"B_EQW": r, "B_RW": r}, "paired_rows": 10,
                       "covered_count": {"CN_OFFICIAL_DAILY_BAND": 8}})
        end = schema.week_end(cal[-1])
        decide = lambda now: verdict.decide_looks(ws, self.reg, now, subject="CN_OFFICIAL_DAILY_BAND")
        out = decide(end + timedelta(hours=1))
        self.assertEqual((out["verdict"], len(out["decisive_weeks"])), (schema.INCONCLUSIVE, 15))
        self.assertEqual(out["calendar_cap_end_utc"], sup.z(end + timedelta(hours=6)))
        out = decide(end + timedelta(hours=6))
        self.assertEqual((out["verdict"], len(out["decisive_weeks"])), (schema.PASS, 16))

    def test_l1_waits_for_its_earliest_time(self):
        reg = copy.deepcopy(self.reg)
        reg["looks"][0]["earliest_utc"] = "2027-02-02T00:00:00Z"
        ws = [{"week": w, "decisive": True, "results": {"B_EQW": "W", "B_RW": "W"}, "paired_rows": 10,
               "covered_count": {"CN_OFFICIAL_DAILY_BAND": 8}} for w in schema.weeks_from("2026-W50", 8)]
        out = verdict.decide_looks(ws, reg, self.now, subject="CN_OFFICIAL_DAILY_BAND")
        self.assertEqual(out["verdict"], schema.RUNNING)


class RegistrationValidationTests(unittest.TestCase):
    def test_the_locked_registrations_are_valid_and_indexed(self):
        index = json.loads((sup.REGISTRATIONS / "REGISTRY_INDEX.json").read_text())
        by_path = {e["path"]: e for e in index["entries"]}
        for rid in IDS:
            with self.subTest(rid=rid):
                reg, digest = sup.registration(rid)
                self.assertEqual(schema.validate_registration(reg, lock_commit_utc=sup.LOCK), [])
                entry = by_path[f"06_RESEARCH_LAB/scoreboard_1596/registrations/{rid}.json"]
                self.assertEqual(entry["sha256"], digest)
                self.assertEqual(entry["prereg_sha256"], schema.prereg_digest(reg))

    def test_invalid_registrations(self):
        reg, _ = sup.registration("E1_CN_DAILY_CLOSE_BAND_v1")

        def resealed(doc):
            doc = copy.deepcopy(doc)
            doc["prereg_sha256"] = schema.prereg_digest(doc)
            return doc

        cases = {
            "tampered": ({**reg, "alpha": 0.1}, ["PREREG_SHA256_MISMATCH"]),
            "wrong_contract": (resealed({**reg, "contract": "X"}), ["WRONG_CONTRACT"]),
            "authority": (resealed({**reg, "authority": {**reg["authority"], "dispatch": True}}),
                          ["AUTHORITY_NOT_RESEARCH_ONLY"]),
            "automatic_promotion": (resealed({**reg, "promotion_rule": {**reg["promotion_rule"],
                                                                         "promotion_allowed": True}}),
                                    ["PROMOTION_RULE_NOT_OWNER_D2"]),
            "one_week_upgrade": (resealed({**reg, "promotion_rule": {
                **reg["promotion_rule"], "non_e1_upgrade_calibration": {
                    **reg["promotion_rule"]["non_e1_upgrade_calibration"], "minor_min_valid_scored_weeks": 1}}}),
                ["PROMOTION_RULE_NOT_OWNER_D2"]),
            "missing_field": ({k: v for k, v in reg.items() if k != "kill_rule"}, ["MISSING_FIELD:kill_rule"]),
            "no_comparators": (resealed({**reg, "comparators": []}), ["NO_COMPARATORS"]),
            "comparator_without_id": (resealed({**reg, "comparators": [{"definition": "x"}]}), ["NO_COMPARATORS"]),
            "unknown_construction": (resealed({**reg, "comparators": [{**reg["comparators"][0], "construction": "X"},
                                                                      reg["comparators"][1]]}),
                                     ["UNKNOWN_COMPARATOR_CONSTRUCTION"]),
            "no_looks": (resealed({**reg, "looks": []}), ["NO_LOOKS"]),
            "no_arrival_rule": ({k: v for k, v in reg.items() if k != "arrival_rule"}, ["MISSING_FIELD:arrival_rule"]),
            "zero_grace": (resealed({**reg, "arrival_rule": {**reg["arrival_rule"], "grace_hours": 0}}),
                           ["BAD_ARRIVAL_RULE"]),
            "bool_grace": (resealed({**reg, "arrival_rule": {**reg["arrival_rule"], "grace_hours": True}}),
                           ["BAD_ARRIVAL_RULE"]),
            "grace_over_a_day": (resealed({**reg, "arrival_rule": {**reg["arrival_rule"], "grace_hours": 25}}),
                                 ["BAD_ARRIVAL_RULE"]),
        }
        for label, (doc, errors) in cases.items():
            with self.subTest(label=label):
                self.assertEqual(schema.validate_registration(doc, lock_commit_utc=sup.LOCK), errors)
        self.assertEqual(schema.validate_registration(reg, lock_commit_utc=None), ["LOCK_COMMIT_UNKNOWN"])
        self.assertEqual(schema.validate_registration(reg, lock_commit_utc=sup.utc("2026-12-07T00:00:00Z")),
                         ["LOCKED_TOO_LATE"])
        self.assertEqual(schema.validate_registration(reg, lock_commit_utc=sup.utc("2026-12-06T23:59:59Z")), [])
        self.assertEqual(schema.validate_registration([], lock_commit_utc=sup.LOCK), ["REGISTRATION_NOT_AN_OBJECT"])
        self.assertEqual(schema.grace(reg).total_seconds(), 6 * 3600)
        for rid in IDS:
            self.assertEqual(sup.registration(rid)[0]["arrival_rule"]["grace_hours"], 6)

    def test_render_is_canonical(self):
        doc = {"b": 1, "a": [1.5, None], "c": "æ"}
        raw = schema.render(doc)
        self.assertEqual(raw, '{\n  "a": [\n    1.5,\n    null\n  ],\n  "b": 1,\n  "c": "æ"\n}\n'.encode())
        self.assertEqual(schema.sha256_bytes(raw), hashlib.sha256(raw).hexdigest())
        with self.assertRaises(ValueError):
            schema.render({"x": float("nan")})


class ClockTests(unittest.TestCase):
    def test_iso_weeks_and_bars(self):
        self.assertEqual(schema.weeks_from("2026-W52", 3), ["2026-W52", "2026-W53", "2027-W01"])
        bars = schema.week_bars("2026-W50")
        self.assertEqual((len(bars), schema.iso(bars[0]), schema.iso(bars[-1])),
                         (168, "2026-12-07T00:00:00Z", "2026-12-13T23:00:00Z"))
        self.assertIsNone(schema.parse_utc("2026-12-07T00:00:00"))  # naive time fails closed
        self.assertIsNone(schema.parse_utc(None))


class SweepSchemaTests(unittest.TestCase):
    """Round-6 exhaustive mutation sweep: the shared schema."""

    def setUp(self):
        self.reg = sup.registration("E1_CN_DAILY_CLOSE_BAND_v1")[0]

    def errors(self, **change):
        doc = copy.deepcopy({**self.reg, **change})
        doc["prereg_sha256"] = schema.prereg_digest(doc)
        return schema.validate_registration(doc, lock_commit_utc=sup.LOCK)

    def test_the_published_vocabulary(self):
        self.assertEqual(schema.VERDICTS, ("RUNNING", "PASS", "FAIL", "INCONCLUSIVE", "REVERSED", "NOT_SUPPORTED",
                                           "KILLED", "INSUFFICIENT_EVIDENCE", "INVALID_REGISTRATION",
                                           "ENDED_METHOD_CHANGED"))
        self.assertEqual((schema.SCORED, schema.UNTESTABLE, schema.DUPLICATE_ROW), ("SCORED", "UNTESTABLE", "DUPLICATE_ROW"))
        self.assertEqual((schema.EXCLUDED_LATE, schema.EXCLUDED_PROVENANCE, schema.EXCLUDED_AFTER_CUTOFF),
                         ("EXCLUDED_COMMITTED_AFTER_EVALUATION", "EXCLUDED_PROVENANCE_MISSING",
                          "EXCLUDED_COMMITTED_AFTER_ARRIVAL_CUTOFF"))

    def test_each_registration_field_check(self):
        cases = {"unknown_family": ({"family": "F-XYZ"}, "UNKNOWN_FAMILY"),
                 "not_locked": ({"status": "DRAFT"}, "NOT_LOCKED"),
                 "arrival_rule_null": ({"arrival_rule": None}, "BAD_ARRIVAL_RULE"),
                 "arrival_rule_list": ({"arrival_rule": [6]}, "BAD_ARRIVAL_RULE"),
                 "bad_lock_deadline": ({"lock_deadline_utc": "2026-12-07"}, "BAD_LOCK_DEADLINE"),
                 "authority_null": ({"authority": None}, "AUTHORITY_NOT_RESEARCH_ONLY"),
                 "promotion_rule_null": ({"promotion_rule": None}, "PROMOTION_RULE_NOT_OWNER_D2"),
                 "grace_one_hour": ({"arrival_rule": {**self.reg["arrival_rule"], "grace_hours": 1}}, None),
                 "grace_one_day": ({"arrival_rule": {**self.reg["arrival_rule"], "grace_hours": 24}}, None),
                 "calibration_null": ({"promotion_rule": {**self.reg["promotion_rule"],
                                                          "non_e1_upgrade_calibration": None}},
                                      "PROMOTION_RULE_NOT_OWNER_D2"),
                 "one_comparator_without_id": ({"comparators": [self.reg["comparators"][0], {"definition": "x"}]},
                                               "NO_COMPARATORS"),
                 "one_look_not_an_object": ({"looks": [self.reg["looks"][0], "L2"]}, "NO_LOOKS"),
                 "bad_first_week": ({"first_week": "2026-50"}, "BAD_FIRST_WEEK")}
        for label, (change, error) in cases.items():
            with self.subTest(label=label):
                self.assertEqual(self.errors(**change), [] if error is None else [error])

    def test_clock_and_canonical_byte_details(self):
        self.assertIsNone(schema.parse_utc("2026-12-07T00:00:00X"))
        self.assertEqual(schema.parse_utc("2026-12-07T00:00:00Z"), sup.utc("2026-12-07T00:00:00+00:00"))
        self.assertIsNone(schema.committed_at("2026-12-07T00:00:00Z"))
        self.assertEqual(schema.canonical_bytes({"c": "æ", "a": 1}), '{"a":1,"c":"æ"}'.encode())
        with self.assertRaises(ValueError):
            schema.canonical_bytes({"x": float("nan")})


class SweepVerdictTests(unittest.TestCase):
    """Round-6 exhaustive mutation sweep: look decisions."""

    def setUp(self):
        self.reg = sup.registration("RISK_STATE_BRIER_v1")[0]
        self.late = sup.utc("2027-12-01T00:00:00Z")
        self.after_l1 = sup.utc("2027-02-10T00:00:00Z")  # eight weeks from W50 complete, before the cap

    def test_pooled_coverage_needs_paired_rows(self):
        band = (0.7, 1.0)
        self.assertEqual(verdict.coverage_within(0, 0, band), (None, False))
        self.assertEqual(verdict.coverage_within(1, 1, band), (1.0, True))

    def test_pass_needs_the_wins_against_every_comparator(self):
        out = verdict.decide_looks(weeks([res("W")] * 2 + [res("W", "L")] * 2 + [res("W")] * 4), self.reg,
                                   self.after_l1)
        self.assertEqual((out["verdict"], out["looks"][0]["wins"]), (schema.INCONCLUSIVE, {BOTH[0]: 8, BOTH[1]: 6}))

    def test_a_look_is_taken_at_exactly_its_earliest_time(self):
        reg = copy.deepcopy(self.reg)
        reg["looks"][0]["earliest_utc"] = schema.iso(self.after_l1)
        self.assertEqual(verdict.decide_looks(weeks([res("W")] * 8), reg, self.after_l1)["verdict"], schema.PASS)
        before = self.after_l1 - timedelta(seconds=1)
        self.assertEqual(verdict.decide_looks(weeks([res("W")] * 8), reg, before)["verdict"], schema.RUNNING)

    def test_the_calendar_cap_ends_the_registration_at_exactly_its_end(self):
        cap_end = sup.utc(verdict.decide_looks([], self.reg, self.late)["calendar_cap_end_utc"])
        self.assertEqual(verdict.decide_looks([], self.reg, cap_end)["verdict"], schema.INSUFFICIENT_EVIDENCE)
        self.assertEqual(verdict.decide_looks([], self.reg, cap_end - timedelta(seconds=1))["verdict"], schema.RUNNING)


if __name__ == "__main__":
    unittest.main()

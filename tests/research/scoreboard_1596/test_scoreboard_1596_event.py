"""F-EVT scorer tests: P1_GATE_4W_v1 (G4) and P1_KILL_8W_v1 (WO-CN2-02).

The 3-December replay runs the real producer (compass_event_refresh) over the
committed fixture of tests/data_ping/fixtures/compass_p1_shadow_20261203 and
scores its receipts and ledger rows. 3 December stays a development fixture.
"""
import copy
import json
import random
import sys
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from scripts.data_ping import compass_event_refresh as cer  # noqa: E402
from scripts.research.scoreboard_1596 import event_family as ev  # noqa: E402
from scripts.research.scoreboard_1596 import runner, schema  # noqa: E402
from tests.data_ping import test_compass_event_shadow_p1 as sp1  # noqa: E402
from tests.research.scoreboard_1596 import scoreboard_support as sup  # noqa: E402

H = sup.H
GATE, KILL = "P1_GATE_4W_v1", "P1_KILL_8W_v1"
GATE_WEEKS = ["2026-W50", "2026-W51", "2026-W52", "2026-W53"]
GATE_NOW = "2027-01-04T12:00:00Z"
ATTESTATION = {"replay_fixture_test": "PASS", "main_commit": "a" * 40}


def params(name=GATE):
    return ev.params(sup.registration(name)[0])


# --------------------------------------------------------------------------- 3-December replay
def replay_inputs():
    """Receipts and ledger rows produced by the real producer replaying 3 December."""
    with tempfile.TemporaryDirectory() as tmp:
        repo = sp1.ReplayRepo(tmp)
        results = sp1.replay_3dec(repo)
        for now_iso, shadow in results.items():
            now = sup.utc(now_iso)
            live = "HOT_DOWNSIDE_REASSESSMENT" if now >= sup.utc("2026-12-03T08:23:59Z") else "NORMAL"
            decision = {"evaluated_at_utc": now_iso, "dispatch": False, "reason": "NO_MATERIAL_CHANGE",
                        "cause_codes": [], "heat_state": live}
            market = {"new_price_observation": True, "market_observation_open_utc": shadow.get("bar_open_utc")}
            cer.persist_decision_ledger(repo.root, repo.output_root, decision, market, shadow, now)
        receipts = [sup.record(r, sup.utc(r["evaluated_at_utc"]) + timedelta(minutes=2)) for r in repo.receipts()]
        base = repo.root / repo.output_root / cer.SHADOW_P1_DIR / "decisions"
        ledger = [json.loads(line) for p in sorted(base.rglob("*.jsonl")) for line in p.read_text().splitlines()]
    ledger = [sup.record(row, sup.utc(row["evaluated_at_utc"]) + timedelta(minutes=2)) for row in ledger]
    bars = [sup.bar_record(sup.utc(r["timestamp_utc"]), float(r["btc_close"])) for r in sp1.fixture_rows()]
    commits = {sup.z(sup.utc(item["window_end_utc"]) - H): item["committed_at_utc"]
               for item in sp1.MANIFEST["hourly_pointer_commits_20261203"]}
    return {"receipts": receipts, "ledger": ledger, "bars": bars, "bar_commits": commits,
            "attestation": ATTESTATION}, results


class ThreeDecemberReplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.inputs, cls.results = replay_inputs()
        cls.p = params()

    def assemble(self, inputs=None, now="2026-12-10T00:00:00Z"):
        return ev.assemble(inputs or self.inputs, self.p, sup.utc(now))

    def test_fires_once_at_the_first_evaluation_after_the_0608_bar_commit(self):
        a = self.assemble()
        self.assertEqual(len(a["rows"]), 1, a["rows"])
        [row] = a["rows"]
        self.assertEqual(row["bar_open_utc"], "2026-12-03T05:00:00Z")
        self.assertEqual(row["evaluated_at_utc"], "2026-12-03T06:21:22Z")
        bar_commit = sup.utc(self.inputs["bar_commits"]["2026-12-03T05:00:00Z"])
        self.assertEqual(sup.z(bar_commit), "2026-12-03T06:08:04Z")
        first_after = min(sup.utc(t) for t in self.results if sup.utc(t) > bar_commit)
        self.assertEqual(row["evaluated_at_utc"], sup.z(first_after))
        self.assertEqual(row["delivery_delay_seconds"], 21 * 60 + 22)
        self.assertEqual(a["duplicates"], [])
        self.assertEqual(a["rearm_violations"], [])
        self.assertEqual(ev.bar_commit_violations(a["fired"], self.inputs["bar_commits"]), [])

    def test_the_firing_is_confirmed_and_joint_with_a_long_lead(self):
        [row] = self.assemble()["rows"]
        self.assertAlmostEqual(row["close"], 56836.31)
        self.assertEqual(row["confirmation"], ev.CONFIRMED)
        self.assertTrue(row["joint"])
        self.assertEqual(row["heat_entry_utc"], "2026-12-03T08:23:59Z")
        self.assertAlmostEqual(row["lead_minutes"], (2 * 3600 + 2 * 60 + 37) / 60)
        self.assertFalse(row["short_lead"])

    def test_a_second_receipt_for_the_same_bar_is_a_duplicate_not_a_firing(self):
        inputs = copy.deepcopy(self.inputs)
        [p1] = [r for r in inputs["receipts"] if r["doc"]["cause_code"] == sup.P1_CAUSE]
        dup = copy.deepcopy(p1)
        dup["doc"]["evaluated_at_utc"] = "2026-12-03T07:21:45Z"
        inputs["receipts"].append(dup)
        a = self.assemble(inputs)
        self.assertEqual([r["evaluated_at_utc"] for r in a["rows"]], ["2026-12-03T06:21:22Z"])
        self.assertEqual(len(a["duplicates"]), 1)

    def test_a_firing_without_a_rearm_is_a_violation(self):
        inputs = copy.deepcopy(self.inputs)
        [p1] = [r for r in inputs["receipts"] if r["doc"]["cause_code"] == sup.P1_CAUSE]
        second = copy.deepcopy(p1)
        second["doc"].update(bar_open_utc="2026-12-03T06:00:00Z", bar_close_utc="2026-12-03T07:00:00Z",
                             evaluated_at_utc="2026-12-03T07:21:45Z")
        inputs["receipts"].append(second)
        a = self.assemble(inputs)
        self.assertEqual(a["rearm_violations"], [{"bar_open_utc": "2026-12-03T06:00:00Z",
                                                  "previous_bar_open_utc": "2026-12-03T05:00:00Z"}])

    def test_nothing_committed_after_the_evaluation_is_read(self):
        a = self.assemble(now="2026-12-03T06:23:00Z")  # the receipt reached main at 06:23:22
        self.assertEqual(a["rows"], [])
        self.assertGreater(a["excluded"][schema.EXCLUDED_LATE], 0)
        [row] = self.assemble(now="2026-12-03T06:23:22Z")["rows"]
        self.assertEqual(row["confirmation"], ev.PENDING)

    def test_replay_rows_carry_no_authority(self):
        self.assertEqual(ev.authority_violations(self.inputs["receipts"], self.p["authority_flags"]), 0)
        self.assertEqual(ev.authority_violations(self.inputs["ledger"], self.p["authority_flags"]), 0)


# --------------------------------------------------------------------------- synthetic weeks
class Book:
    """Synthetic committed evidence for whole ISO weeks."""

    def __init__(self, weeks, *, drop=None, attestation=True):
        self.closes = {}
        self.ledger = []
        self.receipts = []
        self.commits = {}
        self.attestation = ATTESTATION if attestation else None
        for week in weeks:
            skip = (drop or {}).get(week, set())
            for k, bar in enumerate(schema.week_bars(week)):
                self.closes[bar] = 100.0
                if k not in skip:
                    self.ledger.append(sup.record(sup.ledger_row(bar), bar + H + timedelta(minutes=10)))

    def fire(self, bar, *, confirmed=True, lead=None, delay=12):
        doc = sup.receipt(bar, delay_minutes=delay)
        self.receipts.append(sup.record(doc, bar + H + timedelta(minutes=delay + 1)))
        self.commits[sup.z(bar)] = sup.z(bar + H + timedelta(minutes=8))
        if confirmed:
            self.closes[bar + 3 * H] = 98.0
        if lead is not None:
            t = sup.utc(doc["evaluated_at_utc"]) + timedelta(minutes=lead)
            for heat, at in (("HOT_DOWNSIDE_REASSESSMENT", t), ("NORMAL", t + timedelta(seconds=1))):
                row = sup.ledger_row(bar, status="BAR_ALREADY_EVALUATED", heat=heat, evaluated=at)
                self.ledger.append(sup.record(row, at + timedelta(minutes=1)))
        return doc

    def fire_week(self, week, specs):
        """specs: (confirmed, lead) per firing, placed 30 h apart from hour 10."""
        bars = schema.week_bars(week)
        for i, (confirmed, lead) in enumerate(specs):
            self.fire(bars[10 + 30 * i], confirmed=confirmed, lead=lead)

    def inputs(self):
        bars = [sup.bar_record(t, c) for t, c in sorted(self.closes.items())]
        return {"receipts": self.receipts, "ledger": self.ledger, "bars": bars, "bar_commits": self.commits,
                "attestation": self.attestation}


def gate(book, now=GATE_NOW):
    reg, _ = sup.registration(GATE)
    return ev.evaluate_p1_gate(reg, book.inputs(), sup.utc(now))


def kill(book, now):
    reg, _ = sup.registration(KILL)
    return ev.evaluate_p1_kill(reg, book.inputs(), sup.utc(now))


def good_book(**kw):
    book = Book(GATE_WEEKS, **kw)
    for week in GATE_WEEKS:
        book.fire_week(week, [(True, 120)])
    return book


class GateTests(unittest.TestCase):
    def test_pass_after_four_valid_weeks(self):
        out = gate(good_book())
        self.assertEqual(out["verdict"], schema.PASS, out["reason"])
        self.assertEqual(out["valid_weeks"], GATE_WEEKS)
        self.assertEqual(out["gates"]["G3"], "PASS")
        self.assertEqual(out["gates"]["G4"]["violations"], 0)
        self.assertEqual([w["bars_evaluated"] for w in out["weeks"]], [168] * 4)

    def test_not_before_the_look(self):
        out = gate(good_book(), now="2027-01-03T23:59:59Z")
        self.assertEqual(out["verdict"], schema.RUNNING)

    def test_g1_needs_152_of_168_bars(self):
        p = params()
        for kept, valid in ((152, True), (151, False)):
            drop = set(range(5, 168, 10)[:168 - kept])
            book = Book(["2026-W50"], drop={"2026-W50": drop})
            cov = ev.week_coverage(book.inputs()["ledger"], "2026-W50", p)
            self.assertEqual((cov["bars_evaluated"], cov["valid"]), (kept, valid))

    def test_g1_max_gap_is_six_bars(self):
        p = params()
        for gap, valid in ((6, True), (7, False)):
            book = Book(["2026-W50"], drop={"2026-W50": set(range(40, 40 + gap))})
            cov = ev.week_coverage(book.inputs()["ledger"], "2026-W50", p)
            self.assertEqual((cov["max_consecutive_unevaluated"], cov["valid"]), (gap, valid))

    def test_an_unknown_shadow_status_invalidates_the_week(self):
        book = good_book()
        bar = schema.week_bars("2026-W51")[50]
        crash = sup.ledger_row(bar, status=None, evaluated=bar + H + timedelta(minutes=20))
        book.ledger.append(sup.record(crash, bar + 2 * H))
        out = gate(book)
        self.assertFalse(out["weeks"][1]["valid"])
        self.assertEqual(out["weeks"][1]["unknown_shadow_status_rows"], 1)
        self.assertEqual(out["verdict"], schema.RUNNING)  # 3 valid weeks; W54 is not complete yet

    def test_an_invalid_week_extends_the_window(self):
        weeks = GATE_WEEKS + ["2027-W01"]
        book = Book(weeks, drop={"2026-W51": set(range(60, 70))})
        out = gate(book, now="2027-01-11T12:00:00Z")
        self.assertEqual(out["valid_weeks"], ["2026-W50", "2026-W52", "2026-W53", "2027-W01"])
        self.assertEqual(out["verdict"], schema.PASS)

    def test_g2_two_unconfirmed_pass_three_fail(self):
        for unconfirmed, verdict in ((2, schema.PASS), (3, schema.FAIL)):
            book = Book(GATE_WEEKS)
            book.fire_week("2026-W50", [(False, None)] * unconfirmed)
            out = gate(book)
            self.assertEqual(out["weeks"][0]["unconfirmed_firings"], unconfirmed)
            self.assertEqual(out["verdict"], verdict, unconfirmed)
        self.assertEqual(out["reason"], "G2_UNCONFIRMED_FIRINGS")

    def test_g2_fail_is_declared_as_soon_as_it_is_certain(self):
        book = Book(GATE_WEEKS)
        book.fire_week("2026-W50", [(False, None)] * 3)
        out = gate(book, now="2026-12-14T12:00:00Z")
        self.assertEqual(out["verdict"], schema.FAIL)

    def test_g3_short_lead_share_boundary(self):
        # 4 of 5 short = 0.80 fails; 11 of 14 short = 0.786 passes.
        book = Book(GATE_WEEKS)
        specs = [(True, 10)] * 4 + [(True, 120)]
        for week, part in zip(GATE_WEEKS, ([specs[0], specs[1]], [specs[2]], [specs[3]], [specs[4]])):
            book.fire_week(week, part)
        out = gate(book)
        self.assertEqual((out["gates"]["G3_joint_firings"], out["gates"]["G3_short_leads"]), (5, 4))
        self.assertEqual((out["verdict"], out["reason"]), (schema.FAIL, "G3_SHORT_LEADS"))
        book = Book(GATE_WEEKS)
        specs = [(True, 10)] * 11 + [(True, 120)] * 3
        for week, part in zip(GATE_WEEKS, (specs[0:4], specs[4:8], specs[8:11], specs[11:14])):
            book.fire_week(week, part)
        out = gate(book)
        self.assertEqual((out["gates"]["G3_joint_firings"], out["gates"]["G3_short_leads"]), (14, 11))
        self.assertEqual(out["verdict"], schema.PASS)

    def test_g3_a_negative_lead_is_short_and_fewer_than_three_joint_is_not_evaluable(self):
        book = Book(GATE_WEEKS)
        book.fire_week("2026-W50", [(True, -90), (True, 5)])
        out = gate(book)
        self.assertEqual(out["gates"]["G3_short_leads"], 2)
        self.assertEqual(out["gates"]["G3"], ev.NOT_EVALUABLE)
        self.assertEqual(out["verdict"], schema.PASS)

    def test_g4_integrity_failures(self):
        cases = {}
        book = good_book()
        bar = schema.week_bars("2026-W52")[3]
        bad = sup.ledger_row(bar, status="BAR_ALREADY_EVALUATED", evaluated=bar + 2 * H,
                             authority={**sup.SHADOW_AUTHORITY, "paid_call": True})
        book.ledger.append(sup.record(bad, bar + 3 * H))
        cases["authority"] = book
        book = good_book()
        book.receipts.append(copy.deepcopy(book.receipts[0]))
        cases["duplicate"] = book
        book = good_book()
        first = book.receipts[0]["doc"]["bar_open_utc"]
        book.commits[first] = "2026-12-31T00:00:00Z"
        cases["bar_committed_late"] = book
        book = good_book()
        del book.commits[book.receipts[1]["doc"]["bar_open_utc"]]
        cases["bar_commit_unknown"] = book
        for label, book in cases.items():
            with self.subTest(label=label):
                out = gate(book)
                self.assertEqual((out["verdict"], out["reason"]), (schema.FAIL, "G4_INTEGRITY"))

    def test_g4_needs_the_replay_attestation_at_the_verdict(self):
        out = gate(good_book(attestation=False))
        self.assertEqual((out["verdict"], out["reason"]), (schema.FAIL, "G4_REPLAY_ATTESTATION_MISSING"))
        out = gate(good_book(attestation=False), now="2026-12-21T12:00:00Z")
        self.assertEqual(out["verdict"], schema.RUNNING)

    def test_a_pending_firing_holds_the_week(self):
        book = good_book()
        book.fire(schema.week_bars("2026-W53")[-2], confirmed=False)
        out = gate(book, now="2027-01-04T00:30:00Z")
        self.assertEqual((out["verdict"], out["reason"]), (schema.RUNNING, "PENDING_FIRING"))

    def test_insufficient_evidence_at_the_calendar_cap(self):
        out = gate(Book([]), now="2027-02-01T12:00:00Z")
        self.assertEqual(out["verdict"], schema.INSUFFICIENT_EVIDENCE)
        self.assertEqual(len(out["weeks"]), 8)


class ConfirmationTests(unittest.TestCase):
    def setUp(self):
        self.p = params()
        self.bar = sup.utc("2026-12-08T10:00:00Z")
        self.firing = {"bar_open_utc": self.bar, "close": 100.0}
        self.closes = {self.bar + k * H: 100.0 for k in range(1, 13)}
        self.now = sup.utc("2026-12-10T00:00:00Z")

    def test_window_is_the_12_bars_after_the_firing_bar(self):
        self.assertEqual(self.p["window_hours"], 12)
        closes = dict(self.closes)
        closes[self.bar + 12 * H] = 98.5  # exactly at the line, last bar of the window
        self.assertEqual(ev.confirmation(self.firing, closes, self.p, self.now), ev.CONFIRMED)
        closes = dict(self.closes)
        closes[self.bar + 13 * H] = 90.0  # outside the window
        self.assertEqual(ev.confirmation(self.firing, closes, self.p, self.now), ev.UNCONFIRMED)
        closes = dict(self.closes)
        closes[self.bar] = 90.0  # the firing bar itself is not in the window
        self.assertEqual(ev.confirmation(self.firing, closes, self.p, self.now), ev.UNCONFIRMED)
        closes = dict(self.closes)
        closes[self.bar + 5 * H] = 98.51
        self.assertEqual(ev.confirmation(self.firing, closes, self.p, self.now), ev.UNCONFIRMED)

    def test_a_missing_hour_is_untestable_and_counts_as_unconfirmed(self):
        closes = dict(self.closes)
        del closes[self.bar + 7 * H]
        status = ev.confirmation(self.firing, closes, self.p, self.now)
        self.assertEqual(status, ev.UNTESTABLE)
        self.assertTrue(ev.counts_unconfirmed(status))
        closes[self.bar + 2 * H] = 97.0  # an observed confirmation still counts
        self.assertEqual(ev.confirmation(self.firing, closes, self.p, self.now), ev.CONFIRMED)

    def test_an_immature_window_is_pending(self):
        now = self.bar + 13 * H - timedelta(seconds=1)
        self.assertEqual(ev.confirmation(self.firing, self.closes, self.p, now), ev.PENDING)
        self.assertEqual(ev.confirmation(self.firing, self.closes, self.p, self.bar + 13 * H), ev.UNCONFIRMED)


class KillTests(unittest.TestCase):
    FULL = ["2026-W49"] + GATE_WEEKS + ["2027-W01", "2027-W02", "2027-W03", "2027-W04"]
    END = "2027-02-01T12:00:00Z"

    def test_clause_a_in_the_partial_week_kills_at_once(self):
        book = Book(self.FULL)
        for t in ("2026-12-03T16:00:00Z", "2026-12-04T22:00:00Z", "2026-12-06T04:00:00Z"):
            book.fire(sup.utc(t), confirmed=False)
        out = kill(book, "2026-12-07T12:00:00Z")
        self.assertEqual((out["verdict"], out["clauses"]["a_weeks"]), (schema.KILLED, ["2026-W49"]))

    def test_clause_a_two_unconfirmed_in_a_week_is_not_a_kill(self):
        book = Book(self.FULL)
        for t in ("2026-12-03T16:00:00Z", "2026-12-04T22:00:00Z"):
            book.fire(sup.utc(t), confirmed=False)
        out = kill(book, "2026-12-07T12:00:00Z")
        self.assertEqual((out["weeks"][0]["unconfirmed_firings"], out["verdict"]), (2, schema.RUNNING))

    def test_firings_before_the_window_start_are_not_counted(self):
        book = Book(self.FULL)
        for t in ("2026-12-02T10:00:00Z", "2026-12-03T14:00:00Z", "2026-12-05T04:00:00Z"):
            book.fire(sup.utc(t), confirmed=False)
        out = kill(book, "2026-12-07T12:00:00Z")
        self.assertEqual(out["weeks"][0]["unconfirmed_firings"], 1)
        self.assertEqual(out["verdict"], schema.RUNNING)

    def test_clause_b_needs_no_minimum_and_is_scored_at_the_end(self):
        book = Book(self.FULL)
        book.fire_week("2026-W51", [(True, 15)])
        self.assertEqual(kill(book, "2027-01-20T00:00:00Z")["verdict"], schema.RUNNING)
        out = kill(book, self.END)
        self.assertEqual((out["clauses"]["joint_firings"], out["clauses"]["b"]), (1, True))
        self.assertEqual((out["verdict"], out["reason"]), (schema.KILLED, "CLAUSE_B_SHORT_LEADS"))

    def test_survival_needs_every_full_week_valid(self):
        book = Book(self.FULL)
        book.fire_week("2026-W51", [(True, 120)])
        self.assertEqual(kill(book, self.END)["verdict"], schema.PASS)
        book = Book(self.FULL, drop={"2027-W02": set(range(100, 110))})
        self.assertEqual(kill(book, self.END)["verdict"], schema.INSUFFICIENT_EVIDENCE)


class EventRunnerTests(unittest.TestCase):
    def run_gate(self, inputs, now=GATE_NOW, lock=sup.LOCK):
        reg, digest = sup.registration(GATE)
        return runner.run(reg, inputs, sup.utc(now), registration_sha256=digest, lock_commit_utc=lock)

    def test_runner_dispatches_and_reruns_byte_identically(self):
        inputs = good_book().inputs()
        first = runner.render(self.run_gate(inputs))
        doc = json.loads(first)
        self.assertEqual((doc["verdict"], doc["registration_id"]), (schema.PASS, GATE))
        self.assertEqual(first, runner.render(self.run_gate(copy.deepcopy(inputs))))
        shuffled = copy.deepcopy(inputs)
        for key in ("receipts", "ledger", "bars"):
            random.Random(key).shuffle(shuffled[key])
        self.assertEqual(first, runner.render(self.run_gate(shuffled)))
        for row in doc["firings"]:
            self.assertEqual(row["provenance"]["source_commit"], sup.COMMIT)
            self.assertEqual(len(row["provenance"]["source_sha256"]), 64)

    def test_kill_registration_runs_through_the_runner(self):
        reg, digest = sup.registration(KILL)
        doc = runner.run(reg, Book([]).inputs(), sup.utc("2026-12-10T00:00:00Z"), registration_sha256=digest,
                         lock_commit_utc=sup.LOCK)
        self.assertEqual((doc["verdict"], doc["reason"]), (schema.RUNNING, "WINDOW_OPEN"))

    def test_a_late_lock_is_an_invalid_registration(self):
        doc = self.run_gate(good_book().inputs(), lock=sup.utc("2026-12-07T00:00:00Z"))
        self.assertEqual((doc["verdict"], doc["errors"]), (schema.INVALID_REGISTRATION, ["LOCKED_TOO_LATE"]))


if __name__ == "__main__":
    unittest.main()

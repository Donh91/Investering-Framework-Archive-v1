"""F-EVT scorer tests: P1_GATE_4W_v1 (G4) and P1_KILL_8W_v1 (WO-CN2-02).

The 3-December replay runs the real producer (compass_event_refresh) over the
committed fixture of tests/data_ping/fixtures/compass_p1_shadow_20261203 and
scores its receipts and ledger rows. 3 December stays a development fixture.
"""
import copy
import itertools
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

    def test_the_producer_ledger_row_that_says_p1_fired_matches_its_receipt(self):
        fired = [r for r in self.inputs["ledger"] if r["doc"]["shadow_p1"].get("p1_fired") is True]
        self.assertEqual([r["doc"]["shadow_p1"]["bar_open_utc"] for r in fired], ["2026-12-03T05:00:00Z"])
        self.assertIn(ev.expected_receipt_id(sup.P1_CAUSE, sup.utc("2026-12-03T05:00:00Z")),
                      fired[0]["doc"]["shadow_p1"]["receipt_ids"])
        a = self.assemble()
        self.assertEqual((a["missing_receipts"], a["receipt_problems"]), ([], []))
        inputs = copy.deepcopy(self.inputs)
        inputs["receipts"] = [r for r in inputs["receipts"] if r["doc"]["cause_code"] != sup.P1_CAUSE]
        a = self.assemble(inputs)
        self.assertEqual(a["rows"], [])
        self.assertEqual([(m["kind"], m["bar_open_utc"]) for m in a["missing_receipts"]],
                         [("P1_RECEIPT_MISSING_FOR_LEDGER_ROW", "2026-12-03T05:00:00Z")])


# --------------------------------------------------------------------------- synthetic weeks
class Book:
    """Synthetic committed evidence for whole ISO weeks."""

    def __init__(self, weeks, *, drop=None, attestation=True):
        self.closes = {}
        self.ledger = []
        self.receipts = []
        self.commits = {}
        self.attestation = ATTESTATION if attestation else None
        self.rows_by_bar = {}
        for week in weeks:
            skip = (drop or {}).get(week, set())
            for k, bar in enumerate(schema.week_bars(week)):
                self.closes[bar] = 100.0
                if k not in skip:
                    record = sup.record(sup.ledger_row(bar), bar + H + timedelta(minutes=10))
                    self.rows_by_bar[bar] = record
                    self.ledger.append(record)

    def fire(self, bar, *, confirmed=True, lead=None, delay=12):
        doc = sup.receipt(bar, delay_minutes=delay)
        self.receipts.append(sup.record(doc, bar + H + timedelta(minutes=delay + 1)))
        if bar in self.rows_by_bar:  # the producer's ledger row of the firing bar says P1 fired
            shadow = self.rows_by_bar[bar]["doc"]["shadow_p1"]
            shadow.update(p1_fired=True, receipt_ids=[doc["receipt_id"]], p1_drawdown_from_prior24h_peak_pct=-6.0)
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

    def test_g4_authority_block_or_flag_missing_is_a_violation(self):
        for label, change in (("block_missing", lambda doc: doc.pop("authority")),
                              ("flag_missing", lambda doc: doc["authority"].pop("paid_call")),
                              ("flag_not_false", lambda doc: doc["authority"].update(paid_call=None))):
            for kind in ("receipt", "ledger"):
                with self.subTest(label=label, kind=kind):
                    book = good_book()
                    target = book.receipts[2] if kind == "receipt" else book.ledger[200]
                    change(target["doc"])
                    out = gate(book)
                    self.assertEqual(out["gates"]["G4"]["authority_violations"], 1)
                    self.assertEqual((out["verdict"], out["reason"]), (schema.FAIL, "G4_INTEGRITY"))

    def test_g4_is_checked_over_invalid_weeks_of_the_window_too(self):
        weeks = GATE_WEEKS + ["2027-W01"]
        book = Book(weeks, drop={"2026-W51": set(range(60, 70))})
        bar = schema.week_bars("2026-W51")[100]
        bad = sup.ledger_row(bar, status="BAR_ALREADY_EVALUATED", evaluated=bar + 2 * H,
                             authority={**sup.SHADOW_AUTHORITY, "compass_dispatch": True})
        book.ledger.append(sup.record(bad, bar + 3 * H))
        out = gate(book, now="2027-01-11T12:00:00Z")
        self.assertNotIn("2026-W51", out["valid_weeks"])
        self.assertEqual((out["verdict"], out["reason"]), (schema.FAIL, "G4_INTEGRITY"))

    def test_g2_counts_only_valid_weeks(self):
        # Three unconfirmed firings in an invalid week do not fail G2 (P1_KILL still counts them).
        weeks = GATE_WEEKS + ["2027-W01"]
        book = Book(weeks, drop={"2026-W51": set(range(60, 70))})
        book.fire_week("2026-W51", [(False, None)] * 3)
        out = gate(book, now="2027-01-11T12:00:00Z")
        self.assertEqual(out["weeks"][1]["unconfirmed_firings"], 3)
        self.assertFalse(out["weeks"][1]["valid"])
        self.assertEqual((out["gates"]["G2_failed_weeks"], out["verdict"]), ([], schema.PASS))

    def test_g4_needs_the_replay_attestation_at_the_verdict(self):
        out = gate(good_book(attestation=False))
        self.assertEqual((out["verdict"], out["reason"]), (schema.FAIL, "G4_REPLAY_ATTESTATION_MISSING"))
        out = gate(good_book(attestation=False), now="2026-12-21T12:00:00Z")
        self.assertEqual(out["verdict"], schema.RUNNING)

    def test_a_pending_firing_holds_the_week(self):
        # The firing bar opens Sunday 22:00Z; its window closes Monday 11:00Z and its cutoff is 17:00Z.
        book = good_book()
        book.fire(schema.week_bars("2026-W53")[-2], confirmed=False)
        out = gate(book, now="2027-01-04T05:59:59Z")
        self.assertEqual((out["verdict"], out["reason"]), (schema.RUNNING, "WEEK_NOT_COMPLETE"))
        out = gate(book, now="2027-01-04T12:00:00Z")
        self.assertEqual((out["verdict"], out["reason"]), (schema.RUNNING, "PENDING_FIRING"))
        out = gate(book, now="2027-01-04T17:00:00Z")
        self.assertEqual(out["verdict"], schema.PASS)

    def test_insufficient_evidence_at_the_calendar_cap(self):
        out = gate(Book([]), now="2027-02-01T12:00:00Z")
        self.assertEqual(out["verdict"], schema.INSUFFICIENT_EVIDENCE)
        self.assertEqual(len(out["weeks"]), 8)


class MissingEvidenceTests(unittest.TestCase):
    """Review of #2453 (MAJOR): the gate never passes on missing evidence."""

    def assert_g4(self, book, kinds, now=GATE_NOW):
        out = gate(book, now)
        self.assertEqual((out["verdict"], out["reason"]), (schema.FAIL, "G4_INTEGRITY"))
        self.assertEqual(sorted(m["kind"] for m in out["gates"]["G4"]["missing_evidence"]), sorted(kinds))
        return out

    def test_reviewer_repro_stripping_provenance_never_flips_fail_to_pass(self):
        book = Book(GATE_WEEKS)
        book.fire_week("2026-W50", [(False, None)] * 3)
        self.assertEqual(gate(book)["verdict"], schema.FAIL)
        for r in book.receipts:
            r.pop("source_sha256")
        out = gate(book)
        self.assertEqual(out["verdict"], schema.FAIL)
        self.assertEqual(out["excluded"][schema.EXCLUDED_PROVENANCE], 3)

    def test_a_p1_receipt_without_provenance_is_a_violation(self):
        book = good_book()
        book.receipts[1].pop("source_sha256")
        # the receipt is excluded, so its ledger row also lacks an admitted receipt
        self.assert_g4(book, ["P1_RECEIPT_PROVENANCE_MISSING", "P1_RECEIPT_MISSING_FOR_LEDGER_ROW"])

    def test_receipts_absent_while_the_ledger_shows_firings(self):
        book = good_book()
        book.receipts = []
        self.assert_g4(book, ["P1_RECEIPT_MISSING_FOR_LEDGER_ROW"] * 4)

    def test_a_ledger_receipt_id_without_its_receipt(self):
        book = good_book()
        bar = schema.week_bars("2026-W52")[40]
        book.rows_by_bar[bar]["doc"]["shadow_p1"]["receipt_ids"] = [sup.receipt_id(bar)]  # p1_fired stays False
        self.assert_g4(book, ["P1_RECEIPT_MISSING_FOR_LEDGER_ROW"])
        book = good_book()
        book.rows_by_bar[bar]["doc"]["shadow_p1"]["p1_fired"] = True
        self.assert_g4(book, ["P1_RECEIPT_MISSING_FOR_LEDGER_ROW"])

    def test_unparseable_p1_receipts_are_violations(self):
        cases = {
            "naive_bar_open": lambda r: r["doc"].update(bar_open_utc=r["doc"]["bar_open_utc"].replace("Z", "")),
            "naive_evaluated": lambda r: r["doc"].update(evaluated_at_utc=r["doc"]["evaluated_at_utc"][:-1]),
            "wrong_kind": lambda r: r["doc"].update(kind="ESCALATION"),
            "no_cause": lambda r: r["doc"].pop("cause_code"),
            "doc_not_object": lambda r: r.update(doc="not-a-receipt"),
        }
        for label, change in cases.items():
            with self.subTest(label=label):
                book = good_book()
                change(book.receipts[0])
                kind = "UNPARSEABLE_RECEIPT" if label in ("no_cause", "doc_not_object") else "UNPARSEABLE_P1_RECEIPT"
                self.assert_g4(book, [kind, "P1_RECEIPT_MISSING_FOR_LEDGER_ROW"])

    def test_reviewer_repro_naive_bar_open_never_passes(self):
        book = Book(GATE_WEEKS)
        book.fire_week("2026-W50", [(False, None)] * 3)
        for r in book.receipts:
            r["doc"]["bar_open_utc"] = r["doc"]["bar_open_utc"].replace("Z", "")
        self.assertEqual(gate(book)["verdict"], schema.FAIL)

    def test_a_receipt_committed_after_its_week_cutoff_is_a_violation_and_still_a_firing(self):
        book = good_book()
        late = book.receipts[0]
        week_end = schema.week_end("2026-W50")
        late["committed_at_utc"] = sup.z(week_end + timedelta(hours=6, seconds=1))
        out = self.assert_g4(book, ["P1_RECEIPT_AFTER_ARRIVAL_CUTOFF"])
        self.assertEqual(out["weeks"][0]["firings"], 1)
        late["committed_at_utc"] = sup.z(week_end + timedelta(hours=6))
        self.assertEqual(gate(book)["verdict"], schema.PASS)

    def test_another_cause_without_provenance_is_not_a_p1_violation(self):
        book = good_book()
        heat = sup.record({**sup.receipt(schema.week_bars("2026-W51")[5]), "cause_code": "SHADOW_HEAT_ENTERED",
                           "receipt_id": "SP1-heat"}, schema.week_bars("2026-W51")[6])
        heat.pop("source_sha256")
        book.receipts.append(heat)
        self.assertEqual(gate(book)["verdict"], schema.PASS)

    def test_a_violation_outside_the_window_weeks_is_out_of_scope_unless_unplaceable(self):
        book = good_book()
        book.receipts.append(sup.record(sup.receipt(sup.utc("2026-11-30T10:00:00Z")), sup.utc("2026-11-30T11:20:00Z")))
        book.receipts[-1].pop("source_sha256")  # W49, before the gate window
        self.assertEqual(gate(book)["verdict"], schema.PASS)
        book.receipts[-1]["source_sha256"] = "f" * 64
        book.receipts[-1]["doc"]["bar_open_utc"] = "garbage"
        self.assertEqual(gate(book)["verdict"], schema.FAIL)

    def test_a_ledger_row_committed_after_its_week_cutoff_is_ignored(self):
        p = params()
        bar = schema.week_bars("2026-W50")[10]
        cutoff = schema.week_end("2026-W50") + timedelta(hours=6)
        rows = [sup.record(sup.ledger_row(bar), cutoff), sup.record(sup.ledger_row(bar + H), cutoff + timedelta(seconds=1))]
        kept, excluded = ev.admit_ledger(rows, p, cutoff + timedelta(days=1))
        self.assertEqual([r["doc"]["shadow_p1"]["bar_open_utc"] for r in kept], [sup.z(bar)])
        self.assertEqual(excluded[schema.EXCLUDED_AFTER_CUTOFF], 1)

    def test_a_shadow_only_ledger_row_counts_for_coverage_and_rearm(self):
        # #2452 producer fix: the row of an UNAVAILABLE market carries market_observation_open_utc null.
        p = params()
        a, b, c = (schema.week_bars("2026-W50")[k] for k in (20, 21, 22))
        shadow_only = sup.record(sup.ledger_row(b, drawdown=-3.0, market=False), b + H + timedelta(minutes=10))
        fired = [{"bar_open_utc": a}, {"bar_open_utc": c}]
        self.assertEqual(ev.rearm_violations(fired, [shadow_only], p), [])
        self.assertEqual(len(ev.rearm_violations(fired, [], p)), 1)
        cov = ev.week_coverage([shadow_only], "2026-W50", p)
        self.assertEqual((cov["bars_evaluated"], cov["ledger_rows"]), (1, 1))


class KillMissingEvidenceTests(unittest.TestCase):
    def test_ledger_firings_without_receipts_count_as_unconfirmed_after_the_cutoff(self):
        book = Book(KillTests.FULL)
        for t in ("2026-12-03T16:00:00Z", "2026-12-04T22:00:00Z", "2026-12-06T04:00:00Z"):
            book.rows_by_bar[sup.utc(t)]["doc"]["shadow_p1"]["p1_fired"] = True
        out = kill(book, "2026-12-07T05:59:59Z")
        self.assertEqual((out["verdict"], out["weeks"][0]["missing_receipt_firings"]), (schema.RUNNING, 0))
        out = kill(book, "2026-12-07T06:00:00Z")
        self.assertEqual(out["weeks"][0]["missing_receipt_firings"], 3)
        self.assertEqual((out["verdict"], out["clauses"]["a_weeks"]), (schema.KILLED, ["2026-W49"]))
        self.assertEqual(len(out["integrity"]["missing_evidence"]), 3)

    def test_kill_window_end_waits_for_the_grace(self):
        book = Book(KillTests.FULL)
        book.fire_week("2026-W51", [(True, 120)])
        self.assertEqual(kill(book, "2027-02-01T05:59:59Z")["verdict"], schema.RUNNING)
        self.assertEqual(kill(book, "2027-02-01T06:00:00Z")["verdict"], schema.PASS)

    def test_a_firing_at_the_last_window_bar_holds_the_end_until_it_resolves(self):
        # Round-2 review N25: the window end never passes over a PENDING firing.
        book = Book(KillTests.FULL)
        last = schema.week_bars("2027-W04")
        book.fire(last[10], confirmed=False)
        book.fire(last[40], confirmed=False)
        book.fire(last[167], confirmed=False)  # Sunday 23:00Z: its window closes Monday 12:00Z, cutoff 18:00Z
        out = kill(book, "2027-02-01T07:00:00Z")
        self.assertEqual((out["verdict"], out["reason"]), (schema.RUNNING, "PENDING_FIRING"))
        self.assertEqual(out["weeks"][-1]["unconfirmed_firings"], 2)
        out = kill(book, "2027-02-01T18:00:00Z")
        self.assertEqual((out["verdict"], out["reason"]), (schema.KILLED, "CLAUSE_A_UNCONFIRMED_FIRINGS"))
        self.assertEqual(out["weeks"][-1]["unconfirmed_firings"], 3)

    def test_several_fired_ledger_rows_for_one_bar_are_one_missing_firing(self):
        # Round-2 review N18: three rows for one bar without a receipt are one unconfirmed firing, not three.
        book = Book(KillTests.FULL)
        book.fire(schema.week_bars("2026-W50")[20], confirmed=True)
        book.receipts.clear()
        row = next(r for r in book.ledger if r["doc"]["shadow_p1"].get("p1_fired"))
        book.ledger.extend(copy.deepcopy(row) for _ in range(2))
        out = kill(book, "2026-12-15T07:00:00Z")
        self.assertEqual((out["verdict"], out["reason"]), (schema.RUNNING, "WINDOW_OPEN"))
        self.assertEqual((out["weeks"][1]["unconfirmed_firings"], out["weeks"][1]["missing_receipt_firings"]), (1, 1))
        self.assertEqual(len(out["integrity"]["missing_evidence"]), 1)


class PointInTimeEvidenceTests(unittest.TestCase):
    def test_a_receipt_and_ledger_row_committed_after_now_are_not_yet_visible(self):
        # Round-2 review N12: evidence not yet on main is skipped, never a false G4 violation.
        book = good_book()
        book.receipts[0]["committed_at_utc"] = "2027-01-05T00:00:00Z"
        next(r for r in book.ledger if r["doc"]["shadow_p1"].get("p1_fired"))["committed_at_utc"] = "2027-01-05T00:00:00Z"
        out = gate(book)
        self.assertEqual((out["verdict"], out["reason"]), (schema.PASS, "G1_G2_G3_G4_HOLD"))
        self.assertEqual(out["gates"]["G4"]["missing_evidence"], [])
        self.assertEqual(out["excluded"][schema.EXCLUDED_LATE], 2)

    def test_a_fired_ledger_row_without_a_bar_is_a_violation(self):
        # Round-2 review N19.
        book = good_book()
        bar = schema.week_bars("2026-W51")[30]
        row = sup.ledger_row(bar, fired=True)
        row["shadow_p1"]["bar_open_utc"] = None
        book.ledger.append(sup.record(row, bar + H + timedelta(minutes=10)))
        out = gate(book)
        self.assertEqual((out["verdict"], out["reason"]), (schema.FAIL, "G4_INTEGRITY"))
        self.assertEqual([m["kind"] for m in out["gates"]["G4"]["missing_evidence"]],
                         ["P1_FIRED_LEDGER_ROW_WITHOUT_BAR"])

    def test_non_object_records_never_crash_the_scorer(self):
        # Round-2 review N11 (receipts) and N49 (ledger rows and bars): handled, never a crash.
        for junk in ("garbage", 7, None, ["list"]):
            with self.subTest(junk=junk):
                book = good_book()
                book.receipts.append(junk)
                out = gate(book)
                self.assertEqual((out["verdict"], out["reason"]), (schema.FAIL, "G4_INTEGRITY"))
                self.assertEqual([m["kind"] for m in out["gates"]["G4"]["missing_evidence"]], ["UNPARSEABLE_RECEIPT"])
                book = good_book()
                inputs = book.inputs()
                inputs["ledger"] = [*inputs["ledger"], junk]
                inputs["bars"] = [*inputs["bars"], junk]
                out = ev.evaluate_p1_gate(sup.registration(GATE)[0], inputs, sup.utc(GATE_NOW))
                self.assertEqual(out["verdict"], schema.PASS)
                self.assertEqual(out["excluded"][schema.EXCLUDED_PROVENANCE], 2)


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

    def test_an_immature_window_is_pending_until_its_close_plus_the_grace(self):
        self.assertEqual(self.p["grace"], timedelta(hours=6))
        cutoff = self.bar + 13 * H + timedelta(hours=6)
        self.assertEqual(ev.confirmation(self.firing, self.closes, self.p, self.bar + 13 * H), ev.PENDING)
        self.assertEqual(ev.confirmation(self.firing, self.closes, self.p, cutoff - timedelta(seconds=1)), ev.PENDING)
        self.assertEqual(ev.confirmation(self.firing, self.closes, self.p, cutoff), ev.UNCONFIRMED)

    def test_commit_lag_is_pending_never_unconfirmed(self):
        # Probe P4: the window matured a minute ago and its last bar has not reached main yet.
        closes = dict(self.closes)
        del closes[self.bar + 12 * H]
        status = ev.confirmation(self.firing, closes, self.p, self.bar + 13 * H + timedelta(minutes=1))
        self.assertEqual(status, ev.PENDING)
        self.assertFalse(ev.counts_unconfirmed(status))

    def test_bars_committed_after_the_cutoff_are_ignored(self):
        cutoff = self.bar + 13 * H + timedelta(hours=6)
        closes = dict(self.closes)
        closes[self.bar + 12 * H] = 98.0  # would confirm
        commits = {t: t + H + timedelta(minutes=10) for t in closes}
        commits[self.bar + 12 * H] = cutoff  # at the cutoff: read
        self.assertEqual(ev.confirmation(self.firing, closes, self.p, self.now, commits), ev.CONFIRMED)
        commits[self.bar + 12 * H] = cutoff + timedelta(seconds=1)  # backfilled later: ignored
        self.assertEqual(ev.confirmation(self.firing, closes, self.p, self.now, commits), ev.UNTESTABLE)
        # An early confirmation is final at once, before the cutoff.
        early = {**commits, self.bar + 12 * H: self.bar + 13 * H + timedelta(minutes=10)}
        self.assertEqual(ev.confirmation(self.firing, closes, self.p, self.bar + 13 * H + timedelta(minutes=11), early),
                         ev.CONFIRMED)

    def test_the_earliest_committed_record_of_a_bar_holds_it(self):
        t = self.bar + 3 * H
        first = sup.record({"bar_open_utc": sup.z(t), "close": 100.0}, t + H + timedelta(minutes=8))
        later = sup.record({"bar_open_utc": sup.z(t), "close": 90.0}, t + 2 * H)
        for order in ((first, later), (later, first)):
            closes, commits = ev.bar_closes(list(order))
            self.assertEqual((closes[t], commits[t]), (100.0, t + H + timedelta(minutes=8)))
        # A record without an observed close holds nothing: a valid backfill fills the bar (round-2 review).
        for close in (None, 0.0, -1.0, "100", True):
            with self.subTest(close=close):
                bad = sup.record({"bar_open_utc": sup.z(t), "close": close}, t + H)
                closes, commits = ev.bar_closes([later, bad])
                self.assertEqual((closes[t], commits[t]), (90.0, t + 2 * H))
                self.assertEqual(ev.bar_closes([bad]), ({}, {}))

    def test_a_backfill_after_a_null_record_counts_only_within_the_cutoff(self):
        t = self.bar + 3 * H
        cutoff = self.bar + 13 * H + timedelta(hours=6)
        records = [sup.record({"bar_open_utc": sup.z(s), "close": c}, s + H + timedelta(minutes=8))
                   for s, c in self.closes.items() if s != t]
        null = sup.record({"bar_open_utc": sup.z(t), "close": None}, t + H + timedelta(minutes=8))
        for at, expected in ((cutoff, ev.CONFIRMED), (cutoff + timedelta(seconds=1), ev.UNTESTABLE)):
            with self.subTest(backfill_at=sup.z(at)):
                fill = sup.record({"bar_open_utc": sup.z(t), "close": 97.0}, at)
                closes, commits = ev.bar_closes([*records, null, fill])
                self.assertEqual(ev.confirmation(self.firing, closes, self.p, cutoff + H, commits), expected)

    def test_pairing_uses_the_earliest_heat_entry_within_24_hours(self):
        firing = {"evaluated_at_utc": self.bar + H}
        entries = [self.bar + H + timedelta(minutes=120), self.bar + H - timedelta(minutes=60),
                   self.bar + H + timedelta(hours=25)]
        out = ev.pair(firing, entries, self.p)
        self.assertEqual((out["lead_minutes"], out["short_lead"]), (-60.0, True))
        self.assertEqual(out["heat_entry_utc"], sup.z(self.bar - timedelta(minutes=0)))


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


class SweepEventTests(unittest.TestCase):
    """Round-6 exhaustive mutation sweep: tests for the F-EVT mutants no earlier test killed."""

    def test_the_published_vocabulary(self):
        self.assertEqual((ev.CONFIRMED, ev.UNCONFIRMED, ev.UNTESTABLE, ev.PENDING, ev.MISSING_RECEIPT, ev.NOT_EVALUABLE),
                         ("CONFIRMED", "UNCONFIRMED", "UNTESTABLE", "PENDING", "MISSING_RECEIPT", "NOT_EVALUABLE"))

    def test_every_known_shadow_status_keeps_a_week_valid(self):
        p = params()
        book = Book(["2026-W50"])
        for k, status in enumerate(("BAR_ALREADY_EVALUATED", "HOURLY_SOURCE_STALE", "HOURLY_TAPE_INCOMPLETE")):
            bar = schema.week_bars("2026-W50")[30 + k]
            book.ledger.append(sup.record(sup.ledger_row(bar, status=status, evaluated=bar + H + timedelta(minutes=30)),
                                          bar + 2 * H))
        cov = ev.week_coverage(book.inputs()["ledger"], "2026-W50", p)
        self.assertEqual((cov["unknown_shadow_status_rows"], cov["valid"]), (0, True))

    def test_only_rows_anchored_inside_the_week_count_for_its_status(self):
        p = params()
        start, end = schema.week_start("2026-W50"), schema.week_end("2026-W50")
        for anchor, unknown in ((start - H, 0), (start, 1), (end - H, 1), (end, 0)):
            with self.subTest(anchor=sup.z(anchor)):
                book = Book(["2026-W50"])
                book.ledger.append(sup.record(sup.ledger_row(anchor, status=None), anchor + 2 * H))
                cov = ev.week_coverage(book.inputs()["ledger"], "2026-W50", p)
                self.assertEqual((cov["unknown_shadow_status_rows"], cov["valid"]), (unknown, unknown == 0))

    def test_pairing_is_within_24_hours_inclusive_and_a_30_minute_lead_is_not_short(self):
        p = params()
        t = sup.utc("2026-12-08T11:12:00Z")
        firing = {"evaluated_at_utc": t}
        for offset, joint in ((timedelta(hours=24), True), (-timedelta(hours=24), True),
                              (timedelta(hours=24, minutes=1), False), (-timedelta(hours=24, minutes=1), False)):
            with self.subTest(offset=str(offset)):
                self.assertEqual(ev.pair(firing, [t + offset], p)["joint"], joint)
        self.assertFalse(ev.pair(firing, [t + timedelta(minutes=30)], p)["short_lead"])
        self.assertTrue(ev.pair(firing, [t + timedelta(minutes=29, seconds=59)], p)["short_lead"])

    def test_a_rearm_needs_an_evaluated_usable_above_the_line_bar_in_between(self):
        p = params()
        a, b, c = (schema.week_bars("2026-W50")[k] for k in (20, 22, 24))
        fired = [{"bar_open_utc": a}, {"bar_open_utc": c}]
        self.assertEqual(ev.rearm_violations(fired, [sup.record(sup.ledger_row(b), b + 2 * H)], p), [])
        cases = {"drawdown_below_the_line": lambda s: s.update(p1_drawdown_from_prior24h_peak_pct=-6.0),
                 "drawdown_at_the_line": lambda s: s.update(p1_drawdown_from_prior24h_peak_pct=-5.0),
                 "drawdown_missing": lambda s: s.update(p1_drawdown_from_prior24h_peak_pct=None),
                 "status_not_evaluated": lambda s: s.update(status="BAR_ALREADY_EVALUATED"),
                 "p1_not_usable": lambda s: s.update(p1_status="STALE"),
                 "bar_unknown": lambda s: s.update(bar_open_utc=None)}
        for label, change in cases.items():
            with self.subTest(label=label):
                row = sup.ledger_row(b)
                change(row["shadow_p1"])
                self.assertEqual(len(ev.rearm_violations(fired, [sup.record(row, b + 2 * H)], p)), 1)
        for edge in (a, c):  # strictly between: a re-arm bar at either firing bar does not count
            with self.subTest(edge=sup.z(edge)):
                self.assertEqual(len(ev.rearm_violations(fired, [sup.record(sup.ledger_row(edge), edge + 2 * H)], p)), 1)

    def test_the_ledger_cutoff_week_comes_from_the_shadow_bar_then_the_market_bar(self):
        p = params()
        bar = schema.week_bars("2026-W50")[-1]  # Sunday 23:00Z, evaluated Monday 00:05Z of W51
        late = schema.week_end("2026-W50") + timedelta(hours=6, seconds=1)
        kept, excluded = ev.admit_ledger([sup.record(sup.ledger_row(bar), late)], p, late + timedelta(days=1))
        self.assertEqual((kept, excluded[schema.EXCLUDED_AFTER_CUTOFF]), ([], 1))
        row = sup.ledger_row(bar)
        row["shadow_p1"]["bar_open_utc"] = None  # no shadow bar: the market bar's week decides
        kept, excluded = ev.admit_ledger([sup.record(row, late)], p, late + timedelta(days=1))
        self.assertEqual((kept, excluded[schema.EXCLUDED_AFTER_CUTOFF]), ([], 1))

    def test_malformed_ledger_and_receipt_fields_never_crash(self):
        bar = schema.week_bars("2026-W51")[60]
        cases = {
            "ledger_doc_not_object": lambda b: b.ledger.append(sup.record({}, bar + 2 * H) | {"doc": "garbage"}),
            "ledger_without_evaluated_at": lambda b: b.rows_by_bar[bar]["doc"].pop("evaluated_at_utc"),
            "receipt_ids_none": lambda b: b.rows_by_bar[bar]["doc"]["shadow_p1"].update(receipt_ids=None),
            "receipt_ids_a_string": lambda b: b.rows_by_bar[bar]["doc"]["shadow_p1"].update(
                receipt_ids=sup.receipt_id(bar)),
        }
        for label, change in cases.items():
            with self.subTest(label=label):
                book = good_book()
                change(book)
                out = gate(book)
                self.assertEqual((out["verdict"], out["reason"]), (schema.PASS, "G1_G2_G3_G4_HOLD"))
        book = good_book()
        book.rows_by_bar[bar]["doc"].pop("shadow_p1")  # a crashed shadow: the row is an unknown status
        out = gate(book)
        self.assertEqual((out["weeks"][1]["unknown_shadow_status_rows"], out["weeks"][1]["valid"]), (1, False))

    def test_a_receipt_without_a_close_or_bar_close_is_untestable_never_a_crash(self):
        for label, change in (("observation_missing", lambda d: d.pop("triggering_observation")),
                              ("observation_not_object", lambda d: d.update(triggering_observation="x")),
                              ("close_missing", lambda d: d["triggering_observation"].pop("close"))):
            with self.subTest(label=label):
                book = good_book()
                change(book.receipts[0]["doc"])
                out = gate(book)
                self.assertEqual(out["firings"][0]["confirmation"], ev.UNTESTABLE)
                self.assertEqual((out["weeks"][0]["unconfirmed_firings"], out["weeks"][0]["untestable_firings"],
                                  out["weeks"][1]["untestable_firings"], out["verdict"]), (1, 1, 0, schema.PASS))
        book = good_book()
        book.receipts[0]["doc"].pop("bar_close_utc")
        out = gate(book)
        self.assertEqual((out["firings"][0]["delivery_delay_seconds"], out["verdict"]), (None, schema.PASS))

    def test_integrity_counts_only_the_window_weeks_and_a_shadow_only_row(self):
        book = good_book()
        for k in (10, 40):  # two W49 firings with no re-arm, a paid-call flag, no bar commit and a duplicate
            bar = schema.week_bars("2026-W49")[k]
            doc = sup.receipt(bar, authority={**sup.SHADOW_AUTHORITY, "paid_call": True})
            book.receipts.extend([sup.record(doc, bar + H + timedelta(minutes=13))] * 2)
        out = gate(book)
        self.assertEqual((out["verdict"], out["gates"]["G4"]["violations"]), (schema.PASS, 0))
        book = good_book()
        second = schema.week_bars("2026-W51")[11]  # the bar after W51's firing: no re-arm bar in between
        book.fire(second)
        out = gate(book)
        self.assertEqual((out["gates"]["G4"]["rearm_violations"], out["reason"]), (1, "G4_INTEGRITY"))
        book = good_book()
        bar = schema.week_bars("2026-W52")[3]
        row = sup.ledger_row(bar, status="BAR_ALREADY_EVALUATED", market=False,
                             authority={**sup.SHADOW_AUTHORITY, "paid_call": True})
        book.ledger.append(sup.record(row, bar + 3 * H))
        out = gate(book)
        self.assertEqual((out["gates"]["G4"]["authority_violations"], out["reason"]), (1, "G4_INTEGRITY"))

    def test_a_bar_committed_exactly_at_the_evaluation_is_not_late(self):
        book = good_book()
        first = book.receipts[0]["doc"]
        book.commits[first["bar_open_utc"]] = first["evaluated_at_utc"]
        self.assertEqual(gate(book)["verdict"], schema.PASS)

    def test_the_violation_total_adds_every_kind(self):
        def missing(book):
            other = schema.week_bars("2026-W52")[40]
            book.rows_by_bar[other]["doc"]["shadow_p1"]["receipt_ids"] = [sup.receipt_id(other)]

        others = {"missing_evidence": missing,
                  "duplicate": lambda book: book.receipts.append(copy.deepcopy(book.receipts[0])),
                  "rearm": lambda book: book.fire(schema.week_bars("2026-W51")[11]),
                  "late_bar": lambda book: book.commits.update({book.receipts[1]["doc"]["bar_open_utc"]: GATE_NOW})}
        for label, add in others.items():
            with self.subTest(other=label):
                book = good_book()
                bar = schema.week_bars("2026-W52")[3]
                bad = sup.ledger_row(bar, status="BAR_ALREADY_EVALUATED", evaluated=bar + 2 * H,
                                     authority={**sup.SHADOW_AUTHORITY, "paid_call": True})
                book.ledger.append(sup.record(bad, bar + 3 * H))
                add(book)
                out = gate(book)
                self.assertEqual((out["gates"]["G4"]["violations"], out["reason"]), (2, "G4_INTEGRITY"))

    def test_the_gate_stops_at_the_required_valid_weeks(self):
        book = Book(GATE_WEEKS + ["2027-W01"])
        for week in GATE_WEEKS:
            book.fire_week(week, [(True, 120)])
        book.fire_week("2027-W01", [(False, None)] * 3)  # after the 4th valid week: never considered
        out = gate(book, now="2027-01-11T12:00:00Z")
        self.assertEqual((out["verdict"], out["valid_weeks"], len(out["weeks"])), (schema.PASS, GATE_WEEKS, 4))

    def test_a_week_completes_exactly_at_its_end_plus_the_grace(self):
        self.assertEqual(gate(good_book(), now="2027-01-04T06:00:00Z")["verdict"], schema.PASS)
        out = gate(good_book(), now="2027-01-04T05:59:59Z")
        self.assertEqual((out["verdict"], out["reason"]), (schema.RUNNING, "WEEK_NOT_COMPLETE"))

    def test_a_gap_at_the_start_of_the_week_counts_from_its_first_bar(self):
        p = params()
        for gap, valid in ((6, True), (7, False)):
            book = Book(["2026-W50"], drop={"2026-W50": set(range(gap))})
            cov = ev.week_coverage(book.inputs()["ledger"], "2026-W50", p)
            self.assertEqual((cov["max_consecutive_unevaluated"], cov["valid"]), (gap, valid))

    def test_g3_is_evaluated_at_exactly_three_joint_firings(self):
        book = Book(GATE_WEEKS)
        book.fire_week("2026-W50", [(True, 10)] * 3)
        out = gate(book)
        self.assertEqual((out["gates"]["G3_joint_firings"], out["gates"]["G3"]), (3, "FAIL"))
        self.assertEqual((out["verdict"], out["reason"]), (schema.FAIL, "G3_SHORT_LEADS"))

    def test_g3_counts_joint_firings_of_valid_weeks_only(self):
        weeks = GATE_WEEKS + ["2027-W01"]
        book = Book(weeks, drop={"2026-W51": set(range(60, 70))})
        book.fire_week("2026-W51", [(True, 10)] * 3)  # three short joint firings in the invalid week
        out = gate(book, now="2027-01-11T12:00:00Z")
        self.assertEqual((out["gates"]["G3_joint_firings"], out["gates"]["G3_short_leads"]), (0, 0))
        self.assertEqual((out["gates"]["G3"], out["verdict"]), (ev.NOT_EVALUABLE, schema.PASS))

    def test_firings_are_ordered_by_bar_and_the_earliest_receipt_of_a_bar_is_kept(self):
        book = good_book()
        a, b = schema.week_bars("2026-W51")[20], schema.week_bars("2026-W51")[23]
        late = sup.receipt(a, delay_minutes=300)  # bar a evaluated after bar b
        book.receipts.append(sup.record(late, a + 6 * H))
        book.commits[sup.z(a)] = sup.z(a + H + timedelta(minutes=8))
        book.fire(b)
        out = gate(book)
        bars = [f["bar_open_utc"] for f in out["firings"]]
        self.assertEqual(bars, sorted(bars))
        self.assertEqual(out["gates"]["G4"]["rearm_violations"], 0)
        bar = schema.week_bars("2026-W52")[10]
        first = {**sup.receipt(bar, delay_minutes=12), "_seq": "2"}  # earlier, but larger canonical bytes
        second = {**sup.receipt(bar, delay_minutes=20), "_seq": "1"}
        p = params()
        for order in ((first, second), (second, first)):
            kept, dups = ev.firings([sup.record(d, bar + 2 * H) for d in order], p)
            self.assertEqual(([k["evaluated_at_utc"] for k in kept], len(dups)), ([sup.utc(first["evaluated_at_utc"])], 1))
        twin = {**first, "_seq": "0"}  # same bar and evaluation: the canonically smaller receipt is kept
        for order in ((first, twin), (twin, first)):
            kept, dups = ev.firings([sup.record(d, bar + 2 * H) for d in order], p)
            self.assertEqual((kept[0]["record"]["doc"]["_seq"], len(dups)), ("0", 1))

    def test_a_ledger_row_fired_without_a_bar_is_placed_by_its_evaluation_week(self):
        for evaluated, verdict in (("2026-11-30T05:00:00Z", schema.PASS), (None, schema.FAIL)):
            with self.subTest(evaluated=evaluated):
                book = good_book()
                bar = schema.week_bars("2026-W51")[30]
                row = sup.ledger_row(bar, fired=True)
                row["shadow_p1"]["bar_open_utc"] = None
                row["evaluated_at_utc"] = evaluated  # the market bar keeps the row admitted in W51
                book.ledger.append(sup.record(row, bar + H + timedelta(minutes=10)))
                self.assertEqual(gate(book)["verdict"], verdict)

    def test_bar_closes_hold_the_earliest_committed_positive_close(self):
        t = sup.utc("2026-12-08T13:00:00Z")
        first = sup.record({"bar_open_utc": sup.z(t), "close": 95.0}, t + H + timedelta(minutes=8))
        later = sup.record({"bar_open_utc": sup.z(t), "close": 100.0}, t + 2 * H)  # smaller canonical bytes
        for order in ((first, later), (later, first)):
            self.assertEqual(ev.bar_closes(list(order))[0], {t: 95.0})
        self.assertEqual(ev.bar_closes([sup.record({"bar_open_utc": sup.z(t), "close": 0.5}, t + H)])[0], {t: 0.5})

    def test_the_first_window_bar_confirms_and_heat_entries_follow_the_previous_row(self):
        p = params()
        bar = sup.utc("2026-12-08T10:00:00Z")
        closes = {bar + k * H: 100.0 for k in range(1, 13)}
        closes[bar + H] = 98.0
        self.assertEqual(ev.confirmation({"bar_open_utc": bar, "close": 100.0}, closes, p, bar + 2 * H), ev.CONFIRMED)
        heats = ["NORMAL", "HOT_DOWNSIDE_REASSESSMENT", "NORMAL", "HOT_DOWNSIDE_REASSESSMENT"]
        rows = [sup.record(sup.ledger_row(bar + k * H, heat=h), bar + (k + 2) * H) for k, h in enumerate(heats)]
        self.assertEqual(ev.live_heat_entries(rows), [bar + H + timedelta(minutes=5) + k * H for k in (1, 3)])

    def test_excluded_counts_add_the_three_record_kinds(self):
        book = good_book()
        bar = schema.week_bars("2026-W50")[10]
        cutoff = schema.week_end("2026-W50") + timedelta(hours=6)
        book.ledger.append(sup.record(sup.ledger_row(bar, status="BAR_ALREADY_EVALUATED"), cutoff + timedelta(seconds=1)))
        out = gate(book)
        self.assertEqual(out["excluded"], {schema.EXCLUDED_LATE: 0, schema.EXCLUDED_PROVENANCE: 0,
                                           schema.EXCLUDED_AFTER_CUTOFF: 1})

    def test_the_gate_reads_the_earliest_time_of_its_first_look(self):
        reg, _ = sup.registration(GATE)
        first = {"look": "G4_VERDICT", "valid_weeks": 4, "final": True}
        later = {**first, "look": "LATER", "earliest_utc": "2027-06-01T00:00:00Z"}
        cases = {"no_earliest": ([first], (schema.PASS, "G1_G2_G3_G4_HOLD")),
                 "earliest_at_now": ([{**first, "earliest_utc": GATE_NOW}], (schema.PASS, "G1_G2_G3_G4_HOLD")),
                 "earliest_later": ([later], (schema.RUNNING, "LOOK_NOT_REACHED")),
                 "only_the_first_look": ([first, later], (schema.PASS, "G1_G2_G3_G4_HOLD"))}
        for label, (looks, want) in cases.items():
            with self.subTest(label=label):
                out = ev.evaluate_p1_gate({**copy.deepcopy(reg), "looks": looks}, good_book().inputs(), sup.utc(GATE_NOW))
                self.assertEqual((out["verdict"], out["reason"]), want)

    def test_an_event_registration_with_an_unknown_metric_is_invalid(self):
        reg = copy.deepcopy(sup.registration(GATE)[0])
        reg["metric"] = {**reg["metric"], "name": "EVENT_OTHER"}
        reg["prereg_sha256"] = schema.prereg_digest(reg)
        doc = runner.run(reg, good_book().inputs(), sup.utc(GATE_NOW), registration_sha256="0" * 64,
                         lock_commit_utc=sup.LOCK)
        self.assertEqual((doc["verdict"], doc["errors"], doc["registration_id"]),
                         (schema.INVALID_REGISTRATION, ["UNKNOWN_EVENT_METRIC"], GATE))

    def test_gate_reasons(self):
        out = gate(Book([]), now="2027-02-01T12:00:00Z")
        self.assertEqual((out["verdict"], out["reason"]),
                         (schema.INSUFFICIENT_EVIDENCE, "FEWER_THAN_REQUIRED_VALID_WEEKS_IN_CAP"))


class SweepKillTests(unittest.TestCase):
    """Round-6 exhaustive mutation sweep: P1_KILL_8W_v1."""

    FULL, END = KillTests.FULL, KillTests.END

    def test_the_window_is_start_inclusive_and_end_exclusive(self):
        start = sup.utc("2026-12-03T15:00:00Z")
        for via in ("receipt", "ledger"):
            with self.subTest(via=via):
                book = Book(self.FULL)
                for t in (start, start + 7 * H, start + 30 * H):
                    if via == "receipt":
                        book.fire(t, confirmed=False)
                    else:
                        book.rows_by_bar[t]["doc"]["shadow_p1"]["p1_fired"] = True
                out = kill(book, "2026-12-07T12:00:00Z")
                self.assertEqual((out["verdict"], out["clauses"]["a_weeks"]), (schema.KILLED, ["2026-W49"]))
        book = Book(self.FULL)
        book.fire_week("2026-W51", [(True, 120)])
        book.fire(sup.utc("2027-02-01T00:00:00Z"), lead=10)  # at the window end: not in the window
        out = kill(book, self.END)
        self.assertEqual((out["clauses"]["joint_firings"], out["verdict"]), (1, schema.PASS))
        book = Book(self.FULL)
        end_bar = sup.utc("2027-02-01T00:00:00Z")  # a fired ledger row without its receipt at the window end
        book.ledger.append(sup.record(sup.ledger_row(end_bar, fired=True), end_bar + H + timedelta(minutes=10)))
        out = kill(book, "2027-02-09T00:00:00Z")
        self.assertEqual((out["verdict"], [f["bar_open_utc"] for f in out["firings"]]), (schema.PASS, []))

    def test_clause_b_share_counts_joint_firings_only(self):
        cases = {"one_short_one_not_joint": ([(True, 15), (True, None)], schema.KILLED),
                 "two_short_of_four": ([(True, 10), (True, 10), (True, 120), (True, 120)], schema.PASS),
                 "four_short_of_five": ([(True, 10)] * 4 + [(True, 120)], schema.KILLED)}
        for label, (specs, verdict) in cases.items():
            with self.subTest(label=label):
                book = Book(self.FULL)
                book.fire_week("2026-W51", specs[:3])
                book.fire_week("2027-W02", specs[3:])
                self.assertEqual(kill(book, self.END)["verdict"], verdict)

    def test_kill_reasons_and_week_flags(self):
        book = Book(self.FULL)
        book.fire_week("2026-W51", [(True, 120)])
        out = kill(book, self.END)
        self.assertEqual((out["verdict"], out["reason"]), (schema.PASS, "NEITHER_CLAUSE_ALL_FULL_WEEKS_VALID"))
        self.assertEqual(out["weeks"][0], {**out["weeks"][0], "week": "2026-W49", "partial": True, "complete": True})
        self.assertNotIn("valid", out["weeks"][0])
        out = kill(Book(self.FULL, drop={"2027-W02": set(range(100, 110))}), self.END)
        self.assertEqual(out["reason"], "NEITHER_CLAUSE_SOME_FULL_WEEK_INVALID")
        out = kill(book, "2026-12-14T06:00:00Z")
        self.assertEqual([w["complete"] for w in out["weeks"][:3]], [True, True, False])
        out = kill(book, "2026-12-14T05:59:59Z")
        self.assertEqual([w["complete"] for w in out["weeks"][:3]], [True, False, False])
        self.assertEqual(kill(book, "2027-01-31T23:00:00Z")["reason"], "WINDOW_OPEN")
        book.fire(schema.week_bars("2027-W04")[167], confirmed=False)
        self.assertEqual(kill(book, "2027-02-01T06:00:00Z")["reason"], "PENDING_FIRING")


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


class Round7EventTests(unittest.TestCase):
    """Round-7 union mutation sweep: ledger order, first-record handling, week validity, G4 and the KILL window."""

    KILL_NOW = "2027-02-10T00:00:00Z"

    def gate_summary(self, book, now=GATE_NOW):
        doc = gate(book, now)
        return (doc["verdict"], doc["reason"], doc["gates"]["G3"], doc["gates"]["G3_short_leads"],
                doc["valid_weeks"], doc["gates"]["G4"]["violations"])

    def kill_summary(self, book, now):
        doc = kill(book, now)
        return (doc["verdict"], doc["reason"], doc["clauses"]["a_weeks"],
                [w["unconfirmed_firings"] for w in doc["weeks"]][:2])

    def plain_good(self):
        book = Book(GATE_WEEKS)
        for week in GATE_WEEKS:
            book.fire_week(week, [(True, None)])
        return book

    # ---- ledger order and heat entries
    def heat_book(self, weeks):
        """Three W51 firings, each followed by a live HOT run (+10, +70, +130 min) then NORMAL: every lead is 10."""
        book = Book(weeks)
        bars = schema.week_bars("2026-W51")
        for k in (10, 40, 70):
            doc = book.fire(bars[k])
            t = sup.utc(doc["evaluated_at_utc"])
            for minutes, heat in ((10, ev.LIVE_HOT), (70, ev.LIVE_HOT), (130, ev.LIVE_HOT), (190, "NORMAL")):
                at = t + timedelta(minutes=minutes)
                row = sup.ledger_row(bars[k], status="BAR_ALREADY_EVALUATED", heat=heat, evaluated=at)
                book.ledger.append(sup.record(row, at + timedelta(minutes=1)))
        for week in ("2026-W52", "2026-W53"):
            book.fire_week(week, [(True, None)])
        return book

    def test_the_heat_entry_is_the_earliest_hot_row_whatever_the_ledger_order(self):
        for name, now, weeks, want in ((GATE, GATE_NOW, GATE_WEEKS, (schema.FAIL, "G3_SHORT_LEADS")),
                                       (KILL, KillTests.END, KillTests.FULL, ("KILLED", "CLAUSE_B_SHORT_LEADS"))):
            reg, digest = sup.registration(name)
            inputs = self.heat_book(weeks).inputs()
            for order in ("as_built", "reversed", "shuffled"):
                with self.subTest(registration=name, ledger=order):
                    inp = copy.deepcopy(inputs)
                    if order == "reversed":
                        inp["ledger"].reverse()
                    elif order == "shuffled":
                        random.Random(7).shuffle(inp["ledger"])
                    doc = runner.run(reg, inp, sup.utc(now), registration_sha256=digest, lock_commit_utc=sup.LOCK)
                    self.assertEqual((doc["verdict"], doc["reason"]), want)
                    self.assertEqual([f["lead_minutes"] for f in doc["firings"] if f.get("joint")][:3], [10.0] * 3)

    def test_a_null_market_producer_row_orders_by_its_evaluation_time(self):
        # Each firing's first HOT row (lead 10 min) is a producer row with no market observation.
        book = self.plain_good()
        for week in GATE_WEEKS:
            bar = schema.week_bars(week)[10]
            receipt = next(r for r in book.receipts if r["doc"]["bar_open_utc"] == sup.z(bar))
            t = sup.utc(receipt["doc"]["evaluated_at_utc"])
            for minutes, heat, market_bar in ((10, ev.LIVE_HOT, None), (70, ev.LIVE_HOT, bar + H),
                                              (130, "NORMAL", bar + 2 * H)):
                at = t + timedelta(minutes=minutes)
                row = sup.ledger_row(market_bar or bar, heat=heat, evaluated=at, market=market_bar is not None,
                                     status="EVALUATED" if market_bar is None else "BAR_ALREADY_EVALUATED")
                book.ledger.append(sup.record(row, at + timedelta(minutes=1)))
        book.rows_by_bar[schema.week_bars("2026-W53")[-1]]["doc"]["heat_state"] = ev.LIVE_HOT
        self.assertEqual(self.gate_summary(book), (schema.FAIL, "G3_SHORT_LEADS", "FAIL", 4, GATE_WEEKS, 0))

    def test_a_hot_run_that_began_over_a_day_earlier_is_no_heat_entry(self):
        book = self.plain_good()
        for week in GATE_WEEKS:
            bar = schema.week_bars(week)[10]
            for h in range(-30, 3):
                row = book.rows_by_bar.get(bar + h * H)
                if row is not None:
                    row["doc"]["heat_state"] = ev.LIVE_HOT
        out = self.gate_summary(book)
        self.assertEqual(out, (schema.PASS, "G1_G2_G3_G4_HOLD", "NOT_EVALUABLE", 0, GATE_WEEKS, 0))
        self.assertEqual(gate(book)["gates"]["G3_joint_firings"], 0)

    def twin_book(self, markets, reverse):
        """Each firing sits in a HOT run that began 30 h earlier (no entry); 10 min after its receipt two producer
        rows share one evaluation time: NORMAL then HOT would be an entry with a 10-minute (short) lead."""
        book = self.plain_good()
        for week in GATE_WEEKS:
            bar = schema.week_bars(week)[10]
            for h in range(-30, 3):
                row = book.rows_by_bar.get(bar + h * H)
                if row is not None:
                    row["doc"]["heat_state"] = ev.LIVE_HOT
            receipt = next(r for r in book.receipts if r["doc"]["bar_open_utc"] == sup.z(bar))
            at = sup.utc(receipt["doc"]["evaluated_at_utc"]) + timedelta(minutes=10)
            twins = []
            for heat, market in zip(("NORMAL", ev.LIVE_HOT), markets):
                row = sup.ledger_row(bar, status="BAR_ALREADY_EVALUATED", heat=heat, evaluated=at)
                row["market_observation_open_utc"] = sup.z(bar + market * H)
                twins.append(sup.record(row, at + timedelta(minutes=1)))
            book.ledger.extend(reversed(twins) if reverse else twins)
        return book

    def test_same_instant_ledger_rows_order_by_market_bar_then_bytes_whatever_the_input_order(self):
        # Same market bar: the canonical bytes decide (HOT sorts before NORMAL), so no entry and the gate holds.
        # NORMAL on an earlier market bar than HOT: the market bar decides, so the HOT row is an entry (short lead).
        for label, markets, want in (("same_market_bar", (1, 1), (schema.PASS, "G1_G2_G3_G4_HOLD", 0)),
                                     ("normal_on_the_earlier_market_bar", (1, 2), (schema.FAIL, "G3_SHORT_LEADS", 4))):
            for reverse in (False, True):
                with self.subTest(case=label, reversed_input=reverse):
                    doc = gate(self.twin_book(markets, reverse))
                    self.assertEqual((doc["verdict"], doc["reason"], doc["gates"]["G3_short_leads"]), want)

    def test_an_absent_market_bar_sorts_like_a_null_one(self):
        # Twins at one evaluation time; "absent" drops the key, None writes null. Absent and null both sort after
        # any market bar and tie with each other, so the canonical bytes decide between them (HOT before NORMAL).
        def book_for(normal, hot, reverse):
            book = self.twin_book((1, 1), reverse)
            for record in book.ledger:
                doc = record["doc"]
                if doc["shadow_p1"]["status"] == "BAR_ALREADY_EVALUATED":
                    bar = sup.utc(doc["shadow_p1"]["bar_open_utc"])
                    if sup.utc(doc["market_observation_open_utc"]) == bar + H:
                        market = normal if doc["heat_state"] == "NORMAL" else hot
                        if market == "absent":
                            del doc["market_observation_open_utc"]
                        elif market is None:
                            doc["market_observation_open_utc"] = None
            return book
        for normal, hot, want in (("market", "absent", (schema.FAIL, "G3_SHORT_LEADS", 4)),
                                  (None, "absent", (schema.PASS, "G1_G2_G3_G4_HOLD", 0)),
                                  ("absent", None, (schema.PASS, "G1_G2_G3_G4_HOLD", 0))):
            for reverse in (False, True):
                with self.subTest(normal=normal, hot=hot, reversed_input=reverse):
                    doc = gate(book_for(normal, hot, reverse))
                    self.assertEqual((doc["verdict"], doc["reason"], doc["gates"]["G3_short_leads"]), want)

    # ---- a malformed or late record first
    def test_a_late_ledger_row_first_is_only_that_row_excluded(self):
        book = good_book()
        bar = schema.week_bars("2026-W50")[3]
        late = sup.record(sup.ledger_row(bar, status="BAR_ALREADY_EVALUATED"), sup.utc("2026-12-20T00:00:00Z"))
        book.ledger.insert(0, late)
        self.assertEqual(self.gate_summary(book), (schema.PASS, "G1_G2_G3_G4_HOLD", "PASS", 0, GATE_WEEKS, 0))

    def test_the_first_ledger_row_claiming_a_firing_without_a_receipt_is_missing_evidence(self):
        book = good_book()
        first = book.ledger[0]["doc"]["shadow_p1"]
        first.update(p1_fired=True, receipt_ids=[sup.receipt_id(sup.utc(first["bar_open_utc"]))])
        self.assertEqual(self.gate_summary(book), (schema.FAIL, "G4_INTEGRITY", "PASS", 0, GATE_WEEKS, 1))

    def test_a_null_receipt_first_does_not_hide_the_kill(self):
        book = Book(KillTests.FULL, drop={"2026-W49": {88, 118, 148}})
        for t in ("2026-12-03T16:00:00Z", "2026-12-04T22:00:00Z", "2026-12-06T04:00:00Z"):
            book.fire(sup.utc(t), confirmed=False)
        book.receipts.insert(0, None)
        doc = kill(book, "2026-12-07T12:00:00Z")
        self.assertEqual((doc["verdict"], doc["reason"], doc["clauses"]["a_weeks"], doc["weeks"][0]["unconfirmed_firings"]),
                         ("KILLED", "CLAUSE_A_UNCONFIRMED_FIRINGS", ["2026-W49"], 3))

    def test_a_barless_fired_row_first_does_not_hide_the_kill(self):
        book = Book(KillTests.FULL)
        row = sup.ledger_row(sup.utc("2026-12-04T09:00:00Z"), fired=True, market=False)
        row["shadow_p1"].update(bar_open_utc=None, status="HOURLY_SOURCE_STALE")
        book.ledger.insert(0, sup.record(row, sup.utc("2026-12-04T10:20:00Z")))
        for t in ("2026-12-04T16:00:00Z", "2026-12-05T10:00:00Z", "2026-12-06T04:00:00Z"):
            book.rows_by_bar[sup.utc(t)]["doc"]["shadow_p1"].update(p1_fired=True, receipt_ids=[sup.receipt_id(sup.utc(t))])
        doc = kill(book, "2026-12-07T12:00:00Z")
        self.assertEqual((doc["verdict"], doc["reason"], doc["clauses"]["a_weeks"], doc["weeks"][0]["unconfirmed_firings"]),
                         ("KILLED", "CLAUSE_A_UNCONFIRMED_FIRINGS", ["2026-W49"], 3))

    def test_a_barless_fired_row_alone_is_graceful(self):
        book = Book(KillTests.FULL)
        book.rows_by_bar[sup.utc("2026-12-10T10:00:00Z")]["doc"]["shadow_p1"].update(p1_fired=True, bar_open_utc=None)
        self.assertEqual(self.kill_summary(book, self.KILL_NOW),
                         ("PASS", "NEITHER_CLAUSE_ALL_FULL_WEEKS_VALID", [], [0, 0]))

    def test_a_row_without_a_heat_state_before_a_hot_row_is_not_hot(self):
        book = good_book()
        for record in book.ledger:
            if record["doc"].get("heat_state") != ev.LIVE_HOT:
                del record["doc"]["heat_state"]
        doc = gate(book)
        self.assertEqual((doc["verdict"], doc["gates"]["G3_joint_firings"]), (schema.PASS, 4))

    def test_a_byte_identical_receipt_is_one_firing_and_one_duplicate(self):
        for label, commit_delay in (("same_record", None), ("committed_a_minute_later", 1)):
            with self.subTest(copy=label):
                book = good_book()
                twin = copy.deepcopy(book.receipts[0])
                if commit_delay is not None:
                    twin["committed_at_utc"] = sup.z(sup.utc(twin["committed_at_utc"]) + timedelta(minutes=commit_delay))
                book.receipts.append(twin)
                doc = gate(book)
                self.assertEqual((doc["verdict"], doc["gates"]["G4"]["duplicate_receipts"]), (schema.FAIL, 1))
                self.assertEqual(len(doc["firings"]), 4)

    def test_a_barless_fired_row_without_an_evaluation_time_is_graceful(self):
        book = Book(KillTests.FULL)
        row = sup.ledger_row(sup.utc("2026-12-10T09:00:00Z"), fired=True)
        row["shadow_p1"]["bar_open_utc"] = None
        del row["evaluated_at_utc"]
        book.ledger.append(sup.record(row, sup.utc("2026-12-10T10:20:00Z")))
        self.assertEqual(self.kill_summary(book, self.KILL_NOW),
                         ("PASS", "NEITHER_CLAUSE_ALL_FULL_WEEKS_VALID", [], [0, 0]))

    # ---- week validity
    def test_only_evaluated_shadow_bars_make_a_week_valid(self):
        book = good_book()
        w50 = schema.week_bars("2026-W50")
        for k in range(3, 168, 10)[:17]:  # 151 evaluated bars; the other 17 carry bar_open_utc but are not EVALUATED
            book.rows_by_bar[w50[k]]["doc"]["shadow_p1"]["status"] = "HOURLY_TAPE_INCOMPLETE"
        self.assertEqual(self.gate_summary(book),
                         (schema.RUNNING, "WEEK_NOT_COMPLETE", "NOT_EVALUABLE", 0, GATE_WEEKS[1:], 0))

    def test_a_boundary_row_committed_after_the_cutoff_does_not_complete_its_week(self):
        w50 = schema.week_bars("2026-W50")
        book = Book(GATE_WEEKS, drop={"2026-W50": set(range(3, 168, 10)[:16]) | {167}})
        for week in GATE_WEEKS:
            book.fire_week(week, [(True, 120)])
        row = sup.ledger_row(w50[167], evaluated=w50[167] + H + timedelta(minutes=5))
        row["market_observation_open_utc"] = sup.z(w50[167] + H)  # the next week's market bar
        book.ledger.append(sup.record(row, sup.utc("2026-12-15T00:00:00Z")))
        self.assertEqual(self.gate_summary(book),
                         (schema.RUNNING, "WEEK_NOT_COMPLETE", "NOT_EVALUABLE", 0, GATE_WEEKS[1:], 0))

    # ---- G4 integrity
    def test_an_authority_violation_in_the_first_record_fails_g4(self):
        def set_flag(value):
            return lambda authority: authority.__setitem__("paid_call", value)
        changes = {"true": set_flag(True), "zero": set_flag(0), "null": set_flag(None),
                   "absent": lambda authority: authority.pop("paid_call")}
        for kind in ("receipts", "ledger"):
            for label, change in changes.items():
                with self.subTest(first=kind, paid_call=label):
                    book = good_book()
                    change(getattr(book, kind)[0]["doc"]["authority"])
                    doc = gate(book)
                    self.assertEqual((doc["verdict"], doc["reason"], doc["gates"]["G4"]["authority_violations"]),
                                     (schema.FAIL, "G4_INTEGRITY", 1))

    def test_every_g4_authority_flag_is_checked_in_the_gate_and_the_kill_record(self):
        # GATE lists its flags; KILL has none and uses the scorer's default list, which must be the same six.
        flags = ("user_notification", "paid_call", "compass_dispatch", "official_compass_change",
                 "published_state_change", "portfolio_execution")
        self.assertEqual(tuple(sup.registration(GATE)[0]["decision_rule"]["G4_authority_flags"]), flags)
        self.assertNotIn("G4_authority_flags", sup.registration(KILL)[0]["decision_rule"])
        for flag in flags:
            with self.subTest(registration=GATE, flag=flag):
                book = good_book()
                book.receipts[0]["doc"]["authority"][flag] = True
                self.assertEqual((gate(book)["verdict"], gate(book)["gates"]["G4"]["authority_violations"]), (schema.FAIL, 1))
            with self.subTest(registration=KILL, flag=flag):
                book = Book(KillTests.FULL[:2])
                doc = book.fire(sup.utc("2026-12-04T10:00:00Z"))
                doc["authority"][flag] = True
                self.assertEqual(kill(book, "2026-12-15T12:00:00Z")["integrity"]["authority_violations"], 1)

    def test_a_w53_firing_evaluated_in_w01_is_checked_in_its_bar_week(self):
        book = good_book()
        bar = schema.week_bars("2026-W53")[-1]
        doc = book.fire(bar)
        doc["authority"]["paid_call"] = True
        for k in range(1, 13):
            book.closes[bar + k * H] = 100.0
        out = gate(book, "2027-01-06T00:00:00Z")
        self.assertEqual((out["verdict"], out["reason"], out["gates"]["G4"]["authority_violations"]),
                         (schema.FAIL, "G4_INTEGRITY", 1))

    def test_a_w53_ledger_row_evaluated_in_w01_is_checked_in_its_market_bar_week(self):
        book = good_book()
        bar = schema.week_bars("2026-W53")[-1]
        row = book.rows_by_bar[bar]
        row["doc"]["authority"]["paid_call"] = True
        self.assertEqual(schema.week_key(sup.utc(row["doc"]["evaluated_at_utc"])), "2027-W01")
        out = gate(book, "2027-01-06T00:00:00Z")
        self.assertEqual((out["verdict"], out["reason"], out["gates"]["G4"]["authority_violations"]),
                         (schema.FAIL, "G4_INTEGRITY", 1))

    def test_the_replay_attestation_must_pass_with_a_full_commit(self):
        cases = {"fixture_test_fail": {**ATTESTATION, "replay_fixture_test": "FAIL"},
                 "short_commit": {**ATTESTATION, "main_commit": "abc"},
                 "commit_39": {**ATTESTATION, "main_commit": "a" * 39},
                 "commit_41": {**ATTESTATION, "main_commit": "a" * 41},
                 "commit_list": {**ATTESTATION, "main_commit": ["a"] * 40},
                 "no_commit": {"replay_fixture_test": "PASS"},
                 "no_fixture_test": {"main_commit": "a" * 40},
                 "not_an_object": "PASS"}
        for label, value in cases.items():
            with self.subTest(attestation=label):
                book = good_book()
                book.attestation = value
                self.assertEqual(gate(book)["reason"], "G4_REPLAY_ATTESTATION_MISSING")
                self.assertEqual(gate(book)["verdict"], schema.FAIL)

    def test_absent_input_keys_are_graceful(self):
        reg, _ = sup.registration(GATE)
        for key, want in (("attestation", (schema.FAIL, "G4_REPLAY_ATTESTATION_MISSING")),
                          ("receipts", (schema.FAIL, "G4_INTEGRITY")),
                          ("bars", (schema.PASS, "G1_G2_G3_G4_HOLD"))):
            with self.subTest(absent=key):
                inputs = good_book().inputs()
                del inputs[key]
                doc = ev.evaluate_p1_gate(reg, inputs, sup.utc(GATE_NOW))
                self.assertEqual((doc["verdict"], doc["reason"]), want)

    # ---- point-in-time confirmation and the KILL window
    def test_a_confirming_bar_committed_after_the_cutoff_never_confirms_in_the_kill(self):
        book = Book(KillTests.FULL)
        late = []
        for t in ("2026-12-03T16:00:00Z", "2026-12-04T22:00:00Z", "2026-12-06T04:00:00Z"):
            bar = sup.utc(t)
            book.fire(bar, confirmed=False)
            del book.closes[bar + 3 * H]
            late.append(sup.record({"bar_open_utc": sup.z(bar + 3 * H), "close": 98.0, "low": 98.0}, bar + 30 * H))
        inputs = book.inputs()
        inputs["bars"] = inputs["bars"] + late
        doc = ev.evaluate_p1_kill(sup.registration(KILL)[0], inputs, sup.utc("2026-12-08T12:00:00Z"))
        self.assertEqual((doc["verdict"], doc["reason"]), ("KILLED", "CLAUSE_A_UNCONFIRMED_FIRINGS"))
        self.assertEqual([r["confirmation"] for r in doc["firings"]][:3], ["UNTESTABLE"] * 3)

    def test_a_fired_ledger_row_before_the_kill_window_start_is_not_counted(self):
        # Two UNCONFIRMED W49 firings after start_utc; a producer row at 12-02 10:00 (W49, before start_utc) says
        # P1 fired without a receipt. Only window firings count: W49 has 2 (not more than 2), so clause A holds off.
        book = Book(KillTests.FULL)
        for t in ("2026-12-04T10:00:00Z", "2026-12-05T10:00:00Z"):
            book.fire(sup.utc(t), confirmed=False)
        book.rows_by_bar[sup.utc("2026-12-02T10:00:00Z")]["doc"]["shadow_p1"]["p1_fired"] = True
        self.assertEqual(self.kill_summary(book, self.KILL_NOW),
                         ("PASS", "NEITHER_CLAUSE_ALL_FULL_WEEKS_VALID", [], [2, 0]))

    # ---- contradictory twins and malformed values
    def test_contradictory_twin_bars_at_one_instant_do_not_depend_on_input_order(self):
        p = params()
        bar = sup.utc("2026-12-08T10:00:00Z")
        firing = {"bar_open_utc": bar, "close": 100.0}
        at = bar + 4 * H + timedelta(minutes=8)
        recs = [sup.record({"bar_open_utc": sup.z(bar + h * H), "close": 100.0}, bar + (h + 1) * H) for h in range(1, 13)]
        twins = [sup.record({"bar_open_utc": sup.z(bar + 3 * H), "close": close, "src": src}, at)
                 for close, src in ((98.0, "b"), (100.0, "a"))]
        for label, order in (("as_given", twins), ("reversed", list(reversed(twins)))):
            with self.subTest(order=label):
                closes, commits = ev.bar_closes([*recs[:2], *order, *recs[3:]])
                self.assertEqual(ev.confirmation(firing, closes, p, sup.utc("2026-12-10T00:00:00Z"), commits),
                                 "UNCONFIRMED")

    def test_a_non_boolean_fired_flag_is_not_a_firing(self):
        book = good_book()
        book.ledger[0]["doc"]["shadow_p1"]["p1_fired"] = 1
        self.assertEqual(self.gate_summary(book), (schema.PASS, "G1_G2_G3_G4_HOLD", "PASS", 0, GATE_WEEKS, 0))

    # ---- runner record lists
    def run_gate(self, inputs):
        reg, digest = sup.registration(GATE)
        doc = runner.run(reg, inputs, sup.utc(GATE_NOW), registration_sha256=digest, lock_commit_utc=sup.LOCK)
        return (doc["verdict"], doc["reason"], doc["gates"]["G4"]["violations"])

    def test_null_receipts_mean_no_receipts(self):
        # Q34 correction (round 7): receipts null is read as no receipts, not as one malformed receipt.
        inputs = Book(GATE_WEEKS).inputs()
        inputs["receipts"] = None
        self.assertEqual(self.run_gate(inputs), (schema.PASS, "G1_G2_G3_G4_HOLD", 0))
        self.assertEqual(runner.normalize_inputs({"receipts": None, "ledger": None})["receipts"], None)

    def test_a_record_list_given_as_one_object_is_one_record(self):
        book = Book(GATE_WEEKS)
        book.fire(schema.week_bars("2026-W50")[10])
        inputs = book.inputs()
        inputs["receipts"] = inputs["receipts"][0]
        self.assertEqual(self.run_gate(inputs), (schema.PASS, "G1_G2_G3_G4_HOLD", 0))
        inputs = good_book().inputs()
        inputs["ledger"] = inputs["ledger"][0]
        self.assertEqual(self.run_gate(inputs), (schema.FAIL, "G4_INTEGRITY", 3))
        # The one ledger row is read as a row, not iterated as its keys (which would be four malformed records).
        reg, digest = sup.registration(GATE)
        for key in ("receipts", "ledger"):
            with self.subTest(one_object=key):
                one = book.inputs()
                one[key] = one[key][0]
                doc = runner.run(reg, one, sup.utc(GATE_NOW), registration_sha256=digest, lock_commit_utc=sup.LOCK)
                self.assertEqual(doc["excluded"][schema.EXCLUDED_PROVENANCE], 0)

    def test_a_ledger_row_without_bars_is_cut_off_by_its_evaluation_week(self):
        # Neither a shadow bar nor a market bar: the evaluation time (Monday 00:05Z of W51) names the week.
        p = params()
        row = sup.ledger_row(schema.week_bars("2026-W50")[-1], market=False)
        row["shadow_p1"]["bar_open_utc"] = None
        cutoff = schema.week_end("2026-W51") + p["grace"]
        for committed, kept_rows in ((cutoff, 1), (cutoff + timedelta(seconds=1), 0)):
            with self.subTest(committed=sup.z(committed)):
                kept, excluded = ev.admit_ledger([sup.record(row, committed)], p, cutoff + timedelta(days=1))
                self.assertEqual((len(kept), excluded[schema.EXCLUDED_AFTER_CUTOFF]), (kept_rows, 1 - kept_rows))

    def test_a_shadow_bar_missing_a_rearm_field_is_no_rearm(self):
        # The threshold is -5.0, so reading an absent drawdown as 0.0 would make the bar a re-arm.
        p = params()
        a, b, c = (schema.week_bars("2026-W50")[k] for k in (20, 22, 24))
        fired = [{"bar_open_utc": a}, {"bar_open_utc": c}]
        for key in ("p1_drawdown_from_prior24h_peak_pct", "status", "p1_status", "bar_open_utc"):
            with self.subTest(absent=key):
                row = sup.ledger_row(b)
                del row["shadow_p1"][key]
                self.assertEqual(len(ev.rearm_violations(fired, [sup.record(row, b + 2 * H)], p)), 1)


class Round7MissingFieldTests(unittest.TestCase):
    """Round-7: a record or input missing any one field is evidence missing, never a crash (F-EVT)."""

    def books(self):
        kill_book = Book(KillTests.FULL[:2])
        for t in ("2026-12-04T10:00:00Z", "2026-12-05T10:00:00Z", "2026-12-06T10:00:00Z", "2026-12-08T10:00:00Z"):
            kill_book.fire(sup.utc(t), confirmed=False)
        gate_book = Book(GATE_WEEKS[:1])  # one week holds every record shape: joint, unconfirmed and short-lead firings
        gate_book.fire_week(GATE_WEEKS[0], [(True, 120), (False, None), (True, 10)])
        return ((GATE, gate_book, GATE_NOW), (KILL, kill_book, "2026-12-15T12:00:00Z"))

    def run_reg(self, name, inputs, now):
        reg, digest = sup.registration(name)
        doc = runner.run(reg, inputs, sup.utc(now), registration_sha256=digest, lock_commit_utc=sup.LOCK)
        self.assertIn(doc["verdict"], schema.VERDICTS)
        return doc

    def test_every_record_field_may_be_missing(self):
        for name, book, now in self.books():
            base = book.inputs()
            for kind in ("receipts", "ledger", "bars"):
                fields = {("record", k) for r in base[kind] for k in r} | {("doc", k) for r in base[kind] for k in r["doc"]}
                if kind == "ledger":
                    fields |= {("shadow_p1", k) for r in base[kind] for k in r["doc"]["shadow_p1"]}
                if kind == "receipts":
                    fields |= {("triggering_observation", k) for r in base[kind] for k in r["doc"]["triggering_observation"]}
                for (where, key), scope in itertools.product(sorted(fields), ("every_record", "first_record")):
                    with self.subTest(registration=name, kind=kind, where=where, key=key, scope=scope):
                        inputs = {**base, kind: copy.deepcopy(base[kind])}
                        for record in inputs[kind] if scope == "every_record" else inputs[kind][:1]:
                            target = {"record": record, "doc": record["doc"]}.get(where) or record["doc"][where]
                            target.pop(key, None)
                        self.run_reg(name, inputs, now)

    def test_every_input_and_attestation_key_may_be_missing(self):
        for name, book, now in self.books():
            base = book.inputs()
            for key in sorted(base):
                with self.subTest(registration=name, absent=key):
                    inputs = copy.deepcopy(base)
                    del inputs[key]
                    self.run_reg(name, inputs, now)
            for key in sorted(ATTESTATION):
                with self.subTest(registration=name, attestation_without=key):
                    inputs = copy.deepcopy(base)
                    del inputs["attestation"][key]
                    doc = self.run_reg(name, inputs, now)
                    record = doc["gates"]["G4"] if name == GATE else doc["integrity"]
                    self.assertFalse(record["replay_attestation"])
            for key in ("receipts", "ledger", "bars"):
                with self.subTest(registration=name, null=key):
                    inputs = copy.deepcopy(base)
                    inputs[key] = None
                    self.run_reg(name, inputs, now)

    def test_an_event_metric_without_a_name_is_an_invalid_registration(self):
        for name in (GATE, KILL):
            with self.subTest(registration=name):
                reg = copy.deepcopy(sup.registration(name)[0])
                del reg["metric"]["name"]
                reg["prereg_sha256"] = schema.prereg_digest(reg)
                doc = runner.run(reg, good_book().inputs(), sup.utc(GATE_NOW), registration_sha256="0" * 64,
                                 lock_commit_utc=sup.LOCK)
                self.assertEqual((doc["verdict"], doc["errors"]), (schema.INVALID_REGISTRATION, ["UNKNOWN_EVENT_METRIC"]))


class Round8EventPrecisionTests(unittest.TestCase):
    """Round-8 review: drawdowns and closes are read exactly (no rounding), and only finite numbers count."""

    REARM_BAR = 15

    def rearm_book(self, value):
        """The good book plus a second W50 firing at bar 20; bar 15 is the only possible re-arm between the two."""
        book = good_book()
        bars = schema.week_bars("2026-W50")
        book.fire(bars[20])
        for k in range(11, 20):
            book.rows_by_bar[bars[k]]["doc"]["shadow_p1"]["p1_drawdown_from_prior24h_peak_pct"] = -6.0
        book.rows_by_bar[bars[self.REARM_BAR]]["doc"]["shadow_p1"]["p1_drawdown_from_prior24h_peak_pct"] = value
        return book

    def test_the_rearm_drawdown_is_an_exact_finite_number(self):
        self.assertEqual(params()["threshold_pct"], -5.0)
        cases = {"just_above_the_line": (-4.9999996, schema.PASS, "G1_G2_G3_G4_HOLD", 0),
                 "well_above_the_line": (-1.0, schema.PASS, "G1_G2_G3_G4_HOLD", 0),
                 "on_the_line": (-5.0, schema.FAIL, "G4_INTEGRITY", 1),
                 "just_below_the_line": (-5.0000004, schema.FAIL, "G4_INTEGRITY", 1),
                 "below_the_line": (-6.0, schema.FAIL, "G4_INTEGRITY", 1),
                 "boolean_true": (True, schema.FAIL, "G4_INTEGRITY", 1),
                 "boolean_false": (False, schema.FAIL, "G4_INTEGRITY", 1),
                 "string": ("-4.0", schema.FAIL, "G4_INTEGRITY", 1),
                 "null": (None, schema.FAIL, "G4_INTEGRITY", 1)}
        for label, (value, verdict, reason, violations) in cases.items():
            with self.subTest(case=label):
                out = gate(self.rearm_book(value))
                self.assertEqual((out["verdict"], out["reason"]), (verdict, reason))
                self.assertEqual(out["gates"]["G4"]["rearm_violations"], violations)
                self.assertEqual(out["gates"]["G4"]["violations"], violations)

    def test_a_trigger_close_is_confirmed_against_its_exact_value(self):
        # 100.0000004 x 0.985 = 98.500000394; a close of 98.5000002 is below it, so the firing is CONFIRMED.
        # Rounded to 6 decimals the trigger would be 100.0 and the bar (98.5000002 > 98.5) would not confirm it.
        for close_3h, confirmation, verdict in ((98.5000002, ev.CONFIRMED, schema.PASS),
                                                (98.5000005, ev.UNCONFIRMED, schema.FAIL)):
            with self.subTest(close_3h=close_3h):
                book = Book(GATE_WEEKS)
                bars = schema.week_bars("2026-W50")
                book.fire(bars[40], confirmed=False)
                book.fire(bars[70], confirmed=False)
                book.fire(bars[100], confirmed=False)
                book.receipts[-1]["doc"]["triggering_observation"]["close"] = 100.0000004
                book.closes[bars[100] + 3 * H] = close_3h
                out = gate(book)
                self.assertEqual([f["confirmation"] for f in out["firings"]],
                                 [ev.UNCONFIRMED, ev.UNCONFIRMED, confirmation])
                self.assertEqual(out["firings"][2]["close"], 100.0000004)
                self.assertEqual(out["verdict"], verdict)
                self.assertEqual(out["reason"], "G1_G2_G3_G4_HOLD" if verdict == schema.PASS else "G2_UNCONFIRMED_FIRINGS")

    def test_a_trigger_close_that_is_not_a_finite_number_is_untestable(self):
        for value in (True, "100.0", None):
            with self.subTest(close=value):
                book = Book(GATE_WEEKS)
                bars = schema.week_bars("2026-W50")
                book.fire(bars[40])
                book.receipts[-1]["doc"]["triggering_observation"]["close"] = value
                out = gate(book)
                self.assertEqual((out["firings"][0]["close"], out["firings"][0]["confirmation"]),
                                 (None, ev.UNTESTABLE))


class Round8EventRecordTests(unittest.TestCase):
    """Round-8 review: the exact field names and values of the GATE and KILL records."""

    def book(self):
        book = Book(GATE_WEEKS)
        bars = schema.week_bars("2026-W50")
        book.fire(bars[10], lead=120)
        book.fire(bars[40], confirmed=False)
        book.fire(bars[70], lead=10)
        book.commits[sup.z(bars[70])] = sup.z(bars[70] + 5 * H)  # the bar reached main after its receipt
        late = sup.receipt(bars[90])
        book.receipts.append(sup.record(late, "2027-02-01T00:00:00Z"))  # committed after both evaluation times
        return book

    INTEGRITY = {"authority_violations": 0, "duplicate_receipts": 0, "rearm_violations": 0,
                 "bar_committed_after_receipt": ["2026-12-09T22:00:00Z"], "missing_evidence": [],
                 "replay_attestation": True, "violations": 1}

    def test_the_gate_record(self):
        out = gate(self.book())
        self.assertEqual(sorted(out), ["excluded", "firings", "gates", "reason", "valid_weeks", "verdict", "weeks"])
        self.assertEqual((out["verdict"], out["reason"]), (schema.FAIL, "G4_INTEGRITY"))
        self.assertEqual(out["gates"], {"G1_valid_weeks": 4, "G1_required": 4, "G2_failed_weeks": [],
                                        "G3": "NOT_EVALUABLE", "G3_joint_firings": 2, "G3_short_leads": 1,
                                        "G4": self.INTEGRITY})
        self.assertEqual(out["excluded"], {schema.EXCLUDED_LATE: 1, schema.EXCLUDED_PROVENANCE: 0,
                                           "EXCLUDED_COMMITTED_AFTER_ARRIVAL_CUTOFF": 0})

    def test_the_firing_rows(self):
        out = gate(self.book())
        rows = [{k: v for k, v in f.items() if k != "provenance"} for f in out["firings"]]
        common = {"week": "2026-W50", "close": 100.0, "delivery_delay_seconds": 720.0}
        self.assertEqual(rows, [
            {**common, "bar_open_utc": "2026-12-07T10:00:00Z", "evaluated_at_utc": "2026-12-07T11:12:00Z",
             "receipt_id": sup.receipt_id(sup.utc("2026-12-07T10:00:00Z")), "confirmation": ev.CONFIRMED,
             "joint": True, "lead_minutes": 120.0, "short_lead": False, "heat_entry_utc": "2026-12-07T13:12:00Z"},
            {**common, "bar_open_utc": "2026-12-08T16:00:00Z", "evaluated_at_utc": "2026-12-08T17:12:00Z",
             "receipt_id": sup.receipt_id(sup.utc("2026-12-08T16:00:00Z")), "confirmation": ev.UNCONFIRMED,
             "joint": False, "lead_minutes": None, "short_lead": None, "heat_entry_utc": None},
            {**common, "bar_open_utc": "2026-12-09T22:00:00Z", "evaluated_at_utc": "2026-12-09T23:12:00Z",
             "receipt_id": sup.receipt_id(sup.utc("2026-12-09T22:00:00Z")), "confirmation": ev.CONFIRMED,
             "joint": True, "lead_minutes": 10.0, "short_lead": True, "heat_entry_utc": "2026-12-09T23:22:00Z"}])
        self.assertEqual(sorted(out["firings"][1]["provenance"]), ["committed_at_utc", "source_commit", "source_sha256"])

    def test_the_week_summary_of_the_gate(self):
        out = gate(self.book())
        self.assertEqual(out["weeks"][0], {
            "week": "2026-W50", "ledger_rows": 172, "bars_evaluated": 168, "bars_per_week": 168,
            "max_consecutive_unevaluated": 0, "unknown_shadow_status_rows": 0, "valid": True, "firings": 3,
            "unconfirmed_firings": 1, "untestable_firings": 0, "missing_receipt_firings": 0, "pending_firings": 0,
            "joint_firings": 2, "short_lead_firings": 1, "lead_minutes": [10.0, 120.0]})

    def test_the_failed_g2_weeks_are_named(self):
        book = Book(GATE_WEEKS)
        book.fire_week("2026-W50", [(False, None)] * 3)
        out = gate(book)
        self.assertEqual((out["verdict"], out["reason"], out["gates"]["G2_failed_weeks"]),
                         (schema.FAIL, "G2_UNCONFIRMED_FIRINGS", ["2026-W50"]))

    def test_a_heat_entry_at_the_firing_instant_is_a_joint_short_lead(self):
        # A lead of exactly 0 minutes is joint (within +/-24 h) and short (< 30 min); it is not 'no lead'.
        book = Book(GATE_WEEKS)
        for week in GATE_WEEKS:
            book.fire_week(week, [(True, 0)])
        out = gate(book)
        self.assertEqual((out["verdict"], out["reason"]), (schema.FAIL, "G3_SHORT_LEADS"))
        self.assertEqual((out["gates"]["G3_joint_firings"], out["gates"]["G3_short_leads"]), (4, 4))
        self.assertEqual(out["weeks"][0]["lead_minutes"], [0.0])
        book = Book(KillTests.FULL)
        book.fire_week("2026-W51", [(True, 0)])
        out = kill(book, KillTests.END)
        self.assertEqual((out["verdict"], out["reason"]), (schema.KILLED, "CLAUSE_B_SHORT_LEADS"))
        self.assertEqual(out["clauses"], {"a_weeks": [], "b": True, "joint_firings": 1, "short_leads": 1})

    def test_the_kill_row_of_a_missing_receipt(self):
        book = Book(KillTests.FULL)
        bar = schema.week_bars("2026-W51")[40]
        book.rows_by_bar[bar]["doc"]["shadow_p1"]["p1_fired"] = True
        out = kill(book, KillTests.END)
        self.assertEqual(out["firings"], [{"week": "2026-W51", "bar_open_utc": "2026-12-15T16:00:00Z",
                                           "confirmation": ev.MISSING_RECEIPT, "joint": False, "short_lead": None,
                                           "lead_minutes": None, "receipt_id": None}])
        self.assertEqual(out["weeks"][2]["missing_receipt_firings"], 1)

    def test_the_missing_evidence_records_and_their_order(self):
        book = good_book()
        w50, w51 = schema.week_bars("2026-W50"), schema.week_bars("2026-W51")
        book.receipts.append(sup.record({"cause_code": 7}, "2026-12-08T00:00:00Z"))  # cause cannot be read
        book.receipts.append("not a record")
        other_kind = sup.receipt(w50[60])
        other_kind["kind"] = "OTHER"
        book.receipts.append(sup.record(other_kind, w50[60] + 2 * H))
        for bar in (w50[100], w51[100]):  # the ledger says P1 fired, but there is no receipt
            book.rows_by_bar[bar]["doc"]["shadow_p1"]["p1_fired"] = True
        no_bar = book.rows_by_bar[w50[50]]["doc"]["shadow_p1"]
        no_bar.update(p1_fired=True, bar_open_utc=None)
        out = gate(book)
        self.assertEqual((out["verdict"], out["reason"]), (schema.FAIL, "G4_INTEGRITY"))
        # Receipt problems in input order, then the ledger's missing receipts by week, then bar (a missing bar last
        # within its week, so the W50 row without a bar comes before the W51 row).
        self.assertEqual(out["gates"]["G4"]["missing_evidence"], [
            {"kind": "UNPARSEABLE_RECEIPT", "week": None, "bar_open_utc": None},
            {"kind": "UNPARSEABLE_RECEIPT", "week": None, "bar_open_utc": None},
            {"kind": "UNPARSEABLE_P1_RECEIPT", "week": "2026-W50", "bar_open_utc": "2026-12-09T12:00:00Z"},
            {"kind": "P1_RECEIPT_MISSING_FOR_LEDGER_ROW", "week": "2026-W50", "bar_open_utc": "2026-12-11T04:00:00Z"},
            {"kind": "P1_FIRED_LEDGER_ROW_WITHOUT_BAR", "week": "2026-W50", "bar_open_utc": None},
            {"kind": "P1_RECEIPT_MISSING_FOR_LEDGER_ROW", "week": "2026-W51", "bar_open_utc": "2026-12-18T04:00:00Z"}])
        self.assertEqual(out["gates"]["G4"]["violations"], 6)

    def test_a_firing_without_a_heat_entry_is_not_joint(self):
        firing = {"evaluated_at_utc": sup.utc("2026-12-08T17:12:00Z")}
        far = [sup.utc("2026-12-09T17:12:01Z"), sup.utc("2026-12-07T17:11:59Z")]
        self.assertEqual(ev.pair(firing, far, params()),
                         {"joint": False, "lead_minutes": None, "short_lead": None, "heat_entry_utc": None})

    def test_the_kill_record(self):
        out = kill(self.book(), "2026-12-15T12:00:00Z")
        self.assertEqual(sorted(out), ["clauses", "excluded", "firings", "integrity", "reason", "verdict", "weeks"])
        self.assertEqual((out["verdict"], out["reason"]), (schema.RUNNING, "WINDOW_OPEN"))
        self.assertEqual(out["clauses"], {"a_weeks": [], "b": None, "joint_firings": 2, "short_leads": 1})
        self.assertEqual(out["integrity"], self.INTEGRITY)
        self.assertEqual(out["excluded"], {schema.EXCLUDED_LATE: 939, schema.EXCLUDED_PROVENANCE: 0,
                                           "EXCLUDED_COMMITTED_AFTER_ARRIVAL_CUTOFF": 0})


class Round8RecordListTests(unittest.TestCase):
    """Round-8 review: a record list given as a Python tuple is read exactly like a list (pinned, not rejected).

    JSON has no tuples, so this matters only to Python callers; normalize_inputs turns every tuple into a list.
    """

    def test_tuple_record_lists_read_like_lists(self):
        reg, digest = sup.registration(GATE)
        base = good_book().inputs()
        want = runner.run(reg, base, sup.utc(GATE_NOW), registration_sha256=digest, lock_commit_utc=sup.LOCK)
        self.assertEqual(want["verdict"], schema.PASS)
        for key in ("receipts", "ledger", "bars"):
            with self.subTest(record_list=key):
                inputs = {**base, key: tuple(base[key])}
                doc = runner.run(reg, inputs, sup.utc(GATE_NOW), registration_sha256=digest, lock_commit_utc=sup.LOCK)
                self.assertEqual(doc, want)
        self.assertEqual(runner.normalize_inputs({"receipts": (1, 2), "ledger": ()}), {"receipts": [1, 2], "ledger": []})


class Round9MissingEvidenceTests(unittest.TestCase):
    """Round-9 review (QSC0133/0134): a P1 receipt whose bar cannot be read has a null week and bar."""

    def test_a_p1_receipt_without_a_readable_bar_has_null_bar_open_utc(self):
        for unreadable in ("not a time", None, 5, "2026-12-09T12:00:00"):
            with self.subTest(bar_open_utc=unreadable):
                book = good_book()
                doc = sup.receipt(schema.week_bars("2026-W50")[60])
                doc["bar_open_utc"] = unreadable
                book.receipts.append(sup.record(doc, "2026-12-09T14:00:00Z"))
                out = gate(book)
                self.assertEqual((out["verdict"], out["reason"]), (schema.FAIL, "G4_INTEGRITY"))
                self.assertEqual(out["gates"]["G4"]["missing_evidence"],
                                 [{"kind": "UNPARSEABLE_P1_RECEIPT", "week": None, "bar_open_utc": None}])


if __name__ == "__main__":
    unittest.main()

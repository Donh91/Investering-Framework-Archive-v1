"""KOMPAS_LIVE_PATH_CALIBRATION_V1: retrospective calibration of remembered live paths (synthetic fixtures only).

Owner decision Bridge #173 comment 7285143735 ("Ja, scor live"). Every point-in-time rule of the
registered test has a red test here: no backfill, no score before the target day closes, only snapshots
issued before the close, exactly once, no late score, no selective abstention, and refusal of late,
duplicate and tampered score rows. Parity: the Brier and interval numbers are the registered Challenger
B and Challenger A scorers' own numbers.
"""
from __future__ import annotations

import datetime as dt
import io
import json
import shutil
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from scripts.cycle_navigator import build_kompas_live_path as K
from scripts.cycle_navigator import kompas_live_calibration as C
from scripts.research import task2_challenger_a_sqrt_t_vol_band_v1 as A
from scripts.research import task2_challenger_b_kompas_tilt_v1 as B
import tests.cycle_navigator.test_build_kompas_live_path as T

UTC = dt.timezone.utc
H = dt.timedelta(hours=1)
D = dt.timedelta(days=1)
M13 = dt.timedelta(minutes=13)
NOW = T.NOW  # Friday 2026-11-13 18:00Z
REPO = Path(__file__).resolve().parents[2]
SAT, SUN, MON = (dt.datetime(2026, 11, d, tzinfo=UTC) for d in (14, 15, 16))


def write_rows(path: Path, rows: list[dict]) -> None:
    path.write_text("".join(json.dumps(r, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n"
                            for r in rows), encoding="utf-8")


def rechain(rows: list[dict]) -> list[dict]:
    """Re-seal a hand-edited score chain, so only the semantic check can catch the edit."""
    prev = C.SCORE_GENESIS
    for i, row in enumerate(rows):
        row["seq"], row["prev_row_sha256"] = i, prev
        row["row_sha256"] = C.row_sha(row)
        prev = row["row_sha256"]
    return rows


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.repo = T.Repo(self.root)
        self.repo.hourly(dt.datetime(2026, 10, 13, tzinfo=UTC), dt.datetime(2026, 11, 26, tzinfo=UTC))
        self.repo.prereg()
        self.repo.packet(NOW - 3 * H)
        self.registry()

    def registry(self, text: str | None = None):
        dst = self.root / C.REGISTRY
        dst.parent.mkdir(parents=True, exist_ok=True)
        if text is None:
            shutil.copyfile(REPO / C.REGISTRY, dst)
        else:
            dst.write_text(text, encoding="utf-8")

    def remember(self, now):
        return K.remember(self.root, K.seal(K.build(self.root, None, now)), now, "c0ffee")

    def score(self, now):
        return C.score_pending(self.root, now)

    def score_file(self, week_monday=dt.datetime(2026, 11, 9, tzinfo=UTC)) -> Path:
        return C.score_path(self.root, week_monday)

    def scores(self) -> list[dict]:
        return [json.loads(x) for x in self.score_file().read_text().splitlines()]

    def memory(self) -> list[dict]:
        return K.read_memory(K.memory_path(self.root, NOW))

    def freeze(self, year=2026, week=46, btc_close=70500.0, eth_close=1990.0, quote="USDT"):
        """A frozen weekly forecast (CYCLE_NAVIGATOR_FORECAST_FREEZE) with a flat expected close per day."""
        def plan(close):
            return {"points": [{"day": k, "expected_close": close, "low": close * 0.97, "high": close * 1.03}
                               for k in range(1, 8)]}
        doc = {"price_quote": {"BTC": quote, "ETH": quote},
               "daily_price_path": {"BTC": plan(btc_close), "ETH": plan(eth_close)},
               "daily_range_plan": {"BTC": plan(btc_close), "ETH": plan(eth_close)}}
        p = self.root / A.FREEZE_PATH.format(year=year, week=week)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(doc), encoding="utf-8")
        return doc


class RegistryTests(Base):
    def test_the_repository_registry_carries_exactly_one_valid_binding(self):
        text = (REPO / C.REGISTRY).read_text(encoding="utf-8")
        binding = C.validate_registry_text(text)
        for token in C.REQUIRED_REGISTRY_TOKENS:
            self.assertIn(token, binding)

    def test_missing_ambiguous_or_incomplete_binding_is_refused(self):
        text = (REPO / C.REGISTRY).read_text(encoding="utf-8")
        block = C.validate_registry_text(text)
        with self.assertRaisesRegex(C.CalibrationRejected, "NOT_REGISTERED:BINDING_MISSING_OR_AMBIGUOUS"):
            C.validate_registry_text(text.replace(f"test_id: {C.TEST_ID}", "test_id: SOMETHING_ELSE"))
        with self.assertRaisesRegex(C.CalibrationRejected, "NOT_REGISTERED:BINDING_MISSING_OR_AMBIGUOUS"):
            C.validate_registry_text(text + "\n```yaml\n" + block + "```\n")
        with self.assertRaisesRegex(C.CalibrationRejected, "NOT_REGISTERED:TOKEN_MISSING:authority"):
            C.validate_registry_text(text.replace("authority: RESEARCH_CALIBRATION_ONLY_NO_DECISION_NO_TRADING_NO_PROMOTION",
                                                  "authority: DECISION"))

    def test_scoring_without_a_registry_entry_writes_nothing(self):
        (self.root / C.REGISTRY).unlink()
        self.remember(NOW + M13)
        with self.assertRaisesRegex(C.CalibrationRejected, "NOT_REGISTERED"):
            self.score(SUN + 2 * H)
        self.assertFalse((self.root / C.SCORE_DIR).exists())


class PointInTimeTests(Base):
    def test_no_backfill_snapshots_before_the_registration_floor_are_never_scored(self):
        self.remember(NOW - H + M13)              # remembered before the first scoring run: never eligible
        self.remember(NOW + M13)
        got = self.score(NOW + M13)               # the first scoring run sets the floor at its own clock
        self.assertEqual((got["floor_created"], got["appended"]), (True, 0))
        floor = json.loads((self.root / C.FLOOR_PATH).read_text())
        self.assertEqual(floor["eligible_from_utc"], K.iso(NOW + M13))
        self.score(SUN + 2 * H)
        old, new = self.memory()
        keys = {r["snapshot"]["row_sha256"] for r in self.scores()}
        self.assertEqual(keys, {new["row_sha256"]})
        self.assertNotIn(old["row_sha256"], keys)

    def test_the_floor_is_written_once_and_never_moved(self):
        self.score(NOW)
        before = (self.root / C.FLOOR_PATH).read_bytes()
        self.score(NOW + 5 * H)
        self.assertEqual((self.root / C.FLOOR_PATH).read_bytes(), before)
        floor = json.loads(before)
        floor["eligible_from_utc"] = K.iso(NOW - 30 * D)  # a moved floor would open a backfill
        (self.root / C.FLOOR_PATH).write_text(json.dumps(floor))
        with self.assertRaisesRegex(C.CalibrationRejected, "FLOOR_INVALID"):
            self.score(NOW + 6 * H)

    def test_a_target_day_is_scored_only_after_it_has_fully_closed(self):
        self.score(NOW)
        self.remember(NOW + M13)
        self.score(SUN - dt.timedelta(minutes=1))
        ends = [r["target_end_utc"] for r in self.scores()]
        self.assertEqual(ends, [K.iso(SAT)])        # Saturday closed; Sunday not yet
        self.score(SUN + 2 * H)
        ends = [r["target_end_utc"] for r in self.scores()]
        self.assertEqual(ends, [K.iso(SAT), K.iso(SUN)])
        for row in self.scores():
            self.assertGreaterEqual(K.utc(row["scored_at_utc"]), K.utc(row["target_end_utc"]))

    def test_the_short_first_day_abstains_instead_of_scoring_a_partial_census(self):
        self.score(NOW)
        self.remember(NOW + M13)                   # 19:00..24:00 is 5 bars, below the registered 6
        self.score(SAT + H)
        row = self.scores()[0]
        self.assertEqual(row["scored_from_utc"], "2026-11-13T19:00:00Z")
        for asset in K.ASSETS:
            self.assertEqual(row["assets"][asset]["status"], "ABSTAIN_SHORT_FIRST_DAY")
            self.assertNotIn("brier", row["assets"][asset])

    def test_each_snapshot_day_is_scored_exactly_once_and_bytes_only_append(self):
        self.score(NOW)
        self.remember(NOW + M13)
        self.score(SUN + 2 * H)
        before = self.score_file().read_bytes()
        again = self.score(SUN + 3 * H)
        self.assertEqual(again["appended"], 0)
        self.assertEqual(self.score_file().read_bytes(), before)
        self.score(MON + 2 * H)
        after = self.score_file().read_bytes()
        self.assertTrue(after.startswith(before))
        keys = [(r["snapshot"]["row_sha256"], r["target_end_utc"]) for r in self.scores()]
        self.assertEqual(len(keys), len(set(keys)))
        self.assertEqual([r["seq"] for r in self.scores()], list(range(len(keys))))

    def test_only_snapshots_issued_before_the_target_close_are_scored(self):
        self.score(NOW)
        self.remember(NOW + M13)
        rows = self.memory()
        # A hand-made (validly chained) memory row whose first target day ends before it was issued.
        forged = json.loads(json.dumps(rows[0]))
        for asset in forged["assets"].values():
            asset["days"][0]["end_utc"] = K.iso(NOW)  # target closed at 18:00, snapshot issued 18:13
        forged["row_sha256"] = K._row_sha(forged)
        write_rows(K.memory_path(self.root, NOW), [forged])
        got = self.score(SUN + 2 * H)
        self.assertEqual(got["refused_late_snapshot_days"], 1)
        self.assertNotIn(K.iso(NOW), [r["target_end_utc"] for r in self.scores()])

    def test_a_target_day_never_scored_within_the_grace_window_is_recorded_as_abstention_not_scored(self):
        self.score(NOW)
        self.remember(NOW + M13)
        self.score(SUN + C.GRACE + H)               # the job was down for longer than the grace window
        sunday = [r for r in self.scores() if r["target_end_utc"] == K.iso(SUN)][0]
        for asset in K.ASSETS:
            self.assertEqual(sunday["assets"][asset]["status"], "ABSTAIN_NOT_SCORED_WITHIN_GRACE")
            self.assertNotIn("brier", sunday["assets"][asset])

    def test_an_incomplete_hourly_census_waits_inside_the_grace_window(self):
        self.score(NOW)
        self.remember(NOW + M13)
        csv = self.root / K.HOURLY_DIR / "2026" / "11" / "2026-11-14.csv"
        lines = csv.read_text().splitlines(keepends=True)
        def drop_btc(line):  # only BTC misses the 10:00 bar; ETH's census is complete
            if not line.startswith("2026-11-14T10:00:00Z"):
                return line
            cells = line.split(",")
            return ",".join([cells[0], "", "", "", ""] + cells[5:])
        csv.write_text("".join(drop_btc(l) for l in lines))
        self.score(SUN + 2 * H)
        self.assertNotIn(K.iso(SUN), [r["target_end_utc"] for r in self.scores()])  # no one-asset row either
        csv.write_text("".join(lines))            # the late bar arrives inside the grace window
        self.score(SUN + 5 * H)
        sunday = [r for r in self.scores() if r["target_end_utc"] == K.iso(SUN)][0]
        self.assertEqual({e["status"] for e in sunday["assets"].values()}, {"SCORED"})

    def test_bars_that_had_not_closed_at_the_scoring_clock_are_never_used(self):
        bars = C.load_bars(self.root, SUN + dt.timedelta(minutes=30))
        self.assertTrue(all(t + H <= SUN + dt.timedelta(minutes=30) for t in bars))


class ParityTests(Base):
    def test_brier_is_the_registered_challenger_b_scorer_on_the_same_inputs(self):
        self.score(NOW)
        self.remember(NOW + M13)
        self.score(SUN + 2 * H)
        snap = self.memory()[0]
        row = [r for r in self.scores() if r["target_end_utc"] == K.iso(SUN)][0]
        bars = A.load_hourly(self.root, SAT - H, SUN)
        for asset in K.ASSETS:
            a = snap["assets"][asset]
            day = [d for d in a["days"] if d["end_utc"] == K.iso(SUN)][0]
            b = {"contract": B.CONTRACT, "week": "2026-W46",
                 "assets": {asset: {"P0": a["p0"], "days": [{"day": 1, "scored_from_utc": K.iso(SAT),
                                                              "end_utc": K.iso(SUN), "p_up": day["challenger_b_p_up"]}]}}}
            b["issuance_sha256"] = B._digest(b)
            ref = B.score(b, bars)["rows"][0]
            got = row["assets"][asset]
            self.assertEqual((got["status"], got["up"], got["brier"]), ("SCORED", ref["up"], ref["brier"]))
            real = A.realized(bars, asset, SAT, SUN)
            self.assertEqual(got["close"], real["close"])
            self.assertAlmostEqual(got["interval_score"],
                                   round(A.interval_score(day["lo"], day["hi"], real["close"], 0.5) / a["p0"], 8))
            self.assertEqual(got["range_covered"], int(day["lo"] <= real["low"] and real["high"] <= day["hi"]))

    def test_known_values_match_the_scorers_by_hand(self):
        bars = {SAT + k * H: {"BTC": (101.0, 101.0, 101.0)} for k in range(24)}
        got = C.b_brier("2026-W46", [("BTC", 100.0, SAT, SUN, 0.7)], bars)
        self.assertEqual(got["BTC"], ("SCORED", 1, 0.09))
        tie = C.b_brier("2026-W46", [("BTC", 101.0, SAT, SUN, 0.7)], bars)
        self.assertEqual(tie["BTC"][0], "TIE_CLOSE_AT_P0")
        self.assertEqual(A.interval_score(99.0, 103.0, 101.0, 0.5), 4.0)
        self.assertEqual(A.interval_score(99.0, 100.0, 101.0, 0.5), 1.0 + 4.0)

    def test_the_adapter_imports_the_registered_scorers_and_does_not_fork_them(self):
        src = (REPO / "scripts/cycle_navigator/kompas_live_calibration.py").read_text(encoding="utf-8")
        self.assertIn("import task2_challenger_b_kompas_tilt_v1 as B", src)
        self.assertIn("import task2_challenger_a_sqrt_t_vol_band_v1 as A", src)
        self.assertIn("B.score(", src)
        self.assertIn("A.interval_score(", src)
        self.assertIn("A.realized(", src)
        self.assertNotIn("def interval_score", src)
        self.assertNotIn("def realized", src)

    def test_the_frozen_weekly_forecast_is_compared_on_the_same_asset_days_where_it_exists(self):
        self.score(NOW)
        self.remember(NOW + M13)
        self.score(SUN + 2 * H)
        row = [r for r in self.scores() if r["target_end_utc"] == K.iso(SUN)][0]
        self.assertEqual(row["assets"]["BTC"]["frozen_weekly"]["status"], "NO_FROZEN_WEEKLY_FORECAST")
        self.freeze(btc_close=10.0 ** 6)  # frozen weekly expects UP for every day
        self.score(MON + 2 * H)
        monday = [r for r in self.scores() if r["target_end_utc"] == K.iso(MON)][0]
        fz = monday["assets"]["BTC"]["frozen_weekly"]
        live = monday["assets"]["BTC"]
        self.assertEqual((fz["status"], fz["direction"]), ("COMPARED", 1.0))
        self.assertEqual(fz["brier"], round((1.0 - live["up"]) ** 2, 8))
        self.assertEqual(monday["frozen_weekly_day"], 7)  # Sunday is day 7 of ISO week 46
        self.assertEqual(monday["frozen_weekly_sha256"],
                         K.sha256_bytes((self.root / A.FREEZE_PATH.format(year=2026, week=46)).read_bytes()))


class TamperTests(Base):
    def setUp(self):
        super().setUp()
        self.score(NOW)
        for k in (0, 1, 2):
            self.remember(NOW + k * H + M13)
        self.score(SUN + 2 * H)
        self.rows = self.scores()
        self.assertGreaterEqual(len(self.rows), 4)

    def refuse(self, rows, reason):
        write_rows(self.score_file(), rows)
        bytes_before = self.score_file().read_bytes()
        with self.assertRaisesRegex(C.CalibrationRejected, reason):
            self.score(MON + 2 * H)
        self.assertEqual(self.score_file().read_bytes(), bytes_before)  # nothing appended
        summary = C.public_summary(self.root, MON + 2 * H)
        self.assertEqual(summary["status"], "INVALID")
        self.assertNotIn("all", summary)

    def scored_index(self):
        return next(i for i, r in enumerate(self.rows) if r["assets"]["BTC"]["status"] == "SCORED")

    def test_an_edited_score_breaks_the_chain(self):
        i = self.scored_index()
        self.rows[i]["assets"]["BTC"]["brier"] = 0.0
        self.refuse(self.rows, "CHAIN_BROKEN")

    def test_a_rechained_hindsight_edit_is_caught_by_the_arithmetic(self):
        i = self.scored_index()
        self.rows[i]["assets"]["BTC"]["brier"] = 0.0
        self.refuse(rechain(self.rows), "SCORE_ARITHMETIC")

    def test_a_duplicate_score_is_refused(self):
        self.refuse(rechain(self.rows + [json.loads(json.dumps(self.rows[-1]))]), "DUPLICATE_SCORE")

    def test_a_premature_score_is_refused(self):
        self.rows[-1]["scored_at_utc"] = K.iso(K.utc(self.rows[-1]["target_end_utc"]) - H)
        for r in self.rows[:-1]:
            r["scored_at_utc"] = min(r["scored_at_utc"], self.rows[-1]["scored_at_utc"])
        self.refuse(rechain(self.rows), "PREMATURE_SCORE")

    def test_a_late_score_is_refused(self):
        i = self.scored_index()
        late = K.iso(K.utc(self.rows[i]["target_end_utc"]) + C.GRACE + H)
        for r in self.rows[i:]:
            r["scored_at_utc"] = late
        self.refuse(rechain(self.rows), "LATE_SCORE")

    def test_a_selective_abstention_before_the_grace_window_is_refused(self):
        i = self.scored_index()
        self.rows[i]["assets"]["BTC"] = {"status": "ABSTAIN_NOT_SCORED_WITHIN_GRACE"}
        self.refuse(rechain(self.rows), "ABSTAIN_BEFORE_GRACE")

    def test_dropping_one_asset_from_a_score_row_is_refused(self):
        i = self.scored_index()
        del self.rows[i]["assets"]["ETH"]
        self.refuse(rechain(self.rows), "ASSET_SET")

    def test_a_score_for_an_unknown_or_pre_floor_snapshot_is_refused(self):
        self.rows[0]["snapshot"]["row_sha256"] = "f" * 64
        self.refuse(rechain(self.rows), "UNKNOWN_SNAPSHOT")

    def test_a_snapshot_issued_after_its_target_close_is_refused_in_the_ledger(self):
        i = self.scored_index()
        self.rows[i]["target_end_utc"] = self.rows[i]["snapshot"]["issued_at_utc"]
        self.refuse(rechain(self.rows), "LATE_SNAPSHOT")

    def test_a_tampered_memory_ledger_blocks_scoring(self):
        path = K.memory_path(self.root, NOW)
        rows = [json.loads(x) for x in path.read_text().splitlines()]
        rows[0]["assets"]["BTC"]["days"][1]["challenger_b_p_up"] = 0.99
        write_rows(path, rows)
        before = self.score_file().read_bytes()
        with self.assertRaisesRegex(C.CalibrationRejected, "MEMORY_INVALID:CHAIN_BROKEN"):
            self.score(MON + 2 * H)
        self.assertEqual(self.score_file().read_bytes(), before)


class PublicProjectionTests(Base):
    def run_week(self):
        self.score(NOW)
        for k in (0, 1, 2):
            self.remember(NOW + k * H + M13)
        self.freeze(btc_close=10.0 ** 6, eth_close=1.0)
        self.score(SUN + 2 * H)
        self.score(MON + 2 * H)

    def test_week_file_exposes_aggregate_calibration_labelled_research_not_authority(self):
        self.run_week()
        week = K.week_document(self.root, MON + 3 * H)
        score = week["score"]
        self.assertEqual(week["authority"]["scored"], "RETROSPECTIVE_CALIBRATION_ONLY")
        self.assertEqual((score["status"], score["label"]), ("OK", "research calibration, not authority"))
        self.assertEqual(score["authority"], {"decision_authority": False, "trading": False, "promotion": False,
                                              "official_forecast": False})
        self.assertEqual(score["claim"]["allowed"], False)
        self.assertFalse(score["claim"]["min_n_reached"])
        rows = [r for r in self.scores()]
        scored = [(r, a, e) for r in rows for a, e in r["assets"].items() if e["status"] == "SCORED"]
        allb = score["all"]
        self.assertEqual(allb["n_scored_snapshot_days"], len(scored))
        self.assertEqual(allb["n_target_asset_days"], len({(r["target_end_utc"], a) for r, a, _ in scored}))
        self.assertEqual(allb["brier_baseline"], 0.25)
        mean = sum(e["brier"] for _, _, e in scored) / len(scored)
        self.assertAlmostEqual(allb["brier_live_by_snapshot"], round(mean, 6))
        by_day: dict = {}
        for r, a, e in scored:
            by_day.setdefault((r["target_end_utc"], a), []).append(e["brier"])
        day_mean = sum(sum(v) / len(v) for v in by_day.values()) / len(by_day)
        self.assertAlmostEqual(allb["brier_live_by_target_day"], round(day_mean, 6))
        self.assertAlmostEqual(allb["difference_vs_baseline"], round(day_mean - 0.25, 6))
        self.assertGreater(allb["frozen_weekly"]["n_paired_snapshot_days"], 0)
        self.assertIn("brier_frozen_paired_by_target_day", allb["frozen_weekly"])
        self.assertEqual(set(score["by_asset"]), set(K.ASSETS))
        text = json.dumps(week)
        for banned in ("p_up", "Donh91", "c0ffee", "source_commit"):
            self.assertNotIn(banned, text)

    def test_scores_written_after_the_projection_clock_are_not_shown(self):
        self.run_week()
        early = C.public_summary(self.root, SUN + 2 * H + dt.timedelta(minutes=5))
        late = C.public_summary(self.root, MON + 3 * H)
        self.assertLess(early["all"]["n_scored_snapshot_days"], late["all"]["n_scored_snapshot_days"])

    def test_before_the_first_scoring_run_the_week_file_says_not_started(self):
        week = K.week_document(self.root, NOW + M13)
        self.assertEqual((week["score"]["status"], week["score"]["label"]),
                         ("NOT_STARTED", "research calibration, not authority"))

    def test_a_tampered_score_ledger_publishes_no_numbers(self):
        self.run_week()
        rows = self.scores()
        rows[-1]["assets"]["BTC"]["close"] = 1.0
        write_rows(self.score_file(), rows)
        week = K.week_document(self.root, MON + 3 * H)
        self.assertEqual(week["score"]["status"], "INVALID")
        self.assertNotIn("all", week["score"])

    def test_cli_remember_scores_in_the_same_run_and_the_pages_build_writes_no_score(self):
        out = self.root / "out" / "kompas-live.json"
        with redirect_stdout(io.StringIO()):
            K.main(["--repo-root", str(self.root), "--latest-json", "", "--output", str(out),
                    "--now", K.iso(NOW + M13)])
        self.assertFalse((self.root / C.SCORE_DIR).exists())  # Pages (no --remember) never writes a score
        for clock in (NOW + M13, SUN + 2 * H):
            fake = mock.Mock(wraps=dt.datetime)
            fake.now.return_value = clock
            buf = io.StringIO()
            with mock.patch.object(K.dt, "datetime", fake), redirect_stdout(buf), redirect_stderr(io.StringIO()):
                self.assertEqual(K.main(["--repo-root", str(self.root), "--latest-json", "", "--output", str(out),
                                         "--remember", "--source-commit", "abc123"]), 0)
            summary = json.loads(buf.getvalue())
            self.assertEqual(summary["calibration"]["calibration"], "OK")
        self.assertTrue((self.root / C.FLOOR_PATH).is_file())
        self.assertGreater(len(self.scores()), 0)


if __name__ == "__main__":
    unittest.main()

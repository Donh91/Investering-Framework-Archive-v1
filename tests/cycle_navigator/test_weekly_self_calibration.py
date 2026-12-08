"""CN repair item 2: weekly self-calibration artifact (backward step), red-first acceptance tests.

Source: Bridge CN-CALIBRATION-LOOP-AUDIT-20261203 §7 item 2; owner decision 2026-12-03 (80% nominal
daily-band close coverage per asset). The W46 and W48 replays read the committed frozen issues and the
committed hourly CSVs; they are development replays of the scorer, not new public scores (the publisher
scores prospectively only, first scored week 2026-W49 inside the W50 issue).
"""
from __future__ import annotations

import copy
import csv
import hashlib
import json
import shutil
import unittest
from datetime import datetime, timezone
from pathlib import Path

from scripts.cycle_navigator import weekly_self_calibration as sc
from scripts.cycle_navigator.weekly_offline_issuer import build_offline_value

ROOT = Path(__file__).resolve().parents[2]
WEEKLY = ROOT / "05_CYCLE_NAVIGATOR/weekly/2026"
W48_AS_OF = datetime(2026, 11, 30, 9, 9, 47, tzinfo=timezone.utc)   # W49 issue clock (#37)
W46_AS_OF = datetime(2026, 11, 16, 8, 35, 53, tzinfo=timezone.utc)  # W47 issue clock (#35)


def prior_package(week: int) -> dict:
    """The frozen issue for ``week`` exactly as the publisher loads it (standalone freeze wins)."""
    root = WEEKLY / f"W{week:02d}"
    package = json.loads((root / "CYCLE_NAVIGATOR_MACHINE_PACKAGE.json").read_text())
    package["forecast_freeze"] = json.loads((root / "CYCLE_NAVIGATOR_FORECAST_FREEZE.json").read_text())
    return package


def copy_inputs(dst: Path, scored_week: int) -> None:
    """Copy only the committed inputs the scorer reads into a scratch repository root."""
    monday = datetime.fromisocalendar(2026, scored_week, 1)
    for offset in range(7):
        day = datetime.fromordinal(monday.toordinal() + offset)
        rel = Path(f"03_DAILY_CAPTURE_LOGS/hourly/{day:%Y/%m/%Y-%m-%d}.csv")
        (dst / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / rel, dst / rel)
    for week in (scored_week - 1, scored_week):
        rel = Path(f"03_DAILY_CAPTURE_LOGS/weekly/2026/W{week:02d}.json")
        (dst / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / rel, dst / rel)


def rewrite_csv(path: Path, edit) -> None:
    with path.open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        fields = reader.fieldnames
        rows = [row for row in reader]
    rows = [r for r in (edit(row) for row in rows) if r is not None]
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def frac(block: dict) -> str:
    return "%d/%d" % (block["hits"], block["n"])


class W48ReplayTest(unittest.TestCase):
    """Spec: replay the W48 freeze against the W48 hourly CSVs."""

    @classmethod
    def setUpClass(cls):
        cls.cal = sc.score_week(ROOT, prior_package=prior_package(48), scored_year=2026, scored_week=48,
                                as_of=W48_AS_OF)

    def test_status_and_identity(self):
        self.assertEqual(self.cal["contract"], sc.CONTRACT)
        self.assertEqual(self.cal["public_migration"], "CN_PUBLIC_SELF_CALIBRATION_v1")
        self.assertEqual(self.cal["status"], "SCORED")
        self.assertEqual(self.cal["scored_week"], "2026-W48")
        self.assertEqual(self.cal["scored_issue_number"], 36)
        self.assertEqual(self.cal["scored_issue_clock_utc"], "2026-11-23T09:46:18Z")
        self.assertEqual(self.cal["nominal_daily_close_coverage"], 0.8)

    def test_daily_close_in_band_below_floor_above_ceiling_full_day(self):
        btc, eth = (self.cal["assets"][a]["daily"]["summary"] for a in ("BTC", "ETH"))
        self.assertEqual(frac(btc["close_in_band"]), "6/7")
        self.assertEqual(frac(eth["close_in_band"]), "4/7")
        self.assertEqual(frac(btc["close_below_floor"]), "1/7")
        self.assertEqual(frac(eth["close_below_floor"]), "3/7")
        self.assertEqual(frac(btc["close_above_ceiling"]), "0/7")
        self.assertEqual(frac(eth["close_above_ceiling"]), "0/7")
        self.assertEqual(frac(btc["full_day_contained"]), "1/7")
        self.assertEqual(frac(eth["full_day_contained"]), "1/7")
        for block in (btc, eth):
            self.assertEqual(block["close_in_band"]["untestable"], 0)
            self.assertEqual(block["close_in_band"]["nominal"], 0.8)

    def test_btc_weekly_band_not_contained_upper_miss(self):
        band = self.cal["assets"]["BTC"]["weekly_band"]["full_week"]
        self.assertEqual(band["status"], "NOT_CONTAINED")
        self.assertEqual(round(band["upper_miss_pct_of_anchor"], 2), 3.81)
        self.assertEqual(band["lower_miss_pct_of_anchor"], 0.0)
        self.assertEqual(band["hours_admitted"], 168)
        self.assertEqual(band["hourly_closes_inside"], {"hits": 165, "n": 168, "untestable": 0})
        # The reused deterministic baseline scorer, fed the same frozen CN band and the completed weekly pack, agrees.
        cross = self.cal["assets"]["BTC"]["weekly_band"]["score_baseline_cross_check"]
        self.assertEqual(cross["status"], "SCORED")
        self.assertIs(cross["full_range_contained"], False)
        self.assertIs(cross["agrees_with_hourly_csv"], True)

    def test_one_to_three_day_down_call_hit(self):
        call = self.cal["call_1_3d"]
        self.assertEqual(call["call"], "DOWN")
        self.assertEqual(call["result"], "HIT")
        self.assertEqual(round(call["assets"]["BTC"]["realised_change_pct"], 2), -1.33)
        self.assertEqual(round(call["assets"]["ETH"]["realised_change_pct"], 2), -1.84)
        # The persistence comparator is the issuer's own rule here, so it is disclosed as identical, not as skill.
        self.assertIs(call["persistence_identical_to_call"], True)

    def test_trough_claim_day4_vs_day6_miss(self):
        trough = self.cal["assets"]["BTC"]["direction"]["trough"]
        self.assertEqual(trough["claimed_day"], 4)
        self.assertEqual(trough["realised_day"], 6)
        self.assertEqual(trough["result"], "MISS")

    def test_render_states_migration_and_never_claims_calibration(self):
        text = "\n".join(sc.render_prior_week_section(self.cal))
        self.assertIn("## Prior week, scored (CN_PUBLIC_SELF_CALIBRATION_v1)", text)
        self.assertIn("6/7", text)
        self.assertIn("80%", text)
        self.assertNotRegex(text.lower(), r"overall precision\s*:|structural score\s*:")
        self.assertNotIn("UNAVAILABLE", text)


class W46ReplayTest(unittest.TestCase):
    """Spec: replay W46 weekly-floor breaches."""

    @classmethod
    def setUpClass(cls):
        cls.cal = sc.score_week(ROOT, prior_package=prior_package(46), scored_year=2026, scored_week=46,
                                as_of=W46_AS_OF)

    def test_weekly_floor_daily_close_breach_dates(self):
        for asset in ("BTC", "ETH"):
            weekly = self.cal["assets"][asset]["floors"]["weekly_floor"]
            self.assertEqual(weekly["daily_close"]["status"], "BREACHED", asset)
            self.assertEqual(weekly["daily_close"]["breach_dates"], ["2026-11-13", "2026-11-14", "2026-11-15"], asset)

    def test_first_btc_hourly_close_breach(self):
        hourly = self.cal["assets"]["BTC"]["floors"]["weekly_floor"]["hourly_close"]
        self.assertEqual(hourly["status"], "BREACHED")
        self.assertEqual(hourly["first_breach"], {"candle_open_utc": "2026-11-13T00:00:00Z", "close": 71124.19})


class PointInTimeTest(unittest.TestCase):
    def setUp(self):
        import tempfile
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        copy_inputs(self.root, 48)

    def tearDown(self):
        self._tmp.cleanup()

    def score(self, package=None, as_of=W48_AS_OF):
        return sc.score_week(self.root, prior_package=prior_package(48) if package is None else package,
                             scored_year=2026,
                             scored_week=48, as_of=as_of)

    def test_scratch_copy_reproduces_repository_replay(self):
        self.assertEqual(sc.canonical(self.score()),
                         sc.canonical(sc.score_week(ROOT, prior_package=prior_package(48), scored_year=2026,
                                                    scored_week=48, as_of=W48_AS_OF)))

    def test_missing_daily_close_hour_is_untestable_never_a_pass(self):
        before = self.score()
        day = before["assets"]["BTC"]["daily"]["days"][1]
        self.assertEqual(day["close_position"], "IN_BAND")  # 2026-11-24 closes inside its band with full data
        rewrite_csv(self.root / "03_DAILY_CAPTURE_LOGS/hourly/2026/11/2026-11-24.csv",
                    lambda row: None if row["timestamp_utc"] == "2026-11-24T23:00:00Z" else row)
        after = self.score()
        day = after["assets"]["BTC"]["daily"]["days"][1]
        self.assertEqual(day["state"], "UNTESTABLE")
        self.assertEqual(day["reason"], "ROW_MISSING")
        self.assertNotIn("close_position", day)
        summary = after["assets"]["BTC"]["daily"]["summary"]["close_in_band"]
        self.assertEqual((summary["hits"], summary["n"], summary["untestable"]), (5, 6, 1))
        self.assertEqual(after["status"], "PARTIAL")
        # W48 had no weekly-floor daily-close breach: with a missing close that is UNTESTABLE, not NOT_BREACHED.
        self.assertEqual(before["assets"]["BTC"]["floors"]["weekly_floor"]["daily_close"]["status"], "NOT_BREACHED")
        self.assertEqual(after["assets"]["BTC"]["floors"]["weekly_floor"]["daily_close"]["status"], "UNTESTABLE")
        self.assertIn("UNTESTABLE", "\n".join(sc.render_prior_week_section(after)))

    def test_missing_intraday_hour_makes_full_day_and_weekly_containment_untestable(self):
        before = self.score()
        contained = [d["day"] for d in before["assets"]["BTC"]["daily"]["days"] if d.get("full_day") == "CONTAINED"]
        self.assertEqual(len(contained), 1)
        day_index = contained[0] - 1
        date = before["assets"]["BTC"]["daily"]["days"][day_index]["date"]
        stamp = date + "T05:00:00Z"
        rewrite_csv(self.root / f"03_DAILY_CAPTURE_LOGS/hourly/2026/11/{date}.csv",
                    lambda row: None if row["timestamp_utc"] == stamp else row)
        # A weekly band so wide it is contained with every hour present.
        wide = copy.deepcopy(prior_package(48))
        wide["forecast_freeze"].update({"btc_range_low": 1.0, "btc_range_high": 10_000_000.0})
        full = sc.score_week(ROOT, prior_package=wide, scored_year=2026, scored_week=48, as_of=W48_AS_OF)
        self.assertEqual(full["assets"]["BTC"]["weekly_band"]["full_week"]["status"], "CONTAINED")
        after = self.score(package=wide)
        self.assertEqual(after["assets"]["BTC"]["daily"]["days"][day_index]["full_day"], "UNTESTABLE")
        band = after["assets"]["BTC"]["weekly_band"]["full_week"]
        self.assertEqual(band["status"], "UNTESTABLE")
        self.assertEqual(band["hours_admitted"], 167)
        self.assertEqual(band["missing_or_excluded_hours"], [{"candle_open_utc": stamp, "reason": "ROW_MISSING"}])

    def test_row_captured_after_run_is_excluded(self):
        rewrite_csv(self.root / "03_DAILY_CAPTURE_LOGS/hourly/2026/11/2026-11-24.csv",
                    lambda row: {**row, "source_window_end_utc": "2026-11-30T10:00:00Z"}
                    if row["timestamp_utc"] == "2026-11-24T23:00:00Z" else row)
        after = self.score()
        day = after["assets"]["BTC"]["daily"]["days"][1]
        self.assertEqual(day["state"], "UNTESTABLE")
        self.assertEqual(day["reason"], "ROW_CAPTURED_AFTER_AS_OF")
        # The same file at a later run clock admits the row again.
        later = self.score(as_of=datetime(2026, 11, 30, 10, 0, tzinfo=timezone.utc))
        self.assertEqual(later["assets"]["BTC"]["daily"]["days"][1]["state"], "OBSERVED")
        # A run before the week ended cannot know the Sunday close.
        early = self.score(as_of=datetime(2026, 11, 29, 23, 30, tzinfo=timezone.utc))
        sunday = early["assets"]["BTC"]["daily"]["days"][6]
        self.assertEqual(sunday["state"], "UNTESTABLE")
        self.assertEqual(sunday["reason"], "CANDLE_NOT_CLOSED_AT_AS_OF")
        self.assertEqual(early["assets"]["BTC"]["direction"]["trough"]["result"], "UNTESTABLE")

    def test_rerun_is_byte_identical_and_persist_is_noop(self):
        first, second = sc.canonical(self.score()), sc.canonical(self.score())
        self.assertEqual(first, second)
        cal, entry = sc.publish_for_issue(self.root, prior_package=prior_package(48), completed_year=2026,
                                          completed_week=48, as_of_utc="2026-11-30T09:09:47Z",
                                          enforce_prospective_start=False)
        path = self.root / entry["path"]
        self.assertEqual(entry["path"], "05_CYCLE_NAVIGATOR/self_calibration/2026/W48.json")
        self.assertEqual(entry["persistence"], "CREATED")
        self.assertEqual(path.read_bytes(), first)
        self.assertEqual(entry["sha256"], hashlib.sha256(first).hexdigest())
        again, entry2 = sc.publish_for_issue(self.root, prior_package=prior_package(48), completed_year=2026,
                                             completed_week=48, as_of_utc="2026-11-30T09:09:47Z",
                                             enforce_prospective_start=False)
        self.assertEqual(entry2["persistence"], "NOOP_IDENTICAL")
        self.assertEqual(path.read_bytes(), first)

    def test_existing_different_artifact_is_retained_not_rewritten(self):
        path = self.root / "05_CYCLE_NAVIGATOR/self_calibration/2026/W48.json"
        path.parent.mkdir(parents=True)
        original = sc.canonical({"contract": sc.CONTRACT, "status": "UNAVAILABLE", "reason": "EARLIER"})
        path.write_bytes(original)
        cal, entry = sc.publish_for_issue(self.root, prior_package=prior_package(48), completed_year=2026,
                                          completed_week=48, as_of_utc="2026-11-30T09:09:47Z",
                                          enforce_prospective_start=False)
        self.assertEqual(entry["persistence"], "RETAINED_EXISTING_REWRITE_CONFLICT")
        self.assertEqual(path.read_bytes(), original)
        self.assertEqual(cal["reason"], "EARLIER")

    def test_missing_input_is_unavailable_with_reason_never_faked(self):
        (self.root / "03_DAILY_CAPTURE_LOGS/weekly/2026/W47.json").unlink()
        cal = self.score()
        self.assertEqual(cal["status"], "UNAVAILABLE")
        self.assertEqual(cal["reason"], "ANCHOR_WEEK_PACK_UNAVAILABLE")
        self.assertNotIn("assets", cal)
        self.assertEqual(sc.render_prior_week_section(cal)[-1], "UNAVAILABLE: ANCHOR_WEEK_PACK_UNAVAILABLE")
        wrong = copy.deepcopy(prior_package(47))
        cal = self.score(package=wrong)
        self.assertEqual((cal["status"], cal["reason"]), ("UNAVAILABLE", "PRIOR_FREEZE_WEEK_MISMATCH"))
        cal = self.score(package={})
        self.assertEqual((cal["status"], cal["reason"]), ("UNAVAILABLE", "PRIOR_ISSUE_UNAVAILABLE"))
        self.assertEqual(sc.render_prior_week_section(None)[-1], "UNAVAILABLE: SELF_CALIBRATION_NOT_PRODUCED")

    def test_scorer_exception_never_blocks_publication(self):
        cal, entry = sc.publish_for_issue(self.root, prior_package={"forecast_freeze": 7}, completed_year=2026,
                                          completed_week=49, as_of_utc="not-a-clock")
        self.assertEqual(cal["status"], "UNAVAILABLE")
        self.assertEqual(cal["reason"], "AS_OF_INVALID")
        self.assertEqual(entry["status"], "UNAVAILABLE")

    def test_prospective_start_is_w49(self):
        self.assertEqual(sc.FIRST_SCORED_WEEK, (2026, 49))
        cal, entry = sc.publish_for_issue(self.root, prior_package=prior_package(48), completed_year=2026,
                                          completed_week=48, as_of_utc="2026-11-30T09:09:47Z")
        self.assertIsNone(cal)
        self.assertIsNone(entry)
        self.assertFalse((self.root / "05_CYCLE_NAVIGATOR/self_calibration").exists())


class AdditiveOnlyGuardTest(unittest.TestCase):
    """Spec kill/rollback: no existing byte may change in the public score files or historical scorecards."""

    PROTECTED_GLOBS = ("05_CYCLE_NAVIGATOR/public_scorecards/**/*",
                       "05_CYCLE_NAVIGATOR/site/history-scoreboard.json",
                       "05_CYCLE_NAVIGATOR/weekly/*/*/CYCLE_NAVIGATOR_SCORECARD.json")

    def protected(self, root: Path) -> dict[str, str]:
        out = {}
        for pattern in self.PROTECTED_GLOBS:
            for path in sorted(root.glob(pattern)):
                if path.is_file():
                    out[str(path.relative_to(root))] = hashlib.sha256(path.read_bytes()).hexdigest()
        return out

    def test_publish_writes_only_its_own_artifact(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            copy_inputs(root, 48)
            for pattern in self.PROTECTED_GLOBS:
                for path in ROOT.glob(pattern):
                    if path.is_file():
                        rel = path.relative_to(ROOT)
                        (root / rel).parent.mkdir(parents=True, exist_ok=True)
                        shutil.copyfile(path, root / rel)
            before_protected = self.protected(root)
            self.assertGreater(len(before_protected), 10)
            self.assertIn("05_CYCLE_NAVIGATOR/site/history-scoreboard.json", before_protected)
            before_all = {str(p.relative_to(root)) for p in root.rglob("*") if p.is_file()}
            sc.publish_for_issue(root, prior_package=prior_package(48), completed_year=2026, completed_week=48,
                                 as_of_utc="2026-11-30T09:09:47Z", enforce_prospective_start=False)
            self.assertEqual(self.protected(root), before_protected)
            self.assertEqual(self.protected(ROOT), before_protected)
            after_all = {str(p.relative_to(root)) for p in root.rglob("*") if p.is_file()}
            self.assertEqual(after_all - before_all, {"05_CYCLE_NAVIGATOR/self_calibration/2026/W48.json"})
            self.assertEqual(before_all - after_all, set())

    def test_scorer_never_writes_outside_its_own_directory(self):
        source = (ROOT / "scripts/cycle_navigator/weekly_self_calibration.py").read_text()
        self.assertEqual(source.count("write_bytes("), 1)
        for forbidden in ("public_scorecards", "history-scoreboard", "CYCLE_NAVIGATOR_SCORECARD", "write_text(",
                          "open(\"w", "open('w", "GITHUB_TOKEN", "GH_TOKEN", "subprocess", "urllib", "requests"):
            self.assertNotIn(forbidden, source)


class IssuerAndPublisherWiringTest(unittest.TestCase):
    def test_issuer_renders_section_only_when_supplied_and_forecast_bytes_unchanged(self):
        from tests.cycle_navigator.test_weekly_offline_issuer import fixtures
        context, baseline, prior = fixtures()
        plain = build_offline_value(context, baseline, prior, 2026, 46, 34, 33)
        self.assertNotIn("Prior week, scored", plain["readable_markdown"])
        cal = sc.score_week(ROOT, prior_package=prior_package(48), scored_year=2026, scored_week=48, as_of=W48_AS_OF)
        context2 = dict(context, prior_week_self_calibration=cal)
        value = build_offline_value(context2, baseline, prior, 2026, 46, 34, 33)
        for key in ("readable_markdown", "x_ready_markdown"):
            self.assertIn("## Prior week, scored (CN_PUBLIC_SELF_CALIBRATION_v1)", value[key])
            self.assertTrue(value[key].startswith(plain[key]))
        self.assertEqual(value["readable_markdown"], value["x_ready_markdown"])
        for key in ("forecast_freeze", "decision_projection", "evaluation", "status", "status_reason_codes"):
            self.assertEqual(value[key], plain[key])
        unavailable = build_offline_value(dict(context, prior_week_self_calibration=None), baseline, prior,
                                          2026, 46, 34, 33)
        self.assertIn("UNAVAILABLE: SELF_CALIBRATION_NOT_PRODUCED", unavailable["readable_markdown"])

    def test_publisher_scores_after_baseline_step_before_issuance_and_binds_manifest(self):
        source = (ROOT / "scripts/cycle_navigator/build_weekly_cycle_navigator.py").read_text()
        score_step = source.index("prior_range_score_persistence = \"CREATED\"")
        call = source.index("self_calibration, self_calibration_entry = publish_self_calibration(")
        context = source.index("    context = {\n")
        issue = source.index("value = build_offline_value(context, range_forecast, prev_machine,")
        manifest = source.index("source_manifest[\"weekly_self_calibration\"] = self_calibration_entry")
        package = source.index("\"source_manifest_sha256\": sha256_bytes(canonical_bytes(source_manifest))")
        self.assertLess(score_step, call)
        self.assertLess(call, context)
        self.assertLess(context, source.index("context[\"prior_week_self_calibration\"] = self_calibration"))
        self.assertLess(source.index("context[\"prior_week_self_calibration\"] = self_calibration"), issue)
        self.assertLess(manifest, package)
        self.assertIn("as_of_utc=slot", source)
        self.assertIn("self_calibration_section_missing", source)



class WorkflowSelfCalibrationWiringTest(unittest.TestCase):
    def test_self_calibration_is_staged_before_commit(self):
        workflow = (ROOT / ".github/workflows/cycle-navigator-weekly-publication.yml").read_text()
        guard = "if [ -d 05_CYCLE_NAVIGATOR/self_calibration ]; then"
        stage = "git add 05_CYCLE_NAVIGATOR/self_calibration"
        self.assertIn(guard, workflow)
        self.assertIn(stage, workflow)
        self.assertLess(workflow.index(guard), workflow.index(stage))
        self.assertLess(workflow.index(stage), workflow.index("git diff --cached --quiet"))

    def test_self_calibration_is_read_back_for_completed_source_week(self):
        workflow = (ROOT / ".github/workflows/cycle-navigator-weekly-publication.yml").read_text()
        readback = workflow.split("Durable readback of complete Cycle Navigator package", 1)[1]
        artifact = "self_calibration=Path('05_CYCLE_NAVIGATOR/self_calibration')/str(value['completed_source_year'])/f\"W{int(value['completed_source_week']):02d}.json\""
        self.assertIn(artifact, readback)
        self.assertIn("if self_calibration.exists():\n              paths.append(self_calibration)", readback)
        self.assertLess(readback.index(artifact), readback.index("rows=[]"))
        self.assertLess(readback.index("paths.append(self_calibration)"), readback.index("origin/main:{path}"))


if __name__ == "__main__":
    unittest.main()

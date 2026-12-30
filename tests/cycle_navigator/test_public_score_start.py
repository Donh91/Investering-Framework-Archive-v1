"""First eligible UTC hour is fixed by the issue, not selected during a rebuild."""
import hashlib
import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts.cycle_navigator import build_public_live_precision as live
from scripts.cycle_navigator import materialize_public_scorecard as scorecard
from scripts.cycle_navigator import validate_internal_precision as internal
from scripts.cycle_navigator import build_internal_precision as producer


def original(week):
    path = Path("05_CYCLE_NAVIGATOR/weekly/2026") / f"W{week}" / live.RECEIPT
    return json.loads(path.read_text())


class TestPublicScoreStart(unittest.TestCase):
    def test_real_receipts_including_migration_and_corrected_monday(self):
        for week in range(40, 52):
            receipt = original(week)
            bounds = live.window_bounds(2026, week)
            for window, (start, _) in bounds.items():
                with self.subTest(week=week, window=window):
                    expected = start
                    if week > 40 and window == "day_1_2":
                        expected = live.parse_utc(receipt["scoring_valid_from_utc"])
                    self.assertEqual(live.scoring_start_for_window(receipt, window, start), expected)

    def test_no_downgrade_or_shift(self):
        start = live.window_bounds(2026, 51)["day_1_2"][0]
        receipt = original(51)
        for key, values in {
            "score_window_policy": [None, "", "LEGACY_WEEK_BOUNDARY_v1", "UNKNOWN"],
            "scoring_valid_from_utc": [None, "2026-12-14T00:00:00Z", "2026-12-14T11:29:04Z",
                                       "2026-12-14T12:01:00Z", "2026-12-15T00:00:00Z"],
            "frozen_unix": [None, True, 0, "1797247744", 1797247744.5, 10**30],
        }.items():
            for value in values:
                changed = dict(receipt)
                if value is None:
                    changed.pop(key)
                else:
                    changed[key] = value
                with self.subTest(key=key, value=value), self.assertRaises(SystemExit):
                    live.scoring_start_for_window(changed, "day_1_2", start)

    def test_exact_hour_and_one_second_later(self):
        start = datetime(2026, 10, 5, tzinfo=timezone.utc)
        for second in (0, 1):
            issued = start + timedelta(hours=6, seconds=second)
            expected = start + timedelta(hours=6 + second)
            receipt = dict(original(41), frozen_unix=int(issued.timestamp()),
                           scoring_valid_from_utc=live.fmt_iso(expected))
            self.assertEqual(live.scoring_start_for_window(receipt, "day_1_2", start), expected)

    def test_fraction_after_boundary_cannot_admit_an_already_started_hour(self):
        start = live.window_bounds(2026, 46)["day_1_2"][0]
        receipt = original(46)
        receipt["frozen_unix"] = int((start + timedelta(hours=10)).timestamp())
        receipt["daily_product_acceptance"]["issued_at_utc"] = "2026-11-09T10:00:00.000001Z"
        self.assertEqual(live.scoring_start_for_window(receipt, "day_1_2", start), start + timedelta(hours=11))
        receipt["scoring_valid_from_utc"] = "2026-11-09T10:00:00Z"
        with self.assertRaises(SystemExit):
            live.scoring_start_for_window(receipt, "day_1_2", start)

    def test_rollover_shared_hourly_reader(self):
        self.assertIs(live.load_hourly_rows, scorecard.load_hourly_rows)
        for year, week in ((2026, 52), (2026, 53), (2027, 1), (2026, 1)):
            with self.subTest(year=year, week=week), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                monday = date.fromisocalendar(year, week, 1)
                for offset in range(7):
                    day = monday + timedelta(days=offset)
                    path = root / "03_DAILY_CAPTURE_LOGS/hourly" / str(day.year) / f"{day}.csv"
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_text("timestamp_utc,spot_status\n" + "".join(
                        f"{day}T{h:02d}:00:00Z,PASS\n" for h in range(24)))
                expected = 168
                for load in (live.load_hourly_rows, scorecard.load_hourly_rows):
                    self.assertEqual(len(load(root, year, week)), expected)
                if (year, week) == (2026, 53):
                    next_year = root / "03_DAILY_CAPTURE_LOGS/hourly/2027"
                    for path in next_year.glob("*.csv"):
                        path.unlink()
                    for load in (live.load_hourly_rows, scorecard.load_hourly_rows):
                        self.assertEqual(len(load(root, year, week)), 96)

    def test_hourly_reader_exact_grid_and_duplicates(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "03_DAILY_CAPTURE_LOGS/hourly/2026/2026-12-28.csv"
            path.parent.mkdir(parents=True)
            header = "timestamp_utc,spot_status\n"
            valid = "2026-12-28T00:00:00.0000000Z,PASS\n"
            path.write_text(header + valid + "2026-12-28T02:00:00+01:00,OK\n"
                            + "2026-12-28T00:00:00Z,FAIL\n")
            self.assertEqual(len(scorecard.load_hourly_rows(root, 2026, 53)), 2)
            for invalid in (
                valid, "2026-12-28T01:00:00+01:00,PASS\n",
                "2026-12-28T00:30:00Z,PASS\n",
                "2026-12-28T02:00:00.0000001Z,PASS\n",
                "2026-12-28T03:00:00+01:00:00.0000001,PASS\n",
            ):
                with self.subTest(invalid=invalid):
                    path.write_text(header + valid + invalid)
                    with self.assertRaisesRegex(SystemExit, "duplicate_or_off_grid"):
                        scorecard.load_hourly_rows(root, 2026, 53)

    def test_completed_source_year_and_predecessor_identity(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cn = root / "05_CYCLE_NAVIGATOR"
            pointer_path = cn / "LATEST_CYCLE_NAVIGATOR_POINTER.json"
            binding = cn / "weekly/2026/W53/CYCLE_NAVIGATOR_PUBLIC_SERIES_BINDING.json"
            binding.parent.mkdir(parents=True)
            binding.write_text(json.dumps({"public_issue_number": 40, "machine_issue_number": 41,
                                           "forecast_week": "2026-W53"}))
            pointer = dict(iso_year=2027, iso_week=1, completed_source_year=2026,
                           completed_source_week=53, week_dir="05_CYCLE_NAVIGATOR/weekly/2027/W01")
            with patch("sys.argv", ["scorecard", "--repo-root", str(root)]):
                pointer_path.write_text(json.dumps(pointer))
                # Binding reached on the prior ISO year (fixture intentionally has no freeze).
                with self.assertRaisesRegex(SystemExit, "public_market_structure_prior_freeze_missing"):
                    scorecard.main()
                pointer_path.write_text(json.dumps({**pointer, "completed_source_week": 52}))
                with self.assertRaisesRegex(SystemExit, "public_scorecard_completed_week_identity_mismatch"):
                    scorecard.main()
                pointer_path.write_text(json.dumps(pointer))
                binding.write_text(json.dumps({"public_issue_number": 40, "machine_issue_number": 41,
                                               "forecast_week": "2026-W52"}))
                with self.assertRaisesRegex(SystemExit, "public_binding_forecast_week_mismatch"):
                    scorecard.main()

    def test_internal_validator_completed_year_and_ledger_scope(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cn = root / "05_CYCLE_NAVIGATOR"
            pointer_path = cn / "LATEST_CYCLE_NAVIGATOR_POINTER.json"
            current = cn / "weekly/2027/W01"
            prior = cn / "weekly/2026/W53/CYCLE_NAVIGATOR_FORECAST_FREEZE.json"
            decoy = cn / "weekly/2027/W53/CYCLE_NAVIGATOR_FORECAST_FREEZE.json"
            ledger = cn / "track_record/CN_INTERNAL_PARAMETER_LEDGER.jsonl"
            def put(path, value):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(json.dumps(value) + "\n")
            pointer = dict(week_dir="05_CYCLE_NAVIGATOR/weekly/2027/W01", iso_year=2027, iso_week=1,
                           completed_source_year=2026, completed_source_week=53, issue_number=2)
            freeze = dict(btc_range_low=100, btc_range_high=110)
            put(pointer_path, pointer)
            public_freeze = current / "CYCLE_NAVIGATOR_FORECAST_FREEZE.json"
            put(public_freeze, freeze)
            freeze_sha = hashlib.sha256(public_freeze.read_bytes()).hexdigest()
            put(current / "CYCLE_NAVIGATOR_INTERNAL_PRECISION_FREEZE.json", {
                "source_public_freeze_sha256": freeze_sha,
                "claims": [{"claim_id": "C1", "source_parameter_id": "btc_range"}],
            })
            score = dict(completed_iso_year=2026, completed_iso_week=53, issue_scored=1,
                         parameter_scores=[dict(parameter_id="btc_range", status="SUPPORTED", score=100)],
                         mature_parameter_count=1, accounted_parameter_count=1, mature_coverage_pct=100,
                         family_scores={})
            score_path = current / "CYCLE_NAVIGATOR_INTERNAL_PRECISION_SCORECARD.json"
            put(score_path, score)
            (current / "CYCLE_NAVIGATOR_INTERNAL_PRECISION_BOX.md").write_text(
                "Weekly structural Regime ETH/BTC Breadth Rotation Altseason D1–2 D3–4 D5–7 Self-critique\n")
            (current / "CYCLE_NAVIGATOR_INTERNAL.md").write_text("synthetic\n")
            put(cn / "track_record/CN_INTERNAL_PRECISION_LEDGER.jsonl", {"score_key": "Y2026-W53-CN1"})
            param = dict(claim_id="c", completed_iso_year=2026, completed_iso_week=53, issue_scored=1,
                         source_prior_public_freeze_sha256=freeze_sha)
            put(ledger, param)
            put(prior, freeze)
            with patch("sys.argv", ["internal", "--repo-root", str(root)]):
                internal.main()
                prior.unlink()
                put(decoy, freeze)
                with self.assertRaisesRegex(SystemExit, "INTERNAL_PRECISION_PRIOR_FREEZE_MISSING"):
                    internal.main()
                put(prior, freeze)
                put(score_path, {**score, "completed_iso_year": 2027})
                with self.assertRaisesRegex(SystemExit, "INTERNAL_PRECISION_SCORE_WEEK_IDENTITY_MISMATCH"):
                    internal.main()
                put(score_path, score)
                put(ledger, {**param, "completed_iso_year": 2027})
                with self.assertRaisesRegex(SystemExit, "INTERNAL_PRECISION_PARAMETER_LEDGER_WEEK_COVERAGE_MISMATCH"):
                    internal.main()
                put(ledger, param)
                put(pointer_path, {**pointer, "completed_source_year": 2027})
                with self.assertRaisesRegex(SystemExit, "INTERNAL_PRECISION_WEEK_IDENTITY_MISMATCH"):
                    internal.main()

    def test_internal_producer_original_evaluation_identity(self):
        freeze = dict(btc_range_low=100, btc_range_high=110)
        rows = [dict(parameter_id="btc_range", status="SUPPORTED", score=100, evidence="synthetic")]
        score = dict(completed_iso_year=2026, completed_iso_week=53, issue_scored=1,
                     parameter_scores=rows)
        machine = dict(evaluation=dict(parameter_scores=rows))
        self.assertEqual(producer.score_rows_from_public(
            machine, score, freeze, 53, completed_year=2026)[0][0]["parameter_id"], "btc_range")
        for supplied_machine, supplied_score, error in (
            (machine, {**score, "completed_iso_year": 2027}, "PUBLIC_SCORE_WEEK_IDENTITY_MISMATCH"),
            (machine, {**score, "completed_iso_week": 52}, "PUBLIC_SCORE_WEEK_IDENTITY_MISMATCH"),
            (dict(evaluation=dict(parameter_scores=rows, completed_iso_year=2027)), score,
             "MACHINE_WEEK_IDENTITY_MISMATCH"),
            (dict(evaluation=dict(parameter_scores=[{**rows[0], "evidence": "changed"}])), score,
             "PUBLIC_MACHINE_SCORE_ROWS_MISMATCH"),
        ):
            with self.subTest(error=error), self.assertRaisesRegex(SystemExit, error):
                producer.score_rows_from_public(supplied_machine, supplied_score, freeze, 53, completed_year=2026)

        # Original W37 migration pins are a historical exception, not a future fallback.
        cn = Path("05_CYCLE_NAVIGATOR/weekly/2026")
        legacy = cn / "W38"
        pointer_raw = (legacy / "CYCLE_NAVIGATOR_DELIVERY_POINTER.json").read_bytes()
        raw_inputs = ((legacy / "CYCLE_NAVIGATOR_MACHINE_PACKAGE.json").read_bytes(),
                      (legacy / "CYCLE_NAVIGATOR_SCORECARD.json").read_bytes(),
                      (cn / "W37/CYCLE_NAVIGATOR_FORECAST_FREEZE.json").read_bytes())
        old_pointer = json.loads(pointer_raw)
        old_machine, old_score, prior = map(json.loads, raw_inputs)
        self.assertEqual(internal.completed_pointer_identity(old_pointer, pointer_raw=pointer_raw), (2026, 37))
        self.assertEqual(len(producer.score_rows_from_public(old_machine, old_score, prior, 37,
                                                           completed_year=2026, legacy_raw_inputs=raw_inputs)[0]), 7)
        for changed in (pointer_raw + b" ", None):
            with self.assertRaisesRegex(SystemExit, "INTERNAL_PRECISION_WEEK_IDENTITY_MISMATCH"):
                internal.completed_pointer_identity(old_pointer, pointer_raw=changed)
        for index in range(3):
            changed = tuple(raw + b" " if i == index else raw for i, raw in enumerate(raw_inputs))
            self.assertEqual(tuple(map(json.loads, changed)), (old_machine, old_score, prior))
            with self.assertRaisesRegex(SystemExit, "INTERNAL_PRECISION_PUBLIC_SCORE_WEEK_IDENTITY_MISMATCH"):
                producer.score_rows_from_public(old_machine, old_score, prior, 37,
                                                completed_year=2026, legacy_raw_inputs=changed)
        with self.assertRaisesRegex(SystemExit, "INTERNAL_PRECISION_WEEK_IDENTITY_MISMATCH"):
            internal.completed_pointer_identity({**old_pointer, "issue_number": 999}, pointer_raw=pointer_raw)
        with self.assertRaisesRegex(SystemExit, "INTERNAL_PRECISION_PUBLIC_SCORE_WEEK_IDENTITY_MISMATCH"):
            producer.score_rows_from_public(old_machine, old_score, prior, 37, completed_year=2027,
                                                legacy_raw_inputs=raw_inputs)
        with self.assertRaisesRegex(SystemExit, "INTERNAL_PRECISION_PUBLIC_SCORE_WEEK_IDENTITY_MISMATCH"):
            producer.score_rows_from_public(old_machine, {**old_score, "issue_scored": 999}, prior, 37,
                                            completed_year=2026, legacy_raw_inputs=raw_inputs)
        with self.assertRaisesRegex(SystemExit, "INTERNAL_PRECISION_BLOCKED_PARAMETER_SCORES_MISSING"):
            producer.score_rows_from_public({}, {**old_score, "completed_iso_year": 2027}, prior, 37,
                                            completed_year=2027)

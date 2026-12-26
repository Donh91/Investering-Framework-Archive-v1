"""First eligible UTC hour is fixed by the issue, not selected during a rebuild."""
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
import unittest

from scripts.cycle_navigator import build_public_live_precision as live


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

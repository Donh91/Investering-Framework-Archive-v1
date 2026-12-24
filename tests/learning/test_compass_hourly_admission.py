import csv
import itertools
import math
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from scripts.learning import compass_outcomes as outcome


class HourlyAdmissionRegressionTests(unittest.TestCase):
    start = datetime(2026, 12, 16, 20, tzinfo=timezone.utc)
    target = datetime(2026, 12, 17, 0, tzinfo=timezone.utc)
    now = datetime(2026, 12, 17, 2, tzinfo=timezone.utc)
    fields = ["timestamp_utc", "source_window_end_utc", "spot_status", "btc_close", "eth_close", "ethbtc_close"]

    def row(self, **kw):
        return dict(timestamp_utc="2026-12-16T23:00:00Z", source_window_end_utc="2026-12-17T00:00:00Z",
                    spot_status="PASS", btc_close="105", eth_close="51", ethbtc_close="0.49", **{}) | kw

    def read_rows(self, rows, fields=None, raw=None):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            path = root / "03_DAILY_CAPTURE_LOGS/hourly/2026/12/2026-12-16.csv"
            path.parent.mkdir(parents=True)
            if raw is not None:
                path.write_text(raw)
            else:
                with path.open("w", newline="") as handle:
                    w = csv.DictWriter(handle, fieldnames=fields or self.fields, extrasaction="ignore")
                    w.writeheader()
                    w.writerows(rows)
            return outcome.load_hourly(root, self.start, self.target, as_of=self.now)

    def test_explicit_pass_or_ok(self):
        for status in ("PASS", "OK"):
            with self.subTest(status=status):
                rows = self.read_rows([self.row(spot_status=status)])
                self.assertEqual(len(rows), 1)
                self.assertEqual(outcome.closest_target(rows, self.target)["btc"], 105.0)

    def test_nonpass_or_absent_status(self):
        for status in ("DEGRADED", "FAIL", "UNKNOWN", "", "pass", "UNAVAILABLE"):
            with self.subTest(status=status):
                self.assertIsNone(outcome.closest_target(self.read_rows([self.row(spot_status=status)]), self.target))
        self.assertEqual(self.read_rows([self.row()], fields=[f for f in self.fields if f != "spot_status"]), [])

    def test_conflicting_duplicates_are_order_independent(self):
        for other in (self.row(btc_close="95"), self.row(spot_status="FAIL", btc_close="95"), self.row()):
            for rows in itertools.permutations([self.row(), other]):
                with self.subTest(rows=rows):
                    self.assertIsNone(outcome.closest_target(self.read_rows(rows), self.target))

    def test_known_bad_exact_target_does_not_override_eligible_neighbor(self):
        neighbor = self.row(timestamp_utc="2026-12-16T22:00:00Z", btc_close="97")
        rows = self.read_rows([self.row(spot_status="FAIL"), neighbor])
        self.assertEqual(outcome.closest_target(rows, self.target)["btc"], 97.0)

    def test_future_collection_cannot_conflict_with_asof_eligible_row(self):
        rows = self.read_rows([self.row(), self.row(source_window_end_utc="2026-12-17T03:00:00Z", btc_close="95")])
        self.assertEqual(outcome.closest_target(rows, self.target)["btc"], 105.0)

    def test_bad_price_cannot_be_scored_but_other_asset_survives(self):
        for value in ("NaN", "inf", "-inf", "0", "-1", "garbage", "", "1e1000"):
            with self.subTest(value=value):
                row = outcome.closest_target(self.read_rows([self.row(btc_close=value)]), self.target)
                self.assertIsNone(row["btc"])
                self.assertEqual(row["eth"], 51.0)
                self.assertIsNone(outcome.pct_change(100, row["btc"]))

    def test_no_btc_or_eth_is_not_an_outcome_target(self):
        rows = self.read_rows([self.row(btc_close="NaN", eth_close="-1")])
        self.assertIsNone(outcome.closest_target(rows, self.target))

    def test_nonfinite_or_nonpositive_returns_are_unavailable(self):
        for value in (math.nan, math.inf, -math.inf, 0, -1, True, 10**400):
            for start, end in ((value, 100), (100, value)):
                with self.subTest(value_type=type(value).__name__, start_invalid=start is value):
                    self.assertIsNone(outcome.pct_change(start, end))
        self.assertIsNone(outcome.pct_change(1e-300, 1e300))
        self.assertAlmostEqual(outcome.pct_change(100, 105), 5)
        self.assertAlmostEqual(outcome.pct_change(100, 95), -5)

    def test_duplicate_columns_and_malformed_file_fail_closed(self):
        line = "2026-12-16T23:00:00Z,2026-12-17T00:00:00Z,PASS,105,51,0.49"
        header = ",".join(self.fields)
        self.assertEqual(self.read_rows([], raw=header + ",spot_status\n" + line + ",PASS\n"), [])
        self.assertEqual(self.read_rows([], raw=header + "\n" + line + '\n"unclosed'), [])

    def test_explicit_missing_and_invalid_collection_clock(self):
        for value in ("invalid", "2026-12-16T23:59:59Z", "2026-12-17T03:00:00Z"):
            with self.subTest(value=value):
                self.assertEqual(self.read_rows([self.row(source_window_end_utc=value)]), [])


if __name__ == "__main__":
    unittest.main()

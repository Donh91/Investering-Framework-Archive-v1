"""Regression cases for the active free historical bootstrap (no network)."""
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import sqlite3
import tempfile
from types import SimpleNamespace
import unittest

ROOT = Path(__file__).resolve().parents[2]
PATH = ROOT / "scripts/historical_lab/free_altseason_bootstrap_resilient.py"
spec = spec_from_file_location("historical_lab_resilient", PATH)
lab = module_from_spec(spec)
spec.loader.exec_module(lab)
HOUR = lab.HOUR_MS

def build(times, windows):
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE bars (symbol, ts, close, quote_volume, trades, taker_buy_quote)")
    for symbol in ("LUNAUSDT", "BTCUSDT"):
        conn.executemany("INSERT INTO bars VALUES (?, ?, ?, 1, 1, 0.5)",
                         [(symbol, t * HOUR, 100 + 10 * t) for t in times])
    cfg = {"alt_symbols": ["LUNAUSDT"], "core_symbols": ["BTCUSDT"],
           "minimum_active_alts_per_hour": 1,
           "research_windows": [{"id": name, "start_utc": lab._ms_iso(lo * HOUR),
                                 "end_utc": lab._ms_iso(hi * HOUR)} for name, lo, hi in windows]}
    adapters = SimpleNamespace(load_daily_controls=lambda: ([], []), latest_before=lambda *_: (None, None))
    with tempfile.TemporaryDirectory() as output:
        return {r["timestamp_ms"] // HOUR: r for r in lab.strict_build_features(adapters, conn, cfg, Path(output))}


class HistoricalAltseasonBoundaryTest(unittest.TestCase):
    def test_adjacent_windows_do_not_create_cross_identity_one_hour_returns(self):
        rows = build([0, 1, 2, 3], [("old", 0, 1), ("new", 2, 3)])
        self.assertNotIn(2, rows)
        self.assertAlmostEqual(rows[3]["ew_return_1h_pct"], (130 / 120 - 1) * 100)

    def test_gap_cannot_reuse_pre_segment_six_hour_price(self):
        rows = build([0, 1, 5, 6, 7], [("a", 0, 7)])
        self.assertIsNone(rows[6]["btc_usdt_return_6h_pct"])
        self.assertIsNone(rows[6]["mean_return_6h_pct"])
        self.assertEqual(rows[6]["active_alt_count_6h"], 0)

    def test_out_of_window_predecessor_cannot_supply_return(self):
        rows = build([0, 1, 2], [("a", 1, 2)])
        self.assertNotIn(1, rows)
        self.assertIn(2, rows)

    def test_contiguous_prices_keep_one_and_six_hour_returns(self):
        rows = build(range(8), [("a", 0, 7)])
        self.assertAlmostEqual(rows[6]["mean_return_6h_pct"], 60.0)
        self.assertEqual(rows[6]["active_alt_count_6h"], 1)
        self.assertAlmostEqual(rows[6]["btc_usdt_return_6h_pct"], 60.0)


if __name__ == "__main__":
    unittest.main()

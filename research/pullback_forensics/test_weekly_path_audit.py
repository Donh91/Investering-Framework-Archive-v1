import unittest
from datetime import date, timedelta
from pathlib import Path
import runpy

audit = runpy.run_path(str(Path(__file__).with_name("weekly_path_audit.py")))["audit"]


def rows(n=8):
    return [dict(date=str(date(2020, 1, 5)+timedelta(days=i)),
                 close=100, low=99, high=101) for i in range(n)]


class PathAudit(unittest.TestCase):
    def test_walk_forward(self):
        r = rows(53*7+1)
        self.assertIsNone(audit(r[:-7])["brier"])
        r[-1]["low"] = 95
        scores = audit(r)["brier"]
        self.assertEqual(scores["n"], 1)
        self.assertAlmostEqual(scores["low_hit"]["base"], (1-1/53)**2)
        self.assertEqual(scores["low_hit"]["previous_event"], scores["low_hit"]["base"])

    def test_exact_hit_reversal(self):
        r = rows()
        r[1]["low"] = 95
        r[-1].update(close=105, high=105)
        w = audit(r)["weeks"][0]
        self.assertEqual((w["first_down_day"], w["first_up_day"], w["first_side"]), (1, 7, "down"))
        self.assertTrue(w["recovered"] and w["end_up"])
        self.assertFalse(w["close_hit"] or w["end_down"])

    def test_same_bar_unknown(self):
        r = rows()
        r[2].update(low=90, high=110)
        self.assertEqual(audit(r)["weeks"][0]["first_side"], "unknown")

    def test_terminal_boundary(self):
        r = rows()
        r[1]["high"] = 105
        r[-1].update(low=94, close=95)
        w = audit(r)["weeks"][0]
        self.assertTrue(w["close_hit"] and w["end_down"])
        self.assertEqual(w["first_side"], "up")

    def test_gaps_duplicates_bad_prices(self):
        for change in (dict(date="2020-01-05"), dict(date="2020-01-07"),
                       dict(low=0), dict(high="NaN"), dict(close=102), dict(low="Infinity")):
            r = rows()
            r[1].update(change)
            with self.assertRaises(ValueError):
                audit(r)

    def test_no_future_or_anchor_extrema(self):
        r = rows(16)
        r[0]["low"] = r[15]["low"] = 1
        self.assertEqual(audit(r)["weeks"][0], audit(r[:8])["weeks"][0])
        self.assertEqual(audit(r)["counts"]["low_hit"], 0)
        self.assertEqual(audit(r)["trailing_days"], 1)
        self.assertEqual(audit(r, 0)["skipped_leading"], 1)
        with self.assertRaises(ValueError):
            audit(rows(7))


if __name__ == "__main__":
    unittest.main()

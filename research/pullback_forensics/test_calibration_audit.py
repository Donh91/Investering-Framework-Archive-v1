"""Offline developer tests. No network or mutable production outputs."""

import json
import unittest
from pathlib import Path
from unittest.mock import patch

from research.pullback_forensics import calibration_audit as audit

ROOT = Path(__file__).resolve().parents[2]
T = audit.a.utc("2026-12-01T10:12:00Z")
H = audit.H
CLOSED = T.replace(minute=0) - H
KEY = str(int((CLOSED - H).timestamp()) * 1000)
MON = audit.a.week_monday(2026, 49)
NOW = MON + 10 * audit.a.DAY


class AuditTests(unittest.TestCase):
    def setUp(self):
        self.market = {
            CLOSED - i * H: {
                "btc": 100 + i,
                "source_window_end_utc": audit.a.iso(CLOSED - i * H),
            }
            for i in range(721)
        }
        self.iv = {KEY: [30, 31, 29, 30]}

    def test_lag(self):
        self.market[CLOSED + H] = {"btc": 999}
        self.iv[str(int(KEY) + 3600000)] = [99] * 4
        price, vols = audit.volatility(self.market, "BTC", T, self.iv)
        self.assertEqual((price, vols["DVOL"]), (100, 0.3))
        self.assertGreater(vols["RV7h"], 0)
        self.assertGreater(vols["RV30"], 0)

    def test_missing_no_fill(self):
        del self.market[CLOSED - 7 * H]
        _, v = audit.volatility(self.market, "BTC", T, {})
        self.assertIsNone(v["RV7h"])
        self.assertIsNone(v["DVOL"])
        self.assertIsNotNone(v["RV30"])
        self.assertIsNone(audit.acceleration(self.market, T))

    def test_late_acceleration_input(self):
        self.assertIsNotNone(audit.acceleration(self.market, T))
        self.market[CLOSED]["source_window_end_utc"] = audit.a.iso(T + H)
        self.assertIsNone(audit.acceleration(self.market, T))

    def test_invalid_iv(self):
        for bar in ([1, 2, 1, 3], [True] * 4, [float("nan")] * 4, [0] * 4, [1, 2, 3]):
            with self.assertRaises(ValueError):
                audit.dvol({KEY: bar}, CLOSED)

    def test_duplicate(self):
        with self.assertRaises(ValueError):
            json.loads('{"1":1,"1":2}', object_pairs_hook=audit.unique)

    def test_touch_and_return(self):
        bars = [
            {"low": 90, "high": 110, "close": 100},
            {"low": 89, "high": 110, "close": 100},
        ]
        r = audit.measures(bars, 90, 110, 100)
        self.assertTrue(r["returned"])
        self.assertTrue(r["close_hit"])
        self.assertFalse(r["path_hit"])
        self.assertEqual(r["first_breach_hour"], 2)
        self.assertAlmostEqual(r["loss"], 0.2)

    def test_never_pair_partial(self):
        self.assertIsNone(audit.paired([{"CN": {}}])["means"])
        self.assertEqual(audit.paired([{"CN": {}}])["unavailable"]["DVOL"], 1)

    def test_maturity(self):
        for when in (MON + H, MON + 7 * audit.a.DAY):
            self.assertEqual(
                audit.inspect_week(ROOT, MON, when, {})["status"], "PENDING"
            )

    def test_archived_week(self):
        r = audit.inspect_week(ROOT, MON, NOW, {})
        self.assertEqual(len(r["rows"]), 14)
        self.assertEqual(audit.paired(r["rows"])["common"], 0)
        self.assertEqual(audit.paired(r["rows"], ("CN", "RV7h", "RV30"))["common"], 14)
        for row in r["rows"]:
            self.assertAlmostEqual(
                row["CN"]["midpoint_error"], row["RV7h"]["midpoint_error"]
            )

    def test_reject_rehashed_loss(self):
        original = audit.read

        def forged(path):
            doc = original(path)
            if "self_calibration_sha256" in doc:
                doc.pop("self_calibration_sha256")
                doc["assets"]["BTC"]["daily"]["days"][0]["close"] = 100.0
                doc["self_calibration_sha256"] = audit.cn.digest(doc)
            return doc

        with (
            patch.object(audit, "read", forged),
            self.assertRaisesRegex(ValueError, "cannot reproduce"),
        ):
            audit.inspect_week(ROOT, MON, NOW, {})

    def test_freeze_mismatch(self):
        original = audit.read

        def changed(path):
            doc = original(path)
            if path.name == "CYCLE_NAVIGATOR_FORECAST_FREEZE.json":
                doc["btc_range_high"] = 1
            return doc

        with (
            patch.object(audit, "read", changed),
            self.assertRaisesRegex(ValueError, "freeze mismatch"),
        ):
            audit.inspect_week(ROOT, MON, NOW, {})

    def test_censored(self):
        with patch.object(
            audit.rolling,
            "parse_freezes",
            return_value=([], {"excluded": {"BAD_FILE_OR_JSON": 1}}),
        ):
            self.assertEqual(audit.warnings(ROOT, T)["status"], "UNKNOWN")


if __name__ == "__main__":
    unittest.main()

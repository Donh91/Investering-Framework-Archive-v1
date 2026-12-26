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


class TerminalPairTests(unittest.TestCase):
    def setUp(self):
        live = audit.live
        self.asset = "BTC"
        self.target = "2026-12-25T00:00:00Z"
        self.snap = {
            "contract": live.K.MEMORY_CONTRACT, "iso_week": "2026-W52",
            "issue_hour_utc": "2026-12-24T00:00:00Z",
            "issued_at_utc": "2026-12-24T00:01:00Z",
            "source_commit": "4" * 40,
            "inputs_as_of": {"hourly_files_sha256": "1" * 64, "hourly_as_of_utc": "2026-12-24T00:00:00Z"},
            "assets": {"BTC": {"quote": "USDT", "p0": 100,
                               "days": [{"end_utc": self.target, "centre": 104}]}},
        }
        self.snap["row_sha256"] = live.row_sha(self.snap)
        self.score = {
            "contract": live.SCORE_CONTRACT, "test_id": live.TEST_ID,
            "snapshot": {k: self.snap[k] for k in ("iso_week", "issue_hour_utc", "issued_at_utc", "row_sha256")},
            "target_end_utc": self.target, "scored_from_utc": "2026-12-24T01:00:00Z",
            "scored_at_utc": "2026-12-25T00:05:00Z",
            "assets": {"BTC": {"close": 105, "status": live.SCORED}},
        }
        self.score["row_sha256"] = live.row_sha(self.score)
        self.reg = {"metric": "TERMINAL_ABSOLUTE_ERROR", "baseline": "REMEMBERED_P0",
                    "binding_sha256": "2" * 64, "first_main_utc": "2026-12-23T00:00:00Z",
                    "first_main_commit": "5" * 40,
                    "lead_seconds_range": [86340, 86340],
                    "publication_lead_seconds_range": [86220, 86220],
                    "publication_freshness_sla_minutes": 90}
        common = {"asset": "BTC", "venue": "BINANCE_SPOT", "quote": "USDT",
                  "kind": "HOURLY_CLOSE", "spot_status": "PASS", "source_sha256": "3" * 64}
        self.proof = {
            "prereg_binding_sha256": "2" * 64, "prereg_first_main_commit": "5" * 40,
            "memory_first_main_commit": "6" * 40, "score_first_main_commit": "7" * 40,
            "memory_chain_verified": True, "score_chain_verified": True,
            "admission_floor_verified": True, "memory_publication_ack_verified": True,
            "eligible_from_utc": "2026-12-23T01:00:00Z",
            "memory_row_sha256": self.snap["row_sha256"], "score_row_sha256": self.score["row_sha256"],
            "memory_first_main_introductions": 1, "score_first_main_introductions": 1,
            "memory_first_main_utc": "2026-12-24T00:03:00Z",
            "score_first_main_utc": "2026-12-25T00:06:00Z",
            "p0": dict(common, close=100, open_utc="2026-12-23T23:00:00Z",
                       close_utc="2026-12-24T00:00:00Z", known_at_utc="2026-12-24T00:00:00Z",
                       hourly_files_sha256="1" * 64, replay_commit="4" * 40),
            "terminal": dict(common, close=105, open_utc="2026-12-24T23:00:00Z",
                             close_utc=self.target, known_at_utc="2026-12-25T00:04:00Z",
                             full_pass_census_verified=True, replay_commit="7" * 40),
        }

    def check(self, seen=()):
        return audit.terminal_pair_candidate(self.snap, self.score, asset=self.asset,
            target_end_utc=self.target, prereg=self.reg, custody=self.proof, seen=seen)

    def resign_score(self):
        self.score["row_sha256"] = audit.live.row_sha(self.score)
        self.proof["score_row_sha256"] = self.score["row_sha256"]

    def test_exact_pair_and_duplicate(self):
        r = self.check()
        self.assertEqual(r["status"], "PAIRABLE")
        self.assertEqual(self.check({r["key"]})["reason"], "DUPLICATE")
        self.assertNotIn("loss", r)
        self.assertEqual((r["writer_lead_seconds"], r["publication_lead_seconds"]), (86340, 86220))

    def test_revised_memory(self):
        self.snap["assets"]["BTC"]["days"][0]["centre"] = 111
        self.assertEqual(self.check()["reason"], "MEMORY_IDENTITY")

    def test_rehashed_wrong_target(self):
        self.score["target_end_utc"] = "2026-12-26T00:00:00Z"
        self.resign_score()
        self.assertEqual(self.check()["reason"], "TARGET_MISMATCH")

    def test_preexisting_snapshot(self):
        self.reg["first_main_utc"] = self.snap["issued_at_utc"]
        self.assertEqual(self.check()["reason"], "CLOCK_ORDER")

    def test_shorter_lead(self):
        self.reg["lead_seconds_range"] = [6 * 3600, 6 * 3600]
        self.assertEqual(self.check()["reason"], "LEAD_NOT_REGISTERED")

    def test_wrong_venue(self):
        self.proof["terminal"]["venue"] = "COINBASE"
        self.assertEqual(self.check()["reason"], "MARKET_IDENTITY")

    def test_failed_bar(self):
        self.proof["terminal"]["spot_status"] = "FAIL"
        self.assertEqual(self.check()["reason"], "SOURCE_STATUS")

    def test_open_not_close(self):
        self.proof["terminal"]["open_utc"] = self.target
        self.assertEqual(self.check()["reason"], "BAR_IDENTITY")

    def test_known_after_score(self):
        self.proof["terminal"]["known_at_utc"] = "2026-12-25T00:05:01Z"
        self.assertEqual(self.check()["reason"], "TERMINAL_CUSTODY")

    def test_missing_census(self):
        self.proof["terminal"]["full_pass_census_verified"] = False
        self.assertEqual(self.check()["reason"], "TERMINAL_CUSTODY")

    def test_premature(self):
        self.score["scored_at_utc"] = "2026-12-24T23:59:59Z"
        self.resign_score()
        self.assertEqual(self.check()["reason"], "CLOCK_ORDER")

    def test_late(self):
        self.score["scored_at_utc"] = "2026-12-27T00:00:01Z"
        self.proof["score_first_main_utc"] = "2026-12-27T00:02:00Z"
        self.resign_score()
        self.assertEqual(self.check()["reason"], "GRACE")

    def test_missing_clock(self):
        del self.proof["terminal"]["known_at_utc"]
        self.assertEqual(self.check()["status"], "UNKNOWN")

    def test_valid_price_tie_kept(self):
        self.score["assets"]["BTC"].update(close=100, status=audit.live.TIE)
        self.proof["terminal"]["close"] = 100
        self.resign_score()
        self.assertEqual(self.check()["status"], "PAIRABLE")

    def test_invalid_tie_rejected(self):
        self.score["assets"]["BTC"]["status"] = audit.live.TIE
        self.resign_score()
        self.assertEqual(self.check()["reason"], "TIE_MISMATCH")


    def test_wrong_score_source_commit(self):
        self.proof["terminal"]["replay_commit"] = "8" * 40
        self.assertEqual(self.check()["reason"], "SOURCE_COMMIT_MISMATCH")

    def test_missing_main_ack(self):
        self.proof["memory_first_main_commit"] = ""
        self.assertEqual(self.check()["reason"], "MAIN_ACK_MISSING")

    def test_missing_custody_attestation(self):
        self.proof["score_chain_verified"] = False
        self.assertEqual(self.check()["reason"], "NATIVE_CHAIN_UNVERIFIED")


    def test_floor_after_writer(self):
        self.proof["eligible_from_utc"] = "2026-12-24T00:02:00Z"
        self.assertEqual(self.check()["reason"], "CLOCK_ORDER")

    def test_floor_equal_writer(self):
        self.proof["eligible_from_utc"] = self.snap["issued_at_utc"]
        self.assertEqual(self.check()["reason"], "CLOCK_ORDER")

    def test_floor_not_authenticated(self):
        self.proof["admission_floor_verified"] = False
        self.assertEqual(self.check()["reason"], "ADMISSION_FLOOR_UNVERIFIED")

    def test_off_grid_nominal_hour(self):
        self.snap["issue_hour_utc"] = "2026-12-24T01:00:00Z"
        self.snap["issued_at_utc"] = "2026-12-24T01:01:00Z"
        self.snap["row_sha256"] = audit.live.row_sha(self.snap)
        self.proof["memory_row_sha256"] = self.snap["row_sha256"]
        self.proof["memory_first_main_utc"] = "2026-12-24T01:03:00Z"
        self.assertEqual(self.check()["reason"], "NOMINAL_LEAD_OFF_GRID")


    def test_late_main_publication(self):
        self.proof["score_first_main_utc"] = "2026-12-27T00:00:01Z"
        self.assertEqual(self.check()["reason"], "GRACE")

    def test_publication_ack_not_verified(self):
        self.proof["memory_publication_ack_verified"] = False
        self.assertEqual(self.check()["reason"], "PUBLICATION_ACK_UNVERIFIED")

    def test_publication_lag_not_preregistered(self):
        self.reg.pop("publication_lead_seconds_range")
        self.assertEqual(self.check()["reason"], "PUBLICATION_LEAD_NOT_REGISTERED")

    def test_near_target_publication(self):
        self.proof["memory_first_main_utc"] = "2026-12-24T23:59:59Z"
        self.assertEqual(self.check()["reason"], "PUBLICATION_SLA_EXPIRED")


    def test_publication_sla_not_registered(self):
        self.reg.pop("publication_freshness_sla_minutes")
        self.assertEqual(self.check()["reason"], "PUBLICATION_SLA_NOT_REGISTERED")

    def test_publication_sla_boundary(self):
        self.reg["publication_lead_seconds_range"] = [81000, 86220]
        self.proof["memory_first_main_utc"] = "2026-12-24T01:30:00Z"
        self.assertEqual(self.check()["status"], "PAIRABLE")
        self.proof["memory_first_main_utc"] = "2026-12-24T01:30:01Z"
        self.assertEqual(self.check()["reason"], "PUBLICATION_SLA_EXPIRED")


if __name__ == "__main__":
    unittest.main()

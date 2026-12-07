"""ORACLE A3 tests against the native proof class and original issuer."""
import copy
import hashlib
import unittest
from dataclasses import replace
from datetime import datetime, timezone

from scripts.cycle_navigator.price_input_attestation import OriginalSpotPriceProof, _canonical
from scripts.cycle_navigator.weekly_offline_issuer import (
    CLOCK, FIELD, STRATEGIC_METHOD_V2, finalize_strategic,
)


class StrategicNativeIssuerTests(unittest.TestCase):
    def setUp(self):
        self.generated = int(datetime(2026, 12, 14, 10, 30, tzinfo=timezone.utc).timestamp())
        self.capture = {
            "contract": "WEEKLY_RAW_CALIBRATION_PACK_v3",
            "readiness": "READY", "iso_year": 2026, "iso_week": 50,
            "hourly_gap_diagnostics": {"observed_hours": 168, "missing_hour_count": 0},
            "source_capture_paths": ["synthetic-only"],
            "hourly_sequence": {
                "btc": {"week_range": {"open": 100, "high": 150, "low": 80, "close": 130}},
                "eth": {"week_range": {"open": 10, "high": 15, "low": 8, "close": 11}},
            },
        }
        self.value = {
            "issue_number": 38, "public_issue_number": 38,
            "issuer_method": "CN_OWNER_AUTHORIZED_API_FREE_SEVEN_DAY_v1",
            "forecast_freeze": {"daily_price_path": {"unchanged": True}},
            "decision_projection": {"protection": {"renewal": "NOT_RENEWED"},
                                    "next_21_30d": {"btc_direction": "NO_EDGE"}},
            "readable_markdown": "Method: CN_OWNER_AUTHORIZED_API_FREE_SEVEN_DAY_v1",
            "x_ready_markdown": "Method: CN_OWNER_AUTHORIZED_API_FREE_SEVEN_DAY_v1",
        }

    def proof(self):
        return OriginalSpotPriceProof(
            completed_week="2026-W50",
            completed_capture_sha256=hashlib.sha256(_canonical(self.capture)).hexdigest(),
            weekly_ohlc_sha256="a"*64, verified_assets=("BTC", "ETH"),
            source_run_ids=(1,), attested_at_utc="2026-12-14T10:00:00Z",
        )

    def run_finalizer(self, proof):
        return finalize_strategic(self.value, self.capture, proof,
                                  generated_unix=self.generated, target_year=2026, target_week=51)

    def test_native_proof_numeric_grid_and_immutable_prior(self):
        before = copy.deepcopy(self.value)
        result = self.run_finalizer(self.proof())
        self.assertEqual(self.value, before)
        self.assertEqual(result["issuer_method"], STRATEGIC_METHOD_V2)
        freeze = result["forecast_freeze"]
        self.assertEqual(freeze["daily_price_path"], before["forecast_freeze"]["daily_price_path"])
        self.assertEqual(result["decision_projection"]["protection"], before["decision_projection"]["protection"])
        assets = freeze[FIELD]["assets"]
        self.assertEqual(set(assets), {"BTC", "ETH", "ETHBTC"})
        for row in assets.values():
            self.assertEqual(row["status"], "EXPERIMENTAL")
            self.assertEqual(len(row["path"]), 30)
            self.assertEqual(set(row["targets"]), {"14", "21", "28", "30"})
            self.assertEqual(row["targets"]["28"]["target_unix"], freeze[CLOCK]["target_unix"]["28"])
        self.assertEqual(assets["BTC"]["targets"]["28"]["direction"], "DOWN")
        self.assertEqual(assets["ETHBTC"]["targets"]["28"]["bull"],
                         assets["ETH"]["targets"]["28"]["bull"] / assets["BTC"]["targets"]["28"]["bear"])

    def test_wrong_hash_missing_proof_late_attestation_abstain(self):
        for proof in (None, replace(self.proof(), completed_capture_sha256="b"*64),
                      replace(self.proof(), attested_at_utc="2026-12-14T11:00:00Z")):
            with self.subTest(proof=proof):
                block = self.run_finalizer(proof)["forecast_freeze"][FIELD]
                self.assertEqual(block["status"], "UNAVAILABLE")
                self.assertTrue(all(not row["path"] for row in block["assets"].values()))

    def test_partial_source_does_not_invent_cross(self):
        proof = replace(self.proof(), verified_assets=("BTC",))
        rows = self.run_finalizer(proof)["forecast_freeze"][FIELD]["assets"]
        self.assertEqual(rows["BTC"]["status"], "EXPERIMENTAL")
        self.assertEqual(rows["ETH"]["status"], "UNAVAILABLE")
        self.assertEqual(rows["ETHBTC"]["status"], "UNAVAILABLE")


if __name__ == "__main__":
    unittest.main()

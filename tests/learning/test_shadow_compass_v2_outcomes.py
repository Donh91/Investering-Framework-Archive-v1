from __future__ import annotations

import csv
import hashlib
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from scripts.learning.shadow_compass_v2_outcomes import mature_one
from scripts.learning.compass_outcomes import canon


def write_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value))


class ShadowCompassV2OutcomeTests(unittest.TestCase):
    def fixture(self, root: Path, *, direction: str = "UP") -> Path:
        issued = datetime(2026, 9, 1, 0, 0, tzinfo=timezone.utc)
        auto_rel = Path("04_MARKET_LEARNING/entry_signals/auto_market_state/runs/test.json")
        auto = {
            "contract": "AUTO_MARKET_STATE_PACKET_v1",
            "normalized_state": {
                "live_market": {"btc_usdt": 100.0, "eth_usdt": 50.0, "ethbtc": 0.5, "observation_open_utc": "2026-08-31T23:00:00Z"},
            },
            "deltas_since_prior_auto_packet": {"btc_usdt": {"pct": 1.0}},
        }
        auto["packet_sha256"] = hashlib.sha256(canon(auto)).hexdigest()
        write_json(root / auto_rel, auto)
        row = {
            "direction": direction,
            "confidence": "MEDIUM",
            "pullback_risk": "NORMAL",
            "transmission_state": "WEAK",
            "expected_path": "test",
            "supporting_evidence": ["x"],
            "contradicting_evidence": [],
            "missing_evidence": [],
            "falsification_conditions": ["y"],
        }
        forecast_rel = Path("04_MARKET_LEARNING/handlekompas/shadow_v2/forecasts/2026/09/01/SCV2-test.json")
        write_json(root / forecast_rel, {
            "contract": "SHADOW_COMPASS_V2_FORECAST_v1",
            "forecast_id": "SCV2-test",
            "forecast_sha256": "forecast-sha",
            "scoring_contract": "SHADOW_COMPASS_V2_SCORING_v3",
            "issued_at_utc": issued.isoformat().replace("+00:00", "Z"),
            "model_id": "gpt-6.1-sol",
            "reasoner_version": "test-v1",
            "source_bindings": {
                "auto_market_state": {"packet_path": auto_rel.as_posix(), "packet_sha256": auto["packet_sha256"]},
            },
            "model_output": {
                "horizons": {"12h": row, "72h": row, "168h": row},
            },
        })
        day = root / "03_DAILY_CAPTURE_LOGS/hourly/2026/09/2026-09-01.csv"
        day.parent.mkdir(parents=True, exist_ok=True)
        fields = ["timestamp_utc", "spot_status", "btc_close", "eth_close", "ethbtc_close"]
        rows = []
        for hour in range(15):
            t = issued + timedelta(hours=hour)
            rows.append({
                "timestamp_utc": t.isoformat().replace("+00:00", "Z"),
                "spot_status": "PASS",
                "btc_close": 100.0 + hour,
                "eth_close": 50.0 + hour / 2,
                "ethbtc_close": 0.5,
            })
        with day.open("w", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=fields)
            writer.writeheader()
            writer.writerows(rows)
        return root / forecast_rel

    def test_shadow_target_due_before_issue_is_quarantined_without_write(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            path = self.fixture(root)
            doc = json.loads(path.read_text())
            doc["issued_at_utc"] = "2026-09-01T13:00:00Z"
            path.write_text(json.dumps(doc))
            before = path.read_bytes()
            out = mature_one(root, path, "12h", datetime(2026, 9, 1, 14, tzinfo=timezone.utc))
            self.assertEqual(out["status"], "QUARANTINED_NONPROSPECTIVE_TIME_BASIS")
            self.assertEqual(out["reason"], "TARGET_NOT_AFTER_ISSUED_AT")
            self.assertEqual(path.read_bytes(), before)
            self.assertFalse((root / "04_MARKET_LEARNING/handlekompas/shadow_v2/outcomes").exists())

    def test_shadow_future_reference_is_quarantined_without_write(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            path = self.fixture(root)
            doc = json.loads(path.read_text())
            doc["issued_at_utc"] = "2026-08-31T23:59:00Z"
            path.write_text(json.dumps(doc))
            before = path.read_bytes()
            out = mature_one(root, path, "12h", datetime(2026, 9, 1, 14, tzinfo=timezone.utc))
            self.assertEqual(out["status"], "QUARANTINED_NONPROSPECTIVE_TIME_BASIS")
            self.assertEqual(out["reason"], "START_REFERENCE_AFTER_ISSUED_AT")
            self.assertEqual(path.read_bytes(), before)
            self.assertFalse((root / "04_MARKET_LEARNING/handlekompas/shadow_v2/outcomes").exists())

    def test_cannot_mature_before_horizon(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            forecast = self.fixture(root)
            out = mature_one(root, forecast, "12h", datetime(2026, 9, 1, 11, 59, tzinfo=timezone.utc))
            self.assertIsNone(out)

    def test_existing_legacy_outcome_remains_already_matured_without_rewrite(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            forecast = self.fixture(root)
            frozen = json.loads(forecast.read_text())
            frozen["scoring_contract"] = "SHADOW_COMPASS_V2_SCORING_v2"
            forecast.write_text(json.dumps(frozen))
            out = root / "04_MARKET_LEARNING/handlekompas/shadow_v2/outcomes/2026/09/01/SCV2-test_12h.json"
            write_json(out, {"immutable": "legacy-v2"})
            original = out.read_bytes()
            result = mature_one(root, forecast, "12h", datetime(2026, 9, 1, 13, tzinfo=timezone.utc))
            self.assertEqual(result["status"], "ALREADY_MATURED")
            self.assertEqual(out.read_bytes(), original)
            out.unlink()
            result = mature_one(root, forecast, "12h", datetime(2026, 9, 1, 13, tzinfo=timezone.utc))
            self.assertEqual(result["status"], "PENDING_SCORING_CONTRACT_MISMATCH")
            self.assertFalse(out.exists())

    def test_legacy_shadow_forecast_cannot_mature_under_v3(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            path = self.fixture(root)
            frozen = json.loads(path.read_text())
            frozen["scoring_contract"] = "SHADOW_COMPASS_V2_SCORING_v2"
            path.write_text(json.dumps(frozen))
            original = path.read_bytes()
            result = mature_one(root, path, "12h", datetime(2026, 9, 1, 13, tzinfo=timezone.utc))
            self.assertEqual(result["status"], "PENDING_SCORING_CONTRACT_MISMATCH")
            self.assertEqual(result["frozen_scoring_contract"], "SHADOW_COMPASS_V2_SCORING_v2")
            self.assertEqual(path.read_bytes(), original)
            self.assertFalse((root / "04_MARKET_LEARNING/handlekompas/shadow_v2/outcomes").exists())

    def test_matured_shadow_uses_same_direction_tolerance_contract(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            forecast = self.fixture(root, direction="UP")
            out = mature_one(root, forecast, "12h", datetime(2026, 9, 1, 13, tzinfo=timezone.utc))
            self.assertEqual(out["status"], "MATURED")
            value = json.loads((root / out["path"]).read_text())
            self.assertEqual(value["contract"], "SHADOW_COMPASS_V2_OUTCOME_v1")
            self.assertEqual(value["scoring_contract"], "SHADOW_COMPASS_V2_SCORING_v3")
            self.assertEqual(value["matured_at_utc"], "2026-09-01T13:00:00Z")
            self.assertEqual(value["time_basis"]["effective_window_hours"], 12.0)
            self.assertEqual(value["time_basis"]["start_reference_age_hours"], 0.0)
            self.assertEqual(value["target_observation_at_utc"], "2026-09-01T12:00:00Z")
            self.assertTrue(value["direction_accuracy"]["btc"]["correct"])
            self.assertTrue(value["direction_accuracy"]["eth"]["correct"])
            self.assertEqual(value["comparison_metadata"]["sideways_tolerance_pct"], 1.5)
            self.assertFalse(value["authority"]["automatic_promotion"])
            self.assertEqual(value["baselines"]["persistence"]["prediction"], "UP")

    def test_shadow_uses_candle_close_not_shared_batch_end(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            forecast = self.fixture(root)
            day = root / "03_DAILY_CAPTURE_LOGS/hourly/2026/09/2026-09-01.csv"
            with day.open(newline="") as handle:
                rows = list(csv.DictReader(handle))
            for row in rows:
                row["source_window_end_utc"] = "2026-09-01T13:00:00Z" if int(row["timestamp_utc"][11:13]) in (8, 9, 10, 11) else ""
            with day.open("w", newline="") as handle:
                writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
                writer.writeheader()
                writer.writerows(rows)
            early = mature_one(root, forecast, "12h", datetime(2026, 9, 1, 12, 30, tzinfo=timezone.utc))
            self.assertEqual(early["status"], "PENDING_TARGET_EVIDENCE")
            result = mature_one(root, forecast, "12h", datetime(2026, 9, 1, 13, 30, tzinfo=timezone.utc))
            self.assertEqual(result["status"], "MATURED")
            value = json.loads((root / result["path"]).read_text())
            self.assertEqual(value["target_observation_open_at_utc"], "2026-09-01T11:00:00Z")
            self.assertEqual(value["target_observation_at_utc"], "2026-09-01T12:00:00Z")
            self.assertAlmostEqual(value["realized"]["btc_return_pct"], 11.0)
            self.assertEqual(value["scoring_contract"], "SHADOW_COMPASS_V2_SCORING_v3")

    def test_sideways_uses_official_tolerance(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            forecast = self.fixture(root, direction="SIDEWAYS")
            # overwrite endpoint with +1%, within 12h ±1.5% tolerance
            day = root / "03_DAILY_CAPTURE_LOGS/hourly/2026/09/2026-09-01.csv"
            rows = list(csv.DictReader(day.open()))
            rows[11]["btc_close"] = "101.0"
            rows[11]["eth_close"] = "50.5"
            with day.open("w", newline="") as fh:
                writer = csv.DictWriter(fh, fieldnames=rows[0].keys())
                writer.writeheader()
                writer.writerows(rows)
            out = mature_one(root, forecast, "12h", datetime(2026, 9, 1, 13, tzinfo=timezone.utc))
            value = json.loads((root / out["path"]).read_text())
            self.assertTrue(value["direction_accuracy"]["btc"]["correct"])
            self.assertEqual(value["direction_accuracy"]["btc"]["sideways_tolerance_pct"], 1.5)

    def test_source_sha_mismatch_fails_without_writing_outcome(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            forecast = self.fixture(root)
            auto = root / "04_MARKET_LEARNING/entry_signals/auto_market_state/runs/test.json"
            value = json.loads(auto.read_text())
            value["packet_sha256"] = "tampered"
            auto.write_text(json.dumps(value))
            out = mature_one(root, forecast, "12h", datetime(2026, 9, 1, 13, tzinfo=timezone.utc))
            self.assertEqual(out["status"], "SOURCE_INTEGRITY_FAIL")
            self.assertFalse((root / "04_MARKET_LEARNING/handlekompas/shadow_v2/outcomes").exists())


    def test_source_content_mutation_is_rejected_without_writing(self):
        for case in ("price", "delta", "missing_digest", "invalid_digest", "contract", "list", "nan"):
            with self.subTest(case=case), tempfile.TemporaryDirectory() as td:
                root = Path(td)
                forecast = self.fixture(root)
                frozen = json.loads(forecast.read_text())
                binding = frozen["source_bindings"]["auto_market_state"]
                auto = root / binding["packet_path"]
                value = json.loads(auto.read_text())
                if case == "price":
                    value["normalized_state"]["live_market"]["btc_usdt"] = 200.0
                elif case == "delta":
                    value["deltas_since_prior_auto_packet"]["btc_usdt"]["pct"] = -1.0
                elif case == "missing_digest":
                    del binding["packet_sha256"]
                elif case == "invalid_digest":
                    binding["packet_sha256"] = value["packet_sha256"] = "fake"
                elif case == "contract":
                    value["contract"] = "OTHER"
                elif case == "list":
                    value = []
                elif case == "nan":
                    value["normalized_state"]["live_market"]["btc_usdt"] = float("nan")
                write_json(auto, value)
                write_json(forecast, frozen)
                original = forecast.read_bytes()
                result = mature_one(root, forecast, "12h", datetime(2026, 9, 1, 13, tzinfo=timezone.utc))
                self.assertEqual(result["status"], "SOURCE_INTEGRITY_FAIL")
                self.assertEqual(forecast.read_bytes(), original)
                self.assertFalse((root / "04_MARKET_LEARNING/handlekompas/shadow_v2/outcomes").exists())


    def test_selected_shadow_target_is_strictly_after_issue(self):
        for include_later in (False, True):
            with self.subTest(include_later=include_later), tempfile.TemporaryDirectory() as td:
                root = Path(td)
                forecast = self.fixture(root)
                frozen = json.loads(forecast.read_text())
                frozen["issued_at_utc"] = "2026-09-01T11:30:00Z"
                write_json(forecast, frozen)
                day = root / "03_DAILY_CAPTURE_LOGS/hourly/2026/09/2026-09-01.csv"
                with day.open(newline="") as handle:
                    rows = list(csv.DictReader(handle))
                rows = [r for r in rows if r["timestamp_utc"] in {"2026-09-01T10:00:00Z"} | ({"2026-09-01T12:00:00Z"} if include_later else set())]
                with day.open("w", newline="") as handle:
                    writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
                    writer.writeheader(); writer.writerows(rows)
                out = mature_one(root, forecast, "12h", datetime(2026, 9, 1, 13, tzinfo=timezone.utc))
                if include_later:
                    self.assertEqual(out["status"], "MATURED")
                    self.assertEqual(json.loads((root / out["path"]).read_text())["target_observation_at_utc"], "2026-09-01T13:00:00Z")
                else:
                    self.assertEqual(out["status"], "PENDING_TARGET_EVIDENCE")
                    self.assertFalse((root / "04_MARKET_LEARNING/handlekompas/shadow_v2/outcomes").exists())


if __name__ == "__main__":
    unittest.main()

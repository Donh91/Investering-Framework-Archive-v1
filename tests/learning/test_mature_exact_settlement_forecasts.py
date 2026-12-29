from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WRAPPER = ROOT / "scripts" / "learning" / "mature_exact_settlement_forecasts.py"


def canon(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode()


def digest(value):
    return hashlib.sha256(canon(value)).hexdigest()


def digest_bytes(value):
    return hashlib.sha256(value).hexdigest()


def forecast():
    return {
        "contract": "FROZEN_FORECAST_v1",
        "unit_contract_version": "FORECAST_TARGET_UNITS_v2",
        "forecast_id": "EXP-FC-exact-settlement-test",
        "source_candidate_id": "EC-test",
        "frozen_at_utc": "2026-08-14T14:01:34Z",
        "outcome_due_utc": "2026-08-15T14:01:34Z",
        "metric_path": "spot.BTCUSDT.close",
        "direction": "UP",
        "threshold_pct": 1.0,
        "start_value": 100.0,
        "settlement_contract_version": "FORECAST_SETTLEMENT_EXACT_TARGET_TIME_v1",
    }


class ExactSettlementMaturationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.forecasts = self.root / "forecasts"
        self.evidence = self.root / "evidence"
        self.outcomes = self.root / "outcomes"
        self.bindings = self.root / "bindings"
        self.raw = self.root / "raw" / "EXP-FC-exact-settlement-test"
        self.forecasts.mkdir(parents=True)
        self.evidence.mkdir(parents=True)
        self.raw.mkdir(parents=True)
        self.addCleanup(self.tmp.cleanup)

    def write_valid_fixture(self):
        fc = forecast()
        (self.forecasts / "forecast.json").write_bytes(canon(fc))
        payload = b"fixture-source-payload"
        raw_path = self.raw / "source.json"
        raw_path.write_bytes(payload)
        ev = {
            "contract": "FORECAST_SETTLEMENT_EVIDENCE_v1",
            "owner_contract": "FORECAST_SETTLEMENT_PRICE_OWNER_v1",
            "forecast_id": fc["forecast_id"],
            "forecast_sha256": digest(fc),
            "settlement_contract_version": fc["settlement_contract_version"],
            "metric_path": fc["metric_path"],
            "normalized_metric_path": fc["metric_path"],
            "settlement_target_utc": fc["outcome_due_utc"],
            "captured_at_utc": fc["outcome_due_utc"],
            "captured_at_semantics": "ADJUDICATION_TARGET_TIME_NOT_SOURCE_OBSERVATION",
            "source_candle_open_utc": "2026-08-15T14:00:00Z",
            "source_candle_close_utc": "2026-08-15T14:00:59.999000Z",
            "source_candle_offset_seconds": -34.001,
            "source_candle_confirmed": True,
            "source_retrieved_at_utc": "2026-08-15T14:03:00Z",
            "source_publication_lag_seconds": 86.0,
            "source_id": "BINANCE_SPOT_MARKET_DATA_ONLY_KLINES",
            "source_instrument": "BTCUSDT",
            "source_request_url": "fixture://BTCUSDT",
            "source_raw_path": str(raw_path),
            "source_raw_sha256": digest_bytes(payload),
            "source_raw_bytes": len(payload),
            "market_metrics": {"spot": {"BTCUSDT": {"close": 102.0}}},
            "authority": {
                "portfolio_action": False,
                "framework_state_change": False,
                "model_weight_change": False,
                "canonical_promotion": False,
                "scientific_skill_authority": False,
            },
        }
        ev["evidence_sha256"] = digest(ev)
        (self.evidence / f"{fc['forecast_id']}.json").write_bytes(canon(ev))
        return fc, ev, raw_path

    def run_wrapper(self, now="2026-08-15T14:05:00Z"):
        return subprocess.run(
            [
                sys.executable,
                str(WRAPPER),
                "--forecast-root", str(self.forecasts),
                "--settlement-evidence-root", str(self.evidence),
                "--output-root", str(self.outcomes),
                "--binding-root", str(self.bindings),
                "--repo-root", str(self.root),
                "--now-utc", now,
            ],
            capture_output=True,
            text=True,
            cwd=ROOT,
        )

    def test_valid_exact_evidence_matures_through_canonical_engine_and_binds_source_clock(self):
        fc, ev, _ = self.write_valid_fixture()
        result = self.run_wrapper()
        self.assertEqual(result.returncode, 0, result.stderr)
        outcome = json.loads((self.outcomes / f"{fc['forecast_id']}.json").read_text())
        self.assertEqual(outcome["status"], "MATURED")
        self.assertEqual(outcome["result"], "HIT")
        self.assertEqual(outcome["end_value"], 102.0)
        self.assertTrue(outcome["scientific_score_eligible"])
        expected_reference = f"evidence/{fc['forecast_id']}.json"
        self.assertEqual(outcome["evidence_path"], expected_reference)
        self.assertEqual(outcome["evidence_reference_scope"], "REPOSITORY_RELATIVE")
        self.assertEqual(outcome["evidence_sha256"], digest(ev))
        self.assertFalse(Path(outcome["evidence_path"]).is_absolute())
        self.assertNotIn("/tmp/", outcome["evidence_path"])
        binding = json.loads((self.bindings / f"{fc['forecast_id']}.json").read_text())
        self.assertEqual(binding["contract"], "FORECAST_SETTLEMENT_OUTCOME_BINDING_v1")
        self.assertEqual(binding["evidence_path"], expected_reference)
        self.assertEqual(binding["evidence_sha256"], digest(ev))
        self.assertEqual(binding["source_candle_close_utc"], ev["source_candle_close_utc"])
        self.assertFalse(binding["authority"]["scientific_skill_authority"])

    def test_both_cli_layouts_keep_local_time_without_independent_admission(self):
        # Exercise the two scheduled layouts offline, with a synthetic price response
        # and a local clock sample. No fixture mode, network or production writes.
        import os
        from unittest.mock import patch

        with patch.object(sys, "path", [str(ROOT), *sys.path]):
            from scripts.learning import forecast_settlement_price_owner as owner
            from scripts.experiments import experiment_lifecycle as lifecycle

        fc = forecast()
        fc["scientific_admission"] = {"status": "QUALIFIED_FOR_FORWARD_TEST"}
        name = fc["forecast_id"] + ".json"
        cutoff = "2026-08-15T14:02:50Z"
        receipt = "2026-08-15T14:03:00.500000Z"
        opened = owner.unix_ms(owner.last_closed_minute_open(owner.parse_dt(fc["outcome_due_utc"])))
        payload = canon([[opened, "100", "103", "99", "102", "1", opened + 59999]])
        for base, frozen, ev, raw, out, bindings in (
            ("research/framework_memory", "forecast_memory", "settlement_evidence",
             "settlement_raw", "outcome_memory", "settlement_bindings"),
            ("research/api_agent/forecast_candidates", "FROZEN", "SETTLEMENT_EVIDENCE",
             "SETTLEMENT_RAW", "MATURED", "SETTLEMENT_BINDINGS"),
        ):
            with self.subTest(root=base):
                forecasts, evidence, raw_root, outputs, bound = (
                    Path(base) / folder for folder in (frozen, ev, raw, out, bindings))
                path = self.root / forecasts / "2026/08" / name
                path.parent.mkdir(parents=True)
                path.write_bytes(canon(fc))
                args = ["owner", "--forecast-root", str(forecasts), "--output-root", str(evidence),
                        "--raw-root", str(raw_root), "--now-utc", cutoff]
                cmd = [sys.executable, str(WRAPPER), "--forecast-root", str(forecasts),
                       "--settlement-evidence-root", str(evidence), "--output-root", str(outputs),
                       "--binding-root", str(bound), "--repo-root", ".", "--max-evidence-lag-hours", "24"]
                clock = owner.ResponseClock(owner.parse_dt(cutoff), lambda: owner.parse_dt(receipt))
                with patch.object(sys, "argv", args), patch.object(owner, "ResponseClock", return_value=clock), \
                        patch.object(owner, "fetch_bytes", return_value=payload) as fetch:
                    cwd = Path.cwd()
                    try:
                        os.chdir(self.root)
                        owner.main()
                        owner.main()
                    finally:
                        os.chdir(cwd)
                    fetch.assert_called_once()
                # A receiver reading before local completion must publish nothing.
                early = subprocess.run(cmd + ["--now-utc", "2026-08-15T14:03:00Z"],
                                       cwd=self.root, capture_output=True, text=True)
                self.assertNotEqual(early.returncode, 0)
                self.assertIn("LOCAL_RESPONSE_CLOCK_INVALID", early.stdout)
                for folder in (outputs, bound):
                    self.assertFalse((self.root / folder / name).exists())
                paths = [self.root / d / name for d in (evidence, outputs, bound)]
                for expected in (1, 0):
                    result = subprocess.run(cmd + ["--now-utc", "2026-08-15T14:05:00Z"],
                                            cwd=self.root, capture_output=True, text=True)
                    self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                    self.assertEqual(json.loads(result.stdout)["bindings_created"], expected)
                    if expected:
                        first = [p.read_bytes() for p in paths]
                    else:
                        self.assertEqual([p.read_bytes() for p in paths], first)
                record, outcome, binding = map(json.loads, first)
                self.assertEqual(record["source_raw_path"], (raw_root / fc["forecast_id"] / "source.json").as_posix())
                self.assertEqual(record["source_raw_sha256"], digest_bytes(payload))
                self.assertEqual(binding["outcome_sha256"], digest(outcome))
                self.assertEqual(binding["outcome_path"], (outputs / name).as_posix())
                for item in (binding, outcome):
                    self.assertEqual(item["evidence_path"], (evidence / name).as_posix())
                    self.assertEqual(item["evidence_sha256"], digest(record))
                for item in (record, binding):
                    self.assertEqual(item["source_retrieved_at_utc"], receipt)
                    self.assertIsNone(item["source_publication_lag_seconds"])
                    self.assertEqual(item["local_response_v1"], {
                        "batch_cutoff_utc": cutoff, "target_to_receipt_seconds": 86.5,
                        "independent_receipt_utc": None})
                lifecycle.validate_original_settlement_evidence(fc, record, self.root)
                if base == "research/framework_memory":
                    refusals = []
                    self.assertFalse(lifecycle.outcome_bound_to_frozen_forecast(
                        outcome, fc, self.root.resolve() / outputs, nonadmission=refusals))
                    self.assertEqual(refusals, ["FORECAST_SOURCE_ANCHOR_REJECTED"])

    def timed_fixture(self):
        fc, ev, _ = self.write_valid_fixture()
        ev["source_publication_lag_seconds"] = None
        ev["local_response_v1"] = {"batch_cutoff_utc": "2026-08-15T14:02:50Z",
                                    "target_to_receipt_seconds": 86.0,
                                    "independent_receipt_utc": None}
        return fc, ev

    def replace_evidence(self, ev):
        ev.pop("evidence_sha256", None)
        ev["evidence_sha256"] = digest(ev)
        path = self.evidence / (ev["forecast_id"] + ".json")
        path.write_bytes(canon(ev))
        return path

    def test_response_clock_bound_once_without_moving_outcome(self):
        fc, ev = self.timed_fixture()
        self.replace_evidence(ev)
        result = self.run_wrapper()
        self.assertEqual(result.returncode, 0, result.stdout)
        name = fc["forecast_id"] + ".json"
        before = [(folder / name).read_bytes() for folder in (self.outcomes, self.bindings)]
        outcome, binding = map(json.loads, before)
        self.assertEqual(outcome["evidence_lag_hours"], 0)
        self.assertEqual(outcome["settlement_target_utc"], fc["outcome_due_utc"])
        self.assertEqual(binding["local_response_v1"], ev["local_response_v1"])
        self.assertEqual(binding["source_retrieved_at_utc"], ev["source_retrieved_at_utc"])
        self.assertIsNone(binding["source_publication_lag_seconds"])
        self.assertFalse(binding["authority"]["scientific_skill_authority"])
        self.assertEqual(binding["evidence_sha256"], digest(ev))
        self.assertEqual(self.run_wrapper().returncode, 0)
        self.assertEqual(before, [(folder / name).read_bytes() for folder in (self.outcomes, self.bindings)])

    def test_response_mismatch_stops_before_writes_even_with_recomputed_hash(self):
        for key, value in (("batch_cutoff_utc", "2026-08-15T14:01:33Z"),
                           ("batch_cutoff_utc", "2026-08-15T14:03:01Z"),
                           ("batch_cutoff_utc", "2026-08-15T14:02:50"),
                           ("target_to_receipt_seconds", 85.0),
                           ("target_to_receipt_seconds", True),
                           ("independent_receipt_utc", "2026-08-15T14:03:00Z"),
                           ("source_publication_lag_seconds", 0), ("local_response_v1", None)):
            fc, ev = self.timed_fixture()
            container = ev if key in ev else ev["local_response_v1"]
            container[key] = value
            self.replace_evidence(ev)
            result = self.run_wrapper()
            self.assertEqual(result.returncode, 2, (key, result.stdout))
            self.assertIn("LOCAL_RESPONSE", result.stdout)
            self.assertFalse((self.outcomes / (fc["forecast_id"] + ".json")).exists())
            self.assertFalse((self.bindings / (fc["forecast_id"] + ".json")).exists())

    def test_malformed_legacy_lag_is_not_a_valid_clock(self):
        fc, ev, _ = self.write_valid_fixture()
        for invalid in (False, "86", [], -1):
            ev["source_publication_lag_seconds"] = invalid
            self.replace_evidence(ev)
            self.assertIn("LOCAL_RESPONSE_MISSING", self.run_wrapper().stdout)
            self.assertFalse((self.outcomes / (fc["forecast_id"] + ".json")).exists())

    def test_future_or_unbound_response_rejected(self):
        fc, ev = self.timed_fixture()
        path = self.replace_evidence(ev)
        result = self.run_wrapper(now="2026-08-15T14:02:59Z")
        self.assertEqual(result.returncode, 2)
        self.assertIn("LOCAL_RESPONSE_CLOCK_INVALID", result.stdout)
        ev["local_response_v1"]["batch_cutoff_utc"] = "2026-08-15T14:02:51Z"
        path.write_bytes(canon(ev))
        self.assertIn("LOCAL_RESPONSE_EVIDENCE_DIGEST_MISMATCH", self.run_wrapper().stdout)
        del ev["local_response_v1"]
        self.replace_evidence(ev)
        self.assertIn("LOCAL_RESPONSE_MISSING", self.run_wrapper().stdout)
        self.assertFalse((self.outcomes / (fc["forecast_id"] + ".json")).exists())

    def test_tampered_raw_payload_fails_closed_before_maturation(self):
        fc, _, raw_path = self.write_valid_fixture()
        raw_path.write_bytes(b"tampered")
        result = self.run_wrapper()
        self.assertEqual(result.returncode, 2)
        self.assertIn("SETTLEMENT_RAW_PAYLOAD_HASH_MISMATCH", result.stdout)
        self.assertFalse((self.outcomes / f"{fc['forecast_id']}.json").exists())

    def test_preexisting_transient_outcome_bytes_are_not_rewritten(self):
        fc, ev, _ = self.write_valid_fixture()
        self.outcomes.mkdir(parents=True)
        legacy = {
            "contract": "MATURED_OUTCOME_v3",
            "forecast_id": fc["forecast_id"],
            "status": "MATURED",
            "result": "HIT",
            "forecast_sha256": digest(fc),
            "evidence_path": "/tmp/legacy-run/evidence/source.json",
            "evidence_sha256": digest(ev),
            "scientific_score_eligible": True,
            "authority": {"model_weight_change": False, "portfolio_action": False},
        }
        outcome_path = self.outcomes / f"{fc['forecast_id']}.json"
        outcome_path.write_bytes(canon(legacy))
        before = outcome_path.read_bytes()

        result = self.run_wrapper()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(outcome_path.read_bytes(), before)
        binding = json.loads((self.bindings / f"{fc['forecast_id']}.json").read_text())
        self.assertEqual(binding["evidence_path"], f"evidence/{fc['forecast_id']}.json")
        self.assertEqual(binding["evidence_sha256"], digest(ev))

    def test_missing_evidence_inside_original_grace_stays_pending(self):
        fc = forecast()
        (self.forecasts / "forecast.json").write_bytes(canon(fc))
        result = self.run_wrapper(now="2026-08-15T15:00:00Z")
        self.assertEqual(result.returncode, 0, result.stderr)
        summary = json.loads(result.stdout)
        self.assertEqual(summary["engine"]["pending"], 1)
        self.assertFalse((self.outcomes / f"{fc['forecast_id']}.json").exists())


if __name__ == "__main__":
    unittest.main()

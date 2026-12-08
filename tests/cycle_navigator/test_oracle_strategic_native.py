"""ORACLE A3 tests against the native proof class and original issuer."""
import copy
import hashlib
import unittest
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from dataclasses import replace
from scripts.learning.strategic_compass import bind_forward_payload
from datetime import datetime, timezone

from scripts.cycle_navigator.price_input_attestation import OriginalSpotPriceProof, _canonical
from scripts.cycle_navigator.weekly_offline_issuer import (
    CLOCK, FIELD, METHOD, STRATEGIC_METHOD_V2, finalize_strategic,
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
            "status": "READY", "status_reason_codes": [],
            "decision_projection": {"issuer_method": METHOD, "protection": {"renewal": "NOT_RENEWED"},
                                    "next_21_30d": {"direction": "NO_EDGE", "btc_direction": "NO_EDGE",
                                                    "eth_direction": "NO_EDGE", "ethbtc_direction": "NO_EDGE",
                                                    "confidence": "UNKNOWN"}},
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
        self.assertEqual(result["issuer_method"], METHOD)
        self.assertEqual(result["decision_projection"]["issuer_method"], METHOD)
        self.assertEqual(result["forecast_freeze"][FIELD]["method"], STRATEGIC_METHOD_V2)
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

    def bind(self, result, *, tamper=None):
        freeze = result["forecast_freeze"]
        block = freeze[FIELD]
        manifest = {"contract": "CYCLE_NAVIGATOR_SOURCE_MANIFEST_v1",
                    "issuer_method": METHOD, "issue_number": 38,
                    "public_issue_number": 38,
                    FIELD: {"payload_sha256": hashlib.sha256(_canonical(block)).hexdigest(),
                            "source_proof": block["source_proof"]}}
        package = {**result, "contract": "CYCLE_NAVIGATOR_MACHINE_PACKAGE_v1",
                   "generated_unix": self.generated,
                   "source_manifest_sha256": hashlib.sha256(_canonical(manifest)).hexdigest()}
        if tamper is not None:
            tamper(package, freeze, manifest)
        p, f, m = map(_canonical, (package, freeze, manifest))
        return bind_forward_payload(p, f, m, expected_package_sha=hashlib.sha256(p).hexdigest(),
                                    expected_freeze_sha=hashlib.sha256(f).hexdigest())

    def test_native_freeze_manifest_consumer_binding(self):
        result = self.bind(self.run_finalizer(self.proof()))
        self.assertEqual(result["status"], "EXPERIMENTAL")
        self.assertEqual(result["authority"], "READBACK_ONLY_NO_OUTCOME_ADMISSION")
        self.assertEqual(result["targets"]["BTC"]["28"]["identity"]["target_at_utc"],
                         "2027-01-11T11:00:00Z")

    def test_legacy_abstention_owner_still_labels_constant_rule(self):
        from scripts.learning.strategic_compass_outcomes import abstention_label, asset_direction_scores
        result = self.run_finalizer(self.proof())
        self.assertEqual(result['status'], self.value['status'])
        self.assertEqual(result['status_reason_codes'], self.value['status_reason_codes'])
        month = result['decision_projection']['next_21_30d']
        self.assertEqual(month, self.value['decision_projection']['next_21_30d'])
        self.assertIn('Method: '+METHOD, result['readable_markdown'])
        self.assertEqual(result['readable_markdown'], self.value['readable_markdown'])
        self.assertEqual(result['x_ready_markdown'], self.value['x_ready_markdown'])
        with TemporaryDirectory() as d:
            repo = Path(d)
            path = repo/'CYCLE_NAVIGATOR_SOURCE_MANIFEST.json'
            path.write_text(json.dumps({'issuer_method': result['issuer_method']}))
            anchor = {'source_bindings': {'cycle_navigator': {'path': 'CYCLE_NAVIGATOR_MACHINE_PACKAGE.json'}},
                      'strategic_21_30d': month}
            scores = asset_direction_scores(month, '21_30d', 1., -1., 0.)
            label = abstention_label(repo, anchor, '21_30d', scores)
            self.assertEqual(label['label'], 'ABSTAIN_BY_CONSTANT_ISSUER_RULE')
            self.assertTrue(all(x['correct'] is None for x in scores.values()))

    def test_wrong_outer_method_rejected_even_with_recomputed_hash(self):
        def tamper(package, freeze, manifest):
            package['issuer_method'] = STRATEGIC_METHOD_V2
        with self.assertRaisesRegex(ValueError, 'STRATEGIC_FREEZE_OR_METHOD_MISMATCH'):
            self.bind(self.run_finalizer(self.proof()), tamper=tamper)

    def test_native_unavailable_round_trip(self):
        result = self.bind(self.run_finalizer(None))
        self.assertEqual(result["status"], "UNAVAILABLE")
        self.assertTrue(all(not row["path"] for row in result["forecast"]["assets"].values()))
        self.assertEqual(result["forecast"]["admission_reason"], "STRATEGIC_TYPED_SOURCE_REQUIRED")

    def test_unavailable_missing_reason_rejected_even_with_recomputed_hash(self):
        value = self.run_finalizer(None)
        del value["forecast_freeze"][FIELD]["admission_reason"]
        with self.assertRaisesRegex(ValueError, "STRATEGIC_ADMISSION_REASON_INVALID"):
            self.bind(value)

    def test_native_projection_tamper_fails_even_with_recomputed_hash(self):
        def tamper(package, freeze, manifest):
            package["decision_projection"][FIELD]["status"] = "UNAVAILABLE"
        with self.assertRaisesRegex(ValueError, "STRATEGIC_PROJECTION_MISMATCH"):
            self.bind(self.run_finalizer(self.proof()), tamper=tamper)

    def test_late_week_admission_reason(self):
        result = finalize_strategic(self.value, self.capture, self.proof(),
            generated_unix=self.generated + 3 * 86400, target_year=2026, target_week=51)
        block = result["forecast_freeze"][FIELD]
        self.assertEqual(block["status"], "UNAVAILABLE")
        self.assertEqual(block["admission_reason"], "STRATEGIC_SOURCE_CLOCK_INVALID")

    def test_cross_path_tamper_rejected_after_all_hashes_recomputed(self):
        result = self.run_finalizer(self.proof())
        row = result["forecast_freeze"][FIELD]["assets"]["ETHBTC"]
        row["path"][0]["base"] *= 1.00001
        with self.assertRaisesRegex(ValueError, "STRATEGIC_CROSS_PATH_INVALID"):
            self.bind(result)

    def test_receiver_rejects_stale_reference_after_all_hashes_recomputed(self):
        result = self.run_finalizer(self.proof())
        block = result["forecast_freeze"][FIELD]
        block["source_proof"]["completed_week"] = "2026-W49"
        for row in block["assets"].values():
            row["source_reference_at_utc"] = "2026-12-07T00:00:00Z"
        with self.assertRaisesRegex(ValueError, "STRATEGIC_SOURCE_REFERENCE_CLOCK_INVALID"):
            self.bind(result)

    def test_native_manifest_tamper_rejected(self):
        def tamper(package, freeze, manifest):
            manifest[FIELD]["payload_sha256"] = "b" * 64
            package["source_manifest_sha256"] = hashlib.sha256(_canonical(manifest)).hexdigest()
        with self.assertRaisesRegex(ValueError, "STRATEGIC_MANIFEST_PAYLOAD_MISMATCH"):
            self.bind(self.run_finalizer(self.proof()), tamper=tamper)



    def test_safety_gate_mutants_are_killed_by_regressions(self):
        # Compile exact native functions in a detached test namespace; never
        # modify source files, global production constants, or market data.
        import inspect
        from unittest.mock import patch
        from scripts.learning import strategic_compass as receiver
        from scripts.cycle_navigator import weekly_offline_issuer as issuer

        def mutant(fn, old, new):
            source = inspect.getsource(fn)
            self.assertEqual(source.count(old), 1, "mutation anchor must be unique")
            namespace = dict(fn.__globals__)
            exec(compile(source.replace(old, new), "<ORACLE_TEST_MUTANT>", "exec"), namespace)
            return namespace[fn.__name__]

        # Each original regression must pass before its negative-control run.
        self.test_cross_path_tamper_rejected_after_all_hashes_recomputed()
        cross = mutant(receiver.bind_forward_payload,
            "if (cp['base'],cp['bull'],cp['bear'])!=(ep['base']/bp['base'],ep['bull']/bp['bear'],ep['bear']/bp['bull']):",
            "if False:")
        with patch.dict(globals(), {"bind_forward_payload": cross}):
            with self.assertRaisesRegex(AssertionError, "ValueError not raised"):
                self.test_cross_path_tamper_rejected_after_all_hashes_recomputed()

        self.test_receiver_rejects_stale_reference_after_all_hashes_recomputed()
        stale = mutant(receiver.bind_forward_payload,
            " or not end.timestamp()<=clock['generated_unix']<=(end+STRATEGIC_ADMISSION_WINDOW).timestamp()", "")
        with patch.dict(globals(), {"bind_forward_payload": stale}):
            with self.assertRaisesRegex(AssertionError, "ValueError not raised"):
                self.test_receiver_rejects_stale_reference_after_all_hashes_recomputed()

        self.test_late_week_admission_reason()
        late = mutant(issuer.admit_strategic_source,
            "end+STRATEGIC_ADMISSION_WINDOW", "end+timedelta(days=365)")
        # The real finalizer must consume the mutated admission function.
        with patch.object(issuer, "admit_strategic_source", late):
            with self.assertRaisesRegex(AssertionError, "EXPERIMENTAL.*UNAVAILABLE"):
                self.test_late_week_admission_reason()


if __name__ == "__main__":
    unittest.main()

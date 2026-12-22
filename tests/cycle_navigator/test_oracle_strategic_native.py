"""ORACLE A3 tests against the native proof class and original issuer."""
import copy
import hashlib
import unittest
import json
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from dataclasses import replace
from scripts.learning.strategic_compass import bind_forward_payload
from datetime import datetime, timezone

from scripts.cycle_navigator.price_input_attestation import OriginalSpotPriceProof, _canonical
from scripts.cycle_navigator.weekly_offline_issuer import (
    CLOCK, FIELD, METHOD, STRATEGIC_METHOD_V2, finalize_strategic, propose_neutral_14d,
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
        # Static negative controls of the real native functions. No dynamically
        # compiled or executed source in a privileged workflow's test closure.
        from datetime import timedelta
        from unittest.mock import patch
        from scripts.learning import strategic_compass as receiver
        from scripts.cycle_navigator import weekly_offline_issuer as issuer

        self.test_cross_path_tamper_rejected_after_all_hashes_recomputed()
        with patch.object(receiver, "_strategic_cross_path_matches", return_value=True) as bypass:
            with self.assertRaisesRegex(AssertionError, "ValueError not raised"):
                self.test_cross_path_tamper_rejected_after_all_hashes_recomputed()
            self.assertTrue(bypass.called)

        self.test_receiver_rejects_stale_reference_after_all_hashes_recomputed()
        with patch.object(receiver, "STRATEGIC_ADMISSION_WINDOW", timedelta(days=365)):
            with self.assertRaisesRegex(AssertionError, "ValueError not raised"):
                self.test_receiver_rejects_stale_reference_after_all_hashes_recomputed()

        self.test_late_week_admission_reason()
        with patch.object(issuer, "STRATEGIC_ADMISSION_WINDOW", timedelta(days=365)):
            with self.assertRaisesRegex(AssertionError, "EXPERIMENTAL.*UNAVAILABLE"):
                self.test_late_week_admission_reason()


class Neutral14CandidateTests(unittest.TestCase):
    """Synthetic tape, no original forecasts, no live publication or outcomes."""
    def setUp(self):
        from math import exp
        self.generated = int(datetime(2026, 12, 22, 2, 15, tzinfo=timezone.utc).timestamp())
        self.cut = self.generated * 1000
        self.hour = 3600000
        self.end = self.cut // self.hour * self.hour
        self.rows = []
        for symbol, scale in (('BTCUSDT', 100.), ('ETHUSDT', 10.)):
            for i, t in enumerate(range(self.end - 673 * self.hour, self.end, self.hour)):
                self.rows.append({
                    'symbol': symbol, 'venue': 'BINANCE_SPOT', 'quote': 'USDT',
                    'open_ms': t, 'close_ms': t + self.hour - 1, 'known_ms': t + self.hour,
                    'close': scale * exp((i % 5) * .01),
                    'original_row_sha256': hashlib.sha256(f'{symbol}:{i}'.encode()).hexdigest(),
                })

    def proof(self, rows):
        return {
            'contract': 'CN_NC_VOL50_PIT_INPUT_RECEIPT_v1',
            'tape_sha256': hashlib.sha256(_canonical(rows)).hexdigest(),
            'original_receipt_sha256': 'b' * 64, 'cut_unix_ms': self.cut,
            'snapshot_sha': 'c' * 40, 'run_id': 123, 'run_attempt': 1,
            'snapshot_known_ms': self.end,
        }

    def binding(self, proof):
        # Synthetic independent context injection. Native auth is not inferred.
        return {k:v for k,v in proof.items() if k not in ('contract','cut_unix_ms')}

    def run_candidate(self, rows, proof=None, binding=None, generated=None, issue=40):
        p = self.proof(rows) if proof is None else proof
        b = self.binding(p) if binding is None else binding
        return propose_neutral_14d(rows, p, expected_binding=b,
            generated_unix=self.generated if generated is None else generated,
            machine_issue_number=issue)

    def test_neutral_exact_grid_clock_no_authority(self):
        from math import log, exp, sqrt
        from statistics import stdev
        before = copy.deepcopy(self.rows)
        result = self.run_candidate(self.rows)
        self.assertEqual(self.rows, before)
        self.assertEqual(result['status'], 'SOURCE_BOUND_CANDIDATE')
        self.assertEqual(result['authority'], 'CANDIDATE_ONLY_NO_RELEASE')
        self.assertEqual(result['target_unix'] - result['origin_unix'], 336 * 3600)
        self.assertEqual(set(result['assets']), {'BTC','ETH'})
        self.assertNotIn('direction', json.dumps(result))
        self.assertNotIn('probability', json.dumps(result))
        for a, offset in (('BTC',0),('ETH',673)):
            row = result['assets'][a]
            leg = self.rows[offset:offset+673]
            sigma = stdev([log(v['close']) - log(u['close']) for u,v in zip(leg,leg[1:])])
            self.assertEqual(row['return_count'], 672)
            self.assertEqual(row['reference_close_ms'], self.end - 1)
            self.assertEqual(row['reference_known_ms'], self.end)
            self.assertEqual(row['base'], leg[-1]['close'])
            self.assertEqual(row['hourly_sample_sigma'], sigma)
            self.assertEqual(row['upper_sensitivity'], row['base'] * exp(.674490 * sigma * sqrt(336)))
            self.assertEqual(row['lower_sensitivity'], row['base'] * exp(-.674490 * sigma * sqrt(336)))
            self.assertEqual(row['reference_to_target_ms'], result['target_unix']*1000 - row['reference_close_ms'])

    def test_neutral_independent_binding_refuses_self_asserted_receipt(self):
        proof = self.proof(self.rows)
        expected = self.binding(proof)
        for key, value in (('tape_sha256','d'*64),('original_receipt_sha256','d'*64),
                           ('run_id',124),('run_attempt',True),('snapshot_sha','d'*40),
                           ('snapshot_known_ms',self.end-1)):
            changed = dict(expected, **{key:value})
            r = self.run_candidate(self.rows, proof, changed)
            self.assertEqual(r['reason'], 'SOURCE_BINDING_MISMATCH')
            self.assertEqual(r['assets'], {})
        forged = copy.deepcopy(self.rows)
        forged[-1]['close'] *= 1.01
        self.assertEqual(self.run_candidate(forged, self.proof(forged), expected)['reason'], 'SOURCE_BINDING_MISMATCH')
        self.assertEqual(self.run_candidate(self.rows, proof, {})['reason'], 'SOURCE_BINDING_REQUIRED')
        self.assertEqual(self.run_candidate(forged, proof, expected)['reason'], 'SOURCE_BYTES_UNBOUND')

    def test_neutral_pair_and_clock_negatives(self):
        mutations = [
            lambda r:r.pop(), lambda r:r.__setitem__(1, copy.deepcopy(r[0])),
            lambda r:r[672].__setitem__('known_ms', self.cut+1),
            lambda r:r[672].__setitem__('known_ms', self.end+1),
            lambda r:r[672].__setitem__('known_ms', r[672]['close_ms']),
            lambda r:r[0].__setitem__('venue','BINANCE_FUTURES'),
            lambda r:r[0].__setitem__('quote','USD'),
            lambda r:r[0].__setitem__('symbol','BTCUSD'),
            lambda r:r[0].__setitem__('close',True),
            lambda r:r[0].__setitem__('close',0),
            lambda r:r[0].__setitem__('open_ms',r[0]['open_ms']+1),
            lambda r:r[0].__setitem__('close_ms',r[0]['close_ms']+1),
            lambda r:r[0].__setitem__('close',10**400),
            lambda r:r[672].__setitem__('open_ms',r[672]['open_ms']-self.hour),
        ]
        for n, change in enumerate(mutations):
            with self.subTest(mutation=n):
                rows = copy.deepcopy(self.rows)
                change(rows)
                result = self.run_candidate(rows)
                self.assertEqual(result['status'], 'UNAVAILABLE')
                self.assertEqual(result['assets'], {})
        rows = copy.deepcopy(self.rows)
        rows[0]['close'] = float('nan')
        self.assertEqual(self.run_candidate(rows,self.proof(self.rows))['assets'], {})
        for generated,issue in ((True,40),(0,40),(-1,40),(10**50,40),(253402300799,40),
                                (self.generated,0),(self.generated,False)):
            with self.subTest(generated=generated,issue=issue):
                result = self.run_candidate(self.rows,generated=generated,issue=issue)
                self.assertEqual(result['reason'], 'CLOCK_IDENTITY_INVALID')
                self.assertNotIn('target_unix',result)
                self.assertEqual(result['assets'], {})

    def test_neutral_zero_sigma_is_valid(self):
        rows = copy.deepcopy(self.rows)
        for row in rows:
            row['close'] = 100.
        result = self.run_candidate(rows)
        self.assertEqual(result['status'],'SOURCE_BOUND_CANDIDATE')
        for asset in result['assets'].values():
            self.assertEqual(asset['hourly_sample_sigma'], 0)
            self.assertEqual(asset['lower_sensitivity'], 100.)
            self.assertEqual(asset['upper_sensitivity'], 100.)


    def _boundary_fixture(self):
        from scripts.cycle_navigator.weekly_offline_issuer import _neutral14_original_binding_check
        week_dir="05_CYCLE_NAVIGATOR/weekly/2026/W52"
        issue,public=40,39
        p=self.proof(self.rows); binding=self.binding(p); candidate=self.run_candidate(self.rows)
        observation={"contract":"CN_NEUTRAL14_NATIVE_ORIGINAL_PREFLIGHT_v1",
                     "source_class":"NEUTRAL14_DURABLE_NATIVE_SOURCE_v1",
                     "machine_issue_number":issue,"generated_unix":self.generated,
                     "source_proof":p,"expected_binding":binding,"rows":self.rows}
        docs={
            "package":{"contract":"CYCLE_NAVIGATOR_MACHINE_PACKAGE_v1","issue_number":issue,
                       "public_issue_number":public,"generated_unix":self.generated},
            "freeze":{"forecast_horizon_days":7,"neutral_forward_path_14d":candidate},
            "manifest":{"contract":"CYCLE_NAVIGATOR_SOURCE_MANIFEST_v1","issue_number":issue,
                        "public_issue_number":public,"target_iso_year":2026,"target_iso_week":52},
            "pointer":{"contract":"CYCLE_NAVIGATOR_DELIVERY_POINTER_v1","issue_number":issue,
                       "public_issue_number":public,"week_dir":week_dir,"iso_year":2026,"iso_week":52},
            "series":{"contract":"CN_PUBLIC_SERIES_BINDING_v1","machine_issue_number":issue,
                      "public_issue_number":public,"forecast_week":"2026-W52",
                      "site_publication_status":"SITE_FROZEN_SOURCE_OF_RECORD",
                      "site_publication_receipt":week_dir+"/CYCLE_NAVIGATOR_SITE_PUBLIC_FREEZE_RECEIPT.json"},
            "site":{"contract":"CN_SITE_PUBLIC_FREEZE_RECEIPT_v1","machine_issue_number":issue,
                    "public_issue_number":public,"forecast_week":"2026-W52","frozen_unix":self.generated,
                    "source_forecast_freeze_path":week_dir+"/CYCLE_NAVIGATOR_FORECAST_FREEZE.json",
                    "source_binding_path":week_dir+"/CYCLE_NAVIGATOR_PUBLIC_SERIES_BINDING.json",
                    "status":"SITE_FROZEN_SOURCE_OF_RECORD","identity_basis":"SITE_FROZEN_PUBLIC_SERIES_BINDING"}}
        return docs,observation,week_dir

    def _boundary_seal(self,docs,observation):
        h=lambda v:hashlib.sha256(_canonical(v)).hexdigest()
        candidate=docs["freeze"].get("neutral_forward_path_14d")
        if candidate is not None:
            docs["manifest"]["neutral_forward_path_14d"]={"source_class":observation["source_class"],
                    "payload_sha256":h(candidate),"source_preflight_sha256":h({k:v for k,v in observation.items() if k!="rows"})}
        docs["package"]["forecast_freeze"]=copy.deepcopy(docs["freeze"])
        docs["package"]["source_manifest_sha256"]=h(docs["manifest"])
        docs["pointer"]["machine_package_sha256"]=h(docs["package"])
        docs["pointer"]["forecast_freeze_sha256"]=h(docs["freeze"])
        docs["site"]["source_forecast_freeze_sha256"]=h(docs["freeze"])
        docs["site"]["source_manifest_sha256"]=h(docs["manifest"])
        return {k:_canonical(v) for k,v in docs.items()}

    def test_neutral14_original_boundary_recompute_and_clock(self):
        from scripts.cycle_navigator.weekly_offline_issuer import _neutral14_original_binding_check
        docs,observation,week=self._boundary_fixture()
        original=self._boundary_seal(docs,observation)
        result=_neutral14_original_binding_check(original,week,observation)
        self.assertEqual(result["status"],"ORIGINAL_BYTES_AND_SOURCE_BOUND_NOT_RELEASED")
        self.assertEqual(result["target_unix"]-result["origin_unix"],336*3600)
        self.assertEqual((result["machine_issue_number"],result["public_issue_number"]),(40,39))
        for mutate,reason in (
            (lambda d,o:d["freeze"].pop("neutral_forward_path_14d"),"NEUTRAL14_NOT_IN_ORIGINAL_FREEZE"),
            (lambda d,o:d["site"].__setitem__("frozen_unix",self.generated+1),"NEUTRAL14_ORIGINAL_ISSUE_CLOCK"),
            (lambda d,o:d["series"].__setitem__("machine_issue_number",39),"NEUTRAL14_ORIGINAL_ISSUE_CLOCK"),
            (lambda d,o:d["freeze"]["neutral_forward_path_14d"].__setitem__("target_unix",result["target_unix"]-3600),"NEUTRAL14_CANDIDATE_IDENTITY"),
            (lambda d,o:o.__setitem__("contract","CN_NEUTRAL14_NATIVE_REPLAY_ONLY_v1"),"NEUTRAL14_NATIVE_ORIGINAL_PREFLIGHT_MISSING"),
            (lambda d,o:o["source_proof"].__setitem__("contract","CN_NEUTRAL14_NATIVE_REPLAY_ONLY_v1"),"NEUTRAL14_NATIVE_SOURCE_BINDING"),
            (lambda d,o:d["freeze"]["neutral_forward_path_14d"]["assets"]["BTC"].__setitem__("base",1),"NEUTRAL14_ORIGINAL_CANDIDATE_RECOMPUTE"),
            (lambda d,o:o["expected_binding"].__setitem__("run_id",999),"NEUTRAL14_ORIGINAL_CANDIDATE_RECOMPUTE"),
        ):
            d,o,w=self._boundary_fixture(); mutate(d,o)
            with self.assertRaisesRegex(ValueError,reason):
                _neutral14_original_binding_check(self._boundary_seal(d,o),w,o)
        changed=dict(original,freeze=b"{}")
        with self.assertRaisesRegex(ValueError,"NEUTRAL14_ORIGINAL_HASH_BINDING"):
            _neutral14_original_binding_check(changed,week,observation)

    def test_neutral14_original_first_main_refuses_replacement(self):
        from unittest.mock import patch
        from scripts.cycle_navigator import weekly_offline_issuer as mod
        docs,observation,week=self._boundary_fixture()
        artifacts=self._boundary_seal(docs,observation)
        sha="a"*40
        def git(repo,*args):
            if args[0]=="rev-parse":return b"false" if "--is-shallow-repository" in args else sha.encode()
            return str(self.generated+1).encode()
        def blob(repo,commit,path):return artifacts[next(k for k,v in mod._NEUTRAL14_ORIGINAL_FILES.items() if path.endswith("/"+v))]
        with patch.object(mod,"_vdr_git",side_effect=git),patch.object(mod,"_vdr_ref_blob",side_effect=blob):
            with patch.object(mod,"_vdr_first_parent_touches",return_value=[sha]):
                r=mod.neutral14_original_first_main_readback(None,week,observation,expected_native_main_sha=sha)
                self.assertEqual(r["status"],"ORIGINAL_BYTES_AND_SOURCE_BOUND_NOT_RELEASED")
                self.assertEqual(r["first_main_commit"],sha)
                r=mod.neutral14_original_first_main_readback(None,week,observation,expected_native_main_sha=sha,ref="untrusted-feature-branch")
                self.assertEqual(r["reason"],"NEUTRAL14_NATIVE_MAIN_REQUIRED")
                r=mod.neutral14_original_first_main_readback(None,week,observation,expected_native_main_sha="b"*40)
                self.assertEqual(r["reason"],"NEUTRAL14_NATIVE_MAIN_MISMATCH")
                def wrong_ancestor(repo,*args):
                    if args[0]=="merge-base":raise subprocess.CalledProcessError(1,args)
                    return git(repo,*args)
                with patch.object(mod,"_vdr_git",side_effect=wrong_ancestor):
                    r=mod.neutral14_original_first_main_readback(None,week,observation,expected_native_main_sha=sha)
                    self.assertEqual(r["status"],"UNAVAILABLE")
            with patch.object(mod,"_vdr_first_parent_touches",return_value=[sha,"b"*40]):
                r=mod.neutral14_original_first_main_readback(None,week,observation,expected_native_main_sha=sha)
                self.assertEqual(r["reason"],"NEUTRAL14_ORIGINAL_FIRST_MAIN_OR_REWRITE_UNPROVEN")

    def test_neutral14_original_typed_alias_and_json_veto(self):
        from scripts.cycle_navigator.weekly_offline_issuer import _neutral14_original_binding_check
        for row in self.rows: row["close"]=1
        docs,observation,week=self._boundary_fixture()
        original=self._boundary_seal(docs,observation)
        self.assertEqual(_neutral14_original_binding_check(original,week,observation)["status"],
                         "ORIGINAL_BYTES_AND_SOURCE_BOUND_NOT_RELEASED")
        docs["freeze"]["neutral_forward_path_14d"]["assets"]["BTC"]["base"]=True
        with self.assertRaisesRegex(ValueError,"NEUTRAL14_ORIGINAL_CANDIDATE_RECOMPUTE"):
            _neutral14_original_binding_check(self._boundary_seal(docs,observation),week,observation)
        d,o,w=self._boundary_fixture(); original=self._boundary_seal(d,o)
        d["package"]["forecast_freeze"]["neutral_forward_path_14d"]["assets"]["BTC"]["base"]=True
        original["package"]=_canonical(d["package"])
        d["pointer"]["machine_package_sha256"]=hashlib.sha256(original["package"]).hexdigest()
        original["pointer"]=_canonical(d["pointer"])
        with self.assertRaisesRegex(ValueError,"NEUTRAL14_ORIGINAL_HASH_BINDING"):
            _neutral14_original_binding_check(original,w,o)
        d,o,w=self._boundary_fixture()
        d["freeze"]["neutral_forward_path_14d"]["source_proof"]=dict(o["source_proof"],run_attempt=True)
        with self.assertRaisesRegex(ValueError,"NEUTRAL14_NATIVE_SOURCE_BINDING"):
            _neutral14_original_binding_check(self._boundary_seal(d,o),w,o)
        d,o,w=self._boundary_fixture(); original=self._boundary_seal(d,o)
        original["manifest"]=original["manifest"].replace(b'{"',b'{"issue_number":40,"',1)
        with self.assertRaisesRegex(ValueError,"NEUTRAL14_ORIGINAL_DUPLICATE_KEY"):
            _neutral14_original_binding_check(original,w,o)
        original["manifest"]=b'{"bad":NaN}'
        with self.assertRaisesRegex(ValueError,"NEUTRAL14_ORIGINAL_NONFINITE_JSON"):
            _neutral14_original_binding_check(original,w,o)


if __name__ == "__main__":
    unittest.main()

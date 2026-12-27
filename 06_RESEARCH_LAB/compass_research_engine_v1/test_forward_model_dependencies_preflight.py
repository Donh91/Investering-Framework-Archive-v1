"""Detached unit tests; metadata registries are exact existing public source bytes.
No market values, native calls, output/model artifacts or source admission.
"""
from pathlib import Path
import copy
import unittest
from forward_model_dependencies_preflight import CONTRACT, sha, seal, assess_primary, assess_explicit_fallback
HERE = Path(__file__).parent
ROOT = HERE.parents[1]
SOURCE = (ROOT / "02_DATA_PING/source_integrations/2026-09-02__auto-market-state-source-admission-v1_1.json").read_bytes()
SENSOR = (ROOT / "04_MARKET_LEARNING/shadow_registry/REGISTRY.json").read_bytes()
H = 3_600_000
CUT = 1_800_000_000_000
D = lambda n: str(n)*64

def feature(fid, *, source="Hourly Sequence", family="BINANCE_SPOT+OKX_DERIVATIVES", path="03_DAILY_CAPTURE_LOGS/hourly/LATEST.json", group="market", mode="REQUIRED", transform="v1", sensor_id=None, sensor_version=None, subject=None, transform_id="close_vwap"):
    return {"feature_id": fid, "subject_id": subject or fid, "transform_id": transform_id, "transform_version": transform, "source_name": source, "source_contract": "AUTO_MARKET_STATE_PACKET_v1",
            "source_family": family, "owner_path": path, "sensor_id": sensor_id, "sensor_version": sensor_version,
            "dependency_group": group, "mode": mode, "venue": "TEST_VENUE", "unit": "TEST_UNIT", "grain": "hour",
            "calendar": "24/7", "lookback_ms": 672*H, "required_count": 673, "max_age_ms": H,
            "rights_receipt_sha256": D(2), "research_admission_sha256": D(3)}

def context():
    return feature("sentiment", source="CFGI sentiment", family="CFGI", path="03_DAILY_CAPTURE_LOGS/captures/LATEST.json",
                   mode="CONTEXT_ONLY", group="sentiment")

def macro():
    return feature("macro", source="FRED slow macro context", family="FRED", path="03_DAILY_CAPTURE_LOGS/captures", group="macro")

def spec(features=None):
    return {"contract": CONTRACT, "variant_id":"DEV_RANGE", "model_id":"RANGE_REFERENCE_TEST", "model_version":"v1",
            "code_sha256":D(1), "horizons_h":[336,720], "source_registry_sha256":sha(SOURCE), "sensor_registry_sha256":sha(SENSOR),
            "features": copy.deepcopy(features if features is not None else [feature("btc"),feature("eth"),context()]),
            "fallback_of_sha256":None,"fallback_on_missing":[]}

def observed(f):
    r={k:v for k,v in f.items() if k not in ("mode","lookback_ms","required_count","max_age_ms")}
    r.update({"observed_oldest_ms": CUT-f["lookback_ms"], "observed_latest_ms":CUT,
              "first_known_ms":CUT, "vintage_received_ms":CUT,"row_count":f["required_count"],
              "raw_sha256":D(4),"coverage_sha256":D(5),"lineage_sha256":D(6),"feature_sha256":D(7),"status":"PRESENT"})
    return r

def run(s, rows, pin=None):
    return assess_primary(s, pin or seal(s), SOURCE, SENSOR, rows, cutoff_ms=CUT, horizon_h=336)

class DependenciesTest(unittest.TestCase):
    def setUp(self):
        self.s = spec()
        self.rows = [observed(f) for f in self.s["features"]]
    def mutate(self, key, value, index=0):
        self.rows[index][key] = value
        return run(self.s,self.rows)
    def test_exact_registry_and_nominal(self):
        result=run(self.s,self.rows)
        self.assertEqual(result["disposition"],"DETACHED_STRUCTURAL_MATCH")
        self.assertEqual(result["dependency_group_count"],1)
        self.assertIsNone(result["independent_vote_count"])
        self.assertTrue(all(result[k] is False for k in ("source_authentication_verified","scientific_admission","forecast_issued","publication_authority")))
    def test_context_outage_same_math(self):
        full=run(self.s,self.rows); missing=run(self.s,self.rows[:2])
        self.assertEqual(full["input_manifest_sha256"],missing["input_manifest_sha256"])
        self.assertEqual(missing["context"],{"sentiment":"MISSING"})
    def test_context_explicit_unavailable_same_math(self):
        full=run(self.s,self.rows); dropped=self.mutate("status","UNAVAILABLE",2)
        self.assertEqual(full["input_manifest_sha256"],dropped["input_manifest_sha256"])
        self.assertEqual(dropped["context"],{"sentiment":"UNAVAILABLE"})
    def test_missing_required(self):
        r=run(self.s,self.rows[1:]);self.assertEqual(r["required_errors"]["btc"],"MISSING");self.assertIsNone(r["input_manifest_sha256"])
    def test_duplicate_input_and_undeclared(self):
        for rows in ([*self.rows,self.rows[0]],[*self.rows,observed(macro())]):
            with self.assertRaises(ValueError):run(self.s,rows)
    def test_duplicate_feature_spec(self):
        self.s["features"].append(self.s["features"][0])
        with self.assertRaisesRegex(ValueError,"REGISTRY_IDENTITY"):run(self.s,self.rows)
    def test_same_family_split_invalid(self):
        self.s["features"][1]["dependency_group"]="fake_independent"
        with self.assertRaisesRegex(ValueError,"SHARED_UPSTREAM_DOUBLE_GROUP"):run(self.s,self.rows)
    def test_overlapping_combined_family(self):
        okx=feature("oi",source="OKX derivatives",family="OKX",group="derivative_separate")
        self.s["features"].append(okx)
        with self.assertRaisesRegex(ValueError,"SHARED_UPSTREAM_DOUBLE_GROUP"):run(self.s,self.rows)
    def test_generic_upstream_requires_read_closure(self):
        generic=feature("aggregate",source="Live Anchor",family="BINANCE+OKX+COINGECKO+CONTEXT_OWNERS",path="03_DAILY_CAPTURE_LOGS/captures/LATEST.json",group="market")
        self.s["features"].append(generic)
        with self.assertRaisesRegex(ValueError,"UPSTREAM_READ_CLOSURE_REQUIRED"):run(self.s,self.rows)
    def test_rejected_plugin_not_model_input(self):
        self.s["features"][0]["source_name"]="Binance ChatGPT plugin"
        with self.assertRaisesRegex(ValueError,"SOURCE_OWNER_STATUS"):run(self.s,self.rows)
    def test_unrecovered_sensor_context_only(self):
        self.s["features"][0]["sensor_id"]="BREADTH_FORWARD_FAMILY"
        self.s["features"][0]["sensor_version"]="SOURCE_PATH_VERSIONED_IN_GIT; EXACT_FAMILY_DEFINITION_REQUIRES_RECOVERY"
        with self.assertRaisesRegex(ValueError,"SENSOR_RECOVERY_REQUIRED"):run(self.s,self.rows)
    def test_sensor_wrong_owner_rejected(self):
        f=macro()
        f["sensor_id"]="ENTRY_SIGNAL_LEDGER"
        f["sensor_version"]="ENTRY_SIGNAL_DEFINITION_v1_2_CANONICAL_PROMOTION_GUARD"
        s=spec([f])
        with self.assertRaisesRegex(ValueError,"SENSOR_SOURCE_CLOSURE_REQUIRED"):run(s,[observed(f)])
    def test_sensor_exact_owner_context(self):
        f=feature("entry",source="Entry Signal Ledger",family="GITHUB_DERIVED_FROM_EXISTING_OWNERS",
                  path="04_MARKET_LEARNING/entry_signals/LATEST.json",mode="CONTEXT_ONLY",
                  group="entry",sensor_id="ENTRY_SIGNAL_LEDGER",
                  sensor_version="ENTRY_SIGNAL_DEFINITION_v1_2_CANONICAL_PROMOTION_GUARD")
        s=spec([feature("btc"),f])
        self.assertEqual(run(s,[observed(x) for x in s["features"]])["context"],{"entry":"PRESENT_STRUCTURAL_ONLY"})
    def test_semantic_alias_rejected_even_changed_role_or_version(self):
        for changed in ({},{"mode":"CONTEXT_ONLY"},{"transform_version":"v2"}):
            a=feature("btc");b={**a,"feature_id":"btc_alias",**changed};s=spec([a,b])
            with self.assertRaisesRegex(ValueError,"DUPLICATE_SEMANTIC_FEATURE"):run(s,[observed(x) for x in s["features"]])
    def test_distinct_named_transform_same_subject_and_group(self):
        s=spec([feature("btc",subject="BTCUSDT"),feature("btc_range",subject="BTCUSDT",transform_id="price_range")])
        r=run(s,[observed(x) for x in s["features"]])
        self.assertEqual(r["disposition"],"DETACHED_STRUCTURAL_MATCH")
        self.assertEqual(r["dependency_group_count"],1)
    def test_semantic_subject_binding(self):
        self.assertEqual(self.mutate("subject_id","wrong")["required_errors"]["btc"],"FEATURE_SOURCE_VERSION_OR_RIGHTS")
    def test_version_binding(self):
        self.assertEqual(self.mutate("transform_version","v2")["required_errors"]["btc"],"FEATURE_SOURCE_VERSION_OR_RIGHTS")
    def test_source_family_binding(self):
        self.assertEqual(self.mutate("source_family","FRED")["required_errors"]["btc"],"FEATURE_SOURCE_VERSION_OR_RIGHTS")
    def test_rights_receipt(self):
        self.assertEqual(self.mutate("rights_receipt_sha256",D(9))["required_errors"]["btc"],"FEATURE_SOURCE_VERSION_OR_RIGHTS")
    def test_scientific_receipt(self):
        self.assertEqual(self.mutate("research_admission_sha256",D(9))["required_errors"]["btc"],"FEATURE_SOURCE_VERSION_OR_RIGHTS")
    def test_lineage_required(self):
        self.assertEqual(self.mutate("lineage_sha256",None)["required_errors"]["btc"],"SOURCE_OR_LINEAGE")
    def test_late_vintage_and_first_known(self):
        self.assertEqual(self.mutate("vintage_received_ms",CUT+1)["required_errors"]["btc"],"CLOCK_OR_VINTAGE")
        self.rows[0]["first_known_ms"]=CUT+1
        self.assertEqual(run(self.s,self.rows)["required_errors"]["btc"],"CLOCK_OR_VINTAGE")
    def test_stale(self):
        self.rows[0]["observed_latest_ms"]=CUT-H-1
        self.assertEqual(run(self.s,self.rows)["required_errors"]["btc"],"STALE")
    def test_coverage_count(self):
        self.assertEqual(self.mutate("row_count",672)["required_errors"]["btc"],"COVERAGE")
    def test_single_observation_cannot_span_nonzero_window(self):
        for h in (336, 720):
            for count, span in ((1, 672*H), (2, 672*H), (1, 0)):
                with self.subTest(h=h, count=count, span=span):
                    s = spec()
                    s["features"][0].update(required_count=count, lookback_ms=span)
                    rows = [observed(f) for f in s["features"]]
                    call = lambda: assess_primary(s, seal(s), SOURCE, SENSOR, rows,
                                                  cutoff_ms=CUT, horizon_h=h)
                    if count == 1:
                        with self.assertRaisesRegex(ValueError, "FEATURE_COVERAGE_POLICY"):
                            call()
                    else:
                        self.assertEqual(call()["disposition"], "DETACHED_STRUCTURAL_MATCH")

    def test_coverage_window(self):
        self.assertEqual(self.mutate("observed_oldest_ms",CUT-673*H)["required_errors"]["btc"],"COVERAGE")
    def test_boolean_clock_not_integer(self):
        self.assertEqual(self.mutate("row_count",True)["required_errors"]["btc"],"CLOCK_OR_COVERAGE")
    def test_wrong_undeclared_horizon(self):
        with self.assertRaisesRegex(ValueError,"HORIZON_NOT_DECLARED"):
            assess_primary(self.s,seal(self.s),SOURCE,SENSOR,self.rows,cutoff_ms=CUT,horizon_h=168)
    def test_pin_mismatch(self):
        pin=seal(self.s);self.s["model_version"]="v2"
        with self.assertRaisesRegex(ValueError,"SPEC_PIN"):run(self.s,self.rows,pin)
    def test_registry_byte_pin_mismatch(self):
        with self.assertRaisesRegex(ValueError,"REGISTRY_PIN"):
            assess_primary(self.s,seal(self.s),SOURCE+b" ",SENSOR,self.rows,cutoff_ms=CUT,horizon_h=336)
    def test_new_feature_exact_variant(self):
        new=spec([*self.s["features"],macro()]);new["variant_id"]="DEV_MULTIFAMILY";new["model_version"]="v2"
        self.assertEqual(run(new,self.rows)["required_errors"],{"macro":"MISSING"})
        self.assertEqual(run(new,[*self.rows,observed(macro())])["dependency_group_count"],2)
    def fallback_pair(self):
        primary=spec([*self.s["features"],macro()]);primary["variant_id"]="DEV_MULTIFAMILY";primary["model_version"]="v2"
        fallback=copy.deepcopy(self.s);fallback["fallback_of_sha256"]=seal(primary);fallback["fallback_on_missing"]=["macro"];fallback["variant_id"]="DEV_FALLBACK"
        return primary,fallback
    def fallback_run(self,p,f,rows):
        return assess_explicit_fallback(p,seal(p),f,seal(f),SOURCE,SENSOR,rows,cutoff_ms=CUT,horizon_h=336)
    def unavailable(self):
        row = observed(macro())
        row.update(status="UNAVAILABLE", row_count=0, observed_oldest_ms=None,
                   observed_latest_ms=None, raw_sha256=None, coverage_sha256=None,
                   lineage_sha256=None, feature_sha256=None)
        return row

    def test_required_outage_cannot_reuse_stale_receipt(self):
        p, f = self.fallback_pair()
        for h in (336, 720):
            def fallback(known, received):
                row = {**self.unavailable(), "first_known_ms": known, "vintage_received_ms": received}
                return assess_explicit_fallback(p, seal(p), f, seal(f), SOURCE, SENSOR,
                                                [*self.rows, row], cutoff_ms=CUT, horizon_h=h)
            for known, received in [(CUT-H-1, CUT-H-1), (CUT-H-1, CUT), (0, 0)]:
                with self.subTest(h=h, known=known, received=received):
                    with self.assertRaisesRegex(ValueError, "FALLBACK_TRIGGER_NOT_QUALIFIED"):
                        fallback(known, received)
            self.assertEqual(fallback(CUT-H, CUT)["disposition"], "DETACHED_STRUCTURAL_MATCH")

    def test_explicit_unavailability_requires_empty_observation_as_of_cutoff(self):
        p, f = self.fallback_pair()
        for h in (336, 720):
            with self.subTest(h=h):
                rows = [*self.rows, self.unavailable()]
                result = assess_explicit_fallback(p, seal(p), f, seal(f), SOURCE, SENSOR,
                                                  rows, cutoff_ms=CUT, horizon_h=h)
                self.assertEqual(result["disposition"], "DETACHED_STRUCTURAL_MATCH")
                self.assertEqual(result["omitted_required_features"], ["macro"])
                self.assertFalse(any(result[k] for k in ("source_authentication_verified",
                                     "scientific_admission", "forecast_issued", "publication_authority")))

    def test_unavailable_flag_cannot_mask_bad_observation(self):
        p, f = self.fallback_pair()
        cases = {
            "stale": {"observed_latest_ms": CUT-2*H, "observed_oldest_ms": CUT-674*H},
            "future": {"first_known_ms": CUT+1, "vintage_received_ms": CUT+1},
            "gap": {"row_count": 672},
            "lineage": {"lineage_sha256": None},
        }
        for h in (336, 720):
            for name, changes in cases.items():
                for state in ("PRESENT", "UNAVAILABLE"):
                    with self.subTest(h=h, name=name, state=state):
                        row = {**observed(macro()), **changes, "status": state}
                        with self.assertRaisesRegex(ValueError, "FALLBACK_TRIGGER_NOT_QUALIFIED"):
                            assess_explicit_fallback(p, seal(p), f, seal(f), SOURCE, SENSOR,
                                                     [*self.rows, row], cutoff_ms=CUT, horizon_h=h)

    def test_unavailable_tombstone_rejects_bad_clocks_and_residuals(self):
        p, f = self.fallback_pair()
        for key, value in [("first_known_ms", None), ("first_known_ms", -1),
                           ("first_known_ms", False), ("vintage_received_ms", CUT+1),
                           ("vintage_received_ms", CUT-1), ("row_count", False),
                           ("row_count", 1), ("observed_oldest_ms", 0), ("observed_latest_ms", CUT),
                           ("raw_sha256", D(4)), ("coverage_sha256", D(5)),
                           ("lineage_sha256", D(6)), ("feature_sha256", D(7))]:
            with self.subTest(key=key, value=value):
                row = {**self.unavailable(), key: value}
                with self.assertRaisesRegex(ValueError, "FALLBACK_TRIGGER_NOT_QUALIFIED"):
                    self.fallback_run(p, f, [*self.rows, row])

    def test_exact_explicit_fallback(self):
        p,f=self.fallback_pair()
        r=self.fallback_run(p,f,self.rows)
        self.assertEqual(r["variant_id"],"DEV_FALLBACK");self.assertEqual(r["omitted_required_features"],["macro"])
        self.assertFalse(r["forecast_issued"])
    def test_fallback_not_silent(self):
        p,f=self.fallback_pair()
        with self.assertRaisesRegex(ValueError,"EXPLICIT_FALLBACK_REQUIRED"):run(f,self.rows)
        with self.assertRaisesRegex(ValueError,"FALLBACK_TRIGGER_NOT_QUALIFIED"):self.fallback_run(p,f,[*self.rows,observed(macro())])
    def test_fallback_wrong_hash(self):
        p,f=self.fallback_pair();f["fallback_of_sha256"]=D(9)
        with self.assertRaisesRegex(ValueError,"FALLBACK_UNBOUND"):self.fallback_run(p,f,self.rows)
    def test_fallback_same_version(self):
        p,f=self.fallback_pair();f["model_version"]=p["model_version"]
        with self.assertRaisesRegex(ValueError,"FALLBACK_VERSION_NOT_DISTINCT"):self.fallback_run(p,f,self.rows)
    def test_fallback_requires_every_other_required_feature(self):
        p,f=self.fallback_pair()
        with self.assertRaisesRegex(ValueError,"FALLBACK_TRIGGER_NOT_QUALIFIED"):self.fallback_run(p,f,self.rows[1:])
    def test_fallback_no_stale_or_rights_escape(self):
        p,f=self.fallback_pair();m=observed(macro());m["rights_receipt_sha256"]=D(9)
        with self.assertRaisesRegex(ValueError,"FALLBACK_TRIGGER_NOT_QUALIFIED"):self.fallback_run(p,f,[*self.rows,m])
    def test_fallback_no_dependency_change(self):
        p,f=self.fallback_pair();f["features"][0]["transform_version"]="v9"
        with self.assertRaisesRegex(ValueError,"FALLBACK_DEPENDENCY_DRIFT"):self.fallback_run(p,f,self.rows)

if __name__=="__main__":
    unittest.main()

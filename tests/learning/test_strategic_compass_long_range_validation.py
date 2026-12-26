import copy
import unittest
import hashlib,json
from datetime import datetime,timedelta,timezone

from scripts.learning.strategic_compass_long_range_validation import validate_candidate
from scripts.learning import strategic_compass_long_range_validation as point_module


def fixture_policy(v,prior=None):
    f=v["frozen_issue"]; prior={} if prior is None else prior
    root=next((x for x in prior.values() if x.get("revision_of") is None),f)
    origin=datetime.fromisoformat(f["origin_utc"].replace("Z","+00:00"))
    return {"authority":"INDEPENDENT_DETACHED_POLICY_CENSUS_ONLY",
        "registered_at_utc":(origin-timedelta(days=1)).isoformat().replace("+00:00","Z"),
        "slot":[f[k] for k in ("asset","quote","venue","instrument","origin_utc","horizon_days","target_utc")],
        "primary_forecast_id":root["forecast_id"],"primary_model_sha256":root.get("model_sha256") or H,
        "max_original_lag_seconds":3600,"delivery_deadline_utc":(origin+timedelta(minutes=45)).isoformat().replace("+00:00","Z"),
        "census":copy.deepcopy(prior),"census_sha256":digest(prior),
        "current_forecast_id":f["forecast_id"],"current_model_sha256":f["model_sha256"],
        "current_revision_of":f["revision_of"],"current_freeze_sha256":f["freeze_content_sha256"]}
def validate_exact_point_candidate(v,**kwargs):
    if v.get("contract")=="LONG_RANGE_EXACT_POINT_v1_CANDIDATE" and "independent_policy" not in kwargs:
        try: kwargs["independent_policy"]=fixture_policy(v,kwargs.get("prior_issues"))
        except (KeyError,TypeError,ValueError): pass
    return point_module.validate_exact_point_candidate(v,**kwargs)
def preview_exact_point_score(v,**kwargs):
    if "independent_policy" not in kwargs: kwargs["independent_policy"]=fixture_policy(v,kwargs.get("prior_issues"))
    return point_module.preview_exact_point_score(v,**kwargs)


H = "f" * 64


def fixture():
    return {
        "contract": "LONG_RANGE_SCENARIO_v0_1_CANDIDATE", "authority": "SHADOW_SCENARIO_ONLY", "status": "SCENARIO_ONLY",
        "frozen_issue": {"forecast_id": "candidate-a", "issued_at_utc": "2026-10-21T08:00:00Z", "cutoff_utc": "2026-10-21T07:45:00Z", "source_manifest_sha256": H, "model_policy_version": "research-1", "freeze_content_sha256": H, "revision_of": None, "revision_cost": None},
        "observation": {"as_of_utc": "2026-10-21T07:30:00Z", "items": [{"id": "settled-copper", "value_state": "PRESENT", "settled": True, "source_first_known_utc": "2026-10-20T12:00:00Z"}]},
        "hypothesis_families": [{"family_id": "macro-a", "clock": "MACRO_CYCLE_CLOCK", "asset_id": "bitcoin", "horizon": "3_6M", "scenarios": [{"scenario": "BASE", "window_start_utc": "2027-01-21T00:00:00Z", "window_end_utc": "2027-04-21T00:00:00Z", "price_band_low": 70000.0, "price_band_high": 125000.0, "confirmation": ["independent breadth evidence"]}], "invalidation": [{"rule": "settled monthly macro turns down", "settled_only": True}], "falsifier_dates": [{"date_utc": "2027-04-21T00:00:00Z", "test": "direction vs baseline", "derived_from": "PREREGISTERED_BY_OWNER"}], "probability": None, "evidence_quality": "UNKNOWN", "source_available": True}]}


def digest(value):return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()
def seal(v):
    f=dict(v["frozen_issue"]);f.pop("freeze_content_sha256",None)
    v["frozen_issue"]["freeze_content_sha256"]=digest({**v,"frozen_issue":f})
def repin_source(v,src):
    h=digest(v["source_manifest"]);v["frozen_issue"]["source_manifest_sha256"]=h;src["source_manifest_sha256"]=h;seal(v)
def point_fixture(days):
    origin=datetime(2026,10,25,tzinfo=timezone.utc);target=origin+timedelta(days=days)
    iso=lambda t:t.isoformat().replace("+00:00","Z")
    m={"origin_utc":iso(origin),"asset":"BTC","quote":"USDT","venue":"BINANCE_SPOT","instrument":"BTCUSDT","model_sha256":H,
       "origin_reference":{"source_id":"spot-close","settled_at_utc":iso(origin),"price":100},
       "items":[{"source_id":"spot-close","observation_at_utc":iso(origin),"vintage_at_utc":iso(origin+timedelta(seconds=1)),
                 "first_known_at_utc":iso(origin+timedelta(minutes=3)),"settled":True,"payload_sha256":"a"*64}]}
    f={"forecast_id":f"point-{days}","origin_utc":iso(origin),"target_utc":iso(target),"issued_at_utc":iso(origin+timedelta(minutes=35)),
       "cutoff_utc":iso(origin+timedelta(minutes=30)),"horizon_days":days,"asset":"BTC","quote":"USDT","venue":"BINANCE_SPOT","instrument":"BTCUSDT",
       "model_sha256":H,"source_manifest_sha256":digest(m),"revision_of":None}
    v={"contract":"LONG_RANGE_EXACT_POINT_v1_CANDIDATE","authority":"SHADOW_EXACT_POINT_ONLY","status":"POINT_ONLY","frozen_issue":f,"source_manifest":m,"point":{"expected_close":110}}
    seal(v)
    src={"authority":"INDEPENDENT_DETACHED_FIXTURE_ONLY","source_manifest_sha256":digest(m),"model_sha256":H,"verified_by_utc":iso(origin+timedelta(minutes=10)),"max_issue_lag_seconds":3600}
    delivery={"authority":"INDEPENDENT_DETACHED_FIXTURE_ONLY","forecast_sha256":f["freeze_content_sha256"],
              "first_verified_at_utc":iso(origin+timedelta(minutes=36)),"delivery_deadline_utc":iso(origin+timedelta(minutes=45))}
    outcome={"asset":"BTC","quote":"USDT","venue":"BINANCE_SPOT","instrument":"BTCUSDT","horizon_days":days,"forecast_sha256":f["freeze_content_sha256"],
             "settled_target_utc":iso(target),"vintage_at_utc":iso(target+timedelta(seconds=1)),"first_known_at_utc":iso(target+timedelta(minutes=5)),
             "settled":True,"price":105,"raw_payload_sha256":"b"*64}
    return v,src,delivery,outcome
def point_score(v,src,d,o):
    return preview_exact_point_score(v,as_of_utc="2027-06-01T00:00:00Z",independent_source=src,original_delivery=d,outcome=o,independent_outcome_sha=digest(o))


class LongRangeCandidateTests(unittest.TestCase):
    def test_positive(self):
        validate_candidate(fixture())

    def reject(self, patch):
        v = copy.deepcopy(fixture())
        patch(v)
        with self.assertRaises(ValueError):
            validate_candidate(v)

    def test_future_knowledge(self):
        self.reject(lambda v: v["observation"]["items"][0].update(source_first_known_utc="2026-10-22T00:00:00Z"))

    def test_source_first_known_after_observation_asof_but_before_cutoff(self):
        self.reject(lambda v: v["observation"]["items"][0].update(
            source_first_known_utc="2026-10-21T07:40:00Z"))

    def test_future_cutoff(self):
        self.reject(lambda v: v["frozen_issue"].update(cutoff_utc="2026-10-22T00:00:00Z"))

    def test_future_observation_as_of(self):
        self.reject(lambda v: v["observation"].update(as_of_utc="2026-10-21T08:00:01Z"))

    def test_reversed_window(self):
        self.reject(lambda v: v["hypothesis_families"][0]["scenarios"][0].update(window_end_utc="2027-01-20T00:00:00Z"))

    def test_window_before_issue(self):
        self.reject(lambda v: v["hypothesis_families"][0]["scenarios"][0].update(window_start_utc="2026-10-20T00:00:00Z"))

    def test_negative_price(self):
        self.reject(lambda v: v["hypothesis_families"][0]["scenarios"][0].update(price_band_low=-1))

    def test_nonfinite_price(self):
        self.reject(lambda v: v["hypothesis_families"][0]["scenarios"][0].update(price_band_high=float("nan")))

    def test_boolean_price(self):
        self.reject(lambda v: v["hypothesis_families"][0]["scenarios"][0].update(price_band_low=True))

    def test_inverted_price_band(self):
        self.reject(lambda v: v["hypothesis_families"][0]["scenarios"][0].update(price_band_low=150000))

    def test_single_price_edge(self):
        self.reject(lambda v: v["hypothesis_families"][0]["scenarios"][0].update(price_band_high=None))

    def test_self_revision(self):
        self.reject(lambda v: v["frozen_issue"].update(revision_of="candidate-a"))

    def test_unknown_original_revision(self):
        self.reject(lambda v: v["frozen_issue"].update(revision_of="candidate-before"))

    def test_revision_requires_original_earlier(self):
        v = fixture()
        v["frozen_issue"]["revision_of"] = "prior"
        with self.assertRaises(ValueError):
            validate_candidate(v, prior_issues={"prior": {"forecast_id": "prior", "issued_at_utc": "2026-10-22T08:00:00Z", "freeze_content_sha256": H}})

    def test_valid_revision_preserves_original(self):
        v = fixture()
        v["frozen_issue"]["revision_of"] = "prior"
        original = {"forecast_id": "prior", "issued_at_utc": "2026-10-20T08:00:00Z", "freeze_content_sha256": H}
        before = copy.deepcopy(original)
        validate_candidate(v, prior_issues={"prior": original})
        self.assertEqual(before, original)

    def test_revision_cycle(self):
        v = fixture()
        v["frozen_issue"]["revision_of"] = "prior"
        with self.assertRaises(ValueError):
            validate_candidate(v, prior_issues={"prior": {"forecast_id": "prior", "issued_at_utc": "2026-10-20T08:00:00Z", "freeze_content_sha256": H, "revision_of": "candidate-a"}})

    def test_probability_is_not_calibrated(self):
        self.reject(lambda v: v["hypothesis_families"][0].update(probability=0.8))

    def test_missing_invalidation(self):
        self.reject(lambda v: v["hypothesis_families"][0].update(invalidation=[]))

    def test_missing_falsifier(self):
        self.reject(lambda v: v["hypothesis_families"][0].update(falsifier_dates=[]))

    def test_no_observations_cannot_claim_source_available(self):
        self.reject(lambda v: v["observation"].update(items=[]))

    def test_unsettled_source(self):
        self.reject(lambda v: v["observation"]["items"][0].update(settled=False))

    def test_unknown_source_clock(self):
        self.reject(lambda v: v["observation"]["items"][0].update(source_first_known_utc=None))

    def test_matured_actual_not_on_issue(self):
        self.reject(lambda v: v.update(afterwards_actual={"return": 0.12}))

    def test_revision_cost_not_on_issue(self):
        self.reject(lambda v: v["frozen_issue"].update(revision_cost={"days": 1}))

    def test_unavailable_fails_closed(self):
        v = fixture()
        v["status"] = "UNAVAILABLE"
        family = v["hypothesis_families"][0]
        family["source_available"] = False
        family["scenarios"][0]["price_band_low"] = None
        family["scenarios"][0]["price_band_high"] = None
        validate_candidate(v)
        family["scenarios"][0]["price_band_high"] = 100000
        with self.assertRaises(ValueError):
            validate_candidate(v)

    def test_abstain_requires_available_sources(self):
        v = fixture()
        v["status"] = "ABSTAIN"
        v["hypothesis_families"][0]["scenarios"][0]["price_band_low"] = None
        v["hypothesis_families"][0]["scenarios"][0]["price_band_high"] = None
        validate_candidate(v)
        v["hypothesis_families"][0]["source_available"] = False
        with self.assertRaises(ValueError):
            validate_candidate(v)

    def test_duplicate_scenario(self):
        self.reject(lambda v: v["hypothesis_families"][0]["scenarios"].append(copy.deepcopy(v["hypothesis_families"][0]["scenarios"][0])))

    def test_duplicate_observation(self):
        self.reject(lambda v: v["observation"]["items"].append(copy.deepcopy(v["observation"]["items"][0])))

    def test_duplicate_family(self):
        self.reject(lambda v: v["hypothesis_families"].append(copy.deepcopy(v["hypothesis_families"][0])))

    def test_extra_private_data_field(self):
        self.reject(lambda v: v.update(private_wallet={"address": "hidden"}))

    def test_malformed_utc_date(self):
        self.reject(lambda v: v["frozen_issue"].update(issued_at_utc="2026-10-21"))


    def test_exact_point_legacy_scenario_window_remains_taxonomy_only(self):
        v=fixture();f=v["hypothesis_families"][0];f["horizon"]="1_3M"
        f["scenarios"][0].update(window_start_utc="2030-01-21T00:00:00Z",window_end_utc="2031-04-21T00:00:00Z")
        validate_candidate(v) # existing taxonomy contract unchanged
        with self.assertRaises(ValueError):validate_exact_point_candidate(v)

    def test_exact_point_60_90_180_separate_utc_targets(self):
        for d in (60,90,180):
            with self.subTest(days=d):
                v,src,delivery,outcome=point_fixture(d)
                got=validate_exact_point_candidate(v,independent_source=src)
                self.assertEqual(got["horizon_days"],d);self.assertTrue(got["primary"]);self.assertFalse(got["forecast_issued"])
                got=point_score(v,src,delivery,outcome)
                self.assertTrue(got["eligible_for_research_score"]);self.assertFalse(got["eligible_for_canonical_score"]);self.assertIsNone(got["score"])

    def test_exact_point_shift_or_stretch_target_rejected_even_resealed(self):
        for target in ("2030-01-01T00:00:00Z","2027-01-01T00:01:00Z","2027-01-23T00:00:00Z"):
            v,src,_,_=point_fixture(60);v["frozen_issue"]["target_utc"]=target;seal(v)
            with self.assertRaisesRegex(ValueError,"fixed settled UTC"):validate_exact_point_candidate(v,independent_source=src)

    def test_exact_point_unsupported_and_boolean_horizons_refused(self):
        for days in (True,30,56,120,"60"):
            v,src,*_=point_fixture(60);v["frozen_issue"]["horizon_days"]=days;seal(v)
            with self.assertRaisesRegex(ValueError,"horizon identity"):validate_exact_point_candidate(v,independent_source=src)

    def test_exact_point_source_clock_vintage_late_or_unknown_rejected(self):
        for key,bad in (("vintage_at_utc","2099-01-01T00:00:00Z"),("first_known_at_utc",None),("settled",False)):
            v,src,*_=point_fixture(90);v["source_manifest"]["items"][0][key]=bad;repin_source(v,src)
            with self.assertRaises(ValueError):validate_exact_point_candidate(v,independent_source=src)

    def test_exact_point_source_independent_pin_and_verification(self):
        v,src,*_=point_fixture(60)
        with self.assertRaises(ValueError):validate_exact_point_candidate(v)
        src["authority"]="SELF_DECLARED"
        with self.assertRaisesRegex(ValueError,"independent source"):validate_exact_point_candidate(v,independent_source=src)

    def test_exact_point_source_verified_before_first_known_refused(self):
        v,src,*_=point_fixture(60);src["verified_by_utc"]="2026-10-25T00:02:00Z"
        with self.assertRaisesRegex(ValueError,"before first known"):validate_exact_point_candidate(v,independent_source=src)

    def test_exact_point_unknown_source_and_model_no_fake_price(self):
        v,src,*_=point_fixture(180);v["status"]="UNAVAILABLE";v["source_manifest"]=None;v["point"]=None
        v["frozen_issue"].update(source_manifest_sha256=None,model_sha256=None);seal(v)
        got=preview_exact_point_score(v,as_of_utc="2027-06-01T00:00:00Z")
        self.assertEqual(got["status"],"UNAVAILABLE");self.assertFalse(got["eligible_for_research_score"]);self.assertTrue(got["planned_primary_slot_retained"])
        v["point"]={"expected_close":100};seal(v)
        with self.assertRaisesRegex(ValueError,"unavailable"):validate_exact_point_candidate(v)

    def test_exact_point_abstain_has_source_but_no_point_or_score(self):
        v,src,*_=point_fixture(90);v["status"]="ABSTAIN";v["point"]=None;seal(v)
        got=preview_exact_point_score(v,as_of_utc="2027-06-01T00:00:00Z",independent_source=src)
        self.assertEqual(got["status"],"ABSTAIN");self.assertFalse(got["eligible_for_research_score"])
        v["point"]={"expected_close":100};seal(v)
        with self.assertRaisesRegex(ValueError,"abstain"):validate_exact_point_candidate(v,independent_source=src)

    def test_exact_point_digest_immutable_and_duplicate_primary(self):
        v,src,*_=point_fixture(60);prior={v["frozen_issue"]["forecast_id"]:copy.deepcopy(v["frozen_issue"])}
        v["point"]["expected_close"]=111;seal(v)
        with self.assertRaisesRegex(ValueError,"immutable prior ID"):validate_exact_point_candidate(v,independent_source=src,prior_issues=prior)
        v["frozen_issue"]["forecast_id"]="second-primary";seal(v)
        with self.assertRaisesRegex(ValueError,"duplicate primary slot"):validate_exact_point_candidate(v,independent_source=src,prior_issues=prior)

    def test_exact_point_valid_revision_keeps_slot_secondary(self):
        v,src,*_=point_fixture(90);prior={v["frozen_issue"]["forecast_id"]:copy.deepcopy(v["frozen_issue"])}
        v["frozen_issue"].update(forecast_id="revision",revision_of="point-90",issued_at_utc="2026-10-25T00:40:00Z");seal(v)
        checked=validate_exact_point_candidate(v,independent_source=src,prior_issues=prior);self.assertFalse(checked["primary"])
        r=preview_exact_point_score(v,as_of_utc="2027-06-01T00:00:00Z",independent_source=src,prior_issues=prior)
        self.assertEqual(r["status"],"REVISION_SECONDARY_ONLY");self.assertFalse(r["primary_denominator_member"])

    def test_exact_point_revision_cannot_inherit_60d_identity_for_90d(self):
        p,*_=point_fixture(60);v,src,*_=point_fixture(90);prior={"point-60":p["frozen_issue"]}
        v["frozen_issue"]["revision_of"]="point-60";seal(v)
        with self.assertRaisesRegex(ValueError,"revision moved slot"):validate_exact_point_candidate(v,independent_source=src,prior_issues=prior)

    def test_exact_point_maturity_unknown_and_no_nearest_target(self):
        v,src,delivery,outcome=point_fixture(60)
        r=preview_exact_point_score(v,as_of_utc="2026-11-01T00:00:00Z",independent_source=src)
        self.assertEqual(r["status"],"PENDING_TARGET")
        r=preview_exact_point_score(v,as_of_utc="2027-06-01T00:00:00Z",independent_source=src)
        self.assertEqual(r["status"],"TARGET_OR_ORIGINAL_DELIVERY_UNKNOWN")
        target=datetime.fromisoformat(outcome["settled_target_utc"].replace("Z","+00:00"))
        outcome["settled_target_utc"]=(target+timedelta(hours=1)).isoformat().replace("+00:00","Z")
        with self.assertRaisesRegex(ValueError,"exact target settlement"):point_score(v,src,delivery,outcome)

    def test_exact_point_wrong_outcome_horizon_or_venue_refused(self):
        for key,bad in (("horizon_days",90),("venue","OTHER"),("quote","USD")):
            v,src,d,o=point_fixture(60);o[key]=bad
            with self.assertRaisesRegex(ValueError,"outcome identity"):point_score(v,src,d,o)

    def test_exact_point_no_future_known_or_unsettled_outcome(self):
        for key,bad in (("first_known_at_utc","2099-01-01T00:00:00Z"),("settled",False)):
            v,src,d,o=point_fixture(60);o[key]=bad
            with self.assertRaisesRegex(ValueError,"settlement/vintage"):point_score(v,src,d,o)

    def test_exact_point_original_delivery_after_target_refused(self):
        v,src,d,o=point_fixture(60);d["first_verified_at_utc"]="2099-01-01T00:00:00Z"
        with self.assertRaisesRegex(ValueError,"original delivery"):point_score(v,src,d,o)

    def test_exact_point_zero_hash_and_nonfinite_price_refused(self):
        v,src,*_=point_fixture(60);v["source_manifest"]["items"][0]["payload_sha256"]="0"*64;repin_source(v,src)
        with self.assertRaisesRegex(ValueError,"all-zero"):validate_exact_point_candidate(v,independent_source=src)
        v,src,*_=point_fixture(60);v["point"]["expected_close"]=True;seal(v)
        with self.assertRaisesRegex(ValueError,"positive finite"):validate_exact_point_candidate(v,independent_source=src)

    def test_exact_point_prior_numeric_alias_cannot_inherit_slot(self):
        v,src,*_=point_fixture(60);p=copy.deepcopy(v["frozen_issue"]);p["horizon_days"]=60.0
        v["frozen_issue"].update(forecast_id="revision",revision_of="point-60",issued_at_utc="2026-10-25T00:40:00Z");seal(v)
        with self.assertRaisesRegex(ValueError,"prior slot types"):
            validate_exact_point_candidate(v,independent_source=src,prior_issues={"point-60":p})

    def test_exact_point_malformed_nested_candidate_refuses(self):
        v,src,*_=point_fixture(60);v["frozen_issue"]["asset"]=[];seal(v)
        with self.assertRaisesRegex(ValueError,"malformed candidate"):validate_exact_point_candidate(v,independent_source=src)


    def test_exact_point_policy_rejects_late_delivery_relabel(self):
        v,s,d,o=point_fixture(180); p=fixture_policy(v)
        end=datetime.fromisoformat(v["frozen_issue"]["target_utc"].replace("Z","+00:00"))
        late=(end-timedelta(seconds=1)).isoformat().replace("+00:00","Z")
        d.update(first_verified_at_utc=late,delivery_deadline_utc=late)
        with self.assertRaisesRegex(ValueError,"original delivery"):
            preview_exact_point_score(v,as_of_utc="2027-06-01T00:00:00Z",independent_source=s,
                independent_policy=p,original_delivery=d,outcome=o,independent_outcome_sha=digest(o))

    def test_exact_point_duplicate_primary_alias_normalized(self):
        v,s,*_=point_fixture(60); old=copy.deepcopy(v["frozen_issue"]);old["origin_utc"]="2026-10-25T00:00:00.000000Z";old["forecast_id"]="other"
        v["frozen_issue"]["forecast_id"]="new";seal(v)
        prior={"other":old};p=fixture_policy(v,prior)
        with self.assertRaisesRegex(ValueError,"duplicate primary slot"):
            validate_exact_point_candidate(v,independent_source=s,prior_issues=prior,independent_policy=p)

    def test_exact_point_revision_requires_unique_root(self):
        v,s,*_=point_fixture(90);old=copy.deepcopy(v["frozen_issue"]);other={**old,"forecast_id":"other"}
        prior={old["forecast_id"]:old,"other":other};v["frozen_issue"].update(forecast_id="revision",revision_of=old["forecast_id"],issued_at_utc="2026-10-25T00:40:00Z");seal(v)
        with self.assertRaisesRegex(ValueError,"prior root|ambiguous prior"):
            validate_exact_point_candidate(v,independent_source=s,prior_issues=prior)

    def test_exact_point_caller_lag_cannot_move_primary_to_target(self):
        v,s,*_=point_fixture(60);p=fixture_policy(v);target=datetime.fromisoformat(v["frozen_issue"]["target_utc"].replace("Z","+00:00"))
        v["frozen_issue"]["issued_at_utc"]=(target-timedelta(minutes=1)).isoformat().replace("+00:00","Z");seal(v)
        p["current_freeze_sha256"]=v["frozen_issue"]["freeze_content_sha256"];s["max_issue_lag_seconds"]=60*86400
        with self.assertRaisesRegex(ValueError,"primary issue violates"):
            validate_exact_point_candidate(v,independent_source=s,independent_policy=p)
        p["max_original_lag_seconds"]=60*86400;p["delivery_deadline_utc"]=v["frozen_issue"]["issued_at_utc"]
        with self.assertRaisesRegex(ValueError,"predeclared original policy"):
            validate_exact_point_candidate(v,independent_source=s,independent_policy=p)

    def test_exact_point_missing_policy_and_incomplete_census(self):
        v,s,*_=point_fixture(60)
        with self.assertRaises(ValueError):point_module.validate_exact_point_candidate(v,independent_source=s)
        old={**v["frozen_issue"],"forecast_id":"other","horizon_days":90,"target_utc":"2027-01-23T00:00:00Z"}
        p=fixture_policy(v,{"other":old});p["primary_forecast_id"]=v["frozen_issue"]["forecast_id"]
        with self.assertRaisesRegex(ValueError,"incomplete or mismatched"):
            validate_exact_point_candidate(v,independent_source=s,prior_issues={},independent_policy=p)

    def test_exact_point_policy_model_registration_and_revision_binding(self):
        for key,bad in (("primary_model_sha256","b"*64),("registered_at_utc","2026-10-25T00:00:00Z"),("current_revision_of","unknown")):
            v,s,*_=point_fixture(60);p=fixture_policy(v);p[key]=bad
            with self.assertRaises(ValueError):validate_exact_point_candidate(v,independent_source=s,independent_policy=p)

    def test_exact_point_adaptive_issue_after_primary_deadline_remains_secondary(self):
        v,s,*_=point_fixture(90);old=copy.deepcopy(v["frozen_issue"]);prior={old["forecast_id"]:old}
        v["frozen_issue"].update(forecast_id="revision",revision_of=old["forecast_id"],issued_at_utc="2026-10-26T00:40:00Z");seal(v)
        s["max_issue_lag_seconds"]=86400+3600
        r=preview_exact_point_score(v,as_of_utc="2027-06-01T00:00:00Z",independent_source=s,prior_issues=prior)
        self.assertEqual(r["status"],"REVISION_SECONDARY_ONLY");self.assertFalse(r["primary_denominator_member"]);self.assertFalse(r["planned_primary_slot_retained"]);self.assertIsNone(r["score"])

if __name__ == "__main__":
    unittest.main()

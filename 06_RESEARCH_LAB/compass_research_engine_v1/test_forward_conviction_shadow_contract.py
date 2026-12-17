import copy
import unittest
from forward_conviction_shadow_contract import CONTRACT, LEGACY, extension_schema, project, sha


def source():
    d = dict(contract="SHADOW_COMPASS_V2_INPUT_v1", issued_at_utc="2026-12-06T16:30:09Z",
             source_bindings={"auto_market_state":{"packet_sha256":"a"*64,"packet_generated_at_utc":"2026-12-06T16:18:59Z"},
                              "cycle_navigator":{"status":"PASS","decision_projection_source":"MACHINE_PACKAGE","machine_package_sha256":"b"*64}},
             market={"spot_hourly":{"BTC":1},"current_breadth":{"n":1},"settled_etf":{"BTC":1},
                     "rich_breadth_aggregate":{"n":2},"macro":{"x":1},"derivatives_hourly":{"x":1}},
             data_health={"decision_context_status":"PASS","source_health":{k:{"status":"PASS"} for k in
                           ("hourly_market","breadth","settled_etf","macro_risk","derivatives")}})
    return seal(d)


def seal(d):
    d.pop("input_sha256", None)
    d["input_sha256"] = sha(d)
    return d


def output(bull=23):
    return {"contract":CONTRACT,"horizons":{"12h":{"direction":"UP"},"72h":{"direction":"DOWN"},"168h":{"direction":"UP"}},
            "cross_horizon_summary":"test","global_missing_evidence":[],
            "forward_conviction":{"72h":{"state":"DIRECTIONAL","bull":bull,"confidence":"MEDIUM","families":["PRICE","PARTICIPATION","LIQUIDITY"],"countercase":"rebound","falsifier":"higher closes"},
                                  "168h":{"state":"DIRECTIONAL","bull":64,"confidence":"LOW","families":["PRICE"],"countercase":"liquidity","falsifier":"failed recovery"}}}


def run(d, o):
    return project(d, d["input_sha256"], o)


class ShadowContractTest(unittest.TestCase):
    def test_exact_windows_and_no_authority(self):
        for b in (20, 40, 49):
            o = output(b); d = source(); result = run(d,o)
            self.assertEqual(result["rows"]["72h"]["bear"],100-b)
            self.assertEqual(result["rows"]["72h"]["end_utc"],"2026-12-09T16:30:09Z")
            self.assertEqual(result["rows"]["168h"]["end_utc"],"2026-12-13T16:30:09Z")
            self.assertEqual(result["rows"]["168h"]["bull"],64)
            self.assertIn("14_20d",result["unsupported_windows"])
            self.assertIsNone(result["probability"])
            self.assertFalse(result["production_authority"])
            self.assertFalse(result["scientific_admission"])
            self.assertFalse(result["independent_votes"])
        o=output();o["forward_conviction"]["168h"].update(bull=99,confidence="HIGH",families=["PRICE","PARTICIPATION","LIQUIDITY","POSITIONING","REGIME"])
        self.assertEqual(run(source(),o)["rows"]["168h"]["bear"],1)
        o["forward_conviction"]["72h"].update(bull=1,confidence="HIGH",families=["PRICE","PARTICIPATION","LIQUIDITY","POSITIONING","REGIME"])
        self.assertEqual(run(source(),o)["rows"]["72h"]["bear"],99)
        o["forward_conviction"]["72h"]["families"].pop()
        with self.assertRaises(ValueError):run(source(),o)

    def test_abstain_and_balanced(self):
        o=output();row=o["forward_conviction"]["72h"]
        row.update(state="NO_EDGE",bull=None)
        self.assertIsNone(run(source(),o)["rows"]["72h"]["bear"])
        row.update(bull=50)
        with self.assertRaises(ValueError):run(source(),o)
        row.update(state="BALANCED",bull=50)
        with self.assertRaises(ValueError):run(source(),o)
        o["horizons"]["72h"]["direction"]="MIXED"
        self.assertEqual(run(source(),o)["rows"]["72h"]["bull"],50)

    def test_input_hash_and_resealed_clocks(self):
        d=source();d["market"]["spot_hourly"]["BTC"]=2
        with self.assertRaises(ValueError):run(d,output())
        d=source();d["source_bindings"]["auto_market_state"]["packet_generated_at_utc"]="2026-12-06T16:30:10Z"
        with self.assertRaises(ValueError):run(seal(d),output())
        d=source();d["source_bindings"]["cycle_navigator"]["status"]="FAIL"
        with self.assertRaises(ValueError):run(seal(d),output())

    def test_source_family_and_confidence(self):
        for family in (["PRICE","PRICE"],["CN"],[],["PRICE","current_breadth"]):
            o=output();o["forward_conviction"]["72h"]["families"]=family
            with self.assertRaises(ValueError):run(source(),o)
        d=source();d["market"].pop("derivatives_hourly");o=output();o["forward_conviction"]["72h"]["families"]=["POSITIONING"]
        with self.assertRaises(ValueError):run(seal(d),o)
        d=source();d["data_health"]["source_health"]["breadth"]["status"]="DEGRADED"
        with self.assertRaises(ValueError):run(seal(d),output())
        d=source();d["data_health"]["decision_context_status"]="DEGRADED"
        o=output();o["forward_conviction"]["72h"]["confidence"]="HIGH"
        with self.assertRaises(ValueError):run(seal(d),o)
        o=output();o["forward_conviction"]["168h"]["confidence"]="HIGH"
        with self.assertRaises(ValueError):run(source(),o)

    def test_model_shape_and_semantics(self):
        for bad in (True,0,100,50,80,2.5,1):
            with self.assertRaises(ValueError):run(source(),output(bad))
        for key,value in (("countercase"," "),("falsifier",None),("state","UNKNOWN"),("confidence","CERTAIN"),("p_up",.9)):
            o=output();o["forward_conviction"]["72h"][key]=value
            with self.assertRaises(ValueError):run(source(),o)
        o=output();o["forward_conviction"]["14_20d"]=copy.deepcopy(o["forward_conviction"]["72h"])
        with self.assertRaises(ValueError):run(source(),o)
        o=output();o["probability"]=.9
        with self.assertRaises(ValueError):run(source(),o)
        o=output();o["contract"]=LEGACY
        with self.assertRaises(ValueError):run(source(),o)

    def test_schema_version_isolated(self):
        old={"required":["contract","horizons"],"properties":{"contract":{"const":LEGACY},
              "horizons":{"properties":{h:{"type":"object"} for h in ("12h","72h","168h")}}}}
        original=copy.deepcopy(old);new=extension_schema(old)
        self.assertEqual(old,original)
        self.assertEqual(new["properties"]["contract"]["const"],CONTRACT)
        self.assertEqual(set(new["properties"]["forward_conviction"]["properties"]),{"72h","168h"})
        self.assertEqual(new["properties"]["horizons"],old["properties"]["horizons"])
        with self.assertRaises(ValueError):extension_schema(new)

if __name__ == "__main__":
    unittest.main()

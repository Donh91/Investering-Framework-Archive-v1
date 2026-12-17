import copy
import hashlib
import json
import unittest
from pathlib import Path
from datetime import timedelta

from forward_conviction_source_preflight import report, memory_target, read_pinned
from forward_conviction_preflight import utc

CUT = "2026-12-06T19:00:00Z"
ISSUE = "2026-12-06T18:15:00Z"
REF = "2026-12-06T18:00:00Z"


def pin(doc):
    raw = json.dumps(doc, sort_keys=True, separators=(",", ":")).encode()
    return raw, hashlib.sha256(raw).hexdigest()


def sources():
    nav_auth = dict(classification="OFFICIAL_NAVIGATION_OUTPUT", portfolio_execution=False,
                    source_override=False, market_threshold_change=False, model_weight_change=False)
    w = dict(contract="CYCLE_NAVIGATOR_MACHINE_PACKAGE_v1", issue_number=37,
             authority="USER_FACING_DERIVED_FROM_FINAL_MASTER_MONDAY", generated_unix=1796029787,
             decision_projection=dict(contract="CYCLE_NAVIGATOR_DECISION_PROJECTION_v1",
                                      next_1_3d={"direction":"DOWN"}, next_5_7d={"direction":"MIXED"}))
    weekly_sha = pin(w)[1]
    cb = dict(status="PASS", decision_projection_source="MACHINE_PACKAGE", issue_number=37)
    o = dict(contract="OFFICIAL_DAILY_COMPASS_v1", issued_at_utc=ISSUE, data_status="OK", authority=nav_auth,
             horizons={"NEXT_1_3D":{"expected_direction":"DOWN"}, "NEXT_5_7D":{"expected_direction":"MIXED"},
                       "NEXT_2_3W":{"expected_direction":"NO_EDGE"}},
             source_bindings={"auto_market_state":{"packet_sha256":"a"*64,"packet_generated_at_utc":REF},
                              "cycle_navigator":{**cb,"machine_package":{"content_sha256":weekly_sha}}})
    s = dict(contract="SHADOW_COMPASS_V2_FORECAST_v1", issued_at_utc=ISSUE,
             authority=dict(classification="SHADOW_PROSPECTIVE_FORECAST_ONLY", official_compass_override=False,
                            portfolio_execution=False, automatic_promotion=False),
             model_output={"horizons":{h:{"direction":"NO_EDGE","confidence":"LOW"} for h in ("72h","168h")}},
             source_bindings={"auto_market_state":{"packet_sha256":"b"*64,"packet_generated_at_utc":REF},
                              "cycle_navigator":{**cb,"machine_package_sha256":weekly_sha}})
    g = dict(contract="STRATEGIC_COMPASS_ANCHOR_v1", issued_at_utc=ISSUE, authority=copy.deepcopy(nav_auth),
             source_binding_status="VERIFIED", strategic_21_30d={"direction":"NO_EDGE"}, cycle_4_8w={"direction":"UNAVAILABLE"},
             source_bindings={"cycle_navigator":{"issue_number":37,"sha256":weekly_sha,"expected_package_sha256":weekly_sha}})
    return dict(official=o, shadow=s, weekly=w, strategic=g)


def pinned(docs):
    return {k:pin(v) for k,v in docs.items()}


def memory():
    issue = utc(ISSUE)
    first = issue.replace(hour=0,minute=0,second=0)+timedelta(days=1)
    days = [{"end_utc":(first+timedelta(days=i)).strftime("%Y-%m-%dT%H:%M:%SZ"),
             "h":round((first+timedelta(days=i)-issue).total_seconds()/3600,4),
             "challenger_b_p_up":.4} for i in range(8)]
    return dict(contract="KOMPAS_LIVE_WEEK_MEMORY_v1", path_contract="KOMPAS_LIVE_PATH_v1", path_sha256="e"*64,
                issued_at_utc=ISSUE, issue_hour_utc=REF,
                inputs_as_of={"hourly_as_of_utc":REF,"kompas_view_state":{"status":"VERIFIED","valid_until_utc":CUT}},
                kompas_views={"1_3d":{"bull":3,"bear":7},"5_7d":{"bull":5,"bear":5}},
                authority=dict(research_only=True, official_forecast=False, compass_probability_claim=False,
                               scored=False,trading=False,promotion=False),
                assets={"BTC":{"quote":"USDT","p0":100,"days":days}})


class SourcePreflightTest(unittest.TestCase):
    def test_real_schema_shapes_no_numeric_promotion(self):
        result=report(pinned(sources()),CUT)
        self.assertEqual(len(result["rows"]),5)
        self.assertTrue(result["lineage"]["weekly_byte_binding_verified"])
        self.assertTrue(result["lineage"]["shared_auto_source_family"])
        self.assertFalse(result["lineage"]["same_auto_packet"])
        self.assertFalse(result["lineage"]["independent_votes"])
        self.assertFalse(result["first_known_authenticated"])
        self.assertFalse(result["scientific_admission"])
        self.assertIsNone(result["probability"])
        for row in result["rows"].values():
            self.assertEqual(row["status"],"UNAVAILABLE")
            self.assertIsNone(row["bull"])
        self.assertEqual(result["rows"]["14_20d"]["reason"],"NO_EXACT_HORIZON_14_20D")
        self.assertEqual(result["rows"]["1_3d"]["context"][1]["direction"],"NO_EDGE")

    def test_resealed_wrong_week_and_shared_hash(self):
        for change in (lambda d:d["weekly"].update(issue_number=38),
                       lambda d:d["weekly"]["decision_projection"]["next_1_3d"].update(direction="UP"),
                       lambda d:d["shadow"]["source_bindings"]["cycle_navigator"].update(machine_package_sha256="c"*64),
                       lambda d:d["strategic"]["source_bindings"]["cycle_navigator"].update(sha256="c"*64)):
            d=sources();change(d)
            with self.assertRaises(ValueError):report(pinned(d),CUT)

    def test_clock_authority_and_missing(self):
        for change in (lambda d:d["shadow"].update(issued_at_utc="2026-12-06T19:00:01Z"),
                       lambda d:d["official"]["source_bindings"]["auto_market_state"].update(packet_generated_at_utc=CUT),
                       lambda d:d["shadow"]["authority"].update(portfolio_execution=0),
                       lambda d:d["official"]["authority"].update(source_override=True),
                       lambda d:d["strategic"].update(source_binding_status="UNAVAILABLE"),
                       lambda d:d.pop("strategic")):
            d=sources();change(d)
            with self.assertRaises(ValueError):report(pinned(d),CUT)

    def test_bytes_duplicate_and_nonfinite(self):
        raw,sha=pin(sources()["official"])
        with self.assertRaises(ValueError):read_pinned(raw+b" ",sha,"official")
        for raw in (b'{"contract":"OFFICIAL_DAILY_COMPASS_v1","x":1,"x":2}',
                    b'{"contract":"OFFICIAL_DAILY_COMPASS_v1","x":NaN}',
                    b'{"contract":"OFFICIAL_DAILY_COMPASS_v1","x":1e309}'):
            with self.assertRaises(ValueError):read_pinned(raw,hashlib.sha256(raw).hexdigest(),"official")

    def test_exact_b1_endpoint_and_no_view(self):
        m=memory()
        result=memory_target(*pin(m),"BTC","2026-12-10T00:00:00Z")
        self.assertEqual(result["original_b1_p_up"],.4)
        self.assertIsNone(result["p_up"])
        self.assertFalse(result["independent_challenger"])
        self.assertEqual(memory_target(*pin(m),"BTC","2026-12-09T18:15:00Z")["reason"],"NO_EXACT_ENDPOINT")
        self.assertEqual(memory_target(*pin(m),"ETH","2026-12-10T00:00:00Z")["reason"],"MISSING_ASSET")
        m["inputs_as_of"]["kompas_view_state"]={"status":"NONE","valid_until_utc":None}
        self.assertEqual(memory_target(*pin(m),"BTC","2026-12-10T00:00:00Z")["reason"],"NO_CURRENT_OFFICIAL_VIEW")
        m=memory();m["kompas_views"].pop("5_7d")
        self.assertEqual(memory_target(*pin(m),"BTC","2026-12-10T00:00:00Z")["reason"],"INCOMPLETE_OFFICIAL_VIEW")

    def test_bad_grid_and_memory_authority(self):
        for change in (lambda m:m["assets"]["BTC"]["days"].pop(2),
                       lambda m:m["assets"]["BTC"]["days"][0].update(h=1),
                       lambda m:m["assets"]["BTC"]["days"][0].update(challenger_b_p_up=True),
                       lambda m:m["authority"].update(scored=0),
                       lambda m:m["assets"]["BTC"].update(quote="USD"),
                       lambda m:m["kompas_views"]["1_3d"].update(bull=30,bear=70)):
            m=memory();change(m)
            with self.assertRaises(ValueError):memory_target(*pin(m),"BTC","2026-12-07T00:00:00Z")


class OriginalPublicSourceTest(unittest.TestCase):
    """Immutable public W49 source regression; never reads an outcome.

    This is not a substitute for provider first-known/consumer delivery proof.
    Detached standalone environments explicitly skip rather than claim this ran.
    """
    def test_pinned_original_issuances(self):
        root = Path(__file__).resolve().parents[2]
        if not (root / "00_ARCHIVE_CONTROL").is_dir():
            self.skipTest("repository source files unavailable in detached run")
        paths = {
            "official": ("04_MARKET_LEARNING/handlekompas/official/daily/2026/12/06/CMP-20261206-96bdb2c3dfec.json", "cc158dcba92af381d53944abae0d4c6b8669567dd50bb69773f08010006f317a"),
            "shadow": ("04_MARKET_LEARNING/handlekompas/shadow_v2/forecasts/2026/12/06/SCV2-20261206-163009-eb3afd2abf32.json", "5d3914936cb8b270f271c7febbd4fb1a04dd971663d8e1af0b90d3ec6fd13b2c"),
            "weekly": ("05_CYCLE_NAVIGATOR/weekly/2026/W49/CYCLE_NAVIGATOR_MACHINE_PACKAGE.json", "73ca38df0eec628027e64dceedccf4037f6ba5cc7c823bc6281b9306393e9db6"),
            "strategic": ("04_MARKET_LEARNING/handlekompas/strategic/anchors/2026/11/30/SC-20261130-8a42f751f7ba.json", "11f6e77ab9eeea9b19736680dffca0d517adb3a6f3195bd342d982438412cbc4"),
        }
        result = report({k: ((root / path).read_bytes(), sha) for k,(path,sha) in paths.items()}, CUT)
        self.assertTrue(result["lineage"]["weekly_byte_binding_verified"])
        self.assertFalse(result["lineage"]["independent_votes"])
        self.assertEqual([x["direction"] for x in result["rows"]["1_3d"]["context"]], ["DOWN", "NO_EDGE", "DOWN"])
        self.assertEqual([x["direction"] for x in result["rows"]["5_7d"]["context"]], ["MIXED", "NO_EDGE", "MIXED"])
        self.assertTrue(all(x["bull"] is None for x in result["rows"].values()))
        ledger = (root / "05_CYCLE_NAVIGATOR/kompas_live_week_memory/2026/W49.jsonl").read_bytes()
        lines = ledger.splitlines(keepends=True)
        self.assertGreaterEqual(len(lines), 130)
        self.assertEqual(hashlib.sha256(b"".join(lines[:130])).hexdigest(),
                         "7f287d385b0aec5b4f44ed236b0763964512a5e391b944b933ffc170640f0475")
        raw = lines[129].rstrip(b"\n")
        sha = hashlib.sha256(raw).hexdigest()
        for asset in ("BTC", "ETH"):
            self.assertEqual(memory_target(raw, sha, asset, "2026-12-09T18:15:37Z")["reason"], "NO_EXACT_ENDPOINT")
            self.assertEqual(memory_target(raw, sha, asset, "2026-12-13T18:15:37Z")["reason"], "NO_EXACT_ENDPOINT")
            for end in ("2026-12-10T00:00:00Z", "2026-12-14T00:00:00Z"):
                observed = memory_target(raw, sha, asset, end)
                self.assertEqual(observed["status"], "ORIGINAL_ENDPOINT_INSPECTED")
                self.assertIsNone(observed["p_up"])
                self.assertFalse(observed["scientific_admission"])

if __name__ == "__main__":
    unittest.main()

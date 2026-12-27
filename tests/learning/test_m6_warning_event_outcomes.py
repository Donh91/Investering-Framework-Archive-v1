from __future__ import annotations
import csv,importlib.util,json,tempfile,unittest
from pathlib import Path
from unittest import mock
ROOT=Path(__file__).resolve().parents[2]
SPEC=importlib.util.spec_from_file_location("m6",ROOT/"scripts/learning/m6_warning_event_outcomes.py")
M=importlib.util.module_from_spec(SPEC);SPEC.loader.exec_module(M)

class M6WarningEventTests(unittest.TestCase):
    def freeze(self,root,state,btc=85000.0,eth=2700.0,issued="2026-10-06T16:14:15Z"):
        p=root/"04_MARKET_LEARNING/handlekompas/official/daily/2026/10/06"/f"CMP-{state}.json";p.parent.mkdir(parents=True,exist_ok=True)
        p.write_text(json.dumps({"contract":"OFFICIAL_DAILY_COMPASS_v1","data_status":"OK","compass_id":f"CMP-{state}","issued_at_utc":issued,
          "market_reference":{"btc_usdt":btc,"eth_usdt":eth,"observation_open_utc":"2026-10-06T15:00:00Z"},
          "protection_tracker":{"contract":"COMPASS_PROTECTION_TRACKER_v1","data_quality":"OK","pullback_risk_state":state}}))

    def write_hourly(self,root,rows):
        p=root/"03_DAILY_CAPTURE_LOGS/hourly/2026/10/2026-10-06.csv";p.parent.mkdir(parents=True,exist_ok=True)
        fields=["timestamp_utc","source_window_end_utc","btc_close","btc_high","btc_low","eth_close","eth_high","eth_low","spot_status"]
        with p.open("w",newline="") as fh:
            w=csv.DictWriter(fh,fieldnames=fields);w.writeheader()
            for row in rows:w.writerow(row)

    def test_main_writes_compact_full_event_index(self):
        # Format-only recovery: preserve the entire generated report and its order.
        report={"contract":M.INDEX_CONTRACT,"integrity_revision":M.INTEGRITY_REVISION,
          "event_count":2,"provisional_independent_family_count":1,"warning_is_sell":False,
          "events":[
            {"event_id":"M6E-1","source_hash":"a"*64,"independent_family_weight":1.0,
             "outcome_tape_bindings":[{"path":"hourly/a.csv","sha256":"b"*64}],
             "horizons":{"24h":{"maturity_state":"MATURED","BTC":{"mae_pct":-2.5,"first_reclaim":None}}}},
            {"event_id":"M6E-2","independent_family_weight":0.0,
             "horizons":{"24h":{"maturity_state":"UNKNOWN_INCOMPLETE_TAPE"},"30d":{"maturity_state":"PENDING"}}}
          ]}
        before=json.loads(json.dumps(report))
        with mock.patch.object(M,"build",return_value=report), mock.patch("sys.argv",[
            "m6","--output","LATEST.json","--now-utc","2026-10-08T00:00:00Z"]), \
             mock.patch.object(Path,"mkdir"), mock.patch.object(Path,"write_text") as write, \
             mock.patch("builtins.print"):
            M.main()
        write.assert_called_once()
        data=write.call_args.args[0]
        self.assertEqual(json.loads(data),before)
        self.assertEqual(report,before)
        self.assertEqual(data,json.dumps(before,sort_keys=True,separators=(",",":"))+"\n")
        self.assertLess(len(data),len(json.dumps(before,indent=2,sort_keys=True)+"\n"))

    def test_building_is_watch_only_not_event(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);self.freeze(root,"BUILDING")
            r=M.build(root,M.parse("2026-10-08T00:00:00Z"))
            self.assertEqual(r["event_count"],0);self.assertFalse(r["warning_is_sell"])

    def test_primary_warning_is_captured_before_maturity(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);self.freeze(root,"ELEVATED")
            r=M.build(root,M.parse("2026-10-06T18:00:00Z"))
            self.assertEqual(r["event_count"],1);e=r["events"][0]
            self.assertEqual(e["warning_state"],"ELEVATED");self.assertEqual(e["horizons"]["24h"]["maturity_state"],"PENDING")
            self.assertEqual(e["independent_family_weight"],1.0);self.assertFalse(e["authority"]["sell"])
            self.assertFalse(r["economic_action_scoring_ready"])

    def test_future_unclocked_partial_reference_and_nonpositive_price_rejected(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t)
            self.freeze(root,"HIGH",issued="2026-10-06T09:00:00Z")
            self.assertEqual(M.build(root,M.parse("2026-10-07T00:00:00Z"))["event_count"],0)
            p=root/"04_MARKET_LEARNING/handlekompas/official/daily/2026/10/06/CMP-HIGH.json"
            valid=json.loads(p.read_text())
            valid["market_reference"]["observation_open_utc"]="2026-10-06T08:00:00Z"
            for bad in (None,"2026-10-06T08:30:00Z","2026-10-06T09:00:00Z"):
                case=json.loads(json.dumps(valid))
                if bad is None:
                    case["market_reference"].pop("observation_open_utc")
                else:
                    case["market_reference"]["observation_open_utc"]=bad
                p.write_text(json.dumps(case))
                self.assertEqual(M.build(root,M.parse("2026-10-07T00:00:00Z"))["event_count"],0)
            for bad_price in (0.0,-100.0):
                case=json.loads(json.dumps(valid))
                case["market_reference"]["btc_usdt"]=bad_price
                p.write_text(json.dumps(case))
                self.assertEqual(M.build(root,M.parse("2026-10-07T00:00:00Z"))["event_count"],0)
            p.write_text(json.dumps(valid))
            report=M.build(root,M.parse("2026-10-07T00:00:00Z"))
            self.assertEqual(report["event_count"],1)
            e=report["events"][0]
            self.assertEqual(e["knowledge_timestamp"],"2026-10-06T09:00:00Z")
            self.assertFalse(e["provider_first_known_verified"])
            self.assertIn("NOT_PROVIDER_FIRST_KNOWN",e["knowledge_clock_semantics"])

    def test_future_issued_freeze_cannot_be_present_warning(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t)
            self.freeze(root,"HIGH",issued="2026-10-06T16:14:15Z")
            self.assertEqual(M.build(root,M.parse("2026-10-06T15:30:00Z"))["event_count"],0)

    def test_numeric_string_reference_price_is_rejected(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);self.freeze(root,"ELEVATED",btc="85000.0")
            self.assertEqual(M.build(root,M.parse("2026-10-08T00:00:00Z"))["event_count"],0)

    def test_repeated_warning_does_not_inflate_independent_n(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);self.freeze(root,"ELEVATED")
            p=root/"04_MARKET_LEARNING/handlekompas/official/daily/2026/10/07/CMP-HIGH.json";p.parent.mkdir(parents=True,exist_ok=True)
            p.write_text(json.dumps({"contract":"OFFICIAL_DAILY_COMPASS_v1","data_status":"OK","compass_id":"CMP-HIGH","issued_at_utc":"2026-10-07T16:14:15Z",
              "market_reference":{"btc_usdt":84000.0,"eth_usdt":2600.0,"observation_open_utc":"2026-10-07T15:00:00Z"},
              "protection_tracker":{"contract":"COMPASS_PROTECTION_TRACKER_v1","data_quality":"OK","pullback_risk_state":"HIGH"}}))
            r=M.build(root,M.parse("2026-10-08T00:00:00Z"))
            self.assertEqual(r["event_count"],2);self.assertEqual(r["provisional_independent_family_count"],1)
            self.assertEqual([x["independent_family_weight"] for x in r["events"]],[1.0,0.0])
            self.assertTrue(all(x["episode_family_status"]=="PROVISIONAL_OPEN_UNTIL_TROUGH_OBSERVED" for x in r["events"]))

    def test_intrabar_extrema_before_warning_must_not_count(self):
        start=M.parse("2026-10-06T16:14:15Z")
        segment=[
            {"close":M.parse("2026-10-06T17:00:00Z"),"btc":100.0,"btc_high":999.0,"btc_low":1.0},
            {"close":M.parse("2026-10-06T18:00:00Z"),"btc":102.0,"btc_high":110.0,"btc_low":95.0}
        ]
        v=M.asset_view(segment,100.0,"BTC",start)
        self.assertEqual(v["state"],"MATURED")
        self.assertEqual(v["excluded_straddling_bar_extrema"],1)
        self.assertAlmostEqual(v["reference_anchor"]["mae_pct"],-5.0)
        self.assertAlmostEqual(v["reference_anchor"]["mfe_pct"],10.0)
        self.assertFalse(v["adverse_barriers"]["-10.0"]["touched"])

    def test_shadow_reclaim_requires_later_completed_close_after_minimum(self):
        start=M.parse("2026-10-06T16:14:15Z")
        segment=[
            {"close":M.parse("2026-10-06T17:00:00Z"),"btc":100.0,"btc_high":999.0,"btc_low":1.0},
            {"close":M.parse("2026-10-06T18:00:00Z"),"btc":92.0,"btc_high":102.0,"btc_low":80.0},
            {"close":M.parse("2026-10-06T19:00:00Z"),"btc":99.0,"btc_high":103.0,"btc_low":90.0},
            {"close":M.parse("2026-10-06T20:00:00Z"),"btc":105.0,"btc_high":106.0,"btc_low":98.0}
        ]
        result=M.asset_view(segment,100.0,"BTC",start)
        recovery=result["recovery_after_mae"]
        self.assertEqual(recovery["status"],"OBSERVED_FIRST_LATER_CLOSE_RECLAIM")
        self.assertFalse(recovery["right_censored"])
        self.assertEqual(recovery["observed_trough_at_utc"],"2026-10-06T18:00:00Z")
        self.assertEqual(recovery["first_close_reclaim_at_utc"],"2026-10-06T20:00:00Z")
        self.assertAlmostEqual(recovery["time_from_mae_to_reclaim_hours"],2.0)
        self.assertFalse(recovery["durable_recovery_proven"])
        self.assertFalse(recovery["economic_action_authority"])

    def test_intrabar_same_candle_rebound_does_not_fake_recovery(self):
        start=M.parse("2026-10-06T16:14:15Z")
        segment=[
            {"close":M.parse("2026-10-06T17:00:00Z"),"btc":100.0,"btc_high":999.0,"btc_low":1.0},
            {"close":M.parse("2026-10-06T18:00:00Z"),"btc":105.0,"btc_high":110.0,"btc_low":80.0}
        ]
        result=M.asset_view(segment,100.0,"BTC",start)["recovery_after_mae"]
        self.assertEqual(result["status"],"RIGHT_CENSORED_NO_LATER_CLOSE_RECLAIM")
        self.assertIsNone(result["first_close_reclaim_at_utc"])
        self.assertTrue(result["right_censored"])
        self.assertIsNone(result["time_from_mae_to_reclaim_hours"])

    def test_no_observed_drawdown_is_not_fictitious_recovery(self):
        start=M.parse("2026-10-06T16:14:15Z")
        segment=[
            {"close":M.parse("2026-10-06T17:00:00Z"),"btc":105.0,"btc_high":999.0,"btc_low":1.0},
            {"close":M.parse("2026-10-06T18:00:00Z"),"btc":110.0,"btc_high":115.0,"btc_low":101.0}
        ]
        recovery=M.asset_view(segment,100.0,"BTC",start)["recovery_after_mae"]
        self.assertEqual(recovery["status"],"NO_OBSERVED_ADVERSE_MOVE")
        self.assertFalse(recovery["right_censored"])
        self.assertIsNone(recovery["time_to_first_close_reclaim_hours"])

    def test_missing_full_post_warning_bar_ohlc_fails_closed(self):
        start=M.parse("2026-10-06T16:14:15Z")
        segment=[
            {"close":M.parse("2026-10-06T17:00:00Z"),"btc":100.0,"btc_high":110.0,"btc_low":90.0},
            {"close":M.parse("2026-10-06T18:00:00Z"),"btc":102.0,"btc_high":None,"btc_low":95.0}
        ]
        v=M.asset_view(segment,100.0,"BTC",start)
        self.assertEqual(v["state"],"UNKNOWN_INCOMPLETE_ASSET_PATH")
        self.assertEqual(v["reason"],"MISSING_FULL_BAR_OHLC")

    def test_spot_fail_rows_cannot_mature_horizon(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);self.freeze(root,"ELEVATED",issued="2026-10-06T16:00:00Z")
            rows=[]
            for h in range(16,24):
                rows.append({"timestamp_utc":f"2026-10-06T{h:02d}:00:00Z","source_window_end_utc":f"2026-10-06T{h:02d}:59:59Z",
                    "btc_close":85000,"btc_high":85100,"btc_low":84900,"eth_close":2700,"eth_high":2710,"eth_low":2690,"spot_status":"FAIL"})
            self.write_hourly(root,rows)
            r=M.build(root,M.parse("2026-10-07T18:00:00Z"))
            self.assertEqual(r["events"][0]["horizons"]["24h"]["maturity_state"],"UNKNOWN_INCOMPLETE_TAPE")

    def test_family_first_warning_is_earliest_knowledge_time_not_filename(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t)
            self.freeze(root,"HIGH",issued="2026-10-06T09:00:00Z")
            # The default 15:00 observation is FUTURE information at 09:00.
            p=root/"04_MARKET_LEARNING/handlekompas/official/daily/2026/10/06/CMP-HIGH.json"
            payload=json.loads(p.read_text())
            payload["market_reference"]["observation_open_utc"]="2026-10-06T08:00:00Z"
            p.write_text(json.dumps(payload))
            self.freeze(root,"ELEVATED",issued="2026-10-06T17:00:00Z")
            report=M.build(root,M.parse("2026-10-07T00:00:00Z"))
            self.assertEqual(report["event_count"],2)
            events=report["events"]
            self.assertEqual([e["compass_id"] for e in events],["CMP-HIGH","CMP-ELEVATED"])
            self.assertEqual([e["independent_family_weight"] for e in events],[1.0,0.0])
            self.assertEqual(events[0]["episode_family_id"],events[1]["episode_family_id"])
            self.assertTrue(events[0]["episode_family_id"].startswith("M6F-20261006T"))

    def test_first_barrier_touch_uses_chronological_low_before_later_close(self):
        start=M.parse("2026-10-06T16:14:15Z")
        segment=[
            {"close":M.parse("2026-10-06T17:00:00Z"),"btc":100.0,"btc_high":101.0,"btc_low":99.0},
            {"close":M.parse("2026-10-06T18:00:00Z"),"btc":99.0,"btc_high":102.0,"btc_low":85.0},
            {"close":M.parse("2026-10-06T19:00:00Z"),"btc":97.0,"btc_high":100.0,"btc_low":96.0},
            {"close":M.parse("2026-10-06T20:00:00Z"),"btc":88.0,"btc_high":98.0,"btc_low":87.0}
        ]
        v=M.asset_view(segment,100.0,"BTC",start)
        self.assertEqual(v["state"],"MATURED")
        self.assertEqual(v["adverse_barriers"]["-10.0"]["first_touch_timestamp"],"2026-10-06T18:00:00Z")
        self.assertEqual(v["adverse_barriers"]["-15.0"]["first_touch_timestamp"],"2026-10-06T18:00:00Z")
        self.assertFalse(v["adverse_barriers"]["-20.0"]["touched"])

class M6SourceDataStatusTests(unittest.TestCase):
    """2026-11-19 (K02): a DEGRADED Official daily is not an OK warning even when its protection tracker says OK.
    Live example: 04_MARKET_LEARNING/handlekompas/official/daily/2026/11/19/* had data_status DEGRADED and
    mapping_integrity FAIL_PASS_LANE_MISSING_VALUE with protection data_quality OK."""

    def test_degraded_daily_is_excluded_and_ok_daily_records_its_status(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            helper = M6WarningEventTests()
            helper.freeze(root, "HIGH")
            rows = M.eligible_freezes(root, M.parse("2026-10-30T00:00:00Z"))
            self.assertEqual(len(rows), 1)
            p = rows[0]["path"]
            doc = json.loads(p.read_text())
            doc["data_status"] = "DEGRADED"
            p.write_text(json.dumps(doc))
            self.assertEqual(M.eligible_freezes(root, M.parse("2026-10-30T00:00:00Z")), [])
            doc.pop("data_status")
            p.write_text(json.dumps(doc))
            self.assertEqual(M.eligible_freezes(root, M.parse("2026-10-30T00:00:00Z")), [])   # missing status is not OK
        self.assertEqual(M.INTEGRITY_REVISION, "v1.3_SOURCE_DATA_STATUS_OK_ONLY")

if __name__=="__main__":unittest.main()

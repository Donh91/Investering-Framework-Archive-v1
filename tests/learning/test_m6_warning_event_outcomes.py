from __future__ import annotations
import csv,importlib.util,json,tempfile,unittest
from datetime import timedelta
from pathlib import Path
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

    def test_inclusive_barriers_against_exact_cent_grid(self):
        at=M.parse("2026-10-06T18:00:00Z")
        for start_cents in (100,10000,10000000,1234500,22500,99900,4403800):
            for asset,levels in M.BARRIERS.items():
                for level in levels:
                    boundary=start_cents*(100+int(level))//100
                    for delta in (-1,0,1):
                        low_cents=boundary+delta
                        with self.subTest(asset=asset,level=level,price=start_cents,delta=delta):
                            expected=low_cents*100<=start_cents*(100+int(level))
                            result=M.barrier_view(start_cents/100,[(at,low_cents/100)],[level])[str(level)]
                            self.assertIs(result["touched"],expected)
                            self.assertEqual(result["first_touch_timestamp"],M.z(at) if expected else None)

    def test_boundary_low_is_first_touch_in_asset_view(self):
        start=M.parse("2026-10-06T16:14:15Z")
        at=M.parse("2026-10-06T18:00:00Z")
        seg=[
            {"close":at-timedelta(hours=1),"btc":100,"btc_high":105,"btc_low":80},
            {"close":at,"btc":99,"btc_high":100,"btc_low":90},
            {"close":at+timedelta(hours=1),"btc":98,"btc_high":100,"btc_low":89.99},
        ]
        result=M.asset_view(seg,100,"BTC",start)
        self.assertEqual(result["adverse_barriers"]["-10.0"]["first_touch_timestamp"],M.z(at))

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
        self.assertEqual(M.INTEGRITY_REVISION, "v1.5_EXACT_INCLUSIVE_BARRIERS")

    def test_grid_revision_is_published_without_changing_event_identity(self):
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            M6WarningEventTests().freeze(root, "ELEVATED")
            now = M.parse("2026-10-06T18:00:00Z")
            with patch.object(M, "INTEGRITY_REVISION", "v1.3_SOURCE_DATA_STATUS_OK_ONLY"):
                old_label = M.build(root, now)
            current = M.build(root, now)
            self.assertEqual(current["integrity_revision"], "v1.5_EXACT_INCLUSIVE_BARRIERS")
            self.assertEqual(current["events"][0]["integrity_revision"], current["integrity_revision"])
            self.assertEqual(old_label["events"][0]["event_id"], current["events"][0]["event_id"])
            self.assertNotEqual(old_label["integrity_revision"], current["integrity_revision"])

class M6GridTests(unittest.TestCase):
    start=M.parse('2026-12-16T12:00:00Z')
    end=start+timedelta(hours=24)
    def grid(self,start=None,end=None):
        start=start or self.start;end=end or self.end
        first=start.replace(minute=0,second=0,microsecond=0)+timedelta(hours=1)
        return [{'close':first+timedelta(hours=i)} for i in range(int((end-first).total_seconds()//3600)+1)]
    def test_exact_grid_aligned(self):self.assertTrue(M.complete_tape(self.grid(),self.start,self.end)[0])
    def test_exact_grid_unaligned(self):
        s=self.start+timedelta(minutes=14);e=s+timedelta(hours=24)
        self.assertTrue(M.complete_tape(self.grid(s,e),s,e)[0])
    def test_missing_first(self):self.assertFalse(M.complete_tape(self.grid()[1:],self.start,self.end)[0])
    def test_missing_last(self):self.assertFalse(M.complete_tape(self.grid()[:-1],self.start,self.end)[0])
    def test_missing_interior(self):self.assertFalse(M.complete_tape(self.grid()[:10]+self.grid()[11:],self.start,self.end)[0])
    def test_preissue_close(self):self.assertFalse(M.complete_tape([{'close':self.start}]+self.grid(),self.start,self.end)[0])
    def test_off_grid(self):self.assertFalse(M.complete_tape([{'close':x['close']-timedelta(minutes=1)} for x in self.grid()],self.start,self.end)[0])
    def test_duplicate_grid(self):self.assertFalse(M.complete_tape(self.grid()[:1]+self.grid(),self.start,self.end)[0])
    def read(self,rows=None,raw=None):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);p=root/M.HOURLY/'2026/12/2026-12-16.csv';p.parent.mkdir(parents=True)
            if raw is not None:p.write_text(raw)
            else:
                with p.open('w',newline='') as f:
                    w=csv.writer(f);w.writerow(['timestamp_utc','spot_status','btc_close','eth_close']);w.writerows(rows)
            return M.load_tape(root,self.start,self.end)[0]
    def row(self,stamp='2026-12-16T12:00:00Z',status='PASS',price='100'):return [stamp,status,price,'50']
    def test_healthy_source(self):self.assertEqual(len(self.read([self.row()])),1)
    def test_duplicate_source(self):
        for rows in ([self.row(),self.row(price='70')],[self.row(price='70'),self.row()],[self.row(),self.row(status='FAIL')],[self.row(),self.row()]):
            with self.subTest(rows=rows):self.assertEqual(self.read(rows),[])
    def test_source_preissue_close(self):self.assertEqual(self.read([self.row(stamp='2026-12-16T11:00:00Z')]),[])
    def test_source_offgrid(self):self.assertEqual(self.read([self.row(stamp='2026-12-16T12:01:00Z')]),[])
    def test_bad_csv(self):
        raw='timestamp_utc,spot_status,btc_close,eth_close\n2026-12-16T12:00:00Z,PASS,100,50\n"unclosed'
        self.assertEqual(self.read(raw=raw),[])
    def test_duplicate_header(self):
        self.assertEqual(self.read(raw='timestamp_utc,spot_status,btc_close,eth_close,spot_status\n2026-12-16T12:00:00Z,FAIL,100,50,PASS\n'),[])

class M6PositivePriceTests(unittest.TestCase):
 def case(self,p):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d); h=M6WarningEventTests(); h.freeze(root,'HIGH',btc=100.,eth=50.)
   o=M.parse('2026-10-06T16:00:00Z')
   for i in range(24):
    b=o+timedelta(hours=i); c=b+timedelta(hours=1)
    fp=root/M.HOURLY/f'{b:%Y/%m}/{b:%Y-%m-%d}.csv'
    fp.parent.mkdir(parents=True,exist_ok=True)
    if not fp.exists():fp.write_text('timestamp_utc,source_window_end_utc,btc_close,btc_high,btc_low,eth_close,eth_high,eth_low,spot_status\n')
    with fp.open('a') as out:out.write(f'{M.z(b)},{M.z(c)},{p if i==0 else 100},101,98,50,51,49,PASS\n')
   return M.build(root,M.parse('2026-10-07T17:00:00Z'))['events'][0]['horizons']['24h']
 def test_zero_close_not_barrier(self):
  h=self.case(0)
  self.assertEqual(h['maturity_state'],'UNKNOWN_INCOMPLETE_ASSET_PATH')
 def test_negative_close_unknown(self):
  self.assertEqual(self.case(-1)['maturity_state'],'UNKNOWN_INCOMPLETE_ASSET_PATH')
 def test_valid_close_matures(self):
  h=self.case(100); self.assertEqual(h['maturity_state'],'MATURED');self.assertFalse(h['BTC']['adverse_barriers']['-10.0']['touched'])


class M6ShadowPublicationTests(unittest.TestCase):
    cutoff="2026-10-06T16:14:15Z"
    now=M.parse("2026-10-09T00:00:00Z")

    def setUp(self):
        import hashlib,subprocess
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()
        self.vintage=self.root/M.LEGACY_INDEX
        self.vintage.parent.mkdir(parents=True)
        self.vintage.write_bytes(b'{"synthetic_legacy":true}\n')
        self.original=self.vintage.read_bytes()
        def git(*args):
            return subprocess.check_output(["git","-C",str(self.root),*args],stderr=subprocess.DEVNULL).decode().strip()
        git("init","-q")
        git("add",M.LEGACY_INDEX.as_posix())
        git("-c","user.name=M6 Test","-c","user.email=m6@example.invalid","-c","commit.gpgsign=false","commit","-qm","fixture")
        self.contract={"contract":"M6_SHADOW_CUTOVER_v2","registered_at_utc":"2026-10-05T00:00:00Z","cutoff_utc":self.cutoff,
                       "legacy_commit":git("rev-parse","HEAD"),"legacy_blob":git("rev-parse",f"HEAD:{M.LEGACY_INDEX.as_posix()}"),
                       "legacy_sha256":hashlib.sha256(self.original).hexdigest()}
        self.manifest=self.root/"manifest.json"
        self.output=self.root/M.SHADOW_OUTPUT
        self.git=git
        tape=self.root/M.HOURLY/"2026/10/2026-10-06.csv";tape.parent.mkdir(parents=True)
        tape.write_text("timestamp_utc,spot_status,btc_close,eth_close\n2026-10-06T16:00:00Z,PASS,100,100\n")
        for key,clock in (("old","2026-10-06T16:14:14.999999Z"),("cut",self.cutoff),("new","2026-10-06T16:14:16Z")):
            x=self.root/M.FREEZES/f"CMP-{key}.json";x.parent.mkdir(parents=True,exist_ok=True)
            x.write_text(json.dumps({"contract":M.FREEZE_CONTRACT,"data_status":"OK","compass_id":f"CMP-{key}",
                "issued_at_utc":clock,"market_reference":{"btc_usdt":100.0,"eth_usdt":100.0,"observation_open_utc":"2026-10-06T15:00:00Z"},
                "protection_tracker":{"contract":M.PROTECTION_CONTRACT,"data_quality":"OK","pullback_risk_state":"HIGH"}}))
            if key=="old":
                self.commit_sources()
                self.contract.update(family_commit=git("rev-parse","HEAD"),
                    family_tree=git("rev-parse",f"HEAD:{M.FREEZES.as_posix()}"))
        self.advance_sources()
    def commit_sources(self):
        self.git("add","-A")
        self.git("-c","user.name=M6 Test","-c","user.email=m6@example.invalid","-c","commit.gpgsign=false","commit","-qm","source fixture")

    def advance_sources(self):
        self.commit_sources()
        self.contract.update(source_commit=self.git("rev-parse","HEAD"),
            source_freeze_tree=self.git("rev-parse",f"HEAD:{M.FREEZES.as_posix()}"),
            source_hourly_tree=self.git("rev-parse",f"HEAD:{M.HOURLY.as_posix()}"))

    def test_committed_delete_of_legacy_warning_cannot_reset_independence(self):
        (self.root/M.FREEZES/"CMP-old.json").unlink()
        self.advance_sources()
        working=M.build(self.root,self.now,knowledge_from=M.parse(self.cutoff))
        self.assertEqual(working["events"][0]["independent_family_weight"],1)
        pinned=M.publish_shadow(self.root,self.now,self.manifest,self.digest(),self.output)
        self.assertEqual([x["independent_family_weight"] for x in pinned["events"]],[0.0,0.0])

    def test_dirty_worktree_does_not_change_pinned_snapshot(self):
        (self.root/M.FREEZES/"CMP-cut.json").write_text("invalid working copy")
        pinned=M.publish_shadow(self.root,self.now,self.manifest,self.digest(),self.output)
        self.assertEqual([e["compass_id"] for e in pinned["events"]],["CMP-cut","CMP-new"])


    def test_late_backdated_warning_cannot_reanchor_family(self):
        old=self.root/M.FREEZES/"CMP-old.json"
        doc=json.loads(old.read_text());doc.update(compass_id="CMP-late",issued_at_utc="2026-10-06T16:01:00Z")
        (old.parent/"CMP-late.json").write_text(json.dumps(doc))
        self.advance_sources()
        pinned=M.publish_shadow(self.root,self.now,self.manifest,self.digest(),self.output)
        self.assertIn("161414Z",pinned["events"][0]["episode_family_id"])

    def test_nonregular_source_rejected_and_no_output(self):
        path=self.root/M.FREEZES/"CMP-old.json"
        (path.parent/"CMP-link.json").symlink_to(path.name)
        self.advance_sources()
        with self.assertRaisesRegex(ValueError,"SHADOW_SOURCE_PATH_INVALID"):
            M.publish_shadow(self.root,self.now,self.manifest,self.digest(),self.output)
        self.assertFalse(self.output.exists())

    def test_wrong_tree_rejected_before_publication(self):
        self.contract["source_hourly_tree"]="a"*40
        with self.assertRaisesRegex(ValueError,"SHADOW_SOURCE_TREE_MISMATCH"):
            M.publish_shadow(self.root,self.now,self.manifest,self.digest(),self.output)
        self.assertFalse(self.output.exists())

    def test_cross_vintage_alias_rejected(self):
        path=self.root/M.FREEZES/"CMP-old.json"
        doc=json.loads(path.read_text());doc["issued_at_utc"]=self.cutoff;path.write_text(json.dumps(doc))
        self.advance_sources()
        with self.assertRaisesRegex(ValueError,"SHADOW_FREEZE_ID_COLLISION"):
            M.publish_shadow(self.root,self.now,self.manifest,self.digest(),self.output)
        self.assertFalse(self.output.exists())

    def digest(self):
        import hashlib
        self.manifest.write_text(json.dumps(self.contract))
        return hashlib.sha256(self.manifest.read_bytes()).hexdigest()

    def test_default_cli_preserves_legacy_recomputation_contract(self):
        import subprocess,sys
        out=self.root/"legacy-default.json"
        subprocess.run([sys.executable,str(ROOT/"scripts/learning/m6_warning_event_outcomes.py"),
            "--repo-root",str(self.root),"--output",str(out),"--now-utc",M.z(self.now)],check=True,capture_output=True)
        doc=json.loads(out.read_text())
        self.assertEqual(doc,M.build(self.root,self.now,legacy=True))
        self.assertEqual(doc["integrity_revision"],"v1.3_SOURCE_DATA_STATUS_OK_ONLY")
        self.assertEqual(doc["event_count"],3)

    def test_half_open_cutoff_preserves_episode_identity_and_reads_no_old_tape(self):
        from unittest.mock import patch
        actual=M.load_tape
        times=[]
        def tape(root,start,end):
            times.append(start)
            return actual(root,start,end)
        with patch.object(M,"load_tape",side_effect=tape):
            report=M.publish_shadow(self.root,self.now,self.manifest,self.digest(),self.output)
        self.assertEqual(times,[M.parse(self.cutoff),M.parse("2026-10-06T16:14:16Z")])
        self.assertEqual([x["compass_id"] for x in report["events"]],["CMP-cut","CMP-new"])
        self.assertEqual([x["independent_family_weight"] for x in report["events"]],[0.0,0.0])
        self.assertEqual(report["provisional_independent_family_count"],0)
        self.assertEqual(self.vintage.read_bytes(),self.original)
        manifest=json.loads(self.output.read_text())
        self.assertFalse(manifest["release_authority"])
        self.assertEqual(manifest["binding"]["legacy_blob"],self.contract["legacy_blob"])

    def test_manifest_digest_pin_and_future_cutoff_fail_closed(self):
        for key,value in (("legacy_blob","a"*40),("legacy_sha256","b"*64),("legacy_commit","c"*40),("cutoff_utc","2099-01-01T00:00:00Z")):
            old=self.contract[key];self.contract[key]=value
            with self.subTest(key=key),self.assertRaises(ValueError):
                M.publish_shadow(self.root,self.now,self.manifest,self.digest(),self.output)
            self.contract[key]=old
        self.digest()
        with self.assertRaisesRegex(ValueError,"SHADOW_MANIFEST_DIGEST_MISMATCH"):
            M.publish_shadow(self.root,self.now,self.manifest,"0"*64,self.output)
        self.assertFalse(self.output.exists())

    def test_reject_canonical_overwrite_and_shadow_symlink(self):
        digest=self.digest()
        with self.assertRaises(ValueError):
            M.publish_shadow(self.root,self.now,self.manifest,digest,self.vintage)
        self.output.parent.mkdir()
        self.output.symlink_to(self.vintage)
        with self.assertRaises(ValueError):
            M.publish_shadow(self.root,self.now,self.manifest,digest,self.output)
        self.output.unlink()
        M.publish_shadow(self.root,self.now,self.manifest,digest,self.output)
        with self.assertRaises(ValueError):
            M.publish_shadow(self.root,self.now,self.manifest,digest,self.output)
        self.assertEqual(self.vintage.read_bytes(),self.original)

    def test_binding_reads_committed_vintage_not_mutable_worktree(self):
        digest=self.digest()
        self.vintage.write_bytes(b"later legacy publication")
        report=M.publish_shadow(self.root,self.now,self.manifest,digest,self.output)
        self.assertEqual(report["integrity_revision"],M.INTEGRITY_REVISION)
        self.assertEqual(self.vintage.read_bytes(),b"later legacy publication")

if __name__=="__main__":unittest.main()

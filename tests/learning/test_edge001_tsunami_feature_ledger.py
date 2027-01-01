import csv,json,os,subprocess,tempfile,unittest
from unittest.mock import patch
from scripts.learning import edge001_tsunami_feature_ledger as ledger
from datetime import datetime,timezone
from pathlib import Path
from scripts.learning.edge001_tsunami_feature_ledger import breadth_context,build,hourly_row

class Edge001FeatureLedgerTests(unittest.TestCase):
    def test_empty_repo_is_safe(self):
        with tempfile.TemporaryDirectory() as d:
            j=build(Path(d))
            self.assertEqual(j["row_count"],0)
            self.assertFalse(j["outcome_joined"])
            self.assertFalse(j["scoring_ready"])
            self.assertFalse(j["warning_is_sell"])
            self.assertEqual(j["live_exit_rule"],"NONE")

    def _freeze(self,root,state="ELEVATED",btc=1.0,eth=1.0):
        p=root/"04_MARKET_LEARNING/handlekompas/official/daily/2026/10/07";p.mkdir(parents=True,exist_ok=True)
        f={"contract":"OFFICIAL_DAILY_COMPASS_v1","compass_id":"x","issued_at_utc":"2026-10-07T08:17:00Z",
           "market_reference":{"observation_open_utc":"2026-10-07T07:00:00Z","btc_usdt":btc,"eth_usdt":eth},
           "protection_tracker":{"contract":"COMPASS_PROTECTION_TRACKER_v1","data_quality":"OK","pullback_risk_state":state}}
        (p/"CMP-x.json").write_text(json.dumps(f))

    def test_building_is_not_primary_event(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);self._freeze(root,"BUILDING")
            self.assertEqual(build(root)["row_count"],0)

    def test_numeric_strings_do_not_create_cohort_mismatch(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);self._freeze(root,"ELEVATED","1.0",1.0)
            self.assertEqual(build(root)["row_count"],0)

    def test_primary_without_hourly_history_fails_closed(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);self._freeze(root)
            j=build(root)
            self.assertEqual(j["row_count"],1)
            row=j["rows"][0]
            self.assertEqual(row["features"]["state"],"UNKNOWN_NO_LEGAL_HOURLY_ROW")
            self.assertFalse(row["scoring_eligible"])
            self.assertFalse(row["outcome_joined"])

    def test_breadth_context_skips_other_valid_json_artifact_shapes(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            base=root/"03_DAILY_CAPTURE_LOGS/breadth_rich/2026/10/07"
            base.mkdir(parents=True,exist_ok=True)
            (base/"raw_source_payload.json").write_text(json.dumps([{"symbol":"BTC"}]))
            (base/"other_artifact.json").write_text(json.dumps({"observation":["not","a","mapping"],"retrieved_at_utc":"2026-10-07T07:00:00Z"}))
            valid={
                "observation":{"cutoff_utc":"2026-10-07T07:00:00Z"},
                "retrieved_at_utc":"2026-10-07T07:00:00Z",
                "evidence_semantics":{"canonical_compatible":False,"evidence_role":"PROXY_ONLY","registered_threshold_compatibility":"UNCONFIRMED"},
                "aggregate":{"advancers":26,"decliners":72}
            }
            (base/"valid_owner.json").write_text(json.dumps(valid))
            row=breadth_context(root,datetime(2026,10,7,8,0,tzinfo=timezone.utc))
            self.assertIn(row["status"],{"CONTEXT_ONLY_PIT_UNVERIFIED","CONTEXT_ONLY_PIT_VERIFIED"})
            self.assertEqual(row["path"],"03_DAILY_CAPTURE_LOGS/breadth_rich/2026/10/07/valid_owner.json")
            self.assertEqual(row["aggregate"],{"advancers":26,"decliners":72})

    def test_breadth_context_with_only_non_owner_shapes_is_unavailable(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            base=root/"03_DAILY_CAPTURE_LOGS/breadth_rich"
            base.mkdir(parents=True,exist_ok=True)
            (base/"raw_source_payload.json").write_text(json.dumps([1,2,3]))
            (base/"wrong_observation.json").write_text(json.dumps({"observation":[],"retrieved_at_utc":"2026-10-07T07:00:00Z"}))
            row=breadth_context(root,datetime(2026,10,7,8,0,tzinfo=timezone.utc))
            self.assertEqual(row["status"],"UNAVAILABLE")
            self.assertFalse(row["scoring_eligible"])


    def _hourly_fixture(self,root,rows):
        p=root/"03_DAILY_CAPTURE_LOGS/hourly/2026/10/2026-10-07.csv"
        p.parent.mkdir(parents=True,exist_ok=True)
        with p.open("w",newline="") as fh:
            w=csv.DictWriter(fh,fieldnames=["timestamp_utc","source_window_end_utc","spot_status","btc_close"])
            w.writeheader()
            w.writerows(rows)

    def test_missing_malformed_premature_or_future_source_clock_fails_closed(self):
        # A one-hour candle close is not a replacement for missing
        # independently supplied source-window availability.
        cutoff=datetime(2026,10,7,8,17,tzinfo=timezone.utc)
        for source_end in (None,"","invalid-time","2026-10-07T07:30:00Z","2026-10-07T09:00:00Z"):
            with self.subTest(source_end=source_end),tempfile.TemporaryDirectory() as d:
                root=Path(d)
                self._hourly_fixture(root,[{
                    "timestamp_utc":"2026-10-07T07:00:00Z",
                    "source_window_end_utc":source_end,
                    "spot_status":"PASS","btc_close":"100.0"
                }])
                row,path,meta=hourly_row(root,cutoff)
                self.assertIsNone(row)
                self.assertIsNone(path)
                self.assertEqual(meta["status"],"UNKNOWN_NO_LEGAL_HOURLY_ROW")

    def test_valid_source_clock_retained_and_exposes_exact_legal_availability(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            self._hourly_fixture(root,[{
                "timestamp_utc":"2026-10-07T06:00:00Z",
                "source_window_end_utc":"2026-10-07T07:05:00Z",
                "spot_status":"PASS","btc_close":"100.0"
            }])
            row,path,meta=hourly_row(root,datetime(2026,10,7,8,17,tzinfo=timezone.utc))
            self.assertIsNotNone(row)
            self.assertIsNotNone(path)
            self.assertEqual(meta["status"],"OBSERVED")
            self.assertEqual(meta["candle_close_utc"],"2026-10-07T07:00:00Z")
            self.assertEqual(meta["legal_availability_utc"],"2026-10-07T07:05:00Z")
            # No Git provenance in the temporary repo: never declare PIT PASS.
            self.assertFalse(meta["point_in_time_feature_capture_eligible"])

    def test_invalid_latest_row_cannot_displace_older_legally_available_row(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            self._hourly_fixture(root,[
                {"timestamp_utc":"2026-10-07T06:00:00Z",
                 "source_window_end_utc":"2026-10-07T07:00:00Z",
                 "spot_status":"PASS","btc_close":"100.0"},
                {"timestamp_utc":"2026-10-07T07:00:00Z",
                 "source_window_end_utc":"",
                 "spot_status":"PASS","btc_close":"110.0"}
            ])
            row,_,meta=hourly_row(root,datetime(2026,10,7,8,17,tzinfo=timezone.utc))
            self.assertEqual(row["timestamp_utc"],"2026-10-07T06:00:00Z")
            self.assertEqual(meta["legal_availability_utc"],"2026-10-07T07:00:00Z")

    def _breadth(self,root,name,clock="2026-10-07T07:00:00Z",**kw):
        base=root/ledger.BREADTH;base.mkdir(parents=True,exist_ok=True)
        p=base/name
        j={"observation":{"cutoff_utc":clock},"aggregate":{"fixture":name},**kw}
        p.write_text(json.dumps(j));return p

    def test_breadth_tied_clocks_keep_first_enumerated_and_degraded_context(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            self._breadth(root,"z.json",evidence_semantics={"canonical_compatible":False})
            self._breadth(root,"a.json",evidence_semantics={"canonical_compatible":True})
            self._breadth(root,"LATEST.json")
            first=next(p for p in (root/ledger.BREADTH).rglob("*.json") if p.name!="LATEST.json")
            cutoff=datetime(2026,10,7,8,0,tzinfo=timezone.utc)
            result=breadth_context(root,cutoff)
            self.assertEqual(result["path"],first.relative_to(root).as_posix())
            self.assertEqual(result["canonical_compatible"],first.name=="a.json")
            self.assertFalse(result["scoring_eligible"])

    def test_breadth_max_clock_and_missing_malformed_metadata_preserve_original(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            self._breadth(root,"valid.json",clock="bad",retrieved_at_utc="2026-10-07T07:30:00Z",lifecycle=[])
            self._breadth(root,"future.json",lifecycle={"retrieval_complete_time":"2026-10-07T09:00:00Z"})
            self._breadth(root,"bad.json",clock=None,retrieved_at_utc="invalid")
            self._breadth(root,"parse-error.json").write_text("{")
            result=breadth_context(root,datetime(2026,10,7,8,0,tzinfo=timezone.utc))
            self.assertTrue(result["path"].endswith("valid.json"))
            self.assertEqual(result["legal_availability_utc"],"2026-10-07T07:30:00Z")
            self.assertFalse(result["canonical_compatible"])

    def test_breadth_standalone_reads_new_files_between_calls(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);cutoff=datetime(2026,10,7,8,0,tzinfo=timezone.utc)
            self._breadth(root,"old.json")
            self.assertTrue(breadth_context(root,cutoff)["path"].endswith("old.json"))
            self._breadth(root,"new.json",clock="2026-10-07T07:30:00Z")
            self.assertTrue(breadth_context(root,cutoff)["path"].endswith("new.json"))

    def test_build_reads_breadth_json_once_and_preserves_history_check(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);self._freeze(root)
            f=next((root/ledger.FREEZES).rglob("CMP-*.json"));(f.parent/"CMP-y.json").write_bytes(f.read_bytes())
            breadth=self._breadth(root,"one.json");actual=Path.read_text;reads=[]
            def count(p,*args,**kw):
                if p==breadth:reads.append(p)
                return actual(p,*args,**kw)
            receipt={"status":"FOUND","commit":"fixture","commit_time_utc":"2026-10-07T07:01:00Z"}
            with patch.object(Path,"read_text",count),patch.object(ledger,"first_commit_exact_file",return_value=receipt) as history:
                rows=build(root)["rows"]
            self.assertEqual(len(rows),2);self.assertEqual(len(reads),1)
            self.assertEqual(history.call_count,2)
            self.assertEqual(rows[0]["breadth_context"],rows[1]["breadth_context"])
            self.assertEqual(rows[0]["breadth_context"]["first_exact_main_commit"],receipt)

    def test_build_rejects_new_or_changed_breadth_file_mid_run(self):
        for mutation in ("add","change","delete"):
            with self.subTest(mutation=mutation),tempfile.TemporaryDirectory() as d:
                root=Path(d);self._freeze(root);p=self._breadth(root,"one.json")
                def mutate(root,k,**kw):
                    if mutation=="add":self._breadth(root,"later.json")
                    elif mutation=="change":p.write_text(p.read_text()+" ")
                    else:p.unlink()
                    return None,None,{"status":"UNKNOWN_NO_LEGAL_HOURLY_ROW"}
                with patch.object(ledger,"hourly_row",side_effect=mutate):
                    with self.assertRaises((RuntimeError,FileNotFoundError)):build(root)

    def test_build_rejects_unavailable_breadth_stamp_even_when_file_readable(self):
        for failure_edges in ((1,),(2,),(1,2)):
            with self.subTest(failure_edges=failure_edges),tempfile.TemporaryDirectory() as d:
                root=Path(d);self._freeze(root);p=self._breadth(root,"readable.json")
                original_stat=Path.stat;calls=[]
                def unavailable(path,*args,**kw):
                    if path==p:
                        calls.append(path)
                        if len(calls) in failure_edges:raise OSError("fixture stat unavailable")
                    return original_stat(path,*args,**kw)
                with patch.object(Path,"stat",unavailable):
                    self.assertIn("observation",json.loads(p.read_text()))
                    with self.assertRaisesRegex(RuntimeError,"could not establish file identity"):
                        build(root)
                self.assertEqual(len(calls),min(failure_edges))

    def test_breadth_read_error_cannot_publish_an_incomplete_index(self):
        for older in (False, True):
            with self.subTest(older=older), tempfile.TemporaryDirectory() as d:
                root = Path(d)
                self._freeze(root)
                first = next((root / ledger.FREEZES).rglob("CMP-*.json"))
                second = json.loads(first.read_text())
                second.update(compass_id="y", issued_at_utc="2026-10-07T08:19:00Z")
                first.with_name("CMP-y.json").write_text(json.dumps(second))
                out = root / "ledger.json"
                if older:
                    self._breadth(root, "older.json")
                    out.write_bytes(b"previous publication")
                newer = self._breadth(root, "newer.json", clock="2026-10-07T08:18:00Z")
                original = Path.read_text
                attempts = []

                def fail_once(path, *args, **kwargs):
                    if path == newer:
                        attempts.append(path)
                        if len(attempts) == 1:
                            raise OSError("fixture read failed")
                    return original(path, *args, **kwargs)

                argv = ["ledger", "--repo-root", str(root), "--output", str(out)]
                with patch("sys.argv", argv), patch.object(Path, "read_text", fail_once):
                    with self.assertRaisesRegex(RuntimeError, "could not read breadth source"):
                        ledger.main()
                self.assertEqual(attempts, [newer])
                if older:
                    self.assertEqual(out.read_bytes(), b"previous publication")
                else:
                    self.assertFalse(out.exists())
                rows = {r["compass_id"]: r["breadth_context"] for r in build(root)["rows"]}
                self.assertEqual(rows["x"].get("path"), (ledger.BREADTH / "older.json").as_posix() if older else None)
                self.assertEqual(rows["y"]["path"], newer.relative_to(root).as_posix())

    def test_build_does_not_reuse_prior_snapshot(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);self._freeze(root);self._breadth(root,"old.json")
            self.assertTrue(build(root)["rows"][0]["breadth_context"]["path"].endswith("old.json"))
            self._breadth(root,"new.json",clock="2026-10-07T07:30:00Z")
            self.assertTrue(build(root)["rows"][0]["breadth_context"]["path"].endswith("new.json"))

    def _git_repo(self,root):
        """A real repository: the row the ledger needs first appears in the second commit."""
        def git(*a,at="2026-10-07T07:01:00Z"):
            env={"PATH":os.environ["PATH"],"HOME":str(root),"GIT_COMMITTER_DATE":at,"GIT_AUTHOR_DATE":at}
            for w in ("AUTHOR","COMMITTER"):env[f"GIT_{w}_NAME"]="fixture";env[f"GIT_{w}_EMAIL"]="fixture@example.invalid"
            subprocess.run(["git","-C",str(root),*a],check=True,env=env,capture_output=True)
        def save(at):git("add","-A");git("commit","-qm","fixture",at=at)
        git("init","-q")
        self._freeze(root);f=next((root/ledger.FREEZES).rglob("CMP-*.json"));(f.parent/"CMP-y.json").write_bytes(f.read_bytes())
        day=root/ledger.HOURLY/"2026/10/2026-10-07.csv";day.parent.mkdir(parents=True)
        head="timestamp_utc,source_window_end_utc,spot_status\n"
        day.write_text(head+"2026-10-07T05:00:00Z,2026-10-07T06:00:00Z,PASS\n");save("2026-10-07T06:01:00Z")
        day.write_text(day.read_text()+"2026-10-07T06:00:00Z,2026-10-07T07:00:00Z,PASS\n")
        self._breadth(root,"one.json");save("2026-10-07T07:01:00Z")
        # A later commit still holds the row. The first one must win.
        day.write_text(day.read_text()+"2026-10-07T09:00:00Z,2026-10-07T10:00:00Z,PASS\n");save("2026-10-07T10:01:00Z")
        return day,save

    def test_build_asks_git_each_question_once_and_keeps_the_answers(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);self._git_repo(root);actual=subprocess.check_output;asked=[]
            def count(cmd,*a,**kw):asked.append(tuple(cmd));return actual(cmd,*a,**kw)
            with patch.object(ledger.subprocess,"check_output",count):rows=build(root)["rows"]
            questions=[q for q in asked if "rev-parse" not in q]
            self.assertEqual(len(rows),2);self.assertEqual(len(questions),len(set(questions)))
            for row in rows:
                k=ledger.parse(row["knowledge_timestamp"])
                self.assertEqual(row["features"]["source_row_integrity"],hourly_row(root,k)[2])
                self.assertEqual(row["breadth_context"],breadth_context(root,k))
                self.assertEqual(row["features"]["source_row_integrity"]["first_exact_main_commit"]["commit_time_utc"],"2026-10-07T07:01:00Z")
                self.assertEqual(row["breadth_context"]["status"],"CONTEXT_ONLY_PIT_VERIFIED")

    def test_build_rejects_a_head_that_moves_mid_run(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);day,save=self._git_repo(root)
            def commit(root,k,**kw):
                day.write_text(day.read_text()+"later\n");save("2026-10-07T11:00:00Z")
                return None,None,{"status":"UNKNOWN_NO_LEGAL_HOURLY_ROW"}
            with patch.object(ledger,"hourly_row",side_effect=commit):
                with self.assertRaisesRegex(RuntimeError,"Git HEAD changed"):build(root)

    def test_build_reads_new_history_in_the_next_run(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);day,save=self._git_repo(root);p=root/ledger.BREADTH/"one.json"
            build(root);p.write_text(p.read_text()+" ");save("2026-10-07T10:30:00Z")
            row=build(root)["rows"][0]["breadth_context"]
            self.assertEqual(row["first_exact_main_commit"]["commit_time_utc"],"2026-10-07T10:30:00Z")
            self.assertEqual(row["status"],"CONTEXT_ONLY_PIT_UNVERIFIED")

    def test_a_failed_git_answer_is_not_remembered(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);self._git_repo(root);actual=subprocess.check_output;failed=[]
            def once(cmd,*a,**kw):
                if "log" in cmd and not failed:failed.append(cmd);raise subprocess.CalledProcessError(128,cmd)
                return actual(cmd,*a,**kw)
            with patch.object(ledger.subprocess,"check_output",once):rows=build(root)["rows"]
            got=[r["features"]["source_row_integrity"]["first_exact_main_commit"]["status"] for r in rows]
            self.assertEqual(got,["UNVERIFIED_NO_GIT_HISTORY","FOUND"])

if __name__=="__main__":unittest.main()

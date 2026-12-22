"""Native offline regressions for original weekly neutral14 producer integration.
Synthetic fixtures only. No native credentials, remote writes or live issuance."""
from __future__ import annotations
import copy,hashlib,json,sys,types,os,tempfile,subprocess,time,re,unittest
from datetime import datetime,timezone
from pathlib import Path
from unittest.mock import patch
from scripts.cycle_navigator import build_weekly_cycle_navigator as builder
from scripts.cycle_navigator import weekly_offline_issuer as issuer
from scripts.cycle_navigator import native_source_reader_14d as transport
from scripts.cycle_navigator import native_source_lineage_14d as lineage
def _overlay_controls():
 g=int(datetime(2026,12,22,2,15,tzinfo=timezone.utc).timestamp());cut=g*1000;end=(cut//3600000)*3600000
 rows=[{"symbol":symbol,"venue":"BINANCE_SPOT","quote":"USDT","open_ms":h,"close_ms":h+3599999,"known_ms":cut-1000,"close":100.0+(h%7)/100,"original_row_sha256":"a"*64} for h in range(end-673*3600000,end,3600000) for symbol in ("BTCUSDT","ETHUSDT")]
 binding={"tape_sha256":hashlib.sha256(issuer._canonical(rows)).hexdigest(),"original_receipt_sha256":"b"*64,"snapshot_sha":"c"*40,"run_id":42,"run_attempt":1,"snapshot_known_ms":cut-1000}
 proof={"contract":"CN_NC_VOL50_PIT_INPUT_RECEIPT_v1","cut_unix_ms":cut,**binding}
 candidate=issuer.propose_neutral_14d(rows,proof,expected_binding=binding,generated_unix=g,machine_issue_number=40)
 assert candidate["status"]=="SOURCE_BOUND_CANDIDATE"
 observation={"contract":"CN_NEUTRAL14_NATIVE_ORIGINAL_PREFLIGHT_v1","source_class":"NEUTRAL14_DURABLE_NATIVE_SOURCE_v1","machine_issue_number":40,"generated_unix":g,"source_proof":proof,"expected_binding":binding,"rows":rows,"synthetic_test_only":True}
 ext={"status":"OWNER_CANDIDATE_PRESEAL_NO_RELEASE","generated_unix":g,"candidate":candidate,"source_observation":observation}
 week="05_CYCLE_NAVIGATOR/weekly/2026/W52";issue=40;public=39
 value={"issue_number":issue,"forecast_freeze":{"scoring_contract":"CN_PUBLIC_CONTINUITY_v1","btc_range_low":90,"btc_range_high":110,"eth_range_low":90,"eth_range_high":110},"status":"READY","status_reason_codes":[],"evaluation":{"synthetic":True}}
 # Native strategic and graph finalizer fixture fields (synthetic only).
 value["decision_projection"]={"weeks_4_8":{"direction":"UP","summary":"synthetic structural scenario","state":"ROTATION","action_posture":"HOLD","warning":"NONE","confidence":"MEDIUM"},"next_21_30d":{"direction":"UP","btc_direction":"UP","eth_direction":"UP","ethbtc_direction":"UP","summary":"synthetic recovery","regime_destination":"EXPANSION","expected_path":"retest then recovery","action_posture":"HOLD","falsification":["synthetic breadth"],"confidence":"MEDIUM","scenario_semantics":"UNCALIBRATED_SCENARIO_WEIGHT_NOT_PROBABILITY","scenarios":[{"label":"BASE","weight_pct":55,"thesis":"synthetic"},{"label":"BULL","weight_pct":20,"thesis":"synthetic"},{"label":"BEAR","weight_pct":25,"thesis":"synthetic"}]}}
 value["forecast_freeze"]["price_quote"]={"BTC":"USDT","ETH":"USDT"}
 value["forecast_freeze"]["daily_price_path"]={"contract":"CN_FROZEN_DAILY_PRICE_PATH_v1","forecast_week":"2026-W52","BTC":{"status":"PUBLISHED","reason":"synthetic conditional base","points":[{"day":i,"expected_close":100+i/10,"low":90,"high":110} for i in range(1,8)]},"ETH":{"status":"PUBLISHED","reason":"synthetic conditional base","points":[{"day":i,"expected_close":100+i/10,"low":90,"high":110} for i in range(1,8)]}}
 value["readable_markdown"]="Synthetic only";value["x_ready_markdown"]="Synthetic only"
 manifest={"contract":"CYCLE_NAVIGATOR_SOURCE_MANIFEST_v1","issue_number":issue,"public_issue_number":public,"target_iso_year":2026,"target_iso_week":52}
 b=builder.canonical_bytes;h=builder.sha256_bytes
 # Exact existing builder disabled path equivalence (not just synthetic overlay).
 new=builder.assemble_weekly_package(copy.deepcopy(value),copy.deepcopy(manifest),None,None,generated_unix=g,target_year=2026,target_week=52,public_issue=public,strategic_enabled=False)
 assert "neutral_forward_path_14d" not in new[0]["forecast_freeze"]
 _,_,package=new
 ptr={"contract":"CYCLE_NAVIGATOR_DELIVERY_POINTER_v1","issue_number":issue,"public_issue_number":public,"week_dir":week,"iso_year":2026,"iso_week":52,"machine_package_sha256":h(b(package)),"forecast_freeze_sha256":h(b(value["forecast_freeze"]))}
 series={"contract":"CN_PUBLIC_SERIES_BINDING_v1","machine_issue_number":issue,"public_issue_number":public,"forecast_week":"2026-W52","site_publication_status":"SITE_FROZEN_SOURCE_OF_RECORD","site_publication_receipt":week+"/CYCLE_NAVIGATOR_SITE_PUBLIC_FREEZE_RECEIPT.json"}
 site={"contract":"CN_SITE_PUBLIC_FREEZE_RECEIPT_v1","machine_issue_number":issue,"public_issue_number":public,"forecast_week":"2026-W52","frozen_unix":g,"source_forecast_freeze_path":week+"/CYCLE_NAVIGATOR_FORECAST_FREEZE.json","source_binding_path":week+"/CYCLE_NAVIGATOR_PUBLIC_SERIES_BINDING.json","status":"SITE_FROZEN_SOURCE_OF_RECORD","identity_basis":"SITE_FROZEN_PUBLIC_SERIES_BINDING","source_forecast_freeze_sha256":ptr["forecast_freeze_sha256"],"source_manifest_sha256":package["source_manifest_sha256"],"scoring_valid_from_utc":"2026-12-22T03:00:00Z"}
 api={"contract":"CYCLE_NAVIGATOR_API_RECEIPT_v1","output_sha256":h(b(value)),"api_request_performed":False}
 index={"latest_site_freeze":{"public_issue_number":public,"forecast_week":"2026-W52","source_forecast_freeze_sha256":ptr["forecast_freeze_sha256"],"frozen_unix":g}}
 base={k:b(v) for k,v in (("package",package),("freeze",value["forecast_freeze"]),("manifest",manifest),("pointer",ptr),("series",series),("site",site),("api",api),("latest",ptr),("index",index))}
 saved=copy.deepcopy(base)
 r=builder.render_neutral14_preconsumption_overlay(base,value,ext,week)
 assert r["status"]=="NEUTRAL14_PRECONSUMPTION_OVERLAY_ONLY" and len(r["overlay"])==9 and base==saved
 overlay=r["overlay"];docs={k:json.loads(x) for k,x in overlay.items()}
 assert docs["freeze"]["neutral_forward_path_14d"]["target_unix"]-docs["freeze"]["neutral_forward_path_14d"]["origin_unix"]==336*3600
 assert {k:v for k,v in docs["freeze"].items() if k!="neutral_forward_path_14d"}==value["forecast_freeze"]
 assert docs["api"]["api_request_performed"] is False
 assert overlay["latest"]==overlay["pointer"] and overlay["series"]==base["series"]
 assert docs["index"]["latest_site_freeze"]["source_forecast_freeze_sha256"]==h(overlay["freeze"])
 print("NINE_FILE_PRECONSUMPTION_OVERLAY_EXACT_336H_PASS_NO_RELEASE")
 def reject(fn,reason):
  try:fn();raise AssertionError(reason)
  except (ValueError,transport.NativeEvidenceError) as e:
   assert str(e)==reason,(e,reason);print("REJECT",reason)
 for key in ("package","freeze","manifest","site","latest","api","index"):
  bad=dict(base);d=json.loads(bad[key]);d["unexpected"]=1;bad[key]=b(d)
  if key=="index":
   # Extra unknown index field is retained; instead falsify exact latest source hash.
   d["latest_site_freeze"]["source_forecast_freeze_sha256"]="0"*64;bad[key]=b(d)
  elif key=="api":
   d["output_sha256"]="0"*64;bad[key]=b(d)
  elif key=="site":
   d["source_manifest_sha256"]="0"*64;bad[key]=b(d)
  reason={"freeze":"NEUTRAL14_BASELINE_FREEZE","latest":"NEUTRAL14_BASELINE_FREEZE","index":"NEUTRAL14_BASELINE_INDEX"}.get(key,"NEUTRAL14_BASELINE_HASH")
  reject(lambda x=bad:builder.render_neutral14_preconsumption_overlay(x,value,ext,week),reason)
 bad=copy.deepcopy(ext);bad["generated_unix"]+=1
 reject(lambda:builder.render_neutral14_preconsumption_overlay(base,value,bad,week),"NEUTRAL14_PRESEAL_EXTENSION_REQUIRED")
 bad=copy.deepcopy(ext);bad["candidate"]["target_unix"]+=3600
 reject(lambda:builder.render_neutral14_preconsumption_overlay(base,value,bad,week),"NEUTRAL14_CANDIDATE_IDENTITY")
 assert base==saved
 with patch.dict(builder.os.environ,{"CN_NEUTRAL14_OWNER_ENABLED":"0"},clear=True):
  assert builder.prepare_optional_neutral14_owner(None,40,39,2026,52) is None
 print("DISABLED_PATH_NO_TOKEN_OR_PROVIDER_CALL")
 # Optional source failure cannot alter original baseline or retry paid call.
 with patch.dict(builder.os.environ,{"CN_NEUTRAL14_OWNER_ENABLED":"1","GITHUB_TOKEN":"DUMMY_OFFLINE_ONLY"},clear=True),patch.object(transport,"NativeGET",side_effect=transport.NativeEvidenceError("NATIVE_DEADLINE")):
  assert builder.prepare_optional_neutral14_owner(None,40,39,2026,52) is None
 assert base==saved
 print("SOURCE_TIMEOUT_BASELINE_UNCHANGED")
 return base,overlay

def _enabled_git_controls():
 
 import os,tempfile,subprocess,time,json
 from pathlib import Path
 with tempfile.TemporaryDirectory(prefix="neutral14-enabled-baseline-") as tmp:
  def git(*args):
   return subprocess.run(["git","-C",tmp,*args],check=True,capture_output=True,env={"PATH":os.environ.get("PATH","/usr/bin:/bin"),"GIT_AUTHOR_NAME":"Synthetic Test","GIT_AUTHOR_EMAIL":"synthetic@example.invalid","GIT_COMMITTER_NAME":"Synthetic Test","GIT_COMMITTER_EMAIL":"synthetic@example.invalid","GIT_CONFIG_NOSYSTEM":"1","HOME":tmp},stdin=subprocess.DEVNULL).stdout.decode().strip()
  def put(path,body):
   p=Path(tmp,path);p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(body)
  git("init","-q","-b","main");git("remote","add","origin","https://github.com/"+transport.REPO)
  opaths=[f"owner/{i}.json" for i in range(22)]
  for p in opaths:put(p,b"synthetic immutable owner pin")
  git("add","owner");git("commit","-qm","synthetic original owner")
  base=git("rev-parse","HEAD");git("update-ref","refs/remotes/origin/main",base)
  target="05_CYCLE_NAVIGATOR/weekly/2026/W52"
  ptr="05_CYCLE_NAVIGATOR/LATEST_CYCLE_NAVIGATOR_POINTER.json"
  freeze=target+"/CYCLE_NAVIGATOR_FORECAST_FREEZE.json"
  paths=sorted([ptr,freeze]+["outputs/"+str(i)+".json" for i in range(7)])
  for p in paths:put(p,b'{"baseline":true}')
  put(ptr,json.dumps({"week_dir":target,"issue_number":40,"public_issue_number":39}).encode())
  git("add","05_CYCLE_NAVIGATOR","outputs");git("commit","-qm","complete baseline 7D no candidate");bref=git("rev-parse","HEAD")
  git("checkout","-q","--detach",base);put("unrelated",b"unrelated main move");git("add","unrelated");git("commit","-qm","unrelated");current=git("rev-parse","HEAD");git("update-ref","refs/remotes/origin/main",current)
  view=lineage.__dict__["NativeMainView"](tmp,current,time.monotonic_ns()+30_000_000_000)
  pins=lineage.__dict__["read_native_tree_pin"];op=[(p,pins(view,base,p)) for p in opaths]
  guard={"status":"NATIVE_OWNER_BASELINE_GUARD_NO_PUSH","base":base,"owner_observation":{"checkout_sha":base},"owner_pins":op,"issue":40,"public_issue":39,"target_year":2026,"target_week":52}
  class Synthetic:
   _deadline=time.monotonic_ns()+120_000_000_000
  get=Synthetic()
  with patch.object(lineage,"_native_owner_lastlook",side_effect=lambda *_:git("rev-parse","refs/remotes/origin/main")):
   select=lineage.__dict__["select_enabled_original_variant"];verify=lineage.__dict__["verify_enabled_rebased_selection"]
   selected=select(tmp,get,guard,baseline_commit=bref,state=None,escrow=None)
   assert selected["status"]=="SELECT_COMPLETE_7D_NO_PUSH_AUTHORITY" and selected["commit"]==bref
   print("ENABLED_FAILED_CANDIDATE_OWNER_STABLE_COMPLETE_7D_SELECTED")
   git("checkout","-q","--detach",bref);git("rebase","--onto",current,base,bref);head=git("rev-parse","HEAD")
   assert verify(tmp,get,guard,baseline_commit=bref,state=None,escrow=None,prior=selected,rebased_head=head)["status"]=="REBASED_COMPLETE_OUTPUTS_MATCH_NO_PUSH_AUTHORITY"
   print("ENABLED_FAILED_CANDIDATE_GUARDED_REBASE_PASS")
   put("unexpected-extra.json",b"unexpected path");git("add","unexpected-extra.json");git("commit","-qm","extra path","--amend","--no-edit")
   extra=git("rev-parse","HEAD")
   try:verify(tmp,get,guard,baseline_commit=bref,state=None,escrow=None,prior=selected,rebased_head=extra);raise AssertionError("extra path accepted")
   except lineage.__dict__["LineageError"] as e:assert str(e)=="VARIANT_REBASE_PATH_CENSUS";print("REJECT_UNEXPECTED_REBASED_CHANGED_PATH")
   git("checkout","-q","--detach",current);put(opaths[0],b"disjoint owner drift");git("add",opaths[0]);git("commit","-qm","owner moved without overlapping outputs");git("update-ref","refs/remotes/origin/main",git("rev-parse","HEAD"))
   assert select(tmp,get,guard,baseline_commit=bref,state=None,escrow=None)["status"]=="HOLD_OWNER_MOVED_NO_PUSH"
   print("ENABLED_FAILED_CANDIDATE_DISJOINT_OWNER_DRIFT_HOLD")
   try:select(tmp,get,None,baseline_commit=bref,state=None,escrow=None);raise AssertionError("missing owner guard accepted")
   except lineage.__dict__["LineageError"] as e:assert str(e)=="ENABLED_OWNER_GUARD_REQUIRED";print("REJECT_ENABLED_MISSING_OWNER_GUARD")
 
class Neutral14ProducerIntegrationTests(unittest.TestCase):
 def test_complete_preconsumption_overlay_and_7d_retention(self):
  _overlay_controls()
 def test_enabled_missing_candidate_owner_guard_and_rebase_path_census(self):
  _enabled_git_controls()
 def test_enabled_source_timeout_retains_original_owner_guard(self):
  fixture={"status":"NATIVE_OWNER_BASELINE_GUARD_NO_PUSH","base":"a"*40,"owner_observation":{"checkout_sha":"a"*40},"owner_pins":[]}
  with tempfile.TemporaryDirectory() as td:
   root=Path(td)/"repo";root.mkdir();runner=Path(td)/"runner";runner.mkdir()
   with patch.dict(os.environ,{"CN_NEUTRAL14_OWNER_ENABLED":"1","GITHUB_TOKEN":"DUMMY_OFFLINE_ONLY","GITHUB_ACTIONS":"true","RUNNER_TEMP":str(runner)},clear=True),patch.object(transport,"NativeGET",return_value=object()),patch.object(lineage,"capture_enabled_owner_guard",return_value=fixture),patch.object(lineage,"prepare_weekly_owner_extension",return_value={"status":"UNAVAILABLE_14D_ONLY","reason":"NATIVE_DEADLINE"}):
    self.assertIsNone(builder.prepare_optional_neutral14_owner(root,40,39,2026,52))
   path=runner/"cn-neutral14-owner-guard.json";self.assertEqual(json.loads(path.read_bytes()),fixture);self.assertEqual(path.stat().st_mode&0o777,0o600)
 def test_combined_workflow_late_path_does_not_issue(self):
  import yaml
  root=Path(__file__).resolve().parents[2]
  job=yaml.safe_load((root/".github/workflows/cycle-navigator-weekly-publication.yml").read_text())["jobs"]["publish-cycle-navigator"]
  self.assertEqual(job["env"]["CN_NEUTRAL14_OWNER_ENABLED"],"0")
  steps={x.get("name"):x for x in job["steps"] if x.get("name")}
  for n in ("Retain unpublished builder snapshot for optional neutral14","Commit complete weekly Cycle Navigator archive","Verify optional original neutral14 first-main six-file readback"):
   self.assertIn("steps.precheck.outputs.skip != 'true'",steps[n]["if"])
  for n in ("Validate publication contract","Durable readback of complete Cycle Navigator package"):
   self.assertIn("late_completed_noop == 'true'",steps[n]["if"])
  guard=steps["Validate publication contract"]["run"].splitlines()
  i=next(i for i,x in enumerate(guard) if "if 'neutral_forward_path_14d' in freeze" in x)
  code="\n".join(guard[i:i+2])
  with patch.dict(os.environ,{"CN_LATE_COMPLETED_NOOP":"true"},clear=True):exec(code,{"freeze":{"neutral_forward_path_14d":{}},"os":os})
  with patch.dict(os.environ,{"CN_LATE_COMPLETED_NOOP":"false"},clear=True),self.assertRaises(SystemExit):exec(code,{"freeze":{"neutral_forward_path_14d":{}},"os":os})
 def test_existing_original_14d_late_readback_is_read_only(self):
  from tests.cycle_navigator import test_publication_slot as fixture
  c=fixture.LateScheduleNoopTests("test_completed_late_schedule_is_read_only");c.setUp()
  try:
   folder=c.DIRECTORY;fpath=c.repo/folder/"CYCLE_NAVIGATOR_FORECAST_FREEZE.json"
   freeze=json.loads(fpath.read_bytes());freeze["neutral_forward_path_14d"]={"contract":"CN_ORIGINAL_14D_CANDIDATE_v1","authority":"CANDIDATE_ONLY_NO_RELEASE","synthetic_test_only":True}
   c.pointer["forecast_freeze_sha256"]=fixture.write(c.repo,folder+"/CYCLE_NAVIGATOR_FORECAST_FREEZE.json",freeze)
   mpath=c.repo/folder/"CYCLE_NAVIGATOR_SOURCE_MANIFEST.json";manifest=json.loads(mpath.read_bytes());manifest["neutral_forward_path_14d"]={"synthetic_test_only":True}
   msha=fixture.write(c.repo,folder+"/CYCLE_NAVIGATOR_SOURCE_MANIFEST.json",manifest)
   c.rebind_machine(forecast_freeze=freeze,source_manifest_sha256=msha)
   before={str(p.relative_to(c.repo)):p.read_bytes() for p in c.repo.rglob("*") if p.is_file()}
   self.assertTrue(c.late());self.assertEqual(before,{str(p.relative_to(c.repo)):p.read_bytes() for p in c.repo.rglob("*") if p.is_file()})
   fpath.write_bytes(fpath.read_bytes()+b" ")
   with self.assertRaises(ValueError):c.late()
  finally:c.doCleanups()
if __name__=="__main__":unittest.main()

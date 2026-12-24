"""Native offline regressions for original weekly neutral14 producer integration.
Synthetic fixtures and original timestamped log excerpts. No native credentials, remote writes or live issuance."""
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
 def test_native_source_readback_excludes_adjacent_step_fetch(self):
  # Original timestamped GitHub log excerpt, run46327664875/job141550091694.
  # Native attempt-1 step clocks are exact API values (second resolution);
  # no market payload, source reconstruction or issuance authority.
  step=lambda name,start,end:{"name":name,"status":"completed","conclusion":"success","started_at":"2026-11-30T"+start+"Z","completed_at":"2026-11-30T"+end+"Z"}
  job={"steps":[step("Run actions/checkout@v4","00:14:14","00:14:59"),step("Run actions/upload-artifact@v4","00:15:06","00:15:07"),step("Commit compact hourly sequence with verified readback","00:15:07","00:15:13"),step("Catch up immutable Challenger A SHADOW after hourly main readback","00:15:13","00:15:14")]}
  lines=["2026-11-30T00:14:59.9218410Z [command]/usr/bin/git log -1 --format=%H",
   "2026-11-30T00:14:59.9241844Z 27db14a24712066312d9826998ef247187d301b5",
   "2026-11-30T00:15:06.7369468Z SHA256 digest of uploaded artifact zip is d7ee4c675c250990df6b2bc259d9d8217c638b17af20314f3ff47e6f8aabaaf3",
   "2026-11-30T00:15:07.0937478Z Artifact hourly-sequence-source-evidence-46327664875-1.zip successfully finalized. Artifact ID 15336711469",
   "2026-11-30T00:15:07.0938682Z Artifact hourly-sequence-source-evidence-46327664875-1 has been successfully uploaded! Final size is 10513 bytes. Artifact ID is 15336711469",
   "2026-11-30T00:15:07.1070275Z ##[group]Run git config user.name 'framework-data-bot'",
   "2026-11-30T00:15:07.1122217Z ##[endgroup]",
   "2026-11-30T00:15:09.8015610Z  * branch                  main       -> FETCH_HEAD",
   "2026-11-30T00:15:13.1006086Z    27db14a247..084b7e3c14  HEAD -> main",
   "2026-11-30T00:15:13.4600955Z  * branch                  main       -> FETCH_HEAD",
   "2026-11-30T00:15:13.4803992Z ##[group]Run set -euo pipefail",
   "2026-11-30T00:15:13.4804324Z \x1b[36;1mset -euo pipefail\x1b[0m",
   "2026-11-30T00:15:13.4862109Z shell: /usr/bin/bash --noprofile --norc -e -o pipefail {0}",
   "2026-11-30T00:15:13.4864744Z ##[endgroup]",
   "2026-11-30T00:15:13.8616921Z  * branch                  main       -> FETCH_HEAD",
   "2026-11-30T00:15:14.2731446Z  * branch                  main       -> FETCH_HEAD"]
  def check(raw=lines,meta=job,commit="084b7e3c14dfe18a70640cd082bfc63485bb1665"):
   return transport.parse_native_source_log(("\n".join(raw)+"\n").encode(),job=meta,run_id=46327664875,commit_sha=commit)
  self.assertEqual(check()["readback"]["fetch_observed"],"2026-11-30T00:15:13.460095Z")
  # Missing exact boundaries, missing source readback with later fetch still
  # present, duplicate real readback, mismatched push and wrong clock all fail.
  for i in (5,6,9,10,11,12,13):
   with self.subTest(missing=i),self.assertRaises(transport.NativeEvidenceError):check(lines[:i]+lines[i+1:])
  duplicate=lines[:10]+[lines[9].replace("13.4600955","13.4700955")]+lines[10:]
  with self.assertRaisesRegex(transport.NativeEvidenceError,"SOURCE_GIT_READBACK"):check(duplicate)
  duplicate_push=lines[:9]+[lines[8].replace("13.1006086","13.1106086")]+lines[9:]
  with self.assertRaisesRegex(transport.NativeEvidenceError,"SOURCE_GIT_PUSH"):check(duplicate_push)
  with self.assertRaisesRegex(transport.NativeEvidenceError,"SOURCE_GIT_PUSH_COMMIT"):check(commit="f"*40)
  fake=lines[:10]+[lines[10].replace("13.4803992","13.4703992")]+lines[10:]
  with self.assertRaisesRegex(transport.NativeEvidenceError,"SOURCE_GIT_READBACK"):check(fake)
  complete_fake=lines[:10]+[x.replace("13.48","13.47") for x in lines[10:14]]+[lines[9].replace("13.4600955","13.4790955")]+lines[10:]
  with self.assertRaisesRegex(transport.NativeEvidenceError,"SOURCE_GIT_READBACK"):check(complete_fake)
  wrong=copy.deepcopy(job);wrong["steps"][3]["started_at"]="2026-11-30T00:15:14Z"
  with self.assertRaisesRegex(transport.NativeEvidenceError,"SOURCE_GIT_READBACK"):check(meta=wrong)
  failed=copy.deepcopy(job);failed["steps"][2]["conclusion"]="failure"
  with self.assertRaisesRegex(transport.NativeEvidenceError,"SOURCE_STEP_ID"):check(meta=failed)
 def test_native_source_readback_allows_three_real_steps_same_second(self):
  # Original authenticated run45914921260/job140231743639, exact step clocks
  # and source/successor group excerpts. Three actual groups share 00:09:03Z.
  step=lambda name,start,end:{"name":name,"status":"completed","conclusion":"success","started_at":"2026-11-27T"+start+"Z","completed_at":"2026-11-27T"+end+"Z"}
  job={"steps":[step("Run actions/checkout@v4","00:08:01","00:08:54"),step("Run actions/upload-artifact@v4","00:08:57","00:08:58"),step("Commit compact hourly sequence with verified readback","00:08:58","00:09:03"),step("Catch up immutable Challenger A SHADOW after hourly main readback","00:09:03","00:09:03"),step("Preflight actual newly completed owner hour","00:09:03","00:09:03"),step("Publish updated hourly observations to Cycle Navigator Pages","00:09:03","00:09:05")]}
  lines=["2026-11-27T00:08:54.0522431Z [command]/usr/bin/git log -1 --format=%H",
   "2026-11-27T00:08:54.0559822Z c78036920e9d70291289971fbabe8eee275eadee",
   "2026-11-27T00:08:58.0799472Z SHA256 digest of uploaded artifact zip is fdd1ba11f68660aed1b2fbdd387e538fc098d9b3a7dcd9fef96df892bf8fa792",
   "2026-11-27T00:08:58.4595624Z Artifact hourly-sequence-source-evidence-45914921260-1.zip successfully finalized. Artifact ID 15162285192",
   "2026-11-27T00:08:58.4597014Z Artifact hourly-sequence-source-evidence-45914921260-1 has been successfully uploaded! Final size is 10470 bytes. Artifact ID is 15162285192",
   "2026-11-27T00:08:58.4748008Z ##[group]Run git config user.name 'framework-data-bot'",
   "2026-11-27T00:08:58.4794517Z ##[endgroup]",
   "2026-11-27T00:09:03.1216887Z    c78036920e..2df0174f80  HEAD -> main",
   "2026-11-27T00:09:03.4093029Z  * branch                  main       -> FETCH_HEAD",
   "2026-11-27T00:09:03.4338268Z ##[group]Run set -euo pipefail",
   "2026-11-27T00:09:03.4338676Z \u001b[36;1mset -euo pipefail\u001b[0m",
   "2026-11-27T00:09:03.4407630Z shell: /usr/bin/bash --noprofile --norc -e -o pipefail {0}",
   "2026-11-27T00:09:03.4410833Z ##[endgroup]",
   "2026-11-27T00:09:03.4532837Z ##[group]Run set -euo pipefail",
   "2026-11-27T00:09:03.4533189Z \u001b[36;1mset -euo pipefail\u001b[0m",
   "2026-11-27T00:09:03.4569272Z shell: /usr/bin/bash --noprofile --norc -e -o pipefail {0}",
   "2026-11-27T00:09:03.4572284Z ##[endgroup]",
   "2026-11-27T00:09:03.5978789Z ##[group]Run set -euo pipefail",
   "2026-11-27T00:09:03.5979122Z \u001b[36;1mset -euo pipefail\u001b[0m",
   "2026-11-27T00:09:03.6017399Z shell: /usr/bin/bash --noprofile --norc -e -o pipefail {0}",
   "2026-11-27T00:09:03.6023265Z ##[endgroup]"]
  receipt=transport.parse_native_source_log(("\n".join(lines)+"\n").encode(),job=job,run_id=45914921260,commit_sha="2df0174f80b8809968619ea3024a1f9e3e4c56f5")
  self.assertEqual(receipt["readback"]["fetch_observed"],"2026-11-27T00:09:03.409302Z")
  # Losing an entire authentic next group is also an ambiguity, not a PASS.
  with self.assertRaisesRegex(transport.NativeEvidenceError,"SOURCE_GIT_READBACK"):
   transport.parse_native_source_log(("\n".join(lines[:13]+lines[17:])+"\n").encode(),job=job,run_id=45914921260,commit_sha="2df0174f80b8809968619ea3024a1f9e3e4c56f5")
 def test_native_sibling_detached_commit_and_rebase(self):
  # Native checkout by SHA emits "detached HEAD"; a rebase may change that SHA.
  # The pre-push marker is log evidence, not an independently retained object.
  source="a"*40;post="b"*40;pre="c"*40;run_id=42
  path="04_MARKET_LEARNING/intraday_execution/receipt.json"
  title="learning: intraday execution 42"
  def step(name,start,end,conclusion="success"):
   return {"name":name,"started_at":start,"completed_at":end,"status":"completed","conclusion":conclusion}
  job={"id":7,"conclusion":"success","steps":[step("Run actions/checkout@v4","2026-12-22T00:00:00Z","2026-12-22T00:00:10Z"),step("Commit prospective observations","2026-12-22T00:01:00Z","2026-12-22T00:01:10Z")]}
  base={"sha":post,"title":title,"parent":"e"*40,"parent_count":1,"paths":[path],"ancestor":True}
  lines=[
   "2026-12-22T00:00:01Z [command]/usr/bin/git log -1 --format=%H",
   "2026-12-22T00:00:02Z "+source,
   "2026-12-22T00:01:01Z [detached HEAD "+pre[:12]+"] "+title,
   "2026-12-22T00:01:02Z Successfully rebased and updated detached HEAD.",
   "2026-12-22T00:01:03Z    "+base["parent"][:12]+".."+post[:12]+"  HEAD -> main",
   "2026-12-22T00:01:04Z  * branch                    main       -> FETCH_HEAD",
  ]
  class Git(lineage.GitSnapshot):
   def __init__(self,metadata):
    self.metadata=metadata;self.snapshot="d"*40
   def git(self,*args,**kwargs):
    m=self.metadata
    if args[0]=="log":return m["sha"]+"\t"+m["title"] if m else ""
    if args[0]=="rev-list":return " ".join([m["sha"]]+[m["parent"]]*m["parent_count"])
    if args[0]=="diff-tree":return "\n".join("M\t"+p for p in m["paths"])
    raise AssertionError(args)
   def raw(self,*args,**kwargs):
    if args[:2]!=("merge-base","--is-ancestor"):raise AssertionError(args)
    lineage.need(self.metadata["ancestor"],"SOURCE_ANCESTRY_FAIL")
    return b""
  def verify(raw=lines,meta=base,native=job):
   get=types.SimpleNamespace(logs=lambda job_id:types.SimpleNamespace(value="\n".join(raw).encode()))
   return lineage.sibling_evidence(Git(meta),native,source,run_id,get)
  self.assertEqual(verify(),(path,))
  same=lines[:];same[2]=same[2].replace(pre[:12],post[:12]);same.pop(3)
  self.assertEqual(verify(same),(path,))
  direct=[s.replace(base["parent"][:12],source[:12]) for s in same]
  self.assertEqual(verify(direct,dict(base,parent=source)),(path,))
  cancelled=copy.deepcopy(job);cancelled["conclusion"]="cancelled";cancelled["steps"][1]["conclusion"]="skipped"
  self.assertEqual(verify([],None,cancelled),())
  for label,bad in (
   ("injected marker",[s.replace("[detached HEAD","[fake HEAD") for s in lines]),
   ("wrong title",[s.replace(title,"learning: wrong execution 42") for s in lines]),
   ("wrong run",[s.replace(title,"learning: intraday execution 43") for s in lines]),
   ("duplicate",lines+[lines[2]]),("missing rebase",lines[:3]+lines[4:]),
   ("wrong rebase branch",[s.replace("updated detached HEAD.","updated refs/heads/main.") for s in lines]),
   ("duplicate rebase",lines+[lines[3]]),("missing push",lines[:4]+lines[5:]),
   ("wrong lower push",[s.replace(base["parent"][:12],"f"*12) if "HEAD -> main" in s else s for s in lines]),
   ("missing readback",lines[:-1]),("wrong checkout",[s.replace(source,"f"*40) for s in lines]),
   ("wrong unchanged SHA",[s.replace(post[:12],pre[:12]) if "[detached HEAD " in s else s for s in same]),
  ):
   with self.subTest(label=label),self.assertRaises(lineage.LineageError):verify(bad)
  for label,bad in (
   ("wrong title",dict(base,title="learning: intraday execution 43")),("wrong post SHA",dict(base,sha="f"*40)),
   ("wrong parent",dict(base,parent="f"*40)),("malformed parent",dict(base,parent="e"*12)),("missing parent",dict(base,parent_count=0)),
   ("wrong parent count",dict(base,parent_count=2)),("wrong scope",dict(base,paths=["03_DAILY_CAPTURE_LOGS/hourly/illicit.csv"])),
   ("wrong ancestry",dict(base,ancestor=False)),
  ):
   with self.subTest(label=label),self.assertRaises(lineage.LineageError):verify(meta=bad)
  cancelled_bad=copy.deepcopy(cancelled);cancelled_bad["steps"][1]["conclusion"]="success"
  with self.assertRaises(lineage.LineageError):verify([],None,cancelled_bad)
  with self.assertRaises(lineage.LineageError):verify([],base,cancelled)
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
 def test_final_publication_clock_never_backdates_optional_candidate(self):
  # Execute the actual consecutive production statements, not a second clock implementation.
  import ast,inspect
  tree=ast.parse(inspect.getsource(builder.main));main=tree.body[0]
  def assigns(node,name):
   return isinstance(node,ast.Assign) and any(isinstance(x,ast.Name) and x.id==name for x in node.targets)
  start=next(i for i,node in enumerate(main.body) if assigns(node,"neutral14_extension"))
  stop=next(i for i,node in enumerate(main.body[start+1:],start+1) if assigns(node,"value") and isinstance(node.value,ast.Call) and getattr(node.value.func,"id",None)=="quarantine_late_daily_issuance")
  code=compile(ast.Module(body=main.body[start:stop+1],type_ignores=[]),"<native weekly publication clock>", "exec")
  monday=int(datetime(2026,12,21,0,0,tzinfo=timezone.utc).timestamp());late=monday+86400
  cases=((None,monday+10,False,False),(None,late,False,True),({"generated_unix":monday+10},monday+10,True,False),({"generated_unix":monday+10},monday+11,False,False),({"generated_unix":late-1},late,False,True))
  for ext,actual,retained,quarantined in cases:
   with self.subTest(ext=ext,actual=actual):
    path={a:{"status":"PUBLISHED","points":[{"day":1}]} for a in ("BTC","ETH")}
    value={"forecast_freeze":{"btc_range_low":90,"eth_range_low":90,"daily_price_path":path}}
    calls=[]
    def prep(*args):calls.append("prepare");return ext
    def now():calls.append("clock");return actual+0.5
    ns={"prepare_optional_neutral14_owner":prep,"repo":None,"issue":40,"public_issue":39,"target_year":2026,"target_week":52,"time":types.SimpleNamespace(time=now),"datetime":datetime,"timezone":timezone,"value":copy.deepcopy(value),"quarantine_late_daily_issuance":builder.quarantine_late_daily_issuance}
    exec(code,ns)
    self.assertEqual(calls,["prepare","clock"]);self.assertEqual(ns["generated_unix"],actual)
    self.assertIs(ns["neutral14_extension"],ext if retained else None)
    self.assertEqual(ns["value"]["forecast_freeze"]["btc_range_low"],90)
    self.assertEqual(ns["value"]["forecast_freeze"]["eth_range_low"],90)
    for a in ("BTC","ETH"):
     self.assertEqual(ns["value"]["forecast_freeze"]["daily_price_path"][a]["status"],"UNAVAILABLE" if quarantined else "PUBLISHED")
 def test_preseal_pins_before_actual_issue_and_final_evidence_identity(self):
  import ast,inspect
  tree=ast.parse(inspect.getsource(lineage.prepare_weekly_owner_extension));body=tree.body[0].body
  block=next(n for n in body if isinstance(n,ast.Try)).body
  def assigns(n,name):return isinstance(n,ast.Assign) and any(isinstance(x,ast.Name) and x.id==name for x in n.targets)
  start=next(i for i,n in enumerate(block) if assigns(n,"owner_again"))
  stop=next(i for i,n in enumerate(block) if assigns(n,"binding"))
  code=compile(ast.Module(body=block[start:stop+1],type_ignores=[]),"<native preseal sequence>","exec")
  stamp=int(datetime(2026,12,21,12,0,tzinfo=timezone.utc).timestamp())
  snap="a"*40;owner={"run":1,"attempt":1,"job":2,"checkout_sha":snap,"event_head":snap}
  preview={"status":"PROSPECTIVE_INPUT_CANDIDATE_NO_ISSUE","day_evidence":[{"id":i,"snapshot_sha":snap} for i in range(29)],"provenance":{"tape_sha256":"b"*64,"source_receipt_sha256":"c"*64,"snapshot_sha":snap,"snapshot_known_ms":stamp*1000-1,"actual_cut_unix_ms":stamp*1000-1000}}
  for defect in ("none","day","tape","receipt","owner","deadline","final"):
   with self.subTest(defect=defect):
    order=[];final=copy.deepcopy(preview);final["provenance"]["actual_cut_unix_ms"]=stamp*1000
    if defect=="day":final["day_evidence"][0]["id"]=99
    if defect=="tape":final["provenance"]["tape_sha256"]="d"*64
    if defect=="receipt":final["provenance"]["source_receipt_sha256"]="e"*64
    if defect=="final":final={"status":"UNAVAILABLE_14D_ONLY"}
    def recheck(get):order.append("owner");return dict(owner,job=3) if defect=="owner" else owner
    def allocate():order.append("allocate")
    def pins(git,evidence,**kwargs):order.append("pins");self.assertEqual(evidence,preview["day_evidence"]);return ("source",),("owner",)
    def clock():order.append("clock");return stamp+0.5
    def finalize(*args,**kwargs):order.append("final");self.assertEqual(kwargs["issued_at"].timestamp(),stamp);return final
    def bind(*args):order.append("binding");return {"snapshot_sha":snap}
    ns={"transport":types.SimpleNamespace(verify_live_owner=recheck),"get":types.SimpleNamespace(_deadline=0 if defect=="deadline" else 10),"owner":owner,"allocation":allocate,"capture_preseal_pins":pins,"git":None,"preview":preview,"target_year":2026,"target_week":52,"time":types.SimpleNamespace(time=clock,monotonic_ns=lambda:1),"datetime":datetime,"timezone":timezone,"window":types.SimpleNamespace(completed_utc=datetime.fromtimestamp(stamp-1,timezone.utc)),"attestation":types.SimpleNamespace(prepare_neutral14_prospective_candidate=finalize,_canonical=issuer._canonical),"day_inputs":None,"snapshot":snap,"independent_source_binding":bind,"need":lineage.need}
    if defect=="none":
     exec(code,ns);self.assertEqual(order,["owner","allocate","pins","clock","final","binding"]);self.assertEqual(ns["source_pins"],("source",));self.assertEqual(ns["owner_pins"],("owner",))
    else:
     expected={"owner":"OWNER_NATIVE_CONTEXT_MOVED","deadline":"SOURCE_PROSPECTIVE_TOTAL_DEADLINE","final":"SOURCE_FINAL_NOT_QUALIFIED"}.get(defect,"SOURCE_FINAL_PRESEAL_EVIDENCE_MOVED")
     with self.assertRaisesRegex(lineage.LineageError,expected):exec(code,ns)
     self.assertNotIn("binding",order)
 def test_native_bounded_git_worker_rejects_nonread_commands_before_spawn(self):
  prefix=("git","--no-optional-locks","-c","protocol.allow=never","-C","/nonexistent/synthetic-only")
  sha="a"*40
  bad=(("python","-c","print(1)"),prefix+("push","origin","HEAD:main"),prefix+("remote","set-url","origin","https://example.invalid"),prefix+("rev-parse","--verify","--exec=invalid"),prefix+("show",sha+":../outside"),prefix+("log","--ext-diff",sha),prefix+("ls-tree",sha,"--","/outside"),prefix+("cat-file","blob","\x00"),prefix+("diff-tree","--no-commit-id","--name-only","--ext-diff","-r",sha),("git","--no-optional-locks","-c","protocol.allow=always","-C","/synthetic","remote","get-url","origin"))
  for argv in bad:
   with self.subTest(argv=argv),patch.object(subprocess,"Popen",side_effect=AssertionError("invalid command spawned")) as spawn:
    with self.assertRaisesRegex(transport.NativeEvidenceError,"NATIVE_WORKER_COMMAND"):
     transport.run_bounded_owner_worker(argv,deadline_ns=time.monotonic_ns()+1_000_000_000)
    spawn.assert_not_called()
  with patch.object(subprocess,"Popen",side_effect=AssertionError("expired command spawned")) as spawn:
   with self.assertRaisesRegex(transport.NativeEvidenceError,"NATIVE_DEADLINE"):
    transport.run_bounded_owner_worker(prefix+("remote","get-url","origin"),deadline_ns=time.monotonic_ns()-1)
   spawn.assert_not_called()
  with tempfile.TemporaryDirectory() as td:
   subprocess.run(["git","init","-q",td],check=True,capture_output=True,stdin=subprocess.DEVNULL)
   argv=prefix[:5]+(td,"rev-parse","--is-shallow-repository")
   self.assertEqual(transport.run_bounded_owner_worker(argv,deadline_ns=time.monotonic_ns()+5_000_000_000),b"false\n")
   with self.assertRaisesRegex(transport.NativeEvidenceError,"NATIVE_WORKER_OUTPUT_LIMIT"):
    transport.run_bounded_owner_worker(argv,deadline_ns=time.monotonic_ns()+5_000_000_000,max_output_bytes=1)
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

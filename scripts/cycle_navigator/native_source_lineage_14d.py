"""Detached native 14D 29-day lineage assembly; no publisher/credential acquisition."""
from datetime import datetime,timezone,timedelta
from dataclasses import dataclass
import re,hashlib,time
from scripts.cycle_navigator import native_source_reader_14d as transport
from scripts.cycle_navigator import price_input_attestation as attestation
REPO=transport.REPO
COLLECTOR="scripts/daily_capture/build_hourly_sequence.py"
INTRADAY=".github/actions/intraday-execution/action.yml"
ROOT="03_DAILY_CAPTURE_LOGS/hourly/"
HEX=re.compile(r"[a-f0-9]{40}")
MANIFEST=re.compile(ROOT+r"runs/\d{4}/\d{2}/\d{2}/\d{6}_HOURLY_SEQUENCE_\d{8}T\d{6}Z_[a-f0-9]{12}\.json")
class LineageError(RuntimeError):pass
def need(test,reason):
 if not test:raise LineageError(reason)
def sha(b):return hashlib.sha256(b).hexdigest()
def blob_id(b):return hashlib.sha1(f"blob {len(b)}\0".encode()+b).hexdigest()
def csv_paths(issued_at):
 need(isinstance(issued_at,datetime) and issued_at.utcoffset()==timedelta(0),"SOURCE_UTC_CUT_REQUIRED")
 end=issued_at.replace(minute=0,second=0,microsecond=0)
 paths=sorted({(end-timedelta(hours=h)).strftime(ROOT+"%Y/%m/%Y-%m-%d.csv") for h in range(1,674)})
 need(len(paths)==29,"SOURCE_DAY_CENSUS")
 return paths
class GitSnapshot:
 """Actual local native Git read-only, no lazy fetch or network, exact pinned main."""
 def __init__(self,repo,snapshot,deadline_ns):
  need(isinstance(snapshot,str) and HEX.fullmatch(snapshot),"SOURCE_SNAPSHOT_INVALID")
  self.repo=str(repo);self.snapshot=snapshot;self.deadline_ns=deadline_ns
  need(self.git("rev-parse","--is-shallow-repository")=="false" and self.git("rev-parse","--verify","HEAD^{commit}")==snapshot,"SOURCE_SNAPSHOT_LOCAL_MISMATCH")
  need(self.git("remote","get-url","origin") in ("https://github.com/"+REPO,"https://github.com/"+REPO+".git"),"SOURCE_GIT_REMOTE")
 def raw(self,*args,limit=1_000_000):
  # Fixed typed local Git commands; prevent any remote lazy-fetch.
  return transport.run_bounded_owner_worker(("git","--no-optional-locks","-c","protocol.allow=never","-C",self.repo,*args),deadline_ns=self.deadline_ns,max_output_bytes=limit)
 def git(self,*args,limit=1_000_000):
  try:return self.raw(*args,limit=limit).decode("utf-8").strip()
  except UnicodeError:raise LineageError("SOURCE_GIT_ENCODING") from None
 def entry(self,ref,path,limit=1_000_000):
  need(isinstance(ref,str) and HEX.fullmatch(ref) and isinstance(path,str) and path and not path.startswith("-") and "\n" not in path,"SOURCE_GIT_REF_PATH")
  row=self.git("ls-tree",ref,"--",path)
  m=re.fullmatch(r"100(?:644|755) blob ([a-f0-9]{40})\t"+re.escape(path),row)
  need(m is not None,"SOURCE_BLOB_ENTRY")
  size=self.git("cat-file","-s",m[1]);need(size.isascii() and size.isdigit() and 0<int(size)<=limit,"SOURCE_BLOB_SIZE")
  raw=self.raw("cat-file","blob",m[1],limit=limit)
  need(len(raw)==int(size) and blob_id(raw)==m[1],"SOURCE_BLOB_HASH")
  return m[1],raw
 def last_touch(self,path):
  ref=self.git("log","--first-parent","--full-history","-1","--format=%H",self.snapshot,"--",path)
  need(HEX.fullmatch(ref),"SOURCE_LAST_TOUCH_UNKNOWN");return ref
 def subject(self,ref):return self.git("show","-s","--format=%s",ref)
 def changes(self,ref):
  parents=self.git("rev-list","--parents","-n","1",ref).split()
  need(len(parents)==2 and parents[0]==ref and HEX.fullmatch(parents[1]),"SOURCE_COMMIT_NOT_LINEAR")
  self.raw("merge-base","--is-ancestor",ref,self.snapshot)
  rows=self.git("diff-tree","--no-commit-id","--name-status","--no-renames","-r",ref,limit=2_000_000).splitlines()
  pairs=[x.split("\t") for x in rows]
  need(all(len(x)==2 and x[0] in ("A","M","D") and re.fullmatch(r"[A-Za-z0-9_./-]+",x[1]) for x in pairs),"SOURCE_COMMIT_PATH_CENSUS")
  need(len({x[1] for x in pairs})==len(pairs),"SOURCE_COMMIT_PATH_DUPLICATE")
  return tuple((x[0],x[1]) for x in pairs)
 def sibling(self,run_id,source_commit):
  need(type(run_id) is int and run_id>0,"SOURCE_RUN_ID")
  title=f"learning: intraday execution {run_id}"
  rows=self.git("log","--first-parent","--format=%H%x09%s","--grep=^"+title+"$",self.snapshot,limit=1_000_000).splitlines()
  refs=[]
  for row in rows:
   parts=row.split("\t")
   need(len(parts)==2 and HEX.fullmatch(parts[0]) and parts[1]==title,"SOURCE_SIBLING_HISTORY")
   refs.append(parts[0])
  need(len(refs)<=1,"SOURCE_SIBLING_DUPLICATE_COMMIT")
  if not refs:return None,()
  ref=refs[0];self.raw("merge-base","--is-ancestor",source_commit,ref)
  paths=tuple(p for _,p in self.changes(ref));need(paths and all(p.startswith("04_MARKET_LEARNING/intraday_execution/") for p in paths),"SOURCE_SIBLING_SCOPE")
  return ref,paths
@dataclass(frozen=True)
class DayPin:
 csv_path:str
 csv_blob:str
 csv_bytes:bytes
 manifest_path:str
 manifest_blob:str
 manifest_bytes:bytes
 commit_sha:str
 subject:str
 run_id:int
 snapshot:str
def select_day(git,path):
 """Unique same-commit manifest; snapshot bytes must still be original."""
 need(re.fullmatch(ROOT+r"\d{4}/\d{2}/\d{4}-\d{2}-\d{2}\.csv",path),"SOURCE_CSV_PATH")
 snap_blob,snap_bytes=git.entry(git.snapshot,path)
 commit=git.last_touch(path)
 subject=git.subject(commit);m=re.fullmatch(r"data: materialize hourly sequence ([1-9]\d*)",subject)
 need(m is not None,"SOURCE_COMMIT_SUBJECT")
 changed=git.changes(commit);need(all(p.startswith(ROOT) for _,p in changed),"SOURCE_COMMIT_SCOPE");need(sum(p==path and status in ("A","M") for status,p in changed)==1,"SOURCE_CSV_NOT_CHANGED")
 old_blob,old_bytes=git.entry(commit,path)
 need(old_blob==snap_blob and old_bytes==snap_bytes,"SOURCE_CSV_VINTAGE_CHANGED")
 manifest_changes=[(status,p) for status,p in changed if p.startswith(ROOT+"runs/")]
 need(all(status=="A" and MANIFEST.fullmatch(p) for status,p in manifest_changes),"SOURCE_MANIFEST_NOT_NEW")
 manifests=[p for _,p in manifest_changes]
 need(0<len(manifests)<=8 and len(set(manifests))==len(manifests),"SOURCE_MANIFEST_CENSUS")
 logical="HOURLY_SEQUENCE_ROOT/"+path[len(ROOT):];match=[]
 for p in manifests:
  mb,raw=git.entry(commit,p);man=transport.strict_json(raw)
  need(isinstance(man.get("retrieved_at_utc"),str) and isinstance(man.get("run_id"),str),"SOURCE_MANIFEST_ID")
  stamp=transport.utc(man["retrieved_at_utc"])
  need(p==stamp.strftime(ROOT+"runs/%Y/%m/%d/%H%M%S_")+man["run_id"]+".json","SOURCE_MANIFEST_PATH_ID")
  matches=[r for r in man.get("permanent_output_receipts",[]) if type(r) is dict and r.get("logical_path")==logical]
  if matches:
   need(len(matches)==1 and path in man.get("permanent_outputs",[]) and type(matches[0].get("bytes")) is int and matches[0]["bytes"]==len(old_bytes) and matches[0].get("raw_payload_sha256")==sha(old_bytes),"SOURCE_MANIFEST_RECEIPT_CONFLICT")
   current_mb,current=git.entry(git.snapshot,p);need(current_mb==mb and current==raw,"SOURCE_MANIFEST_VINTAGE_CHANGED")
   match.append((p,mb,raw))
 need(len(match)==1,"SOURCE_MANIFEST_NOT_UNIQUE")
 p,mb,raw=match[0]
 return DayPin(path,old_blob,old_bytes,p,mb,raw,commit,subject,int(m[1]),git.snapshot)
def _step_records(job):
 rows=job.get("steps");need(type(rows) is list and all(type(s) is dict and isinstance(s.get("name"),str) and isinstance(s.get("conclusion"),str) for s in rows),"SOURCE_NATIVE_STEP_CENSUS")
 return [(s["name"],s["conclusion"],s.get("completed_at")) for s in rows]
def _scope_log(raw,job,step):
 start,end=transport._step(job,step)
 lines=[]
 for line in raw.decode("utf-8").splitlines():
  m=re.fullmatch(r"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,9})?Z) (.*)",line)
  if m and start<=transport.utc(m[1])<=end:lines.append((transport.utc(m[1]),re.sub(r"\x1b\[[0-9;]*m","",m[2])))
 return lines
def sibling_evidence(git,intr,source_commit,run_id,get):
 sibling_commit,paths=git.sibling(run_id,source_commit)
 steps=_step_records(intr);commit_steps=[s for s in steps if s[0]=="Commit prospective observations"]
 need(len(commit_steps)==1,"SOURCE_SIBLING_STEP")
 if intr["conclusion"]=="cancelled":
  need(commit_steps[0][1]=="skipped" and sibling_commit is None and not paths,"SOURCE_SIBLING_CANCELLED_CONFLICT")
  return ()
 need(intr["conclusion"]=="success" and commit_steps[0][1]=="success","SOURCE_SIBLING_STEP")
 raw=get.logs(intr["id"]).value
 co=_scope_log(raw,intr,"Run actions/checkout@v4")
 ix=[i for i,(_,s) in enumerate(co) if s=="[command]/usr/bin/git log -1 --format=%H"]
 need(len(ix)==1 and ix[0]+1<len(co) and co[ix[0]+1][1]==source_commit,"SOURCE_SIBLING_CHECKOUT")
 scoped=_scope_log(raw,intr,"Commit prospective observations")
 pushes=[(t,m[1],m[2]) for t,s in scoped if (m:=re.fullmatch(r"\s+([a-f0-9]{7,40})\.\.([a-f0-9]{7,40})\s+HEAD -> main",s))]
 commits=[(t,m[1],m[2],m[3]) for t,s in scoped if (m:=re.fullmatch(r"\[(main|detached HEAD) ([a-f0-9]{7,40})\] (.+)",s))]
 if sibling_commit is None:
  # The admitted workflow has no authenticated no-op marker. Absence of log
  # output is not proof of no staged change or complete native log custody.
  raise LineageError("SOURCE_SIBLING_NOOP_UNPROVED")
 else:
  need(len(pushes)==1 and sibling_commit.startswith(pushes[0][2]) and len(commits)==1 and commits[0][3]=="learning: intraday execution "+str(run_id) and commits[0][0]<pushes[0][0] and len([t for t,s in scoped if t>pushes[0][0] and re.fullmatch(r" \* branch\s+main\s+-> FETCH_HEAD",s)])==1,"SOURCE_SIBLING_PUSH_READBACK")
  parents=git.git("rev-list","--parents","-n","1",sibling_commit).split()
  need(len(parents)==2 and parents[0]==sibling_commit and HEX.fullmatch(parents[1]) and parents[1].startswith(pushes[0][1]),"SOURCE_SIBLING_PUSH_PARENT_UNPROVED")
  # Checkout is a detached native SHA. A successful rebase can change the
  # printed pre-push commit SHA; bind that transition to exact step evidence.
  # GitSnapshot.sibling independently binds the final pushed title, ancestry
  # and path scope. Do not treat the pre-rebase marker as a final Git object.
  if not sibling_commit.startswith(commits[0][2]):
   label="detached HEAD" if commits[0][1]=="detached HEAD" else "refs/heads/main"
   need(len([t for t,s in scoped if commits[0][0]<t<pushes[0][0] and s=="Successfully rebased and updated "+label+"."])==1,"SOURCE_SIBLING_REBASE_UNPROVED")
 return paths
def artifact_evidence(get,run,creation):
 rows=get.artifacts(run["id"]).value
 desired=[r for r in rows if r.get("name")==creation["name"]]
 need(len(desired)<=1,"SOURCE_ARTIFACT_NAME_DUPLICATE")
 if not desired:
  need(datetime.now(timezone.utc)>=transport.utc(creation["created_at"])+timedelta(days=14,seconds=1),"SOURCE_ARTIFACT_NOT_AVAILABLE")
  return (),None,{"state":"RETENTION_ELAPSED_NO_LISTED_ARTIFACT"}
 meta=desired[0]
 need(type(meta.get("id")) is int and meta["id"]==creation["id"] and type(meta.get("size_in_bytes")) is int and meta["size_in_bytes"]==creation["bytes"] and meta.get("digest")=="sha256:"+creation["sha256"] and meta["workflow_run"].get("id")==run["id"] and meta["workflow_run"].get("head_sha")==run["head"] and type(meta.get("expired")) is bool,"SOURCE_ARTIFACT_METADATA_CONFLICT")
 if meta["expired"]:
  need(datetime.now(timezone.utc)>=transport.utc(creation["created_at"])+timedelta(days=14,seconds=1),"SOURCE_ARTIFACT_PREMATURE_EXPIRY")
  return (),None,{"state":"RETENTION_ELAPSED_LISTED_EXPIRED","metadata_sha256":sha(json_bytes(meta))}
 raw=get.artifact_zip(meta["id"]).value
 need(isinstance(raw,bytes) and len(raw)==creation["bytes"] and sha(raw)==creation["sha256"],"SOURCE_ARTIFACT_BYTES")
 return (meta,),raw,{"state":"RAW_ZIP_VERIFIED","metadata_sha256":sha(json_bytes(meta))}
def json_bytes(value):
 import json
 return json.dumps(value,sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False).encode()
def assemble_day(git,pin,get):
 r=get.attempt(pin.run_id,1).value;j=get.jobs(pin.run_id,1,r["head_sha"]).value
 run,seq,intr,notify=transport.source_graph(r,j)
 logs=get.logs(seq["id"]).value
 receipt=transport.parse_native_source_log(logs,job=seq,run_id=pin.run_id,commit_sha=pin.commit_sha)
 checkout=receipt["checkout"]
 event_wf,event_bytes=git.entry(run["head"],transport.SOURCE)
 cwf,cwf_bytes=git.entry(checkout,transport.SOURCE)
 collector,collector_bytes=git.entry(checkout,COLLECTOR)
 action,action_bytes=git.entry(checkout,INTRADAY)
 # Sibling checked-out source commit's action must still match the approved source implementation.
 source_action,source_action_bytes=git.entry(pin.commit_sha,INTRADAY)
 need(source_action==action and source_action_bytes==action_bytes,"SOURCE_SIBLING_CODE_DRIFT")
 sibling_paths=sibling_evidence(git,intr,pin.commit_sha,pin.run_id,get)
 md,raw,custody=artifact_evidence(get,run,receipt["artifact_creation"])
 pairs=((pin.csv_path,pin.csv_blob),(pin.manifest_path,pin.manifest_blob))
 native_jobs=tuple({**x,"steps":_step_records(x)} for x in j)
 observed=datetime.now(timezone.utc)
 n=attestation.Neutral14NativeRead(checkout_sha=checkout,checkout_log_excerpt=receipt["checkout_log_excerpt"],event_workflow_bytes=event_bytes,checkout_workflow_bytes=cwf_bytes,collector_bytes=collector_bytes,intraday_action_bytes=action_bytes,event_workflow_sha=event_wf,checkout_workflow_sha=cwf,collector_sha=collector,intraday_action_sha=action,native_jobs=native_jobs,source_commit_sha=pin.commit_sha,source_commit_files=pairs,source_snapshot_sha=pin.snapshot,source_snapshot_files=pairs,artifact_creation=receipt["artifact_creation"],artifact_metadata=tuple(md),artifact_zip=raw,observed_at=observed,sibling_changed_paths=tuple(sibling_paths))
 expected={"snapshot_sha":pin.snapshot,"csv_path":pin.csv_path,"csv_blob_sha":pin.csv_blob,"manifest_path":pin.manifest_path,"manifest_blob_sha":pin.manifest_blob,"commit_sha":pin.commit_sha,"commit_subject":pin.subject}
 return (pin.csv_bytes,pin.manifest_bytes,expected,run,seq,receipt["readback"],n),{"source_log_sha256":sha(logs),"custody":custody}
def collect_daily_inputs(git,get,issued_at):
 """Exact complete 29 days, no fallbacks. Called inside bounded native reader."""
 rows=[];receipts=[]
 for path in csv_paths(issued_at):
  pin=select_day(git,path)
  row,receipt=assemble_day(git,pin,get);rows.append(row);receipts.append(receipt)
 return rows,receipts

def independent_source_binding(candidate,snapshot,generated_unix):
 """Hash the already validated rows/day evidence independently of mutable proof labels.
 No issuance contract or owner authority is constructed by this pure function."""
 import json
 need(candidate.get("status")=="PROSPECTIVE_INPUT_CANDIDATE_NO_ISSUE" and type(generated_unix) is int and generated_unix>0,"SOURCE_PROSPECTIVE_REQUIRED")
 rows=candidate.get("rows");aggregate=candidate.get("day_evidence");prov=candidate.get("provenance")
 need(type(rows) is list and type(aggregate) is list and len(rows)==1346 and len(aggregate)==29 and type(prov) is dict,"SOURCE_PROSPECTIVE_SHAPE")
 end=(generated_unix//3600)*3600000
 expected=[(t,s) for t in range(end-673*3600000,end,3600000) for s in ("BTCUSDT","ETHUSDT")]
 need([(r["open_ms"],r["symbol"]) for r in rows]==expected,"SOURCE_PAIRED_GRID")
 need(len({e["csv_path"] for e in aggregate})==29 and all(e["snapshot_sha"]==snapshot and type(e["known_ms"]) is int and e["known_ms"]<=generated_unix*1000 for e in aggregate),"SOURCE_SNAPSHOT_BINDING")
 def canon(x):return (json.dumps(x,sort_keys=True,separators=(",",":"),allow_nan=False)+"\n").encode()
 latest=max(aggregate,key=lambda x:x["known_ms"])
 binding={"tape_sha256":sha(canon(rows)),"original_receipt_sha256":sha(canon(sorted(aggregate,key=lambda x:x["csv_path"]))),"snapshot_sha":snapshot,"run_id":latest["run_id"],"run_attempt":latest["run_attempt"],"snapshot_known_ms":latest["known_ms"]}
 need(prov.get("tape_sha256")==binding["tape_sha256"] and prov.get("source_receipt_sha256")==binding["original_receipt_sha256"] and prov.get("snapshot_sha")==snapshot and prov.get("snapshot_known_ms")==binding["snapshot_known_ms"] and prov.get("actual_cut_unix_ms")==generated_unix*1000,"SOURCE_INDEPENDENT_BINDING_MISMATCH")
 return binding
def prepare_weekly_owner_extension(repo,get,*,expected_issue,expected_public_issue,target_year,target_week):
 """Detached future existing-builder seam. Requires genuine native current owner runtime.
 Does not write/activate/publish; failure leaves the independent 7D lane unchanged.
 All owner allocation is rederived locally. Caller cannot submit source/owner receipts.
 Workflow integration and last-look are still absent."""
 import os
 from pathlib import Path
 try:
  need(type(get) is transport.NativeGET,"OWNER_NATIVE_TRANSPORT_REQUIRED")
  need(all(type(v) is int and v>0 for v in (expected_issue,expected_public_issue,target_year,target_week)),"OWNER_ALLOCATION_ID")
  from scripts.cycle_navigator import build_weekly_cycle_navigator as weekly
  from scripts.cycle_navigator.weekly_offline_issuer import propose_neutral_14d
  need(Path(repo).resolve()==Path(os.environ.get("GITHUB_WORKSPACE","")).resolve(),"OWNER_LOCAL_REPO")
  owner=transport.verify_live_owner(get)
  snapshot=owner["checkout_sha"]
  git=GitSnapshot(repo,snapshot,get._deadline)
  def allocation():
   prev,_,_=weekly.latest_previous_cn(Path(repo));pub=max(weekly.latest_published_public_issue(Path(repo)),weekly.latest_site_public_issue(Path(repo)))
   mm=weekly.read_json(Path(repo)/"research/api_agent/outputs/weekly/LATEST_MASTER_MONDAY_DELIVERY_POINTER.json")
   ty,tw=weekly.next_iso_week(int(mm["iso_year"]),int(mm["iso_week"]))
   need((prev+1,pub+1,ty,tw)==(expected_issue,expected_public_issue,target_year,target_week),"OWNER_ALLOCATION_MOVED")
   need(not (Path(repo)/f"05_CYCLE_NAVIGATOR/weekly/{ty}/W{tw:02d}/CYCLE_NAVIGATOR_FORECAST_FREEZE.json").exists(),"OWNER_ORIGINAL_ALREADY_FROZEN")
   return prev,pub
  allocation();batch_receipts=[]
  def read_batch(deadline):
   need(time.monotonic_ns()<min(deadline,get._deadline),"SOURCE_PROSPECTIVE_TOTAL_DEADLINE")
   issued_slot=datetime.now(timezone.utc)
   values,receipts=collect_daily_inputs(git,get,issued_slot)
   batch_receipts.extend(receipts)
   return values,snapshot
  day_inputs,window,observed_snapshot=attestation.measure_neutral14_read_only_batch(read_batch)
  need(observed_snapshot==snapshot,"SOURCE_SNAPSHOT_MOVED")
  preview=attestation.prepare_neutral14_prospective_candidate(day_inputs,window=window,issued_at=datetime.now(timezone.utc),snapshot_sha=snapshot)
  need(preview.get("status")=="PROSPECTIVE_INPUT_CANDIDATE_NO_ISSUE","SOURCE_PREVIEW_NOT_QUALIFIED")
  # Actual current native owner and main read are completed before the real issue clock.
  owner_again=transport.verify_live_owner(get)
  need(all(owner_again[k]==owner[k] for k in ("run","attempt","job","checkout_sha","event_head")),"OWNER_NATIVE_CONTEXT_MOVED")
  allocation()
  # Bind all exact source and owner pins before sampling the issue clock.
  # The final revalidation below must reproduce the preseal evidence.
  source_pins,owner_pins=capture_preseal_pins(git,preview["day_evidence"],target_year=target_year,target_week=target_week)
  now=int(time.time())
  if datetime.fromtimestamp(now,timezone.utc)<window.completed_utc:
   wait=max(0.0,math_ceil_timestamp(window.completed_utc)-time.time())
   need(wait<=1.0 and time.monotonic_ns()+int(wait*1e9)<get._deadline,"SOURCE_FINAL_CLOCK")
   time.sleep(wait);now=int(time.time())
  need(time.monotonic_ns()<get._deadline,"SOURCE_PROSPECTIVE_TOTAL_DEADLINE")
  final=attestation.prepare_neutral14_prospective_candidate(day_inputs,window=window,issued_at=datetime.fromtimestamp(now,timezone.utc),snapshot_sha=snapshot)
  need(final.get("status")=="PROSPECTIVE_INPUT_CANDIDATE_NO_ISSUE","SOURCE_FINAL_NOT_QUALIFIED")
  need(attestation._canonical(final["day_evidence"])==attestation._canonical(preview["day_evidence"])
       and all(final["provenance"][k]==preview["provenance"][k] for k in ("tape_sha256","source_receipt_sha256","snapshot_sha","snapshot_known_ms")),"SOURCE_FINAL_PRESEAL_EVIDENCE_MOVED")
  binding=independent_source_binding(final,snapshot,now)
  # This is derived from actual original native owner/read evidence, not a relabelled replay receipt.
  proof={"contract":"CN_NC_VOL50_PIT_INPUT_RECEIPT_v1","cut_unix_ms":now*1000,**binding}
  candidate=propose_neutral_14d(final["rows"],proof,expected_binding=binding,generated_unix=now,machine_issue_number=expected_issue)
  need(candidate.get("status")=="SOURCE_BOUND_CANDIDATE","SOURCE_OWNER_CANDIDATE_UNAVAILABLE")
  need(time.monotonic_ns()<get._deadline,"SOURCE_PROSPECTIVE_TOTAL_DEADLINE")
  observation={"contract":"CN_NEUTRAL14_NATIVE_ORIGINAL_PREFLIGHT_v1","source_class":attestation.NEUTRAL14_DURABLE_SOURCE_CLASS,"machine_issue_number":expected_issue,"generated_unix":now,"source_proof":proof,"expected_binding":binding,"rows":final["rows"],"owner_observation":owner_again,"source_read_provenance":final["provenance"],"acquisition_receipts":batch_receipts,"preseal_source_pins":source_pins,"preseal_owner_pins":owner_pins}
  # Existing caller seals all six files atomically through its own original package assembly.
  # Never persist this observation independently; immutable first-main binder still required.
  return {"status":"OWNER_CANDIDATE_PRESEAL_NO_RELEASE","generated_unix":now,"candidate":candidate,"source_observation":observation}
 except (LineageError,transport.NativeEvidenceError,attestation.PriceEvidenceError,ValueError,TypeError,KeyError,AttributeError,OSError,ImportError) as exc:
  reason=str(exc)
  return {"status":"UNAVAILABLE_14D_ONLY","reason":reason if re.fullmatch(r"[A-Z0-9_]+",reason) else "SOURCE_OWNER_UNAVAILABLE"}
def math_ceil_timestamp(dt):
 import math
 return math.ceil(dt.timestamp())

@dataclass(frozen=True)
class CompleteVariant:
 commit:str
 parent:str
 tree:str
 output_blobs:tuple
 anchor_path:str|None=None

def read_variant(git,commit,expected_parent,output_paths):
 """An unpublished complete commit, exact parent/tree/output manifest."""
 need(isinstance(commit,str) and HEX.fullmatch(commit) and isinstance(expected_parent,str) and HEX.fullmatch(expected_parent),"VARIANT_ID")
 parents=git.git("rev-list","--parents","-n","1",commit).split()
 need(parents==[commit,expected_parent],"VARIANT_PARENT")
 tree=git.git("rev-parse",commit+"^{tree}");need(HEX.fullmatch(tree),"VARIANT_TREE")
 paths=tuple(sorted(output_paths))
 need(paths and len(set(paths))==len(paths),"VARIANT_OUTPUT_CENSUS")
 pins=[]
 for path in paths:
  row=git.git("ls-tree",commit,"--",path)
  m=re.fullmatch(r"100(?:644|755) blob ([a-f0-9]{40})\t"+re.escape(path),row)
  need(m is not None,"VARIANT_OUTPUT_MISSING")
  pins.append((path,m[1]))
 anchor=None
 if "04_MARKET_LEARNING/handlekompas/strategic/LATEST_STRATEGIC_COMPASS.json" in paths:
  anchor=_bound_strategic_anchor(lambda path:git.git("show",commit+":"+path),paths)
 return CompleteVariant(commit,expected_parent,tree,tuple(pins),anchor)

def read_native_tree_pin(git,ref,path,*,allow_absent=False):
 """Exact tree/blob mode+type+object at authenticated immutable native ref."""
 need(isinstance(ref,str) and HEX.fullmatch(ref) and isinstance(path,str) and re.fullmatch(r"[A-Za-z0-9_./-]+",path) and ".." not in path.split("/"),"LASTLOOK_PATH")
 raw=git.git("ls-tree",ref,"--",path)
 if not raw:
  need(allow_absent,"LASTLOOK_PIN_MISSING");return None
 m=re.fullmatch(r"(040000|100644|100755) (tree|blob) ([a-f0-9]{40})\t"+re.escape(path),raw)
 need(m is not None and ((m[1]=="040000")==(m[2]=="tree")),"LASTLOOK_PIN_SHAPE")
 return (m[1],m[2],m[3])

def choose_complete_variant(git,*,native_main_sha,source_pins,owner_pins,baseline,candidate):
 """Pure read-only complete-commit selection. Never changes ref or authorizes push.
 Source drift => retain exact full original 7D commit; owner drift => neither
 may overwrite a concurrently issued week. No selective JSON reversal.
 """
 need(type(baseline) is CompleteVariant and type(candidate) is CompleteVariant and baseline.parent==candidate.parent and baseline.commit!=candidate.commit and {("STRATEGIC_ANCHOR" if p==baseline.anchor_path else p) for p,_ in baseline.output_blobs}=={("STRATEGIC_ANCHOR" if p==candidate.anchor_path else p) for p,_ in candidate.output_blobs},"VARIANT_PAIR")
 need(type(source_pins) is tuple and type(owner_pins) is tuple and source_pins and owner_pins and len(dict(source_pins))==len(source_pins) and len(dict(owner_pins))==len(owner_pins) and not (set(dict(source_pins))&set(dict(owner_pins))),"LASTLOOK_CENSUS")
 def changed(pins):
  return [p for p,expected in pins if read_native_tree_pin(git,native_main_sha,p,allow_absent=True)!=expected]
 owner_changed=changed(owner_pins)
 if owner_changed:return {"status":"HOLD_OWNER_MOVED_NO_PUSH","paths":owner_changed}
 source_changed=changed(source_pins)
 if source_changed:return {"status":"SELECT_COMPLETE_7D_NO_PUSH_AUTHORITY","commit":baseline.commit,"paths":source_changed}
 return {"status":"SELECT_COMPLETE_14D_NO_PUSH_AUTHORITY","commit":candidate.commit}

def verify_rebased_complete_variant(git,*,current_native_main,rebased_head,selected):
 """After an authorized normal local rebase, check exact output bytes and no
 different parent. Prepush caller must re-read native main AND last-look.
 """
 expected_paths=sorted(p for p,_ in selected.output_blobs)
 actual_paths=git.git("diff-tree","--no-commit-id","--name-only","--no-renames","-r",rebased_head).splitlines()
 need(len(set(actual_paths))==len(actual_paths) and sorted(actual_paths)==expected_paths,"VARIANT_REBASE_PATH_CENSUS")
 observed=read_variant(git,rebased_head,current_native_main,expected_paths)
 need(observed.output_blobs==selected.output_blobs,"VARIANT_REBASE_OUTPUT_CHANGED")
 return {"status":"REBASED_COMPLETE_OUTPUTS_MATCH_NO_PUSH_AUTHORITY","head":rebased_head,"parent":current_native_main}

def capture_preseal_pins(git,aggregate,*,target_year,target_week):
 """Derive complete source and owner pin sets from native immutable snapshot.
 The future finalizer must re-read every pin before each normal push attempt.
 """
 need(type(aggregate) is list and len(aggregate)==29,"LASTLOOK_SOURCE_CENSUS")
 source=[]
 for e in aggregate:
  need(type(e) is dict and e.get("snapshot_sha")==git.snapshot,"LASTLOOK_SOURCE_SNAPSHOT")
  csv=e.get("csv_path");manifest=e.get("manifest_path")
  need(isinstance(csv,str) and re.fullmatch(ROOT+r"\d{4}/\d{2}/\d{4}-\d{2}-\d{2}\.csv",csv) and isinstance(manifest,str) and MANIFEST.fullmatch(manifest),"LASTLOOK_SOURCE_PATH")
  for path,sha_key in ((csv,"csv_blob_sha"),(manifest,"manifest_blob_sha")):
   pin=read_native_tree_pin(git,git.snapshot,path)
   need(pin[1]=="blob" and pin[2]==e.get(sha_key),"LASTLOOK_SOURCE_BLOB_MISMATCH")
   source.append((path,pin))
 need(len(source)==58 and len(dict(source))==58,"LASTLOOK_SOURCE_DUPLICATE")
 owner=capture_owner_pins(git,target_year=target_year,target_week=target_week)
 return tuple(sorted(source)),owner

def capture_owner_pins(git,*,target_year,target_week):
 """Native original issue owner/code/target pin set, independent of 14D data."""
 cnptr="05_CYCLE_NAVIGATOR/LATEST_CYCLE_NAVIGATOR_POINTER.json"
 mmptr="research/api_agent/outputs/weekly/LATEST_MASTER_MONDAY_DELIVERY_POINTER.json"
 prev=transport.strict_json(git.entry(git.snapshot,cnptr)[1]);mm=transport.strict_json(git.entry(git.snapshot,mmptr)[1])
 prevdir=prev.get("week_dir");need(isinstance(prevdir,str) and re.fullmatch(r"05_CYCLE_NAVIGATOR/weekly/\d{4}/W\d{2}",prevdir),"LASTLOOK_PREVIOUS_WEEK")
 need(all(type(mm.get(k)) is int for k in ("iso_year","iso_week")),"LASTLOOK_MM_ID")
 mmdir=f'research/api_agent/outputs/weekly/{mm["iso_year"]}/W{mm["iso_week"]:02d}'
 target=f"05_CYCLE_NAVIGATOR/weekly/{target_year}/W{target_week:02d}"
 need(target!=prevdir,"LASTLOOK_TARGET_ID")
 owner_paths={cnptr,mmptr,"05_CYCLE_NAVIGATOR/public_series/CN_PUBLIC_SERIES_INDEX.json","05_CYCLE_NAVIGATOR/published",prevdir+"/CYCLE_NAVIGATOR_MACHINE_PACKAGE.json",prevdir+"/CYCLE_NAVIGATOR_FORECAST_FREEZE.json","scripts/cycle_navigator","scripts/orchestration","scripts/learning/strategic_compass.py",transport.OWNER}
 owner_paths|={mmdir+"/"+n for n in ("MASTER_MONDAY_MACHINE_PACKAGE.json","MASTER_MONDAY_REPORT.md","MASTER_MONDAY_CALIBRATION_SCORECARD.json","MASTER_MONDAY_OPERATIONAL_TRANSLATION.json","MASTER_MONDAY_DELIVERY_POINTER.json")}
 owner=[(p,read_native_tree_pin(git,git.snapshot,p)) for p in sorted(owner_paths)]
 # Whole target directory identity protects any pre-existing noncanonical files.
 owner.append((target,read_native_tree_pin(git,git.snapshot,target,allow_absent=True)))
 for name in ("CYCLE_NAVIGATOR_MACHINE_PACKAGE.json","CYCLE_NAVIGATOR_FORECAST_FREEZE.json","CYCLE_NAVIGATOR_SOURCE_MANIFEST.json","CYCLE_NAVIGATOR_DELIVERY_POINTER.json","CYCLE_NAVIGATOR_PUBLIC_SERIES_BINDING.json","CYCLE_NAVIGATOR_SITE_PUBLIC_FREEZE_RECEIPT.json"):
  path=target+"/"+name
  need(read_native_tree_pin(git,git.snapshot,path,allow_absent=True) is None,"LASTLOOK_TARGET_ALREADY_ISSUED")
  owner.append((path,None))
 return tuple(sorted(owner))

# Exact deterministic finalizer command blocks from reviewed existing weekly
# workflow d0038900...; execute only in a disposable candidate worktree.
FINALIZER_BLOCKS=["set -euo pipefail\nmkdir -p runtime/consumer-receipts\npython scripts/orchestration/build_framework_handoff_manifest.py \\\n  --repo-root . \\\n  --output runtime/consumer-receipts/CYCLE_NAVIGATOR_HANDOFF.json\nTARGET=$(python - <<'PY'\nimport json\nfrom pathlib import Path\nptr=json.loads(Path('05_CYCLE_NAVIGATOR/LATEST_CYCLE_NAVIGATOR_POINTER.json').read_text())\nprint(str(Path(ptr['week_dir'])/'CYCLE_NAVIGATOR_MACHINE_PACKAGE.json'))\nPY\n)\npython scripts/orchestration/consumer_receipt.py \\\n  --repo-root . \\\n  --manifest runtime/consumer-receipts/CYCLE_NAVIGATOR_HANDOFF.json \\\n  --consumer CYCLE_NAVIGATOR \\\n  --target \"$TARGET\" \\\n  --max-manifest-age-seconds 900 \\\n  --declared MASTER_MONDAY_DELIVERY_POINTER \\\n  --declared MASTER_MONDAY_MACHINE_PACKAGE \\\n  --declared MASTER_MONDAY_REPORT \\\n  --declared MASTER_MONDAY_CALIBRATION_SCORECARD \\\n  --declared MASTER_MONDAY_OPERATIONAL_TRANSLATION\npython - <<'PY'\nimport hashlib,json\nfrom pathlib import Path\ndef canonical(value): return (json.dumps(value,sort_keys=True,separators=(',',':'))+'\\n').encode()\nlatest=Path('05_CYCLE_NAVIGATOR/LATEST_CYCLE_NAVIGATOR_POINTER.json')\npointer=json.loads(latest.read_text())\nroot=Path(pointer['week_dir'])\nmachine_path=root/'CYCLE_NAVIGATOR_MACHINE_PACKAGE.json'\nmachine=json.loads(machine_path.read_text())\nreceipt=machine.get('consumer_receipt') or {}\noriginal=str(machine.get('status') or 'DEGRADED').upper()\nraw_reasons=machine.get('status_reason_codes')\nreasons=[str(reason) for reason in raw_reasons] if isinstance(raw_reasons,list) else []\nreasons=list(dict.fromkeys(reasons))\nreceipt_verified=receipt.get('consumption_state')=='VERIFIED'\nif receipt_verified:\n    reasons=[reason for reason in reasons if reason!='CONSUMER_RECEIPT_UNVERIFIED']\n    raw_uncertainties=machine.get('uncertainties')\n    if isinstance(raw_uncertainties,list):\n        machine['uncertainties']=[\n            value for value in raw_uncertainties\n            if not (\n                isinstance(value,str)\n                and 'separate verified receipt for this new Cycle Navigator handoff was not supplied' in value\n            )\n        ]\nif original=='BLOCKED':\n    effective='BLOCKED'\n    if not reasons: reasons=['LEGACY_NON_READY_CAUSE_UNAVAILABLE']\nelif original=='DEGRADED':\n    effective='DEGRADED' if reasons else ('READY' if receipt_verified else 'DEGRADED')\n    if effective=='DEGRADED' and not reasons: reasons=['LEGACY_NON_READY_CAUSE_UNAVAILABLE']\nelif receipt_verified:\n    effective='READY'\n    reasons=[]\nelse:\n    effective='DEGRADED'\n    if 'CONSUMER_RECEIPT_UNVERIFIED' not in reasons:\n        reasons.append('CONSUMER_RECEIPT_UNVERIFIED')\nmachine['status']=effective\nmachine['status_reason_codes']=reasons\nmachine_path.write_bytes(canonical(machine))\ndigest=hashlib.sha256(canonical(machine)).hexdigest()\nfor path in (root/'CYCLE_NAVIGATOR_DELIVERY_POINTER.json',latest):\n    value=json.loads(path.read_text())\n    value['status']=effective\n    value['status_reason_codes']=reasons\n    value['consumer_receipt_status']=receipt.get('status','UNAVAILABLE')\n    value['consumer_receipt_state']=receipt.get('consumption_state','UNKNOWN')\n    value['machine_package_sha256']=digest\n    path.write_bytes(canonical(value))\nPY\n","set -euo pipefail\npython scripts/learning/strategic_compass.py --repo-root . | tee runtime_strategic_compass.json\n","python - <<'PY'\nimport hashlib,json\nfrom pathlib import Path\nptr=json.loads(Path('05_CYCLE_NAVIGATOR/LATEST_CYCLE_NAVIGATOR_POINTER.json').read_text())\nroot=Path(ptr['week_dir'])\nrequired=[\n  'CYCLE_NAVIGATOR_MACHINE_PACKAGE.json',\n  'CYCLE_NAVIGATOR_SCORECARD.json',\n  'CYCLE_NAVIGATOR_FORECAST_FREEZE.json',\n  'CYCLE_NAVIGATOR_READABLE.md',\n  'CYCLE_NAVIGATOR_X_READY.md',\n  'CYCLE_NAVIGATOR_SOURCE_MANIFEST.json',\n  'CYCLE_NAVIGATOR_DELIVERY_POINTER.json',\n  'CYCLE_NAVIGATOR_API_RECEIPT.json',\n  'CYCLE_NAVIGATOR_PUBLIC_SERIES_BINDING.json',\n]\nmissing=[name for name in required if not (root/name).exists()]\nif missing: raise SystemExit('missing_cycle_navigator_artifacts:'+','.join(missing))\nmachine=json.loads((root/'CYCLE_NAVIGATOR_MACHINE_PACKAGE.json').read_text())\nfreeze=json.loads((root/'CYCLE_NAVIGATOR_FORECAST_FREEZE.json').read_text())\nreceipt=machine.get('consumer_receipt') or {}\nif machine.get('publication_status')!='X_READY_NOT_CONFIRMED_PUBLISHED': raise SystemExit('publication_status_invalid')\nif receipt.get('contract')!='CONSUMER_RECEIPT_v1': raise SystemExit('consumer_receipt_missing')\nif ptr.get('consumer_receipt_state')!=receipt.get('consumption_state'): raise SystemExit('consumer_receipt_pointer_mismatch')\nif receipt.get('consumption_state')!='VERIFIED' and ptr.get('status')!='DEGRADED': raise SystemExit('unverified_consumption_must_degrade_pointer')\nreasons=machine.get('status_reason_codes')\nif not isinstance(reasons,list): raise SystemExit('status_reason_codes_missing')\nif ptr.get('status_reason_codes')!=reasons: raise SystemExit('status_reason_codes_pointer_mismatch')\nif machine.get('status')=='READY' and reasons: raise SystemExit('ready_status_reason_codes_must_be_empty')\nif machine.get('status') in {'DEGRADED','BLOCKED'} and not reasons: raise SystemExit('non_ready_status_requires_reason_code')\nif freeze.get('scoring_contract')!='CN_PUBLIC_CONTINUITY_v1': raise SystemExit('forecast_scoring_contract_invalid')\nif not (root/'CYCLE_NAVIGATOR_READABLE.md').read_text().strip(): raise SystemExit('readable_empty')\nif not (root/'CYCLE_NAVIGATOR_X_READY.md').read_text().strip(): raise SystemExit('x_ready_empty')\nstrategic_ptr=Path('04_MARKET_LEARNING/handlekompas/strategic/LATEST_STRATEGIC_COMPASS.json')\nif not strategic_ptr.exists(): raise SystemExit('strategic_compass_pointer_missing')\nsp=json.loads(strategic_ptr.read_text())\nanchor=Path(sp['anchor_path'])\nif not anchor.exists(): raise SystemExit('strategic_compass_anchor_missing')\nav=json.loads(anchor.read_text())\nmachine_sha=hashlib.sha256((root/'CYCLE_NAVIGATOR_MACHINE_PACKAGE.json').read_bytes()).hexdigest()\nif ((av.get('source_bindings') or {}).get('cycle_navigator') or {}).get('sha256') != machine_sha:\n    raise SystemExit('strategic_compass_cn_lineage_mismatch')\nif av.get('scoring_contract')!='STRATEGIC_COMPASS_SCORING_v1_1': raise SystemExit('strategic_compass_contract_invalid')\nif av['strategic_21_30d'].get('derived_from_2_3w') is not False: raise SystemExit('strategic_month_must_not_stretch_2_3w')\nif av['authority'].get('portfolio_execution') is not False: raise SystemExit('strategic_compass_authority_violation')\n\nrange_path=Path('05_CYCLE_NAVIGATOR/range_baselines/forecasts')/str(ptr['iso_year'])/f\"W{int(ptr['iso_week']):02d}.json\"\nif not range_path.exists(): raise SystemExit('deterministic_range_baseline_missing')\nrv=json.loads(range_path.read_text())\nif rv.get('contract')!='CN_DETERMINISTIC_RANGE_BASELINE_v1': raise SystemExit('deterministic_range_baseline_contract_invalid')\nif int(rv.get('target_iso_year',-1))!=int(ptr.get('iso_year',-2)) or int(rv.get('target_iso_week',-1))!=int(ptr.get('iso_week',-2)):\n    raise SystemExit('deterministic_range_baseline_target_mismatch')\nindependence=rv.get('independence') or {}\nif independence.get('llm_forecast_input') is not False or independence.get('generated_without_cycle_navigator_model_output') is not True:\n    raise SystemExit('deterministic_range_baseline_independence_violation')\nauthority=rv.get('authority') or {}\nif authority.get('portfolio_execution') is not False or authority.get('official_range_override') is not False:\n    raise SystemExit('deterministic_range_baseline_authority_violation')\nPY\n","set -euo pipefail\npython scripts/cycle_navigator/build_v2_edge_forecast_freeze.py --repo-root . \\\n  | tee runtime_cn_v2_edge_freeze.json\necho 'CN_V2_ACCOUNTABILITY_SOURCE_CAPTURE_COMPLETE_OR_EXPLICITLY_SKIPPED'\n","python3 tests/cycle_navigator/test_graph_history.py\npython3 scripts/cycle_navigator/build_graph_history.py --repo-root . --mode archive\n"]
def run_existing_finalizers(candidate_root,*,deadline_ns,pythonpath=None):
 """No paid model call or native transport. Same required original finalizers.
 Optional edge and graph failures stay explicit and never suppress 7D baseline."""
 import os,subprocess
 root=str(candidate_root)
 env={"PATH":os.environ.get("PATH","/usr/bin:/bin"),"HOME":root,"PYTHONDONTWRITEBYTECODE":"1"}
 if pythonpath:env["PYTHONPATH"]=str(pythonpath)
 results=[]
 for index,block in enumerate(FINALIZER_BLOCKS):
  remaining=(deadline_ns-time.monotonic_ns())/1e9
  need(remaining>0,"FINALIZER_DEADLINE")
  try:cp=subprocess.run(["bash","-c","set -euo pipefail\n"+block],cwd=root,env=env,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=min(remaining,120),check=False)
  except subprocess.TimeoutExpired:raise LineageError("FINALIZER_DEADLINE") from None
  results.append(cp.returncode)
  if index<3:need(cp.returncode==0,"FINALIZER_REQUIRED_FAILED")
 return {"required_ok":True,"edge_ok":results[3]==0,"graph_ok":results[4]==0,"returncodes":tuple(results)}
def _local_git(repo,*args,env=None,timeout=30):
 import subprocess,os
 # Local write operations are only in the unpublished candidate runner/worktree.
 clean={"PATH":os.environ.get("PATH","/usr/bin:/bin"),"HOME":os.environ.get("HOME","/tmp"),"GIT_NO_LAZY_FETCH":"1","GIT_TERMINAL_PROMPT":"0"}
 if env:clean.update(env)
 try:
  cp=subprocess.run(["git","-c","protocol.allow=never","-c","user.name=framework-cycle-navigator-bot","-c","user.email=framework-cycle-navigator-bot@users.noreply.github.com","-C",str(repo),*args],capture_output=True,check=True,env=clean,stdin=subprocess.DEVNULL,timeout=timeout)
 except (subprocess.SubprocessError,OSError):raise LineageError("LOCAL_VARIANT_GIT_FAILED") from None
 return cp.stdout.decode("utf-8").strip()
def _output_scopes(repo,*,graph_ok):
 from pathlib import Path
 root=Path(repo)
 scopes=["05_CYCLE_NAVIGATOR/weekly","05_CYCLE_NAVIGATOR/track_record","05_CYCLE_NAVIGATOR/range_baselines","05_CYCLE_NAVIGATOR/forward_range_ledger/CN_FORWARD_RANGE_LEDGER_v2.jsonl","05_CYCLE_NAVIGATOR/public_series/CN_PUBLIC_SERIES_INDEX.json","05_CYCLE_NAVIGATOR/LATEST_CYCLE_NAVIGATOR_POINTER.json","04_MARKET_LEARNING/handlekompas/strategic","05_CYCLE_NAVIGATOR/self_calibration"]
 if graph_ok:scopes.append("05_CYCLE_NAVIGATOR/graph_history/v1")
 scopes.extend(str(x.relative_to(root)) for x in (root/"research/api_agent/outputs/weekly").rglob("CN_DAILY_RECOVERY_COST_RESERVATION.json"))
 return [p for p in scopes if (root/p).exists() or _local_git(root,"ls-files","--",p)]
def capture_preconsumption_commit(repo,runner_temp,*,expected_parent):
 """Separate temporary index; no current branch/index mutation, no push."""
 from pathlib import Path
 import tempfile,os
 root=Path(repo).resolve();runner=Path(runner_temp).resolve()
 need(runner!=root and root not in runner.parents and _local_git(root,"rev-parse","HEAD")==expected_parent,"VARIANT_PRECONSUMPTION_PARENT")
 fd,index=tempfile.mkstemp(prefix="cn14-index-",dir=runner);os.close(fd);os.unlink(index)
 env={"GIT_INDEX_FILE":index,"GIT_AUTHOR_NAME":"framework-cycle-navigator-bot","GIT_AUTHOR_EMAIL":"framework-cycle-navigator-bot@users.noreply.github.com","GIT_COMMITTER_NAME":"framework-cycle-navigator-bot","GIT_COMMITTER_EMAIL":"framework-cycle-navigator-bot@users.noreply.github.com"}
 try:
  _local_git(root,"read-tree",expected_parent,env=env)
  scopes=_output_scopes(root,graph_ok=False);need(scopes,"VARIANT_PRECONSUMPTION_EMPTY")
  _local_git(root,"add","-A","--",*scopes,env=env)
  tree=_local_git(root,"write-tree",env=env)
  commit=_local_git(root,"commit-tree",tree,"-p",expected_parent,"-m","unpublished neutral14 builder checkpoint",env=env)
  need(HEX.fullmatch(commit),"VARIANT_PRECONSUMPTION_COMMIT");return commit
 finally:
  if os.path.exists(index):os.unlink(index)
def apply_preconsumption_escrow(candidate_root,escrow):
 """Verify all original bytes before writing the complete overlay to isolated worktree."""
 from pathlib import Path
 import base64
 from scripts.cycle_navigator.build_weekly_cycle_navigator import _NEUTRAL14_OVERLAY_FILES,_NEUTRAL14_GLOBAL_FILES
 root=Path(candidate_root);week=escrow.get("week_dir")
 need(isinstance(week,str) and re.fullmatch(r"05_CYCLE_NAVIGATOR/weekly/\d{4}/W\d{2}",week),"VARIANT_WEEK")
 names={k:week+"/"+name for k,name in _NEUTRAL14_OVERLAY_FILES.items()};names.update(_NEUTRAL14_GLOBAL_FILES)
 need(escrow.get("status")=="NEUTRAL14_PRECONSUMPTION_OVERLAY_ONLY" and all(type(escrow.get(k)) is dict and set(escrow[k])==set(names) for k in ("baseline","baseline_sha256","overlay")),"VARIANT_ESCROW_SHAPE")
 outputs={}
 for k,path in names.items():
  p=root/path;need(p.is_file() and not p.is_symlink(),"VARIANT_ESCROW_PATH")
  before=base64.b64decode(escrow["baseline"][k],validate=True)
  need(p.read_bytes()==before and sha(before)==escrow["baseline_sha256"][k],"VARIANT_ESCROW_BASE_MOVED")
  outputs[p]=base64.b64decode(escrow["overlay"][k],validate=True)
 # Candidate workspace only; any failure discards entire candidate.
 for p,body in outputs.items():p.write_bytes(body)
 return names
def build_complete_candidate_commit(repo,runner_temp,*,preconsumption_commit,original_parent,baseline_commit,escrow,deadline_ns):
 """Unpublished disposable local worktree. On failure retain complete baseline.
 No branch mutation in original workspace, no network/paid calls/push."""
 import tempfile,shutil
 from pathlib import Path
 from scripts.cycle_navigator.weekly_offline_issuer import _neutral14_original_binding_check,_NEUTRAL14_ORIGINAL_FILES
 root=Path(repo).resolve();runner=Path(runner_temp).resolve()
 need(runner!=root and root not in runner.parents and all(isinstance(v,str) and HEX.fullmatch(v) for v in (preconsumption_commit,original_parent,baseline_commit)),"VARIANT_WORKTREE_ID")
 need(_local_git(root,"rev-parse","HEAD")==baseline_commit,"VARIANT_BASELINE_MOVED")
 tmp=Path(tempfile.mkdtemp(prefix="cn14-candidate-",dir=runner));tmp.rmdir()
 created=False
 try:
  _local_git(root,"worktree","add","--detach",str(tmp),preconsumption_commit);created=True
  names=apply_preconsumption_escrow(tmp,escrow)
  final=run_existing_finalizers(tmp,deadline_ns=deadline_ns,pythonpath=tmp)
  artifacts={k:(tmp/escrow["week_dir"]/name).read_bytes() for k,name in _NEUTRAL14_ORIGINAL_FILES.items()}
  checked=_neutral14_original_binding_check(artifacts,escrow["week_dir"],escrow["source_observation"])
  need(checked.get("status")=="ORIGINAL_BYTES_AND_SOURCE_BOUND_NOT_RELEASED","VARIANT_FINAL_BINDING")
  scopes=_output_scopes(tmp,graph_ok=final["graph_ok"])
  _local_git(tmp,"add","-A","--",*scopes)
  tree=_local_git(tmp,"write-tree")
  candidate=_local_git(tmp,"commit-tree",tree,"-p",original_parent,"-m","cycle-navigator: original weekly package with source-bound neutral14")
  need(HEX.fullmatch(candidate),"VARIANT_CANDIDATE_COMMIT")
  # Entire changed-path census must agree with complete original variant.
  def changed(commit):return sorted(_local_git(root,"diff-tree","--no-commit-id","--name-only","--no-renames","-r",commit).splitlines())
  base_paths=changed(baseline_commit);candidate_paths=changed(candidate)
  base_anchor=_bound_strategic_anchor(lambda path:_local_git(root,"show",baseline_commit+":"+path),base_paths)
  candidate_anchor=_bound_strategic_anchor(lambda path:_local_git(root,"show",candidate+":"+path),candidate_paths)
  need({("STRATEGIC_ANCHOR" if p==base_anchor else p) for p in base_paths}=={("STRATEGIC_ANCHOR" if p==candidate_anchor else p) for p in candidate_paths} and base_paths,"VARIANT_COMPLETE_OUTPUT_CENSUS")
  return {"status":"COMPLETE_CANDIDATE_LOCAL_NO_PUSH","candidate_commit":candidate,"baseline_commit":baseline_commit,"base":original_parent,"baseline_output_paths":base_paths,"candidate_output_paths":candidate_paths,"baseline_anchor_path":base_anchor,"candidate_anchor_path":candidate_anchor,"finalizers":final}
 finally:
  if created:
   try:_local_git(root,"worktree","remove","--force",str(tmp))
   except LineageError:pass # private runner cleanup; never affect main

def _bound_strategic_anchor(read,paths):
 """Allow exactly one content-addressed strategic anchor path to differ, only
 when independently bound to that variant's final CN machine package."""
 from scripts.learning.strategic_compass import digest
 from scripts.cycle_navigator.build_weekly_cycle_navigator import canonical_bytes
 sp=transport.strict_json(read("04_MARKET_LEARNING/handlekompas/strategic/LATEST_STRATEGIC_COMPASS.json").encode())
 anchor=sp.get("anchor_path")
 need(isinstance(anchor,str) and re.fullmatch(r"04_MARKET_LEARNING/handlekompas/strategic/anchors/\d{4}/\d{2}/\d{2}/SC-\d{8}-[a-f0-9]{12}\.json",anchor) and paths.count(anchor)==1,"VARIANT_STRATEGIC_ANCHOR_PATH")
 av=transport.strict_json(read(anchor).encode())
 need(av.get("anchor_sha256")==sp.get("anchor_sha256")==digest({k:v for k,v in av.items() if k!="anchor_sha256"}),"VARIANT_STRATEGIC_ANCHOR_HASH")
 cnptr=transport.strict_json(read("05_CYCLE_NAVIGATOR/LATEST_CYCLE_NAVIGATOR_POINTER.json").encode())
 week=cnptr.get("week_dir")
 need(isinstance(week,str) and re.fullmatch(r"05_CYCLE_NAVIGATOR/weekly/\d{4}/W\d{2}",week),"VARIANT_CN_WEEK")
 machine=transport.strict_json(read(week+"/CYCLE_NAVIGATOR_MACHINE_PACKAGE.json").encode())
 machine_hash=sha(canonical_bytes(machine))
 need(cnptr.get("machine_package_sha256")==machine_hash==((av.get("source_bindings") or {}).get("cycle_navigator") or {}).get("sha256"),"VARIANT_STRATEGIC_CN_BINDING")
 return anchor

class NativeMainView(GitSnapshot):
 """Post-build read-only native main view; local HEAD may be a prepared commit."""
 def __init__(self,repo,native_main,deadline_ns):
  need(isinstance(native_main,str) and HEX.fullmatch(native_main),"LASTLOOK_NATIVE_MAIN")
  self.repo=str(repo);self.snapshot=native_main;self.deadline_ns=deadline_ns
  need(self.git("rev-parse","--is-shallow-repository")=="false" and self.git("rev-parse","--verify","refs/remotes/origin/main^{commit}")==native_main,"LASTLOOK_NATIVE_MAIN_MOVED")
  need(self.git("remote","get-url","origin") in ("https://github.com/"+REPO,"https://github.com/"+REPO+".git"),"SOURCE_GIT_REMOTE")
def _native_owner_lastlook(get,obs):
 """Same native owner run/attempt/job, current event and stable repo identity.
 Local HEAD is now a prepared variant, not the original checkout."""
 import os
 need(type(get) is transport.NativeGET and os.environ.get("GITHUB_ACTIONS")=="true" and os.environ.get("GITHUB_REPOSITORY")==REPO and os.environ.get("GITHUB_REPOSITORY_ID")==str(transport.REPO_ID) and os.environ.get("GITHUB_JOB")=="publish-cycle-navigator","LASTLOOK_OWNER_RUNTIME")
 need(type(obs) is dict and obs.get("status")=="NATIVE_OWNER_OBSERVED_NO_ISSUE","LASTLOOK_ORIGINAL_OWNER")
 run=obs.get("run");attempt=obs.get("attempt")
 need(type(run) is int and type(attempt) is int and str(run)==os.environ.get("GITHUB_RUN_ID") and str(attempt)==os.environ.get("GITHUB_RUN_ATTEMPT"),"LASTLOOK_OWNER_ID")
 a=get.attempt(run,attempt).value
 need(a.get("path")==transport.OWNER and a.get("event")==os.environ.get("GITHUB_EVENT_NAME") in transport.OWNER_EVENTS and a.get("status")=="in_progress" and a.get("head_sha")==obs.get("event_head")==os.environ.get("GITHUB_SHA"),"LASTLOOK_OWNER_RUN")
 rows=get.jobs(run,attempt,a["head_sha"]).value
 need(sum(j.get("id")==obs.get("job") and j.get("name")=="publish-cycle-navigator" and j.get("status")=="in_progress" and j.get("conclusion") is None for j in rows)==1,"LASTLOOK_OWNER_JOB")
 return get.main().value
def _decode_pins(raw):
 need(type(raw) in (list,tuple),"LASTLOOK_PIN_SHAPE")
 result=[]
 for row in raw:
  need(type(row) in (list,tuple) and len(row)==2 and isinstance(row[0],str),"LASTLOOK_PIN_SHAPE")
  if row[1] is None:pin=None
  else:
   need(type(row[1]) in (list,tuple) and len(row[1])==3 and isinstance(row[1][2],str) and HEX.fullmatch(row[1][2]) and (row[1][0],row[1][1]) in (("100644","blob"),("100755","blob"),("040000","tree")),"LASTLOOK_PIN_SHAPE")
   pin=tuple(row[1])
  result.append((row[0],pin))
 need(len(dict(result))==len(result),"LASTLOOK_PIN_DUPLICATE")
 return tuple(result)
def select_native_prepared_variant(repo,get,escrow,state):
 """Read-only live owner/current main selection, no push. Must run fresh
 before every rebase and again immediately before ordinary owner push."""
 obs=escrow.get("source_observation")
 need(type(obs) is dict and type(state) is dict and state.get("status")=="COMPLETE_CANDIDATE_LOCAL_NO_PUSH","LASTLOOK_STATE")
 native_main=_native_owner_lastlook(get,obs.get("owner_observation"))
 git=NativeMainView(repo,native_main,get._deadline)
 base=state.get("base");baseline_commit=state.get("baseline_commit");candidate_commit=state.get("candidate_commit")
 def exact_variant(commit,paths):
  need(type(paths) is list and paths==sorted(git.git("diff-tree","--no-commit-id","--name-only","--no-renames","-r",commit).splitlines()),"LASTLOOK_OUTPUT_CENSUS")
  return read_variant(git,commit,base,paths)
 baseline=exact_variant(baseline_commit,state.get("baseline_output_paths"))
 candidate=exact_variant(candidate_commit,state.get("candidate_output_paths"))
 sp=_decode_pins(obs.get("preseal_source_pins"));op=_decode_pins(obs.get("preseal_owner_pins"))
 need(len(sp)==58 and len(op)>=20 and obs.get("source_proof",{}).get("snapshot_sha")==base and obs.get("owner_observation",{}).get("checkout_sha")==base,"LASTLOOK_PIN_SCOPE")
 decision=choose_complete_variant(git,native_main_sha=native_main,source_pins=sp,owner_pins=op,baseline=baseline,candidate=candidate)
 if decision["status"]=="HOLD_OWNER_MOVED_NO_PUSH":return {**decision,"native_main":native_main}
 chosen=baseline if decision["commit"]==baseline.commit else candidate
 return {**decision,"native_main":native_main,"base":base,"selected_output_paths":[p for p,_ in chosen.output_blobs],"selected_tree":chosen.tree}
def verify_native_rebased_selection(repo,get,escrow,state,prior,rebased_head):
 """Second fresh read immediately before push. Never authorizes write."""
 fresh=select_native_prepared_variant(repo,get,escrow,state)
 need(fresh==prior and fresh.get("status") in ("SELECT_COMPLETE_7D_NO_PUSH_AUTHORITY","SELECT_COMPLETE_14D_NO_PUSH_AUTHORITY"),"LASTLOOK_DECISION_MOVED")
 git=NativeMainView(repo,fresh["native_main"],get._deadline)
 chosen=read_variant(git,fresh["commit"],fresh["base"],fresh["selected_output_paths"])
 result=verify_rebased_complete_variant(git,current_native_main=fresh["native_main"],rebased_head=rebased_head,selected=chosen)
 return {**result,"variant_status":fresh["status"]}

def capture_enabled_owner_guard(repo,get,*,expected_issue,expected_public_issue,target_year,target_week):
 """Enabled publication must secure original owner baseline even if 14D fails.
 Genuine owner runtime only, no source/candidate/receipt assertion from caller."""
 import os
 from pathlib import Path
 from scripts.cycle_navigator import build_weekly_cycle_navigator as weekly
 need(type(get) is transport.NativeGET,"OWNER_NATIVE_TRANSPORT_REQUIRED")
 need(Path(repo).resolve()==Path(os.environ.get("GITHUB_WORKSPACE","")).resolve(),"OWNER_LOCAL_REPO")
 need(all(type(v) is int and v>0 for v in (expected_issue,expected_public_issue,target_year,target_week)),"OWNER_ALLOCATION_ID")
 obs=transport.verify_live_owner(get)
 git=GitSnapshot(repo,obs["checkout_sha"],get._deadline)
 root=Path(repo);prev,_,_=weekly.latest_previous_cn(root)
 pub=max(weekly.latest_published_public_issue(root),weekly.latest_site_public_issue(root))
 mm=weekly.read_json(root/"research/api_agent/outputs/weekly/LATEST_MASTER_MONDAY_DELIVERY_POINTER.json")
 ty,tw=weekly.next_iso_week(int(mm["iso_year"]),int(mm["iso_week"]))
 need((prev+1,pub+1,ty,tw)==(expected_issue,expected_public_issue,target_year,target_week),"OWNER_ALLOCATION_MOVED")
 pins=capture_owner_pins(git,target_year=ty,target_week=tw)
 return {"status":"NATIVE_OWNER_BASELINE_GUARD_NO_PUSH","base":git.snapshot,"owner_observation":obs,"owner_pins":pins,"issue":expected_issue,"public_issue":expected_public_issue,"target_year":ty,"target_week":tw}
def select_enabled_original_variant(repo,get,guard,*,baseline_commit,state=None,escrow=None):
 """Always guarded in enabled workflow, with or without a complete candidate.
 Owner drift or unknown native owner never falls through to legacy push.
 7D baseline is the complete original commit and is never reconstructed."""
 need(type(guard) is dict and guard.get("status")=="NATIVE_OWNER_BASELINE_GUARD_NO_PUSH" and isinstance(guard.get("base"),str) and HEX.fullmatch(guard["base"]),"ENABLED_OWNER_GUARD_REQUIRED")
 obs=guard.get("owner_observation")
 need(type(obs) is dict and obs.get("checkout_sha")==guard["base"],"ENABLED_OWNER_GUARD_BINDING")
 native_main=_native_owner_lastlook(get,obs)
 git=NativeMainView(repo,native_main,get._deadline)
 op=_decode_pins(guard.get("owner_pins"));need(len(op)>=20,"LASTLOOK_PIN_SCOPE")
 changed=[p for p,expected in op if read_native_tree_pin(git,native_main,p,allow_absent=True)!=expected]
 if changed:return {"status":"HOLD_OWNER_MOVED_NO_PUSH","paths":changed,"native_main":native_main}
 base=guard["base"]
 paths=git.git("diff-tree","--no-commit-id","--name-only","--no-renames","-r",baseline_commit).splitlines()
 need(paths and len(paths)==len(set(paths)),"ENABLED_BASELINE_OUTPUT_CENSUS")
 baseline=read_variant(git,baseline_commit,base,paths)
 # Bind the complete original 7D baseline to the preseal allocation.
 ptr=transport.strict_json(git.git("show",baseline_commit+":05_CYCLE_NAVIGATOR/LATEST_CYCLE_NAVIGATOR_POINTER.json").encode())
 target=f'05_CYCLE_NAVIGATOR/weekly/{guard["target_year"]}/W{guard["target_week"]:02d}'
 need(all(type(guard.get(k)) is int and guard[k]>0 for k in ("issue","public_issue","target_year","target_week")) and type(ptr.get("issue_number")) is int and type(ptr.get("public_issue_number")) is int and ptr.get("week_dir")==target and ptr.get("issue_number")==guard.get("issue") and ptr.get("public_issue_number")==guard.get("public_issue"),"ENABLED_BASELINE_ALLOCATION")
 f=transport.strict_json(git.git("show",baseline_commit+":"+target+"/CYCLE_NAVIGATOR_FORECAST_FREEZE.json").encode())
 need("neutral_forward_path_14d" not in f,"ENABLED_BASELINE_NOT_7D")
 # A candidate is optional. Its absence is never an unguarded legacy path.
 if state is None or escrow is None:
  return {"status":"SELECT_COMPLETE_7D_NO_PUSH_AUTHORITY","commit":baseline.commit,"paths":[],"native_main":native_main,"base":base,"selected_output_paths":[p for p,_ in baseline.output_blobs],"selected_tree":baseline.tree}
 need(type(state) is dict and state.get("baseline_commit")==baseline_commit and state.get("base")==base,"ENABLED_BASELINE_STATE_CONFLICT")
 source_obs=escrow.get("source_observation")
 need(type(source_obs) is dict and _decode_pins(source_obs.get("preseal_owner_pins"))==op and all(source_obs.get("owner_observation",{}).get(k)==obs.get(k) for k in ("run","attempt","job","checkout_sha","event_head")),"ENABLED_CANDIDATE_OWNER_CONFLICT")
 chosen=select_native_prepared_variant(repo,get,escrow,state)
 need(chosen.get("native_main")==native_main,"ENABLED_MAIN_MOVED_DURING_SELECTION")
 return chosen
def verify_enabled_rebased_selection(repo,get,guard,*,baseline_commit,state,escrow,prior,rebased_head):
 fresh=select_enabled_original_variant(repo,get,guard,baseline_commit=baseline_commit,state=state,escrow=escrow)
 need(fresh==prior and fresh.get("status") in ("SELECT_COMPLETE_7D_NO_PUSH_AUTHORITY","SELECT_COMPLETE_14D_NO_PUSH_AUTHORITY"),"LASTLOOK_DECISION_MOVED")
 git=NativeMainView(repo,fresh["native_main"],get._deadline)
 chosen=read_variant(git,fresh["commit"],fresh["base"],fresh["selected_output_paths"])
 result=verify_rebased_complete_variant(git,current_native_main=fresh["native_main"],rebased_head=rebased_head,selected=chosen)
 return {**result,"variant_status":fresh["status"]}

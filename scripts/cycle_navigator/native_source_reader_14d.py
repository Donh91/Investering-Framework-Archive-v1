"""Detached prospective native GET transport. No publisher, no token acquisition."""
import urllib.request,urllib.parse,json,re,time,math
from datetime import datetime,timezone,timedelta
from dataclasses import dataclass
REPO="Donh91/Investering-Framework-Archive-v1"
REPO_ID=1289482022
TRANSPORT_PATH="scripts/cycle_navigator/native_source_reader_14d.py"
def repo_identity(value):
 return type(value) is dict and value.get("full_name")==REPO and type(value.get("id")) is int and value["id"]==REPO_ID
API="https://api.github.com/repos/"+REPO
SOURCE=".github/workflows/hourly-sequence-capture.yml"
OWNER=".github/workflows/cycle-navigator-weekly-publication.yml"
HEX=re.compile(r"[a-f0-9]{40}")
class NativeEvidenceError(RuntimeError):pass
def need(test,reason):
 if not test: raise NativeEvidenceError(reason)
def pos(n):
 need(type(n) is int and n>0,"NATIVE_ID_INVALID");return str(n)
def utc(s):
 need(isinstance(s,str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,9})?Z",s),"NATIVE_CLOCK_INVALID")
 try:return datetime.fromisoformat(s.replace("Z","+00:00"))
 except ValueError:raise NativeEvidenceError("NATIVE_CLOCK_INVALID") from None
def stamp(x):return x.isoformat().replace("+00:00","Z")
def unique(pairs):
 out={}
 for k,v in pairs:
  need(k not in out,"NATIVE_DUPLICATE_JSON_KEY");out[k]=v
 return out
def nonfinite(_):raise NativeEvidenceError("NATIVE_NONFINITE_JSON")
def finite_float(raw):
 value=float(raw)
 need(math.isfinite(value),"NATIVE_NONFINITE_JSON");return value
def strict_json(raw):
 try:v=json.loads(raw,object_pairs_hook=unique,parse_constant=nonfinite,parse_float=finite_float)
 except (UnicodeError,ValueError,TypeError,RecursionError,OverflowError):raise NativeEvidenceError("NATIVE_BAD_JSON") from None
 need(type(v) is dict,"NATIVE_JSON_SHAPE");return v
class SafeNativeRedirect(urllib.request.HTTPRedirectHandler):
 # Redirects are only expected for native artifact/job-log GETs.
 def redirect_request(self,req,fp,code,msg,headers,newurl):
  old=urllib.parse.urlsplit(req.full_url);new=urllib.parse.urlsplit(newurl)
  need(req.get_method()=="GET" and old.hostname=="api.github.com" and new.scheme=="https" and new.hostname and not new.username and not new.password and new.port in (None,443),"NATIVE_REDIRECT_REFUSED")
  need(bool(re.fullmatch(r"/repos/Donh91/Investering-Framework-Archive-v1/actions/(?:jobs/[1-9]\d*/logs|artifacts/[1-9]\d*/zip)",old.path)),"NATIVE_REDIRECT_REFUSED")
  # Allow only GitHub Actions storage hosts. If deployment changes host, fail closed for 14D.
  host=new.hostname.lower()
  need(host.endswith((".blob.core.windows.net",".actions.githubusercontent.com",".githubusercontent.com")),"NATIVE_REDIRECT_HOST")
  r=super().redirect_request(req,fp,code,msg,headers,newurl)
  if r:
   for header in list(r.headers)+list(r.unredirected_hdrs):
    if header.lower() in ("authorization","cookie","proxy-authorization"):r.remove_header(header)
  return r
@dataclass(frozen=True)
class NativeSample:
 value: object
 observed_utc: datetime
 observed_monotonic_ns: int
class NativeGET:
 """Read-only implementation; token supplied by existing authenticated owner runtime.
 Caller must enforce hard child-process deadline; no method can obtain token or write."""
 def __init__(self, *, token, deadline_ns):
  need(isinstance(token,str) and token and not any(x.isspace() for x in token),"NATIVE_AUTH_UNAVAILABLE")
  need(type(deadline_ns) is int and deadline_ns>time.monotonic_ns(),"NATIVE_DEADLINE")
  self._token=token;self._deadline=deadline_ns
  self._opener=urllib.request.build_opener(SafeNativeRedirect(),urllib.request.ProxyHandler({}))
 def _remaining(self):
  remain=(self._deadline-time.monotonic_ns())/1e9
  need(remain>0,"NATIVE_DEADLINE");return min(remain,15)
 def _get(self,path,limit,*,binary=False):
  # All callers construct fixed typed routes. Prevent injection even from private method.
  need(re.fullmatch(r"/(?:git/ref/heads/main|actions/runs/[1-9]\d*/attempts/[1-9]\d*(?:/jobs\?per_page=100&page=1)?|actions/runs/[1-9]\d*/artifacts\?per_page=100&page=1|actions/jobs/[1-9]\d*/logs|actions/artifacts/[1-9]\d*/zip)",path),"NATIVE_ROUTE_REFUSED")
  need(type(limit) is int and 0<limit<=8_000_000,"NATIVE_BODY_LIMIT")
  req=urllib.request.Request(API+path,method="GET",headers={"Accept":"application/vnd.github+json","Authorization":"Bearer "+self._token,"X-GitHub-Api-Version":"2022-11-28","User-Agent":"CN-Neutral14-ReadOnly/1"})
  try:
   with self._opener.open(req,timeout=self._remaining()) as res:
    need(res.status==200,"NATIVE_HTTP_STATUS")
    encoded=res.headers.get("Content-Encoding","identity");need(encoded in ("","identity"),"NATIVE_CONTENT_ENCODING")
    need('rel="next"' not in res.headers.get("Link",""),"NATIVE_LIST_TRUNCATED")
    raw=bytearray()
    while True:
     self._remaining()
     part=res.read1(min(65536,limit+1-len(raw))) if hasattr(res,"read1") else res.read(min(65536,limit+1-len(raw)))
     self._remaining()
     if not part:break
     raw.extend(part);need(len(raw)<=limit,"NATIVE_BODY_LIMIT")
  except NativeEvidenceError:raise
  except Exception:raise NativeEvidenceError("NATIVE_TRANSPORT_UNAVAILABLE") from None
  observed=datetime.now(timezone.utc);observed_ns=time.monotonic_ns();need(observed_ns<=self._deadline,"NATIVE_DEADLINE")
  return NativeSample(bytes(raw) if binary else strict_json(bytes(raw)),observed,observed_ns)
 def main(self):
  r=self._get("/git/ref/heads/main",20000);v=r.value
  need(v.get("ref")=="refs/heads/main" and isinstance(v.get("object"),dict) and v["object"].get("type")=="commit" and isinstance(v["object"].get("sha"),str) and HEX.fullmatch(v["object"]["sha"]),"NATIVE_MAIN_ID")
  return NativeSample(v["object"]["sha"],r.observed_utc,r.observed_monotonic_ns)
 def attempt(self,run,attempt):
  r=self._get(f"/actions/runs/{pos(run)}/attempts/{pos(attempt)}",500000);v=r.value
  need(type(v.get("id")) is int and v["id"]==run and type(v.get("run_attempt")) is int and v["run_attempt"]==attempt and v.get("head_branch")=="main" and isinstance(v.get("head_sha"),str) and HEX.fullmatch(v["head_sha"]),"NATIVE_ATTEMPT_ID")
  need(all(repo_identity(v.get(k)) for k in ("repository","head_repository")),"NATIVE_REPO_ID")
  need(v.get("path") in (SOURCE,OWNER),"NATIVE_WORKFLOW_PATH")
  return r
 def jobs(self,run,attempt,head):
  r=self._get(f"/actions/runs/{pos(run)}/attempts/{pos(attempt)}/jobs?per_page=100&page=1",2_000_000);v=r.value;rows=v.get("jobs")
  need(type(rows) is list and type(v.get("total_count")) is int and v["total_count"]==len(rows),"NATIVE_JOB_CENSUS")
  need(all(type(j) is dict and type(j.get("id")) is int and j["id"]>0 and type(j.get("run_id")) is int and j["run_id"]==run and type(j.get("run_attempt")) is int and j["run_attempt"]==attempt and j.get("head_sha")==head for j in rows),"NATIVE_JOB_ID")
  need(len({j["id"] for j in rows})==len(rows),"NATIVE_JOB_DUPLICATE")
  return NativeSample(rows,r.observed_utc,r.observed_monotonic_ns)
 def artifacts(self,run):
  r=self._get(f"/actions/runs/{pos(run)}/artifacts?per_page=100&page=1",2_000_000);v=r.value;rows=v.get("artifacts")
  need(type(rows) is list and type(v.get("total_count")) is int and v["total_count"]==len(rows),"NATIVE_ARTIFACT_CENSUS")
  need(all(type(a) is dict and type(a.get("id")) is int and a["id"]>0 and isinstance(a.get("workflow_run"),dict) and type(a["workflow_run"].get("id")) is int and a["workflow_run"]["id"]==run and all(type(a["workflow_run"].get(k)) is int and a["workflow_run"][k]==REPO_ID for k in ("repository_id","head_repository_id")) for a in rows),"NATIVE_ARTIFACT_ID")
  need(len({a["id"] for a in rows})==len(rows),"NATIVE_ARTIFACT_DUPLICATE")
  return NativeSample(rows,r.observed_utc,r.observed_monotonic_ns)
 def logs(self,job):return self._get(f"/actions/jobs/{pos(job)}/logs",8_000_000,binary=True)
 def artifact_zip(self,artifact):return self._get(f"/actions/artifacts/{pos(artifact)}/zip",2_000_000,binary=True)
def source_graph(run,jobs):
 """Normalize actual API source run + exact attempt jobs; no caller auth marker."""
 need(run.get("path")==SOURCE and run.get("status")=="completed" and run.get("run_attempt")==1,"SOURCE_RUN_STATE")
 need(len(jobs)==3 and {j.get("name") for j in jobs}=={"sequence","intraday","notify"},"SOURCE_JOB_CENSUS")
 seq=next(j for j in jobs if j["name"]=="sequence");intr=next(j for j in jobs if j["name"]=="intraday");notify=next(j for j in jobs if j["name"]=="notify")
 need(all(j.get("status")=="completed" for j in jobs) and seq.get("conclusion")=="success" and notify.get("conclusion")=="skipped","SOURCE_JOB_STATE")
 need((run.get("conclusion"),intr.get("conclusion")) in (("success","success"),("cancelled","cancelled")),"SOURCE_GRAPH_CONTRADICTION")
 terminal=utc(run.get("updated_at"))+timedelta(seconds=1)
 need(all(utc(j.get("completed_at"))<=terminal and (j.get("started_at") is None or utc(j["started_at"])<=utc(j["completed_at"])+timedelta(seconds=1)) for j in jobs),"SOURCE_RUN_CLOCK")
 return {"id":run["id"],"path":SOURCE,"branch":run["head_branch"],"attempt":run["run_attempt"],"head":run["head_sha"],"status":run["status"],"conclusion":run["conclusion"],"updated":run["updated_at"]},seq,intr,notify
OWNER_WORKFLOW_BLOB="98d713a48d0b7c2b3f1207d449017aea30e17003"
OWNER_EVENTS=frozenset({"schedule","workflow_dispatch","workflow_run"})
@dataclass(frozen=True)
class OwnerContext:
 run: int
 attempt: int
 job: str
 event: str
 event_head: str
 checkout: str
 workflow_blob: str
def check_owner_context(get,ctx):
 """Pure read comparison; context can be synthetic; this status grants no authority."""
 need(isinstance(ctx,OwnerContext) and ctx.job=="publish-cycle-navigator" and ctx.event in OWNER_EVENTS and isinstance(ctx.checkout,str) and HEX.fullmatch(ctx.checkout) and ctx.workflow_blob==OWNER_WORKFLOW_BLOB,"OWNER_CONTEXT")
 a=get.attempt(ctx.run,ctx.attempt);v=a.value
 need(v.get("path")==OWNER and v.get("status")=="in_progress" and v.get("event")==ctx.event and v.get("head_sha")==ctx.event_head,"OWNER_RUN_STATE")
 j=get.jobs(ctx.run,ctx.attempt,v["head_sha"]);rows=j.value
 matches=[x for x in rows if x.get("name")==ctx.job and x.get("status")=="in_progress" and x.get("conclusion") is None]
 need(len(matches)==1,"OWNER_JOB_ID")
 main=get.main();need(main.value==ctx.checkout,"OWNER_CHECKOUT_MAIN_MOVED")
 return {"status":"OWNER_CONTEXT_CHECKED_NO_ISSUE","run":ctx.run,"attempt":ctx.attempt,"job":matches[0]["id"],"event_head":v["head_sha"],"checkout_sha":ctx.checkout,"observed_utc":stamp(main.observed_utc)}
def _read_owner_runtime_context(*,deadline_ns):
 """Only existing reviewed Actions runtime, no caller-supplied run/attempt/checkout."""
 import os,subprocess
 from pathlib import Path
 env=os.environ
 need(env.get("GITHUB_ACTIONS")=="true" and env.get("GITHUB_REPOSITORY")==REPO and env.get("GITHUB_REPOSITORY_ID")==str(REPO_ID) and env.get("GITHUB_JOB")=="publish-cycle-navigator" and env.get("GITHUB_REF")=="refs/heads/main","OWNER_RUNTIME_CONTEXT")
 need(env.get("GITHUB_WORKFLOW_REF")==REPO+"/"+OWNER+"@refs/heads/main","OWNER_WORKFLOW_REF")
 event=env.get("GITHUB_EVENT_NAME");need(event in OWNER_EVENTS,"OWNER_RUN_STATE")
 def eid(k):
  v=env.get(k);need(isinstance(v,str) and re.fullmatch(r"[1-9][0-9]*",v),"OWNER_RUNTIME_ID");return int(v)
 run=eid("GITHUB_RUN_ID");attempt=eid("GITHUB_RUN_ATTEMPT")
 event_head=env.get("GITHUB_SHA");workflow_sha=env.get("GITHUB_WORKFLOW_SHA")
 need(isinstance(event_head,str) and HEX.fullmatch(event_head) and isinstance(workflow_sha,str) and HEX.fullmatch(workflow_sha),"OWNER_RUNTIME_SHA")
 workspace=env.get("GITHUB_WORKSPACE");path=env.get("GITHUB_EVENT_PATH")
 need(isinstance(workspace,str) and workspace and isinstance(path,str) and path,"OWNER_RUNTIME_PATH")
 # The native runner provides the event file. No external path argument.
 try:
  with open(path,"rb") as f:raw=f.read(2_000_001)
 except OSError:raise NativeEvidenceError("OWNER_EVENT_UNAVAILABLE") from None
 need(len(raw)<=2_000_000,"OWNER_EVENT_TOO_LARGE")
 ev=strict_json(raw)
 need(repo_identity(ev.get("repository")),"OWNER_EVENT_REPO")
 if event=="workflow_run":
  w=ev.get("workflow_run")
  need(type(w) is dict and w.get("name")=="Weekly API Calibration Shadow" and w.get("head_branch")=="main" and w.get("status")=="completed" and w.get("conclusion")=="success" and repo_identity(w.get("head_repository")) and ("repository" not in w or repo_identity(w["repository"])),"OWNER_UPSTREAM_EVENT")
 if event=="workflow_dispatch":need(ev.get("ref") in ("main","refs/heads/main"),"OWNER_EVENT_REF")
 def git(*args):
  remain=(deadline_ns-time.monotonic_ns())/1e9;need(remain>0,"NATIVE_DEADLINE")
  try:
   cp=subprocess.run(["git","--no-optional-locks","-C",workspace,*args],capture_output=True,check=True,timeout=min(5,remain),env={"PATH":env.get("PATH","/usr/bin:/bin"),"GIT_NO_LAZY_FETCH":"1","GIT_TERMINAL_PROMPT":"0"},stdin=subprocess.DEVNULL)
   need(time.monotonic_ns()<=deadline_ns,"NATIVE_DEADLINE")
   return cp.stdout.decode("utf-8").strip()
  except (subprocess.SubprocessError,OSError,UnicodeError):raise NativeEvidenceError("OWNER_LOCAL_GIT_UNAVAILABLE") from None
 need(Path(git("rev-parse","--show-toplevel")).resolve()==Path(workspace).resolve() and git("rev-parse","--is-shallow-repository")=="false","OWNER_LOCAL_HISTORY")
 remote=git("remote","get-url","origin")
 need(remote in ("https://github.com/"+REPO,"https://github.com/"+REPO+".git"),"OWNER_REMOTE_ID")
 checkout=git("rev-parse","--verify","HEAD^{commit}");need(HEX.fullmatch(checkout),"OWNER_CHECKOUT_ID")
 # The trusted reviewed workflow code must match both its runtime commit and checkout.
 blob=git("rev-parse",checkout+":"+OWNER)
 need(blob==OWNER_WORKFLOW_BLOB and git("rev-parse",workflow_sha+":"+OWNER)==blob,"OWNER_WORKFLOW_BLOB")
 need(git("status","--porcelain","--untracked-files=no","--",OWNER,"scripts/cycle_navigator")=="" ,"OWNER_WRITER_CODE_DIRTY")
 # The loaded transport itself must be the tracked reviewed checkout source, not a local untracked/imported copy.
 import hashlib
 transport_file=globals().get("__file__")
 need(isinstance(transport_file,str),"OWNER_TRANSPORT_IMPORT_UNBOUND")
 local_module=Path(workspace)/TRANSPORT_PATH
 need(Path(transport_file).resolve()==local_module.resolve() and not local_module.is_symlink() and local_module.resolve()==Path(workspace).resolve()/TRANSPORT_PATH,"OWNER_TRANSPORT_IMPORT_UNBOUND")
 need(git("ls-files","--error-unmatch","--",TRANSPORT_PATH)==TRANSPORT_PATH,"OWNER_TRANSPORT_NOT_TRACKED")
 entry=git("ls-tree",checkout,"--",TRANSPORT_PATH)
 m=re.fullmatch(r"100(?:644|755) blob ([a-f0-9]{40})\t"+re.escape(TRANSPORT_PATH),entry)
 need(m is not None,"OWNER_TRANSPORT_NOT_TRACKED")
 try:
  with open(local_module,"rb") as f:raw_module=f.read(1_000_001)
 except OSError:raise NativeEvidenceError("OWNER_TRANSPORT_READ_FAILED") from None
 need(0<len(raw_module)<=1_000_000 and hashlib.sha1(f"blob {len(raw_module)}\0".encode()+raw_module).hexdigest()==m[1],"OWNER_TRANSPORT_BLOB_MISMATCH")
 need(git("status","--porcelain","--untracked-files=all","--",TRANSPORT_PATH)=="" ,"OWNER_TRANSPORT_DIRTY")

 return OwnerContext(run,attempt,"publish-cycle-navigator",event,event_head,checkout,blob)
def verify_live_owner(get):
 """Reads actual runner identity and checkout. No external context, no issue authority.
 Must remain unwired until reviewed owner/workflow integration, no tokens acquired."""
 need(type(get) is NativeGET,"OWNER_NATIVE_TRANSPORT_REQUIRED")
 ctx=_read_owner_runtime_context(deadline_ns=get._deadline)
 result=check_owner_context(get,ctx)
 return {**result,"status":"NATIVE_OWNER_OBSERVED_NO_ISSUE"}
def _step(job,name):
 steps=[s for s in job.get("steps",[]) if s.get("name")==name]
 need(len(steps)==1 and steps[0].get("status")=="completed" and steps[0].get("conclusion")=="success","SOURCE_STEP_ID")
 s=steps[0];start=utc(s.get("started_at"));end=utc(s.get("completed_at"))+timedelta(seconds=1)
 need(start<=end,"SOURCE_STEP_CLOCK");return start,end
def parse_native_source_log(raw,*,job,run_id,commit_sha):
 """Only exact authenticated job log bytes, scoped by native successful step clocks.
 Printed commands are not actual push, artifact or readback evidence."""
 need(isinstance(raw,bytes) and isinstance(commit_sha,str) and HEX.fullmatch(commit_sha),"SOURCE_LOG_INPUT")
 try:lines=raw.decode("utf-8").splitlines()
 except UnicodeError:raise NativeEvidenceError("SOURCE_LOG_ENCODING") from None
 parsed=[]
 for line in lines:
  m=re.fullmatch(r"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,9})?Z) (.*)",line)
  if m:parsed.append((utc(m[1]),re.sub(r"\x1b\[[0-9;]*m","",m[2])))
 def within(name):
  a,b=_step(job,name);return [(t,s) for t,s in parsed if a<=t<=b]
 c=within("Run actions/checkout@v4")
 ix=[i for i,(_,s) in enumerate(c) if s=="[command]/usr/bin/git log -1 --format=%H"]
 need(len(ix)==1 and ix[0]+1<len(c) and HEX.fullmatch(c[ix[0]+1][1]),"SOURCE_CHECKOUT_LOG")
 checkout=c[ix[0]+1][1]
 u=within("Run actions/upload-artifact@v4");name=f"hourly-sequence-source-evidence-{pos(run_id)}-1"
 def one(rows,pattern,reason):
  found=[(t,m) for t,s in rows if (m:=re.fullmatch(pattern,s))]
  need(len(found)==1,reason);return found[0]
 t0,m0=one(u,r"SHA256 digest of uploaded artifact zip is ([a-f0-9]{64})","SOURCE_ARTIFACT_DIGEST")
 t1,m1=one(u,re.escape("Artifact "+name)+r" has been successfully uploaded! Final size is ([1-9]\d*) bytes\. Artifact ID is ([1-9]\d*)","SOURCE_ARTIFACT_UPLOAD")
 t2,m2=one(u,re.escape("Artifact "+name)+r"\.zip successfully finalized\. Artifact ID ([1-9]\d*)","SOURCE_ARTIFACT_FINALIZED")
 need(t0<=t2<=t1 and m1[2]==m2[1],"SOURCE_ARTIFACT_UPLOAD_CONFLICT")
 # Actions job metadata clocks are second-resolution; adjacent steps can share
 # that second. Bind actual runtime output to this step's authenticated log group,
 # not the overlap from the conservative _step clock tolerance.
 source_step="Commit compact hourly sequence with verified readback"
 a,b=_step(job,source_step)
 starts=[i for i,(t,line) in enumerate(parsed) if a<=t<min(b,a+timedelta(seconds=1)) and line=="##[group]Run git config user.name 'framework-data-bot'"]
 need(len(starts)==1,"SOURCE_GIT_READBACK")
 start=starts[0]
 next_groups=[i for i in range(start+1,len(parsed)) if parsed[i][1].startswith("##[group]Run ")]
 need(bool(next_groups),"SOURCE_GIT_READBACK")
 stop=next_groups[0]
 steps=job.get("steps",[])
 step_index=next(i for i,x in enumerate(steps) if x.get("name")==source_step)
 following=[x for x in steps[step_index+1:] if x.get("conclusion")!="skipped"]
 need(bool(following),"SOURCE_GIT_READBACK")
 next_start=utc(following[0].get("started_at"))
 need(a<=next_start and next_start<=parsed[stop][0]<next_start+timedelta(seconds=1),"SOURCE_GIT_READBACK")
 # A bare inserted group header cannot truncate a real readback. The
 # successor must be a complete Actions script-echo group. Multiple genuine
 # steps may share the same coarse second, so preserve raw line order.
 # Match every ordinary subsequent step that starts in this second, rather
 # than require one group. An extra complete counterfeit group is ambiguous.
 simultaneous=[x for x in following if utc(x.get("started_at"))==next_start]
 simultaneous_groups=[i for i in next_groups if next_start<=parsed[i][0]<next_start+timedelta(seconds=1)]
 need(len(simultaneous_groups)==len(simultaneous),"SOURCE_GIT_READBACK")
 successor_end=next_groups[1] if len(next_groups)>1 else len(parsed)
 successor=parsed[stop+1:successor_end]
 successor_ends=[i for i,(_,line) in enumerate(successor) if line=="##[endgroup]"]
 need(len(successor_ends)==1 and successor_ends[0]>0 and successor[0][1]==parsed[stop][1][len("##[group]Run "):] and any(line.startswith("shell: ") for _,line in successor[:successor_ends[0]]),"SOURCE_GIT_READBACK")
 ends=[i for i in range(start+1,stop) if parsed[i][1]=="##[endgroup]"]
 need(len(ends)==1 and parsed[start][0]<parsed[ends[0]][0],"SOURCE_GIT_READBACK")
 p=[(t,line) for t,line in parsed[ends[0]+1:stop] if a<=t<=b]
 # Actual git output (not echoed shell script).
 push_at,push=one(p,r"\s+[a-f0-9]{7,40}\.\.([a-f0-9]{7,40})\s+HEAD -> main","SOURCE_GIT_PUSH")
 need(commit_sha.startswith(push[1]),"SOURCE_GIT_PUSH_COMMIT")
 read=[t for t,s in p if t>push_at and re.fullmatch(r" \* branch\s+main\s+-> FETCH_HEAD",s)]
 need(len(read)==1,"SOURCE_GIT_READBACK")
 return {"checkout":checkout,"checkout_log_excerpt":stamp(c[ix[0]][0])+" "+c[ix[0]][1]+"\n"+stamp(c[ix[0]+1][0])+" "+checkout,"artifact_creation":{"id":int(m1[2]),"name":name,"bytes":int(m1[1]),"sha256":m0[1],"created_at":stamp(t2)},"readback":{"matched":True,"commit":commit_sha,"run":run_id,"push":stamp(push_at),"readback":stamp(_step(job,"Commit compact hourly sequence with verified readback")[1]),"fetch_observed":stamp(read[0])}}

def run_bounded_owner_worker(argv, *, deadline_ns, max_output_bytes=64_000_000,max_stderr_bytes=65536):
 """Bounded internal child supervisor, fixed reviewed argv only, never shell.
 Reads stdout/stderr incrementally and kills own process group on any failure."""
 import subprocess,os,signal,selectors
 need(type(deadline_ns) is int and deadline_ns>time.monotonic_ns(),"NATIVE_DEADLINE")
 need(type(argv) is tuple and len(argv)>=7 and all(type(x) is str and x and "\x00" not in x and "\n" not in x and "\r" not in x for x in argv),"NATIVE_WORKER_COMMAND")
 need(argv[:5]==("git","--no-optional-locks","-c","protocol.allow=never","-C") and not argv[5].startswith("-"),"NATIVE_WORKER_COMMAND")
 # Only the existing GitSnapshot read-only command shapes are permitted.
 # Keep executable/options literal for the privileged static closure.
 cmd=argv[6:];op=cmd[0]
 def sha(x):return HEX.fullmatch(x) is not None
 def path(x):return bool(re.fullmatch(r"[A-Za-z0-9_./-]+",x)) and not x.startswith(("-","/")) and ".." not in x.split("/")
 def object_path(x):
  ref,sep,p=x.partition(":");return bool(sep and sha(ref) and path(p))
 ok=(
  (op=="rev-parse" and (cmd==("rev-parse","--is-shallow-repository") or cmd in (("rev-parse","--verify","HEAD^{commit}"),("rev-parse","--verify","refs/remotes/origin/main^{commit}")) or (len(cmd)==2 and cmd[1].endswith("^{tree}") and sha(cmd[1][:-7]))))
  or cmd==("remote","get-url","origin")
  or (op=="ls-tree" and len(cmd)==4 and sha(cmd[1]) and cmd[2]=="--" and path(cmd[3]))
  or (op=="cat-file" and len(cmd)==3 and cmd[1] in ("-s","blob") and sha(cmd[2]))
  or (op=="log" and ((len(cmd)==8 and cmd[1:5]==("--first-parent","--full-history","-1","--format=%H") and sha(cmd[5]) and cmd[6]=="--" and path(cmd[7])) or (len(cmd)==5 and cmd[1:3]==("--first-parent","--format=%H%x09%s") and re.fullmatch(r"--grep=\^learning: intraday execution [1-9]\d*\$",cmd[3]) is not None and sha(cmd[4]))))
  or (op=="show" and ((len(cmd)==4 and cmd[1:3]==("-s","--format=%s") and sha(cmd[3])) or (len(cmd)==2 and object_path(cmd[1]))))
  or (op=="rev-list" and len(cmd)==5 and cmd[1:4]==("--parents","-n","1") and sha(cmd[4]))
  or (op=="merge-base" and len(cmd)==4 and cmd[1]=="--is-ancestor" and sha(cmd[2]) and sha(cmd[3]))
  or (op=="diff-tree" and len(cmd)==6 and cmd[1]=="--no-commit-id" and cmd[2] in ("--name-status","--name-only") and cmd[3:5]==("--no-renames","-r") and sha(cmd[5]))
 )
 need(ok,"NATIVE_WORKER_COMMAND")
 need(type(max_output_bytes) is int and 0<max_output_bytes<=64_000_000 and type(max_stderr_bytes) is int and 0<max_stderr_bytes<=65536,"NATIVE_WORKER_OUTPUT_LIMIT")
 child=subprocess.Popen(("git","--no-optional-locks","-c","protocol.allow=never","-C",argv[5],*cmd),stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,start_new_session=True,env={"PATH":os.environ.get("PATH","/usr/bin:/bin"),"GIT_NO_LAZY_FETCH":"1","GIT_TERMINAL_PROMPT":"0"})
 output=bytearray();stderr_count=0;ok=False
 try:
  with selectors.DefaultSelector() as sel:
   for stream in (child.stdout,child.stderr):
    os.set_blocking(stream.fileno(),False);sel.register(stream,selectors.EVENT_READ)
   while sel.get_map():
    remaining=(deadline_ns-time.monotonic_ns())/1e9;need(remaining>0,"NATIVE_DEADLINE")
    events=sel.select(remaining);need(events,"NATIVE_DEADLINE")
    for key,_ in events:
     need(time.monotonic_ns()<deadline_ns,"NATIVE_DEADLINE")
     is_out=key.fileobj is child.stdout
     limit=(max_output_bytes-len(output)+1) if is_out else (max_stderr_bytes-stderr_count+1)
     try:part=os.read(key.fd,min(65536,limit))
     except BlockingIOError:continue
     if not part:sel.unregister(key.fileobj);continue
     if is_out:
      need(len(output)+len(part)<=max_output_bytes,"NATIVE_WORKER_OUTPUT_LIMIT");output.extend(part)
     else:
      stderr_count+=len(part);need(stderr_count<=max_stderr_bytes,"NATIVE_WORKER_STDERR_LIMIT")
  remaining=(deadline_ns-time.monotonic_ns())/1e9;need(remaining>0,"NATIVE_DEADLINE")
  child.wait(timeout=remaining);need(time.monotonic_ns()<=deadline_ns,"NATIVE_DEADLINE")
  need(child.returncode==0,"NATIVE_WORKER_FAILED")
  ok=True;return bytes(output)
 except subprocess.TimeoutExpired:raise NativeEvidenceError("NATIVE_DEADLINE") from None
 finally:
  if not ok:
   try:os.killpg(child.pid,signal.SIGKILL)
   except ProcessLookupError:pass
  child.stdout.close();child.stderr.close()
  child.wait()

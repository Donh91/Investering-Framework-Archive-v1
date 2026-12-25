#!/usr/bin/env python3
"""Detached current native source→RANGE_PHASE dry-witness proposal, NO issue.
Native source candidate, current main and transport clocks must come from the
actual independently authorized native reader. Unit fixture below grants nothing.
"""
import csv, io, json, hashlib, math, re, copy, time
from datetime import datetime,timezone,timedelta
from decimal import Decimal,InvalidOperation
H=3600000
MODEL_SHA="23c7cdfdfec93d2d87acf67c45f9068781059c78d4813cf56acb2d13d425d426"
MODEL_BLOB="7fb563c5d6c1eba5153b8781ebe296e76f26076c"
ATTEST_BLOB="94fadd45184dbaac0de234c21e97e570a22c6dec"
def require(ok,why):
    if not ok: raise ValueError(why)
def git_blob(b):
    return hashlib.sha1(f"blob {len(b)}\0".encode()+b).hexdigest()
def hex40(x):return type(x) is str and re.fullmatch(r"[a-f0-9]{40}",x) is not None
def hex64(x):return type(x) is str and re.fullmatch(r"[a-f0-9]{64}",x) is not None
def ms(t):return int(t.timestamp()*1000)
def bind_current_witness(candidate, day_inputs, *, native_scope, model_source, A, M, started_ns, deadline_ns):
    """Pure consistency extension only; no receiver, authority or publication.
    A is exact pinned attestation helpers. M is exact pinned pure model.
    candidate MUST originate from actual prepare_neutral14_prospective_candidate,
    not caller-created dict; integration independently enforces this provenance.
    day_inputs are exact raw objects already read by authorized native transport.
    """
    require(candidate.get("status")=="PROSPECTIVE_INPUT_CANDIDATE_NO_ISSUE","NATIVE_CANDIDATE_REQUIRED")
    p=candidate["provenance"];rows=candidate["rows"];days=candidate["day_evidence"]
    require(p.get("contract")=="CN_NEUTRAL14_NATIVE_PROSPECTIVE_INPUT_CANDIDATE_v1" and p.get("source_class")=="NEUTRAL14_DURABLE_NATIVE_SOURCE_v1","NATIVE_CANDIDATE_CONTRACT")
    require(type(started_ns) is int and type(deadline_ns) is int and 0<deadline_ns-started_ns<=120_000_000_000 and started_ns<=time.monotonic_ns()<=deadline_ns,"TOTAL_DEADLINE")
    snap=p["snapshot_sha"];cut=p["actual_cut_unix_ms"];origin=cut//H*H
    require(hex40(snap) and type(cut) is int and cut>0 and native_scope["source_snapshot"]==snap,"SOURCE_SNAPSHOT")
    require(all(hex40(native_scope[k]) for k in ("main_before","main_after")) and all(native_scope[k]["source_snapshot"]==snap and native_scope[k]["observed_main"]==native_scope[v] for k,v in (("before_equivalence","main_before"),("after_equivalence","main_after"))),"DRIFT_SCOPE_BINDING")
    require(native_scope["cut_ms"]==cut and type(native_scope["run"]) is int and native_scope["run"]>0 and native_scope["attempt"]==1 and hex40(native_scope["reviewed_head"]) and hex40(native_scope["code_head"]),"NATIVE_SCOPE")
    start=A["_clock"](p["read_started_utc"]);end=A["_clock"](p["read_completed_utc"])
    require(ms(start)<=ms(end)<=cut and ms(start)//H==ms(end)//H==cut//H,"WITNESS_CLOCK_ROLLOVER")
    require(type(native_scope["total_elapsed_ns"]) is int and 0<=p["elapsed_ns"]<=native_scope["total_elapsed_ns"]<=120_000_000_000 and p["deadline_ns"]==deadline_ns-started_ns,"TOTAL_DEADLINE")
    require(len(day_inputs)==len(days)==29 and len(rows)==1346 and hex64(p["tape_sha256"]) and hex64(p["source_receipt_sha256"]),"SOURCE_COUNTS")
    require(A["_sha"](A["_canonical"](rows))==p["tape_sha256"] and A["_sha"](A["_canonical"](days))==p["source_receipt_sha256"],"NATIVE_RECEIPT_HASH")
    require(A["_sha"](model_source)==MODEL_SHA and git_blob(model_source)==MODEL_BLOB,"MODEL_PIN")
    evid={d["csv_path"]:d for d in days}
    require(len(evid)==29,"DAY_DUPLICATE")
    line_map={};custody={}
    for csv_raw,manifest_raw,expected,*_ in day_inputs:
        require(time.monotonic_ns()<=deadline_ns,"TOTAL_DEADLINE")
        d=evid.pop(expected["csv_path"],None)
        require(d is not None and d["snapshot_sha"]==expected["snapshot_sha"]==snap and d["manifest_path"]==expected["manifest_path"],"DAY_IDENTITY")
        require(git_blob(csv_raw)==d["csv_blob_sha"]==expected["csv_blob_sha"] and git_blob(manifest_raw)==d["manifest_blob_sha"]==expected["manifest_blob_sha"] and A["_sha"](csv_raw)==d["csv_sha256"] and A["_sha"](manifest_raw)==d["manifest_sha256"],"DAY_BYTES")
        state=d["artifact_custody"]
        require(state in ("AVAILABLE_ZIP_BYTES_VERIFIED","RETENTION_ELAPSED_NATIVE_RECEIPT_ONLY") and d["raw_provider_bytes_reverified"] is (state=="AVAILABLE_ZIP_BYTES_VERIFIED"),"CUSTODY_CLASS")
        custody[state]=custody.get(state,0)+1
        require(hex64(d["native_receipt_sha256"]) and type(d["known_ms"]) is int and d["known_ms"]<=cut,"DAY_NATIVE_CLOCK")
        lines=csv_raw.splitlines(keepends=True)
        header=next(csv.reader([lines[0].decode("utf-8")],strict=True))
        require(len(header)==len(set(header)),"CSV_DUPLICATE_HEADER")
        for raw in lines[1:]:
            cols=next(csv.reader([raw.decode("utf-8")],strict=True));require(len(cols)==len(header),"CSV_SHAPE")
            x=dict(zip(header,cols));at=ms(A["_clock"](x["timestamp_utc"]))
            if not origin-673*H<=at<origin:continue
            require(x["spot_status"]=="PASS" and at%H==0 and at+H<=ms(A["_clock"](x["source_window_end_utc"]))<=d["known_ms"],"CSV_SOURCE_CLOCK")
            for asset,symbol in (("btc","BTCUSDT"),("eth","ETHUSDT")):
                k=(at,symbol);require(k not in line_map,"CSV_DUPLICATE")
                ohlc=tuple(float(v) for v in A["_ohlc"]([x[asset+"_"+k] for k in ("open","high","low","close")]))
                require(all(math.isfinite(v) and v>0 for v in ohlc),"CSV_PRICE")
                line_map[k]=(ohlc,A["_sha"](raw),d["known_ms"])
    require(not evid and len(line_map)==1346,"SOURCE_GRID")
    model_rows={"BTCUSDT":[],"ETHUSDT":[]}
    expected_pairs=[(at,sym) for at in range(origin-673*H,origin,H) for sym in ("BTCUSDT","ETHUSDT")]
    require([(r["open_ms"],r["symbol"]) for r in rows]==expected_pairs,"TAPE_GRID")
    for r in rows:
        k=(r["open_ms"],r["symbol"]);ohlc,row_hash,known=line_map.pop(k)
        require(r["venue"]=="BINANCE_SPOT" and r["quote"]=="USDT" and r["close_ms"]==k[0]+H-1 and r["known_ms"]==known and r["original_row_sha256"]==row_hash and r["close"]==ohlc[3] and k[0]+H<=known<=cut,"TAPE_LINE_BINDING")
        seq=model_rows[k[1]];m={"symbol":k[1],"venue":"BINANCE_SPOT","end_ms":k[0]+H,"known_at_ms":known,"source_payload_sha256":row_hash,"close":ohlc[3]}
        if seq:m.update(open_ms=k[0],open=ohlc[0],high=ohlc[1],low=ohlc[2])
        seq.append(m)
    require(not line_map and all(len(x)==673 for x in model_rows.values()),"MODEL_SHAPE")
    btc=model_rows["BTCUSDT"];eth=model_rows["ETHUSDT"]
    close_b=[x["close"] for x in btc];close_e=[x["close"] for x in eth]
    bars=[(x["open"],x["high"],x["low"],x["close"]) for x in btc[1:]]
    results=[]
    for horizon in (336,720):
        a=M["_range_phase_math"](close_b,close_e,bars,horizon)
        b=M["_range_phase_math"](close_b,close_e,bars,horizon)
        require(a==b and math.isfinite(a[0]),"MODEL_NONDETERMINISM")
        results.append({"hours":horizon,"private_dry_math_result":a})
    # Deliberately never call experimental_btc_reference: it needs separate
    # actual issuer admission. No values, paths or model probabilities returned.
    total=time.monotonic_ns()-started_ns
    require(p["elapsed_ns"]<=total<=deadline_ns-started_ns,"TOTAL_DEADLINE")
    native_scope={**native_scope,"total_elapsed_ns":total}
    out={"contract":"RANGE_PHASE_CURRENT_NATIVE_SOURCE_MODEL_WITNESS_v1",
         "status":"SOURCE_INPUT_MODEL_MATH_ONLY_NO_ISSUE",
         "source_snapshot_sha":snap,"witness_asof_ms":cut,"settled_origin_ms":origin,
         "source_tape_sha256":p["tape_sha256"],"source_receipt_sha256":p["source_receipt_sha256"],
         "model_sha256":MODEL_SHA,"model_blob":MODEL_BLOB,"model_input_sha256":M["seal"](model_rows),
         "dry_math_digest":M["seal"](results),"horizons_h":[336,720],"paired_closes":673,
         "btc_ohlc":672,"day_count":29,"custody":custody,"native_scope":native_scope,
         "source_admission":False,"forecast_issued":False,"publication_authority":False}
    return {**out,"witness_digest":M["seal"](out)}


# Temporary protected PR witness driver. This is never an issuer.
import os,sys,pathlib,subprocess
REPO="Donh91/Investering-Framework-Archive-v1"
BRANCH="chief/forward14-neutral-source-20261222"
BASE_HEAD="b6fb1d227d966a8cb99b6d39b30e5dd5f244a6f1"
# Existing main has no 14D issuer integration; branch contains dormant OFF code.
SOURCE_WEEKLY_BLOB="d0038900f055c076da903b98676b94546762d55c"
CODE_PINS={
 "scripts/cycle_navigator/native_source_reader_14d.py":"2780efcb728c7ff4d0368ea72cb31cd15a9d4d1d",
 "scripts/cycle_navigator/native_source_lineage_14d.py":"ed4bf9c343e5251b7d5dab2f5720044f5c616149",
 "scripts/cycle_navigator/price_input_attestation.py":ATTEST_BLOB,
 ".github/workflows/cycle-navigator-weekly-publication.yml":"98d713a48d0b7c2b3f1207d449017aea30e17003",
}
def event_gate(env,event,review_head):
    pr=event.get("pull_request") or {};head=pr.get("head") or {};base=pr.get("base") or {}
    require(env.get("GITHUB_REPOSITORY")==REPO and env.get("GITHUB_EVENT_NAME")=="pull_request" and env.get("GITHUB_RUN_ATTEMPT")=="1" and env.get("GITHUB_REF")=="refs/pull/2567/merge","WITNESS_NATIVE_EVENT")
    require(event.get("action")=="synchronize" and event.get("before")==BASE_HEAD and event.get("after")==head.get("sha"),"WITNESS_ONE_TRANSITION")
    require(type(pr.get("number")) is int and pr["number"]==2567 and pr.get("draft") is True and head.get("ref")==BRANCH and (head.get("repo") or {}).get("full_name")==REPO and base.get("ref")=="main" and (base.get("repo") or {}).get("full_name")==REPO,"WITNESS_PR_SCOPE")
    require(hex40(head.get("sha")) and head["sha"]==review_head and review_head!=BASE_HEAD,"WITNESS_REVIEW_HEAD")
    require(re.fullmatch(r"[1-9]\d*",env.get("GITHUB_RUN_ID","")) is not None,"WITNESS_RUN_ID")
    return head["sha"]
def git_head(path):
    p=subprocess.run(["git","--no-optional-locks","-c","protocol.allow=never","-C",str(path),"rev-parse","--verify","HEAD^{commit}"],capture_output=True,check=True,timeout=5,env={**os.environ,"GIT_NO_LAZY_FETCH":"1","GIT_TERMINAL_PROMPT":"0"})
    return p.stdout.decode("ascii").strip()
def source_off(body):
    require(git_blob(body)==SOURCE_WEEKLY_BLOB,"WITNESS_SOURCE_OFF_POLICY")
    return True
def latest_sibling(day_inputs):
    require(len(day_inputs)==29,"SOURCE_DAY_COUNT")
    paths=[args[2]["csv_path"] for args in day_inputs]
    require(len(set(paths))==29,"SOURCE_DAY_COUNT")
    latest=day_inputs[paths.index(max(paths))]
    run=latest[3];native=latest[6]
    intr=[j for j in native.native_jobs if j["name"]=="intraday"]
    require(run.get("status")=="completed" and run.get("conclusion")=="success"
            and len(intr)==1 and intr[0].get("status")=="completed" and intr[0].get("conclusion")=="success"
            and bool(native.sibling_changed_paths),"CURRENT_SIBLING_NOT_DURABLE_SUCCESS")
    return {"run_id":run["id"],"job_id":intr[0]["id"],"changed_path_count":len(native.sibling_changed_paths)}
def final_clock(window,cut,sample,wall,ns):
    start=window.started_utc;end=window.completed_utc
    s=window.started_monotonic_ns;t=window.completed_monotonic_ns
    require(all(x.utcoffset()==timedelta(0) for x in (start,end,sample.observed_utc,wall)),"FINAL_CLOCK")
    require(ms(start)<=ms(end)<=cut<=ms(sample.observed_utc)<=ms(wall)
            and ms(start)//H==ms(wall)//H,"CURRENT_MAIN_OR_HOUR_MOVED")
    require(s<=t<=sample.observed_monotonic_ns<=ns<=window.deadline_monotonic_ns,"TOTAL_DEADLINE")
    for wall_delta,mono_delta in (((sample.observed_utc-start).total_seconds(),sample.observed_monotonic_ns-s),
                                 ((wall-start).total_seconds(),ns-s),
                                 ((sample.observed_utc-end).total_seconds(),sample.observed_monotonic_ns-t),
                                 ((wall-sample.observed_utc).total_seconds(),ns-sample.observed_monotonic_ns)):
        require(abs(wall_delta*1_000_000_000-mono_delta)<=2_000_000_000,"FINAL_CLOCK_DISAGREEMENT")
# Exact allowlist for unrelated operations recovery-only drift.
RECOVERY="09_SOURCE_QA/native_market_recovery/"
RECOVERY_LEAF=re.compile(RECOVERY+r"decisions/[0-9]{4}/[0-9]{2}/[0-9]{2}/[0-9]{6}_[a-f0-9]{12}\.json")
AGENTS_PIN="c603f829d5aeefaeb97c0684422c8936da2f9d01"
def tree_map(sha,doc):
    require(hex40(sha) and doc.get("sha")==sha and doc.get("truncated") is False and type(doc.get("tree")) is list,"DRIFT_TREE_INCOMPLETE")
    out={}
    for e in doc["tree"]:
        path=e.get("path");mode=e.get("mode");typ=e.get("type");obj=e.get("sha")
        require(type(path) is str and path and "/" not in path and "\x00" not in path and path not in (".","..") and path not in out and hex40(obj),"DRIFT_TREE_ENTRY")
        require((mode,typ) in (("040000","tree"),("100644","blob"),("100755","blob"),("120000","blob"),("160000","commit")),"DRIFT_TREE_MODE")
        out[path]=(mode,typ,obj)
    raw=b"".join(mode.lstrip("0").encode()+b" "+path.encode("utf-8")+b"\x00"+bytes.fromhex(obj)
       for path,(mode,typ,obj) in sorted(out.items(),key=lambda item:item[0].encode("utf-8")+(b"/" if item[1][1]=="tree" else b"")))
    require(hashlib.sha1(f"tree {len(raw)}\x00".encode()+raw).hexdigest()==sha,"DRIFT_TREE_HASH")
    return out
def safe_change(path,old,new):
    require(new is not None and new[:2]==("100644","blob"),"DRIFT_UNRELATED_PATH_REQUIRED")
    if path in (RECOVERY+"LATEST.json",RECOVERY+"STATE.json"):
        require(old is not None and old[:2]==("100644","blob"),"DRIFT_UNRELATED_PATH_REQUIRED")
    else:
        require(old is None and RECOVERY_LEAF.fullmatch(path) is not None,"DRIFT_UNRELATED_PATH_REQUIRED")
        date=path[len(RECOVERY+"decisions/"):len(RECOVERY+"decisions/")+10]
        datetime.strptime(date,"%Y/%m/%d")
def compare_trees(old,new,api,cache,prefix=""):
    if old==new:return []
    for h in (old,new):
        if h not in cache:cache[h]=tree_map(h,api.tree(h))
    a,b=cache[old],cache[new];rows=[]
    for name in sorted(a.keys()|b.keys()):
        x,y=a.get(name),b.get(name)
        if x==y:continue
        path=prefix+name
        if x and y and x[:2]==y[:2]==("040000","tree"):
            require(path in ("09_SOURCE_QA","09_SOURCE_QA/native_market_recovery") or path.startswith(RECOVERY+"decisions") and re.fullmatch(RECOVERY+r"decisions(?:/[0-9]{4}(?:/[0-9]{2}(?:/[0-9]{2})?)?)?",path),"DRIFT_UNRELATED_PATH_REQUIRED")
            rows+=compare_trees(x[2],y[2],api,cache,path+"/")
        else:
            safe_change(path,x,y)
            rows.append((path,x,y))
        require(len(rows)<=16,"DRIFT_PATH_CENSUS_LIMIT")
    require(rows,"DRIFT_EMPTY_TREE_CHANGE")
    return rows
def commit_meta(sha,doc):
    require(hex40(sha) and doc.get("sha")==sha and type(doc.get("tree")) is dict and hex40(doc["tree"].get("sha")) and type(doc.get("parents")) is list and len(doc["parents"])==1 and hex40(doc["parents"][0].get("sha")),"DRIFT_FIRST_PARENT")
    return doc["tree"]["sha"],doc["parents"][0]["sha"]
def source_equivalence(base,base_tree,tip,api,cache):
    require(hex40(base) and hex40(base_tree) and hex40(tip),"DRIFT_HEAD_ID")
    if base==tip:return {"source_snapshot":base,"observed_main":tip,"commits":[]}
    chain=[];current=tip
    while current!=base:
        require(len(chain)<4 and current not in {x[0] for x in chain},"DRIFT_CHAIN_LIMIT")
        key="commit:"+current
        if key not in cache:cache[key]=commit_meta(current,api.commit(current))
        tree,parent=cache[key];chain.append((current,tree,parent));current=parent
    previous=base_tree;rows=[]
    for commit,tree,parent in reversed(chain):
        delta=compare_trees(previous,tree,api,cache)
        rows.append({"commit":commit,"parent":parent,"tree":tree,"changes":delta})
        previous=tree
    return {"source_snapshot":base,"observed_main":tip,"commits":rows}
def extend_equivalence(prior,new):
    require(prior["source_snapshot"]==new["source_snapshot"] and new["commits"][:len(prior["commits"])]==prior["commits"],"DRIFT_NONMONOTONIC")
    return new
def source_root_tree(path):
    p=subprocess.run(["git","--no-optional-locks","-c","protocol.allow=never","-C",str(path),"rev-parse","--verify","HEAD^{tree}"],capture_output=True,check=True,timeout=5,env={**os.environ,"GIT_NO_LAZY_FETCH":"1","GIT_TERMINAL_PROMPT":"0"})
    sha=p.stdout.decode("ascii").strip();require(hex40(sha),"DRIFT_BASE_TREE")
    return sha
def drift_reader(get,transport):
    # Same exact authenticated native GET origin, deadline, strict JSON and
    # redirect refusal as existing reader; only two new fixed read-only routes.
    import urllib.request
    class Read:
        def read(self,kind,sha):
            require(kind in ("commits","trees") and hex40(sha),"DRIFT_ROUTE")
            request=urllib.request.Request(transport.API+"/git/"+kind+"/"+sha,method="GET",headers={"Accept":"application/vnd.github+json","Authorization":"Bearer "+get._token,"X-GitHub-Api-Version":"2022-11-28","User-Agent":"CN-Neutral14-ReadOnly/2"})
            try:
                with get._opener.open(request,timeout=get._remaining()) as res:
                    require(res.status==200 and res.geturl()==request.full_url and res.headers.get("Content-Encoding","identity")=="identity" and "Link" not in res.headers,"DRIFT_HTTP_INVALID")
                    raw=bytearray();limit=2_000_000
                    while True:
                        get._remaining();part=res.read1(min(65536,limit+1-len(raw))) if hasattr(res,"read1") else res.read(min(65536,limit+1-len(raw)))
                        get._remaining()
                        if not part:break
                        raw.extend(part);require(len(raw)<=limit,"DRIFT_BODY_LIMIT")
                return transport.strict_json(bytes(raw))
            except (ValueError,transport.NativeEvidenceError):raise
            except Exception:raise ValueError("DRIFT_READ_UNAVAILABLE") from None
        def tree(self,sha):return self.read("trees",sha)
        def commit(self,sha):return self.read("commits",sha)
    return Read()

def execute_native(env):
    root=pathlib.Path(env["GITHUB_WORKSPACE"]).resolve()
    review,code,source=(root/x for x in ("review","code","source"))
    review_head=event_gate(env,json.loads(pathlib.Path(env["GITHUB_EVENT_PATH"]).read_bytes()),git_head(review))
    require(git_head(code)==BASE_HEAD,"WITNESS_CODE_HEAD")
    for path,blob in CODE_PINS.items():
        require(git_blob((code/path).read_bytes())==blob,"WITNESS_CODE_PIN")
    weekly=".github/workflows/cycle-navigator-weekly-publication.yml"
    require(git_blob((review/weekly).read_bytes())==CODE_PINS[weekly] and b"CN_NEUTRAL14_OWNER_ENABLED: '0'" in (code/weekly).read_bytes(),"WITNESS_OFF_POLICY")
    # Explicit read-only scope: no producer workflow or freeze pointer invocation.
    model_source=(review/"scripts/cycle_navigator/range_phase_detached_model_v1.py").read_bytes()
    require(git_blob(model_source)==MODEL_BLOB and hashlib.sha256(model_source).hexdigest()==MODEL_SHA,"MODEL_PIN")
    sys.path.insert(0,str(code))
    from scripts.cycle_navigator import price_input_attestation as attestation
    from scripts.cycle_navigator import native_source_reader_14d as transport
    NativeGET=transport.NativeGET
    from scripts.cycle_navigator.native_source_lineage_14d import GitSnapshot,collect_daily_inputs
    model={};exec(compile(model_source,"<exact pinned model>","exec"),model)
    holder={}
    def read_batch(deadline):
        # The exact native source must be dynamic current main AFTER successful
        # source+intraday; collect_daily_inputs validates both native siblings.
        get=NativeGET(token=env["GITHUB_TOKEN"],deadline_ns=deadline)
        snap=git_head(source)
        require(hex40(snap),"SOURCE_SNAPSHOT")
        base_tree=source_root_tree(source);api=drift_reader(get,transport);cache={}
        before=get.main().value;before_eq=source_equivalence(snap,base_tree,before,api,cache)
        for path in (code,review,source):require(git_blob((path/"AGENTS.md").read_bytes())==AGENTS_PIN,"WITNESS_AGENTS_PIN")
        source_off((source/weekly).read_bytes())
        git=GitSnapshot(source,snap,deadline)
        now=datetime.now(timezone.utc)
        day_inputs,_=collect_daily_inputs(git,get,now)
        after=get.main().value;after_eq=extend_equivalence(before_eq,source_equivalence(snap,base_tree,after,api,cache))
        holder.update(get=get,snap=snap,base_tree=base_tree,api=api,cache=cache,before=before,after=after,before_eq=before_eq,after_eq=after_eq)
        return day_inputs,snap
    day_inputs,window,snapshot=attestation.measure_neutral14_read_only_batch(read_batch,limit_seconds=120)
    get=holder["get"];asof=datetime.now(timezone.utc)
    candidate=attestation.prepare_neutral14_prospective_candidate(day_inputs,window=window,issued_at=asof,snapshot_sha=snapshot)
    require(candidate.get("status")=="PROSPECTIVE_INPUT_CANDIDATE_NO_ISSUE",candidate.get("reason") if candidate.get("reason") in SAFE_REASONS else "WITNESS_NATIVE_SOURCE_HOLD")
    cut=candidate["provenance"]["actual_cut_unix_ms"]
    current_sibling=latest_sibling(day_inputs)
    scope={"main_before":holder["before"],"main_after":holder["after"],"source_snapshot":snapshot,"before_equivalence":holder["before_eq"],"after_equivalence":holder["after_eq"],
           "cut_ms":cut,"run":int(env["GITHUB_RUN_ID"]),"attempt":1,"reviewed_head":review_head,
           "code_head":BASE_HEAD,"total_elapsed_ns":time.monotonic_ns()-window.started_monotonic_ns}
    receipt=bind_current_witness(candidate,day_inputs,native_scope=scope,model_source=model_source,A=vars(attestation),M=model,started_ns=window.started_monotonic_ns,deadline_ns=window.deadline_monotonic_ns)
    # Final authenticated native main/clock observation AFTER dry math; no issuer.
    source_off((source/weekly).read_bytes())
    sample=get.main();final_equivalence=extend_equivalence(holder["after_eq"],source_equivalence(snapshot,holder["base_tree"],sample.value,holder["api"],holder["cache"]))
    final_sample=get.main();final_main=final_sample.value;final_wall=datetime.now(timezone.utc);final_ns=time.monotonic_ns()
    require(final_main==sample.value,"DRIFT_MOVED_DURING_FINAL_PROOF")
    final_clock(window,cut,final_sample,final_wall,final_ns)
    final={"contract":"RANGE_PHASE_CURRENT_NATIVE_SOURCE_MODEL_WITNESS_RESULT_v1","status":"NATIVE_SOURCE_AND_MODEL_DRY_WITNESS_PASS_NO_ISSUE","readback_main":final_main,
           "readback_at_utc":final_wall.isoformat(),"native_sample_at_utc":final_sample.observed_utc.isoformat(),
           "total_elapsed_ns":final_ns-window.started_monotonic_ns,"witness":receipt,"final_source_equivalence":final_equivalence,"current_sibling":current_sibling,"source_weekly_blob":SOURCE_WEEKLY_BLOB,"producer_invoked":False,
           "source_admission":False,"forecast_issued":False,"publication_authority":False,"official_producer_enabled":False}
    sealed={**final,"result_digest":model["seal"](final)}
    # The outer process kill caps the entire driver, including this seal.
    final_clock(window,cut,final_sample,datetime.now(timezone.utc),time.monotonic_ns())
    return sealed
SAFE_REASONS=frozenset(["DRIFT_NONMONOTONIC","AVAILABLE_ZIP_BYTES_VERIFIED","BINANCE","BINANCE_SPOT","BTCUSDT","COMPLETE","COMPLETE_CANDIDATE_LOCAL_NO_PUSH","CSV_DUPLICATE","CSV_DUPLICATE_HEADER","CSV_PRICE","CSV_SHAPE","CSV_SOURCE_CLOCK","CURRENT_MAIN_OR_HOUR_MOVED","CURRENT_SIBLING_NOT_DURABLE_SUCCESS","CUSTODY_CLASS","DAY_BYTES","DAY_DUPLICATE","DAY_IDENTITY","DAY_NATIVE_CLOCK","DRIFT_BASE_TREE","DRIFT_BODY_LIMIT","DRIFT_CHAIN_LIMIT","DRIFT_EMPTY_TREE_CHANGE","DRIFT_FIRST_PARENT","DRIFT_HEAD_ID","DRIFT_HTTP_INVALID","DRIFT_MOVED_DURING_FINAL_PROOF","DRIFT_PATH_CENSUS_LIMIT","DRIFT_READ_UNAVAILABLE","DRIFT_ROUTE","DRIFT_SCOPE_BINDING","DRIFT_TREE_ENTRY","DRIFT_TREE_HASH","DRIFT_TREE_INCOMPLETE","DRIFT_TREE_MODE","DRIFT_UNRELATED_PATH_REQUIRED","ENABLED_BASELINE_ALLOCATION","ENABLED_BASELINE_NOT_7D","ENABLED_BASELINE_OUTPUT_CENSUS","ENABLED_BASELINE_STATE_CONFLICT","ENABLED_CANDIDATE_OWNER_CONFLICT","ENABLED_MAIN_MOVED_DURING_SELECTION","ENABLED_OWNER_GUARD_BINDING","ENABLED_OWNER_GUARD_REQUIRED","ETHUSDT","FINALIZER_DEADLINE","FINALIZER_REQUIRED_FAILED","FINAL_CLOCK","FINAL_CLOCK_DISAGREEMENT","GITHUB_ACTIONS","GITHUB_EVENT_NAME","GITHUB_EVENT_PATH","GITHUB_JOB","GITHUB_REF","GITHUB_REPOSITORY","GITHUB_REPOSITORY_ID","GITHUB_RUN_ATTEMPT","GITHUB_RUN_ID","GITHUB_SHA","GITHUB_TOKEN","GITHUB_WORKFLOW_REF","GITHUB_WORKFLOW_SHA","GITHUB_WORKSPACE","GIT_AUTHOR_EMAIL","GIT_AUTHOR_NAME","GIT_COMMITTER_EMAIL","GIT_COMMITTER_NAME","GIT_INDEX_FILE","GIT_NO_LAZY_FETCH","GIT_TERMINAL_PROMPT","HEAD","HOLD_NO_ISSUE","HOLD_OWNER_MOVED_NO_PUSH","HOME","ISSUE_CLOCK_UNZONED","LASTLOOK_CENSUS","LASTLOOK_DECISION_MOVED","LASTLOOK_MM_ID","LASTLOOK_NATIVE_MAIN","LASTLOOK_NATIVE_MAIN_MOVED","LASTLOOK_ORIGINAL_OWNER","LASTLOOK_OUTPUT_CENSUS","LASTLOOK_OWNER_ID","LASTLOOK_OWNER_JOB","LASTLOOK_OWNER_RUN","LASTLOOK_OWNER_RUNTIME","LASTLOOK_PATH","LASTLOOK_PIN_DUPLICATE","LASTLOOK_PIN_MISSING","LASTLOOK_PIN_SCOPE","LASTLOOK_PIN_SHAPE","LASTLOOK_PREVIOUS_WEEK","LASTLOOK_SOURCE_BLOB_MISMATCH","LASTLOOK_SOURCE_CENSUS","LASTLOOK_SOURCE_DUPLICATE","LASTLOOK_SOURCE_PATH","LASTLOOK_SOURCE_SNAPSHOT","LASTLOOK_STATE","LASTLOOK_TARGET_ALREADY_ISSUED","LASTLOOK_TARGET_ID","LOCAL_VARIANT_GIT_FAILED","MODEL_INPUT_WEEKLY_PRICE_FRAME_MISMATCH","MODEL_NONDETERMINISM","MODEL_PIN","MODEL_SHAPE","NATIVE_ARTIFACT_CENSUS","NATIVE_ARTIFACT_DUPLICATE","NATIVE_ARTIFACT_ID","NATIVE_ATTEMPT_ID","NATIVE_AUTH_UNAVAILABLE","NATIVE_BAD_JSON","NATIVE_BODY_LIMIT","NATIVE_CANDIDATE_CONTRACT","NATIVE_CANDIDATE_REQUIRED","NATIVE_CLOCK_INVALID","NATIVE_CONTENT_ENCODING","NATIVE_DEADLINE","NATIVE_DUPLICATE_JSON_KEY","NATIVE_HTTP_STATUS","NATIVE_ID_INVALID","NATIVE_JOB_CENSUS","NATIVE_JOB_DUPLICATE","NATIVE_JOB_ID","NATIVE_JSON_SHAPE","NATIVE_LIST_TRUNCATED","NATIVE_MAIN_ID","NATIVE_NONFINITE_JSON","NATIVE_OWNER_BASELINE_GUARD_NO_PUSH","NATIVE_OWNER_OBSERVED_NO_ISSUE","NATIVE_RECEIPT_HASH","NATIVE_REDIRECT_HOST","NATIVE_REDIRECT_REFUSED","NATIVE_REPO_ID","NATIVE_ROUTE_REFUSED","NATIVE_SCOPE","NATIVE_SCOPE_OR_SOURCE_OR_MODEL_UNQUALIFIED","NATIVE_SOURCE_AND_MODEL_DRY_WITNESS_PASS_NO_ISSUE","NATIVE_TRANSPORT_UNAVAILABLE","NATIVE_WORKER_COMMAND","NATIVE_WORKER_FAILED","NATIVE_WORKER_OUTPUT_LIMIT","NATIVE_WORKER_STDERR_LIMIT","NATIVE_WORKFLOW_PATH","NEUTRAL14_PRECONSUMPTION_OVERLAY_ONLY","ORIGINAL_BYTES_AND_SOURCE_BOUND_NOT_RELEASED","ORIGINAL_OHLC_INCONSISTENT","ORIGINAL_PRICE_INVALID","ORIGINAL_RAW_BYTES_MISSING","ORIGINAL_RAW_CANDLE_INVALID","ORIGINAL_RAW_JSON_INVALID","ORIGINAL_RAW_OVERLAP_CONFLICT","ORIGINAL_RAW_RECEIPT_MISSING","ORIGINAL_RAW_RESPONSE_HASH_MISMATCH","ORIGINAL_RAW_ROWCOUNT_INVALID","ORIGINAL_RAW_TIME_WINDOW_INVALID","ORIGINAL_RAW_TO_WEEKLY_OHLC_PROOF_MISSING","ORIGINAL_RUN_COMMIT_IDENTITY_INVALID","ORIGINAL_RUN_COMMIT_MISSING","ORIGINAL_RUN_GIT_HISTORY_UNAVAILABLE","ORIGINAL_RUN_MANIFEST_CHANGED","ORIGINAL_SOURCE_RUN_COVERAGE_GAP","ORIGINAL_SOURCE_RUN_EXCESS","ORIGINAL_SPOT_PAIR_OR_QUOTE_UNVERIFIED","ORIGINAL_WEEKLY_PRICE_CSV_MISSING","ORIGINAL_WEEKLY_PRICE_TIMESTAMPS_INVALID","ORIGINAL_WEEKLY_SPOT_STATUS_INVALID","OWNER_ALLOCATION_ID","OWNER_ALLOCATION_MOVED","OWNER_CANDIDATE_PRESEAL_NO_RELEASE","OWNER_CHECKOUT_ID","OWNER_CHECKOUT_MAIN_MOVED","OWNER_CONTEXT","OWNER_CONTEXT_CHECKED_NO_ISSUE","OWNER_EVENT_REF","OWNER_EVENT_REPO","OWNER_EVENT_TOO_LARGE","OWNER_EVENT_UNAVAILABLE","OWNER_JOB_ID","OWNER_LOCAL_GIT_UNAVAILABLE","OWNER_LOCAL_HISTORY","OWNER_LOCAL_REPO","OWNER_NATIVE_CONTEXT_MOVED","OWNER_NATIVE_TRANSPORT_REQUIRED","OWNER_ORIGINAL_ALREADY_FROZEN","OWNER_REMOTE_ID","OWNER_RUNTIME_CONTEXT","OWNER_RUNTIME_ID","OWNER_RUNTIME_PATH","OWNER_RUNTIME_SHA","OWNER_RUN_STATE","OWNER_TRANSPORT_BLOB_MISMATCH","OWNER_TRANSPORT_DIRTY","OWNER_TRANSPORT_IMPORT_UNBOUND","OWNER_TRANSPORT_NOT_TRACKED","OWNER_TRANSPORT_READ_FAILED","OWNER_UPSTREAM_EVENT","OWNER_WORKFLOW_BLOB","OWNER_WORKFLOW_REF","OWNER_WRITER_CODE_DIRTY","PASS","PATH","PREMODEL_SOURCE_PRICE_AND_UNIT_ONLY_NOT_FORECAST_ACCURACY","PROSPECTIVE_INPUT_CANDIDATE_NO_ISSUE","PYTHONDONTWRITEBYTECODE","PYTHONPATH","RAW_ZIP_VERIFIED","REBASED_COMPLETE_OUTPUTS_MATCH_NO_PUSH_AUTHORITY","RETENTION_ELAPSED_LISTED_EXPIRED","RETENTION_ELAPSED_NATIVE_RECEIPT_ONLY","RETENTION_ELAPSED_NO_LISTED_ARTIFACT","SELECT_COMPLETE_14D_NO_PUSH_AUTHORITY","SELECT_COMPLETE_7D_NO_PUSH_AUTHORITY","SOURCE_ADAPTER_MALFORMED","SOURCE_ARTIFACT_AUTH_UNAVAILABLE","SOURCE_ARTIFACT_BYTES","SOURCE_ARTIFACT_CREATION","SOURCE_ARTIFACT_DIGEST","SOURCE_ARTIFACT_EXPIRED_OR_MISSING","SOURCE_ARTIFACT_EXPIRY_UNPROVED","SOURCE_ARTIFACT_FINALIZED","SOURCE_ARTIFACT_MEMBER_CENSUS","SOURCE_ARTIFACT_METADATA_CONFLICT","SOURCE_ARTIFACT_METADATA_COUNT","SOURCE_ARTIFACT_NAME_DUPLICATE","SOURCE_ARTIFACT_NOT_AVAILABLE","SOURCE_ARTIFACT_OBSERVATION_CLOCK","SOURCE_ARTIFACT_PREMATURE_EXPIRY","SOURCE_ARTIFACT_RAW_RECEIPT","SOURCE_ARTIFACT_TOO_LARGE","SOURCE_ARTIFACT_TRANSPORT_UNAVAILABLE","SOURCE_ARTIFACT_UNSAFE_REDIRECT","SOURCE_ARTIFACT_UPLOAD","SOURCE_ARTIFACT_UPLOAD_CONFLICT","SOURCE_ARTIFACT_ZIP_MISMATCH","SOURCE_BLOB_ENTRY","SOURCE_BLOB_HASH","SOURCE_BLOB_MISMATCH","SOURCE_BLOB_SIZE","SOURCE_BOUND_CANDIDATE","SOURCE_CHECKOUT_LOG","SOURCE_CLOCK_INVALID","SOURCE_CLOCK_MISSING","SOURCE_CLOCK_UNZONED","SOURCE_COMMIT_NOT_LINEAR","SOURCE_COMMIT_PATH_CENSUS","SOURCE_COMMIT_PATH_DUPLICATE","SOURCE_COMMIT_SCOPE","SOURCE_COMMIT_SUBJECT","SOURCE_COMPLETED_WEEK_MISMATCH","SOURCE_COUNTS","SOURCE_CSV_CLOCK_OR_STATUS","SOURCE_CSV_EMPTY","SOURCE_CSV_HEADER_DUPLICATE","SOURCE_CSV_NOT_CHANGED","SOURCE_CSV_PATH","SOURCE_CSV_PRICE_NONFINITE","SOURCE_CSV_ROW_SHAPE","SOURCE_CSV_VINTAGE_CHANGED","SOURCE_DAY_CENSUS","SOURCE_DAY_COUNT","SOURCE_DAY_DUPLICATE","SOURCE_DURABLE_OUTPUT_HASH_MISMATCH","SOURCE_FINAL_CLOCK","SOURCE_FINAL_NOT_QUALIFIED","SOURCE_FINAL_PRESEAL_EVIDENCE_MOVED","SOURCE_GIT_ENCODING","SOURCE_GIT_PUSH","SOURCE_GIT_PUSH_COMMIT","SOURCE_GIT_READBACK","SOURCE_GIT_REF_PATH","SOURCE_GIT_REMOTE","SOURCE_GRAPH_CONTRADICTION","SOURCE_GRID","SOURCE_INDEPENDENT_BINDING_MISMATCH","SOURCE_INPUT_MODEL_MATH_ONLY_NO_ISSUE","SOURCE_ISSUE_OR_CAPTURE_CLOCK_INVALID","SOURCE_JOB_CENSUS","SOURCE_JOB_NOT_SUCCESS","SOURCE_JOB_STATE","SOURCE_LAST_TOUCH_UNKNOWN","SOURCE_LOG_ENCODING","SOURCE_LOG_INPUT","SOURCE_MANIFEST_CENSUS","SOURCE_MANIFEST_CLOCK","SOURCE_MANIFEST_CONTRACT","SOURCE_MANIFEST_COVERAGE","SOURCE_MANIFEST_ID","SOURCE_MANIFEST_NOT_NEW","SOURCE_MANIFEST_NOT_UNIQUE","SOURCE_MANIFEST_PATH_ID","SOURCE_MANIFEST_PATH_IDENTITY","SOURCE_MANIFEST_RECEIPT_CONFLICT","SOURCE_MANIFEST_VINTAGE_CHANGED","SOURCE_NATIVE_CANCELED_SIBLING_NOT_CLOSED","SOURCE_NATIVE_CHECKOUT_LOG_MISMATCH","SOURCE_NATIVE_CODE_BLOB_MISMATCH","SOURCE_NATIVE_CODE_BYTES","SOURCE_NATIVE_CODE_UNADMITTED","SOURCE_NATIVE_JOB_CENSUS","SOURCE_NATIVE_JOB_METADATA_CONFLICT","SOURCE_NATIVE_LINEAGE_IDENTITY","SOURCE_NATIVE_LINEAGE_PATH_CONFLICT","SOURCE_NATIVE_MALFORMED","SOURCE_NATIVE_RECORD_MISSING","SOURCE_NATIVE_REQUIRED_STEP","SOURCE_NATIVE_SEQUENCE_IDENTITY","SOURCE_NATIVE_SIBLING_OR_VETO","SOURCE_NATIVE_SIBLING_PATH_UNKNOWN","SOURCE_NATIVE_STEP_CENSUS","SOURCE_OWNER_CANDIDATE_UNAVAILABLE","SOURCE_OWNER_UNAVAILABLE","SOURCE_PAIRED_GRID","SOURCE_PAIR_RECORD_INVALID","SOURCE_PAIR_RECORD_MISSING","SOURCE_PATH_INVALID","SOURCE_PIN_INVALID","SOURCE_PIN_SHAPE","SOURCE_POLICY_CLASS_CONFLICT","SOURCE_POLICY_MIXED","SOURCE_POLICY_REQUIRES_NATIVE_ADAPTER","SOURCE_POLICY_UNKNOWN","SOURCE_PREVIEW_NOT_QUALIFIED","SOURCE_PROSPECTIVE_CLOCK_DISAGREEMENT","SOURCE_PROSPECTIVE_HOUR_ROLLOVER","SOURCE_PROSPECTIVE_ISSUE_CLOCK","SOURCE_PROSPECTIVE_MALFORMED","SOURCE_PROSPECTIVE_OBSERVATION_CLOCK","SOURCE_PROSPECTIVE_OUTER_JOB_GRAPH_CONTRADICTION","SOURCE_PROSPECTIVE_REQUIRED","SOURCE_PROSPECTIVE_SHAPE","SOURCE_PROSPECTIVE_TOTAL_DEADLINE","SOURCE_RAW_GRID_MISMATCH","SOURCE_RAW_STORED_PRICE_MISMATCH","SOURCE_READBACK_AFTER_CUT","SOURCE_READBACK_IDENTITY","SOURCE_READBACK_STEP_MISSING","SOURCE_ROW_WINDOW_CLOCK","SOURCE_RUN_CLOCK","SOURCE_RUN_ID","SOURCE_RUN_IDENTITY","SOURCE_RUN_STATE","SOURCE_SIBLING_CANCELLED_CONFLICT","SOURCE_SIBLING_CHECKOUT","SOURCE_SIBLING_CODE_DRIFT","SOURCE_SIBLING_DUPLICATE_COMMIT","SOURCE_SIBLING_HISTORY","SOURCE_SIBLING_NOOP_UNPROVED","SOURCE_SIBLING_PUSH_PARENT_UNPROVED","SOURCE_SIBLING_PUSH_READBACK","SOURCE_SIBLING_REBASE_UNPROVED","SOURCE_SIBLING_SCOPE","SOURCE_SIBLING_STEP","SOURCE_SNAPSHOT","SOURCE_SNAPSHOT_BINDING","SOURCE_SNAPSHOT_INVALID","SOURCE_SNAPSHOT_LOCAL_MISMATCH","SOURCE_SNAPSHOT_MOVED","SOURCE_STEP_CLOCK","SOURCE_STEP_ID","SOURCE_UTC_CUT_REQUIRED","STRATEGIC_ANCHOR","TAPE_GRID","TAPE_LINE_BINDING","TOTAL_DEADLINE","UNAVAILABLE","UNAVAILABLE_14D_ONLY","USDT","VARIANT_BASELINE_MOVED","VARIANT_CANDIDATE_COMMIT","VARIANT_CN_WEEK","VARIANT_COMPLETE_OUTPUT_CENSUS","VARIANT_ESCROW_BASE_MOVED","VARIANT_ESCROW_PATH","VARIANT_ESCROW_SHAPE","VARIANT_FINAL_BINDING","VARIANT_ID","VARIANT_OUTPUT_CENSUS","VARIANT_OUTPUT_MISSING","VARIANT_PAIR","VARIANT_PARENT","VARIANT_PRECONSUMPTION_COMMIT","VARIANT_PRECONSUMPTION_EMPTY","VARIANT_PRECONSUMPTION_PARENT","VARIANT_REBASE_OUTPUT_CHANGED","VARIANT_REBASE_PATH_CENSUS","VARIANT_STRATEGIC_ANCHOR_HASH","VARIANT_STRATEGIC_ANCHOR_PATH","VARIANT_STRATEGIC_CN_BINDING","VARIANT_TREE","VARIANT_WEEK","VARIANT_WORKTREE_ID","WHOLE_RUN_NOT_SUCCESS_BY_CUT","WHOLE_RUN_TERMINAL","WITNESS_AGENTS_PIN","WITNESS_CLOCK_ROLLOVER","WITNESS_CODE_HEAD","WITNESS_CODE_PIN","WITNESS_NATIVE_EVENT","WITNESS_NATIVE_SOURCE_HOLD","WITNESS_OFF_POLICY","WITNESS_ONE_TRANSITION","WITNESS_PR_SCOPE","WITNESS_REVIEW_HEAD","WITNESS_RUN_ID","WITNESS_SOURCE_OFF_POLICY"])
def main():
    # Deliberately redact all exception text and stdout produced by imports.
    import contextlib
    try:
        with open(os.devnull,"w") as silent,contextlib.redirect_stdout(silent),contextlib.redirect_stderr(silent):
            result=execute_native(os.environ)
    except Exception as exc:
        # Only known static identifiers are printable; never echo arbitrary text.
        reason=str(exc) if type(exc).__name__ in ("ValueError","NativeEvidenceError","LineageError","PriceEvidenceError") and str(exc) in SAFE_REASONS else "NATIVE_SCOPE_OR_SOURCE_OR_MODEL_UNQUALIFIED"
        result={"contract":"RANGE_PHASE_CURRENT_NATIVE_SOURCE_MODEL_WITNESS_RESULT_v1","status":"HOLD_NO_ISSUE","reason":reason,"source_admission":False,"forecast_issued":False,"publication_authority":False,"official_producer_enabled":None,"producer_invoked":False}
        print(json.dumps(result,sort_keys=True));return 1
    print(json.dumps(result,sort_keys=True));return 0
if __name__=="__main__":sys.exit(main())

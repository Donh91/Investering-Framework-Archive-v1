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
    require(hex40(snap) and type(cut) is int and cut>0 and native_scope["main_before"]==native_scope["main_after"]==native_scope["source_snapshot"]==snap,"CURRENT_MAIN_MOVED")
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
BASE_HEAD="99727ef6f8a1b4a539080587d26ffd7a39333f96"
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
    from scripts.cycle_navigator.native_source_reader_14d import NativeGET
    from scripts.cycle_navigator.native_source_lineage_14d import GitSnapshot,collect_daily_inputs
    model={};exec(compile(model_source,"<exact pinned model>","exec"),model)
    holder={}
    def read_batch(deadline):
        # The exact native source must be dynamic current main AFTER successful
        # source+intraday; collect_daily_inputs validates both native siblings.
        get=NativeGET(token=env["GITHUB_TOKEN"],deadline_ns=deadline)
        snap=git_head(source)
        require(hex40(snap) and get.main().value==snap,"CURRENT_MAIN_MOVED")
        source_off((source/weekly).read_bytes())
        git=GitSnapshot(source,snap,deadline)
        now=datetime.now(timezone.utc)
        day_inputs,_=collect_daily_inputs(git,get,now)
        require(get.main().value==snap,"CURRENT_MAIN_MOVED")
        holder.update(get=get,snap=snap)
        return day_inputs,snap
    day_inputs,window,snapshot=attestation.measure_neutral14_read_only_batch(read_batch,limit_seconds=120)
    get=holder["get"];asof=datetime.now(timezone.utc)
    candidate=attestation.prepare_neutral14_prospective_candidate(day_inputs,window=window,issued_at=asof,snapshot_sha=snapshot)
    require(candidate.get("status")=="PROSPECTIVE_INPUT_CANDIDATE_NO_ISSUE","WITNESS_NATIVE_SOURCE_HOLD")
    cut=candidate["provenance"]["actual_cut_unix_ms"]
    current_sibling=latest_sibling(day_inputs)
    scope={"main_before":snapshot,"main_after":get.main().value,"source_snapshot":snapshot,
           "cut_ms":cut,"run":int(env["GITHUB_RUN_ID"]),"attempt":1,"reviewed_head":review_head,
           "code_head":BASE_HEAD,"total_elapsed_ns":time.monotonic_ns()-window.started_monotonic_ns}
    receipt=bind_current_witness(candidate,day_inputs,native_scope=scope,model_source=model_source,A=vars(attestation),M=model,started_ns=window.started_monotonic_ns,deadline_ns=window.deadline_monotonic_ns)
    # Final authenticated native main/clock observation AFTER dry math; no issuer.
    source_off((source/weekly).read_bytes())
    final_sample=get.main(); final_main=final_sample.value; final_wall=datetime.now(timezone.utc); final_ns=time.monotonic_ns()
    require(final_main==snapshot,"CURRENT_MAIN_OR_HOUR_MOVED")
    final_clock(window,cut,final_sample,final_wall,final_ns)
    final={"contract":"RANGE_PHASE_CURRENT_NATIVE_SOURCE_MODEL_WITNESS_RESULT_v1","status":"NATIVE_SOURCE_AND_MODEL_DRY_WITNESS_PASS_NO_ISSUE","readback_main":final_main,
           "readback_at_utc":final_wall.isoformat(),"native_sample_at_utc":final_sample.observed_utc.isoformat(),
           "total_elapsed_ns":final_ns-window.started_monotonic_ns,"witness":receipt,"current_sibling":current_sibling,"source_weekly_blob":SOURCE_WEEKLY_BLOB,"producer_invoked":False,
           "source_admission":False,"forecast_issued":False,"publication_authority":False,"official_producer_enabled":False}
    sealed={**final,"result_digest":model["seal"](final)}
    # The outer process kill caps the entire driver, including this seal.
    final_clock(window,cut,final_sample,datetime.now(timezone.utc),time.monotonic_ns())
    return sealed
def main():
    # Deliberately redact all exception text and stdout produced by imports.
    import contextlib
    try:
        with open(os.devnull,"w") as silent,contextlib.redirect_stdout(silent),contextlib.redirect_stderr(silent):
            result=execute_native(os.environ)
    except Exception:
        result={"contract":"RANGE_PHASE_CURRENT_NATIVE_SOURCE_MODEL_WITNESS_RESULT_v1","status":"HOLD_NO_ISSUE","reason":"NATIVE_SCOPE_OR_SOURCE_OR_MODEL_UNQUALIFIED","source_admission":False,"forecast_issued":False,"publication_authority":False,"official_producer_enabled":None,"producer_invoked":False}
        print(json.dumps(result,sort_keys=True));return 1
    print(json.dumps(result,sort_keys=True));return 0
if __name__=="__main__":sys.exit(main())

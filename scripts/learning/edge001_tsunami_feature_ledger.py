#!/usr/bin/env python3
"""EDGE-001 prospective point-in-time feature ledger. Research only."""
from __future__ import annotations
import argparse,csv,hashlib,io,json,math,subprocess
from bisect import bisect_right
from datetime import datetime,timedelta,timezone
from pathlib import Path

FREEZE_CONTRACT="OFFICIAL_DAILY_COMPASS_v1"
PROTECTION_CONTRACT="COMPASS_PROTECTION_TRACKER_v1"
PRIMARY={"ELEVATED","HIGH","CONFIRMED"}
CONTRACT="EDGE001_TSUNAMI_FEATURE_LEDGER_v1"
INTEGRITY_REVISION="v1.1_PIT_STRICT"
FREEZES=Path("04_MARKET_LEARNING/handlekompas/official/daily")
HOURLY=Path("03_DAILY_CAPTURE_LOGS/hourly")
BREADTH=Path("03_DAILY_CAPTURE_LOGS/breadth_rich")

def parse(v):
    if not isinstance(v,str): return None
    try:
        d=datetime.fromisoformat(v.replace("Z","+00:00"))
        return d.astimezone(timezone.utc) if d.utcoffset() is not None else None
    except ValueError:return None

def finite_number(v):
    if isinstance(v,bool) or not isinstance(v,(int,float)): return None
    x=float(v)
    return x if math.isfinite(x) else None

def csv_number(v):
    if v in (None,""): return None
    try:
        x=float(v)
        return x if math.isfinite(x) else None
    except (TypeError,ValueError): return None

def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def z(d):return d.isoformat().replace("+00:00","Z") if d else None

def legal_knowledge(f):
    issued=parse(f.get("issued_at_utc"))
    if issued is None:return None
    ref=f.get("market_reference") or {}
    obs=parse(ref.get("observation_open_utc"))
    close=obs+timedelta(hours=1) if obs else issued
    return max(issued,close)

def eligible(root):
    out=[]
    base=root/FREEZES
    if not base.exists():return out
    for p in sorted(base.rglob("CMP-*.json")):
        try:f=json.loads(p.read_text())
        except Exception:continue
        t=f.get("protection_tracker") or {};ref=f.get("market_reference") or {};k=legal_knowledge(f)
        if (f.get("contract")==FREEZE_CONTRACT and t.get("contract")==PROTECTION_CONTRACT and
            t.get("data_quality")=="OK" and t.get("pullback_risk_state") in PRIMARY and k and
            finite_number(ref.get("btc_usdt")) is not None and finite_number(ref.get("eth_usdt")) is not None):
            out.append((p,f,t,k))
    return out

class _GitAnswers:
    """One build's git answers at one fixed HEAD; no cross-build or persistent cache."""
    def __init__(self,root):
        self.root=root;self.answers={};self.head=self._run("rev-parse","HEAD")

    def _run(self,*args):
        try:return subprocess.check_output(["git","-C",str(self.root),*args],stderr=subprocess.DEVNULL)
        except Exception:return None

    def ask(self,*args):
        # A failed answer is not kept: the next row asks again, as before.
        if args not in self.answers:
            out=self._run(*args)
            if out is None:return None
            self.answers[args]=out
        return self.answers[args]

    def log(self,rel):
        out=self.ask("log","--reverse","--format=%H|%cI","--",rel.as_posix())
        return None if out is None else out.decode()

    def show(self,rel,commit):return self.ask("show",f"{commit}:{rel.as_posix()}")

    def assert_unchanged(self):
        if self._run("rev-parse","HEAD")!=self.head:
            raise RuntimeError("Git HEAD changed during feature ledger build; retry from a fixed source tree")

def first_commit_exact_csv_row(root,path,row,*,_git=None):
    git=_git if _git is not None else _GitAnswers(root)
    try:rel=path.relative_to(root)
    except ValueError:return {"status":"UNVERIFIED_PATH_OUTSIDE_ROOT"}
    log=git.log(rel)
    if log is None:return {"status":"UNVERIFIED_NO_GIT_HISTORY"}
    target=json.dumps(row,sort_keys=True,separators=(",",":"))
    for line in log.splitlines():
        if "|" not in line:continue
        commit,when=line.split("|",1);raw=git.show(rel,commit)
        if raw is None:continue
        try:
            for candidate in csv.DictReader(io.StringIO(raw.decode("utf-8-sig",errors="replace"))):
                if json.dumps(candidate,sort_keys=True,separators=(",",":"))==target:
                    return {"status":"FOUND","commit":commit,"commit_time_utc":z(parse(when))}
        except Exception:continue
    return {"status":"UNVERIFIED_EXACT_ROW_NOT_FOUND_IN_HISTORY"}

def first_commit_exact_file(root,path,*,_git=None):
    git=_git if _git is not None else _GitAnswers(root)
    try:rel=path.relative_to(root);target=path.read_bytes()
    except Exception:return {"status":"UNVERIFIED_PATH"}
    log=git.log(rel)
    if log is None:return {"status":"UNVERIFIED_NO_GIT_HISTORY"}
    for line in log.splitlines():
        if "|" not in line:continue
        commit,when=line.split("|",1)
        if git.show(rel,commit)==target:return {"status":"FOUND","commit":commit,"commit_time_utc":z(parse(when))}
    return {"status":"UNVERIFIED_EXACT_FILE_NOT_FOUND_IN_HISTORY"}

def hourly_row(root,k,*,_git=None):
    candidates=[]
    for day in (k.date()-timedelta(days=1),k.date()):
        p=root/HOURLY/f"{day:%Y/%m}/{day:%Y-%m-%d}.csv"
        if not p.exists():continue
        try:rows=csv.DictReader(io.StringIO(p.read_text(encoding="utf-8-sig")))
        except Exception:continue
        for r in rows:
            o=parse(r.get("timestamp_utc"))
            if o is None:continue
            candle_close=o+timedelta(hours=1)
            source_end=parse(r.get("source_window_end_utc"))
            # Missing, malformed, or pre-close window-end clocks are not legal
            # source-availability evidence. Never infer availability from the
            # candle close when the owner did not supply an actual source clock.
            if source_end is None or source_end<candle_close:
                continue
            available=source_end
            if available<=k:
                candidates.append((candle_close,available,p,r))
    if not candidates:return None,None,{"status":"UNKNOWN_NO_LEGAL_HOURLY_ROW"}
    candle_close,available,p,r=max(candidates,key=lambda x:(x[0],x[1]))
    hist=first_commit_exact_csv_row(root,p,r,_git=_git)
    commit_time=parse(hist.get("commit_time_utc"))
    pit_verified=hist.get("status")=="FOUND" and commit_time is not None and commit_time<=k
    age=(k-candle_close).total_seconds()/3600
    return r,p,{"status":"OBSERVED","row_timestamp_utc":r.get("timestamp_utc"),"candle_close_utc":z(candle_close),
        "source_window_end_utc":r.get("source_window_end_utc"),"legal_availability_utc":z(available),
        "age_hours_at_warning":age,"first_exact_main_commit":hist,
        "pit_status":"VERIFIED_FIRST_MAIN_COMMIT_PRE_OR_AT_KNOWLEDGE" if pit_verified else "PIT_UNVERIFIED",
        "point_in_time_feature_capture_eligible":pit_verified}

def _breadth_files(root):
    base=root/BREADTH
    return [p for p in base.rglob("*.json") if p.name!="LATEST.json"] if base.exists() else []

def _breadth_stamp(p):
    try:
        st=p.stat()
        return st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns
    except OSError as exc:
        raise RuntimeError("Breadth source snapshot could not establish file identity") from exc

class _BreadthIndex:
    """One build's local source snapshot; no cross-build or persistent cache."""
    def __init__(self,root):
        self.root=root
        paths=_breadth_files(root)
        self.stamps={p:_breadth_stamp(p) for p in paths}
        candidates=[]
        for p in paths:
            try:j=json.loads(p.read_text())
            except OSError as exc:
                # A single failed read would hide this file from every later row.
                raise RuntimeError("Breadth index could not read breadth source") from exc
            except Exception:continue
            if not isinstance(j,dict):continue
            obs=j.get("observation")
            if not isinstance(obs,dict):continue
            life=j.get("lifecycle")
            if not isinstance(life,dict):life={}
            times=[parse(obs.get("cutoff_utc")),parse(j.get("retrieved_at_utc")),parse(life.get("retrieval_complete_time"))]
            times=[x for x in times if x]
            if not times:continue
            # Only retain the parts breadth_context actually consumes.
            candidates.append((max(times),p,{"evidence_semantics":j.get("evidence_semantics"),"aggregate":j.get("aggregate")}))
        # Original max chooses the first enumerated file on equal clocks.
        # Reverse before stable sorting so bisect_right chooses that same file.
        self.candidates=sorted(reversed(candidates),key=lambda x:x[0])
        self.clocks=[x[0] for x in self.candidates]

    def select(self,k):
        i=bisect_right(self.clocks,k)
        return self.candidates[i-1] if i else None

    def assert_unchanged(self):
        if {p:_breadth_stamp(p) for p in _breadth_files(self.root)}!=self.stamps:
            raise RuntimeError("Breadth source changed during feature ledger build; retry from a fixed source tree")

def breadth_context(root,k,*,_index=None,_git=None):
    index=_index if _index is not None else _BreadthIndex(root)
    selected=index.select(k)
    if selected is None:return {"status":"UNAVAILABLE","canonical_compatible":False,"scoring_eligible":False}
    availability,p,j=selected
    sem=j.get("evidence_semantics")
    if not isinstance(sem,dict):sem={}
    hist=first_commit_exact_file(root,p,_git=_git);ct=parse(hist.get("commit_time_utc"))
    pit=hist.get("status")=="FOUND" and ct is not None and ct<=k
    return {"status":"CONTEXT_ONLY_PIT_VERIFIED" if pit else "CONTEXT_ONLY_PIT_UNVERIFIED",
        "path":p.relative_to(root).as_posix(),"source_hash":sha(p),"legal_availability_utc":z(availability),
        "first_exact_main_commit":hist,"canonical_compatible":bool(sem.get("canonical_compatible") is True),
        "evidence_role":sem.get("evidence_role"),"registered_threshold_compatibility":sem.get("registered_threshold_compatibility"),
        "scoring_eligible":False,"aggregate":j.get("aggregate")}

def frow(r,k,meta):
    if not r:return {"state":"UNKNOWN_NO_LEGAL_HOURLY_ROW","knowledge_cutoff_utc":z(k)}
    spot=r.get("spot_status");der=r.get("derivatives_status")
    spot_fields={x:csv_number(r.get(x)) for x in ("btc_close","eth_close","ethbtc_close","btc_taker_buy_quote_share","eth_taker_buy_quote_share","btc_return_1h_pct","eth_return_1h_pct","ethbtc_return_1h_pct")} if spot=="PASS" else None
    der_fields={x:csv_number(r.get(x)) for x in ("btc_oi_change_1h_pct","eth_oi_change_1h_pct","btc_funding_event_rate","eth_funding_event_rate","btc_long_short_ratio","eth_long_short_ratio")} if der=="PASS" else None
    state="OBSERVED" if spot=="PASS" or der=="PASS" else "UNKNOWN_HEALTH_GATES_FAILED"
    return {"state":state,"knowledge_cutoff_utc":z(k),"spot_status":spot,"derivatives_status":der,"spot":spot_fields,"derivatives":der_fields,
        "btc_price_oi_state":r.get("btc_price_oi_state") if der=="PASS" else None,
        "eth_price_oi_state":r.get("eth_price_oi_state") if der=="PASS" else None,
        "source_row_integrity":meta}

def build(root):
    rows=[]
    freezes=eligible(root)
    breadth_index=_BreadthIndex(root) if freezes else None
    git=_GitAnswers(root) if freezes else None
    for p,f,t,k in freezes:
        hr,hp,hmeta=hourly_row(root,k,_git=git);identity=str(f.get("compass_id"))+"|"+k.isoformat()
        rows.append({"feature_row_id":"TSUF-"+hashlib.sha256(identity.encode()).hexdigest()[:16],"compass_id":f.get("compass_id"),
            "warning_state":t.get("pullback_risk_state"),"warning_issued_at_utc":f.get("issued_at_utc"),"knowledge_timestamp":z(k),
            "source_freeze_path":p.relative_to(root).as_posix(),"source_freeze_hash":sha(p),
            "hourly_source_path":hp.relative_to(root).as_posix() if hp else None,"hourly_source_hash":sha(hp) if hp else None,
            "features":frow(hr,k,hmeta),"breadth_context":breadth_context(root,k,_index=breadth_index,_git=git),
            "labels":{"A0":"BLOCKED_BINARY","A1":"BLOCKED_BINARY","A2":"UNKNOWN_CANONICAL","A3":"CONTINUOUS_ONLY","M1":"CONTINUOUS_PARTIAL","M2":"CONTINUOUS","M3":"ACTIVE_FAIL_CLOSED"},
            "outcome_joined":False,"scoring_eligible":False})
    if breadth_index is not None:breadth_index.assert_unchanged()
    if git is not None:git.assert_unchanged()
    return {"contract":CONTRACT,"integrity_revision":INTEGRITY_REVISION,"row_count":len(rows),"collection_only":True,
        "outcome_joined":False,"scoring_ready":False,"warning_is_sell":False,"live_exit_rule":"NONE","rows":rows}

def main():
    a=argparse.ArgumentParser();a.add_argument("--repo-root",type=Path,default=Path.cwd());a.add_argument("--output",type=Path,required=True);x=a.parse_args()
    j=build(x.repo_root);x.output.parent.mkdir(parents=True,exist_ok=True);x.output.write_text(json.dumps(j,indent=2,sort_keys=True)+"\n")
    print(json.dumps({"contract":j["contract"],"integrity_revision":j["integrity_revision"],"row_count":j["row_count"],"outcome_joined":j["outcome_joined"]}))
if __name__=="__main__":main()

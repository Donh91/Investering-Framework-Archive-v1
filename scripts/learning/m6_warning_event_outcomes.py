#!/usr/bin/env python3
"""Prospective M6 warning-event outcomes. Research-only, no action authority."""
from __future__ import annotations
import argparse,csv,hashlib,io,json,math,re,subprocess,tempfile
from datetime import datetime,timedelta,timezone
from fractions import Fraction
from pathlib import Path
from typing import Any

CONTRACT="M6_WARNING_EVENT_OUTCOME_v1"
INDEX_CONTRACT="M6_WARNING_EVENT_INDEX_v1"
# Identifies changes to admissible outcome tape; not an approval or a forecast revision.
INTEGRITY_REVISION="v1.5_EXACT_INCLUSIVE_BARRIERS"
LEGACY_REVISION="v1.3_SOURCE_DATA_STATUS_OK_ONLY"
LEGACY_INDEX=Path("research/framework_memory/m6_warning_events/LATEST.json")
SHADOW_OUTPUT=Path("runtime/m6-warning-events-v15.json")
FREEZE_CONTRACT="OFFICIAL_DAILY_COMPASS_v1"
PROTECTION_CONTRACT="COMPASS_PROTECTION_TRACKER_v1"
PRIMARY={"ELEVATED","HIGH","CONFIRMED"}
HORIZONS={"24h":24,"72h":72,"7d":168,"14d":336,"30d":720}
BARRIERS={"BTC":[-10.0,-15.0,-20.0],"ETH":[-15.0,-20.0,-30.0]}
HOURLY=Path("03_DAILY_CAPTURE_LOGS/hourly")
FREEZES=Path("04_MARKET_LEARNING/handlekompas/official/daily")

def parse(v):
    if not isinstance(v,str): return None
    try:d=datetime.fromisoformat(v.replace("Z","+00:00"))
    except ValueError:return None
    return d.astimezone(timezone.utc) if d.utcoffset() is not None else None

def finite_number(v):
    if isinstance(v,bool) or not isinstance(v,(int,float)):return None
    x=float(v);return x if math.isfinite(x) else None

def csv_number(v):
    if v in (None,""):return None
    try:
        x=float(v);return x if math.isfinite(x) else None
    except (TypeError,ValueError):return None

def pct(a,b):
    if a is None or b is None or a<=0:return None
    return (float(b)/float(a)-1)*100

def sha(path): return hashlib.sha256(path.read_bytes()).hexdigest()
def z(d): return d.isoformat().replace("+00:00","Z") if d else None

def hourly_paths(start,end):
    d=start.date()-timedelta(days=1)
    while d<=end.date():
        yield HOURLY/f"{d:%Y/%m}/{d:%Y-%m-%d}.csv";d+=timedelta(days=1)

def _legacy_load_tape(root,start,end):
    by_close={};bindings=[]
    for rel in hourly_paths(start,end):
        p=root/rel
        if not p.exists():continue
        bindings.append({"path":rel.as_posix(),"sha256":sha(p)})
        try:rows=csv.DictReader(io.StringIO(p.read_text(encoding="utf-8-sig")))
        except Exception:continue
        for r in rows:
            if r.get("spot_status")!="PASS":continue
            o=parse(r.get("timestamp_utc"))
            if o is None:continue
            close=o+timedelta(hours=1)
            if close<start or close>end:continue
            btc=csv_number(r.get("btc_close"));eth=csv_number(r.get("eth_close"))
            bh=csv_number(r.get("btc_high"));bl=csv_number(r.get("btc_low"))
            eh=csv_number(r.get("eth_high"));el=csv_number(r.get("eth_low"))
            if btc is None and eth is None:continue
            by_close[close]={"close":close,"btc":btc,"eth":eth,"btc_high":bh,"btc_low":bl,"eth_high":eh,"eth_low":el}
    return [by_close[k] for k in sorted(by_close)],bindings

def load_tape(root,start,end):
    by_close={};bindings=[];seen=set();duplicates=set()
    for rel in hourly_paths(start,end):
        p=root/rel
        if not p.exists():continue
        bindings.append({"path":rel.as_posix(),"sha256":sha(p)})
        try:
            reader=csv.DictReader(io.StringIO(p.read_text(encoding="utf-8-sig")),strict=True)
            fields=reader.fieldnames or []
            if not {"timestamp_utc","spot_status"}.issubset(fields) or len(fields)!=len(set(fields)):continue
            rows=list(reader)
        except (OSError,UnicodeError,csv.Error):continue
        for r in rows:
            o=parse(r.get("timestamp_utc"))
            if o is None or o.minute or o.second or o.microsecond:continue
            close=o+timedelta(hours=1)
            if close<=start or close>end:continue
            if close in seen:duplicates.add(close)
            seen.add(close)
            if None in r or r.get("spot_status")!="PASS":continue
            btc=csv_number(r.get("btc_close"));eth=csv_number(r.get("eth_close"))
            bh=csv_number(r.get("btc_high"));bl=csv_number(r.get("btc_low"))
            eh=csv_number(r.get("eth_high"));el=csv_number(r.get("eth_low"))
            if btc is None and eth is None:continue
            by_close[close]={"close":close,"btc":btc,"eth":eth,"btc_high":bh,"btc_low":bl,"eth_high":eh,"eth_low":el}
    return [by_close[k] for k in sorted(by_close) if k not in duplicates],bindings

def eligible_freezes(root, asof=None):
    rows=[];base=root/FREEZES
    if not base.exists():return rows
    for p in sorted(base.rglob("CMP-*.json")):
        try:f=json.loads(p.read_text())
        except Exception:continue
        t=f.get("protection_tracker") or {};state=t.get("pullback_risk_state")
        issued=parse(f.get("issued_at_utc"));ref=f.get("market_reference") or {}
        obs=parse(ref.get("observation_open_utc"))
        # Never turn an unclocked or future reference into an apparently
        # early warning by silently moving its knowledge clock after issuance.
        # This is not independent provider first-publication proof.
        if (issued is None or obs is None or
            obs.minute or obs.second or obs.microsecond or
            obs+timedelta(hours=1)>issued or
            (asof is not None and issued>asof)):
            continue
        btc=finite_number(ref.get("btc_usdt"));eth=finite_number(ref.get("eth_usdt"))
        if (f.get("contract")==FREEZE_CONTRACT and t.get("contract")==PROTECTION_CONTRACT and
            t.get("data_quality")=="OK" and f.get("data_status")=="OK" and state in PRIMARY and
            btc is not None and btc>0 and eth is not None and eth>0):
            rows.append({"path":p,"freeze":f,"tracker":t,"issued":issued,"knowledge":issued})
    # Only at-issue chronology, never filename order or future price knowledge.
    rows.sort(key=lambda row: (row['knowledge'], str(row['freeze'].get('compass_id') or '')))
    return rows

def cluster(rows):
    fam=[];current=None;last=None
    for r in rows:
        if last is None or (r["knowledge"]-last)>=timedelta(days=14):
            current="M6F-"+r["knowledge"].strftime("%Y%m%dT%H%M%SZ");idx=0
        else:idx+=1
        r["episode_family_id"]=current;r["episode_family_status"]="PROVISIONAL_OPEN_UNTIL_TROUGH_OBSERVED";r["within_family_warning_index"]=idx
        r["independent_family_weight"]=1.0 if idx==0 else 0.0;last=r["knowledge"];fam.append(r)
    return fam

def complete_tape(seg,start,end,*,strict=True):
    if not seg:return False,{"reason":"NO_VALID_SPOT_ROWS"}
    closes=[x["close"] for x in seg]
    if strict:
        first=start.astimezone(timezone.utc).replace(minute=0,second=0,microsecond=0)+timedelta(hours=1)
        last=end.astimezone(timezone.utc).replace(minute=0,second=0,microsecond=0)
        expected=[]
        while first<=last:
            expected.append(first);first+=timedelta(hours=1)
        if closes!=expected:
            return False,{"reason":"INCOMPLETE_OR_NONCANONICAL_CLOSE_GRID","expected_row_count":len(expected),
                          "row_count":len(closes),"missing_closes":[z(x) for x in expected if x not in set(closes)]}
    else:
        if closes[0]>start+timedelta(hours=1):return False,{"reason":"LATE_FIRST_CANDLE","first_close":z(closes[0])}
        if closes[-1]<end-timedelta(hours=1):return False,{"reason":"EARLY_LAST_CANDLE","last_close":z(closes[-1])}
    gaps=[(b-a).total_seconds()/3600 for a,b in zip(closes,closes[1:])]
    max_gap=max(gaps) if gaps else 0.0
    if max_gap>1.01:return False,{"reason":"INTERIOR_GAP","max_gap_hours":max_gap}
    return True,{"reason":"COMPLETE_HOURLY_CLOSE_GRID","first_close":z(closes[0]),"last_close":z(closes[-1]),"max_gap_hours":max_gap,"row_count":len(seg)}

def barrier_view(start,post_knowledge_low_observations,levels,*,strict=True):
    """Low observations exclude any intrahour segment before warning knowledge."""
    out={}
    for level in levels:
        if strict:
            # Compare the canonical decimal spellings of parsed prices exactly.
            # Binary percentage rounding can omit an inclusive boundary touch.
            threshold=(Fraction(str(start))*(100+Fraction(str(level)))/100
                       if start is not None and start>0 else None)
            hit=next((ts for ts,v in post_knowledge_low_observations
                      if threshold is not None and v is not None
                      and Fraction(str(v))<=threshold),None)
        else:
            hit=next((ts for ts,v in post_knowledge_low_observations
                      if pct(start,v) is not None and pct(start,v)<=level),None)
        out[str(level)]={"touched":hit is not None,"first_touch_timestamp":z(hit) if hit is not None else None,
            "basis":"FIRST_POST_WARNING_CLOSE_PLUS_FULL_POST_KNOWLEDGE_BAR_LOWS",
            "touch_time_semantics":"HOURLY_BAR_END_NOT_EXACT_LOW_TIME"}
    return out

def asset_view(seg,start_price,label,start,*,strict=True):
    key="btc" if label=="BTC" else "eth";high_key=key+"_high";low_key=key+"_low"
    closes=[(r["close"],r.get(key)) for r in seg if (
        type(r.get(key)) in (int,float) and math.isfinite(r[key]) and r[key]>0
        if strict else isinstance(r.get(key),(int,float)))]
    if len(closes)!=len(seg) or not closes:
        return {"state":"UNKNOWN_INCOMPLETE_ASSET_PATH","reason":"MISSING_ASSET_CLOSE"}
    # A bar ending after the warning can nevertheless contain its pre-warning
    # high/low. Use that bar's known closing price, but never its intrabar extrema.
    full_rows=[r for r in seg if r["close"]-timedelta(hours=1)>=start]
    if not full_rows:
        return {"state":"UNKNOWN_INCOMPLETE_ASSET_PATH","reason":"NO_FULL_POST_KNOWLEDGE_BAR"}
    for r in full_rows:
        c=r.get(key);hi=r.get(high_key);lo=r.get(low_key)
        if not all(isinstance(v,(int,float)) and math.isfinite(v) and v>0 for v in (c,hi,lo)):
            return {"state":"UNKNOWN_INCOMPLETE_ASSET_PATH","reason":"MISSING_FULL_BAR_OHLC"}
        if not (lo<=c<=hi):
            return {"state":"UNKNOWN_INCOMPLETE_ASSET_PATH","reason":"INCONSISTENT_FULL_BAR_OHLC"}
    # The close for the warning-straddling candle is a valid later observation.
    # Each full post-warning bar contributes its intrabar high and low.
    highs=closes+[(r["close"],r[high_key]) for r in full_rows]
    lows=closes+[(r["close"],r[low_key]) for r in full_rows]
    terminal=closes[-1];lo=min(lows,key=lambda x:x[1]);hi=max(highs,key=lambda x:x[1])
    post_anchor=closes[0]
    # Trough is an observed hourly close or a FULL post-knowledge bar low.
    # Do NOT pretend to know whether a bar's high/close followed its own low.
    # A reclaim must occur at a strictly LATER hourly close after that minimum.
    # This is descriptive, never an executable quote or a verified durable bottom.
    if lo[1]>=start_price:
        recovery_state="NO_OBSERVED_ADVERSE_MOVE"
        first_reclaim=None
        right_censored=False
    else:
        first_reclaim=next(((at,price) for at,price in closes
                            if at>lo[0] and price>=start_price),None)
        right_censored=first_reclaim is None
        recovery_state=("RIGHT_CENSORED_NO_LATER_CLOSE_RECLAIM" if right_censored
                        else "OBSERVED_FIRST_LATER_CLOSE_RECLAIM")
    recovery_after_mae={
        "status":recovery_state,
        "right_censored":right_censored,
        "observed_trough_at_utc":z(lo[0]),
        "observation_end_at_utc":z(terminal[0]),
        "first_close_reclaim_at_utc":z(first_reclaim[0]) if first_reclaim else None,
        "time_to_first_close_reclaim_hours":(
            round((first_reclaim[0]-start).total_seconds()/3600.0,6)
            if first_reclaim else None),
        "time_from_mae_to_reclaim_hours":(
            round((first_reclaim[0]-lo[0]).total_seconds()/3600.0,6)
            if first_reclaim else None),
        "reference_price_semantics":"FREEZE_REFERENCE_CONTEXT_NOT_EXECUTION_PRICE",
        "reclaim_clock_semantics":"FIRST_STRICTLY_LATER_COMPLETED_HOURLY_CLOSE_AFTER_OBSERVED_MINIMUM",
        "durable_recovery_proven":False,
        "economic_action_authority":False,
    }
    return {"state":"MATURED","recovery_after_mae":recovery_after_mae,"reference_anchor":{"price":start_price,"semantics":"FREEZE_REFERENCE_CONTEXT_NOT_EXECUTION_PRICE",
            "terminal_return_pct":pct(start_price,terminal[1]),"mae_pct":pct(start_price,lo[1]),"mfe_pct":pct(start_price,hi[1]),
            "time_to_mae_hours":(lo[0]-start).total_seconds()/3600,"time_to_mfe_hours":(hi[0]-start).total_seconds()/3600,
            "extremum_timestamp_semantics":"HOURLY_CLOSE_OR_BAR_END_NOT_EXACT_TRADE_TIME"},
        "post_knowledge_close_anchor":{"timestamp":z(post_anchor[0]),"price":post_anchor[1],
            "semantics":"FIRST_HOURLY_CLOSE_AFTER_WARNING_KNOWLEDGE_NOT_EXECUTION_PRICE",
            "terminal_return_pct":pct(post_anchor[1],terminal[1]),"mae_pct":pct(post_anchor[1],lo[1]),
            "mfe_pct":pct(post_anchor[1],hi[1])},
        "terminal":{"timestamp":z(terminal[0]),"close":terminal[1]},
        "extrema_basis":"FIRST_POST_WARNING_CLOSE_PLUS_FULL_POST_KNOWLEDGE_BAR_HIGH_LOW",
        "excluded_straddling_bar_extrema":len(seg)-len(full_rows),
        "adverse_barriers":barrier_view(start_price,sorted(lows,key=lambda observation:observation[0]),BARRIERS[label],strict=strict)}

def build(root,now,*,legacy=False,knowledge_from=None):
    if legacy and knowledge_from is not None:raise ValueError("LEGACY_CUTOFF_UNSUPPORTED")
    revision=LEGACY_REVISION if legacy else INTEGRITY_REVISION
    tape_loader=_legacy_load_tape if legacy else load_tape
    warnings=cluster(eligible_freezes(root,now));events=[]
    for r in warnings:
        if knowledge_from is not None and r["knowledge"]<knowledge_from:continue
        f,t=r["freeze"],r["tracker"];ref=f["market_reference"];start=r["knowledge"];max_end=min(now,start+timedelta(days=30));tape,bindings=tape_loader(root,start,max_end)
        event_id="M6E-"+hashlib.sha256((str(f.get("compass_id"))+"|"+start.isoformat()).encode()).hexdigest()[:16]
        event={"contract":CONTRACT,"integrity_revision":revision,"event_id":event_id,"warning_state":t["pullback_risk_state"],
          "warning_timestamp":f.get("issued_at_utc"),"knowledge_timestamp":z(start),
          "knowledge_clock_semantics":"ISSUED_WITH_COMPLETED_REFERENCE_HOUR_NOT_PROVIDER_FIRST_KNOWN",
          "provider_first_known_verified":False,"source_path":r["path"].relative_to(root).as_posix(),"source_hash":sha(r["path"]),
          "compass_id":f.get("compass_id"),"data_health_state":t.get("data_quality"),"source_data_status":f.get("data_status"),"episode_family_id":r["episode_family_id"],
          "episode_family_status":r["episode_family_status"],"within_family_warning_index":r["within_family_warning_index"],"independent_family_weight":r["independent_family_weight"],
          "start_prices":{"BTC":finite_number(ref["btc_usdt"]),"ETH":finite_number(ref["eth_usdt"])},
          "reference_price_semantics":"FREEZE_REFERENCE_CONTEXT_NOT_EXECUTION_PRICE","outcome_tape_bindings":bindings,"horizons":{},
          "authority":{"research_only":True,"sell":False,"trim":False,"portfolio_action":False,"execution_anchor":False}}
        for name,hours in HORIZONS.items():
            end=start+timedelta(hours=hours)
            if now<end:
                event["horizons"][name]={"maturity_state":"PENDING","target_at_utc":z(end)};continue
            seg=[x for x in tape if start<=x["close"]<=end]
            complete,cov=complete_tape(seg,start,end,strict=not legacy)
            if not complete:
                event["horizons"][name]={"maturity_state":"UNKNOWN_INCOMPLETE_TAPE","target_at_utc":z(end),"coverage":cov};continue
            h={"maturity_state":"MATURED","target_at_utc":z(end),"coverage":cov}
            h["BTC"]=asset_view(seg,event["start_prices"]["BTC"],"BTC",start,strict=not legacy);h["ETH"]=asset_view(seg,event["start_prices"]["ETH"],"ETH",start,strict=not legacy)
            if h["BTC"]["state"]!="MATURED" or h["ETH"]["state"]!="MATURED":h["maturity_state"]="UNKNOWN_INCOMPLETE_ASSET_PATH"
            event["horizons"][name]=h
        events.append(event)
    return {"contract":INDEX_CONTRACT,"integrity_revision":revision,"generated_at_utc":z(now),"primary_warning_states":sorted(PRIMARY),
      "event_count":len(events),"provisional_independent_family_count":len({e["episode_family_id"] for e in events if knowledge_from is None or e["independent_family_weight"]==1.0}),
      "warning_is_sell":False,"live_exit_rule":"NONE","economic_action_scoring_ready":False,"events":events}


def _fixed_hex(value,length):
    return isinstance(value,str) and re.fullmatch(r"[0-9a-f]{%d}"%length,value) is not None

def _manifest_object(pairs):
    out={}
    for key,value in pairs:
        if key in out:raise ValueError("DUPLICATE_MANIFEST_KEY")
        out[key]=value
    return out

def _git(root,*args,input_bytes=None):
    return subprocess.check_output(["git","-C",str(root),"--no-replace-objects",*args],stderr=subprocess.DEVNULL,timeout=90,input=input_bytes)


def _shadow_tree(root,commit,prefix,expected):
    # Inspect Git objects, never the running checkout. Bound the scratch reader before fetching blobs.
    actual=_git(root,"rev-parse","--verify",f"{commit}:{prefix.as_posix()}").strip().decode()
    if actual!=expected or _git(root,"cat-file","-t",actual)!=b"tree\n":
        raise ValueError("SHADOW_SOURCE_TREE_MISMATCH")
    rows=[];total=0
    for raw in _git(root,"ls-tree","-r","-l","-z",actual).split(b"\0"):
        if not raw:continue
        info,rel=raw.split(b"\t",1);mode,kind,oid,size=info.decode().split();rel=rel.decode()
        if (mode not in ("100644","100755") or kind!="blob" or not _fixed_hex(oid,40)
            or not re.fullmatch(r"[a-zA-Z0-9_./-]+",rel) or any(t in ("",".","..") for t in rel.split("/"))):
            raise ValueError("SHADOW_SOURCE_PATH_INVALID")
        count=int(size);total+=count
        rows.append((rel,oid,count))
        if count>8*1024*1024 or total>256*1024*1024 or len(rows)>12000:raise ValueError("SHADOW_SOURCE_CAP")
    # Use one bounded batch per tree. Sizes and object order are checked again against the tree.
    names="".join(oid+"\n" for _,oid,_ in rows).encode()
    data=io.BytesIO(_git(root,"cat-file","--batch",input_bytes=names))
    for rel,oid,count in rows:
        if data.readline().strip()!=f"{oid} blob {count}".encode():raise ValueError("SHADOW_SOURCE_BLOB_MISMATCH")
        payload=data.read(count)
        if len(payload)!=count or data.read(1)!=b"\n":raise ValueError("SHADOW_SOURCE_BLOB_MISMATCH")
        yield rel,payload
    if data.read(1):raise ValueError("SHADOW_SOURCE_BLOB_MISMATCH")

def _materialize_shadow(root,dest,binding,cutoff):
    seen=set()
    for cohort,commit_key,tree_key in ((False,"family_commit","family_tree"),(True,"source_commit","source_freeze_tree")):
        for rel,data in _shadow_tree(root,binding[commit_key],FREEZES,binding[tree_key]):
            name=Path(rel).name
            if not name.startswith("CMP-") or not name.endswith(".json"):continue
            freeze=json.loads(data,object_pairs_hook=_manifest_object)
            if not isinstance(freeze,dict):raise ValueError("SHADOW_FREEZE_SCHEMA")
            issued=parse(freeze.get("issued_at_utc"))
            if issued is None:raise ValueError("SHADOW_FREEZE_CLOCK")
            if (issued>=cutoff)!=cohort:continue
            identity=freeze.get("compass_id")
            if not isinstance(identity,str) or not identity or identity in seen:
                raise ValueError("SHADOW_FREEZE_ID_COLLISION")
            seen.add(identity)
            path=dest/FREEZES/rel;path.parent.mkdir(parents=True,exist_ok=True)
            with path.open("xb") as f:f.write(data)
    for rel,data in _shadow_tree(root,binding["source_commit"],HOURLY,binding["source_hourly_tree"]):
        if not re.fullmatch(r"\d{4}/\d{2}/\d{4}-\d{2}-\d{2}\.csv",rel):continue
        path=dest/HOURLY/rel;path.parent.mkdir(parents=True,exist_ok=True)
        with path.open("xb") as f:f.write(data)

def shadow_binding(root,now,manifest,manifest_sha256):
    if not _fixed_hex(manifest_sha256,64):raise ValueError("SHADOW_MANIFEST_DIGEST_REQUIRED")
    with manifest.open("rb") as f:raw=f.read(16385)
    if len(raw)>16384 or hashlib.sha256(raw).hexdigest()!=manifest_sha256:raise ValueError("SHADOW_MANIFEST_DIGEST_MISMATCH")
    doc=json.loads(raw,object_pairs_hook=_manifest_object)
    fields={"contract","registered_at_utc","cutoff_utc","legacy_commit","legacy_blob","legacy_sha256"}
    pins={"family_commit","family_tree","source_commit","source_freeze_tree","source_hourly_tree"}
    fields |= pins
    if not isinstance(doc,dict) or set(doc)!=fields or doc.get("contract")!="M6_SHADOW_CUTOVER_v2":
        raise ValueError("SHADOW_MANIFEST_SCHEMA")
    registered=parse(doc["registered_at_utc"]);cutoff=parse(doc["cutoff_utc"])
    if (registered is None or cutoff is None or z(registered)!=doc["registered_at_utc"]
        or z(cutoff)!=doc["cutoff_utc"] or not registered<cutoff<=now):
        raise ValueError("SHADOW_CUTOFF_CLOCK")
    commit,blob,expected=(doc[k] for k in ("legacy_commit","legacy_blob","legacy_sha256"))
    if not all(_fixed_hex(k,n) for k,n in ((commit,40),(blob,40),(expected,64))):
        raise ValueError("SHADOW_LEGACY_PIN_SCHEMA")
    if any(not _fixed_hex(doc[k],40) for k in pins):raise ValueError("SHADOW_SOURCE_PIN_SCHEMA")
    snapshot_ref=f"{commit}:{LEGACY_INDEX.as_posix()}"
    try:
        _git(root,"merge-base","--is-ancestor",doc["source_commit"],"HEAD")
        _git(root,"merge-base","--is-ancestor",doc["family_commit"],doc["source_commit"])
        _git(root,"merge-base","--is-ancestor",commit,doc["source_commit"])
        if _git(root,"rev-parse","--verify",snapshot_ref).strip().decode()!=blob:raise ValueError("SHADOW_LEGACY_BLOB_MISMATCH")
        if int(_git(root,"cat-file","-s",blob))>64*1024*1024:raise ValueError("SHADOW_LEGACY_BLOB_TOO_LARGE")
        if hashlib.sha256(_git(root,"cat-file","blob",blob)).hexdigest()!=expected:raise ValueError("SHADOW_LEGACY_DIGEST_MISMATCH")
    except (subprocess.SubprocessError,OSError) as exc:
        raise ValueError("SHADOW_LEGACY_PIN_UNREADABLE") from exc
    return cutoff,{**doc,"manifest_sha256":manifest_sha256}

def publish_shadow(root,now,manifest,manifest_sha256,output):
    root=root.resolve()
    expected=root/SHADOW_OUTPUT
    if output.absolute()!=expected or output.resolve()!=expected or expected.exists():
        raise ValueError("SHADOW_SCRATCH_ONLY_NO_OVERWRITE")
    cutoff,binding=shadow_binding(root,now,manifest,manifest_sha256)
    with tempfile.TemporaryDirectory(prefix="m6-pinned-shadow-") as scratch:
        clean=Path(scratch)
        try:
            _materialize_shadow(root,clean,binding,cutoff)
        except (subprocess.SubprocessError,OSError) as exc:
            raise ValueError("SHADOW_SOURCE_PIN_UNREADABLE") from exc
        body=build(clean,now,knowledge_from=cutoff)
    envelope={"contract":"M6_PROSPECTIVE_SHADOW_v2","binding":binding,"prospective":body,"release_authority":False}
    expected.parent.mkdir(parents=True,exist_ok=True)
    with expected.open("x") as f:f.write(json.dumps(envelope,indent=2,sort_keys=True)+"\n")
    return body

def main():
    ap=argparse.ArgumentParser();ap.add_argument("--repo-root",type=Path,default=Path.cwd());ap.add_argument("--output",type=Path,required=True);ap.add_argument("--now-utc")
    ap.add_argument("--shadow-manifest",type=Path);ap.add_argument("--shadow-manifest-sha256")
    a=ap.parse_args();now=parse(a.now_utc) if a.now_utc else datetime.now(timezone.utc).replace(microsecond=0)
    if now is None:raise ValueError("INVALID_NOW")
    if (a.shadow_manifest is None)!=(a.shadow_manifest_sha256 is None):
        raise ValueError("SHADOW_MANIFEST_AND_DIGEST_REQUIRED")
    if a.shadow_manifest is not None:
        report=publish_shadow(a.repo_root,now,a.shadow_manifest,a.shadow_manifest_sha256,a.output)
    else:
        report=build(a.repo_root,now,legacy=True);a.output.parent.mkdir(parents=True,exist_ok=True)
        a.output.write_text(json.dumps(report,indent=2,sort_keys=True)+"\n")
    print(json.dumps({"contract":report["contract"],"integrity_revision":report["integrity_revision"],"event_count":report["event_count"],"provisional_independent_family_count":report["provisional_independent_family_count"]}))
if __name__=="__main__":main()

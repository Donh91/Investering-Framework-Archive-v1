import contextlib, json, os, re, subprocess, sys, time
from datetime import datetime, timedelta, timezone
from pathlib import Path
BRANCH='refs/heads/chief/forward14-neutral-source-20261222'
CODE='1ca609b0339c6fc313278f88b6bc68b22f6a1a22'
REPO='Donh91/Investering-Framework-Archive-v1'
LIMIT_NS=120_000_000_000
SAFE={'SOURCE_PROSPECTIVE_TOTAL_DEADLINE','SOURCE_PROSPECTIVE_HOUR_ROLLOVER','SOURCE_PROSPECTIVE_CLOCK_DISAGREEMENT','SOURCE_DAY_COUNT','SOURCE_ARTIFACT_BYTES','SOURCE_ARTIFACT_NOT_AVAILABLE','SOURCE_ARTIFACT_METADATA_CONFLICT','SOURCE_SIBLING_PUSH_READBACK','SOURCE_NATIVE_TRANSPORT_REQUIRED','SOURCE_LOCAL_PIN_MISMATCH','NATIVE_DEADLINE','INPUT_CANDIDATE_UNAVAILABLE','SOURCE_CUSTODY_COUNT','SOURCE_FIXED_PIN_ONLY','SOURCE_CURRENT_MAIN_CHANGED','REPLAY_CUT_SHIFTED','SOURCE_NATIVE_CODE_UNADMITTED','SOURCE_NATIVE_CODE_BLOB_MISMATCH','SOURCE_ARTIFACT_MEMBER_CENSUS','SOURCE_ARTIFACT_RAW_RECEIPT','SOURCE_RAW_GRID_MISMATCH','SOURCE_RAW_STORED_PRICE_MISMATCH','SOURCE_ARTIFACT_EXPIRY_UNPROVED','SOURCE_ARTIFACT_OBSERVATION_CLOCK','SOURCE_PAIRED_GRID','SOURCE_READBACK_AFTER_CUT','SOURCE_REPLAY_HASH_INVALID','SOURCE_NATIVE_MALFORMED'}
def hex40(v): return isinstance(v,str) and re.fullmatch('[a-f0-9]{40}',v) is not None
def hex64(v): return isinstance(v,str) and re.fullmatch('[a-f0-9]{64}',v) is not None
def clock(v):
    if not isinstance(v,str): raise ValueError('SOURCE_NATIVE_MALFORMED')
    d=datetime.fromisoformat(v.replace('Z','+00:00'))
    if d.utcoffset() is None: raise ValueError('SOURCE_NATIVE_MALFORMED')
    return d.astimezone(timezone.utc)
def floor(d): return d.replace(minute=0,second=0,microsecond=0)
def fixed_cut(v):
    if not isinstance(v,str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:00:00Z',v): raise ValueError('SOURCE_FIXED_PIN_ONLY')
    return clock(v)
def gate(e):
    try: fixed_cut(e.get('SOURCE_CUT'))
    except (TypeError,ValueError): return False
    return (e.get('GITHUB_REPOSITORY')==REPO and e.get('GITHUB_EVENT_NAME')=='workflow_dispatch' and e.get('WITNESS_FLAG')=='true' and e.get('GITHUB_REF')==BRANCH and e.get('GITHUB_RUN_ATTEMPT')=='1' and e.get('GITHUB_SHA')==e.get('WITNESS_HEAD') and all(hex40(e.get(k)) for k in ('GITHUB_SHA','SOURCE_SHA')))
def head(path):
    return subprocess.check_output(['git','--no-optional-locks','-c','protocol.allow=never','-C',str(path),'rev-parse','--verify','HEAD^{commit}'],stderr=subprocess.DEVNULL,timeout=5,env={'PATH':os.environ.get('PATH','/usr/bin:/bin'),'GIT_TERMINAL_PROMPT':'0','GIT_NO_LAZY_FETCH':'1'}).decode('ascii').strip()
def reason(exc):
    s=str(exc)
    return s if s in SAFE else 'UNCLASSIFIED_FAILURE'
def result(meta,status,why):
    return {'contract':'CN_NEUTRAL14_SOURCE_TRANSPORT_WITNESS_v2','status':status,'reason':why,'snapshot_sha':meta.get('snapshot_sha'),'main_seen_sha':meta.get('main_seen_sha'),'main_end_sha':meta.get('main_end_sha'),'main_relation':meta.get('main_relation','UNVERIFIED'),'source_cut_utc':meta.get('source_cut_utc'),'actual_cut_utc':meta.get('actual_cut_utc'),'replay_asof_utc':meta.get('replay_asof_utc'),'transport_status':meta.get('transport_status','NOT_RUN'),'transport_reason':meta.get('transport_reason'),'measure_status':meta.get('measure_status','NOT_RUN'),'transport_elapsed_ns':meta.get('transport_elapsed_ns',0),'days':meta.get('days',0),'raw_zip_verified':meta.get('raw_zip_verified',0),'retention_elapsed':meta.get('retention_elapsed',0),'replay_status':meta.get('replay_status','NOT_RUN'),'replay_reason':meta.get('replay_reason'),'replay_days':meta.get('replay_days',0),'replay_zip_members_verified':meta.get('replay_zip_members_verified',0),'replay_same_window_hours':meta.get('replay_same_window_hours',0),'replay_earlier_window_hours':meta.get('replay_earlier_window_hours',0),'replay_paired_hours':meta.get('replay_paired_hours',0),'replay_tape_sha256':meta.get('replay_tape_sha256'),'replay_receipt_sha256':meta.get('replay_receipt_sha256'),'admission_status':meta.get('admission_status','NOT_RUN'),'admission_reason':meta.get('admission_reason'),'prospective_paired_hours':meta.get('prospective_paired_hours',0),'issuance':False,'publication':False,'scientific_admission':False}
def run(e,probe):
    meta={}
    if not gate(e): return result(meta,'HOLD_NO_READ','NOT_AUTHORIZED')
    meta['snapshot_sha']=e['SOURCE_SHA']
    try: probe(e,meta)
    except Exception as exc:
        why=reason(exc)
        if meta.get('transport_status')!='PASS': meta.update(transport_status='FAIL',transport_reason=why)
        return result(meta,'HOLD_NO_ISSUE',why)
    return result(meta,'SOURCE_BYTES_ONLY' if meta.get('transport_status')=='PASS' and meta.get('replay_status')=='PASS' and meta.get('admission_status')=='INPUT_CANDIDATE_NO_ISSUE' else 'HOLD_NO_ISSUE',meta.get('admission_reason') or meta.get('replay_reason') or meta.get('transport_reason') or 'OK')
def probe(e,meta):
    root=Path(e['GITHUB_WORKSPACE']); pin=e['SOURCE_SHA']; fixed=fixed_cut(e['SOURCE_CUT'])
    meta.update(source_cut_utc=fixed.isoformat(),transport_status='FAIL')
    if head(root/'review')!=e['GITHUB_SHA'] or head(root/'code')!=CODE or head(root/'source')!=pin: raise ValueError('SOURCE_LOCAL_PIN_MISMATCH')
    sys.path.insert(0,str(root/'code'))
    from scripts.cycle_navigator.native_source_reader_14d import NativeGET
    from scripts.cycle_navigator.native_source_lineage_14d import GitSnapshot,collect_daily_inputs
    from scripts.cycle_navigator.price_input_attestation import measure_neutral14_read_only_batch,replay_neutral14_native_day,bind_neutral14_durable_snapshot,prepare_neutral14_prospective_candidate
    holder={}; started=time.monotonic_ns(); custody=[]
    def deadline_check():
        if time.monotonic_ns()>holder['deadline']: raise ValueError('SOURCE_PROSPECTIVE_TOTAL_DEADLINE')
    def read_batch(deadline):
        holder.update(deadline=deadline,start=deadline-LIMIT_NS)
        g=NativeGET(token=e['GITHUB_TOKEN'],deadline_ns=deadline); holder['get']=g
        s=GitSnapshot(root/'source',pin,deadline)
        try:
            seen=g.main().value
            if not hex40(seen): raise ValueError('SOURCE_CURRENT_MAIN_CHANGED')
            meta['main_seen_sha']=seen
            if seen==pin: meta['main_relation']='SAME'
            else:
                s.raw('merge-base','--is-ancestor',pin,seen); meta['main_relation']='PINNED_ANCESTOR'
        except Exception: meta['main_relation']='UNVERIFIED'
        meta['actual_cut_utc']=floor(datetime.now(timezone.utc)).isoformat()
        raw,proofs=collect_daily_inputs(s,g,fixed)
        custody.extend(p['custody']['state'] for p in proofs)
        now=time.monotonic_ns(); meta['transport_elapsed_ns']=max(0,now-holder['start'])
        z=custody.count('RAW_ZIP_VERIFIED'); x=sum(custody.count(k) for k in ('RETENTION_ELAPSED_NO_LISTED_ARTIFACT','RETENTION_ELAPSED_LISTED_EXPIRED'))
        if len(raw)!=29 or len(custody)!=29 or z+x!=29: raise ValueError('SOURCE_CUSTODY_COUNT')
        meta.update(days=29,raw_zip_verified=z,retention_elapsed=x); holder['raw']=raw
        deadline_check()
        meta.update(transport_status='PASS',transport_reason='OK')
        return raw,pin
    window=None
    try:
        raw,window,got=measure_neutral14_read_only_batch(read_batch,limit_seconds=120)
        if got!=pin: raise ValueError('SOURCE_LOCAL_PIN_MISMATCH')
        meta['measure_status']='PASS'
    except Exception as exc:
        why=reason(exc); meta['measure_status']='HOLD'; meta.update(admission_status='HOLD',admission_reason=why)
        if why in {'SOURCE_PROSPECTIVE_TOTAL_DEADLINE','SOURCE_LOCAL_PIN_MISMATCH'} or meta['transport_status']!='PASS':
            meta.update(transport_status='FAIL',transport_reason=why)
            raise
        raw=holder['raw']
    finally:
        if meta['transport_status']!='PASS': meta['transport_elapsed_ns']=max(0,time.monotonic_ns()-holder.get('start',started))
    try:
        deadline_check()
        # Derived from original terminal evidence, diagnostic replay only, NEVER original issue time.
        asof=max([fixed]+[clock(d[3]['updated'])+timedelta(seconds=1) for d in raw]+[clock(d[4]['completed_at'])+timedelta(seconds=1) for d in raw])
        meta['replay_asof_utc']=asof.isoformat()
        days=[]
        for d in raw:
            deadline_check()
            rows,evidence=replay_neutral14_native_day(*d,issued_at=asof)
            deadline_check()
            days.append((rows,evidence)); meta['replay_days']=len(days)
            if evidence.get('raw_provider_bytes_reverified') is True:
                meta['replay_zip_members_verified']=meta.get('replay_zip_members_verified',0)+1
                meta['replay_same_window_hours']=meta.get('replay_same_window_hours',0)+evidence['same_window_raw_pairs']
                meta['replay_earlier_window_hours']=meta.get('replay_earlier_window_hours',0)+evidence['earlier_window_corroborated_pairs']
        if meta.get('replay_zip_members_verified',0)!=meta['raw_zip_verified']: raise ValueError('SOURCE_CUSTODY_COUNT')
        if floor(asof)!=fixed: raise ValueError('REPLAY_CUT_SHIFTED')
        grid,proof,_=bind_neutral14_durable_snapshot(days,issued_at=asof,snapshot_sha=pin)
        deadline_check()
        if len(grid)!=1346 or proof.get('contract')!='CN_NEUTRAL14_NATIVE_REPLAY_ONLY_v1': raise ValueError('SOURCE_PAIRED_GRID')
        a,b=proof.get('tape_sha256'),proof.get('original_receipt_sha256')
        if not hex64(a) or not hex64(b): raise ValueError('SOURCE_REPLAY_HASH_INVALID')
        meta.update(replay_status='PASS',replay_reason='OK',replay_paired_hours=673,replay_tape_sha256=a,replay_receipt_sha256=b)
    except Exception as exc:
        meta.update(replay_status='HOLD',replay_reason=reason(exc),admission_status='HOLD',admission_reason='REPLAY_NOT_QUALIFIED')
        return
    try:
        deadline_check()
        if window is None or meta.get('main_relation')!='SAME' or floor(window.started_utc)!=fixed: raise ValueError('SOURCE_FIXED_PIN_ONLY')
        candidate=prepare_neutral14_prospective_candidate(raw,window=window,issued_at=datetime.now(timezone.utc),snapshot_sha=pin)
        deadline_check()
        if candidate.get('status')!='PROSPECTIVE_INPUT_CANDIDATE_NO_ISSUE': raise ValueError(candidate.get('reason','INPUT_CANDIDATE_UNAVAILABLE'))
        if len(candidate['rows'])!=1346: raise ValueError('SOURCE_PAIRED_GRID')
        end_main=holder['get'].main().value
        deadline_check()
        if not hex40(end_main): raise ValueError('SOURCE_CURRENT_MAIN_CHANGED')
        meta['main_end_sha']=end_main
        if end_main!=pin: raise ValueError('SOURCE_CURRENT_MAIN_CHANGED')
        meta.update(admission_status='INPUT_CANDIDATE_NO_ISSUE',admission_reason='OK',prospective_paired_hours=673)
    except Exception as exc: meta.update(admission_status='HOLD',admission_reason=reason(exc))
if __name__=='__main__':
    with open(os.devnull,'w') as silent,contextlib.redirect_stdout(silent),contextlib.redirect_stderr(silent):
        out=run(os.environ,probe)
    print(json.dumps(out,sort_keys=True));sys.exit(0 if out['transport_status']=='PASS' else 1)

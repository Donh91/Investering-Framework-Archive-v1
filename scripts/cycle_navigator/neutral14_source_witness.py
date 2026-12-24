import contextlib, json, os, re, subprocess, sys, time
from urllib.error import HTTPError
from datetime import datetime, timedelta, timezone
from pathlib import Path
BRANCH='refs/heads/chief/forward14-neutral-source-20261222'
CODE='1ca609b0339c6fc313278f88b6bc68b22f6a1a22'
REPO='Donh91/Investering-Framework-Archive-v1'
LIMIT_NS=120_000_000_000
FIXED_SHA='b60bfd6ccb771785763ac7ba5f8f7c98e76761e0'
FIXED_CUT='2026-12-24T09:00:00Z'
SAFE={
    'INPUT_CANDIDATE_UNAVAILABLE',
    'NATIVE_ARTIFACT_CENSUS',
    'NATIVE_ARTIFACT_DUPLICATE',
    'NATIVE_ARTIFACT_ID',
    'NATIVE_ATTEMPT_ID',
    'NATIVE_AUTH_UNAVAILABLE',
    'NATIVE_BAD_JSON',
    'NATIVE_BODY_LIMIT',
    'NATIVE_CLOCK_INVALID',
    'NATIVE_CONTENT_ENCODING',
    'NATIVE_DEADLINE',
    'NATIVE_DUPLICATE_JSON_KEY',
    'NATIVE_HTTP_STATUS',
    'NATIVE_ID_INVALID',
    'NATIVE_JOB_CENSUS',
    'NATIVE_JOB_DUPLICATE',
    'NATIVE_JOB_ID',
    'NATIVE_JSON_SHAPE',
    'NATIVE_LIST_TRUNCATED',
    'NATIVE_MAIN_ID',
    'NATIVE_NONFINITE_JSON',
    'NATIVE_OWNER_BASELINE_GUARD_NO_PUSH',
    'NATIVE_OWNER_OBSERVED_NO_ISSUE',
    'NATIVE_REDIRECT_HOST',
    'NATIVE_REDIRECT_REFUSED',
    'NATIVE_REPO_ID',
    'NATIVE_ROUTE_REFUSED',
    'NATIVE_TRANSPORT_UNAVAILABLE',
    'NATIVE_WORKER_COMMAND',
    'NATIVE_WORKER_FAILED',
    'NATIVE_WORKER_OUTPUT_LIMIT',
    'NATIVE_WORKER_STDERR_LIMIT',
    'NATIVE_WORKFLOW_PATH',
    'REPLAY_CUT_SHIFTED',
    'SOURCE_ADAPTER_MALFORMED',
    'SOURCE_ARTIFACT_AUTH_UNAVAILABLE',
    'SOURCE_ARTIFACT_BYTES',
    'SOURCE_ARTIFACT_CREATION',
    'SOURCE_ARTIFACT_DIGEST',
    'SOURCE_ARTIFACT_EXPIRED_OR_MISSING',
    'SOURCE_ARTIFACT_EXPIRY_UNPROVED',
    'SOURCE_ARTIFACT_FINALIZED',
    'SOURCE_ARTIFACT_MEMBER_CENSUS',
    'SOURCE_ARTIFACT_METADATA_CONFLICT',
    'SOURCE_ARTIFACT_METADATA_COUNT',
    'SOURCE_ARTIFACT_NAME_DUPLICATE',
    'SOURCE_ARTIFACT_NOT_AVAILABLE',
    'SOURCE_ARTIFACT_OBSERVATION_CLOCK',
    'SOURCE_ARTIFACT_PREMATURE_EXPIRY',
    'SOURCE_ARTIFACT_RAW_RECEIPT',
    'SOURCE_ARTIFACT_TOO_LARGE',
    'SOURCE_ARTIFACT_TRANSPORT_UNAVAILABLE',
    'SOURCE_ARTIFACT_UNSAFE_REDIRECT',
    'SOURCE_ARTIFACT_UPLOAD',
    'SOURCE_ARTIFACT_UPLOAD_CONFLICT',
    'SOURCE_ARTIFACT_ZIP_MISMATCH',
    'SOURCE_BLOB_ENTRY',
    'SOURCE_BLOB_HASH',
    'SOURCE_BLOB_MISMATCH',
    'SOURCE_BLOB_SIZE',
    'SOURCE_BOUND_CANDIDATE',
    'SOURCE_CHECKOUT_LOG',
    'SOURCE_CLOCK_INVALID',
    'SOURCE_CLOCK_MISSING',
    'SOURCE_CLOCK_UNZONED',
    'SOURCE_COMMIT_NOT_LINEAR',
    'SOURCE_COMMIT_PATH_CENSUS',
    'SOURCE_COMMIT_PATH_DUPLICATE',
    'SOURCE_COMMIT_SCOPE',
    'SOURCE_COMMIT_SUBJECT',
    'SOURCE_COMPLETED_WEEK_MISMATCH',
    'SOURCE_CSV_CLOCK_OR_STATUS',
    'SOURCE_CSV_EMPTY',
    'SOURCE_CSV_HEADER_DUPLICATE',
    'SOURCE_CSV_NOT_CHANGED',
    'SOURCE_CSV_PATH',
    'SOURCE_CSV_PRICE_NONFINITE',
    'SOURCE_CSV_ROW_SHAPE',
    'SOURCE_CSV_VINTAGE_CHANGED',
    'SOURCE_CURRENT_MAIN_CHANGED',
    'SOURCE_CUSTODY_COUNT',
    'SOURCE_DAY_CENSUS',
    'SOURCE_DAY_COUNT',
    'SOURCE_DAY_DUPLICATE',
    'SOURCE_DURABLE_OUTPUT_HASH_MISMATCH',
    'SOURCE_FINAL_CLOCK',
    'SOURCE_FINAL_NOT_QUALIFIED',
    'SOURCE_FINAL_PRESEAL_EVIDENCE_MOVED',
    'SOURCE_FIXED_PIN_ONLY',
    'SOURCE_GIT_ENCODING',
    'SOURCE_GIT_PUSH',
    'SOURCE_GIT_PUSH_COMMIT',
    'SOURCE_GIT_READBACK',
    'SOURCE_GIT_REF_PATH',
    'SOURCE_GIT_REMOTE',
    'SOURCE_GRAPH_CONTRADICTION',
    'SOURCE_INDEPENDENT_BINDING_MISMATCH',
    'SOURCE_ISSUE_OR_CAPTURE_CLOCK_INVALID',
    'SOURCE_JOB_CENSUS',
    'SOURCE_JOB_NOT_SUCCESS',
    'SOURCE_JOB_STATE',
    'SOURCE_LAST_TOUCH_UNKNOWN',
    'SOURCE_LOCAL_PIN_MISMATCH',
    'SOURCE_LOG_ENCODING',
    'SOURCE_LOG_INPUT',
    'SOURCE_MANIFEST_CENSUS',
    'SOURCE_MANIFEST_CLOCK',
    'SOURCE_MANIFEST_CONTRACT',
    'SOURCE_MANIFEST_COVERAGE',
    'SOURCE_MANIFEST_ID',
    'SOURCE_MANIFEST_NOT_NEW',
    'SOURCE_MANIFEST_NOT_UNIQUE',
    'SOURCE_MANIFEST_PATH_ID',
    'SOURCE_MANIFEST_PATH_IDENTITY',
    'SOURCE_MANIFEST_RECEIPT_CONFLICT',
    'SOURCE_MANIFEST_VINTAGE_CHANGED',
    'SOURCE_NATIVE_CANCELED_SIBLING_NOT_CLOSED',
    'SOURCE_NATIVE_CHECKOUT_LOG_MISMATCH',
    'SOURCE_NATIVE_CODE_BLOB_MISMATCH',
    'SOURCE_NATIVE_CODE_BYTES',
    'SOURCE_NATIVE_CODE_UNADMITTED',
    'SOURCE_NATIVE_JOB_CENSUS',
    'SOURCE_NATIVE_JOB_METADATA_CONFLICT',
    'SOURCE_NATIVE_LINEAGE_IDENTITY',
    'SOURCE_NATIVE_LINEAGE_PATH_CONFLICT',
    'SOURCE_NATIVE_MALFORMED',
    'SOURCE_NATIVE_RECORD_MISSING',
    'SOURCE_NATIVE_REQUIRED_STEP',
    'SOURCE_NATIVE_SEQUENCE_IDENTITY',
    'SOURCE_NATIVE_SIBLING_OR_VETO',
    'SOURCE_NATIVE_SIBLING_PATH_UNKNOWN',
    'SOURCE_NATIVE_STEP_CENSUS',
    'SOURCE_NATIVE_TRANSPORT_REQUIRED',
    'SOURCE_OWNER_CANDIDATE_UNAVAILABLE',
    'SOURCE_OWNER_UNAVAILABLE',
    'SOURCE_PAIRED_GRID',
    'SOURCE_PAIR_RECORD_INVALID',
    'SOURCE_PAIR_RECORD_MISSING',
    'SOURCE_PATH_INVALID',
    'SOURCE_PIN_INVALID',
    'SOURCE_PIN_SHAPE',
    'SOURCE_POLICY_CLASS_CONFLICT',
    'SOURCE_POLICY_MIXED',
    'SOURCE_POLICY_REQUIRES_NATIVE_ADAPTER',
    'SOURCE_POLICY_UNKNOWN',
    'SOURCE_PREVIEW_NOT_QUALIFIED',
    'SOURCE_PROSPECTIVE_CLOCK_DISAGREEMENT',
    'SOURCE_PROSPECTIVE_HOUR_ROLLOVER',
    'SOURCE_PROSPECTIVE_ISSUE_CLOCK',
    'SOURCE_PROSPECTIVE_MALFORMED',
    'SOURCE_PROSPECTIVE_OBSERVATION_CLOCK',
    'SOURCE_PROSPECTIVE_OUTER_JOB_GRAPH_CONTRADICTION',
    'SOURCE_PROSPECTIVE_REQUIRED',
    'SOURCE_PROSPECTIVE_SHAPE',
    'SOURCE_PROSPECTIVE_TOTAL_DEADLINE',
    'SOURCE_RAW_GRID_MISMATCH',
    'SOURCE_RAW_STORED_PRICE_MISMATCH',
    'SOURCE_READBACK_AFTER_CUT',
    'SOURCE_READBACK_IDENTITY',
    'SOURCE_READBACK_STEP_MISSING',
    'SOURCE_REPLAY_HASH_INVALID',
    'SOURCE_ROW_WINDOW_CLOCK',
    'SOURCE_RUN_CLOCK',
    'SOURCE_RUN_ID',
    'SOURCE_RUN_IDENTITY',
    'SOURCE_RUN_STATE',
    'SOURCE_SIBLING_CANCELLED_CONFLICT',
    'SOURCE_SIBLING_CHECKOUT',
    'SOURCE_SIBLING_CODE_DRIFT',
    'SOURCE_SIBLING_DUPLICATE_COMMIT',
    'SOURCE_SIBLING_HISTORY',
    'SOURCE_SIBLING_NOOP_UNPROVED',
    'SOURCE_SIBLING_PUSH_PARENT_UNPROVED',
    'SOURCE_SIBLING_PUSH_READBACK',
    'SOURCE_SIBLING_REBASE_UNPROVED',
    'SOURCE_SIBLING_SCOPE',
    'SOURCE_SIBLING_STEP',
    'SOURCE_SNAPSHOT_BINDING',
    'SOURCE_SNAPSHOT_INVALID',
    'SOURCE_SNAPSHOT_LOCAL_MISMATCH',
    'SOURCE_SNAPSHOT_MOVED',
    'SOURCE_STEP_CLOCK',
    'SOURCE_STEP_ID',
    'SOURCE_UTC_CUT_REQUIRED',
}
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
    return (e.get('GITHUB_REPOSITORY')==REPO and e.get('GITHUB_EVENT_NAME')=='workflow_dispatch' and e.get('WITNESS_FLAG')=='true' and e.get('GITHUB_REF')==BRANCH and e.get('GITHUB_RUN_ATTEMPT')=='1' and e.get('GITHUB_SHA')==e.get('WITNESS_HEAD') and hex40(e.get('GITHUB_SHA')) and e.get('SOURCE_SHA')==FIXED_SHA and e.get('SOURCE_CUT')==FIXED_CUT)
def head(path):
    return subprocess.check_output(['git','--no-optional-locks','-c','protocol.allow=never','-C',str(path),'rev-parse','--verify','HEAD^{commit}'],stderr=subprocess.DEVNULL,timeout=5,env={'PATH':os.environ.get('PATH','/usr/bin:/bin'),'GIT_TERMINAL_PROMPT':'0','GIT_NO_LAZY_FETCH':'1'}).decode('ascii').strip()
def reason(exc):
    s=str(exc)
    return s if s in SAFE else 'UNCLASSIFIED_FAILURE'
def result(meta,status,why):
    return {'contract':'CN_NEUTRAL14_SOURCE_TRANSPORT_WITNESS_v3','status':status,'reason':why,'active_phase':meta.get('active_phase','NOT_RUN'),'last_completed_phase':meta.get('last_completed_phase','NOT_RUN'),'day_ordinal':meta.get('day_ordinal',0),'completed_days':meta.get('completed_days',0),'http_status':meta.get('http_status','NOT_SEEN'),'total_elapsed_ns':meta.get('total_elapsed_ns',0),'snapshot_sha':meta.get('snapshot_sha'),'main_seen_sha':meta.get('main_seen_sha'),'main_end_sha':meta.get('main_end_sha'),'main_relation':meta.get('main_relation','UNVERIFIED'),'source_cut_utc':meta.get('source_cut_utc'),'actual_cut_utc':meta.get('actual_cut_utc'),'replay_asof_utc':meta.get('replay_asof_utc'),'transport_status':meta.get('transport_status','NOT_RUN'),'transport_reason':meta.get('transport_reason'),'measure_status':meta.get('measure_status','NOT_RUN'),'transport_elapsed_ns':meta.get('transport_elapsed_ns',0),'days':meta.get('days',0),'raw_zip_verified':meta.get('raw_zip_verified',0),'retention_elapsed':meta.get('retention_elapsed',0),'replay_status':meta.get('replay_status','NOT_RUN'),'replay_reason':meta.get('replay_reason'),'replay_days':meta.get('replay_days',0),'replay_zip_members_verified':meta.get('replay_zip_members_verified',0),'replay_same_window_hours':meta.get('replay_same_window_hours',0),'replay_earlier_window_hours':meta.get('replay_earlier_window_hours',0),'replay_paired_hours':meta.get('replay_paired_hours',0),'replay_tape_sha256':meta.get('replay_tape_sha256'),'replay_receipt_sha256':meta.get('replay_receipt_sha256'),'admission_status':meta.get('admission_status','NOT_RUN'),'admission_reason':meta.get('admission_reason'),'prospective_paired_hours':meta.get('prospective_paired_hours',0),'issuance':False,'publication':False,'scientific_admission':False}
def run(e,probe):
    meta={}
    if not gate(e): return result(meta,'HOLD_NO_READ','NOT_AUTHORIZED')
    meta['snapshot_sha']=e['SOURCE_SHA']
    try: probe(e,meta)
    except Exception as exc:
        why=reason(exc)
        if meta.get('transport_status')!='PASS': meta.update(transport_status='FAIL',transport_reason=why)
        return result(meta,'HOLD_NO_ISSUE',why)
    return result(meta,'SOURCE_BYTES_ONLY' if meta.get('transport_status')=='PASS' and meta.get('replay_status')=='PASS'  else 'HOLD_NO_ISSUE',meta.get('replay_reason') or meta.get('transport_reason') or 'OK')
# Diagnostic only. The original opener remains authoritative; never inspect URL,
# headers, body or exception text. Status is a fixed finite enum.
HTTP_ENUM=frozenset({200,301,302,303,307,308,400,401,403,404,405,410,422,429,500,502,503,504})
def safe_status(value):
    return str(value) if type(value) is int and value in HTTP_ENUM else 'OTHER'
class StatusOpener:
    def __init__(self,opener,meta): self.inner=opener;self.meta=meta
    def open(self,*args,**kwargs):
        self.meta['http_status']='NOT_SEEN'
        try:
            response=self.inner.open(*args,**kwargs)
        except HTTPError as exc:
            self.meta['http_status']=safe_status(exc.code)
            raise
        self.meta['http_status']=safe_status(response.status)
        return response
class StagedGET:
    def __init__(self,inner,meta): self.inner=inner;self.meta=meta;self.logs_seen=0
    def _call(self,phase,method,*args):
        self.meta.update(active_phase=phase,http_status='NOT_SEEN')
        out=method(*args)
        self.meta.update(last_completed_phase=phase,active_phase='ASSEMBLE_LOCAL_VALIDATION')
        return out
    def attempt(self,*args): return self._call('NATIVE_ATTEMPT',self.inner.attempt,*args)
    def jobs(self,*args): return self._call('NATIVE_JOBS',self.inner.jobs,*args)
    def artifacts(self,*args): return self._call('NATIVE_ARTIFACT_LIST',self.inner.artifacts,*args)
    def artifact_zip(self,*args): return self._call('NATIVE_ARTIFACT_ZIP',self.inner.artifact_zip,*args)
    def logs(self,*args):
        self.logs_seen+=1
        return self._call('NATIVE_SEQUENCE_LOG' if self.logs_seen==1 else 'NATIVE_SIBLING_LOG',self.inner.logs,*args)
def probe(e,meta):
    root=Path(e['GITHUB_WORKSPACE']); pin=FIXED_SHA; fixed=fixed_cut(FIXED_CUT)
    meta.update(source_cut_utc=fixed.isoformat(),transport_status='FAIL',admission_status='HOLD',admission_reason='HISTORICAL_ONLY_NO_ISSUE',active_phase='LOCAL_CHECKOUT_PINS')
    if head(root/'review')!=e['GITHUB_SHA'] or head(root/'code')!=CODE or head(root/'source')!=pin: raise ValueError('SOURCE_LOCAL_PIN_MISMATCH')
    sys.path.insert(0,str(root/'code'))
    from scripts.cycle_navigator.native_source_reader_14d import NativeGET
    from scripts.cycle_navigator.native_source_lineage_14d import GitSnapshot,csv_paths,select_day,assemble_day
    from scripts.cycle_navigator.price_input_attestation import measure_neutral14_read_only_batch,replay_neutral14_native_day,bind_neutral14_durable_snapshot
    holder={}; started=time.monotonic_ns(); custody=[]
    def deadline_check():
        if time.monotonic_ns()>holder['deadline']: raise ValueError('SOURCE_PROSPECTIVE_TOTAL_DEADLINE')
    def read_batch(deadline):
        holder.update(deadline=deadline,start=deadline-LIMIT_NS)
        meta.update(active_phase='NATIVE_INITIALIZATION',last_completed_phase='LOCAL_CHECKOUT_PINS')
        g=NativeGET(token=e['GITHUB_TOKEN'],deadline_ns=deadline)
        g._opener=StatusOpener(g._opener,meta)
        s=GitSnapshot(root/'source',pin,deadline)
        meta.update(active_phase='NATIVE_MAIN_READ',last_completed_phase='NATIVE_INITIALIZATION')
        try:
            seen=g.main().value
            if not hex40(seen): raise ValueError('SOURCE_CURRENT_MAIN_CHANGED')
            meta['main_seen_sha']=seen
            if seen==pin: meta['main_relation']='SAME'
            else:
                s.raw('merge-base','--is-ancestor',pin,seen); meta['main_relation']='PINNED_ANCESTOR'
        except Exception: meta['main_relation']='UNVERIFIED'
        meta['actual_cut_utc']=floor(datetime.now(timezone.utc)).isoformat()
        meta.update(active_phase='DAY_CENSUS',http_status='NOT_SEEN')
        paths=csv_paths(fixed)
        if len(paths)!=29 or len(set(paths))!=29: raise ValueError('SOURCE_DAY_COUNT')
        raw=[]
        for i,path in enumerate(paths,1):
            deadline_check()
            meta.update(day_ordinal=i,active_phase='SELECT_DAY',http_status='NOT_SEEN')
            day_pin=select_day(s,path)
            meta.update(last_completed_phase='SELECT_DAY',active_phase='ASSEMBLE_DAY')
            row,receipt=assemble_day(s,day_pin,StagedGET(g,meta))
            deadline_check()
            raw.append(row)
            custody.append(receipt['custody']['state'])
            meta.update(completed_days=len(raw),last_completed_phase='ASSEMBLE_DAY',active_phase='DAY_COMPLETE')
        meta.update(active_phase='CUSTODY_CENSUS',http_status='NOT_SEEN')
        now=time.monotonic_ns(); meta['transport_elapsed_ns']=max(0,now-holder['start'])
        z=custody.count('RAW_ZIP_VERIFIED'); x=sum(custody.count(k) for k in ('RETENTION_ELAPSED_NO_LISTED_ARTIFACT','RETENTION_ELAPSED_LISTED_EXPIRED'))
        if len(raw)!=29 or len(custody)!=29 or z+x!=29: raise ValueError('SOURCE_CUSTODY_COUNT')
        meta.update(days=29,raw_zip_verified=z,retention_elapsed=x); holder['raw']=raw
        deadline_check()
        meta.update(transport_status='PASS',transport_reason='OK',last_completed_phase='CUSTODY_CENSUS')
        return raw,pin
    try:
        try:
            raw,window,got=measure_neutral14_read_only_batch(read_batch,limit_seconds=120)
            if got!=pin: raise ValueError('SOURCE_LOCAL_PIN_MISMATCH')
            meta['measure_status']='PASS'
        except Exception as exc:
            why=reason(exc); meta['measure_status']='HOLD'
            if why in {'SOURCE_PROSPECTIVE_TOTAL_DEADLINE','SOURCE_LOCAL_PIN_MISMATCH'} or meta['transport_status']!='PASS':
                meta.update(transport_status='FAIL',transport_reason=why)
                raise
            raw=holder['raw']
        finally:
            if meta['transport_status']!='PASS': meta['transport_elapsed_ns']=max(0,time.monotonic_ns()-holder.get('start',started))
        try:
            deadline_check()
            meta.update(active_phase='REPLAY_ASOF',http_status='NOT_SEEN')
            asof=max([fixed]+[clock(d[3]['updated'])+timedelta(seconds=1) for d in raw]+[clock(d[4]['completed_at'])+timedelta(seconds=1) for d in raw])
            meta['replay_asof_utc']=asof.isoformat()
            days=[]
            for i,d in enumerate(raw,1):
                deadline_check()
                meta.update(active_phase='REPLAY_DAY',day_ordinal=i)
                rows,evidence=replay_neutral14_native_day(*d,issued_at=asof)
                deadline_check()
                days.append((rows,evidence)); meta.update(replay_days=len(days),last_completed_phase='REPLAY_DAY')
                if evidence.get('raw_provider_bytes_reverified') is True:
                    meta['replay_zip_members_verified']=meta.get('replay_zip_members_verified',0)+1
                    meta['replay_same_window_hours']=meta.get('replay_same_window_hours',0)+evidence['same_window_raw_pairs']
                    meta['replay_earlier_window_hours']=meta.get('replay_earlier_window_hours',0)+evidence['earlier_window_corroborated_pairs']
            meta['active_phase']='REPLAY_BIND'
            if meta.get('replay_zip_members_verified',0)!=meta['raw_zip_verified']: raise ValueError('SOURCE_CUSTODY_COUNT')
            if floor(asof)!=fixed: raise ValueError('REPLAY_CUT_SHIFTED')
            grid,proof,_=bind_neutral14_durable_snapshot(days,issued_at=asof,snapshot_sha=pin)
            deadline_check()
            if len(grid)!=1346 or proof.get('contract')!='CN_NEUTRAL14_NATIVE_REPLAY_ONLY_v1': raise ValueError('SOURCE_PAIRED_GRID')
            a,b=proof.get('tape_sha256'),proof.get('original_receipt_sha256')
            if not hex64(a) or not hex64(b): raise ValueError('SOURCE_REPLAY_HASH_INVALID')
            meta.update(replay_status='PASS',replay_reason='OK',replay_paired_hours=673,replay_tape_sha256=a,replay_receipt_sha256=b,last_completed_phase='REPLAY_BIND',active_phase='COMPLETE')
        except Exception as exc:
            meta.update(replay_status='HOLD',replay_reason=reason(exc))
    finally:
        meta['total_elapsed_ns']=max(0,time.monotonic_ns()-holder.get('start',started))
        if meta['total_elapsed_ns']>LIMIT_NS and meta.get('replay_status')=='PASS':
            meta.update(replay_status='HOLD',replay_reason='SOURCE_PROSPECTIVE_TOTAL_DEADLINE')
if __name__=='__main__':
    with open(os.devnull,'w') as silent,contextlib.redirect_stdout(silent),contextlib.redirect_stderr(silent):
        out=run(os.environ,probe)
    print(json.dumps(out,sort_keys=True));sys.exit(0 if out['transport_status']=='PASS' and out['replay_status']=='PASS' else 1)

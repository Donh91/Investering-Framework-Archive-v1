import copy, json, unittest, io, tarfile
from pathlib import Path
from scripts.health import provider_budget_capture_binding as bind
from scripts.health import provider_budget_status as budget
from scripts.health import provider_budget_scope_final as scope
from tests.health.test_provider_budget_capture_binding import fixture, with_zip, NOW, PATH

WORKFLOW = (Path(__file__).resolve().parents[2] / '.github/workflows/daily-raw-owner-capture.yml').read_bytes()
STAMP='2026-12-24T19:32:30Z'

def pair(frame, remaining):
    amount=scope.COST[frame]
    billing={'credits_remaining':remaining,'credits_used':amount,'expected_credits':amount,'attempt_count':1,'provider_credit_header_observations':[{'attempt':1,'credits_remaining_header':remaining,'credits_used_header':amount}]}
    s={'contract':'CFGI_OWNER_SNAPSHOT_v3','source':'CFGI_V3','timeframe':frame,'retrieved_at_utc':STAMP,'rows':[{'symbol':y,'asset_class':z,'owner_status':'PASS'} for y,z in zip(scope.SYMBOLS,['index','crypto','crypto'])],'fields':scope.FIELDS[frame],'symbols':scope.SYMBOLS,'limit':1,'billing':billing}
    raw=budget.canon(s)
    r={'contract':'CFGI_OWNER_RECEIPT_v3','status':'PASS','timeframe':frame,'retrieved_at_utc':STAMP,'row_count':3,'fields':scope.FIELDS[frame],'sha256':bind.sha256(raw),'billing':billing}
    return s,r

def log(rs):return '\n'.join(f'2026-12-24T19:32:30.{i+1}000000Z '+json.dumps(r,sort_keys=True) for i,r in enumerate(rs))

def make(slow=True, rem=32):
    md,_=fixture(True)
    pairs=[pair('4h',rem)]+([pair('1d',rem-3)] if slow else [])
    def files(p):
        s,r=p; return [(scope.DIR[r['timeframe']]+'owner_snapshot.json',budget.canon(s)),(scope.DIR[r['timeframe']]+'receipt.json',budget.canon(r))]
    four=files(pairs[0])
    codes={'cfgi_sentiment':0}
    if slow:codes['cfgi_sentiment_1d']=0
    entries=[('collector-status.json',budget.canon(codes))]+four+(files(pairs[1]) if slow else [])
    c=bind.parse(md['capture_raw']); plan=c['execution_plan'];plan['slow_macro_planned']=slow
    plan['plan_sha256']=bind.sha256(budget.canon({k:v for k,v in plan.items() if k!='plan_sha256'}))
    row=c['owners'][0]; row['files']=[{'path':n,'bytes':len(v),'sha256':bind.sha256(v)} for n,v in four];row['total_bytes']=sum(len(v) for n,v in four)
    md['capture_raw']=budget.canon(c);md['source_commit']['files'][0]['sha']=bind.git_blob(md['capture_raw'])
    job={'id':111,'run_id':md['expected_run'],'run_attempt':1,'head_sha':md['run']['head_sha'],'name':'capture','status':'completed','conclusion':'success','started_at':'2026-12-24T19:29:50Z','completed_at':'2026-12-24T19:32:54Z'}
    evidence=dict(workflow_raw=WORKFLOW,jobs={'total_count':1,'jobs':[job]},log_job_id=111,job_log=log([r for s,r in pairs]))
    return md,entries,evidence,pairs

def result(md,entries,ev):
    md,raw=with_zip(md,entries)
    return scope.materialize_final(artifact_raw=raw,now=NOW,**ev,**md)

class FinalScopeTests(unittest.TestCase):
    def test_slow_actual_shape_and_next_standard_cost(self):
        md,e,ev,_=make(True); p=result(md,e,ev); r=p['providers']['CFGI']
        self.assertEqual(p['account_final_scope_binding']['final_scope'],'1d');self.assertEqual(r['credits_remaining'],29)
        self.assertEqual(r['credits_used'],33);self.assertEqual(r['current_standard_call_expected_credits'],30)
        self.assertEqual(p['status'],'DEGRADED');self.assertEqual(r['status'],'LOW_INSUFFICIENT_FOR_NEXT_STANDARD_CALL')
        self.assertFalse(p['authority']['provider_retry_authority'])
        # Prior V3 exactly demonstrates false final PASS at32 before 1d debit.
        md,raw=with_zip(md,e); old=bind.materialize(artifact_raw=raw,now=NOW,**md)
        self.assertEqual(old['status'],'PASS');self.assertEqual(old['providers']['CFGI']['credits_remaining'],32)
    def test_4h_only_legitimate(self):
        md,e,ev,_=make(False);p=result(md,e,ev);r=p['providers']['CFGI']
        self.assertEqual(p['status'],'PASS');self.assertEqual(p['account_final_scope_binding']['final_scope'],'4h');self.assertEqual(r['credits_remaining'],32)
    def held(self,md,e,ev):
        p=result(md,e,ev);r=p['providers']['CFGI'];self.assertEqual(p['status'],'UNKNOWN');self.assertIsNone(r['credits_remaining']);self.assertIsNone(r['credits_used']);self.assertEqual(p['account_final_scope_binding']['status'],'UNKNOWN')
    def test_missing_or_unlogged_1d_and_interruption(self):
        md,e,ev,pairs=make();self.held(md,[x for x in e if not x[0].startswith(scope.DIR['1d'])],ev)
        x=copy.deepcopy(ev);x['job_log']=log([pairs[0][1]]);self.held(md,e,x)
        x=copy.deepcopy(ev);x['jobs']['jobs'][0]['conclusion']='cancelled';self.held(md,e,x)
    def test_attempt_provider_and_clock_mismatch(self):
        md,e,ev,pairs=make()
        for mutate in [lambda x:x['jobs']['jobs'][0].update(run_attempt=2),lambda x:x.update(log_job_id=112),lambda x:x['jobs']['jobs'][0].update(run_id=123),lambda x:x.update(workflow_raw=b'unknown'),lambda x:x.update(job_log=x['job_log'].replace('19:32:30.2','19:32:35.2'))]:
            x=copy.deepcopy(ev);mutate(x);self.held(md,e,x)
        # Even with an internally consistent changed 1D receipt/snapshot, wrong provider rejects.
        s,r=copy.deepcopy(pairs[1]);s['source']='OTHER';raw=budget.canon(s);r['sha256']=bind.sha256(raw)
        e2=[(n,raw if n==scope.DIR['1d']+'owner_snapshot.json' else budget.canon(r) if n==scope.DIR['1d']+'receipt.json' else v) for n,v in e]
        x=copy.deepcopy(ev);x['job_log']=log([pairs[0][1],r]); self.held(md,e2,x)
    def test_duplicate_reordered_contradictory_and_unknown_debit(self):
        md,e,ev,pairs=make();r4,r1=[r for s,r in pairs]
        for records in [[r4,r1,r1],[r1,r4],[r4],[r4,dict(r1,status='DEGRADED')]]:
            x=copy.deepcopy(ev);x['job_log']=log(records);self.held(md,e,x)
        for v in [None,True,4]:
            r=copy.deepcopy(r1);r['billing']['credits_used']=v;r['billing']['provider_credit_header_observations'][0]['credits_used_header']=v
            x=copy.deepcopy(ev);x['job_log']=log([r4,r]);self.held(md,e,x)
    def test_pagination_duplicate_jobs_and_scope_contradiction(self):
        md,e,ev,pairs=make()
        for mutate in [lambda x:x['jobs'].update(total_count=2),lambda x:x['jobs']['jobs'].append(copy.deepcopy(x['jobs']['jobs'][0])) or x['jobs'].update(total_count=2)]:
            x=copy.deepcopy(ev);mutate(x);self.held(md,e,x)
        md4,e4,ev4,_=make(False); unexpected=[x for x in e if x[0].startswith(scope.DIR['1d'])]
        self.held(md4,e4+unexpected,ev4)
    def test_final_writer_refuses_bare_v3_credit(self):
        md,e,ev,_=make(); clone,raw=with_zip(md,e); old=bind.materialize(artifact_raw=raw,now=NOW,**clone)
        with self.assertRaises(ValueError):scope.latest_action_final(old,None)
        p=result(md,e,ev)
        with self.assertRaises(ValueError):scope.latest_action_final(p,None)
        evidence=dict(artifact_raw=raw,**ev,**clone)
        self.assertEqual(scope.latest_action_final(p,None,source_evidence=evidence),"WRITE_FIRST_BOUND")
    def test_writer_refuses_rehashed_impossible_and_plausible_forgery(self):
        md,e,ev,_=make(); clone,raw=with_zip(md,e); evidence=dict(artifact_raw=raw,**ev,**clone); p=result(md,e,ev)
        for mutate in [lambda x:x['providers']['CFGI'].update(credits_remaining=-1),lambda x:x['providers']['CFGI'].update(credits_remaining=True),lambda x:x['providers']['CFGI'].update(credits_used=-1),lambda x:x['providers']['CFGI'].update(credits_used=True),lambda x:x['providers']['CFGI'].update(current_standard_call_expected_credits=3),lambda x:x['providers']['CFGI'].update(credits_remaining=28),lambda x:x['providers']['CFGI'].update(credits_used=32),lambda x:x['providers']['CFGI'].update(reason='OTHER'),lambda x:x.update(status='PASS'),lambda x:x['account_final_scope_binding']['receipts'][1].update(receipt_sha256='0'*64),lambda x:x['account_final_scope_binding']['receipts'][1].update(native_log_utc='2026-12-24T19:32:29Z'),lambda x:x['account_final_scope_binding'].update(capture_job_id=112)]:
            x=copy.deepcopy(p);mutate(x);x['status_sha256']=bind.sha256(budget.canon({k:v for k,v in x.items() if k!='status_sha256'}))
            with self.assertRaises(ValueError):scope.latest_action_final(x,None,source_evidence=evidence)
    def test_historical_retrieval_cannot_precede_prior_receipt_log(self):
        md,e,ev,pairs=make();s,r=copy.deepcopy(pairs[1]);s['retrieved_at_utc']=r['retrieved_at_utc']='2026-12-24T19:32:29Z';raw=budget.canon(s);r['sha256']=bind.sha256(raw)
        e2=[(n,raw if n==scope.DIR['1d']+'owner_snapshot.json' else budget.canon(r) if n==scope.DIR['1d']+'receipt.json' else v) for n,v in e]
        x=copy.deepcopy(ev);x['job_log']=log([pairs[0][1],r]);self.held(md,e2,x)
    def test_same_attempt_prior_proof_conflict_holds_not_noop(self):
        md,e,ev,_=make(); clone,raw=with_zip(md,e); evidence=dict(artifact_raw=raw,**ev,**clone); p=result(md,e,ev)
        self.assertEqual(scope.latest_action_final(p,copy.deepcopy(p),source_evidence=evidence),"NOOP_IDENTICAL_ATTEMPT")
        for mutate in [lambda x:x.pop('account_final_scope_binding'),lambda x:x['account_final_scope_binding']['receipts'][1].update(receipt_sha256='0'*64)]:
            previous=copy.deepcopy(p);mutate(previous);previous['status_sha256']=bind.sha256(budget.canon({k:v for k,v in previous.items() if k!='status_sha256'}))
            self.assertEqual(scope.latest_action_final(p,previous,source_evidence=evidence),"HOLD_SAME_ATTEMPT_SCOPE_PROOF_CONFLICT")
        # Distinct attempt precedence is still native V3 policy, not this same-attempt conflict.
        for delta,want in [(-1,'WRITE_NEWER_BOUND'),(1,'NOOP_OLDER_CAPTURE')]:
            previous=copy.deepcopy(p);previous['source_run_id']='gh-123-1';previous['source_binding']['source_run_id']='gh-123-1'
            previous['source_binding']['capture_recorded_at_utc']='2026-12-24T19:32:33Z' if delta<0 else '2026-12-24T19:32:35Z'
            previous['status_sha256']=bind.sha256(budget.canon({k:v for k,v in previous.items() if k!='status_sha256'}))
            self.assertEqual(scope.latest_action_final(p,previous,source_evidence=evidence),want)
        previous=copy.deepcopy(p);previous['source_run_id']=p['source_run_id'].rsplit('-',1)[0];previous.pop('source_binding');previous.pop('account_final_scope_binding')
        previous['status_sha256']=bind.sha256(budget.canon({k:v for k,v in previous.items() if k!='status_sha256'}))
        self.assertEqual(scope.latest_action_final(p,previous,source_evidence=evidence),"HOLD_LEGACY_ORDER_UNPROVEN")
    def test_legacy_same_attempt_cold_receipt_must_not_hide_final_scope(self):
        for slow,want in [(True,"HOLD_SAME_ATTEMPT_SCOPE_PROOF_CONFLICT"),(False,"NOOP_LEGACY_SAME_ATTEMPT")]:
            md,e,ev,_=make(slow); clone,raw=with_zip(md,e); p=result(md,e,ev)
            files={k:v for k,v in e if k.startswith(bind.OWNER_DIR)}
            archive=io.BytesIO()
            with tarfile.open(fileobj=archive,mode="w:gz") as tar:
                for name,body in files.items():
                    member=tarfile.TarInfo(name);member.size=len(body);tar.addfile(member,io.BytesIO(body))
            arc=archive.getvalue(); run=md['expected_run']; attempt=md['expected_attempt']; key=f'anchor-{run}-{attempt}'
            archive_path=f'03_DAILY_CAPTURE_LOGS/raw/2026/12/24/cfgi-owner-output-{key}.tar.gz';manifest_path=f'03_DAILY_CAPTURE_LOGS/raw/2026/12/24/RAW_MANIFEST_{key}.json'
            manifest=budget.canon({'contract':'RAW_OWNER_PAYLOAD_MANIFEST_v2','run_id':key,'retention':'PERMANENT_GIT_COLD_LANE','archives':[{'owner_dir':'cfgi-owner-output','archive_path':archive_path,'archive_bytes':len(arc),'archive_sha256':bind.sha256(arc),'source_bytes':sum(map(len,files.values())),'members':[{'path':k,'bytes':len(v),'sha256':bind.sha256(v)} for k,v in files.items()]}]})
            for path,body in [(archive_path,arc),(manifest_path,manifest)]:clone['source_commit']['files'].append({'filename':path,'status':'added','sha':bind.git_blob(body)})
            previous=budget.build(bind.parse(files[bind.RECEIPT]),f'gh-{run}',now=NOW)
            legacy=dict(clone,manifest_raw=manifest,archive_raw=arc)
            evidence=dict(artifact_raw=raw,**ev,**clone)
            self.assertEqual(bind.latest_action(p,previous,legacy_source=legacy),'NOOP_LEGACY_SAME_ATTEMPT')
            self.assertEqual(scope.latest_action_final(p,previous,source_evidence=evidence,legacy_source=legacy),want)
    def test_artifact_log_binding_and_same_second_order(self):
        md,e,ev,pairs=make(); self.assertEqual(pairs[0][1]['retrieved_at_utc'],pairs[1][1]['retrieved_at_utc'])
        self.assertEqual(result(md,e,ev)['account_final_scope_binding']['status'],'PASS')
        self.held(md,[(n,v+b' ' if n.endswith('cfgi-1d-owner-output/owner_snapshot.json') else v) for n,v in e],ev)

if __name__=='__main__':unittest.main()

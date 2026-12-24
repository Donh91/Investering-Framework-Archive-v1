import copy, unittest
from scripts.health import provider_budget_native_caller as caller
from scripts.health import provider_budget_capture_binding as bind
from scripts.health import provider_budget_status as budget
from tests.health.test_provider_budget_scope_final import make, result
from tests.health.test_provider_budget_capture_binding import with_zip, NOW


def inputs(slow=True):
    md,e,ev,_=make(slow); clone,raw=with_zip(md,e); source=dict(artifact_raw=raw,**ev,**clone)
    run=source['run']; event={'workflow_run':{k:run[k] for k in ('id','run_attempt','head_sha','workflow_id','head_branch','conclusion')}}
    prior={'main_sha':source['main_sha'],'path':caller.LATEST_PATH,'state':'ABSENT','raw':None,'git_blob_sha':None}
    return dict(event_name='workflow_run',event=event,source_evidence=source,remote_main_sha=source['main_sha'],prior_read=prior,now=NOW)


def prior(x,p):
    raw=budget.canon(p);x['prior_read'].update(state='PRESENT',raw=raw,git_blob_sha=bind.git_blob(raw))


class CallerTests(unittest.TestCase):
    def test_exact_native_prepare_value_free_only(self):
        x=inputs();plan,packet=caller.prepare(**x)
        self.assertEqual(plan['action'],'WRITE_FIRST_BOUND');self.assertTrue(plan['write_candidate']);self.assertFalse(plan['release_authority'])
        self.assertEqual(plan['candidate_status_sha256'],packet['status_sha256'])
        self.assertNotIn('credits_remaining',plan);self.assertNotIn('credits_used',plan);self.assertNotIn('providers',plan)
    def test_actual_event_must_bind_attempt_and_identity(self):
        mutations=[lambda x:x['event']['workflow_run'].pop('run_attempt'),lambda x:x['event']['workflow_run'].update(run_attempt=2),lambda x:x['event']['workflow_run'].update(id=True),lambda x:x['event']['workflow_run'].update(head_sha='f'*40),lambda x:x['event']['workflow_run'].update(workflow_id=42),lambda x:x['event']['workflow_run'].update(conclusion='failure')]
        for mutate in mutations:
            x=inputs();mutate(x)
            with self.assertRaises(ValueError):caller.prepare(**x)
    def test_prior_exact_main_and_blob(self):
        for mutate in [lambda x:x.update(remote_main_sha='f'*40),lambda x:x['prior_read'].update(main_sha='f'*40),lambda x:x['prior_read'].update(path='LATEST.json'),lambda x:x['prior_read'].update(raw=b'{}'),lambda x:x['prior_read'].update(state='UNKNOWN'),lambda x:x['prior_read'].update(state='PRESENT',raw=b'{}',git_blob_sha='f'*40)]:
            x=inputs();mutate(x)
            with self.assertRaises(ValueError):caller.prepare(**x)
    def test_repeat_same_attempt_and_conflicting_prior(self):
        x=inputs();_,p=caller.prepare(**x); prior(x,p)
        plan,_=caller.prepare(**x);self.assertEqual(plan['action'],'NOOP_IDENTICAL_ATTEMPT');self.assertFalse(plan['write_candidate'])
        p=copy.deepcopy(p);p.pop('account_final_scope_binding');p['status_sha256']=bind.sha256(budget.canon({k:v for k,v in p.items() if k!='status_sha256'}));prior(x,p)
        plan,_=caller.prepare(**x);self.assertEqual(plan['action'],'HOLD_SAME_ATTEMPT_SCOPE_PROOF_CONFLICT');self.assertFalse(plan['write_candidate'])
    def test_manual_never_selects_convenient_older_success(self):
        x=inputs();x['event_name']='workflow_dispatch';r=dict(x['source_evidence']['run'],created_at='2026-12-24T19:29:49Z');x['manual_runs']={'total_count':1,'workflow_runs':[r]}
        self.assertEqual(caller.prepare(**x)[0]['action'],'WRITE_FIRST_BOUND')
        latest=dict(r,id=r['id']+1,created_at='2026-12-24T19:30:49Z',conclusion='failure');x['manual_runs']={'total_count':2,'workflow_runs':[r,latest]}
        with self.assertRaises(ValueError):caller.prepare(**x)
        x['manual_runs']={'total_count':2,'workflow_runs':[r]}
        with self.assertRaises(ValueError):caller.prepare(**x)
    def test_reprepare_refuses_old_source_context_after_main_drift(self):
        x=inputs();plan,p=caller.prepare(**x);self.assertTrue(plan['write_candidate']);x['remote_main_sha']='a'*40;x['prior_read']['main_sha']='a'*40
        with self.assertRaises(ValueError):caller.prepare(**x)

if __name__=='__main__':unittest.main()

import json
from datetime import datetime, timezone
from pathlib import Path
import subprocess, sys
import pytest
from scripts.health.build_actions_budget_guard import evaluate

NOW=datetime(2030,1,29,12,tzinfo=timezone.utc)
def fixture(**kw):
    return dict(contract='GITHUB_ACTIONS_USAGE_SNAPSHOT_USD_v2',currency='USD',coverage='COMPLETE_SHARED_COMPUTE',visibility_basis='AT_USAGE_TIME',source_status='OWNER_ADMITTED',observed_at_utc='2030-01-29T11:00:00Z',cycle_start_date_utc='2030-01-01',reset_date_utc='2030-02-01',included_compute_usd='20',shared_compute_used_usd='2',public_standard_runner_usd='700',paid_actions_spend_usd='0',paid_actions_budget_usd='99',paid_actions_storage_spend_usd='0',stop_usage=True,source_ref='PRIVATE_SENTINEL')|kw

def admit(s,now=NOW):return evaluate(s,now,source_admitted=True)
def test_unknown_private_redaction():
    assert evaluate({'contract':'INVALID','source_ref':'PRIVATE_SENTINEL'},NOW)['usage_snapshot']=={}
def test_untrusted_claim_is_not_admission():
    assert evaluate(fixture(),NOW)['snapshot_status']=='USD_SOURCE_NOT_ADMITTED'
def test_valid_structural_source():assert admit(fixture())['state']=='NORMAL'
def test_non_dict():assert evaluate([],NOW)['state']=='UNKNOWN'
def test_public_runner_excluded():assert admit(fixture(public_standard_runner_usd='999999'))==admit(fixture(public_standard_runner_usd='0'))
def test_paid_budget_excluded():assert admit(fixture(shared_compute_used_usd='20',paid_actions_budget_usd='999'))['snapshot_status']=='INCLUDED_COMPUTE_EXHAUSTED'
@pytest.mark.parametrize('change,reason',[
    ({'coverage':'PARTIAL'},'USD_SOURCE_OR_SCOPE_UNVERIFIED'),({'visibility_basis':'CURRENT_ONLY'},'USD_SOURCE_OR_SCOPE_UNVERIFIED'),({'source_status':'UNVERIFIED'},'USD_SOURCE_OR_SCOPE_UNVERIFIED'),({'currency':'EUR'},'USD_SOURCE_OR_SCOPE_UNVERIFIED'),({'observed_at_utc':'2030-01-27T11:00:00Z'},'STALE_USAGE_SNAPSHOT'),({'observed_at_utc':'2030-01-29T13:00:00Z'},'SNAPSHOT_FROM_FUTURE'),({'observed_at_utc':'2030-01-29T11:00:00'},'INVALID_SNAPSHOT_FIELDS'),({'stop_usage':None},'STOP_USAGE_UNVERIFIED'),({'stop_usage':'false'},'STOP_USAGE_UNVERIFIED'),({'paid_actions_spend_usd':'1'},'PAID_USAGE_PRESENT'),({'paid_actions_storage_spend_usd':'1','paid_actions_spend_usd':'1'},'PAID_USAGE_PRESENT')])
def test_guard_cases(change,reason):assert admit(fixture(**change))['snapshot_status']==reason
@pytest.mark.parametrize('value',['NaN','Infinity',-1,True,None])
def test_numeric(value):assert admit(fixture(shared_compute_used_usd=value))['state']=='UNKNOWN'
def test_reset():assert admit(fixture(),datetime(2030,2,1,tzinfo=timezone.utc))['snapshot_status']=='SNAPSHOT_PRE_RESET'
@pytest.mark.parametrize('change',[{}, {'coverage':'BAD'}, {'shared_compute_used_usd':'20'}, {'stop_usage':False}])
def test_redaction_and_no_dispatch(change):
    s=admit(fixture(**change));assert s['usage_snapshot']=={} and s['usage_pct'] is None and not s['dispatch_authorized'] and not s['paid_usage_authorized'];assert 'PRIVATE_SENTINEL' not in json.dumps(s)
def test_cli_never_trusts_input(tmp_path):
    inp=tmp_path/'input.json';inp.write_text(json.dumps(fixture()));out=tmp_path/'out.json';md=tmp_path/'out.md'
    p=subprocess.run([sys.executable,'scripts/health/build_actions_budget_guard.py','--snapshot',str(inp),'--json-output',str(out),'--md-output',str(md),'--now','2030-01-29T12:00:00Z'],capture_output=True,text=True,check=True)
    assert json.loads(out.read_text())['snapshot_status']=='USD_SOURCE_NOT_ADMITTED';assert 'PRIVATE_SENTINEL' not in out.read_text()+md.read_text()+p.stdout+p.stderr

def test_legacy_cli_redaction(tmp_path):
    inp=tmp_path/'input.json';inp.write_text(json.dumps(dict(contract='GITHUB_ACTIONS_USAGE_SNAPSHOT_v1',source_ref='PRIVATE_SENTINEL',source_type='OWNER',observed_at_utc='2030-01-29T11:00:00Z',cycle_start_date_utc='2030-01-01',reset_date_utc='2030-02-01',included_minutes=1000,used_minutes=321,stop_usage=True)));out=tmp_path/'out.json';md=tmp_path/'out.md'
    p=subprocess.run([sys.executable,'scripts/health/build_actions_budget_guard.py','--snapshot',str(inp),'--json-output',str(out),'--md-output',str(md),'--now','2030-01-29T12:00:00Z'],capture_output=True,text=True,check=True)
    s=json.loads(out.read_text());assert s['state']=='UNKNOWN' and s['snapshot_status']=='LEGACY_MINUTE_CONTRACT' and s['usage_snapshot']=={};assert 'PRIVATE_SENTINEL' not in out.read_text()+md.read_text()+p.stdout+p.stderr

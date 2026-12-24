"""Pure protected-readback preparation boundary for the existing #2576 caller.

No network, writes, credentials or provider requests. The existing workflow must
supply authenticated native metadata/bytes and rerun before every nonforce push.
The private packet is not the value-free handoff and must never be logged/exported.
"""
from datetime import datetime, timezone
from scripts.health import provider_budget_capture_binding as bind
from scripts.health import provider_budget_scope_final as scope
from scripts.health import provider_budget_status as budget

LATEST_PATH = '03_WEEKLY_OPERATIONS/provider_budget/LATEST.json'


def need(ok, reason):
    if not ok: raise ValueError(reason)


def exact_event(event_name, event, source, manual_runs=None):
    """Resolve existing event only; no fallback to older convenient success."""
    run = source['run']
    expected_id, expected_attempt = source['expected_run'], source['expected_attempt']
    if event_name == 'workflow_run':
        row = event.get('workflow_run', {})
        need(type(row.get('id')) is int and row['id'] == expected_id
             and type(row.get('run_attempt')) is int and row['run_attempt'] == expected_attempt
             and row.get('head_sha') == run.get('head_sha')
             and row.get('workflow_id') == bind.WORKFLOW_ID
             and row.get('head_branch') == 'main' and row.get('conclusion') == 'success', 'CALLER_EVENT_SOURCE_MISMATCH')
    elif event_name == 'workflow_dispatch':
        # Native caller must obtain a complete authenticated bounded list; all
        # returned attempts for this workflow/main are considered, not just PASS.
        rows = (manual_runs or {}).get('workflow_runs')
        total = (manual_runs or {}).get('total_count')
        need(type(rows) is list and type(total) is int and total == len(rows) and total > 0
             and len({(r.get('id'),r.get('run_attempt')) for r in rows}) == total, 'CALLER_MANUAL_CENSUS_INCOMPLETE')
        need(all(type(r.get('id')) is int and type(r.get('run_attempt')) is int
                 and r.get('workflow_id') == bind.WORKFLOW_ID and r.get('head_branch') == 'main' for r in rows), 'CALLER_MANUAL_RUN_IDENTITY')
        latest = max(rows, key=lambda r:(bind.dt(r['created_at']), r['id'], r['run_attempt']))
        need(latest['id'] == expected_id and latest['run_attempt'] == expected_attempt
             and latest.get('head_sha') == run.get('head_sha') and latest.get('status') == 'completed'
             and latest.get('conclusion') == 'success', 'CALLER_MANUAL_LATEST_NOT_QUALIFIED')
    else:
        raise ValueError('CALLER_EVENT_UNSUPPORTED')


def prior_at_main(prior_read, main_sha):
    """Authenticated exact contents read (or explicit path absence) at pinned main.
    Caller cannot use latest moving pointer or unauthenticated absent assertion.
    """
    need(type(prior_read) is dict and prior_read.get('main_sha') == main_sha
         and prior_read.get('path') == LATEST_PATH, 'CALLER_PRIOR_REF_MISMATCH')
    raw, blob = prior_read.get('raw'), prior_read.get('git_blob_sha')
    if prior_read.get('state') == 'ABSENT':
        need(raw is None and blob is None, 'CALLER_PRIOR_ABSENCE_CONTRADICTION')
        return None
    need(prior_read.get('state') == 'PRESENT' and type(raw) is bytes
         and 0 < len(raw) <= bind.LIMIT_UNPACKED and bind.git_blob(raw) == blob, 'CALLER_PRIOR_BYTES_UNVERIFIED')
    row = bind.parse(raw)
    need(type(row) is dict, 'CALLER_PRIOR_NOT_MAPPING')
    return row


def prepare(*, event_name, event, source_evidence, remote_main_sha, prior_read,
            now=None, manual_runs=None, legacy_source=None):
    """Returns value-free plan and private candidate packet; does not write.

    Invoke again with freshly authenticated main/prior/evidence immediately
    before every push attempt. Never rebase an already staged older packet.
    A successful plan is not a reservation or release approval.
    """
    need(type(source_evidence) is dict and 'now' not in source_evidence
         and source_evidence.get('main_sha') == remote_main_sha, 'CALLER_SOURCE_MAIN_DRIFT')
    exact_event(event_name,event,source_evidence,manual_runs)
    previous=prior_at_main(prior_read,remote_main_sha)
    generated=(now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    packet=scope.materialize_final(now=generated,**source_evidence)
    action=scope.latest_action_final(packet,previous,source_evidence=source_evidence,legacy_source=legacy_source)
    plan={'contract':'CFGI_READBACK_PUBLICATION_PLAN_v1','source_run_id':packet['source_run_id'],
          'expected_main_sha':remote_main_sha,'expected_prior_git_blob':prior_read.get('git_blob_sha'),
          'candidate_status_sha256':packet['status_sha256'],'action':action,'status':packet['status'],
          'final_scope_status':packet['account_final_scope_binding']['status'],
          'write_candidate':action in ('WRITE_FIRST_BOUND','WRITE_NEWER_BOUND'),
          'native_source_evidence_recompute_required':True,'provider_retry_authority':False,
          'portfolio_action':False,'release_authority':False}
    plan['plan_sha256']=bind.sha256(budget.canon(plan))
    return plan,packet

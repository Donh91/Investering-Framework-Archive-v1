import json
import tempfile
import unittest
from pathlib import Path

from scripts.remediation.build_remediation_maturation import build, canonical_hash, failing_step_lines, monthly_guard_budget_block, signature
from scripts.remediation.write_transition_receipt import build_receipt
from tests.remediation.test_codex_execution_quality_observability import CodexExecutionQualityObservabilityTests


class RemediationMaturationTests(unittest.TestCase):
    def make_repo(self, workflow):
        root = Path(tempfile.mkdtemp())
        path = root / 'research/architecture_health'
        path.mkdir(parents=True)
        (path / 'LATEST_AUTOMATION_HEALTH.json').write_text(json.dumps({'generated_at_utc':'2026-08-05T10:00:00Z','workflows':[workflow]}))
        return root

    def save_prior(self, root, items):
        path = root / 'research/remediation'
        path.mkdir(parents=True, exist_ok=True)
        (path / 'LATEST_REMEDIATION_QUEUE.json').write_text(json.dumps({'items': items}))

    def save_tasks(self, root, tasks):
        (root / 'LATEST_CODEX_READY_TASKS.json').write_text(json.dumps({'tasks': tasks}))

    def save_transition(self, root, sig, workflow='daily.yml', finding='REPEATED_CONSECUTIVE_FAILURES', **extra):
        path = root / 'research/remediation/transitions'
        path.mkdir(parents=True, exist_ok=True)
        data = {
            'contract':'REMEDIATION_TRANSITION_RECEIPT_v1',
            'signature':sig,
            'state':'IN_REMEDIATION',
            'branch':'agent/fix',
            'workflow':workflow,
            'finding':finding,
            'task_contract_sha256':'test-contract-hash',
        }
        data.update(extra)
        data['receipt_sha256'] = canonical_hash({k:v for k,v in data.items() if k != 'receipt_sha256'})
        (path / f'{sig}.json').write_text(json.dumps(data))
        return data

    def test_first_daily_failure_is_observed(self):
        root = self.make_repo({'workflow':'daily.yml','scheduled':True,'cron_count':5,'findings':['LATEST_RUN_FAILED'],'live':{'failure_streak':1,'success_streak':0,'latest_run':{'id':1}}})
        row = build(root)['items'][0]
        self.assertEqual(row['state'], 'OBSERVED')
        self.assertEqual(row['route'], 'OBSERVE')

    def test_repeated_failure_becomes_codex_ready_with_goal_contract(self):
        root = self.make_repo({'workflow':'daily.yml','scheduled':True,'cron_count':5,'findings':['REPEATED_CONSECUTIVE_FAILURES'],'live':{'failure_streak':3,'success_streak':0,'latest_run':{'id':2}}})
        row = build(root)['items'][0]
        self.assertEqual(row['state'], 'CODEX_READY')
        self.assertEqual(row['route'], 'CODEX_PR')
        for key in ('objective','precondition','success_evidence','clean_noop_condition','stop_condition','escalation_condition','task_contract_sha256'):
            self.assertTrue(row.get(key), key)
        self.assertTrue(row['transition_receipt_required'])
        self.assertIn(row['signature'], row['fresh_state_preflight_command'])

    def test_non_actionable_expected_block_is_not_remediation_work(self):
        root = self.make_repo({'workflow':'frozen.yml','scheduled':False,'cron_count':0,'lifecycle_state':'EXPECTED_BLOCK','findings':['EXPECTED_BLOCK'],'live':{'failure_streak':5,'latest_run':{'id':3}}})
        out = build(root)
        self.assertEqual(out['items'], [])
        self.assertEqual(out['codex_ready_tasks'], [])

    def test_critical_hash_mismatch_is_immediate(self):
        root = self.make_repo({'workflow':'weekly.yml','scheduled':True,'cron_count':1,'findings':['HASH_MISMATCH'],'live':{'failure_streak':1,'latest_run':{'id':3}}})
        self.assertEqual(build(root)['items'][0]['state'], 'CODEX_READY')

    def test_authority_change_never_goes_to_codex(self):
        root = self.make_repo({'workflow':'framework.yml','scheduled':False,'cron_count':0,'findings':['AUTHORITY_BOUNDARY_CHANGE_REQUIRED'],'live':{}})
        row = build(root)['items'][0]
        self.assertEqual(row['state'], 'NEEDS_MORE_EVIDENCE')
        self.assertEqual(row['route'], 'FRAMEWORK_OWNER_PROPOSAL_ONLY')

    def test_codex_ready_disappears_before_binding_becomes_clean_noop(self):
        root = self.make_repo({'workflow':'other.yml','scheduled':False,'cron_count':0,'findings':[],'live':{}})
        sig = signature('daily.yml','REPEATED_CONSECUTIVE_FAILURES')
        self.save_prior(root, [{'signature':sig,'workflow':'daily.yml','finding':'REPEATED_CONSECUTIVE_FAILURES','state':'CODEX_READY'}])
        row = build(root)['items'][0]
        self.assertEqual(row['state'], 'CLEARED_NO_CHANGE')
        self.assertEqual(row['terminal_reason'], 'FINDING_ABSENT_BEFORE_REMEDIATION_BINDING')

    def test_transition_receipt_binds_current_finding_to_in_remediation(self):
        finding = 'REPEATED_CONSECUTIVE_FAILURES'
        root = self.make_repo({'workflow':'daily.yml','scheduled':True,'cron_count':5,'findings':[finding],'live':{'failure_streak':3,'latest_run':{'id':2}}})
        sig = signature('daily.yml', finding)
        self.save_transition(root, sig)
        row = build(root)['items'][0]
        self.assertEqual(row['state'], 'IN_REMEDIATION')
        self.assertEqual(row['route'], 'CODEX_PR_IN_PROGRESS')
        self.assertEqual(row['transition_receipt']['signature'], sig)

    def test_bound_fix_moves_to_post_fix_then_resolved(self):
        sig = signature('daily.yml','REPEATED_CONSECUTIVE_FAILURES')
        root = self.make_repo({'workflow':'daily.yml','scheduled':True,'cron_count':5,'findings':[],'live':{'success_streak':1}})
        self.save_prior(root, [{'signature':sig,'workflow':'daily.yml','finding':'REPEATED_CONSECUTIVE_FAILURES','state':'IN_REMEDIATION','post_fix_successes':0}])
        self.save_transition(root, sig)
        row = build(root)['items'][0]
        self.assertEqual(row['state'], 'POST_FIX_OBSERVATION')
        self.assertEqual(row['post_fix_successes'], 1)

        self.save_prior(root, [row])
        row2 = build(root)['items'][0]
        self.assertEqual(row2['state'], 'POST_FIX_OBSERVATION')
        self.assertEqual(row2['post_fix_successes'], 2)

        self.save_prior(root, [row2])
        row3 = build(root)['items'][0]
        self.assertEqual(row3['state'], 'RESOLVED')
        self.assertEqual(row3['post_fix_successes'], 3)
        self.assertEqual(row3['terminal_reason'], 'POST_FIX_GATE_SATISFIED')

    def test_reappearing_signature_after_post_fix_is_reopened(self):
        finding = 'REPEATED_CONSECUTIVE_FAILURES'
        root = self.make_repo({'workflow':'daily.yml','scheduled':True,'cron_count':5,'findings':[finding],'live':{'failure_streak':2,'latest_run':{'id':4}}})
        sig = signature('daily.yml', finding)
        self.save_prior(root, [{'signature':sig,'workflow':'daily.yml','finding':finding,'state':'POST_FIX_OBSERVATION','post_fix_successes':1}])
        row = build(root)['items'][0]
        self.assertEqual(row['state'], 'REOPENED')

    def test_transition_writer_rejects_stale_task_and_unsafe_branch(self):
        finding = 'REPEATED_CONSECUTIVE_FAILURES'
        root = self.make_repo({'workflow':'daily.yml','scheduled':True,'cron_count':5,'findings':[finding],'live':{'failure_streak':3,'latest_run':{'id':2}}})
        task = build(root)['codex_ready_tasks'][0]
        self.save_tasks(root, [task])
        receipt = build_receipt(root, task['signature'], 'agent/fix-daily')
        self.assertEqual(receipt['state'], 'IN_REMEDIATION')
        self.assertEqual(receipt['task_contract_sha256'], task['task_contract_sha256'])
        with self.assertRaisesRegex(ValueError, 'UNSAFE_REMEDIATION_BRANCH'):
            build_receipt(root, task['signature'], 'main')

        health_path = root / 'research/architecture_health/LATEST_AUTOMATION_HEALTH.json'
        health_path.write_text(json.dumps({'generated_at_utc':'2026-08-05T11:00:00Z','workflows':[{'workflow':'daily.yml','findings':[]}]}))
        with self.assertRaisesRegex(ValueError, 'STALE_TASK_HEALTH_GENERATION_MISMATCH'):
            build_receipt(root, task['signature'], 'agent/fix-daily')
        task['source_health_generated_at_utc'] = '2026-08-05T11:00:00Z'
        self.save_tasks(root, [task])
        with self.assertRaisesRegex(ValueError, 'STALE_TASK_NO_CHANGE'):
            build_receipt(root, task['signature'], 'agent/fix-daily')

    def test_invalid_transition_receipt_hash_is_ignored_and_reported(self):
        finding = 'REPEATED_CONSECUTIVE_FAILURES'
        root = self.make_repo({'workflow':'daily.yml','scheduled':True,'cron_count':5,'findings':[finding],'live':{'failure_streak':3,'latest_run':{'id':2}}})
        sig = signature('daily.yml', finding)
        data = self.save_transition(root, sig)
        path = root / 'research/remediation/transitions' / f'{sig}.json'
        data['branch'] = 'agent/tampered-after-hash'
        path.write_text(json.dumps(data))
        out = build(root)
        self.assertEqual(out['items'][0]['state'], 'CODEX_READY')
        self.assertEqual(out['transition_receipt_errors'][0]['reason'], 'HASH')

    def test_reopened_requires_new_transition_receipt(self):
        finding = 'REPEATED_CONSECUTIVE_FAILURES'
        root = self.make_repo({'workflow':'daily.yml','scheduled':True,'cron_count':5,'findings':[finding],'live':{'failure_streak':2,'latest_run':{'id':4}}})
        sig = signature('daily.yml', finding)
        old_receipt = self.save_transition(root, sig, recorded_at_utc='2026-08-05T09:00:00Z')
        self.save_prior(root, [{'signature':sig,'workflow':'daily.yml','finding':finding,'state':'REOPENED','transition_receipt':old_receipt}])
        row = build(root)['items'][0]
        self.assertEqual(row['state'], 'REOPENED')

        new_receipt = self.save_transition(root, sig, recorded_at_utc='2026-08-05T12:00:00Z')
        self.assertNotEqual(new_receipt['receipt_sha256'], old_receipt['receipt_sha256'])
        row2 = build(root)['items'][0]
        self.assertEqual(row2['state'], 'IN_REMEDIATION')

    def test_all_research_transition_receipts_have_valid_self_hash(self):
        repo = Path(__file__).resolve().parents[2]
        root = repo / 'research/codex/transitions'
        checked = 0
        for path in sorted(root.glob('*.json')):
            data = json.loads(path.read_text(encoding='utf-8'))
            if data.get('contract') != 'CODEX_RESEARCH_TRANSITION_RECEIPT_v1':
                continue
            checked += 1
            declared = str(data.get('receipt_sha256') or '')
            actual = canonical_hash({k: v for k, v in data.items() if k != 'receipt_sha256'})
            self.assertEqual(declared, actual, path.relative_to(repo).as_posix())
        self.assertGreater(checked, 0)

    def test_no_automatic_code_or_merge(self):
        root = self.make_repo({'workflow':'daily.yml','scheduled':True,'cron_count':5,'findings':['LATEST_RUN_FAILED'],'live':{'failure_streak':1}})
        out = build(root)
        self.assertFalse(out['automatic_code_write'])
        self.assertFalse(out['automatic_merge'])


# Excerpt shaped like native job log 140863591052 of adaptive-evidence-gap.yml run
# 46106937888 (2026-11-28): the lane guard passes, the monthly guard prints BLOCKED
# and exits with its fail-closed marker inside the same failing step.
BUDGET_BLOCK_JOB_LOG = """\
2026-11-28T04:27:14.3105994Z ##[group]Run actions/setup-python@v5
2026-11-28T04:27:14.4224831Z ##[endgroup]
2026-11-28T04:27:14.7868741Z ##[group]Run python scripts/api_agent/check_api_lane_budget.py \\
2026-11-28T04:27:14.7870340Z python scripts/api_agent/check_monthly_cost_guard.py \\
2026-11-28T04:27:15.1612443Z shell: /usr/bin/bash -e {0}
2026-11-28T04:27:15.1614448Z ##[endgroup]
2026-11-28T04:27:16.9262072Z {"cap_usd": 1.0, "remaining_usd": 0.9227666, "reserve_usd": 0.05, "status": "PASS", "task": "EVIDENCE_GAP_AUDIT"}
2026-11-28T04:27:17.7632966Z {"effective_hard_stop_usd": 40.0, "remaining_usd": 3.956258, "reserve_usd": 4.0, "status": "BLOCKED"}
2026-11-28T04:27:17.7645716Z monthly_api_cost_guard_blocked
2026-11-28T04:27:17.7758602Z ##[error]Process completed with exit code 1.
2026-11-28T04:27:18.0998691Z Post job cleanup.
"""

# Jobs API ``steps`` for BUDGET_BLOCK_JOB_LOG: its two ``##[group]Run`` sections are the
# setup-python step and the failing budget step (shape of the real jobs API response).
BUDGET_BLOCK_JOB_STEPS = [
    {"number": 1, "name": "Set up job", "conclusion": "success"},
    {"number": 2, "name": "Run actions/setup-python@v5", "conclusion": "success"},
    {"number": 3, "name": "Enforce lane and global budgets", "conclusion": "failure"},
    {"number": 4, "name": "Post Run actions/setup-python@v5", "conclusion": "success"},
    {"number": 5, "name": "Complete job", "conclusion": "success"},
]

# A genuine code failure in a later step; the budget marker text appears only in an
# earlier, passing step (for example a guard dry-run echo).
UNRELATED_STEP_MARKER_JOB_LOG = """\
2026-11-28T04:27:14.7868741Z ##[group]Run echo guard-dry-run
2026-11-28T04:27:14.7869000Z ##[endgroup]
2026-11-28T04:27:14.7870000Z monthly_api_cost_guard_blocked
2026-11-28T04:27:15.0000000Z ##[group]Run python scripts/research/adaptive_evidence_gap.py
2026-11-28T04:27:15.1000000Z ##[endgroup]
2026-11-28T04:27:16.0000000Z Traceback (most recent call last):
2026-11-28T04:27:16.0000001Z KeyError: 'gaps'
2026-11-28T04:27:16.0100000Z ##[error]Process completed with exit code 1.
"""

GENERIC_CODE_FAILURE_JOB_LOG = """\
2026-11-28T04:27:15.0000000Z ##[group]Run python scripts/research/adaptive_evidence_gap.py
2026-11-28T04:27:16.0000001Z KeyError: 'gaps'
2026-11-28T04:27:16.0100000Z ##[error]Process completed with exit code 1.
"""



# Shape of daily-director-shadow.yml: the conflict-review budget step has
# continue-on-error, so its monthly guard block is tolerated; a later step then
# fails for a genuine code reason and decides the job conclusion (Codex P2 4731257152).
CONTINUED_BUDGET_THEN_CODE_FAILURE_JOB_LOG = """\
2026-11-29T05:10:00.0000000Z ##[group]Run python scripts/api_agent/check_monthly_cost_guard.py
2026-11-29T05:10:00.1000000Z ##[endgroup]
2026-11-29T05:10:01.0000000Z {"remaining_usd": 3.956258, "reserve_usd": 4.0, "status": "BLOCKED"}
2026-11-29T05:10:01.1000000Z monthly_api_cost_guard_blocked
2026-11-29T05:10:01.2000000Z ##[error]Process completed with exit code 1.
2026-11-29T05:10:02.0000000Z ##[group]Run python scripts/director/materialize_outputs.py
2026-11-29T05:10:02.1000000Z ##[endgroup]
2026-11-29T05:10:03.0000000Z KeyError: 'director'
2026-11-29T05:10:03.1000000Z ##[error]Process completed with exit code 1.
"""

class RemediationBudgetHoldRoutingTests(unittest.TestCase):
    WF = 'adaptive-evidence-gap.yml'
    save_prior = RemediationMaturationTests.save_prior
    RUN = 46106937888

    def make_repo(self, findings=('LATEST_RUN_FAILED', 'REPEATED_CONSECUTIVE_FAILURES'), streak=4):
        return RemediationMaturationTests.make_repo(self, {
            'workflow': self.WF, 'scheduled': True, 'cron_count': 1, 'findings': list(findings),
            'live': {'failure_streak': streak, 'success_streak': 0, 'latest_run': {'id': self.RUN}},
        })

    def provider(self, log):
        calls = []
        def load(workflow, run_id):
            calls.append((workflow, run_id))
            return [log]
        load.calls = calls
        return load

    def test_tolerated_budget_error_does_not_hide_later_code_failure(self):
        self.assertFalse(monthly_guard_budget_block([CONTINUED_BUDGET_THEN_CODE_FAILURE_JOB_LOG]))
        out = build(self.make_repo(), failure_log_provider=self.provider(CONTINUED_BUDGET_THEN_CODE_FAILURE_JOB_LOG))
        dumped = json.dumps(out)
        self.assertNotIn('API_BUDGET_HOLD', dumped)

    def test_budget_job_plus_failing_code_job_is_not_budget_hold(self):
        self.assertFalse(monthly_guard_budget_block([BUDGET_BLOCK_JOB_LOG, GENERIC_CODE_FAILURE_JOB_LOG]))

    def test_budget_hold_needs_every_error_step_to_be_the_guard(self):
        self.assertTrue(monthly_guard_budget_block([BUDGET_BLOCK_JOB_LOG, BUDGET_BLOCK_JOB_LOG]))
        # Every supplied log is a failed job; one without causal budget evidence is unknown (Codex P2 4737586529).
        self.assertFalse(monthly_guard_budget_block([BUDGET_BLOCK_JOB_LOG, 'clean job, no error\n']))
        self.assertFalse(monthly_guard_budget_block(['clean job, no error\n']))
        self.assertFalse(monthly_guard_budget_block([]))
        self.assertFalse(monthly_guard_budget_block(None))

    def test_failing_step_is_section_before_first_error(self):
        step = failing_step_lines(BUDGET_BLOCK_JOB_LOG)
        self.assertTrue(step[0].startswith('##[group]Run python scripts/api_agent/check_api_lane_budget.py'))
        self.assertIn('monthly_api_cost_guard_blocked', step)
        self.assertTrue(step[-1].startswith('##[error]'))
        self.assertEqual(failing_step_lines('no error here\n'), [])

    def test_monthly_guard_block_in_failing_step_is_api_budget_hold_not_codex(self):
        provider = self.provider(BUDGET_BLOCK_JOB_LOG)
        out = build(self.make_repo(), failure_log_provider=provider)
        self.assertEqual(provider.calls, [(self.WF, self.RUN)])
        self.assertEqual(out['codex_ready_tasks'], [])
        self.assertEqual(len(out['items']), 1)
        row = out['items'][0]
        self.assertEqual(row['finding'], 'API_BUDGET_HOLD')
        self.assertEqual(row['signature'], signature(self.WF, 'API_BUDGET_HOLD'))
        self.assertEqual(row['risk_class'], 'C_FRAMEWORK_OWNER')
        self.assertEqual(row['state'], 'NEEDS_MORE_EVIDENCE')
        self.assertEqual(row['route'], 'FRAMEWORK_OWNER_PROPOSAL_ONLY')
        self.assertEqual(row['latest_run_id'], self.RUN)
        ev = row['budget_hold_evidence']
        self.assertEqual(ev['marker'], 'monthly_api_cost_guard_blocked')
        self.assertEqual(ev['run_id'], self.RUN)
        self.assertEqual(ev['source_findings'], ['LATEST_RUN_FAILED', 'REPEATED_CONSECUTIVE_FAILURES'])
        self.assertEqual(ev['source_signatures'], [signature(self.WF, 'LATEST_RUN_FAILED'), signature(self.WF, 'REPEATED_CONSECUTIVE_FAILURES')])
        self.assertIn(row, out['needs_more_evidence'])

    def test_budget_hold_clears_prior_codex_ready_generic_signatures(self):
        root = self.make_repo()
        self.save_prior(root, [
            {'signature': signature(self.WF, f), 'workflow': self.WF, 'finding': f, 'state': 'CODEX_READY'}
            for f in ('LATEST_RUN_FAILED', 'REPEATED_CONSECUTIVE_FAILURES')])
        out = build(root, failure_log_provider=self.provider(BUDGET_BLOCK_JOB_LOG))
        states = {x['finding']: x['state'] for x in out['items']}
        self.assertEqual(states, {'API_BUDGET_HOLD': 'NEEDS_MORE_EVIDENCE', 'LATEST_RUN_FAILED': 'CLEARED_NO_CHANGE', 'REPEATED_CONSECUTIVE_FAILURES': 'CLEARED_NO_CHANGE'})
        self.assertEqual(out['codex_ready_tasks'], [])

    def test_repeated_suppresses_duplicate_latest_run_failed_for_same_run(self):
        out = build(self.make_repo())
        self.assertEqual([x['finding'] for x in out['items']], ['REPEATED_CONSECUTIVE_FAILURES'])
        self.assertEqual(len(out['codex_ready_tasks']), 1)
        self.assertEqual(out['codex_ready_tasks'][0]['latest_run_id'], self.RUN)

    def test_latest_run_failed_alone_is_kept(self):
        out = build(self.make_repo(findings=('LATEST_RUN_FAILED',), streak=1))
        self.assertEqual([x['finding'] for x in out['items']], ['LATEST_RUN_FAILED'])

    def test_genuine_code_failure_stays_codex_ready(self):
        out = build(self.make_repo(), failure_log_provider=self.provider(GENERIC_CODE_FAILURE_JOB_LOG))
        self.assertEqual([(x['finding'], x['state'], x['route']) for x in out['codex_ready_tasks']],
                         [('REPEATED_CONSECUTIVE_FAILURES', 'CODEX_READY', 'CODEX_PR')])
        self.assertNotIn('budget_hold_evidence', out['items'][0])

    def test_marker_in_unrelated_passing_step_is_not_budget_hold(self):
        self.assertFalse(monthly_guard_budget_block([UNRELATED_STEP_MARKER_JOB_LOG]))
        out = build(self.make_repo(), failure_log_provider=self.provider(UNRELATED_STEP_MARKER_JOB_LOG))
        self.assertEqual([x['finding'] for x in out['codex_ready_tasks']], ['REPEATED_CONSECUTIVE_FAILURES'])

    def test_unreadable_logs_keep_existing_routing(self):
        out = build(self.make_repo(), failure_log_provider=lambda w, r: None)
        self.assertEqual([x['finding'] for x in out['codex_ready_tasks']], ['REPEATED_CONSECUTIVE_FAILURES'])

    def test_bound_remediation_signature_is_never_renamed_or_suppressed(self):
        root = self.make_repo()
        sig = signature(self.WF, 'LATEST_RUN_FAILED')
        self.save_prior(root, [{'signature': sig, 'workflow': self.WF, 'finding': 'LATEST_RUN_FAILED', 'state': 'IN_REMEDIATION'}])
        out = build(root, failure_log_provider=self.provider(BUDGET_BLOCK_JOB_LOG))
        by = {x['finding']: x for x in out['items']}
        self.assertIn('LATEST_RUN_FAILED', by)
        self.assertNotEqual(by['LATEST_RUN_FAILED']['state'], 'POST_FIX_OBSERVATION')
        self.assertEqual(by['API_BUDGET_HOLD']['budget_hold_evidence']['source_findings'], ['REPEATED_CONSECUTIVE_FAILURES'])
        self.assertNotIn('REPEATED_CONSECUTIVE_FAILURES', by)


if __name__ == '__main__':
    unittest.main()


# Codex P2 r4736674413: a budget rejection handled inside a step, then a genuine
# failure in the same step (framework-learning-supervisor.yml bounded orchestration).
HANDLED_BUDGET_THEN_SAME_STEP_FAILURE_JOB_LOG = """\
2026-11-30T05:00:00.0000000Z ##[group]Run set +e; python scripts/api_agent/check_monthly_cost_guard.py || echo handled
2026-11-30T05:00:00.1000000Z ##[endgroup]
2026-11-30T05:00:01.0000000Z {"remaining_usd": 3.956258, "reserve_usd": 4.0, "status": "BLOCKED"}
2026-11-30T05:00:01.1000000Z monthly_api_cost_guard_blocked
2026-11-30T05:00:01.2000000Z handled
2026-11-30T05:00:02.0000000Z Traceback (most recent call last):
2026-11-30T05:00:02.1000000Z RuntimeError: finalization failed
2026-11-30T05:00:02.2000000Z ##[error]Process completed with exit code 1.
"""


class BudgetHoldCausalityAndCompletenessTests(unittest.TestCase):
    def test_handled_same_step_marker_then_genuine_failure_is_not_budget_hold(self):
        self.assertFalse(monthly_guard_budget_block([HANDLED_BUDGET_THEN_SAME_STEP_FAILURE_JOB_LOG]))

    def test_complete_causal_budget_only_log_is_budget_hold(self):
        self.assertTrue(monthly_guard_budget_block([BUDGET_BLOCK_JOB_LOG]))

    def test_marker_followed_only_by_blank_lines_is_still_causal(self):
        log = BUDGET_BLOCK_JOB_LOG.replace(
            "monthly_api_cost_guard_blocked\n",
            "monthly_api_cost_guard_blocked\n2026-11-28T04:27:17.7700000Z \n")
        self.assertTrue(monthly_guard_budget_block([log]))


class _Resp:
    def __init__(self, body: bytes):
        self._body = body
    def read(self, n: int = -1) -> bytes:
        return self._body if n is None or n < 0 else self._body[:n]
    def __enter__(self):
        return self
    def __exit__(self, *a):
        return False


class FailureLogProviderCompletenessTests(unittest.TestCase):
    def provider(self, jobs, logs, total_count=None, **kw):
        from unittest import mock
        from scripts.remediation import build_remediation_maturation as m
        payload = {"jobs": jobs}
        if total_count is not None:
            payload["total_count"] = total_count
        def urlopen(req, timeout=None):
            return _Resp(json.dumps(payload).encode())
        class _Opener:
            def open(self, req, timeout=None):
                job_id = int(req.full_url.rstrip("/").split("/")[-2])
                return _Resp(logs[job_id].encode())
        with mock.patch.object(m.urllib.request, "urlopen", urlopen), \
             mock.patch.object(m.urllib.request, "build_opener", lambda *a: _Opener()):
            load = m.github_failure_log_provider("o/r", "t", **kw)
            return load("wf.yml", 1)

    def failed(self, n):
        return [{"id": i, "conclusion": "failure", "steps": BUDGET_BLOCK_JOB_STEPS} for i in range(1, n + 1)]

    def test_more_failed_jobs_than_the_bound_is_unknown(self):
        jobs = self.failed(6)
        logs = {i: BUDGET_BLOCK_JOB_LOG for i in range(1, 6)}
        logs[6] = GENERIC_CODE_FAILURE_JOB_LOG
        out = self.provider(jobs, logs)
        self.assertIsNone(out)
        self.assertFalse(monthly_guard_budget_block(out))

    def test_truncated_log_is_unknown(self):
        log = BUDGET_BLOCK_JOB_LOG + GENERIC_CODE_FAILURE_JOB_LOG
        out = self.provider(self.failed(1), {1: log}, max_bytes=len(BUDGET_BLOCK_JOB_LOG.encode()))
        self.assertIsNone(out)

    def test_job_list_beyond_one_page_is_unknown(self):
        self.assertIsNone(self.provider(self.failed(1), {1: BUDGET_BLOCK_JOB_LOG}, total_count=150))

    def test_complete_bounded_evidence_is_returned(self):
        out = self.provider(self.failed(2), {1: BUDGET_BLOCK_JOB_LOG, 2: BUDGET_BLOCK_JOB_LOG}, total_count=2)
        self.assertEqual(out, [BUDGET_BLOCK_JOB_LOG, BUDGET_BLOCK_JOB_LOG])
        self.assertTrue(monthly_guard_budget_block(out))


class BudgetHoldPerJobEvidenceTests(unittest.TestCase):
    """Codex P2 4737586529: every failed job needs its own affirmative budget evidence."""

    def test_budget_job_plus_empty_log_is_not_budget_hold(self):
        self.assertFalse(monthly_guard_budget_block([BUDGET_BLOCK_JOB_LOG, '']))

    def test_budget_job_plus_unrecognised_failure_log_is_not_budget_hold(self):
        self.assertFalse(monthly_guard_budget_block([BUDGET_BLOCK_JOB_LOG, 'Traceback (most recent call last):\nboom\n']))

    def test_every_job_causally_budget_blocked_is_budget_hold(self):
        self.assertTrue(monthly_guard_budget_block([BUDGET_BLOCK_JOB_LOG, BUDGET_BLOCK_JOB_LOG]))

    def test_empty_list_is_not_budget_hold(self):
        self.assertFalse(monthly_guard_budget_block([]))


class FailureLogProviderProtocolErrorTests(unittest.TestCase):
    """Codex P2 4737586541: a truncated HTTP body must return unknown, not abort maturation."""

    def _provider_raising(self, exc):
        from unittest import mock
        from scripts.remediation import build_remediation_maturation as m

        class _Bad:
            def read(self, n=-1):
                raise exc
            def __enter__(self):
                return self
            def __exit__(self, *a):
                return False

        with mock.patch.object(m.urllib.request, "urlopen", lambda req, timeout=None: _Bad()), \
             mock.patch.object(m.urllib.request, "build_opener", lambda *a: None):
            return m.github_failure_log_provider("o/r", "t")("wf.yml", 1)

    def test_incomplete_read_on_jobs_list_is_unknown(self):
        import http.client
        self.assertIsNone(self._provider_raising(http.client.IncompleteRead(b"{", 10)))

    def test_other_http_protocol_error_is_unknown(self):
        import http.client
        self.assertIsNone(self._provider_raising(http.client.RemoteDisconnected("closed")))


class FailureLogTransferCompletenessTests(unittest.TestCase):
    """Codex P2 r4738970348: a body shorter than its Content-Length is unknown evidence."""

    def _run(self, *, signed: bool, advertised: int | None, delivered: str):
        from unittest import mock
        from scripts.remediation import build_remediation_maturation as m

        class _R:
            def __init__(self, body, cl):
                self._b = body.encode()
                self.headers = {} if cl is None else {"Content-Length": str(cl)}
            def read(self, n=-1):
                return self._b if n is None or n < 0 else self._b[:n]
            def __enter__(self):
                return self
            def __exit__(self, *a):
                return False

        jobs = json.dumps({"jobs": [{"id": 7, "conclusion": "failure", "steps": BUDGET_BLOCK_JOB_STEPS}], "total_count": 1}).encode()

        def urlopen(req, timeout=None):
            url = req if isinstance(req, str) else req.full_url
            if url.startswith("https://signed.example/"):
                return _R(delivered, advertised)
            r = _R("", None); r._b = jobs
            return r

        class _Opener:
            def open(self, req, timeout=None):
                if signed:
                    raise urllib.error.HTTPError(req.full_url, 302, "Found", {"Location": "https://signed.example/log"}, None)
                return _R(delivered, advertised)

        import urllib.error
        with mock.patch.object(m.urllib.request, "urlopen", urlopen), \
             mock.patch.object(m.urllib.request, "build_opener", lambda *a: _Opener()):
            return m.github_failure_log_provider("o/r", "t")("wf.yml", 1)

    def test_short_direct_body_is_unknown(self):
        full = BUDGET_BLOCK_JOB_LOG + GENERIC_CODE_FAILURE_JOB_LOG
        self.assertIsNone(self._run(signed=False, advertised=len(full.encode()), delivered=BUDGET_BLOCK_JOB_LOG))

    def test_short_signed_body_is_unknown(self):
        full = BUDGET_BLOCK_JOB_LOG + GENERIC_CODE_FAILURE_JOB_LOG
        self.assertIsNone(self._run(signed=True, advertised=len(full.encode()), delivered=BUDGET_BLOCK_JOB_LOG))

    def test_complete_body_with_matching_length_is_returned(self):
        out = self._run(signed=True, advertised=len(BUDGET_BLOCK_JOB_LOG.encode()), delivered=BUDGET_BLOCK_JOB_LOG)
        self.assertEqual(out, [BUDGET_BLOCK_JOB_LOG])

    def test_malformed_content_length_is_unknown(self):
        self.assertIsNone(self._run(signed=False, advertised="abc", delivered=BUDGET_BLOCK_JOB_LOG))


class FailureLogProviderUnsuccessfulSiblingJobTests(unittest.TestCase):
    """Codex P2 4739179258: a non-budget unsuccessful job (timed_out etc.) is unknown evidence.

    Only ``conclusion == "failure"`` jobs have their logs read, so a sibling job that
    timed out, was cancelled or never started cannot be attributed to the guard; it
    must keep the run on generic routing, not vanish from the evidence.
    """

    def _provider(self, jobs, logs):
        from unittest import mock
        from scripts.remediation import build_remediation_maturation as m
        payload = json.dumps({"jobs": jobs, "total_count": len(jobs)}).encode()

        class _Opener:
            def open(self, req, timeout=None):
                return _Resp(logs[int(req.full_url.rstrip("/").split("/")[-2])].encode())

        patches = (mock.patch.object(m.urllib.request, "urlopen", lambda req, timeout=None: _Resp(payload)),
                   mock.patch.object(m.urllib.request, "build_opener", lambda *a: _Opener()))
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        return m.github_failure_log_provider("o/r", "t")

    def test_budget_job_plus_timed_out_job_is_unknown(self):
        jobs = [{"id": 1, "conclusion": "failure", "steps": BUDGET_BLOCK_JOB_STEPS}, {"id": 2, "conclusion": "timed_out"}]
        out = self._provider(jobs, {1: BUDGET_BLOCK_JOB_LOG, 2: GENERIC_CODE_FAILURE_JOB_LOG})("wf.yml", 1)
        self.assertIsNone(out)
        self.assertFalse(monthly_guard_budget_block(out))

    def test_every_non_benign_non_failure_sibling_conclusion_is_unknown(self):
        for conclusion in ("timed_out", "cancelled", "startup_failure", "action_required", "stale", None, "mystery"):
            with self.subTest(conclusion=conclusion):
                jobs = [{"id": 1, "conclusion": "failure", "steps": BUDGET_BLOCK_JOB_STEPS}, {"id": 2, "conclusion": conclusion}]
                self.assertIsNone(self._provider(jobs, {1: BUDGET_BLOCK_JOB_LOG})("wf.yml", 1))

    def test_non_dict_job_entry_is_unknown(self):
        jobs = [{"id": 1, "conclusion": "failure", "steps": BUDGET_BLOCK_JOB_STEPS}, "garbage"]
        self.assertIsNone(self._provider(jobs, {1: BUDGET_BLOCK_JOB_LOG})("wf.yml", 1))

    def test_benign_siblings_keep_budget_evidence(self):
        for conclusion in ("success", "skipped", "neutral"):
            with self.subTest(conclusion=conclusion):
                jobs = [{"id": 1, "conclusion": "failure", "steps": BUDGET_BLOCK_JOB_STEPS}, {"id": 2, "conclusion": conclusion}]
                out = self._provider(jobs, {1: BUDGET_BLOCK_JOB_LOG})("wf.yml", 1)
                self.assertEqual(out, [BUDGET_BLOCK_JOB_LOG])
                self.assertTrue(monthly_guard_budget_block(out))

    def test_timed_out_sibling_keeps_generic_codex_routing_end_to_end(self):
        jobs = [{"id": 1, "conclusion": "failure", "steps": BUDGET_BLOCK_JOB_STEPS}, {"id": 2, "conclusion": "timed_out"}]
        provider = self._provider(jobs, {1: BUDGET_BLOCK_JOB_LOG, 2: GENERIC_CODE_FAILURE_JOB_LOG})
        out = build(RemediationBudgetHoldRoutingTests.make_repo(RemediationBudgetHoldRoutingTests()),
                    failure_log_provider=provider)
        self.assertNotIn('API_BUDGET_HOLD', json.dumps(out))
        self.assertEqual([(x['finding'], x['state'], x['route']) for x in out['codex_ready_tasks']],
                         [('REPEATED_CONSECUTIVE_FAILURES', 'CODEX_READY', 'CODEX_PR')])


# Codex P2 4731257152 / 4736323135: a continue-on-error step prints ``##[error]`` but the
# jobs API reports it ``conclusion: "success"`` (verified on daily-director-shadow.yml run
# 46173542864, step 11). Only API steps with ``conclusion == "failure"`` decide the job
# conclusion, so every log error section must be bound to one of them.
TOLERATED_BUDGET_ONLY_SECTION_JOB_LOG = """\
2026-11-29T05:10:00.0000000Z ##[group]Run python scripts/api_agent/check_monthly_cost_guard.py
2026-11-29T05:10:00.1000000Z ##[endgroup]
2026-11-29T05:10:01.0000000Z {"remaining_usd": 3.956258, "reserve_usd": 4.0, "status": "BLOCKED"}
2026-11-29T05:10:01.1000000Z monthly_api_cost_guard_blocked
2026-11-29T05:10:01.2000000Z ##[error]Process completed with exit code 1.
2026-11-29T05:10:02.0000000Z ##[group]Run python scripts/director/materialize_outputs.py
2026-11-29T05:10:02.1000000Z ##[endgroup]
"""


class FailureLogProviderConclusionBindingTests(unittest.TestCase):
    TOLERATED = {"number": 11, "name": "Enforce conflict-review lane and global budgets", "conclusion": "success"}
    CODE_FAILED = {"number": 14, "name": "Materialize immutable Director outputs", "conclusion": "failure"}
    GUARD_FAILED = {"number": 7, "name": "Enforce Director lane and global budgets", "conclusion": "failure"}

    def _load(self, steps, log):
        from unittest import mock
        from scripts.remediation import build_remediation_maturation as m
        job = {"id": 1, "conclusion": "failure"}
        if steps is not None:
            job["steps"] = steps
        payload = json.dumps({"jobs": [job], "total_count": 1}).encode()

        class _Opener:
            def open(self, req, timeout=None):
                return _Resp(log.encode())

        patches = (mock.patch.object(m.urllib.request, "urlopen", lambda req, timeout=None: _Resp(payload)),
                   mock.patch.object(m.urllib.request, "build_opener", lambda *a: _Opener()))
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        return m.github_failure_log_provider("o/r", "t")

    def test_tolerated_guard_error_cannot_explain_a_different_failed_step(self):
        out = self._load([self.TOLERATED, self.CODE_FAILED], TOLERATED_BUDGET_ONLY_SECTION_JOB_LOG)("wf.yml", 1)
        self.assertIsNone(out)
        self.assertFalse(monthly_guard_budget_block(out))

    def test_tolerated_guard_error_plus_failed_guard_step_is_unknown(self):
        log = TOLERATED_BUDGET_ONLY_SECTION_JOB_LOG + BUDGET_BLOCK_JOB_LOG
        self.assertIsNone(self._load([self.TOLERATED, self.GUARD_FAILED], log)("wf.yml", 1))

    def test_missing_or_malformed_steps_are_unknown(self):
        for steps in (None, "garbage", [], ["garbage"], [{"conclusion": "cancelled"}, self.GUARD_FAILED]):
            with self.subTest(steps=steps):
                self.assertIsNone(self._load(steps, BUDGET_BLOCK_JOB_LOG)("wf.yml", 1))

    def test_one_failed_guard_step_with_one_guard_section_is_budget_evidence(self):
        out = self._load(BUDGET_BLOCK_JOB_STEPS + [{"number": 6, "name": "Later", "conclusion": "skipped"}], BUDGET_BLOCK_JOB_LOG)("wf.yml", 1)
        self.assertEqual(out, [BUDGET_BLOCK_JOB_LOG])
        self.assertTrue(monthly_guard_budget_block(out))

    def test_tolerated_guard_then_unlogged_failure_keeps_codex_routing_end_to_end(self):
        provider = self._load([self.TOLERATED, self.CODE_FAILED], TOLERATED_BUDGET_ONLY_SECTION_JOB_LOG)
        out = build(RemediationBudgetHoldRoutingTests.make_repo(RemediationBudgetHoldRoutingTests()),
                    failure_log_provider=provider)
        self.assertNotIn('API_BUDGET_HOLD', json.dumps(out))
        self.assertEqual([(x['finding'], x['state'], x['route']) for x in out['codex_ready_tasks']],
                         [('REPEATED_CONSECUTIVE_FAILURES', 'CODEX_READY', 'CODEX_PR')])

    def test_executed_step_without_a_log_section_is_unbound(self):
        # Error position coincides, but the API shows an executed step the log never opened.
        steps = BUDGET_BLOCK_JOB_STEPS[:3] + [{"number": 9, "name": "Unlogged", "conclusion": "success"}]
        self.assertIsNone(self._load(steps, BUDGET_BLOCK_JOB_LOG)("wf.yml", 1))

    def test_job_without_failed_step_is_unbound(self):
        from scripts.remediation.build_remediation_maturation import error_sections_bound_to_failed_steps
        log = "2026-11-29T05:10:00.0000000Z ##[group]Run true\n"
        self.assertFalse(error_sections_bound_to_failed_steps(log, [{"name": "Run true", "conclusion": "success"}]))
        self.assertTrue(error_sections_bound_to_failed_steps(BUDGET_BLOCK_JOB_LOG, BUDGET_BLOCK_JOB_STEPS))


class BudgetHoldReviewFollowUpTests(unittest.TestCase):
    """Detached review of 4ed85102: F2 reason label, F3 max_jobs bound, F4 token off the signed URL."""

    def test_rerouted_codex_ready_rows_carry_reroute_reason(self):
        t = RemediationBudgetHoldRoutingTests()
        root = t.make_repo()
        t.save_prior(root, [
            {'signature': signature(t.WF, f), 'workflow': t.WF, 'finding': f, 'state': 'CODEX_READY'}
            for f in ('LATEST_RUN_FAILED', 'REPEATED_CONSECUTIVE_FAILURES')])
        out = build(root, failure_log_provider=t.provider(BUDGET_BLOCK_JOB_LOG))
        reasons = {x['finding']: x.get('terminal_reason') for x in out['items'] if x['state'] == 'CLEARED_NO_CHANGE'}
        self.assertEqual(reasons, {'LATEST_RUN_FAILED': 'REROUTED_TO_API_BUDGET_HOLD',
                                   'REPEATED_CONSECUTIVE_FAILURES': 'REROUTED_TO_API_BUDGET_HOLD'})

    def test_truly_absent_codex_ready_row_keeps_absent_reason(self):
        t = RemediationBudgetHoldRoutingTests()
        root = t.make_repo(findings=('LATEST_RUN_FAILED',), streak=1)
        t.save_prior(root, [{'signature': signature(t.WF, 'STALE_FINDING'), 'workflow': t.WF,
                             'finding': 'STALE_FINDING', 'state': 'CODEX_READY'}])
        out = build(root, failure_log_provider=t.provider(BUDGET_BLOCK_JOB_LOG))
        stale = [x for x in out['items'] if x['finding'] == 'STALE_FINDING']
        self.assertEqual(stale[0]['terminal_reason'], 'FINDING_ABSENT_BEFORE_REMEDIATION_BINDING')

    def test_more_all_budget_failed_jobs_than_the_bound_is_unknown(self):
        # Every job is a causal budget block, so only the max_jobs bound can reject it (F3).
        p = FailureLogProviderCompletenessTests()
        jobs = p.failed(6)
        out = p.provider(jobs, {i: BUDGET_BLOCK_JOB_LOG for i in range(1, 7)})
        self.assertIsNone(out)
        self.assertEqual(p.provider(p.failed(5), {i: BUDGET_BLOCK_JOB_LOG for i in range(1, 6)}),
                         [BUDGET_BLOCK_JOB_LOG] * 5)

    def test_signed_log_url_never_receives_the_api_token(self):
        from unittest import mock
        import urllib.error
        from scripts.remediation import build_remediation_maturation as m
        seen = []
        jobs = json.dumps({"jobs": [{"id": 7, "conclusion": "failure", "steps": BUDGET_BLOCK_JOB_STEPS}],
                           "total_count": 1}).encode()

        def urlopen(req, timeout=None):
            if isinstance(req, str) or req.full_url.startswith("https://signed.example/"):
                seen.append(req)
                return _Resp(BUDGET_BLOCK_JOB_LOG.encode())
            return _Resp(jobs)

        class _Opener:
            def open(self, req, timeout=None):
                assert req.get_header("Authorization") == "Bearer secret-token"
                raise urllib.error.HTTPError(req.full_url, 302, "Found", {"Location": "https://signed.example/log"}, None)

        with mock.patch.object(m.urllib.request, "urlopen", urlopen), \
             mock.patch.object(m.urllib.request, "build_opener", lambda *a: _Opener()):
            out = m.github_failure_log_provider("o/r", "secret-token")("wf.yml", 1)
        self.assertEqual(out, [BUDGET_BLOCK_JOB_LOG])
        self.assertEqual(len(seen), 1)
        signed = seen[0]
        headers = {} if isinstance(signed, str) else {k.lower(): v for k, v in signed.header_items()}
        self.assertNotIn("authorization", headers)
        self.assertNotIn("secret-token", json.dumps(headers))

import datetime as dt
import unittest
from scripts.orchestration import framework_metronome_v1 as m

UTC = dt.timezone.utc

class TestShadowReform(unittest.TestCase):
    def setUp(self):
        self.now = dt.datetime(2026, 12, 3, 7, 30, tzinfo=UTC)
        self.runs = {k: [] for k in m.W49_SHADOW_DISPATCH_ALLOWLIST}
        self.breadth = self.now - dt.timedelta(hours=4)

    def plan(self, **kw):
        return m.w49_shadow_owner_plan(self.now, kw.get('runs', self.runs), kw.get('breadth',self.breadth))

    def test_existing_targets_never_dispatch_from_shadow(self):
        p = self.plan()
        self.assertEqual(len(p['targets']),6)
        self.assertIn('rich-breadth-checkpoint.yml', {x['workflow'] for x in p['would_dispatch']})
        self.assertEqual(p['dispatch'], [])
        self.assertEqual(m.DISPATCH_ALLOWLIST & m.W49_SHADOW_DISPATCH_ALLOWLIST, set())

    def test_active_target_defers_and_completed_already_attempted(self):
        for status, expected in [('in_progress','TARGET_ACTIVE'),('queued','TARGET_ACTIVE'),('completed','ALREADY_ATTEMPTED_SLOT')]:
            self.runs['daily-compass.yml'] = [{'id':1,'created_at':'2026-12-03T07:25:00Z','status':status,'event':'schedule','head_branch':'main'}]
            row=self.plan()['targets']['COMPASS_MORNING']
            self.assertEqual(row['status'],expected)

    def test_invalid_missing_future_or_naive_evidence_fail_closed(self):
        del self.runs['compass-outcomes.yml']
        self.runs['pullback-learning-ledger.yml']=[{'id':1,'created_at':'bad','status':'completed'}]
        self.assertEqual(self.plan()['targets']['OUTCOMES']['status'],'RUN_CENSUS_UNKNOWN')
        self.assertEqual(self.plan()['targets']['PULLBACK_LEARNING']['status'],'RUN_CENSUS_UNKNOWN')
        for d in (None,self.now.replace(tzinfo=None),self.now+dt.timedelta(seconds=1)):
            self.assertEqual(self.plan(breadth=d)['targets']['RICH_BREADTH']['status'],'BREADTH_CLOCK_UNKNOWN')

    def test_breadth_boundary(self):
        self.assertEqual(self.plan(breadth=self.breadth+dt.timedelta(seconds=1))['targets']['RICH_BREADTH']['status'],'BREADTH_FRESH')
        self.assertEqual(self.plan()['targets']['RICH_BREADTH']['status'],'WOULD_DISPATCH')

    def test_shadow_paid_never_enters_shadow_would_dispatch(self):
        p=self.plan()
        self.assertEqual(p['targets']['SHADOW_V2']['status'],'PAID_EXECUTION_HOLD')
        self.assertNotIn('shadow-compass-v2.yml',[x['workflow'] for x in p['would_dispatch']])

    def test_local_slot_changes_with_dst(self):
        self.now=dt.datetime(2026,6,3,6,30,tzinfo=UTC)
        self.assertEqual(self.plan()['targets']['COMPASS_MORNING']['slot_utc'],'2026-06-03T06:17:00Z')
        self.now=dt.datetime(2026,12,3,7,30,tzinfo=UTC)
        self.assertEqual(self.plan()['targets']['COMPASS_MORNING']['slot_utc'],'2026-12-03T07:17:00Z')

    def test_delayed_or_pr_runs_never_claim_future_slot(self):
        self.runs['daily-compass.yml']=[{'id':1,'created_at':'2026-12-03T07:25:00Z','status':'queued','event':'pull_request','head_branch':'main'}]
        self.assertEqual(self.plan()['targets']['COMPASS_MORNING']['status'],'WOULD_DISPATCH')
        self.runs['daily-compass.yml']=[{'id':2,'created_at':'2026-12-03T19:25:00Z','status':'completed','event':'schedule','head_branch':'main'}]
        self.assertEqual(self.plan()['targets']['COMPASS_MORNING']['status'],'RUN_CENSUS_UNKNOWN')

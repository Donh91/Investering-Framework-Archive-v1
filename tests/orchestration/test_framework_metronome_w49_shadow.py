import datetime as dt
import pathlib
import subprocess
import sys
import unittest
from unittest import mock
from scripts.orchestration import framework_metronome_v1 as m

UTC = dt.timezone.utc
ROOT = pathlib.Path(__file__).resolve().parents[2]

class TestShadowReform(unittest.TestCase):
    def setUp(self):
        self.now = dt.datetime(2026, 12, 3, 7, 30, tzinfo=UTC)
        self.runs = {k: [] for k in m.W49_SHADOW_DISPATCH_ALLOWLIST}
        self.breadth = self.now - dt.timedelta(hours=4)

    def plan(self, **kw):
        return m.w49_shadow_owner_plan(self.now, kw.get('runs', self.runs), kw.get('breadth',self.breadth))

    def test_existing_targets_never_dispatch_from_shadow(self):
        def no_network(*a, **k):
            raise AssertionError('NETWORK_CALLED')
        with mock.patch.object(m.urllib.request, 'urlopen', no_network):
            p = self.plan()
            self.assertEqual(len(p['targets']),6)
            self.assertIn('rich-breadth-checkpoint.yml', {x['workflow'] for x in p['would_dispatch']})
            for item in p['would_dispatch']:
                self.assertIn(item['workflow'], m.W49_SHADOW_DISPATCH_ALLOWLIST)
                self.assertNotIn(item['workflow'], m.W49_SHADOW_HELD_WORKFLOWS)
                self.assertLessEqual(m.utc(item['slot_utc']), self.now)
            self.assertEqual(m.DISPATCH_ALLOWLIST & m.W49_SHADOW_DISPATCH_ALLOWLIST, set())
            # The live client refuses a dispatch of every catalogue workflow before any network call.
            gh = m.Github('dummy')
            for _, workflow, _, _, _ in m.W49_SHADOW_TARGETS:
                with self.assertRaisesRegex(ValueError, 'ROUTE_NOT_ALLOWED'):
                    gh._req('POST', f'/repos/{m.REPO}/actions/workflows/{workflow}/dispatches', {'ref': 'main'})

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


def oracle_slots(first_day, last_day, hours, minute):
    """Independent reference: every UTC minute whose Copenhagen wall time is a slot."""
    out = []
    t = dt.datetime(first_day.year, first_day.month, first_day.day, tzinfo=UTC) - dt.timedelta(days=1)
    end = dt.datetime(last_day.year, last_day.month, last_day.day, tzinfo=UTC) + dt.timedelta(days=2)
    while t < end:
        local = t.astimezone(m.CPH)
        if local.hour in hours and local.minute == minute:
            out.append(t)
        t += dt.timedelta(minutes=1)
    return out


class TestShadowDstTransitions(unittest.TestCase):
    """Real Europe/Copenhagen transition days; every comparison is in UTC."""

    def setUp(self):
        self.runs = {k: [] for k in m.W49_SHADOW_DISPATCH_ALLOWLIST}

    def plan(self, now, runs=None):
        return m.w49_shadow_owner_plan(now, self.runs if runs is None else runs, now - dt.timedelta(hours=5))

    def sweep(self, day, start, end):
        for key, _, hours, minute, _ in m.W49_SHADOW_TARGETS:
            ref = oracle_slots(day, day, hours, minute)
            now = start
            while now <= end:
                row = self.plan(now)['targets'][key]
                expected = max(t for t in ref if t <= now)
                with self.subTest(key=key, now=now.isoformat()):
                    self.assertEqual(row['slot_utc'], m.iso(expected))
                    self.assertLessEqual(m.utc(row['slot_utc']), now)
                now += dt.timedelta(minutes=1)

    def test_spring_forward_matches_reference_and_never_claims_future(self):
        for day in (dt.date(2026, 3, 29), dt.date(2027, 3, 28)):
            start = dt.datetime(day.year, day.month, day.day, 0, 0, tzinfo=UTC) - dt.timedelta(minutes=30)
            self.sweep(day, start, start + dt.timedelta(hours=3))

    def test_fall_back_matches_reference(self):
        day = dt.date(2026, 10, 25)
        start = dt.datetime(2026, 10, 24, 23, 30, tzinfo=UTC)
        self.sweep(day, start, start + dt.timedelta(hours=4))

    def test_f1_exact_reproduction_windows_never_dispatch_future_slot(self):
        # Review F1 windows (2026-03-29) and the next real transition day (2027-03-28).
        windows = {'RICH_BREADTH': 17, 'OUTCOMES': 26, 'PULLBACK_LEARNING': 54}
        for day in (dt.date(2026, 3, 29), dt.date(2027, 3, 28)):
            for key, last_minute in windows.items():
                for minute in range(0, last_minute + 1):
                    now = dt.datetime(day.year, day.month, day.day, 1, minute, tzinfo=UTC)
                    p = self.plan(now)
                    row = p['targets'][key]
                    with self.subTest(day=day.isoformat(), key=key, now=now.isoformat()):
                        self.assertLessEqual(m.utc(row['slot_utc']), now)
                        for item in p['would_dispatch']:
                            self.assertLessEqual(m.utc(item['slot_utc']), now)
        now = dt.datetime(2027, 3, 28, 1, 10, tzinfo=UTC)  # 03:10 CEST; 02:xx local did not exist
        t = self.plan(now)['targets']
        self.assertEqual(t['RICH_BREADTH']['slot_utc'], '2027-03-27T21:18:00Z')  # 22:18 CET the day before
        self.assertEqual(t['OUTCOMES']['slot_utc'], '2027-03-28T00:27:00Z')
        self.assertEqual(t['PULLBACK_LEARNING']['slot_utc'], '2027-03-28T00:55:00Z')

    def test_spring_forward_no_double_dispatch_for_one_slot(self):
        # Review failure scenario: OUTCOMES ran at 00:28Z (01:28 CET).
        runs = dict(self.runs)
        runs['compass-outcomes.yml'] = [{'id': 1, 'created_at': '2027-03-28T00:28:00Z', 'status': 'completed',
                                         'event': 'workflow_dispatch', 'head_branch': 'main'}]
        for minute in range(0, 27):
            now = dt.datetime(2027, 3, 28, 1, minute, tzinfo=UTC)
            self.assertEqual(self.plan(now, runs)['targets']['OUTCOMES']['status'], 'ALREADY_ATTEMPTED_SLOT')
        row = self.plan(dt.datetime(2027, 3, 28, 1, 30, tzinfo=UTC), runs)['targets']['OUTCOMES']
        self.assertEqual((row['slot_utc'], row['status']), ('2027-03-28T01:27:00Z', 'WOULD_DISPATCH'))

    def test_fall_back_f2_latest_repeated_hour_slot(self):
        now = dt.datetime(2026, 10, 25, 2, 10, tzinfo=UTC)  # 03:10 CET, after the repeated 02:xx hour
        t = self.plan(now)['targets']
        self.assertEqual(t['OUTCOMES']['slot_utc'], '2026-10-25T01:27:00Z')  # second 02:27 (fold=1), not 00:27Z
        self.assertEqual(t['RICH_BREADTH']['slot_utc'], '2026-10-25T01:18:00Z')
        self.assertEqual(t['PULLBACK_LEARNING']['slot_utc'], '2026-10-25T01:55:00Z')
        runs = dict(self.runs)
        runs['compass-outcomes.yml'] = [{'id': 1, 'created_at': '2026-10-25T00:30:00Z', 'status': 'completed',
                                         'event': 'schedule', 'head_branch': 'main'}]
        # The first 02:27 (00:27Z) was served; the second 02:27 (01:27Z) is a new slot.
        self.assertEqual(self.plan(now, runs)['targets']['OUTCOMES']['status'], 'WOULD_DISPATCH')
        self.assertEqual(self.plan(dt.datetime(2026, 10, 25, 1, 20, tzinfo=UTC), runs)['targets']['OUTCOMES']['status'],
                         'ALREADY_ATTEMPTED_SLOT')

    def test_just_after_local_midnight_uses_previous_day(self):
        now = dt.datetime(2026, 12, 3, 23, 5, tzinfo=UTC)  # 00:05 CET on 4 December
        p = self.plan(now)
        t = p['targets']
        self.assertEqual((t['OUTCOMES']['slot_utc'], t['OUTCOMES']['status']), ('2026-12-03T22:27:00Z', 'WOULD_DISPATCH'))
        self.assertEqual(t['RICH_BREADTH']['slot_utc'], '2026-12-03T21:18:00Z')
        # Compass runs name their local day: an earlier day's slot is reported, never claimed.
        self.assertEqual((t['COMPASS_EVENING']['slot_utc'], t['COMPASS_EVENING']['status']),
                         ('2026-12-03T19:17:00Z', 'OUTSIDE_EXISTING_SLOT'))
        self.assertEqual(t['COMPASS_MORNING']['status'], 'OUTSIDE_EXISTING_SLOT')
        self.assertNotIn('daily-compass.yml', {x['workflow'] for x in p['would_dispatch']})


class TestShadowHoldsAndFailClosed(unittest.TestCase):
    def setUp(self):
        self.now = dt.datetime(2026, 12, 3, 9, 30, tzinfo=UTC)  # 10:30 CET
        self.breadth = self.now - dt.timedelta(hours=5)

    def test_shadow_v2_held_by_workflow_file_not_label(self):
        self.assertNotIn('shadow-compass-v2.yml', m.W49_SHADOW_DISPATCH_ALLOWLIST)
        self.assertIn('shadow-compass-v2.yml', m.W49_SHADOW_HELD_WORKFLOWS)
        rows = (('RENAMED_PAID', 'shadow-compass-v2.yml', tuple(range(24)), 0, {}),)
        census = {'shadow-compass-v2.yml': []}
        with mock.patch.object(m, 'W49_SHADOW_TARGETS', rows):
            p = m.w49_shadow_owner_plan(self.now, census, self.breadth)
            self.assertEqual(p['targets']['RENAMED_PAID']['status'], 'PAID_EXECUTION_HOLD')
            self.assertEqual(p['would_dispatch'], [])
            # Even with the hold list emptied, the explicit final gate refuses a non-allowlisted workflow.
            with mock.patch.object(m, 'W49_SHADOW_HELD_WORKFLOWS', frozenset()):
                p = m.w49_shadow_owner_plan(self.now, census, self.breadth)
                self.assertEqual(p['targets']['RENAMED_PAID']['status'], 'SHADOW_GATE_REFUSED')
                self.assertEqual(p['would_dispatch'], [])

    def test_final_gate_refuses_unlisted_or_live_workflows(self):
        rows = (('UNLISTED', 'unknown.yml', tuple(range(24)), 0, {}),
                ('LIVE', 'hourly-sequence-capture.yml', tuple(range(24)), 0, {}))
        census = {'unknown.yml': [], 'hourly-sequence-capture.yml': []}
        allow = m.W49_SHADOW_DISPATCH_ALLOWLIST | {'hourly-sequence-capture.yml'}
        with mock.patch.object(m, 'W49_SHADOW_TARGETS', rows), \
                mock.patch.object(m, 'W49_SHADOW_DISPATCH_ALLOWLIST', allow):
            p = m.w49_shadow_owner_plan(self.now, census, self.breadth)
        self.assertEqual(p['targets']['UNLISTED']['status'], 'SHADOW_GATE_REFUSED')
        self.assertEqual(p['targets']['LIVE']['status'], 'SHADOW_GATE_REFUSED')  # in the live POST allowlist
        self.assertEqual(p['would_dispatch'], [])

    def test_final_gate_survives_python_O(self):
        code = ("import datetime as dt, sys; from unittest import mock;"
                "from scripts.orchestration import framework_metronome_v1 as m;"
                "assert False, 'asserts must be stripped for this test to mean anything';")
        out = subprocess.run([sys.executable, '-O', '-c', code + (
            "now=dt.datetime(2026,12,3,9,30,tzinfo=dt.timezone.utc);"
            "rows=(('U','unknown.yml',tuple(range(24)),0,{}),);"
            "mock.patch.object(m,'W49_SHADOW_TARGETS',rows).start();"
            "p=m.w49_shadow_owner_plan(now,{'unknown.yml':[]},now);"
            "print(p['targets']['U']['status'], len(p['would_dispatch']))")],
            cwd=ROOT, capture_output=True, text=True, timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(out.stdout.split(), ['SHADOW_GATE_REFUSED', '0'])

    def test_malformed_census_or_breadth_reads_unknown(self):
        for census in (None, [], 'runs', 5, ('a',)):
            with self.subTest(census=census):
                p = m.w49_shadow_owner_plan(self.now, census, self.breadth)
                self.assertEqual(p['would_dispatch'], [])
                for key, row in p['targets'].items():
                    expected = 'PAID_EXECUTION_HOLD' if key == 'SHADOW_V2' else 'RUN_CENSUS_UNKNOWN'
                    self.assertEqual(row['status'], expected)
        census = {k: [] for k in m.W49_SHADOW_DISPATCH_ALLOWLIST}
        for breadth in ('2026-12-03T03:30:00Z', 123, dt.date(2026, 12, 3), object()):
            with self.subTest(breadth=breadth):
                p = m.w49_shadow_owner_plan(self.now, census, breadth)
                self.assertEqual(p['targets']['RICH_BREADTH']['status'], 'BREADTH_CLOCK_UNKNOWN')
        for now in (self.now.replace(tzinfo=None), '2026-12-03T09:30:00Z', None):
            with self.subTest(now=now), self.assertRaisesRegex(ValueError, 'NOW_MUST_BE_AWARE'):
                m.w49_shadow_owner_plan(now, census, self.breadth)

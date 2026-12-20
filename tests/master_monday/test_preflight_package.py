from __future__ import annotations
import json, subprocess, tempfile, unittest
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]

class PreflightTests(unittest.TestCase):
    def test_partial_package_reconciles_all_60_actions(self):
        with tempfile.TemporaryDirectory() as d:
            r=Path(d)
            (r/'research/master_monday_preflight').mkdir(parents=True)
            reg=json.loads((ROOT/'research/master_monday_preflight/MASTER_MONDAY_ACTION_REGISTRY_v1.json').read_text())
            pred=json.loads((ROOT/'research/master_monday_preflight/CANONICAL_PREDECESSOR_REGISTRY_v1.json').read_text())
            (r/'reg.json').write_text(json.dumps(reg)); (r/'pred.json').write_text(json.dumps(pred))
            out=r/'out.json'
            p=subprocess.run(['python',str(ROOT/'scripts/master_monday/build_preflight_package.py'),'--repo-root',str(r),'--registry',str(r/'reg.json'),'--predecessor-registry',str(r/'pred.json'),'--output',str(out)],text=True,capture_output=True)
            self.assertEqual(p.returncode,0,p.stderr)
            v=json.loads(out.read_text())
            self.assertEqual(v['root_contract'],'MASTER_MONDAY_GAP_FILL_PACKAGE_v1')
            self.assertEqual(v['meta']['planned_core_actions'],60)
            self.assertEqual(v['meta']['attempted_core_actions'],60)
            self.assertTrue(v['meta']['counts_reconciled'])
            self.assertEqual(len(v['source_ledgers']),60)
            self.assertEqual(v['packet']['status'],'PARTIAL_WITH_EXPLICIT_GAPS')
            self.assertFalse(v['authority']['portfolio_action'])

    def test_bounded_observation_never_becomes_predecessor(self):
        pred=json.loads((ROOT/'research/master_monday_preflight/CANONICAL_PREDECESSOR_REGISTRY_v1.json').read_text())
        self.assertEqual(pred['predecessor_scope'],'CANONICAL_ACCEPTED_MARKET_PREDECESSOR')
        self.assertFalse(pred['bounded_observations_are_predecessors'])


class MacroPreflightV3Tests(unittest.TestCase):
    def _run_master_monday(self, market_metrics):
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            captures = repo / '03_DAILY_CAPTURE_LOGS/captures/2026/09/03'
            captures.mkdir(parents=True)
            capture = {
                'contract': 'DAILY_LIVE_ANCHOR_INDEX_v3',
                'captured_at_utc': '2026-09-03T12:50:06Z',
                'market_metrics': market_metrics,
            }
            (captures / 'capture.json').write_text(json.dumps(capture))
            out = repo / 'preflight.json'
            configs = ROOT / 'research/master_monday_preflight'
            p = subprocess.run([
                'python', str(ROOT / 'scripts/master_monday/build_preflight_package_v3.py'),
                '--repo-root', str(repo),
                '--registry', str(configs / 'MASTER_MONDAY_ACTION_REGISTRY_v2.json'),
                '--predecessor-registry', str(configs / 'CANONICAL_PREDECESSOR_REGISTRY_v1.json'),
                '--output', str(out),
            ], capture_output=True, text=True)
            self.assertEqual(p.returncode, 0, p.stderr)
            return json.loads(out.read_text())

    def test_master_monday_preserves_per_series_macro_quality(self):
        # Same pattern as W49. The collector can succeed with one stale series.
        fresh = {
            'date': '2026-08-27', 'value': 0.0, 'status': 'PASS',
            'source_timestamp': '2026-08-27T00:00:00Z', 'retrieval_timestamp': '2026-09-03T00:00:00Z',
            'freshness_seconds': 604800, 'stale_after_seconds': 604800,
        }
        stale = {
            'date': '2026-08-24', 'value': 123.9881, 'status': 'STALE',
            'source_timestamp': '2026-08-24T00:00:00Z', 'retrieval_timestamp': '2026-09-03T00:31:43.821372Z',
            'freshness_seconds': 865903, 'stale_after_seconds': 864000,
        }
        macro = {'DGS2': fresh, 'DGS10': dict(fresh, value=4.2), 'DTWEXBGS': stale}
        package = self._run_master_monday({'macro': macro})
        self.assertEqual(package['macro'], macro)
        rows = {r['action_id']: r for r in package['source_ledgers']}
        self.assertEqual(len(rows), 60)
        self.assertEqual([rows[k]['status'] for k in ('A49', 'A50', 'A51', 'A52')],
                         ['PASS', 'PASS', 'UNAVAILABLE', 'STALE'])
        self.assertTrue(rows['A52']['optional'])
        self.assertEqual(rows['A52']['error_evidence_id'], 'A52_STALE')
        gaps = [g for g in package['missing'] if g['action_id'] == 'A52']
        self.assertEqual(len(gaps), 1)
        gap = gaps[0]
        self.assertEqual((gap['reason'], gap['blocking_level']), ('STALE', 'CONFIDENCE_REDUCING'))
        self.assertEqual(gap['existing_evidence'], {'date': stale['date']})
        self.assertEqual(package['quality']['STALE'], 1)

        updated = dict(stale, retrieval_timestamp='2026-09-03T00:00:00Z', freshness_seconds=864000, status='PASS')
        control = self._run_master_monday({'macro': dict(macro, DTWEXBGS=updated)})
        self.assertEqual(package['packet'], control['packet'])
        self.assertEqual(package['quality']['required_capabilities'], control['quality']['required_capabilities'])
        self.assertEqual(package['meta']['blocking_gap_count'], control['meta']['blocking_gap_count'])
        self.assertEqual(package['meta']['confidence_reducing_gap_count'],
                         control['meta']['confidence_reducing_gap_count'] + 1)
        self.assertEqual(package['quality']['PASS'], control['quality']['PASS'] - 1)

    def test_master_monday_does_not_infer_freshness_from_a_macro_value(self):
        legacy = {'date': '2026-09-01', 'value': 0.0}
        marked = dict(legacy, status='PASS', source_timestamp='2026-09-01T00:00:00Z',
                      retrieval_timestamp='2026-09-03T00:00:00Z',
                      freshness_seconds=172800, stale_after_seconds=604800)
        for value, expected in (
            (legacy, 'PARTIAL'), (dict(legacy, status='PASS'), 'PARTIAL'),
            (dict(legacy, status=['PASS']), 'PARTIAL'), (dict(legacy, value=True), 'UNAVAILABLE'),
            (dict(marked, freshness_seconds=False), 'PARTIAL'), (dict(marked, stale_after_seconds=1), 'PARTIAL'),
            (dict(marked, source_timestamp='2026-09-01T01:00:00Z', freshness_seconds=169200), 'PARTIAL'),
            (dict(marked, retrieval_timestamp='2026-09-03T12:50:07Z', freshness_seconds=219007), 'PARTIAL'),
            (dict(marked, source_timestamp='bad'), 'PARTIAL'), (dict(marked, freshness_seconds=0), 'PARTIAL'),
            ({'status': 'PASS'}, 'UNAVAILABLE'), ('invalid', 'UNAVAILABLE'),
        ):
            with self.subTest(value=value):
                package = self._run_master_monday({'macro': {'DGS2': value}})
                self.assertEqual(package['macro']['DGS2'], value)
                self.assertEqual([(g['reason'], g['blocking_level']) for g in package['missing']
                                  if g['action_id'] == 'A49'], [(expected, 'CONFIDENCE_REDUCING')])
        package = self._run_master_monday({'macro': ['invalid']})
        self.assertEqual(package['macro'], {})
        self.assertEqual(package['source_ledgers'][48]['status'], 'UNAVAILABLE')


    def test_master_monday_compares_retrieval_at_the_capture_clock_resolution(self):
        # The anchor truncates its timestamp to seconds. The owner retains microseconds.
        observation = {
            'date': '2026-09-01', 'value': 2.5, 'status': 'PASS',
            'source_timestamp': '2026-09-01T00:00:00Z', 'retrieval_timestamp': '2026-09-03T12:50:06.750000Z',
            'freshness_seconds': 219006, 'stale_after_seconds': 604800,
        }
        package = self._run_master_monday({'macro': {'DGS10': observation}})
        self.assertEqual(package['macro']['DGS10'], observation)
        self.assertEqual(package['source_ledgers'][49]['status'], 'PASS')

if __name__=='__main__': unittest.main()

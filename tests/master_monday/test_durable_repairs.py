from __future__ import annotations

import hashlib
import json
import os
import subprocess
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from scripts.orchestration.weekly_orchestration_controller import expected_completed_week

ROOT=Path(__file__).resolve().parents[2]


class DurableRepairTests(unittest.TestCase):
    def test_copenhagen_summer_week_window(self):
        values=expected_completed_week(datetime(2026,8,3,0,20,tzinfo=timezone.utc))
        year,week,local_start,local_end,start_utc,end_utc,exchange_end=values
        self.assertEqual((year,week),(2026,31))
        self.assertEqual(local_start.isoformat(),'2026-07-27T00:00:00+02:00')
        self.assertEqual(local_end.isoformat(),'2026-08-03T00:00:00+02:00')
        self.assertEqual(start_utc.isoformat(),'2026-07-26T22:00:00+00:00')
        self.assertEqual(end_utc.isoformat(),'2026-08-02T22:00:00+00:00')
        self.assertEqual(exchange_end.isoformat(),'2026-08-03T00:00:00+00:00')

    def test_copenhagen_winter_week_window(self):
        values=expected_completed_week(datetime(2026,1,5,2,20,tzinfo=timezone.utc))
        _,_,local_start,local_end,start_utc,end_utc,_=values
        self.assertEqual(local_start.isoformat(),'2025-12-29T00:00:00+01:00')
        self.assertEqual(local_end.isoformat(),'2026-01-05T00:00:00+01:00')
        self.assertEqual(start_utc.isoformat(),'2025-12-28T23:00:00+00:00')
        self.assertEqual(end_utc.isoformat(),'2026-01-04T23:00:00+00:00')

    def test_context_uses_copenhagen_day_key(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td); daily=root/'daily'; daily.mkdir()
            for idx,stamp in enumerate(('2026-08-02T21:30:00Z','2026-08-02T22:30:00Z')):
                d=daily/str(idx);d.mkdir()
                (d/'DAILY_DIRECTOR_OUTPUT.json').write_text(json.dumps({'generated_at_utc':stamp,'value':idx}))
                (d/'DAILY_DIRECTOR_RECEIPT.json').write_text(json.dumps({'created_at_utc':stamp}))
            weekly=root/'weekly.json';weekly.write_text('{}')
            freeze=root/'freeze.json';freeze.write_text(json.dumps({'iso_year':2026,'iso_week':31,'window_start_utc':'2026-08-02T20:00:00Z','window_end_utc':'2026-08-03T23:00:00Z','freeze_sha256':'abc'}))
            out=root/'context.json'
            p=subprocess.run(['python',str(ROOT/'scripts/api_agent/build_weekly_calibration_context.py'),'--weekly-pointer',str(weekly),'--daily-output-root',str(daily),'--freeze-file',str(freeze),'--output',str(out)],capture_output=True,text=True)
            self.assertEqual(p.returncode,0,p.stderr)
            value=json.loads(out.read_text())
            self.assertEqual([r['local_day_key'] for r in value['daily_director_rows']],['2026-08-02','2026-08-03'])
            self.assertIn('Europe/Copenhagen local date',value['selection_rule'])

    def test_readback_compares_remote_bytes_and_blob(self):
        with tempfile.TemporaryDirectory() as td:
            repo=Path(td)
            subprocess.run(['git','init'],cwd=repo,check=True,capture_output=True)
            subprocess.run(['git','config','user.email','test@example.com'],cwd=repo,check=True)
            subprocess.run(['git','config','user.name','test'],cwd=repo,check=True)
            path=repo/'artifact.txt';path.write_text('committed\n')
            subprocess.run(['git','add','artifact.txt'],cwd=repo,check=True)
            subprocess.run(['git','commit','-m','init'],cwd=repo,check=True,capture_output=True)
            blob=subprocess.run(['git','rev-parse','HEAD:artifact.txt'],cwd=repo,check=True,capture_output=True,text=True).stdout.strip()
            committed_sha=hashlib.sha256(b'committed\n').hexdigest()
            manifest=repo/'manifest.json';manifest.write_text(json.dumps({'artifacts':[{'path':'artifact.txt','sha256':committed_sha,'blob_sha':blob}]}))
            receipt=repo/'receipt.json'
            ok=subprocess.run(['python',str(ROOT/'scripts/orchestration/verify_durable_readback.py'),'--manifest',str(manifest),'--ref','HEAD','--output',str(receipt)],cwd=repo,capture_output=True,text=True)
            self.assertEqual(ok.returncode,0,ok.stderr)
            self.assertEqual(json.loads(receipt.read_text())['status'],'DURABLE_PASS')
            path.write_text('local-only-change\n')
            manifest.write_text(json.dumps({'artifacts':[{'path':'artifact.txt','sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'blob_sha':blob}]}))
            bad=subprocess.run(['python',str(ROOT/'scripts/orchestration/verify_durable_readback.py'),'--manifest',str(manifest),'--ref','HEAD','--output',str(receipt)],cwd=repo,capture_output=True,text=True)
            self.assertNotEqual(bad.returncode,0)
            row=json.loads(receipt.read_text())['artifacts'][0]
            self.assertNotEqual(row['expected_sha256'],row['readback_sha256'])

    def _run_master_monday_cfgi(self, cfgi_value):
        return self._run_master_monday({'sentiment': {'cfgi': cfgi_value}})

    def _run_master_monday(self, market_metrics):
        with tempfile.TemporaryDirectory() as td:
            repo=Path(td)
            captures=repo/'03_DAILY_CAPTURE_LOGS/captures/2026/09/03'
            captures.mkdir(parents=True)
            capture={
                'contract':'DAILY_LIVE_ANCHOR_INDEX_v3',
                'captured_at_utc':'2026-09-03T12:50:06Z',
                'market_metrics':market_metrics,
            }
            (captures/'capture.json').write_text(json.dumps(capture))
            out=repo/'preflight.json'
            p=subprocess.run([
                'python',str(ROOT/'scripts/master_monday/build_preflight_package_v3.py'),
                '--repo-root',str(repo),
                '--registry',str(ROOT/'research/master_monday_preflight/MASTER_MONDAY_ACTION_REGISTRY_v2.json'),
                '--predecessor-registry',str(ROOT/'research/master_monday_preflight/CANONICAL_PREDECESSOR_REGISTRY_v1.json'),
                '--output',str(out),
            ],capture_output=True,text=True)
            return p, json.loads(out.read_text()) if out.exists() else None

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
        p, package = self._run_master_monday({'macro': macro})
        self.assertEqual(p.returncode, 0, p.stderr)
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
        p, control = self._run_master_monday({'macro': dict(macro, DTWEXBGS=updated)})
        self.assertEqual(p.returncode, 0, p.stderr)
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
            (dict(marked, source_timestamp='bad'), 'PARTIAL'), (dict(marked, freshness_seconds=0), 'PARTIAL'),
            ({'status': 'PASS'}, 'UNAVAILABLE'), ('invalid', 'UNAVAILABLE'),
        ):
            with self.subTest(value=value):
                p, package = self._run_master_monday({'macro': {'DGS2': value}})
                self.assertEqual(p.returncode, 0, p.stderr)
                self.assertEqual(package['macro']['DGS2'], value)
                self.assertEqual([(g['reason'], g['blocking_level']) for g in package['missing']
                                  if g['action_id'] == 'A49'], [(expected, 'CONFIDENCE_REDUCING')])
        p, package = self._run_master_monday({'macro': ['invalid']})
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(package['macro'], {})
        self.assertEqual(package['source_ledgers'][48]['status'], 'UNAVAILABLE')

    def test_master_monday_reads_current_live_anchor_cfgi_symbols(self):
        symbols={
            'MARKET':{'score':52,'classification':'Neutral','timestamp':'2026-09-03T12:49:11Z','owner_status':'PASS','stale':False},
            'BTC':{'score':54.5,'classification':'Neutral','price':78307.9921875,'timestamp':'2026-09-03T12:49:11Z','owner_status':'PASS','stale':False},
            'ETH':{'score':53,'classification':'Neutral','price':2413.75,'timestamp':'2026-09-03T12:49:11Z','owner_status':'PASS','stale':False},
        }
        p,value=self._run_master_monday_cfgi({'timeframe':'4h','symbols':symbols})
        self.assertEqual(p.returncode,0,p.stderr)
        rows={row['action_id']:row for row in value['source_ledgers']}
        self.assertEqual(rows['A46']['status'],'PASS')
        self.assertEqual(rows['A47']['status'],'PASS')
        self.assertEqual(rows['A48']['status'],'PASS')
        self.assertEqual(value['cfgi'],symbols)

    def test_master_monday_reads_legacy_flat_cfgi(self):
        symbols={
            'MARKET':{'score':48,'classification':'Neutral'},
            'BTC':{'score':49,'classification':'Neutral'},
            'ETH':{'score':47,'classification':'Neutral'},
        }
        p,value=self._run_master_monday_cfgi(symbols)
        self.assertEqual(p.returncode,0,p.stderr)
        rows={row['action_id']:row for row in value['source_ledgers']}
        self.assertEqual([rows[aid]['status'] for aid in ('A46','A47','A48')],['PASS','PASS','PASS'])
        self.assertEqual(value['cfgi'],symbols)

    def test_master_monday_missing_and_malformed_cfgi_fail_closed(self):
        for cfgi_value in (None,'malformed-cfgi',['malformed-cfgi']):
            with self.subTest(cfgi_value=cfgi_value):
                p,value=self._run_master_monday_cfgi(cfgi_value)
                self.assertEqual(p.returncode,0,p.stderr)
                rows={row['action_id']:row for row in value['source_ledgers']}
                self.assertEqual([rows[aid]['status'] for aid in ('A46','A47','A48')],['UNAVAILABLE','UNAVAILABLE','UNAVAILABLE'])
                missing={row['action_id']:row for row in value['missing']}
                self.assertEqual([missing[aid]['reason'] for aid in ('A46','A47','A48')],['UNAVAILABLE','UNAVAILABLE','UNAVAILABLE'])
                self.assertEqual(value['cfgi'],{})



class WeeklyIntelligenceAuditTests(unittest.TestCase):
    def _fixture(self):
        machine={
            'iso_year':2026,'iso_week':42,'package_sha256':'a'*64,
            'freeze_sha256':'b'*64,'preflight_sha256':'c'*64,
            'context_hash':'d'*64,'api_status':'failure',
            'api_receipt':{'model':'gpt-6.1-sol','estimated_cost_usd':0.25,
                           'api_key':'PRIVATE_API_SECRET_SHOULD_NOT_APPEAR'},
            'analysis':{'wallet_address':'PRIVATE_WALLET_SHOULD_NOT_APPEAR'},
            'learning_decision_impact':{'assessment_status':'NOT_EVALUABLE_NOVEL_INPUT_NOT_CONSUMED'},
        }
        pointer={
            'iso_year':2026,'iso_week':42,'machine_package_sha256':'a'*64,
            'status':'READY_WITH_API_FAILURE','producer_status':'READY_WITH_API_FAILURE',
            'preflight_status':'FULL_MASTER_MONDAY_INPUT',
            'consumer_receipt_status':'PASS','consumer_receipt_state':'VERIFIED',
            'scorecard_status':'UNAVAILABLE_API_CONTRACT',
            'operational_translation_status':'UNAVAILABLE_API_CONTRACT',
            'experiment_learning_status':'AVAILABLE',
        }
        return machine,pointer

    def test_weekly_audit_is_deterministic_private_safe_and_failure_honest(self):
        from scripts.master_monday.publish_master_monday_outputs import build_weekly_intelligence_audit
        machine,pointer=self._fixture()
        freeze={'final_week_close':{'package_sha256':'9'*64,'raw_private':'SECRET_SOURCE_VALUE'},
                'weekly_capture_bridge':{'sha256':'8'*64}}
        preflight={'meta':{'blocking_gap_count':0,'confidence_reducing_gap_count':24,
                           'planned_core_actions':60},
                   'quality':{'PASS':36,'PARTIAL':8,'UNAVAILABLE':16},
                   'private_raw':'SECRET_PREFLIGHT_VALUE'}
        machine['scorecard']={'matured_outcome_count':140,'private':'SECRET_SCORECARD_VALUE'}
        out=build_weekly_intelligence_audit(machine,pointer,'e'*64,'f'*64,freeze,preflight)
        self.assertEqual(out,build_weekly_intelligence_audit(machine,pointer,'e'*64,'f'*64,freeze,preflight))
        self.assertIn('\n\n```json\n',out)
        payload=json.loads(out.split('```json\n')[1].split('\n```')[0])
        self.assertEqual(payload['completed_week'],'2026-W42')
        self.assertEqual(payload['delivery']['api'],'FAILURE')
        self.assertEqual(payload['analysis_completeness']['scorecard'],'UNAVAILABLE_API_CONTRACT')
        self.assertEqual(payload['downstream_not_yet_claimed']['site'],'PENDING_DOWNSTREAM_OWNER')
        self.assertEqual(payload['source_provenance']['machine_self_sha256'],'a'*64)
        self.assertEqual(payload['source_provenance']['machine_file_sha256'],'e'*64)
        self.assertEqual(payload['evidence_quality']['confidence_reducing_gap_count'],24)
        self.assertEqual(payload['evidence_quality']['core_pass'],36)
        self.assertEqual(payload['outcome_and_learning']['registry_matured_count_not_scored_or_admitted'],140)
        self.assertEqual(payload['source_provenance']['settled_week_close_sha256'],'9'*64)
        self.assertFalse(payload['restricted_payloads_included'])
        for private in ('PRIVATE_API_SECRET_SHOULD_NOT_APPEAR','PRIVATE_WALLET_SHOULD_NOT_APPEAR','SECRET_SOURCE_VALUE','SECRET_PREFLIGHT_VALUE','SECRET_SCORECARD_VALUE'):
            self.assertNotIn(private,out)

    def test_weekly_audit_rejects_cross_week_and_unbound_machine(self):
        from scripts.master_monday.publish_master_monday_outputs import build_weekly_intelligence_audit
        machine,pointer=self._fixture()
        pointer['iso_week']=41
        with self.assertRaisesRegex(ValueError,'week_mismatch'):
            build_weekly_intelligence_audit(machine,pointer,'e'*64,'f'*64)
        pointer['iso_week']=42
        pointer['machine_package_sha256']='0'*64
        with self.assertRaisesRegex(ValueError,'digest_mismatch'):
            build_weekly_intelligence_audit(machine,pointer,'e'*64,'f'*64)
        pointer['machine_package_sha256']='a'*64
        with self.assertRaisesRegex(ValueError,'file_hash_invalid'):
            build_weekly_intelligence_audit(machine,pointer,'not-a-hash','f'*64)
        machine['iso_year']=2025
        machine['iso_week']=53
        pointer['iso_year']=2025
        pointer['iso_week']=53
        with self.assertRaisesRegex(ValueError,'invalid_iso_week'):
            build_weekly_intelligence_audit(machine,pointer,'e'*64,'f'*64)

if __name__=='__main__': unittest.main()

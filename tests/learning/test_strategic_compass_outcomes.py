from __future__ import annotations

import unittest

from scripts.learning.strategic_compass_outcomes import asset_direction_scores, direction_score


class StrategicCompassOutcomeTests(unittest.TestCase):
    def test_up_and_down_direction_scoring(self):
        self.assertTrue(direction_score("UP", 5.0)["correct"])
        self.assertTrue(direction_score("DOWN", -5.0)["correct"])
        self.assertFalse(direction_score("UP", -1.0)["correct"])

    def test_sideways_fails_closed_without_preregistered_tolerance(self):
        row = direction_score("SIDEWAYS", 0.2)
        self.assertIsNone(row["correct"])
        self.assertEqual(row["result"], "UNAVAILABLE_NO_REGISTERED_SIDEWAYS_TOLERANCE")

    def test_month_lane_scores_asset_specific_directions(self):
        forecast = {"btc_direction": "UP", "eth_direction": "DOWN", "ethbtc_direction": "DOWN"}
        out = asset_direction_scores(forecast, "21_30d", 5.0, -2.0, -3.0)
        self.assertTrue(out["btc"]["correct"])
        self.assertTrue(out["eth"]["correct"])
        self.assertTrue(out["ethbtc"]["correct"])

    def test_4_8w_structural_direction_is_not_proxy_scored_as_btc_or_eth(self):
        forecast = {"direction": "UP"}
        out = asset_direction_scores(forecast, "4_8w", 8.0, 10.0, 2.0)
        self.assertEqual(out["btc"]["result"], "UNAVAILABLE_NO_ASSET_SPECIFIC_FORECAST")
        self.assertEqual(out["eth"]["result"], "UNAVAILABLE_NO_ASSET_SPECIFIC_FORECAST")
        self.assertEqual(out["ethbtc"]["result"], "UNAVAILABLE_NO_ASSET_SPECIFIC_FORECAST")
        self.assertIsNone(out["btc"]["correct"])

    def test_no_edge_and_unavailable_abstain(self):
        self.assertEqual(direction_score("NO_EDGE", 8.0)["result"], "ABSTAINED")
        self.assertEqual(direction_score("UNAVAILABLE", -8.0)["result"], "ABSTAINED")



# A5/A6 native imports: exercise the original owner, not detached stub modules.
import concurrent.futures
import copy
import hashlib
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile
from unittest import mock
from scripts.learning import forecast_settlement_price_owner as owner
from scripts.learning.strategic_compass_outcomes import (
    preview_exact_target, persist_owner_admitted_outcome as persist, run_exact_targets,
)
T=datetime(2027,1,1,11,tzinfo=timezone.utc)
ISSUE=T-timedelta(days=14,minutes=30)
NOW=T+timedelta(minutes=3)
ISO=lambda x:x.isoformat().replace('+00:00','Z')
def row(price, *, symbol="BTCUSDT", shift=0, close_delta=-1, received=NOW):
    open_ms=int((T-timedelta(minutes=1)).timestamp()*1000)+shift
    close_ms=int(T.timestamp()*1000)+close_delta
    raw=json.dumps([[open_ms,'1','1','1',str(price),'1',close_ms]]).encode()
    return {'raw':raw,'raw_sha256':hashlib.sha256(raw).hexdigest(),'retrieved_at_utc':ISO(received),'source_request_url':owner.binance_request(symbol,T)[0]}
def bound(asset='BTC'):
    key=f'CN1-{"a"*64}-{asset}-14d'
    return {'identity':{'target_key':key,'machine_issue_number':1,'freeze_sha256':'a'*64,'package_sha256':'b'*64,'asset':asset,'days':14,'quote':'ETHUSDT/BTCUSDT' if asset=='ETHBTC' else 'USDT','outcome_path':f'outcomes/exact_targets_v2/{key}.json','issue_at_utc':ISO(ISSUE),'target_at_utc':ISO(T)},'forecast':{'status':'EXPERIMENTAL','target_unix':int(T.timestamp()),'base':100,'bear':80,'bull':120,'flat_baseline':90}}
class ExactTargetTests(unittest.TestCase):
    def run_btc(self,r=None,*,b=None,asof=NOW):return preview_exact_target(b or bound(),{'BTCUSDT':r or row(100)},as_of=asof)
    def test_exact_btc(self):
        r=self.run_btc();self.assertEqual(r['model_abs_pct_error'],0);self.assertAlmostEqual(r['flat_abs_pct_error'],10);self.assertTrue(r['terminal_sensitivity_contains_actual']);self.assertEqual(r['status'],'EXACT_EVIDENCE_PREVIEW')
    def test_future(self):self.assertEqual(self.run_btc(asof=T-timedelta(seconds=1))['status'],'PENDING_FUTURE_DUE')
    def test_abstain(self):
        b=bound();b['forecast']={'status':'UNAVAILABLE','target_unix':int(T.timestamp())};self.assertEqual(preview_exact_target(b,{},as_of=NOW)['status'],'ABSTAINED')
    def test_missing_leg(self):self.assertEqual(preview_exact_target(bound('ETHBTC'),{'BTCUSDT':row(100)},as_of=NOW)['status'],'PENDING_EXACT_EVIDENCE')
    def test_ratio(self):
        b=bound('ETHBTC');b['forecast'].update(base=.1,bear=.08,bull=.12,flat_baseline=.09);r=preview_exact_target(b,{'BTCUSDT':row(100),'ETHUSDT':row(10,symbol='ETHUSDT')},as_of=NOW);self.assertEqual(r['model_abs_pct_error'],0);self.assertEqual(set(r['source_receipts']),{'BTCUSDT','ETHUSDT'})
    def test_wrong_native_ratio(self):self.assertEqual(preview_exact_target(bound('ETHBTC'),{'ETHBTC':row(.1)},as_of=NOW)['status'],'PENDING_EXACT_EVIDENCE')
    def test_wrong_close(self):
        with self.assertRaisesRegex(ValueError,'EXACT_CANDLE'):self.run_btc(row(100,close_delta=-60000))
    def test_after_due_close(self):
        with self.assertRaises(owner.SettlementSourceError):self.run_btc(row(100,close_delta=1))
    def test_wrong_open(self):
        with self.assertRaises(owner.SettlementSourceError):self.run_btc(row(100,shift=-60000))
    def test_wrong_request(self):
        with self.assertRaisesRegex(ValueError,'REQUEST_IDENTITY'):self.run_btc(row(100,symbol='ETHUSDT'))
    def test_raw_tamper(self):
        r=row(100);r['raw_sha256']='a'*64
        with self.assertRaisesRegex(ValueError,'RAW_HASH'):self.run_btc(r)
    def test_early_retrieval(self):
        with self.assertRaisesRegex(ValueError,'OBSERVATION_CLOCK'):self.run_btc(row(100,received=T-timedelta(seconds=1)))
    def test_late_retrieval(self):
        with self.assertRaisesRegex(ValueError,'OBSERVATION_CLOCK'):self.run_btc(row(100,received=NOW+timedelta(seconds=1)))
    def test_identity_change(self):
        b=bound();b['identity']['target_key']='other'
        with self.assertRaisesRegex(ValueError,'TARGET_IDENTITY'):self.run_btc(b=b)
    def test_target_change(self):
        b=bound();b['identity']['target_at_utc']=ISO(T+timedelta(hours=1))
        with self.assertRaisesRegex(ValueError,'TARGET_CLOCK'):self.run_btc(b=b)
    def test_no_mutation(self):
        b=bound();r={'BTCUSDT':row(100)};before=copy.deepcopy((b,r));a=preview_exact_target(b,r,as_of=NOW);self.assertEqual((b,r),before);self.assertEqual(a,preview_exact_target(b,r,as_of=NOW))
class ExactStorageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.outcome = {'target_key': 'CN1-'+'a'*64+'-BTC-14d', 'status': 'MATURED',
                        'authority': {'portfolio_execution': False, 'scientific_promotion': False, 'canonical_promotion': False},
                        'synthetic_test_only': True, 'model_abs_pct_error': 1.0}
        self.path = self.root/'outcomes'/'exact_targets_v2'/(self.outcome['target_key']+'.json')
    def test_create_and_digest(self):
        before=copy.deepcopy(self.outcome)
        self.assertEqual(persist(self.root,self.outcome),'CREATED')
        raw=json.loads(self.path.read_bytes()); sha=raw.pop('outcome_sha256')
        self.assertEqual(raw,before)
        self.assertEqual(sha,hashlib.sha256((json.dumps(raw,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode()).hexdigest())
        self.assertEqual(self.outcome,before)
    def test_idempotent_no_rewrite(self):
        persist(self.root,self.outcome); st=self.path.stat(); raw=self.path.read_bytes()
        self.assertEqual(persist(self.root,dict(reversed(list(self.outcome.items())))),'DUPLICATE_NOOP')
        self.assertEqual((self.path.stat().st_ino,self.path.stat().st_mtime_ns,self.path.read_bytes()),(st.st_ino,st.st_mtime_ns,raw))
    def test_differing_outcome_conflict(self):
        persist(self.root,self.outcome); raw=self.path.read_bytes()
        with self.assertRaises(FileExistsError): persist(self.root,{**self.outcome,'model_abs_pct_error':2.0})
        self.assertEqual(raw,self.path.read_bytes())
    def test_concurrent_identical(self):
        with concurrent.futures.ThreadPoolExecutor(8) as ex: results=list(ex.map(lambda _:persist(self.root,self.outcome),range(20)))
        self.assertEqual(results.count('CREATED'),1)
        self.assertEqual(results.count('DUPLICATE_NOOP'),19)
        self.assertEqual(list(self.path.parent.iterdir()),[self.path])
    def test_reject_preview_pending_abstention(self):
        for status in ('EXACT_EVIDENCE_PREVIEW','PENDING_FUTURE_DUE','ABSTAINED'):
            with self.assertRaises(ValueError):persist(self.root,{**self.outcome,'status':status})
        self.assertFalse((self.root/'outcomes').exists())
    def test_reject_path_escape(self):
        with self.assertRaises(ValueError):persist(self.root,{**self.outcome,'target_key':'../../outside'})
    def test_symlink_directory(self):
        with tempfile.TemporaryDirectory() as external:
            (self.root/'outcomes').symlink_to(external,target_is_directory=True)
            with self.assertRaises(OSError):persist(self.root,self.outcome)
            self.assertEqual(list(Path(external).iterdir()),[])
    def test_symlink_destination(self):
        self.path.parent.mkdir(parents=True)
        victim=self.root/'victim';victim.write_bytes(b'unchanged');self.path.symlink_to(victim)
        with self.assertRaises(OSError):persist(self.root,self.outcome)
        self.assertEqual(victim.read_bytes(),b'unchanged')
    def test_bad_authority_nonfinite_and_reserved_hash(self):
        for patch in ({'authority':{'portfolio_execution':True}}, {'model_abs_pct_error':float('nan')}, {'outcome_sha256':'x'}):
            with self.assertRaises(ValueError):persist(self.root,{**self.outcome,**patch})
        self.assertFalse((self.root/'outcomes').exists())

class ExactNativeCallerTests(unittest.TestCase):
    def test_due_status_only_without_independent_admission(self):
        with tempfile.TemporaryDirectory() as d:
            repo = Path(d)
            week = repo/'05_CYCLE_NAVIGATOR/weekly/2026/W50'
            week.mkdir(parents=True)
            (week/'CYCLE_NAVIGATOR_DELIVERY_POINTER.json').write_text(json.dumps({'forecast_freeze_sha256':'a'*64}))
            (week/'CYCLE_NAVIGATOR_MACHINE_PACKAGE.json').write_text(json.dumps({'forecast_freeze':{'strategic_forward_path_v2':{}}}))
            with mock.patch('scripts.learning.strategic_compass_outcomes._oracle_bound_week', return_value={'targets':{'BTC':{'14':bound()}}}):
                self.assertEqual(run_exact_targets(repo, NOW, followup_freezes=['2026-W50:' + 'a'*64])[0]['status'], 'PENDING_ORIGINAL_SOURCE_ADMISSION')
                self.assertEqual(run_exact_targets(repo, T-timedelta(seconds=1), followup_freezes=['2026-W50:' + 'a'*64]), [])
            self.assertFalse((repo/'04_MARKET_LEARNING').exists())

    def test_legacy_week_no_new_outcome_status(self):
        with tempfile.TemporaryDirectory() as d:
            repo = Path(d)
            week = repo/'05_CYCLE_NAVIGATOR/weekly/2026/W49'
            week.mkdir(parents=True)
            (week/'CYCLE_NAVIGATOR_DELIVERY_POINTER.json').write_text(json.dumps({'forecast_freeze_sha256':'a'*64}))
            (week/'CYCLE_NAVIGATOR_MACHINE_PACKAGE.json').write_text('{"forecast_freeze":{}}')
            self.assertEqual(run_exact_targets(repo, NOW, followup_freezes=['2026-W49:' + 'a'*64])[0]['reason'], 'ORACLE_FOLLOWUP_PAYLOAD_MISSING')



    def test_default_off_cli_is_exact_legacy_report_and_never_discovers(self):
        import contextlib
        import io
        import os
        import sys
        from scripts.learning import strategic_compass_outcomes as module
        with tempfile.TemporaryDirectory() as d:
            repo = Path(d)
            anchor = repo / module.ROOT / 'anchors' / 'SC-existing.json'
            anchor.parent.mkdir(parents=True)
            anchor.write_text('{}')
            # Preserve the original invocation of every legacy checkpoint.
            result = {'status': 'MATURED', 'anchor_id': 'SC-existing'}
            expected = {'contract': 'STRATEGIC_COMPASS_MATURITY_RUN_v1',
                        'generated_at_utc': ISO(NOW),
                        'results': [result] * sum(map(len, module.CHECKPOINTS.values()))}
            for setting in (None, '', '0', 'true'):
                env = {} if setting is None else {'CN_EXPERIMENTAL_STRATEGIC_V2': setting}
                stdout = io.StringIO()
                with mock.patch.dict(os.environ, env, clear=True), \
                     mock.patch.object(sys, 'argv', ['strategic_compass_outcomes.py', '--repo-root', d, '--now-utc', ISO(NOW)]), \
                     mock.patch.object(module, 'mature', return_value=result) as mature, \
                     mock.patch.object(module, 'run_exact_targets', side_effect=AssertionError('unexpected ORACLE scan')), \
                     contextlib.redirect_stdout(stdout):
                    module.main()
                self.assertEqual(stdout.getvalue(), json.dumps(expected, sort_keys=True) + '\n')
                self.assertEqual(mature.call_count, sum(map(len, module.CHECKPOINTS.values())))
                self.assertEqual([x.args[1] for x in mature.call_args_list], [anchor] * mature.call_count)

    def test_default_off_with_no_pins_does_not_scan_any_week(self):
        from scripts.learning import strategic_compass_outcomes as module
        with tempfile.TemporaryDirectory() as d:
            with mock.patch.object(Path, 'glob', side_effect=AssertionError('unexpected historical scan')), \
                 mock.patch.object(module, '_oracle_read', side_effect=AssertionError('unexpected ORACLE read')):
                self.assertEqual(run_exact_targets(Path(d), NOW), [])

    def test_explicit_frozen_followup_survives_issuer_shutdown(self):
        import contextlib
        import io
        import os
        import sys
        from scripts.learning import strategic_compass_outcomes as module
        with tempfile.TemporaryDirectory() as d:
            repo = Path(d)
            week = repo/'05_CYCLE_NAVIGATOR/weekly/2026/W50'
            week.mkdir(parents=True)
            pointer = week/'CYCLE_NAVIGATOR_DELIVERY_POINTER.json'
            pointer.write_text(json.dumps({'forecast_freeze_sha256': 'a'*64}))
            (week/'CYCLE_NAVIGATOR_MACHINE_PACKAGE.json').write_text(json.dumps({'forecast_freeze':{'strategic_forward_path_v2':{}}}))
            selector = '2026-W50:' + 'a'*64
            stdout = io.StringIO()
            with mock.patch.dict(os.environ, {}, clear=True), \
                 mock.patch.object(sys, 'argv', ['strategic_compass_outcomes.py', '--repo-root', d, '--now-utc', ISO(NOW),
                                                '--followup-freeze', selector]), \
                 mock.patch.object(Path, 'glob', side_effect=AssertionError('unexpected historical scan')), \
                 mock.patch.object(module, '_oracle_bound_week', return_value={'targets':{'BTC':{'14':bound()}}}) as bind, \
                 mock.patch.object(module, 'persist_owner_admitted_outcome', side_effect=AssertionError('unadmitted write')), \
                 contextlib.redirect_stdout(stdout):
                module.main()
            bind.assert_called_once_with(repo, pointer)
            report = json.loads(stdout.getvalue())
            self.assertEqual(report['results'], [])
            self.assertEqual(report['exact_targets_v2'][0]['status'], 'PENDING_ORIGINAL_SOURCE_ADMISSION')
            self.assertEqual(report['exact_targets_v2'][0]['target_key'], bound()['identity']['target_key'])
            self.assertFalse((repo / module.ROOT).exists())

    def test_followup_pin_mismatch_never_rebinds_replacement(self):
        from scripts.learning import strategic_compass_outcomes as module
        with tempfile.TemporaryDirectory() as d:
            repo = Path(d)
            week = repo/'05_CYCLE_NAVIGATOR/weekly/2026/W50'
            week.mkdir(parents=True)
            (week/'CYCLE_NAVIGATOR_DELIVERY_POINTER.json').write_text(json.dumps({'forecast_freeze_sha256': 'b'*64}))
            with mock.patch.object(module, '_oracle_bound_week', side_effect=AssertionError('unexpected bind')):
                rows = run_exact_targets(repo, NOW, followup_freezes=['2026-W50:' + 'a'*64])
            self.assertEqual(rows[0]['reason'], 'ORACLE_FOLLOWUP_FREEZE_PIN_MISMATCH')

    def test_followup_conflicting_pins_or_traversal_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            repo = Path(d)
            for pins in (['../2026-W50:' + 'a'*64], ['2026-W50:' + 'a'*64, '2026-W50:' + 'b'*64]):
                with self.assertRaisesRegex(ValueError, 'ORACLE_FOLLOWUP_SELECTOR_'):
                    run_exact_targets(repo, NOW, followup_freezes=pins)



class ReceiptDrivenFollowupTests(unittest.TestCase):
    def setUp(self):
        from scripts.learning import strategic_compass_outcomes as module
        self.module = module
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.repo = Path(self.temp.name)
        self.commit = '1'*40
        self.week = '2026-W51'
        self.prefix = '05_CYCLE_NAVIGATOR/weekly/2026/W51/'
        self.directory = self.repo / self.prefix
        self.directory.mkdir(parents=True)
        from tests.cycle_navigator.test_oracle_strategic_native import StrategicNativeIssuerTests
        from scripts.cycle_navigator.price_input_attestation import _canonical
        fixture = StrategicNativeIssuerTests()
        fixture.setUp()
        value = fixture.run_finalizer(fixture.proof())
        freeze = value['forecast_freeze']
        block = freeze['strategic_forward_path_v2']
        self.issued = datetime.fromtimestamp(fixture.generated, timezone.utc)
        self.checked = self.issued + timedelta(minutes=3)
        self.posted = self.checked + timedelta(seconds=2)
        self.now = self.issued + timedelta(days=35)
        self.freeze_sha = hashlib.sha256(_canonical(freeze)).hexdigest()
        manifest = {'contract':'CYCLE_NAVIGATOR_SOURCE_MANIFEST_v1',
                    'issuer_method':value['issuer_method'],'issue_number':38,'public_issue_number':38,
                    'target_iso_year':2026,'target_iso_week':51,
                    'strategic_forward_path_v2':{'payload_sha256':hashlib.sha256(_canonical(block)).hexdigest(),
                                                  'source_proof':block['source_proof']}}
        self.manifest_sha = hashlib.sha256(_canonical(manifest)).hexdigest()
        package = {**value,'contract':'CYCLE_NAVIGATOR_MACHINE_PACKAGE_v1','generated_unix':fixture.generated,
                   'source_manifest_sha256':self.manifest_sha}
        pointer = {'contract':'CYCLE_NAVIGATOR_DELIVERY_POINTER_v1','issue_number':38,'public_issue_number':38,
                   'week_dir':self.prefix.rstrip('/'),'iso_year':2026,'iso_week':51,
                   'machine_package_sha256':hashlib.sha256(_canonical(package)).hexdigest(),
                   'forecast_freeze_sha256':self.freeze_sha}
        site = {'contract':'CN_SITE_PUBLIC_FREEZE_RECEIPT_v1','status':'SITE_FROZEN_SOURCE_OF_RECORD',
                'forecast_week':self.week,'machine_issue_number':38,'public_issue_number':38,
                'frozen_unix':fixture.generated,'source_forecast_freeze_path':self.prefix+'CYCLE_NAVIGATOR_FORECAST_FREEZE.json',
                'source_forecast_freeze_sha256':self.freeze_sha,'source_manifest_sha256':self.manifest_sha}
        self.historical = {}
        for name, doc in (('FORECAST_FREEZE',freeze),('SOURCE_MANIFEST',manifest),('MACHINE_PACKAGE',package),
                          ('DELIVERY_POINTER',pointer),('SITE_PUBLIC_FREEZE_RECEIPT',site)):
            relative = self.prefix+'CYCLE_NAVIGATOR_'+name+'.json'
            self.historical[relative] = _canonical(doc)
            (self.repo/relative).write_bytes(self.historical[relative])
        self.proof = {'contract':module.RECEIPT_CONTRACT,'status':'COMPLETE_VERIFIED',
                      'week':self.week,'original_issued_at_utc':ISO(self.issued),'cdn_checked_at_utc':ISO(self.checked),
                      'source_freeze_sha256':self.freeze_sha,'public_issue_number':38,'site_checkout_sha':self.commit,
                      'pages_run_id':123,'asset_count_verified':28,
                      'source_to_cdn_sha256':{'data/latest.json':'a'*64,'data/publication-lineage.json':'b'*64,
                          'data/public-freezes/2026/W51/CN38_PUBLIC_FREEZE.json':'c'*64},
                      'authority':'PUBLIC_DELIVERY_ONLY_NO_FORECAST_SKILL_OR_PORTFOLIO_AUTHORITY',
                      'source_owner':'Archive #1516','closure_owner':'Archive #1593'}
        self.run = {'id':123,'workflow_id':356736773,'path':'.github/workflows/cycle-navigator-pages.yml',
                    'name':'Deploy Cycle Navigator to GitHub Pages','head_branch':'main','head_sha':self.commit,
                    'repository':{'full_name':module.CN_RECEIPT_REPO},'head_repository':{'full_name':module.CN_RECEIPT_REPO},
                    'status':'completed','conclusion':'success','run_started_at':ISO(self.issued+timedelta(minutes=1)),
                    'updated_at':ISO(self.posted+timedelta(seconds=5))}
        self.addCleanup(mock.patch.stopall)
        mock.patch.object(module,'_receipt_ancestor').start()
        mock.patch.object(module,'_historical_bytes',side_effect=lambda repo, commit, relative:self.historical[relative]).start()
        mock.patch.object(module,'_receipt_api',return_value=self.run).start()

    def comment(self, proof=None, *, marker=None, comment_id=1234):
        proof = self.proof if proof is None else proof
        return {'id':comment_id,'user':{'login':'github-actions[bot]','id':41898282},
                'issue_url':'https://api.github.com/repos/'+self.module.CN_RECEIPT_REPO+'/issues/1593',
                'created_at':ISO(self.posted),'updated_at':ISO(self.posted),
                'body':'<!-- CN_MONDAY_PAGES_DELIVERY_v1:'+(marker or self.week)+' -->\n\n~~~json\n'+json.dumps(proof)+'\n~~~\n'}

    def test_receipt_selects_exact_published_binding_missing_price_status_only(self):
        cohort = self.module._receipt_frozen_targets(self.repo,self.comment(),self.now)
        self.assertEqual(cohort['freeze_sha256'],self.freeze_sha)
        self.assertEqual(cohort['manifest_sha256'],self.manifest_sha)
        self.assertEqual(cohort['first_verified_at_utc'],ISO(self.checked))
        self.assertEqual(cohort['machine_issue_number'],38)
        with mock.patch.object(self.module,'persist_owner_admitted_outcome',side_effect=AssertionError('unadmitted write')), \
             mock.patch.object(Path,'glob',side_effect=AssertionError('historical scan')):
            rows = self.module.receipt_followup(self.repo,self.now,[self.comment()])
        self.assertEqual(len(rows),12)
        self.assertTrue(all(x['status']=='PENDING_ORIGINAL_SOURCE_ADMISSION' for x in rows))
        self.assertTrue(all('model_abs_pct_error' not in x for x in rows))
        self.assertFalse((self.repo/self.module.ROOT).exists())

    def test_duplicate_receipt_and_rerun_are_identical(self):
        one = self.module.receipt_followup(self.repo,self.now,[self.comment()])
        twice = self.module.receipt_followup(self.repo,self.now,[self.comment(),self.comment()])
        self.assertEqual(one,twice)
        self.assertEqual(one,self.module.receipt_followup(self.repo,self.now,[self.comment()]))
        self.assertEqual(len({x['target_key'] for x in one}),len(one))
        self.assertEqual(self.module.receipt_followup(self.repo,self.now,[self.comment(),self.comment(comment_id=5678)]),[])

    def test_freeze_and_manifest_tamper_fail_closed(self):
        bad = {**self.proof,'source_freeze_sha256':'f'*64}
        with self.assertRaisesRegex(ValueError,'FREEZE_HASH_MISMATCH'):
            self.module._receipt_frozen_targets(self.repo,self.comment(bad),self.now)
        path = self.directory/'CYCLE_NAVIGATOR_SOURCE_MANIFEST.json'
        path.write_bytes(path.read_bytes()+b' ')
        with self.assertRaisesRegex(ValueError,'CURRENT_SOURCE_CHANGED'):
            self.module._receipt_frozen_targets(self.repo,self.comment(),self.now)

    def test_wrong_week_edited_receipt_and_failed_run_rejected(self):
        with self.assertRaisesRegex(ValueError,'RECEIPT_CONTRACT_INVALID'):
            self.module._receipt_frozen_targets(self.repo,self.comment(marker='2026-W50'),self.now)
        edited = self.comment()
        edited['updated_at'] = ISO(self.posted+timedelta(seconds=1))
        with self.assertRaisesRegex(ValueError,'PROVENANCE_INVALID'):
            self.module._receipt_frozen_targets(self.repo,edited,self.now)
        self.run['conclusion']='failure'
        with self.assertRaisesRegex(ValueError,'RUN_MISMATCH'):
            self.module._receipt_frozen_targets(self.repo,self.comment(),self.now)

    def test_native_entrypoint_issuer_off_uses_receipts_without_scan(self):
        import contextlib, io, os, sys
        env={'GITHUB_ACTIONS':'true','GITHUB_REPOSITORY':self.module.CN_RECEIPT_REPO,
             'GITHUB_WORKFLOW':'Official Compass Outcomes','GITHUB_REF':'refs/heads/main',
             'GITHUB_EVENT_NAME':'schedule','CN_EXPERIMENTAL_STRATEGIC_V2':'0',
             'CN_ORACLE_RECEIPT_FOLLOWUP':'1'}
        stdout=io.StringIO()
        with mock.patch.dict(os.environ,env,clear=True), \
             mock.patch.object(sys,'argv',['strategic_compass_outcomes.py','--repo-root',str(self.repo),'--now-utc',ISO(self.now)]), \
             mock.patch.object(self.module,'_receipt_documents',return_value=[self.comment()]), \
             mock.patch.object(Path,'glob',side_effect=AssertionError('historical scan')), \
             contextlib.redirect_stdout(stdout):
            self.module.main()
        rows=json.loads(stdout.getvalue())['exact_targets_v2']
        self.assertEqual(len(rows),12)
        self.assertTrue(all(x['status']=='PENDING_ORIGINAL_SOURCE_ADMISSION' for x in rows))

    def test_native_followup_default_off_or_wrong_context_never_reads_receipts(self):
        import os
        good = {'GITHUB_ACTIONS':'true','GITHUB_REPOSITORY':self.module.CN_RECEIPT_REPO,
                'GITHUB_WORKFLOW':'Official Compass Outcomes','GITHUB_REF':'refs/heads/main',
                'GITHUB_EVENT_NAME':'schedule','CN_EXPERIMENTAL_STRATEGIC_V2':'0',
                'CN_ORACLE_RECEIPT_FOLLOWUP':'1'}
        cases = [('CN_ORACLE_RECEIPT_FOLLOWUP',None),('CN_ORACLE_RECEIPT_FOLLOWUP','0'),
                 ('CN_ORACLE_RECEIPT_FOLLOWUP','true'),('GITHUB_ACTIONS','false'),
                 ('GITHUB_REPOSITORY','other/repo'),('GITHUB_WORKFLOW','Other'),
                 ('GITHUB_REF','refs/pull/2464/merge'),('GITHUB_EVENT_NAME','pull_request'),
                 ('GITHUB_EVENT_NAME','push')]
        for key, value in cases:
            with self.subTest(key=key,value=value):
                env = good.copy()
                if value is None:
                    env.pop(key)
                else:
                    env[key] = value
                with mock.patch.dict(os.environ,env,clear=True), \
                     mock.patch.object(self.module,'_receipt_documents',side_effect=AssertionError('unexpected API read')) as read:
                    self.assertEqual(self.module._native_receipt_followup(self.repo,self.now),[])
                    read.assert_not_called()
        # The independent followup switch, not issuer activation, governs reads.
        for event in ('schedule','workflow_dispatch'):
            with self.subTest(event=event), \
                 mock.patch.dict(os.environ,{**good,'GITHUB_EVENT_NAME':event},clear=True), \
                 mock.patch.object(self.module,'_receipt_documents',return_value=[]) as read:
                self.assertEqual(self.module._native_receipt_followup(self.repo,self.now),[])
                read.assert_called_once_with()

    def test_receipt_rejects_wrong_bot_identity_and_issue_before_source_reads(self):
        for changed in (
            {'user':{'login':'Donh91','id':41898282}},
            {'user':{'login':'github-actions[bot]','id':1}},
            {'issue_url':'https://api.github.com/repos/Donh91/Investering-Framework-Archive-v1/issues/1516'},
            {'id':0},
        ):
            with self.subTest(changed=changed):
                comment = {**self.comment(),**changed}
                with mock.patch.object(self.module,'_historical_bytes',side_effect=AssertionError('untrusted source read')) as read:
                    with self.assertRaisesRegex(ValueError,'ORACLE_RECEIPT_PROVENANCE_INVALID'):
                        self.module._receipt_frozen_targets(self.repo,comment,self.now)
                    read.assert_not_called()

    def test_native_main_default_off_keeps_report_and_skips_api_even_if_issuer_on(self):
        import contextlib, io, os, sys
        env={'GITHUB_ACTIONS':'true','GITHUB_REPOSITORY':self.module.CN_RECEIPT_REPO,
             'GITHUB_WORKFLOW':'Official Compass Outcomes','GITHUB_REF':'refs/heads/main',
             'GITHUB_EVENT_NAME':'schedule','CN_EXPERIMENTAL_STRATEGIC_V2':'1'}
        stdout=io.StringIO()
        with mock.patch.dict(os.environ,env,clear=True), \
             mock.patch.object(sys,'argv',['strategic_compass_outcomes.py','--repo-root',str(self.repo),'--now-utc',ISO(self.now)]), \
             mock.patch.object(self.module,'_receipt_documents',side_effect=AssertionError('unexpected API read')) as read, \
             contextlib.redirect_stdout(stdout):
            self.module.main()
        read.assert_not_called()
        expected={'contract':'STRATEGIC_COMPASS_MATURITY_RUN_v1','generated_at_utc':ISO(self.now),'results':[]}
        self.assertEqual(stdout.getvalue(),json.dumps(expected,sort_keys=True)+'\n')

    def test_native_cli_passes_only_injected_pins_to_real_owner_reader(self):
        import contextlib, io, os, sys
        cohort = self.module._receipt_frozen_targets(self.repo, self.comment(), self.now)
        bound = cohort['targets']['BTC']['14']
        binding = self.module.oracle_settlement_binding(cohort, bound)
        due = self.module._oracle_time(binding['target_at_utc'])
        receipt, raw = oracle_owner_fixture(self.module, binding, {'BTCUSDT':100},
                                             due + timedelta(minutes=1))
        key = binding['target_key']
        evidence = self.repo / owner._ORACLE_EVIDENCE_ROOT / (key + '.json')
        evidence.parent.mkdir(parents=True)
        evidence.write_bytes(json.dumps(receipt).encode())
        raw_path = self.repo / owner._ORACLE_RAW_ROOT / key / 'BTCUSDT.json'
        raw_path.parent.mkdir(parents=True)
        raw_path.write_bytes(raw['BTCUSDT'])
        custody = mock.Mock(return_value={
            'binding_sha256':owner.digest(binding), 'admission':receipt['admission'],
            'evidence_bytes_sha256':hashlib.sha256(evidence.read_bytes()).hexdigest(),
            'raw_sha256':{'BTCUSDT':hashlib.sha256(raw_path.read_bytes()).hexdigest()},
        })
        env = {'GITHUB_ACTIONS':'true','GITHUB_REPOSITORY':self.module.CN_RECEIPT_REPO,
               'GITHUB_WORKFLOW':'Official Compass Outcomes','GITHUB_REF':'refs/heads/main',
               'GITHUB_EVENT_NAME':'schedule','CN_EXPERIMENTAL_STRATEGIC_V2':'0',
               'CN_ORACLE_RECEIPT_FOLLOWUP':'1'}

        def run(at, flag, injected=None):
            stdout = io.StringIO()
            with mock.patch.dict(os.environ,{**env,'CN_ORACLE_RECEIPT_FOLLOWUP':flag},clear=True), \
                 mock.patch.object(sys,'argv',['strategic_compass_outcomes.py','--repo-root',str(self.repo),'--now-utc',ISO(at)]), \
                 mock.patch.object(self.module,'_receipt_documents', return_value=[self.comment()]) as discover, \
                 mock.patch('socket.socket.connect',side_effect=AssertionError('unexpected network')), \
                 contextlib.redirect_stdout(stdout):
                self.module.main(authenticated_custody=injected)
            if flag == '0':
                discover.assert_not_called()
            return json.loads(stdout.getvalue()).get('exact_targets_v2', [])

        (self.repo/self.module.ROOT).mkdir(parents=True)
        self.assertEqual(run(due+timedelta(minutes=2),'0',custody),[])
        self.assertEqual(run(due-timedelta(seconds=1),'1',custody),[])
        custody.assert_not_called()
        rows = run(due+timedelta(minutes=2),'1')
        self.assertTrue(all(x['status']=='PENDING_ORIGINAL_SOURCE_ADMISSION' for x in rows))
        self.assertFalse((self.repo/self.module.ROOT/'outcomes').exists())
        rows = run(due+timedelta(minutes=2),'1',custody)
        self.assertEqual([x['storage_status'] for x in rows if x['status']=='MATURED'], ['CREATED'])
        self.assertEqual([x['storage_status'] for x in run(due+timedelta(minutes=2),'1',custody)
                          if x['status']=='MATURED'], ['DUPLICATE_NOOP'])
        outcome, = (self.repo/self.module.ROOT/'outcomes/exact_targets_v2').iterdir()
        before = outcome.read_bytes()
        raw_path.write_bytes(raw_path.read_bytes()+b' ')
        rows = run(due+timedelta(minutes=2),'1',custody)
        self.assertEqual([x['reason'] for x in rows if x['target_key']==key], ['ORACLE_OWNER_CUSTODY_HASH_MISMATCH'])
        self.assertEqual(outcome.read_bytes(), before)

    def test_receipt_to_exact_owner_proof_to_immutable_outcome(self):
        # Full original caller path with fixture-only authenticated owner seam.
        (self.repo/self.module.ROOT).mkdir(parents=True)
        def owner_read(repo, binding, *, as_of):
            if binding['asset'] != 'ETHBTC' or not binding['target_key'].endswith('-14d'):
                return None
            return oracle_owner_fixture(self.module, binding, {'BTCUSDT':100,'ETHUSDT':10},
                self.module._oracle_time(binding['target_at_utc'])+timedelta(minutes=1))
        with mock.patch.object(self.module,'_read_owner_oracle_settlement',side_effect=owner_read):
            rows=self.module.receipt_followup(self.repo,self.now,[self.comment()])
            again=self.module.receipt_followup(self.repo,self.now,[self.comment(),self.comment()])
        self.assertEqual(len(rows),12)
        mature=[x for x in rows if x['status']=='MATURED']
        self.assertEqual(len(mature),1)
        self.assertEqual(mature[0]['actual_close'],.1)
        self.assertEqual(mature[0]['storage_status'],'CREATED')
        self.assertEqual([x['storage_status'] for x in again if x['status']=='MATURED'],['DUPLICATE_NOOP'])
        self.assertEqual(len(list((self.repo/self.module.ROOT/'outcomes/exact_targets_v2').iterdir())),1)

    def test_actual_w50_frozen_source_is_negative_control(self):
        # Actual #1593/7479261407 receipt values and byte-pinned repository
        # freeze, not a synthetic forecast or an actual settlement claim.
        root=Path(__file__).resolve().parents[2]
        relative='05_CYCLE_NAVIGATOR/weekly/2026/W50/CYCLE_NAVIGATOR_FORECAST_FREEZE.json'
        raw=(root/relative).read_bytes()
        digest='7a98628da6c60472dade05dce680714403cad0b41e818f0201e5a7b9a3d0b290'
        self.assertEqual(hashlib.sha256(raw).hexdigest(),digest)
        self.assertNotIn('strategic_forward_path_v2',json.loads(raw))
        proof={**self.proof,'week':'2026-W50','original_issued_at_utc':'2026-12-07T10:31:01Z',
               'cdn_checked_at_utc':'2026-12-07T10:34:14.681000Z','source_freeze_sha256':digest,
               'public_issue_number':37,'site_checkout_sha':'269e92a7f5f351a1186ab8d6ecb9adb10db6417b',
               'pages_run_id':47801159128,'source_to_cdn_sha256':{
                   'data/latest.json':'9c44857030f73b5623d0f04895d52a4c39e18cd05851b959dddd5d9493d1e396',
                   'data/public-freezes/2026/W50/CN37_PUBLIC_FREEZE.json':'528fbb6db96a660c5fdaa8835e89ee176c72e39cf8a017db2995b610bbcfc7a9',
                   'data/publication-lineage.json':'5e599878fbf4f648a1fec306773c3586edf1e0066986d69fa306c60f9b070791'}}
        comment=self.comment(proof,marker='2026-W50',comment_id=7479261407)
        comment['created_at']=comment['updated_at']='2026-12-07T10:34:16Z'
        with mock.patch.object(self.module,'_historical_bytes',return_value=raw) as read, \
             mock.patch.object(self.module,'preview_exact_target',side_effect=AssertionError('legacy publication is not ORACLE')), \
             mock.patch.object(self.module,'_receipt_run',side_effect=AssertionError('legacy candidate not needed')):
            self.assertEqual(self.module.receipt_followup(root,self.now,[comment]),[])
        read.assert_called_once_with(root,proof['site_checkout_sha'],relative)



def oracle_owner_fixture(module, binding, prices, retrieved):
    # Synthetic proof, never a production admission or source receipt.
    target = module._oracle_time(binding['target_at_utc'])
    raw, legs = {}, {}
    for symbol, price in prices.items():
        url, opened = owner.binance_request(symbol, target)
        payload = json.dumps([[int(opened.timestamp()*1000),'1','1','1',str(price),'1',
                              int(target.timestamp()*1000)-1]]).encode()
        raw[symbol] = payload
        obs = owner.parse_binance(payload, symbol, target, opened)
        legs[symbol] = {'source_id':obs['source'],'source_instrument':symbol,
            'source_candle_open_utc':obs['candle_open_utc'],'source_candle_close_utc':obs['candle_close_utc'],
            'source_candle_confirmed':True,'source_request_url':url,
            'source_raw_sha256':hashlib.sha256(payload).hexdigest(),
            'source_raw_bytes':len(payload),'source_retrieved_at_utc':ISO(retrieved)}
    receipt = {'contract':module.ORACLE_EVIDENCE_CONTRACT,'owner_contract':owner.OWNER_CONTRACT,
        'settlement_contract_version':module.ORACLE_SETTLEMENT_CONTRACT,'oracle_binding':copy.deepcopy(binding),
        'admission':{'receipt_id':999,'receipt_sha256':'d'*64},'legs':legs,'authority':owner.AUTHORITY.copy()}
    receipt['evidence_sha256'] = owner.digest(receipt)
    return receipt, raw


class OracleOwnerSettlementTests(unittest.TestCase):
    def setUp(self):
        from scripts.learning import strategic_compass_outcomes as module
        self.module = module
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.repo = Path(self.temp.name)
        (self.repo / module.ROOT).mkdir(parents=True)
        self.bound = bound('ETHBTC')
        self.bound['identity']['public_issue_number'] = 1
        self.bound['forecast'].update(base=.1,bear=.08,bull=.12,flat_baseline=.09)
        identity = self.bound['identity']
        year, week, _ = ISSUE.isocalendar()
        self.cohort = {'receipt_id': 123, 'week': f'{year}-W{week:02d}', 'pages_run_id': 456,
            'site_checkout_sha': '1'*40, 'machine_issue_number': 1, 'public_issue_number': 1,
            'freeze_sha256': identity['freeze_sha256'], 'manifest_sha256': 'c'*64,
            'package_sha256': identity['package_sha256'], 'issued_at_utc': identity['issue_at_utc'],
            'first_verified_at_utc': ISO(ISSUE+timedelta(minutes=3))}
        self.binding = module.oracle_settlement_binding(self.cohort,self.bound)
        self.now = NOW
        self.receipt, self.raw = oracle_owner_fixture(module, self.binding, {'BTCUSDT':100,'ETHUSDT':10}, NOW)

    def proof(self):
        return copy.deepcopy(self.receipt), copy.deepcopy(self.raw)

    def run_target(self, proof):
        with mock.patch.object(self.module,'_read_owner_oracle_settlement',return_value=proof) as read:
            out=self.module.settle_receipt_target(self.repo,self.cohort,self.bound,as_of=self.now)
            read.assert_called_once_with(self.repo,self.binding,as_of=self.now)
        return out

    def rehash(self, receipt):
        receipt['evidence_sha256']=owner.digest({k:v for k,v in receipt.items() if k!='evidence_sha256'})
        return receipt

    def test_owner_missing_is_pending_and_no_write(self):
        self.assertEqual(self.run_target(None)['status'],'PENDING_ORIGINAL_SOURCE_ADMISSION')
        self.assertFalse((self.repo/self.module.ROOT/'outcomes').exists())

    def test_exact_ratio_persist_idempotent(self):
        a=self.run_target(self.proof()); self.assertEqual(a['storage_status'],'CREATED')
        self.assertEqual(a['actual_close'],.1);self.assertEqual(a['model_abs_pct_error'],0)
        p=self.repo/self.module.ROOT/self.bound['identity']['outcome_path']; raw=p.read_bytes();stat=p.stat()
        b=self.run_target(self.proof()); self.assertEqual(b['storage_status'],'DUPLICATE_NOOP')
        self.assertEqual((raw,stat.st_ino,stat.st_mtime_ns),(p.read_bytes(),p.stat().st_ino,p.stat().st_mtime_ns))
        self.assertNotIn('storage_status',json.loads(raw)); self.assertEqual(json.loads(raw)['settlement_evidence_sha256'],self.receipt['evidence_sha256'])

    def test_mismatch_and_tampered_receipt_fail_closed(self):
        for key,value in [('week','2026-W01'),('target_key','other'),('target_at_utc',ISO(T+timedelta(hours=1))),('freeze_sha256','f'*64),('package_sha256','f'*64),('manifest_sha256','f'*64),('forecast_sha256','f'*64),('receipt_id',9)]:
            with self.subTest(key=key):
                r,raw=self.proof();r['oracle_binding'][key]=value
                self.assertEqual(self.run_target((self.rehash(r),raw))['status'],'PENDING_ORIGINAL_SOURCE_ADMISSION')
        r,raw=self.proof();r['evidence_sha256']='f'*64
        self.assertEqual(self.run_target((r,raw))['reason'],'ORACLE_SETTLEMENT_EVIDENCE_HASH_MISMATCH')
        self.assertFalse((self.repo/self.module.ROOT/'outcomes').exists())

    def test_missing_wrong_leg_hash_clock_and_request_fail_closed(self):
        for change in ('missing','direct_cross','wrong_hash','wrong_clock','wrong_request','wrong_instrument','raw_tamper'):
            with self.subTest(change=change):
                r,raw=self.proof()
                if change=='missing':raw.pop('ETHUSDT')
                elif change=='direct_cross':raw['ETHBTC']=raw.pop('ETHUSDT');r['legs']['ETHBTC']=r['legs'].pop('ETHUSDT')
                elif change=='wrong_hash':r['legs']['ETHUSDT']['source_raw_sha256']='f'*64
                elif change=='wrong_clock':r['legs']['ETHUSDT']['source_candle_close_utc']=ISO(T)
                elif change=='wrong_request':r['legs']['ETHUSDT']['source_request_url']=r['legs']['BTCUSDT']['source_request_url']
                elif change=='wrong_instrument':r['legs']['ETHUSDT']['source_instrument']='ETHBTC'
                else:raw['ETHUSDT']=raw['ETHUSDT']+b' '
                self.assertEqual(self.run_target((self.rehash(r),raw))['status'],'PENDING_ORIGINAL_SOURCE_ADMISSION')
        self.assertFalse((self.repo/self.module.ROOT/'outcomes').exists())

    def test_replacement_receipt_cannot_overwrite(self):
        self.assertEqual(self.run_target(self.proof())['storage_status'],'CREATED')
        p=self.repo/self.module.ROOT/self.bound['identity']['outcome_path'];before=p.read_bytes()
        r,raw=self.proof();r['admission']['receipt_id']=1000
        self.assertEqual(self.run_target((self.rehash(r),raw))['status'],'PENDING_ORIGINAL_SOURCE_ADMISSION')
        self.assertEqual(p.read_bytes(),before)

    def test_legacy_contract_or_authority_rejected(self):
        for change in ('legacy','authority','missing_admission'):
            r,raw=self.proof()
            if change=='legacy':r['contract']='FORECAST_SETTLEMENT_EVIDENCE_v1'
            elif change=='authority':r['authority']['portfolio_action']=True
            else:r['admission']={}
            self.assertEqual(self.run_target((self.rehash(r),raw))['status'],'PENDING_ORIGINAL_SOURCE_ADMISSION')
        self.assertFalse((self.repo/self.module.ROOT/'outcomes').exists())

    def test_absent_accessor_fail_closed(self):
        # Simulate the current original owner (no ORACLE accessor) even
        # after a future reviewed extension has landed.
        with mock.patch.object(owner,'read_verified_oracle_settlement',create=True,new=None):
            # A present non-callable is invalid, not source admission.
            with self.assertRaises(TypeError):
                self.module._read_owner_oracle_settlement(self.repo,self.binding,as_of=self.now)
        self.assertEqual(self.run_target(None)['status'],'PENDING_ORIGINAL_SOURCE_ADMISSION')



if __name__ == "__main__":
    unittest.main()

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
            (week/'CYCLE_NAVIGATOR_DELIVERY_POINTER.json').write_text('{}')
            (week/'CYCLE_NAVIGATOR_MACHINE_PACKAGE.json').write_text(json.dumps({'forecast_freeze':{'strategic_forward_path_v2':{}}}))
            with mock.patch('scripts.learning.strategic_compass_outcomes._oracle_bound_week', return_value={'targets':{'BTC':{'14':bound()}}}):
                self.assertEqual(run_exact_targets(repo, NOW, discover=True)[0]['status'], 'PENDING_ORIGINAL_SOURCE_ADMISSION')
                self.assertEqual(run_exact_targets(repo, T-timedelta(seconds=1), discover=True), [])
            self.assertFalse((repo/'04_MARKET_LEARNING').exists())

    def test_legacy_week_no_new_outcome_status(self):
        with tempfile.TemporaryDirectory() as d:
            repo = Path(d)
            week = repo/'05_CYCLE_NAVIGATOR/weekly/2026/W49'
            week.mkdir(parents=True)
            (week/'CYCLE_NAVIGATOR_DELIVERY_POINTER.json').write_text('{}')
            (week/'CYCLE_NAVIGATOR_MACHINE_PACKAGE.json').write_text('{"forecast_freeze":{}}')
            self.assertEqual(run_exact_targets(repo, NOW, discover=True), [])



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


if __name__ == "__main__":
    unittest.main()

from __future__ import annotations

import importlib.util
import hashlib
import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

MODULE_PATH = Path('scripts/api_agent/build_weekly_calibration_context.py')
spec = importlib.util.spec_from_file_location('weekly_ctx', MODULE_PATH)
module = importlib.util.module_from_spec(spec)
assert spec and spec.loader
spec.loader.exec_module(module)


class WeeklyCalibrationContextV4Tests(unittest.TestCase):
    def experiment_fixture(self, root):
        registry = root / 'registry.json'
        registry.write_text(json.dumps({'contract': 'EXPERIMENT_LIFECYCLE_REGISTRY_v1', 'candidates': []}))
        outcomes = root / 'outcomes'
        outcomes.mkdir()
        (root / 'forecasts').mkdir()
        (root / 'evidence').mkdir()
        return registry, outcomes, datetime(2026, 8, 24, tzinfo=timezone.utc), datetime(2026, 8, 31, tzinfo=timezone.utc)

    def bind_outcome(self, root, row):
        forecast = {'contract': 'FROZEN_FORECAST_v1', 'forecast_id': row['forecast_id']}
        (root / 'forecasts' / (row['forecast_id'] + '.json')).write_text(json.dumps(forecast))
        row['forecast_sha256'] = hashlib.sha256(module.canonical(forecast)).hexdigest()
        if row['status'] == 'MATURED':
            evidence = {'contract': 'SYNTHETIC_TEST_EVIDENCE', 'value': 123}
            path = Path('evidence') / (row['forecast_id'] + '.json')
            (root / path).write_text(json.dumps(evidence))
            row['evidence_path'] = str(path)
            row['evidence_sha256'] = hashlib.sha256(module.canonical(evidence)).hexdigest()
        return row

    def load_learning(self, registry, outcomes, start, end):
        return module.load_experiment_learning(registry, outcomes, start, end,
            repo_root=registry.parent, forecast_root=registry.parent / 'forecasts')

    def test_current_and_legacy_outcomes_preserve_censorship_and_utc_window(self):
        with tempfile.TemporaryDirectory() as tmp:
            registry, outcomes, start, end = self.experiment_fixture(Path(tmp))
            rows = [
                {'contract': 'MATURED_OUTCOME_v2', 'forecast_id': 'legacy', 'status': 'CENSORED', 'reason': 'METRIC_UNAVAILABLE', 'created_at_utc': '2026-08-24T00:00:00Z'},
                {'contract': 'MATURED_OUTCOME_v3', 'forecast_id': 'current', 'status': 'MATURED', 'result': 'MISS', 'return_pct': -1., 'created_at_utc': '2026-08-30T23:59:59Z', 'authority': {'portfolio_action': False}},
                {'contract': 'MATURED_OUTCOME_v3', 'forecast_id': 'censored', 'status': 'CENSORED', 'reason': 'METRIC_UNAVAILABLE', 'created_at_utc': '2026-08-24T01:00:00Z'},
                {'contract': 'MATURED_OUTCOME_v3', 'forecast_id': 'end_excluded', 'status': 'CENSORED', 'reason': 'METRIC_UNAVAILABLE', 'created_at_utc': '2026-08-31T00:00:00Z'},
                {'contract': 'MATURED_OUTCOME_v3', 'forecast_id': 'offset_before_start', 'status': 'CENSORED', 'reason': 'METRIC_UNAVAILABLE', 'created_at_utc': '2026-08-24T00:30:00+02:00'},
            ]
            for i, row in enumerate(rows):
                self.bind_outcome(Path(tmp), row)
                (outcomes / f'{i}.json').write_text(json.dumps(row))
            before = {p: p.read_bytes() for p in outcomes.iterdir()}
            data = self.load_learning(registry, outcomes, start, end)
            selected = {x['forecast_id']: x for x in data['new_matured_outcomes']}
            self.assertEqual(set(selected), {'legacy', 'current', 'censored'})
            self.assertIsNone(selected['censored']['return_pct'])
            self.assertEqual(selected['current']['result'], 'MISS')
            self.assertEqual(selected['current']['source_contract'], 'MATURED_OUTCOME_v3')
            self.assertEqual(selected['current']['source_authority'], {'portfolio_action': False})
            self.assertFalse(data['outcome_scoring_performed'])
            self.assertTrue(data['matured_outcome_evidence_available'])
            self.assertEqual(before, {p: p.read_bytes() for p in outcomes.iterdir()})

    def test_invalid_outcomes_are_diagnosed_without_losing_usable_rows(self):
        with tempfile.TemporaryDirectory() as tmp:
            registry, outcomes, start, end = self.experiment_fixture(Path(tmp))
            good = {'contract': 'MATURED_OUTCOME_v3', 'forecast_id': 'good', 'status': 'CENSORED', 'reason': 'METRIC_UNAVAILABLE', 'created_at_utc': '2026-08-25T00:00:00Z'}
            self.bind_outcome(Path(tmp), good)
            for defect in ['truncated', 'wrong_contract', 'contract_type', 'naive_time', 'bad_time', 'not_object', 'nonfinite', 'wrong_status', 'censored_with_score', 'matured_without_return']:
                with self.subTest(defect=defect):
                    for p in outcomes.iterdir(): p.unlink()
                    (outcomes / 'good.json').write_text(json.dumps(good))
                    bad = dict(good)
                    if defect == 'wrong_contract': bad['contract'] = 'UNKNOWN_v9'
                    if defect == 'contract_type': bad['contract'] = []
                    if defect == 'naive_time': bad['created_at_utc'] = '2026-08-25T00:00:00'
                    if defect == 'bad_time': bad['created_at_utc'] = 'invalid'
                    if defect == 'not_object': bad = []
                    if defect == 'nonfinite': bad['return_pct'] = float('nan')
                    if defect == 'wrong_status': bad['status'] = 'UNKNOWN_STATUS'
                    if defect == 'censored_with_score': bad['result'] = 'HIT'
                    if defect == 'matured_without_return': bad.update(status='MATURED', result='HIT')
                    (outcomes / 'bad.json').write_text('{' if defect == 'truncated' else json.dumps(bad))
                    data = self.load_learning(registry, outcomes, start, end)
                    self.assertEqual([x['forecast_id'] for x in data['new_matured_outcomes']], ['good'])
                    self.assertFalse(data['matured_outcome_evidence_available'])
                    self.assertTrue(data['outcome_ingestion_diagnostics'])
                    self.assertTrue(data['outcome_ingestion_diagnostics'][0]['path'].endswith('bad.json'))

    def test_matured_outcome_requires_matching_source_bindings(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            registry, outcomes, start, end = self.experiment_fixture(root)
            good = {'contract': 'MATURED_OUTCOME_v3', 'forecast_id': 'bound', 'status': 'MATURED',
                    'result': 'HIT', 'return_pct': 1.0, 'created_at_utc': '2026-08-25T00:00:00Z'}
            for defect in ('missing_forecast_hash', 'missing_evidence_path', 'missing_evidence_hash',
                           'stale_forecast_hash', 'stale_evidence_hash', 'revised_evidence_file',
                           'mutable_latest', 'outside_repository'):
                with self.subTest(defect=defect):
                    row = self.bind_outcome(root, dict(good))
                    if defect.startswith('missing_'):
                        row.pop({'missing_forecast_hash': 'forecast_sha256', 'missing_evidence_path': 'evidence_path',
                                 'missing_evidence_hash': 'evidence_sha256'}[defect])
                    if defect == 'stale_forecast_hash': row['forecast_sha256'] = '0' * 64
                    if defect == 'stale_evidence_hash': row['evidence_sha256'] = '0' * 64
                    if defect == 'revised_evidence_file': (root / row['evidence_path']).write_text('{"revision":2}')
                    if defect == 'mutable_latest': row['evidence_path'] = 'evidence/LATEST.json'
                    if defect == 'outside_repository': row['evidence_path'] = '../outside.json'
                    path = outcomes / 'outcome.json'
                    path.write_text(json.dumps(row))
                    before = path.read_bytes()
                    data = self.load_learning(registry, outcomes, start, end)
                    self.assertEqual(data['new_matured_outcomes'], [])
                    self.assertFalse(data['matured_outcome_evidence_available'])
                    self.assertTrue(data['outcome_ingestion_diagnostics'])
                    self.assertEqual(path.read_bytes(), before)

    def test_unreadable_outcome_directory_is_not_confirmed_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            registry, outcomes, start, end = self.experiment_fixture(Path(tmp))
            def denied_walk(root, onerror):
                onerror(PermissionError(13, 'denied', str(root)))
                return iter(())
            with patch.object(module.os, 'walk', side_effect=denied_walk):
                data = module.load_experiment_learning(registry, outcomes, start, end)
            self.assertFalse(data['matured_outcome_evidence_available'])
            self.assertEqual(data['outcome_ingestion_diagnostics'][0]['reason'], 'OUTCOME_DIRECTORY_UNREADABLE')

    def test_missing_outcome_root_is_not_a_confirmed_empty_interval(self):
        with tempfile.TemporaryDirectory() as tmp:
            registry, outcomes, start, end = self.experiment_fixture(Path(tmp))
            empty = module.load_experiment_learning(registry, outcomes, start, end)
            self.assertEqual(empty['new_matured_outcomes'], [])
            self.assertTrue(empty['matured_outcome_evidence_available'])
            outcomes.rmdir()
            missing = module.load_experiment_learning(registry, outcomes, start, end)
            self.assertIsNone(missing['new_matured_outcomes'])
            self.assertFalse(missing['matured_outcome_evidence_available'])

    def test_created_unix_is_supported(self):
        stamp = 1785845400
        result = module.find_time({}, {'created_unix': stamp})
        self.assertEqual(result, datetime.fromtimestamp(stamp, timezone.utc))

    def test_legacy_context_is_non_binding(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            legacy = root / 'legacy'
            (legacy / '02_HYPOTHESIS_REGISTRY').mkdir(parents=True)
            (legacy / '05_NEW_SYSTEM_CROSSWALK').mkdir(parents=True)
            row = {
                'legacy_observation_id': 'LKO-TEST-001',
                'topic': 'PULLBACK_WARNING',
                'claim': 'Test hypothesis for weekly review.',
                'sensors': ['breadth_change'],
                'horizon_claimed': '5_days',
                'legacy_ruling': 'PLAUSIBLE_NOT_PROVEN',
                'canonical_evidence': False,
            }
            (legacy / '02_HYPOTHESIS_REGISTRY/ACTIVE_LEGACY_HYPOTHESES.jsonl').write_text(json.dumps(row) + '\n')
            (legacy / '05_NEW_SYSTEM_CROSSWALK/PROSPECTIVE_VALIDATION_QUEUE.json').write_text(json.dumps({'queue': [{'hypothesis_id': 'LKO-TEST-001', 'target_event': 'PULLBACK', 'priority': 'P0', 'current_status': 'WAITING_FOR_PROSPECTIVE_MATCH'}]}))
            context = module.load_legacy_context(legacy)
            self.assertEqual(context['status'], 'AVAILABLE_RESEARCH_ONLY')
            self.assertFalse(context['canonical_evidence'])
            self.assertFalse(context['validation_queue'][0]['candidate_freeze_allowed'])
            self.assertFalse(context['validation_queue'][0]['automatic_promotion'])

    def test_weekly_context_binds_final_168h_close_separately_from_enriched_gap(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            capture = root / '03_DAILY_CAPTURE_LOGS'
            weekly = capture / 'weekly'
            (weekly / '2026/W32').mkdir(parents=True)
            pointer = {
                'contract': 'LATEST_WEEKLY_CALIBRATION_POINTER_v3',
                'iso_year': 2026,
                'iso_week': 32,
                'path': 'weekly/2026/W32.json',
                'sequence_facts_path': 'weekly/2026/W32/WEEKLY_SEQUENCE_FACTS.json',
                'readiness': 'DEGRADED',
                'hourly_rows': 40,
                'missing_hour_count': 128,
            }
            (weekly / 'LATEST_WEEKLY_CALIBRATION.json').write_text(json.dumps(pointer))
            (weekly / '2026/W32.json').write_text(json.dumps({'contract': 'WEEKLY_CAPTURE_PACK_v2', 'hourly_rows': 40}))
            (weekly / '2026/W32/WEEKLY_SEQUENCE_FACTS.json').write_text(json.dumps({'gap_diagnostics': {'observed_hours': 40, 'missing_hour_count': 128}}))
            symbols = {
                asset: {'hour_count': 168, 'weekly_open': 1.0, 'weekly_high': 2.0, 'weekly_low': 0.5, 'weekly_close': 1.5}
                for asset in ('BTCUSDT', 'ETHUSDT', 'ETHBTC')
            }
            preflight = {
                'packet': {'status': 'FULL_MASTER_MONDAY_INPUT'},
                'quality': {'required_capabilities': {'final_completed_iso_week_BTC_ETH_ETHBTC_available': True}},
                'settled_week': {
                    'contract': 'WEEKLY_MARKET_CLOSE_PACKAGE_v3',
                    'final': True,
                    'close_mode': 'FINAL_COMPLETED_ISO_WEEK',
                    'completeness': 'COMPLETE',
                    'symbols': symbols,
                },
                'missing': [{'field': 'weekly_v2_2_enriched_sequence', 'blocking_level': 'CONFIDENCE_REDUCING'}],
                'package_sha256': 'abc',
            }
            preflight_path = root / 'MASTER_MONDAY_GAP_FILL_PACKAGE.json'
            preflight_path.write_text(json.dumps(preflight))
            value = module.load_weekly_owned_context(weekly / 'LATEST_WEEKLY_CALIBRATION.json', capture, preflight_path)
            self.assertTrue(value['master_monday_preflight']['final_168h_market_close_available'])
            self.assertEqual(value['weekly_sequence_facts']['gap_diagnostics']['missing_hour_count'], 128)
            self.assertEqual(value['master_monday_preflight']['settled_week']['symbols']['BTCUSDT']['hour_count'], 168)
            self.assertEqual(value['weekly_capture_pointer']['readiness'], 'DEGRADED')


    def test_compass_learning_builds_outcome_blind_shadow_official_pairs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            official_root = root / '04_MARKET_LEARNING/handlekompas/official/outcomes/2026/10/01'
            shadow_root = root / '04_MARKET_LEARNING/handlekompas/shadow_v2/outcomes/2026/10/01'
            official_root.mkdir(parents=True)
            shadow_root.mkdir(parents=True)
            realized = {
                'btc_return_pct': -0.2,
                'eth_return_pct': -0.3,
                'ethbtc_return_pct': -0.1,
                'btc_mfe_pct': 0.2,
                'btc_mae_pct': -0.8,
                'eth_mfe_pct': 0.4,
                'eth_mae_pct': -1.1,
            }
            official = {
                'contract': 'OFFICIAL_DAILY_COMPASS_OUTCOME_v1',
                'scoring_contract': 'OFFICIAL_DAILY_COMPASS_SCORING_v3',
                'compass_id': 'CMP-test',
                'outcome_sha256': 'a' * 64,
                'forecast_path': '04_MARKET_LEARNING/handlekompas/official/daily/2026/10/01/CMP-test.json',
                'issued_at_utc': '2026-10-01T05:42:00Z',
                'horizon': '12h',
                'target_at_utc': '2026-10-01T17:00:00Z',
                'target_observation_at_utc': '2026-10-01T16:00:00Z',
                'target_observation_open_at_utc': '2026-10-01T15:00:00Z',
                'target_source_window_end_utc': '2026-10-01T17:00:00Z',
                'matured_at_utc': '2026-10-01T17:30:00Z',
                'time_basis': {
                    'status': 'PASS',
                    'start_reference_at_utc': '2026-10-01T05:00:00Z',
                    'nominal_horizon_hours': 12,
                    'effective_window_hours': 11,
                    'window_deviation_hours': 1,
                    'endpoint_semantics': 'HOURLY_CLOSE_TIME_NEAREST_TO_REFERENCE_PLUS_HORIZON',
                    'source_window_end_semantics': 'COLLECTION_BOUNDARY_NOT_CANDLE_CLOSE',
                    'source_first_knowledge_status': 'UNKNOWN_NOT_PROVEN_BY_BATCH_END',
                },
                'realized': realized,
                'direction_accuracy': {
                    'btc': {'result': 'ABSTAINED', 'predicted': 'UNAVAILABLE'},
                    'eth': {'result': 'ABSTAINED', 'predicted': 'UNAVAILABLE'},
                },
                'baselines': {'persistence': {'status': 'SCORED', 'correct': False}},
            }
            shadow = {
                'contract': 'SHADOW_COMPASS_V2_OUTCOME_v1',
                'scoring_contract': 'SHADOW_COMPASS_V2_SCORING_v3',
                'forecast_id': 'SCV2-test',
                'outcome_sha256': 'b' * 64,
                'forecast_path': '04_MARKET_LEARNING/handlekompas/shadow_v2/forecasts/2026/10/01/SCV2-test.json',
                'model_id': 'gpt-6.1-sol',
                'reasoner_version': 'test',
                'issued_at_utc': '2026-10-01T06:12:00Z',
                'horizon': '12h',
                'target_at_utc': '2026-10-01T17:00:00Z',
                'target_observation_at_utc': '2026-10-01T16:00:00Z',
                'target_observation_open_at_utc': '2026-10-01T15:00:00Z',
                'target_source_window_end_utc': '2026-10-01T17:00:00Z',
                'matured_at_utc': '2026-10-01T17:30:00Z',
                'time_basis': {
                    'status': 'PASS',
                    'start_reference_at_utc': '2026-10-01T05:00:00Z',
                    'nominal_horizon_hours': 12,
                    'effective_window_hours': 11,
                    'window_deviation_hours': 1,
                    'endpoint_semantics': 'HOURLY_CLOSE_TIME_NEAREST_TO_REFERENCE_PLUS_HORIZON',
                    'source_window_end_semantics': 'COLLECTION_BOUNDARY_NOT_CANDLE_CLOSE',
                    'source_first_knowledge_status': 'UNKNOWN_NOT_PROVEN_BY_BATCH_END',
                },
                'realized': realized,
                'direction_accuracy': {
                    'btc': {'result': 'CORRECT', 'predicted': 'DOWN'},
                    'eth': {'result': 'CORRECT', 'predicted': 'DOWN'},
                },
                'baselines': {'persistence': {'status': 'SCORED', 'correct': False}},
                'frozen_forecast': {'direction': 'DOWN'},
                'comparison_metadata': {'official_comparison_eligible': True},
            }
            def seal(doc):
                unsealed = {k: v for k, v in doc.items() if k != 'outcome_sha256'}
                body = json.dumps(unsealed, sort_keys=True, separators=(',', ':'), ensure_ascii=False) + '\n'
                return {**unsealed, 'outcome_sha256': hashlib.sha256(body.encode()).hexdigest()}

            (official_root / 'CMP-test_12h.json').write_text(json.dumps(seal(official)))
            (shadow_root / 'SCV2-test_12h.json').write_text(json.dumps(seal(shadow)))
            start = datetime(2026, 10, 1, 0, 0, tzinfo=timezone.utc)
            end = datetime(2026, 10, 2, 0, 0, tzinfo=timezone.utc)
            data = module.load_compass_learning(root, start, end)
            self.assertEqual(data['shadow_official_pair_count'], 1)
            self.assertEqual(data['tactical_outcomes'][0]['matured_at_utc'], '2026-10-01T17:30:00Z')
            self.assertEqual(data['shadow_v2_outcomes'][0]['matured_at_utc'], '2026-10-01T17:30:00Z')
            self.assertEqual(data['tactical_outcomes'][0]['scoring_contract'], 'OFFICIAL_DAILY_COMPASS_SCORING_v3')
            self.assertEqual(data['shadow_v2_outcomes'][0]['scoring_contract'], 'SHADOW_COMPASS_V2_SCORING_v3')
            self.assertEqual(data['shadow_official_comparison']['quarantined_pair_count'], 0)
            pair = data['shadow_official_comparison']['pairs'][0]
            self.assertEqual(pair['shadow_forecast_id'], 'SCV2-test')
            self.assertEqual(pair['official_compass_id'], 'CMP-test')
            self.assertEqual(pair['integrity']['status'], 'PASS')
            self.assertFalse(pair['integrity']['selection_used_outcome_correctness'])
            self.assertEqual(
                pair['asset_comparisons']['btc']['comparison_state'],
                'SHADOW_CORRECT_OFFICIAL_ABSTAINED',
            )


    def test_compass_freeze_uses_typed_utc_with_no_silent_truncation(self):
        for bad in (True, 123, None, '2026-12-26T13:57:22.0000009Z', '2026-12-26T13:57:22'):
            with self.assertRaises(ValueError):
                module.compass_utc(bad)
        self.assertEqual(module.compass_utc('2026-12-21T02:00:29.299073Z').microsecond, 299073)

    def test_compass_copy_cannot_change_count_or_path(self):
        for lane in ('official', 'shadow_v2'):
            with self.subTest(lane=lane), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                path, start, end, key = self.write_sample(root, lane)
                original = module.load_compass_learning(root, start, end)
                self.assertEqual(len(original[key]), 1)
                for prefix in ('0-', 'z-'):
                    path.with_name(prefix + path.name).write_bytes(path.read_bytes())
                seen = module.load_compass_learning(root, start, end)
                self.assertEqual(seen[key], original[key])
                self.assertEqual([x['reason'] for x in seen['diagnostics']], ['OUTCOME_PATH_MISMATCH'] * 2)

    @staticmethod
    def write_sample(root, lane, **changes):
        live = lane == 'official'
        ident = 'CMP-example' if live else 'SCV2-example'
        source = 'daily' if live else 'forecasts'
        base = Path('04_MARKET_LEARNING/handlekompas') / lane
        path = root / base / 'outcomes/2026/12/23' / (ident + '_72h.json')
        path.parent.mkdir(parents=True, exist_ok=True)
        doc = {
            'contract': 'OFFICIAL_DAILY_COMPASS_OUTCOME_v1' if live else 'SHADOW_COMPASS_V2_OUTCOME_v1',
            ('compass_id' if live else 'forecast_id'): ident, 'horizon': '72h',
            'forecast_path': (base / source / '2026/12/23' / (ident + '.json')).as_posix(),
            'issued_at_utc': '2026-12-23T13:29:32Z', 'target_observation_at_utc': '2026-12-26T13:00:00Z',
            'matured_at_utc': '2026-12-26T13:57:21Z', 'note': 'prøve', **changes,
        }
        raw = json.dumps(doc, sort_keys=True, separators=(',', ':'), ensure_ascii=False) + '\n'
        doc['outcome_sha256'] = hashlib.sha256(raw.encode()).hexdigest()
        path.write_text(json.dumps(doc))
        return path, module.ts('2026-12-20T23:00:00Z'), module.ts('2026-12-26T14:00:00Z'), (
            'tactical_outcomes' if live else 'shadow_v2_outcomes')

    def test_compass_conflict_is_not_resolved_by_path_order(self):
        for lane in ('official', 'shadow_v2'):
            with self.subTest(lane=lane), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                path, start, end, key = self.write_sample(root, lane)
                freeze = module.ts('2026-12-26T14:00:00Z')
                doc = json.loads(path.read_text())
                other = path.parent.parent / '22' / path.name
                other.parent.mkdir()
                doc.pop('outcome_sha256')
                doc['issued_at_utc'] = '2026-12-22T13:29:32Z'
                doc['forecast_path'] = doc['forecast_path'].replace('/23/', '/22/')
                doc['target_observation_at_utc'] = '2026-12-25T13:00:00Z'
                raw = json.dumps(doc, sort_keys=True, separators=(',', ':'), ensure_ascii=False) + '\n'
                doc['outcome_sha256'] = hashlib.sha256(raw.encode()).hexdigest()
                other.write_text(json.dumps(doc))
                seen = module.load_compass_learning(root, start, end, frozen_at=freeze)
                self.assertEqual(seen[key], [])
                self.assertEqual([x['reason'] for x in seen['diagnostics']], ['OUTCOME_ID_CONFLICT'] * 2)

    def test_compass_observation_window_is_distinct_from_freeze(self):
        for lane in ('official', 'shadow_v2'):
            with self.subTest(lane=lane), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                path, start, end, key = self.write_sample(root, lane)
                self.assertEqual(len(module.load_compass_learning(root, start, end)[key]), 1)
                for stamp, count in [('13:57:20', 0), ('13:57:21', 1), ('13:57:22', 1)]:
                    read = module.load_compass_learning(root, start, end, frozen_at=module.ts('2026-12-26T'+stamp+'Z'))
                    self.assertEqual(len(read[key]), count)
                late = module.ts('2026-12-27T00:00:00Z')
                before = module.ts('2026-12-26T13:00:00Z')
                at_maturity = module.ts('2026-12-26T13:57:21Z')
                self.assertEqual(module.load_compass_learning(root, start, at_maturity, frozen_at=late)[key], [])
                just_after = module.ts('2026-12-26T13:57:21.000001Z')
                self.assertEqual(len(module.load_compass_learning(root, start, just_after, frozen_at=late)[key]), 1)
                self.assertEqual(module.load_compass_learning(root, start, before, frozen_at=late)[key], [])
                for k, v in [('matured_at_utc', None), ('matured_at_utc', '2026-12-26T12:59:59Z'),
                             ('matured_at_utc', '2026-12-26T13:00:00'), ('matured_at_utc', True),
                             ('target_observation_at_utc', None), ('forecast_path', 'wrong-asset.json'),
                             ('matured_at_utc', '2026-12-26T13:57:21.0000009Z'), ('time_basis', ['bad']),
                             ('issued_at_utc', 1798032572), ('target_observation_at_utc', 1798290000),
                             ('matured_at_utc', 1798293441)]:
                    self.write_sample(root, lane, **{k: v})
                    seen = module.load_compass_learning(root, start, end, frozen_at=late)
                    self.assertEqual(seen[key], [], (lane, k, v))
                    self.assertEqual(len(seen['diagnostics']), 1)
                self.write_sample(root, lane)
                path.write_bytes(path.read_bytes().replace(b'13:57:21', b'13:00:01'))
                self.assertEqual(module.load_compass_learning(root, start, end, frozen_at=late)[key], [])


    def test_latest_range_score_exact_week(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / '05_CYCLE_NAVIGATOR/LATEST_RANGE_SCORE.json'
            path.parent.mkdir()
            self.assertEqual(module.load_latest_range_score(root, 2026, 52)['status'], 'UNAVAILABLE')
            valid = {'contract': 'CN_LATEST_RANGE_SCORE_POINTER_v1', 'forecast_week': '2026-W39', 'price_range_score': 99}
            path.write_text(json.dumps(valid))
            self.assertEqual(module.load_latest_range_score(root, 2026, 52), {
                'status': 'WEEK_MISMATCH', 'expected_forecast_week': '2026-W52', 'pointer_forecast_week': '2026-W39'})
            self.assertEqual(module.load_latest_range_score(root, 2026, 39), valid)
            for malformed in ([], {'contract': 'OTHER', 'forecast_week': '2026-W52'}, {'contract': valid['contract']}):
                path.write_text(json.dumps(malformed))
                self.assertNotIn('price_range_score', module.load_latest_range_score(root, 2026, 52))
            path.write_text('{')
            self.assertEqual(module.load_latest_range_score(root, 2026, 52)['status'], 'UNAVAILABLE')


if __name__ == '__main__':
    unittest.main()

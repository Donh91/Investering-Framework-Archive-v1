import csv
import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from scripts.learning import compass_outcomes as outcome


class OutcomeEndpointRegressionTests(unittest.TestCase):
    fields = ['timestamp_utc', 'source_window_end_utc', 'spot_status', 'btc_close', 'eth_close', 'ethbtc_close']
    now = datetime(2026, 12, 17, 2, tzinfo=timezone.utc)

    def settle(self, observations, issued='2026-12-16T12:00:00Z', existing=None):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            freeze = root / 'freeze.json'
            raw = {'contract': 'OFFICIAL_DAILY_COMPASS_v1', 'compass_id': 'CMP-20261216-fixture',
                   'compass_sha256': 'fixture', 'issued_at_utc': issued,
                   'scoring_contract': outcome.SCORING_CONTRACT,
                   'market_reference': {'btc_usdt': 100, 'eth_usdt': 50, 'ethbtc': 0.5,
                                        'observation_open_utc': '2026-12-16T11:00:00Z'},
                   'horizons': {'NEXT_12H': {'expected_direction': 'DOWN', 'action_posture': 'HOLD'}},
                   'evidence_snapshot': {'selected_features': []}}
            freeze.write_text(json.dumps(raw))
            original = freeze.read_bytes()
            output = root / outcome.DEFAULT_ROOT / 'outcomes/2026/12/16/CMP-20261216-fixture_12h.json'
            if existing is not None:
                output.parent.mkdir(parents=True)
                output.write_bytes(existing)
            for day in {r[0][:10] for r in observations}:
                path = root / outcome.HOURLY_ROOT / day[:4] / day[5:7] / f'{day}.csv'
                path.parent.mkdir(parents=True, exist_ok=True)
                with path.open('w', newline='') as f:
                    writer = csv.writer(f)
                    writer.writerow(self.fields)
                    writer.writerows(r for r in observations if r[0][:10] == day)
            receipt = outcome.mature_one(root, freeze, '12h', self.now, outcome.DEFAULT_ROOT)
            self.assertEqual(freeze.read_bytes(), original)
            return receipt, output.read_bytes() if output.exists() else None

    def row(self, hour='23', day='16', status='PASS', btc='95', eth='47', pair='0.4947'):
        stamp = f'2026-12-{day}T{hour}:00:00Z'
        close = (outcome.parse_utc(stamp) + outcome.HOURLY_CLOSE_OFFSET).isoformat().replace('+00:00', 'Z')
        return (stamp, close, status, btc, eth, pair)

    def test_exact_valid_target(self):
        result, raw = self.settle([self.row()])
        self.assertEqual(result['status'], 'MATURED')
        value = json.loads(raw)
        self.assertEqual(value['direction_accuracy']['btc']['result'], 'CORRECT')
        self.assertEqual(value['target_observation_at_utc'], '2026-12-17T00:00:00Z')
        self.assertEqual(value['outcome_sha256'], outcome.sha256(outcome.canon({k:v for k,v in value.items() if k != 'outcome_sha256'})))

    def test_rejected_health_never_writes_outcome(self):
        result, raw = self.settle([self.row(status='FAIL')])
        self.assertEqual(result['status'], 'PENDING_TARGET_EVIDENCE')
        self.assertIsNone(raw)

    def test_duplicate_target_never_writes_outcome(self):
        result, raw = self.settle([self.row(), self.row(btc='110')])
        self.assertEqual(result['status'], 'PENDING_TARGET_EVIDENCE')
        self.assertIsNone(raw)

    def test_invalid_asset_does_not_prevent_valid_asset_result(self):
        result, raw = self.settle([self.row(btc='inf')])
        self.assertEqual(result['status'], 'MATURED')
        value = json.loads(raw)
        self.assertIsNone(value['realized']['btc_return_pct'])
        self.assertEqual(value['direction_accuracy']['btc']['result'], 'UNAVAILABLE')
        self.assertEqual(value['direction_accuracy']['eth']['result'], 'CORRECT')

    def test_selected_target_must_be_strictly_after_issue(self):
        for issued in ('2026-12-16T23:00:00Z', '2026-12-16T23:59:00Z'):
            with self.subTest(issued=issued):
                result, raw = self.settle([self.row(hour='22')], issued=issued)
                self.assertEqual(result['status'], 'PENDING_TARGET_EVIDENCE')
                self.assertIsNone(raw)

    def test_postissue_neighbor_selected_when_closer_preissue_exists(self):
        result, raw = self.settle([self.row(hour='22'), self.row(hour='00', day='17', btc='110')], issued='2026-12-16T23:30:00Z')
        self.assertEqual(result['status'], 'MATURED')
        value = json.loads(raw)
        self.assertEqual(value['target_observation_at_utc'], '2026-12-17T01:00:00Z')
        self.assertEqual(value['direction_accuracy']['btc']['result'], 'INCORRECT')

    def test_prior_close_after_issue_is_still_eligible(self):
        result, raw = self.settle([self.row(hour='22')], issued='2026-12-16T22:59:00Z')
        self.assertEqual(result['status'], 'MATURED')
        self.assertEqual(json.loads(raw)['target_observation_at_utc'], '2026-12-16T23:00:00Z')

    def test_existing_outcome_unchanged(self):
        result, raw = self.settle([self.row(status='FAIL')], existing=b'{"immutable":true}\n')
        self.assertEqual(result['status'], 'ALREADY_MATURED')
        self.assertEqual(raw, b'{"immutable":true}\n')

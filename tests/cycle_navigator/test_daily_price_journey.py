from __future__ import annotations

import copy
import json
import tempfile
import unittest
from pathlib import Path
from datetime import datetime, timedelta, timezone

import pytest
from scripts.cycle_navigator.daily_price_journey import CONTRACT, COPY_CONTRACT, validate_daily_path, validated_public_copy, daily_path_issue_summary, DAILY_RANGE_CONTRACT, validate_daily_range_plan, daily_range_plan_schema, daily_product_acceptance
from scripts.cycle_navigator.build_public_live_precision import LEDGER, daily_observations, load_range_rows


def forecast():
    freeze = {'btc_range_low': 80, 'btc_range_high': 120, 'eth_range_low': 80, 'eth_range_high': 120}
    path = {'contract': CONTRACT, 'forecast_week': '2026-W41', **{a: {'status': 'PUBLISHED', 'reason': 'Evidence-supported daily scenario', 'points': [{'day': i, 'low': 90, 'high': 115, 'expected_close': 99+i} for i in range(1, 8)]} for a in ('BTC', 'ETH')}}
    return freeze, path


def test_valid_forecast_is_not_mutated_and_legacy_is_compatible():
    freeze, path = forecast(); before = copy.deepcopy((freeze, path))
    assert validate_daily_path(path, freeze, 2026, 41) == path
    assert (freeze, path) == before
    assert validate_daily_path(None, freeze, 2026, 41) is None


@pytest.mark.parametrize('defect', ['week', 'order', 'missing_day', 'outside_range', 'nan', 'boolean', 'unsupported'])
def test_forecast_cannot_publish_wrong_dates_or_invented_bounds(defect):
    freeze, path = forecast()
    if defect == 'week': path['forecast_week'] = '2026-W40'
    elif defect == 'order': path['BTC']['points'][2]['day'] = 4
    elif defect == 'missing_day': path['BTC']['points'].pop()
    elif defect == 'outside_range': path['BTC']['points'][0]['high'] = 130
    elif defect == 'nan': path['BTC']['points'][0]['expected_close'] = float('nan')
    elif defect == 'boolean': path['BTC']['points'][0]['expected_close'] = True
    else: path['BTC']['status'] = 'UNAVAILABLE'
    with pytest.raises(ValueError): validate_daily_path(path, freeze, 2026, 41)



def test_daily_path_issuance_summary_partial_and_full_fail_closed():
    freeze, path = forecast()
    full = daily_path_issue_summary(path, freeze, 2026, 41)
    assert full['contract'] == 'CN_DAILY_PATH_ISSUANCE_READBACK_v1'
    assert full['status'] == 'PUBLISHED_BOTH'
    assert full['assets']['BTC']['point_count'] == 7
    assert full['assets']['ETH']['point_count'] == 7
    assert full['scoring_authority'] is False
    assert full['portfolio_execution'] is False
    assert 'expected_close' not in full
    assert 'points' not in full
    path['ETH'] = {'status':'UNAVAILABLE','reason':'Insufficient evidence','points':[]}
    partial = daily_path_issue_summary(path, freeze, 2026, 41)
    assert partial['status'] == 'PARTIAL'
    assert partial['assets']['BTC']['point_count'] == 7
    assert partial['assets']['ETH']['point_count'] == 0
    path['BTC'] = {'status':'UNAVAILABLE','reason':'Insufficient evidence','points':[]}
    assert daily_path_issue_summary(path, freeze, 2026, 41)['status'] == 'UNAVAILABLE'


@pytest.mark.parametrize('bad', ['week','six','range'])
def test_daily_path_issuance_summary_rejects_unverified_source(bad):
    freeze, path = forecast()
    if bad == 'week': path['forecast_week'] = '2026-W40'
    if bad == 'six': path['BTC']['points'].pop()
    if bad == 'range': path['BTC']['points'][0]['expected_close'] = 1000
    with pytest.raises(ValueError):
        daily_path_issue_summary(path, freeze, 2026, 41)


def observations(hours=24):
    monday = datetime(2026, 10, 5, tzinfo=timezone.utc)
    return [{'timestamp_utc': (monday+timedelta(hours=i)).isoformat(), **{a+'_'+key: str(v) for a in ('btc', 'eth') for key, v in [('low', 99), ('high', 110), ('close', 100+i/10)]}} for i in range(hours)]


def test_daily_actuals_deduplicate_and_stop_at_closed_source_hour():
    rows = observations(); rows.append(rows[3].copy())
    actual = daily_observations(rows, 2026, 41, now=datetime(2026, 10, 5, 12, 30, tzinfo=timezone.utc))
    assert actual['BTC'][0]['observed_hours'] == 12
    assert actual['BTC'][0]['close'] == 101.1
    assert actual['BTC'][0]['status'] == 'LIVE'
    assert actual['BTC'][1]['close'] is None
    assert actual['observed_through_utc'] == '2026-10-05T12:00:00Z'


def test_daily_gap_and_missing_price_are_unplotted_not_backfilled():
    rows = observations(); del rows[7]
    actual = daily_observations(rows, 2026, 41, now=datetime(2026, 10, 6, tzinfo=timezone.utc))
    assert actual['BTC'][0]['status'] == 'GAP'
    assert actual['BTC'][0]['close'] is None
    rows = observations(); rows[7]['btc_close'] = 'NaN'
    actual = daily_observations(rows, 2026, 41, now=datetime(2026, 10, 6, tzinfo=timezone.utc))
    assert actual['BTC'][0]['close'] is None
    assert actual['ETH'][0]['status'] == 'COMPLETE'


def protection_copy():
    return {'pullback_risk_state': 'BUILDING', 'pullback_class': 'ORDINARY_RETEST', 'public_explanation': {'contract': COPY_CONTRACT, 'summary': 'A routine retest is possible; a deep decline is not confirmed.', 'watch_for': 'Watch whether strength survives the next retest.', 'weakens_if': 'The warning weakens if participation and relative strength recover.', 'onset_start_day': 3, 'onset_end_day': 7}}


def test_llm_public_filter_binds_state_and_calendar_without_action_authority():
    p = protection_copy(); before = copy.deepcopy(p)
    value = validated_public_copy(p, 2026, 41)
    assert value['onset_start_utc'] == '2026-10-07T00:00:00Z'
    assert value['onset_end_utc'] == '2026-10-12T00:00:00Z'
    assert value['risk_state'] == 'BUILDING'
    assert value['action_authority'] is False
    assert p == before


@pytest.mark.parametrize('text', ['Sell now and rebuy lower', 'A guaranteed rebound', 'A 90% probability', 'The internal shadow score changed'])
def test_public_filter_rejects_new_actions_numbers_and_internal_jargon(text):
    p = protection_copy(); p['public_explanation']['summary'] = text
    assert validated_public_copy(p, 2026, 41) is None

def test_prospective_daily_range_plan_seven_days_and_fail_closed():
    freeze, _ = forecast()
    item = {'status': 'PUBLISHED', 'reason': 'Evidenced research',
            'points': [{'day': day, 'low': 89.0, 'high': 111.0,
                        'why': 'Prospective context and observable market inputs',
                        'invalidate_if': 'Weekly key support fails'} for day in range(1, 8)]}
    plan = {'contract': DAILY_RANGE_CONTRACT, 'forecast_week': '2026-W41',
            'BTC': copy.deepcopy(item), 'ETH': copy.deepcopy(item)}
    assert validate_daily_range_plan(plan, freeze, 2026, 41) == plan
    assert validate_daily_range_plan(None, freeze, 2026, 40) is None
    assert daily_range_plan_schema()['properties']['BTC']['properties']['points']['maxItems'] == 7
    plan['ETH'] = {'status':'UNAVAILABLE','reason':'No safe daily timing','points':[]}
    assert validate_daily_range_plan(plan, freeze, 2026, 41) == plan
    plan['BTC']['points'][3]['high'] = 121.0
    with pytest.raises(ValueError, match='daily_range_outside_frozen_week'):
        validate_daily_range_plan(plan, freeze, 2026, 41)
    plan['BTC']['points'][3]['high'] = 111.0
    plan['BTC']['points'][2]['why'] = ''
    with pytest.raises(ValueError, match='daily_range_explanation_missing'):
        validate_daily_range_plan(plan, freeze, 2026, 41)


def test_original_monday_complete_product_requires_fourteen_closes_and_fourteen_daily_ranges():
    freeze, path = forecast()
    dayrange = lambda: {
        'status': 'PUBLISHED', 'reason': 'Prospectively tested conditional ranges',
        'points': [{'day': day, 'low': 90, 'high': 115,
                    'why': 'Prior week range and volatility context',
                    'invalidate_if': 'Weekly evidence ceases to hold'}
                   for day in range(1, 8)]
    }
    freeze['daily_price_path'] = path
    freeze['daily_range_plan'] = {'contract': DAILY_RANGE_CONTRACT,
        'forecast_week': '2026-W41',
        'BTC': dayrange(), 'ETH': dayrange()}
    freeze['price_quote'] = {'BTC': 'USDT', 'ETH': 'USDT'}
    monday = datetime(2026, 10, 5, 9, 0, tzinfo=timezone.utc)
    full = daily_product_acceptance(freeze, 2026, 41, monday)
    assert full['status'] == 'COMPLETE'
    assert full['assets']['BTC']['expected_close_points'] == 7
    assert full['assets']['ETH']['low_high_range_points'] == 7
    assert full['scoring_authority'] is False
    assert 'points' not in full
    assert 'expected_close' not in full
    original = copy.deepcopy(freeze)
    freeze['daily_range_plan']['ETH'] = {'status': 'UNAVAILABLE',
        'points': [], 'reason': 'No independent day-by-day range evidence'}
    partial = daily_product_acceptance(freeze, 2026, 41, monday)
    assert partial['status'] == 'INCOMPLETE'
    assert partial['assets']['BTC']['status'] == 'COMPLETE'
    assert partial['assets']['ETH']['missing_requirements'] == ['SEVEN_DAILY_LOW_HIGH_RANGES_NOT_ISSUED']
    assert partial['assets']['ETH']['expected_close_points'] == 7
    freeze = original
    freeze['daily_price_path']['BTC'] = {'status': 'UNAVAILABLE',
        'points': [], 'reason': 'Source abstention, no invented curve'}
    none = daily_product_acceptance(freeze, 2026, 41, monday)
    assert none['status'] == 'INCOMPLETE'
    assert 'SEVEN_DAILY_EXPECTED_CLOSES_NOT_ISSUED' in none['assets']['BTC']['missing_requirements']
    freeze = original
    freeze['price_quote']['ETH'] = 'UNAVAILABLE'
    unknown_unit = daily_product_acceptance(freeze, 2026, 41, monday)
    assert unknown_unit['status'] == 'INCOMPLETE'
    assert 'ORIGINAL_FORECAST_QUOTE_NOT_DECLARED' in unknown_unit['assets']['ETH']['missing_requirements']
    after_first_day = daily_product_acceptance(original, 2026, 41,
        datetime(2026, 10, 6, 0, 0, tzinfo=timezone.utc))
    assert after_first_day['status'] == 'INCOMPLETE'
    assert all('ORIGINAL_ISSUANCE_AFTER_FIRST_UTC_CLOSE_OR_WRONG_WEEK'
               in x['missing_requirements'] for x in after_first_day['assets'].values())
    with pytest.raises(ValueError, match='daily_product_issue_clock_unzoned'):
        daily_product_acceptance(original, 2026, 41, datetime(2026, 10, 5, 9, 0))


@pytest.mark.parametrize(('asset', 'field', 'replacement'), [
    ('BTC', 'high', 116), ('ETH', 'low', 89),
])
def test_daily_product_rejects_mismatched_original_bounds_per_asset(asset, field, replacement):
    freeze, path = forecast()
    freeze['daily_price_path'] = path
    dayrange = lambda: {'status': 'PUBLISHED', 'reason': 'Prospective original ranges',
        'points': [{'day': day, 'low': 90, 'high': 115,
                    'why': 'Prospective weekly market structure',
                    'invalidate_if': 'Source evidence no longer supports bounds'}
                   for day in range(1, 8)]}
    freeze['daily_range_plan'] = {'contract': DAILY_RANGE_CONTRACT,
        'forecast_week': '2026-W41', 'BTC': dayrange(), 'ETH': dayrange()}
    freeze['price_quote'] = {'BTC': 'USDT', 'ETH': 'USDT'}
    issued_at = datetime(2026, 10, 5, 9, tzinfo=timezone.utc)
    assert daily_product_acceptance(freeze, 2026, 41, issued_at)['status'] == 'COMPLETE'
    original = copy.deepcopy(freeze)
    freeze['daily_range_plan'][asset]['points'][3][field] = replacement
    fail = daily_product_acceptance(freeze, 2026, 41, issued_at)
    other = 'ETH' if asset == 'BTC' else 'BTC'
    assert fail['status'] == 'INCOMPLETE'
    assert fail['assets'][asset]['status'] == 'INCOMPLETE'
    assert fail['assets'][asset]['missing_requirements'] == ['DAILY_PATH_RANGE_BOUNDS_MISMATCH']
    assert fail['assets'][other]['status'] == 'COMPLETE'
    assert freeze['daily_price_path'] == original['daily_price_path']
    assert daily_product_acceptance(original, 2026, 41, issued_at)['status'] == 'COMPLETE'


class OriginalRangeLedgerIdentityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.path = self.root / LEDGER
        self.path.parent.mkdir(parents=True)
        self.rows = [
            {"public_issue_number": 38, "forecast_week": "2026-W51",
             "asset": asset, "window": window, "forecast_low": 10, "forecast_high": 20}
            for asset in ("BTC", "ETH")
            for window in ("day_1_2", "day_3_4", "day_5_7")
        ]

    def write(self, rows):
        self.path.write_text("".join(json.dumps(row) + "\n" for row in rows))

    def test_exact_or_conflicting_duplicate_issued_range_is_not_selectable(self):
        for duplicate in (self.rows[0], {**self.rows[0], "forecast_low": 15}):
            for rows in ([duplicate, *self.rows], [*self.rows, duplicate]):
                with self.subTest(duplicate=duplicate, first=rows[0] == duplicate):
                    self.write(rows)
                    with self.assertRaisesRegex(SystemExit, "public_live_precision_range_ledger_duplicate"):
                        load_range_rows(self.root, 38, "2026-W51")

    def test_other_issue_and_weekly_records_do_not_change_exact_six_rows(self):
        self.write([*self.rows, {**self.rows[0], "window": "weekly"},
                    {**self.rows[0], "public_issue_number": 37},
                    {**self.rows[0], "forecast_week": "2026-W50"}])
        self.assertEqual(load_range_rows(self.root, 38, "2026-W51"), self.rows)

    def test_missing_original_window_is_still_rejected(self):
        self.write(self.rows[:-1])
        with self.assertRaisesRegex(SystemExit, "public_live_precision_range_ledger_incomplete"):
            load_range_rows(self.root, 38, "2026-W51")

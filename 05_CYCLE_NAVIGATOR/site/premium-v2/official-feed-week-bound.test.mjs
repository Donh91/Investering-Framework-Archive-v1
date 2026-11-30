// Live Compass actionability is bounded by the forecast ISO week it is joined to.
// The producer (scripts/data_ping/native_handlekompas.py, SUNDAY_CLOSE_WINDOW)
// keeps a frozen week comparable for 24h after its Sunday close, never longer:
// a Compass joined to week W is actionable only while now < Monday(W) + 8 days.
// The frozen weekly forecast itself is never changed by this bound.
import test from 'node:test';
import assert from 'node:assert/strict';
import {inspectOfficialPublicFeeds} from '../vnext-live/official-feed-parity.mjs';

const MIN = 60000;
const at = (ms) => new Date(ms).toISOString();

// Every input is fresh relative to `nowUtc`; only the forecast week varies.
function feeds(isoYear, isoWeek, nowUtc) {
  const now = Date.parse(nowUtc);
  const week = isoYear + '-W' + String(isoWeek).padStart(2, '0');
  const latest = {
    schema: 'CN_PUBLIC_SNAPSHOT_V2', generated_at: at(now - 5 * MIN),
    pointer: {iso_year: isoYear, iso_week: isoWeek, issue_number: 31, status: 'OK'},
    package: {issue_number: 31, status: 'OK', forecast_freeze: {
      btc_range_low: 77000, btc_range_high: 86500, eth_range_low: 2150, eth_range_high: 2600}},
    public_series: {contract: 'CN_PUBLIC_SERIES_INDEX_v1',
      current_public_projection: {public_issue_number: 30, forecast_week: week}}
  };
  const compass = {
    contract: 'PUBLIC_COMPASS_PROJECTION_v1', data_status: 'OK',
    compass_id: 'CMP-SYNTHETIC-' + week, issued_at_utc: at(now - 10 * MIN),
    weekly_context: {status: 'ALIGNED', forecast_week: week, public_issue_number: 30},
    full_stack: {official_freshness: {
      contract: 'OFFICIAL_COMPASS_SOURCE_FRESHNESS_READBACK_v1',
      status: 'VERIFIED_OWNER_POLICY', semantics: 'SOURCE_FRESHNESS_EXPIRY_NOT_FORECAST_ETA',
      source_asof_utc: at(now - 15 * MIN), valid_until_utc: at(now + 60 * MIN)}},
    action_now: 'HOLD_WAIT',
    protection_tracker: {pullback_risk_state: 'ELEVATED', distribution_risk: 'UNKNOWN', reentry_state: 'INACTIVE'},
    sell_assessment: {state: 'NONE'}
  };
  return {latest, compass, week};
}

function inspect(isoYear, isoWeek, nowUtc) {
  const {latest, compass, week} = feeds(isoYear, isoWeek, nowUtc);
  const view = inspectOfficialPublicFeeds(latest, compass, {nowUtc});
  // The fixture must isolate the week bound: everything else is fresh and joined.
  assert.equal(view.delivery_health, 'FRESH', 'fixture delivery must be fresh');
  assert.equal(view.weekly.forecast_week, week, 'fixture week must be aligned');
  return view;
}

function assertFresh(view) {
  assert.equal(view.compass.state, 'FRESH');
  assert.equal(view.compass.action_now, 'HOLD_WAIT');
  assert.equal(view.compass.permit_path_live_gates, true);
  assert.equal(view.compass.pullback_risk_state, 'ELEVATED');
}

function assertClosed(view) {
  assert.equal(view.compass.state, 'UNAVAILABLE');
  assert.equal(view.compass.action_now, 'UNAVAILABLE');
  assert.equal(view.compass.permit_path_live_gates, false);
  assert.equal(view.compass.pullback_risk_state, 'UNAVAILABLE');
  assert.equal(view.compass.sell_assessment_state, 'UNAVAILABLE');
  assert.equal(view.compass.reentry_state, 'UNAVAILABLE');
  assert.equal(view.compass.bull_bear_1_3d, null);
  assert.equal(view.path.state, 'UNAVAILABLE');
}

test('W48 Compass stays FRESH inside the Monday Sunday-close grace (Mon 00:30Z)', () => {
  assertFresh(inspect(2026, 48, '2026-11-30T00:30:00.000Z'));
});

test('W48 Compass stays FRESH at the last grace millisecond (Mon 23:59:59.999Z)', () => {
  assertFresh(inspect(2026, 48, '2026-11-30T23:59:59.999Z'));
});

test('W48 Compass closes at Tue 00:00Z even with OK data and an unexpired owner deadline', () => {
  assertClosed(inspect(2026, 48, '2026-12-01T00:00:00.000Z'));
});

test('a W48 Compass that survives into W50 is never actionable', () => {
  assertClosed(inspect(2026, 48, '2026-12-07T02:00:00.000Z'));
});

test('W49 Compass is FRESH on its own Monday (Mon 02:00Z)', () => {
  assertFresh(inspect(2026, 49, '2026-11-30T02:00:00.000Z'));
});

test('closing the live Compass does not change the frozen weekly forecast', () => {
  const inside = inspect(2026, 48, '2026-11-30T23:59:59.999Z');
  const after = inspect(2026, 48, '2026-12-01T00:00:00.000Z');
  assert.deepEqual(after.weekly, inside.weekly);
  assert.equal(after.weekly.state, 'OK');
  assert.deepEqual(after.weekly.btc_range, {low: 77000, high: 86500});
  assert.deepEqual(after.weekly.eth_range, {low: 2150, high: 2600});
});

test('ISO long year: 2026-W53 runs to Mon 2027-01-04 23:59:59.999Z, then closes', () => {
  // 2026 starts on a Thursday, so it has 53 ISO weeks: W53 = Mon 2026-12-28 .. Sun 2027-01-03.
  assertFresh(inspect(2026, 53, '2026-12-28T00:00:00.000Z'));
  assertFresh(inspect(2026, 53, '2027-01-04T23:59:59.999Z'));
  assertClosed(inspect(2026, 53, '2027-01-05T00:00:00.000Z'));
  assertFresh(inspect(2027, 1, '2027-01-04T02:00:00.000Z'));
});

test('ISO year rollover W52 -> W01 crosses the calendar year correctly', () => {
  // 2026-W01 starts Mon 2025-12-29, inside calendar year 2025.
  assertFresh(inspect(2025, 52, '2025-12-29T23:59:59.999Z'));
  assertClosed(inspect(2025, 52, '2025-12-30T00:00:00.000Z'));
  assertFresh(inspect(2026, 1, '2025-12-29T02:00:00.000Z'));
});

test('2020-W53 (long ISO year) closes at Tue 2021-01-05 00:00Z', () => {
  assertFresh(inspect(2020, 53, '2021-01-04T23:59:59.999Z'));
  assertClosed(inspect(2020, 53, '2021-01-05T00:00:00.000Z'));
});

test('a W53 that does not exist in its ISO year fails closed', () => {
  // 2025 has 52 ISO weeks. Without a real week start there is no bound to honour.
  assertClosed(inspect(2025, 53, '2025-12-29T02:00:00.000Z'));
});

// Live Compass actionability is bounded by the forecast ISO week it is joined to.
// The producer (scripts/data_ping/native_handlekompas.py, SUNDAY_CLOSE_WINDOW)
// keeps a frozen week comparable for 24h after its Sunday close, never longer:
// a Compass joined to week W is actionable only while now < Monday(W) + 8 days.
// The frozen weekly forecast itself is never changed by this bound.
import test from 'node:test';
import assert from 'node:assert/strict';
import {inspectOfficialPublicFeeds} from '../vnext-live/official-feed-parity.mjs';
import {sourceWatch} from './compass-reader.mjs';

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
  issueRiskFixture(compass,week,now);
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

// A synthetic producer-contract fixture, not evidence that the offline issuer renewed its risk.
function issueRiskFixture(compass,week,now){
  const evaluation=at(Date.parse(compass.issued_at_utc)-15*MIN);
  Object.assign(compass.protection_tracker,{
    contract:'COMPASS_PROTECTION_TRACKER_v1',
    authority:{new_market_classifier:false,portfolio_execution:false},
    public_explanation:{
      contract:'CN_PUBLIC_PROTECTION_COPY_v1',action_authority:false,
      forecast_week:week,risk_state:'ELEVATED',
      watch_for:'Watch whether the published evidence continues to agree.'
    }
  });
  compass.risk_freshness={
    contract:'COMPASS_RISK_FRESHNESS_v1',authority:'DESCRIPTIVE_ONLY_NO_SCORE_RISK_OR_ACTION',
    status:'FRESH',source_freshness_status:'FRESH',displayed_pullback_risk_state:'ELEVATED',
    basis:['EVALUATED_IN_BOUND_WEEKLY_ISSUE'],
    renewal:{status:'RENEWED',reason:null},risk_last_evaluated_at_utc:evaluation,
    inheritance:{state_basis:'UNSTATED',issuer_method:'CN_WEEKLY_MODEL_FIXTURE',
      origin:{status:'RESOLVED',issues_carried:0,forecast_week:week,
        public_issue_number:30,evaluated_at_utc:evaluation}}
  };
  return compass;
}

const integrityClock='2026-12-13T21:40:00.000Z';
const integrityFeeds=()=>feeds(2026,50,integrityClock);
for (const [label, change] of Object.entries({
  'missing typed evidence': c=>delete c.risk_freshness,
  'typed null': c=>{c.risk_freshness=null;},
  'matching flags but inherited basis': c=>{
    c.risk_freshness.inheritance.state_basis='INHERITED_FROM_PRIOR_ISSUE';
    c.risk_freshness.basis.push('INHERITED_FROM_PRIOR_ISSUE');
  },
  'matching flags but no weekly assessor': c=>{
    c.risk_freshness.renewal.reason='NO_WEEKLY_RISK_ASSESSOR';
  },
  'matching flags but an earlier carried origin': c=>{
    c.risk_freshness.inheritance.origin.issues_carried=5;
    c.risk_freshness.inheritance.origin.forecast_week='2026-W45';
    c.risk_freshness.inheritance.origin.public_issue_number=25;
  },
  'matching flags but origin is from a different issue': c=>{
    c.risk_freshness.inheritance.origin.public_issue_number=29;
  },
  'matching flags but disagreeing evaluation clock': c=>{
    c.risk_freshness.risk_last_evaluated_at_utc=integrityClock;
  },
  'matching flags but future evaluation': c=>{
    c.risk_freshness.risk_last_evaluated_at_utc=integrityClock;
    c.risk_freshness.inheritance.origin.evaluated_at_utc=integrityClock;
  },
  'contradictory inherited display banner': c=>{
    c.full_stack.truth_banner={inherited:true};
  }
})) {
  test('live pullback refuses '+label+' without hiding official action',()=>{
    const {latest,compass}=integrityFeeds();
    change(compass);
    const view=inspectOfficialPublicFeeds(latest,compass,{nowUtc:integrityClock});
    assert.equal(view.compass.state,'FRESH');
    assert.equal(view.compass.action_now,'HOLD_WAIT');
    assert.equal(view.compass.reentry_state,'INACTIVE');
    assert.equal(view.compass.sell_assessment_state,'NONE');
    assert.equal(view.compass.pullback_risk_state,'UNAVAILABLE');
    assert.equal(view.compass.pullback_stage,null);
    assert.equal(view.compass.pullback_window,null);
    assert.equal(view.compass.pullback_investor_facts,null);
    assert.equal(sourceWatch({latest,compass,view,lang:'en',now:Date.parse(integrityClock)}),null);
  });
}
test('producer-consistent test fixture can present its own risk and watch copy',()=>{
  const {latest,compass}=integrityFeeds();
  const view=inspectOfficialPublicFeeds(latest,compass,{nowUtc:integrityClock});
  assert.equal(view.compass.pullback_risk_state,'ELEVATED');
  assert.equal(view.compass.pullback_stage.source_risk_state,'ELEVATED');
  assert.match(sourceWatch({latest,compass,view,lang:'en',now:Date.parse(integrityClock)}).text,/^Watch/);
});

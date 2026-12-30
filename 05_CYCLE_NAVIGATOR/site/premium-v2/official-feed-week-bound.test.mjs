// Live Compass actionability is bounded by the forecast ISO week it is joined to.
// The producer (scripts/data_ping/native_handlekompas.py, SUNDAY_CLOSE_WINDOW)
// keeps a frozen week comparable for 24h after its Sunday close, never longer:
// a Compass joined to week W is actionable only while now < Monday(W) + 8 days.
// The frozen weekly forecast itself is never changed by this bound.
import test from 'node:test';
import assert from 'node:assert/strict';
import {inspectOfficialPublicFeeds} from '../vnext-live/official-feed-parity.mjs';
import {sourceWatch} from './compass-reader.mjs';
import {compassProReadback} from '../vnext-live/compass-pro-readback.mjs';
import {decisionModel} from '../vnext-live/premium-experience.mjs';
import {boundPublicRiskSource} from '../vnext-live/official-pullback-eta.mjs';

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
function issueRiskFixture(compass,week,now,mutateSource){
  // Use one coherent original evaluation across the entire week, including a valid pre-week freeze.
  const [year,index]=week.split('-W').map(Number);
  const jan4=Date.UTC(year,0,4);
  const evaluation=at(jan4-((new Date(jan4).getUTCDay()+6)%7)*86400000+(index-1)*7*86400000-86400000);
  const method='CN_WEEKLY_MODEL_FIXTURE',digest='a'.repeat(64),state='ELEVATED';
  const pointer={iso_year:year,iso_week:index,issue_number:31,public_issue_number:30,machine_package_sha256:digest};
  const source={contract:'CYCLE_NAVIGATOR_MACHINE_PACKAGE_v1',issue_number:31,public_issue_number:30,
    generated_unix:Date.parse(evaluation)/1000,issuer_method:method,
    decision_projection:{contract:'CYCLE_NAVIGATOR_DECISION_PROJECTION_v1',protection:{pullback_risk_state:state}}};
  const official={source_bindings:{cycle_navigator:{status:'PASS',decision_projection_source:'MACHINE_PACKAGE',
    iso_year:year,iso_week:index,issue_number:31,machine_package:{content_sha256:digest}}}};
  if(mutateSource)mutateSource(source.decision_projection.protection);
  compass.full_stack.pullback_risk_source=boundPublicRiskSource(official,pointer,source,digest);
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
    risk_age_days:Math.floor((Date.parse(compass.issued_at_utc)-Date.parse(evaluation))/86400000),
    since:{kind:'RISK_STATE_LAST_EVALUATED_BY_WEEKLY_ISSUER',at_utc:evaluation,
      forecast_week:week,issue_number:31,public_issue_number:30},
    inheritance:{state_basis:'UNSTATED',issuer_method:'CN_WEEKLY_MODEL_FIXTURE',
      origin:{status:'RESOLVED',issues_carried:0,forecast_week:week,
        public_issue_number:30,issue_number:31,evaluated_at_utc:evaluation,
        issuer_method:method,machine_package_sha256:digest,chain_issue_numbers:[31]}}
  };
  return compass;
}

const integrityClock='2026-12-13T21:40:00.000Z';
const integrityFeeds=()=>feeds(2026,50,integrityClock);
for (const [label, renewal, accepted] of [
  ['coherent renewal', {status:'RENEWED',reason:null}, true],
  ['missing reason', {status:'RENEWED'}, false],
  ['no assessor despite renewed', {status:'RENEWED',reason:'NO_WEEKLY_RISK_ASSESSOR'}, false],
  ['reason without status', {reason:'NO_WEEKLY_RISK_ASSESSOR'}, false],
  ['explicit nonrenewal', {status:'NOT_RENEWED',reason:'NO_WEEKLY_RISK_ASSESSOR'}, false],
  ['malformed null renewal', null, false],
]){
  test('bound weekly issue: '+label,()=>{
    const compass=integrityFeeds().compass;
    issueRiskFixture(compass,'2026-W50',integrityClock,p=>{p.renewal=renewal;});
    assert.equal(Boolean(compass.full_stack.pullback_risk_source),accepted);
  });
}
for (const [label, change] of Object.entries({
  'missing typed evidence': c=>delete c.risk_freshness,
  'missing original bound issue': c=>delete c.full_stack.pullback_risk_source,
  'matching old clocks plus matching age and since': c=>{
    const f=c.risk_freshness;
    const past='2026-11-02T00:00:00.000Z';
    f.risk_last_evaluated_at_utc=past;
    f.inheritance.origin.evaluated_at_utc=past;
    f.risk_age_days=41;
    if(f.since)f.since.at_utc=past;
  },
  'explicit expired week': c=>c.risk_freshness.basis.push('CN_FORECAST_WEEK_EXPIRED'),
  'wrong declared age': c=>{c.risk_freshness.risk_age_days=41;},
  'different origin assessor': c=>{c.risk_freshness.inheritance.origin.issuer_method='OTHER';},
  'different since': c=>{if(c.risk_freshness.since)c.risk_freshness.since.issue_number=30;},
  'different machine digest': c=>{c.risk_freshness.inheritance.origin.machine_package_sha256='e'.repeat(64);},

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

test('both public consumers require renewed bound risk without suppressing a valid official action',()=>{
  const rejected=[
    c=>{delete c.risk_freshness;},
    c=>{delete c.full_stack.pullback_risk_source;},
    c=>{c.risk_freshness.renewal={status:'NOT_RENEWED',reason:'NO_WEEKLY_RISK_ASSESSOR'};},
    c=>{c.risk_freshness.inheritance.origin.machine_package_sha256='0'.repeat(64);},
    c=>{c.risk_freshness.status='STALE';},
    c=>{c.full_stack.truth_banner={inherited:true};}
  ];
  for(const lang of ['da','en']){
    for(const mutate of [null,...rejected]){
      const {latest,compass}=integrityFeeds();
      mutate?.(compass);
      const view=inspectOfficialPublicFeeds(latest,compass,{nowUtc:integrityClock});
      const pro=compassProReadback(view,compass,{lang,nowUtc:integrityClock});
      const decision=decisionModel(view,compass,lang);
      assert.equal(view.compass.action_now,'HOLD_WAIT');
      assert.equal(decision.action,'HOLD_WAIT');
      assert.equal(pro.status,'OFFICIAL_SOURCE_BOUND');
      assert.equal(pro.severity,mutate?null:3);
      assert.equal(decision.riskIndex,mutate?-1:2);
      if(mutate){
        assert.equal(pro.onsetWindowCurrent,false);
        assert.doesNotMatch([pro.riskLabel,pro.guidance,pro.watchWindow,decision.riskWindow,decision.riskLabel].join(' '),
          /forhøjet|elevated|trimliste|trim list/i);
      }
    }
    const {latest,compass}=integrityFeeds();
    const view=inspectOfficialPublicFeeds(latest,compass,{nowUtc:integrityClock});
    const oldIdentity={...compass,compass_id:'CMP-DIFFERENT'};
    assert.equal(compassProReadback(view,oldIdentity,{lang,nowUtc:integrityClock}).severity,null);
    assert.equal(decisionModel(view,oldIdentity,lang).riskIndex,-1);
    // The pinned view is fresh; conflicting raw renewal evidence at presentation still fails closed.
    compass.risk_freshness.renewal={status:'NOT_RENEWED',reason:'NO_WEEKLY_RISK_ASSESSOR'};
    assert.equal(compassProReadback(view,compass,{lang,nowUtc:integrityClock}).severity,null);
    assert.equal(decisionModel(view,compass,lang).riskIndex,-1);
    const reopened=inspectOfficialPublicFeeds(latest,compass,{nowUtc:integrityClock});
    assert.equal(compassProReadback(reopened,compass,{lang,nowUtc:integrityClock}).severity,null);
    assert.equal(decisionModel(reopened,compass,lang).riskIndex,-1);
    compass.risk_freshness.renewal={status:'RENEWED',reason:null};
    // Restoring raw evidence cannot bypass the sanitized view; re-inspect before displaying risk.
    assert.equal(compassProReadback(reopened,compass,{lang,nowUtc:integrityClock}).severity,null);
    assert.equal(decisionModel(reopened,compass,lang).riskIndex,-1);
    const recovered=inspectOfficialPublicFeeds(latest,compass,{nowUtc:integrityClock});
    assert.equal(compassProReadback(recovered,compass,{lang,nowUtc:integrityClock}).severity,3);
    assert.equal(decisionModel(recovered,compass,lang).riskIndex,2);
    for(const mutateView of [
      v=>{v.compass.issued_at_utc='2026-12-13T21:29:00Z';},
      v=>{delete v.compass.pullback_stage;},
      v=>{v.compass.pullback_stage.source_week='2026-W49';},
      v=>{v.compass.pullback_stage.source_risk_state='HIGH';},
      v=>{v.weekly.state='MISMATCH';},
    ]){
      const changed=structuredClone(recovered);
      mutateView(changed);
      assert.equal(compassProReadback(changed,compass,{lang,nowUtc:integrityClock}).severity,null);
      assert.equal(decisionModel(changed,compass,lang).riskIndex,-1);
    }
    const expired=inspectOfficialPublicFeeds(latest,compass,{nowUtc:'2026-12-15T00:00:00Z'});
    assert.equal(compassProReadback(expired,compass,{lang,nowUtc:integrityClock}).severity,null);
    assert.equal(decisionModel(expired,compass,lang).eligible,false);
  }
});

test('shared readers enforce typed pullback timing and authority without changing official action',()=>{
  const nowUtc='2026-12-17T12:00:00.000Z';
  for(const lang of ['da','en']){
    for(const [changes,valid] of [
      [{onset_start_utc:'2026-12-18T00:00:00Z',onset_end_utc:'2026-12-19T00:00:00Z'},true],
      [{},true],
      [{action_authority:true},false],
      [{action_authority:undefined},false],
      [{onset_start_utc:'2026-12-13T23:59:59Z',onset_end_utc:'2026-12-18T00:00:00Z'},false],
      [{onset_start_utc:'2026-12-18T00:00:00Z',onset_end_utc:'2026-12-21T00:00:01Z'},false],
      [{onset_start_utc:'2026-12-18T00:00:00Z',onset_end_utc:'2026-12-18T00:00:00Z'},false],
      [{forecast_week:'2026-W50'},false]
    ]){
      const {latest,compass}=feeds(2026,51,nowUtc);
      Object.assign(compass.protection_tracker.public_explanation,changes);
      const view=inspectOfficialPublicFeeds(latest,compass,{nowUtc,lang});
      const pro=compassProReadback(view,compass,{lang,nowUtc});
      const decision=decisionModel(view,compass,lang);
      assert.equal(Boolean(view.compass.pullback_investor_facts),valid);
      assert.equal(view.compass.state,'FRESH');
      assert.equal(view.compass.action_now,'HOLD_WAIT');
      assert.equal(decision.action,'HOLD_WAIT');
      assert.equal(view.compass.pullback_risk_state,'ELEVATED');
      assert.equal(pro.severity,3);
      if(!valid)assert.equal(pro.onsetWindowCurrent,false);
    }
  }
});

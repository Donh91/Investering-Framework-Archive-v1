import test from 'node:test';
import assert from 'node:assert/strict';
import {originalSourceAgeAtIssue,originalSourceAgeLabel} from '../source-age-readback.mjs';
import {INHERITED_RISK_MAX_AGE_DAYS,completedDailyFloorLines,hourlyFloorBanner,hourlyFloorReadback,inheritedProtectionOrigin,inheritedRiskRenewal,kompasTruthBanner,kompasTruthReadback} from '../kompas-truth-banner.mjs';

const issue='2026-10-13T14:14:43Z';
const compass='CMP-EXACT-ORIGINAL';
const projection={contract:'PUBLIC_COMPASS_PROJECTION_v1',compass_id:compass,issued_at_utc:issue};
const originalTimestamp=age=>Number.isSafeInteger(age)&&age>=0?
  new Date(Date.parse(issue)-age*1000).toISOString().replace('.000Z','Z'):issue;
const internal=(age=8083,packetAge=6945)=>({
 contract:'OFFICIAL_DAILY_COMPASS_v1',compass_id:compass,issued_at_utc:issue,
 source_bindings:{auto_market_state:{freshness:{evaluated_at_utc:issue,checks:[
  {lane:'source_observation_freshness',age_seconds:age,status:'PASS',timestamp:originalTimestamp(age)},
  {lane:'auto_market_state_packet',age_seconds:packetAge,status:'PASS',timestamp:originalTimestamp(packetAge)}
 ]}}}
});

test('original independent observation/packet ages retained without deriving status or direction',()=>{
 const m=originalSourceAgeAtIssue(internal(),projection);
 assert.equal(m.status,'ORIGINAL_ISSUANCE_CLOCKS_ONLY');
 assert.equal(m.compass_id,compass);
 assert.equal(m.observation_age_seconds_at_issue,8083);
 assert.equal(m.packet_age_seconds_at_issue,6945);
 assert.equal(m.provider_first_published_at_utc,null);
 assert.equal(m.first_investor_delivery_at_utc,null);
 assert.equal(m.authority,'PRESENTATION_ONLY_NO_GATE_OR_SIGNAL');
 const publicComp={...projection,original_source_age_at_issue:m};
 assert.match(originalSourceAgeLabel(publicComp,{lang:'da',valid:true}),/markedsdata 135 min, kildepakke 116 min/);
 assert.match(originalSourceAgeLabel(publicComp,{lang:'en',valid:true}),/market data 135 min, source packet 116 min/);
});

test('missing original receipt never manufactures zero-age current freshness',()=>{
 const unknown=originalSourceAgeAtIssue({ ...internal(),source_bindings:{}},projection);
 assert.equal(unknown.status,'UNKNOWN');
 const pub={...projection,original_source_age_at_issue:unknown};
 assert.match(originalSourceAgeLabel(pub,{valid:true}),/ukendt/);
 assert.equal(originalSourceAgeLabel(pub,{valid:false}),'');
});

test('independent internal/public forecast id or issued clock mismatch fails closed',()=>{
 assert.equal(originalSourceAgeAtIssue({...internal(),compass_id:'WRONG'},projection).status,'UNKNOWN');
 assert.equal(originalSourceAgeAtIssue({...internal(),issued_at_utc:'2026-10-13T14:14:44Z'},projection).status,'UNKNOWN');
 assert.equal(originalSourceAgeAtIssue({...internal(),issued_at_utc:'not-a-time'},projection).status,'UNKNOWN');
 assert.equal(originalSourceAgeAtIssue({...internal(),contract:'INTERNAL_V2_UNKNOWN'},projection).status,'UNKNOWN');
 for(const future of ['OFFICIAL_DAILY_COMPASS_v2','OFFICIAL_DAILY_COMPASS_v3','OFFICIAL_DAILY_COMPASS_v99']){
  assert.equal(originalSourceAgeAtIssue({...internal(),contract:future},projection).status,'UNKNOWN');
 }
});

test('duplicated, missing, null, negative and non-integer source clocks rejected',()=>{
 for(const invalid of [null,-1,1.5,'1800',NaN]) {
  assert.equal(originalSourceAgeAtIssue(internal(invalid),projection).status,'UNKNOWN');
 }
 const d=internal();
 d.source_bindings.auto_market_state.freshness.checks.push({
  lane:'auto_market_state_packet',age_seconds:90,status:'PASS'
 });
 assert.equal(originalSourceAgeAtIssue(d,projection).status,'UNKNOWN');
 const d2=internal();
 d2.source_bindings.auto_market_state.freshness.checks.splice(0,1);
 assert.equal(originalSourceAgeAtIssue(d2,projection).status,'UNKNOWN');
 assert.equal(originalSourceAgeAtIssue(internal(30,90),projection).status,'UNKNOWN');
 for(const malformedChecks of [{},'not-array',null,17]){
  const bad=internal();
  bad.source_bindings.auto_market_state.freshness.checks=malformedChecks;
  assert.equal(originalSourceAgeAtIssue(bad,projection).status,'UNKNOWN');
 }
 assert.equal(originalSourceAgeAtIssue({...internal(),compass_id:null},projection).status,'UNKNOWN');
 assert.equal(originalSourceAgeAtIssue({...internal(),compass_id:''},projection).status,'UNKNOWN');
});

test('a forged copied age object cannot be shown for another official issue',()=>{
 const m=originalSourceAgeAtIssue(internal(),projection);
 const p={...projection,issued_at_utc:'2026-10-14T14:14:43Z',original_source_age_at_issue:m};
 assert.match(originalSourceAgeLabel(p,{valid:true}),/ukendt/);
 const sameClockDifferentId={...projection,compass_id:'CMP-CORRECTED-SAME-SECOND',original_source_age_at_issue:m};
 assert.match(originalSourceAgeLabel(sameClockDifferentId,{valid:true}),/ukendt/);
 assert.match(originalSourceAgeLabel(sameClockDifferentId,{lang:'en',valid:true}),/unknown/);
 const forgedContradictory={...projection,original_source_age_at_issue:{...m,observation_age_seconds_at_issue:1,packet_age_seconds_at_issue:100}};
 assert.match(originalSourceAgeLabel(forgedContradictory,{valid:true}),/ukendt/);
});

test('the presentation only code never implies market action or recalibrates source policy',()=>{
 const m=originalSourceAgeAtIssue(internal(1801,1),projection);
 const txt=originalSourceAgeLabel({...projection,original_source_age_at_issue:m},{valid:true});
 assert.match(txt,/31 min/);
 assert.doesNotMatch(txt,/SELL|BUY|P=|4\/5/);
});

test('adversarial contradictory timestamp/age or evaluation clock fails closed',()=>{
 assert.equal(originalSourceAgeAtIssue(internal(),projection).status,'ORIGINAL_ISSUANCE_CLOCKS_ONLY');
 const badObservation=internal();
 badObservation.source_bindings.auto_market_state.freshness.checks[0].timestamp=issue;
 assert.equal(originalSourceAgeAtIssue(badObservation,projection).status,'UNKNOWN');
 const badPacket=internal();
 badPacket.source_bindings.auto_market_state.freshness.checks[1].timestamp=issue;
 assert.equal(originalSourceAgeAtIssue(badPacket,projection).status,'UNKNOWN');
 const wrongEvaluation=internal();
 wrongEvaluation.source_bindings.auto_market_state.freshness.evaluated_at_utc='2026-10-13T14:14:42Z';
 assert.equal(originalSourceAgeAtIssue(wrongEvaluation,projection).status,'UNKNOWN');
 const noEvaluation=internal();
 delete noEvaluation.source_bindings.auto_market_state.freshness.evaluated_at_utc;
 assert.equal(originalSourceAgeAtIssue(noEvaluation,projection).status,'UNKNOWN');
 const missingObservationTimestamp=internal();
 delete missingObservationTimestamp.source_bindings.auto_market_state.freshness.checks[0].timestamp;
 assert.equal(originalSourceAgeAtIssue(missingObservationTimestamp,projection).status,'UNKNOWN');
 const futurePacket=internal();
 futurePacket.source_bindings.auto_market_state.freshness.checks[1].timestamp='2026-10-13T14:15:43Z';
 assert.equal(originalSourceAgeAtIssue(futurePacket,projection).status,'UNKNOWN');
});

test('issuer clock statuses must both be PASS before presenting numeric source ages',()=>{
 for(const laneIndex of [0,1]){
  for(const bad of ['WARN','FAIL','UNKNOWN','',null,undefined]){
   const d=internal();
   const lane=d.source_bindings.auto_market_state.freshness.checks[laneIndex];
   if(bad===undefined)delete lane.status; else lane.status=bad;
   const readback=originalSourceAgeAtIssue(d,projection);
   assert.equal(readback.status,'UNKNOWN','non-PASS clock cannot be a numeric age');
   const shown=originalSourceAgeLabel({...projection,original_source_age_at_issue:readback},
     {lang:'en',valid:true});
   assert.match(shown,/unknown/);
   assert.doesNotMatch(shown,/market data [0-9]/);
  }
 }
 assert.equal(originalSourceAgeAtIssue(internal(),projection).status,
   'ORIGINAL_ISSUANCE_CLOCKS_ONLY');
});

test('copied public metadata cannot hide a non-PASS clock under valid source flag',()=>{
 const valid=originalSourceAgeAtIssue(internal(),projection);
 for(const lane of ['observation_clock_status','packet_clock_status']){
  for(const bad of ['FAIL','WARN',null,undefined]){
   const forged={...valid,[lane]:bad};
   const pub={...projection,original_source_age_at_issue:forged};
   assert.match(originalSourceAgeLabel(pub,{valid:true,lang:'da'}),/ukendt/);
   assert.match(originalSourceAgeLabel(pub,{valid:true,lang:'en'}),/unknown/);
  }
 }
 assert.match(originalSourceAgeLabel(
   {...projection,original_source_age_at_issue:valid},{valid:true}),/markedsdata 135 min/);
});

test('truth banner binds source age to the original issue and ages after expiry',()=>{
 const official={...internal(),data_status:"OK"};
 const source=originalSourceAgeAtIssue(official,projection);
 const issued=Date.parse(official.issued_at_utc);
 const expiry=issued+45*60000;
 const origin={public_issue_number:32,issued_date_utc:'2026-11-02'};
 const freshness={contract:'OFFICIAL_COMPASS_SOURCE_FRESHNESS_READBACK_v1',
   status:'VERIFIED_OWNER_POLICY',valid_until_utc:new Date(expiry).toISOString()};
 const compass={...projection,original_source_age_at_issue:source};
 const read=(input=official,feed=compass)=>({...feed,full_stack:{truth_banner:
   kompasTruthReadback(input,feed,{origin,officialFreshness:freshness})}});
 assert.equal(kompasTruthBanner(read(),{nowMs:issued}).state,'FRESH');
 const inherited={...official,cn_protection_state_basis:'INHERITED_FROM_PRIOR_ISSUE'};
 const cases={nowMs:issued+60*60000,weeklyAligned:true};
 const freshInherited=kompasTruthBanner(read(inherited),{...cases,nowMs:issued});
 assert.equal(freshInherited.state,'FRESH');
 assert.equal(freshInherited.inherited,true);
 assert.match(freshInherited.text,/ikke fornyet.*Kun aktuelle observationsdata/);
 assert.equal(kompasTruthBanner(read(inherited),{...cases,weeklyAligned:false}).inherited,true);
 const stale=kompasTruthBanner(read(inherited),cases);
 assert.equal(stale.state,'STALE');
 assert.match(stale.text,/2026-11-02 UTC \(udgave #32\), ikke fornyet.*Forældede data/);
 assert.doesNotMatch(kompasTruthBanner(read(inherited),{...cases,weeklyAligned:false}).text,/nedarvet/);
 assert.equal(kompasTruthBanner({...read(),compass_id:'MISMATCH'},cases).state,'MISSING');
 assert.equal(kompasTruthBanner({...compass,full_stack:{}},cases).state,'MISSING');
 assert.equal(kompasTruthBanner(read({...official,data_status:'DEGRADED'}),cases).state,'DEGRADED');
 const drifted=originalSourceAgeAtIssue({...official,issued_at_utc:'2026-10-01T00:00:00Z'},projection);
 assert.equal(kompasTruthBanner(read(official,{...compass,original_source_age_at_issue:drifted}),cases).state,'MISSING');
});

test('legacy carry reaches original public issue and fails closed on missing or mismatched chain links',async()=>{
 const p={pullback_risk_state:'ELEVATED',pullback_class:'Retest',distribution_risk:'UNKNOWN'};
 const machine=(n,protection=p)=>({issue_number:n,previous_issue_number:n-1,
   generated_unix:1793607548+(n-33)*604800,decision_projection:{protection}});
 const carry=n=>({...machine(n),readable_markdown:'Week\nMethod: CN_OWNER_AUTHORIZED_API_FREE_SEVEN_DAY_v1\n'});
 const start=carry(35),prior=carry(34),original=machine(33);
 const chain=new Map([[34,{pkg:prior,publicIssue:33}],[33,{pkg:original,publicIssue:32}]]);
 const read=n=>chain.get(n);
 assert.deepEqual(await inheritedProtectionOrigin(start,read),
   {public_issue_number:32,issued_date_utc:'2026-11-02',pullback_risk_state:'ELEVATED'});
 assert.equal(await inheritedProtectionOrigin(start,n=>n===34?read(n):null),null);
 assert.equal(await inheritedProtectionOrigin(start,n=>({...read(n),pkg:machine(n,{...p,pullback_risk_state:'HIGH'})})),null);
 const explicit=machine(36,{...p,state_basis:'INHERITED_FROM_PRIOR_ISSUE',inherited_from_issue_number:33});
 assert.deepEqual(await inheritedProtectionOrigin(explicit,read),
   {public_issue_number:32,issued_date_utc:'2026-11-02',pullback_risk_state:'ELEVATED'});
});

test('only matching hash-bound carry displays the historical ordinal, even after source expiry',async()=>{
 const protection={pullback_risk_state:'ELEVATED',pullback_class:'Retest',distribution_risk:'UNKNOWN'};
 const pkg=(issue_number,generated_unix,state)=>({issue_number,generated_unix,
   decision_projection:{protection:state}});
 const previous=pkg(31,Date.parse('2026-10-05T12:00:00Z')/1000,protection);
 const carry=pkg(32,Date.parse('2026-10-12T12:00:00Z')/1000,
   {...protection,state_basis:'INHERITED_FROM_PRIOR_ISSUE',inherited_from_issue_number:31});
 const origin=await inheritedProtectionOrigin(carry,()=>({pkg:previous,publicIssue:30}));
 const official={...internal(),data_status:'OK',cn_protection_state_basis:'INHERITED_FROM_PRIOR_ISSUE'};
 const tracker={...protection,contract:'COMPASS_PROTECTION_TRACKER_v1',
   authority:{new_market_classifier:false,portfolio_execution:false}};
 const feed={...projection,protection_tracker:tracker,
   original_source_age_at_issue:originalSourceAgeAtIssue(official,projection)};
 const officialFreshness={contract:'OFFICIAL_COMPASS_SOURCE_FRESHNESS_READBACK_v1',
   status:'VERIFIED_OWNER_POLICY',valid_until_utc:'2026-10-13T15:00:00Z'};
 const render=(ref=origin,source=feed,options={})=>kompasTruthBanner({
   ...source,full_stack:{truth_banner:kompasTruthReadback(official,source,{origin:ref,officialFreshness})}
 },{weeklyAligned:true,nowMs:Date.parse('2026-10-13T14:30:00Z'),...options});
 assert.match(render().text,/Tidligere pullback-trin 3\/5.*2026-10-05 UTC.*ikke fornyet/);
 assert.match(render(origin,feed,{lang:'en',nowMs:Date.parse('2026-10-13T16:00:00Z')}).text,
   /Previous pullback stage 3\/5.*not refreshed.*Stale data/);
 const changed={...protection,pullback_risk_state:'HIGH'};
 const changedOrigin=await inheritedProtectionOrigin(
   pkg(32,carry.generated_unix,{...carry.decision_projection.protection,...changed}),
   ()=>({pkg:pkg(31,previous.generated_unix,changed),publicIssue:30}));
 assert.match(render(changedOrigin,{...feed,protection_tracker:{...tracker,...changed}}).text,/pullback-trin 4\/5/);
 // Renewal age comes from the origin date itself: 8 days is a carried week, 30 days is stale.
 assert.equal(render().renewal.state,'RECENT');assert.equal(render().renewal.age_days,8);
 const old=render(origin,feed,{nowMs:Date.parse('2026-11-04T09:00:00Z')});
 assert.equal(old.renewal.state,'STALE');assert.equal(old.renewal.age_days,30);
 assert.equal(old.renewal.last_renewed_utc,'2026-10-05');
 assert.match(old.text,/^Pullback-vurderingen er ikke opdateret siden 5\. okt\. 2026 \(udgave #30, 30 dage siden\)\. Trin dengang: 3\/5\. · Forældede data$/);
 assert.doesNotMatch(old.text,/Tidligere pullback-trin|2026-10-05 UTC/);
 assert.match(render(origin,feed,{lang:'en',nowMs:Date.parse('2026-11-04T09:00:00Z')}).text,
   /^Pullback assessment not updated since 5 Oct 2026 \(issue #30, 30 days ago\)\. Stage at that time: 3\/5\. · Stale data$/);
 // A stale origin whose stage cannot be verified still names the date, but never the stage.
 const unverified=render(origin,{...feed,protection_tracker:{...tracker,...changed}},{nowMs:Date.parse('2026-11-04T09:00:00Z')});
 assert.match(unverified.text,/ikke opdateret siden 5\. okt\. 2026/);assert.doesNotMatch(unverified.text,/[1-5]\/5/);
 for(const result of [
   render(null),render({...origin,issued_date_utc:'2026-10-14'}),
   render({...origin,issued_date_utc:'2026-09-31'}),
   render({...origin,pullback_risk_state:'UNAVAILABLE'}),
   render(origin,feed,{weeklyAligned:false}),
   render(origin,{...feed,compass_id:'WRONG'}),
   render(origin,{...feed,protection_tracker:{...tracker,...changed}}),
   render(origin,{...feed,protection_tracker:{...tracker,authority:{...tracker.authority,portfolio_execution:true}}})
 ]) assert.doesNotMatch(result.text,/pullback-trin [1-5]\/5/);
});

test('inherited risk renewal age: fresh carry, stale carry and missing origin',()=>{
 const origin={public_issue_number:32,issued_date_utc:'2026-11-02'};
 const at=iso=>Date.parse(iso);
 assert.equal(INHERITED_RISK_MAX_AGE_DAYS,14);
 // Fresh: the next weekly issue carries the assessment (7 to 13 whole days old).
 assert.deepEqual(inheritedRiskRenewal(origin,at('2026-11-09T08:00:00Z')),
  {state:'RECENT',last_renewed_utc:'2026-11-02',public_issue_number:32,age_days:7,max_age_days:14});
 assert.equal(inheritedRiskRenewal(origin,at('2026-11-15T23:59:59Z')).state,'RECENT');
 assert.equal(inheritedRiskRenewal(origin,at('2026-11-15T23:59:59Z')).age_days,13);
 // Stale from day 14, when the second weekly renewal is due, and the live case of 2 December.
 assert.deepEqual(inheritedRiskRenewal(origin,at('2026-11-16T00:00:00Z')),
  {state:'STALE',last_renewed_utc:'2026-11-02',public_issue_number:32,age_days:14,max_age_days:14});
 assert.equal(inheritedRiskRenewal(origin,at('2026-11-17T00:00:00Z')).state,'STALE');
 assert.deepEqual(inheritedRiskRenewal(origin,at('2026-12-02T06:55:00Z')),
  {state:'STALE',last_renewed_utc:'2026-11-02',public_issue_number:32,age_days:30,max_age_days:14});
 // Missing or malformed: no age and no label, never a guessed date.
 for(const bad of [null,undefined,{},{public_issue_number:32},{issued_date_utc:'2026-11-02'},
   {...origin,issued_date_utc:'2026-11-31'},{...origin,issued_date_utc:'2026-11-02T00:00:00Z'},
   {...origin,issued_date_utc:20261102},{...origin,public_issue_number:0},{...origin,public_issue_number:'32'}])
  assert.equal(inheritedRiskRenewal(bad,at('2026-12-02T00:00:00Z')),null);
 assert.equal(inheritedRiskRenewal(origin,at('2026-11-01T23:00:00Z')),null,'origin after now');
 assert.equal(inheritedRiskRenewal(origin,NaN),null);assert.equal(inheritedRiskRenewal(origin,'2026-12-02'),null);
});

test('descriptive hourly close is shown only for fresh USDT prices strictly below the frozen weekly floor',()=>{
 const forecastWeek='2026-W47';
 const closed='2026-11-21T11:00:00Z', available='2026-11-21T11:14:00Z';
 const auto={packet_generated_at_utc:available,normalized_state:{live_market:{
   observation_open_utc:'2026-11-21T10:00:00Z',btc_usdt:57500,eth_usdt:1600,
   observation_semantics:'COMPLETED_1H_CANDLE_CLOSE_VALUE_ON_CANDLE_OPEN_LABEL'}},
   source_health:{hourly_market:{status:'PASS',classification:'GITHUB_POINTER_TARGET_CHAIN_VALID',
    freshness:{status:'PASS',source_observation_freshness:{status:'PASS',timestamp:closed,max_age_seconds:10800}}}}};
 const day=Array.from({length:7},(_,i)=>({day:i+1,low:1}));
 const freeze={btc_range_low:60000,eth_range_low:1600,price_quote:{BTC:'USDT',ETH:'USDT'},
   daily_price_path:{contract:'CN_FROZEN_DAILY_PRICE_PATH_v1',forecast_week:forecastWeek,
    BTC:{points:day},ETH:{points:day}}};
 const pointer={iso_year:2026,iso_week:47}, pkg={generated_unix:Date.parse('2026-11-16T08:35:53Z')/1000};
 const fit=(prices=auto,floors=freeze)=>hourlyFloorReadback(prices,floors,pointer,pkg);
 const nowMs=Date.parse('2026-11-21T12:00:00Z');
 const render=(hourly,options={},health)=>hourlyFloorBanner({
   full_stack:{hourly_floor_observation:hourly},public_data_health:health},
   {forecastWeek,nowMs,...options});
 const data=fit();
 const result=render(data);
 assert.equal(result.age,'Data 60 min gammel.');
 assert.equal(result.lines.length,1);
 assert.match(result.lines[0],/^BTC: Seneste timelukkekurs .*11:00 UTC.*ugebund.*beskrivende observation$/);
 assert.deepEqual(render(fit(auto,{...freeze,btc_range_low:57500})).lines,[]);
 assert.deepEqual(render(fit(auto,{...freeze,btc_range_low:57499})).lines,[]);
 assert.deepEqual(render(fit(auto,{...freeze,price_quote:{BTC:'USD',ETH:'USDT'}})).lines,[]);
 assert.deepEqual(render(null),{age:'',lines:[]});
 assert.deepEqual(render(data,{nowMs:Date.parse('2026-11-21T14:00:00Z')}),{age:'',lines:[]});
 assert.deepEqual(render(data,{nowMs:Date.parse('2026-11-21T11:03:00Z')}),{age:'',lines:[]});
 assert.deepEqual(render(data,{}, {hourly_status:'COMPLETE',latest_complete_market_hour_utc:'2026-11-21T12:00:00Z'}),{age:'',lines:[]});
 assert.deepEqual(render(data,{forecastWeek:'2026-W48'}),{age:'',lines:[]});
 const invalid=structuredClone(auto);
 invalid.source_health.hourly_market.freshness.source_observation_freshness.timestamp=available;
 assert.equal(fit(invalid),null);
});

test('completed daily ETH breach is descriptive, week and observed-row bound in both languages',()=>{
 const forecastWeek='2026-W48',day='2026-11-27',closed='2026-11-28T00:00:00Z';
 const band={contract:'CN_BAND_STATUS_v2',authority:'DESCRIPTIVE_ONLY_NO_SCORE_RISK_OR_ACTION',forecast_week:forecastWeek,
  quote:'USDT',daily_floor_status:'BREACHED',forecast_floor_status:'NOT_BREACHED',
  original_freeze:{public_issue_number:35,machine_package_sha256:'a'.repeat(64)},
  days:[{day_utc:day,state:'OBSERVED',candle_close_utc:closed,assets:{ETH:{close_below_daily_floor:true,close:1662.48,daily_floor:1668.32}}}],
  first_daily_floor_breach:{ETH:{day_utc:day,breach_at_utc:closed,close:1662.48,floor:1668.32}}};
 const packet={issued_at_utc:closed,weekly_context:{status:'ALIGNED',forecast_week:forecastWeek,public_issue_number:35},cn_band_status:band};
 const read=(lang,week=forecastWeek)=>completedDailyFloorLines(packet,{forecastWeek:week,lang,nowMs:Date.parse(closed)});
 assert.match(read('da')[0],/ETH lukkede/);
 assert.match(read('en')[0],/ETH closed/);
 assert.deepEqual(read('en','2026-W49'),[]);
 band.days[0].state='PENDING';
 assert.deepEqual(read('da'),[]);
 band.days[0].state='OBSERVED';
 band.original_freeze.machine_package_sha256=null;
 assert.deepEqual(read('en'),[]);
});

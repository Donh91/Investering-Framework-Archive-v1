import test from 'node:test';
import assert from 'node:assert/strict';
import {KOMPAS_HORIZONS,forwardPathRows,kompasHorizonStatusRows} from './kompas-horizon-status.mjs';
// Exercise the new source-issued weekly price companion on the existing required CI path.
import './original-week-price-readback.test.mjs';

const compass={
  contract:'PUBLIC_COMPASS_PROJECTION_v1',data_status:'OK',compass_id:'CMP-TEST-1',
  market_now:{directional_state:'BULLISH',new_price_observation:true,market_observation_open_utc:'2026-11-25T09:00:00Z',predecessor_market_observation_open_utc:'2026-11-25T08:00:00Z'},
  horizons:{
    NEXT_1_3D:{expected_direction:'UP'},
    NEXT_5_7D:{expected_direction:'MIXED'},
    NEXT_2_3W:{expected_direction:'DOWN'}
  }
};
const view={compass:{state:'FRESH',permit_path_live_gates:true,compass_id:'CMP-TEST-1'}};
const by=(rows,id)=>rows.find(row=>row.id===id);
const strategicTrace={
 contract:'CN_PREMIUM_SOURCE_TRACE_v1',status:'PARTIAL_OR_DEGRADED',
 sources:[{id:'official',status:'UNAVAILABLE'},{id:'strategic',status:'BOUND_WEEKLY_ANCHOR'}],
 long_horizons:[{id:'21_30d',owner:'CYCLE_NAVIGATOR_STRATEGIC_CONTEXT',direction:'DOWN'}]
};
const sourceBoundStrategy={contract:'CN_PUBLIC_FORWARD_OUTLOOK_v1',
 status:'FROZEN_CONTEXT_ONLY',strategic:{available:true,btc_direction:'DOWN'}};

test('Forward Path reuses source windows and marks unsupported exact horizons unavailable',()=>{
 const options={compass,view,observationCurrent:true,now:Date.parse('2026-11-25T11:00:00Z'),
  trace:strategicTrace,strategic:sourceBoundStrategy,lang:'en'};
 const read=overrides=>forwardPathRows(kompasHorizonStatusRows({...options,...overrides}),{lang:'en'});
 const rows=read();
 for(const [id,status] of [
  ['NOW','CURRENT_OBSERVATION'],['H1_3D','OFFICIAL_DIRECTION_ONLY'],['H5_7D','OFFICIAL_DIRECTION_ONLY'],
  ['H2_3W','OFFICIAL_DIRECTION_ONLY'],['H21_30D','VERIFIED_STRATEGIC_CONTEXT_ONLY']
 ])assert.equal(by(rows,id).status,status);
 for(const id of ['H0_12H','H8_14D','H15_21D','H22_30D','H4_6W','H4_8W']){
  assert.equal(by(rows,id).status,'UNAVAILABLE');
  assert.ok(by(rows,id).sourceLabel);
 }
 assert.notEqual(by(rows,'H22_30D').value,by(rows,'H21_30D').value);
 assert.equal(by(read({view:{compass:{...view.compass,compass_id:'DIFFERENT'}}}),'H1_3D').status,'UNAVAILABLE');
 const changed={...compass,horizons:{...compass.horizons,NEXT_1_3D:{expected_direction:'DOWN'}}};
 assert.equal(by(read({compass:changed}),'H1_3D').value,'Falling');
 const missing=read({strategic:null});
 assert.equal(by(missing,'H21_30D').status,'UNAVAILABLE');
});

test('all 14 exact source-contract horizons are represented once, in canonical order',()=>{
  const ids=KOMPAS_HORIZONS.map(x=>x[0]);
  assert.equal(ids.length,14);
  assert.equal(new Set(ids).size,14);
  assert.deepEqual(ids,['NOW','H0_12H','H24H','H1_3D','H5_7D','H8_14D','H15_21D','H2_3W','H21_30D','H4_8W','H1_3M','H3_6M','H6_9M','H9_12M']);
  const actual=kompasHorizonStatusRows({compass,view,observationCurrent:true});
  assert.deepEqual(actual.rows.map(r=>r.id),ids);
  assert.equal(actual.contract,'CN_KOMPAS_PRO_14_HORIZON_PRESENTATION_v1');
});

test('official verified horizons show source directions, not numeric price targets',()=>{
  const {rows,officialSourceCurrent}=kompasHorizonStatusRows({compass,view,observationCurrent:true});
  assert.equal(officialSourceCurrent,true);
  assert.deepEqual(['H1_3D','H5_7D','H2_3W'].map(k=>by(rows,k).tone),['up','mixed','down']);
  for(const id of ['H1_3D','H5_7D','H2_3W']){
    assert.equal(by(rows,id).status,'OFFICIAL_DIRECTION_ONLY');
    assert.match(by(rows,id).priceLabel,/ikke kursmål/);
  }
  assert.equal(by(rows,'H24H').status,'PENDING');
  assert.equal(by(rows,'H21_30D').status,'NONBINDING_CONTEXT');
  for(const x of rows)assert.equal(x.sourceStatus==='OFFICIAL_SOURCE_DIRECTION_ONLY'||x.sourceStatus==='NOT_ISSUED_IN_THIS_VIEW',true);
});

test('now and 0-12h remain observed momentum and never a future forecast',()=>{
  const now=Date.parse('2026-11-25T11:00:00Z');
  const fresh=kompasHorizonStatusRows({compass,view,observationCurrent:true,now}).rows;
  assert.equal(by(fresh,'NOW').status,'CURRENT_OBSERVATION');
  assert.equal(by(fresh,'H0_12H').status,'CURRENT_OBSERVATION');
  assert.match(by(fresh,'H0_12H').sourceLabel,/ikke prognose/);
  const stale=kompasHorizonStatusRows({compass,view,observationCurrent:false}).rows;
  assert.equal(by(stale,'NOW').status,'OBSERVATION_UNAVAILABLE');
  assert.equal(by(stale,'H0_12H').tone,'missing');
  const delayed=kompasHorizonStatusRows({compass,view,observationCurrent:true,now:Date.parse('2026-11-25T11:31:00Z')}).rows;
  assert.equal(by(delayed,'NOW').status,'OBSERVATION_UNAVAILABLE');
  assert.equal(by(delayed,'NOW').value,'Måling forsinket · 91 min');
  assert.equal(by(delayed,'H0_12H').value,by(delayed,'NOW').value);
  const noNew={...compass,market_now:{...compass.market_now,new_price_observation:false}};
  assert.equal(by(kompasHorizonStatusRows({compass:noNew,view,observationCurrent:true,now}).rows,'NOW').value,'Ingen ny måling · 60 min');
});

test('expired, wrong ID, fake contract and invalid official direction all fail closed',()=>{
  for(const v of [
    {...view,compass:{...view.compass,state:'EXPIRED'}},
    {...view,compass:{...view.compass,compass_id:'CMP-SPOOF'}},
    {...view,compass:{...view.compass,permit_path_live_gates:false}}
  ]){
    const x=kompasHorizonStatusRows({compass,view:v});
    assert.equal(x.officialSourceCurrent,false);
    for(const id of ['NOW','H0_12H','H1_3D','H5_7D','H2_3W','H21_30D']){
      assert.equal(by(x.rows,id).status,'SOURCE_UNAVAILABLE');
      assert.equal(by(x.rows,id).tone,'missing');
    }
    // Nonissued research type is a timeless truth, not stale market data.
    assert.equal(by(x.rows,'H24H').status,'PENDING');
    assert.equal(by(x.rows,'H8_14D').status,'RESEARCH_ONLY');
    assert.equal(by(x.rows,'H9_12M').status,'SCENARIO_ONLY');
  }
  const fake=kompasHorizonStatusRows({compass:{...compass,contract:'FAKE'},view});
  assert.equal(fake.officialSourceCurrent,false);
  const corrupt={...compass,horizons:{...compass.horizons,NEXT_5_7D:{expected_direction:'BUY'}}};
  assert.equal(by(kompasHorizonStatusRows({compass:corrupt,view}).rows,'H5_7D').status,'SOURCE_UNAVAILABLE');
});

test('English labels remain explicit about research/price/authority boundaries',()=>{
  const rows=kompasHorizonStatusRows({compass,view,lang:'en',observationCurrent:true}).rows;
  assert.equal(by(rows,'H1_3D').value,'Rising');
  assert.equal(by(rows,'H8_14D').value,'Research, not issued');
  assert.equal(by(rows,'H21_30D').value,'Strategic context pending');
  assert.equal(by(rows,'H9_12M').value,'Scenario not issued');
  assert.equal(by(rows,'H24H').value,'Not issued');
  assert.ok(rows.every(r=>!('low' in r)&&!('high' in r)&&!('expected_close' in r)));
});

test('verified 21-30d BTC strategic direction is nonbinding and not a price target',()=>{
 const {rows}=kompasHorizonStatusRows({compass,view,
  strategic:sourceBoundStrategy,trace:strategicTrace});
 const r=by(rows,'H21_30D');
 assert.equal(r.status,'VERIFIED_STRATEGIC_CONTEXT_ONLY');
 assert.equal(r.sourceStatus,'STRATEGIC_SOURCE_NONBINDING');
 assert.equal(r.tone,'down');
 assert.equal(r.value,'Faldende');
 assert.match(r.sourceLabel,/ikke-bindende/);
 assert.match(r.priceLabel,/ikke kursmål/);
 assert.equal(by(rows,'H1_3M').status,'SCENARIO_ONLY');
});

test('unverified strategic evidence is never treated as an issued official forecast',()=>{
 for(const strategic of [
  {contract:'FAKE',status:'FROZEN_CONTEXT_ONLY',strategic:{available:true,btc_direction:'UP'}},
  {contract:'CN_PUBLIC_FORWARD_OUTLOOK_v1',status:'UNAVAILABLE',strategic:{available:true,btc_direction:'UP'}},
  {contract:'CN_PUBLIC_FORWARD_OUTLOOK_v1',status:'FROZEN_CONTEXT_ONLY',strategic:{available:true,btc_direction:'BUY'}},
  {contract:'CN_PUBLIC_FORWARD_OUTLOOK_v1',status:'FROZEN_CONTEXT_ONLY',strategic:{available:false,btc_direction:'UP'}}
 ]){
  const {rows}=kompasHorizonStatusRows({compass,view,strategic});
  assert.equal(by(rows,'H21_30D').status,'NONBINDING_CONTEXT');
 }
 const strategic={contract:'CN_PUBLIC_FORWARD_OUTLOOK_v1',status:'FROZEN_CONTEXT_ONLY',
  strategic:{available:true,btc_direction:'DOWN'}};
 const expired={...view,compass:{...view.compass,state:'EXPIRED'}};
 assert.equal(by(kompasHorizonStatusRows({compass,view:expired,strategic}).rows,'H21_30D').status,'SOURCE_UNAVAILABLE');
});


test('frozen verified strategic context survives official expiry without upgrading daily forecast',()=>{
 const expired={...view,compass:{...view.compass,state:'EXPIRED'}};
 const result=kompasHorizonStatusRows({compass,view:expired,strategic:sourceBoundStrategy,
  trace:strategicTrace,lang:'da'});
 assert.equal(result.officialSourceCurrent,false);
 assert.equal(by(result.rows,'H1_3D').status,'SOURCE_UNAVAILABLE');
 assert.equal(by(result.rows,'NOW').status,'SOURCE_UNAVAILABLE');
 const long=by(result.rows,'H21_30D');
 assert.equal(long.status,'VERIFIED_STRATEGIC_CONTEXT_ONLY');
 assert.equal(long.sourceStatus,'STRATEGIC_SOURCE_NONBINDING');
 assert.equal(long.value,'Faldende');
 assert.match(long.sourceLabel,/Tidligere udstedt.*ikke-bindende/);
 assert.match(long.priceLabel,/ikke kursmål/);
 assert.equal(by(result.rows,'H8_14D').value,'Research, ikke udstedt');
 assert.equal(by(result.rows,'H1_3M').value,'Scenarie ikke udstedt');
});

test('spoofed/stale/missing trace cannot resurrect strategic context after official expiry',()=>{
 const expired={...view,compass:{...view.compass,state:'EXPIRED'}};
 const falsifiers=[
  null,
  {...strategicTrace,contract:'UNTRUSTED'},
  {...strategicTrace,status:'UNVERIFIED'},
  {...strategicTrace,sources:[{id:'strategic',status:'UNAVAILABLE'}]},
  {...strategicTrace,long_horizons:[{id:'21_30d',owner:'UNTRUSTED',direction:'DOWN'}]},
  {...strategicTrace,long_horizons:[{id:'21_30d',owner:'CYCLE_NAVIGATOR_STRATEGIC_CONTEXT',direction:'UNAVAILABLE'}]}
 ];
 for(const trace of falsifiers){
  const x=kompasHorizonStatusRows({compass,view:expired,strategic:sourceBoundStrategy,trace});
  assert.equal(by(x.rows,'H21_30D').status,'SOURCE_UNAVAILABLE');
  assert.equal(by(x.rows,'H1_3D').status,'SOURCE_UNAVAILABLE');
  assert.equal(by(x.rows,'H9_12M').status,'SCENARIO_ONLY');
 }
 const fake={...sourceBoundStrategy,contract:'UNTRUSTED'};
 assert.equal(by(kompasHorizonStatusRows({compass,view:expired,strategic:fake,
  trace:strategicTrace}).rows,'H21_30D').status,'SOURCE_UNAVAILABLE');
});


test('verified NO_EDGE is an explicit abstention, not missing source or directional authority',()=>{
  for(const [id,key] of [['H1_3D','NEXT_1_3D'],['H5_7D','NEXT_5_7D'],['H2_3W','NEXT_2_3W']]){
    const source={...compass,horizons:{...compass.horizons,[key]:{expected_direction:'NO_EDGE'}}};
    for(const lang of ['da','en']){
      const row=by(kompasHorizonStatusRows({compass:source,view,lang}).rows,id);
      assert.equal(row.status,'NONBINDING_CONTEXT');
      assert.equal(row.sourceStatus,'OFFICIAL_SOURCE_NO_EDGE');
      assert.equal(row.tone,'missing');
      assert.equal(row.value,lang==='da'?'Ingen påvist edge':'No proven edge');
      assert.match(row.priceLabel,lang==='da'?/Ingen retningsprognose/:/No directional forecast/);
      for(const bad of [
        {...view,compass:{...view.compass,state:'EXPIRED'}},
        {...view,compass:{...view.compass,compass_id:'OTHER'}},
        {...view,compass:{...view.compass,permit_path_live_gates:false}}
      ])assert.equal(by(kompasHorizonStatusRows({compass:source,view:bad,lang}).rows,id).status,'SOURCE_UNAVAILABLE');
      const corrupt={...source,horizons:{...source.horizons,[key]:{expected_direction:'UNKNOWN'}}};
      assert.equal(by(kompasHorizonStatusRows({compass:corrupt,view,lang}).rows,id).status,'SOURCE_UNAVAILABLE');
    }
  }
});

test('verified 5-7d NO_EDGE retains independently frozen price readback without implying direction',()=>{
  const source={...compass,horizons:{...compass.horizons,NEXT_5_7D:{expected_direction:'NO_EDGE'}}};
  const originalWeekPrice={status:'SOURCE_ISSUED_BOTH',forecast_week:'2026-W47',
    BTC:{expected_last_daily_close:65000,week_daily_low_min:60000,week_daily_high_max:70000},
    ETH:{expected_last_daily_close:2000}};
  const r=by(kompasHorizonStatusRows({compass:source,view,originalWeekPrice}).rows,'H5_7D');
  assert.equal(r.status,'NONBINDING_CONTEXT');
  assert.equal(r.sourceStatus,'OFFICIAL_SOURCE_NO_EDGE');
  assert.match(r.priceLabel,/Oprindeligt frosset 2026-W47/);
});

test('Forward Path never presents a frozen week close as a rolling 5–7d price',()=>{
 const originalWeekPrice={status:'SOURCE_ISSUED_BOTH',forecast_week:'2026-W47',
  BTC:{expected_last_daily_close:65000,week_daily_low_min:60000,week_daily_high_max:70000},
  ETH:{expected_last_daily_close:2000}};
 for(const now of [Date.parse('2026-11-22T12:00Z'),Date.parse('2026-11-23T00:30Z')]){
  for(const [expected_direction,current,status] of [
   ['UP',true,'OFFICIAL_DIRECTION_ONLY'],['NO_EDGE',true,'NONBINDING_CONTEXT'],
   ['UP',false,'UNAVAILABLE']
  ]){
   const source={...compass,horizons:{...compass.horizons,NEXT_5_7D:{expected_direction}}};
   const eligibleView=current?view:{...view,compass:{...view.compass,state:'EXPIRED'}};
   const matrix=kompasHorizonStatusRows({compass:source,view:eligibleView,originalWeekPrice,now});
   const row=by(forwardPathRows(matrix),'H5_7D');
   assert.equal(row.status,status);
   const label=status==='UNAVAILABLE'?undefined:expected_direction==='NO_EDGE'?
    'Ingen retningsprognose eller kursmål':'Retning, ikke kursmål';
   assert.equal(row.priceLabel,label);
   assert.match(by(matrix.rows,'H5_7D').priceLabel,/Oprindeligt frosset 2026-W47/);
  }
 }
});

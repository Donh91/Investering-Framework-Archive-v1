import test from 'node:test';
import assert from 'node:assert/strict';
import {readOfficialGraphB,replayObservedUntil} from './official-source-adapter.mjs';

const start='2026-10-19T00:00:00Z',end='2026-10-26T00:00:00Z';
function fixture(){
 const hourly=['2026-10-19T01:00:00Z','2026-10-19T02:00:00Z','2026-10-19T04:00:00Z'];
 const d3='2026-10-21T00:00:00Z',d5='2026-10-23T00:00:00Z';
 const score={day_1_2:{window_start_utc:start,scoring_start_utc:'2026-10-19T06:00:00Z',window_end_utc:d3},
  day_3_4:{window_start_utc:d3,window_end_utc:d5},day_5_7:{window_start_utc:d5,window_end_utc:end}};
 const rows=['day_1_2','day_3_4','day_5_7'].flatMap(w=>['BTC','ETH'].map(asset=>({
  asset,window:w,forecast_low:asset==='BTC'?78000:1900,forecast_high:asset==='BTC'?86000:2600
 })));
 return {
  schema:'CN_PUBLIC_SNAPSHOT_V2',public_series:{current_public_projection:{public_issue_number:30,forecast_week:'2026-W43'}},
  public_live_precision:{
   contract:'CN_PUBLIC_LIVE_PRICE_PRECISION_v1',public_issue_number:30,forecast_week:'2026-W43',
   freshness_sla_minutes:90,frozen_at_utc:'2026-10-19T05:19:14Z',window_scores:score,rows,
   daily_observations:{contract:'CN_PUBLIC_DAILY_OBSERVATIONS_v1',observed_through_utc:hourly[2]},
   hourly_price_path:{contract:'CN_PUBLIC_HOURLY_PRICE_PATH_v1',source:'HOURLY_SPOT_PASS_ONLY',
    semantics:'OBSERVED_HOURLY_CLOSE_NOT_A_PROSPECTIVE_FORECAST',public_issue_number:30,
    forecast_week:'2026-W43',observed_through_utc:hourly[2],
    BTC:hourly.map((t,i)=>({observed_at_utc:t,close:82000+i*100})),
    ETH:hourly.map((t,i)=>({observed_at_utc:t,close:2400+i*5}))},
   daily_price_path:{contract:'CN_FROZEN_DAILY_PRICE_PATH_v1',forecast_week:'2026-W43',
    BTC:{status:'UNAVAILABLE',points:[]},ETH:{status:'UNAVAILABLE',points:[]}}
  }
 };
}
function bindSameQuotedNativeSource(v){
 v.public_live_precision.price_quote_labels={
  contract:'CN_PUBLIC_PRICE_QUOTE_LABELS_v1',
  actual_native_spot:{BTC:'USDT',ETH:'USDT'},
  forecast_model_declared:{BTC:'USDT',ETH:'USDT'},
  conversion_applied:false,proof_authority:false,comparison_precision_eligible:false
 };
 return v;
}
const now='2026-10-19T04:20:00Z';
test('W43 genuine ranges+actual does NOT become an invented blue forecast',()=>{
 const m=readOfficialGraphB(fixture(),'BTC',{now_utc:now});
 assert.equal(m.source_status,'SOURCE_BOUNDED');
 assert.equal(m.forecast_status,'UNAVAILABLE');assert.deepEqual(m.forecast,[]);
 assert.equal(m.bands.length,3);assert.equal(m.hourly_observations.length,3);
 assert.equal(m.actual_segments.length,2); // exact 03:00 UTC missing gap
 assert.equal(m.live_freshness,'FRESH');
});
test('range windows cannot borrow another ISO week label even with valid 7-day duration',()=>{
 const proper=readOfficialGraphB(fixture(),'BTC',{now_utc:now});
 assert.equal(proper.source_status,'SOURCE_BOUNDED');
 for(const mislabeled of ['2026-W44','2026-W45','2026-W53']){
   const v=fixture(),m=v.public_live_precision;
   v.public_series.current_public_projection.forecast_week=mislabeled;
   m.forecast_week=mislabeled;
   m.hourly_price_path.forecast_week=mislabeled;
   m.daily_price_path.forecast_week=mislabeled;
   const output=readOfficialGraphB(v,'BTC',{now_utc:now});
   assert.equal(output.source_reason,'FROZEN_WEEK_BOUNDS_INVALID',mislabeled);
   assert.equal(output.source_status,'UNAVAILABLE',mislabeled);
   assert.deepEqual(output.bands,[],mislabeled);
   assert.deepEqual(output.forecast,[],mislabeled);
 }
});
test('wrong issue/asset/clock/source provenance FAIL CLOSED',()=>{
 const v=fixture();v.public_live_precision.public_issue_number=31;
 assert.equal(readOfficialGraphB(v,'BTC',{now_utc:now}).source_reason,'PUBLIC_WEEK_OR_ISSUE_MISMATCH');
 assert.equal(readOfficialGraphB(fixture(),'SOL',{now_utc:now}).source_reason,'UNSUPPORTED_ASSET');
 assert.equal(readOfficialGraphB(fixture(),'ETH',{now_utc:'invalid'}).source_reason,'NOW_CLOCK_UNVERIFIED');
 const x=fixture();x.public_live_precision.hourly_price_path.source='MODEL_OUTPUT';
 assert.equal(readOfficialGraphB(x,'BTC',{now_utc:now}).source_reason,'HOURLY_SOURCE_PROVENANCE_INVALID');
});
test('duplicates, future points and non-hourly observations are rejected',()=>{
 const v=fixture();v.public_live_precision.hourly_price_path.BTC[1].observed_at_utc=
    v.public_live_precision.hourly_price_path.BTC[0].observed_at_utc;
 assert.equal(readOfficialGraphB(v,'BTC',{now_utc:now}).source_reason,'HOURLY_SAMPLES_UNVERIFIED');
 const n=fixture();n.public_live_precision.hourly_price_path.BTC[2].observed_at_utc='2026-10-19T04:30:00Z';
 assert.equal(readOfficialGraphB(n,'BTC',{now_utc:now}).source_reason,'HOURLY_SAMPLES_UNVERIFIED');
});
test('prospective PUBLISHED is only a structurally valid 7-day source path, never a generated line',()=>{
 const v=bindSameQuotedNativeSource(fixture());
 v.public_live_precision.daily_price_path.BTC={status:'PUBLISHED',points:Array.from({length:7},(_,i)=>({
  day:i+1,low:81000,high:84000,expected_close:82000+i*100
 }))};
 const m=readOfficialGraphB(v,'BTC',{now_utc:'2026-10-19T06:00:00Z'});
 assert.equal(m.forecast_status,'SOURCE_ISSUED');assert.equal(m.forecast.length,7);
 const bad=fixture();bad.public_live_precision.daily_price_path.BTC={status:'PUBLISHED',points:[{day:1,expected_close:82000}]};
 assert.equal(readOfficialGraphB(bad,'BTC',{now_utc:now}).forecast_status,'PUBLISHED_INVALID_FAIL_CLOSED');
 assert.equal(readOfficialGraphB(bad,'BTC',{now_utc:now}).forecast.length,0);
});
test('stale quotes NEVER claim current market price; replay never anticipates outcome',()=>{
 const m=readOfficialGraphB(fixture(),'BTC',{now_utc:'2026-10-19T08:00:00Z'});
 assert.equal(m.live_freshness,'STALE');assert.equal(m.is_current_quote,false);
 const r=replayObservedUntil(m,'2026-10-19T02:00:00Z');
 assert.equal(r.flat().length,2);assert.equal(m.hourly_observations.length,3);
});
test('mismatched release lineage fails closed',()=>{
 const m=readOfficialGraphB(fixture(),'ETH',{now_utc:now,publication_lineage:{
  contract:'CN_PUBLICATION_LINEAGE_RELEASE_RECEIPT_v1',
  forecast_week:'2026-W42',public_issue_number:30,source_to_public_equality:'PASS',last_observed_close_utc:'2026-10-19T04:00:00Z'
 }});
 assert.equal(m.source_reason,'PUBLIC_RELEASE_LINEAGE_MISMATCH');
});

test('post-cutoff or future-issued published daily path is rejected',()=>{
 const v=fixture();v.public_live_precision.daily_price_path.BTC={
   status:'PUBLISHED',points:Array.from({length:7},(_,i)=>({
    day:i+1,low:81000,high:84000,expected_close:82000+i*100
   }))
 };
 assert.equal(readOfficialGraphB(v,'BTC',{now_utc:'2026-10-19T04:20:00Z'}).forecast.length,0);
 v.public_live_precision.frozen_at_utc='2026-10-21T06:00:00Z';
 assert.equal(readOfficialGraphB(v,'BTC',{now_utc:'2026-10-21T07:00:00Z'}).forecast.length,0);
});

test('blue path must have frozen at source before first scored hour (no hindsight)',()=>{
 const sample=bindSameQuotedNativeSource(fixture());
 sample.public_live_precision.daily_price_path.BTC={status:'PUBLISHED',points:Array.from({length:7},(_,i)=>({
   day:i+1,low:80000,high:85000,expected_close:82000+i*100
 }))};
 const issued=sample.public_live_precision.frozen_at_utc;
 assert.equal(issued,'2026-10-19T05:19:14Z');
 assert.equal(readOfficialGraphB(sample,'BTC',{now_utc:'2026-10-19T06:05:00Z'}).forecast_status,'SOURCE_ISSUED');
 sample.public_live_precision.frozen_at_utc='2026-10-19T06:05:01Z';
 assert.equal(readOfficialGraphB(sample,'BTC',{now_utc:'2026-10-19T08:00:00Z'}).forecast_status,
   'PUBLISHED_INVALID_FAIL_CLOSED');
});

test('one asset stale despite fresh shared ETH/global cutoff is NEVER shown as current BTC',()=>{
 const x=fixture(),h=x.public_live_precision.hourly_price_path;
 h.ETH.push({observed_at_utc:'2026-10-19T05:00:00Z',close:2440});
 h.ETH.push({observed_at_utc:'2026-10-19T06:00:00Z',close:2460});
 h.observed_through_utc='2026-10-19T06:00:00Z';
 x.public_live_precision.daily_observations.observed_through_utc='2026-10-19T06:00:00Z';
 const nowTime='2026-10-19T06:20:00Z';
 const btc=readOfficialGraphB(x,'BTC',{now_utc:nowTime});
 const eth=readOfficialGraphB(x,'ETH',{now_utc:nowTime});
 assert.equal(btc.source_status,'SOURCE_BOUNDED');
 assert.equal(btc.last_observed_at_utc,'2026-10-19T04:00:00Z');
 assert.equal(btc.provenance_observed_through_utc,'2026-10-19T06:00:00Z');
 assert.equal(btc.live_freshness,'STALE');
 assert.equal(btc.is_current_quote,false);
 assert.equal(eth.live_freshness,'FRESH');
 assert.equal(eth.last_observed_at_utc,'2026-10-19T06:00:00Z');
 assert.equal(eth.is_current_quote,true);
});
test('empty selected asset can never borrow other asset current quote',()=>{
 const x=fixture();
 x.public_live_precision.hourly_price_path.BTC=[];
 const m=readOfficialGraphB(x,'BTC',{now_utc:now});
 assert.equal(m.source_status,'SOURCE_BOUNDED');
 assert.equal(m.last_observed_at_utc,null);
 assert.equal(m.live_freshness,'STALE');
 assert.equal(m.is_current_quote,false);
 assert.equal(m.hourly_observations.length,0);
});


test('a midweek backfill cannot turn retrospective daily prices into original blue forecast',()=>{
 const v=fixture();
 v.public_live_precision.frozen_at_utc='2026-10-20T08:00:00Z';
 v.public_live_precision.window_scores.day_1_2.scoring_start_utc='2026-10-20T09:00:00Z';
 v.public_live_precision.scoring_valid_from_utc='2026-10-20T09:00:00Z';
 v.public_live_precision.daily_price_path.BTC={status:'PUBLISHED',points:Array.from({length:7},(_,i)=>({
  day:i+1,low:81000,high:84000,expected_close:82000+i*100
 }))};
 const result=readOfficialGraphB(v,'BTC',{now_utc:'2026-10-20T10:00:00Z'});
 assert.equal(result.forecast_status,'PUBLISHED_INVALID_FAIL_CLOSED');
 assert.equal(result.forecast.length,0);
});

test('seven original frozen daily high/low points become source-bound graphic data only',()=>{
 const v=bindSameQuotedNativeSource(fixture()),m=v.public_live_precision;
 m.daily_range_plan={contract:'CN_FROZEN_DAILY_RANGE_PLAN_v1',forecast_week:'2026-W43',
  BTC:{status:'PUBLISHED',reason:'Original research',
   points:Array.from({length:7},(_,i)=>({day:i+1,low:79000+i*100,high:85000+i*100,
    why:'Prospective weekly structure assessed before outcomes',
    invalidate_if:'Weekly support is invalidated'}))},
  ETH:{status:'UNAVAILABLE',reason:'No source-based timing',points:[]}};
 const out=readOfficialGraphB(v,'BTC',{now_utc:'2026-10-19T08:20:00Z'});
 assert.equal(out.daily_range_status,'SOURCE_ISSUED');
 assert.equal(out.daily_ranges.length,7);
 assert.equal(out.forecast_status,'UNAVAILABLE');
 assert.deepEqual(out.forecast,[]);
 assert.equal(out.daily_ranges[0].low,79000);
 assert.equal(out.daily_ranges[6].day,7);
 assert.equal(readOfficialGraphB(v,'ETH',{now_utc:'2026-10-19T08:20:00Z'}).daily_range_status,'UNAVAILABLE');
 m.daily_range_plan.BTC.points[3].day=6;
 assert.equal(readOfficialGraphB(v,'BTC',{now_utc:'2026-10-19T08:20:00Z'}).daily_range_status,'PUBLISHED_INVALID_FAIL_CLOSED');
 m.daily_range_plan.BTC.points[3].day=4;
 m.frozen_at_utc='2026-10-19T06:00:00Z'; // first eligible observation already began
 assert.equal(readOfficialGraphB(v,'BTC',{now_utc:'2026-10-19T08:20:00Z'}).daily_range_status,'PUBLISHED_INVALID_FAIL_CLOSED');
});

test('source-quote disclosure keeps actual USDT separate from unverified model envelope and never converts',()=>{
 const source=fixture();
 const missing=readOfficialGraphB(source,'BTC',{now_utc:now});
 assert.equal(missing.actual_quote_unit,'UNAVAILABLE');
 assert.equal(missing.forecast_declared_quote_unit,'UNAVAILABLE');
 source.public_live_precision.price_quote_labels={
  contract:'CN_PUBLIC_PRICE_QUOTE_LABELS_v1',
  actual_native_spot:{BTC:'USDT',ETH:'USDT'},
  forecast_model_declared:{BTC:'USD',ETH:'UNAVAILABLE'},
  conversion_applied:false,proof_authority:false,comparison_precision_eligible:false
 };
 const btc=readOfficialGraphB(source,'BTC',{now_utc:now});
 const eth=readOfficialGraphB(source,'ETH',{now_utc:now});
 assert.equal(btc.actual_quote_unit,'USDT');
 assert.equal(btc.forecast_declared_quote_unit,'USD');
 assert.equal(eth.actual_quote_unit,'USDT');
 assert.equal(eth.forecast_declared_quote_unit,'UNAVAILABLE');
 assert.equal(btc.bands[0].forecast_low,78000);
 assert.equal(btc.hourly_observations[0].value,82000);
 assert.equal(btc.forecast_status,'UNAVAILABLE');
 source.public_live_precision.price_quote_labels.forecast_model_declared.BTC='BTC';
 assert.equal(readOfficialGraphB(source,'BTC',{now_utc:now}).forecast_declared_quote_unit,'UNAVAILABLE');
});


test('original seven-point forecast cannot overlay USDT actual if quote metadata is absent or USD',()=>{
 const x=fixture();x.public_live_precision.daily_price_path.BTC={
  status:'PUBLISHED',points:Array.from({length:7},(_,i)=>({
   day:i+1,low:81000,high:84000,expected_close:82000+i*100
  }))
 };
 const noQuote=readOfficialGraphB(x,'BTC',{now_utc:'2026-10-19T06:00:00Z'});
 assert.equal(noQuote.source_status,'SOURCE_BOUNDED');
 assert.equal(noQuote.forecast_status,'SOURCE_ISSUED_QUOTE_INCOMPARABLE');
 assert.equal(noQuote.forecast_comparison_quote_status,'UNVERIFIED_OR_DIFFERENT_UNIT');
 assert.deepEqual(noQuote.forecast,[]);
 assert.equal(noQuote.hourly_observations.length,3);
 bindSameQuotedNativeSource(x);
 x.public_live_precision.price_quote_labels.forecast_model_declared.BTC='USD';
 const usd=readOfficialGraphB(x,'BTC',{now_utc:'2026-10-19T06:00:00Z'});
 assert.equal(usd.forecast_status,'SOURCE_ISSUED_QUOTE_INCOMPARABLE');
 assert.equal(usd.forecast_declared_quote_unit,'USD');
 assert.deepEqual(usd.forecast,[]);
 assert.equal(usd.actual_quote_unit,'USDT');
 assert.equal(usd.hourly_observations.length,3);
 x.public_live_precision.price_quote_labels.forecast_model_declared.BTC='USDT';
 const same=readOfficialGraphB(x,'BTC',{now_utc:'2026-10-19T06:00:00Z'});
 assert.equal(same.forecast_status,'SOURCE_ISSUED');
 assert.equal(same.forecast_comparison_quote_status,'SAME_DECLARED_UNIT');
 assert.equal(same.forecast.length,7);
 assert.equal(same.proof_authority,false);
 assert.equal(same.score_authority,false);
});

test('a valid ETH daily forecast cannot borrow BTC quote identity to force its path',()=>{
 const x=bindSameQuotedNativeSource(fixture());const m=x.public_live_precision;
 m.daily_price_path.ETH={status:'PUBLISHED',points:Array.from({length:7},(_,i)=>({
  day:i+1,low:2300,high:2600,expected_close:2400+i*10
 }))};
 m.price_quote_labels.forecast_model_declared.ETH='UNAVAILABLE';
 const eth=readOfficialGraphB(x,'ETH',{now_utc:'2026-10-19T06:00:00Z'});
 assert.equal(eth.forecast_status,'SOURCE_ISSUED_QUOTE_INCOMPARABLE');
 assert.deepEqual(eth.forecast,[]);
 assert.equal(eth.actual_quote_unit,'USDT');
 assert.equal(eth.forecast_declared_quote_unit,'UNAVAILABLE');
 const btc=readOfficialGraphB(x,'BTC',{now_utc:'2026-10-19T06:00:00Z'});
 assert.equal(btc.forecast_status,'UNAVAILABLE');
 assert.deepEqual(btc.forecast,[]);
});


test('BTC and ETH daily ranges cannot overlay native USDT without matching source-issued quote',()=>{
 const x=fixture(),m=x.public_live_precision;
 const makeRanges=(asset)=>({status:'PUBLISHED',reason:'Original prospective daily bands',
  points:Array.from({length:7},(_,i)=>({
   day:i+1,low:asset==='BTC'?79000:2200,high:asset==='BTC'?85000:2500,
   why:'Prospective weekly market structure and risk evidence',
   invalidate_if:'Independent source condition invalidates the range'
  }))});
 m.daily_range_plan={contract:'CN_FROZEN_DAILY_RANGE_PLAN_v1',
  forecast_week:'2026-W43',BTC:makeRanges('BTC'),ETH:makeRanges('ETH')};
 for(const asset of ['BTC','ETH']){
  const missing=readOfficialGraphB(x,asset,{now_utc:'2026-10-19T08:20:00Z'});
  assert.equal(missing.daily_range_status,'SOURCE_ISSUED_QUOTE_INCOMPARABLE');
  assert.deepEqual(missing.daily_ranges,[]);
  assert.equal(missing.forecast_comparison_quote_status,'UNVERIFIED_OR_DIFFERENT_UNIT');
 }
 bindSameQuotedNativeSource(x);
 for(const asset of ['BTC','ETH']){
  m.price_quote_labels.forecast_model_declared[asset]='USD';
  const usd=readOfficialGraphB(x,asset,{now_utc:'2026-10-19T08:20:00Z'});
  assert.equal(usd.daily_range_status,'SOURCE_ISSUED_QUOTE_INCOMPARABLE');
  assert.deepEqual(usd.daily_ranges,[]);
  m.price_quote_labels.forecast_model_declared[asset]='USDT';
  const usdt=readOfficialGraphB(x,asset,{now_utc:'2026-10-19T08:20:00Z'});
  assert.equal(usdt.daily_range_status,'SOURCE_ISSUED');
  assert.equal(usdt.daily_ranges.length,7);
 }
});


test('two source-issued daily contracts with conflicting bounds fail closed on BOTH graph layers',()=>{
 const x=bindSameQuotedNativeSource(fixture()),m=x.public_live_precision;
 const mk=(asset)=>asset==='BTC'?{low:81000,high:84000,close:82000}:{low:2300,high:2500,close:2400};
 m.daily_price_path.BTC={status:'PUBLISHED',points:Array.from({length:7},(_,i)=>({
   day:i+1,low:81000,high:84000,expected_close:82000+i*100
 }))};
 m.daily_price_path.ETH={status:'PUBLISHED',points:Array.from({length:7},(_,i)=>({
   day:i+1,low:2300,high:2500,expected_close:2400+i*10
 }))};
 m.daily_range_plan={contract:'CN_FROZEN_DAILY_RANGE_PLAN_v1',forecast_week:'2026-W43',
   ...Object.fromEntries(['BTC','ETH'].map(asset=>[asset,{status:'PUBLISHED',reason:'Original bands',
     points:Array.from({length:7},(_,i)=>({
       day:i+1,low:mk(asset).low,high:mk(asset).high,
       why:'Prospective source-backed market structure',
       invalidate_if:'Source support for range is invalidated'
     }))}]))};
 const when={now_utc:'2026-10-19T08:20:00Z'};
 for(const asset of ['BTC','ETH']){
  const good=readOfficialGraphB(x,asset,when);
  assert.equal(good.forecast_status,'SOURCE_ISSUED');
  assert.equal(good.daily_range_status,'SOURCE_ISSUED');
  m.daily_range_plan[asset].points[3].high+=1;
  const bad=readOfficialGraphB(x,asset,when);
  assert.equal(bad.forecast_status,'PUBLISHED_INVALID_FAIL_CLOSED');
  assert.equal(bad.daily_range_status,'PUBLISHED_INVALID_FAIL_CLOSED');
  assert.deepEqual(bad.forecast,[]);
  assert.deepEqual(bad.daily_ranges,[]);
  const other=asset==='BTC'?'ETH':'BTC';
  assert.equal(readOfficialGraphB(x,other,when).forecast.length,7);
  m.daily_range_plan[asset].points[3].high-=1;
  assert.equal(readOfficialGraphB(x,asset,when).forecast.length,7);
 }
});


test('genuine source-owned daily high/low is projected only for contiguous covered UTC hours',()=>{
 const x=bindSameQuotedNativeSource(fixture()),m=x.public_live_precision;
 const start=Date.parse('2026-10-19T00:00:00Z');
 const times=Array.from({length:6},(_,i)=>new Date(start+(i+1)*3600000).toISOString().replace('.000Z','Z'));
 const mkRows=(asset)=>Array.from({length:7},(_,i)=>i===0?{
  day:1,date:'2026-10-19',observed_hours:6,expected_hours:6,
  coverage_complete_to_date:true,status:'LIVE',
  low:asset==='BTC'?81000:2350,high:asset==='BTC'?83500:2500,
  close:asset==='BTC'?82500:2450,as_of_utc:'2026-10-19T06:00:00Z'
 }:{day:i+1,date:new Date(start+i*86400000).toISOString().slice(0,10),
  observed_hours:0,expected_hours:0,coverage_complete_to_date:false,
  status:'NOT_STARTED',low:null,high:null,close:null,as_of_utc:null});
 m.hourly_price_path.observed_through_utc='2026-10-19T06:00:00Z';
 m.daily_observations={contract:'CN_PUBLIC_DAILY_OBSERVATIONS_v1',timezone:'UTC',
  observed_through_utc:'2026-10-19T06:00:00Z',BTC:mkRows('BTC'),ETH:mkRows('ETH')};
 for(const asset of ['BTC','ETH']){
  const endValue=asset==='BTC'?82500:2450;
  const middle=asset==='BTC'?82000:2400;
  m.hourly_price_path[asset]=times.map((t,i)=>({
   observed_at_utc:t,close:i===5?endValue:middle
  }));
 }
 const at={now_utc:'2026-10-19T06:20:00Z'};
 const positive=readOfficialGraphB(x,'BTC',at);
 assert.equal(positive.source_status,'SOURCE_BOUNDED');
 assert.equal(positive.actual_daily_ranges.length,1);
 assert.equal(positive.actual_daily_ranges[0].status,'LIVE');
 assert.equal(positive.actual_daily_ranges[0].as_of_utc,'2026-10-19T06:00:00Z');
 assert.equal(positive.actual_daily_ranges[0].low,81000);
 assert.equal(positive.actual_daily_ranges[0].high,83500);
 assert.equal(readOfficialGraphB(x,'ETH',at).actual_daily_ranges.length,1);
 const row=m.daily_observations.BTC[0],original={...row};
 for(const [key,bad] of [
  ['coverage_complete_to_date',false],['expected_hours',5],
  ['date','2026-10-20'],['as_of_utc','2026-10-19T07:00:00Z'],
  ['high',82499],['status','COMPLETE']]){
  row[key]=bad;
  assert.deepEqual(readOfficialGraphB(x,'BTC',at).actual_daily_ranges,[],key);
  Object.assign(row,original);
 }
 m.hourly_price_path.BTC.splice(2,1);
 assert.deepEqual(readOfficialGraphB(x,'BTC',at).actual_daily_ranges,[]);
 assert.equal(readOfficialGraphB(x,'ETH',at).actual_daily_ranges.length,1);
});

test('daily observed range is excluded when quote or source date is unverified',()=>{
 const x=fixture(),m=x.public_live_precision;
 m.daily_observations.timezone='UTC';
 m.daily_observations.BTC=Array.from({length:7},(_,i)=>({
  day:i+1,date:new Date(Date.parse('2026-10-19T00:00:00Z')+i*86400000).toISOString().slice(0,10),
  observed_hours:0,expected_hours:0,coverage_complete_to_date:false,
  status:'NOT_STARTED',low:null,high:null,close:null,as_of_utc:null
 }));
 assert.deepEqual(readOfficialGraphB(x,'BTC',{now_utc:now}).actual_daily_ranges,[]);
});


// General rehearsal: the existing adapter MUST admit seven source-typed,
 // quote-compatible, prospectively frozen DAILY closes, including variation.
 // Fictional fixtures only; no live Monday/W46 issuance is claimed.
test('seven fictional but structurally eligible daily closes survive ORIGINAL adapter with non-flat values',()=>{
 const v=bindSameQuotedNativeSource(fixture());
 const closes=[82150,83720,82600,84900,83150,85820,84300];
 v.public_live_precision.daily_price_path.BTC={
  status:'PUBLISHED',points:closes.map((expected_close,i)=>({
   day:i+1,low:80000,high:86000,expected_close
  }))
 };
 const m=readOfficialGraphB(v,'BTC',{now_utc:'2026-10-19T06:00:00Z'});
 assert.equal(m.source_status,'SOURCE_BOUNDED');
 assert.equal(m.forecast_status,'SOURCE_ISSUED');
 assert.equal(m.forecast.length,7);
 assert.deepEqual(m.forecast.map(p=>p.expected_close),closes);
 assert.equal(new Set(m.forecast.map(p=>p.expected_close)).size,7);
 assert.equal(m.forecast_comparison_quote_status,'SAME_DECLARED_UNIT');
 assert.equal(m.forecast[0].time,Date.parse('2026-10-20T00:00:00Z')/1000);
 assert.equal(m.forecast[6].time,Date.parse('2026-10-26T00:00:00Z')/1000);
 // Same invented path must NOT be authorized when quote or issuance fails.
 const wrongQuote=structuredClone(v);
 wrongQuote.public_live_precision.price_quote_labels.forecast_model_declared.BTC='USD';
 assert.notEqual(readOfficialGraphB(wrongQuote,'BTC',{now_utc:'2026-10-19T06:00:00Z'}).forecast_status,'SOURCE_ISSUED');
 const lateFreeze=structuredClone(v);
 lateFreeze.public_live_precision.frozen_at_utc='2026-10-19T08:00:00Z';
 assert.notEqual(readOfficialGraphB(lateFreeze,'BTC',{now_utc:'2026-10-19T09:00:00Z'}).forecast_status,'SOURCE_ISSUED');
});

test('all three original windows must exactly cover their named ISO days',()=>{
 for(const [key,field,value] of [
  ['day_1_2','window_end_utc','2026-10-22T00:00:00Z'],
  ['day_3_4','window_start_utc','2026-10-20T00:00:00Z'],
  ['day_3_4','window_end_utc','2026-10-22T00:00:00Z'],
  ['day_5_7','window_start_utc','2026-10-24T00:00:00Z'],
  ['day_3_4','window_start_utc',undefined]
 ]){
  const v=fixture();v.public_live_precision.window_scores[key][field]=value;
  const r=readOfficialGraphB(v,'BTC',{now_utc:now});
  assert.equal(r.source_reason,'FROZEN_WEEK_BOUNDS_INVALID',key+':'+field+':'+value);
  assert.equal(r.source_status,'UNAVAILABLE');assert.deepEqual(r.bands,[]);
 }
});
test('ambiguous, missing and malformed selected-asset window rows fail closed',()=>{
 for(const mutate of [
  m=>m.rows.push({...m.rows[0],forecast_low:79000}),
  m=>m.rows=m.rows.filter(r=>!(r.asset==='BTC'&&r.window==='day_3_4')),
  m=>m.rows={not:'an array'},m=>m.rows.unshift(null)
 ]){
  const v=fixture();mutate(v.public_live_precision);
  const r=readOfficialGraphB(v,'BTC',{now_utc:now});
  assert.equal(r.source_reason,'ORIGINAL_RANGE_EVIDENCE_INVALID');
  assert.equal(r.source_status,'UNAVAILABLE');assert.deepEqual(r.bands,[]);
 }
});

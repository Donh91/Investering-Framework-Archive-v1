import test from 'node:test';
import assert from 'node:assert/strict';
import {sourceOnlyPriceRangeProof} from './price-range-proof.mjs';
function make(){
 const windows={};const rows=[];
 for(const [id,s,e,h,phase,score] of [
 ['day_1_2','2026-10-19T00:00:00Z','2026-10-21T00:00:00Z',42,'COMPLETE',83.90],
 ['day_3_4','2026-10-21T00:00:00Z','2026-10-23T00:00:00Z',48,'COMPLETE',85.25],
 ['day_5_7','2026-10-23T00:00:00Z','2026-10-26T00:00:00Z',15,'LIVE',72.83]
 ]){
  windows[id]={phase,score_to_date:score,rows_scored:2,rows_total:2,
    observed_hours:h,expected_hours_final:id==='day_5_7'?72:h,
    coverage_complete_to_date:true,window_start_utc:s,window_end_utc:e,
    scoring_start_utc:id==='day_1_2'?'2026-10-19T06:00:00Z':s,
    frozen_sequence_text:'Original range evidence only'};
  rows.push({asset:'BTC',window:id,forecast_low:80000,forecast_high:85000});
  rows.push({asset:'ETH',window:id,forecast_low:2300,forecast_high:2520});
 }
 return {schema:'CN_PUBLIC_SNAPSHOT_V2',
  public_series:{current_public_projection:{public_issue_number:30,forecast_week:'2026-W43'}},
  public_live_precision:{contract:'CN_PUBLIC_LIVE_PRICE_PRECISION_v1',
   public_issue_number:30,forecast_week:'2026-W43',
   score_family:'PRICE_RANGE_PRECISION',formula:'70pct_containment_plus_30pct_jaccard',
   frozen_at_utc:'2026-10-19T05:19:14Z',scoring_valid_from_utc:'2026-10-19T06:00:00Z',
   live_as_of_utc:'2026-10-23T15:00:00Z',freshness_sla_minutes:90,
   window_scores:windows,rows}};
}
test('canonical W43 70/30 source produces two complete windows and one provisional LIVE',()=>{
 const v=sourceOnlyPriceRangeProof(make(),{now_utc:'2026-10-23T17:30:00Z'});
 assert.equal(v.status,'PROVISIONAL_SOURCE_READBACK');
 assert.deepEqual(v.window_items.map(i=>i.state),[
  'WINDOW_OBSERVED_COMPLETE','WINDOW_OBSERVED_COMPLETE','WINDOW_IN_PROGRESS']);
 assert.deepEqual(v.window_items.map(i=>i.source_reported_score_to_date),[83.9,85.25,72.83]);
 assert.equal(v.window_items[2].coverage_ratio,15/72);
 assert.equal(v.edge_score,null);assert.equal(v.proof_sealed,false);
 assert.equal(v.source_stale,true);
});
test('wrong issue or substituted score family rejected before display',()=>{
 const a=make();a.public_series.current_public_projection.public_issue_number=31;
 assert.equal(sourceOnlyPriceRangeProof(a,{now_utc:'2026-10-23T17:30:00Z'}).window_items.length,0);
 const b=make();b.public_live_precision.score_family='EDGE_BINARY';
 assert.equal(sourceOnlyPriceRangeProof(b,{now_utc:'2026-10-23T17:30:00Z'}).status,'UNAVAILABLE');
});
test('post-outcome issue timing cannot become retrospectively approved Proof',()=>{
 const a=make();a.public_live_precision.frozen_at_utc='2026-10-19T12:00:00Z';
 assert.equal(sourceOnlyPriceRangeProof(a,{now_utc:'2026-10-23T17:30:00Z'}).reason,
   'ISSUANCE_OR_OBSERVATION_CLOCK_UNVERIFIED');
});
test('incorrectly labeled complete or future observation is rejected',()=>{
 const a=make();a.public_live_precision.window_scores.day_1_2.observed_hours=41;
 assert.equal(sourceOnlyPriceRangeProof(a,{now_utc:'2026-10-23T17:30:00Z'}).reason,'MISLABELED_COMPLETE_WINDOW');
 const b=make();b.public_live_precision.live_as_of_utc='2026-10-24T00:00:00Z';
 assert.equal(sourceOnlyPriceRangeProof(b,{now_utc:'2026-10-23T17:30:00Z'}).reason,'ISSUANCE_OR_OBSERVATION_CLOCK_UNVERIFIED');
});
test('window scores not independently sealed and missing scored rows cannot be fabricated',()=>{
 const a=make();a.public_live_precision.window_scores.day_1_2.score_to_date=null;
 assert.equal(sourceOnlyPriceRangeProof(a,{now_utc:'2026-10-23T17:30:00Z'}).reason,'COMPLETE_SCORE_MISSING');
});

test('canonical NOT_STARTED third window retains valid earlier score and frozen ranges',()=>{
 const a=make(),w=a.public_live_precision.window_scores;
 a.public_live_precision.live_as_of_utc='2026-10-22T12:00:00Z';
 w.day_3_4.phase='LIVE';w.day_3_4.observed_hours=36;
 w.day_5_7.phase='NOT_STARTED';w.day_5_7.observed_hours=0;
 w.day_5_7.rows_scored=0;w.day_5_7.score_to_date=null;
 const v=sourceOnlyPriceRangeProof(a,{now_utc:'2026-10-22T12:30:00Z'});
 assert.equal(v.status,'PROVISIONAL_SOURCE_READBACK');
 assert.deepEqual(v.window_items.map(x=>x.state),[
  'WINDOW_OBSERVED_COMPLETE','WINDOW_IN_PROGRESS','PENDING']);
 assert.equal(v.window_items[0].source_reported_score_to_date,83.9);
 assert.equal(v.window_items[2].source_reported_score_to_date,null);
 assert.equal(v.window_items[2].original_ranges.length,2);
 assert.equal(v.proof_sealed,false);
});
test('NOT_STARTED cannot conceal any score, actual observation, or spoofed phase',()=>{
 const a=make(),w=a.public_live_precision.window_scores.day_5_7;
 w.phase='NOT_STARTED';w.observed_hours=0;w.rows_scored=0;
 a.public_live_precision.live_as_of_utc='2026-10-22T12:00:00Z';
 // Make the preceding window genuinely live at the earlier Wednesday cutoff.
 a.public_live_precision.window_scores.day_3_4.phase='LIVE';
 a.public_live_precision.window_scores.day_3_4.observed_hours=36;
 let v=sourceOnlyPriceRangeProof(a,{now_utc:'2026-10-22T12:30:00Z'});
 assert.equal(v.reason,'PENDING_HAS_OBSERVATIONS');
 w.score_to_date=null;w.observed_hours=1;
 v=sourceOnlyPriceRangeProof(a,{now_utc:'2026-10-22T12:30:00Z'});
 assert.equal(v.reason,'PENDING_HAS_OBSERVATIONS');
 w.observed_hours=0;w.phase='UNKNOWN_STARTED';
 v=sourceOnlyPriceRangeProof(a,{now_utc:'2026-10-22T12:30:00Z'});
 assert.equal(v.reason,'WINDOW_PHASE_INVALID');
});
test('v2.5.1 quote unit comes only from the source label, never assumed',()=>{
 const a=make();
 assert.ok(sourceOnlyPriceRangeProof(a,{now_utc:'2026-10-23T17:30:00Z'}).window_items[0].original_ranges.every(r=>r.quote===null),'no label → no unit');
 a.public_live_precision.price_quote_labels={forecast_model_declared:{BTC:'USDT',ETH:'USDT'}};
 assert.deepEqual(sourceOnlyPriceRangeProof(a,{now_utc:'2026-10-23T17:30:00Z'}).window_items[0].original_ranges.map(r=>r.quote),['USDT','USDT']);
 a.public_live_precision.price_quote_labels.forecast_model_declared.ETH='usd<script>';
 assert.equal(sourceOnlyPriceRangeProof(a,{now_utc:'2026-10-23T17:30:00Z'}).window_items[0].original_ranges[1].quote,null);
});

// Synthetic boundary only. It is not a forecast or a receipt of publication.
function firstHour(){
 const s=make(),m=s.public_live_precision;
 const identity={public_issue_number:39,forecast_week:'2026-W52'};
 const iso=h=>new Date(Date.UTC(2026,11,21,h)).toISOString().replace('.000Z','Z');
 s.generated_at=iso(14);
 s.pointer={issue_number:40,public_issue_number:39,iso_year:2026,iso_week:52,status:'OK'};
 s.public_series={contract:'CN_PUBLIC_SERIES_INDEX_v1',current_public_projection:identity,
  latest_site_freeze:{...identity,semantics:'PUBLIC_SITE_FREEZE_SOURCE_OF_RECORD'}};
 s.package={issue_number:40};
 Object.assign(m,identity,{frozen_at_utc:'2026-12-21T11:29:04Z',scoring_valid_from_utc:iso(12),
  live_as_of_utc:iso(13),score_window_policy:'FIRST_COMPLETE_UTC_HOUR_AT_OR_AFTER_FREEZE_v1',
  freeze_receipt_public_path:'data/public-freezes/2026/W52/CN39_PUBLIC_FREEZE.json',
  status:'PROVISIONAL_LIVE',freeze_sha256:'e'.repeat(64),scored_rows:2,final_row_count:6});
 m.hourly_price_path={...identity,contract:'CN_PUBLIC_HOURLY_PRICE_PATH_v1',source:'HOURLY_SPOT_PASS_ONLY',
  semantics:'OBSERVED_HOURLY_CLOSE_NOT_A_PROSPECTIVE_FORECAST',observed_through_utc:iso(13)};
 for(const [i,w] of Object.values(m.window_scores).entries()){
  const phase=i?'NOT_STARTED':'LIVE',count=i?0:1,score=i?null:0;
  Object.assign(w,{phase,window_start_utc:iso(i*48),scoring_start_utc:iso(i*48||12),window_end_utc:iso([48,96,168][i]),
   expected_hours_final:[36,48,72][i],observed_hours:count,expected_hours_so_far:count,
   coverage_complete_to_date:i===0,rows_scored:i?0:2,score_to_date:score});
  for(const row of m.rows.slice(2*i,2*i+2)){
   Object.assign(row,{window_phase:phase,hourly_rows_observed:count,hourly_rows_expected_so_far:count,
    coverage_complete_to_date:i===0,actual_low_to_date:i?null:row.forecast_low,actual_high_to_date:i?null:row.forecast_high,score_to_date:score});
   if(!i)m.hourly_price_path[row.asset]=[12,13].map(h=>({observed_at_utc:iso(h),close:row.forecast_low}));
  }
 }
 return s;
}
test('an original public #39 is distinct from machine #39. A verified zero is still a number',()=>{
 const s=firstHour(),m=s.public_live_precision;
 const read=()=>sourceOnlyPriceRangeProof(s,{now_utc:s.generated_at});
 assert.equal(read().score_hold,null);
 assert.deepEqual(read().window_items.map(w=>w.source_reported_score_to_date),[0,null,null]);
 // A legitimate freeze exactly on the hour may use that same boundary.
 m.frozen_at_utc=m.scoring_valid_from_utc;
 assert.equal(read().window_items[0].source_reported_score_to_date,0);
 m.frozen_at_utc='2026-12-21T12:00:00.000123Z';
 assert.equal(read().score_hold,'NOT_YET_SCORED');
 m.frozen_at_utc='2026-12-21T12:00:00.000000Z';
 assert.equal(read().window_items[0].source_reported_score_to_date,0);
 assert.equal(sourceOnlyPriceRangeProof(s,{now_utc:m.live_as_of_utc}).score_hold,'NOT_YET_SCORED');
});
test('future interim figures need both hourly series, an eligible close and agreeing rows',()=>{
 for(const change of [
  m=>{m.window_scores.day_1_2.observed_hours=0},
  m=>{m.window_scores.day_1_2.coverage_complete_to_date=false},
  m=>{m.window_scores.day_1_2.expected_hours_so_far=0},
  m=>{m.hourly_price_path.BTC.pop()},m=>{m.hourly_price_path.ETH.pop()},
  m=>{m.hourly_price_path.BTC.push(m.hourly_price_path.BTC[1])},
  m=>{m.hourly_price_path.ETH[1].close=1},
  m=>{m.hourly_price_path.ETH[1].observed_at_utc='2026-12-21T12:59:59Z'},
  m=>{m.hourly_price_path.BTC[1].observed_at_utc='2026-12-21T13:00:00.000003Z'},
  m=>{m.window_scores.day_1_2.window_start_utc='2026-12-21'},
  m=>{m.frozen_at_utc='2026-12-21T11:29:04'},
  m=>{m.hourly_price_path.forecast_week='2026-W51'},
  m=>{m.rows[0].hourly_rows_observed=0},m=>{m.rows[1].coverage_complete_to_date=false},
  m=>{m.rows[0].score_to_date=null},m=>{m.scored_rows=0},
  m=>{m.freeze_receipt_public_path='data/public-freezes/2026/W51/CN38_PUBLIC_FREEZE.json'},
  m=>{m.live_as_of_utc=m.scoring_valid_from_utc},
  m=>{delete m.hourly_price_path}
 ]){
  const s=firstHour();change(s.public_live_precision);
  const x=sourceOnlyPriceRangeProof(s,{now_utc:s.generated_at});
  assert.equal(x.score_hold,'NOT_YET_SCORED',String(change));
  assert.ok(x.window_items.every(w=>w.source_reported_score_to_date===null));
  assert.equal(x.window_items[0].original_ranges.length,2);
 }
});
test('a borrowed W51 identity cannot admit a W52 score or diagnose W52 as a system fault',()=>{
 for(const change of [
  s=>{s.pointer.issue_number=39},
  s=>{delete s.pointer.issue_number},s=>{delete s.public_series.latest_site_freeze},
  s=>{s.package.issue_number=39},s=>{s.pointer.issue_number=41},
  s=>{s.public_live_precision.freeze_sha256='4da02ac161c1bbb966ef66c7f77a489c3e851d562a2961a511001db7acd72f1e'},
  s=>{s.public_series.latest_site_freeze={public_issue_number:38,forecast_week:'2026-W51'}},
  s=>{s.pointer.iso_week=51}
 ]){
  const s=firstHour();change(s);
  const x=sourceOnlyPriceRangeProof(s,{now_utc:s.generated_at});
  assert.equal(x.score_hold,'IDENTITY_CONFLICT');assert.ok(x.window_items.every(w=>w.source_reported_score_to_date===null));
 }
});

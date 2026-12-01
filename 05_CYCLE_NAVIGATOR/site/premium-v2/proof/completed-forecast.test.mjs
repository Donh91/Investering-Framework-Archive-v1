import test from 'node:test';
import assert from 'node:assert/strict';
import {completedForecastReceipt} from './completed-forecast.mjs';

// Shape copied from the public /data/latest.json of 2026-12-01 (CN #36 current, CN #35 completed,
// with the stale latest_published CN #28/W41 and range_score W39 pointers present).
function live(){
 const final={public_issue_number:35,forecast_week:'2026-W48',status:'FINAL_DUAL_TRACK',price_range_score:55.11};
 return {schema:'CN_PUBLIC_SNAPSHOT_V2',
  public_series:{contract:'CN_PUBLIC_SERIES_INDEX_v1',
   latest_published:{public_issue_number:28,forecast_week:'2026-W41'},
   latest_completed_score:{...final,market_structure_status:'ANALYSIS_ONLY_NOT_SCORED'},
   current_public_projection:{public_issue_number:36,forecast_week:'2026-W49',publication_status:'X_READY_NOT_CONFIRMED_PUBLISHED'}},
  range_score:{contract:'CN_LATEST_RANGE_SCORE_POINTER_v1',forecast_week:'2026-W39',issue_scored:26,price_range_score:81.85},
  latest_completed_forecast:{contract:'CN_PUBLIC_COMPLETED_FORECAST_RECEIPT_v1',...final,held_up:[],missed:[],exact_ledger_issue:35},
  public_scorecard:{contract:'CN_PUBLIC_WEEKLY_SCORECARD_v1',public_issue_number:35,forecast_week:'2026-W48',status:'FINAL_DUAL_TRACK',
   price_range_precision:{score:55.11,btc_score:56.77,eth_score:53.45,actuals_hourly_coverage:168}}};
}

test('live-shaped snapshot resolves the completed week CN #35 / W48, not the stale pointers',()=>{
 const m=completedForecastReceipt(live());
 assert.equal(m.state,'FINAL');
 assert.equal(m.public_issue_number,35);
 assert.equal(m.forecast_week,'2026-W48');
 assert.equal(m.price_range_score,55.11);
 assert.equal(m.btc_score,56.77);
 assert.equal(m.eth_score,53.45);
 assert.equal(m.actuals_hourly_coverage,168);
 assert.equal(m.proof_sealed,false);
});

test('scorecard is optional, but when present it must agree',()=>{
 const x=live();delete x.public_scorecard;
 const m=completedForecastReceipt(x);
 assert.equal(m.state,'FINAL');assert.equal(m.btc_score,null);assert.equal(m.actuals_hourly_coverage,null);
 const y=live();y.public_scorecard.forecast_week='2026-W47';
 assert.equal(completedForecastReceipt(y).reason,'SCORECARD_MISMATCH');
});

test('fails closed on missing, provisional, mismatched or not-yet-completed receipts',()=>{
 const cases=[
  [x=>{x.schema='OLD'},'LATEST_SCHEMA_UNSUPPORTED'],
  [x=>{delete x.latest_completed_forecast},'RECEIPT_MISSING'],
  [x=>{x.latest_completed_forecast.status='PROVISIONAL_LIVE'},'RECEIPT_INVALID'],
  [x=>{x.latest_completed_forecast.price_range_score=101},'RECEIPT_INVALID'],
  [x=>{x.latest_completed_forecast.forecast_week='W48'},'RECEIPT_INVALID'],
  [x=>{x.public_series.latest_completed_score.price_range_score=55.2},'SERIES_MISMATCH'],
  [x=>{x.public_series.latest_completed_score.public_issue_number=34},'SERIES_MISMATCH'],
  [x=>{x.public_series.current_public_projection.public_issue_number=35},'NOT_BEFORE_CURRENT_WEEK'],
  [x=>{x.public_series.current_public_projection.forecast_week='2026-W48'},'NOT_BEFORE_CURRENT_WEEK'],
 ];
 for(const [mutate,reason] of cases){
  const x=live();mutate(x);
  const m=completedForecastReceipt(x);
  assert.equal(m.state,'UNAVAILABLE',reason);assert.equal(m.reason,reason);
  assert.equal(m.price_range_score,undefined);
 }
});

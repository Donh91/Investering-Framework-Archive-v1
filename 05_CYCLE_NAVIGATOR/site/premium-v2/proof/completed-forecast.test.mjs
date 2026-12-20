import test from 'node:test';
import assert from 'node:assert/strict';
import {completedForecastReceipt,renderCompletedForecast} from './completed-forecast.mjs';
import {liveHold,scorecardHold} from './score-disposition.mjs';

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

function paint(snapshot,lang='da',now=Date.parse('2026-12-28T00:00:00Z')){
 const node=()=>({dataset:{},children:[],setAttribute(){},replaceChildren(){this.children=[]},append(...parts){this.children.push(...parts)}});
 const host=node(),doc={getElementById:()=>host,createElement:node};
 const view=renderCompletedForecast(doc,snapshot,lang,now);
 return {view,text:host.children.map(part=>part.children.length?part.children.map(p=>p.textContent).join(' '):part.textContent).join(' ')};
}
test('a first freeze keeps the intervening fault visible while the raw receipt still names its predecessor',()=>{
 const s=live();
 Object.assign(s.public_series.current_public_projection,{forecast_week:'2026-W50',public_issue_number:37});
 const {view,text}=paint(s);
 assert.equal(view.forecast_week,'2026-W48');
 assert.match(text,/CN #36 · 2026-W49 · Systemfejl – fallback, ikke scoret/);
 assert.match(text,/CN #35 · 2026-W48/);
 assert.doesNotMatch(text,/W50|%|55,11/);
});
test('validate the raw receipt first. The completed card withholds a fault in either language',()=>{
 const s=live();
 assert.equal(completedForecastReceipt(s).price_range_score,55.11);
 for(const lang of ['da','en']){
  const {view,text}=paint(s,lang);
  assert.equal(view.state,'UNSCORED');assert.equal(view.price_range_score,undefined);
  assert.match(text,/CN #35 · 2026-W48/);
  assert.ok(text.includes(lang==='da'?'Systemfejl – fallback, ikke scoret':'System fault – fallback, not scored'));
  assert.doesNotMatch(text,/55[,.]11|56[,.]77|53[,.]45|%|ENDELIG|FINAL/);
 }
 s.public_scorecard.price_range_precision.score=42;
 assert.equal(paint(s).view.reason,'SCORECARD_MISMATCH');
});
test('new final needs full coverage, actual maturity and its own agreeing receipt',()=>{
 const s=live(),end=Date.parse('2026-12-28T00:00:00Z');
 s.generated_at=new Date(end).toISOString();
 const final={forecast_week:'2026-W52',public_issue_number:39};
 Object.assign(s.public_series.current_public_projection,{forecast_week:'2026-W53',public_issue_number:40});
 s.pointer={issue_number:41,public_issue_number:40,iso_year:2026,iso_week:53};
 s.public_series.latest_site_freeze={...s.public_series.current_public_projection,semantics:'PUBLIC_SITE_FREEZE_SOURCE_OF_RECORD'};
 Object.assign(s.public_series.latest_completed_score,final);
 Object.assign(s.latest_completed_forecast,final,{exact_ledger_issue:39});
 Object.assign(s.public_scorecard,final,{outcome_week:final.forecast_week,
  lineage:{machine_issue_number:40,public_proof:{freeze_sha256:'e'.repeat(64)}},
  public_series_binding:'05_CYCLE_NAVIGATOR/weekly/2026/W52/CYCLE_NAVIGATOR_PUBLIC_SERIES_BINDING.json'});
 s.public_scorecard.price_range_precision.actuals='03_DAILY_CAPTURE_LOGS/weekly/2026/W52.json';
 s.public_scorecard.price_range_precision.score_window_policy='FIRST_COMPLETE_UTC_HOUR_AT_OR_AFTER_FREEZE_v1';
 s.public_scorecard.price_range_precision.scoring_valid_from_utc='2026-12-21T12:00:00Z';
 assert.match(paint(s,'da',end-1).text,/Ikke scoret endnu/);
 assert.match(paint(s,'en',end-1).text,/Not yet scored/);
 assert.match(paint(s,'da',end).text,/55,11 %/);
 for(const change of [
  x=>{x.public_scorecard.lineage.machine_issue_number=39},
  x=>{x.public_scorecard.price_range_precision.actuals_hourly_coverage=167},
  x=>{x.public_scorecard.price_range_precision.scoring_valid_from_utc='2026-12-30T00:00:00Z'},
  x=>{x.public_scorecard.price_range_precision.scoring_valid_from_utc='2026-12-21T01:00:01Z'},
  x=>{x.public_scorecard.price_range_precision.scoring_valid_from_utc='2026-12-21'},
  x=>{x.public_scorecard.price_range_precision.scoring_valid_from_utc='2026-12-21T01:00:00.000199Z'},
  x=>{x.generated_at=new Date(end+1).toISOString()},
  x=>{x.generated_at='2026-12-28'},
  x=>{delete x.pointer},
  x=>{x.package={issue_number:40}},
  x=>{x.public_series.current_public_projection.machine_issue_number=40},
  x=>{delete x.latest_completed_forecast.held_up},
  x=>{x.pointer={issue_number:41};x.public_scorecard.lineage.machine_issue_number=41},
  x=>{x.public_scorecard.price_range_precision.actuals='03_DAILY_CAPTURE_LOGS/weekly/2026/W51.json'},
  x=>{x.public_scorecard.lineage.public_proof.freeze_sha256='4da02ac161c1bbb966ef66c7f77a489c3e851d562a2961a511001db7acd72f1e'},
  x=>{x.generated_at=new Date(end-1).toISOString()},x=>{x.latest_completed_forecast.exact_ledger_issue=38},
  x=>{delete x.public_scorecard}
 ]){
  const copy=structuredClone(s);change(copy);
  const {view,text}=paint(copy);assert.equal(view.state,'UNSCORED',String(change));
  assert.doesNotMatch(text,/Systemfejl|%|55,11/);
 }
});
test('both the archived W46 and the corrected chart identify the same unscored edition',()=>{
 const edition={public_issue_number:33,forecast_week:'2026-W46'};
 const source={pointer:{status:'DEGRADED',issue_number:34,public_issue_number:33,iso_year:2026,iso_week:46},
  public_series:{current_public_projection:edition,latest_site_freeze:edition}};
 for(const freeze_sha256 of [
  '990d518786ad841d52c5fe41fe267b4c823c996b468383b3d0d356350ff6243b',
  '1cee0508f21b7974f3200f60dc65ea51c81c536f7f9c155c89e58fec39ba7f0b'
 ])assert.equal(liveHold({...source,public_live_precision:{...edition,freeze_sha256}}),'SYSTEM_FAULT');
 assert.equal(liveHold({...source,public_live_precision:{...edition,freeze_sha256:'e'.repeat(64)}}),'IDENTITY_CONFLICT');
});
test('an imported fault keeps its exclusion when older labels are substituted',()=>{
 const card={forecast_week:'2026-W44',public_issue_number:31};
 assert.equal(scorecardHold(card),null);
 for(const lineage of [
  {machine_issue_number:34},{machine_issue_number:'34'},
  {public_proof:{freeze_sha256:'990d518786ad841d52c5fe41fe267b4c823c996b468383b3d0d356350ff6243b'}},
  {public_proof:{freeze_sha256:'1cee0508f21b7974f3200f60dc65ea51c81c536f7f9c155c89e58fec39ba7f0b'.toUpperCase()}},
  {public_series_key:'PUBLIC_CN33__2026-W46'},
  {public_proof:{receipt:'05_CYCLE_NAVIGATOR/weekly/2026/W46/CYCLE_NAVIGATOR_SITE_PUBLIC_FREEZE_RECEIPT.json'}},
  {public_series_binding:'05_CYCLE_NAVIGATOR/weekly/2026/W46/CYCLE_NAVIGATOR_PUBLIC_SERIES_BINDING.json'}
 ])assert.equal(scorecardHold({...card,lineage}),'IDENTITY_CONFLICT');
});

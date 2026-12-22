/**
 * Price Range Proof window presenter (read-only, no scoring).
 * Source owner: public CN live_precision only.
 * Edge claims and accuracy are a separate, independent score family.
 */
import {liveHold,utcHour,utcTime,weekStart} from './score-disposition.mjs';
const WINS=['day_1_2','day_3_4','day_5_7'];
const valid=x=>typeof x==='number'&&Number.isFinite(x)&&x>=0&&x<=100;
const safePos=x=>typeof x==='number'&&Number.isFinite(x)&&x>0;
const parse=x=>typeof x==='string'?Date.parse(x):NaN;
const HOUR=3600000;
// The first issue can already contain closes from before its freeze. Only
// observed hours after the scoring boundary can support an interim number.
// Validate the producer's evidence, never calculate a replacement score.
function observedWindow(snapshot,id,w,rows,now){
 const m=snapshot.public_live_precision,path=m.hourly_price_path;
 const start=weekStart(m.forecast_week),issued=utcTime(m.frozen_at_utc),cutoff=utcHour(m.live_as_of_utc);
 const generated=utcTime(snapshot.generated_at),first=utcHour(m.scoring_valid_from_utc),i=WINS.indexOf(id);
 // Date.parse rounds away sub-millisecond offsets from a full hour.
 const boundary=Number.isFinite(utcHour(m.frozen_at_utc))?issued:(Math.floor(issued/HOUR)+1)*HOUR;
 const begin=start+i*48*HOUR,from=i===0?first:begin,end=i===2?start+168*HOUR:begin+48*HOUR;
 const count=(Math.min(end,cutoff)-from)/HOUR;
 if(!(start<=issued&&first===boundary&&first<start+48*HOUR&&
     cutoff<=start+168*HOUR&&cutoff<=generated&&generated<=now&&Number.isInteger(count)&&count>0)||
    snapshot.public_series.contract!=='CN_PUBLIC_SERIES_INDEX_v1'||!snapshot.pointer||
    !/^[a-f0-9]{64}$/i.test(m.freeze_sha256)||
    m.freeze_receipt_public_path!=='data/public-freezes/'+m.forecast_week.replace('-','/')+'/CN'+m.public_issue_number+'_PUBLIC_FREEZE.json'||
    m.score_window_policy!=='FIRST_COMPLETE_UTC_HOUR_AT_OR_AFTER_FREEZE_v1'||
    path?.contract!=='CN_PUBLIC_HOURLY_PRICE_PATH_v1'||path.source!=='HOURLY_SPOT_PASS_ONLY'||
    path.semantics!=='OBSERVED_HOURLY_CLOSE_NOT_A_PROSPECTIVE_FORECAST'||
    path.forecast_week!==m.forecast_week||path.public_issue_number!==m.public_issue_number||
    path.observed_through_utc!==m.live_as_of_utc||utcHour(w.window_start_utc)!==begin||
    utcHour(w.scoring_start_utc)!==from||utcHour(w.window_end_utc)!==end||
    w.observed_hours!==count||w.expected_hours_so_far!==count||w.expected_hours_final!==(end-from)/HOUR||
    w.rows_scored!==2||w.rows_total!==2||m.rows.length!==6||m.final_row_count!==6||
    m.scored_rows!==m.rows.filter(r=>valid(r?.score_to_date)).length)return false;
 return rows.every(row=>{
  if(row.window_phase!==w.phase||row.hourly_rows_observed!==count||row.hourly_rows_expected_so_far!==count||
     row.coverage_complete_to_date!==true||!valid(row.score_to_date)||
     !safePos(row.actual_low_to_date)||!safePos(row.actual_high_to_date)||row.actual_low_to_date>row.actual_high_to_date||
     !Array.isArray(path[row.asset])||path[row.asset].length>168)return false;
  let previous=start,seen=0;
  for(const p of path[row.asset]){
   const time=utcHour(p?.observed_at_utc);
   if(!(time>previous&&time<=cutoff&&time%HOUR===0&&safePos(p.close)))return false;
   previous=time;
   if(time<=from||time>end)continue;
   if(p.close<row.actual_low_to_date||p.close>row.actual_high_to_date)return false;
   seen++;
  }
  return seen===count;
 });
}
function gone(reason){return{contract:'CN_PREMIUM_V2_PRICE_RANGE_PROOF_v1',
 status:'UNAVAILABLE',reason,window_items:[],price_range_family:null,public_issue_number:null,
 forecast_week:null,score_sealed:false,proof_sealed:false}}
export function sourceOnlyPriceRangeProof(snapshot,{now_utc}={}){
 const bad=reason=>gone(reason),now=parse(now_utc);
 if(!Number.isFinite(now))return bad('CLOCK_UNVERIFIED');
 if(snapshot?.schema!=='CN_PUBLIC_SNAPSHOT_V2')return bad('LATEST_SCHEMA_UNSUPPORTED');
 const m=snapshot.public_live_precision,pub=snapshot.public_series?.current_public_projection;
 if(m?.contract!=='CN_PUBLIC_LIVE_PRICE_PRECISION_v1'||
    m.public_issue_number!==pub?.public_issue_number||
    m.forecast_week!==pub?.forecast_week||
    m.score_family!=='PRICE_RANGE_PRECISION'||
    m.formula!=='70pct_containment_plus_30pct_jaccard')
   return bad('LIVE_SOURCE_OR_SCORE_FAMILY_UNVERIFIED');
 const issued=parse(m.frozen_at_utc),first=parse(m.scoring_valid_from_utc),cutoff=parse(m.live_as_of_utc);
 if(!Number.isFinite(issued)||!Number.isFinite(first)||issued>first||
    !Number.isFinite(cutoff)||cutoff>now)return bad('ISSUANCE_OR_OBSERVATION_CLOCK_UNVERIFIED');
 const hold=liveHold(snapshot);
 const freshnessSlaMinutes=Math.max(30,Number(m.freshness_sla_minutes)||90);
 const results=[];
 for(const id of WINS){
  const w=m.window_scores?.[id];
  if(!w)return bad('SOURCE_WINDOW_MISSING');
  const beginning=parse(w.window_start_utc),end=parse(w.window_end_utc);
  const scoring=parse(w.scoring_start_utc);
  if(!Number.isFinite(beginning)||!Number.isFinite(end)||end<=beginning||
     !Number.isFinite(scoring)||scoring<beginning||scoring>=end)return bad('WINDOW_TIME_UNVERIFIED');
  // The canonical hourly producer publishes NOT_STARTED before a window opens.
  // Normalize ONLY for display; never manufacture observations or scores.
  const phase=w.phase==='NOT_STARTED'?'PENDING':w.phase;
  if(phase!=='COMPLETE'&&phase!=='LIVE'&&phase!=='PENDING')return bad('WINDOW_PHASE_INVALID');
  const count=Number(w.observed_hours),expected=Number(w.expected_hours_final),
    scored=Number(w.rows_scored),total=Number(w.rows_total);
  if(![count,expected,scored,total].every(Number.isInteger)||
     count<0||expected<=0||count>expected||scored<0||total!==2||
     scored>total)return bad('SOURCE_WINDOW_COVERAGE_INVALID');
  const complete=phase==='COMPLETE'&&count===expected&&w.coverage_complete_to_date===true&&cutoff>=end;
  if(phase==='COMPLETE'&&!complete)return bad('MISLABELED_COMPLETE_WINDOW');
  if(phase==='LIVE'&&!(cutoff<end&&cutoff>=scoring))return bad('MISLABELED_LIVE_WINDOW');
  if(phase==='PENDING'&&(count!==0||scored!==0||valid(w.score_to_date)))return bad('PENDING_HAS_OBSERVATIONS');
  const rows=['BTC','ETH'].map(asset=>(m.rows||[]).find(row=>row.asset===asset&&row.window===id));
  if(rows.some(row=>!row||!safePos(row.forecast_low)||!safePos(row.forecast_high)||
    row.forecast_low>=row.forecast_high))return bad('FROZEN_RANGE_INVALID');
  const reported=phase!=='PENDING'&&scored===2&&valid(w.score_to_date);
  if(phase==='COMPLETE'&&!reported)return bad('COMPLETE_SCORE_MISSING');
  const recorded=reported&&!hold&&count>0&&w.coverage_complete_to_date===true&&
    (m.forecast_week<'2026-W52'||observedWindow(snapshot,id,w,rows,now));
  results.push({
   window:id,state:complete?'WINDOW_OBSERVED_COMPLETE':phase==='LIVE'?'WINDOW_IN_PROGRESS':'PENDING',
   start_utc:w.window_start_utc,end_utc:w.window_end_utc,
   frozen_sequence_text:typeof w.frozen_sequence_text==='string'?w.frozen_sequence_text:'',
   // v2.5.1: quote unit comes ONLY from the source's own declared label; never assumed.
   original_ranges:rows.map(row=>({asset:row.asset,low:row.forecast_low,high:row.forecast_high,
    quote:/^[A-Z]{3,5}$/.test(m.price_quote_labels?.forecast_model_declared?.[row.asset]||'')?
     m.price_quote_labels.forecast_model_declared[row.asset]:null})),
   observed_hours:count,expected_hours_final:expected,
   coverage_ratio:count/expected,
   observed_complete:complete,
   source_reported_score_to_date:recorded?w.score_to_date:null,
   source_score_status:recorded?'SOURCE_REPORTED_NOT_INDEPENDENTLY_SEALED':hold||'NOT_YET_SCORED'
  });
 }
 return {
  contract:'CN_PREMIUM_V2_PRICE_RANGE_PROOF_v1',status:'PROVISIONAL_SOURCE_READBACK',
  score_hold:hold||(results.some(w=>w.source_reported_score_to_date!==null)?null:'NOT_YET_SCORED'),
  forecast_week:m.forecast_week,public_issue_number:m.public_issue_number,
  freeze_issued_at_utc:m.frozen_at_utc,scoring_valid_from_utc:m.scoring_valid_from_utc,
  live_as_of_utc:m.live_as_of_utc,
  source_freshness_sla_minutes:freshnessSlaMinutes,
  source_valid_until_utc:new Date(cutoff+freshnessSlaMinutes*60000).toISOString(),
  source_stale:now-cutoff>freshnessSlaMinutes*60000,
  window_items:results,price_range_family:m.score_family,formula:m.formula,
  edge_score:null,score_sealed:false,proof_sealed:false
 };
}

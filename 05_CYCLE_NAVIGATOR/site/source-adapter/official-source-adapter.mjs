/**
 * Premium v2.1 / Graph B · SOURCE-ONLY domain adapter.
 * Source-only; approved root wiring is performed by site/promote-root.mjs.
 * Mirrors canonical source gates in site/frozen-week-chart.js instead of
 * deriving market predictions from graphic geometry.
 * No I/O, remote providers, mutable scores, Math.sin or synthetic sample data.
 */
const DAY=86400000;
const HOUR=3600000;
const NUM=x=>typeof x==='number'&&Number.isFinite(x)&&x>0;
const date=t=>typeof t==='string'?Date.parse(t):NaN;
// The seven-day range must be the ISO week actually named by its original source.
// Duration alone lets a perfectly formed W39 window be relabelled as W44/W45.
const isoMonday=label=>{
 const m=/^([0-9]{4})-W([0-9]{2})$/.exec(String(label||''));
 if(!m)return NaN;
 const year=Number(m[1]),week=Number(m[2]);
 if(year<1970||year>9998||week<1||week>53)return NaN;
 const jan4=Date.UTC(year,0,4);
 const monday=jan4-((new Date(jan4).getUTCDay()+6)%7)*DAY+(week-1)*7*DAY;
 return new Date(monday+3*DAY).getUTCFullYear()===year?monday:NaN;
};
const empty=(asset,reason)=>({
 contract:'CN_PREMIUM_V2_GRAPH_B_PRESENTATION_v1',
 asset,source_status:'UNAVAILABLE',source_reason:reason,
 forecast_status:'UNAVAILABLE',forecast:[],bands:[],
 actual_segments:[],hourly_observations:[],actual_daily_ranges:[],last_observed_at_utc:null,
 live_freshness:'UNAVAILABLE',is_current_quote:false,
 proof_authority:false,score_authority:false
});
function runs(points){
 const out=[];let current=[];
 for(const p of points){
   if(current.length&&p.time-current.at(-1).time!==HOUR/1000){
     out.push(current);current=[];
   }
   current.push(p);
 }
 if(current.length)out.push(current);
 return out;
}
// Read-only, hour-bound original daily OHLC evidence. This does NOT infer
// intraday high/low from hourly closes or turn an observation into a forecast.
// A day with any missing or conflicting hourly source is omitted completely.
function originalActualDaily(obs,asset,points,start,cutoff,now,actualQuote){
 const rows=obs?.[asset];
 if(obs?.timezone!=='UTC'||actualQuote!=='USDT'||!Array.isArray(rows)||rows.length!==7)return [];
 const byTime=new Map(points.map(p=>[p.time*1000,p.value]));
 const result=[];
 for(let i=0;i<7;i++){
  const row=rows[i],from=start+i*DAY,to=from+DAY;
  if(!row||row.day!==i+1||row.date!==new Date(from).toISOString().slice(0,10)||
     row.coverage_complete_to_date!==true||
     !Number.isInteger(row.observed_hours)||!Number.isInteger(row.expected_hours)||
     row.expected_hours<1||row.expected_hours>24||
     row.observed_hours!==row.expected_hours||
     !['LIVE','COMPLETE'].includes(row.status)||
     ![row.low,row.high,row.close].every(NUM)||
     row.low>row.close||row.close>row.high)continue;
  const expected=Math.min(24,Math.max(0,Math.floor((cutoff-from)/HOUR)));
  const asOf=date(row.as_of_utc);
  if(expected!==row.expected_hours||asOf!==from+expected*HOUR||
     asOf>now||asOf>cutoff||asOf>to||
     (row.status==='COMPLETE')!==(expected===24))continue;
  let contiguous=true,lastClose=null;
  for(let hour=1;hour<=expected;hour++){
   const close=byTime.get(from+hour*HOUR);
   if(!NUM(close)||close<row.low||close>row.high){contiguous=false;break}
   lastClose=close;
  }
  if(!contiguous||lastClose!==row.close)continue;
  result.push({day:i+1,date:row.date,status:row.status,
   low:row.low,high:row.high,close:row.close,
   as_of_utc:row.as_of_utc,as_of_time:asOf/1000,
   observed_hours:expected});
 }
 return result;
}
export function readOfficialGraphB(snapshot,asset,{now_utc,publication_lineage=null}={}){
 const bad=reason=>empty(asset,reason);
 if(asset!=='BTC'&&asset!=='ETH')return bad('UNSUPPORTED_ASSET');
 const now=date(now_utc);
 if(!Number.isFinite(now))return bad('NOW_CLOCK_UNVERIFIED');
 if(snapshot?.schema!=='CN_PUBLIC_SNAPSHOT_V2')return bad('SNAPSHOT_CONTRACT_MISMATCH');
 const pub=snapshot?.public_series?.current_public_projection||{},m=snapshot?.public_live_precision;
 if(m?.contract!=='CN_PUBLIC_LIVE_PRICE_PRECISION_v1'||
    m.public_issue_number!==pub.public_issue_number||
    m.forecast_week!==pub.forecast_week||
    !/^\d{4}-W\d{2}$/.test(String(m.forecast_week||'')))return bad('PUBLIC_WEEK_OR_ISSUE_MISMATCH');
 const a=m?.window_scores?.day_1_2,b=m?.window_scores?.day_5_7;
 const start=date(a?.window_start_utc),end=date(b?.window_end_utc);
 if(!Number.isFinite(start)||!Number.isFinite(end)||end-start!==7*DAY||
    start!==isoMonday(m.forecast_week))return bad('FROZEN_WEEK_BOUNDS_INVALID');
 const keys=['day_1_2','day_3_4','day_5_7'];
 const offsets=[[0,2],[2,4],[4,7]];
 if(keys.some((key,i)=>{
   const w=m.window_scores?.[key],[from,to]=offsets[i];
   return date(w?.window_start_utc)!==start+from*DAY||
      date(w?.window_end_utc)!==start+to*DAY;
 }))return bad('FROZEN_WEEK_BOUNDS_INVALID');
 // Never let Array.find silently choose between conflicting original rows.
 if(!Array.isArray(m.rows)||m.rows.some(r=>!r||typeof r!=='object'||Array.isArray(r)))
   return bad('ORIGINAL_RANGE_EVIDENCE_INVALID');
 const rows=keys.map(w=>m.rows.filter(r=>r.asset===asset&&r.window===w));
 if(rows.some(group=>group.length!==1||!NUM(group[0].forecast_low)||!NUM(group[0].forecast_high)||
      group[0].forecast_low>=group[0].forecast_high))return bad('ORIGINAL_RANGE_EVIDENCE_INVALID');
 const originalRows=rows.map(group=>group[0]);
 // Public label metadata is non-authoritative and never converts prices.
 const quotes=m?.price_quote_labels?.contract==='CN_PUBLIC_PRICE_QUOTE_LABELS_v1'
   ?m.price_quote_labels:null;
 const actualQuote=quotes?.actual_native_spot?.[asset]==='USDT'?'USDT':'UNAVAILABLE';
 const declared=quotes?.forecast_model_declared?.[asset];
 const forecastQuote=declared==='USD'||declared==='USDT'?declared:'UNAVAILABLE';
 // Distinct currency identifiers are not an exchange rate. A source-issued
 // USD expected-close must not be overlaid with the observed USDT chart.
 const quoteComparable=actualQuote==='USDT'&&forecastQuote===actualQuote;
 const obs=m?.daily_observations;
 const cutoff=date(obs?.observed_through_utc||m.live_as_of_utc);
 if(obs?.contract!=='CN_PUBLIC_DAILY_OBSERVATIONS_v1'||
    !Number.isFinite(cutoff)||cutoff>now||cutoff>end)return bad('OBSERVATION_CUTOFF_INVALID');
 const h=m.hourly_price_path;
 if(h?.contract!=='CN_PUBLIC_HOURLY_PRICE_PATH_v1'||
    h.source!=='HOURLY_SPOT_PASS_ONLY'||
    h.semantics!=='OBSERVED_HOURLY_CLOSE_NOT_A_PROSPECTIVE_FORECAST'||
    h.forecast_week!==m.forecast_week||
    h.public_issue_number!==m.public_issue_number||
    h.observed_through_utc!==obs.observed_through_utc)return bad('HOURLY_SOURCE_PROVENANCE_INVALID');
 const raw=h[asset];
 if(!Array.isArray(raw)||raw.length>168)return bad('HOURLY_ROWS_INVALID');
 let prev=start,valid=true;
 const points=raw.map(p=>{
   const t=date(p?.observed_at_utc);
   if(!/^\d{4}-\d{2}-\d{2}T\d{2}:00:00Z$/.test(String(p?.observed_at_utc||''))||
      !NUM(p?.close)||!Number.isFinite(t)||t<=prev||
      t>cutoff||t>now||t>end||(t-start)%HOUR!==0)valid=false;
   prev=t;
   return {time:t/1000,value:p?.close,observed_at_utc:p?.observed_at_utc};
 });
 if(!valid)return bad('HOURLY_SAMPLES_UNVERIFIED');
 const lowHigh=originalRows.map((r,i)=>({id:keys[i],forecast_low:r.forecast_low,forecast_high:r.forecast_high,
   window_start_utc:m.window_scores[keys[i]]?.window_start_utc,
   window_end_utc:m.window_scores[keys[i]]?.window_end_utc}));
 const freeze=m.daily_price_path,block=freeze?.[asset];
 let forecast=[],forecastStatus='UNAVAILABLE';
 if(freeze?.contract==='CN_FROZEN_DAILY_PRICE_PATH_v1'&&freeze.forecast_week===m.forecast_week&&block?.status==='PUBLISHED'){
   const issued=date(m.frozen_at_utc),values=block.points;
   const firstEligible=date(m.scoring_valid_from_utc||a?.scoring_start_utc);
   const good=Number.isFinite(issued)&&Number.isFinite(firstEligible)&&firstEligible>=start&&firstEligible<end&&
      issued<=now&&issued<firstEligible&&issued<start+DAY&&Array.isArray(values)&&values.length===7&&
      values.every((p,i)=>p?.day===i+1&&NUM(p?.expected_close)&&NUM(p?.low)&&NUM(p?.high)&&
      p.low<p.high&&p.low<=p.expected_close&&p.expected_close<=p.high);
   if(good&&quoteComparable){
     forecast=values.map((p,i)=>({day:i+1,time:(start+(i+1)*DAY)/1000,
       expected_close:p.expected_close,low:p.low,high:p.high}));
     forecastStatus='SOURCE_ISSUED';
   }else if(good){
     // Preserve genuine source issuance status while declining an unsupported
     // comparison. Existing 7 original prices remain in the immutable freeze.
     forecastStatus='SOURCE_ISSUED_QUOTE_INCOMPARABLE';
   }else forecastStatus='PUBLISHED_INVALID_FAIL_CLOSED';
 }
 // Seven individual prospective high/low ranges from the original freeze.
 // Never infer a daily closing-price path, outcome or action from these rows.
 const dr=m.daily_range_plan,drAsset=dr?.[asset];
 let dailyRanges=[],dailyRangeStatus='UNAVAILABLE';
 if(dr?.contract==='CN_FROZEN_DAILY_RANGE_PLAN_v1'&&dr.forecast_week===m.forecast_week&&drAsset?.status==='PUBLISHED'){
  const issued=date(m.frozen_at_utc),eligible=date(m.scoring_valid_from_utc||a?.scoring_start_utc);
  const data=drAsset.points;
  const weekLow=Math.min(...lowHigh.map(w=>w.forecast_low));
  const weekHigh=Math.max(...lowHigh.map(w=>w.forecast_high));
  const good=Number.isFinite(issued)&&Number.isFinite(eligible)&&issued<eligible&&
     issued<=now&&issued<start+DAY&&eligible>=start&&eligible<end&&
     Array.isArray(data)&&data.length===7&&
     data.every((p,i)=>p?.day===i+1&&NUM(p?.low)&&NUM(p?.high)&&
       p.low>=weekLow&&p.high<=weekHigh&&p.low<p.high&&
       typeof p.why==='string'&&p.why.length>=12&&
       typeof p.invalidate_if==='string'&&p.invalidate_if.length>=8);
  if(good&&quoteComparable){
   dailyRanges=data.map((p,i)=>({day:i+1,low:p.low,high:p.high,
      why:p.why,invalidate_if:p.invalidate_if,
      window_start_utc:new Date(start+i*DAY).toISOString(),
      window_end_utc:new Date(start+(i+1)*DAY).toISOString()}));
   dailyRangeStatus='SOURCE_ISSUED';
  }else if(good){
   dailyRangeStatus='SOURCE_ISSUED_QUOTE_INCOMPARABLE';
  }else dailyRangeStatus='PUBLISHED_INVALID_FAIL_CLOSED';
 }
 // Even a source-issued central daily path cannot bypass the original
 // companion range contract when BOTH claim to be published. A mismatch
 // invalidates both plotted presentations, not the immutable source bytes.
 const bothDailyPublished=freeze?.contract==='CN_FROZEN_DAILY_PRICE_PATH_v1'&&
  dr?.contract==='CN_FROZEN_DAILY_RANGE_PLAN_v1'&&
  freeze.forecast_week===m.forecast_week&&dr.forecast_week===m.forecast_week&&
  block?.status==='PUBLISHED'&&drAsset?.status==='PUBLISHED';
 if(bothDailyPublished){
  const left=block.points,right=drAsset.points;
  const same=Array.isArray(left)&&Array.isArray(right)&&left.length===7&&right.length===7&&
   left.every((p,i)=>p?.day===i+1&&right[i]?.day===i+1&&
     p.low===right[i].low&&p.high===right[i].high);
  if(!same){
   forecast=[];dailyRanges=[];
   forecastStatus='PUBLISHED_INVALID_FAIL_CLOSED';
   dailyRangeStatus='PUBLISHED_INVALID_FAIL_CLOSED';
  }
 }
 const actualDailyRanges=originalActualDaily(obs,asset,points,start,cutoff,now,actualQuote);
 // The global cutoff is provenance, NOT the last price for this asset.
 // BTC may have missing rows while ETH continues to publish fresh closes.
 const lastAssetClose=points.at(-1)?.observed_at_utc||null;
 const lastAssetTime=date(lastAssetClose);
 const stale=!Number.isFinite(lastAssetTime)||
   now-lastAssetTime>Math.max(30,Number(m.freshness_sla_minutes)||90)*60000;
 const lineageOK=!publication_lineage||(
   publication_lineage.contract==='CN_PUBLICATION_LINEAGE_RELEASE_RECEIPT_v1'&&
   publication_lineage.forecast_week===m.forecast_week&&
   publication_lineage.public_issue_number===m.public_issue_number&&
   publication_lineage.source_to_public_equality==='PASS'&&
   publication_lineage.last_observed_close_utc===h.observed_through_utc
 );
 if(!lineageOK)return bad('PUBLIC_RELEASE_LINEAGE_MISMATCH');
 return {
   contract:'CN_PREMIUM_V2_GRAPH_B_PRESENTATION_v1',
   asset,public_issue_number:m.public_issue_number,forecast_week:m.forecast_week,
   actual_quote_unit:actualQuote,forecast_declared_quote_unit:forecastQuote,
   forecast_comparison_quote_status:quoteComparable?'SAME_DECLARED_UNIT':'UNVERIFIED_OR_DIFFERENT_UNIT',
   source_status:'SOURCE_BOUNDED',source_reason:null,
   forecast_status:forecastStatus,forecast,bands:lowHigh,
   daily_range_status:dailyRangeStatus,daily_ranges:dailyRanges,
   hourly_observations:points,actual_segments:runs(points),
   actual_daily_ranges:actualDailyRanges,
   last_observed_at_utc:lastAssetClose,
   provenance_observed_through_utc:h.observed_through_utc,
   live_freshness:stale?'STALE':'FRESH',
   source_freshness_sla_minutes:Math.max(30,Number(m.freshness_sla_minutes)||90),
   is_current_quote:!stale&&points.length>0,
   first_known_frozen_at_utc:m.frozen_at_utc||null,
   publication_lineage_status:publication_lineage?'MATCHED':'NOT_PROVIDED',
   proof_authority:false,score_authority:false
 };
}
/**
 * Only eligible actual observations at or before a selected original UTC hour.
 * No extrapolation, synthetic interpolation or recomputation of frozen forecast.
 */
export function replayObservedUntil(model,utc_hour){
 if(model?.contract!=='CN_PREMIUM_V2_GRAPH_B_PRESENTATION_v1'||
   !Array.isArray(model.hourly_observations))return [];
 const until=date(utc_hour);
 if(!Number.isFinite(until))return [];
 return runs(model.hourly_observations.filter(p=>p.time*1000<=until));
}

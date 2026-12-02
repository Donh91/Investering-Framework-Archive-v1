// Build-time handling of the public pointers that look current but are not.
// Presentation metadata only: nothing is scored, reconstructed or recomputed.
//  - public_series.latest_published is the last user-confirmed X post (an optional
//    downstream channel), not the current issue. The site freeze is the source of record.
//  - range_score comes from LATEST_RANGE_SCORE.json. Its only writer
//    (scripts/cycle_navigator/reconcile_published_ranges.py) is a one-off script that no
//    workflow runs, so the pointer has stayed at W39 while the canonical completed
//    scorecard (latest_completed_score) moved on.
//  - prospective_range is the consumer readback of LATEST_PROSPECTIVE_RANGE.json, a W39
//    continuity bridge. The weekly issue's own forecast freeze has carried the ranges since.
// Retirement rule: a superseded pointer is published as a tombstone. The key stays, because
// consumers still read it (see below), but it carries no value that could read as current.
//  - range_score readers: navigator-app src/data/proof.ts (pointerMismatches) and the
//    unshipped legacy site/weekly-score.js. Both skip a pointer without a week or a score.
//  - prospective_range readers: the legacy site/app.js (renderRanges; falls back to the
//    forecast freeze) and the validate-v2.mjs source check for that reader.
// Consumers should read latest_completed_forecast / latest_completed_score for the last
// completed week, current_public_projection / latest_site_freeze for the current one, and
// package.forecast_freeze for the current ranges.
const WEEK=/^\d{4}-W\d{2}$/;
const pick=(obj,keys)=>Object.fromEntries(keys.filter(k=>Object.prototype.hasOwnProperty.call(obj||{},k)).map(k=>[k,obj[k]]));
const text=v=>typeof v==='string'&&v.length>0&&v.length<=120;
const price=v=>typeof v==='number'&&Number.isFinite(v)&&v>0;

export function labelPublishedPointer(series,raw){
 if(!series)return series;
 const out={...series};
 const current=raw?.current_public_projection?.forecast_week;
 if(series.latest_published&&Object.keys(series.latest_published).length){
  const week=series.latest_published.forecast_week;
  out.latest_published={...series.latest_published,channel:'X',
   semantics:'LAST_USER_CONFIRMED_X_POST_OPTIONAL_DOWNSTREAM_NOT_CURRENT_ISSUE',
   pointer_status:WEEK.test(String(week))&&WEEK.test(String(current))?
    (week<current?'BEHIND_CURRENT_ISSUE':'CURRENT_ISSUE'):'UNVERIFIED'};
 }
 const freeze=pick(raw?.latest_site_freeze,['public_issue_number','forecast_week']);
 if(Object.keys(freeze).length)out.latest_site_freeze={...freeze,semantics:'PUBLIC_SITE_FREEZE_SOURCE_OF_RECORD'};
 return out;
}

/**
 * range_score: values are published only while the pointer names the completed week.
 * A superseded pointer becomes a tombstone that names its last week under last_pointer
 * (never as a top-level forecast_week) and says where the current score is.
 * A pointer that cannot be compared is withheld as UNVERIFIED rather than assumed current.
 */
export function labelRangeScorePointer(rangeScore,raw){
 if(!rangeScore||typeof rangeScore!=='object')return rangeScore;
 const done=raw?.latest_completed_score,week=rangeScore.forecast_week;
 const comparable=WEEK.test(String(week))&&WEEK.test(String(done?.forecast_week));
 if(comparable&&week===done.forecast_week)return {...rangeScore,pointer_status:'CURRENT'};
 const base=text(rangeScore.contract)?{contract:rangeScore.contract}:{};
 if(comparable&&week<done.forecast_week){
  return {...base,pointer_status:'RETIRED_SUPERSEDED',retired:true,values_withheld:true,
   semantics:'RETIRED_POINTER_NO_CURRENT_VALUES_READ_LATEST_COMPLETED_FORECAST',
   last_pointer:{forecast_week:week,...(Number.isInteger(rangeScore.issue_scored)?{issue_scored:rangeScore.issue_scored}:{})},
   superseded_by:{...pick(done,['public_issue_number','forecast_week','price_range_score','status']),
    read_from:'latest_completed_forecast'}};
 }
 return {...base,pointer_status:'UNVERIFIED',retired:false,values_withheld:true,
  semantics:'POINTER_NOT_COMPARABLE_WITH_COMPLETED_WEEK_VALUES_WITHHELD'};
}

/**
 * prospective_range: an admitted bridge passes through unchanged apart from its label.
 * A readback that is not admitted never carried values; it is reduced to public fields
 * (no repository path or content hash) and marked retired when the bridge's own target
 * week is behind the week that was asked for.
 */
export function labelProspectiveRangePointer(readback,raw,pkg){
 if(!readback||typeof readback!=='object')return readback;
 if(readback.consumer_receipt?.range_values_admitted===true)return {...readback,pointer_status:'CURRENT'};
 const asked=readback.target_week,observed=readback.observed_target_week;
 const behind=WEEK.test(String(asked))&&WEEK.test(String(observed))&&observed<asked;
 const out={...pick(readback,['contract','producer','status']),
  reason_codes:Array.isArray(readback.reason_codes)?readback.reason_codes.filter(text):[],
  range_values_admitted:false,scientific_admission:false,portfolio_authority:false,
  pointer_status:behind?'RETIRED_SUPERSEDED':'UNAVAILABLE',retired:behind,
  semantics:behind?'RETIRED_BRIDGE_NO_VALUES_READ_PACKAGE_FORECAST_FREEZE':'BRIDGE_READBACK_NOT_ADMITTED_NO_VALUES',
  ...(WEEK.test(String(asked))?{requested_week:asked}:{}),
  ...(WEEK.test(String(observed))?{last_bridge_target_week:observed}:{})};
 const freeze=pkg?.forecast_freeze,current=raw?.current_public_projection;
 // Name the replacement only when the current weekly freeze really carries both ranges.
 if(behind&&current?.forecast_week===asked&&['btc_range_low','btc_range_high','eth_range_low','eth_range_high'].every(k=>price(freeze?.[k])))
  out.superseded_by={...pick(current,['public_issue_number','forecast_week']),read_from:'package.forecast_freeze'};
 return out;
}

// Gate on the BUILT public snapshot (SITE_CONTRACT.md, root page rule 3). The unit tests above
// cover the labellers; this checks that the build actually applied them. It runs on
// dist/data/latest.json in tests/cn-v2-real-public-adapter.test.mjs, which the Pages job and
// the public contract gate both execute after build-public.mjs. Returns violation codes.
const POINTER_STATUSES=new Set(['CURRENT','RETIRED_SUPERSEDED','UNVERIFIED','UNAVAILABLE']);
const POINTER_VALUE_KEYS={
 range_score:['forecast_week','issue_scored','price_range_score','btc_score','eth_score','intraday_window_scores','path','status'],
 prospective_range:['target_week','observed_target_week','source_path','content_sha256','consumer','weekly','intraday','rules']};
const REPOSITORY_STRING=/\d{2}_[A-Z][A-Z0-9_]*\/|LATEST_[A-Z_]+\.json|MASTER_MONDAY|Donh91|Investering-Framework|week_dir/;
export function publicPointerViolations(snapshot){
 const out=[];
 for(const [key,values] of Object.entries(POINTER_VALUE_KEYS)){
  const p=snapshot?.[key];
  if(p===null||p===undefined)continue;
  if(typeof p!=='object'||Array.isArray(p)){out.push(key+':NOT_AN_OBJECT');continue}
  if(!POINTER_STATUSES.has(p.pointer_status)){out.push(key+':UNLABELLED_POINTER_STATUS');continue}
  if(p.pointer_status==='CURRENT')continue;
  for(const k of values)if(Object.prototype.hasOwnProperty.call(p,k))out.push(key+':VALUE_WITHOUT_CURRENT:'+k);
  if(p.last_pointer!==undefined&&(typeof p.last_pointer!=='object'||p.last_pointer===null||
     Object.keys(p.last_pointer).some(k=>k!=='forecast_week'&&k!=='issue_scored')))out.push(key+':LAST_POINTER_CARRIES_VALUES');
  if(REPOSITORY_STRING.test(JSON.stringify(p)))out.push(key+':REPOSITORY_PATH');
 }
 return out;
}

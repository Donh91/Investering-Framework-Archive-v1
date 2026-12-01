// Build-time labels for the two public pointers that look current but are not.
// Presentation metadata only: no values change, nothing is scored or reconstructed.
//  - public_series.latest_published is the last user-confirmed X post (an optional
//    downstream channel), not the current issue. The site freeze is the source of record.
//  - range_score comes from LATEST_RANGE_SCORE.json, a separately maintained pointer that
//    can lag the canonical completed scorecard (latest_completed_score).
// Consumers should read latest_completed_forecast / latest_completed_score for the last
// completed week and current_public_projection / latest_site_freeze for the current one.
const WEEK=/^\d{4}-W\d{2}$/;
const pick=(obj,keys)=>Object.fromEntries(keys.filter(k=>Object.prototype.hasOwnProperty.call(obj||{},k)).map(k=>[k,obj[k]]));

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

export function labelRangeScorePointer(rangeScore,raw){
 if(!rangeScore||typeof rangeScore!=='object')return rangeScore;
 const done=raw?.latest_completed_score,week=rangeScore.forecast_week;
 let status='UNVERIFIED',supersededBy=null;
 if(WEEK.test(String(week))&&WEEK.test(String(done?.forecast_week))){
  if(week<done.forecast_week){
   status='STALE_SUPERSEDED';
   supersededBy=pick(done,['public_issue_number','forecast_week','price_range_score','status']);
  }else if(week===done.forecast_week)status='CURRENT';
 }
 return {...rangeScore,pointer_status:status,
  ...(supersededBy?{superseded_by:{...supersededBy,read_from:'latest_completed_forecast'}}:{})};
}

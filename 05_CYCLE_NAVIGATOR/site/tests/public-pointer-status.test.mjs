import test from 'node:test';
import assert from 'node:assert/strict';
import {labelProspectiveRangePointer,labelPublishedPointer,labelRangeScorePointer,publicPointerViolations} from '../public-pointer-status.mjs';

// Raw index shape of 05_CYCLE_NAVIGATOR/public_series/CN_PUBLIC_SERIES_INDEX.json on 2026-12-01.
const raw={contract:'CN_PUBLIC_SERIES_INDEX_v1',
 latest_published:{public_issue_number:28,forecast_week:'2026-W41',publication_receipt:'x'},
 latest_site_freeze:{public_issue_number:36,forecast_week:'2026-W49',frozen_unix:1796029787,site_publication_receipt:'x'},
 latest_completed_score:{public_issue_number:35,forecast_week:'2026-W48',price_range_score:55.11,status:'FINAL_DUAL_TRACK',scorecard_path:'x'},
 current_public_projection:{public_issue_number:36,forecast_week:'2026-W49',publication_status:'X_READY_NOT_CONFIRMED_PUBLISHED'}};
const series={contract:raw.contract,latest_published:{public_issue_number:28,forecast_week:'2026-W41'},
 latest_completed_score:{public_issue_number:35,forecast_week:'2026-W48',price_range_score:55.11,status:'FINAL_DUAL_TRACK'},
 current_public_projection:{public_issue_number:36,forecast_week:'2026-W49',publication_status:'X_READY_NOT_CONFIRMED_PUBLISHED'}};
const range={contract:'CN_LATEST_RANGE_SCORE_POINTER_v1',forecast_week:'2026-W39',issue_scored:26,price_range_score:81.85};

test('latest_published is labelled as the last X post behind the current issue; site freeze is added',()=>{
 const out=labelPublishedPointer(series,raw);
 assert.equal(out.latest_published.public_issue_number,28);
 assert.equal(out.latest_published.channel,'X');
 assert.equal(out.latest_published.pointer_status,'BEHIND_CURRENT_ISSUE');
 assert.deepEqual(out.latest_site_freeze,{public_issue_number:36,forecast_week:'2026-W49',semantics:'PUBLIC_SITE_FREEZE_SOURCE_OF_RECORD'});
 assert.deepEqual(out.latest_completed_score,series.latest_completed_score,'other fields unchanged');
 assert.ok(!JSON.stringify(out).includes('receipt'),'no repository paths leak into the public pointer');
 assert.equal(series.latest_published.channel,undefined,'input not mutated');
});

// Full shape of 05_CYCLE_NAVIGATOR/LATEST_RANGE_SCORE.json (stuck at W39 since 2026-09).
const rangeFull={...range,path:'05_CYCLE_NAVIGATOR/public_scorecards/2026/W39/CN26_PUBLIC_SCORECARD.json',
 btc_score:78.66,eth_score:85.05,intraday_window_scores:{day_1_2:83.19,day_3_4:86.35,day_5_7:76.02},
 status:'FINAL_RECONCILED_FROM_USER_CONFIRMED_PROSPECTIVE_RANGES'};

// Changed 2026-12-02 (CN site part 2): #2432 only labelled the stale pointer STALE_SUPERSEDED and
// kept its W39 values. A superseded pointer is now retired: the key stays for its readers, but no
// stale value is published. The assertions below replace the old "value kept, only labelled" pin.
test('range_score older than the completed week is retired: tombstone only, no stale value',()=>{
 const out=labelRangeScorePointer(rangeFull,raw);
 assert.deepEqual(out,{contract:'CN_LATEST_RANGE_SCORE_POINTER_v1',pointer_status:'RETIRED_SUPERSEDED',retired:true,
  values_withheld:true,semantics:'RETIRED_POINTER_NO_CURRENT_VALUES_READ_LATEST_COMPLETED_FORECAST',
  last_pointer:{forecast_week:'2026-W39',issue_scored:26},
  superseded_by:{public_issue_number:35,forecast_week:'2026-W48',price_range_score:55.11,
   status:'FINAL_DUAL_TRACK',read_from:'latest_completed_forecast'}});
 // Nothing that reads as a current score, week or issue at the top level, and no repository path.
 for(const key of ['forecast_week','issue_scored','price_range_score','btc_score','eth_score','intraday_window_scores','status','path'])
  assert.equal(key in out,false,key);
 assert.ok(!/81\.85|78\.66|85\.05|83\.19|public_scorecards/.test(JSON.stringify(out)));
 assert.equal(rangeFull.price_range_score,81.85,'input not mutated');
});

test('range_score for the completed week passes through as CURRENT; an uncomparable pointer is withheld',()=>{
 const current=labelRangeScorePointer({...rangeFull,forecast_week:'2026-W48',issue_scored:35,price_range_score:55.11},raw);
 assert.equal(current.pointer_status,'CURRENT');assert.equal(current.price_range_score,55.11);
 assert.equal(current.forecast_week,'2026-W48');assert.equal(current.retired,undefined);
 for(const [pointer,index] of [[{...rangeFull,forecast_week:'W39'},raw],[rangeFull,{}],[rangeFull,null],
   [{...rangeFull,forecast_week:'2026-W50'},raw],[{...rangeFull,forecast_week:undefined},raw],
   [rangeFull,{latest_completed_score:{forecast_week:'W48'}}]]){
  const out=labelRangeScorePointer(pointer,index);
  assert.equal(out.pointer_status,'UNVERIFIED');assert.equal(out.retired,false);assert.equal(out.values_withheld,true);
  assert.equal(out.price_range_score,undefined);assert.equal(out.forecast_week,undefined);assert.equal(out.superseded_by,undefined);
 }
 assert.equal(labelRangeScorePointer(null,raw),null);
 assert.equal(labelRangeScorePointer(undefined,raw),undefined);
 assert.equal(labelPublishedPointer(null,raw),null);
});

test('the two readers of range_score skip the tombstone instead of breaking',()=>{
 const out=labelRangeScorePointer(rangeFull,raw);
 // navigator-app src/data/proof.ts pointerMismatches: skips unless forecast_week is a week string.
 const navigatorFlags=v=>!!v&&typeof v==='object'&&/^\d{4}-W\d{2}$/.test(String(v.forecast_week))&&v.forecast_week!=='2026-W48';
 assert.equal(navigatorFlags(rangeFull),true,'the raw stale pointer was flagged');
 assert.equal(navigatorFlags(out),false,'the tombstone is not read as a pointer to another week');
 // site/weekly-score.js supplementalRangeScore: returns null without a numeric score and issue.
 const numeric=v=>v!==null&&v!==undefined&&v!==''&&Number.isFinite(Number(v));
 assert.equal(numeric(out.price_range_score)&&numeric(out.issue_scored),false);
});

// Readback shape of scripts/cycle_navigator/prospective_range_bridge.py on 2026-12-02.
const readback={consumer:'WEEKLY_CN_AND_MASTER_MONDAY_CONTEXT',content_sha256:'a'.repeat(64),
 contract:'CN_PROSPECTIVE_RANGE_CONSUMER_READBACK_v1',observed_target_week:'2026-W39',portfolio_authority:false,
 producer:'CN_PROSPECTIVE_RANGE_BRIDGE_v1',range_values_admitted:false,reason_codes:['BRIDGE_TARGET_WEEK_MISMATCH'],
 scientific_admission:false,source_path:'05_CYCLE_NAVIGATOR/LATEST_PROSPECTIVE_RANGE.json',status:'STALE',target_week:'2026-W49'};
const pkg={forecast_freeze:{btc_range_low:53375.34,btc_range_high:61401.17,eth_range_low:1443.69,eth_range_high:1728.42}};

test('prospective_range behind the current week is retired and names the forecast freeze as replacement',()=>{
 const out=labelProspectiveRangePointer(readback,raw,pkg);
 assert.deepEqual(out,{contract:'CN_PROSPECTIVE_RANGE_CONSUMER_READBACK_v1',producer:'CN_PROSPECTIVE_RANGE_BRIDGE_v1',
  status:'STALE',reason_codes:['BRIDGE_TARGET_WEEK_MISMATCH'],range_values_admitted:false,scientific_admission:false,
  portfolio_authority:false,pointer_status:'RETIRED_SUPERSEDED',retired:true,
  semantics:'RETIRED_BRIDGE_NO_VALUES_READ_PACKAGE_FORECAST_FREEZE',requested_week:'2026-W49',
  last_bridge_target_week:'2026-W39',superseded_by:{public_issue_number:36,forecast_week:'2026-W49',read_from:'package.forecast_freeze'}});
 // No week that reads as the pointer's current target, no repository path, hash or internal consumer name.
 for(const key of ['target_week','observed_target_week','source_path','content_sha256','consumer','weekly','intraday','rules'])
  assert.equal(key in out,false,key);
 assert.ok(!/05_CYCLE_NAVIGATOR|MASTER_MONDAY/.test(JSON.stringify(out)));
 // The legacy site/app.js renderRanges reader: without weekly values and rules it uses the forecast freeze.
 const useProspective=out?.rules?.website_consume===true&&out?.weekly?.BTC?.low!=null;
 assert.equal(useProspective,false);
 assert.equal(readback.source_path,'05_CYCLE_NAVIGATOR/LATEST_PROSPECTIVE_RANGE.json','input not mutated');
});

test('prospective_range: no replacement is named without a matching freeze; unavailable is not called retired',()=>{
 assert.equal(labelProspectiveRangePointer(readback,raw,{forecast_freeze:{btc_range_low:null}}).superseded_by,undefined);
 assert.equal(labelProspectiveRangePointer(readback,raw,null).superseded_by,undefined);
 assert.equal(labelProspectiveRangePointer(readback,{current_public_projection:{forecast_week:'2026-W50'}},pkg).superseded_by,undefined);
 const unavailable=labelProspectiveRangePointer({contract:'CN_PROSPECTIVE_RANGE_CONSUMER_READBACK_v1',status:'SOURCE_UNAVAILABLE',
  reason_codes:['BRIDGE_VALIDATOR_UNAVAILABLE'],producer:'CN_PROSPECTIVE_RANGE_BRIDGE_v1',consumer:'PUBLIC_SITE',
  range_values_admitted:false,scientific_admission:false,portfolio_authority:false},raw,pkg);
 assert.equal(unavailable.pointer_status,'UNAVAILABLE');assert.equal(unavailable.retired,false);
 assert.equal(unavailable.status,'SOURCE_UNAVAILABLE');assert.equal(unavailable.superseded_by,undefined);
 assert.equal(unavailable.requested_week,undefined);
 const conflicted=labelProspectiveRangePointer({...readback,status:'CONFLICTED',observed_target_week:'2026-W49',
  reason_codes:['BRIDGE_SOURCE_WEEK_MISMATCH',{bad:1},'x'.repeat(200)]},raw,pkg);
 assert.equal(conflicted.pointer_status,'UNAVAILABLE');assert.deepEqual(conflicted.reason_codes,['BRIDGE_SOURCE_WEEK_MISMATCH']);
 assert.equal(labelProspectiveRangePointer(null,raw,pkg),null);
});

test('prospective_range: an admitted bridge keeps its values and is labelled CURRENT',()=>{
 const admitted={contract:'CN_PROSPECTIVE_RANGE_BRIDGE_v1',target_week:'2026-W49',weekly:{BTC:{low:1,high:2},ETH:{low:3,high:4}},
  rules:{website_consume:true},consumer_receipt:{range_values_admitted:true}};
 const out=labelProspectiveRangePointer(admitted,raw,pkg);
 assert.equal(out.pointer_status,'CURRENT');assert.deepEqual(out.weekly,admitted.weekly);
 assert.equal(out.target_week,'2026-W49');assert.equal(out.retired,undefined);
});

test('built-snapshot gate: labelled pointers pass; an unlabelled build output fails with the reason',()=>{
 const labelled={range_score:labelRangeScorePointer(rangeFull,raw),prospective_range:labelProspectiveRangePointer(readback,raw,pkg)};
 assert.deepEqual(publicPointerViolations(labelled),[]);
 assert.deepEqual(publicPointerViolations({range_score:labelRangeScorePointer({...range,forecast_week:'2026-W48'},raw)}),[],'CURRENT keeps values');
 assert.deepEqual(publicPointerViolations({range_score:labelRangeScorePointer({...range,forecast_week:'W39'},raw)}),[],'UNVERIFIED tombstone');
 assert.deepEqual(publicPointerViolations({}),[]);assert.deepEqual(publicPointerViolations(null),[]);
 // The build without the labellers (raw source objects published as-is).
 const raw38=publicPointerViolations({range_score:rangeFull});
 assert.deepEqual(raw38,['range_score:UNLABELLED_POINTER_STATUS']);
 assert.deepEqual(publicPointerViolations({prospective_range:readback}),['prospective_range:UNLABELLED_POINTER_STATUS']);
 // The pre-retirement label (status kept, values kept) is no longer an accepted state.
 assert.deepEqual(publicPointerViolations({range_score:{...rangeFull,pointer_status:'STALE_SUPERSEDED'}}),['range_score:UNLABELLED_POINTER_STATUS']);
 // A retired label with values left in, or a path smuggled into another field, still fails.
 const leaky={...labelled.range_score,price_range_score:81.85,path:rangeFull.path};
 assert.deepEqual(publicPointerViolations({range_score:leaky}),
  ['range_score:VALUE_WITHOUT_CURRENT:price_range_score','range_score:VALUE_WITHOUT_CURRENT:path','range_score:REPOSITORY_PATH']);
 assert.deepEqual(publicPointerViolations({range_score:{...labelled.range_score,last_pointer:{forecast_week:'2026-W39',price_range_score:81.85}}}),
  ['range_score:LAST_POINTER_CARRIES_VALUES']);
 assert.deepEqual(publicPointerViolations({prospective_range:{...labelled.prospective_range,note:'see 05_CYCLE_NAVIGATOR/LATEST_PROSPECTIVE_RANGE.json'}}),
  ['prospective_range:REPOSITORY_PATH']);
 assert.deepEqual(publicPointerViolations({prospective_range:{...labelled.prospective_range,source_path:readback.source_path,content_sha256:'ab'}}),
  ['prospective_range:VALUE_WITHOUT_CURRENT:source_path','prospective_range:VALUE_WITHOUT_CURRENT:content_sha256','prospective_range:REPOSITORY_PATH']);
 assert.deepEqual(publicPointerViolations({range_score:'81.85',prospective_range:[]}),['range_score:NOT_AN_OBJECT','prospective_range:NOT_AN_OBJECT']);
});

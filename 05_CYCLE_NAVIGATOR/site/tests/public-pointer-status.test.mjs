import test from 'node:test';
import assert from 'node:assert/strict';
import {labelPublishedPointer,labelRangeScorePointer} from '../public-pointer-status.mjs';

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

test('range_score older than the completed week is STALE_SUPERSEDED and points at the completed receipt',()=>{
 const out=labelRangeScorePointer(range,raw);
 assert.equal(out.price_range_score,81.85,'value kept, only labelled');
 assert.equal(out.pointer_status,'STALE_SUPERSEDED');
 assert.deepEqual(out.superseded_by,{public_issue_number:35,forecast_week:'2026-W48',price_range_score:55.11,
  status:'FINAL_DUAL_TRACK',read_from:'latest_completed_forecast'});
 assert.equal(labelRangeScorePointer({...range,forecast_week:'2026-W48'},raw).pointer_status,'CURRENT');
 assert.equal(labelRangeScorePointer({...range,forecast_week:'W39'},raw).pointer_status,'UNVERIFIED');
 assert.equal(labelRangeScorePointer(null,raw),null);
 assert.equal(labelPublishedPointer(null,raw),null);
});

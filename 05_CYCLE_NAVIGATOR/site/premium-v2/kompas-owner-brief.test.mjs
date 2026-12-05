import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {importantStatusLine,btcNextDays,extraHorizonRows} from './kompas-owner-brief.mjs';

const now=Date.parse('2026-11-10T09:10:00Z');
function feeds(over={}){
 const compass={
  contract:'PUBLIC_COMPASS_PROJECTION_v1',data_status:'OK',compass_id:'CMP-1',
  issued_at_utc:'2026-11-10T08:24:34Z',action_now:'HOLD_WAIT',
  weekly_context:{status:'ALIGNED',forecast_week:'2026-W46'},
  full_stack:{contract:'PUBLIC_COMPASS_FULL_STACK_READBACK_v1',
   official_freshness:{valid_until_utc:'2026-11-10T11:00:00.000Z'},
   source_status:{native:'VERIFIED_NEWER_OR_DIFFERENT_SOURCE',auto_market_state:'HASH_VERIFIED'},
   native:{now:'HOLD_WAIT',data_health:'PASS',checked_at_utc:'2026-11-10T08:53:30Z',official_source_aligned:false}},
  ...over};
 const view={compass:{state:'FRESH',permit_path_live_gates:true,compass_id:'CMP-1'},
  weekly:{state:'DEGRADED',forecast_week:'2026-W46',btc_range:{low:71289.02,high:76967.74}}};
 return {compass,view};
}

test('important status states official issue and the newer native check, never a new action',()=>{
 const {compass,view}=feeds();
 const s=importantStatusLine({compass,view,lang:'da',now});
 assert.equal(s.text,'Officiel udgave 09.24: Afvent. Nyere kontrol 09.53: Afvent, ikke afstemt med officiel udgave. Kun den officielle vurdering styrer handlingen.');
 assert.equal(s.tone,'warning');
 const en=importantStatusLine({compass,view,lang:'en',now});
 assert.match(en.text,/^Official issue 09:24: Wait\. Newer check 09:53: Wait, not aligned/);
});

test('degraded native check is labelled from its typed enum only',()=>{
 const base=feeds();
 const {compass,view}=feeds({full_stack:{...base.compass.full_stack,
  source_status:{native:'SOURCE_ALIGNED',auto_market_state:'HASH_VERIFIED'},
  native:{now:'HOLD_WAIT_DATA_DEGRADED',data_health:'DEGRADED',checked_at_utc:'2026-11-10T08:48:00Z',official_source_aligned:true}}});
 const s=importantStatusLine({compass,view,lang:'da',now});
 assert.match(s.text,/Nyere kontrol 09\.48: Afvent · datakvalitet forringet\./);
 assert.equal(s.tone,'warning');
});

test('no status line when the official issue is not current or the action is unknown',()=>{
 const {compass,view}=feeds();
 assert.equal(importantStatusLine({compass,view,now:Date.parse('2026-11-10T11:30:00Z')}),null);
 assert.equal(importantStatusLine({compass:{...compass,action_now:'BUY'},view,now}),null);
 const older=feeds({full_stack:{...compass.full_stack,native:{...compass.full_stack.native,checked_at_utc:'2026-11-10T08:00:00Z'}}});
 const s=importantStatusLine({...older,now});
 assert.equal(s.text,'Officiel udgave 09.24: Afvent. Kun den officielle vurdering styrer handlingen.');
 assert.equal(s.tone,'ok');
});

const daily=[[73710.46,75323.22,74516.84],[73380.59,75129.64,74255.12],[73478.41,75363.75,74421.08],
 [73196.41,75218.03,74207.22],[73554.76,75712.67,74633.72],[73796.41,76090.61,74943.51],[73584.69,76015.18,74799.94]]
 .map(([low,high,expected_close],i)=>({day:i+1,low,high,expected_close}));
const readback={status:'SOURCE_ISSUED_BOTH',quote:'USDT',forecast_week:'2026-W46',BTC:{original_daily:daily}};

test('BTC next three days are the original frozen points, starting today (UTC day)',()=>{
 const {view}=feeds();
 const r=btcNextDays({readback,view,nowUtc:'2026-11-10T09:10:00Z',lang:'da'});
 assert.deepEqual(r.rows.map(x=>x.day),[2,3,4]);
 assert.equal(r.rows[0].range,'73.381–75.130 USDT');
 assert.equal(r.rows[0].close,'frosset scenarieluk 74.255');
 assert.match(r.rows[0].label,/^I dag · /);
 assert.equal(r.weekRange,'71.289–76.968 USDT');
 assert.match(r.caption,/Oprindeligt frosset 2026-W46/);
 const sunday=btcNextDays({readback,view,nowUtc:'2026-11-15T20:00:00Z'});
 assert.deepEqual(sunday.rows.map(x=>x.day),[7]);
 assert.equal(btcNextDays({readback,view,nowUtc:'2026-11-16T01:00:00Z'}),null,'next week: no stale rows');
});

test('BTC days fail closed without a verified original readback or with a foreign week range',()=>{
 const {view}=feeds();
 assert.equal(btcNextDays({readback:{...readback,status:'UNAVAILABLE'},view,nowUtc:'2026-11-10T09:00:00Z'}),null);
 assert.equal(btcNextDays({readback:{...readback,quote:'USD'},view,nowUtc:'2026-11-10T09:00:00Z'}),null);
 const r=btcNextDays({readback,view:{weekly:{...view.weekly,forecast_week:'2026-W45'}},nowUtc:'2026-11-10T09:00:00Z'});
 assert.equal(r.weekRange,null);
});

test('extra horizon rows only copy already-verified readbacks',()=>{
 const matrix={rows:[{id:'H0_12H',value:'Måling ikke frisk',sourceLabel:'Observeret momentum, ikke prognose',tone:'missing'}]};
 const x=extraHorizonRows({matrix,reading:{direction:'Ingen sikker vurdering',posture:'Ikke fastlagt',hasDirection:false},lang:'da'});
 assert.deepEqual(x.h12,{direction:'Måling ikke frisk',position:'Måling, ikke prognose',tone:'missing'});
 assert.deepEqual(x.c38,{direction:'Ingen sikker vurdering',position:'Ikke fastlagt',tone:'missing'});
 const none=extraHorizonRows({matrix:null,reading:null});
 assert.equal(none.c38.direction,'Afventer gyldig kilde');
});

test('the owner-brief module never fetches, scores or computes probabilities',async()=>{
 const raw=await readFile(new URL('./kompas-owner-brief.mjs',import.meta.url),'utf8');
 const src=raw.replace(/\/\*[\s\S]*?\*\//g,'').replace(/\/\/.*$/gm,'');
 assert.doesNotMatch(src,/fetch\(|probabilit|Math\.random/);
});

test('the altcoin lane is labelled 4–8 weeks after the owner decision; no conflict note remains',async()=>{
 const root=await readFile(new URL('./unified-root.mjs',import.meta.url),'utf8');
 const reader=await readFile(new URL('./compass-reader.mjs',import.meta.url),'utf8');
 assert.match(root,/4–8 uger · altcoins/);
 assert.match(root,/data-cn-reader-horizon="CYCLE_ALTCOINS_3_8W" aria-pressed="false">4–8 uger</);
 assert.match(reader,/CYCLE_ALTCOINS_3_8W',da:'4–8 uger',en:'4–8 weeks'/);
 assert.doesNotMatch(root+reader,/3–8 uger|cn-overview-c38-note/);
});


test('all existing native producer actions remain explicitly nonbinding',()=>{
 const base=feeds();
 for(const [code,da,en] of [['PREPARE','Forbered','Prepare'],['BUY','Køb','Buy'],['HOLD','Behold','Hold']]){
  const compass={...base.compass,full_stack:{...base.compass.full_stack,
   native:{...base.compass.full_stack.native,now:code}}};
  for(const [lang,label] of [['da',da],['en',en]]){
   const r=importantStatusLine({compass,view:base.view,now,lang});
   assert.ok(r.text.includes(label));
   assert.match(r.text,lang==='da'?/^Officiel udgave .*Afvent\./:/^Official issue .*Wait\./);
   assert.match(r.text,lang==='da'?/Kun den officielle vurdering styrer handlingen\./:/Only the official outlook owns action\./);
   assert.equal(r.tone,'warning');
  }
 }
});

test('native readback requires producer verification, health and exact alignment semantics',()=>{
 const base=feeds();
 for(const mutate of [
  x=>{delete x.source_status},x=>{x.source_status.native='UNVERIFIED'},
  x=>{x.source_status.auto_market_state='UNVERIFIED'},
  x=>{x.source_status.native='SOURCE_ALIGNED'},
  x=>{x.native.official_source_aligned=true},
  x=>{delete x.native.official_source_aligned},
  x=>{x.native.data_health='UNVERIFIED'},
  x=>{x.native.now='UNKNOWN'},
  x=>{x.native.checked_at_utc='2026-11-10T09:11:00Z'}
 ]){
  const compass=structuredClone(base.compass);mutate(compass.full_stack);
  const r=importantStatusLine({compass,view:base.view,now});
  assert.equal(r.text,'Officiel udgave 09.24: Afvent. Kun den officielle vurdering styrer handlingen.');
  assert.equal(r.tone,'ok');
 }
 const aligned=structuredClone(base.compass);
 aligned.full_stack.source_status.native='SOURCE_ALIGNED';
 aligned.full_stack.native.official_source_aligned=true;
 const r=importantStatusLine({compass:aligned,view:base.view,now});
 assert.match(r.text,/Nyere kontrol/);
 assert.equal(r.tone,'ok');
});


test('affirmative native posture is suppressed unless producer health is PASS',()=>{
 const base=feeds();
 for(const code of ['PREPARE','BUY','HOLD'])for(const health of ['DEGRADED','UNAVAILABLE']){
  const compass=structuredClone(base.compass);
  Object.assign(compass.full_stack.native,{now:code,data_health:health});
  const r=importantStatusLine({compass,view:base.view,now});
  assert.equal(r.text,'Officiel udgave 09.24: Afvent. Kun den officielle vurdering styrer handlingen.');
  const en=importantStatusLine({compass,view:base.view,now,lang:'en'});
  assert.equal(en.text,'Official issue 09:24: Wait. Only the official outlook owns action.');
 }
 const wait=structuredClone(base.compass);wait.full_stack.native.data_health='UNAVAILABLE';
 assert.match(importantStatusLine({compass:wait,view:base.view,now,lang:'en'}).text,/Newer check .*: Wait, data unavailable, not aligned/);
 assert.match(importantStatusLine({compass:wait,view:base.view,now,lang:'da'}).text,/Nyere kontrol .*: Afvent, data utilgængelige, ikke afstemt/);
});

test('W49 known BTC weekly close breach hides current-looking scenario numbers',()=>{
 const day='2026-12-03',closed='2026-12-04T00:00:00Z',week='2026-W49';
 const read={...readback,forecast_week:week,public_issue_number:36};
 const view={weekly:{state:'OK',forecast_week:week,btc_range:{low:53375.34,high:61401.17}}};
 const first={day_utc:day,breach_at_utc:closed,close:52853.16,floor:53375.34};
 const compass={contract:'PUBLIC_COMPASS_PROJECTION_v1',issued_at_utc:'2026-12-05T08:20:22Z',
  weekly_context:{status:'ALIGNED',forecast_week:week,public_issue_number:36,machine_package_sha256:'a'.repeat(64)},
  cn_band_status:{contract:'CN_BAND_STATUS_v2',authority:'DESCRIPTIVE_ONLY_NO_SCORE_RISK_OR_ACTION',
   forecast_week:week,quote:'USDT',forecast_floor_status:'BREACHED',
   original_freeze:{public_issue_number:36,machine_package_sha256:'a'.repeat(64)},
   first_weekly_floor_breach:{BTC:first},days:[{state:'OBSERVED',day_utc:day,candle_close_utc:closed,
    assets:{BTC:{close:52853.16,weekly_floor:53375.34,close_below_weekly_floor:true}}}]}};
 const opts={readback:read,view,compass,nowUtc:'2026-12-05T09:00:00Z'};
 const breached=btcNextDays(opts);
 assert.equal(breached.state,'WEEKLY_FLOOR_BREACHED');
 assert.deepEqual(breached.rows,[]); assert.equal(breached.weekRange,null);
 assert.match(breached.caption,/2026-12-03 UTC/); assert.doesNotMatch(breached.caption,/forventet luk/);
 assert.match(btcNextDays({...opts,lang:'en'}).caption,/frozen weekly floor was breached/i);
 for(const mutate of [
  c=>{c.cn_band_status.quote='USD';},
  c=>{c.cn_band_status.first_weekly_floor_breach.BTC={...first,close:first.floor};},
  c=>{c.cn_band_status.original_freeze.public_issue_number=37;},
  c=>{c.cn_band_status.original_freeze.machine_package_sha256='b'.repeat(64);},
  c=>{delete c.weekly_context.machine_package_sha256;},
  c=>{c.cn_band_status.days[0].state='PENDING';},
  c=>{c.cn_band_status.days[0].assets.BTC.close+=.01;},
  c=>{c.issued_at_utc='2026-12-05T10:00:00Z';},
  c=>{c.cn_band_status.first_weekly_floor_breach={ETH:first};},
  c=>{c.cn_band_status.forecast_week='2026-W48';}
 ]){
  const c=structuredClone(compass); mutate(c);
  const x=btcNextDays({...opts,compass:c});
  assert.equal(x.state,'HISTORICAL_ONLY');
  assert.match(x.caption,/brudstatus ikke verificeret/i);
  assert.doesNotMatch(x.rows[0].close,/forventet luk/);
 }
});

test('owner brief renderer forwards its existing Compass payload to the guard',async()=>{
 const root=await readFile(new URL('./root-compass-pro.mjs',import.meta.url),'utf8');
 assert.match(root,/btcNextDays\(\{readback:originalWeekPrice,view,compass:feeds\?\.compass,/);
});

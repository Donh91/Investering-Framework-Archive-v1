import test from 'node:test';
import {mkdtemp,writeFile,rm,readFile} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {finalizeKompasPublic,verifyKompasPublicBinding} from './finalize-kompas-public.mjs';
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {buildKompasProPublic} from './kompas-pro-public-v1.mjs';
import {forwardOutlook} from '../vnext-live/forward-outlook.mjs';
import {fixture,bytes,nowMs} from './kompas-pro-public-fixture.mjs';
import {inspectOfficialPublicFeeds} from '../vnext-live/official-feed-parity.mjs';
import {verifiedLiveMomentum,verifiedPublishedLiveMomentum,verifiedKompasPublicationLineage} from './compass-overview.mjs';
const run=(f,now=nowMs)=>buildKompasProPublic(bytes(f.latest),bytes(f.compass),bytes(f.lineage),{nowMs:now});
test('qualified positive source and exact three final byte bindings',()=>{
 const f=fixture(),p=run(f);assert.equal(p.state,'OK');assert.equal(p.action,'HOLD_WAIT');
 assert.deepEqual(p.bull_bear,{bull:6,bear:4,bias:'LEAN_BULLISH'});
 assert.deepEqual(p.risk,{class:'ELEVATED',ordinal:3,quality:'LOW'});
 assert.equal(p.momentum.direction,'BULLISH');assert.equal(p.momentum.valid_until,'2026-11-24T10:30:00.000Z');
 assert.equal(p.valid_until,'2026-11-24T12:00:00.000Z');assert.equal(p.horizons.length,4);assert.equal(p.horizon_status.length,14);
 assert.equal(p.protection.sell_state,'NONE');assert.deepEqual(p.frozen_week.btc,{low:60000,high:70000});
 for(const [key,name] of [['latest_json','latest'],['compass_json','compass'],['publication_lineage_json','lineage']])assert.equal(p.source_shas[key],createHash('sha256').update(bytes(f[name])).digest('hex'));
});
test('one-byte append on final latest changes its digest',()=>{const f=fixture(),a=bytes(f.latest),b=bytes(f.compass),c=bytes(f.lineage);assert.notEqual(buildKompasProPublic(a,b,c,{nowMs}).source_shas.latest_json,buildKompasProPublic(Buffer.concat([a,Buffer.from(' ')]),b,c,{nowMs}).source_shas.latest_json)});
test('owner deadline inclusive expiry removes all live values',()=>{const p=run(fixture(),Date.parse('2026-11-24T12:00:00Z'));assert.equal(p.state,'STALE');assert.equal(p.action,null);assert.equal(p.risk,null);assert.equal(p.momentum.direction,null);assert.ok(p.horizons.every(h=>h.action===null&&h.direction===null&&h.bull_bear===null));assert.ok(p.horizon_status.every(h=>!['CURRENT_OBSERVATION','OFFICIAL_DIRECTION_ONLY'].includes(h.status)))});
test('momentum has independent expiry',()=>{const p=run(fixture(),Date.parse('2026-11-24T10:31:00Z'));assert.equal(p.state,'DEGRADED');assert.equal(p.momentum.direction,null);assert.equal(p.action,'HOLD_WAIT')});
test('lineage mismatch blocks live values despite fresh Compass',()=>{const f=fixture();f.lineage.public_issue_number++;const p=run(f);assert.equal(p.state,'INVALID');assert.equal(p.action,null);assert.equal(p.frozen_week,null);assert.ok(p.horizon_status.every(h=>!['CURRENT_OBSERVATION','OFFICIAL_DIRECTION_ONLY'].includes(h.status)))});
test('future issue and unknown direction never promote momentum',()=>{const f=fixture();f.compass.issued_at_utc='2026-11-24T10:01:00Z';f.latest.generated_at='2026-11-24T10:02:00Z';assert.equal(run(f).action,null);const g=fixture();g.compass.market_now.directional_state='UNKNOWN';assert.equal(run(g).momentum.direction,null)});
test('bad balance and risk authority are suppressed',()=>{const f=fixture();f.compass.bull_bear_scale.horizons['1_3d'].bull=9;f.compass.protection_tracker.authority.portfolio_execution=true;const p=run(f);assert.equal(p.state,'DEGRADED');assert.equal(p.risk,null);assert.equal(p.bull_bear,null)});
test('invalid evaluation clock rejected',()=>assert.throws(()=>run(fixture(),NaN)));

test('final binding rejects altered values despite original source digests',async()=>{
 const dir=await mkdtemp(join(tmpdir(),'cn-kompas-binding-'));
 try{
  const f=fixture();
  for(const [name,key] of [['latest.json','latest'],['compass.json','compass'],['publication-lineage.json','lineage']])await writeFile(join(dir,name),bytes(f[key]));
  const original=await finalizeKompasPublic(dir,{nowMs});
  assert.deepEqual(await verifyKompasPublicBinding(dir),original);
  const target=join(dir,'kompas-pro.v1.json');
  for(const mutate of [
   p=>{p.action='BUY'},p=>{p.momentum.direction='BEARISH'},p=>{p.risk.ordinal=5},
   p=>{p.horizons[0].direction='DOWN'},p=>{p.generated_at='2026-02-30T10:00:00.000Z'},
   p=>{p.unreviewed_field=true}
  ]){
   const forged=JSON.parse(JSON.stringify(original));mutate(forged);
   await writeFile(target,JSON.stringify(forged,null,2)+'\n');
   await assert.rejects(verifyKompasPublicBinding(dir),/KOMPAS_PRO_FINAL_(PROJECTION_MISMATCH|BUILD_CLOCK_INVALID)/);
  }
  await writeFile(target,JSON.stringify(original,null,2)+'\n');
  await writeFile(join(dir,'latest.json'),Buffer.concat([bytes(f.latest),Buffer.from(' ')]));
  await assert.rejects(verifyKompasPublicBinding(dir),/KOMPAS_PRO_FINAL_BYTE_BINDING_MISMATCH/);
 }finally{await rm(dir,{recursive:true,force:true})}
});

test('strategic context is evaluated at the supplied build clock, never later wall time',()=>{
 const f=fixture(),issued='2026-11-24T11:00:00Z';
 f.compass.full_stack={...f.compass.full_stack,contract:'PUBLIC_COMPASS_FULL_STACK_READBACK_v1',
  source_status:{strategic:'BOUND_WEEKLY_ANCHOR'},strategic:{status:'BOUND_WEEKLY_ANCHOR',
   authority:'CYCLE_NAVIGATOR_OWNED_NOT_NEW_SITE_FORECAST',issued_at_utc:issued,
   horizon_21_30d:{direction:'UP',btc_direction:'UP',eth_direction:'UP',confidence:'LOW'}}};
 const trace={contract:'CN_PREMIUM_SOURCE_TRACE_v1',status:'VERIFIED',long_horizons:[{id:'21_30d',owner:'CYCLE_NAVIGATOR_STRATEGIC_CONTEXT',direction:'UP'}]};
 const runAt=nowMs=>forwardOutlook(f.latest,f.compass,trace,{nowMs}).strategic.available;
 assert.equal(runAt(nowMs),false);
 assert.equal(runAt(Date.parse(issued)-1),false);
 assert.equal(runAt(Date.parse(issued)),true);
 assert.equal(runAt(NaN),false);
});

test('weekly mismatch preserves independently verified closed-candle momentum only',()=>{
 const f=fixture();f.compass.weekly_context.status='MISMATCH';
 const p=run(f);assert.equal(p.state,'DEGRADED');assert.equal(p.action,null);assert.equal(p.risk,null);
 assert.equal(p.momentum.direction,'BULLISH');assert.equal(p.momentum.valid_until,'2026-11-24T10:30:00.000Z');
 assert.ok(p.horizons.every(x=>x.action===null&&x.direction===null&&x.bull_bear===null));
 assert.equal(p.horizon_status.filter(x=>x.status==='CURRENT_OBSERVATION').length,2);
 assert.ok(p.horizon_status.every(x=>x.status!=='OFFICIAL_DIRECTION_ONLY'));
 assert.equal(run(f,Date.parse('2026-11-24T10:30:00Z')).momentum.direction,null);
 for(const mutate of [
  f=>{f.compass.compass_id=''},f=>{f.compass.market_now.new_price_observation=false},
  f=>{f.compass.full_stack.official_freshness.valid_until_utc='2026-11-24T10:00:00Z'},
  f=>{f.latest.generated_at='2026-11-24T10:01:00Z'},
  f=>{f.lineage.public_issue_number++}
 ]){
  const g=fixture();g.compass.weekly_context.status='MISMATCH';mutate(g);
  const q=run(g);assert.equal(q.momentum.direction,null);assert.equal(q.action,null);
  assert.ok(q.horizon_status.every(x=>x.status!=='CURRENT_OBSERVATION'));
 }
});

test('independent momentum requires exact publication identity and expires at owner boundary',()=>{
 const f=fixture();f.compass.weekly_context.status='MISMATCH';
 const view=inspectOfficialPublicFeeds(f.latest,f.compass,{nowUtc:new Date(nowMs).toISOString()});
 const args={compass:f.compass,view,publicationLineage:f.lineage,now:nowMs};
 assert.equal(verifiedLiveMomentum(args)?.direction,'BULLISH');
 assert.equal(verifiedPublishedLiveMomentum(args)?.direction,'BULLISH');
 assert.equal(verifiedPublishedLiveMomentum({...args,now:Date.parse('2026-11-24T10:30:00Z')}),null);
 for(const patch of [{forecast_week:'2026-W49'},{public_issue_number:36},{source_to_public_equality:'FAIL'},{prospective_forecast_points_created:1},{authority:'OTHER'},{semantics:'OTHER'},{contract:'OTHER'}]){
  const receipt={...f.lineage,...patch};
  assert.equal(verifiedKompasPublicationLineage(receipt,view),false);
  assert.equal(verifiedPublishedLiveMomentum({...args,publicationLineage:receipt}),null);
 }
 assert.equal(verifiedPublishedLiveMomentum({...args,publicationLineage:null}),null);
 assert.equal(verifiedPublishedLiveMomentum({...args,view:{...view,live_observation:{...view.live_observation,direction:'BEARISH'}}}),null);
 assert.equal(verifiedKompasPublicationLineage(f.lineage,{weekly:{}}),false);
});
test('root quick decision and expanded horizon matrix use shared publication gate',async()=>{
 const source=await readFile(new URL('./root-compass-pro.mjs',import.meta.url),'utf8');
 assert.ok(source.includes('const liveMomentum=verifiedPublishedLiveMomentum({compass:feeds?.compass,view,publicationLineage:feeds?.publicationLineage});'));
 assert.ok(source.includes('const matrixView=publicationQualifiedObservationView('));
 const shared=await readFile(new URL('./compass-overview.mjs',import.meta.url),'utf8');
 assert.match(shared,/function publicationQualifiedObservationView[\s\S]*?verifiedPublishedLiveMomentum\(/);
 assert.match(shared,/live_observation:null/);
 assert.ok(source.includes('compass:feeds?.compass,view:matrixView,lang,strategic,trace,originalWeekPrice,'));
});


test('independent observation rejects isolated owner, source identity and delivery mutations',()=>{
 const f=fixture();f.compass.weekly_context.status='MISMATCH';
 const view=inspectOfficialPublicFeeds(f.latest,f.compass,{nowUtc:new Date(nowMs).toISOString()});
 const args={compass:f.compass,view,publicationLineage:f.lineage,now:nowMs};
 assert.equal(verifiedPublishedLiveMomentum(args)?.direction,'BULLISH');
 const checks=[
  {...args,view:{...view,delivery_health:'STALE'}},
  {...args,view:{...view,compass:{...view.compass,compass_id:'SWAPPED'}}},
  {...args,compass:{...f.compass,compass_id:'SWAPPED'}},
  {...args,view:{...view,live_observation:{...view.live_observation,issued_at_utc:'2026-11-24T09:29:00Z'}}}
 ];
 for(const changed of checks)assert.equal(verifiedPublishedLiveMomentum(changed),null);
 const owner=f.compass.full_stack.official_freshness;
 const withOwner=patch=>({...args,compass:{...f.compass,full_stack:{...f.compass.full_stack,official_freshness:{...owner,...patch}}}});
 assert.equal(verifiedPublishedLiveMomentum(withOwner({source_asof_utc:'2026-11-24T10:01:00Z'})),null);
 assert.equal(verifiedPublishedLiveMomentum(withOwner({source_asof_utc:'2026-11-24T10:02:00Z',valid_until_utc:'2026-11-24T10:01:00Z'})),null);
 const short=withOwner({valid_until_utc:'2026-11-24T10:15:00Z'});
 assert.equal(verifiedPublishedLiveMomentum(short)?.validUntil,Date.parse('2026-11-24T10:15:00Z'));
 assert.equal(verifiedPublishedLiveMomentum({...short,now:Date.parse('2026-11-24T10:15:00Z')}),null);
});

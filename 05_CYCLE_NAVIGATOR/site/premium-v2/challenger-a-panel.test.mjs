import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {validateChallengerPublic,mountChallengerA,CHALLENGER_A_PUBLIC_CONTRACT} from './challenger-a-panel.mjs';
const iso='2026-11-16T10:35:00Z';
const day=k=>({day:k,scored_from_utc:'2026-11-'+String(15+k).padStart(2,'0')+(k===1?'T11:00:00Z':'T00:00:00Z'),
 end_utc:'2026-11-'+String(16+k).padStart(2,'0')+'T00:00:00Z',
 band:{range:{'0.8':[65000,80000]},close:{'0.8':[68000,78000]}}});
const mk=()=>({
 contract:CHALLENGER_A_PUBLIC_CONTRACT,publication_status:'ISSUED_FROZEN',visibility:'SHADOW_ONLY',score_week:'2026-W47',
 authority:{official_forecast:false,portfolio_execution:false,trading:false,promotion:false},
 source:{blob_sha:'a'.repeat(40),first_in_main_commit:'b'.repeat(40),
  first_in_main_utc:'2026-11-16T10:40:00Z',sha256:'c'.repeat(64)},
 issuance:{contract:'TASK2_CHALLENGER_A_SQRT_T_VOL_BAND_v1',formula_version:'A1',
  issuance_sha256:'d'.repeat(64),week:'2026-W47',issue_clock_utc:iso,
  authority:{research_only:true,official_forecast:false,trading:false,promotion:false},
  assets:{BTC:{P0:70000,days:Array.from({length:7},(_,i)=>day(i+1))},
   ETH:{P0:2000,days:Array.from({length:7},(_,i)=>day(i+1))}}}
});
const now=Date.parse('2026-11-20T12:00:00Z');
test('complete source-pinned W47 shadow issuance renders as eligible',()=>{
 const v=validateChallengerPublic(mk(),now);
 assert.equal(v.ok,true);assert.equal(v.days.BTC.length,7);
 assert.equal(v.week,'2026-W47');assert.equal(v.source_commit,'b'.repeat(40));
});
test('reject missing issuer, missing source, future clocks and retroactive publication',()=>{
 for(const mutate of [
  p=>{p.contract='CN_OFFICIAL_FORECAST'},
  p=>{p.issuance.authority.official_forecast=true},
  p=>{p.issuance.week='2026-W46'},
  p=>{delete p.source.first_in_main_commit},
  p=>{p.source.first_in_main_utc='2026-11-21T10:40:00Z'},
  p=>{p.source.first_in_main_utc='2026-11-16T12:00:00Z'},
  p=>{p.issuance.issue_clock_utc='2026-11-21T12:00:00Z'},
  p=>{p.issuance.assets.ETH.days.pop()},
  p=>{p.issuance.assets.BTC.days[0].band.range['0.8']=[82000,67000]},
  p=>{p.issuance.assets.BTC.days[1].scored_from_utc='2026-11-01T11:00:00Z';p.issuance.assets.BTC.days[1].end_utc='2026-11-02T00:00:00Z'},
  p=>{p.issuance.assets.ETH.days[5].scored_from_utc='2026-11-18T00:00:00Z'},
  p=>{p.issuance.assets.ETH.days[0].scored_from_utc='2026-11-16T10:30:00Z'},
  p=>{p.issuance.issue_clock_utc='2026-11-15T23:00:00Z'}
 ]){const p=mk();mutate(p);assert.equal(validateChallengerPublic(p,now).ok,false)}
 assert.equal(validateChallengerPublic(null,now).ok,false);
});
test('source-only integration into Prognose tab and no official graph mutation',async()=>{
 const tabs=await readFile(new URL('./premium-tabs.mjs',import.meta.url),'utf8');
 const css=await readFile(new URL('./premium-tabs.css',import.meta.url),'utf8');
 assert.match(tabs,/mountChallengerA\(graphPanel/);
 assert.match(tabs,/selected\.key === 'graph'.*challengerPanel\?\.refresh\(\)/);
 assert.match(css,/\.cn-challenger-a/);
 assert.doesNotMatch(tabs,/Math\.sin|forecast_low|forecast_high/);
});

test('build publishes an explicit unavailable research data receipt instead of a 404',async()=>{
 const build=await readFile(new URL('../build-public.mjs',import.meta.url),'utf8');
 assert.match(build,/public-challenger-score\.py/);
 assert.match(build,/resolve\(dataDir,"challenger-a"\)/);
});

test('raw paired closes validate only with mature, immutable, same-week lineage',()=>{
 const p=mk();
 p.comparison={week:'2026-W47',n:10,first_in_main_commit:'e'.repeat(40),
   first_in_main_utc:'2026-11-23T01:00:00Z',blob_sha:'f'.repeat(40),
   issuance_sha256:p.issuance.issuance_sha256,b1_status:'NO_SAME_ROW_IMMUTABLE_SCORE',
   scores:{CN:0.08,A:0.07,EQW_PRIOR:0.081}};
 assert.equal(validateChallengerPublic(p,now).comparison,null);
 const after=Date.parse('2026-11-23T02:00:00Z');
 assert.equal(validateChallengerPublic(p,after).comparison.n,10);
 for(const change of [
   c=>{c.week='2026-W46'}, c=>{c.first_in_main_utc='2026-11-22T23:00:00Z'},
   c=>{c.issuance_sha256='0'.repeat(64)}, c=>{delete c.scores.EQW_PRIOR},
   c=>{c.n=15}, c=>{delete c.blob_sha},
 ]){
   const broken=structuredClone(p);change(broken.comparison);
   assert.equal(validateChallengerPublic(broken,after).comparison,null);
 }
});


test('reject contradictory authority and detached score week on otherwise mature comparison',()=>{
 const p=mk();
 p.comparison={week:'2026-W47',n:14,first_in_main_commit:'e'.repeat(40),
   first_in_main_utc:'2026-11-23T01:00:00Z',blob_sha:'f'.repeat(40),
   issuance_sha256:p.issuance.issuance_sha256,b1_status:'NO_SAME_ROW_IMMUTABLE_SCORE',
   scores:{CN:0.311269,A:0.171928,EQW_PRIOR:0.371175}};
 const after=Date.parse('2026-11-23T02:00:00Z');
 assert.equal(validateChallengerPublic(p,after).comparison.n,14);
 for(const change of [
   x=>{x.authority.trading=true}, x=>{delete x.authority},
   x=>{x.authority.promotion='false'}, x=>{x.score_week='2026-W46'},
   x=>{delete x.score_week},
   x=>{x.issuance.assets.ETH.days[3].scored_from_utc='2026-11-19T12:00:00Z'},
   x=>{for(const a of ['BTC','ETH'])x.issuance.assets[a].days[3].scored_from_utc='2026-11-19T12:00:00Z'},
   x=>{for(const a of ['BTC','ETH'])x.issuance.assets[a].days[0].scored_from_utc='2026-11-16T12:00:00Z'}
 ]){
   const broken=structuredClone(p);change(broken);
   assert.equal(validateChallengerPublic(broken,after).ok,false);
 }
});

test('the actual side panel keeps both seven-day tables and withholds W47 comparison in DA and EN',async t=>{
 const p=mk();
 p.comparison={week:p.score_week,n:14,first_in_main_commit:'e'.repeat(40),
  first_in_main_utc:'2026-11-23T01:00:00Z',blob_sha:'f'.repeat(40),
  issuance_sha256:p.issuance.issuance_sha256,b1_status:'NO_SAME_ROW_IMMUTABLE_SCORE',
  scores:{CN:0.31,A:0.17,EQW_PRIOR:0.37}};
 const old=globalThis.document;
 t.after(()=>{if(old===undefined)delete globalThis.document;else globalThis.document=old});
 const element=tag=>({tag,children:[],setAttribute(){},querySelector(){return null},
  append(...items){this.children.push(...items)},insertBefore(node){this.append(node)},replaceChildren(){this.children=[]}});
 globalThis.document={createElement:element};
 t.mock.method(Date,'now',()=>Date.parse('2026-11-23T02:00:00Z'));
 assert.equal(validateChallengerPublic(p).comparison.n,14);
 let lang='da';
 const panel=mountChallengerA(element('section'),()=>lang,async()=>({ok:true,json:async()=>p}));
 await panel.refresh();
 const all=e=>[e,...e.children.flatMap(all)];
 for(lang of ['da','en']){
  panel.paint();
  const nodes=all(panel.element),text=nodes.map(e=>e.textContent).join(' ');
  assert.deepEqual(nodes.filter(e=>e.tag==='tbody').map(e=>e.children.length),[7,7]);
  assert.ok(text.includes(lang==='da'?'Systemfejl – fallback, ikke scoret':'System fault – fallback, not scored'));
  assert.doesNotMatch(text,/N=14|EQW_PRIOR|0[,.]31|0[,.]17|0[,.]37/);
 }
});

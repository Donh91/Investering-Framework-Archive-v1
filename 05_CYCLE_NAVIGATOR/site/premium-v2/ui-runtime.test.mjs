/** Test-only DOM/clock/fetch harness. Exercises actual UI modules and real adapters. */
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import vm from 'node:vm';
import {SYSTEM_CUTOVER_UTC,SYSTEM_CUTOVER_MS,cohortLabel,currentNewScoreCount} from './system-cutover.mjs';
import {readOfficialCompassPath} from './compass/official-compass-path.mjs';
import {readOfficialGraphB,replayObservedUntil} from './graph-b/official-source-adapter.mjs';
import {sourceOnlyPriceRangeProof} from './proof/price-range-proof.mjs';
import {completedForecastReceipt,renderCompletedForecast} from './proof/completed-forecast.mjs';
import {renderHistoryStrip} from './proof/history-strip.mjs';
import {settledHold,unscoredLabel,weekStart} from './proof/score-disposition.mjs';

function snapshot({last=168}={}){
 const start=Date.parse('2026-10-19T00:00:00Z'),hour=3600000;
 const iso=n=>new Date(start+n*hour).toISOString().replace('.000Z','Z');
 const windows={},rows=[];
 for(const [id,a,b] of [['day_1_2',0,48],['day_3_4',48,96],['day_5_7',96,168]]){
  const observed=Math.max(0,Math.min(last,b)-a);
  windows[id]={window_start_utc:iso(a),window_end_utc:iso(b),scoring_start_utc:iso(a),
   phase:last>=b?'COMPLETE':last<=a?'NOT_STARTED':'LIVE',observed_hours:observed,
   expected_hours_final:b-a,rows_total:2,rows_scored:observed?2:0,
   coverage_complete_to_date:true,score_to_date:observed?75:null};
  for(const asset of ['BTC','ETH'])rows.push({asset,window:id,
   forecast_low:asset==='BTC'?80000:2000,forecast_high:asset==='BTC'?90000:3000});
 }
 const hourly={contract:'CN_PUBLIC_HOURLY_PRICE_PATH_v1',source:'HOURLY_SPOT_PASS_ONLY',
  semantics:'OBSERVED_HOURLY_CLOSE_NOT_A_PROSPECTIVE_FORECAST',forecast_week:'2026-W43',
  public_issue_number:30,observed_through_utc:iso(last)};
 for(const asset of ['BTC','ETH'])hourly[asset]=[167,168].filter(n=>n<=last).map(n=>({
  observed_at_utc:iso(n),close:(asset==='BTC'?80000:2000)+n}));
 return {schema:'CN_PUBLIC_SNAPSHOT_V2',package:{market_cycle_context:{current_phase:'BROAD_ALTSEASON'}},
  public_series:{current_public_projection:{public_issue_number:30,forecast_week:'2026-W43'}},
  public_live_precision:{contract:'CN_PUBLIC_LIVE_PRICE_PRECISION_v1',public_issue_number:30,
   forecast_week:'2026-W43',score_family:'PRICE_RANGE_PRECISION',formula:'70pct_containment_plus_30pct_jaccard',
   frozen_at_utc:'2026-10-18T23:00:00Z',scoring_valid_from_utc:iso(0),
   live_as_of_utc:iso(last),freshness_sla_minutes:90,window_scores:windows,rows,
   daily_observations:{contract:'CN_PUBLIC_DAILY_OBSERVATIONS_v1',observed_through_utc:iso(last)},
   hourly_price_path:hourly,daily_price_path:{contract:'CN_FROZEN_DAILY_PRICE_PATH_v1',
    forecast_week:'2026-W43',BTC:{status:'UNAVAILABLE',points:[]},ETH:{status:'UNAVAILABLE',points:[]}}}};
}
function compass(){
 return {contract:'PUBLIC_COMPASS_PROJECTION_v1',data_status:'OK',action_now:'HOLD',
  issued_at_utc:'2026-10-26T00:00:00Z',full_stack:{official_freshness:{
   contract:'OFFICIAL_COMPASS_SOURCE_FRESHNESS_READBACK_v1',status:'VERIFIED_OWNER_POLICY',
   source_asof_utc:'2026-10-26T00:00:00Z',valid_until_utc:'2026-10-26T02:00:00Z'}},
  weekly_context:{contract:'CN_COMPASS_WEEKLY_ALIGNMENT_v1',status:'ALIGNED',
   forecast_week:'2026-W43',public_issue_number:30},
  horizons:Object.fromEntries(['NEXT_12H','NEXT_1_3D','NEXT_5_7D','NEXT_2_3W','CYCLE_ALTCOINS_3_8W'].map(k=>[k,{expected_direction:'UP',action_posture:'WAIT',expected_path:'Source-issued scenario only'}])),
  capitalization_ladder:['BTC','ETH','LARGE_CAPS','MID_CAPS','SMALL_CAPS','MICROCAPS','MEMES'].map(segment=>({segment,status:'SOURCE'})),
  bull_bear_scale:{contract:'OFFICIAL_COMPASS_BULL_BEAR_DISPLAY_v1',semantics:'EVIDENCE_BALANCE_NOT_PROBABILITY',
   authority:{probability_model:false},horizons:Object.fromEntries(['1_3d','5_7d','2_3w'].map(k=>[k,{bull:8,bear:2}]))}};
}
class Element{
 constructor(tag=''){this.tagName=tag.toUpperCase();this.textContent='';this.dataset={};this.style={};this.children=[];this.attrs={};this.listeners={};this.open=false;this.didFocus=false;}
 get firstElementChild(){return this.children[0]||null}
 focus(){this.didFocus=true}
 append(...nodes){this.children.push(...nodes)}
 replaceChildren(...nodes){this.children=nodes;this.textContent=''}
 setAttribute(k,v){this.attrs[k]=String(v)}
 getAttribute(k){return this.attrs[k]}
 querySelector(){return null}
 addEventListener(k,fn){this.listeners[k]=fn}
 click(){return this.listeners.click?.({currentTarget:this})}
}
async function harness(path,{latest=snapshot(),fetcher=null,sourceTransform=null,resizeObserver=undefined}={}){
 let now=Date.parse('2026-10-26T00:30:00Z'),serial=0;
 const timers=new Map(),elements=new Map(),events={},windowEvents={};
 const get=id=>{if(!elements.has(id))elements.set(id,new Element());return elements.get(id)};
 const buttons={};
 for(const [key,values] of Object.entries({asset:['BTC','ETH'],lang:['da','en'],proofStep:['freeze','observed','assess']})){
  buttons[key]=values.map(value=>{const e=new Element();e.dataset[key]=value;return e});
 }
 const doc={documentElement:{lang:'da'},hidden:false,getElementById:get,
  createElement:tag=>new Element(tag),createElementNS:(namespace,tag)=>new Element(tag),createTextNode:text=>({textContent:text}),
  querySelector:()=>null,querySelectorAll:q=>q==='[data-asset]'?buttons.asset:q==='[data-lang]'?buttons.lang:q==='[data-proof-step]'?buttons.proofStep:[],
  addEventListener:(k,fn)=>(events[k]??=[]).push(fn),dispatchEvent:e=>(events[e.type]||[]).forEach(fn=>fn(e))};
 const timer=(fn,ms)=>{const id=++serial;timers.set(id,{fn,at:now+ms});return id};
 let fetchImpl=fetcher||((url)=>Promise.resolve({ok:true,json:async()=>String(url).endsWith('compass.json')?compass():String(url).endsWith('publication-lineage.json')?null:latest}));
 class Clock extends Date {constructor(...args){super(...(args.length?args:[now]))} static now(){return now}}
 const context={document:doc,window:{addEventListener:(k,fn)=>(windowEvents[k]??=[]).push(fn),matchMedia:()=>({matches:false})},
  ResizeObserver:resizeObserver,fetch:(...args)=>fetchImpl(...args),URL,Date:Clock,Intl,AbortSignal,Event,CustomEvent:class{constructor(type){this.type=type}},
  setTimeout:timer,clearTimeout:id=>timers.delete(id),
  setInterval:(fn,ms)=>{const id=timer(fn,ms);timers.get(id).every=ms;return id},clearInterval:id=>timers.delete(id),
  readOfficialCompassPath,readOfficialGraphB,replayObservedUntil,sourceOnlyPriceRangeProof,completedForecastReceipt,renderCompletedForecast,renderHistoryStrip,
  SYSTEM_CUTOVER_UTC,SYSTEM_CUTOVER_MS,cohortLabel,currentNewScoreCount,settledHold,unscoredLabel,weekStart,
  sourceReadbackProofRows:()=>[],console,navigator:{}};
 let source=(await readFile(new URL(path,import.meta.url),'utf8'))
  .replace(/^import .*;\n/gm,'').replaceAll('import.meta.url',JSON.stringify('https://test.invalid/next/assets/app.js'));
 if(sourceTransform)source=sourceTransform(source);
 vm.runInNewContext(source,context,{filename:path});
 const settle=async()=>{for(let i=0;i<6;i++)await new Promise(resolve=>setImmediate(resolve))};
 await settle();
 return {get,doc,buttons,settle,timers,setFetch:fn=>{fetchImpl=fn},
  fire:(type,persisted=true)=>(windowEvents[type]||[]).forEach(fn=>fn({type,persisted})),
  async advance(iso){
   now=Date.parse(iso);
   for(const [id,t] of [...timers])if(timers.has(id)&&t.at<=now){
    if(t.every)t.at=now+t.every;else timers.delete(id);
    t.fn();
   }
   await settle();
  },
  language(value){doc.documentElement.lang=value;doc.dispatchEvent({type:'cn:languagechange'})}};
}
test('P2-A loaded Bull/Bear clears on offline refresh and stays unavailable across DA/EN',async()=>{
 const h=await harness('./compass/compass-path-ui.mjs');
 assert.equal(h.get('official-pilot-bias').textContent,'8 / 2');
 assert.match(h.get('official-pilot-bias-note').textContent,/2026.*UTC/);
 h.setFetch(async()=>{throw Error('TEST_OFFLINE')});
 h.doc.dispatchEvent({type:'visibilitychange'});await h.settle();
 for(const language of ['en','da','en']){
  h.language(language);
  assert.equal(h.get('official-pilot-bias').textContent,'—');
  assert.equal(h.get('official-pilot-action').textContent,'—');
  assert.doesNotMatch(h.get('official-pilot-bias-note').textContent,/8 \/ 2|2026/);
 }
 await h.advance('2026-10-26T03:00:00Z');h.language('en');
 assert.equal(h.get('official-pilot-status').textContent,'SOURCE UNAVAILABLE');
});
test('P2-A open-tab expiry clears numerical Bull/Bear and its current validity',async()=>{
 const h=await harness('./compass/compass-path-ui.mjs');
 await h.advance('2026-10-26T02:00:01Z');
 assert.equal(h.get('official-pilot-bias').textContent,'—');
 h.language('en');assert.equal(h.get('official-pilot-bias').textContent,'—');
 assert.match(h.get('official-pilot-status').textContent,/EXPIRED/);
});
test('P2-B weekly replay includes 168, scrubs 167 exactly, missing last close caps at 167',async()=>{
 for(const last of [168,167]){
  const h=await harness('./graph-b/source-graph-b.mjs',{latest:snapshot({last})});
  assert.equal(h.get('hour-slider').max,String(last));
  assert.match(h.get('observed-value').textContent,new RegExp('80[.,]'+last));
  const slider=h.get('hour-slider');slider.value='167';slider.listeners.input({currentTarget:slider});
  assert.match(h.get('observed-value').textContent,/80[.,]167/);
  slider.value='168';slider.listeners.input({currentTarget:slider});
  assert.equal(slider.value,String(last));
  assert.match(h.get('observed-value').textContent,new RegExp('80[.,]'+last));
 }
});
test('observed Graph B price prints the source-declared USDT unit, never a synthetic USD currency symbol',async()=>{
 const value=snapshot();
 value.public_live_precision.price_quote_labels={
  contract:'CN_PUBLIC_PRICE_QUOTE_LABELS_v1',
  actual_native_spot:{BTC:'USDT',ETH:'USDT'},
  forecast_model_declared:{BTC:'UNAVAILABLE',ETH:'UNAVAILABLE'},
  conversion_applied:false,proof_authority:false,comparison_precision_eligible:false
 };
 const h=await harness('./graph-b/source-graph-b.mjs',{latest:value});
 const text=h.get('observed-value').textContent;
 assert.match(text,/USDT$/);
 assert.doesNotMatch(text,/\$|USD$/);
 assert.equal(h.get('pair').textContent,'BTC / USDT');
 assert.match(h.get('feed-status').textContent,/dokumenterede timeluk:.*USDT/);
 assert.equal(h.get('forecast').attrs.d,'');
});

test('public Graph B source status describes high-level evidence without internal issue IDs or ISO source clocks',async()=>{
 const h=await harness('./graph-b/source-graph-b.mjs');
 const text=h.get('feed-status').textContent;
 assert.match(text,/Offentlig Cycle Navigator og verificerede spotobservationer/);
 assert.match(text,/Seneste dokumenterede timeluk/);
 assert.doesNotMatch(text,/Source: public CN|Kilde: offentlig CN|\b#[0-9]{1,5}\b|T\d\d:\d\d:\d\dZ/);
 h.buttons.lang[1].click();
 assert.match(h.get('feed-status').textContent,/Public Cycle Navigator and verified spot observations/);
 assert.doesNotMatch(h.get('feed-status').textContent,/Source: public CN/);
});
test('P2-D unresolved and out-of-order asset fetches cannot borrow BTC under ETH label',async()=>{
 const h=await harness('./graph-b/source-graph-b.mjs');
 const pending=[];
 h.setFetch(url=>new Promise(resolve=>pending.push({url,resolve})));
 h.buttons.asset[1].click(); // ETH loading
 h.buttons.lang[1].click();
 assert.equal(h.get('pair').textContent,'ETH / UNAVAILABLE');
 assert.equal(h.get('observed-value').textContent,'—');
 h.get('hour-slider').listeners.input({currentTarget:{value:'168'}});
 assert.equal(h.get('observed-value').textContent,'—');
 h.buttons.asset[0].click(); // BTC wins the race
 for(const p of pending.slice(2))p.resolve({ok:true,json:async()=>String(p.url).endsWith('latest.json')?snapshot():null});
 await h.settle();assert.match(h.get('observed-value').textContent,/80,168/);
 for(const p of pending.slice(0,2))p.resolve({ok:true,json:async()=>String(p.url).endsWith('latest.json')?snapshot():null});
 await h.settle();assert.equal(h.get('pair').textContent,'BTC / UNAVAILABLE');
 assert.match(h.get('observed-value').textContent,/80,168/);
});
test('P2-C Proof renders timestamp and SLA separately from provisional score; open tab expires',async()=>{
 const h=await harness('./proof/proof-explorer.mjs');
 assert.match(h.get('proof-freshness').textContent,/CURRENT.*2026-10-26T00:00:00Z.*90 min/);
 assert.match(h.get('proof-status').textContent,/FORELØBIG/);
 assert.ok([...h.timers.values()].some(t=>t.at===Date.parse('2026-10-26T01:30:00.001Z')));
 await h.advance('2026-10-26T01:30:00.001Z');
 assert.equal(h.get('proof-freshness').dataset.freshness,'stale');
 assert.match(h.get('proof-freshness').textContent,/^STALE/);
 h.language('en');assert.match(h.get('proof-status').textContent,/PROVISIONAL/);
 assert.match(h.get('proof-freshness').textContent,/STALE.*Freshness limit/);
 h.buttons.proofStep[2].click();assert.match(h.get('proof-focus').textContent,/75/);
 assert.equal(h.get('proof-freshness').dataset.freshness,'stale');
});
test('Proof shows the last completed week from the completed receipt, never a stale pointer',async()=>{
 const latest=snapshot();
 // Stale pointers that must never be shown as the completed week.
 latest.public_series.latest_published={public_issue_number:20,forecast_week:'2026-W33'};
 latest.range_score={forecast_week:'2026-W31',issue_scored:18,price_range_score:99.9};
 const finalWeek={public_issue_number:29,forecast_week:'2026-W42',price_range_score:61.25,status:'FINAL_DUAL_TRACK'};
 latest.public_series.latest_completed_score={...finalWeek,market_structure_status:'ANALYSIS_ONLY_NOT_SCORED'};
 latest.latest_completed_forecast={contract:'CN_PUBLIC_COMPLETED_FORECAST_RECEIPT_v1',...finalWeek,held_up:[],missed:[]};
 latest.public_scorecard={contract:'CN_PUBLIC_WEEKLY_SCORECARD_v1',public_issue_number:29,forecast_week:'2026-W42',
  status:'FINAL_DUAL_TRACK',price_range_precision:{score:61.25,btc_score:60,eth_score:62.5,actuals_hourly_coverage:168}};
 const h=await harness('./proof/proof-explorer.mjs',{latest});
 const host=h.get('proof-completed');
 assert.equal(host.dataset.state,'FINAL');
 const text=()=>host.children.flatMap(c=>c.children.map(n=>n.textContent)).join(' | ');
 assert.match(text(),/SENEST AFSLUTTEDE UGE · CN #29 · 2026-W42 · ENDELIG/);
 assert.match(text(),/61,25 %/);
 assert.match(text(),/Låst efter 168 observerede timer/);
 assert.doesNotMatch(text(),/W33|W31|99,9/);
 h.language('en');
 assert.match(text(),/LAST COMPLETED WEEK · CN #29 · 2026-W42 · FINAL/);
 assert.match(text(),/Not independently proof-sealed/);
 // A disagreeing scorecard hides the score instead of choosing one.
 const bad=structuredClone(latest);bad.public_scorecard.price_range_precision.score=70;
 const h2=await harness('./proof/proof-explorer.mjs',{latest:bad});
 assert.equal(h2.get('proof-completed').dataset.state,'UNAVAILABLE');
 assert.doesNotMatch(h2.get('proof-completed').children.flatMap(c=>c.children.map(n=>n.textContent)).join(' '),/61|70/);
});
test('Proof shows the completed-weeks strip from the public scoreboard and hides it when the scoreboard is missing',async()=>{
 const latest=snapshot();
 const finalWeek={public_issue_number:29,forecast_week:'2026-W42',price_range_score:61.25,status:'FINAL_DUAL_TRACK'};
 latest.public_series.latest_completed_score={...finalWeek,market_structure_status:'ANALYSIS_ONLY_NOT_SCORED'};
 const row=(cn,week,score)=>({allow_derived_overall:false,cn,era:'PRICE_PRECISION_PLUS_STRUCTURE_ANALYSIS',evaluated_in:cn+1,
  overall:null,provenance:'PUBLIC_CN'+cn+'_'+week+'_DUAL_TRACK_SCORECARD',range_display:'Combined '+score+' · BTC 60 · ETH 62.5',
  structure_display:null,structure_method:'ANALYSIS_ONLY_NOT_SCORED'});
 const scoreboard={authority:false,contract:'CN_PUBLIC_HISTORY_SCOREBOARD_V2',
  policy:{cross_era_aggregate:false,open_issue_excluded:true,retroactive_rescoring:false},
  records:[row(27,'2026-W40',82.05),row(28,'2026-W41',49.56),row(29,'2026-W42',61.25)]};
 const urls=[];
 const fetcher=board=>async url=>{urls.push(String(url));
  if(String(url).endsWith('history-scoreboard.json')){if(board===null)throw Error('TEST_404');return {ok:true,json:async()=>board}}
  return {ok:true,json:async()=>latest}};
 const h=await harness('./proof/proof-explorer.mjs',{latest,fetcher:fetcher(scoreboard)});
 // Same-origin file next to /data/, not a bundled copy under /next/assets/.
 assert.ok(urls.includes('https://test.invalid/history-scoreboard.json'),urls.join(','));
 const host=h.get('proof-history');
 assert.equal(host.dataset.state,'OK');assert.equal(host.hidden,false);
 const [title,list,note]=host.children;
 assert.equal(title.textContent,'SENESTE 3 AFSLUTTEDE UGER · PRICE RANGE-PRÆCISION');
 const cells=list.children.map(li=>li.children.map(part=>part.children.length?part.children.map(n=>n.textContent).join(' '):part.textContent));
 assert.deepEqual(cells,[['W40 CN #27','82,05 %',''],['W41 CN #28','49,56 %',''],['W42 CN #29','61,25 %','']]);
 assert.deepEqual(list.children.map(li=>li.children[2].children[0].style.width),['82.05%','49.56%','61.25%']);
 assert.equal(list.children[2].dataset.latest,'true');
 assert.match(list.attrs['aria-label'],/2026-W40 til 2026-W42/);
 assert.match(note.textContent,/igangværende uge er ikke med/);
 assert.doesNotMatch(JSON.stringify(cells),/W43|#30/,'the current unscored week never appears');
 h.language('en');
 assert.equal(h.get('proof-history').children[0].textContent,'LAST 3 COMPLETED WEEKS · PRICE RANGE PRECISION');
 assert.equal(h.get('proof-history').children[1].children[0].children[1].textContent,'82.05 %');
 // Missing or malformed scoreboard: hidden, empty, and the rest of the tab still renders.
 for(const board of [null,{},{...scoreboard,records:'nope'},{...scoreboard,records:[row(29,'2026-W42',99)]}]){
  const h2=await harness('./proof/proof-explorer.mjs',{latest,fetcher:fetcher(board)});
  assert.equal(h2.get('proof-history').hidden,true);
  assert.equal(h2.get('proof-history').children.length,0);
  assert.equal(h2.get('proof-history').dataset.state,'UNAVAILABLE');
  assert.match(h2.get('proof-status').textContent,/FORELØBIG/);
 }
});
test('an open Proof tab follows settlement without reloading or accepting a stale scoreboard',async()=>{
 const receipt=(cn,week,score)=>({public_issue_number:cn,forecast_week:week,price_range_score:score,status:'FINAL_DUAL_TRACK'});
 const first=receipt(26,'2026-W39',49.56),next=receipt(27,'2026-W40',0);
 const third=receipt(28,'2026-W41',56),fourth=receipt(29,'2026-W42',17);
 const row=({public_issue_number:cn,forecast_week:week,price_range_score:score})=>({
  allow_derived_overall:false,cn,era:'PRICE_PRECISION_PLUS_STRUCTURE_ANALYSIS',overall:null,
  provenance:'PUBLIC_CN'+cn+'_'+week+'_DUAL_TRACK_SCORECARD',range_display:'Combined '+score+' · BTC 60 · ETH 62.5',
  structure_method:'ANALYSIS_ONLY_NOT_SCORED'});
 const before={authority:false,contract:'CN_PUBLIC_HISTORY_SCOREBOARD_V2',
  policy:{cross_era_aggregate:false,open_issue_excluded:true,retroactive_rescoring:false},
  records:[row(receipt(25,'2026-W38',82.05)),row(first)]};
 const after={...before,records:[...before.records,row(next)]};
 let done=first,board=before,reads=0,external=0;
 const fetcher=async url=>{
  if(String(url).endsWith('history-scoreboard.json')){
   reads++;if(board===null)throw Error('OFFLINE');
   const current=board;return {ok:true,json:async()=>current};
  }
  if(!String(url).endsWith('latest.json'))external++;
  const latest=snapshot();latest.public_series.latest_completed_score=done;
  latest.latest_completed_forecast={contract:'CN_PUBLIC_COMPLETED_FORECAST_RECEIPT_v1',...done};
  return {ok:true,json:async()=>latest};
 };
 const h=await harness('./proof/proof-explorer.mjs',{fetcher}),host=h.get('proof-history');
 const refresh=async()=>{h.doc.dispatchEvent({type:'visibilitychange'});await h.settle()};
 assert.equal(host.dataset.state,'OK');assert.equal(reads,1);
 await refresh();assert.equal(reads,1);
 done=next;
 await h.advance('2026-10-26T00:35:01Z');
 assert.equal(host.hidden,true);assert.equal(host.children.length,0);
 assert.equal(reads,2,'a newer final receipt requires its own scoreboard');
 board=null;await refresh();assert.equal(host.hidden,true);
 board={...after,records:[...before.records,row({...next,price_range_score:10})]};
 await refresh();assert.equal(host.hidden,true);
 board=after;await refresh();
 assert.equal(host.dataset.state,'OK');assert.equal(host.children[1].children[2].children[1].textContent,'0 %');
 h.language('en');await refresh();assert.equal(reads,5);assert.equal(external,2);
 // A valid older response after settlement must not trigger a new board
 // request, including when that board would now be missing.
 done=first;board=null;await refresh();
 assert.equal(host.dataset.state,'OK');assert.equal(reads,5);
 assert.equal(host.children[1].children[2].children[1].textContent,'0 %');
 assert.match(h.get('proof-completed').children[0].children[0].textContent,/2026-W40/);
 // A late response for a superseded receipt must neither hide nor overwrite the new strip.
 let release;
 done=third;board=new Promise(resolve=>{release=resolve});
 await refresh();assert.equal(host.hidden,true);
 await refresh();assert.equal(reads,6,'one pending read per receipt');
 done=fourth;board={...after,records:[...after.records,row(third),row(fourth)]};await refresh();
 assert.equal(host.dataset.state,'OK');assert.equal(reads,7);
 release({...after,records:[...after.records,row(third)]});await h.settle();h.language('da');
 assert.equal(host.dataset.state,'OK');assert.equal(host.children[1].children.length,5);
 assert.equal(host.children[1].children.at(-1).children[1].textContent,'17 %');
 assert.equal(external,2,'optional external sources are read only at startup');
});
test('Proof does not confuse older valid observations or settlements with errors or a missing current source',async()=>{
 const pair=(issue=29,last=168)=>{
  const packet=snapshot({last});
  const done={public_issue_number:issue,forecast_week:issue===29?'2026-W42':'2026-W41',status:'FINAL_DUAL_TRACK',price_range_score:issue===29?0:88};
  packet.public_series.latest_completed_score=done;
  packet.latest_completed_forecast={contract:'CN_PUBLIC_COMPLETED_FORECAST_RECEIPT_v1',...done};
  return packet;
 };
 let source=pair();
 const h=await harness('./proof/proof-explorer.mjs',{fetcher:async url=>{
  if(source==='offline')throw Error('OFFLINE');
  return {ok:true,json:async()=>String(url).endsWith('latest.json')?source:null};
 }});
 const update=async packet=>{source=packet;h.doc.dispatchEvent({type:'visibilitychange'});await h.settle()};
 const completed=()=>h.get('proof-completed').children[0].children[0].textContent;
 const freshness=h.get('proof-freshness');
 await update(pair(29,167));
 assert.match(freshness.textContent,/2026-10-26T00:00:00Z/);
 await update(pair(28));assert.match(completed(),/W42/);
 await h.advance('2026-10-26T01:30:01Z');
 assert.equal(freshness.dataset.freshness,'stale');
 for(const failed of ['offline',null,{}]){
  await update(failed);h.language('en');
  assert.equal(h.get('proof-windows').children.length,0);
  assert.equal(h.get('proof-completed').dataset.state,'UNAVAILABLE');
  await update(pair(28));assert.equal(h.get('proof-completed').dataset.state,'UNAVAILABLE');
  await update(pair(29,167));assert.match(completed(),/W42/);
  assert.equal(h.get('proof-windows').children.length,0);
  await update(pair());assert.match(completed(),/W42/);
  assert.equal(h.get('proof-windows').children.length,3);
 }
 await update({...pair(),public_live_precision:null});
 assert.equal(h.get('proof-windows').children.length,0);assert.match(completed(),/W42/);
 const invalid=pair();invalid.latest_completed_forecast.price_range_score=42;
 await update(invalid);assert.equal(h.get('proof-completed').dataset.state,'UNAVAILABLE');
});
test('a hung scoreboard read does not hold back the source links, and the strip stays hidden meanwhile',async()=>{
 const latest=snapshot(),urls=[];
 const fetcher=async url=>{urls.push(String(url));
  if(String(url).endsWith('history-scoreboard.json'))return new Promise(()=>{});
  return {ok:true,json:async()=>latest}};
 const h=await harness('./proof/proof-explorer.mjs',{latest,fetcher});
 assert.ok(urls.some(u=>u.endsWith('v2/scorebook-index.json')),urls.join(','));
 assert.ok(urls.some(u=>u.endsWith('_PUBLIC_READBACK.json')),urls.join(','));
 assert.equal(h.get('proof-history').hidden,true);assert.equal(h.get('proof-history').children.length,0);
 assert.match(h.get('proof-status').textContent,/FORELØBIG/);
});
test('an earlier or contradictory scoreboard pointer cannot undo an independently verified settlement',async()=>{
 const pair=(issue=29)=>{
  const packet=snapshot();
  const done={public_issue_number:issue,forecast_week:issue===29?'2026-W42':'2026-W41',price_range_score:issue===29?0:50,status:'FINAL_DUAL_TRACK'};
  packet.public_series.latest_completed_score=done;
  packet.latest_completed_forecast={contract:'CN_PUBLIC_COMPLETED_FORECAST_RECEIPT_v1',...done};
  return packet;
 };
 const board={authority:false,contract:'CN_PUBLIC_HISTORY_SCOREBOARD_V2',
  policy:{cross_era_aggregate:false,open_issue_excluded:true,retroactive_rescoring:false},
  records:[27,28,29].map(cn=>({cn,allow_derived_overall:false,era:'PRICE_PRECISION_PLUS_STRUCTURE_ANALYSIS',
   overall:null,provenance:'PUBLIC_CN'+cn+'_2026-W'+(cn+13)+'_DUAL_TRACK_SCORECARD',
   range_display:'Combined '+(cn===29?0:50)+' · BTC 60 · ETH 62.5',structure_method:'ANALYSIS_ONLY_NOT_SCORED'}))};
 let packet=pair();
 const h=await harness('./proof/proof-explorer.mjs',{fetcher:async url=>({ok:true,
  json:async()=>String(url).endsWith('history-scoreboard.json')?board:packet})});
 const update=async next=>{packet=next;h.doc.dispatchEvent({type:'visibilitychange'});await h.settle()};
 const host=h.get('proof-history');
 assert.equal(host.dataset.state,'OK');
 for(const receipt of [null,pair().latest_completed_forecast]){
  await update({...pair(28),latest_completed_forecast:receipt});
  h.language('en');
  assert.equal(host.hidden,true);assert.equal(host.children.length,0);
  assert.equal(h.get('proof-completed').dataset.state,'UNAVAILABLE');
  await update(pair());assert.equal(host.dataset.state,'OK');
 }
});
// Synthetic recovery sequences for the first two handoffs after W51.
const freeze50='7a98628da6c60472dade05dce680714403cad0b41e818f0201e5a7b9a3d0b290';
const freeze51='4da02ac161c1bbb966ef66c7f77a489c3e851d562a2961a511001db7acd72f1e';
function settlementPacket(issue,digest,open=39){
 const week='2026-W'+(issue+13),current={forecast_week:'2026-W'+(open+13),public_issue_number:open};
 const done={public_issue_number:issue,forecast_week:week,status:'FINAL_DUAL_TRACK',price_range_score:issue===37?42.12:0};
 return {schema:'CN_PUBLIC_SNAPSHOT_V2',generated_at:'2026-12-28T00:00:00Z',
  pointer:{issue_number:open+1,public_issue_number:open,iso_year:2026,iso_week:open+13},
  public_series:{contract:'CN_PUBLIC_SERIES_INDEX_v1',current_public_projection:current,latest_completed_score:done,
   latest_site_freeze:{...current,semantics:'PUBLIC_SITE_FREEZE_SOURCE_OF_RECORD'}},
  latest_completed_forecast:{contract:'CN_PUBLIC_COMPLETED_FORECAST_RECEIPT_v1',...done,exact_ledger_issue:issue,held_up:[],missed:[]},
  public_scorecard:{contract:'CN_PUBLIC_WEEKLY_SCORECARD_v1',...done,outcome_week:week,
   public_series_binding:'05_CYCLE_NAVIGATOR/weekly/'+week.replace('-','/')+'/CYCLE_NAVIGATOR_PUBLIC_SERIES_BINDING.json',
   lineage:{machine_issue_number:issue+1,public_proof:{freeze_sha256:digest}},
   price_range_precision:{score:done.price_range_score,actuals_hourly_coverage:168,actuals:'03_DAILY_CAPTURE_LOGS/weekly/'+week.replace('-','/')+'.json',
    score_window_policy:'FIRST_COMPLETE_UTC_HOUR_AT_OR_AFTER_FREEZE_v1',scoring_valid_from_utc:'2026-12-21T11:00:00Z'}}};
}
test('only an authenticated settlement can displace an earlier raw anchor, including during recovery',async()=>{
 const board={authority:false,contract:'CN_PUBLIC_HISTORY_SCOREBOARD_V2',
  policy:{cross_era_aggregate:false,open_issue_excluded:true,retroactive_rescoring:false},
  records:[36,37].map(cn=>({cn,allow_derived_overall:false,era:'PRICE_PRECISION_PLUS_STRUCTURE_ANALYSIS',
   overall:null,provenance:'PUBLIC_CN'+cn+'_2026-W'+(cn+13)+'_DUAL_TRACK_SCORECARD',
   range_display:'Combined '+(cn===37?42.12:35.76)+' · BTC 60 · ETH 62.5',structure_method:'ANALYSIS_ONLY_NOT_SCORED'}))};
 const initial=settlementPacket(37,freeze50);
 for(const digest of [freeze50,freeze51]){
  let latest=initial;
  const h=await harness('./proof/proof-explorer.mjs',{fetcher:async url=>{
   if(!latest)throw Error('offline');
   return {ok:true,json:async()=>String(url).endsWith('history-scoreboard.json')?board:latest};
  }});
  const read=async value=>{latest=value;h.doc.dispatchEvent({type:'visibilitychange'});await h.settle()};
  const status=()=>h.get('proof-history').dataset.state;
  assert.equal(status(),'OK');
  await read(settlementPacket(38,digest));
  assert.equal(h.get('proof-completed').dataset.state,'UNSCORED');
  assert.equal(status(),'UNAVAILABLE');
  for(const outage of [false,true]){
   if(outage)await read(null);
   await read(initial);
   assert.equal(status(),digest===freeze50?'OK':'UNAVAILABLE');
   if(digest===freeze50)assert.equal(h.get('proof-completed').dataset.state,'UNSCORED');
  }
 }
});
test('a premature W52 receipt does not block the genuine W51 settlement',async()=>{
 let source=settlementPacket(39,'e'.repeat(64),40);
 const h=await harness('./proof/proof-explorer.mjs',{fetcher:async()=>({ok:true,json:async()=>source})});
 await h.advance('2026-12-27T23:59:59Z');
 const card=()=>h.get('proof-completed').children.at(-1);
 assert.match(card().children[1].textContent,/Ikke scoret endnu/);
 source=settlementPacket(38,freeze51,40);
 h.doc.dispatchEvent({type:'visibilitychange'});await h.settle();
 assert.match(card().children[0].textContent,/2026-W51/);
 assert.match(card().children[1].textContent,/Systemfejl/);
 source=settlementPacket(39,'e'.repeat(64),40);
 await h.advance('2026-12-28T00:00:00Z');
 h.doc.dispatchEvent({type:'visibilitychange'});await h.settle();
 assert.match(card().children[1].textContent,/^0 %$/);
 source=settlementPacket(38,freeze51,40);
 h.doc.dispatchEvent({type:'visibilitychange'});await h.settle();
 assert.match(card().children[0].textContent,/2026-W52/);
 assert.match(card().children[1].textContent,/^0 %$/);
});
test('malformed or conflicting identities never become a clock that blocks the next verified read',async()=>{
 for(const path of ['./graph-b/source-graph-b.mjs','./proof/proof-explorer.mjs']){
  const h=await harness(path);
  const visible=()=>path.includes('proof')?h.get('proof-windows').children.length===3:h.get('hour-slider').max==='168';
  const update=async packet=>{
   h.setFetch(async url=>({ok:true,json:async()=>String(url).endsWith('latest.json')?packet:null}));
   h.doc.dispatchEvent({type:'visibilitychange'});await h.settle();
  };
  assert.ok(visible());
  for(const [issue,week] of [['90001','2026-W43'],[90001,'2026-W43'],[31,'2026-W43'],[30,'2026-W44'],[30,'2026-W99']]){
   const bad=snapshot(),m=bad.public_live_precision;
   for(const p of [bad.public_series.current_public_projection,m,m.hourly_price_path,m.daily_price_path]){
    p.public_issue_number=issue;p.forecast_week=week;
   }
   await update(bad);assert.equal(visible(),false,path+' '+issue+' '+week);
   await update(snapshot());assert.ok(visible(),path+' could not recover');
  }
 }
});
test('a machine number in the next public projection cannot lock either clock against the true issue',async()=>{
 const first=snapshot({last:0}),live=first.public_live_precision;
 live.price_quote_labels={contract:'CN_PUBLIC_PRICE_QUOTE_LABELS_v1',actual_native_spot:{BTC:'USDT',ETH:'USDT'},
  forecast_model_declared:{BTC:'USDT',ETH:'USDT'},conversion_applied:false,proof_authority:false,comparison_precision_eligible:false};
 first.package.issue_number=32;
 first.pointer={iso_year:2026,iso_week:44,issue_number:32,public_issue_number:31};
 first.public_series.latest_site_freeze={public_issue_number:31,forecast_week:'2026-W44',semantics:'PUBLIC_SITE_FREEZE_SOURCE_OF_RECORD'};
 for(const p of [first.public_series.current_public_projection,live,live.hourly_price_path,live.daily_price_path]){
  p.forecast_week='2026-W44';p.public_issue_number=31;
 }
 for(const w of Object.values(live.window_scores))for(const k of ['window_start_utc','window_end_utc','scoring_start_utc']){
  w[k]=new Date(Date.parse(w[k])+7*86400000).toISOString();
 }
 live.frozen_at_utc='2026-10-26T00:15:00Z';live.scoring_valid_from_utc='2026-10-26T01:00:00Z';
 live.daily_observations.observed_through_utc=live.hourly_price_path.observed_through_utc=live.live_as_of_utc='2026-10-26T00:00:00Z';
 const bad=structuredClone(first),m=bad.public_live_precision;
 for(const p of [bad.public_series.current_public_projection,m,m.hourly_price_path,m.daily_price_path])p.public_issue_number=32;
 for(const path of ['./graph-b/source-graph-b.mjs','./proof/proof-explorer.mjs']){
  const h=await harness(path);
  const update=async packet=>{
   h.setFetch(async url=>({ok:true,json:async()=>String(url).endsWith('latest.json')?packet:null}));
   h.doc.dispatchEvent({type:'visibilitychange'});await h.settle();
  };
  await update(bad);
  if(path.includes('proof'))assert.match(h.get('proof-status').textContent,/Modstridende kilder/);
  else assert.equal(h.get('variant-panel').dataset.freshness,'unavailable');
  for(let i=0;i<2;i++){
   await update(first);
   if(path.includes('proof')){
    h.language('da');assert.match(h.get('proof-status').textContent,/W44 · Ikke scoret endnu/);
    h.language('en');assert.match(h.get('proof-status').textContent,/W44 · Not yet scored/);
    assert.doesNotMatch(h.get('proof-method').textContent,/excluded|fault|%/);
   }else assert.notEqual(h.get('variant-panel').dataset.freshness,'unavailable');
  }
 }
});
test('P2-C failed Proof source exposes unavailable freshness, no leftover score',async()=>{
 const h=await harness('./proof/proof-explorer.mjs',{fetcher:async()=>{throw Error('TEST_OFFLINE')}});
 h.language('en');assert.equal(h.get('proof-freshness').dataset.freshness,'unavailable');
 assert.equal(h.get('proof-status').textContent,'SOURCE MISSING');
 assert.equal(h.get('proof-windows').children.length,0);
});
test('Graph updates one loaded preview only for a matching timeline and keeps frame failures isolated',async()=>{
 const latest=snapshot(),live=latest.public_live_precision;
 live.price_quote_labels={contract:'CN_PUBLIC_PRICE_QUOTE_LABELS_v1',actual_native_spot:{BTC:'USDT',ETH:'USDT'},
  forecast_model_declared:{BTC:'USDT',ETH:'USDT'},conversion_applied:false,proof_authority:false,comparison_precision_eligible:false};
 const points=Array.from({length:7},(_,i)=>({day:i+1,expected_close:81000+i,low:80000,high:90000}));
 live.daily_price_path.BTC={status:'PUBLISHED',points};
 live.freeze_sha256='a'.repeat(64);
 const row={week:live.forecast_week,public_issue_number:30,issued_at_utc:live.frozen_at_utc,forecast_status:'PUBLISHED',
  observed_hours:2,actual_status:'LIVE',first_eligible_utc:live.scoring_valid_from_utc,source_sha256:live.freeze_sha256,forecast_model_declared_quote:'USDT',forecast:points};
 const timeline={contract:'CN_GRAPH_HISTORY_TIMELINE_v1',actual_unit:'USDT',
  weeks:[{...row,week:'2026-W42',public_issue_number:29,observed_hours:1},row],
  actual:[{time:'2026-10-19T00:00:00Z',close:80166},...live.hourly_price_path.BTC.map(p=>({time:p.observed_at_utc,close:p.close}))]};
 let board=timeline,loads=0,reads=0,delay=null,render={},pending;
 const fetcher=async url=>{
  if(String(url).endsWith('/data/graph-history/timeline.json')){
   reads++;const response=board;return {ok:true,json:async()=>response};
  }
  return {ok:true,json:async()=>String(url).endsWith('latest.json')?latest:null};
 };
 let shown;
 class Observer{
  constructor(fn){this.fn=fn}
  observe(target){if(target.id==='cn-graph-history-preview')shown=this.fn}
  disconnect(){if(shown===this.fn)shown=null}
 }
 const h=await harness('./graph-b/source-graph-b.mjs',{latest,fetcher,resizeObserver:Observer});
 const id='cn-graph-history-preview',get=h.doc.getElementById;
 let active=h.get(id);
 h.doc.getElementById=k=>k===id?active:k==='cn-graph-history-delay'?delay:get(k);
 const preview=({week=row.week,time='2026-10-26 00:00',close='80.168,00 USDT',dots=14,shift=0,failed=false,truncated=false,status='LIVE',
  hours=week==='2026-W42'?1:3,line='M246.0,196.8 M413.0,196.6 L414.0,196.4',priorShift=0,dayShift=0}={})=>{
  const parts={hours:{textContent:String(failed?0:hours)},period:{id:'period',value:'10',dispatchEvent(){}},
   plot:{getAttribute:()=>439},
   scroll:{id:'scroll',scrollWidth:940,scrollLeft:0,clientWidth:390},
   notice:{textContent:failed?'Grafhistorikken er utilgængelig.':'7 originale punkter'},
   'last-time':{textContent:'Seneste registrerede timeluk · '+time+' UTC'},'last-close':{textContent:close}};
  return {querySelector:q=>q==='#archive tr td'?{textContent:failed?'Afventer kilde':week}:
    q.startsWith('#plot path')?{getAttribute:()=>line}:null,
   querySelectorAll:q=>{
    if(q==='#archive tr td:nth-child(3)')return (failed?[]:week==='2026-W42'?[1]:[2,1]).map(n=>({textContent:n+'/168 · '+status}));
    if(q==='#archive tr td:first-child')return (failed?[]:truncated||week==='2026-W42'?[week]:[week,'2026-W42']).map(textContent=>({textContent}));
    if(q==='#plot .forecast-point')return Array.from({length:dots},(_,i)=>({getAttribute:key=>key==='cx'?
     (78+(i+1)*336/dots+dayShift).toFixed(1):30-(i%7)/5+(i===dots-1?shift:i===1?priorShift:0)}));
    if(q.startsWith('#plot line'))return Array.from({length:5},(_,i)=>({getAttribute:()=>210-50*i}));
    if(q.startsWith('#plot text'))return ['80.100','80.350','80.600','80.850','81.100'].map(textContent=>({textContent}));
    return [];
   },getElementById:k=>parts[k]};
 };
 const mount=(frame,doc)=>{
  frame.id=id;frame.contentDocument=doc;
  frame.parentElement={querySelector:q=>q==='#cn-graph-history-delay'?delay:null};
  frame.removeAttribute=k=>{delete frame[k]};
  frame.cloneNode=()=>mount(new Element('iframe'),preview(render));
  frame.before=node=>{
   if(node.tagName==='P'){delay=node;node.remove=()=>{delay=null};return}
   loads++;pending=node;
   assert.equal(node.hidden,true);assert.equal(node.id,undefined);
   if(!render.hold)node.listeners.load();
  };
  frame.remove=()=>{frame.removed=true;if(active===frame)active=pending};
  return frame;
 };
 const original=mount(active,preview({week:'2026-W42',time:'2026-10-19 00:00',close:'80.166,00 USDT',dots:7,line:'M414.0,196.8'}));
 const part=k=>active.contentDocument.getElementById(k);
 part('period').value='all';part('scroll').scrollLeft=41;
 const refresh=async()=>{h.doc.dispatchEvent({type:'visibilitychange'});await h.settle()};
 assert.equal(reads,0,'a lazy frame has no extra startup read');
 // The original document loads first, before a new publication. Preserve
 // its exact raw values even when a later change rounds to the very same SVG.
 board={...timeline,weeks:timeline.weeks.slice(0,1),actual:timeline.actual.slice(0,1)};
 h.doc.dispatchEvent({type:'load',target:original});await h.settle();
 assert.equal(reads,1);
 for(const change of [
  x=>{x.actual[0].close+=0.01},
  x=>{x.actual[0].time='2026-10-18T23:00:00Z'},
  x=>{x.weeks[0].forecast[3].high++},
  x=>{x.weeks[0].source_sha256='e'.repeat(64)},
  x=>{x.weeks[0].public_issue_number++},
  x=>{x.weeks[0].issued_at_utc='2026-10-12T08:39:05.321651Z'},
 ]){
  board=JSON.parse(JSON.stringify(timeline));change(board);await refresh();
  assert.equal(active,original);assert.equal(loads,0);assert.ok(delay);
 }
 for(const bad of [{forecast:row.forecast.slice(1)},{forecast:[...points.slice(0,6),{...points[6],expected_close:81008}]},
  {public_issue_number:31},{forecast_model_declared_quote:'USD'},{source_sha256:'b'.repeat(64)},
  {first_eligible_utc:'2026-10-19T01:00:00Z'},{observed_hours:1},
  {issued_at_utc:'2026-10-19T00:00:00Z'},{source_sha256:''},{forecast_status:'UNAVAILABLE'}]){
  board={...timeline,weeks:[timeline.weeks[0],{...row,...bad}]};await refresh();
  assert.equal(loads,0);
 }
 for(const bad of [{actual:[]},{actual:[{time:live.live_as_of_utc,close:42}]},
  {actual:timeline.actual.map((p,i)=>i===1?{...p,close:80111}:p)},{actual_unit:'USD'},{weeks:[row,row]},{contract:'invalid'}]){
  board={...timeline,...bad};await refresh();assert.equal(loads,0);
 }
 assert.match(delay.textContent,/afventer opdatering/);
 h.buttons.lang[1].click();assert.match(delay.textContent,/awaiting an update/);
 h.buttons.lang[0].click();assert.match(delay.textContent,/afventer opdatering/);
 part('notice').textContent='Period changed';assert.match(delay.textContent,/afventer opdatering/);
 board=timeline;
 const badRenders=[{failed:true},{week:'2026-W42'},{close:'100,00 USDT'},{time:'2026-10-25 23:00'},{status:'COMPLETE'},
  {dots:6},{dots:0},{shift:8},{priorShift:8},{dayShift:1},{truncated:true},{hours:1},{line:'M414.0,196.4'},
  {line:'M246.0,196.8 M413.0,91.0 L414.0,196.4'}, {line:'M246.0,196.8 M412.0,196.6 L414.0,196.4'},
  {line:'M246.0,196.8 L413.0,196.6 L414.0,196.4'}, {line:'M246.0,196.8 M413.0,196.6 M414.0,196.4'}];
 for(render of badRenders){
  await refresh();
  assert.equal(active,original);assert.equal(pending.removed,true);assert.ok(delay);
 }
 render={hold:true};await refresh();
 const late=pending;
 let release;board=new Promise(resolve=>{release=resolve});await refresh();
 assert.equal(late.removed,true);
 render={};board=timeline;
 const beforeHidden=reads;active.clientWidth=0;
 await refresh();assert.equal(reads,beforeHidden);assert.equal(active,original);
 shown();await h.settle();assert.equal(active,original);
 active.clientWidth=320;shown();await h.settle();assert.equal(shown,null);
 const current=active,accepted=badRenders.length+2;
 assert.equal(loads,accepted);assert.ok(original.removed);assert.equal(active.hidden,false);assert.equal(active.id,id);
 assert.equal(delay,null);assert.equal(part('period').value,'all');assert.equal(part('scroll').scrollLeft,41);
 late.listeners.load();release(timeline);await h.settle();assert.equal(active,current);assert.equal(loads,accepted);
 const count=reads;await refresh();assert.equal(reads,count,'no extra read for a current chart');
 part('last-time').textContent='Seneste registrerede timeluk · 2026-10-26 01:00 UTC';
 await refresh();assert.equal(active,current);assert.ok(delay);assert.equal(reads,count,'never rewind an hour');
 part('last-time').textContent='Seneste registrerede timeluk · 2026-10-26 00:00 UTC';
 // Switching to ETH with a different last observation must not change the BTC timeline clock.
 live.hourly_price_path.ETH.pop();
 h.buttons.asset[1].click();await h.settle();
 assert.equal(reads,count);assert.equal(loads,accepted);assert.equal(delay,null);
 h.buttons.asset[0].click();await h.settle();
 part('last-close').textContent='100,00 USDT';
 board=JSON.parse(JSON.stringify(timeline));board.actual[0].close+=0.01;
 await refresh();assert.equal(active,current);assert.ok(delay);assert.equal(loads,accepted);
 board=timeline;
 await refresh();assert.equal(loads,accepted+1);assert.equal(part('last-close').textContent,'80.168,00 USDT');
 active.contentDocument=preview({failed:true});await refresh();
 assert.equal(loads,accepted+2);assert.equal(part('last-close').textContent,'80.168,00 USDT');
 assert.equal(part('scroll').scrollLeft,550,'start at the newest week after a failed first read');
 Object.defineProperty(active,'contentDocument',{get(){throw Error('OPTIONAL_FRAME_UNAVAILABLE')},configurable:true});
 await refresh();assert.equal(h.get('variant-panel').dataset.freshness,'fresh');
 Object.defineProperty(active,'contentDocument',{value:preview({week:'2026-W42'})});
 h.setFetch(async()=>{throw Error('OFFLINE')});await refresh();
 h.setFetch(async()=>({ok:true,json:async()=>({})}));await refresh();
 assert.equal(loads,accepted+2,'no reload from transport fallback or rejected input');
});
test('a late hour can fill a historical hole without changing a previous close or reversing completion',async()=>{
 const h=await harness('./graph-b/source-graph-b.mjs',{sourceTransform:source=>source+
  '\ndocument.continues=(after,before)=>extendsHistory(historyRecord(after),historyRecord(before));'});
 const forecast=Array.from({length:7},(_,i)=>({day:i+1,expected_close:81000+i,low:80000,high:90000}));
 const actual=Array.from({length:168},(_,i)=>({time:new Date(Date.UTC(2026,10,9,i+1)).toISOString().replace('.000Z','Z'),close:81000+i}));
 const row={week:'2026-W46',public_issue_number:33,issued_at_utc:'2026-11-09T10:52:34.925867Z',
  immutable_archive_source_sha256:'e'.repeat(64),source_sha256:'f'.repeat(64),revision_kind:'OWNER_APPROVED_SAME_DAY_FIRST_KNOWN',
  observed_hours:168,actual_status:'COMPLETE',forecast_status:'PUBLISHED',forecast_model_declared_quote:'USDT',forecast};
 const full={contract:'CN_GRAPH_HISTORY_TIMELINE_v1',actual_unit:'USDT',weeks:[row],actual};
 const partial={...full,weeks:[{...row,observed_hours:167,actual_status:'PARTIAL'}],actual:actual.filter((_,i)=>i!==71)};
 const live={...full,weeks:[{...row,actual_status:'LIVE'}]};
 assert.equal(h.doc.continues(full,partial),true);assert.equal(h.doc.continues(full,live),true);
 assert.equal(h.doc.continues(partial,full),false);assert.equal(h.doc.continues(live,full),false);
 for(const change of [x=>{x.weeks[0].issued_at_utc='2026-11-09T10:52:34.925Z'},
  x=>{delete x.weeks[0].immutable_archive_source_sha256},x=>{x.weeks[0].forecast[2].low--},
  x=>{x.actual[45].close+=0.01},x=>{x.actual[45].time=x.actual[46].time}]){
  const updated=structuredClone(full);change(updated);
  assert.equal(h.doc.continues(updated,full),false);
 }
});
test('Graph missing selected prices shows no borrowed quote and disables replay',async()=>{
 const latest=snapshot();latest.public_live_precision.hourly_price_path.BTC=[];
 const h=await harness('./graph-b/source-graph-b.mjs',{latest});
 assert.equal(h.get('observed-value').textContent,'—');
 assert.equal(h.get('hour-slider').disabled,true);
 assert.equal(h.get('actual').attrs.d,'');
});
// A successful request can be older than a previously completed request even
// when generation checks are correct. Nothing in these replays is published.
test('Graph B keeps the newest verified week, asset clock and reader position across older CDN reads',async()=>{
 const h=await harness('./graph-b/source-graph-b.mjs');
 const slider=h.get('hour-slider'),panel=h.get('variant-panel');
 const older=snapshot({last:167});
 const update=async packet=>{
  h.setFetch(async url=>({ok:true,json:async()=>String(url).endsWith('latest.json')?packet:null}));
  h.doc.dispatchEvent({type:'visibilitychange'});await h.settle();
 };
 assert.equal(slider.max,'168');
 const original=h.get('actual').attrs.d;
 const deadline=()=>[...h.timers].find(([,t])=>!t.every&&t.at===Date.parse('2026-10-26T01:30:00.150Z'))?.[0];
 const armed=deadline();assert.ok(armed);
 await update(older);
 assert.equal(slider.max,'168');assert.equal(slider.value,'168');
 assert.equal(h.get('actual').attrs.d,original);assert.equal(deadline(),armed);
 assert.equal(panel.dataset.freshness,'stale','a rejected read does not renew freshness');
 await update(snapshot());assert.equal(panel.dataset.freshness,'fresh');
 slider.value='167';slider.listeners.input({currentTarget:slider});
 const lag=snapshot();lag.public_live_precision.hourly_price_path.BTC.pop();
 await update(lag);
 assert.equal(slider.max,'168');assert.equal(slider.value,'167');
 const corrupt=snapshot();corrupt.public_live_precision.rows={};
 await update(corrupt);assert.equal(panel.dataset.freshness,'unavailable');
 await update(snapshot());assert.equal(slider.max,'168');
 // Legitimate rollover before the first published close of the next week.
 const future=snapshot({last:0}),m=future.public_live_precision;
 m.price_quote_labels={contract:'CN_PUBLIC_PRICE_QUOTE_LABELS_v1',actual_native_spot:{BTC:'USDT',ETH:'USDT'},
  forecast_model_declared:{BTC:'USDT',ETH:'USDT'},conversion_applied:false,proof_authority:false,comparison_precision_eligible:false};
 for(const p of [future.public_series.current_public_projection,m,m.hourly_price_path,m.daily_price_path]){
  p.forecast_week='2026-W44';p.public_issue_number=31;
 }
 for(const w of Object.values(m.window_scores))for(const k of ['window_start_utc','window_end_utc','scoring_start_utc']){
  w[k]=new Date(Date.parse(w[k])+7*86400000).toISOString();
 }
 m.frozen_at_utc='2026-10-26T00:15:00Z';m.scoring_valid_from_utc='2026-10-26T01:00:00Z';
 m.daily_observations.observed_through_utc=m.hourly_price_path.observed_through_utc=m.live_as_of_utc='2026-10-26T00:00:00Z';
 await update(future);
 assert.equal(slider.max,'0');assert.equal(h.get('actual').attrs.d,'');
 assert.notEqual(panel.dataset.freshness,'unavailable');
 await update(snapshot());assert.equal(slider.max,'0');assert.equal(h.get('actual').attrs.d,'');
 await update({});assert.equal(panel.dataset.freshness,'unavailable');
 await update(snapshot());assert.equal(slider.max,'0','a rejected source cannot reset the last verified week');
 await update(future);assert.notEqual(panel.dataset.freshness,'unavailable');
 h.setFetch(async()=>({ok:true,json:async()=>snapshot()}));
 h.buttons.asset[1].click();await h.settle();
 assert.match(h.get('pair').textContent,/^ETH/);assert.equal(slider.max,'0','switching assets cannot reopen the previous week');
});
test('a persisted restore resumes exactly one existing five-minute recheck per module in either event order',async()=>{
 for(const path of ['./graph-b/source-graph-b.mjs','./proof/proof-explorer.mjs']){
  let reads=0;
  const h=await harness(path,{fetcher:async url=>{
   const latest=String(url).endsWith('latest.json');
   if(latest)reads++;
   return {ok:true,json:async()=>latest?snapshot():null};
  }});
  const intervals=()=>[...h.timers.values()].filter(t=>t.every===300000).length;
  const visible=hidden=>{h.doc.hidden=hidden;h.doc.dispatchEvent({type:'visibilitychange'})};
  assert.equal(intervals(),1);assert.equal(reads,1);
  h.fire('pageshow',false);await h.settle();assert.equal(reads,1);
  for(const order of ['visible-first','pageshow-first','shown-while-hidden']){
   h.fire('pagehide');visible(true);assert.equal(intervals(),0);
   const start=reads;
   if(order==='visible-first'){visible(false);await h.settle()}
   if(order==='pageshow-first')h.doc.hidden=false;
   h.fire('pageshow');await h.settle();
   if(order!=='visible-first')visible(false);
   h.fire('pageshow');await h.settle();
   assert.equal(reads,start+1,order);assert.equal(intervals(),1);
   const at=[...h.timers.values()].find(t=>t.every===300000).at;
   await h.advance(new Date(at).toISOString());
   assert.equal(reads,start+2);assert.equal(intervals(),1);
  }
 }
});
test('Graph B SLA expires during unresolved 5-minute refresh; old generation gate is caught',async()=>{
 const run=async sourceTransform=>{
  const h=await harness('./graph-b/source-graph-b.mjs',{sourceTransform});
  assert.equal(h.get('variant-panel').dataset.freshness,'fresh');
  h.setFetch(()=>new Promise(()=>{})); // Periodic request never resolves.
  await h.advance('2026-10-26T01:30:01Z'); // Refresh at 00:35; source SLA at 01:30.
  return h;
 };
 const live=await run(null);
 assert.equal(live.get('variant-panel').dataset.freshness,'stale');
 assert.match(live.get('feed-status').textContent,/Observerede kurser er forældede/);
 const mutated=await run(code=>{
  const sentinel='if(asset!==selected)return;\\n      const currentDeadline='
   .replace('\\n','\n');
  assert.ok(code.includes(sentinel),'source deadline guard must be present');
  return code.replace(sentinel,
   'if(request!==requestGeneration||asset!==selected)return;\n      const currentDeadline=');
 });
 assert.equal(mutated.get('variant-panel').dataset.freshness,'fresh',
  'negative control must recreate the stale masking from the earlier guard');
 assert.doesNotMatch(mutated.get('feed-status').textContent,/Observerede kurser er forældede/);
});
test('Graph freshness expires in an already-open tab without another fetch',async()=>{
 const h=await harness('./graph-b/source-graph-b.mjs');
 assert.doesNotMatch(h.get('feed-status').textContent,/FORÆLDEDE/);
 assert.equal(h.get('variant-panel').dataset.freshness,'fresh');
 await h.advance('2026-10-26T01:30:01Z');
 assert.match(h.get('feed-status').textContent,/Observerede kurser er forældede/);
 assert.equal(h.get('variant-panel').dataset.freshness,'stale');
 h.buttons.lang[1].click();assert.match(h.get('feed-status').textContent,/Observed prices are stale/);
});
test('Proof expiry is armed even when optional external source links never respond',async()=>{
 const latest=snapshot();
 const h=await harness('./proof/proof-explorer.mjs',{fetcher:url=>
  String(url).endsWith('latest.json')?Promise.resolve({ok:true,json:async()=>latest}):new Promise(()=>{})});
 assert.equal(h.get('proof-freshness').dataset.freshness,'current');
 await h.advance('2026-10-26T01:30:00.001Z');
 assert.equal(h.get('proof-freshness').dataset.freshness,'stale');
});
test('Open tab rechecks all feeds; only Graph B keeps authenticated stale HISTORY, not Compass authority',async()=>{
 for(const [path,assertCleared] of [
  ['./graph-b/source-graph-b.mjs',h=>{
   assert.notEqual(h.get('observed-value').textContent,'—');
   assert.match(h.get('feed-status').textContent,/Kun tidligere verificeret historik/);
   assert.match(h.get('feed-status').textContent,/Observerede kurser er forældede/);
   assert.equal(h.get('variant-panel').dataset.freshness,'stale');
   assert.equal(h.get('forecast').attrs.d,'');
   assert.ok(h.get('actual').attrs.d.length>0);
  }],
  ['./compass/compass-path-ui.mjs',h=>{
   assert.equal(h.get('official-pilot-action').textContent,'—');
   assert.equal(h.get('official-pilot-bias').textContent,'—');
  }],
  ['./proof/proof-explorer.mjs',h=>{
   assert.equal(h.get('proof-status').textContent,'KILDE MANGLER');
   assert.equal(h.get('proof-windows').children.length,0);
  }]
 ]){
  const h=await harness(path);
  h.setFetch(async()=>{throw Error('SOURCE_OUTAGE')});
  await h.advance('2026-10-26T00:35:01Z');
  assertCleared(h);
 }
});
test('Graph B temporary outage historical fallback recovers on verified source but rejects corrupted new source',async()=>{
 const original=snapshot({last:168});
 original.public_live_precision.price_quote_labels={
  contract:'CN_PUBLIC_PRICE_QUOTE_LABELS_v1',
  actual_native_spot:{BTC:'USDT',ETH:'USDT'},
  forecast_model_declared:{BTC:'UNAVAILABLE',ETH:'UNAVAILABLE'},
  conversion_applied:false,proof_authority:false,comparison_precision_eligible:false
 };
 const h=await harness('./graph-b/source-graph-b.mjs',{latest:original});
 const green=h.get('actual').attrs.d;
 assert.ok(green.length>0);
 assert.match(h.get('observed-value').textContent,/USDT$/);
 h.setFetch(async()=>{throw Error('CDN_TEMPORARILY_UNAVAILABLE')});
 await h.advance('2026-10-26T00:35:01Z');
 assert.equal(h.get('variant-panel').dataset.freshness,'stale');
 assert.equal(h.get('actual').attrs.d,green);
 assert.match(h.get('observed-value').textContent,/USDT$/);
 assert.match(h.get('feed-status').textContent,/ikke aktuelle/);
 assert.match(h.get('feed-status').textContent,/Kun tidligere verificeret historik/);
 // A newly received malformed public issue must not inherit the history
 // fallback. It is a source-integrity failure, not a network outage.
 const invalid=snapshot({last:168});
 invalid.public_live_precision.public_issue_number=100;
 h.setFetch(url=>Promise.resolve({ok:true,json:async()=>String(url).endsWith('latest.json')?invalid:null}));
 h.doc.dispatchEvent({type:'visibilitychange'});await h.settle();
 assert.equal(h.get('observed-value').textContent,'—');
 assert.equal(h.get('actual').attrs.d,'');
 assert.equal(h.get('variant-panel').dataset.freshness,'unavailable');
 // Once a valid source returns, only the new verified read can clear STALE.
 h.setFetch(url=>Promise.resolve({ok:true,json:async()=>String(url).endsWith('latest.json')?original:null}));
 h.doc.dispatchEvent({type:'visibilitychange'});await h.settle();
 assert.equal(h.get('variant-panel').dataset.freshness,'fresh');
 assert.match(h.get('observed-value').textContent,/USDT$/);
 assert.doesNotMatch(h.get('feed-status').textContent,/Kun tidligere verificeret historik/);
});

test('Graph B cannot carry BTC historical fallback across an asset switch on failed fetch',async()=>{
 const h=await harness('./graph-b/source-graph-b.mjs');
 h.setFetch(async()=>{throw Error('OFFLINE')});
 await h.advance('2026-10-26T00:35:01Z');
 assert.match(h.get('feed-status').textContent,/Kun tidligere verificeret historik/);
 h.buttons.asset[1].click();await h.settle();
 assert.equal(h.get('pair').textContent,'ETH / UNAVAILABLE');
 assert.equal(h.get('observed-value').textContent,'—');
 assert.equal(h.get('actual').attrs.d,'');
 assert.equal(h.get('variant-panel').dataset.freshness,'unavailable');
});

test('Open Graph B follows a newly published close while a manual replay stays put',async()=>{
 const initial=snapshot({last:167}),updated=snapshot({last:168});
 const h=await harness('./graph-b/source-graph-b.mjs',{latest:initial});
 h.setFetch(url=>Promise.resolve({ok:true,json:async()=>
  String(url).endsWith('latest.json')?updated:null}));
 await h.advance('2026-10-26T00:35:01Z');
 assert.equal(h.get('hour-slider').max,'168');
 assert.match(h.get('observed-value').textContent,/80[.,]168/);
 const replay=await harness('./graph-b/source-graph-b.mjs',{latest:updated});
 const slider=replay.get('hour-slider');slider.value='167';slider.listeners.input({currentTarget:slider});
 await replay.advance('2026-10-26T00:35:01Z');
 assert.equal(slider.value,'167');
 assert.match(replay.get('observed-value').textContent,/80[.,]167/);
});

test('Compass five horizons expose only source-issued direction, posture and native disclosures',async()=>{
 const h=await harness('./compass/compass-path-ui.mjs');
 const rows=h.get('official-pilot-horizons').children;
 assert.equal(rows.length,5);
 assert.equal(h.get('official-product-pilot').dataset.sourceState,'current');
 assert.equal(rows[1].children[0].textContent,'1–3D');
 assert.equal(rows[1].children[1].textContent,'OP');
 assert.equal(rows[1].children[2].textContent,'AFVENT');
 assert.equal(rows[1].children[3].children[0].textContent,'Læs kildegrundlag');
 assert.equal(rows[1].children[3].children[1].textContent,'Source-issued scenario only');
 h.language('en');
 const english=h.get('official-pilot-horizons').children;
 assert.equal(english[1].children[1].textContent,'UP');
 assert.equal(english[1].children[2].textContent,'WAIT');
 assert.equal(english[1].children[3].children[0].textContent,'Source detail');
});
test('Danish Compass renders official HOLD_WAIT on horizons and tiers without raw English codes',async()=>{
 const issued=compass();
 issued.horizons.NEXT_1_3D.action_posture='HOLD_WAIT';
 issued.capitalization_ladder[0].status='HOLD_WAIT';
 const h=await harness('./compass/compass-path-ui.mjs',{fetcher:url=>Promise.resolve({
  ok:true,json:async()=>String(url).endsWith('compass.json')?issued:snapshot()
 })});
 assert.equal(h.get('official-pilot-horizons').children[1].children[2].textContent,'AFVENT');
 assert.equal(h.get('official-pilot-rotation').children[0].children[1].textContent,'AFVENT');
 h.language('en');
 assert.equal(h.get('official-pilot-horizons').children[1].children[2].textContent,'HOLD_WAIT');
});
test('Expired Compass removes current horizon and rotation postures without backfilling',async()=>{
 const h=await harness('./compass/compass-path-ui.mjs');
 // Let the 5-min refresh start, but NEVER resolve it. Only the original
 // deadline timer can expire the source-issued numbers and disclosures.
 h.setFetch(()=>new Promise(()=>{}));
 await h.advance('2026-10-26T02:00:01Z');
 assert.equal(h.get('official-product-pilot').dataset.sourceState,'expired');
 const first=h.get('official-pilot-horizons').children[0];
 assert.equal(first.children[1].textContent,'—');
 assert.equal(first.children[2].textContent,'UDLØBET');
 assert.equal(first.children.length,3);
 assert.equal(h.get('official-pilot-rotation').children[0].children[1].textContent,'—');
 h.language('en');
 assert.equal(h.get('official-pilot-horizons').children[0].children[2].textContent,'EXPIRED');
});

test('An unchanged background source refresh preserves an expanded official scenario and summary focus',async()=>{
 const h=await harness('./compass/compass-path-ui.mjs');
 const cards=h.get('official-pilot-horizons').children;
 const old=cards[1].children[3],summary=old.children[0];
 old.open=true;h.doc.activeElement=summary;
 await h.advance('2026-10-26T00:35:01Z'); // 5-min source refresh; same issued source
 const next=h.get('official-pilot-horizons').children[1].children[3];
 assert.notEqual(next,old);
 assert.equal(next.open,true);
 assert.equal(next.children[0].didFocus,true);
 h.doc.activeElement=next.children[0];
 h.language('en');
 const en=h.get('official-pilot-horizons').children[1].children[3];
 assert.equal(en.open,true);
 assert.equal(en.children[0].didFocus,true);
 assert.equal(en.children[0].textContent,'Source detail');
});
test('A live original deadline masks horizons despite an unresolved periodic refresh and catches a removed timer guard',async()=>{
 const source='./compass/compass-path-ui.mjs';
 const run=async sourceTransform=>{
  const h=await harness(source,{sourceTransform});
  h.setFetch(()=>new Promise(()=>{}));
  await h.advance('2026-10-26T02:00:01Z');
  return h;
 };
 const live=await run(null);
 assert.equal(live.get('official-pilot-action').textContent,'—');
 assert.equal(live.get('official-pilot-horizons').children[0].children[2].textContent,'UDLØBET');
 assert.equal(live.get('official-pilot-horizons').children[0].children.length,3);
 const mutated=await run(code=>{
  const sentinel='if(ms>0&&ms<2147483000)expiryTimer=setTimeout';
  assert.ok(code.includes(sentinel),'timer guard must be present for negative control');
  return code.replace(sentinel,'if(false)expiryTimer=setTimeout');
 });
 assert.notEqual(mutated.get('official-pilot-action').textContent,'—',
  'negative control must expose previously retained current action');
 assert.equal(mutated.get('official-pilot-horizons').children[0].children[3].tagName,'DETAILS',
  'negative control must retain stale source disclosure');
});

test('v2.5.1 optional publication lineage 404 does not blank Graph B',async()=>{
 const latest=snapshot();
 const h=await harness('./graph-b/source-graph-b.mjs',{latest,fetcher:url=>String(url).endsWith('publication-lineage.json')?
  Promise.resolve({ok:false,status:404,json:async()=>null}):Promise.resolve({ok:true,json:async()=>latest})});
 assert.match(h.get('observed-value').textContent,/80[.,]/,'chart still renders observed price without lineage');
});

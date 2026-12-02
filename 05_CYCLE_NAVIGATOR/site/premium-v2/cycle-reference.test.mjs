import test from 'node:test';
import assert from 'node:assert/strict';
import {weeklyModelReference,renderCycleMap,cycleMapMarkup,CYCLE_MAP_GEOMETRY} from './cycle-map.mjs';
import {forwardEdgeRow,pullbackEdgeRow,participationEdgeRows,renderCycleEdge} from './cycle-edge-summary.mjs';
import {kompasHorizonStatusRows} from './kompas-horizon-status.mjs';
import {PATH_PHASES} from '../vnext-live/official-path.mjs';
import {readOfficialCompassPath} from './compass/official-compass-path.mjs';

const NOW='2026-10-23T17:30:00Z';
const MAPPED={PRE_ROTATION:0,ROTATION:2,BROAD_ALTSEASON:5,PARABOLIC_ALTSEASON:6,DISTRIBUTION:7,EXIT_RISK:8};
function fixture(phase='ROTATION'){
 const tiers=['BTC','ETH','LARGE_CAPS','MID_CAPS','SMALL_CAPS','MICROCAPS','MEMES'];
 const directions={NEXT_12H:'UP',NEXT_1_3D:'DOWN',NEXT_5_7D:'MIXED',NEXT_2_3W:'NO_EDGE',CYCLE_ALTCOINS_3_8W:'UNAVAILABLE'};
 const latest={schema:'CN_PUBLIC_SNAPSHOT_V2',generated_at:'2026-10-23T17:10:00Z',
  public_series:{current_public_projection:{forecast_week:'2026-W43',public_issue_number:30}},
  package:{issue_number:31,status:'DEGRADED',generated_unix:Date.parse('2026-10-23T17:00:00Z')/1000,
   market_cycle_context:{current_phase:phase,next_gate:'Need durable ETH leadership'}}};
 const compass={contract:'PUBLIC_COMPASS_PROJECTION_v1',data_status:'OK',
  issued_at_utc:'2026-10-23T17:05:30Z',action_now:'HOLD_WAIT',compass_id:'CMP-TEST',
  weekly_context:{contract:'CN_COMPASS_WEEKLY_ALIGNMENT_v1',status:'ALIGNED',forecast_week:'2026-W43',public_issue_number:30},
  full_stack:{official_freshness:{contract:'OFFICIAL_COMPASS_SOURCE_FRESHNESS_READBACK_v1',
   status:'VERIFIED_OWNER_POLICY',source_asof_utc:'2026-10-23T15:00:00Z',valid_until_utc:'2026-10-23T18:00:00Z'}},
  horizons:Object.fromEntries(Object.entries(directions).map(([k,expected_direction])=>[k,{expected_direction,action_posture:'WAIT'}])),
  capitalization_ladder:tiers.map(segment=>({segment,status:'WAIT',action:'WAIT'}))};
 const view={delivery_health:'FRESH',weekly:{state:'DEGRADED',public_issue_number:30,machine_issue_number:31,forecast_week:'2026-W43'},
  compass:{state:'FRESH',permit_path_live_gates:true,compass_id:'CMP-TEST'}};
 return {latest,compass,view,nowUtc:NOW};
}
// Minimal DOM double: ids, attributes, dataset and textContent only.
function fakeDoc(){
 const nodes=new Map();
 const make=id=>{const n={id,dataset:{},attrs:{},textContent:'',hidden:false,
  setAttribute(k,v){this.attrs[k]=String(v);if(k==='hidden')this.hidden=true},
  removeAttribute(k){delete this.attrs[k];if(k==='hidden')this.hidden=false},
  hasAttribute(k){return k in this.attrs},querySelector:sel=>sub(id,sel),replaceChildren(){}};return n};
 const sub=(id,sel)=>{const key=id+' '+sel;if(!nodes.has(key))nodes.set(key,make(key));return nodes.get(key)};
 for(const id of [...cycleMapMarkup.matchAll(/id="([^"]+)"/g)].map(m=>m[1])){
  const n=make(id);if(new RegExp('id="'+id+'"[^>]*\\shidden[\\s/>]').test(cycleMapMarkup)){n.attrs.hidden='';n.hidden=true}
  nodes.set(id,n);
 }
 return {nodes,getElementById:id=>nodes.get(id)||null,createElement:()=>({append(){}})};
}
const render=(x,lang='da')=>{const doc=fakeDoc();renderCycleMap(doc,{...x,lang});return doc};

test('phase vocabularies are index-aligned: the curve uses the canonical ten PATH names',()=>{
 const reader=readOfficialCompassPath(null,null,{}).path_phases;
 assert.equal(PATH_PHASES.length,10);assert.equal(reader.length,10);
 assert.equal(CYCLE_MAP_GEOMETRY.x.length,10);assert.equal(CYCLE_MAP_GEOMETRY.y.length,10);
 const norm=s=>s.toLowerCase().replace('ethereum','eth');
 PATH_PHASES.forEach(([,en],i)=>assert.equal(norm(en),norm(reader[i]),'index '+i));
 assert.doesNotMatch(cycleMapMarkup,/Akkum|Ekspansion|Kontraktion/);
 const doc=render(fixture());
 assert.equal(doc.nodes.get('cn-map-phase-2 .cn-map-phase-name').textContent,'Rotation til large og mid caps');
 const en=render(fixture(),'en');
 assert.equal(en.nodes.get('cn-map-phase-6 .cn-map-phase-name').textContent,'Mania / euphoria');
 assert.match(en.nodes.get('cn-map-model-label').textContent,/Schematic/);
});

test('present: aligned current weekly reference draws the dashed hollow marker at its phase',()=>{
 for(const [code,index] of Object.entries(MAPPED)){
  const x=fixture(code),ref=weeklyModelReference(x);
  assert.equal(ref.state,'SHOWN',code);assert.equal(ref.index,index,code);
  const doc=render(x);
  const marker=doc.nodes.get('cn-map-reference');
  assert.equal(marker.hidden,false,code);
  assert.equal(marker.attrs.transform,'translate('+CYCLE_MAP_GEOMETRY.x[index]+' 0)');
  assert.equal(doc.nodes.get('cn-map-reference-ring').attrs.cy,String(CYCLE_MAP_GEOMETRY.y[index]));
  assert.equal(doc.nodes.get('cn-map-reference-tag').textContent,'W43');
  assert.equal(doc.nodes.get('cn-cycle-map').dataset.reference,'SHOWN');
  assert.equal(doc.nodes.get('cn-map-phase-'+index).dataset.reference,'true');
  assert.match(doc.nodes.get('cn-map-reference-detail').textContent,/Ikke bekræftet live fase · CN #30 · 2026-W43/);
 }
 const en=render(fixture('ROTATION'),'en');
 assert.match(en.nodes.get('cn-map-reference-text').textContent,/^Weekly model reference · W43: Large \+ mid rotation$/);
 assert.match(en.nodes.get('cn-map-reference-detail').textContent,/Not a confirmed live phase/);
});

test('a solid current-phase marker never appears, even when the weekly reference is shown',()=>{
 for(const code of [...Object.keys(MAPPED),'UNAVAILABLE','DEFENSIVE']){
  const x=fixture(code);x.latest.package.market_cycle_context.rotation_confirmed=true;
  x.view.path={current_checkpoint:{key:'BTC',status:'FROZEN_WEEK_REFERENCE'}};
  const doc=render(x),root=doc.nodes.get('cn-cycle-map');
  assert.equal(root.dataset.phase,'UNAVAILABLE');assert.equal(root.dataset.rotation,'UNAVAILABLE');
  assert.equal(doc.nodes.get('cn-map-phase-dot').hidden,true);
  assert.equal(doc.nodes.get('cn-map-rotation-dot').hidden,true);
 }
 assert.match(cycleMapMarkup,/id="cn-map-reference"[^>]*hidden/);
 assert.match(cycleMapMarkup,/id="cn-map-phase-dot"[^>]*hidden/);
});

test('missing, wrong week or expired reference hides the marker and says why',()=>{
 const cases={
  'missing context':[x=>{delete x.latest.package.market_cycle_context},'NO_PHASE'],
  'missing latest':[x=>{x.latest=null},'UNAVAILABLE'],
  'missing compass':[x=>{x.compass=undefined},'UNAVAILABLE'],
  'weekly unavailable phase':[x=>{x.latest.package.market_cycle_context.current_phase='UNAVAILABLE'},'NO_PHASE'],
  'compass week differs':[x=>{x.compass.weekly_context.forecast_week='2026-W42'},'UNAVAILABLE'],
  'compass issue differs':[x=>{x.compass.weekly_context.public_issue_number=29},'UNAVAILABLE'],
  'weekly not aligned':[x=>{x.compass.weekly_context.status='MISMATCH'},'UNAVAILABLE'],
  'view week differs':[x=>{x.view.weekly.forecast_week='2026-W42'},'UNAVAILABLE'],
  'machine issue differs':[x=>{x.view.weekly.machine_issue_number=30},'UNAVAILABLE'],
  'stale delivery':[x=>{x.view.delivery_health='STALE'},'UNAVAILABLE'],
  'future package':[x=>{x.latest.package.generated_unix=Date.parse('2026-10-23T17:20:00Z')/1000},'UNAVAILABLE'],
  'expired official':[x=>{x.nowUtc='2026-10-23T18:00:01Z'},'UNAVAILABLE'],
  'unverified clock':[x=>{x.nowUtc='not-a-time'},'UNAVAILABLE'],
  'freshness unverified':[x=>{x.compass.full_stack.official_freshness.status='CLAIMED'},'UNAVAILABLE'],
  'malformed week on both sides':[x=>{for(const o of [x.compass.weekly_context,x.latest.public_series.current_public_projection,x.view.weekly])o.forecast_week='2026-W99'},'UNAVAILABLE'],
  'non-integer issue on both sides':[x=>{for(const o of [x.compass.weekly_context,x.latest.public_series.current_public_projection,x.view.weekly])o.public_issue_number='30'},'UNAVAILABLE']
 };
 for(const [name,[mutate,state]] of Object.entries(cases)){
  const x=fixture('ROTATION');mutate(x);
  const ref=weeklyModelReference(x);
  assert.equal(ref.state,state,name);assert.equal(ref.index,-1,name);
  const doc=render(x);
  assert.equal(doc.nodes.get('cn-map-reference').hidden,true,name);
  assert.equal(doc.nodes.get('cn-cycle-map').dataset.reference,'HIDDEN',name);
  assert.equal(doc.nodes.get('cn-map-reference-tag').textContent,'',name);
  assert.ok(doc.nodes.get('cn-map-reference-detail').textContent.length>10,name);
  for(let i=0;i<10;i++)assert.equal(doc.nodes.get('cn-map-phase-'+i).dataset.reference,undefined,name);
 }
 const expired=weeklyModelReference({...fixture(),nowUtc:'2026-10-23T18:00:01Z'});
 assert.equal(expired.reason,'SOURCE_EXPIRED');
 assert.match(weeklyModelReference({...fixture(),lang:'en',nowUtc:'2026-10-23T18:00:01Z'}).detail,/expired/);
});

test('a repaint after expiry clears a previously drawn marker and legend highlight',()=>{
 const doc=fakeDoc(),x=fixture('DISTRIBUTION');
 renderCycleMap(doc,{...x,lang:'da'});
 assert.equal(doc.nodes.get('cn-map-reference').hidden,false);
 assert.equal(doc.nodes.get('cn-map-phase-7').dataset.reference,'true');
 assert.equal(doc.nodes.get('cn-map-phase-7 .cn-map-phase-tag').hidden,false);
 renderCycleMap(doc,{...x,nowUtc:'2026-10-23T18:00:01Z',lang:'da'});
 assert.equal(doc.nodes.get('cn-map-reference').hidden,true);
 assert.equal(doc.nodes.get('cn-map-reference').attrs.transform,'translate(0 0)');
 assert.equal(doc.nodes.get('cn-map-phase-7').dataset.reference,undefined);
 assert.equal(doc.nodes.get('cn-map-phase-7 .cn-map-phase-tag').hidden,true);
 assert.equal(doc.nodes.get('cn-map-reference-tag').textContent,'');
});

test('forged weekly values never move or reveal the marker',()=>{
 for(const forged of ['We are now in microcap mania!!!','rotation','Rotation','DEFENSIVE','CONSOLIDATION',
   'Mania / euphoria ',' ROTATION','__proto__','toString',42,null,{current:'ROTATION'},['ROTATION']]){
  const x=fixture('ROTATION');x.latest.package.market_cycle_context.current_phase=forged;
  const ref=weeklyModelReference(x);
  assert.notEqual(ref.state,'SHOWN',String(forged));
  assert.equal(render(x).nodes.get('cn-map-reference').hidden,true,String(forged));
 }
 const x=fixture('ROTATION');x.compass.weekly_context.status='aligned';
 assert.equal(weeklyModelReference(x).state,'UNAVAILABLE');
});

test('timeline strip is intentionally absent: no committed history reaches the page',()=>{
 assert.doesNotMatch(cycleMapMarkup,/timeline|history/i);
});

function matrixFor(x){
 return kompasHorizonStatusRows({compass:x.compass,view:x.view,lang:'en',now:Date.parse(NOW)});
}
test('Forward Path row restates 1–3 d and 5–7 d with the issue time, or UNAVAILABLE with a reason',()=>{
 const x=fixture(),row=forwardEdgeRow({matrix:matrixFor(x),compass:x.compass,lang:'en'});
 assert.equal(row.state,'AVAILABLE');
 assert.equal(row.value,'1–3 d: Falling · 5–7 d: Mixed');
 assert.match(row.meta,/^Compass issued 23 Oct, 17:05 UTC$/);
 for(const matrix of [null,{},{rows:[]},{...matrixFor(x),officialSourceCurrent:false}]){
  const r=forwardEdgeRow({matrix,compass:x.compass,lang:'en'});
  assert.equal(r.state,'UNAVAILABLE');assert.equal(r.value,'Unavailable');assert.ok(r.meta.length>10);
 }
 const stale=fixture();stale.view.compass.state='EXPIRED';
 assert.equal(forwardEdgeRow({matrix:matrixFor(stale),compass:stale.compass,lang:'en'}).state,'UNAVAILABLE');
 const bad=fixture();bad.compass.horizons.NEXT_1_3D.expected_direction='MOON';bad.compass.horizons.NEXT_5_7D.expected_direction='75%';
 assert.equal(forwardEdgeRow({matrix:matrixFor(bad),compass:bad.compass,lang:'en'}).state,'UNAVAILABLE');
});

test('Pullback row: inherited is previous and not renewed; current needs a source stage',()=>{
 const compass={issued_at_utc:'2026-10-23T17:05:30Z',full_stack:{truth_banner:{inherited:true}}};
 const truth={state:'FRESH',inherited:true,prior:{ordinal:3,public_issue_number:28,issued_date_utc:'2026-10-05'}};
 const prev=pullbackEdgeRow({pro:{severity:3,riskLabel:'Elevated'},truth,compass,lang:'en'});
 assert.equal(prev.state,'PREVIOUS');assert.equal(prev.value,'Previous stage 3/5 · not renewed');
 assert.equal(prev.meta,'From CN #28 · 5 Oct 2026');
 assert.doesNotMatch(prev.value,/Elevated/);
 for(const t of [{...truth,state:'STALE'},{...truth,prior:null},{...truth,prior:{...truth.prior,ordinal:7}},null])
  assert.equal(pullbackEdgeRow({pro:{severity:3,riskLabel:'Elevated'},truth:t,compass,lang:'en'}).state,'UNAVAILABLE');
 const current={issued_at_utc:'2026-10-23T17:05:30Z',full_stack:{truth_banner:{inherited:false}}};
 const now=pullbackEdgeRow({pro:{severity:2,riskLabel:'Building'},truth:{state:'FRESH'},compass:current,lang:'en'});
 assert.equal(now.state,'AVAILABLE');assert.equal(now.value,'2/5 · Building');assert.match(now.meta,/17:05 UTC/);
 for(const pro of [null,{severity:null,riskLabel:'Unavailable'},{severity:6,riskLabel:'x'},{severity:'3',riskLabel:'x'}]){
  const r=pullbackEdgeRow({pro,compass:current,lang:'da'});
  assert.equal(r.state,'UNAVAILABLE');assert.equal(r.value,'Utilgængelig');assert.match(r.meta,/pullback-vurdering/);
 }
});

test('Pullback row: a stale carry leads with the last renewal date, a recent carry stays previous, missing is unavailable',()=>{
 const compass={issued_at_utc:'2026-12-02T06:20:02Z',full_stack:{truth_banner:{inherited:true}}};
 const prior={ordinal:3,public_issue_number:32,issued_date_utc:'2026-11-02'};
 const pro={severity:null,riskLabel:'Tidligere risikovurdering, ikke fornyet'};
 const renewal={state:'STALE',last_renewed_utc:'2026-11-02',public_issue_number:32,age_days:30,max_age_days:14};
 const stale=pullbackEdgeRow({pro,compass,lang:'da',truth:{state:'FRESH',inherited:true,prior,renewal}});
 assert.equal(stale.state,'STALE');
 assert.equal(stale.value,'Ikke opdateret siden 2. nov. 2026');
 assert.equal(stale.meta,'Seneste vurdering: trin 3/5 i CN #32 · 30 dage gammel');
 assert.doesNotMatch(stale.value,/[1-5]\/5/,'the old stage is never the headline value');
 const en=pullbackEdgeRow({pro,compass,lang:'en',truth:{state:'FRESH',inherited:true,prior,renewal}});
 assert.equal(en.value,'Not updated since 2 Nov 2026');assert.equal(en.meta,'Last assessment: stage 3/5 in CN #32 · 30 days old');
 // Expired Compass or unverifiable stage: the build-verified renewal date stays, the stage does not.
 for(const truth of [{state:'STALE',inherited:true,prior,renewal},{state:'FRESH',inherited:true,prior:null,renewal},
   {state:'FRESH',inherited:true,prior:{...prior,ordinal:7},renewal},{state:'FRESH',inherited:true,prior:{...prior,public_issue_number:31},renewal}]){
  const r=pullbackEdgeRow({pro,compass,lang:'da',truth});
  assert.equal(r.state,'STALE');assert.equal(r.value,'Ikke opdateret siden 2. nov. 2026');
  assert.equal(r.meta,'Seneste vurdering: CN #32 · 30 dage gammel');assert.doesNotMatch(r.value+r.meta,/[1-5]\/5/);
 }
 const recent=pullbackEdgeRow({pro,compass,lang:'da',truth:{state:'FRESH',inherited:true,prior:{...prior,issued_date_utc:'2026-11-23'},
  renewal:{...renewal,state:'RECENT',last_renewed_utc:'2026-11-23',age_days:9}}});
 assert.equal(recent.state,'PREVIOUS');assert.equal(recent.value,'Tidligere trin 3/5 · ikke fornyet');
 // Missing or malformed: no date, no stage, no guess.
 for(const truth of [null,{state:'FRESH',inherited:true,prior:null,renewal:null},{state:'STALE',inherited:true,prior,renewal:null},
   {state:'FRESH',inherited:false,prior,renewal},{state:'FRESH',inherited:true,prior:null,renewal:{...renewal,last_renewed_utc:'not-a-date'}},
   {state:'FRESH',inherited:true,prior:null,renewal:{...renewal,age_days:'30'}},{state:'FRESH',inherited:true,prior:null,renewal:{state:'STALE',age_days:30}},
   {state:'STALE',inherited:true,prior,renewal:{...renewal,state:'RECENT',age_days:9}}]){
  const r=pullbackEdgeRow({pro,compass,lang:'da',truth});
  assert.equal(r.state,'UNAVAILABLE');assert.equal(r.value,'Utilgængelig');assert.doesNotMatch(r.value+r.meta,/[1-5]\/5|nov\./);
 }
});

test('participation rows: missing observation shows UNAVAILABLE for leadership and breadth',()=>{
 const none=participationEdgeRows({participation:null,lang:'en'});
 assert.equal(none.leadership.state,'UNAVAILABLE');assert.equal(none.breadth.state,'UNAVAILABLE');
 assert.equal(none.breadth.value,'Unavailable');assert.match(none.breadth.meta,/No valid 24-hour observation/);
 const b={state:'OBSERVED_PROXY',advancing:'MINORITY'};
 const some=participationEdgeRows({lang:'en',participation:{relative_leader:'ETH',observed_at_utc:'2026-10-23T08:00:00Z',
  buckets:{LARGE_ALT_PROXY:b,MID_ALT_PROXY:{...b,advancing:'MAJORITY'},SMALL_ALT_PROXY:{state:'UNAVAILABLE'}}}});
 assert.equal(some.leadership.value,'ETH leads.');assert.equal(some.leadership.meta,'Observed 23 Oct, 08:00 UTC');
 assert.equal(some.breadth.value,'Large: minority advancing · Mid: majority advancing · Top-100 tail: unavailable');
 const empty=participationEdgeRows({lang:'en',participation:{relative_leader:'BTC',observed_at_utc:'2026-10-23T08:00:00Z',buckets:{}}});
 assert.equal(empty.leadership.state,'AVAILABLE');assert.equal(empty.breadth.state,'UNAVAILABLE');
 assert.equal(participationEdgeRows({participation:{relative_leader:'ETH',observed_at_utc:'garbage'}}).leadership.state,'UNAVAILABLE');
});

test('renderCycleEdge writes state, value and reason into the existing summary rows',()=>{
 const doc=fakeDoc(),x=fixture();
 renderCycleEdge(doc,{matrix:null,pro:null,truth:null,compass:x.compass,lang:'da'});
 for(const k of ['forward','pullback']){
  assert.equal(doc.nodes.get('cn-map-edge-'+k).dataset.state,'UNAVAILABLE');
  assert.equal(doc.nodes.get('cn-map-edge-'+k+'-value').textContent,'Utilgængelig');
  assert.ok(doc.nodes.get('cn-map-edge-'+k+'-meta').textContent.length>10);
 }
 renderCycleEdge(doc,{matrix:matrixFor(x),pro:{severity:2,riskLabel:'Opbygning'},truth:{state:'FRESH'},compass:x.compass,lang:'da'});
 assert.equal(doc.nodes.get('cn-map-edge-forward').dataset.state,'AVAILABLE');
 assert.equal(doc.nodes.get('cn-map-edge-pullback-value').textContent,'2/5 · Opbygning');
});

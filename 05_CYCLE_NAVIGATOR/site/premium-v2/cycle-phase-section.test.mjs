import test from 'node:test';
import assert from 'node:assert/strict';
import {cyclePhaseSectionModel,renderCyclePhaseSection} from './cycle-phase-section.mjs';
import {cycleLadderDisplay,pathModel} from '../vnext-live/premium-experience.mjs';
import {inspectOfficialPublicFeeds} from '../vnext-live/official-feed-parity.mjs';

// Shape of the public /data/latest.json on 2026-12-02 (CN #36 / W49, phase UNAVAILABLE).
const latest=(phase='UNAVAILABLE')=>({package:{market_cycle_context:phase===null?{}:{current_phase:phase}},
 public_series:{current_public_projection:{public_issue_number:36,forecast_week:'2026-W49'}}});

function el(className=''){
 return {className,dataset:{},textContent:'',children:[],parent:null,
  append(...nodes){for(const n of nodes){n.parent=this;this.children.push(n)}},
  replaceChildren(...nodes){this.children=[];this.append(...nodes)},
  querySelector(sel){return this.children.find(c=>'.'+c.className===sel)||null},
  closest(sel){let n=this.parent;while(n&&'.'+n.className!==sel)n=n.parent;return n||null}};
}
// The DOM the PATH runtime leaves behind: either one explanation row or ten phase nodes.
function page(ladderState,{nodes=0,empty='Aktuel cyklusfase og altseason-timing er utilgængelig. Afventer verificeret kilde.'}={}){
 const view=el('view'),section=el('path-cycle-section'),rail=el('path-route');
 view.dataset.cycleLadderState=ladderState;section.append(rail);
 if(nodes)for(let i=0;i<nodes;i++){const n=el('path-node');n.textContent='phase '+(i+1);rail.append(n)}
 else if(empty!==null){const row=el('path-empty');row.textContent=empty;rail.append(row)}
 const ids={'official-path-view':view,'premium-path-rail':rail};
 return {view,section,rail,getElementById:id=>ids[id]||null,createElement:()=>el()};
}

test('no phase source: section 02 collapses to one honest line that names the weekly issue',()=>{
 const m=cyclePhaseSectionModel({ladderState:'UNAVAILABLE',latest:latest(),lang:'da'});
 assert.deepEqual({state:m.state,collapsed:m.collapsed,reason:m.reason},
  {state:'NO_PHASE_SOURCE',collapsed:true,reason:'WEEKLY_ISSUE_STATES_NO_PHASE'});
 assert.equal(m.line,'Cyklusfase: ingen kilde udsteder den endnu (CN #36 · 2026-W49 angiver ingen). De ti trin vises kun, når siden kan bekræfte en ugereference.');
 assert.equal(cyclePhaseSectionModel({ladderState:'UNAVAILABLE',latest:latest(),lang:'en'}).line,
  'Cycle phase: no source issues one yet (CN #36 · 2026-W49 states none). The ten steps are shown only when the page can confirm a weekly reference.');
 const doc=page('UNAVAILABLE');
 renderCyclePhaseSection(doc,{latest:latest(),lang:'da'});
 assert.equal(doc.section.dataset.phaseSource,'NO_PHASE_SOURCE');
 assert.equal(doc.section.dataset.phaseReason,'WEEKLY_ISSUE_STATES_NO_PHASE');
 assert.equal(doc.rail.children.length,1,'still exactly one explanation row');
 assert.equal(doc.rail.children[0].className,'path-empty');
 assert.equal(doc.rail.children[0].textContent,m.line);
});

test('phase source present: the full ten-step section is left exactly as the runtime painted it',()=>{
 const m=cyclePhaseSectionModel({ladderState:'REFERENCE',latest:latest('ROTATION'),lang:'da'});
 assert.deepEqual(m,{state:'PHASE_SOURCED',collapsed:false,reason:null,line:null});
 const doc=page('REFERENCE',{nodes:10});
 doc.section.dataset.phaseReason='WEEKLY_ISSUE_STATES_NO_PHASE'; // left over from an earlier paint
 renderCyclePhaseSection(doc,{latest:latest('ROTATION'),lang:'da'});
 assert.equal(doc.section.dataset.phaseSource,'PHASE_SOURCED');
 assert.equal('phaseReason' in doc.section.dataset,false);
 assert.equal(doc.rail.children.length,10);
 assert.deepEqual(doc.rail.children.map(n=>n.textContent),Array.from({length:10},(_,i)=>'phase '+(i+1)));
});

test('a source returning later re-opens the section, and losing it collapses again',()=>{
 const doc=page('UNAVAILABLE');
 renderCyclePhaseSection(doc,{latest:latest(),lang:'da'});
 assert.equal(doc.section.dataset.phaseSource,'NO_PHASE_SOURCE');
 doc.view.dataset.cycleLadderState='REFERENCE';
 doc.rail.replaceChildren(...Array.from({length:10},()=>el('path-node')));
 renderCyclePhaseSection(doc,{latest:latest('ROTATION'),lang:'da'});
 assert.equal(doc.section.dataset.phaseSource,'PHASE_SOURCED');
 assert.equal(doc.rail.children.length,10);
 doc.view.dataset.cycleLadderState='UNAVAILABLE';
 doc.rail.replaceChildren();
 renderCyclePhaseSection(doc,{latest:latest(),lang:'en'});
 assert.equal(doc.rail.children.length,1);assert.match(doc.rail.children[0].textContent,/^Cycle phase: no source issues one yet/);
});

test('never states or derives a phase: unadmitted and missing sources each get their own reason',()=>{
 const stated=cyclePhaseSectionModel({ladderState:'UNAVAILABLE',latest:latest('BROAD_ALTSEASON'),lang:'da'});
 assert.equal(stated.reason,'NO_ROUTE_REFERENCE');assert.equal(stated.collapsed,true);
 assert.equal(stated.line,'Cyklusfase: siden kan ikke bekræfte en ugereference, så de ti trin vises ikke.');
 assert.equal(cyclePhaseSectionModel({ladderState:'UNAVAILABLE',latest:latest('BROAD_ALTSEASON'),lang:'en'}).line,
  'Cycle phase: the page cannot confirm a weekly reference, so the ten steps are not shown.');
 assert.doesNotMatch(stated.line,/BROAD|ALTSEASON|altseason/i);
 for(const input of [{},{latest:null},{latest:{}},{latest:latest(null)},{latest:{package:{market_cycle_context:{current_phase:7}}}},
   {ladderState:undefined,latest:latest(null)},{ladderState:'reference',latest:latest(null)}]){
  const m=cyclePhaseSectionModel(input);
  assert.equal(m.collapsed,true);assert.equal(m.reason,'WEEKLY_ISSUE_UNAVAILABLE');assert.match(m.line,/^Cyklusfase: ugeudgaven er ikke tilgængelig/);
 }
 // Without a valid issue and week the line still reads correctly and names nothing.
 const bare={package:{market_cycle_context:{current_phase:'UNAVAILABLE'}},public_series:{current_public_projection:{public_issue_number:'36',forecast_week:'W49'}}};
 assert.equal(cyclePhaseSectionModel({ladderState:'UNAVAILABLE',latest:bare}).line,
  'Cyklusfase: ingen kilde udsteder den endnu. De ti trin vises kun, når siden kan bekræfte en ugereference.');
});

test('fails open on incomplete DOM and repairs a rail without an explanation row',()=>{
 assert.equal(renderCyclePhaseSection({getElementById:()=>null},{latest:latest()}),null);
 const orphan=el('path-route');
 assert.equal(renderCyclePhaseSection({getElementById:id=>id==='official-path-view'?el('view'):id==='premium-path-rail'?orphan:null},{latest:latest()}),null);
 const doc=page('UNAVAILABLE',{empty:null});
 renderCyclePhaseSection(doc,{latest:latest(),lang:'da'});
 assert.equal(doc.rail.children.length,1);assert.equal(doc.rail.children[0].className,'path-empty');
});

test('the ladder state this module follows is the one the PATH runtime computes',()=>{
 const phases=kind=>Array.from({length:10},(_,i)=>({key:'P'+i,label:'p',kind:i===2?kind:'neutral'}));
 const state=path=>cycleLadderDisplay(path,'da').collapsed?'UNAVAILABLE':'REFERENCE';
 assert.equal(state({eligible:false,phases:[]}),'UNAVAILABLE');
 assert.equal(state({eligible:true,phases:phases('neutral')}),'UNAVAILABLE');
 assert.equal(state({eligible:true,phases:phases('reference')}),'REFERENCE');
 assert.equal(cyclePhaseSectionModel({ladderState:state({eligible:true,phases:phases('reference')}),latest:latest('ROTATION')}).collapsed,false);
 assert.equal(cyclePhaseSectionModel({ladderState:state({eligible:true,phases:phases('neutral')}),latest:latest()}).collapsed,true);
});

// Full chain, as on the root page: public feeds -> PATH runtime -> ladder state -> section 02.
// Fresh, aligned weekly issue and Compass at 2026-12-02 (CN #36 / W49). Only the weekly
// market_state text and market_cycle_context.current_phase vary.
const NEUTRAL_STATE='Completed W48 was a mixed week with no clear leader.';
const BTC_LED_STATE='Completed W48 was a BTC-led USD advance.';
function feeds({phase='UNAVAILABLE',marketState=NEUTRAL_STATE,btcStatus='Led the W48 USD advance.'}={}){
 const now=Date.parse('2026-12-02T08:00:00Z'),min=60000,at=ms=>new Date(ms).toISOString();
 const week='2026-W49';
 const latest={schema:'CN_PUBLIC_SNAPSHOT_V2',generated_at:at(now-5*min),
  pointer:{iso_year:2026,iso_week:49,issue_number:37,status:'OK'},
  package:{issue_number:37,status:'OK',market_state:marketState,
   market_cycle_context:{current_phase:phase,next_gate:'Source gate'},
   rotation_ladder:[{segment:'BTC',status:btcStatus},{segment:'ETH',status:'Held allocation.'}],
   altseason_countdown:[{phase:'ETH-relative stabilization',window:'2-3 weeks'}],
   forecast_freeze:{btc_range_low:77000,btc_range_high:86500,eth_range_low:2150,eth_range_high:2600}},
  public_series:{contract:'CN_PUBLIC_SERIES_INDEX_v1',current_public_projection:{public_issue_number:36,forecast_week:week}}};
 const compass={contract:'PUBLIC_COMPASS_PROJECTION_v1',data_status:'OK',compass_id:'CMP-PHASE-SECTION',
  issued_at_utc:at(now-10*min),action_now:'HOLD_WAIT',
  weekly_context:{status:'ALIGNED',forecast_week:week,public_issue_number:36},
  full_stack:{official_freshness:{contract:'OFFICIAL_COMPASS_SOURCE_FRESHNESS_READBACK_v1',
   status:'VERIFIED_OWNER_POLICY',semantics:'SOURCE_FRESHNESS_EXPIRY_NOT_FORECAST_ETA',
   source_asof_utc:at(now-15*min),valid_until_utc:at(now+60*min)}},
  protection_tracker:{pullback_risk_state:'ELEVATED',distribution_risk:'UNKNOWN',reentry_state:'INACTIVE'},
  sell_assessment:{state:'NONE'},
  capitalization_ladder:['BTC','ETH','LARGE_CAPS','MID_CAPS','SMALL_CAPS','MICROCAPS','MEMES'].map(segment=>({segment,status:'WAIT',action:'WAIT'}))};
 const view=inspectOfficialPublicFeeds(latest,compass,{nowUtc:at(now)});
 const ladderState=cycleLadderDisplay(pathModel(view,'da'),'da').collapsed?'UNAVAILABLE':'REFERENCE';
 return {latest,view,ladderState};
}

test('phase issued but no weekly reference: the rail stays shut and the copy promises nothing current_phase cannot deliver',()=>{
 // The fixture is live: fresh, aligned, PATH source-bound. Only the reference is missing.
 const base=feeds();
 assert.equal(base.view.compass.state,'FRESH');assert.equal(base.view.compass.permit_path_live_gates,true);
 assert.equal(base.view.path.state,'SOURCE_BOUND');assert.equal(base.ladderState,'UNAVAILABLE');
 for(const phase of ['ROTATION','PRE_ROTATION','BROAD_ALTSEASON','DISTRIBUTION']){
  const x=feeds({phase});
  assert.equal(x.ladderState,'UNAVAILABLE',phase+': a stated current_phase does not open the ten-step rail');
  for(const lang of ['da','en']){
   const m=cyclePhaseSectionModel({ladderState:x.ladderState,latest:x.latest,lang});
   assert.equal(m.collapsed,true);assert.equal(m.reason,'NO_ROUTE_REFERENCE');
   assert.equal(m.line,lang==='en'?'Cycle phase: the page cannot confirm a weekly reference, so the ten steps are not shown.':
    'Cyklusfase: siden kan ikke bekræfte en ugereference, så de ti trin vises ikke.');
  }
 }
 // No collapsed line may promise that stating a phase brings the steps back.
 for(const x of [feeds(),feeds({phase:'ROTATION'})])for(const lang of ['da','en']){
  const {line}=cyclePhaseSectionModel({ladderState:x.ladderState,latest:x.latest,lang});
  assert.doesNotMatch(line,/angiver en fase|states a phase|kan ikke bekræftes lige nu|cannot be verified right now/);
  assert.match(line,lang==='en'?/confirm a weekly reference/:/bekræfte en ugereference/);
 }
});

test('the rail opens on a confirmed weekly reference whatever current_phase says, and the section follows it',()=>{
 for(const phase of ['UNAVAILABLE','ROTATION']){
  const x=feeds({phase,marketState:BTC_LED_STATE});
  assert.equal(x.ladderState,'REFERENCE',phase);
  assert.deepEqual(cyclePhaseSectionModel({ladderState:x.ladderState,latest:x.latest}),
   {state:'PHASE_SOURCED',collapsed:false,reason:null,line:null});
 }
 // A negated or unaligned reference keeps it shut, again independent of current_phase.
 assert.equal(feeds({phase:'ROTATION',marketState:'Completed W48 was not a BTC-led advance.'}).ladderState,'UNAVAILABLE');
 assert.equal(feeds({phase:'ROTATION',marketState:BTC_LED_STATE,btcStatus:'Lagged ETH.'}).ladderState,'UNAVAILABLE');
});

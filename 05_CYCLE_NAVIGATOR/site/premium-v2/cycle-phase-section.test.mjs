import test from 'node:test';
import assert from 'node:assert/strict';
import {cyclePhaseSectionModel,renderCyclePhaseSection} from './cycle-phase-section.mjs';
import {cycleLadderDisplay} from '../vnext-live/premium-experience.mjs';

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
 assert.equal(m.line,'Cyklusfase: ingen kilde udsteder den endnu (CN #36 · 2026-W49 angiver ingen). De ti trin vises, når ugeudgaven angiver en fase.');
 assert.equal(cyclePhaseSectionModel({ladderState:'UNAVAILABLE',latest:latest(),lang:'en'}).line,
  'Cycle phase: no source issues one yet (CN #36 · 2026-W49 states none). The ten steps appear once the weekly issue states a phase.');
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
 assert.equal(stated.reason,'PHASE_NOT_VERIFIED');assert.equal(stated.collapsed,true);
 assert.doesNotMatch(stated.line,/BROAD|ALTSEASON|altseason/i);
 for(const input of [{},{latest:null},{latest:{}},{latest:latest(null)},{latest:{package:{market_cycle_context:{current_phase:7}}}},
   {ladderState:undefined,latest:latest(null)},{ladderState:'reference',latest:latest(null)}]){
  const m=cyclePhaseSectionModel(input);
  assert.equal(m.collapsed,true);assert.equal(m.reason,'WEEKLY_ISSUE_UNAVAILABLE');assert.match(m.line,/^Cyklusfase: ugeudgaven er ikke tilgængelig/);
 }
 // Without a valid issue and week the line still reads correctly and names nothing.
 const bare={package:{market_cycle_context:{current_phase:'UNAVAILABLE'}},public_series:{current_public_projection:{public_issue_number:'36',forecast_week:'W49'}}};
 assert.equal(cyclePhaseSectionModel({ladderState:'UNAVAILABLE',latest:bare}).line,
  'Cyklusfase: ingen kilde udsteder den endnu. De ti trin vises, når ugeudgaven angiver en fase.');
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

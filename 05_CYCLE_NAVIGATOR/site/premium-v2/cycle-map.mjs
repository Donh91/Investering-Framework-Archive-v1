import {cycleParticipationMarkup,readCycleParticipation} from '../cycle-participation.mjs';
import {PATH_PHASES} from '../vnext-live/official-path.mjs';
import {readOfficialCompassPath} from './compass/official-compass-path.mjs';
import {participationEdgeRows,renderEdgeRow,utcLabel} from './cycle-edge-summary.mjs';

const rotationLadder=[
 ['BTC','BTC'],['ETH','ETH'],['Store','Large caps','LARGE_ALT_PROXY'],
 ['Mellem','Mid caps','MID_ALT_PROXY'],['Små','Small caps','SMALL_ALT_PROXY'],
 ['Mikroaktiver','Microcaps'],['Memes','Memes'],['Distribution','Distribution'],
 ['Beskyttelse','Protection'],['Genindtræden','Re-entry']
];
const tr=(lang,da,en)=>lang==='en'?en:da;
function asOf(pkg,latest){
 const n=pkg?.generated_unix;
 if(!Number.isInteger(n)||n<=0||n>8640000000000)return null;
 const ms=n*1000, delivery=Date.parse(latest?.generated_at||'');
 if(!Number.isFinite(delivery)||ms>delivery)return null;
 return new Date(ms).toISOString();
}
export function cycleMapModel({view,latest,compass,nowUtc}={}){
 const pkg=latest?.package,stamp=asOf(pkg,latest);
 const aligned=view?.delivery_health==='FRESH'&&['OK','DEGRADED'].includes(view?.weekly?.state)&&
  view.weekly.public_issue_number===latest?.public_series?.current_public_projection?.public_issue_number&&
  view.weekly.forecast_week===latest?.public_series?.current_public_projection?.forecast_week&&
  view.weekly.machine_issue_number===pkg?.issue_number&&!!stamp;
 const live=view?.live_observation,c=view?.compass;
 const observation=view?.delivery_health==='FRESH'&&!!live?.compass_id&&live.semantics==='OBSERVED_MOMENTUM_NOT_CYCLE_OR_FORECAST'&&
  live.authority==='PRESENTATION_ONLY'&&live.compass_id===c?.compass_id&&
  typeof live.observation_open_utc==='string'&&Number.isFinite(Date.parse(live.observation_open_utc))&&
  ['BULLISH','BEARISH','MIXED','NEUTRAL','SIDEWAYS'].includes(live.direction)?live:null;
 // Weekly phases and PATH references are retained on PATH. The native
 // participation owner does not issue a live phase or confirm transmission.
 const participation=readCycleParticipation(latest,compass,{nowUtc});
 return {phase:null,rotation:null,observation,participation,asOf:aligned?stamp:null,
  weeklyHealth:aligned?view.weekly.state:'UNAVAILABLE',confidence:'UNQUANTIFIED',
  evidence:'HYPOTHESIS',authority:'PRESENTATION_ONLY'};
}
/**
 * Weekly model reference (#2405: "weekly PATH reference / historical model
 * context"). Reuses readOfficialCompassPath for the exact weekly join and the
 * Official expiry, plus the cycle map's own delivery/issue alignment. It is a
 * hollow DASHED marker only. It is never the solid current-phase marker,
 * which still requires a qualified live phase issuer that does not exist.
 */
export function weeklyModelReference({view,latest,compass,nowUtc,lang='da'}={}){
 const t=(da,en)=>tr(lang,da,en);
 const now=typeof nowUtc==='string'?nowUtc:new Date().toISOString();
 const off=(reason,detail)=>({state:'UNAVAILABLE',reason,index:-1,
  text:t('Ugens modelreference utilgængelig','Weekly model reference unavailable'),detail});
 let path;
 try{path=readOfficialCompassPath(compass,latest,{now_utc:now})}catch{path=null}
 if(!path||path.status==='UNAVAILABLE')return off(path?.reason||'SOURCE_UNAVAILABLE',t('Kilden mangler eller er ugyldig. Ingen markør.','Source missing or invalid. No marker.'));
 if(path.status!=='SOURCE_CURRENT')return off('SOURCE_EXPIRED',t('Kompas-kilden er udløbet. Ingen markør.','The Compass source has expired. No marker.'));
 const projection=latest?.public_series?.current_public_projection;
 const week=projection?.forecast_week,issue=projection?.public_issue_number;
 if(path.path_weekly_alignment!=='ALIGNED'||!cycleMapModel({view,latest,compass,nowUtc:now}).asOf||
    typeof week!=='string'||!/^20\d{2}-W(?:0[1-9]|[1-4][0-9]|5[0-3])$/.test(week)||!Number.isInteger(issue))
  return off('WEEK_NOT_ALIGNED',t('Ugekilden passer ikke til denne uge. Ingen markør.','The weekly source does not match this week. No marker.'));
 const index=path.path_reference_kind==='FROZEN_WEEK_REFERENCE'?path.path_phases.indexOf(path.path_current_phase):-1;
 const source='CN #'+issue+' · '+week;
 if(index<0||index>=PATH_PHASES.length)return {state:'NO_PHASE',reason:'NO_SUPPORTED_PHASE',index:-1,week,issue,
  text:t('Ugens modelreference: ingen gyldig fase angivet','Weekly model reference: no valid phase stated'),
  detail:t(source+' · derfor ingen markør.',source+' · so no marker is drawn.')};
 const name=PATH_PHASES[index][lang==='en'?1:2];
 return {state:'SHOWN',reason:null,index,week,issue,phaseKey:PATH_PHASES[index][0],
  tag:week.slice(5),
  text:t('Ugens modelreference · '+week.slice(5)+': '+name,'Weekly model reference · '+week.slice(5)+': '+name),
  detail:t('Ikke bekræftet live fase · '+source,'Not a confirmed live phase · '+source)};
}
// Schematic geometry for the ten canonical PATH phases. Presentation only:
// equal spacing is NOT a duration, and the curve height is NOT a price.
const PHASE_X=PATH_PHASES.map((_,i)=>28+i*32);
const PHASE_Y=Object.freeze([104,96,84,68,52,38,30,44,78,104]);
const BASELINE=116,BAND_SPLIT=(PHASE_X[6]+PHASE_X[7])/2;
function curvePath(){
 // Catmull-Rom through the phase points, written as cubic Bezier segments.
 const pt=i=>[PHASE_X[Math.max(0,Math.min(9,i))],PHASE_Y[Math.max(0,Math.min(9,i))]];
 let d='M'+pt(0).join(' ');
 for(let i=0;i<9;i++){
  const [x0,y0]=pt(i-1),[x1,y1]=pt(i),[x2,y2]=pt(i+1),[x3,y3]=pt(i+2);
  const c=n=>Math.round(n*10)/10;
  d+=' C'+c(x1+(x2-x0)/6)+' '+c(y1+(y2-y0)/6)+' '+c(x2-(x3-x1)/6)+' '+c(y2-(y3-y1)/6)+' '+x2+' '+y2;
 }
 return d;
}
export const CYCLE_MAP_GEOMETRY=Object.freeze({x:PHASE_X,y:PHASE_Y,baseline:BASELINE});
const phaseTicks=PHASE_X.map(x=>'M'+x+' '+BASELINE+'V'+(BASELINE+4)).join(' ');
const phaseNumbers=PHASE_X.map((x,i)=>'<text x="'+x+'" y="'+(BASELINE+16)+'">'+(i+1)+'</text>').join('');
const phaseLegend=PATH_PHASES.map(([key],i)=>'<li id="cn-map-phase-'+i+'" data-phase-key="'+key+'"><span class="cn-map-phase-no" aria-hidden="true">'+(i+1)+'</span><span class="cn-map-phase-name"></span><span class="cn-map-phase-tag" hidden></span></li>').join('');
export const cycleMapMarkup=`<section class="cn-cycle-map" id="cn-cycle-map" data-contract="CN_WHERE_ARE_WE_MAP_v1" data-reference="HIDDEN" aria-labelledby="cn-map-title">
 <header><h3 id="cn-map-title">Markedscyklus</h3><p id="cn-map-phase-text">Aktuel fase ikke dokumenteret.</p></header>
 <div class="cn-map-figure">
 <p class="cn-map-caption" id="cn-map-model-label">Cyklusmodel · skematisk</p>
 <svg viewBox="0 0 340 140" aria-hidden="true" focusable="false" class="cn-map-wave">
  <rect class="cn-map-bull" x="12" y="14" width="${BAND_SPLIT-12}" height="${BASELINE-14}" rx="3"/><rect class="cn-map-bear" x="${BAND_SPLIT}" y="14" width="${328-BAND_SPLIT}" height="${BASELINE-14}" rx="3"/>
  <g class="cn-map-label cn-map-band-label"><text x="18" y="27">BULL</text><text x="${BAND_SPLIT+6}" y="27">BEAR</text></g>
  <path class="cn-map-engrave" d="M12 ${BASELINE}H328 ${phaseTicks}"/>
  <path class="cn-map-path" d="${curvePath()}"/>
  <g class="cn-map-label cn-map-phase-numbers" text-anchor="middle">${phaseNumbers}</g>
  <g id="cn-map-reference" class="cn-map-reference" transform="translate(0 0)" hidden>
   <path class="cn-map-reference-line" d="M0 14V${BASELINE}"/>
   <circle id="cn-map-reference-ring" class="cn-map-reference-ring" cx="0" cy="0" r="6"/>
   <text id="cn-map-reference-tag" class="cn-map-reference-tag" x="0" y="10" text-anchor="middle"></text>
  </g>
  <circle id="cn-map-phase-dot" class="cn-map-dot" cx="0" cy="0" r="5" hidden/>
 </svg>
 <p class="cn-map-reference-note" id="cn-map-reference-note" data-state="UNAVAILABLE"><span class="cn-map-reference-swatch" aria-hidden="true"></span><span class="cn-map-reference-copy"><span id="cn-map-reference-text">Ugens modelreference utilgængelig</span> <small id="cn-map-reference-detail"></small></span></p>
 <ol class="cn-map-phases" id="cn-map-phases" aria-label="PATH-faser i fast rækkefølge">${phaseLegend}</ol>
 </div>
 <section class="cn-map-analysis" aria-labelledby="cn-map-analysis-title">
 <h4 id="cn-map-analysis-title">Markedet lige nu</h4>
 <dl class="cn-map-edge" id="cn-map-edge">
  <div class="cn-map-edge-row" id="cn-map-edge-forward" data-state="UNAVAILABLE"><dt id="cn-map-edge-forward-label">Forward Path</dt><dd class="cn-map-edge-value" id="cn-map-edge-forward-value">Utilgængelig</dd><dd class="cn-map-edge-meta" id="cn-map-edge-forward-meta"></dd></div>
  <div class="cn-map-edge-row" id="cn-map-edge-pullback" data-state="UNAVAILABLE"><dt id="cn-map-edge-pullback-label">Pullback-radar</dt><dd class="cn-map-edge-value" id="cn-map-edge-pullback-value">Utilgængelig</dd><dd class="cn-map-edge-meta" id="cn-map-edge-pullback-meta"></dd></div>
  <div class="cn-map-edge-row cn-map-leadership" id="cn-map-edge-leadership" data-state="UNAVAILABLE"><dt id="cn-map-leader-title">Relativ styrke · 24 t.</dt><dd class="cn-map-edge-value"><span id="cn-map-leader-summary">Måling utilgængelig.</span>
  <svg viewBox="0 0 100 36" aria-hidden="true" focusable="false" class="cn-map-rotation">
   <path class="cn-map-engrave" d="M20 14H80 M20 9V19 M80 9V19"/>
   <g class="cn-map-label" text-anchor="middle"><text x="20" y="31">BTC</text><text x="80" y="31">ETH</text></g>
   <circle id="cn-map-rotation-dot" class="cn-map-dot" cx="0" cy="14" r="5" hidden/>
   <path id="cn-map-leadership-marker" class="cn-map-dot" d="M-7 2H7L0 13Z" transform="translate(0 0)" hidden/>
  </svg></dd><dd class="cn-map-edge-meta" id="cn-map-edge-leadership-meta"></dd></div>
  <div class="cn-map-edge-row" id="cn-map-edge-breadth" data-state="UNAVAILABLE"><dt id="cn-map-edge-breadth-label">Bredde</dt><dd class="cn-map-edge-value" id="cn-map-breadth-summary">Utilgængelig</dd><dd class="cn-map-edge-meta" id="cn-map-edge-breadth-meta"></dd></div>
 </dl>
 <p id="cn-map-rotation-text" class="cn-map-caption">Kapitalrotation er endnu ikke bekræftet.</p>
 </section>
 <details class="cn-map-detail-panel"><summary id="cn-map-evidence">Rotationsstige og kilder</summary>
 <h4 id="cn-map-ladder-title">Rotationsstige</h4>
 <ol id="cn-map-ladder" class="cn-map-ladder" aria-labelledby="cn-map-ladder-title"></ol>
 <p class="cn-map-caption" id="cn-map-live-observation" hidden></p>
 ${cycleParticipationMarkup}
 <p id="cn-map-facts">FACT · Afventer kilde.</p><p id="cn-map-limits">HYPOTHESIS · Ingen testet faseklassifikation.</p><a href="#premium-path-rail" id="cn-map-link">Detaljeret cyklusforløb</a>
 </details>
 </section>`;
export function renderCycleMap(doc,{view,latest,compass,nowUtc,lang='da'}={}){
 const el=id=>doc.getElementById(id),root=el('cn-cycle-map');if(!root)return;
 const m=cycleMapModel({view,latest,compass,nowUtc}), t=(da,en)=>tr(lang,da,en);
 const set=(id,v)=>{const e=el(id);if(e)e.textContent=v;};
 // The solid marker and rotation marker stay hidden: no qualified live issuer.
 el('cn-map-phase-dot')?.setAttribute('hidden','');
 el('cn-map-rotation-dot')?.setAttribute('hidden','');
 root.dataset.phase='UNAVAILABLE';
 root.dataset.rotation='UNAVAILABLE';
 set('cn-map-title',t('Markedscyklus','Market cycle'));
 set('cn-map-model-label',t('Skematisk model af de 10 PATH-faser · ikke en tidsplan eller prognose','Schematic model of the 10 PATH phases · not a schedule or forecast'));
 el('cn-map-phases')?.setAttribute('aria-label',t('PATH-faser i fast rækkefølge','PATH phases in fixed order'));
 set('cn-map-phase-text',t('Aktuel fase ikke dokumenteret.','Current phase not established.'));
 set('cn-map-analysis-title',t('Markedet lige nu','Market now'));
 set('cn-map-leader-title',t('Relativ styrke · 24 t.','Relative strength · 24h'));
 set('cn-map-edge-breadth-label',t('Bredde · top-100','Breadth · top 100'));
 const ref=weeklyModelReference({view,latest,compass,nowUtc,lang});
 root.dataset.reference=ref.state==='SHOWN'?'SHOWN':'HIDDEN';
 const marker=el('cn-map-reference'),note=el('cn-map-reference-note');
 if(marker){
  if(ref.state==='SHOWN'){
   marker.setAttribute('transform','translate('+PHASE_X[ref.index]+' 0)');
   el('cn-map-reference-ring')?.setAttribute('cy',String(PHASE_Y[ref.index]));
   set('cn-map-reference-tag',ref.tag);
   marker.removeAttribute('hidden');
  }else{
   marker.setAttribute('hidden','');marker.setAttribute('transform','translate(0 0)');
   set('cn-map-reference-tag','');
  }
 }
 if(note)note.dataset.state=ref.state;
 set('cn-map-reference-text',ref.text);
 set('cn-map-reference-detail',ref.detail);
 PATH_PHASES.forEach(([,en,da],i)=>{
  const item=el('cn-map-phase-'+i);if(!item)return;
  const name=item.querySelector?.('.cn-map-phase-name'),tag=item.querySelector?.('.cn-map-phase-tag');
  if(name)name.textContent=lang==='en'?en:da;
  const here=ref.state==='SHOWN'&&ref.index===i;
  if(here)item.dataset.reference='true';else delete item.dataset.reference;
  if(tag){tag.textContent=here?t('Ugens modelreference','Weekly model reference'):'';tag.hidden=!here;}
 });
 const o=m.observation;
 const labels={BULLISH:t('stigende','rising'),BEARISH:t('faldende','falling'),MIXED:t('blandet','mixed'),NEUTRAL:t('neutral','neutral'),SIDEWAYS:t('sideværts','sideways')};
 const edge=participationEdgeRows({participation:m.participation,lang});
 renderEdgeRow(doc,{row:edge.leadership,rowId:'cn-map-edge-leadership',valueId:'cn-map-leader-summary',metaId:'cn-map-edge-leadership-meta'});
 renderEdgeRow(doc,{row:edge.breadth,rowId:'cn-map-edge-breadth',valueId:'cn-map-breadth-summary',metaId:'cn-map-edge-breadth-meta'});
 const observed=el('cn-map-live-observation');
 if(observed){
  const relative={STRENGTHENING:t('ETH/BTC styrkes','ETH/BTC strengthening'),WEAKENING:t('ETH/BTC svækkes','ETH/BTC weakening'),MIXED:t('ETH/BTC blandet','ETH/BTC mixed'),NEUTRAL:t('ETH/BTC neutral','ETH/BTC neutral'),STABLE:t('ETH/BTC stabil','ETH/BTC stable')};
  observed.textContent=o?[t('Observeret momentum','Observed momentum')+': '+labels[o.direction],relative[o.eth_relative_state],t('Observationstime','Observation hour')+': '+(utcLabel(o.observation_open_utc,lang)||o.observation_open_utc),t('Ikke en cyklusfase eller prognose','Not a cycle phase or forecast')].filter(Boolean).join(' · '):'';
  observed.hidden=!o;
 }
 set('cn-map-rotation-text',t('Kapitalrotation er endnu ikke bekræftet.','Capital rotation unconfirmed.'));
 set('cn-map-ladder-title',t('Rotationsstige · observeret deltagelse','Rotation ladder · observed participation'));
 const ladder=el('cn-map-ladder');
 if(ladder){
  const advancing={MAJORITY:t('Flertal stiger','Majority advancing'),MINORITY:t('Mindretal stiger','Minority advancing'),HALF:t('Halvdelen stiger','Half advancing')};
  ladder.replaceChildren(...rotationLadder.map(([da,en,key])=>{
   const item=doc.createElement('li'), label=doc.createElement('strong'), detail=doc.createElement('span');
   const bucket=m.participation?.buckets[key];
   label.textContent=t(da,en);
   detail.textContent=bucket?.state==='OBSERVED_PROXY'?
    advancing[bucket.advancing]+(key==='SMALL_ALT_PROXY'?t(' · Top-100-hale',' · Top-100 tail'):''):
    t('Ingen deltagelsesmåling','No participation observation');
   item.append(label,detail);
   return item;
  }));
 }
 set('cn-map-evidence',t('Rotationsstige og kilder','Rotation ladder and sources'));
 set('cn-map-facts','FACT · '+(m.asOf?m.weeklyHealth+' · '+m.asOf:t('Kilde utilgængelig','Source unavailable')));
 set('cn-map-limits',t('HYPOTHESIS · Ugeklassifikation og rotationssekvens er ikke testet. Ingen position udledes af HOLD, pris eller en fremtidig prognose.','HYPOTHESIS · Weekly classification and rotation sequence are not tested. No position inferred from HOLD, price or a forward forecast.'));
 set('cn-map-link',t('Detaljeret cyklusforløb','Detailed cycle route'));
}

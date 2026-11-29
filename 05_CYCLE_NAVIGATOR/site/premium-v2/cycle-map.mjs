import {cycleParticipationMarkup,readCycleParticipation} from '../cycle-participation.mjs';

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
export const cycleMapMarkup=`<section class="cn-cycle-map" id="cn-cycle-map" data-contract="CN_WHERE_ARE_WE_MAP_v1" aria-labelledby="cn-map-title">
 <header><h3 id="cn-map-title">Markedscyklus</h3><p id="cn-map-phase-text">Aktuel fase ikke dokumenteret.</p></header>
 <p class="cn-map-caption" id="cn-map-model-label">Cyklusmodel · skematisk</p>
 <svg viewBox="0 0 340 140" aria-hidden="true" focusable="false" class="cn-map-wave">
  <rect class="cn-map-bull" x="12" y="16" width="158" height="96" rx="3"/><rect class="cn-map-bear" x="170" y="16" width="158" height="96" rx="3"/>
  <g class="cn-map-engrave"><path d="M20 16V112 M63 16V112 M170 16V112 M277 16V112 M320 16V112"/></g>
  <path class="cn-map-path" d="M20 100 C45 100 63 100 85 77 C96 65 100 59 111 49 C122 39 127 33 137 29 C144 26 149 24 153 24 L170 24 C227 24 250 100 320 100"/>
  <g class="cn-map-label" text-anchor="middle"><text x="91" y="12">BULL</text><text x="249" y="12">BEAR</text>
  <text id="cn-map-acc-label" x="34" y="129">Akkum.</text><text id="cn-map-exp-label" x="111" y="129">Ekspansion</text><text id="cn-map-dist-label" x="192" y="129">Distribution</text><text id="cn-map-con-label" x="282" y="129">Kontraktion</text></g>
  <circle id="cn-map-phase-dot" class="cn-map-dot" cx="0" cy="0" r="5" hidden/>
 </svg>
 <section class="cn-map-analysis" aria-labelledby="cn-map-analysis-title">
 <h4 id="cn-map-analysis-title">Markedet lige nu</h4>
 <p id="cn-map-momentum-summary">Momentum utilgængeligt.</p>
 <div class="cn-map-leadership">
 <div><strong id="cn-map-leader-title">Relativ styrke · 24 t.</strong><p id="cn-map-leader-summary">Måling utilgængelig.</p></div>
 <svg viewBox="0 0 100 36" aria-hidden="true" focusable="false" class="cn-map-rotation">
  <path class="cn-map-engrave" d="M20 14H80 M20 9V19 M80 9V19"/>
  <g class="cn-map-label" text-anchor="middle"><text x="20" y="31">BTC</text><text x="80" y="31">ETH</text></g>
  <circle id="cn-map-rotation-dot" class="cn-map-dot" cx="0" cy="14" r="5" hidden/>
  <path id="cn-map-leadership-marker" class="cn-map-dot" d="M-7 2H7L0 13Z" transform="translate(0 0)" hidden/>
 </svg>
 </div>
 <p id="cn-map-breadth-summary" hidden></p>
 <p id="cn-map-rotation-text">Kapitalrotation er endnu ikke bekræftet.</p>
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
 el('cn-map-phase-dot')?.setAttribute('hidden','');
 el('cn-map-rotation-dot')?.setAttribute('hidden','');
 root.dataset.phase='UNAVAILABLE';
 root.dataset.rotation='UNAVAILABLE';
 set('cn-map-title',t('Markedscyklus','Market cycle'));
 set('cn-map-model-label',t('Cyklusmodel · skematisk','Cycle model · schematic'));
 set('cn-map-analysis-title',t('Markedet lige nu','Market now'));
 set('cn-map-leader-title',t('Relativ styrke · 24 t.','Relative strength · 24h'));
 set('cn-map-acc-label',t('Akkum.','Accum.'));
 set('cn-map-exp-label',t('Ekspansion','Expansion'));
 set('cn-map-dist-label','Distribution');set('cn-map-con-label',t('Kontraktion','Contraction'));
 set('cn-map-phase-text',t('Aktuel fase ikke dokumenteret.','Current phase not established.'));
 const labels={BULLISH:t('stigende','rising'),BEARISH:t('faldende','falling'),MIXED:t('blandet','mixed'),NEUTRAL:t('neutral','neutral'),SIDEWAYS:t('sideværts','sideways')};
 const o=m.observation;
 set('cn-map-momentum-summary',o?
  'Momentum: '+labels[o.direction]+'.':
  t('Momentum utilgængeligt.','Momentum unavailable.'));
 const leader=m.participation?.relative_leader;
 set('cn-map-leader-summary',leader==='TIED'?t('BTC og ETH står lige.','BTC and ETH are tied.'):
  leader?t(leader+' fører.',leader+' leads.'):t('Måling utilgængelig.','Observation unavailable.'));
 const breadth=el('cn-map-breadth-summary');
 if(breadth){
  const buckets=['LARGE_ALT_PROXY','MID_ALT_PROXY','SMALL_ALT_PROXY'].map(key=>m.participation?.buckets[key]);
  const narrow=buckets.every(bucket=>bucket?.state==='OBSERVED_PROXY'&&bucket.advancing==='MINORITY');
  breadth.textContent=narrow?t('I alle tre målte grupper stiger færre end halvdelen.','In all three measured groups, fewer than half are advancing.'):'';
  breadth.hidden=!narrow;
 }
 const observed=el('cn-map-live-observation');
 if(observed){
  const relative={STRENGTHENING:t('ETH/BTC styrkes','ETH/BTC strengthening'),WEAKENING:t('ETH/BTC svækkes','ETH/BTC weakening'),MIXED:t('ETH/BTC blandet','ETH/BTC mixed'),NEUTRAL:t('ETH/BTC neutral','ETH/BTC neutral'),STABLE:t('ETH/BTC stabil','ETH/BTC stable')};
  observed.textContent=o?[t('Observeret momentum','Observed momentum')+': '+labels[o.direction],relative[o.eth_relative_state],t('Observationstime','Observation hour')+': '+o.observation_open_utc,t('Ikke en cyklusfase eller prognose','Not a cycle phase or forecast')].filter(Boolean).join(' · '):'';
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

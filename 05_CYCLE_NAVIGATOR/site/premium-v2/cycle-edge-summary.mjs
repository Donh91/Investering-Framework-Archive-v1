/**
 * CN cycle view · compact "where is the edge" summary.
 * Readback only: every row re-states an EXISTING, already-qualified source
 * that the page already renders elsewhere (Forward Path matrix, Pullback
 * Radar, 24h participation). No new numbers, probabilities or fetches.
 * A missing or unqualified source always renders UNAVAILABLE with a reason.
 */
import {forwardPathRows} from './kompas-horizon-status.mjs';

const tr=(lang,da,en)=>lang==='en'?en:da;
const ADMITTED_FORWARD=new Set(['OFFICIAL_DIRECTION_ONLY','NONBINDING_CONTEXT']);
const BUCKETS=[['LARGE_ALT_PROXY','Store','Large'],['MID_ALT_PROXY','Mellem','Mid'],['SMALL_ALT_PROXY','Top-100-hale','Top-100 tail']];

export function utcLabel(iso,lang='da'){
 const ms=typeof iso==='string'?Date.parse(iso):NaN;
 if(!Number.isFinite(ms))return null;
 const dateOnly=/^\d{4}-\d{2}-\d{2}$/.test(iso);
 return new Intl.DateTimeFormat(lang==='en'?'en-GB':'da-DK',dateOnly?
  {timeZone:'UTC',day:'numeric',month:'short',year:'numeric'}:
  {timeZone:'UTC',day:'numeric',month:'short',hour:'2-digit',minute:'2-digit'}).format(new Date(ms))+(dateOnly?'':' UTC');
}
const unavailable=(lang,reason)=>({state:'UNAVAILABLE',value:tr(lang,'Utilgængelig','Unavailable'),meta:reason});

/** Forward Path 1–3 d and 5–7 d, exactly as the existing horizon matrix admits them. */
export function forwardEdgeRow({matrix,compass,lang='da'}={}){
 const noSource=tr(lang,'Ingen gyldig, aktuel Kompas-udstedelse.','No valid current Compass issue.');
 if(!Array.isArray(matrix?.rows))return unavailable(lang,noSource);
 let rows;
 try{rows=forwardPathRows(matrix,{lang})}catch{return unavailable(lang,noSource)}
 const pick=id=>{const r=rows.find(x=>x.id===id);return r&&ADMITTED_FORWARD.has(r.status)?r:null};
 const short=pick('H1_3D'),week=pick('H5_7D');
 const issued=utcLabel(compass?.issued_at_utc,lang);
 if(matrix.officialSourceCurrent!==true||!issued||(!short&&!week))
  return unavailable(lang,rows.find(x=>x.id==='H1_3D')?.sourceLabel||noSource);
 const missing=tr(lang,'utilgængelig','unavailable');
 return {state:'AVAILABLE',
  value:'1–3 d: '+(short?short.value:missing)+' · 5–7 d: '+(week?week.value:missing),
  meta:tr(lang,'Kompas udstedt ','Compass issued ')+issued};
}

/**
 * Pullback Radar stage. An inherited risk assessment is shown only as the
 * previous stage and never as renewed, and only while the banner is fresh.
 * Once the origin reaches the renewal threshold (14 days) the row says since when
 * it has not been updated; the old stage moves to the dated meta line.
 */
export function pullbackEdgeRow({pro,truth,compass,lang='da'}={}){
 if(compass?.full_stack?.truth_banner?.inherited===true){
  const p=truth?.inherited===true&&truth.state==='FRESH'?truth.prior:null;
  const stage=p&&Number.isInteger(p.ordinal)&&p.ordinal>=1&&p.ordinal<=5&&Number.isInteger(p.public_issue_number)?p:null;
  // Age rule from the origin's own date (kompas-truth-banner INHERITED_RISK_MAX_AGE_DAYS): from the
  // threshold on the row leads with the last renewal date. That date is verified at build time, so it
  // stays visible when the Compass has expired; the old stage is added only while the banner is fresh.
  const r=truth?.inherited===true?truth.renewal:null;
  const since=r?.state==='STALE'&&Number.isInteger(r.age_days)&&r.age_days>=0&&Number.isInteger(r.public_issue_number)&&
   /^\d{4}-\d{2}-\d{2}$/.test(String(r.last_renewed_utc))?utcLabel(r.last_renewed_utc,lang):null;
  if(since){
   const from=stage&&stage.public_issue_number===r.public_issue_number?
    tr(lang,'trin '+stage.ordinal+'/5 i CN #','stage '+stage.ordinal+'/5 in CN #'):'CN #';
   return {state:'STALE',value:tr(lang,'Ikke opdateret siden '+since,'Not updated since '+since),
    meta:tr(lang,'Seneste vurdering: '+from+r.public_issue_number+' · '+r.age_days+' dage gammel',
     'Last assessment: '+from+r.public_issue_number+' · '+r.age_days+' days old')};
  }
  const date=utcLabel(stage?.issued_date_utc,lang);
  if(!stage||!date)
   return unavailable(lang,tr(lang,'Tidligere risikovurdering uden verificeret oprindelse eller aktuel kilde.',
    'Previous risk assessment without a verified origin or current source.'));
  return {state:'PREVIOUS',
   value:tr(lang,'Tidligere trin '+stage.ordinal+'/5 · ikke fornyet','Previous stage '+stage.ordinal+'/5 · not renewed'),
   meta:tr(lang,'Fra CN #'+stage.public_issue_number+' · '+date,'From CN #'+stage.public_issue_number+' · '+date)};
 }
 const issued=utcLabel(compass?.issued_at_utc,lang);
 if(!Number.isInteger(pro?.severity)||pro.severity<1||pro.severity>5||!issued||typeof pro.riskLabel!=='string')
  return unavailable(lang,tr(lang,'Ingen aktuel kildeverificeret pullback-vurdering.','No current source-verified pullback classification.'));
 return {state:'AVAILABLE',value:pro.severity+'/5 · '+pro.riskLabel,
  meta:tr(lang,'Kompas udstedt ','Compass issued ')+issued};
}

/** 24h BTC/ETH leadership and top-100 breadth from the qualified participation readback. */
export function participationEdgeRows({participation,lang='da'}={}){
 const observed=utcLabel(participation?.observed_at_utc,lang);
 const reason=tr(lang,'Ingen gyldig 24-timers måling.','No valid 24-hour observation.');
 if(!participation||!observed)
  return {leadership:{...unavailable(lang,reason),value:tr(lang,'Måling utilgængelig.','Observation unavailable.')},
   breadth:unavailable(lang,reason)};
 const leader=participation.relative_leader;
 const leadership={state:'AVAILABLE',meta:tr(lang,'Målt ','Observed ')+observed,
  value:leader==='TIED'?tr(lang,'BTC og ETH står lige.','BTC and ETH are tied.'):tr(lang,leader+' fører.',leader+' leads.')};
 const states=BUCKETS.map(([key])=>participation.buckets?.[key]);
 const observedAll=states.every(b=>b?.state==='OBSERVED_PROXY');
 const share={MAJORITY:tr(lang,'flertal stiger','majority advancing'),MINORITY:tr(lang,'mindretal stiger','minority advancing'),HALF:tr(lang,'halvdelen stiger','half advancing')};
 let value;
 if(observedAll&&states.every(b=>b.advancing===states[0].advancing)){
  value={MINORITY:tr(lang,'I alle tre målte grupper stiger færre end halvdelen.','In all three measured groups, fewer than half are advancing.'),
   MAJORITY:tr(lang,'I alle tre målte grupper stiger mere end halvdelen.','In all three measured groups, more than half are advancing.'),
   HALF:tr(lang,'I alle tre målte grupper stiger halvdelen.','In all three measured groups, half are advancing.')}[states[0].advancing];
 }else{
  value=BUCKETS.map(([,da,en],i)=>tr(lang,da,en)+': '+(states[i]?.state==='OBSERVED_PROXY'&&share[states[i].advancing]?
   share[states[i].advancing]:tr(lang,'utilgængelig','unavailable'))).join(' · ');
 }
 if(!value||!states.some(b=>b?.state==='OBSERVED_PROXY'))return {leadership,breadth:unavailable(lang,reason)};
 return {leadership,breadth:{state:'AVAILABLE',value,meta:tr(lang,'Målt ','Observed ')+observed+' · Top-100'}};
}

export function renderEdgeRow(doc,{row,rowId,valueId,metaId}){
 const r=doc.getElementById(rowId),v=doc.getElementById(valueId),m=doc.getElementById(metaId);
 if(r)r.dataset.state=row.state;
 if(v)v.textContent=row.value;
 if(m)m.textContent=row.meta||'';
}

/** Root wiring: Forward Path and Pullback rows. Leadership and breadth are owned by renderCycleMap. */
export function renderCycleEdge(doc,{matrix,pro,truth,compass,lang='da'}={}){
 const set=(id,v)=>{const e=doc.getElementById(id);if(e)e.textContent=v};
 set('cn-map-edge-forward-label','Forward Path');
 set('cn-map-edge-pullback-label',tr(lang,'Pullback-radar','Pullback Radar'));
 renderEdgeRow(doc,{row:forwardEdgeRow({matrix,compass,lang}),rowId:'cn-map-edge-forward',
  valueId:'cn-map-edge-forward-value',metaId:'cn-map-edge-forward-meta'});
 renderEdgeRow(doc,{row:pullbackEdgeRow({pro,truth,compass,lang}),rowId:'cn-map-edge-pullback',
  valueId:'cn-map-edge-pullback-value',metaId:'cn-map-edge-pullback-meta'});
}

/**
 * KOMPAS LIVE · the Kompas weight strip under the live week. Pure read model, no DOM.
 *
 * Shows ONLY what data/kompas-live.json (KOMPAS_LIVE_PATH_v1) already issues, verbatim:
 *   kompas_views[horizon].bull / .bear      the Official Compass evidence points (integers)
 *   kompas_views[horizon].official_direction, .issued_at_utc
 *   kompas_view_state.status, official_source_valid_until_utc   (the view's own clocks)
 *   assets[asset].headline[hz].tilting_views                    (which view tilts the live line)
 * The points are EVIDENCE_BALANCE_NOT_PROBABILITY (authority.compass_probability_claim === false):
 * they are shown as counts. Nothing here adds, subtracts, divides or rescales them; there is no
 * percentage, no ratio, no lean score and no word the source did not issue. An unknown value is
 * "not issued", never 0. After the view's deadline the numbers are withdrawn, like the tilt.
 * Challenger B's p_up is NOT read: the producer marks it rendered_on_site === false.
 */
import {LIVE_CONTRACT,officialWord} from './kompas-live.mjs';

export const WEIGHT_HORIZONS=Object.freeze([['1_3d','1–3 d'],['5_7d','5–7 d']]);
/** Above this many points per side the pips are not drawn (the numerals still are). */
export const MAX_PIPS=10;
const tr=(lang,da,en)=>lang==='en'?en:da;
const wire=v=>{
 if(typeof v!=='string'||!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$/.test(v))return NaN;
 const t=Date.parse(v);
 return Number.isFinite(t)&&new Date(t).toISOString().slice(0,19)+'Z'===v?t:NaN;
};
// an evidence count is a small non-negative integer; anything else (text, fraction, negative, absurdly large) is not a count
export const MAX_COUNT=99;
const count=v=>Number.isInteger(v)&&v>=0&&v<=MAX_COUNT;
// one formatter per language: the strip is re-read on every scrub stop
const FORMAT={};
const clock=(t,lang)=>(FORMAT[lang]??=new Intl.DateTimeFormat(lang==='en'?'en-GB':'da-DK',
 {timeZone:'Europe/Copenhagen',weekday:'short',hour:'2-digit',minute:'2-digit'})).format(new Date(t));

/**
 * The weight strip for one asset and horizon, or null when the live file itself is not usable
 * (the live card then shows its own reason). `t` is the hour being read on the chart, or null.
 */
export function readWeights(json,{nowMs=Date.now(),lang='da',asset='BTC',hz=3,t=null}={}){
 lang=lang==='en'?'en':'da';
 const a=json?.authority;
 if(!json||json.contract!==LIVE_CONTRACT||a?.research_only!==true||a?.compass_probability_claim!==false)return null;
 const L={
  heading:tr(lang,'Kompas-vægt','Compass weight'),
  kind:tr(lang,'evidenspoint, ikke sandsynligheder','evidence points, not probabilities'),
  bear:'bear',bull:'bull',
  notIssued:tr(lang,'ikke udstedt','not issued'),
  tilts:tr(lang,'hælder live-linjen','tilts the live line')
 };
 const deadline=wire(json.official_source_valid_until_utc);
 const verified=json.kompas_view_state?.status==='VERIFIED'&&Number.isFinite(deadline);
 const state=!verified?'NONE':nowMs>=deadline?'EXPIRED':'OK';
 const tilting=json.assets?.[asset]?.headline?.[String(hz)]?.tilting_views;
 const rows=WEIGHT_HORIZONS.map(([key,label])=>{
  const v=json.kompas_views?.[key],issued=wire(v?.issued_at_utc);
  const ok=state==='OK'&&!!v&&count(v.bull)&&count(v.bear)&&Number.isFinite(issued)&&issued<=nowMs+5*6e4;
  if(!ok)return {key,label,state:state==='OK'?'NOT_ISSUED':'WITHHELD',bull:null,bear:null,word:null,issued:null,known:false,tilts:false,pips:false,
   text:label+': '+L.notIssued};
  const word=officialWord(v.official_direction,lang);
  return {key,label,state:'OK',bull:v.bull,bear:v.bear,word,issued,known:t==null||issued<=t,
   tilts:Array.isArray(tilting)&&tilting.includes(key),pips:v.bull<=MAX_PIPS&&v.bear<=MAX_PIPS,
   // template literal on purpose: a weight never stands next to an arithmetic operator in this file
   text:`${label}: ${L.bear} ${v.bear} · ${L.bull} ${v.bull}${word?' · '+word:''}`};
 });
 const live=rows.filter(r=>r.state==='OK');
 const until=Number.isFinite(deadline)?clock(deadline,lang).replace(/^\S+\s/,''):'';
 const issuedText=r=>tr(lang,'udstedt ','issued ')+clock(r.issued,lang);
 const oneClock=live.length>0&&live.every(r=>r.issued===live[0].issued);
 const at=t==null?'now':live.some(r=>r.known)?'known':'before';
 let status;
 if(state==='NONE')status=tr(lang,'Der er ingen verificeret Kompas-udgave lige nu, så ingen vægt vises.','There is no verified Compass issue right now, so no weight is shown.');
 else if(state==='EXPIRED')status=tr(lang,'Kompas-udgaven udløb kl. '+until+'. Vægten vises ikke, før en ny udgave er verificeret.',
  'The Compass issue expired at '+until+'. No weight is shown until a new issue is verified.');
 else if(!live.length)status=tr(lang,'Kompas har ikke udstedt en vægt for disse horisonter.','Compass has issued no weight for these horizons.');
 else if(at==='before')status=tr(lang,'Kompas ','Compass ')+(oneClock?issuedText(live[0]):live.map(r=>r.label+' '+issuedText(r)).join(' · '))+
  tr(lang,', efter den valgte time. Vægten for den valgte time er ikke husket.',', after the selected hour. The weight for the selected hour is not remembered.');
 else status=(oneClock?tr(lang,'Kompas ','Compass ')+issuedText(live[0]):live.map(r=>r.label+' '+issuedText(r)).join(' · '))+
  tr(lang,' · gælder til kl. ',' · valid until ')+until;
 // one sentence for the slider's value text while an hour is read (the strip itself is the visible reading)
 const known=live.filter(r=>r.known);
 const reading=t==null?'':state!=='OK'||!live.length?'':known.length?
  L.heading+' ('+(known.every(r=>r.issued===known[0].issued)?issuedText(known[0]):known.map(issuedText).join(', '))+'): '+known.map(r=>r.text).join('; ')+'.':
  tr(lang,'Kompas-vægten for denne time er ikke husket.','The Compass weight for this hour is not remembered.');
 return {state,at,labels:L,rows,status,reading,
  summary:L.heading+' ('+L.kind+'). '+(live.length&&state==='OK'?live.map(r=>r.text).join('; ')+'. ':'')+status};
}

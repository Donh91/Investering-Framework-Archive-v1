/**
 * SITE #1578 · Single-root Kompas PRO readback, not a new action issuer.
 * Reuses existing source-verification and PRO rendering from /vnext-live/.
 * No separate model, new forecast, execution, market authority or API.
 */
import '../vnext-live/premium-experience.css';
import {inspectOfficialPublicFeeds} from '../vnext-live/official-feed-parity.mjs';
import {sourceTrace,displayPublicStatus,displayLongDirection,displaySourceConfidence,displaySourceRow} from '../vnext-live/source-trace.mjs';
import {mondayContext,mondayLabels,renderC5Context} from '../vnext-live/monday-public-bridge.mjs';
import {forwardOutlook} from '../vnext-live/forward-outlook.mjs';
import {VIEWS,readHorizon,lensContext,explainPosture,explainCurrentAction,sourceWatch,expiredOfficial} from './compass-reader.mjs';
import {publicOverview,directionVisual,readRotation,POSITION_GUIDE,shortVsForward,observedMarketClock,verifiedPublishedLiveMomentum,publicationQualifiedObservationView,sourceHorizonClock} from './compass-overview.mjs';
import {enhanceLegacyArrow,enhanceLegacyLabel} from './direction-mark.mjs';
import {completedDailyFloorLines,hourlyFloorBanner,kompasTruthBanner} from '../kompas-truth-banner.mjs';
import {originalSourceAgeLabel} from '../source-age-readback.mjs';
import {forwardPathRows,kompasHorizonStatusRows} from './kompas-horizon-status.mjs';
import {verifiedOriginalWeekPrices} from './original-week-price-readback.mjs';
import {kompasSourceClockReadback} from './kompas-clock-readback.mjs';
import {importantStatusLine,btcNextDays,extraHorizonRows} from './kompas-owner-brief.mjs';
import {cycleSourceReadback} from './cycle-source-readback.mjs';
import {renderCycleMap} from './cycle-map.mjs';
import {renderCycleEdge} from './cycle-edge-summary.mjs';
import {renderCyclePhaseSection} from './cycle-phase-section.mjs';
import {renderCycleParticipation,altseasonDisplay} from '../cycle-participation.mjs';
import './cycle-map.css';
import {readSwingRotation,renderSwingRotation} from '../vnext-live/swing-rotation-readback.mjs';
import {liveViewModel} from './kompas-live.mjs';
import {liveWeekModel,liveWeekChart,scrubGeometry,stopAtX} from './kompas-live-week.mjs';
import './kompas-live.css';
import './kompas-live-week.css';
import {readWeights} from './kompas-weights.mjs';
import {
  renderProductExperience,initProductExperience
} from '../vnext-live/premium-experience.mjs';

const SOURCE_RECHECK_MS=5*60*1000;
const CLOCK_RECHECK_MS=60*1000;
const H=[
 ['NEXT_12H','CURRENT MOMENTUM'],['NEXT_1_3D','1–3d'],
 ['NEXT_5_7D','5–7d'],['NEXT_2_3W','2–3w'],
 ['CYCLE_ALTCOINS_3_8W','4–8w']
];
const $=id=>document.getElementById(id);
const safe=s=>typeof s==='string'&&s.trim()?s.trim().slice(0,180):'UNAVAILABLE';
const t=(da,en)=>document.documentElement.lang==='en'?en:da;
let feeds=null,view=null,failed=false,request=0,inflight=false;
let selectedReaderHorizon='NEXT_1_3D',selectedReaderLens='swing';
let liveAsset='BTC',liveHz=3;
const assets=[
 new URL('../../data/latest.json',import.meta.url),
 new URL('../../data/compass.json',import.meta.url)
];
function set(id,value){const e=$(id);if(e)e.textContent=String(value??'—')}
function time(utc){
 const ms=Date.parse(utc);
 return Number.isFinite(ms)?new Date(ms).toLocaleString(
    document.documentElement.lang==='en'?'en-GB':'da-DK',
    {timeZone:'UTC',day:'2-digit',month:'short',hour:'2-digit',minute:'2-digit'}
 )+' UTC':'—';
}
function cell(parent,value){
 const td=document.createElement('td');td.textContent=value;parent.append(td);
}

// Three independent SOURCE-ISSUED directions. No continuity, 24h forecast,
// or rise-then-fall ordering is inferred between or within the windows.
function renderOverview(){
 const lang=document.documentElement.lang==='en'?'en':'da';
 const en=lang==='en';
 const model=publicOverview({latest:feeds?.latest,compass:feeds?.compass,view,lang});
 const keys=['d13','d57','w23'];
 const sourceClock=sourceHorizonClock({issuedAt:model.issued,valid:model.valid,lang});
 set('cn-overview-asof',sourceClock.asOf);
 set('cn-overview-heading',en?'Current Compass horizons':'Aktuelle Kompas-horisonter');
 set('cn-overview-subtitle',en?'Official direction · evidence points, not probabilities':'Officiel retning · evidenspoint, ikke sandsynligheder');
 set('cn-overview-foot',en?
  'Arrows show source-issued direction for each window, not the order of price moves. Bull/Bear are coarse evidence points, not probabilities.':
  'Pilene viser retning pr. periode, ikke rækkefølgen af kursbevægelser. Bull/Bear er grove evidenspoint, ikke sandsynligheder.');
 const contrast=shortVsForward({compass:feeds?.compass,view,lang});
 set('cn-short-meaning',(en?'Now vs 1–3 days: ':'Nu vs. 1–3 dage: ')+contrast.text);
 const contrastEl=$('cn-short-meaning');if(contrastEl){
  contrastEl.dataset.contrastState=contrast.state;
  contrastEl.dataset.sourceBound=String(contrast.sourceBound);
 }
 keys.forEach((key,i)=>{
  const card=model.cards[i];
  set('cn-overview-'+key+'-window',sourceClock.windows[key]);
  set('cn-overview-'+key+'-arrow',card.arrow);
  enhanceLegacyArrow(document,$('cn-overview-'+key+'-arrow'),card.sourceDirection);
  set('cn-overview-'+key+'-direction',card.direction);
  set('cn-overview-'+key+'-position',card.position);
  set('cn-overview-'+key+'-summary',card.summary.text);
  set('cn-overview-'+key+'-balance',card.evidence?
   (en?'Evidence points: ':'Evidenspoint: ')+'Bull '+card.evidence.bull+' · Bear '+card.evidence.bear:
   (en?'No verified evidence balance':'Ingen verificeret evidensbalance'));
  const bar=$('cn-overview-'+key+'-bar');
  if(bar)bar.style.width=card.evidence?String(card.evidence.bull*10)+'%':'0%';
  const root=document.querySelector('[data-cn-overview="'+key+'"]');
  if(root){
   root.dataset.sourceCurrent=String(model.valid);
   root.dataset.direction=card.sourceDirection;
   root.setAttribute('aria-label',card.title+': '+sourceClock.windows[key]+'. '+card.direction+'. '+card.position+
    '. '+(card.evidence?'Bull '+card.evidence.bull+', Bear '+card.evidence.bear+'. ':'')+
    card.summary.text);
  }
 });
 const observationLabel=contrast.state==='OBSERVATION_DELAYED'?
  (en?'Delayed price observation':'Prisobservation forsinket'):
  contrast.state==='SOURCE_INVALID'||contrast.state==='OBSERVATION_CLOCK_INVALID'?
  (en?'Price observation unavailable':'Ingen gyldig prisobservation'):
  (en?'Latest verified price observation':'Seneste verificerede prisobservation');
 set('cn-overview-observed-caption',observationLabel);
 const rotation=readRotation({compass:feeds?.compass,view,lang});
 const list=$('cn-rotation-classes');
 if(list)list.replaceChildren();
 set('cn-rotation-heading',en?'Positioning & rotation':'Positionering og rotation');
 set('cn-rotation-full',en?'Explore the cycle':'Se markedsforløbet');
 set('cn-rotation-disclaimer',en?
  'HOLD applies only to positions already owned. Class labels are not new buy/sell signals.':
  'HOLD gælder kun eksisterende positioner. Klassevisningen er ikke nye køb/salg-signaler.');
 const map=new Map(rotation.rows.map(x=>[x.id,x]));
 const group=(label,ids)=>{
  const rows=ids.map(x=>map.get(x));
  if(rows.some(x=>!x))return null;
  const same=rows.every(x=>x.sourceAction===rows[0].sourceAction);
  return same?{name:label,stance:rows[0].stance,source:rows[0].sourceAction}:
   rows.map(x=>({name:x.name,stance:x.stance,source:x.sourceAction}));
 };
 // v2.2b: one row per official segment (owner brief), same source stance.
 const segmentName={LARGE_CAPS:en?'Large caps':'Store',MID_CAPS:en?'Mid caps':'Mellem',
  SMALL_CAPS:en?'Small caps':'Små',MICROCAPS:en?'Microcaps':'Mikroaktiver'};
 void group;
 const groups=rotation.valid?rotation.rows.map(x=>({name:segmentName[x.id]||x.name,
  stance:x.stance,source:x.sourceAction})):[];
 if(list)for(const g of groups){
  const row=document.createElement('div');row.className='cn-rotation-class';
  row.setAttribute('role','listitem');row.dataset.action=g.source;
  const name=document.createElement('strong');name.textContent=g.name;
  const stance=document.createElement('span');stance.textContent=g.stance;
  row.append(name,stance);list.append(row);
 }
 const trustedCore=rotation.valid&&map.get('BTC')?.sourceAction==='HOLD'&&
  map.get('ETH')?.sourceAction==='HOLD';
 const altNotPromoted=rotation.valid&&['LARGE_CAPS','MID_CAPS','SMALL_CAPS','MICROCAPS']
   .every(k=>['WAIT','HARD_WAIT'].includes(map.get(k)?.sourceAction));
 set('cn-rotation-summary',!rotation.valid?
  (en?'Class positioning unavailable until the official source is valid.':
      'Klassevurdering afventer gyldige officielle data.'):
  trustedCore&&altNotPromoted?
   (en?'BTC and ETH: maintain existing exposure; broader altcoin rotation remains conditional.':
       'BTC og ETH: behold eventuel eksisterende eksponering. Bred rotation kræver særskilt bekræftelse.'):
  trustedCore?
   (en?'Existing BTC/ETH positions are retained. Follow each additional class on its own official source.':
       'Eksisterende BTC/ETH-positioner beholdes. Følg hver øvrig klasse efter dens officielle kildevurdering.'):
   (en?'Position by class follows the issued source; there is no assumed upgrade from WAIT to HOLD.':
       'Se kildens vurdering af hver klasse. AFVENT bliver ikke automatisk til HOLD.'));
 set('cn-positions-title',en?
  'What do WAIT, WATCH, PREPARE, HOLD and SELL mean?':
  'Hvad betyder Afvent, Overvåg, Forbered, Hold og Sælg?');
 set('cn-positions-disclaimer',en?
  'Vocabulary only. Not an active or mandatory trading sequence. WAIT never implies a prior purchase.':
  'Kun begreber, ikke aktive signaler eller en automatisk handelskæde. AFVENT betyder ikke, at man allerede har købt.');
 const termRoot=$('cn-position-terms');if(termRoot){
  termRoot.replaceChildren();
  for(const [id,da,daMeaning,eng,enMeaning] of POSITION_GUIDE){
   const dt=document.createElement('dt');dt.textContent=en?eng:da;
   const dd=document.createElement('dd');dd.textContent=en?enMeaning:daMeaning;
   dt.dataset.state=id;termRoot.append(dt,dd);
  }
 }
 set('cn-reader-expand-title',en?
  'Read all horizons, Swing/HODL and source evidence':
  'Uddyb tidshorisonter, Swing/HODL og kildegrundlag');
}

function horizons(){
 const body=$('horizon-body');if(!body)return;
 body.replaceChildren();
 const eligible=view?.compass?.state==='FRESH'&&view?.compass?.permit_path_live_gates===true&&
   feeds?.compass?.contract==='PUBLIC_COMPASS_PROJECTION_v1'&&
   feeds.compass.data_status==='OK';
 const rows=eligible?H:[['UNAVAILABLE',t('Afventer kilde','Awaiting source')]];
 for(const [key,label] of rows){
  const r=document.createElement('tr'),v=eligible?feeds.compass.horizons?.[key]:null;
  cell(r,key==='NEXT_12H'?t('Aktuelt momentum · ikke prognose','Current momentum · not a forecast'):label);
  const rawDirection=key==='NEXT_12H'?feeds?.compass?.market_now?.directional_state:v?.expected_direction;
  const sourcePosture=v?.action_posture;
  const words={WAIT:t('Afvent','Wait'),HOLD:t('Behold eksisterende','Hold existing'),
   HOLD_WAIT:t('Afvent','Wait'),HARD_WAIT:t('Skærpet afvent','Strict wait'),
   NO_EDGE:t('Ingen påvist fordel','No proven edge'),UNAVAILABLE:t('Ingen vurdering','No outlook')};
  cell(r,eligible?directionVisual(rawDirection,document.documentElement.lang).text:'—');
  cell(r,eligible?(words[sourcePosture]||t('Ikke fastlagt','Not established')):'—');
  body.append(r);
 }
}
function renderQuickDecision(){
 const lang=document.documentElement.lang==='en'?'en':'da';
 const eligible=view?.compass?.state==='FRESH'&&
   view?.compass?.permit_path_live_gates===true&&
   feeds?.compass?.contract==='PUBLIC_COMPASS_PROJECTION_v1'&&
   feeds.compass.data_status==='OK'&&
   feeds.compass.compass_id===view.compass.compass_id;
 const h=eligible?feeds.compass.horizons?.NEXT_1_3D:null;
 const direction=safe(h?.expected_direction);
 const posture=safe(h?.action_posture);
 // Presentation-only translations of known official enums: never infer new
 // forward direction, time, permission or source validity.
 const directions={
  UP:['Stigende','Rising'],DOWN:['Faldende','Falling'],
  MIXED:['Blandet','Mixed'],SIDEWAYS:['Sideværts','Sideways'],
  LEAN_BEARISH:['Overvejende svagt','Leaning bearish'],
  LEAN_BULLISH:['Overvejende stærkt','Leaning bullish'],
  NO_EDGE:['Intet pålideligt signal','No reliable signal'],
  UNAVAILABLE:['Ingen aktuel vurdering','No current outlook']
 };
 const postures={
  HOLD:['Behold','Hold'],HOLD_WAIT:['Afvent','Wait'],WAIT:['Afvent','Wait'],
  ABSTAIN:['Ingen ny handling','No new action'],
  NO_EDGE:['Intet pålideligt signal','No reliable signal'],
  UNAVAILABLE:['Ingen aktuel vurdering','No current outlook']
 };
 const readable=(map,value,fallback)=>map[value]?.[lang==='en'?1:0]||fallback;
 const forwardArrow=eligible?directionVisual(direction,lang).arrow:'?';
 set('cn-horizon-13',eligible?
   forwardArrow+' '+readable(directions,direction,lang==='en'?'Not established':'Ikke fastlagt'):
   lang==='en'?'Awaiting updated data':'Afventer nye data');
 if(eligible)enhanceLegacyLabel(document,$('cn-horizon-13'),direction,forwardArrow);
 set('cn-horizon-13-posture',eligible?
   readable(postures,posture,lang==='en'?'See details':'Se detaljer'):'—');
 set('cn-horizon-13-label',lang==='en'?'Next 1–3 days':'De næste 1–3 dage');
 // Translate descriptive 12h data-time and directional states, without
 // inventing fresh momentum or changing the official action's authority.
 const nowLabels={
  BULLISH:['Stigende','Rising'],BEARISH:['Faldende','Falling'],
  NEUTRAL:['Ingen tydelig retning','No clear direction'],
  MIXED:['Blandet','Mixed'],UP:['Stigende','Rising'],DOWN:['Faldende','Falling'],
  SIDEWAYS:['Sideværts','Sideways'],
  UNCHANGED_NO_NEW_OBSERVATION:['Ingen ny måling','No new observation'],
  NO_NEW_OBSERVATION:['Ingen ny måling','No new observation'],
  OBSERVATION_DELAYED:['Måling forsinket','Observation delayed'],
  OBSERVATION_CLOCK_INVALID:['Ingen gyldig måling','No verified observation'],
  UNKNOWN:['Ukendt retning','Unknown direction'],
  UNAVAILABLE:['Ingen måling','No reading']
 };
 const liveMomentum=verifiedPublishedLiveMomentum({compass:feeds?.compass,view,publicationLineage:feeds?.publicationLineage});
 const observed=liveMomentum|| (eligible?observedMarketClock({compass:feeds.compass}):
  {state:'OBSERVATION_CLOCK_INVALID'});
 // The official 1–3d forecast remains source-valid even when the latest
 // completed public market candle has exceeded the independent 90min SLA.
 const nowState=observed.state==='FRESH_OBSERVATION'?
  (liveMomentum?.direction||feeds.compass.market_now?.directional_state):
  observed.state==='NO_NEW_PRICE_OBSERVATION'?'NO_NEW_OBSERVATION':
  observed.state;
 const nowArrow=(eligible||liveMomentum)?directionVisual(nowState,lang).arrow:'?';
 set('premium-now-direction',nowLabels[nowState]?
   (nowArrow==='?'?'':nowArrow+' ')+nowLabels[nowState][lang==='en'?1:0]:
   (lang==='en'?'Awaiting valid data':'Afventer gyldige data'));
 if(eligible||liveMomentum)enhanceLegacyLabel(document,$('premium-now-direction'),nowState,nowArrow);
 const actionLabels={
  HOLD_WAIT:['Officiel vurdering · afvent','Official outlook · wait'],
  WAIT:['Officiel vurdering · afvent','Official outlook · wait'],
  HOLD:['Officiel vurdering · behold','Official outlook · hold'],
  ABSTAIN:['Ingen ny handling','No new action']
 };
 const officialAction=eligible?feeds.compass.action_now:null;
 set('premium-action-code',actionLabels[officialAction]?.[lang==='en'?1:0]||
   (lang==='en'?'No current verified action':'Ingen aktuel verificeret handling'));
 const adaptive=explainCurrentAction({latest:feeds?.latest,compass:feeds?.compass,view,lang});
 if(adaptive)set('premium-action-meaning',adaptive);
 // Keep one honest unavailable explanation; restore the secondary line on recovery.
 const actionCode=$('premium-action-code');
 if(actionCode)actionCode.hidden=!eligible;
 const twelve=$('premium-now-direction')?.closest('.product-cell')?.querySelector('small');
 if(twelve)twelve.textContent=lang==='en'?
  'Now · latest observed price move':
  'Nu · seneste prisbevægelse';
}
function renderRiskQuick(pro){
 const en=document.documentElement.lang==='en';
 set('cn-risk-quick-label',en?'RISK OF A FURTHER DECLINE':
   'RISIKO FOR YDERLIGERE FALD');
 set('cn-risk-quick-meaning-label',en?'WHAT DOES IT MEAN?':'HVAD BETYDER DET?');
 set('cn-risk-quick-action-label',en?'HOW TO RESPOND':'SÅDAN FORHOLDER DU DIG');
 // Reuse the existing Official Kompas PRO source-bound result, including
 // its original 1–5 ordinal. This is not a new market classifier.
 const inherited=feeds?.compass?.full_stack?.truth_banner?.inherited===true;
 const stage=pro.severity===null?null:pro.severity+'/5 · '+pro.riskLabel;
 const p=stage?feeds.compass.protection_tracker:null;
 // Evidence gate: no proven pullback edge yet (pullback_learning suspended, 0 closed
 // episodes). Say so on the card itself instead of implying a calibrated warning.
 const lang=en?'en':'da';
 const truth=kompasTruthBanner(feeds?.compass,{lang,
   weeklyAligned:feeds?.compass?.weekly_context?.status==='ALIGNED'&&
     feeds.compass.weekly_context.forecast_week===view?.weekly?.forecast_week});
 // From the renewal threshold on, the headline names the last renewal date (data-driven age rule).
 const since=truth.renewal?.state==='STALE'?truth.renewal.since_label:null;
 set('cn-risk-quick-state',stage||(inherited?
   (since?(en?'— / 5 · not updated since '+since:'— / 5 · ikke opdateret siden '+since):
    (en?'— / 5 · inherited risk, not refreshed':'— / 5 · tidligere risikovurdering, ikke fornyet')):
   (en?'— / 5 · awaiting fresh data':'— / 5 · afventer nye data')));
 const state=$('cn-risk-quick-state');
 if(state)state.dataset.renewal=stage?'CURRENT':since?'STALE':inherited?'NOT_RENEWED':'MISSING';
 const hourly=hourlyFloorBanner(feeds?.compass,{lang,forecastWeek:view?.weekly?.forecast_week});
 const daily=completedDailyFloorLines(feeds?.compass,{lang,forecastWeek:view?.weekly?.forecast_week});
 set('cn-risk-truth-banner',[truth.text,...daily,hourly.age,...hourly.lines].filter(Boolean).join(' · '));
 set('cn-risk-quick-note',en?'Research · no proven edge':
   'Forskning · ikke bevist edge');
 const copy=p?.public_explanation;
 const bounded=copy?.contract==='CN_PUBLIC_PROTECTION_COPY_v1'&&
   copy?.action_authority===false&&copy?.risk_state===p?.pullback_risk_state&&
   copy?.forecast_week===feeds.compass.weekly_context.forecast_week&&
   typeof copy?.summary==='string'&&copy.summary.length<=240;
 // Danish text is a bounded localization of the already verified official
 // ordinal, never a translation of unverified free-form news or a new model.
 const daStage={
  NORMAL:'Ingen aktiv pullback-varsling. Det er ikke et selvstændigt købssignal.',
  BUILDING:'Pullback-risiko er under opbygning. Start og dybde er ikke dokumenteret.',
  ELEVATED:'Forhøjet risiko for et nyt fald. Start og dybde er ikke dokumenteret.',
  HIGH:'Officielt høj pullback-risiko. Gennemgå beredskab, ikke automatisk salg.',
  CONFIRMED:'Bekræftet officiel risikotilstand. Det er ikke en selvstændig salgstilladelse.'
 };
 set('cn-risk-more-title',en?'Evidence, protection and timing':'Forklaring, beskyttelse og timing');
 set('cn-risk-quick-meaning',stage&&bounded?
   (en?copy.summary:daStage[p.pullback_risk_state]):
   (en?'The current risk assessment is unavailable or lacks sufficient evidence.':
    'Der mangler en aktuel, tilstrækkeligt dokumenteret risikovurdering.'));
 set('cn-risk-quick-brief',stage&&bounded?
   (en?copy.summary:daStage[p.pullback_risk_state]):
   (en?'No current evidence-backed pullback classification.':
       'Ingen aktuel kildeverificeret pullback-vurdering.'));
 set('cn-risk-quick-action',stage?pro.guidance:
   (en?'Wait for an updated Compass before making a new decision':
    'Afvent opdateret Kompas før nye beslutninger'));
 set('cn-risk-quick-quality',(en?'Evidence quality: ':'Evidenskvalitet: ')+pro.evidenceQuality);
 set('cn-risk-quick-onset',pro.onsetWindowCurrent?pro.onsetEta:
   (en?'Onset window unavailable':'Startvindue ikke udstedt'));
 // Same official five source stages, never inferred from hourly prices.
 const source=$('premium-risk-steps'),target=$('cn-risk-quick-steps');
 if(source&&target){
  target.replaceChildren(...[...source.children].map(el=>{
   const copy=el.cloneNode(true);copy.removeAttribute('id');
   // Preserve the five explanatory stages, but never highlight inherited risk as current.
   if(!stage){copy.dataset.current='false';copy.dataset.prior='false';copy.removeAttribute('aria-current');}
   return copy;
  }));
 }
 const surface=$('compass-pro')?.querySelector('.cn-risk-quick');
 if(surface)surface.dataset.current=stage?'true':'false';
}
function renderReader(){
 const lang=document.documentElement.lang==='en'?'en':'da';
 const en=lang==='en';
 const reading=readHorizon({
   latest:feeds?.latest,compass:feeds?.compass,view,lang,id:selectedReaderHorizon
 });
 set('cn-reader-overline',en?'PUBLISHED MARKET INTERPRETATION':'OFFENTLIG MARKEDSFORTOLKNING');
 set('cn-reader-title',en?'What is Compass seeing ahead?':'Hvad viser Kompas fremad?');
 set('cn-reader-headnote',en?
   'Previously issued source analysis · not a fresh forecast':
   'Allerede udstedt kildeanalyse · ikke en ny prognose');
 for(const v of VIEWS){
   const b=document.querySelector('[data-cn-reader-horizon="'+v.id+'"]');
   if(b){b.textContent=en?v.en:v.da;
     b.setAttribute('aria-pressed',String(v.id===selectedReaderHorizon))}
 }
 set('cn-reader-direction',reading.direction);
 set('cn-reader-posture',reading.posture);
 set('cn-reader-analysis',reading.description);
 set('cn-reader-why',explainPosture(reading,lang));
 const riskHorizon=['NEXT_1_3D','NEXT_5_7D'].includes(selectedReaderHorizon);
 const watch=riskHorizon?sourceWatch({latest:feeds?.latest,compass:feeds?.compass,view,lang}):null;
 const watchAlreadyIntroduced=watch&&/^(?:Hold øje med|Watch\b)/i.test(watch.text);
 set('cn-reader-watch',watch?
   (watchAlreadyIntroduced?'':(en?'Watch for: ':'Hold øje med: '))+watch.text:'');
 set('cn-reader-language',reading.current&&!reading.translated?
   (en?'':'Oprindelig kildetekst på engelsk · ingen verificeret dansk oversættelse'):'');
 for(const lens of ['swing','hodl']){
   const b=document.querySelector('[data-cn-reader-lens="'+lens+'"]');
   if(b)b.setAttribute('aria-pressed',String(selectedReaderLens===lens));
 }
 const periods=$('cn-reader-title')?.closest('.cn-reader')?.querySelector('.cn-reader-periods');
 if(periods)periods.setAttribute('aria-label',en?'Select forecast horizon':'Vælg tidshorisont');
 const lenses=$('cn-reader-title')?.closest('.cn-reader')?.querySelector('.cn-reader-lens-buttons');
 if(lenses)lenses.setAttribute('aria-label',en?'Select investor perspective':'Vælg investeringsperspektiv');
 set('cn-reader-lens-note',lensContext(reading,selectedReaderLens,lang));
 set('cn-reader-source',reading.current?
   (en?'Published ':'Udstedt ')+time(reading.publishedAt)+' · '+reading.week+
   (en?' · checks public updates every 5 min':' · tjekker offentlige opdateringer hvert 5. minut'):
   (en?'No eligible current assessment · awaiting a new verified publication':
       'Ingen gyldig aktuel vurdering · afventer ny verificeret udgivelse'));
 set('cn-reader-glossary-title',en?'Understand the signals · 5 quick definitions':
   'Forstå signalerne · 5 korte forklaringer');
 const entries=en?[
  ['WAIT','No new trade is confirmed yet. Not a prediction of flat prices.'],
  ['MIXED','Evidence points both ways; not a 50/50 probability.'],
  ['HOLD','Wait for a change in the official stance; not a new buy.'],
  ['NO EDGE','No demonstrated predictive advantage.'],
  ['MISSING DATA','No current valid outlook; old signals are not current.']
 ]:[
  ['AFVENT','Nyt køb/salg er ikke bekræftet. Prisen kan stadig bevæge sig.'],
  ['BLANDET','Tegn peger begge veje; ikke en 50/50-sandsynlighed.'],
  ['HOLD','Afvent ændring i officiel vurdering; ikke et nyt køb.'],
  ['INGEN FORDEL','Ingen dokumenteret prognosefordel.'],
  ['MANGLER DATA','Ingen gyldig aktuel vurdering; gamle signaler gælder ikke.']
 ];
 entries.forEach(([term,definition],index)=>{
   set('cn-reader-term-'+(index+1),term);
   set('cn-reader-definition-'+(index+1),definition);
 });
}

function renderAltMilestone(){
 const en=document.documentElement.lang==='en';
 const m=altseasonDisplay(feeds?.latest,feeds?.compass,{lang:en?'en':'da'});
 set('cn-alt-milestone-title',m.title);
 set('cn-alt-milestone-subtitle',m.subtitle);
 set('cn-alt-milestone-eta-label',en?'Time to phase':'Tid til fase');
 set('cn-alt-milestone-eta',m.eta);
 set('cn-alt-milestone-state',m.state);
 const panel=$('cn-alt-milestone-title')?.closest('.cn-alt-milestone');
 if(panel)panel.dataset.state=m.panel;
}
function renderForward({matrix,out}={}){
 const lang=document.documentElement.lang==='en'?'en':'da';
 const say=(da,en)=>lang==='en'?en:da;
 const direction=value=>
  value==='UP'?say('OP','UP'):
  value==='DOWN'?say('NED','DOWN'):
  value==='MIXED'?say('BLANDET','MIXED'):
  value==='SIDEWAYS'?say('SIDEVÆRTS','SIDEWAYS'):
  value==='NO_EDGE'?say('INGEN PÅVIST FORDEL','NO DEMONSTRATED EDGE'):say('UTILGÆNGELIG','UNAVAILABLE');
 const host=$('cn-forward-path-rows');
 if(host&&matrix){
  const longReading=readHorizon({latest:feeds?.latest,compass:feeds?.compass,view,lang,id:'CYCLE_ALTCOINS_3_8W'});
  renderHorizonRows(host,forwardPathRows(matrix,{longReading,lang}),lang);
 }
 set('cn-forward-source-status',displayPublicStatus(out?.status||'UNAVAILABLE',lang));
 set('cn-forward-week-direction',direction(out?.weekly?.direction));
 set('cn-forward-strategic-direction',direction(out?.strategic?.direction));
 set('cn-forward-week-copy',out?.weekly?.summary||
   say('Ingen kvalificeret 2–3-ugers vurdering udstedt.','No eligible 2–3 week outlook issued.'));
 set('cn-forward-strategic-copy',out?.strategic?.summary||
   say('Ingen kildeverificeret strategisk vurdering.','No source-verified strategic outlook.'));
 set('cn-forward-issued',out?.strategic?.issued_at_utc?time(out.strategic.issued_at_utc):'—');
 set('cn-forward-assets',out?.strategic?.available?
   'BTC '+direction(out.strategic.btc_direction)+' / ETH '+
   direction(out.strategic.eth_direction)+' · '+displaySourceConfidence(out.strategic.confidence,lang):'—');
 set('cn-forward-path',out?.strategic?.expected_path||
   say('Ingen understøttet forventet markedssti.','No supported expected market path.'));
 const reset=id=>{const e=$(id);if(e)e.replaceChildren();return e};
 const scenarios=reset('cn-forward-scenarios');
 if(scenarios)for(const item of (out?.strategic?.scenarios||[])){
   const article=document.createElement('article');
   const name=document.createElement('strong');name.textContent=safe(item.label);
   const desc=document.createElement('p');desc.textContent=safe(item.thesis);
   article.append(name,desc);scenarios.append(article);
 }
 const falsifiers=reset('cn-forward-falsifiers');
 if(falsifiers&&(out?.strategic?.falsifiers||[]).length){
   const name=document.createElement('strong');
   name.textContent=say('Hvad kan modbevise vurderingen?','What would falsify this outlook?');
   const list=document.createElement('ul');
   for(const value of out.strategic.falsifiers){
     const li=document.createElement('li');li.textContent=safe(value);list.append(li)
   }
   falsifiers.append(name,list);
 }
 const i18n={
  da:{title:'Forward Path · tidshorisonter',detail:'Scenarier og kildebevis',
      caveat:'Kun udstedte, kildeverificerede tidshorisonter. Ingen garanteret kurssti.',
      reentry:'Genkøb · officiel status'},
  en:{title:'Forward Path · source horizons',detail:'Scenarios and evidence',
      caveat:'Only originally issued, source-verified horizons. No guaranteed price path.',
      reentry:'Re-entry · official status'}
 }[lang];
 const title=$('cn-forward-title');if(title)title.textContent=i18n.title;
 const details=$('compass-pro')?.querySelector('.cn-forward-details summary');
 if(details)details.textContent=i18n.detail;
 const caveat=$('compass-pro')?.querySelector('.cn-forward-disclaimer');
 if(caveat)caveat.textContent=i18n.caveat;
 set('pro-reentry-heading',i18n.reentry);
}
function renderReentry(){
 const eligible=view?.compass?.state==='FRESH'&&
  view?.compass?.permit_path_live_gates===true&&
  feeds?.compass?.contract==='PUBLIC_COMPASS_PROJECTION_v1'&&
  feeds?.compass?.data_status==='OK';
 const source=eligible?feeds.compass.protection_tracker:null;
 set('pro-reentry-state',source?safe(source.reentry_state):'UNAVAILABLE');
 set('pro-reentry-note',source&&typeof source.reentry_message==='string'?
  source.reentry_message:t('Ingen kildeverificeret genkøbsstatus. Risiko er ikke automatisk et købssignal.',
   'No source-verified re-entry status. Risk alone never authorizes buying.'));
}
function sourceRows(){
 let trace=null;
 try{trace=sourceTrace(feeds?.latest,feeds?.compass,view)}catch{trace=null}
 const status=trace?.reason==='OFFICIAL_NOT_CURRENT_CONTEXT_ONLY'?
  t('Officiel handling ikke aktuel · kontekst kan vises','Official action not current · context only'):
  trace?.status==='COMPLETE'?t('Krævede kildeled verificeret','Required sources verified'):
  trace?.status==='PARTIAL_OR_DEGRADED'?t('Delvist dokumenteret grundlag','Partial source evidence'):
  t('Kildestatus utilgængelig','Source status unavailable');
 set('source-trace-status',status);
 const lang=document.documentElement.lang==='en'?'en':'da';
 const row=(target,values)=>{
  const el=$(target);if(!el)return;
  const tr=document.createElement('tr');
  for(const v of values)cell(tr,String(v??'—'));
  el.append(tr);
 };
 const long=$('long-horizon-body');if(long)long.replaceChildren();
 const source=$('source-trace-body');if(source)source.replaceChildren();
 const periods={'2_3w':'2–3w','21_30d':'21–30d','4_8w':'4–8w'};
 for(const item of (trace?.long_horizons||[])){
  const owner=item.owner==='CYCLE_NAVIGATOR_WEEKLY'?
    t('Cycle Navigator · frossen uge','Cycle Navigator · frozen week'):
    item.owner==='CYCLE_NAVIGATOR_STRATEGIC_CONTEXT'?
      t('Cycle Navigator · strategisk kontekst','Cycle Navigator · strategic context'):
      t('Strategisk forskning · ikke-bindende','Strategic research · nonbinding');
  row('long-horizon-body',[periods[item.id]||safe(item.id),displayLongDirection(item,lang),owner]);
 }
 for(const item of (trace?.sources||[]))row('source-trace-body',[safe(item.name),displaySourceRow(item,lang)]);
 const title=$('source-trace-title');
 if(title)title.textContent=lang==='da'?'Længere tidshorisonter · kildekontekst':'Longer horizons · source context';
 const sourceSummary=$('compass-pro')?.querySelector('.source-trace-details > summary');
 if(sourceSummary)sourceSummary.textContent=lang==='da'?
  'Se kildeled og deres status':'Inspect source layers and their status';
}
function mondayReadback(){
 let m=null;
 try{m=mondayContext(feeds?.latest,feeds?.compass,view)}catch{m=null}
 const lang=document.documentElement.lang==='en'?'en':'da';
 let labels=null;try{if(m)labels=mondayLabels(m,lang)}catch{}
 const valid=m?.source_state==='SOURCE_ALIGNED';
 set('monday-reading',labels?.title||displayPublicStatus('UNAVAILABLE',lang));
 set('monday-explanation',labels?.evidence||t('Ugens kildegrundlag mangler','Weekly source unavailable'));
 set('monday-week',valid?m.completed_week:'—');
 set('monday-source',valid?t('Verificeret ugegrundlag','Verified weekly source'):
   t('Ugegrundlag ikke verificeret','Weekly source unverified'));
 set('monday-source-explanation',t('Ugeanalyse er kontekst, ikke en ny handelstilladelse.',
   'Weekly analysis is context, not new trade permission.'));
 set('monday-scorecard',displayPublicStatus(valid?m.scorecard_status:'UNAVAILABLE',lang));
 set('monday-translation',displayPublicStatus(valid?m.operational_translation_status:'UNAVAILABLE',lang));
 set('monday-api',valid&&m.api_analysis_status==='AVAILABLE_SHADOW_ONLY'?
  t('Research tilgængelig · ikke-bindende','Research available · nonbinding'):displayPublicStatus('UNAVAILABLE',lang));
 renderC5Context(document,valid?m.c5_context:null,lang);
 const title=$('monday-title');
 if(title)title.textContent=t('Mandagens dokumenterede ugegrundlag','Monday’s verified weekly context');
}
// Optional expanded readback of the 14 existing Kompas v2 horizon IDs.
// Source-dependent directions are projected only from verified Official
// Compass fields. This UI NEVER issues forecast prices or actions.
function renderHorizonStatus(){
 const host=$('cn-horizon-status-rows');
 if(!host)return;
 const lang=document.documentElement.lang==='en'?'en':'da';
 const clock=observedMarketClock({compass:feeds?.compass});
 let strategic=null,trace=null;
 try{
  trace=sourceTrace(feeds?.latest,feeds?.compass,view);
  strategic=forwardOutlook(feeds?.latest,feeds?.compass,trace);
 }catch{strategic=null;trace=null}
 const originalWeekPrice=verifiedOriginalWeekPrices({
  latest:feeds?.latest,publicationLineage:feeds?.publicationLineage,
  nowUtc:new Date().toISOString()
 });
 // A missing or mismatched publication receipt cannot independently revive
 // momentum on a degraded weekly join. Keep the separately valid Official
 // daily readback and strategic source untouched.
 const matrixView=publicationQualifiedObservationView({compass:feeds?.compass,view,publicationLineage:feeds?.publicationLineage});
 const matrix=kompasHorizonStatusRows({
  compass:feeds?.compass,view:matrixView,lang,strategic,trace,originalWeekPrice,
  observationCurrent:clock.state==='FRESH_OBSERVATION'
 });
 renderHorizonRows(host,matrix.rows,lang);
 host.dataset.officialSourceCurrent=String(matrix.officialSourceCurrent);
 renderOwnerBrief(matrix,originalWeekPrice,lang);
 set('cn-horizon-status-heading',lang==='en'?
  'Compass PRO · 14 horizons':'Kompas PRO · 14 tidshorisonter');
 set('cn-horizon-status-caption',lang==='en'?
  'Source status only. An official direction is not a numeric price forecast.':
  'Kun kilde- og retningsstatus. Officiel retning er ikke et kursmål.');
 set('cn-horizon-status-note',lang==='en'?
  'Forecast prices, forecasts without qualified issuance and trading actions are never inferred here.':
  'Manglende kursmål, udbudte prognoser og handelssignaler udledes aldrig her.');
 return {matrix,out:strategic};
}
function renderHorizonRows(host,rows,lang){
 const fragment=document.createDocumentFragment();
 for(const item of rows){
  const row=document.createElement('div');
  row.className='cn-horizon-status-row';
  row.setAttribute('role','listitem');
  row.dataset.tone=item.tone;
  row.dataset.sourceStatus=item.status;
  const left=document.createElement('div');
  left.className='cn-horizon-status-identity';
  const name=document.createElement('strong');name.textContent=item.label;
  const qualification=document.createElement('small');
  qualification.textContent=item.sourceLabel||
   (lang==='en'?'Source not verified':'Kilde ikke verificeret');
  left.append(name,qualification);
  const right=document.createElement('div');
  right.className='cn-horizon-status-reading';
  const reading=document.createElement('span');
  reading.className='cn-horizon-status-direction';
  reading.textContent=item.value||
    (lang==='en'?'Not issued':'Ikke udstedt');
  right.append(reading);
  if(item.priceLabel){
   const price=document.createElement('small');
   price.textContent=item.priceLabel;
   right.append(price);
  }
  row.append(left,right);
  fragment.append(row);
 }
 host.replaceChildren(fragment);
}

// v2.2b owner brief: 0–12 h / 4–8 w rows in the main horizon table and the
// BTC next-3-days readback. Only already-verified fields; never a new call.
function renderOwnerBrief(matrix,originalWeekPrice,lang){
 let reading=null;
 try{reading=readHorizon({latest:feeds?.latest,compass:feeds?.compass,view,lang,id:'CYCLE_ALTCOINS_3_8W'})}
 catch{reading=null}
 const extra=extraHorizonRows({matrix,reading:reading?.current?reading:null,lang});
 for(const key of ['h12','c38']){
  set('cn-overview-'+key+'-direction',extra[key].direction);
  set('cn-overview-'+key+'-position',extra[key].position);
  const row=document.querySelector('[data-cn-overview-extra="'+key+'"]');
  if(row)row.dataset.tone=extra[key].tone;
 }
 set('cn-overview-h12-label',lang==='en'?'Current momentum · observation':'Aktuelt momentum · måling');
 // Owner decision 2026-11-10 (OWNER_DECISION_CN_SITE_v1, DCM Q10): the lane is
 // labelled after its source text (projection.weeks_4_8); the bundle key is unchanged.
 set('cn-overview-c38-label',lang==='en'?'4–8 weeks · altcoins':'4–8 uger · altcoins');
 const host=$('cn-btc-days');
 if(!host)return;
 const days=btcNextDays({readback:originalWeekPrice,view,compass:feeds?.compass,nowUtc:new Date().toISOString(),lang});
 set('cn-btc-days-heading',lang==='en'?'BTC · frozen weekly scenario':'BTC · frosset ugescenarie');
 const list=$('cn-btc-days-rows');
 if(list){
  const fragment=document.createDocumentFragment();
  for(const d of days?.rows||[]){
   const row=document.createElement('div');row.className='cn-btc-day';row.setAttribute('role','listitem');
   const name=document.createElement('span');name.textContent=d.label;
   const range=document.createElement('strong');range.textContent=d.range;
   const close=document.createElement('small');close.textContent=d.close;
   row.append(name,range,close);fragment.append(row);
  }
  if(days?.weekRange){
   const row=document.createElement('div');row.className='cn-btc-day cn-btc-week';row.setAttribute('role','listitem');
   const name=document.createElement('span');name.textContent=lang==='en'?'Frozen week interval':'Frosset ugeinterval';
   const range=document.createElement('strong');range.textContent=days.weekRange;
   row.append(name,range);fragment.append(row);
  }
  list.replaceChildren(fragment);
 }
 set('cn-btc-days-caption',days?days.caption:(lang==='en'?
  'No verified original BTC forecast for these days.':'Ingen verificeret original BTC-prognose for disse dage.'));
 host.dataset.available=String(!!days?.rows?.length);
}

// v2.8 Kompas live (design v7). Renders ONLY data/kompas-live.json (server-side
// KOMPAS_LIVE_PATH_v1): no tilt, band or probability is computed in the browser.
// The pure kompas-live.mjs builds the view model and the SVG description; this
// function only writes text, attributes and SVG nodes (no HTML string parsing).
const SVG_NS='http://www.w3.org/2000/svg';
function svgNode(spec){
 const node=document.createElementNS(SVG_NS,spec.tag);
 for(const [key,value] of Object.entries(spec.attrs||{}))if(key!=='xmlns')node.setAttribute(key,String(value));
 if(spec.text!=null)node.textContent=spec.text;
 for(const child of spec.children||[])node.append(svgNode(child));
 return node;
}
function liveSpan(className,text,attrs={}){
 const span=document.createElement('span');span.className=className;span.textContent=text;
 for(const [key,value] of Object.entries(attrs))span.setAttribute(key,value);
 return span;
}
let liveWeekScrub=null,liveWeekFrame=0;
// Kompas weight strip. Built once per render from the source's own integers. A reading only flips
// attributes and the status text when the answer changes (no re-render, no transition); the sentence
// it returns goes into the slider's value text, so keys and screen readers get the same reading.
let liveWeights=null;
function weightArgs(t){
 return {nowMs:Date.now(),lang:document.documentElement.lang==='en'?'en':'da',asset:liveAsset,hz:liveHz,t};
}
function renderLiveWeights(show){
 const host=$('cn-live-weights');
 if(!host)return;
 const w=show?readWeights(feeds?.kompasLive??null,weightArgs(null)):null;
 liveWeights=w?{at:'',known:''}:null;
 host.hidden=!w;
 if(!w){$('cn-live-weights-rows')?.replaceChildren();return}
 host.dataset.state=w.state;
 set('cn-live-weights-h',w.labels.heading);set('cn-live-weights-kind',w.labels.kind);
 const pips=n=>Array.from({length:n},()=>liveSpan('cn-lw-pip',''));
 $('cn-live-weights-rows')?.replaceChildren(...(w.state==='OK'?w.rows:[]).map(r=>{
  const row=document.createElement('div');row.className='cn-lw-row';row.setAttribute('role','listitem');
  row.dataset.state=r.state;row.dataset.horizon=r.key;row.dataset.known='true';
  row.append(liveSpan('cn-lw-hz',r.label));
  if(r.state!=='OK'){
   row.append(liveSpan('cn-lw-none',w.labels.notIssued));
   return row;
  }
  // each side is one cell: numeral and word in text, its pips drawn towards the shared fulcrum
  const side=(cls,n,label,first)=>{
   const cell=liveSpan('cn-lw-side '+cls,''),text=liveSpan('cn-lw-count',''),num=document.createElement('b');
   num.textContent=String(n);text.append(num,' '+label);
   const half=liveSpan('cn-lw-half','',{'aria-hidden':'true'});
   if(r.pips)half.append(...pips(n));
   cell.append(...(first?[text,half]:[half,text]));
   return cell;
  };
  row.dataset.pips=String(r.pips);
  row.append(side('cn-lw-bear',r.bear,w.labels.bear,true),liveSpan('cn-lw-fulcrum','',{'aria-hidden':'true'}),side('cn-lw-bull',r.bull,w.labels.bull,false));
  const meta=liveSpan('cn-lw-meta','');
  if(r.word)meta.append(liveSpan('cn-lw-word',r.word));
  if(r.tilts)meta.append(liveSpan('cn-lw-tilts',w.labels.tilts));
  row.append(meta);
  return row;
 }));
 paintLiveWeights(null);
}
function paintLiveWeights(stop){
 const host=$('cn-live-weights');
 if(!host||!liveWeights)return '';
 const w=readWeights(feeds?.kompasLive??null,weightArgs(stop));
 if(!w)return '';
 const known=w.rows.map(r=>r.known?'1':'0').join('');
 if(w.at!==liveWeights.at||known!==liveWeights.known){
  liveWeights.at=w.at;liveWeights.known=known;
  host.dataset.at=w.at;
  for(const r of w.rows){
   const row=host.querySelector('[data-horizon="'+r.key+'"]');
   if(row&&r.state==='OK')row.dataset.known=String(r.known);
  }
  set('cn-live-weights-status',w.status);
 }
 return w.reading;
}
// Scrub: attribute writes on the scrub nodes, the trail lines whose state changed and two text
// nodes. No re-render and no transition.
function paintLiveWeekScrub(stop){
 const s=liveWeekScrub,slider=$('cn-live-week-scrub');
 if(!s){set('cn-live-week-readout-head','');set('cn-live-week-readout-body','');return}
 const g=stop==null?null:scrubGeometry(s.model,s.layout,stop);
 s.stop=g?stop:null;
 const layer=s.svg.querySelector('.klw-scrub');
 layer?.setAttribute('data-active',String(!!g));
 s.svg.setAttribute('data-scrub',String(!!g));
 if(g&&layer){
  const [hl,cross,origin,dot]=layer.children;
  hl.setAttribute('d',g.highlight);
  cross.setAttribute('x1',g.cx);cross.setAttribute('x2',g.cx);
  dot.setAttribute('cx',g.cx);dot.setAttribute('cy',g.cy);
  origin.setAttribute('visibility',g.origin?'visible':'hidden');
  if(g.origin){origin.setAttribute('cx',g.origin.cx);origin.setAttribute('cy',g.origin.cy)}
 }
 // a forecast issued after the read hour was not known then: hide it while that hour is read
 s.trail??=[...s.svg.querySelectorAll('.klw-trail')].map(node=>({node,issue:node.getAttribute('data-issue'),later:false}));
 const hidden=new Set(g?g.later:[]);
 for(const line of s.trail){
  const later=hidden.has(line.issue);
  if(later!==line.later){line.later=later;line.node.setAttribute('data-later',String(later))}
 }
 const lang=s.model.lang,last=s.model.stops.length-1;
 const head=g?g.readout.head:s.model.labels.line;
 const body=g?g.readout.body:s.model.labels.hint;
 set('cn-live-week-readout-head',head);set('cn-live-week-readout-body',body);
 const weights=paintLiveWeights(g?stop:null);
 if(slider){
  slider.setAttribute('aria-valuenow',String(g?s.model.stops.indexOf(stop):Math.max(0,last)));
  slider.setAttribute('aria-valuetext',g?g.readout.value+(weights?' '+weights:''):head+'. '+(lang==='en'?'Use the arrow keys to step back through the week.':'Brug piletasterne til at gå tilbage gennem ugen.'));
 }
}
function bindLiveWeekScrub(){
 const slider=$('cn-live-week-scrub');
 if(!slider)return;
 const at=event=>{
  const s=liveWeekScrub;if(!s)return null;
  const box=slider.getBoundingClientRect();
  return stopAtX(s.model,s.layout,(event.clientX-box.left)/box.width*s.layout.Wd);
 };
 const move=event=>{
  if(event.pointerType==='mouse'||event.buttons||event.type==='pointerdown'){
   const stop=at(event);
   if(stop===liveWeekScrub?.stop)return;
   cancelAnimationFrame(liveWeekFrame);
   liveWeekFrame=requestAnimationFrame(()=>paintLiveWeekScrub(stop));
  }
 };
 slider.addEventListener('pointerdown',move);
 slider.addEventListener('pointermove',move);
 slider.addEventListener('pointerleave',event=>{if(event.pointerType==='mouse'){cancelAnimationFrame(liveWeekFrame);paintLiveWeekScrub(null)}});
 slider.addEventListener('blur',()=>paintLiveWeekScrub(null));
 slider.addEventListener('keydown',event=>{
  const s=liveWeekScrub;if(!s||!s.model.stops.length)return;
  const last=s.model.stops.length-1,now=s.stop==null?last:s.model.stops.indexOf(s.stop);
  const next={ArrowLeft:now-1,ArrowDown:now-1,ArrowRight:now+1,ArrowUp:now+1,PageDown:now-24,PageUp:now+24,Home:0,End:last}[event.key];
  if(event.key==='Escape'){paintLiveWeekScrub(null);return}
  if(next===undefined)return;
  event.preventDefault();
  paintLiveWeekScrub(s.model.stops[Math.min(last,Math.max(0,next))]);
 });
}
function renderLiveForecast(){
 const host=$('cn-live-forecast');
 if(!host)return;
 const lang=document.documentElement.lang==='en'?'en':'da';
 const model=liveViewModel(feeds?.kompasLive??null,{lang,hz:liveHz,asset:liveAsset,nowMs:Date.now(),pending:!feeds&&!failed});
 host.dataset.state=model.state;host.dataset.liveAsset=model.asset;host.dataset.hz=String(model.hz);
 set('cn-live-heading',model.labels.heading);
 $('cn-live-assets')?.setAttribute('aria-label',model.labels.assetGroup);
 $('cn-live-hz')?.setAttribute('aria-label',model.labels.hzGroup);
 $('cn-live-legend')?.setAttribute('aria-label',model.labels.legendTitle);
 for(const b of model.assetButtons){
  const button=document.querySelector('[data-cn-live-asset="'+b.asset+'"]');
  if(button)button.setAttribute('aria-pressed',String(b.pressed));
 }
 for(const b of model.hzButtons){
  const button=document.querySelector('[data-cn-live-hz="'+b.hz+'"]');
  if(button){button.textContent=b.label;button.setAttribute('aria-pressed',String(b.pressed))}
 }
 const asOf=$('cn-live-asof');
 if(asOf){asOf.textContent=model.asOf.text;asOf.setAttribute('title',model.asOf.label)}
 set('cn-live-feed-heading',model.labels.feedHeading);
 set('cn-live-feed-pill',model.labels.feedPill);
 set('cn-live-feed-sub',model.labels.feedSub);
 $('cn-live-feed')?.setAttribute('aria-label',model.labels.feedHeading);
 set('cn-live-foot',model.footer);
 const notice=$('cn-live-unavailable');
 const chartHost=$('cn-live-chart');
 const feedList=$('cn-live-feed');
 if(model.state!=='OK'){
  if(notice)notice.hidden=false;
  set('cn-live-unavailable-title',model.unavailable?.title||'');
  set('cn-live-unavailable-text',[model.unavailable?.text,model.unavailable?.note].filter(Boolean).join(' '));
  chartHost?.replaceChildren();feedList?.replaceChildren();$('cn-live-chips')?.replaceChildren();
  liveWeekScrub=null;renderLiveWeights(false);paintLiveWeekScrub(null);set('cn-live-week-memory','');
  {const slider=$('cn-live-week-scrub');if(slider)slider.hidden=true}
  $('cn-live-legend')?.replaceChildren();
  set('cn-live-price','—');set('cn-live-dir-title',model.unavailable?.title||'');
  set('cn-live-dir-sub','');set('cn-live-dir-source','');
  return;
 }
 if(notice)notice.hidden=true;
 set('cn-live-price',model.price.text);set('cn-live-quote',model.price.quote);
 $('cn-live-chips')?.replaceChildren(...model.chips.map(c=>{
  const chip=liveSpan('cn-live-chip',c.text,{'data-tone':c.tone});
  const label=document.createElement('small');label.textContent=c.label;chip.append(label);return chip;
 }));
 const dir=$('cn-live-dir');if(dir)dir.dataset.tone=model.headline.tone;
 set('cn-live-arrow',model.headline.arrow);
 set('cn-live-dir-title',model.headline.title);
 set('cn-live-dir-sub',model.headline.sub);
 set('cn-live-dir-source',model.headline.source);
 // v8 live week: realized closes since Monday, the current path in one continuous envelope and the
 // week's remembered live paths as a fading trail. Only validated snapshots are drawn.
 const width=chartHost?.clientWidth||360;
 const week=liveWeekModel(model,feeds?.kompasLiveWeek??null,{maxTrail:width<520?14:24});
 $('cn-live-legend')?.replaceChildren(...(week?.legend||[]).map(item=>{
  const li=document.createElement('li');
  li.append(liveSpan('cn-live-swatch','',{'data-key':item.key,'aria-hidden':'true'}),document.createTextNode(item.label));
  return li;
 }));
 const chart=chartHost&&week?liveWeekChart(week,{width}):null;
 const svg=chart?svgNode(chart.root):null;
 chartHost?.replaceChildren(...(svg?[svg]:[]));
 set('cn-live-week-memory',week?[week.labels.memory.replace(/\.$/,'')+'.',week.labels.note].join(' '):'');
 set('cn-live-week-frozen',week?.labels.frozenLink||'');
 const slider=$('cn-live-week-scrub');
 liveWeekScrub=chart?{model:week,layout:chart.layout,svg,stop:null}:null;
 if(slider){
  slider.hidden=!chart;
  slider.setAttribute('aria-label',week?.labels.scrub||'');
  slider.setAttribute('aria-valuemax',String(Math.max(0,(week?.stops.length||1)-1)));
 }
 renderLiveWeights(!!chart);
 paintLiveWeekScrub(null);
 feedList?.replaceChildren(...model.feed.map(item=>{
  const li=document.createElement('li');li.className='cn-live-cm';li.dataset.now=String(item.now);li.dataset.kind=item.kind;
  li.append(liveSpan('cn-live-dot','',{'aria-hidden':'true'}));
  const head=document.createElement('div');head.className='cn-live-cm-head';
  head.append(liveSpan('cn-live-when',item.when));
  if(item.deviation.text)head.append(liveSpan('cn-live-dev',item.deviation.text,{'data-tone':item.deviation.tone}));
  const text=document.createElement('p');text.textContent=item.text;
  const foot=document.createElement('div');foot.className='cn-live-cm-foot';
  if(item.since)foot.append(liveSpan('cn-live-since',item.since.text,{'data-tone':item.since.tone}));
  foot.append(liveSpan('cn-live-author',item.author));
  li.append(head,text,foot);
  return li;
 }));
}

// Official issuance/freshness and latest completed market observation are
// deliberately separate clocks. Never use site rebuild time as market time.
function renderSourceClocks(){
 const lang=document.documentElement.lang==='en'?'en':'da';
 const reading=kompasSourceClockReadback({compass:feeds?.compass,view,lang});
 set('cn-source-headline',reading.headline);
 const important=importantStatusLine({compass:feeds?.compass,view,lang});
 const line=$('cn-important-status');
 if(line){
  line.hidden=!important;
  const lead=$('cn-important-status-lead'),body=$('cn-important-status-text');
  if(lead)lead.textContent=lang==='en'?'Important status: ':'Vigtig status: ';
  if(body)body.textContent=important?.text||'';
  line.dataset.tone=important?.tone||'missing';
 }
 set('cn-source-context',reading.context);
 set('cn-source-explanation',reading.explanation);
 set('cn-source-technical-label',lang==='en'?
  'Publication and source details':'Udgivelse og kildegrundlag');
 const group=document.querySelector('.cn-source-summary');
 if(group){
  group.dataset.tone=reading.tone;
  group.dataset.officialStatus=reading.official.status;
  group.dataset.observationStatus=reading.observation.status;
  group.dataset.hourlyStatus=reading.hourlyStatus;
  group.setAttribute('aria-label',lang==='en'?
   'Compass source and price evidence':'Kompas-vurdering og prisgrundlag');
 }
}
/**
 * This week in the cycle, shown without pretending a frozen weekly
 * reference is a currently verified stage. All 7 tier postures come from
 * the existing Official capitalization ladder via source-verified PATH.
 */
function renderCycleSource(){
 const lang=document.documentElement.lang==='en'?'en':'da';
 const en=lang==='en';
 const cycleView=publicationQualifiedObservationView({compass:feeds?.compass,view,publicationLineage:feeds?.publicationLineage});
 const model=cycleSourceReadback({view:cycleView,lang});
 renderCycleMap(document,{view:cycleView,latest:feeds?.latest,compass:feeds?.compass,lang});
 // Section 02: full ten-step route only when the PATH runtime admitted a phase reference;
 // otherwise one honest line instead of a heading over an empty list.
 renderCyclePhaseSection(document,{latest:feeds?.latest,lang});
 renderCycleParticipation(document,feeds?.latest,feeds?.compass,{lang});
 set('cn-cycle-health',model.weekLabel);
 set('cn-cycle-meaning',model.meaning);
 set('cn-cycle-reason',model.reason||model.nextMeaning||
  (en?'Source unavailable':'Afventer kilde'));
 const root=$('official-path-view');
 if(root){
  root.dataset.cycleSourceState=model.state;
  root.dataset.referenceKind=model.referenceKind;
 }
 const nowLabel=document.querySelector('#official-path-view [data-exp-t="pathNow"]');
 if(nowLabel)nowLabel.textContent=model.referenceKind==='FROZEN_WEEK_REFERENCE'?
   (en?'Last documented weekly reference':'Seneste dokumenterede ugereference'):
   (en?'Verified market phase':'Verificeret markedsfase');
 const source=$('premium-path-source');
 if(source){
  source.textContent=model.weekLabel;
  if(model.rawSource)source.title=model.rawSource;
  else source.removeAttribute('title');
 }
 // Only the existing source-issued tier IDs and actions. No stage progression,
 // BUY inference, timing or MEMES proxy from MICROCAPS.
 const rotation=$('premium-rotation');
 if(rotation){
  rotation.replaceChildren();
  for(const entry of model.rotation){
   const li=document.createElement('li');
   li.className='rotation-tier cn-cycle-tier';
   li.dataset.stance=entry.state;
   const name=document.createElement('b');
   name.textContent=entry.label;
   const state=document.createElement('strong');
   state.textContent=entry.action;
   li.append(name,state);
   rotation.append(li);
  }
  if(!model.rotation.length){
   const li=document.createElement('li');
   li.className='path-empty';
   li.textContent=en?'Rotation status unavailable':'Rotationsstatus afventer kilde';
   rotation.append(li);
  }
 }
}
function paint(){
 const lang=document.documentElement.lang==='en'?'en':'da';
 try{view=feeds?inspectOfficialPublicFeeds(feeds.latest,feeds.compass,{lang}):null}
 catch{view=null}
 // Official source gate remains upstream. An expired issuer can never be
 // refreshed via a newer Pages bundle timestamp or cached prior DOM text.
 const protectionReadback=renderProductExperience(view,feeds,lang);
 renderSwingRotation($('swing-rotation-overview'),readSwingRotation(view,feeds?.compass,{lang}),{lang});
 renderCycleSource();
 // Repeated unavailable checkpoint labels carry no additional evidence.
 for(const [primary,secondary] of [['premium-path-now','premium-path-source'],
   ['premium-path-next','premium-path-gate'],['premium-path-alt','premium-path-alt-status']]){
  const a=$(primary),b=$(secondary);
  if(a&&b)b.hidden=a.textContent.trim()===b.textContent.trim();
 }
 renderSourceClocks();
 renderQuickDecision();
 renderRiskQuick(protectionReadback);
 renderOverview();
 renderReader();
 const forwardReadback=renderHorizonStatus();
 renderAltMilestone();
 horizons();
 renderForward(forwardReadback);
 // Compact cycle edge rows restate the SAME Forward Path matrix and Pullback
 // readback rendered above; no separate source, number or probability.
 renderCycleEdge(document,{matrix:forwardReadback?.matrix,pro:protectionReadback,
  truth:kompasTruthBanner(feeds?.compass,{lang,weeklyAligned:feeds?.compass?.weekly_context?.status==='ALIGNED'&&
   feeds.compass.weekly_context.forecast_week===view?.weekly?.forecast_week}),
  compass:feeds?.compass,lang});
 renderReentry();
 sourceRows();
 mondayReadback();
 renderLiveForecast();
 const c=view?.compass,w=view?.weekly;
 const fresh=c?.state==='FRESH'&&c?.permit_path_live_gates===true;
 const weekly=w?.state==='DEGRADED'?t(' · Ugens datagrundlag er ufuldstændigt',' · Weekly data is incomplete'):
   w?.state==='OK'?'':t(' · Ugens data er ikke tilgængelige',' · Weekly data is unavailable');
 const expires=feeds?.compass?.full_stack?.official_freshness?.valid_until_utc;
 const deadline=Date.parse(expires);
 const validUntil=Number.isFinite(deadline)?time(expires):'—';
 const expired=!fresh&&expiredOfficial({compass:feeds?.compass,view});
 const expiredTime=Number.isFinite(deadline)?new Date(deadline).toLocaleString(
   lang==='en'?'en-GB':'da-DK',
   {timeZone:'Europe/Copenhagen',day:'2-digit',month:'short',hour:'2-digit',minute:'2-digit'}
 )+(lang==='en'?' (Copenhagen time)':' (dansk tid)'):'—';
 const last=feeds?.compass?.issued_at_utc;
 const sourceAgeAtIssue=originalSourceAgeLabel(feeds?.compass,{lang,valid:fresh});
 // Until the first load has ended nothing is known about the source: keep the waiting text, never a verdict.
 set('pro-source-status',!feeds&&!failed?t('Kontrollerer officiel kilde og gyldighed…','Checking the official source and its validity…'):
   failed?t('Indlæsning mislykkedes · ingen aktuel handling','Source fetch failed · no current action'):
   fresh?t('Aktuel vurdering · opdateret ','Current verified outlook · updated ')+time(last)+
         t(' · gyldig til ',' · valid until ')+validUntil+weekly+sourceAgeAtIssue:
   expired?t('Ingen aktuel vurdering: Seneste Kompas-vurdering udløb ','No current outlook: last Compass issue expired ')+expiredTime+
     t('. Ingen aktuel handling. Afventer ny verificeret udgivelse.','. No current action. Awaiting a new verified issue.')+weekly:
   t('Ingen aktuel vurdering: data er for gamle, mangler eller passer ikke til denne uge','No current outlook: data are too old, missing or do not match this week')+weekly);
 const gate=fresh&&view?.path?.state==='SOURCE_BOUND'?safe(view.path.next_gate):'UNAVAILABLE';
 set('pro-next-gate',t('Næste bekræftelse: ','Next confirmation: ')+(gate==='UNAVAILABLE'?
   t('Afventer pålidelige data','Awaiting reliable data'):gate));
 const root=$('compass-pro');if(root){
  root.dataset.sourceCurrent=fresh?'true':'false';
  root.dataset.sourceState=fresh?'FRESH':expired?'EXPIRED':'UNAVAILABLE';
  root.dataset.weeklyHealth=w?.state||'UNAVAILABLE';
  // Distinguish first unhydrated paint from an actually fetched but invalid
  // public source, so browser checks never mistake pending HTTP for expiry.
  root.dataset.publicFeedHydrated=feeds&&!failed?'true':'false';
 }
 const proNav=document.querySelector('[data-premium-nav="compass"]');
 if(proNav)proNav.textContent=lang==='en'?'Compass PRO':'Kompas PRO';
 const heading=$('pro-heading');if(heading)heading.textContent=lang==='en'?'Compass PRO':'Kompas PRO';
 const intro=$('compass-pro')?.querySelector('.cn-pro-intro > p');
 if(intro)intro.textContent=lang==='en'?
  'Current market direction, risk and what could change the outlook. Missing or outdated data are clearly marked.':
  'Aktuel markedsretning, risiko og hvad der kan ændre udsynet. Manglende eller gamle data vises tydeligt.';
 // Only neutral presentation labels; all action, SELL, risk, state, price and
 // source-provenance labels remain produced by existing PRO/source modules.
 const copy=lang==='en'?{
  risk:'Advanced · detailed risk and sources',
  horizon:'Time horizons',
  owner:'Official Compass only',
  time:'Horizon',direction:'Direction',action:'Source posture'
 }:{
  risk:'Avanceret · detaljer, risici og kilder',
  horizon:'Tidshorisonter',
  owner:'Kun officielt Kompas',
  time:'Tid',direction:'Retning',action:'Kildens position'
 };
 const summary=document.querySelector('#compass-pro .cn-pro-more > summary');
 if(summary)summary.textContent=copy.risk;
 const title=$('pro-horizon-heading');if(title)title.textContent=copy.horizon;
 set('pro-horizon-owner',copy.owner);
 const header=$('pro-horizon-table')?.querySelectorAll('th');
 if(header?.length===3){header[0].textContent=copy.time;header[1].textContent=copy.direction;header[2].textContent=copy.action}
}
async function load(){
 if(inflight)return;
 inflight=true;
 const my=++request;
 const controller=new AbortController();
 const timeout=setTimeout(()=>controller.abort(),10000);
 try{
  const source=async url=>{
   const r=await fetch(url,{cache:'no-store',redirect:'error',credentials:'omit',signal:controller.signal});
   if(!r.ok)throw Error('CN_OFFICIAL_PUBLIC_SOURCE_UNAVAILABLE');
   return r.json();
  };
  // Original CN release lineage is INDEPENDENT and optional to the daily
  // Official readback. A failed lineage GET must suppress only the weekly
  // numeric summary, never turn a valid Kompas action into a data outage.
  // Kompas live (KOMPAS_LIVE_PATH_v1) is optional too: a missing or failed GET shows
  // only the calm live-card UNAVAILABLE state, never an Official Compass outage.
  // The week memory (KOMPAS_LIVE_WEEK_v1) is optional as well: without it the live card draws
  // the current path only and says that the week memory is unavailable.
  const [[latest,compass],publicationLineage,kompasLive,kompasLiveWeek]=await Promise.all([
   Promise.all(assets.map(source)),
   source(new URL('../../data/publication-lineage.json',import.meta.url)).catch(()=>null),
   source(new URL('../../data/kompas-live.json',import.meta.url)).catch(()=>null),
   source(new URL('../../data/kompas-live-week.json',import.meta.url)).catch(()=>null)
  ]);
  if(my===request){feeds={latest,compass,publicationLineage,kompasLive,kompasLiveWeek};failed=false}
 }catch{
  if(my===request){feeds=null;failed=true}
 }finally{
  clearTimeout(timeout);inflight=false;paint();
 }
}
// A trader may switch lens BETWEEN periodic clock checks. Re-evaluate the
// official source expiry synchronously on every lens interaction, never
// replay a cached 'FRESH' action after its owner validity deadline.
initProductExperience(()=>{
 const lang=document.documentElement.lang==='en'?'en':'da';
 try{view=feeds?inspectOfficialPublicFeeds(feeds.latest,feeds.compass,{lang}):null}
 catch{view=null}
 return {view,feeds,lang};
});
// Keep headline source banner/gate synchronized on a trader-lens click.
// initProductExperience already evaluates the eligibility for the action;
// this final paint also invalidates the visible SOURCE CURRENT badge and gate.
// The UI changes what is READ, never what the original market owner issues.
document.querySelectorAll('[data-cn-reader-horizon]').forEach(button=>
 button.addEventListener('click',()=>{
   const id=button.getAttribute('data-cn-reader-horizon');
   if(VIEWS.some(v=>v.id===id)){selectedReaderHorizon=id;paint()}
 }));
document.querySelectorAll('[data-cn-reader-lens]').forEach(button=>
 button.addEventListener('click',()=>{
   const lens=button.getAttribute('data-cn-reader-lens');
   if(lens==='swing'||lens==='hodl'){selectedReaderLens=lens;paint()}
 }));
document.querySelectorAll('[data-investor-lens]').forEach(button=>
 button.addEventListener('click',paint));
bindLiveWeekScrub();
document.querySelectorAll('[data-cn-live-asset]').forEach(button=>
 button.addEventListener('click',()=>{
   const asset=button.getAttribute('data-cn-live-asset');
   if(asset==='BTC'||asset==='ETH'){liveAsset=asset;renderLiveForecast()}
 }));
document.querySelectorAll('[data-cn-live-hz]').forEach(button=>
 button.addEventListener('click',()=>{
   const hz=Number(button.getAttribute('data-cn-live-hz'));
   if([1,3,7].includes(hz)){liveHz=hz;renderLiveForecast()}
 }));
// Redraw the live chart at its real width (also when the Kompas tab becomes visible).
let liveWidth=0;
const liveChartHost=$('cn-live-chart');
if(liveChartHost&&typeof ResizeObserver==='function'){
 new ResizeObserver(entries=>{
  const width=Math.round(entries[0]?.contentRect?.width||0);
  if(width&&width!==liveWidth){liveWidth=width;renderLiveForecast()}
 }).observe(liveChartHost);
}
document.addEventListener('cn:languagechange',paint);
document.addEventListener('visibilitychange',()=>{if(!document.hidden)load()});
window.addEventListener('focus',()=>{if(!document.hidden)load()});
const clock=setInterval(paint,CLOCK_RECHECK_MS);
const refresh=setInterval(()=>{if(!document.hidden)load()},SOURCE_RECHECK_MS);
window.addEventListener('pagehide',()=>{clearInterval(clock);clearInterval(refresh)});
paint();
load();

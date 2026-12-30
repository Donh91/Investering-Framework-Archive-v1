/* Cycle Navigator Premium product alignment, read-only presentation.
 * Official source, week join, source expiry and score authority remain upstream.
 * Never infer a trading action, pullback probability, phase ETA or proof seal.
 */
import {officialBullBear} from './official-bullbear.mjs';
import {officialPullbackStage} from './official-pullback-stage.mjs';
import {officialPathView} from './official-path.mjs';
import {compassProReadback,compassProLabels,livePullbackStageMatches} from './compass-pro-readback.mjs';

const RISK=['NORMAL','BUILDING','ELEVATED','HIGH','CONFIRMED'];
const STAGE_LABELS={
 da:['Normal','Opbygning','Forhøjet','Høj','Bekræftet'],
 en:['Normal','Building','Elevated','High','Confirmed']
};
export function riskStageLabel(stage,lang='da'){
 const index=RISK.indexOf(stage);return index<0?'UNAVAILABLE':STAGE_LABELS[lang==='en'?'en':'da'][index];
}
const TXT={
 da:{
  unavailable:'UTILGÆNGELIG',action:'Handling nu',direction:'Aktuelt momentum · ikke prognose',bull:'Bull',bear:'Bear',
  balance:'Officiel evidensbalance, ikke sandsynlighed eller handelssignal',
  risk:'Tilbagefald · officiel risikoklasse',severity:'Trin i fem kategorier, ikke procent eller sandsynlighed',
  sell:'SELL / TRIM',distribution:'Distribution',window:'Muligt kildevindue',quality:'Evidenskvalitet',
  impact:'Påvirkning på BTC, ETH, large, mid, small, micro og memes er ikke individuelt verificeret',
  noSell:'Pullback er ikke en selvstændig salgstilladelse',
  holder:'HODL / beskyttelse',active:'Aktiv / swing',micro:'Micro / meme',
  holderNote:'Følg den officielle salgsvurdering, distribution og risikoen for tilbagefald. En overvågningsstatus er ikke automatisk et salgssignal.',
  activeNote:'Adskil aktuelt momentum fra officiel handling. Kontrollér kildevindue og ugyldiggørelse før positionering.',
  microNote:'Høj beta kræver særskilt aktivering. Microcaps kan aldrig give MEMES en handelstilladelse; afvent egne kildesignalers status.',
  info:'Visningsfokus ændrer kun forklaring, ikke signal, risikomodel eller kilde.',
  pathNow:'Aktuelt checkpoint',pathNext:'Næste bekræftelse',pathWatch:'Altseason-overvågning',
  pathUnavailable:'Aktuel cyklusfase ikke verificeret',pathNote:'Blå: kun kildeunderbygget reference. Rav: ubekræftet næste betingelse. Grå: ingen dokumenteret progression.',
  pathGate:'Næste kildebetingelse',pathNoEta:'Ingen verificeret ETA',pathFrozen:'Frossen ugereference, ikke bekræftet faseovergang',
  rotation:'Denne uges kapitalrotation',wait:'Ikke bekræftet',source:'Kilde',
  rangeFamily:'Price Range · kildescore',directionFamily:'Direction / Flow / Rotation',pullbackFamily:'Pullback Edge',rangeEligible:'Officielt scorecard · ikke uafhængigt forseglet',rangeUnavailable:'Ingen færdig kildekontrolleret score',edgeUnavailable:'Ingen verificeret offentlig Edge-score',
  proofTitle:'Få en uafhængig AI-gennemgang',proofInfo:'Læsere kan lade deres egen AI kontrollere originale prognoser, hashbindinger, observationer og scores. Dette er ikke en AI-certificering eller en ny modelvurdering.',
  proofButton:'Kopiér auditinstruks',proofCopied:'Auditinstruks kopieret',proofFailure:'Markér og kopiér teksten nedenfor',
  proofStatus:'Uafhængig ex-ante-forsegling afventer dokumentation. Price Range ≠ Direction/Rotation/Pullback Edge.',
  proofOpen:'Åbn ChatGPT',proofArchive:'Åbn offentligt proof-arkiv',
  proofRangeMeaning:'Scoren gælder kun de seks afsluttede BTC/ETH-prisvinduer efter den eksisterende 70/30-metode. Den er ikke en score for køb/sælg, markedsretning eller kommende uger.',
  proofCoverageMeaning:'Datadækning tæller observerede timer, ikke korrekte forudsigelser. 168/168 er derfor ikke 100 % prognosepræcision.',
  proofFirstKnown:'Før udfald',proofFirstCopy:'Original prognose og udstedelsestid skal være fastlåst',
  proofOngoing:'Undervejs',proofOngoingCopy:'Kun kildeverificerede faktiske observationer tæller',
  proofAfter:'Efter udløb',proofAfterCopy:'Kun modne og godkendelige resultater får score',
  proofSix:'Vis de seks historiske vinduer og deres oprindelige værdier',
  proofLiveEyebrow:'DENNE UGE · KILDEBUNDET',proofLiveTitle:'Løbende kontrol af prisvinduer',
  proofLiveExplainer:'Dag 1–2, 3–4 og 5–7. Samme 70/30-metode som den afsluttede uge. Foreløbige tal er ikke en godkendt slutscore.',
  proofLiveMissing:'Denne uges kvalificerede timeopgørelse mangler. Ingen løbende score vises.',
  proofLiveStale:'Sidste prisobservation er forældet. Løbende scoring vises først med friske verificerede data.',
  proofLiveFresh:'Oprindeligt fastlåst · verificerede observationer',
  proofLivePending:'Afventer',proofLiveClosed:'Vindue lukket · foreløbig',proofLiveTracking:'Under observation · foreløbig',
  proofLiveDegraded:'Mangelfuld datadækning',proofLiveWindow:'Dag',proofLiveHours:'timer observeret',proofLiveNoScore:'Ingen kvalificeret score endnu',
  pathPage:'Markeds­cyklussen',pathIntro:'Cyklusrejsen og kapitalrotationen. Ingen selvstændige handlesignaler eller opdigtede datoer.',pathStepsTitle:'10 trin. Én sammenhængende rejse.',pathConditional:'Et observationsvindue er ikke en bekræftet dato.',rotationCaveat:'Et HOLD er ikke en bekræftet fase. Memes kræver særskilt kilde.',altNote:'Kun et betinget observationsmål, aldrig en automatisk nedtælling.',interpretation:'Min fortolkning · ugegrundlag og kilder',protection:'Pullback, beskyttelse & re-entry',contextNote:'Master Monday og forskning er baggrund, ikke officielle køb/sælg-signaler.',
  proofPrompt:'Uafhængig kildeaudit af Cycle Navigator: Åbn følgende OFFENTLIGE arkiver. Læs README, v2/scorebook-index.json og latest_readback. For hver påstand: hent ORIGINAL prognose ved præcist source_commit, kontroller offentlig CN-identitet, forecast_week, offentliggørelsestid før outcome, byte-eksakt SHA-256, gældende 70/30-metode, 168-timers dækning og seks frosne BTC/ETH-vinduer. Skeln Price Range-præcision fra Direction/Flow/Rotation og Pullback Edge, som kan være ABSTAIN/PENDING. Kontroller censur, fejl, datamangler og baseline. Kræv uafhængigt verificeret timestamp og immutable release før VERIFIED. Rapporter PASS/FAIL/UNVERIFIED med konkrete kilde-URL\'er; gæt aldrig manglende data.'
 },
 en:{
  unavailable:'UNAVAILABLE',action:'Official action now',direction:'Current momentum · not a forecast',bull:'Bull',bear:'Bear',
  balance:'Official evidence balance, not probability or trading permission',
  risk:'Pullback · official risk class',severity:'Five ordinal categories, not a percent or event probability',
  sell:'SELL / TRIM',distribution:'Distribution',window:'Possible source window',quality:'Evidence quality',
  impact:'Tier-by-tier impact on BTC, ETH, large, mid, small, micro and memes is not independently verified',
  noSell:'A pullback watch never independently authorizes selling',
  holder:'HODL / protect',active:'Active / swing',micro:'Micro / meme',
  holderNote:'Watch the official sell assessment, distribution and pullback. Watch status does not automatically mean exit.',
  activeNote:'Separate current momentum from official action. Verify the source window and invalidation before positioning.',
  microNote:'High beta needs its own confirmation. Microcap status never authorizes MEMES; await dedicated source confirmation.',
  info:'This lens changes presentation only, never action, source authority or risk classification.',
  pathNow:'Current checkpoint',pathNext:'Next confirmation',pathWatch:'Altseason watch',
  pathUnavailable:'Current cycle phase unverified',pathNote:'Blue: sourced reference only. Amber: unconfirmed next gate. Grey: no documented progression.',
  pathGate:'Next source condition',pathNoEta:'No verified ETA',pathFrozen:'Frozen weekly reference, not a confirmed phase transition',
  rotation:'This week’s capital rotation',wait:'Unconfirmed',source:'Source',
  rangeFamily:'Price Range · source score',directionFamily:'Direction / Flow / Rotation',pullbackFamily:'Pullback Edge',rangeEligible:'Official scorecard · not independently sealed',rangeUnavailable:'No eligible completed source score',edgeUnavailable:'No verified public Edge score',
  proofTitle:'Ask an independent AI to audit',proofInfo:'Readers can use their own AI to examine original forecasts, source hashes, observations and scores. This is not AI certification or a new performance claim.',
  proofButton:'Copy audit instructions',proofCopied:'Audit instructions copied',proofFailure:'Select and copy the prompt below',
  proofStatus:'Independent ex-ante sealing remains unproven. Price Range ≠ Direction/Rotation/Pullback Edge.',
  proofOpen:'Open ChatGPT',proofArchive:'Open public proof archive',
  proofRangeMeaning:'The score covers only the six completed BTC/ETH price windows under the existing 70/30 method. It does not rate buy/sell calls, direction or future weeks.',
  proofCoverageMeaning:'Coverage counts observed hours, not correct predictions. 168/168 does not mean 100% forecast accuracy.',
  proofFirstKnown:'Before outcome',proofFirstCopy:'Original forecast and issue time must be frozen',
  proofOngoing:'During week',proofOngoingCopy:'Only source-verified real observations count',
  proofAfter:'After maturity',proofAfterCopy:'Only mature eligible outcomes receive a score',
  proofSix:'View six historical windows and original source values',
  proofLiveEyebrow:'THIS WEEK · SOURCE-BOUND',proofLiveTitle:'Live price-window accountability',
  proofLiveExplainer:'Days 1–2, 3–4 and 5–7. The same 70/30 method as the settled week. Running values are not final settled scores.',
  proofLiveMissing:'Eligible current-week hourly evidence is unavailable. No running score is shown.',
  proofLiveStale:'Last price observation is stale. Running scores require fresh verified evidence.',
  proofLiveFresh:'Originally frozen · verified observations',
  proofLivePending:'Pending',proofLiveClosed:'Window ended · provisional',proofLiveTracking:'Tracking · provisional',
  proofLiveDegraded:'Incomplete source coverage',proofLiveWindow:'Days',proofLiveHours:'observed hours',proofLiveNoScore:'No eligible running score yet',
  pathPage:'The market cycle',pathIntro:'The cycle journey and capital rotation. No independent trading signals or invented dates.',pathStepsTitle:'Ten stages. One coherent journey.',pathConditional:'A watch window is not a confirmed arrival date.',rotationCaveat:'HOLD is not a confirmed phase. MEMES require a dedicated source.',altNote:'Only a conditional watch target, never an automatic countdown.',interpretation:'My interpretation · weekly evidence and sources',protection:'Pullback, protection & re-entry',contextNote:'Master Monday and research are context, not official buy/sell signals.',
  proofPrompt:'Independently audit Cycle Navigator using these PUBLIC GitHub archives. Read README, v2/scorebook-index.json and latest_readback. For each claim fetch ORIGINAL frozen forecast at its exact source_commit; check public CN identity, forecast_week, pre-outcome publication, byte-exact SHA-256, established 70/30 Price Range method, 168-hour eligibility and six original BTC/ETH forecast windows. Keep Price Range precision separate from Direction/Flow/Rotation and Pullback Edge, which can be ABSTAIN/PENDING. Inspect censoring, missing evidence, base rates and controls. Require independently verifiable timestamp and immutable release before saying VERIFIED. Output PASS/FAIL/UNVERIFIED with primary-source URLs. Never fill missing data.'
 }
};
Object.assign(TXT.da,{
 pathOrientation:'01 / UGENS ORIENTERING',
 pathOrientationTitle:'Hvor står markedet?',
 pathReferenceLabel:'Kildebaseret · ingen faseprognose',
 pathCycleEyebrow:'02 / MARKEDSCYKLUS',
 pathCycleIntro:'Ti mulige faser. Kun dokumenterede referencer bliver markeret.',
 pathLegendReference:'Frosset ugereference',
 pathLegendWatch:'Ubekræftet næste betingelse',
 pathLegendNeutral:'Ingen dokumenteret progression',
 pathStageReference:'Ugereference · ikke bekræftet faseovergang',
 pathStageNext:'Betinget observationspunkt',
 pathStageNeutral:'Ikke verificeret',
 pathRotationIntro:'Syv aktivgrupper, vurderet hver for sig.',
 pathSourcesCopy:'Bygger på offentlig Cycle Navigator, Kompas og verificerede markedsobservationer. Kildevisning er ikke bevis for en faseovergang eller en handelstilladelse.',
 pathSourceTitle:'KILDER & METODE',
 pathSourceSummary:'Grundlaget bag vurderingen',
 pathSourceCN:'Cycle Navigator',
 pathSourceCompass:'Kompas',
 pathSourceArchive:'Resultatarkiv',
 pathSourceMissing:'Uge- og Kompasgrundlag afventer verificering',
 pathObservedMissing:'Intet verificeret timesluk at vise',
 pathObservedLabel:'Seneste dokumenterede timesluk',
 pathRotationUnknown:'Afventer kilde',
 pathRotationStatus:'Kildestatus',
 pathRotationNoEta:'Ingen dokumenteret tidsramme'
});
Object.assign(TXT.en,{
 pathOrientation:'01 / WEEKLY ORIENTATION',
 pathOrientationTitle:'Where does the market stand?',
 pathReferenceLabel:'Source-backed · no phase forecast',
 pathCycleEyebrow:'02 / MARKET CYCLE',
 pathCycleIntro:'Ten possible stages. Only documented references are highlighted.',
 pathLegendReference:'Frozen weekly reference',
 pathLegendWatch:'Unconfirmed next condition',
 pathLegendNeutral:'No documented progression',
 pathStageReference:'Weekly reference · not a confirmed transition',
 pathStageNext:'Conditional watch point',
 pathStageNeutral:'Unverified',
 pathRotationIntro:'Seven asset groups, each assessed independently.',
 pathSourcesCopy:'Based on public Cycle Navigator, Compass and verified market observations. Source presentation does not confirm a phase transition or permit trading.',
 pathSourceTitle:'SOURCES & METHOD',
 pathSourceSummary:'Evidence behind the reading',
 pathSourceCN:'Cycle Navigator',
 pathSourceCompass:'Compass',
 pathSourceArchive:'Public results archive',
 pathSourceMissing:'Weekly and Compass source context awaiting verification',
 pathObservedMissing:'No verified hourly close to display',
 pathObservedLabel:'Latest documented hourly close',
 pathRotationUnknown:'Awaiting source',
 pathRotationStatus:'Source status',
 pathRotationNoEta:'No verified time horizon'
});
const ROTATION_KEYS=[
 ['BTC','BTC'],['ETH','ETH'],['LARGE_CAPS','LARGE'],
 ['MID_CAPS','MID'],['SMALL_CAPS','SMALL'],
 ['MICROCAPS','MICRO'],['MEMES','MEMES']
];
// Fixed structural sequence, not a claim of capital flowing between tiers.
export function pathRotationDisplay(path,lang='da'){
 const t=txt(lang),m=new Map((path?.eligible?path.rotation:[]).map(x=>[x.key,x]));
 return ROTATION_KEYS.map(([key,label])=>{
  const original=m.get(key);
  const allowed=['HOLD','WAIT','HARD_WAIT','UNAVAILABLE'];
  const action=allowed.includes(original?.action)?original.action:'UNAVAILABLE';
  return {key,label,source:!!original&&action!=='UNAVAILABLE',
   action:action==='UNAVAILABLE'?t.pathRotationUnknown:
    action==='HARD_WAIT'?(lang==='da'?'AFVENT / DEFENSIV':'WAIT / DEFENSIVE'):
    action==='WAIT'?(lang==='da'?'AFVENT':'WAIT'):action,
   time:t.pathRotationNoEta};
 });
}
/* Intentionally public-facing, read-only and independently freshness-bound.
 * A weekly CN issue and a valid public hourly closing feed are different
 * authorities. Neither is a forecast, stage transition, or current action. */
export function pathSourceReadback(view,latest,lang='da',now=Date.now()){
 const t=txt(lang),w=view?.weekly;
 // Exactly the SAME selector used by the displayed PATH reference rail.
 const eligible=pathModel(view,lang).eligible;
 const weekly=eligible?'CN #'+w.public_issue_number+' · '+w.forecast_week:t.pathSourceMissing;
 const live=latest?.public_live_precision,path=live?.hourly_price_path,quotes=live?.price_quote_labels;
 const status=live?.contract==='CN_PUBLIC_LIVE_PRICE_PRECISION_v1'&&
   path?.contract==='CN_PUBLIC_HOURLY_PRICE_PATH_v1'&&
   path?.source==='HOURLY_SPOT_PASS_ONLY'&&
   path?.semantics==='OBSERVED_HOURLY_CLOSE_NOT_A_PROSPECTIVE_FORECAST'&&
   path.forecast_week===live.forecast_week&&path.public_issue_number===live.public_issue_number&&
   live.forecast_week===w?.forecast_week&&live.public_issue_number===w?.public_issue_number&&
   quotes?.contract==='CN_PUBLIC_PRICE_QUOTE_LABELS_v1'&&
   quotes.actual_native_spot?.BTC==='USDT'&&quotes.actual_native_spot?.ETH==='USDT'&&
   quotes.conversion_applied===false&&
   Array.isArray(path.BTC)&&path.BTC.length>0&&
   Array.isArray(path.ETH)&&path.ETH.length>0&&
   path.BTC.at(-1)?.observed_at_utc===path.observed_through_utc&&
   path.ETH.at(-1)?.observed_at_utc===path.observed_through_utc&&
   typeof path.BTC.at(-1)?.close==='number'&&Number.isFinite(path.BTC.at(-1).close)&&path.BTC.at(-1).close>0&&
   typeof path.ETH.at(-1)?.close==='number'&&Number.isFinite(path.ETH.at(-1).close)&&path.ETH.at(-1).close>0;
 const observedTime=status?Date.parse(path.observed_through_utc):NaN;
 const validTime=Number.isFinite(observedTime)&&observedTime>0&&observedTime<=now&&
   Date.parse(live.live_as_of_utc)===observedTime;
 const formatted=validTime?new Date(observedTime).toLocaleString(
   lang==='da'?'da-DK':'en-GB',
   {timeZone:'Europe/Copenhagen',day:'2-digit',month:'short',
    hour:'2-digit',minute:'2-digit'}):null;
 return {eligible,weekly,observed:formatted?
   t.pathObservedLabel+' · '+formatted+' · BTC/USDT':t.pathObservedMissing,
   quoteVerified:!!formatted};
}
const URLS=[
 'https://github.com/Donh91/CycleNavigator-scores',
 'https://github.com/Donh91/CycleNavigator-scores/blob/main/v2/scorebook-index.json',
 'https://github.com/Donh91/Investering-Framework-Archive-v1/tree/main/05_CYCLE_NAVIGATOR/public_scorecards',
 'https://github.com/Donh91/CycleNavigator-scores/issues/2'
];
const txt=(l)=>TXT[l==='en'?'en':'da'];
const safe=(s)=>typeof s==='string'&&s.trim()?s.trim().slice(0,450):null;
// Exact, source-visible presentation label for a verified Official action.
// Unrecognised codes are never reinterpreted as BUY/HOLD/SELL.
export function presentOfficialAction(code,eligible,lang='da'){
 const da=lang!=='en';
 if(!eligible||typeof code!=='string'||!code.trim()||code==='UNAVAILABLE'||code==='UTILGÆNGELIG')
   return {label:da?'AFVENTER KILDE':'AWAITING SOURCE',code:null,verified:false,
      explanation:da?'Ingen aktuel kildeverificeret handling.':'No current source-verified action.'};
 const known={
   HOLD_WAIT:[da?'AFVENT':'WAIT',da?'Officielt afventsignal, ingen ny køb/sælg-tilladelse.':'Official wait state, no new buy or sell authorization.'],
   HOLD:[da?'HOLD':'HOLD',da?'Officiel HOLD-vurdering.':'Official HOLD assessment.'],
   BUY:[da?'BUY':'BUY',da?'Officiel BUY-kode, ingen porteføljeeksekvering.':'Official BUY code, no portfolio execution.'],
   SELL:[da?'SELL':'SELL',da?'Officiel SELL-kode, ingen porteføljeeksekvering.':'Official SELL code, no portfolio execution.']
 };
 const found=Object.prototype.hasOwnProperty.call(known,code)?known[code]:null;
 return found?{label:found[0],code,verified:true,explanation:found[1]}:
    {label:code.slice(0,40),code,verified:true,
     explanation:da?'Uændret officiel kildekode.':'Unmodified official source code.'};
}
export function decisionModel(view,official,lang='da'){
 const t=txt(lang);
 const eligible=view?.compass?.state==='FRESH'&&view?.compass?.permit_path_live_gates===true&&
   official?.contract==='PUBLIC_COMPASS_PROJECTION_v1'&&official?.data_status==='OK';
 const current=eligible?official:null;
 const inherited=current?.full_stack?.truth_banner?.inherited===true;
 const bb=current?officialBullBear(current,'1_3d'):null;
 const risk=current?officialPullbackStage(current,{forecast_week:view.weekly?.forecast_week},lang):null;
 const riskIndex=livePullbackStageMatches(view,current,risk)&&RISK.includes(risk.sourceRiskState)?
   RISK.indexOf(risk.sourceRiskState):-1;
 return {
  eligible:!!current,action:safe(view?.compass?.action_now)&&current?view.compass.action_now:t.unavailable,
  direction:current?(safe(current.market_now?.directional_state)||t.unavailable):t.unavailable,
  bull:bb?.bull??null,bear:bb?.bear??null,bias:bb?.bias??t.unavailable,
  riskIndex,riskState:riskIndex<0?t.unavailable:risk.sourceRiskState,
  riskLabel:inherited?risk.stageLabel:riskIndex<0?t.unavailable:risk.stageLabel,
  riskWindow:riskIndex<0?t.unavailable:(risk.etaLabel||t.unavailable),
  riskQuality:riskIndex<0?t.unavailable:risk.qualityLabel,
  sell:current?(safe(current.sell_assessment?.state)||t.unavailable):t.unavailable,
  distribution:current&&!inherited?(safe(current.protection_tracker?.distribution_risk)||t.unavailable):t.unavailable
 };
}
export function pathModel(view,lang='da'){
 const t=txt(lang),p=view?.path;
 const eligible=p?.state==='SOURCE_BOUND'&&view?.compass?.state==='FRESH'&&
   view?.compass?.permit_path_live_gates===true&&
   p.source_issue===view?.weekly?.public_issue_number&&
   p.source_week===view?.weekly?.forecast_week&&
   p.source_identity===view?.compass?.compass_id&&
   Array.isArray(p.full_phases)&&p.full_phases.length===10;
 const sourcePhases=Array.isArray(p?.full_phases)&&p.full_phases.length===10?
   p.full_phases:officialPathView(null,{lang}).full_phases;
 const phases=sourcePhases.map((x,i)=>({key:safe(x.key)||String(i),label:safe(x.label)||t.unavailable,
    kind:eligible&&p.current_checkpoint?.key===x.key&&p.current_checkpoint?.status==='FROZEN_WEEK_REFERENCE'?'reference':
      eligible&&p.next_checkpoint?.key===x.key?'next':'unverified'}));
 return {eligible,phases,now:eligible?(safe(p.current_checkpoint?.label)||t.pathUnavailable):t.pathUnavailable,
   next:eligible?(safe(p.next_checkpoint?.label)||t.wait):t.wait,
   gate:eligible?(safe(p.next_gate)||t.wait):t.wait,
   alt:eligible?(safe(p.altseason?.target)||t.wait):t.wait,
   altStatus:eligible?(safe(p.altseason?.status)||t.wait):t.wait,
   rotation:eligible&&Array.isArray(p.rotation)?p.rotation.map(x=>({
     key:safe(x.key)||t.unavailable,action:safe(x.action)||t.unavailable,
     eta:safe(x.eta)||t.pathNoEta})):[],
   source:eligible?('CN #'+p.source_issue+' · '+p.source_week+' · '+p.source_identity):t.unavailable};
}
export function cycleLadderDisplay(path,lang='da'){
 const collapsed=!path?.phases?.some(x=>x.kind==='reference'||x.kind==='next');
 const watch=path?.eligible===true&&path.altStatus==='WATCH_ONLY';
 return {collapsed,hideAltseason:collapsed&&!watch,
  message:lang==='en'?(watch?'Current cycle phase not verified.':'Current cycle phase and altseason timing are unavailable. Awaiting verified evidence.'):(watch?'Aktuel cyklusfase ikke verificeret.':'Aktuel cyklusfase og altseason-timing er utilgængelig. Afventer verificeret kilde.')};
}
// Pure source-safety selector, not a new forecasting/scoring engine.
export function priceSequenceModel(view,latest,now=Date.now()){
 const src=latest?.public_live_precision;
 if(src?.contract!=='CN_PUBLIC_LIVE_PRICE_PRECISION_v1'||
    src?.authority!=='PUBLIC_FORECAST_ACCOUNTABILITY_ONLY_NO_PORTFOLIO_AUTHORITY'||
    src?.score_family!=='PRICE_RANGE_PRECISION'||
    src?.forecast_week!==view?.weekly?.forecast_week||
    src?.public_issue_number!==view?.weekly?.public_issue_number||
    src?.formula!=='70pct_containment_plus_30pct_jaccard'||
    !src?.window_scores||typeof src.window_scores!=='object')
  return {state:'UNAVAILABLE',week:null,windows:[]};
 const asOf=Date.parse(src.live_as_of_utc);
 const sla=Number(src.freshness_sla_minutes);
 if(!Number.isFinite(asOf)||asOf>now||!Number.isFinite(sla)||sla<=0)
  return {state:'UNAVAILABLE',week:null,windows:[]};
 const state=now-asOf>sla*60000?'STALE':'FRESH';
 const names=[['day_1_2','1–2'],['day_3_4','3–4'],['day_5_7','5–7']];
 const windows=names.map(([key,days])=>{
   const x=src.window_scores[key]||{};
   const phase=['NOT_STARTED','LIVE','COMPLETE','DEGRADED'].includes(x.phase)?x.phase:'UNAVAILABLE';
   const hours=Number.isInteger(x.observed_hours)&&x.observed_hours>=0?x.observed_hours:null;
   const expected=Number.isInteger(x.expected_hours_final)&&x.expected_hours_final>0?x.expected_hours_final:null;
   const qualified=state==='FRESH'&&['LIVE','COMPLETE'].includes(phase)&&
     x.coverage_complete_to_date===true&&x.rows_scored===2&&x.rows_total===2&&
     hours!==null&&expected!==null&&hours<=expected&&
     typeof x.score_to_date==='number'&&Number.isFinite(x.score_to_date)&&
     x.score_to_date>=0&&x.score_to_date<=100;
   return {key,days,phase,hours,expected,score:qualified?x.score_to_date:null,
     state:qualified?(phase==='COMPLETE'?'CLOSED_PROVISIONAL':'LIVE_PROVISIONAL'):
       phase==='DEGRADED'?'DEGRADED':'PENDING'};
 });
 return {state,week:src.forecast_week,asOf:src.live_as_of_utc,windows};
}
export function publicAuditPrompt(lang='da'){
 return txt(lang).proofPrompt+'\n\n'+URLS.join('\n')+'\n';
}
const set=(id,value)=>{const el=document.getElementById(id);if(el)el.textContent=String(value??'—')};
const holder=(id)=>document.getElementById(id);
function reset(id){const el=holder(id);if(el)el.replaceChildren();return el}
function element(tag,cls,text){const e=document.createElement(tag);if(cls)e.className=cls;if(text!==undefined)e.textContent=String(text);return e}
let selectedLens='holder';
export function renderProductExperience(view,feeds,lang='da'){
 const t=txt(lang),decision=decisionModel(view,feeds?.compass,lang),path=pathModel(view,lang);
 for(const el of document.querySelectorAll('[data-exp-t]')){
  const value=t[el.dataset.expT];if(typeof value==='string')el.textContent=value;
 }
 const readable=presentOfficialAction(decision.action,decision.eligible,lang);
 set('premium-now-action',readable.label);
 set('premium-action-code',readable.code?'OFFICIAL · '+readable.code:readable.explanation);
 const actionDescription=holder('premium-action-meaning');
 if(actionDescription)actionDescription.textContent=readable.explanation;
 set('premium-now-direction',decision.direction==='UNKNOWN'?(lang==='en'?'Unknown direction':'Ukendt retning'):decision.direction);
 // An unavailable action explanation is already visible in its meaning line.
 const actionCode=holder('premium-action-code');if(actionCode)actionCode.hidden=!readable.verified;
 set('premium-sell',decision.sell);set('premium-distribution',decision.distribution);
 set('premium-bull',decision.bull===null?t.unavailable:String(decision.bull));
 set('premium-bear',decision.bear===null?t.unavailable:String(decision.bear));
 set('premium-bias',decision.bias);
 set('premium-balance-note',t.balance);
 // Premium compass dial encodes ONLY the existing verified 1–3d official
 // Bull/Bear ordinal evidence. A missing owner reading remains neutral.
 const dial=holder('premium-balance-dial');
 if(dial){
   const eligible=decision.bull!==null&&decision.bear!==null&&
      Number.isInteger(decision.bull)&&Number.isInteger(decision.bear)&&
      decision.bull>=0&&decision.bear>=0&&decision.bull+decision.bear===10;
   dial.dataset.state=eligible?'verified':'unavailable';
   dial.style.setProperty('--bull-angle',eligible?(decision.bull*36)+'deg':'0deg');
   // Pure visual mapping of the existing 0–10 source-owned evidence balance.
   // Bull=Bear=5 -> needle centered. Never a forecast probability or trade signal.
   dial.style.setProperty('--dial-needle-angle',eligible?((decision.bull-5)*14)+'deg':'0deg');
   dial.setAttribute('aria-label',eligible?
     (lang==='da'?'Officiel evidensbalance: Bull '+decision.bull+' af 10, Bear '+decision.bear+' af 10. Ikke en sandsynlighed.':
       'Official evidence balance: Bull '+decision.bull+' of 10, Bear '+decision.bear+' of 10. Not a probability.'):
     (lang==='da'?'Ingen verificeret Bull/Bear-evidensbalance':'No verified Bull/Bear evidence balance'));
 }
 const bars=reset('premium-balance-bars');
 if(bars){for(let i=0;i<10;i++){const e=element('span','balance-unit');
    e.dataset.side=decision.bull!==null?(i<decision.bull?'bull':'bear'):'unknown';bars.append(e)}}
 set('premium-risk-title',t.risk);set('premium-risk-name',decision.riskLabel);
 set('premium-risk-state',decision.riskState);
 set('premium-risk-detail',t.severity);
 set('premium-risk-window',t.window+': '+decision.riskWindow);
 set('premium-risk-quality',t.quality+': '+decision.riskQuality);
 set('premium-risk-impact',t.impact);
 set('premium-sell-caveat',t.noSell);
 // Approved Kompas PRO display. No client-side forecast/sell/re-entry engine.
 const pro=compassProReadback(view,feeds?.compass,{lang});
 const labels=compassProLabels(lang);
 for(const [id,text] of [
  ['pro-stage-label',labels.stage],['pro-quality-label',labels.quality],
  ['pro-eta-label',labels.eta],['pro-depth-label',labels.depth],
  ['pro-window-label',labels.window],['pro-review-label',labels.review],
  ['pro-guidance-label',labels.guidance],['pro-guidance-caveat',labels.guidanceCaveat],
  ['pro-price-title',labels.priceTitle],['pro-price-week-label',labels.priceWeek],
  ['pro-btc-label',labels.btc],['pro-eth-label',labels.eth],
  ['pro-price-caveat',labels.rangeCaveat],['pro-forward-title',labels.longTitle],
  ['pro-horizon-label',labels.horizon]
 ])set(id,text);
 set('pro-risk-stage',pro.severity===null?pro.riskLabel:(String(pro.severity)+'/5 · '+pro.riskLabel));
 set('pro-risk-quality',pro.evidenceQuality);
 set('pro-onset-eta',pro.onsetEta);
 set('pro-depth',pro.depth);
 set('pro-watch-window',pro.watchWindow);
 set('pro-next-review',pro.nextReview);
 set('pro-guidance',pro.guidance);
 const source=pro.sourceWeekly;
 const asMoney=n=>Number.isFinite(n)&&n>0?'$'+new Intl.NumberFormat(lang==='en'?'en-US':'da-DK',{maximumFractionDigits:0}).format(n):'—';
 const amount=r=>r?asMoney(r.low)+' – '+asMoney(r.high):'—';
 set('pro-range-week',source.week||labels.rangeUnavailable);
 set('pro-price-btc',amount(source.btc));set('pro-price-eth',amount(source.eth));
 set('pro-price-status',source.status==='FROZEN_CURRENT_WEEK'?labels.sourceLive:
  source.status==='FROZEN_FUTURE_WEEK'?labels.sourceFuture:
  source.status==='HISTORICAL_FROZEN_WEEK'?labels.sourceHistorical:labels.sourceUnavailable);
 const forward=reset('pro-forward-rows');
 if(forward)for(const entry of pro.forecastRows){
  const tr=document.createElement('tr');
  for(const value of [entry.horizon,entry.btc?amount(entry.btc):labels.rangeUnavailable,
                      entry.eth?amount(entry.eth):labels.rangeUnavailable])
    tr.append(element('td','',value));
  forward.append(tr);
 }
 const steps=reset('premium-risk-steps');
 const riskIndex=pro.severity===null?-1:pro.severity-1;
 if(steps){RISK.forEach((s,i)=>{const e=element('span','risk-step',riskStageLabel(s,lang));
   e.dataset.sourceState=s;
   e.dataset.current=String(i===riskIndex);e.dataset.prior=String(i<riskIndex);
   steps.append(e)})}
 set('premium-lens-heading',t[selectedLens]);set('premium-lens-note',t[selectedLens+'Note']);
 set('premium-lens-caveat',t.info);
 for(const b of document.querySelectorAll('[data-investor-lens]')){
  const key=b.dataset.investorLens;b.textContent=t[key];b.setAttribute('aria-pressed',String(selectedLens===key));
 }
 const publicSource=pathSourceReadback(view,feeds?.latest,lang);
 set('premium-path-now',path.now);set('premium-path-next',path.next);
 set('premium-path-gate',path.gate);set('premium-path-alt',path.alt);
 // v2.4S-final: display label only; the UNAVAILABLE enum is unchanged in data, validators and tests.
 set('premium-path-alt-status',path.altStatus==='UNAVAILABLE'?(lang==='en'?'Unavailable':'Ikke tilgængelig'):path.altStatus);
 set('premium-path-source',path.eligible?t.pathFrozen:t.pathUnavailable);
 set('premium-path-source-summary',publicSource.weekly);
 set('premium-path-observed',publicSource.observed);
 set('premium-path-explainer',t.pathNote);set('premium-path-eta',t.pathNoEta);
 const root=holder('view-path')||holder('official-path-view');
 if(root)root.dataset.evidence=path.eligible?'reference':'unverified';
 const rail=reset('premium-path-rail');
 const cycleDisplay=cycleLadderDisplay(path,lang);
 if(root){root.dataset.cycleLadderState=cycleDisplay.collapsed?'UNAVAILABLE':'REFERENCE';root.dataset.cycleAltseasonState=cycleDisplay.hideAltseason?'UNAVAILABLE':'WATCH_OR_REFERENCE';}
 if(rail&&cycleDisplay.collapsed){rail.append(element('li','path-empty',cycleDisplay.message));}
 else if(rail){path.phases.forEach((x,i)=>{
    const e=element('li','path-node'),name=element('strong','path-phase-label',x.label);
    e.dataset.kind=x.kind;e.dataset.phase=x.key;
    const status=x.kind==='reference'?t.pathStageReference:
      x.kind==='next'?t.pathStageNext:t.pathStageNeutral;
    const number=element('span','path-number',String(i+1).padStart(2,'0'));
    const state=element('span','path-phase-state',status);
    e.append(number,name,state);
    rail.append(e);
   });
   if(path.phases.length===0)rail.append(element('li','path-empty',t.pathUnavailable));}
 const rot=reset('premium-rotation');
 if(rot){for(const x of pathRotationDisplay(path,lang)){
    const item=element('li','rotation-tier');
    item.dataset.source=x.source?'source':'unavailable';
    item.dataset.tier=x.key;
    item.append(element('span','rotation-tier-label',x.label),
      element('strong','rotation-tier-action',x.action),
      element('small','rotation-tier-time',x.time));
    rot.append(item);
   }}
 // Render this week's existing published *provisional* price-range sequences.
 // They do not imply Direction/Rotation or Pullback Edge, nor final weekly score.
 const seq=priceSequenceModel(view,feeds?.latest);
 const seqRoot=reset('proof-live-windows');
 set('proof-live-week',seq.week||t.unavailable);
 set('proof-live-status',seq.state==='UNAVAILABLE'?t.proofLiveMissing:
   seq.state==='STALE'?t.proofLiveStale:t.proofLiveFresh);
 if(seqRoot){
   for(const item of seq.windows){
     const box=element('article','proof-live-window');
     box.dataset.state=item.state;
     const top=element('div','proof-live-window-head');
     top.append(element('span','proof-live-window-day',t.proofLiveWindow+' '+item.days));
     const state=item.state==='LIVE_PROVISIONAL'?t.proofLiveTracking:
       item.state==='CLOSED_PROVISIONAL'?t.proofLiveClosed:
       item.state==='DEGRADED'?t.proofLiveDegraded:t.proofLivePending;
     top.append(element('small','',state));
     const score=element('strong','proof-live-window-score',
       item.score===null?'—':item.score.toLocaleString(lang==='da'?'da-DK':'en-US',{maximumFractionDigits:2})+'%');
     const count=element('span','proof-live-window-hours',
       item.hours===null||item.expected===null?t.proofLiveNoScore:
         item.hours+' / '+item.expected+' '+t.proofLiveHours);
     box.append(top,score,count);
     seqRoot.append(box);
   }
 }
 set('premium-proof-price-status',view?.completed_score?.state==='FINAL_PUBLIC_SCORECARD'?t.rangeEligible:t.rangeUnavailable);
 set('premium-proof-direction-status',t.edgeUnavailable);
 set('premium-proof-pullback-status',t.edgeUnavailable);
 set('premium-proof-title',t.proofTitle);set('premium-proof-info',t.proofInfo);
 set('premium-proof-status',t.proofStatus);set('premium-proof-button',t.proofButton);
 set('premium-proof-open',t.proofOpen);set('premium-proof-archive',t.proofArchive);
 const prompt=holder('premium-proof-prompt');if(prompt)prompt.value=publicAuditPrompt(lang);
 return pro;
}
export function initProductExperience(getContext){
 document.querySelectorAll('[data-investor-lens]').forEach(b=>b.addEventListener('click',()=>{
  selectedLens=['holder','active','micro'].includes(b.dataset.investorLens)?b.dataset.investorLens:'holder';
  const {view,feeds,lang}=getContext();renderProductExperience(view,feeds,lang);
 }));
 const copy=holder('premium-proof-copy');
 if(copy)copy.addEventListener('click',async()=>{
  const {lang}=getContext(),prompt=publicAuditPrompt(lang),box=holder('premium-proof-prompt');
  let success=false;
  try{if(navigator.clipboard?.writeText){await navigator.clipboard.writeText(prompt);success=true}}catch{}
  if(!success&&box){box.focus();box.select();try{success=document.execCommand('copy')}catch{}}
  set('premium-copy-status',success?txt(lang).proofCopied:txt(lang).proofFailure);
 });
}

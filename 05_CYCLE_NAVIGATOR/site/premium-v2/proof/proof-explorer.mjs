/**
 * Proof 2.1 · read-only SOURCE UI. No score calculations, AI attestation,
 * synthetic prices, "VERIFIED" promotion, or immutable source rewrites.
 */
import {sourceOnlyPriceRangeProof} from './price-range-proof.mjs';
import {sourceReadbackProofRows} from './public-source-links.mjs';
import {completedForecastReceipt,renderCompletedForecast} from './completed-forecast.mjs';
import {renderHistoryStrip} from './history-strip.mjs';
import {settledHold,unscoredLabel,weekStart} from './score-disposition.mjs';
import {SYSTEM_CUTOVER_UTC,cohortLabel,currentNewScoreCount} from '../system-cutover.mjs';
const $=id=>document.getElementById(id);
const HOME='https://raw.githubusercontent.com/Donh91/CycleNavigator-scores/main/';
const latest=new URL('../../data/latest.json',import.meta.url);
// Same-origin public scoreboard next to /data/. Resolved from the latest.json URL at runtime so
// the bundler does not copy the source file into /next/assets as a second, unverified copy.
const scoreboardUrl=new URL('../history-scoreboard.json',latest);
const INDEX=HOME+'v2/scorebook-index.json';
const RECEIPT=HOME+'v2/source-receipts/2026/2026-10-20_PUBLIC_READBACK.json';
let view=null,sourceSnapshot=null,scoreboard=null,expiryTimer=null,links=[],step='freeze',requestGeneration=0;
let completedKey=null,pendingBoard=null;
const SOURCE_RECHECK_MS=5*60*1000;
const label={
 freeze:['Oprindelig udstedelse og fastlåste intervaller.','Original freeze and unchanged source ranges.'],
 observed:['Efterfølgende observeret dækning, aldrig bagudkonstrueret.','Later observation coverage, never hindsight reconstruction.'],
 assess:['Kun kildeberegnede Price Range-resultater til dato.','Only source-reported Price Range scores to date.']
};
const local=(da,en)=>document.documentElement.lang==='en'?en:da;
const windowName={day_1_2:'D1–2',day_3_4:'D3–4',day_5_7:'D5–7'};
const integer=n=>Number(n).toLocaleString(document.documentElement.lang==='en'?'en-GB':'da-DK');
function node(tag,cls,text){const n=document.createElement(tag);if(cls)n.className=cls;
 if(text!==undefined)n.textContent=String(text);return n}
function score(n){return typeof n==='number'&&Number.isFinite(n)?n.toLocaleString(
 document.documentElement.lang==='en'?'en-GB':'da-DK',{maximumFractionDigits:2})+' %':'—'}
async function json(url){
 const response=await fetch(url,{credentials:'omit',cache:'no-store',redirect:'error',
   signal:AbortSignal.timeout(12000)});
 if(!response.ok)throw Error('SOURCE_HTTP_'+response.status);
 return response.json();
}
function focus(){
 const host=$('proof-focus');host.replaceChildren();
 if(view?.status!=='PROVISIONAL_SOURCE_READBACK'){
  host.textContent=local('Ingen verificerbar Price Range-kilde, derfor ingen præcisionsvisning.',
   'Price Range source unavailable; accuracy is not displayed.');
  return;
 }
 const rows=view.window_items;
 let text=local(...label[step]);
 if(step==='freeze')text+=' '+rows.map(w=>{
  const r=w.original_ranges.map(x=>x.asset+' '+integer(x.low)+'–'+integer(x.high)+(x.quote?' '+x.quote:'')).join(' / ');
  return windowName[w.window]+': '+r;
 }).join(' · ');
 if(step==='observed')text+=' '+rows.map(w=>
  windowName[w.window]+': '+w.observed_hours+'/'+w.expected_hours_final+
  'h').join(' · ');
 if(step==='assess'&&view.score_hold)text=view.forecast_week+' · '+unscoredLabel(view.score_hold,document.documentElement.lang);
 else if(step==='assess')text+=' '+rows.map(w=>
  windowName[w.window]+' '+(w.source_reported_score_to_date===null?unscoredLabel(w.source_score_status,document.documentElement.lang):score(w.source_reported_score_to_date))+' · '+
  (w.observed_complete?local('afsluttet','closed'):w.state==='PENDING'?local('ikke startet','not started'):local('foreløbig','provisional'))).join(' / ')+
  '. '+local('Ingen af tallene er uafhængigt Proof-seglet.',
             'None of these readings is independently proof-sealed.');
 host.textContent=text;
}
function renderWindows(){
 const host=$('proof-windows');host.replaceChildren();
 if(view?.status!=='PROVISIONAL_SOURCE_READBACK')return;
 for(const w of view.window_items){
  const pending=w.state==='PENDING';
  const unscored=w.source_reported_score_to_date===null;
  const card=node('article','proof-window');card.dataset.status=unscored?'unscored':w.observed_complete?'complete':'live';
  card.setAttribute('title',w.state);
  card.append(node('span','proof-kicker',windowName[w.window]+(unscored?'':' · '+(w.observed_complete?
   local('AFSLUTTET','CLOSED'):local('FORELØBIG','PROVISIONAL')))));
  card.append(unscored?node('p','',unscoredLabel(w.source_score_status,document.documentElement.lang)):
   node('strong','proof-score',score(w.source_reported_score_to_date)));
  card.append(node('p','',w.observed_hours+'/'+w.expected_hours_final+'h · '+
    local('observeret kildedækning','observed source coverage')));
  card.append(node('p','',w.observed_complete?
   local('Kildedækning afsluttet','Source coverage complete'):pending?
   local('Vinduet er ikke startet','Window has not started'):
   local('Observation fortsætter','Observation ongoing')));
  host.append(card);
 }
}
function renderSources(){
 const host=$('proof-sources');host.replaceChildren();
 const intro=node('p','',local(
  'GitHub-commits er navigations- og byte-referencer. Uden uafhængigt tidsvidne er disse prognosekopier foreløbige og ikke verificerede.',
  'GitHub commit SHAs identify bytes, not independent pre-outcome attestation. These mirrors remain provisional.'));
 host.append(intro);
 if(!links.length){host.append(node('p','',local('Ingen godkendt præcis kildebinding.','No eligible exact source binding.')));return}
 const body=node('div','proof-source-list');
 for(const r of links){
  const row=node('div','proof-source-row'),info=node('div','');
  info.append(node('strong','', 'CN #'+r.public_issue_number+' · '+r.forecast_week));
  info.append(node('small','', r.total_claims+' '+local('oprindelige udsagn','original claims')+
   ' · '+r.abstained_claims+' ABSTAIN · '+r.independent_proof_status));
  const a=node('a','',local('Original ↗','Original ↗'));
  a.href=r.source_url;a.target='_blank';a.rel='noopener noreferrer';
  row.append(info,a);body.append(row);
 }
 host.append(body);
}

function localizeProof(){
 const en=document.documentElement.lang==='en';
 const eyebrow=document.querySelector('.proof-eyebrow');if(eyebrow)eyebrow.textContent=en?
  'RESULTS / ORIGINAL → OBSERVED → SCORE':'RESULTATER / OPRINDELIG → OBSERVERET → SCORE';
 const steps=document.querySelector('.proof-steps');if(steps)steps.setAttribute('aria-label',en?'Proof steps':'Proof-trin');
 $('proof-windows').setAttribute('aria-label',en?'Three weekly price windows':'Tre ugentlige prisvinduer');
 const heading=$('proof-title');if(heading)heading.textContent=en?
  'Proof. Check what was actually forecast.':'Bevis. Se, hvad der faktisk blev forudsagt.';
 const sub=document.querySelector('.proof-head p');if(sub)sub.textContent=en?
  'Frozen original source, observed outcomes, and an inspectable method. No rewriting.':
  'Frosne kilder, observerede udfald, åben metode. Ingen omskrivning.';
 const map={freeze:en?'Original freeze':'Frossen kilde',
 observed:en?'Observed':'Observation',assess:en?'Score & source':'Score og kilde'};
 for(const button of document.querySelectorAll('[data-proof-step]')){
  const key=button.dataset.proofStep,id=key==='freeze'?'01':key==='observed'?'02':'03';
  button.replaceChildren(node('span','',id),document.createTextNode(map[key]||key));
 }
 const summary=document.querySelector('.proof-source-details summary');
 if(summary)summary.textContent=en?'Original GitHub sources and method':'Originale GitHub-kilder og metode';
 const link=document.querySelector('.proof-foot a');if(link)link.textContent=en?
  'Open public Proof archive ↗':'Åbn offentligt bevisarkiv ↗';
 const copy=$('proof-copy-audit');if(copy)copy.textContent=en?'Copy audit prompt':'Kopiér auditinstruktion';
}

function display(){
 // Re-derive freshness on every repaint, including language/tab interactions.
 view=sourceOnlyPriceRangeProof(withholdLive?null:sourceSnapshot,{now_utc:new Date().toISOString()});
 if(expiryTimer!==null){clearTimeout(expiryTimer);expiryTimer=null;}
 if(view?.status==='PROVISIONAL_SOURCE_READBACK'&&!view.source_stale){
  const ms=Date.parse(view.source_valid_until_utc)-Date.now()+1;
  if(ms>0&&ms<2147483000)expiryTimer=setTimeout(display,ms);
 }
 localizeProof();
 const available=view?.status==='PROVISIONAL_SOURCE_READBACK';
 const freshness=$('proof-freshness');
 freshness.dataset.freshness=available?(view.source_stale?'stale':'current'):'unavailable';
 freshness.textContent=available?
  (view.source_stale?'STALE':'CURRENT')+' · '+local('Observation','Observed')+' '+view.live_as_of_utc+
  ' · '+local('Friskhedsgrænse','Freshness limit')+' '+view.source_freshness_sla_minutes+
  ' min · '+local('gyldig til','valid until')+' '+view.source_valid_until_utc:
  local('Observationstid og kildefriskhed utilgængelig.','Observation time and source freshness unavailable.');
 $('proof-status').textContent=view?.score_hold?view.forecast_week+' · '+unscoredLabel(view.score_hold,document.documentElement.lang):available?
  local('FORELØBIG · '+view.forecast_week,'PROVISIONAL · '+view.forecast_week)+' · '+cohortLabel(view.freeze_issued_at_utc,document.documentElement.lang):
  local('KILDE MANGLER','SOURCE MISSING');
 $('proof-method').textContent=local(
  'Prisinterval: 70 % dækning + 30 % Jaccard. D1–2/D3–4/D5–7 er kildeberegnede tal til dato; retning og fordel er en separat familie, som i dag afstår (ABSTAIN). Ingen afkastgaranti.',
  'Price Range: 70% containment + 30% Jaccard. D1–2/D3–4/D5–7 are source-reported interim readings; Direction/Edge is a separate ABSTAIN/Proof family. Not a return prediction.'
 );
 const method=$('proof-method');
 if(view?.score_hold==='NOT_YET_SCORED'){
  method.textContent=local('En foreløbig score kræver bekræftede observationer efter frysningen for både BTC og ETH. Den endelige score kræver en afsluttet uge.',
   'An interim score requires confirmed observations after the freeze for both BTC and ETH. A final score requires a completed week.');
 }else if(view?.score_hold){
  method.textContent=local('De oprindelige intervaller og observationer er bevaret. Ugen indgår ikke i scorehistorikken.',
   'Original ranges and observations are preserved. This week is excluded from scored history.');
 }else{
  const newCount=currentNewScoreCount(view);
  method.textContent+=' '+local(
  'Systemskifte '+SYSTEM_CUTOVER_UTC+' (drift, ikke en ny prognosemetode). Nye kildeberegnede prisvinduer i denne uge: ',
  'Operational system cutover '+SYSTEM_CUTOVER_UTC+' (not a new forecasting method). New-system source-reported price windows this week: ')+
  (newCount===null?local('ikke verificeret','not verified'):String(newCount))+
  '. '+local('Berettigede scorer følger det oprindelige udstedelsestidspunkt.','Eligible scores use the original issuance time.');
 }
 document.querySelectorAll('[data-proof-step]').forEach(button=>{
  button.setAttribute('aria-pressed',String(button.dataset.proofStep===step));
 });
 renderWindows();focus();renderSources();
 // Last completed week (final score) beside the provisional current week.
 renderCompletedForecast(document,withholdFinal?null:sourceSnapshot,document.documentElement.lang,Date.now());
 // Earlier completed weeks from the public scoreboard; hidden when the data is missing or disagrees.
 return renderHistoryStrip(document,scoreboard,withholdFinal?null:sourceSnapshot,document.documentElement.lang,Date.now());
}
// The first publication and settlement can share the same live clock.
// Compare the two verified identities separately. Keep only the clocks
// across a withdrawal, never combine a receipt with another snapshot.
let observedClock=null,settledClock=null,withholdLive=false,withholdFinal=false;
function validIdentity(row,prior){
 const issue=row?.public_issue_number,week=row?.forecast_week;
 return Number.isInteger(issue)&&issue>0&&issue<10000&&typeof week==='string'&&
  Number.isFinite(weekStart(week))&&
  (!prior||((week===prior.forecast_week)===(issue===prior.public_issue_number)&&
    (week<prior.forecast_week)===(issue<prior.public_issue_number)));
}
function acceptProof(next){
 const current=sourceOnlyPriceRangeProof(next,{now_utc:new Date().toISOString()});
 const done=completedForecastReceipt(next);
 const live=current.status==='PROVISIONAL_SOURCE_READBACK',final=done.state==='FINAL';
 const earlier=(x,y)=>x.forecast_week<y.forecast_week||x.public_issue_number<y.public_issue_number;
 const projection=next?.public_series?.current_public_projection;
 if((projection||live)&&!validIdentity(projection,observedClock))throw Error('INVALID_PROOF_IDENTITY');
 if(live){
  const start=Date.parse(current.window_items[0].start_utc),thursday=new Date(start+3*86400000);
  const year=thursday.getUTCFullYear(),wk=Math.floor((thursday-Date.UTC(year,0,1))/604800000)+1;
  if(start%86400000||thursday.getUTCDay()!==4||current.forecast_week!==year+'-W'+String(wk).padStart(2,'0'))
   throw Error('INVALID_PROOF_CALENDAR');
 }
 if(live&&observedClock&&earlier(current,observedClock))return false;
 const series=next?.public_series?.latest_completed_score;
 const invalidFinal=series&&(!validIdentity(series,settledClock)||
  (!final&&(next.latest_completed_forecast!=null||next.public_scorecard!=null||
            (settledClock&&earlier(series,settledClock)))));
 // A conflicting or premature receipt can explain a missing score, but must
 // never move the recovery watermark. An actual fault week did settle.
 const disposition=final&&settledHold(done,next,Date.now());
 const verified=final&&!invalidFinal&&(!disposition||disposition==='SYSTEM_FAULT');
 if(final&&!invalidFinal&&settledClock&&earlier(done,settledClock))return false;
 const oldCutoff=live&&current.forecast_week===observedClock?.forecast_week&&
  Date.parse(current.live_as_of_utc)<observedClock.cutoff;
 // A valid final receipt can recover after a failure even if its own live
 // observation is behind. Show only that receipt, never rewind the live view.
 if(oldCutoff&&(!verified||(view?.status==='PROVISIONAL_SOURCE_READBACK'&&
    settledClock&&!earlier(settledClock,done))))return false;
 withholdLive=oldCutoff;
 withholdFinal=Boolean(invalidFinal);
 const identity=x=>({forecast_week:x.forecast_week,public_issue_number:x.public_issue_number});
 if(live&&!oldCutoff&&current.score_hold!=='IDENTITY_CONFLICT')
  observedClock={...identity(current),cutoff:Date.parse(current.live_as_of_utc)};
 if(verified)settledClock=identity(done);
 return true;
}
async function refreshLatest(){
 const request=++requestGeneration;
 try{
  const next=await json(latest);
  if(request!==requestGeneration)return;
  if(!acceptProof(next)){display();return}
  sourceSnapshot=next;
 }catch{
  if(request!==requestGeneration)return;
  sourceSnapshot=null;view={status:'UNAVAILABLE'};
 }
 // Keep an open tab aligned with a new settlement. Reuse an agreeing board, and
 // retry a missing or disagreeing one only on an existing source recheck.
 const done=withholdFinal?null:sourceSnapshot?.public_series?.latest_completed_score;
 const key=done?JSON.stringify([done.public_issue_number,done.forecast_week,done.status,done.price_range_score]):null;
 if(!sourceSnapshot||withholdFinal||key!==completedKey){completedKey=key;scoreboard=null;pendingBoard=null}
 const strip=display();
 if(!sourceSnapshot||withholdFinal||strip?.state==='OK'||pendingBoard)return;
 const read=json(scoreboardUrl).catch(()=>null);
 pendingBoard=read;
 read.then(board=>{
  if(read!==pendingBoard)return;
  pendingBoard=null;scoreboard=board;
  renderHistoryStrip(document,scoreboard,sourceSnapshot,document.documentElement.lang,Date.now());
 });
}
async function initialize(){
 await refreshLatest();
 // External links are optional and independent of the same-origin history read.
 try{
  const [index,receipt]=await Promise.all([json(INDEX),json(RECEIPT)]);
  links=sourceReadbackProofRows(index,receipt);
 }catch{links=[];}
 display();
}
document.querySelectorAll('[data-proof-step]').forEach(button=>
 button.addEventListener('click',()=>{step=button.dataset.proofStep;display()}));
$('proof-copy-audit')?.addEventListener('click',async()=>{
 const prompt=[
 'Audit Cycle Navigator PROOF from the original PUBLIC frozen source, never from this UI alone.',
 'Score family: PRICE_RANGE_PRECISION is separate from binary EDGE and investment returns.',
 'Forecast week: '+(view?.forecast_week||'UNAVAILABLE'),
 'Public CN issue: '+(view?.public_issue_number||'UNAVAILABLE'),
 'Source freeze timestamp: '+(view?.freeze_issued_at_utc||'UNAVAILABLE'),
 'Public sources: '+links.map(x=>x.source_url+' SHA256 '+x.source_sha256).join(' ; '),
 'Verify source issue, source_commit, bytes, pre-window publication evidence, hourly coverage, method (70/30), mature outcomes, source hash and independent timestamp anchor.',
 'Mark PROVISIONAL or ABSTAIN unless independently sealed. Do not reconstruct missing future expected closes.'
 ].join('\n');
 try{await navigator.clipboard.writeText(prompt);
  $('proof-copy-status').textContent=local('Kopieret','Copied');
 }catch{$('proof-copy-status').textContent=local('Kopiér manuelt fra kildeoversigten','Use sources above manually')}
});
document.addEventListener('cn:languagechange',()=>display());
// A restored document can receive visibilitychange before or after pageshow.
// Resume once, even when both fire, and keep the original five-minute cadence.
const startRecheck=()=>setInterval(()=>{if(!document.hidden)refreshLatest()},SOURCE_RECHECK_MS);
let sourceRecheck=startRecheck(),restoredVisible=false;
document.addEventListener('visibilitychange',()=>{
 if(document.hidden||restoredVisible){restoredVisible=false;return}
 if(sourceRecheck!==null)refreshLatest();
});
window.addEventListener('pagehide',()=>{
 clearInterval(sourceRecheck);sourceRecheck=null;
 ++requestGeneration;pendingBoard=null;
});
window.addEventListener('pageshow',event=>{
 if(!event.persisted||sourceRecheck!==null)return;
 sourceRecheck=startRecheck();
 restoredVisible=!document.hidden;
 display();
 if(restoredVisible)refreshLatest();
});
initialize();

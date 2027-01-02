/**
 * Completed weeks strip · read-only presenter of the public history scoreboard (no scoring).
 *
 * Source: /history-scoreboard.json (CN_PUBLIC_HISTORY_SCOREBOARD_V2). Each recent row is
 * written by scripts/cycle_navigator/materialize_public_scorecard.py from that week's
 * canonical public scorecard, and scripts/cycle_navigator/validate_public_series.py checks
 * the file in the Pages job (see ../../SCOREBOARD_PROVENANCE.md).
 *
 * Rules kept from the provenance policy:
 *  - eligible scores are shown exactly as published. Held weeks keep their place.
 *  - one scoring era only (Price Range precision); eras are never mixed;
 *  - no average, hit rate or other aggregate is derived across weeks;
 *  - completed weeks only: the current, unscored week can never appear;
 *  - the Results tab has no per-week held/missed field, so no week is classed as held or
 *    missed here (the latest week's held/missed text stays with its completed receipt).
 * Fail closed: any missing, malformed or disagreeing input returns UNAVAILABLE and the
 * strip is hidden. A row that fails validation ends the run; weeks are never skipped.
 */
import {settledHold,unscoredLabel} from './score-disposition.mjs';
export const HISTORY_STRIP_MAX=8;
export const HISTORY_STRIP_MIN=2;
const ERA='PRICE_PRECISION_PLUS_STRUCTURE_ANALYSIS';
const WEEK=/^\d{4}-W(?:0[1-9]|[1-4][0-9]|5[0-3])$/;
const PROVENANCE=/^PUBLIC_CN([1-9]\d{0,3})_(\d{4}-W\d{2})_DUAL_TRACK_SCORECARD$/;
const NUM='(\\d{1,3}(?:\\.\\d{1,6})?)';
const RANGE=new RegExp('^Combined '+NUM+' · BTC '+NUM+' · ETH '+NUM+'$');
const pct=x=>typeof x==='number'&&Number.isFinite(x)&&x>=0&&x<=100;
const issueNo=n=>Number.isInteger(n)&&n>0&&n<10000;
const off=reason=>({contract:'CN_PREMIUM_V2_COMPLETED_WEEKS_STRIP_v1',state:'UNAVAILABLE',reason,weeks:[]});

/** One scoreboard row -> {issue, week, score, btc, eth}, or null when anything is off. */
function readRow(row){
 if(!row||typeof row!=='object'||!issueNo(row.cn)||row.era!==ERA||
    row.structure_method!=='ANALYSIS_ONLY_NOT_SCORED'||row.overall!==null||row.allow_derived_overall!==false||
    typeof row.provenance!=='string'||typeof row.range_display!=='string')return null;
 const source=PROVENANCE.exec(row.provenance),range=RANGE.exec(row.range_display);
 if(!source||!range||Number(source[1])!==row.cn||!WEEK.test(source[2]))return null;
 const [score,btc,eth]=range.slice(1).map(Number);
 if(![score,btc,eth].every(pct))return null;
 return {public_issue_number:row.cn,forecast_week:source[2],price_range_score:score,btc_score:btc,eth_score:eth};
}

export function completedWeeksStrip(scoreboard,snapshot,{max=HISTORY_STRIP_MAX,now=Date.now()}={}){
 if(scoreboard?.contract!=='CN_PUBLIC_HISTORY_SCOREBOARD_V2'||scoreboard.authority!==false||
    scoreboard.policy?.open_issue_excluded!==true||scoreboard.policy?.cross_era_aggregate!==false||
    scoreboard.policy?.retroactive_rescoring!==false||!Array.isArray(scoreboard.records))return off('SCOREBOARD_INVALID');
 if(snapshot?.schema!=='CN_PUBLIC_SNAPSHOT_V2')return off('LATEST_SCHEMA_UNSUPPORTED');
 const current=snapshot.public_series?.current_public_projection,done=snapshot.public_series?.latest_completed_score;
 if(!issueNo(current?.public_issue_number)||!WEEK.test(String(current?.forecast_week)))return off('CURRENT_WEEK_UNKNOWN');
 if(!issueNo(done?.public_issue_number)||!WEEK.test(String(done?.forecast_week))||typeof done.status!=='string'||
    !/^FINAL(?:_|$)/.test(done.status)||!pct(done.price_range_score))return off('COMPLETED_WEEK_UNKNOWN');
 if(done.public_issue_number>=current.public_issue_number||done.forecast_week>=current.forecast_week)
  return off('NOT_BEFORE_CURRENT_WEEK');
 const limit=Number.isInteger(max)?Math.max(HISTORY_STRIP_MIN,Math.min(HISTORY_STRIP_MAX,max)):HISTORY_STRIP_MAX;
 // Index valid rows by issue. A duplicated issue is ambiguous, so it counts as invalid.
 const rows=new Map(),rejected=new Set();
 for(const raw of scoreboard.records){
  if(issueNo(raw?.cn)&&rows.has(raw.cn))rejected.add(raw.cn);
  const row=readRow(raw);
  if(row)rows.set(row.public_issue_number,row);else if(issueNo(raw?.cn))rejected.add(raw.cn);
 }
 for(const issue of rejected)rows.delete(issue);
 // Anchor on the completed week the public series attests; the scoreboard must agree with it.
 const latest=rows.get(done.public_issue_number);
 if(!latest)return off('LATEST_ROW_MISSING');
 if(latest.forecast_week!==done.forecast_week||Math.abs(latest.price_range_score-done.price_range_score)>1e-6)
  return off('LATEST_ROW_MISMATCH');
 const weeks=[latest];
 while(weeks.length<limit){
  const next=weeks[0],row=rows.get(next.public_issue_number-1);
  // Consecutive issues with strictly earlier weeks only; the first gap ends the strip.
  if(!row||row.forecast_week>=next.forecast_week)break;
  weeks.unshift(row);
 }
 if(weeks.length<HISTORY_STRIP_MIN)return off('HISTORY_TOO_SHORT');
 // Check the raw latest and all contiguous slots before removing any figures.
 const slots=weeks.map(row=>{
  const hold=settledHold(row,snapshot,now);
  return hold?{public_issue_number:row.public_issue_number,forecast_week:row.forecast_week,score_hold:hold}:row;
 });
 return {contract:'CN_PREMIUM_V2_COMPLETED_WEEKS_STRIP_v1',state:'OK',reason:null,weeks:slots,
  score_family:'PRICE_RANGE_PRECISION',aggregate:null,
  current_week_excluded:{public_issue_number:current.public_issue_number,forecast_week:current.forecast_week}};
}

/** Renders after #proof-completed. Hidden, empty and silent whenever the model is not OK. */
export function renderHistoryStrip(doc,scoreboard,snapshot,lang='da',now=Date.now()){
 const en=lang==='en',t=(da,e)=>en?e:da;
 let host=doc.getElementById('proof-history');
 if(!host){
  const anchor=doc.getElementById('proof-completed');
  if(!anchor||typeof anchor.after!=='function')return null;
  host=doc.createElement('section');host.id='proof-history';host.className='proof-history';
  anchor.after(host);
 }
 let model;
 try{model=completedWeeksStrip(scoreboard,snapshot,{now})}catch{model=off('READ_FAILED')}
 host.replaceChildren();host.dataset.state=model.state;host.hidden=model.state!=='OK';
 if(model.state!=='OK')return model;
 const node=(tag,cls,text)=>{const n=doc.createElement(tag);if(cls)n.className=cls;if(text!==undefined)n.textContent=String(text);return n};
 const num=v=>v.toLocaleString(en?'en-GB':'da-DK',{maximumFractionDigits:2})+' %';
 const first=model.weeks[0],last=model.weeks[model.weeks.length-1];
 host.setAttribute('aria-labelledby','proof-history-title');
 const title=node('h3','proof-kicker',model.weeks.some(w=>w.score_hold)?
  t('UGEHISTORIK · PRICE RANGE-PRÆCISION','WEEKLY HISTORY · PRICE RANGE PRECISION'):
  t('SENESTE '+model.weeks.length+' AFSLUTTEDE UGER · PRICE RANGE-PRÆCISION',
   'LAST '+model.weeks.length+' COMPLETED WEEKS · PRICE RANGE PRECISION'));
 title.id='proof-history-title';
 const list=node('ol','proof-history-weeks');
 list.setAttribute('aria-label',t('Afsluttede uger fra '+first.forecast_week+' til '+last.forecast_week+', ældste først',
  'Completed weeks from '+first.forecast_week+' to '+last.forecast_week+', oldest first'));
 for(const week of model.weeks){
  const item=node('li','proof-history-week');
  if(week===last&&!week.score_hold)item.dataset.latest='true';
  const label=node('span','proof-history-label');
  // The year is in the abbreviation title and the list label; the cell stays short for 390 px.
  const short=node('abbr','',week.forecast_week.slice(5));short.setAttribute('title',week.forecast_week);
  label.append(short,node('span','proof-history-issue','CN #'+week.public_issue_number));
  if(week.score_hold){
   item.dataset.state='unscored';
   const note=node('span','proof-history-label',unscoredLabel(week.score_hold,lang));
   note.style.overflowWrap='anywhere';
   item.append(label,note);list.append(item);continue;
  }
  const score=node('strong','proof-history-score',num(week.price_range_score));
  // Decorative magnitude of the same published score on its own 0–100 scale.
  const track=node('span','proof-history-track'),fill=node('i','');
  track.setAttribute('aria-hidden','true');fill.style.width=week.price_range_score+'%';track.append(fill);
  item.append(label,score,track);list.append(item);
 }
 host.append(title,list,node('p','proof-history-note',t(
  'Offentliggjorte ugescorer fra det offentlige scorekort, uændrede. Den igangværende uge er ikke med, og der beregnes intet gennemsnit på tværs af uger. Hver score er en formelscore 0–100 (70 % dækning + 30 % Jaccard), ikke en træfrate eller sandsynlighed.',
  'Published weekly scores from the public scoreboard, unchanged. The week in progress is not included, and no average is computed across weeks. Each score is a 0–100 formula score (70% containment + 30% Jaccard), not a hit rate or a probability.')));
 return model;
}

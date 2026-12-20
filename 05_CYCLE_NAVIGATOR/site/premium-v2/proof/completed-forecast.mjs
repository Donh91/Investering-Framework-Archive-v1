/**
 * Last completed CN forecast · read-only receipt presenter (no scoring).
 * Source: latest.json latest_completed_forecast (CN_PUBLIC_COMPLETED_FORECAST_RECEIPT_v1),
 * cross-checked against public_series.latest_completed_score and public_scorecard.
 * Never reads public_series.latest_published (last optional X post) or range_score
 * (a separately maintained pointer that can lag); those are not the completed week.
 */
import {faultSlotsThrough,settledHold,unscoredLabel} from './score-disposition.mjs';
const WEEK=/^\d{4}-W\d{2}$/;
const pct=x=>typeof x==='number'&&Number.isFinite(x)&&x>=0&&x<=100;
const off=reason=>({contract:'CN_PREMIUM_V2_COMPLETED_FORECAST_v1',state:'UNAVAILABLE',reason});
export function completedForecastReceipt(snapshot){
 if(snapshot?.schema!=='CN_PUBLIC_SNAPSHOT_V2')return off('LATEST_SCHEMA_UNSUPPORTED');
 const x=snapshot.latest_completed_forecast,s=snapshot.public_series?.latest_completed_score,
  cur=snapshot.public_series?.current_public_projection,card=snapshot.public_scorecard;
 if(x?.contract!=='CN_PUBLIC_COMPLETED_FORECAST_RECEIPT_v1')return off('RECEIPT_MISSING');
 if(!Number.isInteger(x.public_issue_number)||!WEEK.test(String(x.forecast_week))||
    typeof x.status!=='string'||!/^FINAL(?:_|$)/.test(x.status)||!pct(x.price_range_score))
  return off('RECEIPT_INVALID');
 // Public series index must attest the same final week and score.
 if(s?.public_issue_number!==x.public_issue_number||s?.forecast_week!==x.forecast_week||
    s?.status!==x.status||!pct(s?.price_range_score)||Math.abs(s.price_range_score-x.price_range_score)>1e-6)
  return off('SERIES_MISMATCH');
 // A completed week must precede the current public projection.
 if(!Number.isInteger(cur?.public_issue_number)||!WEEK.test(String(cur?.forecast_week))||
    x.public_issue_number>=cur.public_issue_number||x.forecast_week>=cur.forecast_week)
  return off('NOT_BEFORE_CURRENT_WEEK');
 let btc=null,eth=null,hours=null;
 if(card){
  const r=card.price_range_precision;
  if(card.contract!=='CN_PUBLIC_WEEKLY_SCORECARD_v1'||card.public_issue_number!==x.public_issue_number||
     card.forecast_week!==x.forecast_week||card.status!==x.status||!pct(r?.score)||
     Math.abs(r.score-x.price_range_score)>1e-6)return off('SCORECARD_MISMATCH');
  btc=pct(r.btc_score)?r.btc_score:null;eth=pct(r.eth_score)?r.eth_score:null;
  hours=Number.isInteger(r.actuals_hourly_coverage)?r.actuals_hourly_coverage:null;
 }
 return {contract:'CN_PREMIUM_V2_COMPLETED_FORECAST_v1',state:'FINAL',
  public_issue_number:x.public_issue_number,forecast_week:x.forecast_week,status:x.status,
  price_range_score:x.price_range_score,btc_score:btc,eth_score:eth,actuals_hourly_coverage:hours,
  proof_sealed:false};
}
/** Renders into a host element; the host is created after #proof-windows when absent. */
export function renderCompletedForecast(doc,snapshot,lang='da',now=Date.now()){
 const en=lang==='en',t=(da,e)=>en?e:da;
 let host=doc.getElementById('proof-completed');
 if(!host){
  const anchor=doc.getElementById('proof-windows');
  if(!anchor||typeof anchor.after!=='function')return null;
  host=doc.createElement('section');host.id='proof-completed';host.className='proof-completed';
  anchor.after(host);
 }
 const node=(tag,cls,text)=>{const n=doc.createElement(tag);if(cls)n.className=cls;if(text!==undefined)n.textContent=String(text);return n};
 const num=v=>v.toLocaleString(en?'en-GB':'da-DK',{maximumFractionDigits:2})+' %';
 const m=completedForecastReceipt(snapshot);
 host.replaceChildren();host.dataset.state=m.state;
 host.setAttribute('aria-label',t('Senest afsluttede uge','Last completed week'));
 const card=node('article','proof-window');card.dataset.status=m.state==='FINAL'?'complete':'pending';
 // There can be a new freeze before the previous scorecard exists. Keep
 // excluded weeks in that gap visible, without inserting a fictitious
 // settlement into the scoreboard or changing its newest raw identity.
 if(m.state==='FINAL'){
  const open=snapshot.public_series.current_public_projection;
  for(const slot of faultSlotsThrough(open,[])){
   if(slot.public_issue_number<=m.public_issue_number||slot.forecast_week<=m.forecast_week)continue;
   const gap=node('p','proof-history-note','CN #'+slot.public_issue_number+' · '+slot.forecast_week+' · '+unscoredLabel(slot.score_hold,lang));
   gap.dataset.state='unscored';host.append(gap);
  }
 }
 const hold=m.state==='FINAL'&&settledHold(m,snapshot,now);
 if(hold){
  host.dataset.state='UNSCORED';card.dataset.status='unscored';
  card.append(node('span','proof-kicker',t('SENESTE UGE I KILDEN','LATEST WEEK IN THE SOURCE')+' · CN #'+
   m.public_issue_number+' · '+m.forecast_week));
  card.append(node('p','',unscoredLabel(hold,lang)));
  host.append(card);
  return {state:'UNSCORED',forecast_week:m.forecast_week,public_issue_number:m.public_issue_number,score_hold:hold};
 }
 if(m.state!=='FINAL'){
  card.append(node('span','proof-kicker',t('SENEST AFSLUTTEDE UGE','LAST COMPLETED WEEK')));
  card.append(node('strong','proof-score','—'));
  card.append(node('p','',t('Ingen afsluttet uge kan vises uden matchende endelig scorekilde.',
   'No completed week is shown without a matching final score source.')));
  host.append(card);return m;
 }
 card.append(node('span','proof-kicker',t('SENEST AFSLUTTEDE UGE','LAST COMPLETED WEEK')+' · CN #'+
  m.public_issue_number+' · '+m.forecast_week+' · '+t('ENDELIG','FINAL')));
 card.append(node('strong','proof-score',num(m.price_range_score)));
 const parts=[t('Price Range-præcision','Price Range precision')];
 if(m.btc_score!==null)parts.push('BTC '+num(m.btc_score));
 if(m.eth_score!==null)parts.push('ETH '+num(m.eth_score));
 card.append(node('p','',parts.join(' · ')));
 card.append(node('p','',(m.actuals_hourly_coverage===168?t('Låst efter 168 observerede timer. ','Locked after 168 observed hours. '):'')+
  t('Ikke uafhængigt Proof-seglet.','Not independently proof-sealed.')));
 host.append(card);return m;
}

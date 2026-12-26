/**
 * KOMPAS LIVE · the live week (design v8). Pure view model and SVG description.
 *
 * One plot, one clock: the ISO week from Monday, the realized hourly closes, the current live
 * path as the hero line inside one continuous, feathered envelope, and the week's remembered live
 * paths as a fading trail behind it. Scrubbing shows which remembered path was live at an hour.
 *
 * Renders ONLY server-side numbers:
 *   data/kompas-live.json       KOMPAS_LIVE_PATH_v1 (through liveViewModel, already validated)
 *   data/kompas-live-week.json  KOMPAS_LIVE_WEEK_v1 (remembered snapshots + realized closes)
 * Nothing here computes a tilt, a band, a probability or a score. Curves between the producer's
 * daily points are monotone (they add no high, low or turn the producer did not issue) and are a
 * guide between daily points, not an hourly forecast. A trail line exists only for a snapshot that
 * passes validation; an invalid week file draws no trail at all (fail closed).
 * No DOM, no fetch, no timers. Danish first; English when lang === 'en'.
 */
import {formatInt} from './kompas-live.mjs';

export const WEEK_CONTRACT='KOMPAS_LIVE_WEEK_v1';
const HOUR=36e5,DAY=864e5,SLA=90*6e4;
const finite=v=>typeof v==='number'&&Number.isFinite(v);
const tr=(lang,da,en)=>lang==='en'?en:da;
const wire=v=>{
 if(typeof v!=='string'||!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$/.test(v))return NaN;
 const t=Date.parse(v);
 return Number.isFinite(t)&&new Date(t).toISOString().slice(0,19)+'Z'===v?t:NaN;
};
const clock=(t,lang,opts)=>new Intl.DateTimeFormat(lang==='en'?'en-GB':'da-DK',
 {timeZone:'Europe/Copenhagen',...opts}).format(new Date(t));
const wireOf=t=>new Date(t).toISOString().slice(0,19)+'Z';
const DAY_LABEL={da:['søn','man','tir','ons','tor','fre','lør'],en:['Sun','Mon','Tue','Wed','Thu','Fri','Sat']};
export const TRAIL_BUCKETS=6;
// nested fractions of the producer's lo/hi span: many thin layers read as one feathered fill
const ENVELOPE_STEPS=Array.from({length:16},(_,i)=>1-i/16.5);

/** Validated snapshots and realized closes for one asset, or a reason why the trail is withheld. */
export function readWeek(json,asset,{now,asOf}){
 const none=reason=>({ok:false,reason,snapshots:[],actual:null,total:0});
 if(!json||typeof json!=='object')return none('MISSING');
 if(json.contract!==WEEK_CONTRACT)return none('CONTRACT');
 const a=json.authority;
 if(!a||a.research_only!==true||a.compass_probability_claim!==false||a.official_forecast!==false||
    a.trading!==false||a.promotion!==false)return none('AUTHORITY');
 const ws=wire(json.week?.start_utc),we=wire(json.week?.end_utc);
 // Monday 00:00 UTC, anchored at 1970-01-05. A shifted seven-day span is not an ISO week.
 if(!Number.isFinite(ws)||(ws-4*DAY)%(7*DAY)!==0||we-ws!==7*DAY)return none('WEEK');
 // the live observation must belong to this week [ws, we): at Monday 00:00 UTC the old week is over
 if(!(asOf>=ws&&asOf<we))return none('OTHER_WEEK');
 if(json.status==='UNAVAILABLE')return none('UNAVAILABLE');
 const block=json.assets?.[asset];
 if(!block||!Array.isArray(block.snapshots)||!Array.isArray(block.actual))return none('ASSET');
 const actual=[];
 for(const p of block.actual){
  const t=Array.isArray(p)?wire(p[0]):NaN,v=Array.isArray(p)?p[1]:NaN;
  if(!Number.isFinite(t)||t%HOUR||!finite(v)||v<=0||t<ws||t>asOf||(actual.length&&t<=actual[actual.length-1][0]))return none('ACTUAL');
  actual.push([t,v]);
 }
 const snapshots=[];
 for(const s of block.snapshots){
  const issue=wire(s?.issue_hour_utc),issued=wire(s?.issued_at_utc);
  // point in time: an hourly bar of this week, written within the freshness window, never from the future
  if(!Number.isFinite(issue)||issue%HOUR||issue<ws||issue>=we||issue>asOf||!Number.isFinite(issued)||
     issued<issue||issued-issue>SLA||issued>now||!finite(s.p0)||s.p0<=0||!Array.isArray(s.days)||!s.days.length||
     (snapshots.length&&issue<=snapshots[snapshots.length-1].issue))return none('SNAPSHOT');
  const days=[];
  for(const d of s.days){
   const e=Array.isArray(d)?wire(d[0]):NaN;
   if(!Number.isFinite(e)||e<=issue||(days.length&&e<=days[days.length-1].e)||![d[1],d[2],d[3]].every(finite)||
      !(0<d[2]&&d[2]<=d[1]&&d[1]<=d[3]))return none('SNAPSHOT');
   days.push({e,centre:d[1],lo:d[2],hi:d[3]});
  }
  snapshots.push({issue,issued,p0:s.p0,days,flat:s.line==='FLAT',row:typeof s.row==='string'?s.row.slice(0,16):''});
 }
 return {ok:true,reason:snapshots.length?null:'EMPTY',snapshots,actual,total:snapshots.length,ws,we};
}

/**
 * The live-week model. `live` is the OK result of liveViewModel (same asset); `weekJson` may be
 * null or invalid, in which case the chart still shows the realized closes of kompas-live.json and
 * the current path, and says once that the week memory is unavailable.
 */
export function liveWeekModel(live,weekJson,{maxTrail=24}={}){
 const c=live?.chart;
 if(live?.state!=='OK'||!c||!c.days.length)return null;
 const lang=c.lang,asset=live.asset;
 let week=readWeek(weekJson,asset,{now:c.now,asOf:c.asOf});
 // The two independently fetched files claim the same observed closes. Do
 // not splice contradictory prices or let memory overwrite the current anchor.
 if(week.ok){
  const current=new Map(c.points);
  if(week.actual.some(([t,v])=>current.has(t)&&current.get(t)!==v))
   week={ok:false,reason:'ACTUAL_SOURCE_CONFLICT',snapshots:[],actual:null,total:0};
 }
 const monday=Math.floor((c.asOf-4*DAY)/(7*DAY))*7*DAY+4*DAY; // 1970-01-05 was a Monday
 const ws=week.ok?week.ws:monday,we=ws+7*DAY;
 const end=Math.max(we,c.days[c.days.length-1].e);
 // The two files are fetched independently, so the week file may be an hour or more behind. Its closes
 // are kept as they are (a missing hour stays missing); hours after its last close come from
 // kompas-live.json, so the line reaches the current observation and that hour is a scrub stop.
 const remembered=week.ok&&week.actual.length>1?week.actual:null;
 const lastRemembered=remembered?remembered[remembered.length-1][0]:-Infinity;
 const actual=(remembered?[...remembered,...c.points.filter(([t])=>t>lastRemembered)]:c.points).filter(([t])=>t>=ws&&t<=c.asOf);
 // the remembered path of the current hour is the hero line itself; the trail is everything before it
 const past=week.snapshots.filter(s=>s.issue<c.asOf);
 const step=Math.max(1,Math.ceil(past.length/Math.max(1,maxTrail)));
 const trail=past.filter((_,i)=>(past.length-1-i)%step===0);
 // The registered "live formula" labels of the live card are kept word for word (AGENTS.md section 4,
 // Kompas live exception): the line and the swing carry the labels liveViewModel already issues.
 const registered=key=>live.legend?.find(item=>item.key===key)?.label;
 // Inclusive UTC hour grid up to the live bar. readWeek validates unique issue hours.
 // A lagging file, missing closes or a thinned trail must never shrink this denominator.
 const hourSlots=Math.floor((c.asOf-ws)/HOUR)+1;
 const L={
  heading:tr(lang,'Live uge','Live week'),
  actual:registered('actual')||tr(lang,'Faktisk kurs','Actual price'),
  line:registered('line')||tr(lang,"live, Challenger B's formel (forsøg)","live, Challenger B's formula (trial)"),
  trail:tr(lang,'tidligere live-beregninger i ugen, ældst svagest','earlier live calculations this week, oldest faintest'),
  envelope:registered('frames')||tr(lang,"live, beregnet hver time med Challenger A's formel","live, calculated hourly using Challenger A's formula"),
  zone:registered('zone')||tr(lang,'Frossen ugeprognose','Frozen weekly forecast'),
  now:tr(lang,'Nu','Now'),
  scrub:tr(lang,'Gennemse ugens live prognoser time for time','Step through this week’s live forecasts hour by hour'),
  frozenLink:tr(lang,'Se den frosne ugeprognose','See the frozen weekly forecast'),
  memory:week.ok&&week.total?
   tr(lang,'Gemt liveprognose for '+week.total+' af '+hourSlots+' timepunkter hidtil i ugen',
      'Live forecasts recorded for '+week.total+' of '+hourSlots+' hourly timestamps so far this week'):
   week.ok?tr(lang,'Ingen live prognose er husket i denne uge.','No live forecast has been remembered this week.'):
   week.reason==='ACTUAL_SOURCE_CONFLICT'?
   tr(lang,'Ugens hukommelse er skjult på grund af uoverensstemmende timekurser. Kun den aktuelle live prognose og dens observationer vises.',
           'Week memory is hidden because of conflicting hourly closes. Only the current live forecast and its observations are shown.'):
   tr(lang,'Ugens hukommelse kan ikke vises lige nu. Grafen viser kun den aktuelle live prognose.',
           'The week memory cannot be shown right now. The chart shows only the current live forecast.'),
  note:week.ok&&week.total?
   tr(lang,'Svage linjer er tidligere prognoser, ældst svagest. Forsøgsvisning: husket, og scoret bagefter kun til kalibrering.',
      'Faint lines are earlier forecasts, oldest faintest. Research display: remembered, and scored afterwards for calibration only.'):
   tr(lang,'Svage linjer vises, når en live prognose er husket. Forsøgsvisning: husket, og scoret bagefter kun til kalibrering.',
      'Faint lines appear once a live forecast is remembered. Research display: remembered, and scored afterwards for calibration only.'),
  hint:tr(lang,'Træk hen over grafen, eller brug piletasterne, for at se hvilken live prognose der gjaldt time for time.',
          'Drag across the chart, or use the arrow keys, to see which live forecast applied hour by hour.')
 };
 const legend=[{key:'actual',label:L.actual},{key:'line',label:L.line},{key:'envelope',label:L.envelope}];
 if(trail.length)legend.splice(2,0,{key:'trail',label:L.trail});
 if(c.zone)legend.push({key:'zone',label:L.zone});
 const stops=actual.map(p=>p[0]);
 return {lang,asset,ws,we,end,now:c.now,asOf:c.asOf,p0:c.p0,flat:c.flat,days:c.days,zone:c.zone,actual,stops,
  snapshots:week.snapshots,trail,memory:{ok:week.ok,reason:week.reason,total:week.total},labels:L,legend,
  title:L.heading+' · '+asset,
  summary:[asset+': '+tr(lang,'faktisk timekurs siden mandag, den aktuelle live prognose og ','actual hourly price since Monday, the current live forecast and ')+
   tr(lang,trail.length+' tidligere live prognoser fra ugen.',trail.length+' earlier live forecasts from the week.'),
   tr(lang,'Kurs nu ','Price now ')+formatInt(c.p0,lang)+' USDT.',L.memory+'.'].join(' ')};
}

/**
 * The remembered snapshot that was live at instant t: the newest bar whose snapshot had been
 * PUBLISHED by t (issued_at_utc). `issue` is only the conditioning-hour coordinate: a snapshot
 * written at 14:13 for the 14:00 bar did not exist at 14:00.
 */
export function snapshotAt(model,t){
 let hit=null;
 for(const s of model.snapshots)if(s.issued<=t)hit=s;
 return hit;
}

const dayName=(t,lang)=>DAY_LABEL[lang==='en'?'en':'da'][new Date(t).getUTCDay()];
/** Text for one scrub stop. Only source numbers side by side; no difference, hit or score is computed. */
export function scrubReadout(model,t){
 const lang=model.lang,idx=model.stops.indexOf(t);
 if(idx<0)return null;
 const price=model.actual[idx][1],snap=snapshotAt(model,t);
 const when=clock(t,lang,{weekday:'short',hour:'2-digit',minute:'2-digit'});
 const head=when+' · '+model.labels.actual.toLowerCase()+' '+formatInt(price,lang);
 if(!snap)return {t,price,snapshot:null,close:null,head,body:tr(lang,'Ingen husket live prognose på dette tidspunkt.','No remembered live forecast at this time.'),value:head};
 const d=snap.days[0];
 const realized=model.actual.find(p=>p[0]===d.e);
 // CLOSED: the bar at the day's end is in the source. OPEN: that instant is after the latest observation.
 // MISSING: the instant has passed and the source has no bar there (a missing hour is not an open day).
 const close=realized?'CLOSED':d.e>model.asOf?'OPEN':'MISSING';
 const body=tr(lang,'Live prognose husket ','Live forecast remembered ')+clock(snap.issued,lang,{weekday:'short',hour:'2-digit',minute:'2-digit'})+
  tr(lang,': luk ',': close ')+dayName(d.e-1,lang)+' ≈ '+formatInt(d.centre,lang)+
  tr(lang,', typisk ',', typical ')+formatInt(d.lo,lang)+'–'+formatInt(d.hi,lang)+
  (close==='CLOSED'?tr(lang,'. Faktisk luk ','. Actual close ')+formatInt(realized[1],lang):
   close==='OPEN'?tr(lang,'. Dagen er ikke lukket endnu','. The day has not closed yet'):
   tr(lang,'. Lukkekursen mangler i kilden','. The close is missing in the source'))+'.';
 return {t,price,snapshot:snap,close,head,body,value:head+'. '+body};
}

/* ----- geometry ----- */

const fx=v=>Math.round(v*10)/10;
function niceStep(raw){
 const p=Math.pow(10,Math.floor(Math.log10(raw))),f=raw/p;
 return (f<1.5?1:f<3.5?2:f<7.5?5:10)*p;
}
/** Monotone cubic (Fritsch–Carlson) through pts [[x,y]...] as an SVG path; never overshoots a point. */
export function monotonePath(pts,move=true){
 const n=pts.length;
 if(!n)return '';
 if(n===1)return (move?'M':'L')+fx(pts[0][0])+','+fx(pts[0][1]);
 const dx=[],s=[],m=new Array(n);
 for(let i=0;i<n-1;i++){dx[i]=pts[i+1][0]-pts[i][0];s[i]=dx[i]>0?(pts[i+1][1]-pts[i][1])/dx[i]:0}
 m[0]=s[0];m[n-1]=s[n-2];
 for(let i=1;i<n-1;i++)m[i]=s[i-1]*s[i]<=0?0:(s[i-1]+s[i])/2;
 for(let i=0;i<n-1;i++){
  if(s[i]===0){m[i]=0;m[i+1]=0;continue}
  const a=m[i]/s[i],b=m[i+1]/s[i],h=Math.hypot(a,b);
  if(h>3){m[i]=3*a/h*s[i];m[i+1]=3*b/h*s[i]}
 }
 let d=(move?'M':'L')+fx(pts[0][0])+','+fx(pts[0][1]);
 for(let i=0;i<n-1;i++){
  const k=dx[i]/3;
  d+='C'+fx(pts[i][0]+k)+','+fx(pts[i][1]+m[i]*k)+' '+fx(pts[i+1][0]-k)+','+fx(pts[i+1][1]-m[i+1]*k)+' '+fx(pts[i+1][0])+','+fx(pts[i+1][1]);
 }
 return d;
}

/** Layout shared by the static chart and the scrub layer. */
export function weekLayout(model,{width=360}={}){
 const Wd=Math.max(280,Math.round(width||0)),Ht=Math.round(Math.max(236,Math.min(360,Wd*.6)));
 const W0=model.ws,W1=model.end;
 const vals=[model.p0,...model.actual.map(p=>p[1]),...model.days.flatMap(d=>[d.lo,d.hi])];
 // every snapshot a reading can select, not only the thinned trail, so a highlighted path stays inside the plot
 for(const s of model.snapshots){vals.push(s.p0);for(const d of s.days)if(d.e<=W1)vals.push(d.centre)}
 if(model.zone)vals.push(model.zone.lo,model.zone.hi);
 let lo=Math.min(...vals),hi=Math.max(...vals);
 const pad=(hi-lo)*.06||lo*.01;lo-=pad;hi+=pad;
 // the right gutter grows with the longest price label, so a seven-digit price never leaves the plot
 const digits=Math.max(formatInt(hi,model.lang).length,formatInt(model.p0,model.lang).length);
 const m={l:2,r:Math.max(54,Math.ceil(digits*6.6+18)),t:20,b:26},iw=Wd-m.l-m.r,ih=Ht-m.t-m.b;
 const x=t=>m.l+(t-W0)/(W1-W0)*iw;
 const y=v=>m.t+(1-(v-lo)/(hi-lo))*ih;
 return {Wd,Ht,m,iw,ih,W0,W1,x,y,lo,hi};
}
const snapshotPoints=(s,L)=>[[L.x(s.issue),L.y(s.p0)],...s.days.filter(d=>d.e<=L.W1).map(d=>[L.x(d.e),L.y(d.centre)])];

/** SVG description of the live week: {width,height,root,layout}. Colours come from CSS classes only. */
export function liveWeekChart(model,{width=360}={}){
 if(!model||!model.actual.length)return null;
 const L=weekLayout(model,{width}),{Wd,Ht,m,iw,ih,W0,W1,x,y,lo,hi}=L,lang=model.lang;
 const el=(tag,attrs,text)=>{const n={tag,attrs};if(text!=null)n.text=String(text);return n};
 const kids=[];
 const titleId='cn-live-week-title',descId='cn-live-week-desc';
 kids.push(el('title',{id:titleId},model.title),el('desc',{id:descId},model.summary));
 const nowX=x(model.asOf),nowY=y(model.p0);
 // price grid, right-hand labels (hidden where the price pill sits)
 const step=niceStep((hi-lo)/4);
 for(let v=Math.ceil(lo/step)*step;v<=hi;v+=step){
  kids.push(el('line',{class:'klw-grid',x1:m.l,x2:m.l+iw,y1:fx(y(v)),y2:fx(y(v))}));
  if(Math.abs(y(v)-nowY)>14)kids.push(el('text',{class:'klw-axis',x:m.l+iw+8,y:fx(y(v)+4)},formatInt(v,lang)));
 }
 // UTC days: a tick on the baseline and the weekday, today in ink
 const pxDay=iw*DAY/(W1-W0),stride=pxDay<30?2:1,today=Math.floor(model.asOf/DAY)*DAY;
 kids.push(el('line',{class:'klw-base',x1:m.l,x2:m.l+iw,y1:m.t+ih,y2:m.t+ih}));
 for(let d=W0,i=0;d<W1;d+=DAY,i++){
  if(d>W0)kids.push(el('line',{class:'klw-tick',x1:fx(x(d)),x2:fx(x(d)),y1:m.t+ih,y2:m.t+ih+4}));
  if(i%stride&&d!==today)continue;
  if(stride>1&&d!==today&&Math.abs(d-today)===DAY)continue;
  kids.push(el('text',{class:d===today?'klw-day klw-day-now':'klw-day',x:fx(x(d+DAY/2)),y:Ht-7,'text-anchor':'middle'},dayName(d,lang)));
 }
 // the frozen weekly forecast as two quiet hairlines across its own week (the link to Prognose)
 if(model.zone&&Number.isFinite(model.zone.ws)&&model.zone.ws<W1&&model.zone.we>W0){
  const zx0=x(Math.max(model.zone.ws,W0)),zx1=x(Math.min(model.zone.we,W1));
  for(const v of [model.zone.hi,model.zone.lo])kids.push(el('line',{class:'klw-zone',x1:fx(zx0),x2:fx(zx1),y1:fx(y(v)),y2:fx(y(v))}));
  // right-aligned: on a Monday the "now" line stands at the left edge
  kids.push(el('text',{class:'klw-zone-label',x:fx(zx1-4),y:fx(y(model.zone.hi)-5),'text-anchor':'end'},model.labels.zone));
 }
 // the trail: one line per remembered snapshot, oldest faintest (bucket 0), never a synthetic line
 const trail=[];
 model.trail.forEach((s,i)=>{
  const pts=snapshotPoints(s,L);
  if(pts.length<2)return;
  const bucket=model.trail.length<2?TRAIL_BUCKETS-1:Math.min(TRAIL_BUCKETS-1,Math.floor(i/(model.trail.length-1)*(TRAIL_BUCKETS-1)+.5));
  trail.push(el('path',{class:'klw-trail','data-age':bucket,'data-issue':wireOf(s.issue),'data-issued':wireOf(s.issued),d:monotonePath(pts)}));
 });
 // behind "now" the trail is read against the realized price; ahead of it the old paths step back
 // so the current path stays the one clear line (a mask, so each snapshot is still one path)
 kids.push({tag:'defs',attrs:{},children:[{tag:'mask',attrs:{id:'klw-trail-mask',maskUnits:'userSpaceOnUse',x:0,y:0,width:Wd,height:Ht},children:[
  el('rect',{class:'klw-mask-past',x:0,y:0,width:fx(nowX),height:Ht}),
  el('rect',{class:'klw-mask-ahead',x:fx(nowX),y:0,width:fx(Wd-nowX),height:Ht})]}]});
 kids.push({tag:'g',attrs:{class:'klw-trails',mask:'url(#klw-trail-mask)'},children:trail});
 // the current path: one continuous envelope, densest along the line, through the producer's lo/hi
 const anchors=[{e:model.now,centre:model.p0,lo:model.p0,hi:model.p0},...model.days];
 const centre=anchors.map(a=>[x(a.e),y(a.centre)]);
 const env=[];
 for(const f of ENVELOPE_STEPS){
  const up=anchors.map(a=>[x(a.e),y(a.centre+(a.hi-a.centre)*f)]);
  const dn=anchors.map(a=>[x(a.e),y(a.centre+(a.lo-a.centre)*f)]).reverse();
  env.push(el('path',{class:'klw-env',d:monotonePath(up)+monotonePath(dn,false)+'Z'}));
 }
 // the envelope stops where the producer's last daily point is; its cut edge is feathered, not a wall
 const endX=centre[centre.length-1][0],feather=Math.min(48,Math.max(0,(endX-nowX)*.5));
 kids.push({tag:'defs',attrs:{},children:[
  {tag:'linearGradient',attrs:{id:'klw-env-fade',gradientUnits:'userSpaceOnUse',x1:fx(endX-feather),x2:fx(endX),y1:0,y2:0},children:[
   el('stop',{offset:0,class:'klw-fade-in'}),el('stop',{offset:1,class:'klw-fade-out'})]},
  {tag:'mask',attrs:{id:'klw-env-mask',maskUnits:'userSpaceOnUse',x:0,y:0,width:Wd,height:Ht},children:[
   el('rect',{class:'klw-env-mask-fill',x:0,y:0,width:fx(endX),height:Ht})]}]});
 kids.push({tag:'g',attrs:{class:'klw-envelope',mask:'url(#klw-env-mask)'},children:env});
 // realized hourly closes; a missing hour breaks the line (never interpolated)
 const segs=[];let seg=[];
 for(const p of model.actual){if(seg.length&&p[0]-seg[seg.length-1][0]>HOUR){segs.push(seg);seg=[]}seg.push(p)}
 if(seg.length)segs.push(seg);
 for(const s of segs){
  const d=s.map((p,i)=>(i?'L':'M')+fx(x(p[0]))+','+fx(y(p[1]))).join('');
  kids.push(s.length>1?el('path',{class:'klw-actual',d}):el('circle',{class:'klw-actual-dot',cx:fx(x(s[0][0])),cy:fx(y(s[0][1])),r:1.6}));
 }
 kids.push(el('path',{class:'klw-line',d:monotonePath(centre)}));
 for(const q of centre.slice(1))kids.push(el('circle',{class:'klw-line-dot',cx:fx(q[0]),cy:fx(q[1]),r:3}));
 kids.push(el('line',{class:'klw-now',x1:fx(nowX),x2:fx(nowX),y1:m.t-4,y2:m.t+ih}));
 kids.push(el('text',{class:'klw-now-label',x:fx(Math.min(Math.max(nowX,m.l+12),m.l+iw-12)),y:m.t-8,'text-anchor':'middle'},model.labels.now));
 kids.push(el('circle',{class:'klw-now-dot',cx:fx(nowX),cy:fx(nowY),r:4.5}));
 const text=formatInt(model.p0,lang),pw=text.length*6.6+12;
 kids.push(el('rect',{class:'klw-pill',x:m.l+iw+3,y:fx(nowY-10),width:fx(pw),height:20,rx:10}),
  el('text',{class:'klw-pill-text',x:fx(m.l+iw+3+pw/2),y:fx(nowY+4),'text-anchor':'middle'},text));
 // scrub layer: positioned by the caller with attributes only; hidden until a stop is chosen
 kids.push({tag:'g',attrs:{class:'klw-scrub','data-active':'false'},children:[
  el('path',{class:'klw-hl',d:''}),
  el('line',{class:'klw-cross',x1:0,x2:0,y1:m.t-4,y2:m.t+ih}),
  el('circle',{class:'klw-hl-origin',cx:0,cy:0,r:3.2}),
  el('circle',{class:'klw-cross-dot',cx:0,cy:0,r:4})]});
 return {width:Wd,height:Ht,layout:L,root:{tag:'svg',attrs:{xmlns:'http://www.w3.org/2000/svg',viewBox:'0 0 '+Wd+' '+Ht,
  class:'klw-svg',role:'img','aria-labelledby':titleId+' '+descId,focusable:'false'},children:kids}};
}

/** Attribute values for the scrub layer at stop t (null clears it). Pure; the caller writes them. */
export function scrubGeometry(model,layout,t){
 const r=t==null?null:scrubReadout(model,t);
 if(!r)return null;
 const cx=fx(layout.x(t)),cy=fx(layout.y(r.price));
 const pts=r.snapshot?snapshotPoints(r.snapshot,layout):[];
 return {cx,cy,highlight:pts.length>1?monotonePath(pts):'',
  origin:r.snapshot?{cx:fx(layout.x(r.snapshot.issue)),cy:fx(layout.y(r.snapshot.p0))}:null,
  // trail lines published after the read hour were not known then (keyed by data-issue)
  later:model.trail.filter(s=>s.issued>t).map(s=>wireOf(s.issue)),readout:r};
}

/** Nearest scrub stop to a pixel x inside the plot. */
export function stopAtX(model,layout,px){
 if(!model.stops.length)return null;
 const t=layout.W0+(px-layout.m.l)/layout.iw*(layout.W1-layout.W0);
 let best=model.stops[0];
 for(const s of model.stops)if(Math.abs(s-t)<Math.abs(best-t))best=s;
 return best;
}

const escapeXml=s=>String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
function serialize(n){
 const attrs=Object.entries(n.attrs||{}).map(([k,v])=>' '+k+'="'+escapeXml(v)+'"').join('');
 const inner=(n.text!=null?escapeXml(n.text):'')+(n.children||[]).map(serialize).join('');
 return '<'+n.tag+attrs+(inner?'>'+inner+'</'+n.tag+'>':'/>');
}
export function liveWeekChartSvg(model,opts){
 const chart=liveWeekChart(model,opts);
 return chart?serialize(chart.root):'';
}

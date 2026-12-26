/** KOMPAS LIVE · live week (v8): the trail draws only validated remembered snapshots; nothing is scored. */
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {liveWeekModel,liveWeekChart,liveWeekChartSvg,readWeek,scrubReadout,scrubGeometry,snapshotAt,stopAtX,
 monotonePath,weekLayout,WEEK_CONTRACT,TRAIL_BUCKETS} from './kompas-live-week.mjs';

const H=36e5,D=864e5,WS=Date.parse('2026-11-23T00:00:00Z');
const iso=t=>new Date(t).toISOString().slice(0,19)+'Z';
const price=t=>60000+2500*Math.sin((t-WS)/D*1.7)-90*((t-WS)/H%7);
const AS_OF=WS+3*D+14*H,NOW=AS_OF+20*6e4;
const dayEnds=(t,n=7)=>Array.from({length:n},(_,i)=>(Math.floor(t/D)+1+i)*D);
function live({asOf=AS_OF,now=NOW,p0=price(asOf),lang='da',zone=null,hz=3,points}={}){
 const days=dayEnds(asOf,hz).map((e,i)=>({s:i?e-D:now,e,centre:p0*(1-.004*(i+1)),lo:p0*(1-.004*(i+1)-.02*Math.sqrt(i+1)),hi:p0*(1-.004*(i+1)+.02*Math.sqrt(i+1))}));
 return {state:'OK',asset:'BTC',legend:[{key:'actual',label:'Faktisk kurs'},{key:'line',label:"live, Challenger B's formel (forsøg)"},
  {key:'frames',label:"live, beregnet hver time med Challenger A's formel"},...(zone?[{key:'zone',label:'Frossen ugeprognose'}]:[])],
  chart:{now,asOf,p0,flat:false,lang,days,zone,
  points:points||Array.from({length:97},(_,i)=>[asOf-(96-i)*H,i===96?p0:price(asOf-(96-i)*H)])}};
}
function snapshot(issue,over={}){
 const p0=price(issue);
 return {issue_hour_utc:iso(issue),issued_at_utc:iso(issue+13*6e4),row:'ab12cd34ef567890',line:'TILTED',p0,
  days:dayEnds(issue).map((e,i)=>[iso(e),p0*(1-.003*(i+1)),p0*(1-.003*(i+1)-.02),p0*(1-.003*(i+1)+.02)]),...over};
}
function weekDoc({issues,asOf=AS_OF,skip=[],asset='BTC'}={}){
 issues=issues||Array.from({length:(asOf-WS)/H+1},(_,i)=>WS+i*H);
 const actual=[];
 for(let t=WS;t<=asOf;t+=H)if(!skip.includes(t))actual.push([iso(t),price(t)]);
 return {contract:WEEK_CONTRACT,generated_at_utc:iso(asOf+15*6e4),status:issues.length?'OK':'EMPTY',
  authority:{research_only:true,official_forecast:false,compass_probability_claim:false,scored:false,trading:false,promotion:false,site_synthesis:false},
  week:{iso_week:'2026-W48',start_utc:iso(WS),end_utc:iso(WS+7*D)},
  memory:{snapshots:issues.length},score:{status:'NOT_SCORED'},
  assets:{[asset]:{quote:'USDT',actual,snapshots:issues.map(t=>snapshot(t))}}};
}
const trailIssues=svg=>[...svg.matchAll(/class="klw-trail" data-age="\d" data-issue="([^"]+)"/g)].map(m=>m[1]);

test('every trail line is one remembered snapshot; the current hour is the hero line, not a trail line',()=>{
 const doc=weekDoc(),model=liveWeekModel(live(),doc,{maxTrail:500});
 assert.equal(model.memory.total,87);
 const svg=liveWeekChartSvg(model,{width:760});
 const drawn=trailIssues(svg),real=doc.assets.BTC.snapshots.map(s=>s.issue_hour_utc);
 assert.equal(drawn.length,86);
 assert.deepEqual(drawn,real.slice(0,-1));
 assert.ok(!drawn.includes(iso(AS_OF)));
 // each line starts exactly at its own snapshot's issue hour and price
 const L=weekLayout(model,{width:760}),first=model.trail[0];
 const d=/class="klw-trail"[^>]* d="M([\d.]+),([\d.]+)/.exec(svg);
 assert.ok(Math.abs(+d[1]-L.x(first.issue))<.06&&Math.abs(+d[2]-L.y(first.p0))<.06);
});

test('a thinned trail is a subset of real snapshots and always keeps the newest earlier one',()=>{
 const doc=weekDoc(),real=new Set(doc.assets.BTC.snapshots.map(s=>s.issue_hour_utc));
 for(const maxTrail of [14,24]){
  const model=liveWeekModel(live(),doc,{maxTrail});
  const drawn=trailIssues(liveWeekChartSvg(model,{width:390}));
  assert.ok(drawn.length>0&&drawn.length<=maxTrail);
  assert.ok(drawn.every(x=>real.has(x)));
  assert.equal(drawn.at(-1),iso(AS_OF-H));
  assert.equal(new Set(drawn).size,drawn.length);
 }
});

test('zero, one and a full week of snapshots',()=>{
 const empty=liveWeekModel(live(),weekDoc({issues:[]}));
 assert.equal(empty.memory.ok,true);assert.equal(empty.trail.length,0);
 assert.match(empty.labels.memory,/Ingen live prognose er husket/);
 assert.deepEqual(trailIssues(liveWeekChartSvg(empty)),[]);
 assert.ok(!empty.legend.some(x=>x.key==='trail'));
 const one=liveWeekModel(live(),weekDoc({issues:[AS_OF]}));
 assert.match(one.labels.memory,/1 af 87 timepunkter/);
 assert.deepEqual(trailIssues(liveWeekChartSvg(one)),[]);
 const sunday=WS+6*D+23*H;
 const full=liveWeekModel(live({asOf:sunday,now:sunday+20*6e4}),weekDoc({asOf:sunday}),{maxTrail:24});
 assert.equal(full.memory.reason,null);
 assert.equal(full.memory.total,168);
 assert.match(full.labels.memory,/168 af 168 timepunkter/);
 const svg=liveWeekChartSvg(full,{width:320});
 assert.ok(trailIssues(svg).length<=24);
 assert.ok(!/NaN|Infinity|undefined/.test(svg));
});

test('point in time: a week file that breaks a clock rule draws no trail at all',()=>{
 const bad={
  future:d=>{d.assets.BTC.snapshots.push(snapshot(AS_OF+H))},
  issuedBeforeBar:d=>{d.assets.BTC.snapshots[5].issued_at_utc=iso(WS+5*H-6e4)},
  lateIssue:d=>{d.assets.BTC.snapshots[5].issued_at_utc=iso(WS+5*H+91*6e4)},
  backdated:d=>{const s=d.assets.BTC.snapshots;[s[4],s[5]]=[s[5],s[4]]},
  duplicate:d=>{d.assets.BTC.snapshots.splice(6,0,snapshot(WS+5*H))},
  offHour:d=>{d.assets.BTC.snapshots[5].issue_hour_utc=iso(WS+5*H+60e3)},
  otherWeek:d=>{d.week={iso_week:'2026-W47',start_utc:iso(WS-7*D),end_utc:iso(WS)}},
  contract:d=>{d.contract='KOMPAS_LIVE_WEEK_v0'},
  probabilityClaim:d=>{d.authority.compass_probability_claim=true},
  bandInverted:d=>{d.assets.BTC.snapshots[5].days[0][2]=9e9},
  dayBeforeIssue:d=>{d.assets.BTC.snapshots[5].days[0][0]=iso(WS)},
  price:d=>{d.assets.BTC.snapshots[5].p0=-1},
  unavailable:d=>{d.status='UNAVAILABLE'}
 };
 for(const [name,edit] of Object.entries(bad)){
  const doc=weekDoc();edit(doc);
  const model=liveWeekModel(live(),doc);
  assert.equal(model.memory.ok,false,name);
  assert.equal(model.trail.length,0,name);
  const svg=liveWeekChartSvg(model);
  assert.deepEqual(trailIssues(svg),[],name);
  assert.match(svg,/class="klw-line"/,name); // the current path and realized closes still draw
  assert.match(model.labels.memory,/kan ikke vises/,name);
 }
 for(const missing of [null,undefined,'x',{}])assert.equal(liveWeekModel(live(),missing).memory.ok,false);
});

test('scrub reads the snapshot that was live at that hour and never computes a score',()=>{
 const doc=weekDoc({issues:[WS+10*H,WS+30*H,WS+31*H,AS_OF-H,AS_OF]}),model=liveWeekModel(live(),doc);
 assert.equal(snapshotAt(model,WS+9*H),null);
 assert.equal(snapshotAt(model,WS+11*H).issue,WS+10*H);
 assert.equal(snapshotAt(model,WS+31*H+1).issue,WS+30*H);
 assert.equal(snapshotAt(model,WS+60*H).issue,WS+31*H);
 assert.equal(snapshotAt(model,AS_OF).issue,AS_OF-H); // the current hour's own snapshot is published after its bar
 const before=scrubReadout(model,WS+9*H);
 assert.match(before.body,/Ingen husket live prognose/);
 const r=scrubReadout(model,WS+12*H),s=doc.assets.BTC.snapshots[0];
 const fmt=v=>new Intl.NumberFormat('da-DK',{maximumFractionDigits:0}).format(Math.round(v));
 assert.ok(r.body.includes('≈ '+fmt(s.days[0][1])));
 assert.ok(r.body.includes(fmt(s.days[0][2])+'–'+fmt(s.days[0][3])));
 assert.ok(r.body.includes('Faktisk luk '+fmt(price(WS+D)))); // the realized close, side by side
 assert.ok(!/ramt|miss|hit|score|point|fejl|afvig|%/i.test(r.body));
 const open=scrubReadout(model,AS_OF);
 assert.match(open.body,/ikke lukket endnu/);
 assert.equal(scrubReadout(model,WS+12*H+1),null); // only real hourly stops
 const chart=liveWeekChart(model,{width:600}),g=scrubGeometry(model,chart.layout,WS+12*H);
 assert.ok(g.highlight.startsWith('M')&&g.origin);
 assert.equal(scrubGeometry(model,chart.layout,null),null);
 assert.equal(stopAtX(model,chart.layout,-500),model.stops[0]);
 assert.equal(stopAtX(model,chart.layout,5000),AS_OF);
});

test('missing hours break the realized line and are not scrub stops',()=>{
 const skip=[WS+20*H,WS+21*H,WS+40*H];
 const model=liveWeekModel(live(),weekDoc({skip}));
 assert.ok(skip.every(t=>!model.stops.includes(t)));
 const svg=liveWeekChartSvg(model);
 assert.equal((svg.match(/class="klw-actual"/g)||[]).length,3);
 assert.equal(scrubReadout(model,WS+20*H),null);
});

test('without a usable week file the realized closes come from kompas-live.json only',()=>{
 const model=liveWeekModel(live(),null);
 assert.ok(model.actual.length>1&&model.actual.every(([t])=>t>=model.ws&&t<=AS_OF));
 assert.equal(model.ws,WS);
 const monday=liveWeekModel(live({asOf:WS,now:WS+5*6e4}),null); // first minutes of a week: one point
 assert.equal(monday.actual.length,1);
 assert.match(liveWeekChartSvg(monday),/klw-actual-dot/);
});

test('extreme prices, widths 280–1440 and both languages stay inside the drawing',()=>{
 for(const scale of [1e-3,1,25]){
  const base=live(),doc=weekDoc();
  const c=base.chart;c.p0*=scale;c.points=c.points.map(([t,v])=>[t,v*scale]);
  c.days=c.days.map(d=>({...d,centre:d.centre*scale,lo:d.lo*scale,hi:d.hi*scale}));
  for(const p of doc.assets.BTC.actual)p[1]*=scale;
  for(const s of doc.assets.BTC.snapshots){s.p0*=scale;s.days=s.days.map(d=>[d[0],d[1]*scale,d[2]*scale,d[3]*scale])}
  for(const lang of ['da','en'])for(const width of [280,320,390,768,1440]){
   c.lang=lang;
   const model=liveWeekModel(base,doc),chart=liveWeekChart(model,{width});
   const svg=liveWeekChartSvg(model,{width});
   assert.ok(!/NaN|Infinity|undefined/.test(svg));
   const pill=/class="klw-pill" x="([\d.]+)"[^>]*width="([\d.]+)"/.exec(svg);
   assert.ok(+pill[1]+ +pill[2]<=chart.width,'price pill inside '+width+' at scale '+scale);
   for(const m of svg.matchAll(/class="klw-axis" x="([\d.]+)"[^>]*>([^<]+)</g))
    assert.ok(+m[1]+m[2].length*6.6<=chart.width+1,'axis label inside');
  }
 }
});

test('the envelope is one continuous shape through the daily low and high of the producer, no boxes',()=>{
 const model=liveWeekModel(live({hz:7}),weekDoc()),chart=liveWeekChart(model,{width:800}),L=chart.layout;
 const svg=liveWeekChartSvg(model,{width:800});
 assert.ok(!/<rect class="kl-frame|klw-frame/.test(svg));
 const outer=/class="klw-env" d="([^"]+)"/.exec(svg)[1];
 for(const d of model.days)for(const v of [d.hi,d.lo])
  assert.ok(outer.includes((Math.round(L.x(d.e)*10)/10)+','+(Math.round(L.y(v)*10)/10)),'edge passes through the daily anchor');
 // monotone: a curve between two points never leaves their value range
 const ys=[...monotonePath([[0,10],[10,10],[20,40],[30,41],[40,5]]).matchAll(/,(-?[\d.]+)/g)].map(m=>+m[1]);
 assert.ok(Math.min(...ys)>=5&&Math.max(...ys)<=41);
});

test('presentation only: no inline style, no probability, labelled research display',()=>{
 const model=liveWeekModel(live({zone:{lo:55000,hi:63000,ws:WS,we:WS+7*D}}),weekDoc());
 const svg=liveWeekChartSvg(model);
 assert.ok(!/style=|p_up|sandsynlig|probab/i.test(svg));
 assert.match(svg,/role="img" aria-labelledby="cn-live-week-title cn-live-week-desc"/);
 assert.equal((svg.match(/class="klw-zone"/g)||[]).length,2);
 assert.match(model.labels.note,/husket, og scoret bagefter kun til kalibrering/);
 assert.ok(model.legend.some(x=>x.key==='zone'));
 // the registered "live formula" labels are kept word for word
 assert.equal(model.legend.find(x=>x.key==='line').label,"live, Challenger B's formel (forsøg)");
 assert.equal(model.legend.find(x=>x.key==='envelope').label,"live, beregnet hver time med Challenger A's formel");
 const ages=[...svg.matchAll(/data-age="(\d)"/g)].map(m=>+m[1]);
 assert.ok(ages.every((a,i)=>a<TRAIL_BUCKETS&&(i===0||a>=ages[i-1]))); // oldest faintest, in order
 const source=readFileSync(new URL('./kompas-live-week.mjs',import.meta.url),'utf8');
 assert.ok(!/fetch\(|document\.|window\.|Math\.random|erf\(/.test(source));
 assert.equal(readWeek(weekDoc(),'ETH',{now:NOW,asOf:AS_OF}).ok,false);
});

// Codex review on 67456dbc (4743735627): a snapshot exists from its publication clock, not from its bar.
test('a snapshot is selectable only from its issuance time, never from its conditioning hour',()=>{
 const doc=weekDoc({issues:[WS+10*H,WS+11*H,WS+12*H,AS_OF]});
 // the 12:00 snapshot was written late but inside the freshness window (13:20)
 doc.assets.BTC.snapshots[2].issued_at_utc=iso(WS+12*H+80*6e4);
 const model=liveWeekModel(live(),doc);
 assert.equal(model.memory.ok,true);
 assert.equal(snapshotAt(model,WS+10*H),null,'issued 10:13: not known at 10:00');
 assert.equal(snapshotAt(model,WS+11*H).issue,WS+10*H,'at 11:00 only the 10:00 snapshot existed');
 assert.equal(snapshotAt(model,WS+12*H).issue,WS+11*H);
 assert.equal(snapshotAt(model,WS+13*H).issue,WS+11*H,'the late 12:00 snapshot (13:20) is not exposed at 13:00');
 assert.equal(snapshotAt(model,WS+14*H).issue,WS+12*H);
 assert.match(scrubReadout(model,WS+10*H).body,/Ingen husket live prognose/);
 // the trail carries the publication clock, and a line published after the read hour is listed as later
 const chart=liveWeekChart(model,{width:600}),svg=liveWeekChartSvg(model,{width:600});
 assert.ok(svg.includes('data-issue="'+iso(WS+12*H)+'" data-issued="'+iso(WS+12*H+80*6e4)+'"'));
 assert.deepEqual(scrubGeometry(model,chart.layout,WS+13*H).later,[iso(WS+12*H)]);
 assert.deepEqual(scrubGeometry(model,chart.layout,WS+10*H).later,[iso(WS+10*H),iso(WS+11*H),iso(WS+12*H)]);
 assert.deepEqual(scrubGeometry(model,chart.layout,WS+14*H).later,[]);
});

// Same class as navigator-app 4743705451: the previous week's memory must not pass at Monday 00:00 UTC.
test('at the Monday boundary the previous week file is withheld and the new week starts empty',()=>{
 const monday=WS+7*D,sunday=monday-H;
 const prev=weekDoc({asOf:sunday});
 const model=liveWeekModel(live({asOf:monday,now:monday+14*6e4}),prev);
 assert.equal(readWeek(prev,'BTC',{now:monday+14*6e4,asOf:monday}).reason,'OTHER_WEEK');
 assert.equal(model.memory.ok,false);
 assert.equal(model.ws,monday);
 assert.equal(model.snapshots.length,0);
 assert.deepEqual(model.actual.map(p=>p[0]),[monday]);
 // the last hour of a week still reads its own week
 assert.equal(liveWeekModel(live({asOf:sunday,now:sunday+14*6e4}),prev).memory.ok,true);
});

// Same class as navigator-app 4743705462: a thinned-out snapshot can still be read, so it must fit the plot.
test('every selectable snapshot is inside the price axis, also one thinned out of the trail',()=>{
 const issues=Array.from({length:32},(_,i)=>WS+i*H),doc=weekDoc({issues:[...issues,AS_OF]});
 const far=doc.assets.BTC.snapshots[0];
 far.days=far.days.map(d=>[d[0],d[1]*2,d[2]*2,d[3]*2]);
 const model=liveWeekModel(live(),doc,{maxTrail:24});
 assert.ok(!model.trail.some(s=>s.issue===WS),'the far snapshot is thinned out of the trail');
 const chart=liveWeekChart(model,{width:760}),L=chart.layout,g=scrubGeometry(model,L,WS+H);
 assert.equal(g.readout.snapshot.issue,WS);
 const ys=[...g.highlight.matchAll(/[ML ]?(-?[\d.]+),(-?[\d.]+)/g)].map(m=>+m[2]);
 assert.ok(ys.length>2&&ys.every(y=>y>=L.m.t-.1&&y<=L.m.t+L.ih+.1),'highlight stays inside the plot: '+Math.min(...ys)+'..'+Math.max(...ys));
});

// Codex review on 67456dbc (4743735608): with no remembered snapshot the page must not claim hourly saving.
test('an empty week memory makes no claim that forecasts are being saved',()=>{
 const empty=liveWeekModel(live(),weekDoc({issues:[]}));
 assert.equal(empty.memory.reason,'EMPTY');
 assert.ok(!/gemmes|saved|næste timekurs|next hourly/i.test(empty.labels.memory+' '+empty.labels.note));
 const en=liveWeekModel(live({lang:'en'}),weekDoc({issues:[]}));
 assert.ok(!/gemmes|saved|næste timekurs|next hourly/i.test(en.labels.memory+' '+en.labels.note));
});

test('shifted seven-day spans cannot redefine the UTC Monday coverage grid',()=>{
 for(const start of [WS+H,WS+2*D,AS_OF,WS+30*6e4]){
  const doc=weekDoc({issues:[AS_OF]});
  doc.week.start_utc=iso(start);
  doc.week.end_utc=iso(start+7*D);
  doc.assets.BTC.actual=[[iso(AS_OF),price(AS_OF)]];
  const m=liveWeekModel(live(),doc);
  assert.equal(m.memory.reason,'WEEK');
  assert.equal(m.snapshots.length,0);
  assert.doesNotMatch(m.labels.memory,/1 af 1/);
 }
});

test('coverage counts issue hours through the current bar, never inferring hourly writes from price bars',()=>{
 // Four absent issue hours in a 160-point UTC grid, modelling W51. Price and forecast gaps differ.
 const asOf=WS+159*H,now=asOf+20*6e4;
 const issues=Array.from({length:160},(_,i)=>i).filter(i=>![116,123,124,125].includes(i)).map(i=>WS+i*H);
 for(const asset of ['BTC','ETH'])for(const lang of ['da','en'])for(const hz of [1,3,7]){
  const current={...live({asOf,now,lang,hz}),asset};
  const doc=weekDoc({issues,asset,asOf,skip:[WS+H]});
  const m=liveWeekModel(current,doc,{maxTrail:1});
  assert.equal(m.trail.length,1);
  assert.match(m.labels.memory,lang==='da'?/156 af 160 timepunkter/:/156 of 160 hourly timestamps/);
  assert.doesNotMatch(m.labels.memory+' '+m.labels.note,/hver time gemmes|every hour the live forecast is saved/i);
  assert.equal(m.snapshots.some(s=>s.issue===WS+116*H),false);
 }
 const lag=liveWeekModel(live(),weekDoc({asOf:AS_OF-H}));
 assert.match(lag.labels.memory,/86 af 87 timepunkter/);
 const first=liveWeekModel(live({asOf:WS,now:WS+20*6e4}),weekDoc({asOf:WS}));
 assert.match(first.labels.memory,/1 af 1 timepunkter/);
});

// Detached review of navigator-app eec18f44 (F1, F2): the same two defects existed here.
test('a missing closing bar is said to be missing in the source, never that the day has not closed',()=>{
 const doc=weekDoc({skip:[WS+D]}),model=liveWeekModel(live(),doc);
 const r=scrubReadout(model,WS+12*H);
 assert.equal(r.snapshot.days[0].e,WS+D);
 assert.ok(WS+D<model.asOf);
 assert.equal(r.close,'MISSING');
 assert.match(r.body,/Lukkekursen mangler i kilden\.$/);
 assert.ok(!/ikke lukket endnu/.test(r.body));
 // a day that really is still open, and a day with its close
 const open=scrubReadout(model,AS_OF);
 assert.equal(open.close,'OPEN');assert.match(open.body,/ikke lukket endnu/);
 const closed=scrubReadout(model,WS+D+12*H);
 assert.equal(closed.close,'CLOSED');assert.match(closed.body,/Faktisk luk /);
 assert.equal(scrubReadout(model,WS).close,null);
 const en=scrubReadout(liveWeekModel(live({lang:'en'}),doc),WS+12*H);
 assert.match(en.body,/The close is missing in the source\.$/);
});

test('a week file one hour behind keeps the latest live close in the line and as the last stop',()=>{
 const lag=weekDoc({asOf:AS_OF-H});
 const model=liveWeekModel(live(),lag,{maxTrail:24});
 assert.equal(model.memory.ok,true);
 assert.equal(model.stops.at(-1),AS_OF);
 assert.deepEqual(model.actual.at(-1),[AS_OF,price(AS_OF)]);
 assert.equal(model.actual.length,(AS_OF-WS)/H+1);
 assert.equal((liveWeekChartSvg(model,{width:600}).match(/class="klw-actual"/g)||[]).length,1); // one unbroken run up to "now"
 // remembered closes are kept as they are; only hours after the week file's last close come from the live file
 const skipped=liveWeekModel(live(),weekDoc({asOf:AS_OF-3*H,skip:[WS+5*H]}));
 assert.ok(!skipped.stops.includes(WS+5*H));
 assert.deepEqual(skipped.stops.slice(-4),[AS_OF-3*H,AS_OF-2*H,AS_OF-H,AS_OF]);
 assert.equal(liveWeekModel(live(),weekDoc()).actual.length,(AS_OF-WS)/H+1);
});


test('conflicting observed closes must not silently blend independently fetched files',()=>{
 for(const index of [10,-1]){
  const doc=weekDoc(),base=live();
  doc.assets.BTC.actual.at(index)[1]+=1000;
  const model=liveWeekModel(base,doc),svg=liveWeekChartSvg(model);
  assert.equal(model.memory.ok,false,String(index));
  assert.equal(model.memory.reason,'ACTUAL_SOURCE_CONFLICT');
  assert.equal(model.snapshots.length,0);assert.equal(model.trail.length,0);
  assert.deepEqual(model.actual,base.chart.points.filter(([t])=>t>=WS&&t<=AS_OF));
  assert.deepEqual(model.actual.at(-1),[AS_OF,base.chart.p0]);
  assert.deepEqual(trailIssues(svg),[]);assert.match(svg,/class="klw-line"/);
  assert.match(model.labels.memory,/uoverensstemmende timekurser/);
 }
 const en=live({lang:'en'}),doc=weekDoc();doc.assets.BTC.actual.at(-1)[1]+=1;
 assert.match(liveWeekModel(en,doc).labels.memory,/conflicting hourly closes/);
});

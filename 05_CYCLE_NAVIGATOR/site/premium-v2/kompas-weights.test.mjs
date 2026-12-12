/** KOMPAS LIVE · Kompas weight strip: source fields verbatim, never computed; unknown is never zero. */
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {readWeights,WEIGHT_HORIZONS,MAX_PIPS,MAX_COUNT} from './kompas-weights.mjs';

const H=36e5,NOW=Date.parse('2026-11-26T14:20:00Z');
const iso=t=>new Date(t).toISOString().slice(0,19)+'Z';
function doc(edit){
 const d={contract:'KOMPAS_LIVE_PATH_v1',generated_at_utc:iso(NOW),official_source_valid_until_utc:iso(NOW+3*H),status:'OK',
  authority:{research_only:true,official_forecast:false,compass_probability_claim:false,trading:false,promotion:false,site_synthesis:false},
  kompas_view_state:{status:'VERIFIED',reason:null,valid_until_utc:iso(NOW+3*H)},
  kompas_views:{
   '1_3d':{bull:3,bear:7,official_direction:'DOWN',issued_at_utc:'2026-11-26T13:23:26Z',path:'x',file_sha256:'f',compass_sha256:'c'},
   '5_7d':{bull:5,bear:5,official_direction:'MIXED',issued_at_utc:'2026-11-26T13:23:26Z',path:'x',file_sha256:'f',compass_sha256:'c'}},
  assets:{BTC:{headline:{'3':{tilting_views:['1_3d'],balance:{horizon:'1_3d',bull:3,bear:7}}},
   // B's model probability: marked rendered_on_site false by the producer; the strip must never read it
   challenger_b:{authority:{rendered_on_site:false},p_up_by_day:[{end_utc:iso(NOW+10*H),p_up:0.451905}]}}}};
 edit?.(d);return d;
}
const all=w=>JSON.stringify(w);

test('the weights are the source integers, verbatim, with the source clocks',()=>{
 const d=doc(),w=readWeights(d,{nowMs:NOW});
 assert.equal(w.state,'OK');assert.equal(w.at,'now');
 assert.deepEqual(w.rows.map(r=>[r.key,r.state,r.bear,r.bull,r.word]),[['1_3d','OK',7,3,'Faldende'],['5_7d','OK',5,5,'Blandet']]);
 for(const r of w.rows){
  assert.equal(r.bull,d.kompas_views[r.key].bull);assert.equal(r.bear,d.kompas_views[r.key].bear);
  assert.equal(r.issued,Date.parse(d.kompas_views[r.key].issued_at_utc));
 }
 assert.equal(w.status,'Kompas udstedt tors. 14.23 · gælder til kl. 18.20');
 assert.deepEqual(w.rows.map(r=>r.tilts),[true,false]);
 assert.equal(w.labels.kind,'evidenspoint, ikke sandsynligheder');
 const en=readWeights(d,{nowMs:NOW,lang:'en'});
 assert.deepEqual(en.rows.map(r=>r.word),['Falling','Mixed']);
 assert.match(en.status,/^Compass issued Thu 14:23 · valid until 18:20$/);
});

test('nothing is computed: no sum, difference, ratio, percentage or probability appears',()=>{
 // odd values, so any derived number would be visible: 11+2=13, 11-2=9, 11/13=85 %, 2/13=15 %
 const d=doc(x=>{x.kompas_views['1_3d'].bull=11;x.kompas_views['1_3d'].bear=2;x.kompas_views['5_7d'].bull=4;x.kompas_views['5_7d'].bear=1});
 for(const lang of ['da','en'])for(const t of [null,NOW]){
  const w=readWeights(d,{nowMs:NOW,lang,t}),text=[w.status,w.reading,w.summary,...w.rows.map(r=>r.text)].join(' | ');
  assert.deepEqual(w.rows.map(r=>[r.bear,r.bull]),[[2,11],[1,4]]);
  const numbers=(text.replace(/\d{1,2}[.:]\d{2}/g,'').replace(/1–3 d|5–7 d/g,'').match(/\d+([.,]\d+)?/g)||[]).map(Number);
  assert.ok(numbers.length>=4);
  assert.ok(numbers.every(n=>[11,2,4,1].includes(n)),'only source numbers: '+numbers.join(','));
  assert.ok(!/%|procent|percent|sandsynlighed for|probability of|chance|odds|domin|p_up|0[.,]45/i.test(text),text);
  // every numeric field of the model is a source field or a source clock
  const nums=[];JSON.stringify(w,(k,v)=>{if(typeof v==='number')nums.push(v);return v});
  const clocks=Object.values(d.kompas_views).map(v=>Date.parse(v.issued_at_utc));
  assert.ok(nums.every(n=>[11,2,4,1,...clocks].includes(n)),'model numbers: '+nums.join(','));
 }
 // and the module source has no arithmetic on a weight
 const src=readFileSync(new URL('./kompas-weights.mjs',import.meta.url),'utf8').replace(/\/\*[\s\S]*?\*\/|\/\/.*$/gm,'');
 assert.ok(!/p_up|challenger_b|balance/.test(src));
 assert.ok(!/\.(bull|bear)\s*[-+*\/%]|[-+*\/%]\s*\w+\.(bull|bear)\b|Math\.|parseFloat|toFixed|reduce\(/.test(src));
});

test('unknown is never zero; a source zero is a real zero',()=>{
 for(const bad of [null,undefined,'7',3.5,-1,NaN]){
  const w=readWeights(doc(x=>{x.kompas_views['1_3d'].bear=bad}),{nowMs:NOW}),r=w.rows[0];
  assert.deepEqual([r.state,r.bear,r.bull,r.pips],['NOT_ISSUED',null,null,false],String(bad));
  assert.equal(r.text,'1–3 d: ikke udstedt');
  assert.ok(!/\b0\b/.test(r.text));
  assert.equal(w.rows[1].state,'OK'); // the other horizon is unaffected
 }
 const missing=readWeights(doc(x=>{x.kompas_views['5_7d']=null}),{nowMs:NOW});
 assert.deepEqual(missing.rows.map(r=>r.state),['OK','NOT_ISSUED']);
 const none=readWeights(doc(x=>{x.kompas_views={'1_3d':null,'5_7d':null}}),{nowMs:NOW});
 assert.match(none.status,/har ikke udstedt en vægt/);
 const zero=readWeights(doc(x=>{x.kompas_views['1_3d'].bull=0;x.kompas_views['1_3d'].bear=10}),{nowMs:NOW}).rows[0];
 assert.deepEqual([zero.state,zero.bull,zero.bear],['OK',0,10]);
 assert.match(zero.text,/bear 10 · bull 0/);
 // a view dated in the future, or with a bad clock, is not issued
 for(const clock of [iso(NOW+6*6e4),'2026-11-26 13:23','2026-11-26T24:00:00Z',null])
  assert.equal(readWeights(doc(x=>{x.kompas_views['1_3d'].issued_at_utc=clock}),{nowMs:NOW}).rows[0].state,'NOT_ISSUED',String(clock));
 // an unknown direction code gives no word, never a guessed one
 assert.equal(readWeights(doc(x=>{x.kompas_views['1_3d'].official_direction='MOON'}),{nowMs:NOW}).rows[0].word,null);
});

test('a stale or unverified Compass view withdraws the numbers and says so',()=>{
 const d=doc();
 const expired=readWeights(d,{nowMs:NOW+3*H});
 assert.equal(expired.state,'EXPIRED');
 assert.ok(expired.rows.every(r=>r.state==='WITHHELD'&&r.bull===null&&r.bear===null&&!r.pips));
 assert.equal(expired.status,'Kompas-udgaven udløb kl. 18.20. Vægten vises ikke, før en ny udgave er verificeret.');
 assert.ok(!/[37]\b/.test(expired.rows.map(r=>r.text).join(' ').replace(/1–3 d|5–7 d/g,'')));
 assert.equal(readWeights(d,{nowMs:NOW+3*H-1}).state,'OK');
 for(const edit of [x=>{x.kompas_view_state.status='NONE'},x=>{x.kompas_view_state=null},x=>{x.official_source_valid_until_utc=null},
  x=>{x.official_source_valid_until_utc='soon'}]){
  const w=readWeights(doc(edit),{nowMs:NOW});
  assert.equal(w.state,'NONE');
  assert.ok(w.rows.every(r=>r.bull===null&&r.bear===null));
  assert.match(w.status,/ingen verificeret Kompas-udgave/);
  assert.equal(w.reading,'');
 }
 // an unusable or mislabelled live file renders no strip at all
 for(const edit of [x=>{x.contract='KOMPAS_LIVE_PATH_v2'},x=>{x.authority.compass_probability_claim=true},x=>{delete x.authority.research_only}])
  assert.equal(readWeights(doc(edit),{nowMs:NOW}),null);
 assert.equal(readWeights(null,{nowMs:NOW}),null);
});

test('reading an hour: the weight is shown from its own issue clock, otherwise said not to be remembered',()=>{
 const d=doc(),issued=Date.parse('2026-11-26T13:23:26Z');
 const after=readWeights(d,{nowMs:NOW,t:Date.parse('2026-11-26T14:00:00Z')});
 assert.equal(after.at,'known');
 assert.equal(after.reading,'Kompas-vægt (udstedt tors. 14.23): 1–3 d: bear 7 · bull 3 · Faldende; 5–7 d: bear 5 · bull 5 · Blandet.');
 const before=readWeights(d,{nowMs:NOW,t:Date.parse('2026-11-26T13:00:00Z')});
 assert.equal(before.at,'before');
 assert.ok(before.rows.every(r=>r.known===false&&r.state==='OK'));
 assert.equal(before.reading,'Kompas-vægten for denne time er ikke husket.');
 assert.equal(before.status,'Kompas udstedt tors. 14.23, efter den valgte time. Vægten for den valgte time er ikke husket.');
 assert.equal(readWeights(d,{nowMs:NOW,t:issued}).at,'known');
 assert.equal(readWeights(d,{nowMs:NOW,t:issued-1}).at,'before');
 // two horizons from two issues: each row follows its own clock
 const split=readWeights(doc(x=>{x.kompas_views['5_7d'].issued_at_utc='2026-11-26T09:10:00Z'}),{nowMs:NOW,t:Date.parse('2026-11-26T12:00:00Z')});
 assert.deepEqual(split.rows.map(r=>r.known),[false,true]);
 assert.equal(split.reading,'Kompas-vægt (udstedt tors. 10.10): 5–7 d: bear 5 · bull 5 · Blandet.');
 assert.match(readWeights(doc(x=>{x.kompas_views['5_7d'].issued_at_utc='2026-11-26T09:10:00Z'}),{nowMs:NOW}).status,
  /^1–3 d udstedt tors\. 14\.23 · 5–7 d udstedt tors\. 10\.10 · gælder til kl\. 18\.20$/);
});

test('worst case: very large counts keep their numerals and drop the pips; horizons are fixed',()=>{
 const w=readWeights(doc(x=>{x.kompas_views['1_3d'].bull=MAX_PIPS+1;x.kompas_views['1_3d'].bear=MAX_PIPS}),{nowMs:NOW}).rows[0];
 assert.deepEqual([w.bull,w.bear,w.pips],[MAX_PIPS+1,MAX_PIPS,false]);
 // a value no evidence scale could issue is not a count: not issued, never clipped or rescaled
 for(const huge of [MAX_COUNT+1,4096,1e15])
  assert.deepEqual(readWeights(doc(x=>{x.kompas_views['1_3d'].bull=huge}),{nowMs:NOW}).rows[0].state,'NOT_ISSUED');
 assert.equal(readWeights(doc(x=>{x.kompas_views['1_3d'].bull=MAX_COUNT}),{nowMs:NOW}).rows[0].bull,MAX_COUNT);
 assert.equal(readWeights(doc(),{nowMs:NOW}).rows[0].pips,true);
 assert.deepEqual(WEIGHT_HORIZONS.map(h=>h[0]),['1_3d','5_7d']);
 assert.equal(readWeights(doc(x=>{x.assets.BTC.headline['3'].tilting_views='1_3d'}),{nowMs:NOW}).rows[0].tilts,false);
});

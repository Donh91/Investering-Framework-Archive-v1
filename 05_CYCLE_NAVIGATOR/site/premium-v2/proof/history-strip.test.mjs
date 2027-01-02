import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {HISTORY_STRIP_MAX,HISTORY_STRIP_MIN,completedWeeksStrip,renderHistoryStrip} from './history-strip.mjs';

// Row and file shapes copied from site/history-scoreboard.json of 2026-12-02 (CN #27 to #35).
const row=(cn,week,score,btc,eth)=>({allow_derived_overall:false,cn,era:'PRICE_PRECISION_PLUS_STRUCTURE_ANALYSIS',
 evaluated_in:cn+1,intraday_display:'D1–2 47.52 · D3–4 55.81 · D5–7 62',overall:null,
 provenance:'PUBLIC_CN'+cn+'_'+week+'_DUAL_TRACK_SCORECARD',
 range_display:'Combined '+score+' · BTC '+btc+' · ETH '+eth,structure_display:null,structure_method:'ANALYSIS_ONLY_NOT_SCORED'});
const legacy={allow_derived_overall:false,cn:26,era:'LEGACY_STRUCTURE_TRANSITION',evaluated_in:27,overall:null,
 provenance:'PUBLIC_CN26_W39_USER_CONFIRMED_PLUS_CANONICAL_ACTUALS',range_display:'Combined 81.85 · BTC 78.66 · ETH 85.05',
 structure_display:'Legacy Market/Structure 60',structure_method:'LEGACY_PRE_V2'};
const LIVE=[[27,'2026-W40',82.05,82.27,81.82],[28,'2026-W41',49.56,62.94,36.17],[29,'2026-W42',85.25,83.39,87.11],
 [30,'2026-W43',82.72,82.74,82.69],[31,'2026-W44',81.17,81.03,81.31],[32,'2026-W45',81.81,82.1,81.53],
 [33,'2026-W46',33.69,36.78,30.59],[34,'2026-W47',47.38,46.99,47.77],[35,'2026-W48',55.11,56.77,53.45]];
const board=(rows=LIVE.map(x=>row(...x)))=>({authority:false,contract:'CN_PUBLIC_HISTORY_SCOREBOARD_V2',
 coverage:{completed_issues:35,latest_open_issue:36},
 policy:{cross_era_aggregate:false,historical_scores_locked:true,missing_component:'UNAVAILABLE',open_issue_excluded:true,retroactive_rescoring:false},
 records:[legacy,...rows]});
const snap=(done={public_issue_number:35,forecast_week:'2026-W48',price_range_score:55.11,status:'FINAL_DUAL_TRACK'},
 current={public_issue_number:36,forecast_week:'2026-W49',publication_status:'X_READY_NOT_CONFIRMED_PUBLISHED'})=>
 ({schema:'CN_PUBLIC_SNAPSHOT_V2',public_series:{latest_completed_score:done,current_public_projection:current}});

test('last eight published slots, oldest first, with eligible scores unchanged and named gaps',()=>{
 const m=completedWeeksStrip(board(),snap());
 assert.equal(m.state,'OK');assert.equal(HISTORY_STRIP_MAX,8);
 assert.deepEqual(m.weeks.slice(0,5).map(w=>[w.public_issue_number,w.forecast_week,w.price_range_score,w.btc_score,w.eth_score]),LIVE.slice(1,6));
 assert.deepEqual(m.weeks.slice(5),LIVE.slice(6).map(([public_issue_number,forecast_week])=>({public_issue_number,forecast_week,score_hold:'SYSTEM_FAULT'})));
 // No derived number of any kind: no average, hit rate, held/missed class or rank.
 assert.equal(m.aggregate,null);assert.equal(m.score_family,'PRICE_RANGE_PRECISION');
 assert.deepEqual(Object.keys(m.weeks[0]).sort(),['btc_score','eth_score','forecast_week','price_range_score','public_issue_number']);
 assert.deepEqual(m.current_week_excluded,{public_issue_number:36,forecast_week:'2026-W49'});
 assert.equal(completedWeeksStrip(board(),snap(),{max:3}).weeks.length,3);
 assert.equal(completedWeeksStrip(board(),snap(),{max:99}).weeks.length,8);
 assert.equal(completedWeeksStrip(board(),snap(),{max:0}).weeks.length,HISTORY_STRIP_MIN);
});

test('completed weeks only: a scoreboard row for the current or a later issue is never shown',()=>{
 const withOpen=board([...LIVE.map(x=>row(...x)),row(36,'2026-W49',99.99,99,99),row(37,'2026-W50',98,98,98)]);
 const m=completedWeeksStrip(withOpen,snap());
 assert.equal(m.state,'OK');
 assert.equal(m.weeks.at(-1).public_issue_number,35);
 assert.ok(m.weeks.every(w=>w.public_issue_number<36&&w.forecast_week<'2026-W49'));
 assert.ok(!JSON.stringify(m.weeks).includes('99.99'));
 // The series must place the completed week before the current one.
 assert.equal(completedWeeksStrip(board(),snap(undefined,{public_issue_number:35,forecast_week:'2026-W49'})).reason,'NOT_BEFORE_CURRENT_WEEK');
 assert.equal(completedWeeksStrip(board(),snap(undefined,{public_issue_number:36,forecast_week:'2026-W48'})).reason,'NOT_BEFORE_CURRENT_WEEK');
 assert.equal(completedWeeksStrip(board(),snap({public_issue_number:35,forecast_week:'2026-W48',price_range_score:55.11,status:'PROVISIONAL_LIVE'})).reason,'COMPLETED_WEEK_UNKNOWN');
});

test('short history: shows what exists, stops at an era change or a gap, and hides below two weeks',()=>{
 const three=completedWeeksStrip(board(LIVE.slice(-3).map(x=>row(...x))),snap());
 assert.deepEqual(three.weeks.map(w=>w.forecast_week),['2026-W46','2026-W47','2026-W48']);
 assert.equal(completedWeeksStrip(board(LIVE.slice(-2).map(x=>row(...x))),snap()).weeks.length,2);
 const one=completedWeeksStrip(board(LIVE.slice(-1).map(x=>row(...x))),snap());
 assert.equal(one.state,'UNAVAILABLE');assert.equal(one.reason,'HISTORY_TOO_SHORT');assert.deepEqual(one.weeks,[]);
 // The legacy-era CN #26 row sits right before CN #27 and is never mixed in.
 const early=completedWeeksStrip(board(LIVE.slice(0,3).map(x=>row(...x))),
  snap({public_issue_number:29,forecast_week:'2026-W42',price_range_score:85.25,status:'FINAL_DUAL_TRACK'},{public_issue_number:30,forecast_week:'2026-W43'}));
 assert.deepEqual(early.weeks.map(w=>w.public_issue_number),[27,28,29]);
 // A missing week ends the strip; later weeks are not joined across the gap.
 const gap=completedWeeksStrip(board(LIVE.filter(x=>x[0]!==32).map(x=>row(...x))),snap());
 assert.deepEqual(gap.weeks.map(w=>w.public_issue_number),[33,34,35]);
});

test('missing data: every absent input returns UNAVAILABLE with no weeks',()=>{
 for(const [scoreboard,snapshot,reason] of [
   [null,snap(),'SCOREBOARD_INVALID'],[undefined,snap(),'SCOREBOARD_INVALID'],[{},snap(),'SCOREBOARD_INVALID'],
   [{...board(),records:undefined},snap(),'SCOREBOARD_INVALID'],[{...board(),records:[]},snap(),'LATEST_ROW_MISSING'],
   [board(),null,'LATEST_SCHEMA_UNSUPPORTED'],[board(),{schema:'CN_PUBLIC_SNAPSHOT_V2'},'CURRENT_WEEK_UNKNOWN'],
   [board(),{schema:'CN_PUBLIC_SNAPSHOT_V2',public_series:{current_public_projection:{public_issue_number:36,forecast_week:'2026-W49'}}},'COMPLETED_WEEK_UNKNOWN'],
   [board(LIVE.slice(0,-1).map(x=>row(...x))),snap(),'LATEST_ROW_MISSING']]){
  const m=completedWeeksStrip(scoreboard,snapshot);
  assert.equal(m.state,'UNAVAILABLE',reason);assert.equal(m.reason,reason);assert.deepEqual(m.weeks,[]);
 }
});

test('malformed data: wrong contract, policy, row text or a disagreeing latest row never yields a strip',()=>{
 const base=board();
 const invalid=[
  {...base,contract:'CN_PUBLIC_HISTORY_SCOREBOARD_V1'},{...base,authority:true},{...base,records:{0:row(...LIVE[8])}},
  {...base,policy:{...base.policy,open_issue_excluded:false}},{...base,policy:{...base.policy,cross_era_aggregate:true}},
  {...base,policy:{...base.policy,retroactive_rescoring:true}},{...base,policy:undefined}];
 for(const scoreboard of invalid)assert.equal(completedWeeksStrip(scoreboard,snap()).reason,'SCOREBOARD_INVALID');
 // The scoreboard must agree with the scored series for the latest completed week.
 assert.equal(completedWeeksStrip(base,snap({public_issue_number:35,forecast_week:'2026-W48',price_range_score:55.12,status:'FINAL_DUAL_TRACK'})).reason,'LATEST_ROW_MISMATCH');
 assert.equal(completedWeeksStrip(base,snap({public_issue_number:35,forecast_week:'2026-W47',price_range_score:55.11,status:'FINAL_DUAL_TRACK'})).reason,'LATEST_ROW_MISMATCH');
 // A malformed latest row hides the strip; a malformed older row ends the run before it.
 const mutate=(issue,change)=>board(LIVE.map(x=>x[0]===issue?{...row(...x),...change}:row(...x)));
 const bad=[{range_display:'Combined 55.11 BTC 56.77 ETH 53.45'},{range_display:'Combined 155.11 · BTC 56.77 · ETH 53.45'},
  {range_display:'Combined 55,11 · BTC 56,77 · ETH 53,45'},{range_display:'Combined 55.11 · BTC 56.77 · ETH 53.45 · extra'},
  {range_display:'Combined NaN · BTC 56.77 · ETH 53.45'},{range_display:null},{range_display:55.11},
  {provenance:'PUBLIC_CN34_2026-W48_DUAL_TRACK_SCORECARD'},{provenance:'PUBLIC_CN35_2026-W54_DUAL_TRACK_SCORECARD'},
  {provenance:'PUBLIC_CN35_W48_USER_CONFIRMED'},{provenance:undefined},{era:'DUAL_TRACK_CANONICAL'},
  {structure_method:'LEGACY_PRE_V2'},{overall:88},{allow_derived_overall:true},{cn:'35'},{cn:35.5}];
 for(const change of bad){
  const m=completedWeeksStrip(mutate(35,change),snap());
  assert.equal(m.state,'UNAVAILABLE',JSON.stringify(change));assert.deepEqual(m.weeks,[]);
  if('cn' in change)continue;
  const older=completedWeeksStrip(mutate(33,change),snap());
  assert.deepEqual(older.weeks.map(w=>w.public_issue_number),[34,35],JSON.stringify(change));
 }
 // A duplicated issue is ambiguous and is treated as missing; weeks out of order end the run.
 const dup=board([...LIVE.map(x=>row(...x)),row(34,'2026-W47',99,99,99)]);
 assert.equal(completedWeeksStrip(dup,snap()).reason,'HISTORY_TOO_SHORT');
 const order=mutate(33,{provenance:'PUBLIC_CN33_2026-W47_DUAL_TRACK_SCORECARD'});
 assert.deepEqual(completedWeeksStrip(order,snap()).weeks.map(w=>w.public_issue_number),[34,35]);
 assert.doesNotThrow(()=>completedWeeksStrip({...base,records:[null,7,'x',[],{cn:35}]},snap()));
});

test('the checked-in public scoreboard yields a strip whose every number is printed in its own row',async()=>{
 const file=JSON.parse(await readFile(new URL('../../history-scoreboard.json',import.meta.url),'utf8'));
 // Built from the file itself so the weekly scoreboard update cannot break this test.
 const last=file.records.reduce((a,b)=>b.cn>a.cn?b:a);
 const week=/_(\d{4})-W(\d{2})_/.exec(last.provenance),score=Number(/^Combined ([\d.]+) /.exec(last.range_display)[1]);
 const done={public_issue_number:last.cn,forecast_week:week[1]+'-W'+week[2],price_range_score:score,status:'FINAL_DUAL_TRACK'};
 const m=completedWeeksStrip(file,snap(done,{public_issue_number:last.cn+1,forecast_week:(Number(week[1])+1)+'-W01'}));
 assert.equal(m.state,'OK');
 assert.ok(m.weeks.length>=HISTORY_STRIP_MIN&&m.weeks.length<=HISTORY_STRIP_MAX);
 assert.equal(m.weeks.at(-1).public_issue_number,last.cn);
 for(const w of m.weeks){
  const source=file.records.find(r=>r.cn===w.public_issue_number);
  if(w.score_hold){
   assert.equal('price_range_score' in w||'btc_score' in w||'eth_score' in w,false);
   if(w.public_issue_number>=33&&w.public_issue_number<=38)assert.equal(w.score_hold,'SYSTEM_FAULT');
  }else assert.equal(source.range_display,'Combined '+w.price_range_score+' · BTC '+w.btc_score+' · ETH '+w.eth_score);
  assert.ok(source.provenance.includes('_'+w.forecast_week+'_'));
 }
});

// Minimal DOM: only what the renderer uses.
function dom({withHost=true,withAnchor=true}={}){
 const el=tag=>({tagName:tag,className:'',id:'',textContent:'',hidden:false,dataset:{},style:{},attrs:{},children:[],
  append(...n){this.children.push(...n)},replaceChildren(...n){this.children=n},setAttribute(k,v){this.attrs[k]=String(v)},
  after(n){this.next=n}});
 const ids={};
 if(withHost)ids['proof-history']=el('section');
 if(withAnchor)ids['proof-completed']=el('section');
 return {ids,createElement:el,getElementById:id=>ids[id]||null};
}
const flat=n=>[n.textContent,...n.children.flatMap(flat)].filter(Boolean);

test('render: bilingual labelled gaps have no score, track, latest marker or score count',()=>{
 const doc=dom();
 const m=renderHistoryStrip(doc,board(),snap(),'da');
 const host=doc.ids['proof-history'];
 assert.equal(m.state,'OK');assert.equal(host.hidden,false);assert.equal(host.dataset.state,'OK');
 assert.equal(host.attrs['aria-labelledby'],'proof-history-title');
 const [title,list,note]=host.children;
 assert.equal(title.tagName,'h3');assert.equal(title.id,'proof-history-title');
 assert.equal(title.textContent,'UGEHISTORIK · PRICE RANGE-PRÆCISION');
 assert.equal(list.tagName,'ol');assert.equal(list.children.length,8);
 assert.equal(list.attrs['aria-label'],'Afsluttede uger fra 2026-W41 til 2026-W48, ældste først');
 assert.deepEqual(flat(list.children[7]),['W48','CN #35','Systemfejl – fallback, ikke scoret']);
 assert.deepEqual(flat(list.children[0]),['W41','CN #28','49,56 %']);
 for(const gap of list.children.slice(5)){
  assert.equal(gap.dataset.latest,undefined);assert.equal(gap.children.length,2);
  assert.doesNotMatch(flat(gap).join(' '),/%|afventer|55,11|47,38|33,69/i);
 }
 // The full week (with year) is on the abbreviation; the bar is decorative and mirrors the printed score.
 assert.equal(list.children[7].children[0].children[0].attrs.title,'2026-W48');
 const track=list.children[4].children[2];
 assert.equal(track.attrs['aria-hidden'],'true');assert.equal(track.children[0].style.width,'81.81%');
 assert.match(note.textContent,/uændrede\. Den igangværende uge er ikke med, og der beregnes intet gennemsnit/);
 // The unit is named so a row of percentages does not read as a success rate.
 assert.match(note.textContent,/Hver score er en formelscore 0–100 \(70 % dækning \+ 30 % Jaccard\), ikke en træfrate eller sandsynlighed\.$/);
 assert.doesNotMatch(flat(host).join(' '),/W49|#36|gennemsnit: |Holdt|Missede/);
 renderHistoryStrip(doc,board(),snap(),'en');
 assert.equal(host.children[0].textContent,'WEEKLY HISTORY · PRICE RANGE PRECISION');
 assert.match(host.children[2].textContent,/Each score is a 0–100 formula score \(70% containment \+ 30% Jaccard\), not a hit rate or a probability\.$/);
 assert.deepEqual(flat(host.children[1].children[7]),['W48','CN #35','System fault – fallback, not scored']);
 assert.equal(host.children.length,3,'a repaint replaces, never appends');
});

test('render: fails closed. Hidden, empty and without an error when data is missing, malformed or throws',()=>{
 const doc=dom();
 renderHistoryStrip(doc,board(),snap(),'da');
 const throwing={get contract(){throw Error('boom')}};
 for(const [scoreboard,snapshot] of [[null,snap()],[board(),null],[{...board(),records:'x'},snap()],
   [board(LIVE.slice(-1).map(x=>row(...x))),snap()],[throwing,snap()]]){
  let m;assert.doesNotThrow(()=>{m=renderHistoryStrip(doc,scoreboard,snapshot,'da')});
  assert.equal(m.state,'UNAVAILABLE');
  assert.equal(doc.ids['proof-history'].hidden,true);
  assert.equal(doc.ids['proof-history'].children.length,0,'no leftover weeks from the previous paint');
  assert.equal(doc.ids['proof-history'].dataset.state,'UNAVAILABLE');
 }
 // The host is created after the completed-week card when absent; without that card nothing happens.
 const fresh=dom({withHost:false});
 renderHistoryStrip(fresh,board(),snap(),'da');
 assert.equal(fresh.ids['proof-completed'].next.id,'proof-history');
 assert.equal(fresh.ids['proof-completed'].next.className,'proof-history');
 assert.equal(renderHistoryStrip(dom({withHost:false,withAnchor:false}),board(),snap(),'da'),null);
});

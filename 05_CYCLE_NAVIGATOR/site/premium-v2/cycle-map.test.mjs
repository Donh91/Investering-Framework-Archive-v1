import test from 'node:test';
import assert from 'node:assert/strict';
import {cycleMapModel,cycleMapMarkup,renderCycleMap} from './cycle-map.mjs';
import {inspectOfficialPublicFeeds} from '../vnext-live/official-feed-parity.mjs';
import {publicationQualifiedObservationView} from './compass-overview.mjs';
function fixture(phase='PRE_ROTATION'){
 const latest={generated_at:'2026-11-17T13:45:00Z',package:{issue_number:35,status:'OK',generated_unix:1794818153,market_cycle_context:{current_phase:phase,next_gate:'Source gate'},decision_projection:{weeks_4_8:{state:'BROAD_ALTSEASON'}}},public_series:{current_public_projection:{public_issue_number:34,forecast_week:'2026-W47'}}};
 const view={delivery_health:'FRESH',weekly:{state:'OK',public_issue_number:34,machine_issue_number:35,forecast_week:'2026-W47'},compass:{state:'FRESH',permit_path_live_gates:true,compass_id:'c'},path:{state:'SOURCE_BOUND',source_identity:'c',source_issue:34,source_week:'2026-W47',current_checkpoint:{key:'BTC',status:'FROZEN_WEEK_REFERENCE'}}};
 return {latest,view};
}
test('even an aligned complete weekly phase and BTC reference cannot light either live marker',()=>{
 for(const p of ['PRE_ROTATION','ROTATION','BROAD_ALTSEASON','PARABOLIC_ALTSEASON','DISTRIBUTION','UNAVAILABLE']){
  const x=fixture(p);
  const elements=new Map(['cn-cycle-map','cn-map-phase-dot','cn-map-rotation-dot'].map(id=>
   [id,{dataset:{},hidden:false,setAttribute(){this.hidden=true;}}]));
  renderCycleMap({getElementById:id=>elements.get(id)},x);
  assert.equal(elements.get('cn-cycle-map').dataset.phase,'UNAVAILABLE');
  assert.equal(elements.get('cn-cycle-map').dataset.rotation,'UNAVAILABLE');
  assert.equal(elements.get('cn-map-phase-dot').hidden,true);
  assert.equal(elements.get('cn-map-rotation-dot').hidden,true);
  assert.ok(cycleMapModel(x).asOf);
 }
});
test('stale, mismatched or future weekly deliveries clear the weekly readback',()=>{for(const change of [x=>x.view.delivery_health='STALE',x=>x.view.weekly.forecast_week='2026-W46',x=>x.latest.package.generated_unix=9999999999]){const x=fixture();change(x);assert.equal(cycleMapModel(x).asOf,null);}});
test('initial markup contains no active dot, no trading wording and no external dependency',()=>{assert.match(cycleMapMarkup,/cn-map-phase-dot[^>]+hidden/);assert.match(cycleMapMarkup,/cn-map-rotation-dot[^>]+hidden/);assert.doesNotMatch(cycleMapMarkup,/https?:|buy now|sell now/i);});

test('the ten rungs show only source-bound participation and clear it on expiry',()=>{
 const latest={schema:'CN_PUBLIC_SNAPSHOT_V2',generated_at:'2026-11-25T10:30:00Z'};
 const bucket={state:'OBSERVED_PROXY',coverage:'TOP100_FULL_RANK_WINDOW',advancing:'MAJORITY',
  outperforming_btc:'MAJORITY',outperforming_eth:'MINORITY'};
 const readback={contract:'CN_CYCLE_PARTICIPATION_READBACK_v1',
  semantics:'OBSERVED_24H_RELATIVE_PERFORMANCE_NOT_CAPITAL_FLOW',
  authority:'DESCRIPTIVE_ONLY_NO_ACTION_OR_FORECAST',status:'OBSERVED_PARTICIPATION',
  relative_leader:'ETH',phase:'UNAVAILABLE',rotation_confirmed:false,
  observed_at_utc:'2026-11-25T10:00:00Z',valid_until_utc:'2026-11-25T18:00:00Z',
  buckets:{LARGE_ALT_PROXY:bucket,MID_ALT_PROXY:bucket,
   SMALL_ALT_PROXY:{...bucket,coverage:'TOP100_TAIL_ONLY_NOT_FULL_SMALL_CAP_UNIVERSE'},
   MICROCAP_PROXY:{state:'UNAVAILABLE'},MEMES:{state:'UNAVAILABLE'}}};
 const compass={contract:'PUBLIC_COMPASS_PROJECTION_v1',full_stack:{
  source_status:{native:'VERIFIED_NEWER_OR_DIFFERENT_SOURCE'},native:{checked_at_utc:'2026-11-25T10:20:00Z'},
  native_cycle_participation_binding:{contract:'CN_CYCLE_PARTICIPATION_BINDING_v1',status:'VERIFIED_NATIVE_AUTO',
   issued_at_utc:'2026-11-25T10:20:00Z',readback}}};
 const map={dataset:{}},ladder={replaceChildren(...children){this.children=children;}}, rotation={};
 const leader={},breadth={};
 const elements={'cn-cycle-map':map,'cn-map-ladder':ladder,'cn-map-rotation-text':rotation,
  'cn-map-leader-summary':leader,'cn-map-breadth-summary':breadth};
 const doc={getElementById:id=>elements[id],createElement:()=>({append(...children){this.children=children;}})};
 const render=nowUtc=>renderCycleMap(doc,{latest,compass,nowUtc,lang:'en'});
 const textAt=(i,j)=>ladder.children[i].children[j].textContent;
 render('2026-11-25T11:00:00Z');
 assert.deepEqual(ladder.children.map(x=>x.children[0].textContent),
  ['BTC','ETH','Large caps','Mid caps','Small caps','Microcaps','Memes','Distribution','Protection','Re-entry']);
 assert.equal(textAt(2,1),'Majority advancing');
 assert.equal(textAt(4,1),'Majority advancing · Top-100 tail');
 assert.equal(textAt(5,1),'No participation observation');
 assert.equal(map.dataset.rotation,'UNAVAILABLE');
 assert.match(rotation.textContent,/Capital rotation unconfirmed/);
 assert.equal(leader.textContent,'ETH leads.');
 // Breadth is always a visible summary row now; mixed majority is stated, never hidden.
 assert.match(breadth.textContent,/more than half are advancing/);
 for(const key of ['LARGE_ALT_PROXY','MID_ALT_PROXY','SMALL_ALT_PROXY'])readback.buckets[key].advancing='MINORITY';
 render('2026-11-25T11:00:00Z');
 assert.match(breadth.textContent,/fewer than half/);
 readback.relative_leader='TIED';
 for(const key of ['LARGE_ALT_PROXY','MID_ALT_PROXY','SMALL_ALT_PROXY'])readback.buckets[key].outperforming_eth='MAJORITY';
 render('2026-11-25T11:00:00Z');
 assert.equal(leader.textContent,'BTC and ETH are tied.');
 render('2026-11-25T18:00:00Z');
 assert.equal(leader.textContent,'Observation unavailable.');
 assert.equal(breadth.textContent,'Unavailable');
 assert.equal(textAt(2,1),'No participation observation');
 readback.rotation_confirmed=true;
 render('2026-11-25T11:00:00Z');
 assert.equal(textAt(2,1),'No participation observation');
 assert.equal(map.dataset.rotation,'UNAVAILABLE');
});

function liveFixture(){
 const latest={schema:'CN_PUBLIC_SNAPSHOT_V2',generated_at:'2026-11-25T10:30:00Z',public_series:{contract:'CN_PUBLIC_SERIES_INDEX_v1'},package:{status:'DEGRADED'}};
 const compass={contract:'PUBLIC_COMPASS_PROJECTION_v1',data_status:'OK',compass_id:'CMP-LIVE',issued_at_utc:'2026-11-25T10:25:00Z',weekly_context:{status:'MISMATCH'},market_now:{directional_state:'BEARISH',eth_relative_state:'STRENGTHENING',market_observation_open_utc:'2026-11-25T09:00:00Z'},full_stack:{official_freshness:{contract:'OFFICIAL_COMPASS_SOURCE_FRESHNESS_READBACK_v1',status:'VERIFIED_OWNER_POLICY',semantics:'SOURCE_FRESHNESS_EXPIRY_NOT_FORECAST_ETA',source_asof_utc:'2026-11-25T09:00:00Z',valid_until_utc:'2026-11-25T12:00:00Z'}}};
 return {latest,compass};
}
const inspect=x=>inspectOfficialPublicFeeds(x.latest,x.compass,{nowUtc:'2026-11-25T11:00:00Z'});
test('native observed momentum reaches actual cycle map independently of weekly mismatch and changes on source mutation',()=>{
 const x=liveFixture(),v=inspect(x);assert.equal(v.weekly.state,'MISMATCH');assert.equal(v.compass.permit_path_live_gates,false);assert.equal(v.compass.action_now,'UNAVAILABLE');
 const model=cycleMapModel({view:v,latest:x.latest});assert.equal(model.observation.direction,'BEARISH');assert.equal(model.phase,null);assert.equal(model.rotation,null);
 const e={textContent:'',hidden:true};const doc={getElementById:id=>id==='cn-cycle-map'?{dataset:{}}:id==='cn-map-live-observation'?e:null};
 renderCycleMap(doc,{view:v,latest:x.latest,lang:'en'});assert.equal(e.hidden,false);assert.match(e.textContent,/Observed momentum: falling/);assert.match(e.textContent,/Not a cycle phase or forecast/);
 assert.match(e.textContent,/Observation hour: \d{1,2} [A-Z][a-z]{2}, \d\d:\d\d UTC/);assert.doesNotMatch(e.textContent,/T\d\d:\d\d:\d\dZ/);
 x.compass.market_now.directional_state='BULLISH';x.compass.market_now.eth_relative_state='WEAKENING';const changed=inspect(x);
 renderCycleMap(doc,{view:changed,latest:x.latest,lang:'en'});assert.match(e.textContent,/Observed momentum: rising/);assert.match(e.textContent,/ETH\/BTC weakening/);assert.equal(changed.compass.action_now,'UNAVAILABLE');
});
test('independent observation rejects expired owner, stale delivery, future observation, malformed enum and unauthenticated source',()=>{
 for(const mutate of [x=>x.compass.full_stack.official_freshness.valid_until_utc='2026-11-25T11:00:00Z',x=>x.latest.generated_at='2026-11-23T10:30:00Z',x=>x.compass.market_now.market_observation_open_utc='2026-11-25T10:26:00Z',x=>x.compass.market_now.directional_state='ROTATION',x=>x.compass.full_stack.official_freshness.status='UNVERIFIED',x=>x.compass.market_now.market_observation_open_utc='2026-11-23T09:00:00Z']){
  const x=liveFixture();mutate(x);const v=inspect(x);assert.equal(v.live_observation,null);assert.equal(cycleMapModel({view:v,latest:x.latest}).observation,null);
 }
});

test('both consumers suppress independently qualified momentum after delivery health changes',()=>{
 const x=liveFixture(),v=inspect(x);assert.ok(v.live_observation);assert.ok(cycleMapModel({view:v,latest:x.latest}).observation);
 for(const health of ['STALE','UNAVAILABLE',undefined]){
  const view={...v,delivery_health:health};assert.equal(cycleMapModel({view,latest:x.latest}).observation,null);
  const e={textContent:'old observation',hidden:false};const doc={getElementById:id=>id==='cn-cycle-map'?{dataset:{}}:id==='cn-map-live-observation'?e:null};
  renderCycleMap(doc,{view,latest:x.latest,lang:'en'});assert.equal(e.hidden,true);assert.equal(e.textContent,'');
 }
 const view={...v,compass:{...v.compass,compass_id:undefined},live_observation:{...v.live_observation,compass_id:undefined}};assert.equal(cycleMapModel({view,latest:x.latest}).observation,null);
});

test('root cycle map and horizon matrix share exact publication and closed-candle gate',()=>{
 const x=liveFixture();x.compass.market_now.new_price_observation=true;
 x.compass.market_now.predecessor_market_observation_open_utc='2026-11-25T08:00:00Z';
 const v=inspect(x);const view={...v,generated_at:x.latest.generated_at,weekly:{...v.weekly,forecast_week:'2026-W48',public_issue_number:36}};
 const publicationLineage={contract:'CN_PUBLICATION_LINEAGE_RELEASE_RECEIPT_v1',semantics:'PUBLIC_BUNDLE_BUILD_TIME_EVIDENCE_NOT_LIVE_CLIENT_FRESHNESS',authority:'READ_ONLY_RECONCILIATION_NO_FORECAST_OR_TRADING_AUTHORITY',source_to_public_equality:'PASS',prospective_forecast_points_created:0,forecast_week:'2026-W48',public_issue_number:36};
 const args={compass:x.compass,view,publicationLineage,now:Date.parse('2026-11-25T11:00:00Z')};
 assert.ok(publicationQualifiedObservationView(args).live_observation);
 assert.equal(publicationQualifiedObservationView({...args,now:Date.parse('2026-11-25T11:31:00Z')}).live_observation,null);
 assert.equal(publicationQualifiedObservationView({...args,publicationLineage:null}).live_observation,null);
 assert.equal(publicationQualifiedObservationView({...args,publicationLineage:{...publicationLineage,public_issue_number:35}}).live_observation,null);
 assert.equal(publicationQualifiedObservationView({...args,now:Date.parse('2026-11-25T11:31:00Z')}).compass.action_now,view.compass.action_now);
});

import './c5-public-readback.test.mjs';
import {projectC5Context} from '../vnext-live/monday-public-bridge.mjs';
import {bindNativeParticipation,bindNativeAltseason,t6ObservationPath,bindT6Observation} from '../cycle-participation.mjs';
import assert from 'node:assert/strict';
import {validateScoreBinding} from '../build-score-bundle.mjs';
import vm from 'node:vm';
import {readFile} from 'node:fs/promises';
import {createHash} from 'node:crypto';
import {resolve,relative} from 'node:path';
import {hourlyFloorReadback,inheritedProtectionOrigin,kompasTruthReadback} from '../kompas-truth-banner.mjs';
const source=await readFile(new URL('../build-public.mjs',import.meta.url),'utf8');
const premium=await readFile(new URL('../market-compass-premium.js',import.meta.url),'utf8');
const hash=s=>createHash('sha256').update(s).digest('hex');
const sort=x=>Array.isArray(x)?x.map(sort):x&&typeof x==='object'?Object.fromEntries(Object.keys(x).sort().map(k=>[k,sort(x[k])])):x;
const signed=(x,key)=>{const digest=hash(JSON.stringify(sort(x)));return {hash:digest,raw:JSON.stringify(sort({...x,[key]:digest}))};};
function fixture(){
 const root='/fixture',now=new Date().toISOString(),files=new Map(),pointers=new Map();
 const autoPath='04_MARKET_LEARNING/entry_signals/auto_market_state/runs/current.json';
 const auto=signed({contract:'AUTO_MARKET_STATE_PACKET_v1',packet_generated_at_utc:now},'packet_sha256');
 files.set(resolve(root,autoPath),auto.raw);
 const weeklyRaw=JSON.stringify({issue_number:29});
 const weeklyPath='05_CYCLE_NAVIGATOR/weekly/2026/W41/CYCLE_NAVIGATOR_MACHINE_PACKAGE.json';
 files.set(resolve(root,weeklyPath),weeklyRaw);
 const wp={week_dir:'05_CYCLE_NAVIGATOR/weekly/2026/W41',iso_year:2026,iso_week:41,issue_number:29,machine_package_sha256:hash(weeklyRaw)};
 const officialPath='04_MARKET_LEARNING/handlekompas/official/daily/c.json';
 const official={contract:'OFFICIAL_DAILY_COMPASS_v1',compass_id:'c',issued_at_utc:now,data_status:'OK',source_bindings:{auto_market_state:{packet_sha256:auto.hash}}};
 const officialRaw=JSON.stringify(official);files.set(resolve(root,officialPath),officialRaw);
 const projectionPath='04_MARKET_LEARNING/handlekompas/official/public/c.json';
 const projectionCore={contract:'PUBLIC_COMPASS_PROJECTION_v1',compass_id:'c',issued_at_utc:now,data_status:'OK',action_now:'HOLD'};
 const projectionSigned=signed(projectionCore,'projection_sha256');
 const projectionSemanticHash=projectionSigned.hash;
 const projectionRaw=projectionSigned.raw;
 files.set(resolve(root,projectionPath),projectionRaw);
 const projectionBytesHash=hash(projectionRaw);
 const projectionFields={public_projection_path:projectionPath,public_projection_content_sha256:projectionBytesHash,
  public_projection_sha256:projectionSemanticHash};
 pointers.set('public',{contract:'PUBLIC_COMPASS_LATEST_POINTER_v1',compass_id:'c',
  issued_at_utc:now,data_status:'OK',...projectionFields});
 pointers.set('official',{contract:'OFFICIAL_DAILY_COMPASS_LATEST_POINTER_v1',compass_path:officialPath,
  compass_id:'c',issued_at_utc:now,data_status:'OK',compass_content_sha256:hash(officialRaw),
  source_packet_sha256:auto.hash,...projectionFields});
 pointers.set('auto',{packet_path:autoPath,packet_sha256:auto.hash,packet_generated_at_utc:now});
 const forecastPath='04_MARKET_LEARNING/handlekompas/shadow_v2/forecasts/f.json';
 const forecast={contract:'SHADOW_COMPASS_V2_FORECAST_v1',forecast_id:'f',issued_at_utc:now,source_fingerprint:'fp',authority:{automatic_promotion:false},source_bindings:{auto_market_state:{packet_path:autoPath,packet_sha256:auto.hash,packet_generated_at_utc:now},cycle_navigator:{iso_year:2026,iso_week:41,issue_number:29,machine_package_sha256:wp.machine_package_sha256}},model_output:{horizons:{'12h':{direction:'UP'}}}};
 const installForecast=()=>{const f=signed(forecast,'forecast_sha256');files.set(resolve(root,forecastPath),f.raw);pointers.set('shadow',{contract:'SHADOW_COMPASS_V2_LATEST_POINTER_v1',forecast_path:forecastPath,forecast_sha256:f.hash,forecast_id:'f',source_fingerprint:'fp'});};installForecast();
 const context={projectC5Context,resolve,relative,createHash,Date,bindNativeParticipation,bindNativeAltseason,t6ObservationPath,bindT6Observation,hourlyFloorReadback,inheritedProtectionOrigin,kompasTruthReadback,repoRoot:root,COMPASS_POINTER_PATH:'public',INTERNAL_COMPASS_POINTER_PATH:'official',AUTO_MARKET_STATE_POINTER_PATH:'auto',NATIVE_COMPASS_POINTER_PATH:'native',SHADOW_COMPASS_V2_POINTER_PATH:'shadow',STRATEGIC_COMPASS_POINTER_PATH:'strategic',MASTER_MONDAY_HANDOFF_PATH:'handoff',readJson:async p=>pointers.get(p),readFile:async(p,encoding)=>{if(!files.has(p))throw Error('missing');return encoding?files.get(p):Buffer.from(files.get(p));}};
 vm.createContext(context);vm.runInContext(source.slice(source.indexOf('function verifiedRelative'),source.indexOf('\nasync function buildCompassEventSnapshot'))+';globalThis.run=buildFullStackReadback;globalThis.digest=verifiedRawDigest;',context);
 return {root,files,pointers,forecast,installForecast,autoPath,officialPath,projectionPath,weeklyPath,weeklyPointer:wp,context,run:()=>context.run({compass_id:'c',issued_at_utc:now,data_status:'OK',action_now:'HOLD'},wp,{issue_number:29})};
}
// A verified weekly delivery pointer is insufficient: the referenced Master
// Monday machine package must itself be readable and match its declared SHA.
for (const mode of ['valid','missing','tampered','tampered-content','wrong-digest','wrong-week','not-ready','escaped-path','wrong-freeze','missing-freeze','complete','sensitive','conflicting-status','analysis-empty','analysis-array','analysis-failure','analysis-unavailable','status-injection']) {
 const f=fixture();
 const pointerPath='research/api_agent/outputs/weekly/2026/W40/MASTER_MONDAY_DELIVERY_POINTER.json';
 const packagePath='research/api_agent/outputs/weekly/2026/W40/MASTER_MONDAY_MACHINE_PACKAGE.json';
 const isFull=['complete','analysis-empty','analysis-array','analysis-failure','analysis-unavailable'].includes(mode);
 const invalidAnalysis=mode==='analysis-empty'?{}:mode==='analysis-array'?[]:mode==='analysis-failure'?{status:'BLOCKED',summary:'FAILED_MODEL_REVIEW'}:mode==='analysis-unavailable'?'UNAVAILABLE':null;
 const analysis=invalidAnalysis!==null?invalidAnalysis:mode==='sensitive'?'PRIVATE_WALLET_KEY_SHOULD_NOT_BE_PUBLIC':'Shadow-only weekly context';
 const machineScore=mode==='status-injection'?'PRIVATE_WALLET_KEY_SHOULD_NOT_BE_PUBLIC':isFull?'READY':'UNAVAILABLE_API_CONTRACT';
 const signedMachine=signed({contract:'MASTER_MONDAY_MACHINE_PACKAGE_v1',iso_year:2026,iso_week:40,freeze_sha256:'a'.repeat(64),api_status:'success',api_receipt:{status:'PASS'},analysis,
  scorecard:{status:machineScore},operational_translation:{status:isFull?'READY':'UNAVAILABLE_API_CONTRACT'}},'package_sha256');
 const machine=signedMachine.raw;
 const pointer={contract:'MASTER_MONDAY_DELIVERY_POINTER_v1',status:mode==='not-ready'?'PARTIAL':'READY',
   iso_year:2026,iso_week:mode==='wrong-week'?39:40,
   ...(mode==='missing-freeze'?{}:{freeze_sha256:mode==='wrong-freeze'?'b'.repeat(64):'a'.repeat(64)}),
   machine_package_path:mode==='escaped-path'?'../../private/secret.json':packagePath,
   machine_package_sha256:mode==='wrong-digest'?'f'.repeat(64):signedMachine.hash,
   scorecard_status:mode==='status-injection'?'PRIVATE_WALLET_KEY_SHOULD_NOT_BE_PUBLIC':['complete','conflicting-status','analysis-empty','analysis-array','analysis-failure','analysis-unavailable'].includes(mode)?'READY':'UNAVAILABLE_API_CONTRACT',
   operational_translation_status:['complete','analysis-empty','analysis-array','analysis-failure','analysis-unavailable'].includes(mode)?'READY':'UNAVAILABLE_API_CONTRACT'};
 const raw=JSON.stringify(pointer);
 f.weeklyPointer.completed_source_year=2026;
 f.weeklyPointer.completed_source_week=40;
 f.weeklyPointer.master_monday_pointer_sha256=hash(raw);
 f.files.set(resolve(f.root,pointerPath),raw);
 f.files.set(resolve(f.root,packagePath),mode==='tampered'?machine.replace('"iso_week":40','"iso_week":39'):mode==='tampered-content'?machine.replace('Shadow-only weekly context','Changed after freeze without digest update'):machine);
 if(mode==='missing')f.files.delete(resolve(f.root,packagePath));
 f.pointers.set('handoff',{pointers:{latest_weekly_output:{path:pointerPath,sha256:hash(raw)}}});
 const result=await f.run();
 const got=result.source_status.master_monday;
 assert.equal(got,['valid','complete','sensitive','conflicting-status','analysis-empty','analysis-array','analysis-failure','analysis-unavailable','status-injection'].includes(mode)?'SOURCE_ALIGNED':'UNVERIFIED','Master Monday target readback: '+mode);
 assert.equal(result.source_status.master_monday_analysis,mode==='complete'?'COMPLETE':mode==='conflicting-status'?'CONFLICTING_ANALYTICS':got==='SOURCE_ALIGNED'?'PARTIAL_ANALYTICS':'UNVERIFIED');
 assert.equal(result.master_monday?.authority,'WEEKLY_CONTEXT_ONLY_NO_CURRENT_ACTION');
 assert.equal(result.master_monday?.machine_package_sha256,undefined);
 assert.equal(result.master_monday?.freeze_sha256,undefined);
 assert.equal(result.master_monday?.machine_package_path,undefined);
 assert.doesNotMatch(JSON.stringify(result.master_monday),/PRIVATE_WALLET_KEY_SHOULD_NOT_BE_PUBLIC/);
 if(mode==='status-injection')assert.equal(result.master_monday.scorecard_status,'UNAVAILABLE');
 if(['analysis-empty','analysis-array','analysis-failure','analysis-unavailable'].includes(mode)){
  assert.equal(result.master_monday.api_analysis_status,'UNAVAILABLE','Failed model analysis cannot be considered present: '+mode);
  assert.notEqual(result.status,'COMPLETE','No overall complete when model analysis unavailable: '+mode);
 }
}

let f=fixture();assert.equal((await f.run()).shadow.status,'ALIGNED_RESEARCH');
f=fixture();f.pointers.get('official').source_packet_sha256='a'.repeat(64);let result=await f.run();assert.equal(result.source_status.official,'DEGRADED');assert.notEqual(result.shadow.status,'ALIGNED_RESEARCH');
f=fixture();f.pointers.get('auto').packet_generated_at_utc='2099-01-01T00:00:00Z';result=await f.run();assert.equal(result.source_status.auto_market_state,'UNVERIFIED');assert.notEqual(result.shadow.status,'ALIGNED_RESEARCH');
f=fixture();f.files.delete(resolve(f.root,f.officialPath));assert.equal((await f.run()).source_status.official,'DEGRADED');
f=fixture();f.files.set(resolve(f.root,f.officialPath),'{}');assert.equal((await f.run()).source_status.official,'DEGRADED');
for(const mode of ['missing','tampered','wrong-issue','valid']){
 f=fixture();const oldRaw=JSON.stringify({issue_number:28});f.forecast.source_bindings.cycle_navigator={iso_year:2026,iso_week:40,issue_number:28,machine_package_sha256:hash(oldRaw)};
 const path=resolve(f.root,'05_CYCLE_NAVIGATOR/weekly/2026/W40/CYCLE_NAVIGATOR_MACHINE_PACKAGE.json');
 if(mode==='valid')f.files.set(path,oldRaw);
 if(mode==='tampered')f.files.set(path,JSON.stringify({issue_number:28,changed:true}));
 if(mode==='wrong-issue'){f.files.set(path,JSON.stringify({issue_number:27}));f.forecast.source_bindings.cycle_navigator.machine_package_sha256=hash(f.files.get(path));}
 f.installForecast();result=await f.run();assert.equal(result.shadow.status,mode==='valid'?'FRESH_RESEARCH':'UNVERIFIED');
 assert.equal(result.shadow.horizons['12h']?.direction,mode==='valid'?'UP':undefined);
}
// The original public bytes must be independently bound to the same Official
// pointer and public projection identity. Exact ID only is never sufficient.
for(const mode of ['missing-pointer','missing-file','wrong-public-digest','wrong-internal-digest',
 'wrong-semantic-hash','wrong-public-id','wrong-internal-id','wrong-public-time',
 'different-public-bytes','correlated-public-tamper','wrong-public-contract','missing-pointer-hash','wrong-source-status']){
 f=fixture();
 const pub=f.pointers.get('public'),internal=f.pointers.get('official');
 const path=resolve(f.root,f.projectionPath);
 if(mode==='missing-pointer')f.pointers.delete('public');
 if(mode==='missing-file')f.files.delete(path);
 if(mode==='wrong-public-digest')pub.public_projection_content_sha256='a'.repeat(64);
 if(mode==='wrong-internal-digest')internal.public_projection_content_sha256='a'.repeat(64);
 if(mode==='wrong-semantic-hash')pub.public_projection_sha256='b'.repeat(64);
 if(mode==='wrong-public-id')pub.compass_id='WRONG';
 if(mode==='wrong-internal-id')internal.compass_id='WRONG';
 if(mode==='wrong-public-time')pub.issued_at_utc='2025-01-01T00:00:00Z';
 if(mode==='different-public-bytes')f.files.set(path,f.files.get(path).replace('HOLD','BUY'));
 if(mode==='correlated-public-tamper'){
  const changed=JSON.parse(f.files.get(path));
  changed.action_now='BUY';
  const mutatedRaw=JSON.stringify(sort(changed));
  f.files.set(path,mutatedRaw);
  const mutatedHash=hash(mutatedRaw);
  pub.public_projection_content_sha256=mutatedHash;
  internal.public_projection_content_sha256=mutatedHash;
  // All three copies of projection_sha256 still agree, but the actual
  // mutated source bytes no longer match its signed semantic digest.
 }
 if(mode==='wrong-public-contract')f.files.set(path,f.files.get(path).replace('PUBLIC_COMPASS_PROJECTION_v1','UNVERIFIED'));
 if(mode==='missing-pointer-hash')delete pub.public_projection_content_sha256;
 if(mode==='wrong-source-status')internal.data_status='DEGRADED';
 result=await f.run();
 assert.equal(result.source_status.official,'DEGRADED','Public projection binding: '+mode);
 assert.equal(result.truth_banner,null,'Truth banner with unbound public projection: '+mode);
 assert.notEqual(result.shadow.status,'ALIGNED_RESEARCH','No validated shadow source when public pointer mismatched: '+mode);
}
// The site-only floor line must fail closed when either input's bytes drift.
for(const mode of ['valid','tampered-forecast-freeze','tampered-auto-packet']){
 const f=fixture();
 const closed='2026-10-10T11:00:00Z',available='2026-10-10T11:15:00Z';
 const auto=signed({contract:'AUTO_MARKET_STATE_PACKET_v1',packet_generated_at_utc:available,
  normalized_state:{live_market:{observation_open_utc:'2026-10-10T10:00:00Z',
   observation_semantics:'COMPLETED_1H_CANDLE_CLOSE_VALUE_ON_CANDLE_OPEN_LABEL',btc_usdt:59000}},
  source_health:{hourly_market:{status:'PASS',classification:'GITHUB_POINTER_TARGET_CHAIN_VALID',
   freshness:{status:'PASS',source_observation_freshness:{status:'PASS',timestamp:closed,max_age_seconds:10800}}}}},
  'packet_sha256');
 f.pointers.set('auto',{packet_path:f.autoPath,packet_generated_at_utc:available,packet_sha256:auto.hash});
 f.files.set(resolve(f.root,f.autoPath),mode==='tampered-auto-packet'?auto.raw.replace('59000','58000'):auto.raw);
 const freeze=JSON.stringify({btc_range_low:60000,price_quote:{BTC:'USDT'},daily_price_path:{
  contract:'CN_FROZEN_DAILY_PRICE_PATH_v1',forecast_week:'2026-W41',BTC:{points:
    Array.from({length:7},(_,i)=>({day:i+1,low:59000}))}}});
 const freezePath=resolve(f.root,f.weeklyPointer.week_dir,'CYCLE_NAVIGATOR_FORECAST_FREEZE.json');
 f.weeklyPointer.forecast_freeze_sha256=hash(freeze);
 f.files.set(freezePath,mode==='tampered-forecast-freeze'?freeze.replace('60000','70000'):freeze);
 const seen=await f.context.run(null,f.weeklyPointer,{issue_number:29,
   generated_unix:Date.parse('2026-10-05T10:00:00Z')/1000});
 assert.equal(seen.hourly_floor_observation?.assets[0].price,mode==='valid'?59000:undefined,mode);
}
// Native metadata must come from the hash-verified target, not a mutable pointer.
for(const mode of ['valid','valid-degraded','health','time','scalar-health','missing-health-status','unknown-health-status']){
 f=fixture();const auto=f.pointers.get('auto');const path='04_MARKET_LEARNING/handlekompas/runs/n.json';
 const run={contract:'NATIVE_HANDLEKOMPAS_v1',action:{NOW:'HOLD_WAIT'},source:{packet_sha256:auto.packet_sha256},DATA_HEALTH:mode==='scalar-health'?'PASS':mode==='missing-health-status'?{}:{status:mode==='unknown-health-status'?'PRIVATE_UNKNOWN_STATUS':mode==='valid-degraded'?'DEGRADED':'PASS',provider_health:{private_detail:'MUST_NOT_BE_PUBLISHED'}},generated_at_utc:auto.packet_generated_at_utc};const n=signed(run,'handlekompas_sha256');
 f.files.set(resolve(f.root,path),n.raw);f.pointers.set('native',{handlekompas_path:path,handlekompas_sha256:n.hash,source_packet_sha256:auto.packet_sha256,NOW:'HOLD_WAIT',data_health:mode==='health'||mode==='valid-degraded'?'DEGRADED':'PASS',generated_at_utc:mode==='time'?'2099-01-01T00:00:00Z':run.generated_at_utc});
 result=await f.run();assert.equal(result.source_status.native,['valid','valid-degraded'].includes(mode)?'SOURCE_ALIGNED':'UNVERIFIED','Producer native health schema: '+mode);
 if(['valid','valid-degraded'].includes(mode)){assert.equal(result.native.data_health,mode==='valid-degraded'?'DEGRADED':'PASS');assert.equal(result.native.now,'HOLD_WAIT');}
 assert.doesNotMatch(JSON.stringify(result.native),/MUST_NOT_BE_PUBLISHED|PRIVATE_UNKNOWN_STATUS/);
}
// Both live fields use the real builder and do not borrow a weekly or Official source.
for(const mode of ['valid','tampered-native','wrong-auto','missing-native','weekly-mismatch','official-mismatch']){
 const f=fixture(),auto=f.pointers.get('auto'),now=auto.packet_generated_at_utc;
 const path='04_MARKET_LEARNING/handlekompas/runs/live.json';
 const expiry=hours=>new Date(Date.parse(now)+hours*3600000).toISOString();
 const row={state:'OBSERVED_PROXY',coverage:'TOP100_FULL_RANK_WINDOW',advancing:'MAJORITY',outperforming_btc:'MAJORITY',outperforming_eth:'HALF'};
 const run={contract:'NATIVE_HANDLEKOMPAS_v1',action:{NOW:'HOLD_WAIT'},source:{packet_sha256:mode==='wrong-auto'?'b'.repeat(64):auto.packet_sha256},DATA_HEALTH:{status:'DEGRADED'},generated_at_utc:now,
  cycle_participation:{contract:'CN_CYCLE_PARTICIPATION_READBACK_v1',semantics:'OBSERVED_24H_RELATIVE_PERFORMANCE_NOT_CAPITAL_FLOW',authority:'DESCRIPTIVE_ONLY_NO_ACTION_OR_FORECAST',status:'OBSERVED_PARTICIPATION',observed_at_utc:now,valid_until_utc:expiry(8),relative_leader:'ETH',phase:'UNAVAILABLE',rotation_confirmed:false,buckets:{LARGE_ALT_PROXY:row,MID_ALT_PROXY:row,SMALL_ALT_PROXY:{...row,coverage:'TOP100_TAIL_ONLY_NOT_FULL_SMALL_CAP_UNIVERSE'},MICROCAP_PROXY:{state:'UNAVAILABLE'},MEMES:{state:'UNAVAILABLE'}}},
  altseason_readback:{contract:'CN_ALTSEASON_OBSERVATION_v1',source:'BLOCKCHAINCENTER_90D',authority:'CONTEXT_ONLY_NO_TRANSITION_OR_ETA',status:'OBSERVED',state:'ALTCOIN_SEASON',observed_at_utc:now,valid_until_utc:expiry(24)}};
 const n=signed(run,'handlekompas_sha256');
 if(mode!=='missing-native')f.files.set(resolve(f.root,path),mode==='tampered-native'?n.raw.replace('ALTCOIN_SEASON','BITCOIN_SEASON'):n.raw);
 f.pointers.set('native',{handlekompas_path:path,handlekompas_sha256:n.hash,source_packet_sha256:auto.packet_sha256,NOW:'HOLD_WAIT',data_health:'DEGRADED',generated_at_utc:now});
 if(mode==='weekly-mismatch')f.weeklyPointer.machine_package_sha256='a'.repeat(64);
 if(mode==='official-mismatch')f.pointers.get('official').source_packet_sha256='b'.repeat(64);
 const result=await f.run(),valid=['valid','weekly-mismatch','official-mismatch'].includes(mode);
 assert.equal(result.native_cycle_participation_binding?.readback.relative_leader,valid?'ETH':undefined,mode);
 assert.equal(result.native_altseason_binding?.readback.state,valid?'ALTCOIN_SEASON':undefined,mode);
}
// T6 research pointer is independently checked against exact observation bytes.
for(const mode of ['valid','tampered','missing','wrong-path','wrong-event','authority']){
 const f=fixture(),at=f.pointers.get('auto').packet_generated_at_utc;
 const root='research/framework_memory/rotation_survival_forward_rows/';
 const path=root+'observations/'+at.slice(0,10)+'_'+'a'.repeat(20)+'.json';
 const authority={binding:false,market_interpretation:'NONE',canonical_acceptance:false,state_change:false,portfolio_action:false,market_threshold_change:false,model_weight_change:false,research_only:true};
 const o={contract:'ROTATION_SURVIVAL_OBSERVATION_v1',authority:{...authority},event:'NO_ELIGIBLE_FIRST_CROSS',observed_at_utc:at,
  source_packet_sha256:'b'.repeat(64),retrospective_creation:false,active_sequence_id_before:null,first_cross_detected:false,right_censored:true,
  axes:{private:'DO_NOT_PUBLISH'}};
 if(mode==='authority')o.authority.portfolio_action=true;
 const raw=JSON.stringify(sort(o))+'\n';
 f.pointers.set(resolve(f.root,root+'LATEST.json'),{contract:'ROTATION_SURVIVAL_LATEST_v1',authority,event:mode==='wrong-event'?'FIRST_CROSS_FROZEN':o.event,
  observation_path:mode==='wrong-path'?root+'observations/../secret.json':path,observation_sha256:hash(raw),observed_at_utc:at,active_sequence_id:null});
 if(mode!=='missing')f.files.set(resolve(f.root,path),mode==='tampered'?raw.replace('DO_NOT_PUBLISH','ALTERED'):raw);
 const r=await f.run();
 assert.equal(r.t6_research_observation?.event,mode==='valid'?'NO_ELIGIBLE_FIRST_CROSS':undefined,mode);
 assert.doesNotMatch(JSON.stringify(r.t6_research_observation),/DO_NOT_PUBLISH|ALTERED/);
}
// Preserve Python integral-float bytes rather than parse/stringify reconstruction.
f=fixture();const raw='{"contract":"FLOAT_TEST","number":1.0}';const digest=hash(raw),withDigest='{"contract":"FLOAT_TEST","number":1.0,"z_sha256":"'+digest+'"}';assert.equal(f.context.digest(withDigest,JSON.parse(withDigest),'z_sha256',digest),true);assert.equal(f.context.digest(withDigest.replace('1.0','2.0'),JSON.parse(withDigest.replace('1.0','2.0')),'z_sha256',digest),false);
function render(status,contract='PUBLIC_COMPASS_PROJECTION_v1',event=null){
 let html='';const root={querySelectorAll:()=>[],querySelector:()=>null,classList:{add:()=>{}},prepend:s=>{html=s.innerHTML}};
 const ctx={document:{getElementById:()=>root,createElement:()=>({querySelector:()=>null,querySelectorAll:()=>[]})},officialReadingState:(v)=>v?.contract==='PUBLIC_COMPASS_PROJECTION_v1'&&v?.data_status==='OK'?'CURRENT':'UNAVAILABLE',scheduleFreshnessExpiry:()=>{},esc:String,HORIZONS:[],officialScale:()=>null,decisionMeta:()=>({live:'UNAVAILABLE',liveEta:'UNKNOWN',weekly:'UNAVAILABLE',weeklyEta:'UNKNOWN'}),cnConclusion:()=>'',recommendationWindow:()=>'',hourlyMonitor:()=>'',decisionDetail:()=>'<p>INVESTOR_DETAIL</p>',compositeIntel:()=>'',pullbackCard:()=>'',riskCurve:()=>'',publicDataStatus:String,capSummary:()=>''};
 vm.createContext(ctx);vm.runInContext(premium.slice(premium.indexOf('function publicAction'),premium.indexOf('\nfunction cnConclusion'))+premium.slice(premium.indexOf('function refreshStatusBanner('),premium.indexOf('function officialReadingState('))
  +premium.slice(premium.indexOf('function renderPremium('),premium.indexOf('\nlet latestSnapshot'))+';globalThis.run=renderPremium;',ctx);
 ctx.run({live_observation:{current_action:{stance:'BUY'}}},{contract,data_status:status,action_now:'HOLD_WAIT_DATA_DEGRADED',issued_at_utc:'2026-10-11T06:30:00Z',bull_bear_scale:{}},event);return html;
}
for(const status of ['DEGRADED','NOT_PUBLISHED','STALE',undefined]){const html=render(status);assert.match(html,/ACTION UNAVAILABLE/);assert.doesNotMatch(html,/Keep current positioning|INVESTOR_DETAIL|APPLIES NOW/);}
assert.match(render('OK'),/CURRENT ACTION<\/span><strong>HOLD<\/strong>/);assert.match(render('OK'),/INVESTOR_DETAIL/);assert.doesNotMatch(render('OK','WRONG_CONTRACT'),/INVESTOR_DETAIL/);
// The premium NOW renderer is the real current site owner. It must NOT
// label an operations/scheduling outage as a live market-move detection.
const scheduled={contract:'PUBLIC_COMPASS_EVENT_STATUS_v1',status:'REASSESSMENT_REQUESTED',
  detected_at_utc:'2026-10-11T07:45:00Z',cause_codes:['SCHEDULED_FREEZE_MISSING']};
const late=render('OK','PUBLIC_COMPASS_PROJECTION_v1',scheduled);
assert.match(late,/SCHEDULED UPDATE DELAYED/);
assert.match(late,/Fresh Compass update requested/);
assert.doesNotMatch(late,/MARKET MOVE DETECTED/);
const retryLate=render('OK','PUBLIC_COMPASS_PROJECTION_v1',{
  ...scheduled,cause_codes:['PRIOR_REQUEST_NOT_BOUND_RETRY','SCHEDULED_FREEZE_MISSING']});
assert.match(retryLate,/SCHEDULED UPDATE DELAYED/);
assert.doesNotMatch(retryLate,/MARKET MOVE DETECTED/);
const trueMove=render('OK','PUBLIC_COMPASS_PROJECTION_v1',{
  ...scheduled,cause_codes:['MARKET_STATE_CHANGED']});
assert.match(trueMove,/MARKET MOVE DETECTED/);
assert.doesNotMatch(trueMove,/SCHEDULED UPDATE DELAYED/);
const oldEvent=render('OK','PUBLIC_COMPASS_PROJECTION_v1',{
  ...scheduled,detected_at_utc:'2026-10-11T06:30:00Z'});
assert.doesNotMatch(oldEvent,/SCHEDULED UPDATE DELAYED/);
assert.doesNotMatch(render('OK'),/SCHEDULED UPDATE DELAYED/);
// SITE must show Monday provenance/completeness without substituting it for
// the current official action or leaking raw API narrative.
{
 const context={esc:String,publicState:String,publicCompassText:String,recommendation:()=>({action:'HOLD'})};
 vm.createContext(context);
 vm.runInContext(premium.slice(premium.indexOf('function compositeIntel('),premium.indexOf('function refreshStatusBanner('))+';globalThis.render=compositeIntel;',context);
 const weekly={contract:'PUBLIC_COMPASS_FULL_STACK_READBACK_v1',status:'PARTIAL_OR_DEGRADED',source_status:{official:'VERIFIED'},
   master_monday:{status:'SOURCE_ALIGNED',completed_week:'2026-W42',analytics_status:'PARTIAL_ANALYTICS'}};
 const html=context.render({data_status:'OK',action_now:'HOLD',full_stack:weekly},'CURRENT');
 assert.match(html,/MONDAY BASELINE/);
 assert.match(html,/2026-W42/);
 assert.match(html,/ANALYSIS PARTIAL/);
 const conflict=context.render({data_status:'OK',action_now:'HOLD',full_stack:{...weekly,master_monday:{status:'SOURCE_ALIGNED',completed_week:'2026-W42',analytics_status:'CONFLICTING_ANALYTICS'}}},'CURRENT');
 assert.match(conflict,/ANALYTICAL SOURCE CONFLICT/);
 assert.match(html,/OFFICIAL ACTION/);
 const missing=context.render({data_status:'OK',action_now:'HOLD',full_stack:{...weekly,master_monday:{status:'UNVERIFIED'}}},'CURRENT');
 assert.match(missing,/MONDAY BASELINE · SOURCE UNVERIFIED/);
}
console.log('FULL_STACK_READBACK_REGRESSION_PASS');

// M3: independent freshness clock, verified historical packet and separate alignment.
for(const [issueAge,packetAge,expected] of [[20,1,'STALE_RESEARCH'],[1,13,'STALE_RESEARCH'],[1,1,'FRESH_RESEARCH'],[1,-1,'STALE_RESEARCH'],[-1,1,'STALE_RESEARCH']]){
 const f=fixture(),now=Date.parse(f.pointers.get('auto').packet_generated_at_utc),issued=new Date(now-issueAge*3600000).toISOString(),asof=new Date(now-(issueAge+packetAge)*3600000).toISOString();
 const path='04_MARKET_LEARNING/entry_signals/auto_market_state/runs/historical.json';
 const packet=signed({contract:'AUTO_MARKET_STATE_PACKET_v1',packet_generated_at_utc:asof,fixture_source_identity:'historical-distinct'},'packet_sha256');
 assert.notEqual(packet.hash,f.pointers.get('auto').packet_sha256);
 f.files.set(resolve(f.root,path),packet.raw);f.forecast.issued_at_utc=issued;
 f.forecast.source_bindings.auto_market_state={packet_path:path,packet_sha256:packet.hash,packet_generated_at_utc:asof};f.installForecast();
 const result=await f.run();assert.equal(result.shadow.status,expected);assert.equal(result.shadow.current_source_aligned,false);assert.equal(result.shadow.official_source_aligned,false);
 assert.equal(result.shadow.authority,'RESEARCH_ONLY_NO_ACTION_PERMISSION');
}

// Exercise actual retained /legacy/ renderer, not just the new root consumer.
{
 const legacy=await readFile(new URL('../compass-product-v5.js',import.meta.url),'utf8');
 const context={esc:v=>String(v??''),words:v=>String(v??''),copy:v=>String(v??''),friendlyAction:v=>v};
 vm.createContext(context);vm.runInContext(legacy.slice(legacy.indexOf('function fullStackSection('),legacy.indexOf('\nfunction render(c,e)'))+';globalThis.renderLegacy=fullStackSection;',context);
 const render=status=>context.renderLegacy({data_status:'OK',full_stack:{contract:'PUBLIC_COMPASS_FULL_STACK_READBACK_v1',source_status:{official:'VERIFIED'},official_action:'HOLD',shadow:{status,horizons:{'1_3d':{direction:'UP',interpretation:'Verified fixture narrative'}}}}});
 assert.match(render('FRESH_RESEARCH'),/Fresh research · separate source/);
 assert.match(render('FRESH_RESEARCH'),/Verified fixture narrative/);
 assert.match(render('FRESH_RESEARCH'),/<span>1–3D<\/span><strong>UP<\/strong>/);
 assert.match(render('ALIGNED_RESEARCH'),/Source-aligned outlook/);
 assert.match(render('STALE_RESEARCH'),/STALE · UP/);
 assert.doesNotMatch(render('STALE_RESEARCH'),/Verified fixture narrative/);
 assert.match(render('UNVERIFIED'),/<span>1–3D<\/span><strong>UNVERIFIED<\/strong>/);
 assert.doesNotMatch(render('UNVERIFIED'),/Verified fixture narrative/);
}

// A skipped forecast week has no score, even when the previous edition exists.
{
  const pointer = {iso_year:2027, iso_week:1, completed_source_year:2026, completed_source_week:53,
    issue_number:41, public_issue_number:40};
  const evaluation = {score_status:'UNAVAILABLE', parameter_coverage_pct:0, structural_score:null,
    price_range_score:null, public_continuity_score:null, decision_utility_score:null,
    parameter_scores:['btc_range','eth_range'].map(parameter_id=>({parameter_id, status:'NOT_EVALUABLE', score:null}))};
  const machine = {issue_number:41, previous_issue_number:40, public_issue_number:40,
    forecast_freeze:{daily_price_path:{forecast_week:'2027-W01'}}, evaluation};
  const scorecard = {contract:'CYCLE_NAVIGATOR_SCORECARD_v1', issue_scored:null,
    completed_iso_year:2026, completed_iso_week:53, ...evaluation};
  const prior = {forecast_week:'2026-W52', machine_issue_number:40, public_issue_number:39};
  const current = {forecast_week:'2027-W01', machine_issue_number:41, public_issue_number:40};
  const series = {contract:'CN_PUBLIC_SERIES_INDEX_v1', recent_lineage:[prior,current]};
  const check = ({p=pointer, m=machine, s=scorecard, r=series}={}) => validateScoreBinding(p,m,s,r);
  check();
  const ordinary = {contract:series.contract, recent_lineage:[{...prior,forecast_week:'2026-W53'},current]};
  const scored = { ...evaluation, score_status:'REPRODUCIBLE', parameter_coverage_pct:100,
    price_range_score:50, public_continuity_score:50, parameter_scores:[
      {parameter_id:'btc_range',status:'SUPPORTED',score:100},
      {parameter_id:'eth_range',status:'CONTRADICTED',score:0}] };
  const regular = {m:{...machine,evaluation:scored},s:{...scorecard,...scored,issue_scored:40},r:ordinary};
  check(regular);
  for (const bad of [
    {...regular,r:series}, {r:ordinary}, {s:{...scorecard,issue_scored:40}},
    {s:{...scorecard,completed_iso_year:2027}}, {s:{...scorecard,completed_iso_week:52}},
    {p:{...pointer,iso_week:2}}, {p:{...pointer,iso_year:2027,iso_week:53}},
    {m:{...machine,previous_issue_number:39}},
    {r:{...series,recent_lineage:[{...prior,public_issue_number:38},current]}},
    {r:{...series,recent_lineage:[{forecast_week:'2026-W53'},prior,current]}},
    {r:{...series,recent_lineage:[{...prior,forecast_week:'2026-W51'},current]}},
    {s:{...scorecard,method_note:'machine and scorecard diverge'}}
  ]) assert.throws(()=>check(bad),/CN score authority mismatch/);
  for (const change of [
    {price_range_score:0}, {public_continuity_score:0}, {structural_score:0},
    {decision_utility_score:0}, {parameter_coverage_pct:1}, {score_status:'REPRODUCIBLE'},
    {parameter_scores:[]}, {parameter_scores:[{parameter_id:'btc_range',status:'NOT_EVALUABLE',score:0}]},
    {parameter_scores:[{parameter_id:'btc_range',status:'SUPPORTED',score:null}]}
  ]) {
    assert.throws(()=>check({m:{...machine,evaluation:{...evaluation,...change}},s:{...scorecard,...change}}),
      /missing week cannot be scored/);
  }
}

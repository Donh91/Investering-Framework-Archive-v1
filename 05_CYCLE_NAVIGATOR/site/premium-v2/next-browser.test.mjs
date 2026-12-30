/**
 * Real NEXT artifact smoke on the exact GitHub Pages repository prefix.
 * Bounded headless Chrome/CDP test, no npm browser dependencies.
 * Emulates 390 and 430 CSS px; NOT physical iPhone Safari approval.
 */
import assert from 'node:assert/strict';
import {createServer} from 'node:http';
import {spawn} from 'node:child_process';
import {existsSync,readFileSync,mkdtempSync,rmSync} from 'node:fs';
import {resolve,dirname,extname,join,sep} from 'node:path';
import {fileURLToPath} from 'node:url';
import {tmpdir} from 'node:os';
import {setTimeout as delay} from 'node:timers/promises';
import {inspectOfficialPublicFeeds} from '../vnext-live/official-feed-parity.mjs';
import {RETIRED_PAGES,retiredStubHtml,verifyRetiredArtifact} from './retire-versions.mjs';

const here=dirname(fileURLToPath(import.meta.url));
const dist=resolve(here,'../dist');
const base='/Investering-Framework-Archive-v1/';
const rootMode=process.argv.includes('--root');
const chrome=[process.env.CHROME_BIN,'/usr/bin/google-chrome','/usr/bin/chromium','/usr/bin/chromium-browser']
 .find(path=>path&&existsSync(path));
assert.ok(chrome,'NEXT_BROWSER_NO_CHROME');
assert.ok(existsSync(resolve(dist,'next/index.html')),'NEXT_BROWSER_NO_REAL_VITE_ROOT');
assert.ok(existsSync(resolve(dist,'next/graph-b/source-graph-b.html')),'NEXT_BROWSER_NO_B_ENTRY');
if(rootMode)assert.ok(existsSync(resolve(dist,'index.html')),'ROOT_BROWSER_MISSING_OFFICIAL_ENTRY');
// One canonical site. --root runs after promote-root.mjs has retired /next/,
// /vnext/, /legacy/ and the kompas-pro-test pages, so it audits exactly the
// bundle that is uploaded: the official root plus redirect stubs. The staged
// NEXT pilot and nested B entries are browser-tested by the run without --root
// (PR gate, before promotion); here the same page checks run on the root.
if(rootMode)await verifyRetiredArtifact(dist);
// This is the exact built and shipped PUBLIC Official, not a test-invented
// live/eligible forecast. A DEGRADED real source must be tested as such.
const builtOfficial=rootMode?JSON.parse(readFileSync(resolve(dist,'data/compass.json'),'utf8')):null;
const builtLatest=rootMode?JSON.parse(readFileSync(resolve(dist,'data/latest.json'),'utf8')):null;
// Isolated browser-only fixtures. These override HTTP responses in this local
// test server, never staged dist files, immutable Official or Pages assets.
let browserFixture=null,fixtureRequests={},heldAnswers=null,failedRequiredFixture=false;
function makeRootFixture(kind){
 const latest=structuredClone(builtLatest),compass=structuredClone(builtOfficial);
 assert.equal(latest?.schema,'CN_PUBLIC_SNAPSHOT_V2','ROOT_FIXTURE_LATEST_CONTRACT');
 assert.equal(compass?.contract,'PUBLIC_COMPASS_PROJECTION_v1','ROOT_FIXTURE_COMPASS_CONTRACT');
 const pointer=latest.pointer,pkg=latest.package;
 const projection=latest.public_series?.current_public_projection;
 assert.ok(pointer&&pkg&&projection,'ROOT_FIXTURE_MISSING_WEEKLY_INPUTS');
 const week=Number(pointer.iso_week),year=Number(pointer.iso_year);
 assert.ok(Number.isInteger(week)&&week>=1&&week<=53&&Number.isInteger(year),
  'ROOT_FIXTURE_WEEK_CLOCK');
 const forecastWeek=year+'-W'+String(week).padStart(2,'0');
 const issue=Number.isInteger(projection.public_issue_number)&&projection.public_issue_number>0?
   projection.public_issue_number:42;
 const now=Date.now(),utc=ms=>new Date(ms).toISOString();
 latest.generated_at=utc(now);
 pointer.issue_number=issue;pointer.status='OK';
 pkg.issue_number=issue;pkg.status='OK';
 pkg.market_cycle_context={current_phase:'UNAVAILABLE',next_gate:'Synthetic fixture gate',why:'No phase established.'};
 pkg.market_state='Test fixture without confirmed leadership';
 pkg.rotation_ladder=[{segment:'BTC',status:'UNCONFIRMED'},{segment:'ETH',status:'UNCONFIRMED'}];
 projection.public_issue_number=issue;projection.forecast_week=forecastWeek;
 compass.compass_id='TEST_ONLY_SOURCE_'+kind.toUpperCase();
 compass.issued_at_utc=utc(now-60000);
 compass.data_status=kind==='degraded'?'DEGRADED':'OK';
 compass.weekly_context={...compass.weekly_context,status:'ALIGNED',
   forecast_week:forecastWeek,public_issue_number:issue};
 compass.full_stack={...compass.full_stack,official_freshness:{
   ...compass.full_stack?.official_freshness,
   contract:'OFFICIAL_COMPASS_SOURCE_FRESHNESS_READBACK_v1',
   status:'VERIFIED_OWNER_POLICY',
   semantics:'SOURCE_FRESHNESS_EXPIRY_NOT_FORECAST_ETA',
   source_asof_utc:utc(now-60000),
   valid_until_utc:utc(now+(kind==='expired'?-1000:3600000))
 }};
 compass.action_now='WAIT';
 compass.horizons={...compass.horizons};
 for(const id of ['NEXT_1_3D','NEXT_5_7D','NEXT_2_3W']){
  compass.horizons[id]={...compass.horizons[id],expected_direction:'UP',
    action_posture:'WAIT',
    expected_path:'Synthetic browser-only source direction; no trading permission.'};
 }
 compass.bull_bear_scale={
  contract:'OFFICIAL_COMPASS_BULL_BEAR_DISPLAY_v1',owner:'OFFICIAL_COMPASS',
  authority:{probability_model:false,site_synthesis_allowed:false},
  resolution:'COARSE_CATEGORICAL_DIRECTION',
  horizons:Object.fromEntries(['1_3d','5_7d','2_3w'].map(id=>[id,
    {status:'OK',bull:5,bear:5}]))
 };
 compass.capitalization_ladder=['BTC','ETH','LARGE_CAPS','MID_CAPS',
   'SMALL_CAPS','MICROCAPS','MEMES'].map(segment=>({
     segment,action:'WAIT',status:'WAIT'
   }));
 const verified=inspectOfficialPublicFeeds(latest,compass,{nowUtc:utc(now)}).compass;
 assert.equal(verified.permit_path_live_gates,kind==='eligible',
   'ROOT_FIXTURE_INSPECTOR_NOT_'+kind.toUpperCase());
 return {latest,compass};
}
// The browser's sourceCurrent gate is the SAME canonical source inspector.
// OK + ALIGNED alone does not establish CURRENT: owner expiry, CN linkage,
// delivery freshness, age and clock semantics must all pass.
const sourceAt=(nowUtc)=>inspectOfficialPublicFeeds(builtLatest,builtOfficial,{nowUtc}).compass;
if(rootMode){
 const expiry=Date.parse(builtOfficial?.full_stack?.official_freshness?.valid_until_utc);
 if(Number.isFinite(expiry)){
  const expired=sourceAt(new Date(expiry+1000).toISOString());
  assert.equal(expired.permit_path_live_gates,false,'ROOT_EXPIRED_OWNER_PROMOTED_TO_CURRENT');
  assert.notEqual(expired.state,'FRESH','ROOT_EXPIRED_OWNER_ISSUER_FRESH');
 }
}

const types={'.html':'text/html','.js':'text/javascript','.mjs':'text/javascript',
 '.css':'text/css','.json':'application/json','.svg':'image/svg+xml','.png':'image/png'};
const server=createServer((req,res)=>{
 let path;
 try{path=decodeURIComponent(new URL(req.url,'http://127.0.0.1').pathname)}
 catch{res.writeHead(400).end();return;}
 if(!path.startsWith(base)){res.writeHead(404).end();return;}
 let rel=path.slice(base.length);
 if(!rel||rel.endsWith('/'))rel+='index.html';
 if(browserFixture&&(rel==='data/latest.json'||rel==='data/compass.json')){
  fixtureRequests[rel]=(fixtureRequests[rel]||0)+1;
  if(failedRequiredFixture&&rel==='data/compass.json'){
   res.writeHead(503,{'Content-Type':'application/json','Cache-Control':'no-store'}).end('{"error":"test-only required source unavailable"}');return;
  }
  const body=JSON.stringify(rel==='data/latest.json'?browserFixture.latest:browserFixture.compass);
  const answer=()=>{if(!res.destroyed)res.writeHead(200,{'Content-Type':'application/json','Cache-Control':'no-store'}).end(body)};
  heldAnswers?heldAnswers.push(answer):answer();
  return;
 }
 const file=resolve(dist,rel);
 if(!file.startsWith(dist+sep)){res.writeHead(403).end();return;}
 try{
  const bytes=readFileSync(file);
  res.writeHead(200,{'Content-Type':types[extname(file)]||'application/octet-stream',
   'Cache-Control':'no-store'}).end(bytes);
 }catch{res.writeHead(404).end('Not found');}
});
await new Promise((ok,bad)=>server.once('error',bad).listen(0,'127.0.0.1',ok));
const origin='http://127.0.0.1:'+server.address().port+base;
// Test-only deterministic fixtures for precisely the two optional public proof
// endpoints. They are NOT source receipts, issued forecasts or live evidence.
const optionalProofIndex='https://raw.githubusercontent.com/Donh91/CycleNavigator-scores/main/v2/scorebook-index.json';
const optionalProofReceipt='https://raw.githubusercontent.com/Donh91/CycleNavigator-scores/main/v2/source-receipts/2026/2026-10-20_PUBLIC_READBACK.json';
const optionalProofUrls=new Set([optionalProofIndex,optionalProofReceipt]);
const proofFixtureIndex={contract:'CN_V2_PUBLIC_SCORE_INDEX_v1'};
const proofFixtureReceipt={contract:'CN_PUBLIC_SOURCE_READBACK_v1',frozen_claims:[{
 public_issue_number:987,forecast_week:'2026-W52',source_repo:'Donh91/Investering-Framework-Archive-v1',
 verification:'PROVISIONAL',sha256:'3'.repeat(64),source_blob_sha1:'2'.repeat(40),
 source_commit:'1'.repeat(40),source_path:'05_CYCLE_NAVIGATOR/weekly/2026/W52/test-fixture.json',
 claim_count:1,eligible_binary_claims:1,abstained_claims:0
}]};
function optionalProofFixture(url,method,kind){
 if(!optionalProofUrls.has(url)||method!=='GET')return null;
 if(kind==='503-index'&&url===optionalProofIndex||kind==='503-receipt'&&url===optionalProofReceipt)
  return {status:503,body:'{}'};
 if(kind==='malformed'&&url===optionalProofIndex)return {status:200,body:'{'};
 const data=url===optionalProofIndex?proofFixtureIndex:structuredClone(proofFixtureReceipt);
 if(kind==='wrong-week'&&url===optionalProofReceipt)data.frozen_claims[0].forecast_week='2026-W51';
 return {status:200,body:JSON.stringify(data)};
}
function isInjectedProofFailure(response,requestId,expected,generation,loaderId,frameId){
 const fixture=expected.get(requestId);
 return !!fixture&&fixture.generation===generation&&fixture.loaderId===loaderId&&fixture.frameId===frameId&&
  response.url===fixture.url&&response.status===fixture.status&&fixture.status===503;
}
// Only a newer completed render after the last held response can clear the
// planted marker. CDP loadingFinished alone is not a DOM/render receipt.
function finalProofRenderReady(report,markerEpoch,lastUrl){
 return !!report&&report.lastTerminal?.includes(lastUrl)&&report.epoch>markerEpoch&&
  report.marker===false&&report.renders?.some(x=>x.epoch>markerEpoch&&x.hasMarker===false&&x.terminals.includes(lastUrl));
}
// Chrome can deliver an intentional HTTP 503 to JS, then cancel its unread
// body (native receipt: exact fulfilled 503, HTTP_ERROR, ERR_ABORTED).
// This is not a successful network load and never qualifies a real failed
// request. Admit only the specifically injected failure with complete evidence.
function proofTransportTerminalOkay(record,{kind,generation,loaderId,frameId,events,dropped,jsTerminals,jsDropped}){
 if(record.generation!==generation||record.loaderId!==loaderId||record.frameId!==frameId)return false;
 if(record.event==='Network.loadingFinished')return true;
 const expectedUrl=kind==='503-index'?optionalProofIndex:kind==='503-receipt'?optionalProofReceipt:null;
 if(record.event!=='Network.loadingFailed'||!expectedUrl||record.url!==expectedUrl||record.status!==503||
  !record.networkId||!record.requestId||dropped!==0||jsDropped!==0)return false;
 const sibling=expectedUrl===optionalProofIndex?optionalProofReceipt:optionalProofIndex;
 if(!Array.isArray(jsTerminals)||jsTerminals.length!==2||
  jsTerminals.filter(x=>x.url===expectedUrl&&x.phase==='HTTP_ERROR'&&x.status===503).length!==1||
  jsTerminals.filter(x=>x.url===sibling&&x.phase==='JSON_VALUE'&&x.status===200).length!==1)return false;
 const associated=events.filter(x=>x.networkId===record.networkId);
 if(associated.some(x=>x.generation!==generation||x.url!==expectedUrl))return false;
 const one=event=>{
  const matches=associated.filter(x=>x.event===event);
  return matches.length===1?matches[0]:null;
 };
 const pause=one('Fetch.requestPaused'),start=one('Network.requestWillBeSent'),
  call=one('Fetch.fulfillRequest.call'),ack=one('Fetch.fulfillRequest.ack'),
  response=one('Network.responseReceived'),terminal=one('Network.loadingFailed');
 const bound=x=>x&&x.loaderId===loaderId&&x.frameId===frameId;
 const fulfilled=x=>bound(x)&&x.requestId===record.requestId&&x.status===503;
 if(!pause||pause.requestId!==record.requestId||pause.status!==503||pause.frameId!==frameId||
  (pause.loaderId!==null&&pause.loaderId!==loaderId)||!bound(start)||!fulfilled(call)||!fulfilled(ack)||
  !bound(response)||response.status!==503||response.matchedInjected!==true||!fulfilled(terminal)||
  terminal.errorText!=='net::ERR_ABORTED'||terminal.canceled!==true||terminal.blockedReason!==null||
  terminal.corsError!==null||terminal.corsFailedParameterPresent!==false||
  associated.some(x=>x.event==='Fetch.fulfillRequest.rejected'||x.event==='Network.loadingFinished'))return false;
 return pause.order<call.order&&start.order<call.order&&call.order<ack.order&&
  ack.order<response.order&&response.order<terminal.order;
}
function proofTransportPairOkay(records,evidence){
 return records.length===2&&new Set(records.map(x=>x.networkId)).size===2&&
  new Set(records.map(x=>x.requestId)).size===2&&
  new Set(records.map(x=>x.url)).size===2&&records.every(x=>x.networkId&&x.requestId&&optionalProofUrls.has(x.url)&&
   proofTransportTerminalOkay(x,evidence));
}
// Ordinary core tests already used synthetic positive source links. Supply
// only those two optional GETs at the page's test fetch boundary; all
// mandatory sources, other methods and URLs use the unchanged native fetch.
// The separately measured root cases below still use actual CDP HTTP events.
function installOrdinaryOptionalProofFixture(testOrigin,fixtures){
 if(location.origin!==testOrigin)return;
 const originalFetch=globalThis.fetch;
 globalThis.fetch=function(input,init){
  let url,method;
  try{
   url=new URL(typeof input==='object'&&input?.url?input.url:String(input),location.href).href;
   method=String(init?.method??input?.method??'GET').toUpperCase();
  }catch{return originalFetch.call(this,input,init)}
  const allowed=url==='https://raw.githubusercontent.com/Donh91/CycleNavigator-scores/main/v2/scorebook-index.json'||
   url==='https://raw.githubusercontent.com/Donh91/CycleNavigator-scores/main/v2/source-receipts/2026/2026-10-20_PUBLIC_READBACK.json';
  const fixture=method==='GET'&&allowed&&Object.prototype.hasOwnProperty.call(fixtures,url)?fixtures[url]:null;
  if(!fixture)return originalFetch.call(this,input,init);
  if(fixture.status!==200||typeof fixture.body!=='string')return Promise.reject(Error('ORDINARY_OPTIONAL_FIXTURE_NOT_POSITIVE'));
  const signal=init?.signal??input?.signal;
  if(signal?.aborted)return Promise.reject(signal.reason);
  return Promise.resolve(new Response(fixture.body,{status:fixture.status,headers:{
   'Content-Type':'application/json','Cache-Control':'no-store','Access-Control-Allow-Origin':'*'}}));
 };
}
const errors=[],responses=[];
let profile=null,browser=null,socket=null;
try{
 // One fresh retry mirrors the canonical Chrome gate and never bypasses
 // browser assertions or the release when both startup attempts fail.
 const failures=[];
 let port=null;
 for(let attempt=1;attempt<=2&&!port;attempt++){
  profile=mkdtempSync(join(tmpdir(),'cn-next-browser-'));
  browser=spawn(chrome,['--headless=new','--no-sandbox','--disable-gpu',
   '--disable-dev-shm-usage',...(attempt===1?['--no-zygote']:[]),
   '--no-first-run','--no-default-browser-check',
   '--remote-debugging-port=0','--user-data-dir='+profile,'about:blank'],
   {stdio:['ignore','ignore','pipe']});
  let stderr='',startupError='';
  browser.on('error',err=>{startupError=String(err.message||err)});
  browser.stderr?.on('data',data=>{stderr=(stderr+data.toString()).slice(-2400)});
  for(let i=0;i<120;i++){
   if(startupError||browser.exitCode!==null||browser.signalCode!==null)break;
   try{
    const p=Number(readFileSync(join(profile,'DevToolsActivePort'),'utf8').split('\n')[0]);
    if(Number.isInteger(p)&&p>0){port=p;break}
   }catch{}
   await delay(100);
  }
  if(port)break;
  failures.push({attempt,exitCode:browser.exitCode,signal:browser.signalCode,
   error:startupError,stderr:stderr.slice(-700)});
  if(browser.exitCode===null&&browser.signalCode===null){
   browser.kill('SIGTERM');
   await Promise.race([new Promise(ok=>browser.once('close',ok)),delay(1000)]);
   if(browser.exitCode===null&&browser.signalCode===null)browser.kill('SIGKILL');
  }
  try{rmSync(profile,{recursive:true,force:true})}catch{}
  profile=null;browser=null;
  if(attempt===1)await delay(400);
 }
 assert.ok(port,'NEXT_CHROME_BOTH_STARTUPS_FAILED:'+JSON.stringify(failures));
 const pages=await (await fetch('http://127.0.0.1:'+port+'/json')).json();
 const page=pages.find(p=>p.type==='page');
 assert.ok(page?.webSocketDebuggerUrl,'NEXT_NO_CDP_TARGET');
 socket=new WebSocket(page.webSocketDebuggerUrl);
 await new Promise((ok,bad)=>{socket.onopen=ok;socket.onerror=bad});
 const pending=new Map();
 let id=0;
 let proofFixtureKind='positive',proofFixtureGeneration=0;
 const proofInjectedFailures=new Map(),proofRequests=new Map(),proofLoaders=new Map(),heldProof=new Map();
 const proofUnpairedTerminals=new Map();
 let holdProof=false,activeProofLoader=null,activeProofFrame=null;
 const closedProofNavigations=new Set(),closedProofNetworkIds=new Set();
 const optionalOutcomes=[];
 let fixtureError=null;
 const proofCommandErrors=[],proofCommandNetwork=new Map();
 let proofCommandErrorsDropped=0,proofCommandNetworkDropped=0;
 const commandSafe=v=>typeof v==='string'?v.replace(/[\x00-\x1f\x7f]/g,' ').slice(0,128):null;
 // Diagnostic only, including ordinary requests abandoned by earlier navigation.
 // This ledger is not used by the measured transport/closure assertions.
 function commandNetworkRecord(networkId,fields){
  if(!networkId)return;
  if(!proofCommandNetwork.has(networkId)&&proofCommandNetwork.size>=128){
   proofCommandNetwork.delete(proofCommandNetwork.keys().next().value);proofCommandNetworkDropped++;
  }
  proofCommandNetwork.set(networkId,{...proofCommandNetwork.get(networkId),...fields});
 }
 function commandLaunch(command,{request,requestId,networkId,frameId}){
  return {command,method:commandSafe(request?.method),url:optionalProofUrls.has(request?.url)?request.url:null,
   requestId:commandSafe(requestId),networkId:commandSafe(networkId),frameId:commandSafe(frameId),
   launchGeneration:proofFixtureGeneration,launchMeasured:holdProof};
 }
 function commandFailed(error,launch){
  fixtureError=String(error);
  let parsed=null;try{parsed=JSON.parse(error?.message)}catch{}
  const item={...launch,currentGeneration:proofFixtureGeneration,currentMeasured:holdProof,
   errorCode:Number.isInteger(parsed?.code)?parsed.code:null,errorMessage:commandSafe(parsed?.message??error?.message)};
  if(proofCommandErrors.length<16)proofCommandErrors.push(item);else proofCommandErrorsDropped++;
 }
 function printCommandDiagnostic(){
  if(fixtureError===null)return;
  console.log('ROOT_OPTIONAL_PROOF_COMMAND_DIAGNOSTIC_v1 '+JSON.stringify({
   errors:proofCommandErrors.map(x=>({...x,networkEvidence:proofCommandNetwork.get(x.networkId)??null})),
   errorsDropped:proofCommandErrorsDropped,networkDropped:proofCommandNetworkDropped
  }));
 }
 const proofDiagnosticEvents=[];
 let proofDiagnosticSequence=0,proofDiagnosticDropped=0;
 // Diagnostic-only: fixed whitelist, bounded event count/string length; never
 // include response bodies, headers, source payloads, or cross-source data.
 function proofTrace(event,{url,networkId,requestId,loaderId,frameId,status,matchedInjected,
  errorText,canceled,blockedReason,corsErrorStatus}={}){
  const safe=v=>typeof v==='string'?v.replace(/[\x00-\x1f\x7f]/g,' ').slice(0,128):null;
  const entry={order:++proofDiagnosticSequence,event,generation:proofFixtureGeneration,
   url:optionalProofUrls.has(url)?url:null,networkId:safe(networkId),requestId:safe(requestId),
   loaderId:safe(loaderId),frameId:safe(frameId),status:Number.isInteger(status)?status:null,
   matchedInjected:typeof matchedInjected==='boolean'?matchedInjected:null,errorText:safe(errorText),
   canceled:typeof canceled==='boolean'?canceled:null,blockedReason:safe(blockedReason),
   corsError:safe(corsErrorStatus?.corsError),corsFailedParameterPresent:typeof corsErrorStatus?.failedParameter==='string'};
  if(proofDiagnosticEvents.length<64)proofDiagnosticEvents.push(entry);
  else proofDiagnosticDropped++;
 }
 socket.onmessage=e=>{
  const msg=JSON.parse(e.data);
  if(msg.method==='Runtime.exceptionThrown'){
   errors.push(String(msg.params?.exceptionDetails?.text||'RUNTIME_EXCEPTION'));
  }
  if(msg.method==='Network.requestWillBeSent'&&optionalProofUrls.has(msg.params?.request?.url)){
   commandNetworkRecord(commandSafe(msg.params.requestId),{networkStarted:{url:msg.params.request.url,
    method:commandSafe(msg.params.request.method),loaderId:commandSafe(msg.params.loaderId),frameId:commandSafe(msg.params.frameId),
    observedGeneration:proofFixtureGeneration,observedMeasured:holdProof}});
  }
  if(msg.method==='Network.requestWillBeSent'&&msg.params?.request?.method==='GET'&&optionalProofUrls.has(msg.params?.request?.url)&&
   closedProofNavigations.has(JSON.stringify([msg.params.loaderId,msg.params.frameId]))){
   fixtureError='PROOF_FIXTURE_LATE_CLOSED_NAVIGATION_GET:'+msg.params.requestId;
  }
  if(holdProof&&msg.method==='Network.requestWillBeSent'&&msg.params?.request?.method==='GET'&&optionalProofUrls.has(msg.params?.request?.url)){
   proofLoaders.set(msg.params.requestId,{loaderId:msg.params.loaderId,frameId:msg.params.frameId});
   proofTrace('Network.requestWillBeSent',{url:msg.params.request.url,networkId:msg.params.requestId,
    loaderId:msg.params.loaderId,frameId:msg.params.frameId});
  }
  if(msg.method==='Fetch.requestPaused'){
   const {request,requestId,networkId}=msg.params;
   if(closedProofNetworkIds.has(networkId)){
    fixtureError='PROOF_FIXTURE_LATE_CLOSED_NETWORK_PAUSE:'+networkId;
    send('Fetch.failRequest',{requestId,errorReason:'Failed'}).catch(()=>{});return;
   }
   if(!holdProof){
    // No CDP interception is allowed in the ordinary/inert phase. A delayed
    // unexpected pause is an infrastructure fault, never silently ignored.
    fixtureError='PROOF_FIXTURE_UNARMED_INTERCEPTION:'+requestId;
    const launch=commandLaunch('Fetch.failRequest',msg.params);
    send('Fetch.failRequest',{requestId,errorReason:'Failed'}).catch(e=>commandFailed(e,launch));return;
   }
   const reply=optionalProofFixture(request.url,request.method,proofFixtureKind);
   if(!reply){
    const launch=commandLaunch('Fetch.continueRequest',msg.params);
    if(launch.url)commandNetworkRecord(launch.networkId,{pause:launch});
    send('Fetch.continueRequest',{requestId}).catch(e=>commandFailed(e,launch));return;
   }
   if(!networkId){fixtureError='PROOF_FIXTURE_NETWORK_ID_MISSING';send('Fetch.failRequest',{requestId,errorReason:'Failed'}).catch(()=>{});return;}
   if(proofUnpairedTerminals.has(networkId)||optionalOutcomes.some(x=>x.networkId===networkId)||proofRequests.has(networkId)){
    fixtureError='PROOF_FIXTURE_STALE_OR_DUPLICATE_PAUSE:'+networkId;
    send('Fetch.failRequest',{requestId,errorReason:'Failed'}).catch(()=>{});return;
   }
   const record={url:request.url,status:reply.status,generation:proofFixtureGeneration,
    networkId,requestId,reply};
   proofTrace('Fetch.requestPaused',{url:request.url,networkId,requestId,status:reply.status,
    loaderId:proofLoaders.get(networkId)?.loaderId,frameId:msg.params.frameId});
   proofRequests.set(networkId,record);
   heldProof.set(networkId,record);
   return;
  }
  if(msg.method==='Network.loadingFinished'||msg.method==='Network.loadingFailed'){
   const networkId=msg.params.requestId,record=proofRequests.get(networkId),binding=proofLoaders.get(networkId);
   if(closedProofNetworkIds.has(networkId))fixtureError='PROOF_FIXTURE_LATE_CLOSED_NETWORK_TERMINAL:'+networkId;
   const diagnosticId=commandSafe(networkId);
   if(proofCommandNetwork.has(diagnosticId))commandNetworkRecord(diagnosticId,{terminal:{
    event:msg.method,observedGeneration:proofFixtureGeneration,observedMeasured:holdProof,
    errorText:commandSafe(msg.params.errorText),canceled:typeof msg.params.canceled==='boolean'?msg.params.canceled:null,
    blockedReason:commandSafe(msg.params.blockedReason),corsError:commandSafe(msg.params.corsErrorStatus?.corsError),
    corsFailedParameterPresent:typeof msg.params.corsErrorStatus?.failedParameter==='string'}});
   if(record||binding)proofTrace(msg.method,{url:record?.url??proofDiagnosticEvents.find(x=>x.networkId===networkId)?.url,
    networkId,requestId:record?.requestId,loaderId:record?.loaderId??binding?.loaderId,frameId:record?.frameId??binding?.frameId,
    status:record?.status,errorText:msg.params.errorText,canceled:msg.params.canceled,
    blockedReason:msg.params.blockedReason,corsErrorStatus:msg.params.corsErrorStatus});
   if(record){optionalOutcomes.push({...record,event:msg.method});proofRequests.delete(networkId);heldProof.delete(networkId);}
   else if(binding)proofUnpairedTerminals.set(networkId,{...binding,event:msg.method,generation:proofFixtureGeneration});
   // Network may terminate before Fetch has paused. Reconcile the loader,
   // but retain separate unpaired evidence so it cannot become a valid pair.
   proofLoaders.delete(networkId);
  }
  if(msg.method==='Network.responseReceived'){
   const response=msg.params?.response||{};
   if(holdProof&&optionalProofUrls.has(response.url))proofTrace('Network.responseReceived',{
    url:response.url,networkId:msg.params.requestId,loaderId:msg.params.loaderId,frameId:msg.params.frameId,
    status:response.status,matchedInjected:isInjectedProofFailure(response,msg.params.requestId,proofInjectedFailures,
     proofFixtureGeneration,msg.params.loaderId,msg.params.frameId)});
   if(response.status>=400&&/\.(?:html|js|css|json|svg)(?:$|\?)/.test(response.url||'')){
    if(isInjectedProofFailure(response,msg.params.requestId,proofInjectedFailures,proofFixtureGeneration,
      msg.params.loaderId,msg.params.frameId))
     proofInjectedFailures.delete(msg.params.requestId);
    else responses.push({url:response.url,status:response.status});
   }
  }
  if(msg.id&&pending.has(msg.id)){
   const entry=pending.get(msg.id);pending.delete(msg.id);
   msg.error?entry.reject(Error(JSON.stringify(msg.error))):entry.resolve(msg.result);
  }
 };
 function send(method,params={}){
  return new Promise((ok,bad)=>{
   const serial=++id;
   pending.set(serial,{resolve:ok,reject:bad});
   socket.send(JSON.stringify({id:serial,method,params}));
   const timeout=setTimeout(()=>{
    if(pending.has(serial)){pending.delete(serial);bad(Error('NEXT_CDP_TIMEOUT:'+method))}
   },10000);
   timeout.unref();
  });
 }
 async function fulfillOptionalProof(record){
  const binding=proofLoaders.get(record.networkId);
  if(holdProof)assert.ok(binding?.loaderId&&binding?.frameId&&record.generation===proofFixtureGeneration&&binding.loaderId===activeProofLoader&&
   binding.frameId===activeProofFrame,'PROOF_FIXTURE_WRONG_NAVIGATION');
  if(binding)Object.assign(record,binding);
  if(record.status===503)proofInjectedFailures.set(record.networkId,record);
  heldProof.delete(record.networkId);
  proofTrace('Fetch.fulfillRequest.call',record);
  try{
   await fulfillProofReply(record.requestId,record.reply);
   proofTrace('Fetch.fulfillRequest.ack',record);
  }catch(error){proofTrace('Fetch.fulfillRequest.rejected',record);throw error;}
 }
 async function fulfillProofReply(requestId,reply){
  await send('Fetch.fulfillRequest',{requestId,responseCode:reply.status,
   responseHeaders:[{name:'Content-Type',value:'application/json'},
    {name:'Cache-Control',value:'no-store'},{name:'Access-Control-Allow-Origin',value:'*'}],
   body:Buffer.from(reply.body).toString('base64')});
 }
 async function waitProof(what,fn,attempts=150){
  for(let i=0;i<attempts;i++){const value=await fn();if(value)return value;await delay(100);}
  throw Error('PROOF_FIXTURE_WAIT:'+what+':'+JSON.stringify({generation:proofFixtureGeneration,holdProof,
   loader:activeProofLoader,frame:activeProofFrame,pending:[...proofRequests.values()].map(({url,networkId,generation})=>({url,networkId,generation,binding:proofLoaders.get(networkId)})),
   held:[...heldProof.keys()],networkPending:[...proofLoaders.entries()],unpairedTerminals:[...proofUnpairedTerminals.entries()],terminals:optionalOutcomes.map(({networkId,event,generation})=>({networkId,event,generation})),fixtureError}));
 }
 async function evaluate(fn){
  const result=await send('Runtime.evaluate',{expression:'('+fn.toString()+')()',
   returnByValue:true,awaitPromise:true});
  if(result.exceptionDetails)throw Error('NEXT_BROWSER_EVALUATION:'+JSON.stringify(result.exceptionDetails));
  return result.result?.value;
 }
 await send('Page.enable');
 await send('Runtime.enable');
 await send('Network.enable');
 const ordinaryFixtures=Object.fromEntries([...optionalProofUrls].map(url=>[url,optionalProofFixture(url,'GET','positive')]));
 const ordinaryScript=await send('Page.addScriptToEvaluateOnNewDocument',{source:'('+installOrdinaryOptionalProofFixture.toString()+')('+
  JSON.stringify(new URL(origin).origin)+','+JSON.stringify(ordinaryFixtures)+')'});
 assert.ok(ordinaryScript.identifier,'ORDINARY_OPTIONAL_FIXTURE_NOT_INSTALLED');
 console.log('ORDINARY_OPTIONAL_PROOF_FIXTURE_MODE: JS_RESPONSE_ONLY_NOT_NATIVE_TRANSPORT');
 const results=[];
 function rootHydrationReady(){
  const source=document.getElementById('pro-source-status')?.textContent?.trim();
  return document.readyState==='complete'&&
   document.getElementById('compass-pro')?.dataset.publicFeedHydrated==='true'&&
   !!source&&!/^(Kontrollerer officiel kilde og gyldighed…|Checking the official source and its validity…)$/.test(source);
 }
 // 320 CSS-px reflow is an additional automated narrow-viewport proxy.
 // This is NOT a physical iPhone Safari/VoiceOver/200% zoom certification.
 for(const width of rootMode?[]:[390,430,1440,320]){
  await send('Emulation.setDeviceMetricsOverride',{width,height:width===390?844:width===430?932:width===320?700:1000,
   deviceScaleFactor:1,mobile:width<600});
  await send('Page.navigate',{url:origin+'next/'});
  let ready=false;
  for(let attempt=0;attempt<100;attempt++){
   await delay(100);
   ready=await evaluate(()=>document.readyState==='complete'&&
    !!document.getElementById('official-pilot-path')&&
    (document.getElementById('feed-status')?.textContent||'')!=='Kontrollerer kanonisk, offentligt CN-datasæt. Ingen demo-priser.');
   if(ready)break;
  }
  assert.ok(ready,'NEXT_SOURCE_APP_NOT_READY:'+width);
  const report=await evaluate(()=>{
   const $=q=>document.querySelector(q);
   const ids=['variant-panel','chart','proof-explorer','official-product-pilot','official-pilot-path'];
   const present=ids.every(id=>!!document.getElementById(id));
   const logo=$('.dev-brand img');
   const label=$('[data-asset="BTC"]');
   const alternate=$('[data-asset="ETH"]');
   const touch=[...document.querySelectorAll('[data-asset],[data-lang]')].map(b=>{
    const r=b.getBoundingClientRect();return {w:r.width,h:r.height};
   });
   const horizonCards=[...document.querySelectorAll('.official-pilot-horizon')];
   const horizonSourceState=$('#official-product-pilot')?.dataset.sourceState||'unavailable';
   const horizonsPresent=horizonCards.length===5;
   const horizonSemantics=horizonCards.every(card=>{
    const posture=card.querySelector('.official-pilot-horizon-posture');
    return !!card.querySelector('.official-pilot-horizon-direction')&&!!posture&&
     card.dataset.sourceState===horizonSourceState&&
     (horizonSourceState!=='expired'||(posture.textContent==='UDLØBET'||posture.textContent==='EXPIRED'));
   });
   const pathStageCount=document.querySelectorAll('#official-pilot-path li').length;
   const bounds=el=>{if(!el)return null;const r=el.getBoundingClientRect();
    return {top:r.top,bottom:r.bottom,left:r.left,right:r.right,height:r.height};};
   const decisionFold={
    summary:bounds($('.premium-decision-summary')),
    action:bounds($('.premium-decision-summary .official-pilot-action')),
    gate:bounds($('.premium-decision-summary #official-pilot-gate')),
    graph:bounds($('#variant-panel')),
    detail:bounds($('.premium-compass-detail')),
    gateCount:document.querySelectorAll('#official-pilot-gate').length,
    gateWithinSummary:$('.premium-decision-summary')?.contains($('#official-pilot-gate'))===true,
    actionCount:document.querySelectorAll('#official-pilot-action').length,
    headingCount:document.querySelectorAll('#official-product-pilot').length,
    viewportHeight:innerHeight
   };
   const before=$('.premium-entry-navigation [data-premium-nav="compass"]')?.textContent||'';
   $('[data-lang="en"]')?.click();
   const english=$('.premium-entry-navigation [data-premium-nav="compass"]')?.textContent||'';
   $('[data-lang="da"]')?.click();
   const danish=$('.premium-entry-navigation [data-premium-nav="compass"]')?.textContent||'';
   alternate?.click();
   return {width:innerWidth,overflow:Math.max(document.body.scrollWidth,document.documentElement.scrollWidth)-innerWidth,
    present,logo:!!logo?.complete&&logo.naturalWidth>0,
    originalB:!!$('#chart[viewBox="0 0 1000 405"]'),links:[...document.querySelectorAll('.premium-entry-navigation a')].map(a=>a.getAttribute('href')),
    before,english,danish,touch,horizonsPresent,horizonSemantics,horizonSourceState,pathStageCount,
    sourceState:$('#source-state')?.textContent||'',
    sourceStatus:$('#feed-status')?.textContent||'',decisionFold,
    btc:!!label,eth:!!alternate,rootPath:location.pathname,
    officialHome:document.body.classList.contains('premium-home'),
    noindex:!!document.querySelector('meta[name="robots"][content*="noindex"]'),
    priorLink:$('.premium-entry-canonical')?.getAttribute('href'),
    dataLinks:[...document.querySelectorAll('.premium-meta-links a')].map(a=>a.getAttribute('href')),
    title:$('h1[data-premium-copy="title"]')?.textContent||''};
  });
  await delay(400);
  const selection=await evaluate(()=>({
   ethSelected:document.querySelector('[data-asset="ETH"]')?.getAttribute('aria-pressed')==='true',
   pair:document.getElementById('pair')?.textContent
  }));
  assert.equal(report.width,width,'NEXT_WRONG_VIEWPORT');
  assert.ok(report.present&&report.originalB,'NEXT_MISSING_REAL_PREMIUM_MARKUP:'+width);
  assert.ok(report.logo,'NEXT_REAL_CN_LOGO_NOT_LOADED:'+width);
  const fold=report.decisionFold;
  assert.ok(fold.summary&&fold.action&&fold.graph&&fold.detail&&fold.gate,
    'NEXT_DECISION_FIRST_MARKUP_MISSING:'+width);
  assert.equal(fold.actionCount,1,'NEXT_ACTION_ISSUER_DUPLICATED:'+width);
  assert.equal(fold.headingCount,1,'NEXT_COMPASS_ISSUER_DUPLICATED:'+width);
  assert.equal(fold.gateCount,1,'NEXT_SOURCE_GATE_DUPLICATED:'+width);
  assert.ok(fold.summary.top>=0&&fold.summary.top<fold.viewportHeight,
    'NEXT_FIRST_FOLD_SUMMARY_NOT_VISIBLE:'+width+':'+JSON.stringify(fold));
  assert.ok(fold.action.top>=fold.summary.top&&
    fold.action.bottom<=fold.summary.bottom+3,
    'NEXT_ACTION_NOT_IN_SUMMARY:'+width);
  assert.ok(fold.gateWithinSummary,
    'NEXT_SOURCE_GATE_MUST_BELONG_TO_DECISION_SUMMARY:'+width);
  // UNAVAILABLE or expired data may deliberately hide the source gate.
  // A display:none element has a zero rectangle and must not fail geometry.
  if(fold.gate.height>0)assert.ok(fold.gate.top>=fold.summary.top&&
    fold.gate.bottom<=fold.summary.bottom+3,
    'NEXT_VISIBLE_GATE_NOT_IN_SUMMARY:'+width);
  assert.ok(fold.summary.bottom<=fold.graph.top+2&&fold.graph.bottom<=fold.detail.top+2,
    'NEXT_WRONG_DECISION_GRAPH_DETAIL_ORDER:'+width);
  if(width===390||width===430){
   assert.ok(fold.action.bottom<=fold.viewportHeight,
    'NEXT_MOBILE_ACTION_BELOW_FIRST_FOLD:'+width+':'+JSON.stringify(fold));
   assert.ok(fold.gate.height===0||fold.gate.bottom<=fold.viewportHeight,
    'NEXT_MOBILE_SOURCE_CONFIRMATION_BELOW_FIRST_FOLD:'+width+':'+JSON.stringify(fold));
   assert.ok(fold.graph.top<fold.viewportHeight,
    'NEXT_MOBILE_APPROVED_GRAPH_B_BELOW_FIRST_FOLD:'+width+':'+JSON.stringify(fold));
  }
  assert.ok(report.overflow<=2,'NEXT_HORIZONTAL_OVERFLOW:'+width+':'+report.overflow);
  assert.equal(report.english,'Compass','NEXT_LANGUAGE_EN');
  assert.equal(report.danish,'Kompas','NEXT_LANGUAGE_DA');
  assert.ok(report.links.includes('#proof-explorer')&&report.links.includes('#official-pilot-path'),
   'NEXT_MISSING_SECTION_NAV');
  assert.ok(report.touch.every(x=>x.w>=44&&x.h>=44),'NEXT_TOUCH_TARGET_TOO_SMALL');
  assert.ok(report.horizonSemantics,'NEXT_COMPASS_HORIZON_MARKUP_OR_EXPIRED_ACTION');
  assert.ok(report.horizonSourceState==='unavailable'||
    (report.horizonsPresent&&report.pathStageCount===10),
   'NEXT_HORIZON_SOURCE_OR_PATH_COUNT_MISMATCH');
  assert.ok(selection.ethSelected&&selection.pair==='ETH / USDT',
    'NEXT_BTC_ETH_NOT_INTERACTIVE_OR_NATIVE_QUOTE_MISMATCH:'+JSON.stringify(selection));
  assert.ok(report.rootPath.endsWith(base+'next/'),'NEXT_WRONG_BASEPATH');
  // Current NEXT pilot is retained for source/rollback coverage; root audited below.
  assert.equal(errors.length,0,'NEXT_BROWSER_JS_EXCEPTIONS:'+JSON.stringify(errors));
  assert.equal(responses.length,0,'NEXT_BROWSER_FAILED_ASSETS:'+JSON.stringify(responses));
  results.push({width,overflow:report.overflow,originalB:true,logo:true,
   officialInputsPresent:report.present,daEn:true,ethSelected:true,failClosed:!!report.sourceStatus,
   decisionFirst:true,actionVisibleInFirstFold:fold.action.top<fold.viewportHeight,
   firstFoldMetrics:{viewportHeight:fold.viewportHeight,summaryTop:Math.round(fold.summary.top),
    summaryBottom:Math.round(fold.summary.bottom),actionTop:Math.round(fold.action.top),
    actionBottom:Math.round(fold.action.bottom),gateTop:Math.round(fold.gate.top),
    gateBottom:Math.round(fold.gate.bottom),graphTop:Math.round(fold.graph.top)}});
  if(width===430){
   // Adversarial live refresh failure, not merely an adapter unit assertion:
   // a previously rendered Official action must not reappear on language switch.
   await evaluate(()=>{
    window.fetch=async()=>{throw Error('INTENTIONAL_TEST_ONLY_OFFLINE')};
    Object.defineProperty(document,'hidden',{configurable:true,get:()=>false});
    document.dispatchEvent(new Event('visibilitychange'));
    return true;
   });
   await delay(450);
   const staleAction=await evaluate(()=>{
    document.querySelector('[data-lang="en"]')?.click();
    const status=document.getElementById('official-pilot-status')?.textContent||'';
    const action=document.getElementById('official-pilot-action')?.textContent||'';
    const bias=document.getElementById('official-pilot-bias')?.textContent||'';
    const biasNote=document.getElementById('official-pilot-bias-note')?.textContent||'';
    document.querySelector('[data-asset="BTC"]')?.click();
    document.querySelector('[data-lang="da"]')?.click();
    const quote=document.getElementById('observed-value')?.textContent||'';
    const pair=document.getElementById('pair')?.textContent||'';
    return {status,action,quote,pair,bias,biasNote};
   });
   assert.equal(staleAction.status,'SOURCE UNAVAILABLE','NEXT_OFFLINE_RESURRECTED_CURRENT_COMPASS');
   assert.equal(staleAction.action,'—','NEXT_OFFLINE_RESTORED_CURRENT_ACTION');
   assert.equal(staleAction.bias,'—','NEXT_OFFLINE_RETAINED_BULL_BEAR');
   assert.match(staleAction.biasNote,/No verified Bull\/Bear/,'NEXT_OFFLINE_RETAINED_BIAS_VALIDITY');
   assert.equal(staleAction.quote,'—','NEXT_ASSET_SWITCH_BORROWED_PRIOR_PRICE');
   assert.equal(staleAction.pair,'BTC / UNAVAILABLE','NEXT_ASSET_SWITCH_WRONG_SELECTED_PAIR');
  }
 }
 if(!rootMode){
 await send('Page.navigate',{url:origin+'next/graph-b/source-graph-b.html'});
 let nested=false;
 for(let i=0;i<40;i++){
  await delay(100);
  nested=await evaluate(()=>document.readyState==='complete'&&!!document.getElementById('chart'));
  if(nested)break;
 }
 assert.ok(nested,'NEXT_NESTED_B_ENTRY_NOT_AVAILABLE');
 assert.deepEqual(responses,[],'NEXT_NESTED_ASSET_MISSING');
 assert.deepEqual(errors,[],'NEXT_NESTED_RUNTIME_EXCEPTION');
 }

 // The third built page must load its REAL bundled PRO/Graph B source modules.
 // A static HTML string test alone cannot detect missing JS/CSS or broken events.
 // Staged run: the built /next/unified.html. --root: the same document as
 // promoted to the official root (the staged entry is a redirect stub there).
 const unifiedUrl=rootMode?origin:origin+'next/unified.html';
 const unified=[];
 for(const width of [390,430]){
  await send('Emulation.setDeviceMetricsOverride',{
    width,height:width===390?844:932,deviceScaleFactor:1,mobile:true});
  await send('Page.navigate',{url:unifiedUrl});
  let ready=false;
  for(let attempt=0;attempt<100;attempt++){
   await delay(100);
   ready=await evaluate(()=>document.readyState==='complete'&&
     !!document.getElementById('compass-pro')&&!!document.getElementById('chart')&&
     (document.getElementById('pro-source-status')?.textContent||'')!==
       'Kontrollerer officiel kilde og gyldighed…');
   if(ready)break;
  }
  assert.ok(ready,'UNIFIED_MODULE_BOOT_MISSING:'+width);
  const measured=await evaluate(()=>{
   const id=x=>document.querySelectorAll('[id="'+x+'"]').length;
   const ids=[...document.querySelectorAll('[id]')].map(x=>x.id);
   const pro=document.getElementById('compass-pro'),graph=document.getElementById('variant-panel');
   const source=document.getElementById('pro-source-status')?.textContent||'';
   const nav=document.querySelector('.premium-entry-navigation');
   document.querySelector('[data-lang="en"]')?.click();
   const english=document.getElementById('pro-heading')?.textContent;
   document.querySelector('[data-lang="da"]')?.click();
   const danish=document.getElementById('pro-heading')?.textContent;
   document.querySelector('[data-investor-lens="micro"]')?.click();
   return {
    width:innerWidth,overflow:document.documentElement.scrollWidth-document.documentElement.clientWidth,
    source,english,danish,
    micro:document.querySelector('[data-investor-lens="micro"]')?.getAttribute('aria-pressed'),
    uniqueIds:new Set(ids).size===ids.length,
    singleton:['chart','variant-panel','compass-pro','premium-now-action',
      'premium-risk-steps','premium-path-rail','official-path-view','proof-explorer',
      'pro-reentry-state','cn-forward-source-status'].every(x=>id(x)===1),
    noLegacy:!document.getElementById('official-product-pilot'),
    noindex:document.querySelector('meta[name="robots"]')?.content?.includes('noindex'),
    navBeforePro:nav?.getBoundingClientRect().top<pro?.getBoundingClientRect().top,
    proBeforeGraph:!!(pro.compareDocumentPosition(graph)&Node.DOCUMENT_POSITION_FOLLOWING),
    tabMode:document.body.classList.contains('cn-tabbed-ui'),
    tabDefault:!pro.hidden&&graph.hidden,
    tabs:nav?.querySelectorAll('[role="tab"]').length,
    historyLink:(()=>{const link=document.querySelector('#variant-panel #cn-graph-history-link');return !!link&&link.getAttribute('href')==='/Investering-Framework-Archive-v1/graph-history/'&&link.closest('#variant-panel')===graph})(),
    historyPreview:(()=>{
      const frame=document.querySelector('#variant-panel #cn-graph-history-preview');
      const entry=frame?.closest('.cn-graph-history-entry');
      return !!frame&&!!entry&&frame.getAttribute('src')==='/Investering-Framework-Archive-v1/graph-history/?embed=1'&&
        frame.getAttribute('loading')==='lazy'&&
        entry.contains(document.getElementById('cn-graph-history-link'))&&
        entry.parentElement===graph;
    })()
   };
  });
  assert.equal(measured.width,width,'UNIFIED_WRONG_VIEWPORT');
  assert.ok(measured.overflow<=2,'UNIFIED_OVERFLOW:'+JSON.stringify(measured));
  assert.ok(measured.uniqueIds&&measured.singleton&&measured.noLegacy,
    'UNIFIED_DUPLICATE_OR_MISSING_NODE:'+JSON.stringify(measured));
  assert.ok(!!measured.noindex===!rootMode&&measured.navBeforePro&&measured.proBeforeGraph&&
    measured.tabMode&&measured.tabDefault&&measured.tabs===4&&measured.historyLink&&measured.historyPreview,
    'UNIFIED_PREVIEW_OR_TABS_MISMATCH:'+JSON.stringify(measured));
  const switching=await evaluate(()=>{
    const click=k=>document.querySelector('[data-premium-nav="'+k+'"]')?.click();
    const comp=document.getElementById('compass-pro');
    const graph=document.getElementById('variant-panel');
    const path=document.getElementById('official-path-view');
    const proof=document.getElementById('proof-explorer');
    click('graph'); const graphVisible=!graph.hidden&&comp.hidden&&
      document.getElementById('chart').getBoundingClientRect().width>0;
    const preview=document.getElementById('cn-graph-history-preview');
    const historyVisible=!!preview&&
      preview.getBoundingClientRect().width>0&&
      preview.getBoundingClientRect().width<=graph.getBoundingClientRect().width+1;
    click('path'); const pathVisible=!path.hidden&&graph.hidden;
    click('proof'); const proofVisible=!proof.hidden&&path.hidden;
    click('compass'); const returned=!comp.hidden&&proof.hidden;
    return {graphVisible,historyVisible,pathVisible,proofVisible,returned,hash:location.hash};
  });
  assert.ok(switching.graphVisible&&switching.historyVisible&&switching.pathVisible&&switching.proofVisible&&
    switching.returned&&switching.hash==='#compass-pro',
    'UNIFIED_TAB_SWITCH_BROKEN:'+JSON.stringify(switching));
  assert.equal(measured.english,'Compass PRO','UNIFIED_EN_LABEL');
  assert.equal(measured.danish,'Kompas PRO','UNIFIED_DA_LABEL');
  assert.equal(measured.micro,'true','UNIFIED_MICRO_LENS_BROKEN');
  assert.ok(measured.source&&measured.source!=='—','UNIFIED_SOURCE_STATUS_MISSING');
  assert.deepEqual(errors,[],'UNIFIED_JS_EXCEPTIONS');
  assert.deepEqual(responses,[],'UNIFIED_HTTP_ASSET_FAILURES');
  unified.push({width,source_status:true,one_graph_one_pro:true,interactive:true});
 }

 // Source-honesty regression for the actual mobile tabbed UI and full CSS
 // cascade. The pre-fix rule clipped this note at widths below 760px even
 // while the ordinal headline remained readable. Do not accept a standalone
 // card screenshot that omits body.premium-next.cn-tabbed-ui.
 for(const width of [390,759,760]){
  await send('Emulation.setDeviceMetricsOverride',{
   width,height:844,deviceScaleFactor:1,mobile:width<760
  });
  await send('Page.navigate',{url:unifiedUrl});
  let ready=false;
  for(let attempt=0;attempt<100;attempt++){
   await delay(100);
   ready=await evaluate(()=>document.readyState==='complete'&&
    !!document.querySelector('#compass-pro .cn-risk-quick[data-evidence="research"] #cn-risk-quick-note')&&
    document.body.classList.contains('cn-tabbed-ui'));
   if(ready)break;
  }
  assert.ok(ready,'RESEARCH_WARNING_TABBED_UI_NOT_BOOTED:'+width);
  const evidence=await evaluate(()=>{
   const card=document.querySelector('#compass-pro .cn-risk-quick');
   const note=document.getElementById('cn-risk-quick-note');
   const snapshot=()=>{
    const style=getComputedStyle(note),r=note.getBoundingClientRect();
    return {text:note.textContent.trim(),width:r.width,height:r.height,
     clip:style.clip,clipPath:style.clipPath,position:style.position,
     overflow:style.overflow,hidden:note.hidden};
   };
   const actual=snapshot();
   const banner=document.getElementById('cn-risk-truth-banner');
   const bannerRect=banner?.getBoundingClientRect();
   const truth=banner?{width:bannerRect.width,height:bannerRect.height,
    clipPath:getComputedStyle(banner).clipPath,role:banner.getAttribute('role')}:null;
   // Negative control: restore the pre-fix behavior by removing the research
   // qualifier. Only the research card is allowed to override compact hiding.
   card.dataset.evidence='negative_control';
   const oldCascade=snapshot();
   card.dataset.evidence='research';
   return {viewport:innerWidth,tabbed:document.body.classList.contains('cn-tabbed-ui'),
    actual,oldCascade,restored:snapshot(),truth};
  });
  assert.equal(evidence.viewport,width,'RESEARCH_WARNING_VIEWPORT_MISMATCH');
  assert.ok(evidence.tabbed,'RESEARCH_WARNING_MOBILE_TABS_MISSING');
  assert.ok(evidence.truth?.width>20&&evidence.truth.height>8&&
   evidence.truth.clipPath==='none'&&evidence.truth.role==='status',
   'TRUTH_BANNER_NOT_VISIBLE:'+JSON.stringify(evidence.truth));
  assert.match(evidence.actual.text,/Forskning|Research/i,
   'RESEARCH_WARNING_QUALIFIER_CONTENT_MISSING:'+width);
  assert.ok(evidence.actual.width>20&&evidence.actual.height>8&&
   evidence.actual.clipPath==='none'&&!evidence.actual.hidden,
   'RESEARCH_WARNING_VISUALLY_CLIPPED:'+JSON.stringify(evidence));
  assert.ok(evidence.restored.width>20&&evidence.restored.clipPath==='none',
   'RESEARCH_WARNING_OVERRIDE_NOT_RESTORED:'+width);
  if(width<760){
   assert.ok(evidence.oldCascade.width<=2||
    evidence.oldCascade.clipPath.includes('inset(50%)'),
    'RESEARCH_WARNING_NEGATIVE_CONTROL_NOT_KILLED:'+JSON.stringify(evidence));
  }
 }
 console.log('RESEARCH_WARNING_REAL_MOBILE_CSS_CASCADE_390_759_760_PASS');


 if(rootMode){
  // Real 320 CSS-px Chrome layout proxy for the 200%-zoom reflow.
  // Unlike a CSS source-string assertion, this exercises rendered root
  // panels and tab-rail scroll. It is NOT Safari/VoiceOver certification.
  await send('Emulation.setDeviceMetricsOverride',{
   width:320,height:700,deviceScaleFactor:1,mobile:true});
  await send('Page.navigate',{url:origin});
  let narrowReady=false;
  for(let attempt=0;attempt<100;attempt++){
   await delay(100);
   narrowReady=await evaluate(()=>document.readyState==='complete'&&
    !!document.getElementById('compass-pro')&&
    (document.getElementById('pro-source-status')?.textContent||'')!==
     'Kontrollerer officiel kilde og gyldighed…');
   if(narrowReady)break;
  }
  assert.ok(narrowReady,'ROOT_320_SOURCE_NOT_READY');
  const narrow=await evaluate(()=>{
   const nav=document.querySelector('.premium-entry-navigation');
   const cards=document.querySelector('.cn-overview-cards');
   const description=document.querySelector('.cn-horizon-card p');
   const proof=document.querySelector('[data-premium-nav="proof"]');
   proof?.click();
   const rail=nav?.getBoundingClientRect(),item=proof?.getBoundingClientRect();
   return {
    width:innerWidth,
    overflow:document.documentElement.scrollWidth-document.documentElement.clientWidth,
    cardsColumns:cards?getComputedStyle(cards).gridTemplateColumns:null,
    sourceTextClamp:description?getComputedStyle(description).webkitLineClamp:null,
    selected:proof?.getAttribute('aria-selected'),
    proofVisible:!!(rail&&item&&item.left>=rail.left-2&&item.right<=rail.right+2),
    railScroll:nav?.scrollLeft??null,
    railScrollable:!!nav&&nav.scrollWidth>nav.clientWidth+1,
    sourceVisible:!!document.getElementById('pro-source-status')
   };
  });
  assert.ok(narrow.width===320&&narrow.overflow<=2&&
   /^(?:minmax\(0(?:px)?,\s*1fr\)|\d+(?:\.\d+)?px)$/.test(narrow.cardsColumns||'')&&
   narrow.sourceTextClamp==='none'&&
   narrow.selected==='true'&&narrow.proofVisible&&narrow.sourceVisible,
   'ROOT_320_REFLOW_OR_TAB_FAILURE:'+JSON.stringify(narrow));
  const narrowGraph=await evaluate(()=>{
   document.querySelector('[data-premium-nav="graph"]')?.click();
   const plot=document.querySelector('#variant-panel .plot-shell');
   const svg=document.querySelector('#variant-panel #chart');
   const axis=document.querySelector('#variant-panel .chart-price-axis');
   return {
    selected:document.querySelector('[data-premium-nav="graph"]')?.getAttribute('aria-selected'),
    plotWidth:plot?.getBoundingClientRect().width??0,
    chartWidth:svg?.getBoundingClientRect().width??0,
    axisWidth:axis?.getBoundingClientRect().width??0,
    overflow:document.documentElement.scrollWidth-document.documentElement.clientWidth
   };
  });
  assert.ok(narrowGraph.selected==='true'&&narrowGraph.plotWidth>=200&&
   narrowGraph.chartWidth>=150&&narrowGraph.axisWidth>0&&narrowGraph.overflow<=2,
   'ROOT_320_CHART_REFLOW_FAILURE:'+JSON.stringify(narrowGraph));
  console.log('ROOT_320_CHROME_ZOOM_PROXY_PASS '+JSON.stringify({narrow,narrowGraph}));

  const released=[];
  for(const width of [390,430]){
   await send('Emulation.setDeviceMetricsOverride',{width,height:width===390?844:932,
    deviceScaleFactor:1,mobile:true});
   await send('Page.navigate',{url:origin});
   let ready=false;
   for(let attempt=0;attempt<120;attempt++){
    await delay(100);
    ready=await evaluate(rootHydrationReady);
    if(ready)break;
   }
   const terminalSource=await evaluate(()=>document.getElementById('pro-source-status')?.textContent||'');
   const requiredFailures=responses.filter(x=>/\/data\/(?:latest|compass)\.json(?:$|\?)/.test(x.url));
   assert.ok(ready,'ROOT_UNIFIED_NOT_BOOTED:'+JSON.stringify({width,source:terminalSource,requiredFailures}));
   assert.ok(!/Indlæsning mislykkedes|Source fetch failed/.test(terminalSource)&&requiredFailures.length===0,
    'ROOT_UNIFIED_REQUIRED_SOURCE_FAILED:'+JSON.stringify({width,source:terminalSource,requiredFailures}));
   const report=await evaluate(()=>{
    const id=x=>document.querySelectorAll('[id="'+x+'"]').length;
    const ids=[...document.querySelectorAll('[id]')].map(x=>x.id);
    const graph=document.getElementById('variant-panel');
    const pro=document.getElementById('compass-pro');
    const source=document.getElementById('pro-source-status')?.textContent||'';
    document.querySelector('[data-lang="en"]')?.click();
    const en=document.getElementById('pro-heading')?.textContent;
    document.querySelector('[data-lang="da"]')?.click();
    const da=document.getElementById('pro-heading')?.textContent;
    document.querySelector('[data-investor-lens="micro"]')?.click();
    return {
     width:innerWidth,overflow:document.documentElement.scrollWidth-document.documentElement.clientWidth,
     source,en,da,micro:document.querySelector('[data-investor-lens="micro"]')?.getAttribute('aria-pressed'),
     quick13:document.getElementById('cn-horizon-13')?.textContent,
     horizonOverview:[...document.querySelectorAll('.cn-horizon-card')].map(el=>({
      valid:el.dataset.sourceCurrent,
      direction:el.querySelector('.cn-horizon-direction strong')?.textContent,
      arrow:el.querySelector('.cn-horizon-arrow')?.textContent,
      balance:el.querySelector('.cn-evidence small')?.textContent,
      summary:el.querySelector('p')?.textContent
     })),
     noDial:(()=>{
      const hero=document.querySelector('#compass-pro .product-decision>.product-cell');
      return {needle:document.querySelectorAll('.cn-needle,.cn-needle-svg,[class*="kompas-dial"]').length,
       heroSvg:hero?hero.querySelectorAll('svg').length:-1,
       heroLogo:hero?hero.querySelectorAll('img').length:-1};
     })(),
     swing:(()=>{
      const el=document.getElementById('swing-rotation-overview');
      return {
       exists:!!el,visible:!!el&&!el.hidden&&getComputedStyle(el).display!=='none',
       outsideDisclosure:!!el&&!el.closest('.cn-pro-more'),
       sourceState:el?.dataset.sourceState,
       groupRows:el?.querySelectorAll('.swing-grid-row').length||0,
       pendingCells:el?.querySelectorAll('.swing-unknown').length||0,
       notIssued:el?.querySelector('.swing-not-issued')?.textContent||'',
       contract:el?.dataset.contract
      };
     })(),
     riskCollapsed:!document.querySelector('.cn-risk-more')?.open,
     readerCollapsed:!document.querySelector('.cn-reader-expand')?.open,
     positionsCollapsed:!document.querySelector('.cn-position-guide')?.open,
     rotationRows:document.querySelectorAll('#cn-rotation-classes [role="listitem"]').length,
     rotationHasUnknownRaw:[...document.querySelectorAll('#cn-rotation-classes [role="listitem"]')].some(el=>
       /\b(?:HARD_WAIT|UNAVAILABLE|WAIT|HOLD)\b/.test(el.textContent)),
     nowcast:document.getElementById('premium-now-direction')?.textContent,
     nowCaption:document.getElementById('premium-now-direction')?.closest('.product-cell')?.querySelector('small')?.textContent,
     contrast:document.getElementById('cn-short-meaning')?.textContent,
     contrastState:document.getElementById('cn-short-meaning')?.dataset.contrastState,
     contrastSourceBound:document.getElementById('cn-short-meaning')?.dataset.sourceBound,
     actionCode:document.getElementById('premium-action-code')?.textContent,
     actionWhy:document.getElementById('premium-action-meaning')?.textContent||'',
     firstFold:{
      viewport:innerHeight,
      actionTop:Math.round(document.getElementById('premium-now-action')?.getBoundingClientRect().top??9999),
      // Owner-approved v2.4S (OWNER_DECISION_SITE_AND_SPLIT_v1, #173 6771519709): the duplicate "Nu" and
      // "1–3 dage" first-fold cards are removed; the same official facts are the main-horizon table rows.
      h12Bottom:Math.round(document.querySelector('[data-cn-overview-extra="h12"]')?.getBoundingClientRect().bottom||9999),
      h13Bottom:Math.round(document.querySelector('[data-cn-overview="d13"]')?.getBoundingClientRect().bottom||9999),
      sourceVisible:getComputedStyle(document.getElementById('pro-source-status')).display!=='none',
      navSingleRow:Math.round(document.querySelector('.premium-entry-navigation')?.getBoundingClientRect().height??9999)<=50,
      navFits:document.querySelector('.premium-entry-navigation').scrollWidth<=document.querySelector('.premium-entry-navigation').clientWidth+2,
      archiveAbsent:!document.querySelector('[data-premium-nav="official"],.premium-entry-canonical')
     },
     riskQuick:document.querySelectorAll('#cn-risk-quick-steps .risk-step').length,
     officialRisk:document.querySelectorAll('#premium-risk-steps .risk-step').length,
     futurePath:document.getElementById('cn-alt-milestone-eta')?.textContent,
     pathLadderState:document.querySelector('#official-path-view')?.dataset.cycleLadderState,
     emptyPath:document.querySelector('#premium-path-rail > .path-empty:only-child')?.textContent.trim(),
     pathSteps:document.querySelectorAll('#premium-path-rail .path-node').length,
     hiddenB:getComputedStyle(document.querySelector('#variant-panel .alt-token')).display==='none',
     cleanTitle:!document.title.includes('Graph B'),
     preview:!!document.querySelector('meta[name="robots"][content*="noindex"]'),
     unique:new Set(ids).size===ids.length,
     singleton:['chart','variant-panel','compass-pro','premium-now-action',
      'premium-risk-steps','premium-path-rail','official-path-view',
      'proof-explorer','pro-reentry-state','cn-forward-source-status'].every(x=>id(x)===1),
     old:!!document.getElementById('official-product-pilot'),
     homepage:document.body.classList.contains('premium-home'),
     order:!!(pro.compareDocumentPosition(graph)&Node.DOCUMENT_POSITION_FOLLOWING),
     priorVersionLink:document.querySelector('.premium-entry-canonical')?.getAttribute('href')??null,
     data:[...document.querySelectorAll('.premium-meta-links a')].map(x=>x.getAttribute('href'))
    };
   });
   assert.equal(report.width,width,'ROOT_UNIFIED_VIEWPORT_WRONG');
   assert.ok(report.overflow<=2,'ROOT_UNIFIED_OVERFLOW:'+JSON.stringify(report));
   assert.ok(report.homepage&&!report.preview&&!report.old,'ROOT_PROMOTED_LEGACY_OR_PREVIEW');
   assert.ok(report.unique&&report.singleton&&report.order,'ROOT_UNIFIED_COMPETING_SOURCE');
   assert.equal(report.priorVersionLink,null,'ROOT_LINKS_RETIRED_PRIOR_VERSION');
   assert.deepEqual(report.data,[
     'https://github.com/Donh91/Investering-Framework-Archive-v1/tree/main/05_CYCLE_NAVIGATOR',
     'https://github.com/Donh91/Investering-Framework-Archive-v1/tree/main/04_MARKET_LEARNING/handlekompas',
     'https://github.com/Donh91/CycleNavigator-scores'
   ],'ROOT_PUBLIC_SOURCE_DOCUMENTATION_LINKS');
   assert.equal(report.en,'Compass PRO','ROOT_PRO_EN');
   assert.equal(report.da,'Kompas PRO','ROOT_PRO_DA');
   assert.equal(report.micro,'true','ROOT_MICRO_LENS');
   // v2.6 r3: no needle, dial or logo mark anywhere in the Kompas hero (owner rule L20).
   assert.ok(report.noDial.needle===0&&report.noDial.heroSvg===0&&report.noDial.heroLogo===0,
     'ROOT_KOMPAS_DIAL_PRESENT:'+JSON.stringify(report.noDial));
   assert.ok(report.swing.exists&&report.swing.visible&&report.swing.outsideDisclosure&&
     report.swing.contract==='CN_SWING_ROTATION_READBACK_V1'&&
     report.swing.groupRows===4&&report.swing.pendingCells===0&&
     /Kompas PRO 2\.0 gruppesignaler er ikke udstedt endnu|Compass PRO 2\.0 group signals are not issued yet/.test(report.swing.notIssued)&&
     ['OFFICIAL_NOW_CONTEXT_ONLY','UNAVAILABLE'].includes(report.swing.sourceState),
     'ROOT_SWING_CANONICAL_NOT_RENDERED:'+JSON.stringify(report.swing));

   // Separate the genuine live-source positive path from the genuine
   // degraded-source negative path. NEVER mark an old/unqualified Official as
   // fresh just so the smoke test passes, and never delete the positive case.
   assert.ok(report.horizonOverview.length===3&&
     report.horizonOverview.every(x=>x.direction?.length>1&&x.arrow?.length>0&&x.balance?.length>4)&&
     report.riskCollapsed&&report.readerCollapsed&&report.positionsCollapsed&&
     !report.rotationHasUnknownRaw&&
     report.horizonOverview.every(x=>/Evidenspoint|Evidence points|Ingen verificeret evidensbalance|No verified evidence balance/.test(x.balance)),
     'ROOT_OVERVIEW_STRUCTURE_OR_RAW_STATE:'+JSON.stringify(report));
   const verifiedSource=sourceAt(new Date().toISOString());
   if(verifiedSource.permit_path_live_gates===true){
     // Source freshness of the Official 1–3d and CN 5–7d views does NOT
     // make a separate unissued 2–3w source valid. Positive source proof
     // and explicit horizon-specific unavailable proof must coexist.
     const [shortH,weeklyH,longH]=report.horizonOverview;
     const validH=x=>x?.valid==='true'&&
       !/Ingen aktuel vurdering|No current outlook/.test(x.direction)&&
       x.arrow&&x.arrow!=='?';
     // data-source-current is the underlying weekly source freshness flag,
     // not proof that the distinct 2–3w directional forecast was issued.
     // The visible question mark and zero evidence MUST remain truthful.
     const unavailableH=x=>['true','false'].includes(x?.valid)&&x.arrow==='?'&&
       /Ingen aktuel vurdering|No current outlook/.test(x.direction)&&
       /Ingen verificeret evidensbalance|No verified evidence balance/.test(x.balance);
     assert.ok(report.rotationRows>0&&validH(shortH)&&validH(weeklyH)&&
       (validH(longH)||unavailableH(longH)),
       'ROOT_VERIFIED_SOURCE_BOUND_OVERVIEW_NOT_VISIBLE:'+JSON.stringify(report));
   }else{
     assert.ok(builtOfficial?.contract==='PUBLIC_COMPASS_PROJECTION_v1'&&
       verifiedSource.permit_path_live_gates!==true&&
       report.horizonOverview.every(x=>x.valid==='false'&&
         /Ingen aktuel vurdering|No current outlook/.test(x.direction)&&
         x.arrow==='?'&&
         /Ingen verificeret evidensbalance|No verified evidence balance/.test(x.balance))&&
       /Ingen aktuel vurdering|No current outlook/.test(report.source),
       'ROOT_DEGRADED_SOURCE_WAS_PROMOTED_OR_HIDDEN:'+JSON.stringify({
         officialStatus:builtOfficial?.data_status,week:builtOfficial?.weekly_context?.status,
         source:report.source,cards:report.horizonOverview}));
   }
   assert.ok(report.actionWhy.length>22&&!report.actionWhy.includes('HOLD_WAIT'),
     'ROOT_VERDICT_NO_ADAPTIVE_PLAIN_LANGUAGE_EXPLANATION:'+JSON.stringify(report));
   assert.ok(report.nowCaption&&/Nu · seneste prisbevægelse|Now · latest observed price move/.test(report.nowCaption)&&
     report.contrast?.length>45&&report.contrastState&&
     ['true','false'].includes(report.contrastSourceBound)&&
     !/Seneste 12 timer · målt retning/.test(report.nowCaption),
     'ROOT_NOWCAST_AS_FORECAST_MISLABELED:'+JSON.stringify({label:report.nowCaption,contrast:report.contrast,state:report.contrastState}));
   assert.ok(report.nowcast&&!report.nowcast.includes('_')&&
     report.actionCode&&!report.actionCode.includes('HOLD_WAIT'),
     'ROOT_RAW_INTERNAL_STATE_IN_FIRST_FOLD:'+JSON.stringify({nowcast:report.nowcast,actionCode:report.actionCode}));
   assert.ok(report.firstFold.sourceVisible&&report.firstFold.navSingleRow&&report.firstFold.navFits&&report.firstFold.archiveAbsent&&
     report.firstFold.actionTop<report.firstFold.h12Bottom&&
     report.firstFold.h12Bottom<=report.firstFold.viewport-20&&
     report.firstFold.h13Bottom<=report.firstFold.viewport-20,
     'ROOT_FIRSTFOLD_OFFICIAL_ACTION_AND_BOTH_HORIZONS_NOT_VISIBLE:'+JSON.stringify(report.firstFold));
   assert.ok(report.quick13&&report.riskQuick===5&&report.officialRisk===5,
     'ROOT_SOURCE_BOUND_12H_1_3D_AND_FIVE_RISK_STAGES:'+JSON.stringify(report));
   if(report.pathLadderState==='UNAVAILABLE'){
    assert.equal(report.pathSteps,0,'ROOT_UNVERIFIED_STAGES_HIDDEN');
    assert.ok(report.emptyPath,'ROOT_SINGLE_UNAVAILABLE_EXPLANATION');
   }else{
    assert.equal(report.pathLadderState,'REFERENCE');
    assert.equal(report.pathSteps,10,'ROOT_TEN_CYCLE_STAGES');
   }
   assert.ok(report.futurePath==='Ingen verificeret ETA'||report.futurePath==='No verified ETA',
     'ROOT_INVENTED_ALTSEASON_COUNTDOWN:'+JSON.stringify(report));
   assert.ok(report.hiddenB&&report.cleanTitle,'ROOT_INTERNAL_VARIANT_B_STILL_VISIBLE');
   assert.ok(report.source&&report.source!=='—','ROOT_NO_SOURCE_STATUS');
   assert.deepEqual(errors,[],'ROOT_BROKEN_JS');
   assert.deepEqual(responses,[],'ROOT_BROKEN_ASSET');
   // Observe actual published OHLC, not a synthetic forecast fixture.
   // The public feed may legitimately have no covered day; in that case
   // no whisker is required and NONE must be invented.
   const originalDaily=builtLatest?.public_live_precision?.daily_observations;
   const actualQuote=builtLatest?.public_live_precision?.price_quote_labels?.actual_native_spot?.BTC;
   const originalCovered=actualQuote==='USDT'&&originalDaily?.timezone==='UTC'?
     (originalDaily.BTC||[]).filter(row=>row.coverage_complete_to_date===true&&
       ['COMPLETE','LIVE'].includes(row.status)&&row.expected_hours>0).length:0;
   if(originalCovered>0){
    let actualMarks=[];
    for(let attempt=0;attempt<40;attempt++){
     actualMarks=await evaluate(()=>[...document.querySelectorAll(
      '#chart [data-actual-daily-ranges] [data-actual-day]')].map(node=>({
       state:node.getAttribute('data-observation-state'),
       lines:node.querySelectorAll('line').length,
       title:node.querySelector('title')?.textContent||''
      })));
     if(actualMarks.length>=originalCovered)break;
     await delay(100);
    }
    assert.equal(actualMarks.length,originalCovered,
     'ROOT_SOURCE_DAILY_HIGH_LOW_NOT_RENDERED:'+width+':'+JSON.stringify(actualMarks));
    assert.ok(actualMarks.every(day=>
      ['COMPLETE','LIVE'].includes(day.state)&&day.lines===3&&
      /low |high |close |as of /.test(day.title)),
     'ROOT_DAILY_HIGH_LOW_WRONG_GEOMETRY_OR_PROVENANCE:'+width+':'+JSON.stringify(actualMarks));
   }
   // Source-reader user journey: real DOM interaction at each mobile width.
   // This does not change or mutate the original Official Compass decision.
   const reader=await evaluate(()=>{
    document.querySelector('.cn-reader-expand').open=true;
    const $=id=>document.getElementById(id);
    const select=id=>document.querySelector('[data-cn-reader-horizon="'+id+'"]');
    const periods=[...document.querySelectorAll('[data-cn-reader-horizon]')];
    const actionBefore=$('premium-now-action')?.textContent;
    const tabsBefore=document.querySelectorAll('.premium-entry-navigation [role="tab"]').length;
    const first=select('NEXT_1_3D')?.getAttribute('aria-pressed')==='true';
    select('NEXT_5_7D')?.click();
    const week=select('NEXT_5_7D')?.getAttribute('aria-pressed')==='true';
    select('NEXT_2_3W')?.click();
    const mid=select('NEXT_2_3W')?.getAttribute('aria-pressed')==='true';
    select('CYCLE_ALTCOINS_3_8W')?.click();
    const long=select('CYCLE_ALTCOINS_3_8W')?.getAttribute('aria-pressed')==='true';
    document.querySelector('[data-cn-reader-lens="hodl"]')?.click();
    const hodl=document.querySelector('[data-cn-reader-lens="hodl"]')?.getAttribute('aria-pressed')==='true';
    const guide=$('cn-reader-lens-note')?.textContent||'';
    const glossary=document.querySelector('.cn-reader-glossary');
    glossary.open=true;
    const count=glossary.querySelectorAll('tbody tr').length;
    document.querySelector('[data-lang="en"]')?.click();
    const enTitle=$('cn-reader-title')?.textContent;
    document.querySelector('[data-lang="da"]')?.click();
    const daTitle=$('cn-reader-title')?.textContent;
    select('NEXT_1_3D')?.click();
    return {
      periods:periods.length,first,week,mid,long,hodl,guide,
      count,glossaryOpen:glossary.open,enTitle,daTitle,
      source:$('cn-reader-source')?.textContent||'',
      direction:$('cn-reader-direction')?.textContent||'',
      why:$('cn-reader-why')?.textContent||'',
      watch:$('cn-reader-watch')?.textContent||'',
      originalActionPreserved:actionBefore===$('premium-now-action')?.textContent,
      tabsPreserved:tabsBefore===4&&document.querySelectorAll('.premium-entry-navigation [role="tab"]').length===4,
      overflow:document.documentElement.scrollWidth-document.documentElement.clientWidth
    };
   });
   assert.ok(reader.periods===4&&reader.first&&reader.week&&reader.mid&&reader.long&&
     reader.hodl&&reader.count===5&&reader.glossaryOpen&&
     reader.enTitle==='What is Compass seeing ahead?'&&
     reader.daTitle==='Hvad viser Kompas fremad?'&&
     reader.guide.length>20&&reader.source.length>15&&reader.direction.length>2&&
     reader.why.length>20&&!reader.watch.includes('Hold øje med: Hold øje med')&&
     !reader.watch.includes('Watch for: Watch')&&
     reader.originalActionPreserved&&reader.tabsPreserved&&reader.overflow<=2,
     'ROOT_COMPASS_READER_UX_FAIL:'+JSON.stringify(reader));
   // Visual acceptance of the actual new, active source-reader (not only DOM).
   if(process.env.GITHUB_EVENT_NAME==='pull_request'){
    const locationReady=await evaluate(()=>{
      const panel=document.querySelector('.cn-reader');
      if(!panel)return false;
      document.querySelector('.cn-reader-expand').open=true;
      panel.scrollIntoView({block:'start',behavior:'instant'});
      return getComputedStyle(panel).display!=='none'&&panel.getBoundingClientRect().width>250;
    });
    assert.equal(locationReady,true,'ROOT_COMPASS_READER_VISUAL_NOT_AVAILABLE');
    await delay(120);
    const shot=await send('Page.captureScreenshot',{format:'png',captureBeyondViewport:false});
    assert.ok(shot.data?.length>1000,'ROOT_COMPASS_READER_SCREENSHOT_MISSING');
    console.log('CN_READER_SCREENSHOT_'+width+'_BEGIN');
    for(const chunk of shot.data.match(/.{1,8000}/g))
      console.log('CN_READER_SCREENSHOT_'+width+'_PART '+chunk);
    console.log('CN_READER_SCREENSHOT_'+width+'_END');
    await evaluate(()=>{
     document.querySelector('.cn-reader-expand').open=false;
     document.querySelector('.cn-risk-more').open=false;
     window.scrollTo({top:0,behavior:'instant'});
    });
   }
   // Independent first-screen QA: capture BEFORE scrolling to the chart.
   // This specifically guards the owner's request for both short horizons
   // visible next to the live action on a normal 390/430 iPhone viewport.
   if(process.env.GITHUB_EVENT_NAME==='pull_request'){
    const firstFoldShot=await send('Page.captureScreenshot',{format:'png',captureBeyondViewport:false});
    assert.ok(firstFoldShot.data?.length>1000,'FIRSTFOLD_SCREENSHOT_MISSING');
    console.log('CN_FIRSTFOLD_SCREENSHOT_'+width+'_BEGIN');
    for(const chunk of firstFoldShot.data.match(/.{1,8000}/g))
     console.log('CN_FIRSTFOLD_SCREENSHOT_'+width+'_PART '+chunk);
    console.log('CN_FIRSTFOLD_SCREENSHOT_'+width+'_END');
   }
   // PR screenshot capture already closes this drawer. The Pages PUSH gate
   // skips screenshots, so close it explicitly in BOTH modes before checking
   // the compact default. This is test harness state, not a product issue.
   await evaluate(()=>{document.querySelector('.cn-reader-expand').open=false});
   // Disclosures remain optional while the real five-class rail stays visible.
   const disclosure=await evaluate(()=>{
    const risk=document.querySelector('.cn-risk-more');
    const legend=document.querySelector('.cn-position-guide');
    const proof=document.querySelector('.cn-reader-expand');
    risk.open=true;legend.open=true;
    const state={
     riskOpen:risk.open,
     legendOpen:legend.open,
     glossaryTerms:legend.querySelectorAll('#cn-position-terms dt').length,
     riskStages:document.querySelectorAll('#cn-risk-quick-steps .risk-step').length,
     rotationRows:document.querySelectorAll('#cn-rotation-classes [role="listitem"]').length,
     sourceCurrent:document.querySelector('[data-cn-overview="d13"]')?.dataset.sourceCurrent,
     rotationSummary:document.getElementById('cn-rotation-summary')?.textContent||'',
     action:document.getElementById('premium-now-action')?.textContent,
     legendExplainsNoMandatorySequence:
      /ikke aktive signaler|not an active|mandatory/.test(
       document.getElementById('cn-positions-disclaimer')?.textContent?.toLowerCase()||''),
     readerClosed:!proof.open
    };
    risk.open=false;legend.open=false;
    return state;
   });
   // The live Official feed may expire between two real-browser PR runs.
   // When stale, NO actionable class rows may be shown; when current,
   // the rail must still contain source-authorized position guidance.
   const rotationGate=disclosure.sourceCurrent==='true'
     ? disclosure.rotationRows>0
     : disclosure.sourceCurrent==='false'&&disclosure.rotationRows===0&&
       /afventer|unavailable|awaiting/.test(disclosure.rotationSummary.toLowerCase());
   assert.ok(disclosure.riskOpen&&disclosure.legendOpen&&
     disclosure.glossaryTerms===8&&disclosure.riskStages===5&&
     rotationGate&&disclosure.readerClosed&&
     disclosure.legendExplainsNoMandatorySequence,
     'ROOT_DISCREET_DISCLOSURE_FAILED:'+JSON.stringify(disclosure));
   if(process.env.GITHUB_EVENT_NAME==='pull_request'){
    const visible=await evaluate(()=>{
     const panel=document.querySelector('.cn-risk-quick');
     if(!panel||panel.hidden)return false;
     panel.scrollIntoView({block:'start',behavior:'instant'});
     return panel.getBoundingClientRect().width>280;
    });
    assert.equal(visible,true,'ROOT_PULLBACK_RAIL_VISUAL_MISSING');
    await delay(120);
    const shot=await send('Page.captureScreenshot',{format:'png',captureBeyondViewport:false});
    assert.ok(shot.data?.length>1000,'ROOT_PULLBACK_SCREENSHOT_MISSING');
    console.log('CN_OVERVIEW_RISK_SCREENSHOT_'+width+'_BEGIN');
    for(const chunk of shot.data.match(/.{1,8000}/g))
     console.log('CN_OVERVIEW_RISK_SCREENSHOT_'+width+'_PART '+chunk);
    console.log('CN_OVERVIEW_RISK_SCREENSHOT_'+width+'_END');
   }
   // DESIGN GATE: real rendered Chrome pixels of the EXACT staged root.
   // Read via GitHub CI logs before merge; no invented visual QA receipt.
   if(process.env.GITHUB_EVENT_NAME==='pull_request'){
    const position=await evaluate(()=>{
     const box=document.querySelector('#variant-panel');
     if(!box)return false;
     document.querySelector('[data-premium-nav="graph"]')?.click();
     if(box.hidden)return false;
     box.scrollIntoView({block:'start',behavior:'instant'});
     return true;
    });
    assert.equal(position,true,'VISUAL_QA_CHART_NOT_FOUND');
    await delay(150);
    const shot=await send('Page.captureScreenshot',{format:'png',captureBeyondViewport:false});
    assert.ok(shot.data?.length>1000,'VISUAL_QA_SCREENSHOT_MISSING');
    console.log('CN_DESIGN_SCREENSHOT_'+width+'_BEGIN');
    for(const chunk of shot.data.match(/.{1,8000}/g))console.log('CN_DESIGN_SCREENSHOT_'+width+'_PART '+chunk);
    console.log('CN_DESIGN_SCREENSHOT_'+width+'_END');
    // Verify the owner-approved history preview visually, not the old link-only
    // stub. The actual source renderer remains hosted in /graph-history/.
    const historyFrame=await evaluate(()=>{
     const frame=document.getElementById('cn-graph-history-preview');
     if(!frame||frame.closest('#variant-panel')===null)return false;
     frame.scrollIntoView({block:'center',behavior:'instant'});
     return frame.getBoundingClientRect().width>200;
    });
    assert.equal(historyFrame,true,'VISUAL_HISTORY_PREVIEW_NOT_VISIBLE');
    await delay(350);
    const historyShot=await send('Page.captureScreenshot',{format:'png',captureBeyondViewport:false});
    assert.ok(historyShot.data?.length>1000,'VISUAL_HISTORY_SCREENSHOT_MISSING');
    console.log('CN_HISTORY_SCREENSHOT_'+width+'_BEGIN');
    for(const chunk of historyShot.data.match(/.{1,8000}/g))
     console.log('CN_HISTORY_SCREENSHOT_'+width+'_PART '+chunk);
    console.log('CN_HISTORY_SCREENSHOT_'+width+'_END');
   }
   // Live negative control on the RELEASED root, not only the /next pilot.
   // Deliberately break BOTH public feed requests after initial boot. A stale
   // cached BUY/SELL or next-gate must never survive a failed refresh.
   if(width===430){
    await evaluate(()=>{
     window.fetch=async()=>{throw Error('UNIFIED_ROOT_INTENTIONAL_OFFLINE_TEST')};
     Object.defineProperty(document,'hidden',{configurable:true,get:()=>false});
     document.dispatchEvent(new Event('visibilitychange'));
     return true;
    });
    await delay(500);
    const offline=await evaluate(()=>({
     source:document.getElementById('pro-source-status')?.textContent||'',
     current:document.getElementById('compass-pro')?.dataset.sourceCurrent,
     gate:document.getElementById('pro-next-gate')?.textContent||'',
     reentry:document.getElementById('pro-reentry-state')?.textContent||'',
     action:document.getElementById('premium-now-action')?.textContent||'',
     firstfoldRisk:document.getElementById('cn-risk-quick-state')?.textContent||'',
     firstfoldHorizon:document.getElementById('cn-horizon-13')?.textContent||'',
     cards:[...document.querySelectorAll('.cn-horizon-card')].map(x=>({
      valid:x.dataset.sourceCurrent,bar:x.querySelector('.cn-evidence-rail span')?.style.width,
      balance:x.querySelector('.cn-evidence small')?.textContent
     })),
     rotation:document.querySelectorAll('#cn-rotation-classes [role="listitem"]').length
    }));
    assert.match(offline.source,/Indlæsning mislykkedes|Source fetch failed/,
      'ROOT_FAILED_REFRESH_KEPT_PREVIOUS_SOURCE:'+JSON.stringify(offline));
    assert.equal(offline.current,'false','ROOT_OFFLINE_STILL_CURRENT');
    assert.equal(offline.reentry,'UNAVAILABLE','ROOT_OFFLINE_REENTRY_LEAK');
    // AFVENTER contains the substring "ENTER"; do not mistake the
    // exact fail-closed source-wait state for an ENTER trading instruction.
    assert.equal(offline.action,'AFVENTER KILDE',
      'ROOT_OFFLINE_DID_NOT_FAIL_CLOSED_TO_SOURCE_WAIT:'+JSON.stringify(offline));
    assert.match(offline.firstfoldRisk,/afventer nye data|awaiting fresh data/i,
      'ROOT_OFFLINE_RISK_ORDINAL_WAS_NOT_CLEARED:'+JSON.stringify(offline));
    assert.equal(offline.rotation,0,'ROOT_OFFLINE_ROTATION_STALE_SOURCE');
   assert.ok(offline.cards.length===3&&offline.cards.every(x=>x.valid==='false'&&
     (x.bar==='0%'||!x.bar)&&!x.balance.includes('Bull 5')),
     'ROOT_OFFLINE_HORIZON_EVIDENCE_NOT_CLEARED:'+JSON.stringify(offline.cards));
   assert.match(offline.firstfoldHorizon,/Afventer nye data|Awaiting updated data/,
      'ROOT_OFFLINE_FUTURE_HORIZON_WAS_NOT_CLEARED:'+JSON.stringify(offline));
    assert.match(offline.gate,/Afventer|Awaiting/,'ROOT_OFFLINE_GATE_LEAK');
   }
   released.push({width,oneB:true,onePRO:true,source:true});
  }
  // Deterministic REAL ROOT BROWSER paths. A degraded real public feed cannot
  // stand in for a positive test; fixtures are HTTP-only and never published.
  // The positive case is mutation-sensitive: an always-UNAVAILABLE renderer
  // must fail the same live-card assertions, not silently count as a PASS.
  const requireEligible=snapshot=>{
   assert.equal(snapshot.current,'true','ROOT_FIXTURE_ALWAYS_UNAVAILABLE_CURRENT');
   assert.ok(snapshot.cards.length===3&&snapshot.cards.every(x=>
     x.valid==='true'&&x.arrow!=='?'&&
     !/Ingen aktuel vurdering|No current outlook/.test(x.direction)&&
     /Bull 5/.test(x.balance))&&snapshot.rotation>0,
     'ROOT_FIXTURE_ELIGIBLE_CARDS_NOT_RENDERED:'+JSON.stringify(snapshot));
  };
  assert.throws(()=>requireEligible({current:'false',cards:[],rotation:0}),
    /ROOT_FIXTURE_ALWAYS_UNAVAILABLE_CURRENT/,
    'ROOT_FIXTURE_ALWAYS_UNAVAILABLE_MUTANT_ESCAPED');
  // First paint: the source is valid, but its two answers are held. The page may only say that it is
  // checking the source; a verdict here is what a visitor on a slow network reads, and what the three
  // waits above took for the answer (native run 51256296691).
  browserFixture=makeRootFixture('eligible');fixtureRequests={};heldAnswers=[];
  try{
   await send('Emulation.setDeviceMetricsOverride',{
    width:390,height:844,deviceScaleFactor:1,mobile:true});
   await send('Page.navigate',{url:origin+'?source_fixture=held'});
   let first=null;
   for(let attempt=0;attempt<80;attempt++){
    await delay(100);
    first=await evaluate(()=>({
     source:document.getElementById('pro-source-status')?.textContent.trim()??null,
     hydrated:document.getElementById('compass-pro')?.dataset.publicFeedHydrated??null,
     current:document.getElementById('compass-pro')?.dataset.sourceCurrent??null,
     rotation:document.querySelectorAll('#cn-rotation-classes [role="listitem"]').length}));
    if(heldAnswers.length>=2&&first.hydrated!==null)break;
   }
   assert.ok(heldAnswers.length>=2,'ROOT_HELD_REQUIRED_REQUESTS_NOT_OBSERVED:'+heldAnswers.length);
   assert.deepEqual(first,{source:'Kontrollerer officiel kilde og gyldighed…',hydrated:'false',current:'false',rotation:0},
    'ROOT_VERDICT_BEFORE_THE_SOURCE_WAS_READ:'+JSON.stringify({first,held:heldAnswers.length}));
   assert.equal(await evaluate(rootHydrationReady),false,'ROOT_HELD_REQUIRED_FALSE_READY_DA');
   await evaluate(()=>document.querySelector('[data-lang="en"]')?.click());
   assert.equal(await evaluate(()=>document.getElementById('pro-source-status')?.textContent.trim()),
    'Checking the official source and its validity…','ROOT_HELD_REQUIRED_EN_PENDING');
   assert.equal(await evaluate(rootHydrationReady),false,'ROOT_HELD_REQUIRED_FALSE_READY_EN');
   await evaluate(()=>document.querySelector('[data-lang="da"]')?.click());
  }finally{const answers=heldAnswers;heldAnswers=null;for(const answer of answers)answer()}
  let releasedReady=false;
  for(let attempt=0;attempt<100;attempt++){
   await delay(100);releasedReady=await evaluate(rootHydrationReady);if(releasedReady)break;
  }
  assert.ok(releasedReady,'ROOT_HELD_REQUIRED_NOT_READY_AFTER_RELEASE');
  // Actual HTTP 503: terminal failure is not readiness, and cannot expose current cards.
  assert.deepEqual(responses,[],'ROOT_PRE_503_ASSET_ERRORS');
  browserFixture=makeRootFixture('eligible');fixtureRequests={};failedRequiredFixture=true;
  try{
   await send('Page.navigate',{url:origin+'?source_fixture=required503'});
   let failed=null;
   for(let attempt=0;attempt<120;attempt++){
    await delay(100);
    failed=await evaluate(()=>({source:document.getElementById('pro-source-status')?.textContent||'',
     hydrated:document.getElementById('compass-pro')?.dataset.publicFeedHydrated,
     current:document.getElementById('compass-pro')?.dataset.sourceCurrent,
     rotation:document.querySelectorAll('#cn-rotation-classes [role="listitem"]').length,
     cards:[...document.querySelectorAll('.cn-horizon-card')].map(el=>el.dataset.sourceCurrent)}));
    if(/Indlæsning mislykkedes|Source fetch failed/.test(failed.source)&&responses.length>0)break;
   }
   assert.ok(fixtureRequests['data/compass.json']>0&&responses.length>0&&responses.every(x=>x.status===503&&
    /\/data\/compass\.json(?:$|\?)/.test(x.url)),'ROOT_REQUIRED_503_NOT_PROVEN:'+JSON.stringify(responses));
   assert.match(failed.source,/Indlæsning mislykkedes|Source fetch failed/,'ROOT_REQUIRED_503_NOT_EXPLICIT');
   assert.ok(failed.hydrated==='false'&&failed.current==='false'&&failed.rotation===0&&
    failed.cards.length===3&&failed.cards.every(x=>x==='false'),'ROOT_REQUIRED_503_PROMOTED:'+JSON.stringify(failed));
   assert.equal(await evaluate(rootHydrationReady),false,'ROOT_REQUIRED_503_FALSE_READY');
   assert.deepEqual(errors,[],'ROOT_REQUIRED_503_JS_ERRORS');
   responses.splice(0,responses.length); // Only exact expected 503s asserted above.
  }finally{failedRequiredFixture=false}
  for(const kind of ['eligible','degraded','expired']){
   browserFixture=makeRootFixture(kind);
   fixtureRequests={};
   await send('Emulation.setDeviceMetricsOverride',{
    width:390,height:844,deviceScaleFactor:1,mobile:true});
   await send('Page.navigate',{url:origin+'?source_fixture='+kind});
   let ready=false;
   for(let attempt=0;attempt<100;attempt++){
    await delay(100);
    ready=await evaluate(()=>document.readyState==='complete'&&
     document.getElementById('compass-pro')?.dataset.publicFeedHydrated==='true'&&
     (document.getElementById('pro-source-status')?.textContent||'')!==
      'Kontrollerer officiel kilde og gyldighed…');
    if(ready&&fixtureRequests['data/latest.json']&&fixtureRequests['data/compass.json'])break;
   }
   assert.ok(ready&&fixtureRequests['data/latest.json']>0&&
     fixtureRequests['data/compass.json']>0,
     'ROOT_FIXTURE_NOT_LOADED_FROM_HTTP:'+kind+':'+JSON.stringify(fixtureRequests));
   await evaluate(()=>document.querySelector('[data-premium-nav="path"]')?.click());
   const snapshot=await evaluate(()=>({
    hydrated:document.getElementById('compass-pro')?.dataset.publicFeedHydrated,
    current:document.getElementById('compass-pro')?.dataset.sourceCurrent,
    expiryState:document.getElementById('compass-pro')?.dataset.sourceState,
    source:document.getElementById('pro-source-status')?.textContent||'',
    cycleMapCount:document.querySelectorAll('#cn-cycle-map').length,
    cycleMapRotationHidden:document.getElementById('cn-map-rotation-dot')?.hasAttribute('hidden'),
    cycleMapPhaseHidden:document.getElementById('cn-map-phase-dot')?.hasAttribute('hidden'),
    cycleMapWidth:document.getElementById('cn-cycle-map')?.getBoundingClientRect().width||0,
    cycleState:document.getElementById('official-path-view')?.dataset.cycleSourceState||'',
    cycleKind:document.getElementById('official-path-view')?.dataset.referenceKind||'',
    cycleMeaning:document.getElementById('cn-cycle-meaning')?.textContent||'',
    cycleWeek:document.getElementById('cn-cycle-health')?.textContent||'',
    cycleTierStates:[...document.querySelectorAll('#premium-rotation .cn-cycle-tier')].map(x=>({key:x.querySelector('b')?.textContent||'',stance:x.dataset.stance||''})),
    rotation:document.querySelectorAll('#cn-rotation-classes [role="listitem"]').length,
    cards:[...document.querySelectorAll('.cn-horizon-card')].map(el=>({
     valid:el.dataset.sourceCurrent,
     direction:el.querySelector('.cn-horizon-direction strong')?.textContent||'',
     arrow:el.querySelector('.cn-horizon-arrow')?.textContent||'',
     balance:el.querySelector('.cn-evidence small')?.textContent||''
    }))
   }));
   assert.equal(snapshot.cycleMapCount,1,'CYCLE_MAP_MISSING_OR_DUPLICATE');
   assert.equal(snapshot.cycleMapRotationHidden,true,'CYCLE_MAP_INFERRED_ROTATION');
   assert.equal(snapshot.cycleMapPhaseHidden,true,'CYCLE_MAP_INFERRED_PHASE');
   assert.ok(snapshot.cycleMapWidth>0&&snapshot.cycleMapWidth<=390,'CYCLE_MAP_MOBILE_OVERFLOW');
   assert.equal(snapshot.hydrated,'true',
     'ROOT_FIXTURE_UNHYDRATED_SOURCE_WAS_CLASSIFIED:'+kind);
   // Real 390px canonical-root browser checks, using HTTP-served synthetic
   // original public feeds (never published). Important: the source model is
   // not allowed to claim a current market phase from a valid HOLD allocation.
   if(kind==='eligible'){
    requireEligible(snapshot);
    assert.equal(snapshot.cycleState,'SOURCE_ALIGNED','CYCLE_SOURCE_JOIN_NOT_READY:'+JSON.stringify(snapshot));
    assert.equal(snapshot.cycleKind,'NO_VERIFIED_PHASE','CYCLE_INFERRED_LIVE_PHASE_FROM_HOLD:'+JSON.stringify(snapshot));
    assert.match(snapshot.cycleMeaning,/Ingen aktiv markedsfase er bekræftet|No current market phase is confirmed/,
      'CYCLE_NOT_EXPLICIT_ABOUT_UNCONFIRMED_PHASE:'+JSON.stringify(snapshot));
    assert.equal(snapshot.cycleTierStates.length,7,'CYCLE_NOT_ALL_SEVEN_SOURCE_TIERS:'+JSON.stringify(snapshot));
    assert.ok(snapshot.cycleTierStates.every(x=>x.stance==='wait'),
      'CYCLE_SOURCE_TIER_PROXY_OR_ACTION_UPGRADE:'+JSON.stringify(snapshot.cycleTierStates));
    assert.match(snapshot.cycleWeek,/CN #.*W[0-9]{2}/,'CYCLE_MISSING_ORIGINAL_WEEK_ISSUE:'+JSON.stringify(snapshot));

    assert.equal(snapshot.expiryState,'FRESH','ROOT_ELIGIBLE_EXPIRED_FALSELY');
   }else{
    assert.equal(snapshot.expiryState,kind==='expired'?'EXPIRED':'UNAVAILABLE',
      'ROOT_EXPIRY_CLASSIFICATION_WRONG:'+kind+':'+JSON.stringify(snapshot));
    if(kind==='expired')assert.match(snapshot.source,/Ingen aktuel vurdering: Seneste Kompas-vurdering udløb.*dansk tid/,
      'ROOT_EXPIRED_SOURCE_NOT_EXPLAINED_IN_COPENHAGEN_TIME');
    if(kind==='degraded')assert.doesNotMatch(snapshot.source,/udløb|expired/i,
      'ROOT_UNAVAILABLE_WAS_MISLABELED_AS_EXPIRED');
   }
   if(kind!=='eligible'){
    assert.equal(snapshot.cycleState,'UNAVAILABLE',
      'CYCLE_EXPIRED_OR_DEGRADED_WAS_PROMOTED:'+kind+':'+JSON.stringify(snapshot));
    assert.equal(snapshot.cycleTierStates.length,0,
      'CYCLE_ACTION_TIERS_LEAKED_AFTER_INVALID_SOURCE:'+kind+':'+JSON.stringify(snapshot));
   }
   if(kind!=='eligible')assert.ok(snapshot.current==='false'&&snapshot.rotation===0&&
    snapshot.cards.length===3&&snapshot.cards.every(x=>x.valid==='false'&&
     x.arrow==='?'&&/Ingen aktuel vurdering|No current outlook/.test(x.direction)&&
     /Ingen verificeret evidensbalance|No verified evidence balance/.test(x.balance)),
    'ROOT_FIXTURE_INVALID_SOURCE_PROMOTED:'+kind+':'+JSON.stringify(snapshot));
   assert.deepEqual(errors,[],'ROOT_FIXTURE_JS_ERRORS:'+kind);
   assert.deepEqual(responses,[],'ROOT_FIXTURE_ASSET_ERRORS:'+kind);
  }
  browserFixture=null;
  console.log('ROOT_SOURCE_FIXTURE_ELIGIBLE_DEGRADED_EXPIRED_BROWSER_PASS');
  // Desktop pixels complete the same two-gate visual inspection.
  if(process.env.GITHUB_EVENT_NAME==='pull_request'){
   await send('Emulation.setDeviceMetricsOverride',{width:1440,height:960,deviceScaleFactor:1,mobile:false});
   await send('Page.navigate',{url:origin});
   let desktopReady=false;
   for(let attempt=0;attempt<80;attempt++){
    await delay(100);
    desktopReady=await evaluate(()=>document.readyState==='complete'&&
      !!document.querySelector('#variant-panel #chart')&&
      document.getElementById('observed-value')?.textContent!=='—');
    if(desktopReady)break;
   }
   assert.ok(desktopReady,'DESKTOP_VISUAL_SOURCE_NOT_READY');
   const desktopLayout=await evaluate(()=>{
    const tab=document.querySelector('[data-premium-nav="graph"]');
    const panel=document.querySelector('#variant-panel');
    tab?.click();
    if(!panel||panel.hidden)return {error:'GRAPH_TAB_NOT_VISIBLE'};
    panel.scrollIntoView({block:'start',behavior:'instant'});
    return {width:innerWidth,overflow:document.documentElement.scrollWidth-document.documentElement.clientWidth,
     graphVisible:panel.getBoundingClientRect().width>0,
     graphSelected:tab?.getAttribute('aria-selected')==='true',
     svgVisible:document.getElementById('chart')?.getBoundingClientRect().width>0};
   });
   assert.ok(desktopLayout.width===1440&&desktopLayout.overflow<=2&&
     desktopLayout.graphVisible&&desktopLayout.graphSelected&&desktopLayout.svgVisible,
     'DESKTOP_VISUAL_GRAPH_TAB_NOT_RENDERED:'+JSON.stringify(desktopLayout));
   await delay(150);
   const shot=await send('Page.captureScreenshot',{format:'png',captureBeyondViewport:false});
   assert.ok(shot.data?.length>1000,'DESKTOP_SCREENSHOT_MISSING');
   console.log('CN_DESIGN_SCREENSHOT_1440_BEGIN');
   for(const chunk of shot.data.match(/.{1,8000}/g))console.log('CN_DESIGN_SCREENSHOT_1440_PART '+chunk);
   console.log('CN_DESIGN_SCREENSHOT_1440_END');
  }
  // ---- One canonical site: the root is the only version; old URLs redirect ----
  await send('Emulation.setDeviceMetricsOverride',{width:390,height:844,deviceScaleFactor:1,mobile:true});
  const bootedRoot=async label=>{
   let state=null;
   for(let attempt=0;attempt<100;attempt++){
    await delay(100);
    // A client redirect destroys the execution context once; keep polling.
    try{state=await evaluate(()=>({path:location.pathname,ready:document.readyState==='complete'&&
      !!document.getElementById('compass-pro')&&document.body.classList.contains('cn-tabbed-ui'),
      home:document.body.classList.contains('premium-home')}))}catch{state=null}
    if(state?.ready&&state.path===base)break;
   }
   assert.ok(state?.ready&&state.home&&state.path===base,'RETIRED_URL_DID_NOT_REACH_OFFICIAL_ROOT:'+label+':'+JSON.stringify(state));
  };
  await send('Page.navigate',{url:origin});
  await bootedRoot('root');
  const single=await evaluate(()=>{
   const retired=/(?:^|\/)(?:vnext|legacy|kompas-pro-test)(?:\/|$)|(?:^|\/)next\/(?!assets\/)|(?:^|\/)next$/;
   const refs=()=>[...document.querySelectorAll('[href],[src],[action]')].map(el=>{
    const raw=el.getAttribute('href')??el.getAttribute('src')??el.getAttribute('action')??'';
    let path=raw;try{const u=new URL(raw,location.href);if(u.origin===location.origin)path=u.pathname}catch{}
    return {raw,path};
   }).filter(x=>retired.test(x.path)).map(x=>x.raw);
   const words=/\b(?:Preview|PREVIEW|Forhåndsvisning|Forrige version|Previous version|Legacy|LEGACY|IKKE OFFICIEL|NAVIGATOR \/ NEXT|Premium v2\.1)\b/;
   const offending=[],labels=[];
   for(const lang of ['da','en']){
    document.querySelector('[data-lang="'+lang+'"]')?.click();
    for(const key of ['compass','graph','path','proof']){
     document.querySelector('[data-premium-nav="'+key+'"]')?.click();
     offending.push(...refs().map(x=>lang+':'+key+':'+x));
     const hit=(document.body.innerText.match(words)||[])[0];
     if(hit)labels.push(lang+':'+key+':'+hit);
     for(const el of document.querySelectorAll('[aria-label],[title]')){
      const text=(el.getAttribute('aria-label')||'')+' '+(el.getAttribute('title')||'');
      if(words.test(text))labels.push(lang+':'+key+':attr:'+text.trim().slice(0,60));
     }
    }
   }
   document.querySelector('[data-lang="da"]')?.click();
   document.querySelector('[data-premium-nav="compass"]')?.click();
   return {offending,labels,title:document.title,
    tabs:document.querySelectorAll('.premium-entry-navigation [role="tab"]').length,
    navLinks:document.querySelectorAll('.premium-entry-navigation a').length,
    compiled:[...document.querySelectorAll('script[src],link[rel="stylesheet"][href],link[rel="modulepreload"][href]')]
     .map(el=>el.getAttribute('src')||el.getAttribute('href'))};
  });
  assert.deepEqual(single.offending,[],'ROOT_LINKS_RETIRED_VERSION');
  assert.deepEqual(single.labels,[],'ROOT_PREVIEW_OR_PRIOR_VERSION_LABEL');
  assert.doesNotMatch(single.title,/Preview|NEXT|Premium v2/,'ROOT_TITLE_NOT_OFFICIAL');
  assert.ok(single.tabs===4&&single.navLinks===4,'ROOT_NAVIGATION_NOT_EXACTLY_FOUR_VIEWS:'+JSON.stringify(single));
  // The root keeps loading its compiled JS and CSS from the same /next/assets/ URLs.
  assert.ok(single.compiled.length>=3&&single.compiled.every(x=>x.startsWith(base+'next/assets/')&&
    existsSync(resolve(dist,x.slice(base.length)))),'ROOT_COMPILED_ASSET_NOT_IN_KEPT_DIRECTORY:'+JSON.stringify(single.compiled));
  const retiredUrls=[...RETIRED_PAGES.map(page=>[page,page]),
   ...RETIRED_PAGES.filter(page=>page.endsWith('/index.html')).map(page=>[page.slice(0,-'index.html'.length),page])];
  for(const [url,page] of retiredUrls){
   // Exact stub bytes with HTTP 200 (never a 404, never the old page) ...
   const served=await fetch(origin+url,{redirect:'error'});
   assert.equal(served.status,200,'RETIRED_URL_NOT_SERVED:'+url);
   assert.equal(await served.text(),retiredStubHtml(page),'RETIRED_URL_NOT_THE_REDIRECT_STUB:'+url);
   // ... and a real browser lands on the working official root.
   await send('Page.navigate',{url:origin+url});
   await bootedRoot(url);
  }
  assert.deepEqual(errors,[],'RETIRED_REDIRECT_JS_EXCEPTIONS');
  assert.deepEqual(responses,[],'RETIRED_REDIRECT_BROKEN_ASSET');
  console.log('ROOT_ONE_CANONICAL_SITE_PASS '+JSON.stringify({retired_urls:retiredUrls.map(x=>x[0]),
   stubs:RETIRED_PAGES.length,root_compiled_assets:single.compiled}));
  console.log('ROOT_UNIFIED_CHROME_CDP_PASS '+JSON.stringify(released));
 }

 // Separate mounted source-link cases with actual render-generation proof.
 // Only the two exact optional URLs are intercepted. The test-only observer
 // records JS terminal paths, and an actual renderSources replacement, without
 // authorizing or changing any production source, gate, renderer or data.
 if(rootMode){
  await waitProof('drain preceding requests',()=>proofRequests.size+heldProof.size+proofLoaders.size+proofUnpairedTerminals.size===0);
  assert.equal(proofInjectedFailures.size,0,'PROOF_FIXTURE_PREVIOUS_EXPECTED_ERRORS');
  printCommandDiagnostic();
  assert.equal(fixtureError,null,'PROOF_FIXTURE_PRECEDING_COMMAND_ERROR');
  await send('Page.removeScriptToEvaluateOnNewDocument',{identifier:ordinaryScript.identifier});
  const observerScript=await send('Page.addScriptToEvaluateOnNewDocument',{source:(()=>{
   if(location.href==='about:blank')return;
   const state={terminals:[],renders:[],epoch:0,sourceRequests:0,sourcePending:0,pageShown:false,visibilityChanges:0,optionalTerminals:[],optionalTerminalDropped:0};
   window.addEventListener('pageshow',()=>{state.pageShown=true});
   document.addEventListener('visibilitychange',()=>{state.visibilityChanges++});
   const latestUrl=new URL('/Investering-Framework-Archive-v1/data/latest.json',location.origin).href;
   Object.defineProperty(globalThis,'__proofFixtureObserver',{value:state});
   const isOptional=url=>url==='https://raw.githubusercontent.com/Donh91/CycleNavigator-scores/main/v2/scorebook-index.json'||
    url==='https://raw.githubusercontent.com/Donh91/CycleNavigator-scores/main/v2/source-receipts/2026/2026-10-20_PUBLIC_READBACK.json';
   const isObserved=url=>isOptional(url)||
    url===new URL('/Investering-Framework-Archive-v1/history-scoreboard.json',location.origin).href||url===latestUrl;
   const originalFetch=globalThis.fetch;
   globalThis.fetch=async function(input,...args){
    const url=new URL(typeof input==='object'&&input.url?input.url:String(input),location.href).href;
    if(!isObserved(url))return originalFetch.call(this,input,...args);
    if(url===latestUrl){state.sourceRequests++;state.sourcePending++}
    let completed=false;
    const settled=(phase,status)=>{if(completed)return;completed=true;state.terminals.push(url);if(url===latestUrl)state.sourcePending--;
     if(isOptional(url)){
      if(state.optionalTerminals.length<16)state.optionalTerminals.push({url,phase,status:Number.isInteger(status)?status:null});
      else state.optionalTerminalDropped++;
     }
    };
    try{
     const response=await originalFetch.call(this,input,...args);
     if(!response.ok){settled('HTTP_ERROR',response.status);return response;}
     const originalJson=response.json.bind(response);
     Object.defineProperty(response,'json',{value:async()=>{
      let phase='JSON_ERROR';try{const value=await originalJson();phase='JSON_VALUE';return value}
      finally{settled(phase,response.status)}
     }});
     return response;
    }catch(error){settled('FETCH_REJECT',null);throw error;}
   };
   const originalReplace=Element.prototype.replaceChildren;
   Element.prototype.replaceChildren=function(...args){
    const result=originalReplace.apply(this,args);
    if(this.id==='proof-sources'){
     const event={epoch:++state.epoch,terminals:[...state.terminals],sourceRequests:state.sourceRequests,
      stack:String(new Error().stack||'').split('\n').slice(2,5)};
     // Renderer appends synchronously after replaceChildren. Preserve the final
     // content at the microtask boundary of this actual invocation.
     queueMicrotask(()=>{state.renders.push({...event,hasMarker:!!this.querySelector('[data-proof-fixture-marker]')})});
    }
    return result;
   };
  }).toString().replace(/^/,'(')+')()'});
  try{
   // Use the existing synthetic eligible core fixture ONCE, unchanged for
   // every case, to avoid a genuine source expiry confounding independence.
   browserFixture=makeRootFixture('eligible');
   let baseline=null,baselineRenderStack=null;
   const scoreboard=new URL('history-scoreboard.json',origin).href;
   const readProof=()=>evaluate(()=>{
    const host=document.getElementById('proof-sources'),core=document.getElementById('compass-pro'),state=globalThis.__proofFixtureObserver;
    return {ready:core?.dataset.publicFeedHydrated==='true',links:[...host?.querySelectorAll('a')||[]].map(a=>a.href),
      text:host?.textContent||'',source:document.getElementById('pro-source-status')?.textContent||'',
      marker:!!host?.querySelector('[data-proof-fixture-marker]'),epoch:state?.epoch||0,
      lastTerminal:state?.terminals||[],lastRender:state?.renders.at(-1)||null,renders:state?.renders||[],
      pageShown:state?.pageShown||false,sourceRequests:state?.sourceRequests||0,sourcePending:state?.sourcePending||0,
      visibilityChanges:state?.visibilityChanges||0,optionalTerminals:state?.optionalTerminals||[],optionalTerminalDropped:state?.optionalTerminalDropped||0};
   });
   // Each measured page must actually be replaced by an inert document while
   // the old generation remains armed. The next case reuses that verified
   // inert frame instead of navigating blank-to-blank without a new loader.
   async function commitInertProofFrame(){
    const inert=await send('Page.navigate',{url:'about:blank'});
    assert.ok(inert.loaderId&&inert.frameId&&!inert.errorText,'PROOF_FIXTURE_INERT_NAVIGATION_FAILED');
    await waitProof('inert navigation committed',async()=>{
     const tree=await send('Page.getFrameTree');
     return tree.frameTree?.frame?.id===inert.frameId&&tree.frameTree?.frame?.loaderId===inert.loaderId&&
      await evaluate(()=>location.href==='about:blank'&&document.readyState==='complete');
    });
    return inert;
   }
   let inert=await commitInertProofFrame();
   for(const kind of ['positive','503-index','503-receipt','malformed','wrong-week']){
    await waitProof('drain prior generation',()=>proofRequests.size+heldProof.size+proofLoaders.size+proofUnpairedTerminals.size===0);
    assert.equal(proofInjectedFailures.size,0,'PROOF_FIXTURE_PREVIOUS_ERROR_UNDRAINED');
    const tree=await send('Page.getFrameTree');
    assert.ok(tree.frameTree?.frame?.id===inert.frameId&&tree.frameTree?.frame?.loaderId===inert.loaderId&&
     await evaluate(()=>location.href==='about:blank'&&document.readyState==='complete'),'PROOF_FIXTURE_INERT_FRAME_CHANGED');
    assert.equal(proofRequests.size+heldProof.size+proofLoaders.size+proofUnpairedTerminals.size+proofInjectedFailures.size,0,'PROOF_FIXTURE_INERT_LEDGER_NOT_EMPTY');
    optionalOutcomes.length=0;
    proofDiagnosticEvents.length=0;proofDiagnosticSequence=0;proofDiagnosticDropped=0;
    await send('Fetch.enable',{patterns:[...optionalProofUrls].map(urlPattern=>({urlPattern,requestStage:'Request'}))});
    proofFixtureKind=kind;holdProof=true;
    const generation=++proofFixtureGeneration;
    const navigation=await send('Page.navigate',{url:origin});
    activeProofLoader=navigation.loaderId;activeProofFrame=navigation.frameId;
    assert.ok(activeProofLoader&&activeProofFrame,'PROOF_FIXTURE_NO_NAVIGATION_ID');
    await waitProof('exact held pair',()=>heldProof.size===2);
    const pair=[...heldProof.values()];
    assert.equal(new Set(pair.map(x=>x.url)).size,2,'PROOF_FIXTURE_NOT_PAIR:'+kind);
    assert.ok(pair.every(x=>x.generation===generation&&proofLoaders.get(x.networkId)?.loaderId===activeProofLoader&&
     proofLoaders.get(x.networkId)?.frameId===activeProofFrame),'PROOF_FIXTURE_STALE_PAIR:'+kind);
    const before=await waitProof('independent scoreboard render before release',async()=>{
     const r=await readProof();
     return r.ready&&r.pageShown&&r.sourceRequests>0&&r.sourcePending===0&&
      r.lastRender?.sourceRequests===r.sourceRequests&&r.lastRender?.terminals.includes(scoreboard)&&
      !r.lastTerminal.some(x=>optionalProofUrls.has(x))?r:null;
    });
    assert.equal(before.links.length,0,'PROOF_FIXTURE_OLD_EMPTY_PRECONDITION:'+kind);
    // This synthetic bogus link is planted only AFTER the initial empty
    // display and the independent scoreboard render. It must survive the
    // first healthy response and be removed by a newer real source render.
    const markerEpoch=await evaluate(()=>{
     const host=document.getElementById('proof-sources'),state=globalThis.__proofFixtureObserver;
     const link=document.createElement('a');link.dataset.proofFixtureMarker='true';
     link.href='https://invalid.example/test-only-bogus-link';link.textContent='Synthetic bogus link (test only)';
     host.append(link);return state.epoch;
    });
    assert.ok((await readProof()).marker,'PROOF_FIXTURE_BOGUS_MARKER_NOT_PLANTED');
    // Healthy one first, error or malformed/identity-mismatch second.
    const lastUrl=['503-index','malformed'].includes(kind)?optionalProofIndex:optionalProofReceipt;
    const first=pair.find(x=>x.url!==lastUrl),last=pair.find(x=>x.url===lastUrl);
    await fulfillOptionalProof(first);
    await waitProof('first JS parse settlement',async()=>{const r=await readProof();return r.lastTerminal.includes(first.url)});
    const midpoint=await readProof();
    assert.ok(midpoint.marker&&midpoint.epoch===markerEpoch&&!finalProofRenderReady(midpoint,markerEpoch,lastUrl),
     'PROOF_FIXTURE_CLEARED_BEFORE_PAIR_SETTLED:'+kind);
    await fulfillOptionalProof(last);
    const report=await waitProof('post-settlement real render',async()=>{
     const r=await readProof();return finalProofRenderReady(r,markerEpoch,lastUrl)?r:null;
    });
    await waitProof('both native transport completions',()=>optionalOutcomes.filter(x=>x.generation===generation).length===2);
    const settled=optionalOutcomes.filter(x=>x.generation===generation);
    const transportEvidence=()=>({kind,generation,loaderId:activeProofLoader,frameId:activeProofFrame,
     events:proofDiagnosticEvents,dropped:proofDiagnosticDropped,
     jsTerminals:report.optionalTerminals,jsDropped:report.optionalTerminalDropped});
    const transportOkay=proofTransportPairOkay(settled,transportEvidence());
    if(!transportOkay)console.log('ROOT_OPTIONAL_PROOF_TRANSPORT_DIAGNOSTIC_v1 '+JSON.stringify({
     kind,generation,activeLoader:activeProofLoader,activeFrame:activeProofFrame,
     events:proofDiagnosticEvents,dropped:proofDiagnosticDropped,
     js:{optionalTerminals:report.optionalTerminals,optionalTerminalDropped:report.optionalTerminalDropped,
      epoch:report.epoch,marker:report.marker,ready:report.ready,lastRenderEpoch:report.lastRender?.epoch??null,
      lastRenderMarker:report.lastRender?.hasMarker??null,sourceRequests:report.sourceRequests,
      sourcePending:report.sourcePending,visibilityChanges:report.visibilityChanges}
    }));
    assert.ok(transportOkay,'PROOF_FIXTURE_NETWORK_OR_LOADER_FAILED:'+kind);
    const render=report.renders.find(x=>x.epoch>markerEpoch&&x.hasMarker===false&&x.terminals.includes(lastUrl));
    assert.ok(render&&render.stack.length===3&&render.stack.every(frame=>frame.includes('/next/assets/')),
     'PROOF_FIXTURE_RENDER_CALL_SITE_UNPROVEN:'+kind);
    assert.equal(report.sourceRequests,before.sourceRequests,'PROOF_FIXTURE_SOURCE_REFRESH_INTERFERED:'+kind);
    assert.equal(report.sourcePending,0,'PROOF_FIXTURE_SOURCE_PENDING:'+kind);
    assert.equal(report.visibilityChanges,before.visibilityChanges,'PROOF_FIXTURE_VISIBILITY_INTERFERED:'+kind);
    if(kind==='positive')baselineRenderStack=render.stack;
    else assert.deepEqual(render.stack,baselineRenderStack,'PROOF_FIXTURE_NOT_SAME_FINAL_RENDER_CALL_SITE:'+kind);
    assert.ok(report.ready&&report.source&&!/Indlæsning mislykkedes|Source fetch failed/.test(report.source),
     'PROOF_FIXTURE_CORE_NOT_READY:'+kind);
    if(kind==='positive'){
     assert.deepEqual(report.links,['https://github.com/Donh91/Investering-Framework-Archive-v1/blob/'+'1'.repeat(40)+
       '/05_CYCLE_NAVIGATOR/weekly/2026/W52/test-fixture.json'],'PROOF_FIXTURE_EXACT_LINK');
     assert.ok(report.text.includes('PROVISIONAL_NOT_SEALED'),'PROOF_FIXTURE_NOT_PROVISIONAL');
    }else{
     assert.equal(report.links.length,0,'PROOF_FIXTURE_FALSE_LINK:'+kind);
     assert.ok(/Ingen godkendt præcis kildebinding|No eligible exact source binding/.test(report.text),'PROOF_FIXTURE_EMPTY_STATE:'+kind);
    }
    await evaluate(()=>document.querySelector('[data-premium-nav="graph"]')?.click());
    const core=await waitProof('stable visible core graph',async()=>{
     const r=await evaluate(()=>{
      const chart=document.getElementById('chart'),pro=document.getElementById('compass-pro'),txt=id=>document.getElementById(id)?.textContent;
      return {ready:pro?.dataset.publicFeedHydrated,source:txt('pro-source-status'),
       action:txt('premium-action-code'),actionMeaning:txt('premium-action-meaning'),
       cards:[...document.querySelectorAll('.cn-horizon-card')].map(e=>[e.dataset.sourceCurrent,e.querySelector('.cn-horizon-direction strong')?.textContent]),
       graphVisible:!document.getElementById('variant-panel')?.hidden,
       graphWidth:Math.round(chart?.getBoundingClientRect().width??0),
       // Count parity alone can miss changed prices/geometry. Preserve the
       // exact ordered marks and source-carrying attributes at this viewport.
       graphGeometry:[...chart?.querySelectorAll('path[d],line,polyline,polygon,rect,circle,ellipse')||[]].map(node=>[
        node.localName,...['id','class','d','points','x','y','x1','y1','x2','y2','width','height',
         'cx','cy','r','rx','ry','transform','stroke','stroke-width','fill','data-actual-day',
         'data-observation-state','data-source-state','data-source-current','data-actual-daily-ranges']
         .map(name=>node.getAttribute(name))
       ]),
       daily:[...chart?.querySelectorAll('[data-actual-day]')||[]].map(e=>[e.getAttribute('data-observation-state'),e.querySelector('title')?.textContent])
      };
     });
     return r.ready==='true'&&r.action&&r.actionMeaning&&r.cards.length===3&&
      r.graphVisible&&r.graphWidth>0&&r.graphGeometry.some(mark=>mark[0]==='path'&&typeof mark[3]==='string'&&mark[3].length>0)?r:null;
    });
    if(!baseline)baseline=core;
    else assert.deepEqual(core,baseline,'PROOF_FIXTURE_CHANGED_CORE:'+kind);
    assert.deepEqual(errors,[],'PROOF_FIXTURE_JS_EXCEPTIONS:'+kind);
    assert.deepEqual(responses,[],'PROOF_FIXTURE_UNEXPECTED_HTTP_FAILURES:'+kind);
    printCommandDiagnostic();
    assert.equal(fixtureError,null,'PROOF_FIXTURE_COMMAND_ERROR:'+kind);
    assert.equal(proofInjectedFailures.size,0,'PROOF_FIXTURE_EXPECTED_HTTP_NOT_OBSERVED:'+kind);
    // Recheck after the final awaited graph read: a third optional request
    // must not escape the final generation just because the first pair settled.
    assert.equal(proofRequests.size+heldProof.size+proofLoaders.size+proofUnpairedTerminals.size,0,'PROOF_FIXTURE_FINAL_PENDING:'+kind);
    assert.equal(optionalOutcomes.length,2,'PROOF_FIXTURE_FINAL_TERMINAL_COUNT:'+kind);
    assert.ok(proofTransportPairOkay(optionalOutcomes,transportEvidence()),
     'PROOF_FIXTURE_FINAL_TERMINAL_BINDING:'+kind);
    // Disable native interception only after this measured generation has
    // closed. Then recheck, because the awaited CDP ACK could deliver a
    // late request/terminal before disarming the ledger.
    await send('Fetch.disable');
    // Keep holdProof true across the actual old-document replacement. Even
    // with Fetch disabled, any late optional GET is recorded by Network.
    inert=await commitInertProofFrame();
    assert.equal(proofRequests.size+heldProof.size+proofLoaders.size+proofUnpairedTerminals.size+proofInjectedFailures.size,0,
     'PROOF_FIXTURE_DISABLE_PENDING:'+kind);
    assert.ok(proofTransportPairOkay(optionalOutcomes,transportEvidence()),'PROOF_FIXTURE_DISABLE_TERMINAL_BINDING:'+kind);
    assert.deepEqual(errors,[],'PROOF_FIXTURE_DISABLE_JS_EXCEPTIONS:'+kind);
    assert.deepEqual(responses,[],'PROOF_FIXTURE_DISABLE_HTTP_FAILURES:'+kind);
    printCommandDiagnostic();
    assert.equal(fixtureError,null,'PROOF_FIXTURE_DISABLE_COMMAND_ERROR:'+kind);
    closedProofNavigations.add(JSON.stringify([activeProofLoader,activeProofFrame]));
    for(const outcome of optionalOutcomes)closedProofNetworkIds.add(outcome.networkId);
    holdProof=false;proofFixtureKind='positive';
   }
   console.log('ROOT_OPTIONAL_PROOF_FIXTURE_PASS: SYNTHETIC_5_CASES_POST_RENDER_NOT_LIVE_TRANSPORT');
  }finally{
   browserFixture=null;holdProof=false;
   await send('Page.removeScriptToEvaluateOnNewDocument',{identifier:observerScript.identifier});
  }
 }
 assert.deepEqual(errors,[],'PROOF_FIXTURE_FINAL_JS_EXCEPTIONS');
 assert.deepEqual(responses,[],'PROOF_FIXTURE_FINAL_HTTP_FAILURES');
 printCommandDiagnostic();
 assert.equal(fixtureError,null,'PROOF_FIXTURE_COMMAND_ERROR');
 console.log((rootMode?'ROOT':'NEXT')+'_VITE_BROWSER_REAL_CDP_PASS '+JSON.stringify({
  base,engine:'CHROME_HEADLESS_CDP_NOT_SAFARI',results,nested_graph_b:!rootMode,unified,
  http_asset_errors:responses.length,js_exceptions:errors.length
 }));
}finally{
 try{socket?.close()}catch{}
 if(browser&&browser.exitCode===null)browser.kill('SIGTERM');
 try{rmSync(profile,{recursive:true,force:true})}catch{}
 await new Promise(resolve=>server.close(resolve));
}

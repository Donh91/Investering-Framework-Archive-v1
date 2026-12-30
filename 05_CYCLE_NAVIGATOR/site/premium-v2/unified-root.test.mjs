import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {buildUnifiedRootHtml} from './unified-root.mjs';
import {buildPremiumRootHtml} from './premium-root.mjs';
import {VIEWS,currentCompass,expiredOfficial,sourceTranslation,readHorizon,lensContext,explainPosture,explainCurrentAction,sourceWatch} from './compass-reader.mjs';
import {publicOverview,directionVisual,readRotation,POSITION_GUIDE,shortVsForward,observedMarketClock,sourceHorizonClock} from './compass-overview.mjs';
import {vectorKind,enhanceLegacyArrow,enhanceLegacyLabel} from './direction-mark.mjs';
import {displayPublicStatus,displayLongDirection} from '../vnext-live/source-trace.mjs';

const read=p=>readFile(new URL(p,import.meta.url),'utf8');
const [original,pro]=await Promise.all([
 read('./graph-b/source-graph-b.html'),read('../vnext-live/index.html')
]);
const id=(html,s)=>(html.match(new RegExp('id="'+s+'"','g'))||[]).length;

test('isolated unified candidate contains ONE original B, ONE original Kompas PRO and ONE PATH',()=>{
 const html=buildUnifiedRootHtml(original,pro);
 for(const name of [
  'variant-panel','chart','forecast','actual','proof-explorer','compass-pro',
  'premium-now-action','premium-now-direction','premium-risk-steps',
  'premium-sell','premium-distribution','pro-guidance','pro-forward-rows',
  'horizon-body','official-path-view','premium-path-rail','premium-rotation',
  'pro-source-status','pro-next-gate'
 ])assert.equal(id(html,name),1,'duplicate or missing '+name);
 for(const name of [
  'official-product-pilot','official-pilot-action','official-pilot-horizons',
  'official-pilot-rotation','official-pilot-path','official-path-chart'
 ])assert.equal(id(html,name),0,'promoted legacy '+name);
 assert.equal((html.match(/<nav class="premium-entry-navigation"/g)||[]).length,1);
 assert.ok(html.indexOf('class="premium-entry-navigation"')<html.indexOf('id="compass-pro"'));
 assert.ok(html.indexOf('id="compass-pro"')<html.indexOf('id="variant-panel"'));
 assert.ok(html.indexOf('id="variant-panel"')<html.indexOf('id="official-path-view"'));
 assert.ok(html.indexOf('id="official-path-view"')<html.indexOf('id="proof-explorer"'));
 assert.match(html,/href="#compass-pro" data-premium-nav="compass">Kompas PRO/);
 assert.match(html,/href="#official-path-view" data-premium-nav="path"/);
 assert.doesNotMatch(html,/\/vnext\/#compass/);
 assert.doesNotMatch(html,/src="\.\/compass\/compass-path-ui\.mjs"/);
 assert.match(html,/src="\.\/root-compass-pro\.mjs"/);
 assert.match(html,/name="robots" content="noindex,nofollow"/);
});

test('canonical Swing overview is single, visible before disclosure and source-bound',async()=>{
 const html=buildUnifiedRootHtml(original,pro);
 assert.equal(id(html,'swing-rotation-overview'),1,'only one Swing overview');
 const begin=html.indexOf('id="swing-rotation-overview"');
 const disclosure=html.indexOf('<details class="cn-pro-more">');
 const after=html.indexOf('id="compass-pro"');
 assert.ok(begin>after&&begin<disclosure,'Swing must be visible before the optional disclosure');
 assert.match(html,/data-contract="CN_SWING_ROTATION_READBACK_V1"/);
 const runtime=await read('./root-compass-pro.mjs');
 assert.ok(runtime.includes('swing-rotation-readback.mjs'));
 assert.ok(runtime.includes("renderSwingRotation($('swing-rotation-overview')"));
 assert.ok(runtime.includes('readSwingRotation(view,feeds?.compass'));
});

test('unified root must preserve the approved original B renderer and forecast refusal',()=>{
 const html=buildUnifiedRootHtml(original,pro);
 const originalB=original.slice(original.indexOf('<section id="variant-panel"'),
   original.indexOf('<section id="proof-explorer"'));
 assert.ok(html.includes(originalB.trim().replace(/<\/section>\s*$/,'').trim()),
  'original Graph B markup must be unchanged');
 assert.match(html,/id="range-band"/);
 assert.match(html,/id="forecast"/);
 assert.match(html,/id="actual"/);
 assert.match(html,/id="hour-slider"/);
 assert.match(html,/id="source-state"/);
 assert.doesNotMatch(html,/Math\.sin\s*\(/);
 assert.match(html,/Dagsprognoser vises kun, hvis de blev udstedt før udfaldet/);
});

test('existing PRO contract is reused, including risk, trader lenses and horizon table',()=>{
 const html=buildUnifiedRootHtml(original,pro);
 for(const marker of ['data-investor-lens="holder"','data-investor-lens="active"',
  'data-investor-lens="micro"','id="premium-risk-steps"',
  'id="premium-sell-caveat"','id="pro-watch-window"','id="pro-next-review"',
  'id="pro-price-btc"','id="pro-price-eth"','id="pro-forward-rows"'])
  assert.ok(html.includes(marker),marker);
 assert.equal((html.match(/data-investor-lens="micro"/g)||[]).length,1);
 assert.match(html,/class="cn-pro-more"/);
 assert.match(html,/id="pro-horizon-table"/);
});

test('negative: removed official PRO source, false clone, or missing B cannot enter preview',()=>{
 assert.throws(()=>buildUnifiedRootHtml(original,'<html>none</html>'),/PRO_SOURCE_UNAVAILABLE/);
 assert.throws(()=>buildUnifiedRootHtml(original,pro.replace('id="pro-guidance"','id="missing"')),/PRO_CONTRACT_MISSING/);
 assert.throws(()=>buildUnifiedRootHtml(original.replace('id="variant-panel"','id="wrong"'),pro),/SOURCE_MISMATCH/);
 assert.throws(()=>buildUnifiedRootHtml(original,pro.replace('id="premium-now-action"','id="other"')),/PRO_CONTRACT_MISSING/);
});

test('existing /next index and original B build remain immutable and separate',async()=>{
 const before=buildPremiumRootHtml(original);
 buildUnifiedRootHtml(original,pro);
 assert.equal(buildPremiumRootHtml(original),before);
 const cfg=await read('./vite.config.mjs');
 assert.match(cfg,/buildPremiumRootHtml\(original\)/);
 assert.match(cfg,/buildUnifiedRootHtml\(original,pro\)/);
 assert.match(cfg,/unified:resolve\(root,'unified\.html'\)/);
 const runtime=await read('./root-compass-pro.mjs');
 assert.match(runtime,/inspectOfficialPublicFeeds/);
 assert.match(runtime,/renderProductExperience/);
 assert.match(runtime,/initProductExperience/);
 assert.match(runtime,/clock=setInterval\(paint,CLOCK_RECHECK_MS\)/);
 assert.match(runtime,/weeklyHealth/);
 assert.doesNotMatch(runtime,/\bMath\.sin\s*\(/);
});

test('PRO inventory is maintained without duplicate legacy presentation',()=>{
 const html=buildUnifiedRootHtml(original,pro);
 const section=pro.slice(pro.indexOf('<section id="view-compass"'),
   pro.indexOf('<section id="view-path"'));
 const expected=[...section.matchAll(/\bid="([^"]+)"/g)].map(x=>x[1]);
 const present=new Set([...html.matchAll(/\bid="([^"]+)"/g)].map(x=>x[1]));
 const allowedOmissions=new Set([
  // vNext tab/page containers are deliberately not repeated in the single page.
  'view-compass','compass-title',
  // The only seven-tier rotation is the PATH rail below Proof.
  'tier-body',
  // Legacy duplicate SELL/re-entry/risk readbacks are consolidated into
  // the one full PRO risk+SELL group and source-owned re-entry section.
  'sell-state','reentry-state','risk-2','sell-note'
 ]);
 const missing=expected.filter(x=>!present.has(x));
 assert.deepEqual(missing.sort(),[...allowedOmissions].sort(),
  'unexpected loss of an existing PRO feature or reintroduced duplicate');
 assert.equal(id(html,'pro-reentry-state'),1);
 assert.equal(id(html,'source-trace-body'),1);
 assert.equal(id(html,'monday-reading'),1);
 assert.equal(id(html,'cn-forward-source-status'),1);
 assert.equal(id(html,'premium-rotation'),1);
 // PRO source reuse must still be source-only, never an independent engine.
});


test('Quiet Precision v2 keeps the 12h nowcast distinct from 1–3d official horizon',()=>{
 const html=buildUnifiedRootHtml(original,pro);
 for(const idName of ['cn-horizon-13','cn-horizon-13-label',
  'cn-horizon-13-posture','premium-now-direction','premium-now-action',
  'cn-risk-quick-state','cn-risk-quick-steps'])
  assert.equal(id(html,idName),1,idName);
 assert.match(html,/1–3 dage · kildevurdering/);
 assert.match(html,/id="cn-alt-milestone-eta"/);
 assert.match(html,/id="cn-alt-milestone-state"/);
 assert.match(html,/id="premium-path-rail"/);
 const runtimeSource=html.indexOf('id="compass-pro"');
 const chartSource=html.indexOf('id="variant-panel"');
 assert.ok(runtimeSource>=0&&chartSource>runtimeSource);
});
test('design keeps W44 without invented daily forecast, and source-issued 7d path available',async()=>{
 const adapter=await read('../source-adapter/official-source-adapter.mjs');
  const compatibility=await read('./graph-b/official-source-adapter.mjs');
  assert.match(compatibility,/source-adapter\/official-source-adapter\.mjs/);
 const graph=await read('./graph-b/source-graph-b.mjs');
 const runtime=await read('./root-compass-pro.mjs');
 const style=await read('./premium-overhaul.css');
 assert.match(adapter,/forecastStatus='SOURCE_ISSUED'/);
 assert.match(adapter,/values\.length===7/);
 assert.match(adapter,/forecastStatus='PUBLISHED_INVALID_FAIL_CLOSED'/);
 assert.match(graph,/attr\('forecast','d',''\)/);
 assert.match(graph,/edge\('forecast_high'\)/);
 assert.match(graph,/edge\('forecast_low'\)/);
 assert.match(style,/#variant-panel #range-band/);
 assert.match(style,/#variant-panel \.alt-token \{display:none!important\}/);
 assert.match(runtime,/renderQuickDecision\(\)/);
 assert.match(runtime,/renderRiskQuick\(protectionReadback\)/);
 assert.match(runtime,/renderAltMilestone\(\)/);
 assert.match(runtime,/altseasonDisplay\(feeds\?\.latest,feeds\?\.compass/);
 const alt=await import('../cycle-participation.mjs');
 assert.equal(alt.altseasonDisplay(null,null,{lang:'en'}).eta,'No verified ETA');
 assert.equal(alt.altseasonDisplay(null,null,{lang:'da'}).eta,'Ingen verificeret ETA');
});


test('this week W44 frozen Monday ranges do not authorize a blue expected-close curve',async()=>{
 const frozen=JSON.parse(await read('../../weekly/2026/W44/CYCLE_NAVIGATOR_FORECAST_FREEZE.json'));
 assert.equal(frozen.daily_price_path.contract,'CN_FROZEN_DAILY_PRICE_PATH_v1');
 assert.equal(frozen.daily_price_path.forecast_week,'2026-W44');
 assert.equal(frozen.daily_price_path.BTC.status,'UNAVAILABLE');
 assert.equal(frozen.daily_price_path.ETH.status,'UNAVAILABLE');
 assert.deepEqual(frozen.daily_price_path.BTC.points,[]);
 assert.deepEqual(frozen.daily_price_path.ETH.points,[]);
 assert.equal(frozen.btc_range_low,75000);
 assert.equal(frozen.btc_range_high,86000);
 assert.equal(frozen.eth_range_low,2150);
 assert.equal(frozen.eth_range_high,2550);
});


test('frozen intraday windows are forecast presentation even without expected-close path',async()=>{
 const renderer=await read('./graph-b/source-graph-b.mjs');
 assert.match(renderer,/Original prognose · 3 vinduer/);
 assert.match(renderer,/Mandagens prisinterval/);
 assert.match(renderer,/bands\.map\(b=>/);
 assert.match(renderer,/paintFrozenWindowLedger\(bands\)/);
 assert.match(renderer,/paintFrozenWindowLedger\(\[\]\)/);
 assert.match(renderer,/cn-frozen-window-day/);
 const html=buildUnifiedRootHtml(original,pro);
 assert.equal(id(html,'cn-frozen-window-ledger'),1);
 assert.match(renderer,/attr\('forecast','d',''\)/);
 const frozen=JSON.parse(await read('../../weekly/2026/W44/CYCLE_NAVIGATOR_FORECAST_FREEZE.json'));
 for(const key of ['day_1_2','day_3_4','day_5_7'])
  assert.ok(frozen.intraday_map[key].includes('BTC')&&frozen.intraday_map[key].includes('ETH'),key);
 assert.equal(frozen.daily_price_path.BTC.status,'UNAVAILABLE');
 assert.equal(frozen.daily_price_path.ETH.status,'UNAVAILABLE');
});


test('premium finish: fabricated W44 midpoint curve and large test explanation do not ship',async()=>{
 const renderer=await read('./graph-b/source-graph-b.mjs');
 const html=buildUnifiedRootHtml(original,pro);
 assert.doesNotMatch(renderer,/illustrative-test-curve|cn-demo-warning|forecast_low\+w\.forecast_high/);
 assert.doesNotMatch(html,/illustrative-test-curve|cn-demo-warning|TESTLINJE · ILLUSTRATION/);
 assert.match(html,/class="cn-range-evidence"/);
 assert.equal(id(html,'cn-frozen-window-ledger'),1);
 assert.match(html,/id="cn-forecast-legend" hidden/);
 assert.match(renderer,/forecastLegend\.hidden=model\?\.forecast_status!=='SOURCE_ISSUED'/);
 assert.match(renderer,/hasDailyRanges/);
 assert.match(renderer,/paintDailyResearchNotes/);
 assert.match(renderer,/edge\('forecast_high'\)/);
 assert.match(renderer,/edge\('forecast_low'\)/);
 // v2.4G2b (owner-approval pending): monotone cubic through the same 7 source points.
 assert.match(renderer,/attr\('forecast','d',monotonePath\(f\.map\(xy\)\)\)/);
 assert.match(renderer,/const monotonePath=/);
});

test('premium finish: visual proof screenshots are captured on exact tested root',async()=>{
 const browser=await read('./next-browser.test.mjs');
 assert.match(browser,/CN_DESIGN_SCREENSHOT_/);
 assert.match(browser,/Page\.captureScreenshot/);
 assert.match(browser,/scrollIntoView/);
 assert.match(browser,/assert\.ok\(shot\.data\?\.length>1000/);
});


test('site #1578: four genuine views are mounted only in the unified root',async()=>{
 const html=buildUnifiedRootHtml(original,pro);
 assert.match(html,/src="\.\/premium-tabs\.mjs"/);
 assert.match(html,/href="\.\/premium-tabs\.css"/);
 const tabs=await read('./premium-tabs.mjs');
 const css=await read('./premium-tabs.css');
 for(const k of ['compass','graph','path','proof'])
   assert.match(tabs,new RegExp("'"+k+"'"));
 for(const id of ['compass-pro','variant-panel','official-path-view','proof-explorer'])
   assert.match(tabs,new RegExp("'"+id+"'"));
 assert.match(tabs,/history\.pushState/);
 assert.match(tabs,/popstate/);
 assert.match(tabs,/hashchange/);
 assert.match(tabs,/aria-selected/);
 assert.match(tabs,/ArrowRight/);
 assert.match(tabs,/ArrowLeft/);
 assert.match(tabs,/if \(nav && nodes\.every\(x => x\.link && x\.panel\)\)/);
 assert.match(css,/\.cn-tabbed-ui \[role="tabpanel"\]\[hidden\]/);
 assert.match(css,/overflow-x:auto/);
 assert.match(css,/min-height:44px/);
 assert.doesNotMatch(tabs,/Math\.sin|forecast_low|forecast_high|fetch\(|probability|probabilit/);
 const old=buildPremiumRootHtml(original);
 assert.doesNotMatch(old,/premium-tabs\.mjs|premium-tabs\.css/);
});

test('pullback first fold mirrors only eligible official PRO stages, never raises risk itself',async()=>{
 const html=buildUnifiedRootHtml(original,pro);
 for(const marker of [
  'cn-risk-quick-meaning','cn-risk-quick-action','cn-risk-quick-quality',
  'cn-risk-quick-onset','cn-risk-quick-state','cn-risk-quick-steps'
 ])assert.equal(id(html,marker),1,'missing or duplicate source-bound risk field '+marker);
 const runtime=await read('./root-compass-pro.mjs');
 const upstream=await read('../vnext-live/compass-pro-readback.mjs');
 assert.match(upstream,/view\?\.compass\?\.permit_path_live_gates!==true/);
 assert.match(upstream,/official\?\.data_status!=='OK'/);
 assert.match(upstream,/view\.compass\.compass_id!==official\.compass_id/);
 assert.match(upstream,/official\.weekly_context\?\.status!=='ALIGNED'/);
 assert.match(runtime,/copy\?\.action_authority===false/);
 assert.match(runtime,/copy\?\.risk_state===p\?\.pullback_risk_state/);
 assert.match(runtime,/const protectionReadback=renderProductExperience\(view,feeds,lang\)/);
 assert.match(runtime,/renderRiskQuick\(protectionReadback\)/);
 assert.match(runtime,/stage\?pro\.guidance/);
 assert.match(runtime,/surface\.dataset\.current=stage\?'true':'false'/);
 assert.match(runtime,/const stage=pro\.severity===null\?null/);
 assert.match(runtime,/if\(!stage\)\{copy\.dataset\.current='false';copy\.dataset\.prior='false';copy\.removeAttribute\('aria-current'\);\}/);
 assert.equal(id(html,'cn-forward-path-rows'),1);
 assert.match(runtime,/renderHorizonRows\(host,forwardPathRows\(matrix,\{longReading,lang\}\),lang\)/);
 assert.doesNotMatch(runtime,/const\s+pullbackThreshold\s*=/);
 assert.doesNotMatch(html,/eventProbability\s*:\s*\d/);
 const css=await read('./premium-tabs.css');
 assert.match(css,/\.cn-risk-quick \.cn-risk-quick-guidance/);
 assert.match(css,/@media\(max-width:540px\)/);
});


test('owner Kompas reading: four sourced horizons, minimal glossary and no competing action owner',async()=>{
 const html=buildUnifiedRootHtml(original,pro);
 for(const id of [
  'cn-reader-title','cn-reader-analysis','cn-reader-direction','cn-reader-posture',
  'cn-reader-source','cn-reader-lens-note','cn-reader-glossary-title'
 ])assert.equal((html.match(new RegExp('id="'+id+'"','g'))||[]).length,1,id);
 for(const {id} of VIEWS)assert.match(html,new RegExp('data-cn-reader-horizon="'+id+'"'));
 for(const lens of ['swing','hodl'])assert.match(html,new RegExp('data-cn-reader-lens="'+lens+'"'));
 assert.equal((html.match(/class="cn-reader-glossary"/g)||[]).length,1);
 for(let i=1;i<=5;i++){
  assert.match(html,new RegExp('id="cn-reader-term-'+i+'"'));
  assert.match(html,new RegExp('id="cn-reader-definition-'+i+'"'));
 }
 assert.ok(html.indexOf('cn-risk-quick')<html.indexOf('class="cn-reader"'));
 assert.ok(html.indexOf('class="cn-reader"')<html.indexOf('class="cn-pro-more"'));
 assert.equal((html.match(/id="premium-now-action"/g)||[]).length,1);
 const runtime=await read('./root-compass-pro.mjs');
 assert.match(runtime,/readHorizon\(/);
 assert.match(runtime,/renderReader\(\)/);
 assert.match(runtime,/selectedReaderHorizon/);
 assert.match(runtime,/selectedReaderLens/);
 assert.match(runtime,/SOURCE_RECHECK_MS=5\*60\*1000/);
 const src=await read('./compass-reader.mjs');
 assert.doesNotMatch(src,/fetch\(|Math\.random|expected_close|market\.price|apiKey|sell_assessment|risk_stage/);
 const css=await read('./premium-tabs.css');
 assert.match(css,/\.cn-reader-periods\{/);
 assert.match(css,/grid-template-columns:repeat\(4,minmax\(0,1fr\)\)/);
 assert.match(css,/min-height:44px/);
});

test('source-only Kompas interpretation: precise translations, stale abstention, no invented action',()=>{
 const now=Date.parse('2026-10-30T08:00:00Z');
 const view={compass:{state:'FRESH',permit_path_live_gates:true,compass_id:'CMP-TEST'},
  weekly:{forecast_week:'2026-W44'}};
 const path='MIXED with downside risk: original verified source analysis.';
 const compass={
  contract:'PUBLIC_COMPASS_PROJECTION_v1',data_status:'OK',compass_id:'CMP-TEST',
  issued_at_utc:'2026-10-30T07:19:13Z',
  full_stack:{official_freshness:{valid_until_utc:'2026-10-30T10:00:00Z'}},
  weekly_context:{status:'ALIGNED',forecast_week:'2026-W44'},
  action_now:'HOLD_WAIT',
  horizons:{NEXT_1_3D:{expected_direction:'MIXED',action_posture:'WAIT',
   expected_path:path},NEXT_5_7D:{expected_direction:'MIXED',action_posture:'WAIT',
   expected_path:'Untranslated but published original commentary.'}}
 };
 const latest={presentation_translations:[{en:path,da:'Blandede signaler med risiko for fald.'}]};
 assert.equal(currentCompass({compass,view,now}),true);
 const good=readHorizon({latest,compass,view,now,lang:'da'});
 assert.equal(good.current,true);
 assert.equal(good.direction,'Blandet');
 assert.equal(good.posture,'Afvent');
 assert.equal(good.description,'Blandede signaler med risiko for fald.');
 assert.equal(good.translated,true);
 assert.match(lensContext(good,'swing','da'),/afvent/);
 assert.match(lensContext(good,'hodl','da'),/ikke i sig selv tilladelse/);
 const noTranslation=readHorizon({latest,compass,view,now,lang:'da',id:'NEXT_5_7D'});
 assert.equal(noTranslation.translated,false);
 assert.equal(noTranslation.description,'Untranslated but published original commentary.');
 assert.equal(sourceTranslation('','', 'da').text,'');
 assert.equal(sourceTranslation('MIXED with UNAVAILABLE decision today.',{},'da').text,
   'blandet with ikke fastlagt decision today.');
 const stale=readHorizon({latest,compass,view:{...view,compass:{...view.compass,state:'DEGRADED'}},now,lang:'da'});
 assert.equal(stale.current,false);
 assert.match(stale.description,/Ingen aktuel/);
 assert.match(lensContext(stale,'swing','da'),/gamle eller manglende data/);
 assert.equal(readHorizon({latest,compass,view,now:Date.parse('2026-10-30T10:01:00Z')}).current,false);
 assert.equal(readHorizon({latest,compass:{...compass,data_status:'DEGRADED'},view,now}).current,false);
 assert.equal(readHorizon({latest,compass:{...compass,compass_id:'WRONG'},view,now}).current,false);
 assert.equal(readHorizon({latest,compass:{...compass,weekly_context:{...compass.weekly_context,forecast_week:'2026-W45'}},view,now}).current,false);
 assert.equal(readHorizon({latest,compass:{...compass,issued_at_utc:'2026-11-01T00:00:00Z'},view,now}).current,false);
});


test('Kompas WAIT is a contextual answer with horizon, distinct review window and no invented edge',()=>{
 const now=Date.parse('2026-10-30T09:00:00Z');
 const view={compass:{state:'FRESH',permit_path_live_gates:true,compass_id:'CMP-WAIT'},
  weekly:{forecast_week:'2026-W44',public_issue_number:30,machine_issue_number:31}};
 const latest={presentation_translations:[{
   en:'Watch whether ETH/BTC and breadth recover.',
   da:'Hold øje med, om ETH/BTC og markedsbredden forbedres.'
 }]};
 const compass={
  contract:'PUBLIC_COMPASS_PROJECTION_v1',data_status:'OK',compass_id:'CMP-WAIT',
  issued_at_utc:'2026-10-30T08:30:02Z',action_now:'HOLD_WAIT',
  weekly_context:{status:'ALIGNED',forecast_week:'2026-W44',public_issue_number:30},
  full_stack:{pullback_risk_source:{forecast_week:'2026-W44',public_issue_number:30,machine_issue_number:31,issued_at_utc:'2026-10-26T00:00:00Z',issuer_method:'CN_WEEKLY_MODEL_FIXTURE',machine_package_sha256:'a'.repeat(64),state_basis:'UNSTATED',risk_state:'ELEVATED'},
   official_freshness:{valid_until_utc:'2026-10-30T11:00:00Z'}},
  horizons:{NEXT_1_3D:{expected_direction:'MIXED',action_posture:'WAIT',eta:'24-72h',
    expected_path:'The short-term evidence is mixed and weak.'}},
  // Synthetic positive producer-contract fixture, not a live renewal.
  risk_freshness:{contract:'COMPASS_RISK_FRESHNESS_v1',authority:'DESCRIPTIVE_ONLY_NO_SCORE_RISK_OR_ACTION',
   status:'FRESH',source_freshness_status:'FRESH',displayed_pullback_risk_state:'ELEVATED',
   basis:['EVALUATED_IN_BOUND_WEEKLY_ISSUE'],renewal:{status:'RENEWED',reason:null},
   risk_last_evaluated_at_utc:'2026-10-26T00:00:00Z',
   risk_age_days:4,since:{kind:'RISK_STATE_LAST_EVALUATED_BY_WEEKLY_ISSUER',at_utc:'2026-10-26T00:00:00Z',forecast_week:'2026-W44',public_issue_number:30,issue_number:31},
   inheritance:{state_basis:'UNSTATED',issuer_method:'CN_WEEKLY_MODEL_FIXTURE',
    origin:{status:'RESOLVED',issues_carried:0,forecast_week:'2026-W44',public_issue_number:30,issue_number:31,evaluated_at_utc:'2026-10-26T00:00:00Z',issuer_method:'CN_WEEKLY_MODEL_FIXTURE',machine_package_sha256:'a'.repeat(64),chain_issue_numbers:[31]}}},
  protection_tracker:{
   pullback_risk_state:'ELEVATED',
   public_explanation:{
    contract:'CN_PUBLIC_PROTECTION_COPY_v1',action_authority:false,
    forecast_week:'2026-W44',risk_state:'ELEVATED',
    watch_for:'Watch whether ETH/BTC and breadth recover.'
   }
  }
 };
 const reading=readHorizon({latest,compass,view,lang:'da',now});
 assert.equal(reading.reviewWindow,'24–72h');
 assert.match(explainCurrentAction({latest,compass,view,lang:'da',now}),/1–3 dage: blandede signaler/);
 assert.match(explainCurrentAction({latest,compass,view,lang:'da',now}),/Revurdering: 24–72 timer/);
 assert.match(explainPosture(reading,'da'),/Afvent = signalerne peger begge veje/);
 assert.match(explainPosture(reading,'da'),/Intet nyt køb eller salg er bekræftet/);
 assert.equal(sourceWatch({latest,compass,view,lang:'da',now})?.text,
   'Hold øje med, om ETH/BTC og markedsbredden forbedres.');
 assert.equal(sourceWatch({latest:{},compass,view,lang:'da',now}),null);
 assert.equal(sourceWatch({latest:{},compass,view,lang:'en',now})?.text,'Watch whether ETH/BTC and breadth recover.');
 assert.equal(sourceWatch({latest,compass:{...compass,full_stack:{...compass.full_stack,truth_banner:{inherited:true}}},view,lang:'da',now}),null);
 assert.match(explainPosture(reading,'en'),/Wait = evidence points both ways/);
 const down={...compass,horizons:{NEXT_1_3D:{
   ...compass.horizons.NEXT_1_3D,expected_direction:'DOWN'}}};
 assert.match(explainPosture(readHorizon({latest,compass:down,view,now})),/ikke et selvstændigt salgssignal/);
 assert.match(explainCurrentAction({latest,compass:down,view,now}),/intet selvstændigt salgssignal/);
 const up={...compass,horizons:{NEXT_1_3D:{
   ...compass.horizons.NEXT_1_3D,expected_direction:'UP'}}};
 assert.match(explainCurrentAction({latest,compass:up,view,now}),/intet nyt køb/);
 const unscoped={...compass,horizons:{NEXT_1_3D:{
   ...compass.horizons.NEXT_1_3D,eta:'2026-11-02T20:00:00Z'}}};
 assert.doesNotMatch(explainCurrentAction({latest,compass:unscoped,view,now}),/Revurdering/);
 const expired=Date.parse('2026-10-30T11:01:00Z');
 assert.match(explainCurrentAction({latest,compass,view,now:expired}),/Ingen gyldige aktuelle data/);
 assert.equal(sourceWatch({latest,compass,view,now:expired}),null);
 assert.equal(explainCurrentAction({latest,compass:{...compass,action_now:'BUY'},view,now}),null);
 assert.equal(sourceWatch({latest,compass:{...compass,protection_tracker:{
   ...compass.protection_tracker,public_explanation:{
   ...compass.protection_tracker.public_explanation,action_authority:true}}},view,now}),null);
});

test('source-bound interpretation is attached to original verdict without adding market authority',async()=>{
 const html=buildUnifiedRootHtml(original,pro);
 for(const id of ['premium-action-meaning','cn-reader-why','cn-reader-watch'])
  assert.equal((html.match(new RegExp('id="'+id+'"','g'))||[]).length,1,id);
 const runtime=await read('./root-compass-pro.mjs');
 assert.match(runtime,/explainCurrentAction\(/);
 assert.match(runtime,/set\('premium-action-meaning',adaptive\)/);
 assert.match(runtime,/explainPosture\(/);
 assert.match(runtime,/sourceWatch\(/);
 const reader=await read('./compass-reader.mjs');
 assert.doesNotMatch(reader,/fetch\(|Math\.random|apiKey|portfolio_execution/);
 assert.match(reader,/No new buy or sell is confirmed/);
 const css=await read('./premium-tabs.css');
 assert.match(css,/\.cn-reader-outlook \.cn-reader-why/);
});


test('visible Kompas product v3 has 12h observation, three sourced horizon cards, pullback rail and class summary in that order',async()=>{
 const html=buildUnifiedRootHtml(original,pro);
 const markers=[
  'id="premium-now-action"','id="premium-now-direction"','id="cn-horizon-13"',
  'id="cn-overview-heading"','data-cn-overview="d13"',
  'data-cn-overview="d57"','data-cn-overview="w23"',
  'id="cn-risk-quick-steps"','id="cn-risk-quick-brief"',
  'id="cn-rotation-classes"','id="cn-position-terms"','id="cn-reader-title"'
 ];
 for(const marker of markers)assert.equal((html.match(new RegExp(marker,'g'))||[]).length,1,marker);
 const positions=markers.map(x=>html.indexOf(x));
 for(let i=1;i<positions.length;i++)assert.ok(positions[i]>positions[i-1],
  'OUT_OF_ORDER '+markers[i-1]+' -> '+markers[i]);
 assert.match(html,/<details class="cn-risk-more">/);
 assert.match(html,/<details class="cn-reader-expand">/);
 assert.match(html,/<details class="cn-position-guide">/);
 assert.doesNotMatch(html,/<details class="cn-risk-more" open/);
 assert.doesNotMatch(html,/<details class="cn-reader-expand" open/);
 const runtime=await read('./root-compass-pro.mjs');
 assert.match(runtime,/renderOverview\(\)/);
 assert.match(runtime,/readRotation\(/);
 assert.match(runtime,/publicOverview\(/);
 assert.match(runtime,/cn-overview-'\+key\+'-balance/);
 const css=await read('./premium-tabs.css');
 assert.match(css,/\.cn-overview-cards/);
 assert.match(css,/\.cn-rotation-classes/);
 assert.match(css,/\.cn-risk-more/);
 assert.match(css,/\.cn-position-guide/);
});

test('official horizon evidence and capital ladder remain source-bound, not probabilities or invented 24h paths',()=>{
 const now=Date.parse('2026-10-30T09:00:00Z');
 const view={compass:{state:'FRESH',permit_path_live_gates:true,compass_id:'CID'},
  weekly:{forecast_week:'2026-W44'}};
 const horizons={
 NEXT_12H:{expected_direction:'DOWN',action_posture:'HOLD',expected_path:'Current market observation, not a forward price call.'},
 NEXT_1_3D:{expected_direction:'MIXED',action_posture:'WAIT',expected_path:'Mixed early readings are conflicting.'},
 NEXT_5_7D:{expected_direction:'DOWN',action_posture:'WAIT',expected_path:'Source issued bearish weekly context.'},
 NEXT_2_3W:{expected_direction:'UP',action_posture:'WAIT',expected_path:'Source issued rising longer context.'}
 };
 const balance={
  contract:'OFFICIAL_COMPASS_BULL_BEAR_DISPLAY_v1',
  owner:'OFFICIAL_COMPASS',resolution:'COARSE_CATEGORICAL_DIRECTION',
  authority:{probability_model:false,site_synthesis_allowed:false},
  horizons:{'1_3d':{status:'OK',bull:5,bear:5},
   '5_7d':{status:'OK',bull:2,bear:8},
   '2_3w':{status:'OK',bull:7,bear:3}}
 };
 const segments=[
 ['BTC','HOLD'],['ETH','HOLD'],['LARGE_CAPS','WAIT'],
 ['MID_CAPS','WAIT'],['SMALL_CAPS','WAIT'],['MICROCAPS','HARD_WAIT'],
 ['MEMES','UNAVAILABLE']
 ];
 const compass={
  compass_id:'CID',contract:'PUBLIC_COMPASS_PROJECTION_v1',
  data_status:'OK',issued_at_utc:'2026-10-30T08:00:00Z',
  full_stack:{official_freshness:{valid_until_utc:'2026-10-30T10:00:00Z'}},
  weekly_context:{status:'ALIGNED',forecast_week:'2026-W44'},
  market_now:{directional_state:'DOWN'},horizons,
  bull_bear_scale:balance,
  capitalization_ladder:segments.map(([segment,action])=>({segment,action,status:action}))
 };
 const source=publicOverview({compass,latest:{},view,now,lang:'da'});
 assert.equal(source.valid,true);
 assert.deepEqual(source.observed12,{arrow:'↘',text:'Faldende',source:'DOWN'});
 assert.deepEqual(source.cards.map(x=>x.arrow),['↗/↘','↘','↗']);
 assert.deepEqual(source.cards.map(x=>x.evidence),[
   {bull:5,bear:5},{bull:2,bear:8},{bull:7,bear:3}
 ]);
 assert.deepEqual(source.cards.map(x=>x.position),['Afvent','Afvent','Afvent']);
 assert.equal(source.cards[1].summary.text,'Source issued bearish weekly context.');
 assert.equal(directionVisual('MIXED','da').text,'Blandet');
 assert.equal(directionVisual('NOT_A_REAL_DIRECTION','da').arrow,'?');
 // An official NO_EDGE stance stays typed, never collapses into 'Ingen aktuel vurdering' (#2151 site follow-up).
 assert.equal(directionVisual('NO_EDGE','da').text,'Ingen klar fordel');
 assert.equal(directionVisual('NO_EDGE','en').text,'No clear edge');
 assert.equal(directionVisual('NO_EDGE','da').source,'NO_EDGE');
 assert.notEqual(directionVisual('NO_EDGE','da').arrow,'?');
 // NO_EDGE is shown only for a valid compass that issues it; missing, expired or invalid data stays 'no reading'.
 const withNoEdge={...compass,horizons:{...compass.horizons,NEXT_2_3W:{...compass.horizons.NEXT_2_3W,expected_direction:'NO_EDGE'}}};
 const shown=publicOverview({compass:withNoEdge,latest:{},view,now,lang:'da'}).cards[2];
 assert.deepEqual([shown.arrow,shown.direction,shown.sourceDirection],['–','Ingen klar fordel','NO_EDGE']);
 const absent={...compass,horizons:{...compass.horizons,NEXT_2_3W:undefined}};
 const gone=publicOverview({compass:absent,latest:{},view,now,lang:'da'}).cards[2];
 assert.deepEqual([gone.arrow,gone.direction,gone.sourceDirection],['?','Ingen aktuel vurdering','UNAVAILABLE']);
 const expired=publicOverview({compass:withNoEdge,latest:{},view,now:Date.parse('2099-01-01T00:00:00Z'),lang:'da'});
 assert.equal(expired.valid,false);
 assert.deepEqual(expired.cards.map(x=>[x.arrow,x.sourceDirection]),[['?','UNAVAILABLE'],['?','UNAVAILABLE'],['?','UNAVAILABLE']]);
 const rot=readRotation({compass,view,now,lang:'da'});
 assert.equal(rot.valid,true);
 assert.deepEqual(rot.rows.map(x=>x.sourceAction),segments.map(x=>x[1]));
 assert.equal(rot.rows[0].stance,'Behold eksisterende');
 assert.equal(rot.rows[5].stance,'Skærpet afvent');
 assert.equal(rot.rows[6].stance,'Ingen kildevurdering');
 assert.equal(POSITION_GUIDE.length,8);
 const badEvidence={...compass,bull_bear_scale:{...balance,authority:{...balance.authority,probability_model:true}}};
 assert.equal(publicOverview({compass:badEvidence,view,now}).cards[0].evidence,null);
 const fakeRatio={...compass,bull_bear_scale:{...balance,horizons:{...balance.horizons,'1_3d':{status:'OK',bull:8,bear:7}}}};
 assert.equal(publicOverview({compass:fakeRatio,view,now}).cards[0].evidence,null);
 const misaligned={...compass,weekly_context:{status:'ALIGNED',forecast_week:'2026-W45'}};
 assert.equal(publicOverview({compass:misaligned,view,now}).valid,false);
 assert.equal(readRotation({compass:misaligned,view,now}).valid,false);
 assert.equal(publicOverview({compass,view,now:Date.parse('2026-10-30T10:01:00Z')}).valid,false);
 const duplicate={...compass,capitalization_ladder:[...compass.capitalization_ladder,segments[0]]};
 assert.equal(readRotation({compass:duplicate,view,now}).valid,false);
 // Progression from WAIT to HOLD is NOT part of the public dictionary or engine.
 assert.ok(!Object.keys(horizons).includes('NEXT_24H'));
 assert.doesNotMatch((awaitedPositionDescription()),/WAIT.*=>.*HOLD/);
 function awaitedPositionDescription(){return POSITION_GUIDE.map(p=>p.slice(0,3).join(' ')).join(' | ')}
});


test('latest observation vs 1–3d sourced contrast refuses to invent 12h/24h trajectory',async()=>{
 const now=Date.parse('2026-10-30T21:20:00Z');
 const view={compass:{state:'FRESH',permit_path_live_gates:true,compass_id:'CID-REAL'},
  weekly:{forecast_week:'2026-W44'}};
 const compass={
  contract:'PUBLIC_COMPASS_PROJECTION_v1',compass_id:'CID-REAL',
  issued_at_utc:'2026-10-30T21:18:55Z',data_status:'OK',
  full_stack:{official_freshness:{valid_until_utc:'2026-10-30T23:30:00Z'}},
  weekly_context:{status:'ALIGNED',forecast_week:'2026-W44'},
  market_now:{new_price_observation:true,
   market_observation_open_utc:'2026-10-30T20:00:00Z',
   predecessor_market_observation_open_utc:'2026-10-30T19:00:00Z',
   directional_state:'BULLISH'},
  horizons:{NEXT_1_3D:{expected_direction:'DOWN'}}
 };
 const measure=(overrides={})=>shortVsForward({compass:{...compass,...overrides},view,now,lang:'da'});
 const opposite=measure();
 assert.equal(opposite.state,'CONTRAST_UP_DOWN');
 assert.equal(opposite.sourceBound,true);
 assert.match(opposite.text,/Styrke i seneste måling/);
 assert.match(opposite.text,/ikke bekræftet/);
 assert.doesNotMatch(opposite.text,/24.timersprognose|sikker|BUY|SELL/);
 assert.equal(measure({horizons:{NEXT_1_3D:{expected_direction:'MIXED'}}}).state,
  'CURRENT_STRENGTH_FORWARD_MIXED');
 assert.equal(measure({horizons:{NEXT_1_3D:{expected_direction:'UP'}}}).state,
  'DIRECTION_ALIGNED_UP');
 assert.equal(measure({market_now:{...compass.market_now,directional_state:'BEARISH'},
  horizons:{NEXT_1_3D:{expected_direction:'UP'}}}).state,'CONTRAST_DOWN_UP');
 assert.equal(measure({market_now:{...compass.market_now,directional_state:'MIXED'},
  horizons:{NEXT_1_3D:{expected_direction:'MIXED'}}}).state,'MIXED_OR_UNRESOLVED');
 assert.equal(measure({market_now:{...compass.market_now,directional_state:'UNCHANGED_NO_NEW_OBSERVATION',
  new_price_observation:false,
  predecessor_market_observation_open_utc:'2026-10-30T20:00:00Z'},
  horizons:{NEXT_1_3D:{expected_direction:'DOWN'}}}).state,'NO_NEW_PRICE_OBSERVATION');
 assert.equal(measure({market_now:{...compass.market_now,
  predecessor_market_observation_open_utc:'2026-10-30T20:00:00Z'}}).state,'NO_NEW_PRICE_OBSERVATION');
 assert.equal(measure({horizons:{NEXT_1_3D:{expected_direction:'UNAVAILABLE'}}}).state,
  'NO_COMPARABLE_DIRECTIONS');
 assert.equal(shortVsForward({compass,view:{...view,compass:{...view.compass,state:'STALE'}},now}).state,
  'SOURCE_INVALID');
 assert.equal(observedMarketClock({compass,now}).state,'FRESH_OBSERVATION');
 // Public Hourly→Pages requires at most 90m since last completed 1h candle.
 // Official projection validity can remain OK even when that candle is old.
 const at89=Date.parse('2026-10-30T22:29:00Z');
 const at90=Date.parse('2026-10-30T22:30:00Z');
 const at91=Date.parse('2026-10-30T22:31:00Z');
 assert.equal(observedMarketClock({compass,now:at89}).state,'FRESH_OBSERVATION');
 assert.equal(observedMarketClock({compass,now:at90}).state,'FRESH_OBSERVATION');
 assert.equal(observedMarketClock({compass,now:at91}).state,'OBSERVATION_DELAYED');
 assert.equal(shortVsForward({compass,view,now:at89}).state,'CONTRAST_UP_DOWN');
 const delayed=shortVsForward({compass,view,now:at91});
 assert.equal(delayed.state,'OBSERVATION_DELAYED');
 assert.equal(delayed.sourceBound,false);
 assert.match(delayed.text,/over 90 minutter gammel/);
 assert.equal(observedMarketClock({compass,now:Date.parse('2026-10-30T20:59:59Z')}).state,
  'OBSERVATION_CLOCK_INVALID');
 const badClock={...compass,market_now:{...compass.market_now,
  market_observation_open_utc:'2026-10-30T20:30:00Z'}};
 assert.equal(observedMarketClock({compass:badClock,now}).state,'OBSERVATION_CLOCK_INVALID');
 assert.equal(shortVsForward({compass:badClock,view,now}).state,'OBSERVATION_CLOCK_INVALID');
 const missingPrev={...compass,market_now:{...compass.market_now,
  predecessor_market_observation_open_utc:null}};
 assert.equal(observedMarketClock({compass:missingPrev,now}).state,
  'NO_NEW_PRICE_OBSERVATION');
 const sameClock={...compass,market_now:{...compass.market_now,
  predecessor_market_observation_open_utc:'2026-10-30T20:00:00Z'}};
 assert.equal(observedMarketClock({compass:sameClock,now}).state,'NO_NEW_PRICE_OBSERVATION');
 const noFlag={...compass,market_now:{...compass.market_now,
  new_price_observation:undefined}};
 assert.equal(observedMarketClock({compass:noFlag,now}).state,'NO_NEW_PRICE_OBSERVATION');
 // The separate official 1–3 day estimate remains source issued unchanged.
 assert.equal(publicOverview({latest:{},compass,view,now:at91}).cards[0].sourceDirection,
  'DOWN');
 const runtimeClock=await read('./root-compass-pro.mjs');
 assert.match(runtimeClock,/observedMarketClock\(\{compass:feeds\.compass\}\)/);
 assert.match(runtimeClock,/OBSERVATION_DELAYED/);
 assert.equal(shortVsForward({compass,view,now:Date.parse('2026-10-30T23:31:00Z')}).state,
  'SOURCE_INVALID');
 assert.equal(shortVsForward({compass:{...compass,weekly_context:{...compass.weekly_context,
  forecast_week:'2026-W45'}},view,now}).state,'SOURCE_INVALID');
 assert.match(shortVsForward({compass,view,lang:'en',now}).text,/latest observation/);
 const runtime=await read('./root-compass-pro.mjs');
 assert.match(runtime,/shortVsForward\(/);
 assert.match(runtime,/Now · latest observed price move/);
 assert.match(runtime,/Nu · seneste prisbevægelse/);
 assert.doesNotMatch(runtime,/Seneste 12 timer · målt retning/);
});


test('200 percent reflow keeps approved Graph B geometry, full source meaning and navigable tabs',async()=>{
 const [css,tabs,graphSource]=await Promise.all([
  read('./premium-overhaul.css'),read('./premium-tabs.mjs'),
  read('./graph-b/source-graph-b.mjs')
 ]);
 assert.match(css,/QUIET PRECISION · 200% ZOOM REFLOW/);
 assert.match(css,/@media\(max-width:320px\)/);
 assert.match(css,/\.premium-next\.premium-home #variant-panel \.instrument-header\{/);
 assert.match(css,/\.premium-next\.premium-home #variant-panel \.plot-shell #chart\{/);
 assert.match(css,/\.premium-next\.premium-home #variant-panel \.chart-price-axis\{/);
 assert.match(css,/\.premium-next\.premium-home \.cn-horizon-card p\{/);
 assert.match(css,/-webkit-line-clamp:unset!important/);
 assert.match(css,/\.premium-next\.premium-home #official-path-view \.cn-alt-milestone\{/);
 assert.match(css,/\.premium-next\.premium-home \.premium-entry-navigation::-webkit-scrollbar\{/);
 assert.match(tabs,/const revealSelected = link =>/);
 assert.match(tabs,/nav\.scrollWidth <= nav\.clientWidth \+ 1/);
 assert.match(tabs,/nav\.scrollLeft [+-]=/);
 assert.match(tabs,/revealSelected\(selected\.link\)/);
 // Navigation stays a read-only projection and source Graph B remains intact.
 assert.doesNotMatch(tabs,/fetch\(|Math\.sin|expected_close|forecast_low|probability/);
 assert.match(graphSource,/attr\('forecast','d',''\)/);
 assert.match(graphSource,/attr\('actual','d'/);
 const markup=buildUnifiedRootHtml(original,pro);
 for(const name of ['chart','forecast','actual','compass-pro','official-path-view'])
  assert.equal(id(markup,name),1);
});

test('SOURCE expiry is labelled only for the exact original matched issuer, never a live action',async()=>{
 const now=Date.parse('2026-11-01T13:05:00Z');
 const view={compass:{state:'EXPIRED',permit_path_live_gates:false,compass_id:'CMP-EXPIRED'},
   weekly:{forecast_week:'2026-W44'}};
 const compass={
  contract:'PUBLIC_COMPASS_PROJECTION_v1',data_status:'OK',compass_id:'CMP-EXPIRED',
  issued_at_utc:'2026-11-01T11:31:36Z',
  weekly_context:{status:'ALIGNED',forecast_week:'2026-W44'},
  full_stack:{official_freshness:{valid_until_utc:'2026-11-01T12:00:00Z'}}
 };
 assert.equal(expiredOfficial({compass,view,now}),true);
 assert.equal(currentCompass({compass,view,now}),false);
 assert.equal(readHorizon({latest:{},compass,view,now}).current,false);
 assert.equal(expiredOfficial({compass,view,now:Date.parse('2026-11-01T11:50:00Z')}),false);
 assert.equal(expiredOfficial({compass:{...compass,data_status:'DEGRADED'},view,now}),false);
 assert.equal(expiredOfficial({compass:{...compass,compass_id:'FORGED'},view,now}),false);
 assert.equal(expiredOfficial({compass:{...compass,weekly_context:{...compass.weekly_context,forecast_week:'2026-W45'}},view,now}),false);
 assert.equal(expiredOfficial({compass:{...compass,issued_at_utc:'2026-11-01T12:01:00Z'},view,now}),false);
 assert.equal(expiredOfficial({compass:{...compass,full_stack:{official_freshness:{valid_until_utc:'WRONG'}}},view,now}),false);
 const runtime=await read('./root-compass-pro.mjs');
 assert.match(runtime,/expiredOfficial\(\{compass:feeds\?\.compass,view\}\)/);
 assert.match(runtime,/sourceState=fresh\?'FRESH':expired\?'EXPIRED':'UNAVAILABLE'/);
 assert.match(runtime,/Seneste Kompas-vurdering udløb/);
 assert.match(runtime,/Ingen aktuel handling/);
 assert.match(runtime,/Europe\/Copenhagen/);
});

test('source-trace status and research horizon use the original owner, never a fake Official direction',async()=>{
 assert.equal(displayLongDirection({owner:'STRATEGIC_RESEARCH',direction:'UP'},'da'),'— (ikke-bindende research)');
 assert.equal(displayLongDirection({owner:'CYCLE_NAVIGATOR_WEEKLY',direction:'MIXED'},'da'),'Blandet');
 assert.equal(displayLongDirection({owner:'CYCLE_NAVIGATOR_STRATEGIC_CONTEXT',direction:'UNCLEAR'},'da'),'Uafklaret');
 assert.equal(displayLongDirection({owner:'STRATEGIC_RESEARCH',direction:'MIXED'},'en'),'— (nonbinding research)');
 assert.equal(displayPublicStatus('UNAVAILABLE','da'),'Utilgængelig');
 assert.equal(displayPublicStatus('UNAVAILABLE_API_CONTRACT','da'),'API-analyse ikke tilgængelig');
 assert.equal(displayPublicStatus('INVALID_SOURCE_ENUM','da'),'Ukendt kildestatus');
 const root=await read('./root-compass-pro.mjs');
 assert.match(root,/displayLongDirection\(item,lang\)/);
 assert.match(root,/displaySourceRow\(item,lang\)/);
 assert.doesNotMatch(root,/row\('long-horizon-body',\[periods\[item.id\]\|\|safe\(item.id\),safe\(item.direction\),owner\]\)/);
});

test('directional vector icons preserve source states and all legacy textContent',async()=>{
 const sources=['UP','BULLISH','DOWN','BEARISH','MIXED','SIDEWAYS','NEUTRAL',
  'LEAN_BULLISH','LEAN_BEARISH','UNAVAILABLE','WAIT','SELL','UNKNOWN'];
 assert.deepEqual(sources.map(vectorKind),[
  'up','up','down','down','mixed','flat','flat','lean-up','lean-down','missing',
  null,null,null
 ]);
 // Tiny DOM stub exercises the actual no-HTML-injection rendering helpers.
 // The vector is always aria-hidden. There is no way to issue a signal here.
 class El {
  constructor(tag){this.tagName=tag;this.attributes={};this.dataset={};
   this.children=[];this._text='';this.className='';
   this.classList={add:x=>{this.className+=' '+x}};
  }
  get textContent(){return this._text+this.children.map(x=>x.textContent??'').join('')}
  set textContent(v){this._text=String(v);this.children=[]}
  setAttribute(k,v){this.attributes[k]=v}
  append(...children){this.children.push(...children)}
  replaceChildren(...children){this._text='';this.children=children}
 }
 const doc={createElement:tag=>new El(tag),createElementNS:(_ns,tag)=>new El(tag)};
 const legacy=new El('span');legacy.textContent='↗/↘';
 assert.equal(enhanceLegacyArrow(doc,legacy,'MIXED'),true);
 assert.equal(legacy.textContent,'↗/↘');
 assert.equal(legacy.children[0].attributes['aria-hidden'],'true');
 assert.equal(legacy.children[0].tagName,'svg');
 assert.equal(legacy.children[0].children.length,4);
 const firstFold=new El('strong');firstFold.textContent='↗/↘ Blandet';
 assert.equal(enhanceLegacyLabel(doc,firstFold,'MIXED','↗/↘'),true);
 assert.equal(firstFold.textContent,'↗/↘ Blandet');
 assert.equal(firstFold.children[0].attributes['aria-hidden'],'true');
 assert.equal(firstFold.children[1].attributes['aria-hidden'],'true');
 assert.equal(firstFold.children[1].dataset.directionMark,'mixed');
 assert.equal(firstFold.children[2].textContent,'Blandet');
 const bullish=new El('strong');bullish.textContent='Stigende';
 assert.equal(enhanceLegacyLabel(doc,bullish,'BULLISH','?'),true);
 assert.equal(bullish.textContent,'Stigende');
 assert.equal(bullish.children[1].dataset.directionMark,'up');
 const missing=new El('span');missing.textContent='?';
 assert.equal(enhanceLegacyArrow(doc,missing,'UNAVAILABLE'),true);
 assert.equal(missing.textContent,'?');
 assert.equal(missing.dataset.directionMark,'missing');
 const forbidden=new El('strong');forbidden.textContent='SELL';
 assert.equal(enhanceLegacyLabel(doc,forbidden,'SELL','?'),false);
 assert.equal(forbidden.textContent,'SELL');
 const [css,runtime,graph]=await Promise.all([
  read('./premium-tabs.css'),read('./root-compass-pro.mjs'),
  read('./graph-b/source-graph-b.mjs')
 ]);
 assert.match(css,/CN DIRECTIONAL VECTOR v1/);
 assert.match(css,/cn-direction-legacy/);
 assert.match(runtime,/enhanceLegacyArrow\(document/);
 assert.match(runtime,/if\(eligible\)enhanceLegacyLabel\(document/);
 assert.doesNotMatch(graph,/direction-mark/);
 const html=buildUnifiedRootHtml(original,pro);
 for(const name of ['premium-now-direction','cn-horizon-13',
  'cn-overview-d13-arrow','cn-overview-d57-arrow','cn-overview-w23-arrow',
  'chart','forecast','actual'])assert.equal(id(html,name),1);
});


test('SITE Graph History link is rendered separately from the exact original Graph B markup',async()=>{
 const html=buildUnifiedRootHtml(original,pro);
 const history=await read('../graph-history/index.html');
 const originalB=original.slice(original.indexOf('<section id="variant-panel"'),
   original.indexOf('<section id="proof-explorer"'));
 assert.ok(html.includes(originalB.trim().replace(/<\/section>\s*$/,'').trim()),
  'original B must remain byte-identical');
 assert.equal(id(html,'cn-graph-history-link'),0,'new route belongs to DOM presentation only');
 assert.match(history,/CN_GRAPH_HISTORY_TIMELINE_v1/);
 assert.match(history,/data\/graph-history\/timeline\.json/);
 const tabs=await read('./premium-tabs.mjs');
 const css=await read('./premium-tabs.css');
 assert.match(tabs,/graphPanel\.append\(entry\)/);
 assert.match(tabs,/link\.href='\/Investering-Framework-Archive-v1\/graph-history\/'/);
 assert.match(tabs,/Fra uge 45 \(2026\)/);
 assert.match(tabs,/Graph history/);
 assert.match(css,/\.cn-tabbed-ui \.cn-graph-history-entry a/);
 assert.match(css,/min-height:44px/);
 assert.equal((html.match(/data-premium-nav="graph"/g)||[]).length,1);
 assert.doesNotMatch(tabs,/Math\.sin|forecast_low|forecast_high|fetch\(|probability|probabilit/);
});


test('Kompas v2 14-horizon status is subordinate and cannot overwrite Graph B',async()=>{
 const html=buildUnifiedRootHtml(original,pro);
 assert.equal(id(html,'cn-horizon-status-rows'),1);
 assert.equal(id(html,'cn-horizon-status-heading'),1);
 assert.equal(id(html,'cn-horizon-status-caption'),1);
 assert.equal(id(html,'cn-horizon-status-note'),1);
 assert.ok(html.indexOf('id="cn-reader-title"')<html.indexOf('id="cn-horizon-status-rows"'));
 assert.ok(html.indexOf('id="cn-horizon-status-rows"')<html.indexOf('id="variant-panel"'));
 assert.equal(id(html,'variant-panel'),1);
 const runtime=await read('./root-compass-pro.mjs');
 const css=await read('./premium-tabs.css');
 assert.match(runtime,/import \{forwardPathRows,kompasHorizonStatusRows\}/);
 assert.match(runtime,/renderHorizonStatus\(\)/);
 assert.match(runtime,/host\.replaceChildren\(fragment\)/);
 assert.match(css,/cn-horizon-status-rows/);
 assert.match(css,/@media\(max-width:760px\)/);
 assert.doesNotMatch(runtime,/const forecast\s*=\s*\[/);
});

test('one source summary explains Official validity separately from measured price basis',async()=>{
 const html=buildUnifiedRootHtml(original,pro);
 for(const name of ['cn-source-headline','cn-source-context',
  'cn-source-explanation','cn-source-technical-label','pro-source-status'])
  assert.equal(id(html,name),1,'expected one source explanation: '+name);
 assert.equal(id(html,'cn-clock-official'),0);
 assert.equal(id(html,'cn-clock-market'),0);
 assert.ok(html.indexOf('id="cn-source-headline"')<html.indexOf('id="variant-panel"'));
 assert.equal(id(html,'variant-panel'),1);
 const runtime=await read('./root-compass-pro.mjs');
 const css=await read('./premium-tabs.css');
 assert.match(runtime,/kompasSourceClockReadback/);
 assert.match(runtime,/renderSourceClocks\(\)/);
 assert.match(runtime,/strategic=forwardOutlook\(/);
 assert.match(css,/\.cn-source-summary/);
 assert.doesNotMatch(css,/\.cn-source-clocks\s*\{/);
});

test('Cycle source semantics keep archived references separate from actual phase',async()=>{
 const html=buildUnifiedRootHtml(original,pro);
 for(const idName of ['cn-cycle-health','cn-cycle-meaning','cn-cycle-reason'])
  assert.equal(id(html,idName),1,'missing source evidence: '+idName);
 assert.ok(html.indexOf('id="cn-cycle-health"')<html.indexOf('id="premium-path-now"'));
 assert.equal(id(html,'premium-path-rail'),1);
 assert.equal(id(html,'premium-rotation'),1);
 assert.equal(id(html,'variant-panel'),1);
 const runtime=await read('./root-compass-pro.mjs');
 const css=await read('./premium-overhaul.css');
 assert.match(runtime,/cycleSourceReadback/);
 assert.match(runtime,/renderCycleSource\(\)/);
 assert.match(runtime,/dataset\.referenceKind/);
 assert.match(css,/\.cn-cycle-truth/);
 assert.match(css,/data-reference-kind="NO_VERIFIED_PHASE"/);
 assert.doesNotMatch(runtime,/new Promise\(.*forecast/);
});

// The original B remains unchanged. Its tab now ends with the existing
// immutable Graph History renderer, not an invented second chart model.
test('weekly forecast tab embeds History at its end with one detailed route',async()=>{
 const runtime=await read('./premium-tabs.mjs');
 const css=await read('./premium-tabs.css');
 const history=await read('../graph-history/index.html');
 assert.match(runtime,/graphPanel\.append\(entry\)/);
 assert.match(runtime,/createElement\('iframe'\)/);
 assert.match(runtime,/graph-history\/\?embed=1/);
 assert.match(runtime,/Se detaljeret grafhistorik/);
 assert.match(css,/#cn-graph-history-preview/);
 assert.match(history,/URLSearchParams\(location\.search\)/);
 assert.match(history,/Faktisk timekurs/);
 assert.match(history,/Ugegrænser/);
 assert.equal((runtime.match(/createElement\('iframe'\)/g)||[]).length,1);
});

test('first fold shows official source clock and individual date origins',async()=>{
 const html=buildUnifiedRootHtml(original,pro);
 assert.equal(id(html,'cn-overview-asof'),1);
 for(const key of ['d13','d57','w23'])assert.equal(id(html,'cn-overview-'+key+'-window'),1);
 assert.match(html,/Aktuelt momentum/);
 const js=await read('./root-compass-pro.mjs');
 assert.match(js,/sourceHorizonClock/);
 assert.match(js,/cn-overview-asof/);
 assert.match(js,/Aktuelt momentum · måling/);
});

test('official horizon clock anchors to issuance, never silently rolls on page refresh',()=>{
 const clock=sourceHorizonClock({issuedAt:'2026-11-13T18:45:00Z',valid:true});
 assert.equal(clock.state,'VERIFIED_SOURCE_TIME');
 assert.match(clock.asOf,/13\. nov/);
 assert.match(clock.windows.d13,/14\. nov/);
 assert.match(clock.windows.d13,/16\. nov/);
 assert.match(clock.windows.d57,/18\. nov/);
 assert.match(clock.windows.d57,/20\. nov/);
 assert.match(clock.windows.w23,/præcise datoer ikke udstedt/);
 for(const source of [
  {issuedAt:'2026-11-13T18:45:00Z',valid:false},
  {issuedAt:'INVALID',valid:true},
  {issuedAt:null,valid:true}
 ]){
  const expired=sourceHorizonClock(source);
  assert.equal(expired.state,'UNAVAILABLE');
  assert.match(expired.windows.d13,/afventer/);
 }
});

test('one model-view cycle map precedes detailed PATH rail',()=>{const html=buildUnifiedRootHtml(original,pro);assert.equal(id(html,'cn-cycle-map'),1);assert.ok(html.indexOf('id="official-path-view"')<html.indexOf('id="cn-cycle-map"'));assert.ok(html.indexOf('id="cn-cycle-map"')<html.indexOf('id="premium-path-rail"'));assert.match(html,/data-contract="CN_WHERE_ARE_WE_MAP_v1"/);});


test('single source participation readback is wired into the actual public cycle card',async()=>{
 const html=buildUnifiedRootHtml(original,pro);
 for(const name of ['cn-map-participation','cn-map-participation-details'])assert.equal(id(html,name),1,name);
 assert.match(html,/id="cn-map-participation" hidden/);
 const runtime=await read('./root-compass-pro.mjs');
 assert.ok(runtime.includes('renderCycleParticipation(document,feeds?.latest,feeds?.compass,{lang})'));
});


test('Official identity cannot be established by matching missing, empty or malformed values',()=>{
 const now=Date.parse('2026-11-26T19:35:00Z');
 const expiredAt=Date.parse('2026-11-26T22:00:00Z');
 const c={contract:'PUBLIC_COMPASS_PROJECTION_v1',data_status:'OK',compass_id:'CMP-20261126-fixture',
  issued_at_utc:'2026-11-26T19:17:53Z',
  weekly_context:{status:'ALIGNED',forecast_week:'2026-W48'},
  full_stack:{official_freshness:{valid_until_utc:'2026-11-26T21:00:00Z'}},
  action_now:'HOLD_WAIT',horizons:{NEXT_1_3D:{expected_direction:'DOWN'}}};
 const v={compass:{state:'FRESH',permit_path_live_gates:true,compass_id:c.compass_id},
  weekly:{forecast_week:'2026-W48'}};
 assert.equal(currentCompass({compass:c,view:v,now}),true);
 assert.equal(expiredOfficial({compass:c,view:v,now:expiredAt}),true);
 assert.equal(currentCompass({compass:c,view:v,now:Date.parse(c.full_stack.official_freshness.valid_until_utc)}),false);
 for(const value of [undefined,null,'',' ',0,123,' CMP-1','CMP-1 ']){
  const compass={...c,compass_id:value},view={...v,compass:{...v.compass,compass_id:value}};
  assert.equal(currentCompass({compass,view,now}),false);
  assert.equal(expiredOfficial({compass,view,now:expiredAt}),false);
  assert.equal(readHorizon({compass,view,now}).current,false);
 }
 for(const value of [undefined,null,'',' ',48,'W48','2026-W00','2026-W54','2026-W8']){
  const compass={...c,weekly_context:{...c.weekly_context,forecast_week:value}},
   view={...v,weekly:{forecast_week:value}};
  assert.equal(currentCompass({compass,view,now}),false);
  assert.equal(expiredOfficial({compass,view,now:expiredAt}),false);
  assert.equal(readHorizon({compass,view,now}).hasDirection,false);
 }
 for(const badNow of [String(now),String(expiredAt),Infinity,NaN,null]){
  assert.equal(currentCompass({compass:c,view:v,now:badNow}),false);
  assert.equal(expiredOfficial({compass:c,view:v,now:badNow}),false);
 }
});

// Root wiring of the two CN site part-2 changes. The modules are unit-tested on their own; these
// pin the call sites in the root runtime so that dropping either one fails a gate.
const fnBody=(source,name)=>{
 const start=source.indexOf('\nfunction '+name+'(');
 assert.ok(start>=0,'ROOT_FUNCTION_MISSING:'+name);
 const end=source.indexOf('\nfunction ',start+1);
 return source.slice(start,end<0?undefined:end);
};
test('root wiring: section 02 follows the PATH runtime through renderCyclePhaseSection inside the real section',async()=>{
 const runtime=await read('./root-compass-pro.mjs');
 assert.match(runtime,/^import \{renderCyclePhaseSection\} from '\.\/cycle-phase-section\.mjs';$/m);
 const body=fnBody(runtime,'renderCycleSource');
 const map=body.indexOf('renderCycleMap(document,'),call=body.indexOf('renderCyclePhaseSection(document,{latest:feeds?.latest,lang});');
 assert.ok(map>=0&&call>map,'SECTION_02_NOT_APPLIED_AFTER_THE_RUNTIME_PAINT');
 // The module finds the section through the rail; both must exist in the shipped root markup.
 const html=buildUnifiedRootHtml(original,pro);
 const section=html.indexOf('class="section path-cycle-section"'),rail=html.indexOf('id="premium-path-rail"');
 assert.ok(section>=0&&rail>section&&html.indexOf('</section>',section)>rail,'RAIL_NOT_INSIDE_PATH_CYCLE_SECTION');
});
test('root wiring: the pullback headline names the last renewal date once the carried assessment is stale',async()=>{
 const body=fnBody(await read('./root-compass-pro.mjs'),'renderRiskQuick');
 assert.match(body,/const since=truth\.renewal\?\.state==='STALE'\?truth\.renewal\.since_label:null;/);
 assert.match(body,/\(since\?\(en\?'— \/ 5 · not updated since '\+since:'— \/ 5 · ikke opdateret siden '\+since\):/);
 assert.ok(body.indexOf('const truth=kompasTruthBanner(')<body.indexOf('const since='),'SINCE_READ_BEFORE_THE_BANNER');
 assert.ok(body.indexOf('const since=')<body.indexOf("set('cn-risk-quick-state'"),'HEADLINE_SET_BEFORE_SINCE');
 assert.match(body,/state\.dataset\.renewal=stage\?'CURRENT':since\?'STALE':inherited\?'NOT_RENEWED':'MISSING';/);
});

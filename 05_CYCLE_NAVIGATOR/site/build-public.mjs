import { boundPublicRiskSource } from './vnext-live/official-pullback-eta.mjs';
import { projectC5Context } from './vnext-live/monday-public-bridge.mjs';
import {bindNativeParticipation,bindNativeAltseason,t6ObservationPath,bindT6Observation} from './cycle-participation.mjs';
import { mkdir, readFile, rm, writeFile, copyFile } from "node:fs/promises";
import { createHash } from "node:crypto";
import { execFileSync } from "node:child_process";
import { dirname, resolve, relative } from "node:path";
import { fileURLToPath } from "node:url";
import { preserveLegacyShell, releasePremiumShell } from "./premium-release.mjs";
import { labelProspectiveRangePointer, labelPublishedPointer, labelRangeScorePointer } from "./public-pointer-status.mjs";
import { prospectiveRangeReadback } from "./prospective-range-readback.mjs";
import { originalSourceAgeAtIssue } from "./source-age-readback.mjs";
import { hourlyFloorReadback, inheritedProtectionOrigin, kompasTruthReadback } from "./kompas-truth-banner.mjs";
const siteDir=dirname(fileURLToPath(import.meta.url)); const repoRoot=resolve(siteDir,"../.."); const outputDir=resolve(siteDir,"dist"); const dataDir=resolve(outputDir,"data");
const POINTER_PATH=resolve(repoRoot,"05_CYCLE_NAVIGATOR/LATEST_CYCLE_NAVIGATOR_POINTER.json");
const COMPASS_POINTER_PATH=resolve(repoRoot,"04_MARKET_LEARNING/handlekompas/official/PUBLIC_LATEST_COMPASS.json");
const INTERNAL_COMPASS_POINTER_PATH=resolve(repoRoot,"04_MARKET_LEARNING/handlekompas/official/LATEST_COMPASS.json");
const COMPASS_EVENT_STATUS_PATH=resolve(repoRoot,"04_MARKET_LEARNING/handlekompas/event_refresh/PUBLIC_STATUS.json");
const HOURLY_POINTER_PATH=resolve(repoRoot,"03_DAILY_CAPTURE_LOGS/hourly/LATEST.json");
const NATIVE_COMPASS_POINTER_PATH=resolve(repoRoot,"04_MARKET_LEARNING/handlekompas/LATEST.json");
const AUTO_MARKET_STATE_POINTER_PATH=resolve(repoRoot,"04_MARKET_LEARNING/entry_signals/auto_market_state/LATEST.json");
const SHADOW_COMPASS_V2_POINTER_PATH=resolve(repoRoot,"04_MARKET_LEARNING/handlekompas/shadow_v2/LATEST.json");
const STRATEGIC_COMPASS_POINTER_PATH=resolve(repoRoot,"04_MARKET_LEARNING/handlekompas/strategic/LATEST_STRATEGIC_COMPASS.json");
const MASTER_MONDAY_HANDOFF_PATH=resolve(repoRoot,"LATEST_HANDOFF.json");
const RANGE_SCORE_PATH=resolve(repoRoot,"05_CYCLE_NAVIGATOR/LATEST_RANGE_SCORE.json");
const PROSPECTIVE_RANGE_PATH=resolve(repoRoot,"05_CYCLE_NAVIGATOR/LATEST_PROSPECTIVE_RANGE.json");
const PUBLIC_SERIES_INDEX_PATH=resolve(repoRoot,"05_CYCLE_NAVIGATOR/public_series/CN_PUBLIC_SERIES_INDEX.json");
const PUBLIC_SITE_FILES=["index.html","styles.css","scoreboard.css","motion.css","journey.css","vibe.css","app.js","compass.js","compass-product-v5.js","compass-product-v5.css","history-scoreboard.js","history-scoreboard.json","motion.js","journey.js","live-context.js","favicon.svg","apple-touch-icon.png","manifest.webmanifest","social-card.svg"];
const pick=(obj,keys)=>Object.fromEntries(keys.filter(k=>Object.prototype.hasOwnProperty.call(obj||{},k)).map(k=>[k,obj[k]]));
const sanitizePointer=p=>pick(p,["iso_year","iso_week","completed_source_year","completed_source_week","issue_number","public_issue_number","publication_status","status"]);
function sanitizeDecisionProjection(dp){
  if(!dp||dp.contract!=="CYCLE_NAVIGATOR_DECISION_PROJECTION_v1")return null;
  return {
    contract:dp.contract,
    next_1_3d:pick(dp.next_1_3d||{},["direction","summary"]),
    next_5_7d:pick(dp.next_5_7d||{},["direction","summary"]),
    next_2_3w:pick(dp.next_2_3w||{},["direction","summary"]),
    next_21_30d:pick(dp.next_21_30d||{},["direction","summary","regime_destination","expected_path","action_posture","confidence"]),
    weeks_4_8:pick(dp.weeks_4_8||{},["state","warning","direction","action_posture","summary","eta","confidence"]),
    protection:pick(dp.protection||{},["pullback_risk_state","pullback_class","distribution_risk","eta_window","confidence_quality","drivers","invalidation"])
  };
}
function sanitizePackage(pkg){return {...pick(pkg,["issue_number","previous_issue_number","generated_unix","status","market_state","base_case_this_week","base_case_2_3_weeks","base_case_4_8_weeks","compass_4_8_weeks","rotation_ladder","altseason_countdown","altseason_mania_window","uncertainties","publication_status"]),market_cycle_context:pick(pkg.market_cycle_context||{},["current_phase","why","next_gate"]),decision_projection:sanitizeDecisionProjection(pkg?.decision_projection),evaluation:pkg?.evaluation?pick(pkg.evaluation,["structural_score","price_range_score","score_status","strengths","misses"]):{},forecast_freeze:pkg?.forecast_freeze?pick(pkg.forecast_freeze,["breadth_condition","btc_range_low","btc_range_high","eth_range_low","eth_range_high","structural_calls","forecast_horizon_days","intraday_map"]):{}}}
async function readJson(path){return JSON.parse(await readFile(path,"utf8"))}
async function buildCompassSnapshot(weeklyPointer){
  try{
    const pointer=await readJson(COMPASS_POINTER_PATH);
    if(pointer?.contract!=="PUBLIC_COMPASS_LATEST_POINTER_v1") throw new Error("Unexpected public Compass pointer contract");
    const rel=pointer.public_projection_path;
    if(typeof rel!=="string"||!rel.startsWith("04_MARKET_LEARNING/handlekompas/official/public/")) throw new Error("Public Compass pointer escaped public projection root");
    const projectionPath=resolve(repoRoot,rel);
    if(relative(repoRoot,projectionPath).startsWith("..")) throw new Error("Public Compass path escaped repository");
    const projectionBytes=await readFile(projectionPath);
    const projectionContentSha=createHash("sha256").update(projectionBytes).digest("hex");
    if(projectionContentSha!==pointer?.public_projection_content_sha256) throw new Error("Public Compass pointer/projection content hash mismatch");
    const projection=JSON.parse(projectionBytes.toString("utf8"));
    if(projection?.contract!=="PUBLIC_COMPASS_PROJECTION_v1") throw new Error("Unexpected public Compass projection contract");
    if(projection?.compass_id!==pointer?.compass_id) throw new Error("Public Compass pointer/projection id mismatch");
    projection.weekly_context={contract:"CN_COMPASS_WEEKLY_ALIGNMENT_v1",status:"UNVERIFIED",forecast_week:null,public_issue_number:null,authority:false,semantics:"DELIVERY_ALIGNMENT_ONLY"};
    let bandSourceBound=false;
    try{
      const internalPointer=await readJson(INTERNAL_COMPASS_POINTER_PATH);
      if(internalPointer?.contract!=="OFFICIAL_DAILY_COMPASS_LATEST_POINTER_v1") throw new Error("Unexpected internal Compass pointer contract");
      if(internalPointer?.compass_id!==projection.compass_id) throw new Error("Public/internal Compass id mismatch");
      const internalRel=internalPointer.compass_path;
      if(typeof internalRel!=="string"||!internalRel.startsWith("04_MARKET_LEARNING/handlekompas/official/daily/")) throw new Error("Internal Compass pointer escaped daily root");
      const internalPath=resolve(repoRoot,internalRel);
      if(relative(repoRoot,internalPath).startsWith("..")) throw new Error("Internal Compass path escaped repository");
      const internalBytes=await readFile(internalPath);
      const internalContentSha=createHash("sha256").update(internalBytes).digest("hex");
      if(internalContentSha!==internalPointer?.compass_content_sha256) throw new Error("Internal Compass pointer/content hash mismatch");
      const internalCompass=JSON.parse(internalBytes.toString("utf8"));
      if(internalCompass?.compass_id!==projection.compass_id) throw new Error("Internal/public Compass artifact mismatch");
      // Original Official clocks come from the already content-hash-verified
      // immutable INTERNAL record. Public page never computes a new freshness
      // pass, decision, risk stage or late-edited market observation.
      projection.original_source_age_at_issue=originalSourceAgeAtIssue(internalCompass,projection);
      const cnBinding=internalCompass?.source_bindings?.cycle_navigator||{};
      const weeklyYear=Number(weeklyPointer?.iso_year),weeklyWeek=Number(weeklyPointer?.iso_week),weeklyIssue=Number(weeklyPointer?.issue_number);
      const boundYear=Number(cnBinding?.iso_year),boundWeek=Number(cnBinding?.iso_week),boundIssue=Number(cnBinding?.issue_number);
      const machineSha=String(cnBinding?.machine_package?.content_sha256||"");
      const aligned=cnBinding?.status==="PASS"&&Number.isInteger(weeklyYear)&&Number.isInteger(weeklyWeek)&&Number.isInteger(weeklyIssue)&&boundYear===weeklyYear&&boundWeek===weeklyWeek&&boundIssue===weeklyIssue&&machineSha!==""&&machineSha===String(weeklyPointer?.machine_package_sha256||"");
      bandSourceBound=aligned&&/^[a-f0-9]{64}$/.test(machineSha)&&
        projection.cn_band_status?.original_freeze?.machine_package_sha256===machineSha;
      projection.weekly_context={
        contract:"CN_COMPASS_WEEKLY_ALIGNMENT_v1",
        status:aligned?"ALIGNED":"MISMATCH",
        forecast_week:Number.isInteger(weeklyYear)&&Number.isInteger(weeklyWeek)?`${weeklyYear}-W${String(weeklyWeek).padStart(2,"0")}`:null,
        public_issue_number:aligned&&Number.isInteger(Number(weeklyPointer?.public_issue_number))?Number(weeklyPointer.public_issue_number):null,
        authority:false,
        semantics:"DELIVERY_ALIGNMENT_ONLY"
      };
    }catch{
      // Preserve the independently verified public Compass for NOW. Only PATH
      // live gates will fail closed when weekly lineage cannot be proven.
    }
    // Do not publish floor evidence from another weekly package. Keep NOW
    // and the frozen weekly scenario independent from this optional evidence.
    if(!bandSourceBound) delete projection.cn_band_status;
    const [hourlyPointer,nativePointer]=await Promise.all([
      readJson(HOURLY_POINTER_PATH).catch(()=>null),
      readJson(NATIVE_COMPASS_POINTER_PATH).catch(()=>null)
    ]);
    projection.public_data_health={
      contract:"CN_PUBLIC_DATA_HEALTH_v1",
      hourly_status:typeof hourlyPointer?.status==="string"?hourlyPointer.status:"UNAVAILABLE",
      hourly_retrieved_at_utc:typeof hourlyPointer?.retrieved_at_utc==="string"?hourlyPointer.retrieved_at_utc:null,
      latest_complete_market_hour_utc:typeof hourlyPointer?.window_end_utc==="string"?hourlyPointer.window_end_utc:null,
      native_checked_at_utc:typeof nativePointer?.generated_at_utc==="string"?nativePointer.generated_at_utc:null,
      native_data_health:typeof nativePointer?.data_health==="string"?nativePointer.data_health:"UNAVAILABLE",
      weekly_cycle_navigator_available:true,
      authority:false
    };
    if(!projection.protection_tracker){
      projection.protection_tracker={
        contract:"COMPASS_PROTECTION_TRACKER_v1",
        pullback_risk_state:"UNAVAILABLE",
        pullback_class:"UNKNOWN",
        distribution_risk:"UNKNOWN",
        eta_window:"UNKNOWN",
        confidence_quality:"LOW",
        decisive_public_drivers:[],
        invalidation:"Fresh Official Compass evidence with the protection tracker is required.",
        last_material_change_at:null,
        data_quality:"DEGRADED",
        reentry_state:"UNAVAILABLE",
        reentry_message:"Re-entry review is unavailable until a fresh Official Compass publishes the canonical tracker.",
        authority:{portfolio_execution:false,wallet_specific:false,new_market_classifier:false}
      };
    }
    return projection;
  }catch(error){
    return {contract:"PUBLIC_COMPASS_PROJECTION_v1",compass_id:null,issued_at_utc:null,data_status:"NOT_PUBLISHED",weekly_context:{contract:"CN_COMPASS_WEEKLY_ALIGNMENT_v1",status:"UNVERIFIED",forecast_week:null,public_issue_number:null,authority:false,semantics:"DELIVERY_ALIGNMENT_ONLY"},market_now:{directional_state:"UNAVAILABLE",regime:"NOT_PUBLISHED",summary:"The official daily Compass has not been published yet."},horizons:{},capitalization_ladder:[],protection_tracker:{contract:"COMPASS_PROTECTION_TRACKER_v1",pullback_risk_state:"UNAVAILABLE",pullback_class:"UNKNOWN",distribution_risk:"UNKNOWN",eta_window:"UNKNOWN",confidence_quality:"LOW",decisive_public_drivers:[],invalidation:"Fresh Official Compass evidence is required.",last_material_change_at:null,data_quality:"DEGRADED",reentry_state:"UNAVAILABLE",reentry_message:"Re-entry review is unavailable.",authority:{portfolio_execution:false,wallet_specific:false,new_market_classifier:false}},sell_assessment:{contract:"COMPASS_SELL_ASSESSMENT_v1",state:"UNAVAILABLE",horizon:"UNKNOWN",eta:"UNKNOWN",reason:"A fresh governed sell/trim decision owner is not available.",protection_context:{pullback_risk_state:"UNAVAILABLE",distribution_risk:"UNKNOWN"},authority:{portfolio_execution:false,new_sell_rule:false,automatic_action:false,protection_is_sell_authority:false}},action_now:"UNAVAILABLE",next_meaningful_change_eta:null,conclusion:"Official daily Compass unavailable. No short-horizon signal is synthesized by the site.",authority:{official_navigation_output:true,portfolio_execution:false,source_override:false},failure_state:"OFFICIAL_COMPASS_SOURCE_UNAVAILABLE"};
  }
}
// PUBLIC_COMPASS_FULL_STACK_READBACK_v1: one safe, source-bound interpretation surface
// over the existing official decision + independent non-binding model research.
function verifiedRelative(p,prefix){
  if(typeof p!=="string"||!p.startsWith(prefix))return null;
  const resolved=resolve(repoRoot,p);
  const allowed=resolve(repoRoot,prefix);
  const within=relative(allowed,resolved);
  return within&&within!==".."&&!within.startsWith("../")&&!within.startsWith("..\\")?resolved:null;
}
function publicNarrative(s){
  if(typeof s!=="string"||s.length>650||/[0-9\\$%]|0x[0-9a-f]{8}|https?:|wallet|address|secret|token[-_ ]?key/i.test(s))return null;
  return s.trim()||null;
}
const researchEnum=(v,allowed,fallback="UNAVAILABLE")=>allowed.includes(v)?v:fallback;
// Producer digests canonical sorted-key JSON, with its hash field removed.
// Verify producer-written canonical JSON bytes instead of JS reserialization.
// JS may collapse Python's 1.0 to 1; the original immutable bytes must win.
function verifiedRawDigest(raw,data,field,expected){
  if(!data||!/^([a-f0-9]{64})$/.test(String(expected||""))||data[field]!==expected)return false;
  const needle=JSON.stringify(field)+":"+JSON.stringify(expected);
  let depth=0,inString=false,escaped=false,pos=-1;
  for(let i=0;i<raw.length;i++){
    const c=raw[i];
    if(!inString&&depth===1&&c==='"'&&raw.startsWith(needle,i)){pos=i;break;}
    if(inString){
      if(escaped)escaped=false;
      else if(c==="\\")escaped=true;
      else if(c==='"')inString=false;
    }else if(c==='"')inString=true;
    else if(c==="{"||c==="[")depth++;
    else if(c==="}"||c==="]")depth--;
  }
  if(pos<0||raw[pos-1]!==",")return false;
  const withoutField=raw.slice(0,pos-1)+raw.slice(pos+needle.length);
  return createHash("sha256").update(withoutField,"utf8").digest("hex")===expected;
}
async function readVerifiedArtifact(path,field,expected){
  const raw=await readFile(path,"utf8"),data=JSON.parse(raw);
  return {data,valid:verifiedRawDigest(raw,data,field,expected)};
}
async function readProtectionOrigin(internal,weeklyPointer,weeklyPackage,series){
  const binding=internal?.source_bindings?.cycle_navigator;
  const linked=binding?.status==="PASS"&&binding?.decision_projection_source==="MACHINE_PACKAGE"&&
    binding.issue_number===weeklyPointer?.issue_number&&binding.iso_year===weeklyPointer?.iso_year&&
    binding.iso_week===weeklyPointer?.iso_week&&
    binding.machine_package?.content_sha256===weeklyPointer?.machine_package_sha256;
  if(!linked||internal.cn_protection_state_basis!=="INHERITED_FROM_PRIOR_ISSUE")return null;
  return inheritedProtectionOrigin(weeklyPackage,async issue=>{
    const candidates=Array.isArray(series?.recent_lineage)?
      series.recent_lineage.filter(x=>x.machine_issue_number===issue):[];
    if(candidates.length!==1)return null;
    const row=candidates[0],dir=row.machine_week_dir;
    if(typeof dir!=="string"||!/^05_CYCLE_NAVIGATOR\/weekly\/\d{4}\/W\d{2}$/.test(dir))return null;
    const pointer=await readJson(resolve(repoRoot,dir,"CYCLE_NAVIGATOR_DELIVERY_POINTER.json"));
    if(pointer?.contract!=="CYCLE_NAVIGATOR_DELIVERY_POINTER_v1"||pointer.week_dir!==dir||
       pointer.issue_number!==issue||pointer.public_issue_number!==row.public_issue_number)return null;
    const bytes=await readFile(resolve(repoRoot,dir,"CYCLE_NAVIGATOR_MACHINE_PACKAGE.json"));
    if(createHash("sha256").update(bytes).digest("hex")!==pointer.machine_package_sha256)return null;
    return {pkg:JSON.parse(bytes.toString("utf8")),publicIssue:pointer.public_issue_number};
  });
}
async function readT6ResearchObservation(){
  try{
    const pointer=await readJson(resolve(repoRoot,"research/framework_memory/rotation_survival_forward_rows/LATEST.json"));
    const rel=t6ObservationPath(pointer);
    const path=verifiedRelative(rel,"research/framework_memory/rotation_survival_forward_rows/observations/");
    if(!path)return null;
    const bytes=await readFile(path);
    const digest=createHash("sha256").update(bytes).digest("hex");
    if(digest!==pointer.observation_sha256)return null;
    return bindT6Observation(pointer,JSON.parse(bytes.toString("utf8")),digest);
  }catch{return null;}
}
const directionValues=["UP","DOWN","SIDEWAYS","MIXED","NO_EDGE","UNAVAILABLE"];
async function buildFullStackReadback(compass,weeklyPointer,weeklyPackage,series){
  const [official,publicPointer,auto,native,shadowPtr,strategicPtr,master]=await Promise.all([
    readJson(INTERNAL_COMPASS_POINTER_PATH).catch(()=>null),
    readJson(COMPASS_POINTER_PATH).catch(()=>null),
    readJson(AUTO_MARKET_STATE_POINTER_PATH).catch(()=>null),
    readJson(NATIVE_COMPASS_POINTER_PATH).catch(()=>null),
    readJson(SHADOW_COMPASS_V2_POINTER_PATH).catch(()=>null),
    readJson(STRATEGIC_COMPASS_POINTER_PATH).catch(()=>null),
    (async()=>{
      try{
        const handoff=await readJson(MASTER_MONDAY_HANDOFF_PATH);
        const meta=handoff?.pointers?.latest_weekly_output;
        const path=verifiedRelative(meta?.path,"research/api_agent/outputs/weekly/");
        if(!path)return null;
        const bytes=await readFile(path);
        const digest=createHash("sha256").update(bytes).digest("hex");
        if(digest!==meta?.sha256)return null;
        return {pointer:JSON.parse(bytes.toString("utf8")),digest};
      }catch{return null;}
    })()
  ]);
  // A matching compass_id is NOT an integrity binding: public and internal
  // pointers must agree on the exact verified public projection bytes.
  // This is a separate fail-closed gate from weekly PATH alignment.
  let publicProjectionBound=false;
  try{
    const rel=publicPointer?.public_projection_path;
    const path=verifiedRelative(rel,"04_MARKET_LEARNING/handlekompas/official/public/");
    const bytes=path?await readFile(path):null;
    const projection=bytes?JSON.parse(bytes.toString("utf8")):null;
    const actualHash=bytes?createHash("sha256").update(bytes).digest("hex"):null;
    const hashField=publicPointer?.public_projection_content_sha256;
    const originalHash=publicPointer?.public_projection_sha256;
    publicProjectionBound=Boolean(
      publicPointer?.contract==="PUBLIC_COMPASS_LATEST_POINTER_v1"&&
      typeof hashField==="string"&&/^[0-9a-f]{64}$/.test(hashField)&&
      typeof originalHash==="string"&&/^[0-9a-f]{64}$/.test(originalHash)&&
      bytes&&actualHash===hashField&&
      projection?.contract==="PUBLIC_COMPASS_PROJECTION_v1"&&
      verifiedRawDigest(bytes.toString('utf8'),projection,'projection_sha256',originalHash)&&
      projection?.compass_id===publicPointer?.compass_id&&
      projection?.issued_at_utc===publicPointer?.issued_at_utc&&
      projection?.data_status===publicPointer?.data_status&&
      compass?.compass_id===publicPointer?.compass_id&&
      compass?.issued_at_utc===publicPointer?.issued_at_utc&&
      compass?.data_status===publicPointer?.data_status&&
      official?.compass_id===publicPointer?.compass_id&&
      official?.issued_at_utc===publicPointer?.issued_at_utc&&
      official?.data_status===publicPointer?.data_status&&
      official?.public_projection_path===rel&&
      official?.public_projection_content_sha256===hashField&&
      official?.public_projection_sha256===originalHash);
  }catch{}
  let officialTarget=null,officialSource=null,officialValidated=false,autoGeneratedAt=null,officialFreshness={status:"UNAVAILABLE"};
  try{
    const path=verifiedRelative(official?.compass_path,"04_MARKET_LEARNING/handlekompas/official/daily/");
    const bytes=path?await readFile(path):null;
    const target=bytes?JSON.parse(bytes.toString("utf8")):null;
    const source=target?.source_bindings?.auto_market_state?.packet_sha256;
    officialValidated=Boolean(publicProjectionBound&&official?.contract==="OFFICIAL_DAILY_COMPASS_LATEST_POINTER_v1"&&bytes&&createHash("sha256").update(bytes).digest("hex")===official?.compass_content_sha256&&
      target?.contract==="OFFICIAL_DAILY_COMPASS_v1"&&target?.compass_id===official?.compass_id&&
      target?.issued_at_utc===official?.issued_at_utc&&target?.data_status===official?.data_status&&
      source&&source===official?.source_packet_sha256);
    if(officialValidated){
      officialTarget=target;
      officialSource=source;
      // Use only the original HASH-VERIFIED Official daily owner's source
      // freshness policy. A newer, unrelated Auto packet cannot extend this.
      const owner=target?.source_bindings?.auto_market_state?.freshness;
      const checks=owner?.checks;
      if(owner?.status==="PASS"&&Array.isArray(checks)&&checks.length>0&&checks.every(row=>
        row?.status==="PASS"&&typeof row.timestamp==="string"&&
        /(?:Z|[+-]\d{2}:\d{2})$/.test(row.timestamp)&&
        Number.isFinite(Date.parse(row.timestamp))&&
        typeof row.max_age_seconds==="number"&&Number.isFinite(row.max_age_seconds)&&
        row.max_age_seconds>0)){
        const expiry=Math.min(...checks.map(row=>Date.parse(row.timestamp)+row.max_age_seconds*1000));
        if(Number.isFinite(expiry)){
          officialFreshness={contract:"OFFICIAL_COMPASS_SOURCE_FRESHNESS_READBACK_v1",
            status:"VERIFIED_OWNER_POLICY",
            source_asof_utc:new Date(Math.min(...checks.map(row=>Date.parse(row.timestamp)))).toISOString(),
            valid_until_utc:new Date(expiry).toISOString(),
            semantics:"SOURCE_FRESHNESS_EXPIRY_NOT_FORECAST_ETA"};
        }
      }
    }
  }catch{}
  const autoSource=auto?.packet_sha256;
  let autoTarget=null,autoValidated=false,nativeValidated=false,nativeAligned=false,nativeTarget=null,nativeHealth=null;
  try{
    const p=verifiedRelative(auto?.packet_path,"04_MARKET_LEARNING/entry_signals/auto_market_state/runs/");
    const checked=p?await readVerifiedArtifact(p,"packet_sha256",autoSource):null;
    autoValidated=Boolean(checked?.valid&&checked?.data?.contract==="AUTO_MARKET_STATE_PACKET_v1"&&
      checked?.data?.packet_generated_at_utc===auto?.packet_generated_at_utc);
    if(autoValidated){
      autoTarget=checked.data;
      autoGeneratedAt=autoTarget.packet_generated_at_utc;
    }
  }catch{}
  try{
    const p=verifiedRelative(native?.handlekompas_path,"04_MARKET_LEARNING/handlekompas/runs/");
    const checked=p?await readVerifiedArtifact(p,"handlekompas_sha256",native?.handlekompas_sha256):null;
    const run=checked?.data;
    // Native's producer emits a health object; its pointer carries only the
    // status. Compare that scalar and expose no internal provider diagnostics.
    const health=run?.DATA_HEALTH;
    nativeHealth=health&&!Array.isArray(health)&&typeof health==="object"&&
      ["PASS","DEGRADED","UNAVAILABLE"].includes(health.status)?health.status:null;
    nativeValidated=Boolean(autoValidated&&native?.source_packet_sha256===autoSource&&
      run?.contract==="NATIVE_HANDLEKOMPAS_v1"&&checked?.valid&&
      run?.source?.packet_sha256===autoSource&&run?.action?.NOW===native?.NOW&&
      nativeHealth!==null&&nativeHealth===native?.data_health&&run?.generated_at_utc===native?.generated_at_utc);
    if(nativeValidated)nativeTarget=run;
    nativeAligned=Boolean(nativeValidated&&officialSource&&officialSource===autoSource);
  }catch{}
  let weeklyAligned=false, riskPackage=null, riskPackageSha=null;
  try{
    const p=verifiedRelative(String(weeklyPointer?.week_dir||"")+"/CYCLE_NAVIGATOR_MACHINE_PACKAGE.json","05_CYCLE_NAVIGATOR/weekly/");
    const bytes=p?await readFile(p):null;
    riskPackageSha=bytes?createHash("sha256").update(bytes).digest("hex"):null;
    weeklyAligned=Boolean(bytes&&riskPackageSha===weeklyPointer?.machine_package_sha256&&
      Number(weeklyPointer?.issue_number)===Number(weeklyPackage?.issue_number));
    if(weeklyAligned) riskPackage=JSON.parse(bytes.toString("utf8"));
  }catch{}
  const mp=master?.pointer;
  // A pointer digest proves only pointer bytes. Never call the weekly source
  // aligned unless its referenced immutable machine package is also readable
  // and matches the exact producer-declared SHA-256.
  let masterTargetVerified=false,masterMachine=null;
  try{
    const p=verifiedRelative(mp?.machine_package_path,"research/api_agent/outputs/weekly/");
    const expected=mp?.machine_package_sha256;
    if(p&&typeof expected==="string"&&/^[0-9a-f]{64}$/.test(expected)){
      // This producer pointer declares the canonical self-digest of the
      // machine package, NOT the SHA-256 of the entire JSON file bytes.
      const raw=await readFile(p,"utf8");
      const target=JSON.parse(raw);
      masterTargetVerified=target?.contract==="MASTER_MONDAY_MACHINE_PACKAGE_v1"&&
        Number(target?.iso_year)===Number(mp?.iso_year)&&
        Number(target?.iso_week)===Number(mp?.iso_week)&&
        // A valid package from the right week but a different evidence freeze
        // must not be promoted to the current Monday baseline.
        typeof mp?.freeze_sha256==="string"&&/^[0-9a-f]{64}$/.test(mp.freeze_sha256)&&
        target?.freeze_sha256===mp.freeze_sha256&&
        verifiedRawDigest(raw,target,"package_sha256",expected);
      if(masterTargetVerified)masterMachine=target;
    }
  }catch{}
  const masterAligned=Boolean(mp?.contract==="MASTER_MONDAY_DELIVERY_POINTER_v1"&&mp?.status==="READY"&&
    mp?.iso_week===weeklyPointer?.completed_source_week&&mp?.iso_year===weeklyPointer?.completed_source_year&&
    master.digest===weeklyPointer?.master_monday_pointer_sha256&&masterTargetVerified);
  // Source alignment, analytical completeness, and decision authority are
  // independent. A successful API delivery does not fill absent scorecard or
  // operational translation fields. Never copy raw API prose to public SITE.
  // Never echo arbitrary machine/provider metadata into the public projection.
  const validMondayStatuses=new Set([
    "READY","PASS","AVAILABLE","COMPLETE","SCORED","PENDING_MATURED_OUTCOMES",
    "UNAVAILABLE_API_CONTRACT","INCOMPLETE_EXPERIMENT_OUTCOME_INGESTION",
    "UNAVAILABLE_EXPERIMENT_REGISTRY","UNAVAILABLE_API_FAILURE","UNAVAILABLE",
    "BLOCKED","DEGRADED","UNKNOWN"
  ]);
  const mondayStatus=v=>typeof v==="string"&&validMondayStatuses.has(v)?v:"UNAVAILABLE";
  const scoreStatus=masterAligned?mondayStatus(mp?.scorecard_status):"UNVERIFIED";
  const translationStatus=masterAligned?mondayStatus(mp?.operational_translation_status):"UNVERIFIED";
  // A successful API transport is not substantive analysis when its receipt,
  // content or model-level status explicitly reports unavailable/failed data.
  const mondayAnalysis=masterMachine?.analysis;
  const invalidAnalysisMarkers=["UNAVAILABLE","FAILED","FAILURE","FAIL","ERROR","BLOCKED","SKIPPED","UNKNOWN"];
  const validAnalysisText=v=>{
    if(typeof v!=="string"||!v.trim())return false;
    const t=v.trim().toUpperCase();
    return !invalidAnalysisMarkers.some(k=>t===k||t.startsWith(k+"_")||t.startsWith(k+":")||t.startsWith(k+" "));
  };
  const apiAnalysisAvailable=Boolean(masterAligned&&masterMachine?.api_status==="success"&&
    masterMachine?.api_receipt?.status==="PASS"&&(
      validAnalysisText(mondayAnalysis)||
      (mondayAnalysis&&!Array.isArray(mondayAnalysis)&&typeof mondayAnalysis==="object"&&
       ["READY","DEGRADED"].includes(mondayAnalysis.status)&&
       validAnalysisText(mondayAnalysis.summary))));
  const analyticalStatuses=new Set(["READY","PASS","AVAILABLE","COMPLETE","SCORED"]);
  const statusConflict=masterAligned&&(
    scoreStatus!==mondayStatus(masterMachine?.scorecard?.status)||
    translationStatus!==mondayStatus(masterMachine?.operational_translation?.status));
  const mondayAnalytics=masterAligned?
    (statusConflict?"CONFLICTING_ANALYTICS":
     apiAnalysisAvailable&&analyticalStatuses.has(scoreStatus)&&analyticalStatuses.has(translationStatus)?"COMPLETE":"PARTIAL_ANALYTICS"):
    "UNVERIFIED";
  const mondayPublic=masterAligned?{
    contract:"PUBLIC_MASTER_MONDAY_WEEKLY_CONTEXT_READBACK_v1",
    completed_week:`${mp.iso_year}-W${String(mp.iso_week).padStart(2,"0")}`,
    status:"SOURCE_ALIGNED",analytics_status:mondayAnalytics,
    api_analysis_status:apiAnalysisAvailable?"AVAILABLE_SHADOW_ONLY":"UNAVAILABLE",
    scorecard_status:scoreStatus,operational_translation_status:translationStatus,
    c5_context:projectC5Context(masterMachine?.c5_context),
    // Source hashes remain internal verification inputs; SITE_CONTRACT forbids
    // publishing machine hashes or internal paths in the public projection.
    authority:"WEEKLY_CONTEXT_ONLY_NO_CURRENT_ACTION"
  }:{contract:"PUBLIC_MASTER_MONDAY_WEEKLY_CONTEXT_READBACK_v1",status:"UNVERIFIED",analytics_status:"UNVERIFIED",authority:"WEEKLY_CONTEXT_ONLY_NO_CURRENT_ACTION"};
  let shadow=null,shadowAligned=false;
  try{
    if(shadowPtr?.contract==="SHADOW_COMPASS_V2_LATEST_POINTER_v1"){
      const p=verifiedRelative(shadowPtr.forecast_path,"04_MARKET_LEARNING/handlekompas/shadow_v2/forecasts/");
      if(p){
        const checked=await readVerifiedArtifact(p,"forecast_sha256",shadowPtr.forecast_sha256);
        const x=checked.data;
        const historicalPath=verifiedRelative(x?.source_bindings?.auto_market_state?.packet_path,"04_MARKET_LEARNING/entry_signals/auto_market_state/runs/");
        const historicalPacket=historicalPath?await readVerifiedArtifact(historicalPath,"packet_sha256",x?.source_bindings?.auto_market_state?.packet_sha256):null;
        const historicalVerified=Boolean(historicalPacket?.valid&&historicalPacket?.data?.contract==="AUTO_MARKET_STATE_PACKET_v1"&&
          historicalPacket?.data?.packet_generated_at_utc===x?.source_bindings?.auto_market_state?.packet_generated_at_utc);
        const cn=x?.source_bindings?.cycle_navigator||{};
        const year=Number(cn.iso_year),week=Number(cn.iso_week),issue=Number(cn.issue_number);
        let historicalWeeklyVerified=false;
        if(Number.isInteger(year)&&year>=2000&&year<=9999&&Number.isInteger(week)&&week>=1&&week<=53&&Number.isInteger(issue)&&issue>0){
          const weeklyPath=verifiedRelative(`05_CYCLE_NAVIGATOR/weekly/${year}/W${String(week).padStart(2,"0")}/CYCLE_NAVIGATOR_MACHINE_PACKAGE.json`,"05_CYCLE_NAVIGATOR/weekly/");
          try{
            const bytes=weeklyPath?await readFile(weeklyPath):null;
            const historicalWeekly=bytes?JSON.parse(bytes.toString("utf8")):null;
            historicalWeeklyVerified=Boolean(bytes&&createHash("sha256").update(bytes).digest("hex")===cn.machine_package_sha256&&
              Number(historicalWeekly?.issue_number)===issue);
          }catch{}
        }
        shadowAligned=historicalVerified&&historicalWeeklyVerified&&checked.valid&&autoValidated&&weeklyAligned&&x?.contract==="SHADOW_COMPASS_V2_FORECAST_v1"&&
          x?.forecast_id===shadowPtr.forecast_id&&
          x?.source_fingerprint===shadowPtr?.source_fingerprint&&
          Number(x?.source_bindings?.cycle_navigator?.iso_week)===Number(weeklyPointer?.iso_week)&&
          Number(x?.source_bindings?.cycle_navigator?.iso_year)===Number(weeklyPointer?.iso_year)&&
          x?.source_bindings?.cycle_navigator?.machine_package_sha256===weeklyPointer?.machine_package_sha256&&
          x?.source_bindings?.auto_market_state?.packet_sha256===autoSource&&
          x?.source_bindings?.auto_market_state?.packet_sha256===officialSource;
        if(historicalVerified&&historicalWeeklyVerified&&checked.valid&&weeklyAligned&&x?.contract==="SHADOW_COMPASS_V2_FORECAST_v1"&&x?.forecast_id===shadowPtr.forecast_id&&x?.source_fingerprint===shadowPtr.source_fingerprint&&x?.authority?.automatic_promotion===false){
          const ageHours=(Date.now()-Date.parse(x.issued_at_utc))/3600000;
          // Freshness is relative to the verified packet actually used at issue, not today's packet.
          const sourceAgeHours=(Date.parse(x.issued_at_utc)-Date.parse(historicalPacket.data.packet_generated_at_utc))/3600000;
          const aged=!Number.isFinite(ageHours)||ageHours<0||ageHours>14||
                       !Number.isFinite(sourceAgeHours)||sourceAgeHours<0||sourceAgeHours>12;
          const officialSourceTime=officialValidated?officialTarget?.source_bindings?.auto_market_state?.packet_generated_at_utc:null;
          const verifiedOfficialSourceTime=typeof officialSourceTime==="string"&&Number.isFinite(Date.parse(officialSourceTime))&&Date.parse(officialSourceTime)<=Date.parse(officialTarget?.issued_at_utc)?officialSourceTime:null;
          const horizons={};
          for(const [publicKey,sourceKey] of [["12h","12h"],["1_3d","72h"],["5_7d","168h"]]){
            const h=x?.model_output?.horizons?.[sourceKey]||{};
            horizons[publicKey]={
              direction:researchEnum(h.direction,directionValues),
              confidence:researchEnum(h.confidence,["LOW","MEDIUM","HIGH"],"LOW"),
              pullback_risk:researchEnum(h.pullback_risk,["NORMAL","BUILDING","ELEVATED","HIGH","UNAVAILABLE"]),
              transmission_state:researchEnum(h.transmission_state,["WEAK","MIXED","STRONG","UNCONFIRMED","UNAVAILABLE"]),
              interpretation:publicNarrative(h.expected_path)
            };
          }
          shadow={status:aged?"STALE_RESEARCH":shadowAligned?"ALIGNED_RESEARCH":"FRESH_RESEARCH",model:"GPT-6.1 Sol",issued_at_utc:x.issued_at_utc,
              historical_source_asof_utc:x?.source_bindings?.auto_market_state?.packet_generated_at_utc||null,
              current_source_aligned:shadowAligned,
               official_source_aligned:officialValidated?x.source_bindings.auto_market_state.packet_sha256===officialSource:null,
               official_source_asof_utc:verifiedOfficialSourceTime,
             authority:"RESEARCH_ONLY_NO_ACTION_PERMISSION",horizons};
        }
      }
    }
  }catch{}
  let strategic=null;
  try{
    if(strategicPtr?.contract==="STRATEGIC_COMPASS_LATEST_POINTER_v1"){
      const p=verifiedRelative(strategicPtr.anchor_path,"04_MARKET_LEARNING/handlekompas/strategic/anchors/");
      if(p){
        const checked=await readVerifiedArtifact(p,"anchor_sha256",strategicPtr.anchor_sha256);
        const anchor=checked.data;
        if(checked.valid&&anchor.contract==="STRATEGIC_COMPASS_ANCHOR_v1"&&anchor.anchor_id===strategicPtr.anchor_id&&
           anchor.source_fingerprint===strategicPtr.source_fingerprint&&
           Number(anchor?.source_bindings?.cycle_navigator?.iso_year)===Number(weeklyPointer?.iso_year)&&
           Number(anchor?.source_bindings?.cycle_navigator?.iso_week)===Number(weeklyPointer?.iso_week)&&
           Number(anchor?.source_bindings?.cycle_navigator?.issue_number)===Number(weeklyPointer?.issue_number)&&
           anchor?.source_bindings?.cycle_navigator?.sha256===weeklyPointer?.machine_package_sha256&&weeklyAligned){
          strategic={status:"BOUND_WEEKLY_ANCHOR",issued_at_utc:anchor.issued_at_utc,
            horizon_21_30d:{direction:researchEnum(anchor?.strategic_21_30d?.direction,directionValues),
              action:researchEnum(anchor?.strategic_21_30d?.action_posture,["WAIT","HOLD","UNAVAILABLE"]),
              summary:publicNarrative(anchor?.strategic_21_30d?.summary),
              btc_direction:researchEnum(anchor?.strategic_21_30d?.btc_direction,directionValues),
              eth_direction:researchEnum(anchor?.strategic_21_30d?.eth_direction,directionValues),
              confidence:researchEnum(anchor?.strategic_21_30d?.confidence,["LOW","MEDIUM","HIGH","UNKNOWN"]),
              expected_path:publicNarrative(anchor?.strategic_21_30d?.expected_path),
              falsifiers:Array.isArray(anchor?.strategic_21_30d?.falsification)?
                anchor.strategic_21_30d.falsification.map(publicNarrative).filter(Boolean).slice(0,3):[],
              scenarios:Array.isArray(anchor?.strategic_21_30d?.scenarios)?
                anchor.strategic_21_30d.scenarios.filter(x=>["BASE","BULL","BEAR"].includes(x?.label)).
                  map(x=>({label:x.label,thesis:publicNarrative(x.thesis)})).filter(x=>x.thesis).slice(0,3):[]},
            horizon_4_8w:{direction:researchEnum(anchor?.cycle_4_8w?.direction,directionValues),
              status:researchEnum(anchor?.cycle_4_8w?.state,["UNCLEAR","CONSOLIDATION","ROTATION","DISTRIBUTION","UNAVAILABLE"])},
            authority:"CYCLE_NAVIGATOR_OWNED_NOT_NEW_SITE_FORECAST"};
        }
      }
    }
  }catch{}
  const officialValid=officialValidated&&compass?.data_status==="OK"&&official?.compass_id===compass?.compass_id;
  let hourlyFloor=null;
  if(weeklyAligned&&autoTarget){
    try{
      const path=verifiedRelative(String(weeklyPointer.week_dir)+"/CYCLE_NAVIGATOR_FORECAST_FREEZE.json","05_CYCLE_NAVIGATOR/weekly/");
      const bytes=path?await readFile(path):null;
      if(bytes&&createHash("sha256").update(bytes).digest("hex")===weeklyPointer.forecast_freeze_sha256)
        hourlyFloor=hourlyFloorReadback(autoTarget,JSON.parse(bytes.toString("utf8")),weeklyPointer,weeklyPackage);
    }catch{}
  }
  const origin=weeklyAligned&&officialTarget?
    await readProtectionOrigin(officialTarget,weeklyPointer,weeklyPackage,series).catch(()=>null):null;
  const truthBanner=officialTarget?kompasTruthReadback(officialTarget,compass,{origin,officialFreshness}):null;
  const quality=officialValid&&nativeAligned&&shadow?.status==="ALIGNED_RESEARCH"&&masterAligned&&mondayAnalytics==="COMPLETE"&&strategic&&weeklyAligned?"COMPLETE":"PARTIAL_OR_DEGRADED";
  return {
    contract:"PUBLIC_COMPASS_FULL_STACK_READBACK_v1",
    status:quality,
    generated_at_utc:new Date().toISOString(),
    source_status:{
      official:officialValid?"VERIFIED":"DEGRADED",
      auto_market_state:autoValidated?"HASH_VERIFIED":"UNVERIFIED",
      native:nativeAligned?"SOURCE_ALIGNED":nativeValidated?"VERIFIED_NEWER_OR_DIFFERENT_SOURCE":"UNVERIFIED",
      shadow:shadow?.status||"UNVERIFIED",
      strategic:strategic?.status||"UNVERIFIED",
      master_monday:masterAligned?"SOURCE_ALIGNED":"UNVERIFIED",
      master_monday_analysis:mondayAnalytics,
      cycle_navigator:weeklyAligned?"WEEKLY_POINTER_ALIGNED":"UNVERIFIED"
    },
    truth_banner:truthBanner,
    pullback_risk_source:weeklyAligned&&officialValid&&compass.weekly_context?.status==="ALIGNED"?
      boundPublicRiskSource(officialTarget,weeklyPointer,riskPackage,riskPackageSha):null,
    hourly_floor_observation:hourlyFloor,
    official_freshness:officialValid?officialFreshness:{status:"UNAVAILABLE"},
    t6_research_observation:await readT6ResearchObservation(),
    native_cycle_participation_binding:bindNativeParticipation(nativeTarget,autoTarget,{verified:nativeValidated}),
    native_altseason_binding:bindNativeAltseason(nativeTarget,autoTarget,{verified:nativeValidated}),
    official_action:officialValid?compass.action_now:"UNAVAILABLE",
    official_data_status:String(compass?.data_status||"NOT_PUBLISHED"),
    master_monday:mondayPublic,
    native:nativeValidated?{now:researchEnum(nativeTarget.action.NOW,["HOLD_WAIT","PREPARE","BUY","HOLD","UNAVAILABLE"]),data_health:nativeHealth,checked_at_utc:nativeTarget.generated_at_utc,official_source_aligned:nativeAligned}:{now:"UNAVAILABLE",data_health:"UNVERIFIED",official_source_aligned:false},
    shadow:shadow||{status:"UNVERIFIED",authority:"RESEARCH_ONLY_NO_ACTION_PERMISSION",horizons:{}},
    strategic:strategic||{status:"UNVERIFIED",authority:"CYCLE_NAVIGATOR_ONLY"},
    weekly:{status:String(weeklyPointer?.status||"UNAVAILABLE"),iso_week:weeklyPointer?.iso_week||null,iso_year:weeklyPointer?.iso_year||null,direction_2_3w:weeklyAligned?researchEnum(weeklyPackage?.decision_projection?.next_2_3w?.direction,directionValues):"UNAVAILABLE",
      summary_2_3w:weeklyAligned?publicNarrative(weeklyPackage?.decision_projection?.next_2_3w?.summary):null},
    protective_action_authority:"OFFICIAL_COMPASS_ONLY",
    conclusion:"Official decisions stay source-owned. Model research is context, not a confirmed buy/sell or an altseason trigger."
  };
}

async function buildCompassEventSnapshot(){
  try{
    const event=await readJson(COMPASS_EVENT_STATUS_PATH);
    if(event?.contract!=="PUBLIC_COMPASS_EVENT_STATUS_v1") throw new Error("Unexpected Compass event status contract");
    return pick(event,["contract","status","detected_at_utc","cause_codes","message","authority"]);
  }catch{
    return {contract:"PUBLIC_COMPASS_EVENT_STATUS_v1",status:"IDLE",detected_at_utc:null,cause_codes:[],message:null,authority:{official_compass_change:false,portfolio_execution:false}};
  }
}
await rm(outputDir,{recursive:true,force:true}); await mkdir(dataDir,{recursive:true});
const pointer=await readJson(POINTER_PATH); if(!pointer.week_dir) throw new Error("Canonical pointer has no week_dir");
const packagePath=resolve(repoRoot,pointer.week_dir,"CYCLE_NAVIGATOR_MACHINE_PACKAGE.json"); const pkg=await readJson(packagePath);
if(Number(pointer.issue_number)!==Number(pkg.issue_number)) throw new Error("Pointer/package issue mismatch");
const standaloneFreeze=await readJson(resolve(repoRoot,pointer.week_dir,"CYCLE_NAVIGATOR_FORECAST_FREEZE.json")).catch(()=>null);
const rangeScore=await readJson(RANGE_SCORE_PATH).catch(()=>null);
const prospectiveRange=await prospectiveRangeReadback(repoRoot,pointer,pkg);
const publicSeriesRaw=await readJson(PUBLIC_SERIES_INDEX_PATH).catch(()=>null);
let publicScorecard=null;
if(publicSeriesRaw?.latest_completed_score?.scorecard_path){
  const rel=String(publicSeriesRaw.latest_completed_score.scorecard_path);
  if(!rel.startsWith("05_CYCLE_NAVIGATOR/public_scorecards/")||rel.includes("..")) throw new Error("Public CN scorecard path escaped approved root");
  publicScorecard=await readJson(resolve(repoRoot,rel));
}
// Stale-looking pointers carry an explicit label (public-pointer-status.mjs).
const publicSeries=labelPublishedPointer(publicSeriesRaw?{
  contract:publicSeriesRaw.contract,
  latest_published:pick(publicSeriesRaw.latest_published||{},["public_issue_number","forecast_week"]),
  latest_completed_score:pick(publicSeriesRaw.latest_completed_score||{},["public_issue_number","forecast_week","price_range_score","market_structure_status","status"]),
  current_public_projection:pick(publicSeriesRaw.current_public_projection||{},["public_issue_number","forecast_week","publication_status"])
}:null,publicSeriesRaw);

function weeklyDir(value){
  const rel=String(value||"");
  return rel.startsWith("05_CYCLE_NAVIGATOR/weekly/")&&!rel.includes("..")?rel:null;
}
const comparisonFields=[
  ["ETH/BTC condition","ethbtc_condition"],
  ["Breadth condition","breadth_condition"]
];
function exactFreezeComparison(previousFreeze,currentFreeze){
  const changed=[],stillTrue=[];
  for(const [label,key] of comparisonFields){
    const previous=typeof previousFreeze?.[key]==="string"?previousFreeze[key].trim():"";
    const current=typeof currentFreeze?.[key]==="string"?currentFreeze[key].trim():"";
    if(!previous||!current)continue;
    const row={label,previous,current};
    (previous===current?stillTrue:changed).push(row);
  }
  return {changed:changed.slice(0,2),still_true:stillTrue.slice(0,2)};
}
function publicStructureAnalysis(freeze){
  const expected=["REGIME_RESILIENCE","LEADERSHIP","ROTATION_TRANSMISSION","BREADTH_PERSISTENCE","FLOW_QUALITY_FRAGILITY"];
  const governed=freeze?.market_structure_analysis;
  const governedDims=Array.isArray(governed?.dimensions)?governed.dimensions:[];
  if(governed?.contract==="CN_PUBLIC_MARKET_STRUCTURE_ANALYSIS_v1"&&governed?.scoring_authority===false&&governedDims.length===5&&governedDims.every((x,i)=>x?.id===expected[i]&&typeof x?.label==="string"&&typeof x?.analysis==="string"&&x.analysis.trim())){
    return {contract:"CN_PUBLIC_MARKET_STRUCTURE_PRESENTATION_v1",source:"CYCLE_NAVIGATOR_FORECAST_FREEZE.market_structure_analysis.dimensions",dimensions:governedDims.map(x=>({id:x.id,label:x.label,analysis:x.analysis}))};
  }
  const legacy=freeze?.market_structure_v2;
  const legacyDims=Array.isArray(legacy?.dimensions)?legacy.dimensions:[];
  if(legacy?.contract==="CN_PUBLIC_MARKET_STRUCTURE_V2"&&legacy?.status==="FROZEN_PROSPECTIVE"&&legacyDims.length===5&&legacyDims.every(x=>typeof x?.label==="string"&&typeof x?.forecast==="string"&&x.forecast.trim())){
    return {contract:"CN_PUBLIC_MARKET_STRUCTURE_PRESENTATION_v1",source:"CYCLE_NAVIGATOR_FORECAST_FREEZE.market_structure_v2.dimensions",dimensions:legacyDims.map(x=>({id:x.id,label:x.label,analysis:x.forecast}))};
  }
  return null;
}
async function deriveSinceLastCN(series,currentFreeze){
  try{
    const current=series?.current_public_projection;
    const currentIssue=Number(current?.public_issue_number);
    const previous=(series?.recent_lineage||[]).find(row=>Number(row?.public_issue_number)===currentIssue-1);
    const previousDir=weeklyDir(previous?.machine_week_dir);
    if(!Number.isInteger(currentIssue)||!previousDir||!currentFreeze)return null;
    const previousFreeze=await readJson(resolve(repoRoot,previousDir,"CYCLE_NAVIGATOR_FORECAST_FREEZE.json"));
    const comparison=exactFreezeComparison(previousFreeze,currentFreeze);
    if(!comparison.changed.length&&!comparison.still_true.length)return null;
    return {contract:"CN_PUBLIC_SINCE_LAST_V1",comparison_method:"EXACT_GOVERNED_FIELD_EQUALITY",current_public_issue:currentIssue,previous_public_issue:currentIssue-1,...comparison};
  }catch{return null;}
}
async function deriveLatestCompletedForecast(series,currentPackage){
  try{
    const latest=series?.latest_completed_score;
    const completedIssue=Number(latest?.public_issue_number);
    const scorecardPath=String(latest?.scorecard_path||"");
    if(!Number.isInteger(completedIssue)||!scorecardPath.startsWith("05_CYCLE_NAVIGATOR/public_scorecards/")||scorecardPath.includes(".."))return null;
    await readFile(resolve(repoRoot,scorecardPath),"utf8");
    const currentPublicIssue=Number(series?.current_public_projection?.public_issue_number);
    const evaluation=currentPublicIssue===completedIssue+1?currentPackage?.evaluation:null;
    const held=Array.isArray(evaluation?.strengths)?evaluation.strengths.filter(x=>typeof x==="string"&&x.trim()).slice(0,2):[];
    const missed=Array.isArray(evaluation?.misses)?evaluation.misses.filter(x=>typeof x==="string"&&x.trim()).slice(0,2):[];
    return {contract:"CN_PUBLIC_COMPLETED_FORECAST_RECEIPT_v1",public_issue_number:completedIssue,forecast_week:String(latest?.forecast_week||""),status:String(latest?.status||"FINAL"),price_range_score:typeof latest?.price_range_score==="number"&&Number.isFinite(latest.price_range_score)?latest.price_range_score:null,held_up:held,missed,exact_ledger_issue:completedIssue};
  }catch{return null;}
}
const sinceLastCN=await deriveSinceLastCN(publicSeriesRaw,standaloneFreeze);
const latestCompletedForecast=await deriveLatestCompletedForecast(publicSeriesRaw,pkg);

// Presentation-only Danish prose from the same bound weekly synthesis. Legacy sources use the curated UI catalog.
function publicTranslations(source){
  const allowed=new Set();
  const walk=v=>{if(typeof v==="string")allowed.add(v);else if(Array.isArray(v))v.forEach(walk);else if(v&&typeof v==="object")Object.values(v).forEach(walk);};
  const safe=sanitizePackage(source);walk(safe);
  // Only already public forecast/evaluation prose can be a translation source.
  walk(publicStructureAnalysis(standaloneFreeze));walk(standaloneFreeze?.intraday_map);walk(standaloneFreeze?.bull_bear_scale);const copy=source?.decision_projection?.protection?.public_explanation;
  if(copy?.contract==='CN_PUBLIC_PROTECTION_COPY_v1')for(const key of ['summary','watch_for','weakens_if']){const text=copy[key];if(typeof text==='string'&&text.length<=600&&!/\d/.test(text))walk(text);}
  const digits=t=>JSON.stringify(t.match(/[+−-]?\d+(?:[.,]\d+)*(?:%)?/g)||[]);
  return (Array.isArray(source?.public_translations)?source.public_translations:[]).filter(x=>x&&typeof x.en==='string'&&typeof x.da==='string'&&x.en.length>15&&x.en.length<=3000&&x.da.length<=4000&&x.da.trim()&&allowed.has(x.en)&&digits(x.en)===digits(x.da)).map(x=>({en:x.en,da:x.da})).slice(0,160);
}
const snapshot={schema:"CN_PUBLIC_SNAPSHOT_V2",generated_at:new Date().toISOString(),authority:false,presentation_translations:publicTranslations(pkg),pointer:sanitizePointer(pointer),package:sanitizePackage(pkg),public_series:publicSeries,public_scorecard:publicScorecard,range_score:labelRangeScorePointer(rangeScore,publicSeriesRaw),prospective_range:labelProspectiveRangePointer(prospectiveRange,publicSeriesRaw,pkg),public_market_structure_analysis:publicStructureAnalysis(standaloneFreeze),public_bull_bear_scale:standaloneFreeze?.bull_bear_scale||null,since_last_cn:sinceLastCN,latest_completed_forecast:latestCompletedForecast};
const compass=await buildCompassSnapshot(pointer);
compass.full_stack=await buildFullStackReadback(compass,pointer,pkg,publicSeriesRaw);
const compassEvent=await buildCompassEventSnapshot();
await writeFile(resolve(dataDir,"latest.json"),JSON.stringify(snapshot,null,2)+"\n");
await writeFile(resolve(dataDir,"compass.json"),JSON.stringify(compass,null,2)+"\n");
// Kompas PRO is finalized after live-observation, precision and lineage writers.
await writeFile(resolve(dataDir,"compass-event.json"),JSON.stringify(compassEvent,null,2)+"\n");

// Reuse the Task 2 first-main verifier. Never score or backfill from the site.
const challengerDirectory=resolve(dataDir,"challenger-a");
await mkdir(challengerDirectory,{recursive:true});
const challengerSnapshot=execFileSync("python3",
  [resolve(siteDir,"public-challenger-score.py"),repoRoot],
  {encoding:"utf8",timeout:60000});
await writeFile(resolve(challengerDirectory,"latest.json"),challengerSnapshot);
// CN proof page hook (begin). /proof/ is optional; the canonical build is not. A load, link or run failure of
// proof/*.mjs, or any builder status other than a published page, is named in a warning; then data/proof.json and
// the page files are removed first and the static proof/unavailable.html is published, so the root link never 404s.
const proofCause=e=>{const at=(String(e&&e.stack).match(/[\w.-]+\/[\w.-]+\.m?js:\d+/)||[])[0];return String(e&&e.name||"Error")+": "+String(e&&e.message||e).split("\n")[0].slice(0,160)+(at?" at "+at:"");};
try{const proofSummary=await (await import("./proof/build-proof.mjs")).buildProofPage({repoRoot,outputDir});
  if(!["PUBLISHED","UNAVAILABLE_PAGE_PUBLISHED"].includes(proofSummary&&proofSummary.status))throw new Error("builder status "+String(proofSummary&&proofSummary.status)+": "+String(proofSummary&&proofSummary.failure));}
catch(proofError){console.warn("::warning::CN_PROOF_PAGE_BUILDER_FAILED: "+proofCause(proofError)+" (loading or running proof/build-proof.mjs and its imports; publishing proof/unavailable.html)");
  try{for(const own of ["data/proof.json","proof/index.html","proof/proof.css"])await rm(resolve(outputDir,own),{recursive:true,force:true});
    await mkdir(resolve(outputDir,"proof"),{recursive:true});
    for(const[from,to]of[["unavailable.html","index.html"],["proof.css","proof.css"]])await copyFile(resolve(siteDir,"proof",from),resolve(outputDir,"proof",to));}
  catch(fallbackError){console.warn("::warning::CN_PROOF_PAGE_NOT_WRITTEN: "+proofCause(fallbackError));}}
// CN proof page hook (end)

for(const file of PUBLIC_SITE_FILES){await copyFile(resolve(siteDir,file),resolve(outputDir,file));}
 // CN SITE v2: one source-owned, renderer-neutral graph adapter for future
 // complete visual redesigns. Copy-only, no alternative producer or runtime.
 await mkdir(resolve(outputDir,"source-adapter"),{recursive:true});
 await copyFile(resolve(siteDir,"source-adapter/official-source-adapter.mjs"),
  resolve(outputDir,"source-adapter/official-source-adapter.mjs"));
 await copyFile(resolve(siteDir,"cn-site-v2-source.mjs"),resolve(outputDir,"cn-site-v2-source.mjs"));
// Read-only owner visual acceptance page. Deliberately isolated from real forecasts and the canonical site.
const kompasTestDir=resolve(outputDir,"kompas-pro-test"); await mkdir(kompasTestDir,{recursive:true});
for(const file of ["index.html","graf.html"]) await copyFile(resolve(siteDir,"kompas-pro-test",file),resolve(kompasTestDir,file));
// Three GitHub-only visual design candidates; synthetic fixtures never enter /data/.
const alternativesDir=resolve(kompasTestDir,"alternativer");
await mkdir(alternativesDir,{recursive:true});
for(const file of ["index.html","styles.css","app.mjs","full-week-fixture.mjs"])
  await copyFile(resolve(siteDir,"kompas-pro-test/alternativer",file),resolve(alternativesDir,file));
 // vNext is a read-only first-party *candidate*, deployed below /vnext/
 // on the EXISTING Pages host. Canonical /index.html remains untouched.
 const vnextDir=resolve(outputDir,"vnext"); await mkdir(vnextDir,{recursive:true});
 for(const file of ["index.html","CN_LOGO.svg","premium.css","premium-experience.css","app.mjs","premium-experience.mjs","swing-rotation-readback.mjs","compass-pro-readback.mjs","chart-source-key.mjs","forward-outlook.mjs","monday-public-bridge.mjs","source-trace.mjs","official-bullbear.mjs",
  "official-pullback-eta.mjs","official-pullback-stage.mjs","official-pullback-investor-view.mjs",
  "official-path.mjs","official-feed-parity.mjs"])
   await copyFile(resolve(siteDir,"vnext-live",file),resolve(vnextDir,file));
 // A direct build-public.mjs deployment must also include every shared chart
 // dependency referenced by /vnext/index.html, without relying on later
 // Pages-only build-live-observation staging.
 await mkdir(resolve(outputDir,"vendor"),{recursive:true});
 for(const shared of ["frozen-week-chart.js","frozen-week-chart.css",
  "vendor/lightweight-charts-5.2.0.js","vendor/lightweight-charts-LICENSE.txt",
  "vendor/lightweight-charts-NOTICE.txt"]){
    await copyFile(resolve(siteDir,shared),resolve(outputDir,shared));
 }


const indexPath=resolve(outputDir,"index.html"); let index=await readFile(indexPath,"utf8");
if(!index.includes("./compass-product-v5.css")) index=index.replace("</head>",'  <link rel="stylesheet" href="./compass-product-v5.css" />\n</head>');
if(!index.includes("./compass-product-v5.js")) index=index.replace("</body>",'  <script src="./compass-product-v5.js" defer></script>\n</body>');
// Preserve the previously deployed homepage as a fully functional, same-origin
// rollback. Relative URLs are rebased to the existing root static assets/data.
const legacyDir=resolve(outputDir,"legacy");
await mkdir(legacyDir,{recursive:true});
await writeFile(resolve(legacyDir,"index.html"),preserveLegacyShell(index),"utf8");
// Premium uses precisely the already-tested /vnext/ client and shared public
// sources. No second writer, service, forecast or provider is introduced.
const premiumShell=await readFile(resolve(vnextDir,"index.html"),"utf8");
await writeFile(indexPath,releasePremiumShell(premiumShell),"utf8");
console.log("CN premium v1.0 root released in bundle; legacy rollback at /legacy/");
console.log(`Cycle Navigator public v2 built: issue #${pkg.issue_number}; Compass ${compass.compass_id||compass.data_status}`);


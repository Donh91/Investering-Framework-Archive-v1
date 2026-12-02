/**
 * Root page · section 02 (the ten-step cycle route).
 *
 * The only phase source with a contract is the weekly issue's
 * market_cycle_context.current_phase. The weekly issuer has published
 * UNAVAILABLE in every issue so far, so the ten steps have never been drawn and
 * the section was a large heading over an empty list.
 *
 * This module does not read, derive or guess a phase. The existing PATH runtime
 * (vnext-live/premium-experience.mjs) stays the single owner of the rail and of
 * data-cycle-ladder-state. Here we only decide how the section is presented:
 *   REFERENCE  -> the full section, exactly as the runtime painted it;
 *   otherwise  -> one short line that says why no steps are shown.
 * When the weekly issue starts to state a phase the runtime sets REFERENCE and
 * the full section returns without any change here.
 */
const WEEK=/^20\d{2}-W(?:0[1-9]|[1-4][0-9]|5[0-3])$/;

export function cyclePhaseSectionModel({ladderState,latest,lang='da'}={}){
 if(ladderState==='REFERENCE')return {state:'PHASE_SOURCED',collapsed:false,reason:null,line:null};
 const en=lang==='en';
 const code=latest?.package?.market_cycle_context?.current_phase;
 const projection=latest?.public_series?.current_public_projection;
 const issue=projection?.public_issue_number,week=projection?.forecast_week;
 const named=Number.isInteger(issue)&&issue>0&&WEEK.test(String(week))?'CN #'+issue+' · '+week:null;
 if(typeof code!=='string'||!code)
  return {state:'NO_PHASE_SOURCE',collapsed:true,reason:'WEEKLY_ISSUE_UNAVAILABLE',
   line:en?'Cycle phase: the weekly issue is unavailable, so the ten steps are not shown.':
    'Cyklusfase: ugeudgaven er ikke tilgængelig, så de ti trin vises ikke.'};
 if(code==='UNAVAILABLE')
  return {state:'NO_PHASE_SOURCE',collapsed:true,reason:'WEEKLY_ISSUE_STATES_NO_PHASE',
   line:en?'Cycle phase: no source issues one yet'+(named?' ('+named+' states none)':'')+'. The ten steps appear once the weekly issue states a phase.':
    'Cyklusfase: ingen kilde udsteder den endnu'+(named?' ('+named+' angiver ingen)':'')+'. De ti trin vises, når ugeudgaven angiver en fase.'};
 // A phase is stated but the runtime did not admit it (expired or misaligned source).
 return {state:'NO_PHASE_SOURCE',collapsed:true,reason:'PHASE_NOT_VERIFIED',
  line:en?'Cycle phase: the weekly phase cannot be verified right now, so the ten steps are not shown.':
   'Cyklusfase: ugeudgavens fase kan ikke bekræftes lige nu, så de ti trin vises ikke.'};
}

/** Applies the model to the already painted section. Fails open: missing DOM changes nothing. */
export function renderCyclePhaseSection(doc,{latest,lang='da'}={}){
 const view=doc.getElementById('official-path-view'),rail=doc.getElementById('premium-path-rail');
 const section=typeof rail?.closest==='function'?rail.closest('.path-cycle-section'):null;
 if(!view||!rail||!section)return null;
 const model=cyclePhaseSectionModel({ladderState:view.dataset.cycleLadderState,latest,lang});
 section.dataset.phaseSource=model.state;
 if(model.collapsed){
  section.dataset.phaseReason=model.reason;
  // Reuse the single explanation row the runtime already wrote; never add steps.
  let row=rail.querySelector('.path-empty');
  if(!row){row=doc.createElement('li');row.className='path-empty';rail.replaceChildren(row);}
  if(row.textContent!==model.line)row.textContent=model.line;
 }else delete section.dataset.phaseReason;
 return model;
}

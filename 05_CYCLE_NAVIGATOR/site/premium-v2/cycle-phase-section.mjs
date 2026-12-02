/**
 * Root page · section 02 (the ten-step cycle route).
 *
 * Two different things decide what this section can say:
 *  - The weekly issue's market_cycle_context.current_phase is the only phase field with a
 *    contract. The weekly issuer has published UNAVAILABLE in every issue since W42.
 *  - The rail itself is owned by the existing PATH runtime (vnext-live/premium-experience.mjs
 *    pathModel -> vnext-live/official-path.mjs officialPathView). It does NOT read
 *    current_phase. It marks a step only when it admits a frozen weekly reference: today
 *    that is the weekly issue's own market_state naming a BTC-led week together with a BTC
 *    leadership row, joined to a fresh, aligned Compass (verifiedBtcFrozenReference).
 *    The ten steps were drawn that way for W41.
 *
 * This module does not read, derive, name or guess a phase, and it does not change when the
 * rail opens. It only decides how the section is presented, from the runtime's
 * data-cycle-ladder-state:
 *   REFERENCE  -> the full section, exactly as the runtime painted it;
 *   otherwise  -> one short line that says why no steps are shown.
 * The copy promises only that rule: the steps appear when the page can confirm a weekly
 * reference. It never promises that a stated current_phase opens the rail, because it
 * does not (pinned in cycle-phase-section.test.mjs against the real runtime).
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
   line:en?'Cycle phase: no source issues one yet'+(named?' ('+named+' states none)':'')+'. The ten steps are shown only when the page can confirm a weekly reference.':
    'Cyklusfase: ingen kilde udsteder den endnu'+(named?' ('+named+' angiver ingen)':'')+'. De ti trin vises kun, når siden kan bekræfte en ugereference.'};
 // The phase field is filled, but the runtime admitted no weekly reference. current_phase does
 // not open the rail, so say only that no reference is confirmed; never name the field's value.
 return {state:'NO_PHASE_SOURCE',collapsed:true,reason:'NO_ROUTE_REFERENCE',
  line:en?'Cycle phase: the page cannot confirm a weekly reference, so the ten steps are not shown.':
   'Cyklusfase: siden kan ikke bekræfte en ugereference, så de ti trin vises ikke.'};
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

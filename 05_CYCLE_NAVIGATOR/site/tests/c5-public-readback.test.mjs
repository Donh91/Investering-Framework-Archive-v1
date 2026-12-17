import test from 'node:test';
import assert from 'node:assert/strict';
import {projectC5Context,renderC5Context} from '../vnext-live/monday-public-bridge.mjs';

const asOf='2026-11-28T12:00:00Z';
const fixture={contract:'C5_MM_CONTEXT_v1',authority:'CONTEXT_ONLY_NOT_DECISION_OR_SCORING',scoring_allowed:false,as_of_utc:asOf,
 macro:{status:'UNAVAILABLE',reason:'FRED_C5_CAPTURE_NOT_AVAILABLE',vix_3m_ratio:99},
 realized_liquidations:{status:'AVAILABLE_LOWER_BOUND',as_of_utc:asOf,source_rows:['private-fixture'],assets:{BTC:{'24h':{
 status:'AVAILABLE_LOWER_BOUND',pressure_class:'NORMAL',long_notional_usd:9,short_notional_usd:8,capture_run_id:'private-fixture'}}}}};

test('C5 public projection and rendered readback preserve the derived-only boundary',()=>{
 const projected=projectC5Context(fixture);
 assert.equal(projected.status,'PARTIAL');
 assert.equal(projected.scoring_allowed,false);
 assert.doesNotMatch(JSON.stringify(projected),/private-fixture|source_rows|capture_run_id|vix_3m_ratio/);
 assert.equal(projected.macro.reason,'FRED_C5_CAPTURE_NOT_AVAILABLE');
 assert.equal(projectC5Context({...fixture,scoring_allowed:true}).realized_liquidations,undefined);
 for(const [term,clock] of [['UNKNOWN',asOf],['INVERTED','2099-01-01T00:00:00Z']]){
  assert.equal(projectC5Context({...fixture,macro:{status:'AVAILABLE',term_structure_class:term,as_of_utc:clock}}).macro.status,'UNAVAILABLE');
 }
 for(const reason of ['OKX_PERSISTED_EVENT_EVIDENCE_UNVERIFIED','OKX_CAPTURE_OR_PERSISTED_EVIDENCE_GAP','OKX_OBSERVED_LOWER_BOUND_NOT_TOTAL_MARKET']){
  assert.equal(projectC5Context({...fixture,realized_liquidations:{status:'UNAVAILABLE',reason}}).realized_liquidations.reason,reason);
 }
 const row={};
 const doc={getElementById:id=>id==='monday-c5-context'?row:{}};
 for(const [lang,lower,disclosure] of [['da','observeret minimum','ikke beslutningsgrundlag'],['en','observed lower bound','Do not use for decisions']]){
  renderC5Context(doc,fixture,lang);
  assert.ok(row.textContent.includes(lower));
  assert.ok(row.textContent.includes(disclosure));
 }
});

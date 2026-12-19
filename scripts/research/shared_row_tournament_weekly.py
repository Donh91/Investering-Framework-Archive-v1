#!/usr/bin/env python3
from __future__ import annotations
import csv,hashlib,json,re
from datetime import UTC, datetime, timezone, timedelta
from pathlib import Path
import prospective_evidence_controller as evidence
import shared_row_outcome_receipt_gate as outcome_gate
ROOT=Path('06_RESEARCH_LAB/shared_row_model_tournament_v1'); LED=ROOT/'data/PROSPECTIVE_SHARED_ROW_LEDGER.csv'; FNP=ROOT/'14_DIVERGENCE_FNP_LEDGER.csv'; REG=ROOT/'03_CANDIDATE_REGISTRY.json'; OUT=ROOT/'weekly'
ACTIVE_COLLECTION_STATE='ACTIVE_POST_REPAIR_PROSPECTIVE_COLLECTION'
ACTIVE_FLOOR_STATUS='ACTIVE_POST_REPAIR_FLOOR'
ROW_INTEGRITY_CONTRACT='SHARED_ROW_P0_BINDING_v1'
TARGET_OUTCOME='ETHBTC_FORWARD_RELATIVE_RETURN_GT_ZERO_NOT_ALTSEASON_LIFECYCLE'
SHA256_RE=re.compile(r'^[0-9a-f]{64}$')
def read(p):
    with p.open(newline='',encoding='utf-8-sig') as f:return list(csv.DictReader(f))
def ts(v):
    try:
        d=datetime.fromisoformat(str(v or '').replace('Z','+00:00'))
        return d.astimezone(timezone.utc) if d.tzinfo else None
    except Exception:return None
def filter_consumer_rows(rows,divs,runtime,verify_source_bindings=None,outcome_details=None,*,as_of=None):
    """Return only active-floor rows with reconstructable immutable provenance."""
    excluded={'runtime_inactive':0,'duplicate_event_id':0,'integrity_contract':0,'pre_floor_or_timestamp':0,'source_binding':0,'immutable_provenance':0,'divergence_parent':0,'divergence_provenance':0,'divergence_decision':0,'divergence_outcome':0,'outcome_receipt':0}
    floor=ts(runtime.get('core_prospective_eligibility_start'))
    active=(runtime.get('collection_state')==ACTIVE_COLLECTION_STATE and runtime.get('core_prospective_eligibility_status')==ACTIVE_FLOOR_STATUS and floor is not None)
    if not active:
        excluded['runtime_inactive']=len(rows); excluded['divergence_parent']=len(divs)
        return [],[],excluded
    # A matured outcome is never eligible merely because the mutable outcome
    # columns say 1/0; demand one immutable outcome-owner receipt per horizon.
    if outcome_details is None:
        detail_path = ROOT / 'data/OUTCOME_DETAIL_LEDGER.csv'
        outcome_details = read(detail_path) if detail_path.is_file() else []
    indexed_details = outcome_gate.detail_index(outcome_details)
    counts={}
    for row in rows:
        event_id=str(row.get('event_id') or ''); counts[event_id]=counts.get(event_id,0)+1
    verify=verify_source_bindings or evidence.verify_source_bindings
    valid={}
    late={}
    for row in rows:
        event_id=str(row.get('event_id') or '')
        if not event_id or counts[event_id]!=1:
            excluded['duplicate_event_id']+=1; continue
        if row.get('row_integrity_contract')!=ROW_INTEGRITY_CONTRACT:
            excluded['integrity_contract']+=1; continue
        observation=ts(row.get('observation_timestamp_utc')); cutoff=ts(row.get('information_cutoff_utc'))
        if observation is None or cutoff is None or observation!=cutoff or observation<floor or (as_of is not None and observation > as_of):
            excluded['pre_floor_or_timestamp']+=1; continue
        provenance=str(row.get('provenance_hash') or '')
        if not SHA256_RE.fullmatch(provenance):
            excluded['immutable_provenance']+=1; continue
        try:
            evidence.verify_frozen_provenance(row)
        except Exception:
            excluded['immutable_provenance']+=1; continue
        try:
            decisions=json.loads(row.get('candidate_decisions') or '{}')
            if not isinstance(decisions,dict) or not decisions or not all(isinstance(value,bool) for value in decisions.values()): raise ValueError('candidate decisions')
            # Hash formatting alone is not row integrity: replay the original
            # immutable CSV projection and the frozen C01-C07 Boolean contract.
            evidence.validate_core_decision_contract(row,decisions,set(evidence.CORE_IDS))
            verify(row,cutoff)
        except Exception:
            excluded['source_binding']+=1; continue
        try:
            late[event_id] = outcome_gate.verify_row_outcomes(
                row, indexed_details, quarantine_late=True
            )
            if as_of is not None and any(
                outcome_gate.stamp(receipt["matured_at_utc"]) > as_of
                for horizon in outcome_gate.HORIZONS
                for receipt in indexed_details.get((event_id, horizon), ())
            ):
                raise ValueError("future outcome at weekly cutoff")
        except Exception:
            excluded['outcome_receipt']+=1; continue
        valid[event_id]=row
    valid_divs=[]
    divergence_counts={}
    for item in divs:
        key=str(item.get('divergence_id') or '')
        divergence_counts[key]=divergence_counts.get(key,0)+1
    for div in divs:
        parent=valid.get(str(div.get('event_id') or ''))
        if parent is None:
            excluded['divergence_parent']+=1; continue
        divergence_id=str(div.get('divergence_id') or '')
        expected=hashlib.sha256((parent['provenance_hash']+divergence_id).encode('utf-8')).hexdigest()
        if (not divergence_id or divergence_counts.get(divergence_id)!=1 or div.get('provenance_hash')!=expected or div.get('observation_timestamp_utc')!=parent.get('observation_timestamp_utc') or div.get('information_cutoff_utc')!=parent.get('information_cutoff_utc')):
            excluded['divergence_provenance']+=1; continue
        decisions=json.loads(parent['candidate_decisions'])
        candidate_a,candidate_b=div.get('candidate_a'),div.get('candidate_b')
        canonical_id=f"{parent['event_id']}__{candidate_a}__vs__{candidate_b}"
        if (candidate_a not in decisions or candidate_b not in decisions or candidate_a>=candidate_b or divergence_id!=canonical_id or decisions[candidate_a]==decisions[candidate_b] or str(div.get('decision_a','')).strip().lower()!=str(decisions[candidate_a]).lower() or str(div.get('decision_b','')).strip().lower()!=str(decisions[candidate_b]).lower() or div.get('catalyst_tag','')!=parent.get('catalyst_tag','') or div.get('regime_tag','')!=parent.get('regime_tag','')):
            excluded['divergence_decision']+=1; continue
        if any(str(div.get(field,'')).strip()!=str(parent.get(field,'')).strip() for h in ['24h','72h','7d'] for field in [f'outcome_{h}',f'mae_{h}',f'mfe_{h}']):
            excluded['divergence_outcome']+=1; continue
        valid_divs.append(div)

    def project(record):
        # Check raw copies against their parent BEFORE masking. Never change ledgers.
        result = record.copy()
        for h in late[record["event_id"]]:
            for field in (f"outcome_{h}", f"mae_{h}", f"mfe_{h}", f"matured_{h}_utc"):
                if field in result:
                    result[field] = ""
        return result

    return [project(r) for r in valid.values()], [project(d) for d in valid_divs], excluded

def dependence_census(valid_rows, runtime):
    """Post-filter calendar-block coverage, NOT independent shock inference.

    The source research contract fixes non-overlapping 28-day blocks at the
    prospective eligibility floor. Do not mistake many hourly decisions inside
    one block for many independent bull/altseason regime episodes.
    """
    floor=ts(runtime.get("core_prospective_eligibility_start"))
    if (floor is None or runtime.get("collection_state")!=ACTIVE_COLLECTION_STATE
            or runtime.get("core_prospective_eligibility_status")!=ACTIVE_FLOOR_STATUS):
        if valid_rows:
            raise ValueError("independence_census_nonactive_rows")
        return {
            "contract":"SHARED_ROW_FIXED_28D_DEPENDENCE_CENSUS_v1",
            "status":"INACTIVE_OR_UNAVAILABLE_FLOOR",
            "eligible_row_n":0,"fixed_28d_calendar_block_n":0,
            "calendar_blocks":[],
            "independent_market_shock_family_n":None,
            "statistical_independence_verified":False,
            "verified_predictive_or_economic_edge":None,
        }
    span=timedelta(days=28)
    blocks={}
    for item in valid_rows:
        at=ts(item.get("observation_timestamp_utc"))
        if at is None or at<floor:
            raise ValueError("dependence_census_invalid_prospective_timestamp")
        index=(at-floor)//span
        blocks[index]=blocks.get(index,0)+1
    return {
        "contract":"SHARED_ROW_FIXED_28D_DEPENDENCE_CENSUS_v1",
        "status":"CALENDAR_COVERAGE_ONLY_NOT_INDEPENDENT_EVENT_N",
        "eligible_row_n":len(valid_rows),
        "block_anchor_utc":floor.isoformat().replace("+00:00","Z"),
        "block_days":28,
        "fixed_28d_calendar_block_n":len(blocks),
        "calendar_blocks":[{"block_index":idx,"observed_row_n":blocks[idx]}
                           for idx in sorted(blocks)],
        "independent_market_shock_family_n":None,
        "statistical_independence_verified":False,
        "source_owner":"ORIGINAL_SHARED_ROW_ELIGIBLE_ROWS_AFTER_FILTER_CONSUMER_ROWS",
        "verified_predictive_or_economic_edge":None,
    }

def b(v):
    s=str(v).strip().lower(); return 1 if s in {'1','true','yes','positive','signal','permission'} else 0 if s in {'0','false','no','negative','no_signal','wait','block'} else None
def ratio(a,z):return None if z==0 else a/z
def metrics(rows,cid,h):
    tp=fp=tn=fn=0; mae=[]; mfe=[]
    for r in rows:
        try:d=b(json.loads(r.get('candidate_decisions') or '{}').get(cid))
        except Exception:d=None
        y=b(r.get(f'outcome_{h}'))
        if d is None or y is None: continue
        if d==1 and y==1:tp+=1
        elif d==1:fp+=1
        elif y==0:tn+=1
        else:fn+=1
        for name,arr in [(f'mae_{h}',mae),(f'mfe_{h}',mfe)]:
            try:
                if str(r.get(name,'')).strip(): arr.append(float(r[name]))
            except Exception: pass
    n=tp+fp+tn+fn
    return {'n':n,'tp':tp,'fp':fp,'tn':tn,'fn':fn,'precision':ratio(tp,tp+fp),'recall':ratio(tp,tp+fn),'false_positive_rate':ratio(fp,fp+tn),'false_negative_rate':ratio(fn,fn+tp),'mae_mean':sum(mae)/len(mae) if mae else None,'mfe_mean':sum(mfe)/len(mfe) if mfe else None,
            'row_based_descriptive_only':True,'binary_target':TARGET_OUTCOME,
            'altseason_takeoff_or_exit_scored':False,'investor_after_cost_utility':None,
            'independent_market_shock_family_n':None,
            'independent_population_precision':None,'independent_population_recall':None,
            'statistically_valid_comparative_edge':None}
def incr(rows,base,other,h='24h'):
    changed=wins=fails=0
    for r in rows:
        try:d=json.loads(r.get('candidate_decisions') or '{}')
        except Exception:continue
        a,bv=b(d.get(base)),b(d.get(other)); y=b(r.get(f'outcome_{h}'))
        if a is None or bv is None or a==bv:continue
        changed+=1
        if y is not None:
            wins+=int(bv==y and a!=y); fails+=int(bv!=y and a==y)
    return {'addition':other,'vs':base,'horizon':h,'decisions_changed_n':changed,'unique_wins_n':wins,'unique_failures_n':fails,'delay_cost':'UNAVAILABLE_UNTIL_CONFIRMATION_TIMESTAMPS','tail_errors_avoided':'UNAVAILABLE_UNTIL_NUMERIC_TAIL_OUTCOMES'}
def resolved_pairs(rows, divs):
    """Count admitted copied outcomes, never the editable maturity markers."""
    parents = {r["event_id"]: r for r in rows}
    return {
        h: sum(
            parent.get(f"outcome_{h}") in ("0", "1")
            and parent[f"outcome_{h}"] == div.get(f"outcome_{h}")
            for div in divs
            if (parent := parents.get(div["event_id"])) is not None
        )
        for h in outcome_gate.HORIZONS
    }


def component_effects(rows, details, now):
    """Descriptive ablations on admitted parents only, never on pairwise copies.

    C07 adds BTCD to C04, breadth to C05 and ETHBTC to C06. All are
    conjunctions. The only possible change is a veto. For each horizon
    thin the full observed timeline before selecting disagreements. Inclusive
    hourly paths cannot share a bar. This does not imply independent shocks.
    """
    base = ("C04_ETHBTC_BREADTH", "C05_ETHBTC_BTCD", "C06_BREADTH_BTCD")
    indexed = outcome_gate.detail_index(details)
    paths = {h: [] for h in outcome_gate.HORIZONS}
    quarantined = dict.fromkeys(paths, 0)
    seen = set()
    for row in rows:
        key = row["event_id"]
        observed = outcome_gate.stamp(row["observation_timestamp_utc"])
        if not key or key in seen or observed > now:
            raise ValueError("invalid event or clock")
        seen.add(key)
        late = outcome_gate.verify_row_outcomes(row, indexed, quarantine_late=True)
        decisions = json.loads(row["candidate_decisions"])
        if any(type(decisions.get(cid)) is not bool for cid in evidence.CORE_IDS):
            raise ValueError("incomplete Boolean core")
        full = decisions["C07_SIMPLE_3"]
        if full != all(decisions[cid] for cid in base):
            raise ValueError("inconsistent conjunction")
        for h, timeline in paths.items():
            if row.get(f"outcome_{h}") not in ("0", "1"):
                continue
            receipt, = indexed[key, h]
            if outcome_gate.stamp(receipt["matured_at_utc"]) > now:
                raise ValueError("future outcome receipt")
            if h in late:
                quarantined[h] += 1
                continue
            timeline.append((observed, key,
                             outcome_gate.stamp(receipt["baseline_timestamp_utc"]),
                             outcome_gate.stamp(receipt["selected_end_timestamp_utc"]),
                             decisions, row[f"outcome_{h}"]))

    def effects(cohort):
        return {
            cid: {
                name: sum(d[cid] and not d["C07_SIMPLE_3"] and y == label
                          for *_, d, y in cohort)
                for name, label in (("avoided_fp", "0"), ("added_fn", "1"))
            } for cid in base
        }

    result = {}
    for h, cohort in paths.items():
        disjoint = []
        for record in sorted(cohort):
            if not disjoint or record[2] > disjoint[-1][3]:
                disjoint.append(record)
        result[h] = {
            "observed": len(cohort), "clock_quarantined": quarantined[h],
            "pending": len(rows) - len(cohort) - quarantined[h],
            "all": effects(cohort), "disjoint_n": len(disjoint),
            "disjoint": effects(disjoint),
        }
    return result


def main():
    raw_rows, raw_div = read(LED), read(FNP)
    runtime = json.loads((ROOT / "RUNTIME_STATUS.json").read_text())
    path = ROOT / "data/OUTCOME_DETAIL_LEDGER.csv"
    details = read(path) if path.is_file() else []
    now = datetime.now(UTC).replace(microsecond=0)
    rows, div, excluded = filter_consumer_rows(raw_rows, raw_div, runtime, outcome_details=details, as_of=now)
    y, w, _ = now.isocalendar()
    ids = [c["id"] for c in json.loads(REG.read_text())["candidates"]]
    perf = {cid: {h: metrics(rows, cid, h) for h in outcome_gate.HORIZONS} for cid in ids}
    mats = resolved_pairs(rows, div)
    challengers=['C08_SIMPLE_3_ETF','C09_SIMPLE_3_ETF_LEVERAGE','C10_STABLECOIN_CHALLENGER','C11_CFGI_CHALLENGER','C12_FULL_STACK']
    report={'contract':'SHARED_ROW_TOURNAMENT_WEEKLY_v1','authority':'RESEARCH_ONLY_NON_CANONICAL','generated_at_utc':now.replace(microsecond=0).isoformat().replace('+00:00','Z'),'iso_year':y,'iso_week':w,'status':'COLLECTING' if not rows else 'EVALUATING','eligible_rows_total':len(rows),'consensus_rows':sum(1 for r in rows if len(set(json.loads(r.get('candidate_decisions') or '{}').values()))<=1),'divergences_total':len(div),'matured':mats,'candidate_performance':perf,'incremental_value_matrix':[incr(rows,'C07_SIMPLE_3',x) for x in challengers],'tail_error_prevention':{'status':'UNAVAILABLE' if not any(mats.values()) else 'EVALUATE_FROM_MATURED_DIVERGENCES','n':len(div)},'consumer_integrity_filter':{'raw_rows':len(raw_rows),'raw_divergences':len(raw_div),'excluded':excluded},'architecture_gate':'INSUFFICIENT_EVIDENCE',
            'dependence_census':dependence_census(rows,runtime),
            'decision_quality_not_proven':True,
            'binary_outcome_semantics':TARGET_OUTCOME,
            'endpoint_clock':'FIRST_SETTLED_HOURLY_CLOSE_V1',
            'broad_altcoin_takeoff_scored':False,'cycle_exit_scored':False,
            'holder_vs_cash_after_cost_evaluated':False,
            'canonical_effect':False}
    # Pair raw receipts only for admitted parents. Validate again before
    # classifying quarantined horizons separately from missing outcomes.
    admitted = {r["event_id"] for r in rows}
    cohort = [r for r in raw_rows if r["event_id"] in admitted]
    try:
        report["component_vetoes"] = {
            "status": "DESCRIPTIVE_ONLY",
            "candidate": "C07_SIMPLE_3",
            "unit": "ADMITTED_PARENT_NOT_PAIRWISE_COPIES",
            "horizons": component_effects(cohort, details, now),
        }
    except (ValueError, KeyError, TypeError, OverflowError):
        report["component_vetoes"] = {"status": "UNKNOWN_INVALID_EVIDENCE"}
    pairing = report["component_vetoes"]
    lines = ["", "## C07 component checks on ETH/BTC", "",
             "Observed parents, pending parents and disjoint paths. Each path includes both endpoint bars.",
             "Counts below show avoided false positives / additional false negatives on disjoint paths.",
             "These are descriptive comparisons. No verified independent shock count or economic edge.", ""]
    if pairing["status"] == "DESCRIPTIVE_ONLY":
        for horizon, sample in pairing["horizons"].items():
            lines.append(f"- {horizon} has {sample['observed']} observed, {sample['clock_quarantined']} clock-quarantined, {sample['pending']} pending and {sample['disjoint_n']} disjoint.")
            for cid, name in (("C04_ETHBTC_BREADTH", "BTC dominance"), ("C05_ETHBTC_BTCD", "breadth"), ("C06_BREADTH_BTCD", "ETH/BTC")):
                c = sample["disjoint"][cid]
                lines.append(f"  - Adding {name} to {cid} gives {c['avoided_fp']} / {c['added_fn']}.")
    else:
        lines.append("Component evidence unavailable.")
    block_count=report["dependence_census"]["fixed_28d_calendar_block_n"]
    OUT.mkdir(parents=True,exist_ok=True); name=f'SHARED_ROW_TOURNAMENT_WEEKLY_{y}-W{w:02d}.json'; (OUT/name).write_text(json.dumps(report,indent=2,sort_keys=True)+'\n'); (OUT/'LATEST.json').write_text(json.dumps(report,indent=2,sort_keys=True)+'\n')
    (OUT/'LATEST.md').write_text(f'# Shared Row Tournament Weekly\n\n- Week: `{y}-W{w:02d}`\n- Eligible rows: **{len(rows)}**\n- Divergences: **{len(div)}**\n- Matured 24h / 72h / 7d: **{mats["24h"]} / {mats["72h"]} / {mats["7d"]}**\n- Architecture gate: `INSUFFICIENT_EVIDENCE`\n- 28-day calendar blocks: **{block_count}** (NOT independent market shocks)\n- Independent market-shock N: `UNKNOWN`\n- Outcome: ETH/BTC forward relative return positive, NOT broad altseason takeoff or exit\n\nRow-based precision and recall are DESCRIPTIVE ONLY; no statistical or economic winner is permitted.\n' + '\n'.join(lines) + '\n')
    print(json.dumps({'status':'PASS','report':str(OUT/name),'eligible_rows':len(rows),'divergences':len(div)},sort_keys=True))
if __name__=='__main__':main()

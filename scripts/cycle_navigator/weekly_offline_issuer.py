"""API-free, source-first weekly CN scenario issuer (existing owner #1516).

Forecasts are uncertain hypotheses. This is not replay, measured economic edge,
an API response, a trade action or an override of archived prior forecasts.
"""
from __future__ import annotations
from copy import deepcopy
from datetime import date, datetime
import math

from scripts.cycle_navigator.daily_price_journey import (
    INHERITED_BASIS, OFFLINE_ISSUER_METHOD, issue_time, protection_inherited, risk_age_days, utc_stamp)

METHOD = OFFLINE_ISSUER_METHOD
DIM_IDS = ("REGIME_RESILIENCE", "LEADERSHIP", "ROTATION_TRANSMISSION",
           "BREADTH_PERSISTENCE", "FLOW_QUALITY_FRAGILITY")
DOWN_SEQ = (-.7, -.55, .35, -.45, .9, .65, -.3)
UP_SEQ = (.7, .55, -.35, .45, -.9, -.65, .3)


def _risk_clock(previous, issue, origin, as_of):
    """Label-only provenance of the carried protection state (CN repair item 1, risk-clock truth).

    ``origin`` is the publisher's hash-bound walk (daily_price_journey.origin_for_week_dir) from the prior issue.
    When it is not supplied (a direct caller), the prior package alone decides: a prior that evaluated the state
    is the origin; a prior that carried it (explicit state_basis, or the offline METHOD for packages that predate
    the field) can only pass on its own declaration, marked unverified. A supplied but unresolved walk never falls
    back to a declaration. This issuer has no weekly risk assessor, so the state is always NOT_RENEWED.
    """
    prior_issue = int(previous["issue_number"])
    prior_protection = (previous.get("decision_projection") or {}).get("protection") or {}
    origin_issue, evaluated, chain = None, None, None
    if isinstance(origin, dict) and origin.get("status") == "RESOLVED":
        prior_chain = origin.get("chain_issue_numbers")
        if (type(origin.get("issue_number")) is int and isinstance(prior_chain, list) and prior_chain
                and prior_chain[0] == prior_issue and prior_chain[-1] == origin["issue_number"]):
            origin_issue, evaluated = origin["issue_number"], origin.get("evaluated_at_utc")
            chain = [issue] + prior_chain
            resolution = {"status": "RESOLVED", "method": "HASH_BOUND_IMMEDIATE_PREDECESSOR_WALK"}
        else:
            resolution = {"status": "UNRESOLVED", "reason": "ORIGIN_NOT_FOR_PRIOR_ISSUE"}
    elif isinstance(origin, dict):
        resolution = {"status": "UNRESOLVED", "reason": str(origin.get("reason") or "UNKNOWN")}
    elif not protection_inherited(previous, require_projection_contract=False):
        prior_clock = issue_time(previous)
        origin_issue, evaluated, chain = prior_issue, (utc_stamp(prior_clock) if prior_clock else None), [issue, prior_issue]
        resolution = {"status": "RESOLVED", "method": "PRIOR_ISSUE_EVALUATED"}
    elif (prior_protection.get("state_basis") == INHERITED_BASIS
          and type(prior_protection.get("inherited_from_issue_number")) is int):
        origin_issue = prior_protection["inherited_from_issue_number"]
        stated = prior_protection.get("risk_last_evaluated_at_utc")
        evaluated = stated if isinstance(stated, str) else None
        resolution = {"status": "DECLARED_BY_PRIOR_UNVERIFIED", "method": "PRIOR_ISSUE_DECLARATION"}
    else:
        resolution = {"status": "UNRESOLVED", "reason": "PRIOR_CARRIED_STATE_ORIGIN_UNKNOWN"}
    if chain is not None:
        resolution.update({"chain_issue_numbers": chain, "issues_carried": len(chain) - 1})
    as_of_ok = isinstance(as_of, datetime) and as_of.utcoffset() is not None
    return {
        "state_basis": INHERITED_BASIS,
        "inherited_from_issue_number": origin_issue,
        "risk_last_evaluated_at_utc": evaluated,
        "risk_age_days": risk_age_days(evaluated, as_of) if as_of_ok else None,
        "risk_age_as_of_utc": utc_stamp(as_of) if as_of_ok else None,
        "renewal": {"status": "NOT_RENEWED", "reason": "NO_WEEKLY_RISK_ASSESSOR"},
        "risk_origin": resolution,
    }


def build_offline_value(context, baseline, previous, year, week, issue, public_issue,
                        protection_origin=None, as_of=None):
    source = context.get("completed_week_hourly_capture") or {}
    mm = context.get("master_monday_pointer") or {}
    diag = source.get("hourly_gap_diagnostics") or {}
    if (source.get("contract") != "WEEKLY_RAW_CALIBRATION_PACK_v3"
        or source.get("readiness") != "READY"
        or source.get("iso_year") != mm.get("iso_year")
        or source.get("iso_week") != mm.get("iso_week")
        or diag.get("observed_hours") != 168 or diag.get("missing_hour_count") != 0
        or not source.get("source_capture_paths")):
        raise ValueError("CN_OFFLINE_SOURCE_UNQUALIFIED")
    if (baseline.get("status") != "READY" or
        baseline.get("target_iso_year") != year or baseline.get("target_iso_week") != week or
        baseline.get("anchor_contiguous") is not True):
        raise ValueError("CN_OFFLINE_BASELINE_UNQUALIFIED")
    if previous is None or previous.get("contract") != "CYCLE_NAVIGATOR_MACHINE_PACKAGE_v1":
        raise ValueError("CN_OFFLINE_PRIOR_ISSUE_UNAVAILABLE")
    week_id = "%04d-W%02d" % (year, week)
    assets, weekly_ranges = {}, {}
    moves = {}
    for asset in ("BTC", "ETH"):
        completed = source["hourly_sequence"][asset.lower()]["week_range"]
        predicted = baseline["assets"][asset]
        if predicted.get("status") != "READY":
            raise ValueError("CN_OFFLINE_ASSET_BASELINE_UNAVAILABLE:" + asset)
        anchor, opened = float(completed["close"]), float(completed["open"])
        low, high = float(predicted["low"]), float(predicted["high"])
        if (not all(math.isfinite(x) for x in (anchor, opened, low, high))
            or not 0 < low < anchor < high or opened <= 0):
            raise ValueError("CN_OFFLINE_NONFINITE_OR_INCONSISTENT:" + asset)
        weekly_ranges[asset] = (round(low, 2), round(high, 2))
        drift = anchor / opened - 1
        moves[asset] = drift
        scale = min(.017, max(.005, abs(drift)/7))
        seq = DOWN_SEQ if drift < 0 else UP_SEQ
        reason = ("retest, tentative stabilization, renewed test, conditional late recovery"
                  if drift < 0 else
                  "continuation, possible pullback, support test, tentative recovery")
        total_width = high-low
        current = anchor
        closes, intervals = [], []
        for i, factor in enumerate(seq, 1):
            current = max(low + .10*total_width,
                          min(high - .10*total_width, current*(1+scale*factor)))
            half = total_width*(.13+.012*i)
            a, b = round(max(low, current-half),2), round(min(high, current+half),2)
            center = round(current,2)
            if not a < center < b:
                raise ValueError("CN_OFFLINE_DAILY_BOUNDS_INVALID")
            closes.append(dict(day=i,expected_close=center,low=a,high=b))
            intervals.append(dict(day=i,low=a,high=b,
              why="Day %d: %s. Conditional source-week volatility scenario, not a known future outcome." % (i,reason),
              invalidate_if="Source-qualified price breaks the frozen weekly envelope or the conditional sequence fails."))
        assets[asset] = dict(close=closes, range=intervals)
    bearish = moves["BTC"] < 0 or moves["ETH"] < 0
    bias = "LEAN_BEARISH" if bearish else "LEAN_BULLISH"
    week_text = ("Previous BTC/ETH week declined. Conditional early retest, midweek stabilization and possible late recovery."
                 if bearish else
                 "Previous BTC/ETH week rose. Conditional early extension, midweek support test and possible late recovery.")
    week_text += " Prices are pre-outcome deterministic hypotheses with uncalibrated uncertainty, not API model predictions."
    medium = "No verified 2–3-week numeric price path or confirmed broad altcoin rotation; no timing guarantee."
    long = "4–8-week price sequence and established market cycle phase remain UNAVAILABLE."
    freeze = deepcopy(previous["forecast_freeze"])
    freeze.update({
        "btc_range_low": weekly_ranges["BTC"][0],
        "btc_range_high": weekly_ranges["BTC"][1],
        "eth_range_low": weekly_ranges["ETH"][0],
        "eth_range_high": weekly_ranges["ETH"][1],
        "price_quote": {"BTC":"USDT","ETH":"USDT"},
        "forecast_horizon_days":7,
        "daily_price_path": {"contract":"CN_FROZEN_DAILY_PRICE_PATH_v1","forecast_week":week_id,
            **{a:dict(status="PUBLISHED",reason="API-free owner-authorized uncertain scenario; independently verified source gate still required.",points=assets[a]["close"]) for a in assets}},
        "daily_range_plan":{"contract":"CN_FROZEN_DAILY_RANGE_PLAN_v1","forecast_week":week_id,
            **{a:dict(status="PUBLISHED",reason="Day-specific source-week volatility hypothesis.",points=assets[a]["range"]) for a in assets}},
        "ethbtc_condition":"Durable ETH-relative leadership remains unverified; no forced ETH/BTC daily target.",
        "breadth_condition":"Persistent broad altcoin participation not verified by source-week BTC/ETH alone.",
        "structural_calls":[
            "REGIME_RESILIENCE: test whether source-week pressure stabilizes.",
            "LEADERSHIP: require independently observed ETH-relative strength.",
            "ROTATION_TRANSMISSION: do not infer microcap handoffs.",
            "BREADTH_PERSISTENCE: broad altseason remains unconfirmed.",
            "FLOW_QUALITY_FRAGILITY: retained venue spot flow is not market-wide flow."],
    })
    windows = {"day_1_2":(0,2),"day_3_4":(2,4),"day_5_7":(4,7)}
    freeze["intraday_map"] = {}
    for window,(first,stop) in windows.items():
        phrases=[]
        for asset in ("BTC","ETH"):
            daily=assets[asset]["close"][first:stop]
            lo=min(x["low"] for x in daily);hi=max(x["high"] for x in daily)
            phrases.append("%s $%.2f–$%.2f" % (asset,lo,hi))
        freeze["intraday_map"][window]="; ".join(phrases)+". Original daily scenario envelope aggregation, never reverse interpolation."
    dims = [
        "Previous-week price weakness admits another retest, not a guaranteed breakdown.",
        "ETH/BTC leadership is not established by source OHLC alone.",
        "Large, mid and microcap transmission require different independently admitted data.",
        "No verified durable broad participation in this deterministic issue.",
        "Hourly venue taker data are not proof of global buying or distribution.",
    ]
    freeze["market_structure_analysis"]={
        "contract":"CN_PUBLIC_MARKET_STRUCTURE_ANALYSIS_v1","status":"FROZEN_WEEK_AHEAD_ANALYSIS",
        "public_issue_number":public_issue,"forecast_week":week_id,"scoring_authority":False,
        "dimensions":[{"id":k,"label":k.replace("_"," ").title(),"analysis":txt} for k,txt in zip(DIM_IDS,dims)],
        "invariants":["Analysis only, no market structure accuracy claim.","No portfolio action."]}
    freeze["bull_bear_scale"]={
        "contract":"CN_PUBLIC_BULL_BEAR_SCALE_v1","public_issue_number":public_issue,
        "forecast_week":week_id,"semantics":"EVIDENCE_BALANCE_NOT_PROBABILITY",
        "horizons":{h:{"bull":4 if bearish else 6,"bear":6 if bearish else 4,
                       "bias":bias,"summary":week_text if h!="2_3w" else medium}
                    for h in ("1_3d","5_7d","2_3w")},
        "invariants":["Evidence balance not probability.","No independent economic edge."]}
    # Independent actual W45 containment scoring, no false structural grading.
    prior=previous["forecast_freeze"]
    expected=[]
    for k in ("btc_range","eth_range"):
        if prior.get(k+"_low") is not None and prior.get(k+"_high") is not None: expected.append(k)
    if prior.get("ethbtc_condition"): expected.append("ethbtc_condition")
    if prior.get("breadth_condition"): expected.append("breadth_condition")
    expected += ["structural_call_"+str(i) for i,s in enumerate(prior.get("structural_calls") or [],1) if s]
    expected += ["intraday_"+w for w in windows if str((prior.get("intraday_map") or {}).get(w) or "").strip().upper() != "UNAVAILABLE"]
    scored={}
    for k in ("btc_range","eth_range"):
        actual=source["hourly_sequence"][k[:3]]["week_range"]
        lo,hi=prior.get(k+"_low"),prior.get(k+"_high")
        if lo is not None and hi is not None:
            yes=float(lo)<=float(actual["low"]) and float(actual["high"])<=float(hi)
            scored[k]=(yes,"%s actual %.2f–%.2f; prior freeze %.2f–%.2f"%(k,actual["low"],actual["high"],lo,hi))
    rows=[]
    for k in expected:
        t=scored.get(k)
        rows.append(dict(parameter_id=k,status=("SUPPORTED" if t[0] else "CONTRADICTED") if t else "NOT_EVALUABLE",
            score=(100 if t[0] else 0) if t else None,
            evidence=t[1] if t else "Not independently evaluated, no invented scoring."))
    count=sum(x["score"] is not None for x in rows)
    eval_={"score_status":"REPRODUCIBLE",
           "public_continuity_score":sum(x["score"] for x in rows if x["score"] is not None)/count if count else None,
           "price_range_score":100*sum(t[0] for t in scored.values())/len(scored) if scored else None,
           "structural_score":None,"decision_utility_score":None,"parameter_scores":rows,
           "parameter_coverage_pct":round(100*count/len(rows),6) if rows else 0,
           "strengths":["Prior weekly BTC/ETH ranges scored against completed 168h source."],
           "misses":["Unadmitted structure and intraday analysis remain NOT_EVALUABLE rather than fabricated."],
           "method_note":"REPRODUCIBLE partial-range-only completed-week test; excludes non-evaluable parameters, with explicitly limited coverage."}
    decision=deepcopy(previous["decision_projection"])
    decision["next_1_3d"]={"direction":"DOWN" if bearish else "UP","summary":week_text}
    decision["next_5_7d"]={"direction":"MIXED","summary":"Conditional late-week recovery or failure of the retest; no guaranteed turning day."}
    decision["next_2_3w"]={"direction":"NO_EDGE","summary":medium}
    month=decision["next_21_30d"]
    month.update({"direction":"NO_EDGE","btc_direction":"NO_EDGE","eth_direction":"NO_EDGE",
                  "ethbtc_direction":"NO_EDGE","regime_destination":"NO_EDGE","confidence":"UNKNOWN",
                  "action_posture":"WAIT","summary":"No source-qualified month-ahead numeric price forecast.",
                  "expected_path":"Wait for source-qualified breadth and ETH/BTC confirmation.",
                  "falsification":["Independent durable broad expansion.","Independent persistent contraction."]})
    month["scenarios"]=[{"label":k,"weight_pct":w,"thesis":t} for k,w,t in
       [("BASE",50,"No proven edge."),("BULL",25,"Broad recovery confirms."),("BEAR",25,"Contraction persists.")]]
    decision["weeks_4_8"].update({"direction":"UNAVAILABLE","state":"UNCLEAR","warning":"NONE",
                                  "action_posture":"UNAVAILABLE","summary":long,
                                  "through_date":None,"horizon_days":None,"confidence":"UNKNOWN",
                                  "eta":"No supported transition window."})
    decision["protection"].update({"drivers":["Completed-week source price moves and bounded original weekly ranges."],
                                    "eta_window":"UNAVAILABLE","confidence_quality":"LOW",
                                    "invalidation":"Source-bound recovery and durable improved breadth weaken downside concern."})
    # K11 (2026-11-19): this issuer refreshes drivers only; pullback_risk_state, class and public text are carried
    # forward from the prior issue, not re-evaluated. Say so instead of presenting an inherited state as current.
    # CN repair item 1 (risk-clock truth): label-only fields; no band, price, path or forecast number changes.
    decision["protection"].update(_risk_clock(previous, issue, protection_origin, as_of))
    decision["issuer_method"] = METHOD
    lines=["# Cycle Navigator "+week_id,"","Method: "+METHOD,
           "ISSUED after completed source week. Original UTC issue/freeze clock is recorded by the publisher.",
           "Not backdated, not an AI answer, not a known outcome or calibrated investment edge.",
           "",week_text,"",
           "| UTC day | BTC expected close | BTC low/high | ETH expected close | ETH low/high | Sequence |",
           "|---|---:|---:|---:|---:|---|"]
    for i in range(7):
        stamp=date.fromordinal(date.fromisocalendar(year,week,1).toordinal()+i).isoformat()
        b=assets["BTC"]["close"][i];e=assets["ETH"]["close"][i]
        direction="UP" if i and b["expected_close"]>assets["BTC"]["close"][i-1]["expected_close"] else "DOWN/RETEST"
        lines.append("| %s | %.2f | %.2f–%.2f | %.2f | %.2f–%.2f | %s |"%
                    (stamp,b["expected_close"],b["low"],b["high"],e["expected_close"],e["low"],e["high"],direction))
    lines += ["","All price units USDT, independent quote integrity must pass before public daily admission.",
              "Daily uncertainty bands and expected close are separate original day-level hypotheses.",
              "## Day-window summary"] + [k+": "+v for k,v in freeze["intraday_map"].items()]
    lines += ["","## 2–3 weeks",medium,"","## 4–8 weeks",long]
    # CN repair item 2 (CN_PUBLIC_SELF_CALIBRATION_v1): the publisher supplies the scored prior week from
    # W49 on; it is text only and changes no forecast, band, score of record or protection field.
    if "prior_week_self_calibration" in context:
        from scripts.cycle_navigator.weekly_self_calibration import render_prior_week_section
        lines += render_prior_week_section(context["prior_week_self_calibration"])
    return {
        "status":"DEGRADED","status_reason_codes":["CONTINUITY_FALLBACK","COVERAGE_LIMITATION"],
        "issue_number":issue,"previous_issue_number":int(previous["issue_number"]),
        # K10: a deterministic rule, not a model (1-3d DOWN if BTC or ETH fell; 5-7d MIXED; 2-3w NO_EDGE; scaled path).
        "issuer_method":METHOD,
        "market_state":"MIXED_WITH_DOWNSIDE_PRESSURE" if bearish else "MIXED_WITH_UPSIDE_BIAS",
        "evaluation":eval_,
        "base_case_this_week":week_text,"base_case_2_3_weeks":medium,"base_case_4_8_weeks":long,
        "altseason_countdown":[{"phase":p,"window":w} for p,w in [
            ("Source-issued daily BTC/ETH scenario, altseason not confirmed",week_id),
            ("ETH relative leadership requires independent confirmation","2-3 weeks conditional"),
            ("Large and midcap rotation unverified","No valid ETA"),
            ("Microcap rotation unverified","No valid ETA")]],
        "rotation_ladder":[{"segment":k,"status":"UNCONFIRMED"} for k in ("BTC","ETH","LARGE","MID","MICRO")],
        "market_cycle_context":{"current_phase":"UNAVAILABLE",
              "why":"Original price source does not independently establish cycle phase.",
              "next_gate":"Confirm persistent relative strength and broad participation."},
        "forecast_freeze":freeze,"decision_projection":decision,
        "readable_markdown":"\n".join(lines),"x_ready_markdown":"\n".join(lines),
        "uncertainties":["Daily forecasts generated without API; deterministic source-based uncalibrated hypotheses.",
                         "Raw Binance quote attestation and source/PIT admission gates still apply.",
                         "Only selected previous-range rows scored, no invented structural outcomes.",
                         "No automated trading or false market-cycle authority."],
        "public_translations":[
          {"en":week_text,"da":"Afsluttet kildeuge angiver en betinget kurssekvens med risiko for test og mulig rekyl. Ikke en AI-beregnet eller kalibreret prognose."},
          {"en":medium,"da":"Ingen verificeret 2–3-ugers prissti eller bekræftet bred altcoin-rotation."},
          {"en":long,"da":"4–8-ugers prissti og markedsfase er ikke tilgængelige."}]
    }

# Detached insertion candidate for scripts/cycle_navigator/weekly_offline_issuer.py.
# Reuses the native OriginalSpotPriceProof type and its exact digest encoding.
from datetime import date, datetime, timedelta, timezone
import hashlib
import math
import re
from scripts.cycle_navigator.price_input_attestation import OriginalSpotPriceProof, _canonical, _clock


def admit_strategic_source(capture, proof, *, generated_unix, target_year, target_week):
    """Validate already-attested completed week at actual freeze, not slot time.
    Only the original publisher may supply the object from attest_completed_week.
    A Python type check is a guard, not a cryptographic proof of caller identity.
    Returns qualified per-asset OHLC or raises on a globally invalid source.
    No model invocation, forecast, publication or trading authority.
    """
    if type(proof) is not OriginalSpotPriceProof or type(generated_unix) is not int:
        raise ValueError('STRATEGIC_TYPED_SOURCE_REQUIRED')
    if type(target_year) is not int or type(target_week) is not int:
        raise ValueError('STRATEGIC_TARGET_WEEK_INVALID')
    end = datetime.combine(date.fromisocalendar(target_year,target_week,1),datetime.min.time(),timezone.utc)
    prior = (end-timedelta(days=7)).isocalendar()
    issue = datetime.fromtimestamp(generated_unix,timezone.utc)
    if not end <= issue <= end+timedelta(hours=48) or not end <= _clock(proof.attested_at_utc) <= issue:
        raise ValueError('STRATEGIC_SOURCE_CLOCK_INVALID')
    if proof.completed_week != f'{prior.year:04d}-W{prior.week:02d}' or not isinstance(capture,dict) or (capture.get('iso_year'),capture.get('iso_week')) != (prior.year,prior.week):
        raise ValueError('STRATEGIC_SOURCE_WEEK_MISMATCH')
    if hashlib.sha256(_canonical(capture)).hexdigest() != proof.completed_capture_sha256:
        raise ValueError('STRATEGIC_CAPTURE_HASH_MISMATCH')
    if not isinstance(proof.weekly_ohlc_sha256,str) or not re.fullmatch(r'[0-9a-f]{64}',proof.weekly_ohlc_sha256) or not proof.source_run_ids or any(type(i) is not int or i<=0 for i in proof.source_run_ids):
        raise ValueError('STRATEGIC_PROOF_IDENTITY_INVALID')
    diag = capture.get('hourly_gap_diagnostics') or {}
    if capture.get('contract') != 'WEEKLY_RAW_CALIBRATION_PACK_v3' or capture.get('readiness') != 'READY' or diag.get('observed_hours') != 168 or diag.get('missing_hour_count') != 0 or not capture.get('source_capture_paths'):
        raise ValueError('STRATEGIC_SOURCE_INCOMPLETE')
    assets = {}
    for asset in ('BTC','ETH'):
        if proof.quote_for(asset) != 'USDT':
            continue
        raw = ((capture.get('hourly_sequence') or {}).get(asset.lower()) or {}).get('week_range') or {}
        vals = [raw.get(k) for k in ('open','high','low','close')]
        if any(isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) or v<=0 for v in vals):
            continue
        o,h,l,c = vals
        if not l<=min(o,c)<=max(o,c)<=h:
            continue
        assets[asset] = {'quote':'USDT','open':o,'high':h,'low':l,'close':c}
    return {'assets':assets,'source_reference_at_utc':end.isoformat().replace('+00:00','Z'),
            'source_proof':proof.public_summary(),'generated_unix':generated_unix}


def build_strategic_target_clock(generated_unix, machine_issue_number):
    """Store once inside the ORIGINAL freeze before package/manifest serialization.
    Caller must use the publisher's actual generated_unix, never the slot or anchor clock.
    """
    if any(type(x) is not int or x<=0 for x in (generated_unix,machine_issue_number)):
        raise ValueError('STRATEGIC_CLOCK_IDENTITY_INVALID')
    origin = ((generated_unix+3599)//3600)*3600
    return {'contract':'CN_STRATEGIC_TARGET_CLOCK_v2','machine_issue_number':machine_issue_number,
            'generated_unix':generated_unix,'origin_unix':origin,
            'target_unix':{str(d):origin+d*86400 for d in (14,21,28,30)}}

STRATEGIC_METHOD_V2 = 'CN_OWNER_AUTHORIZED_API_FREE_STRATEGIC_v2'
STRATEGIC_TARGET_DAYS = (14, 21, 28, 30)
STRATEGIC_TARGET_QUOTES = {'BTC': 'USDT', 'ETH': 'USDT', 'ETHBTC': 'ETHUSDT/BTCUSDT'}

from copy import deepcopy
from math import log, exp, sqrt, isfinite

FIELD = 'strategic_forward_path_v2'
CLOCK = 'strategic_target_clock'


def _direction(base, ref):
    return 'UP' if base > ref else 'DOWN' if base < ref else 'SIDEWAYS'


def _asset_path(o):
    ref = o['close']
    center = (log(o['high']) + log(o['low'])) / 2
    width = (log(o['high']) - log(o['low'])) / 2
    result = []
    for d in range(1, 31):
        base_log = log(ref) + (center-log(ref)) * (1-2**(-d/14))
        base = exp(base_log) if o['low'] != o['high'] else ref
        sensitivity = width*sqrt(d/7)
        bull, bear = exp(base_log+sensitivity), exp(base_log-sensitivity)
        if o['low'] == o['high']:
            bull = bear = ref
        result.append({'day':d,'base':base,'bull':bull,'bear':bear})
    return ref, result, _direction(ref,o['open'])


def _cross(btc,eth):
    return eth[0]/btc[0], [dict(day=b['day'],base=e['base']/b['base'],bull=e['bull']/b['bear'],bear=e['bear']/b['bull']) for b,e in zip(btc[1],eth[1])], None


def finalize_strategic(value, capture, proof, *, generated_unix, target_year, target_week):
    """Original publisher calls once AFTER quarantine and BEFORE serialization.
    Separate versioned numeric lane; existing legacy checkpoint directions unchanged.
    No numeric path when source admission fails, even after prior v2 issue.
    """
    out = deepcopy(value)
    freeze, projection = out['forecast_freeze'],out['decision_projection']
    if out.get('issuer_method') != METHOD or projection.get('issuer_method') != METHOD:
        raise ValueError('STRATEGIC_LEGACY_ISSUER_METHOD_MISMATCH')
    for obj in (freeze,projection):
        obj.pop(FIELD,None)
        obj.pop(CLOCK,None)
    clock = build_strategic_target_clock(generated_unix,out['issue_number'])
    source = None
    try:
        source = admit_strategic_source(capture,proof,generated_unix=generated_unix,target_year=target_year,target_week=target_week)
    except (ValueError,TypeError,RuntimeError,OverflowError,OSError):
        pass
    paths = {}
    if source:
        for a,o in source['assets'].items():
            try:
                paths[a] = _asset_path(o)
            except (ValueError,OverflowError,ZeroDivisionError):
                pass
        if 'BTC' in paths and 'ETH' in paths:
            try:
                paths['ETHBTC'] = _cross(paths['BTC'],paths['ETH'])
            except (ValueError,OverflowError,ZeroDivisionError):
                pass
    assets = {}
    for a,quote in STRATEGIC_TARGET_QUOTES.items():
        result = paths.get(a)
        valid = result is not None and isfinite(result[0]) and result[0]>0 and len(result[1])==30 and all(all(isfinite(p[k]) and p[k]>0 for k in ('base','bull','bear')) and p['bear']<=p['base']<=p['bull'] for p in result[1])
        if not valid:
            assets[a] = {'status':'UNAVAILABLE','quote':quote,'targets':{str(d):{'status':'UNAVAILABLE','target_unix':clock['target_unix'][str(d)]} for d in STRATEGIC_TARGET_DAYS},'path':[]}
            continue
        ref, points, momentum = result
        points = [{**p,'target_unix':clock['origin_unix']+p['day']*86400} for p in points]
        assets[a] = {'status':'EXPERIMENTAL','quote':quote,'source_reference':ref,'source_reference_at_utc':source['source_reference_at_utc'],'path':points,'targets':{str(d):{**points[d-1],'status':'EXPERIMENTAL','direction':_direction(points[d-1]['base'],ref),'flat_baseline':ref,'prior_week_momentum_direction':momentum} for d in STRATEGIC_TARGET_DAYS}}
    payload = {'contract':'CN_STRATEGIC_FORWARD_PATH_v2','method':STRATEGIC_METHOD_V2,'status':'EXPERIMENTAL' if any(a['status']=='EXPERIMENTAL' for a in assets.values()) else 'UNAVAILABLE','source_proof':source['source_proof'] if source else None,'semantics':'TERMINAL_SENSITIVITY_NOT_CALIBRATED_INTERVAL_OR_INTRAPERIOD_EXTREMA','reference_semantics':'PREVIOUS_COMPLETED_WEEK_CLOSE_NOT_ISSUE_PRICE','authority':{'portfolio_execution':False,'edge_validated':False,'scientific_promotion':False},'assets':assets}
    freeze[CLOCK]=clock
    freeze[FIELD]=payload
    # Keep the legacy 21–30d/4–8w fields and scorer contract distinct. Never
    # score a 28d terminal forecast on a legacy 7/14/21/30 checkpoint.
    projection[FIELD]={'contract':payload['contract'],'status':payload['status'],'targets':{a:r['targets'] for a,r in assets.items()},'source':'forecast_freeze.'+FIELD}
    # The outer weekly issuer still owns unchanged v1 seven-day and constant
    # legacy NO_EDGE calls. Version only the additive strategic payload; changing
    # the outer method would relabel legacy abstentions and risk lineage.
    # Retain exact v1 protection and seven-day data; append explicit lane text.
    for key in ('readable_markdown','x_ready_markdown'):
        text = out[key]
        lines=['','## Experimental strategic targets (source reference, not issue-to-target return)',
               'Strategic method: '+STRATEGIC_METHOD_V2]
        for a,r in assets.items():
            t=r['targets']['28']
            lines.append(f"{a} 28d: {t['direction']} / {t['base']:.6g} {r['quote']}" if t['status']=='EXPERIMENTAL' else f'{a} 28d: UNAVAILABLE')
        lines.append('Terminal sensitivity scenarios; no calibrated probabilities, regime claim or portfolio authority. Legacy checkpoint lane unchanged.')
        out[key]=text+'\n'.join(lines)
    return out

"""Offline extension of the existing Shadow V2 output; no model call or issuer.

A candidate is an analytical balance, NOT a probability or a validated edge.
Raw inputs are owner-supplied; hashes establish consistency, not authenticity.
"""
from copy import deepcopy
from datetime import timedelta
import hashlib
import json

from forward_conviction_preflight import utc, digest

CONTRACT = "SHADOW_FORWARD_CONVICTION_EXTENSION_v1"
LEGACY = "SHADOW_COMPASS_V2_MODEL_OUTPUT_v1"
HORIZONS = {"72h": 72, "168h": 168}
# One family per source mechanism, not one vote per field or provider alias.
FAMILIES = {
    "PRICE": (("spot_hourly", "hourly_market"), ("live_market", "hourly_market")),
    "PARTICIPATION": (("rich_breadth_aggregate", "breadth"), ("current_breadth", "breadth"),
                      ("capitalization_transmission_proxy", "breadth"), ("btc_dominance", "btc_dominance")),
    "LIQUIDITY": (("settled_etf", "settled_etf"), ("stablecoin_liquidity", "stablecoin_liquidity")),
    "POSITIONING": (("derivatives_hourly", "derivatives"), ("derivatives_live_anchor", "derivatives")),
    "REGIME": (("macro", "macro_risk"), ("sentiment", "sentiment")),
}
INSTRUCTIONS = (
    "Extend the same Shadow V2 analysis, not a second model or vote. For 72h and 168h "
    "report the cumulative market-path thesis from the issue clock through that endpoint, not "
    "the probability of a positive close or a path-extrema forecast. Bull is an integer 1..99 "
    "expressing relative analytical support, not expected return or statistical probability. "
    "Use the full scale only when justified; do not force variety. Explain the main countercase "
    "and falsifier; cite only supplied eligible family identifiers. Shared CN context is not another "
    "independent vote. Missing or contradictory evidence can require NO_EDGE with null score. "
    "Confidence is separate from the score. Never infer a longer window or portfolio authority."
)


def canonical(doc):
    return (json.dumps(doc, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                       allow_nan=False) + "\n").encode()


def sha(doc):
    return hashlib.sha256(canonical(doc)).hexdigest()


def extension_schema(legacy_schema):
    """Prepare a versioned *draft* of the existing schema, preserving its rows."""
    schema = deepcopy(legacy_schema)
    props = schema["properties"]
    if (props["contract"].get("const") != LEGACY or
            set(props["horizons"]["properties"]) != {"12h", *HORIZONS} or
            "forward_conviction" in props):
        raise ValueError("LEGACY_SCHEMA")
    row = {"type": "object", "additionalProperties": False,
           "required": ["state", "bull", "confidence", "families", "countercase", "falsifier"],
           "properties": {
               "state": {"type": "string", "enum": ["DIRECTIONAL", "BALANCED", "NO_EDGE"]},
               "bull": {"type": ["integer", "null"], "minimum": 1, "maximum": 99},
               "confidence": {"type": "string", "enum": ["LOW", "MEDIUM", "HIGH"]},
               "families": {"type": "array", "items": {"type": "string", "enum": list(FAMILIES)}, "maxItems": len(FAMILIES)},
               "countercase": {"type": "string"}, "falsifier": {"type": "string"}}}
    props["contract"]["const"] = CONTRACT
    props["forward_conviction"] = {"type": "object", "additionalProperties": False,
                                   "required": list(HORIZONS), "properties": {h: deepcopy(row) for h in HORIZONS}}
    schema["required"].append("forward_conviction")
    return schema


def input_context(input_value, expected_sha):
    if input_value.get("contract") != "SHADOW_COMPASS_V2_INPUT_v1":
        raise ValueError("INPUT_CONTRACT")
    if input_value.get("input_sha256") != digest(expected_sha) or sha({k:v for k,v in input_value.items() if k != "input_sha256"}) != expected_sha:
        raise ValueError("INPUT_DIGEST")
    issued = utc(input_value["issued_at_utc"])
    bindings = input_value["source_bindings"]
    auto, cn = bindings["auto_market_state"], bindings["cycle_navigator"]
    digest(auto["packet_sha256"])
    if utc(auto["packet_generated_at_utc"]) > issued:
        raise ValueError("INPUT_CLOCK")
    if cn.get("status") != "PASS" or cn.get("decision_projection_source") != "MACHINE_PACKAGE":
        raise ValueError("CN_BINDING")
    digest(cn["machine_package_sha256"])
    market, health = input_value["market"], input_value["data_health"]
    states = health["source_health"]
    eligible = {family: [field for field, lane in fields if states.get(lane, {}).get("status") == "PASS"
                         and isinstance(market.get(field), dict) and market[field]]
                for family, fields in FAMILIES.items()}
    eligible = {k:v for k,v in eligible.items() if v}
    return issued, eligible, health.get("decision_context_status")


def project(input_value, expected_sha, model_output):
    """Validate the new section only; original owner must validate legacy rows too.

    This is detached analysis, never issuance. Cannot authenticate model origin,
    source first-known, freshness, actual use of a cited input or forecast skill.
    """
    issued, eligible, health = input_context(input_value, expected_sha)
    if (set(model_output) != {"contract", "horizons", "cross_horizon_summary", "global_missing_evidence", "forward_conviction"} or
            model_output.get("contract") != CONTRACT or set(model_output["forward_conviction"]) != set(HORIZONS)):
        raise ValueError("EXTENSION_CONTRACT")
    legacy = model_output["horizons"]
    if set(legacy) != {"12h", *HORIZONS}:
        raise ValueError("LEGACY_HORIZONS")
    rows = {}
    for h, hours in HORIZONS.items():
        row = model_output["forward_conviction"][h]
        if set(row) != {"state", "bull", "confidence", "families", "countercase", "falsifier"}:
            raise ValueError("ROW_SHAPE")
        state, bull, conf, families = (row[k] for k in ("state", "bull", "confidence", "families"))
        direction = legacy[h]["direction"]
        if direction not in ("UP", "DOWN", "MIXED", "SIDEWAYS", "NO_EDGE") or conf not in ("LOW", "MEDIUM", "HIGH"):
            raise ValueError("DIRECTION_CONFIDENCE")
        if (not isinstance(families, list) or any(type(f) is not str or f not in eligible for f in families)
                or len(set(families)) != len(families)):
            raise ValueError("FAMILY_REFERENCE")
        if any(not isinstance(row[k], str) or not row[k].strip() for k in ("countercase", "falsifier")):
            raise ValueError("COUNTERCASE")
        if state == "NO_EDGE":
            if bull is not None:
                raise ValueError("NO_EDGE_NUMBER")
        elif state in ("DIRECTIONAL", "BALANCED"):
            if type(bull) is not int or not 1 <= bull <= 99 or not families:
                raise ValueError("BALANCE")
            if state == "DIRECTIONAL" and not ((direction == "UP" and bull > 50) or (direction == "DOWN" and bull < 50)):
                raise ValueError("DIRECTION_BALANCE_MISMATCH")
            if state == "BALANCED" and (bull != 50 or direction not in ("MIXED", "SIDEWAYS")):
                raise ValueError("BALANCED_MISMATCH")
        else:
            raise ValueError("STATE")
        # Conservative draft quality guard, not learned weights or independent votes.
        if conf == "HIGH" and (health != "PASS" or len(families) < 3):
            raise ValueError("HIGH_CONFIDENCE_UNSUPPORTED")
        if bull is not None and abs(bull-50) >= 40 and (conf != "HIGH" or set(families) != set(FAMILIES)):
            raise ValueError("EXTREME_BALANCE_UNSUPPORTED")
        rows[h] = {"state": state, "bull": bull, "bear": None if bull is None else 100-bull,
                   "confidence": conf, "family_refs": {f: eligible[f] for f in families},
                   "countercase": row["countercase"], "falsifier": row["falsifier"],
                   "direction": direction, "start_utc": input_value["issued_at_utc"],
                   "end_utc": (issued+timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                   "semantics": "CUMULATIVE_MARKET_PATH_ANALYTICAL_BALANCE_NOT_PROBABILITY"}
    return {"contract": CONTRACT, "status": "DETACHED_UNQUALIFIED_CANDIDATE", "input_sha256": expected_sha,
            "model_output_sha256": sha(model_output), "rows": rows, "unsupported_windows": ["14_20d", "21_30d", "30_60d"],
            "probability": None, "scientific_admission": False, "production_authority": False,
            "first_known_authenticated": False, "independent_votes": False, "trading_authority": False}

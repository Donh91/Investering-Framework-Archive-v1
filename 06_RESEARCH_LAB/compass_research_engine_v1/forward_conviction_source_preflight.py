"""Read-only source capability inventory; no forecasting or outcome authority.

Input bytes must be independently pinned by the caller. A matching digest is
byte consistency only, not a proof of first-known time or source independence.
"""
import hashlib
import json
from datetime import datetime, timedelta, timezone

from forward_conviction_preflight import WINDOWS, digest, finite, utc

ROLES = {
    "official": "OFFICIAL_DAILY_COMPASS_v1",
    "shadow": "SHADOW_COMPASS_V2_FORECAST_v1",
    "weekly": "CYCLE_NAVIGATOR_MACHINE_PACKAGE_v1",
    "strategic": "STRATEGIC_COMPASS_ANCHOR_v1",
    "memory": "KOMPAS_LIVE_WEEK_MEMORY_v1",
}
DIRECTIONS = {"UP", "DOWN", "MIXED", "SIDEWAYS", "NO_EDGE", "UNAVAILABLE"}


def _unique(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError("DUPLICATE_KEY")
        out[key] = value
    return out


def _constant(_):
    raise ValueError("NONFINITE_JSON")


def _float(value):
    result = float(value)
    return finite(result, -1.7976931348623157e308, 1.7976931348623157e308)


def read_pinned(raw, expected_sha, role):
    if type(raw) is not bytes or hashlib.sha256(raw).hexdigest() != digest(expected_sha):
        raise ValueError("BYTE_PIN_MISMATCH")
    doc = json.loads(raw, object_pairs_hook=_unique, parse_constant=_constant, parse_float=_float)
    if not isinstance(doc, dict) or doc.get("contract") != ROLES[role]:
        raise ValueError("SOURCE_CONTRACT")
    return doc


def _clock(doc, cutoff):
    issued = utc(doc["issued_at_utc"])
    if issued > cutoff:
        raise ValueError("FUTURE_ISSUE")
    return issued


def _direction(row, field):
    direction = row.get(field)
    if direction not in DIRECTIONS:
        raise ValueError("SOURCE_DIRECTION")
    return direction


def _lineage(doc, role):
    bindings = doc["source_bindings"]
    cn = bindings["cycle_navigator"]
    if cn.get("status") != "PASS" or cn.get("decision_projection_source") != "MACHINE_PACKAGE":
        raise ValueError("CN_BINDING_UNSUPPORTED")
    value = cn["machine_package"]["content_sha256"] if role == "official" else cn["machine_package_sha256"]
    _clock({"issued_at_utc": bindings["auto_market_state"]["packet_generated_at_utc"]}, utc(doc["issued_at_utc"]))
    return {"auto": digest(bindings["auto_market_state"]["packet_sha256"]), "cn": digest(value)}


def report(sources, cutoff_at):
    """Report original qualitative labels, not transformed evidence scores.

    No optional source is silently substituted. Shared CN/market source family
    remains dependent even when the exact packet digest differs. The official
    and shadow objects do not provide asset-specific matched target receipts.
    """
    cutoff = utc(cutoff_at)
    if set(sources) != set(ROLES) - {"memory"}:
        raise ValueError("SOURCE_CENSUS")
    docs = {role: read_pinned(*sources[role], role) for role in sources}
    o, s, w, g = (docs[x] for x in ("official", "shadow", "weekly", "strategic"))
    for doc in (o, s, g):
        _clock(doc, cutoff)
    if o.get("data_status") != "OK" or g.get("source_binding_status") != "VERIFIED":
        raise ValueError("SOURCE_DEGRADED")
    for doc in (o, g):
        a = doc["authority"]
        if a.get("classification") != "OFFICIAL_NAVIGATION_OUTPUT" or any(a.get(k) is not False for k in
                ("portfolio_execution", "source_override", "market_threshold_change", "model_weight_change")):
            raise ValueError("OFFICIAL_AUTHORITY")
    if w.get("authority") != "USER_FACING_DERIVED_FROM_FINAL_MASTER_MONDAY":
        raise ValueError("WEEKLY_AUTHORITY")
    stamp = finite(w["generated_unix"], 0, 4102444800)
    if datetime.fromtimestamp(stamp, timezone.utc) > cutoff:
        raise ValueError("FUTURE_WEEKLY_ISSUE")
    auth = s["authority"]
    if (auth.get("classification") != "SHADOW_PROSPECTIVE_FORECAST_ONLY" or
            any(auth.get(k) is not False for k in ("official_compass_override", "portfolio_execution", "automatic_promotion"))):
        raise ValueError("SHADOW_AUTHORITY")
    ol, sl = _lineage(o, "official"), _lineage(s, "shadow")
    cn = w["decision_projection"]
    gb = g["source_bindings"]["cycle_navigator"]
    if (cn.get("contract") != "CYCLE_NAVIGATOR_DECISION_PROJECTION_v1" or
            type(w["issue_number"]) is not int or any(
                type(binding.get("issue_number")) is not int or binding["issue_number"] != w["issue_number"]
                for binding in (o["source_bindings"]["cycle_navigator"], s["source_bindings"]["cycle_navigator"], gb))):
        raise ValueError("CN_ISSUE_MISMATCH")
    # Compare exact source bytes to each original owner's declared machine-package digest.
    if not ol["cn"] == sl["cn"] == gb["sha256"] == gb["expected_package_sha256"] == sources["weekly"][1]:
        raise ValueError("CN_DIGEST_CONFLICT")
    hs, ss = o["horizons"], s["model_output"]["horizons"]
    rows = {}
    for window in WINDOWS:
        rows[window] = {"status": "UNAVAILABLE", "bull": None, "bear": None,
                        "reason": "NO_MATCHED_ASSET_FORWARD_EVIDENCE", "context": []}
    for window, ok, sk, ck in (("1_3d", "NEXT_1_3D", "72h", "next_1_3d"),
                               ("5_7d", "NEXT_5_7D", "168h", "next_5_7d")):
        rows[window]["context"] = [
            {"owner": "OFFICIAL", "direction": _direction(hs[ok], "expected_direction")},
            {"owner": "SHADOW_V2", "direction": _direction(ss[sk], "direction"),
             "confidence": ss[sk]["confidence"]},
            {"owner": "WEEKLY_CN", "direction": _direction(cn[ck], "direction")},
        ]
        if ss[sk]["confidence"] not in ("LOW", "MEDIUM", "HIGH"):
            raise ValueError("SHADOW_CONFIDENCE")
    rows["14_20d"]["reason"] = "NO_EXACT_HORIZON_14_20D"
    rows["14_20d"]["context"] = [{"owner": "OFFICIAL_2_3W_CONTEXT_ONLY",
                                    "direction": _direction(hs["NEXT_2_3W"], "expected_direction")}]
    rows["21_30d"]["context"] = [{"owner": "STRATEGIC", "direction": _direction(g["strategic_21_30d"], "direction")}]
    rows["30_60d"]["reason"] = "NO_EXACT_HORIZON_30_60D"
    rows["30_60d"]["context"] = [{"owner": "STRATEGIC_4_8W_CONTEXT_ONLY",
                                    "direction": _direction(g["cycle_4_8w"], "direction")}]
    return {"contract": "FORWARD_CONVICTION_SOURCE_PREFLIGHT_v1", "rows": rows,
            "lineage": {"shared_cn_digest": True, "same_auto_packet": ol["auto"] == sl["auto"],
                        "shared_auto_source_family": True,
                        "independent_votes": False, "weekly_byte_binding_verified": True},
            "first_known_authenticated": False, "scientific_admission": False,
            "production_authority": False, "probability": None}


def memory_target(raw, expected_sha, asset, target):
    """One original B1 memory record, diagnostic only; not a new B1 issuance.

    Do not substitute nearest day or infer venue. This adapter does not prove
    the containing ledger chain, original path bytes or independent delivery.
    """
    doc = read_pinned(raw, expected_sha, "memory")
    if asset not in ("BTC", "ETH"):
        raise ValueError("ASSET")
    auth = doc["authority"]
    if auth.get("research_only") is not True or any(auth.get(k) is not False for k in
            ("official_forecast", "compass_probability_claim", "scored", "trading", "promotion")):
        raise ValueError("MEMORY_AUTHORITY")
    issued, reference, end = (utc(doc["issued_at_utc"]), utc(doc["issue_hour_utc"]), utc(target))
    if (not timedelta(0) <= issued-reference <= timedelta(minutes=90) or end <= issued or
            reference.minute or reference.second or reference.microsecond or
            doc["inputs_as_of"].get("hourly_as_of_utc") != doc["issue_hour_utc"]):
        raise ValueError("MEMORY_CLOCK")
    if doc.get("path_contract") != "KOMPAS_LIVE_PATH_v1":
        raise ValueError("MEMORY_PATH_CONTRACT")
    digest(doc["path_sha256"])
    block = doc["assets"].get(asset)
    out = {"status": "UNAVAILABLE", "reason": "MISSING_ASSET", "p_up": None,
           "scientific_admission": False, "production_authority": False, "venue_verified": False,
           "first_known_authenticated": False, "independent_challenger": False}
    if block is None:
        return out
    if block["quote"] != "USDT":
        raise ValueError("MEMORY_QUOTE")
    finite(block["p0"], 1e-12, 1e12)
    endpoints = {}
    prior = issued
    for day in block["days"]:
        t = utc(day["end_utc"])
        if t <= prior or t.hour or t.minute or t.second or t.microsecond:
            raise ValueError("MEMORY_ENDPOINT")
        if finite(day["h"], 0, 192) != round((t-issued).total_seconds()/3600, 4):
            raise ValueError("MEMORY_DURATION")
        prior = t
        endpoints[t] = day
    first = issued.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
    limit = issued + timedelta(days=7)
    last = limit.replace(hour=0, minute=0, second=0, microsecond=0)
    if last < limit:
        last += timedelta(days=1)
    expected = {first + timedelta(days=i) for i in range((last-first).days+1)}
    if set(endpoints) != expected:
        raise ValueError("INCOMPLETE_MEMORY_GRID")
    if end not in endpoints:
        return {**out, "reason": "NO_EXACT_ENDPOINT"}
    p = endpoints[end]["challenger_b_p_up"]
    if p is None:
        return {**out, "reason": "NO_B1_PROBABILITY"}
    finite(p, 0, 1)
    # A numerical p_up can exist even when the owner has no directional view.
    views = doc.get("kompas_views") or {}
    used = ("1_3d",) if endpoints[end]["h"] <= 72 else ("1_3d", "5_7d")
    status = doc["inputs_as_of"]["kompas_view_state"]
    if status.get("status") != "VERIFIED" or utc(status["valid_until_utc"]) <= issued:
        return {**out, "reason": "NO_CURRENT_OFFICIAL_VIEW"}
    for h in used:
        v = views.get(h)
        if not isinstance(v, dict):
            return {**out, "reason": "INCOMPLETE_OFFICIAL_VIEW"}
        if (type(v.get("bull")) is not int or type(v.get("bear")) is not int or
                (v["bull"], v["bear"]) not in ((3, 7), (5, 5), (7, 3))):
            raise ValueError("INVALID_LEGACY_VIEW")
    return {**out, "status": "ORIGINAL_ENDPOINT_INSPECTED", "reason": "DEPENDENT_MODEL_NOT_ADMITTED",
            "original_b1_p_up": p, "reference_at": doc["issue_hour_utc"],
            "issue_at": doc["issued_at_utc"], "target_at": target, "quote": block["quote"]}

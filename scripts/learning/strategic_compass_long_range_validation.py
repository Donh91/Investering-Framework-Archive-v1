#!/usr/bin/env python3
"""Research-only candidate long-range scenario validation for Strategic Compass.

Deterministic, source-call-free and without producer/consumer or trading authority.
This validates *candidate* data, not forecast accuracy or original source custody.
"""
from __future__ import annotations

import argparse
import json
import math
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Mapping

CONTRACT = "LONG_RANGE_SCENARIO_v0_1_CANDIDATE"
SHA = re.compile(r"^[0-9a-f]{64}$")
UTC = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z$")
HORIZONS = {"1_3M", "3_6M", "6_9M", "9_12M"}
CLOCKS = {"MACRO_CYCLE_CLOCK", "HALVING_CALENDAR_CLOCK", "TACTICAL_TRANSMISSION_CLOCK"}
ASSETS = {"bitcoin", "ethereum", "ROTATION_ENVIRONMENT"}


def _fail(reason: str) -> None:
    raise ValueError(reason)


def _obj(value: Any, name: str) -> Mapping[str, Any]:
    if not isinstance(value, dict):
        _fail(f"{name}: expected object")
    return value


def _keys(obj: Mapping[str, Any], required: set[str], optional: set[str], where: str) -> None:
    missing, extra = required - obj.keys(), obj.keys() - required - optional
    if missing or extra:
        _fail(f"{where}: missing={sorted(missing)} unknown={sorted(extra)}")


def _string(value: Any, where: str) -> str:
    if not isinstance(value, str) or not value.strip():
        _fail(f"{where}: non-empty string required")
    return value


def _ts(value: Any, where: str) -> datetime:
    if not isinstance(value, str) or not UTC.fullmatch(value):
        _fail(f"{where}: exact UTC ISO-8601 required")
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        _fail(f"{where}: invalid date")


def _hash(value: Any, where: str) -> None:
    if not isinstance(value, str) or not SHA.fullmatch(value):
        _fail(f"{where}: sha256 hex required")


def _price(value: Any, where: str) -> None:
    if isinstance(value, bool) or not isinstance(value, (float, int)) or not math.isfinite(value) or value <= 0:
        _fail(f"{where}: positive finite numeric price required")


def _strings(values: Any, where: str, minimum: int = 0) -> None:
    if not isinstance(values, list) or len(values) < minimum:
        _fail(f"{where}: array length invalid")
    for i, value in enumerate(values):
        _string(value, f"{where}[{i}]")


def validate_candidate(value: Mapping[str, Any], *, prior_issues: Mapping[str, Mapping[str, Any]] | None = None) -> None:
    """Raise ValueError on unsafe research scenario. Never grants publication authority."""
    v = _obj(value, "root")
    _keys(v, {"contract", "authority", "status", "frozen_issue", "observation", "hypothesis_families"}, {"afterwards_actual"}, "root")
    if v["contract"] != CONTRACT or v["authority"] != "SHADOW_SCENARIO_ONLY":
        _fail("contract/authority: candidate shadow only")
    status = v["status"]
    if status not in {"SCENARIO_ONLY", "UNAVAILABLE", "ABSTAIN"}:
        _fail("status: unsupported")
    if v.get("afterwards_actual") is not None:
        _fail("issued object cannot contain matured actuals")

    frozen = _obj(v["frozen_issue"], "frozen_issue")
    _keys(frozen,
          {"forecast_id", "issued_at_utc", "cutoff_utc", "source_manifest_sha256", "model_policy_version", "freeze_content_sha256"},
          {"freeze_git_sha", "revision_of", "revision_cost"}, "frozen_issue")
    issue_id = _string(frozen["forecast_id"], "forecast_id")
    issued = _ts(frozen["issued_at_utc"], "issued_at_utc")
    cutoff = _ts(frozen["cutoff_utc"], "cutoff_utc")
    if cutoff > issued:
        _fail("cutoff must be no later than issue")
    _hash(frozen["source_manifest_sha256"], "source_manifest_sha256")
    _hash(frozen["freeze_content_sha256"], "freeze_content_sha256")
    _string(frozen["model_policy_version"], "model_policy_version")
    if frozen.get("freeze_git_sha") is not None:
        if not isinstance(frozen["freeze_git_sha"], str) or not re.fullmatch(r"[0-9a-f]{40}", frozen["freeze_git_sha"]):
            _fail("freeze_git_sha: full Git SHA required")
    if frozen.get("revision_cost") is not None:
        _fail("revision cost must be measured after maturation, not issued")
    revision = frozen.get("revision_of")
    if revision is not None:
        _string(revision, "revision_of")
        if revision == issue_id:
            _fail("self revision forbidden")
        if prior_issues is None or revision not in prior_issues:
            _fail("revision requires independently supplied original issue")
        parent = _obj(prior_issues[revision], "prior_issue")
        if parent.get("forecast_id") != revision or _ts(parent.get("issued_at_utc"), "prior_issued_at_utc") >= issued:
            _fail("revision parent invalid or not earlier")
        if parent.get("freeze_content_sha256") is None:
            _fail("revision parent must be hash-bound")
        _hash(parent["freeze_content_sha256"], "prior_sha256")
        visited = {issue_id}
        node = revision
        while node is not None:
            if node in visited or node not in prior_issues:
                _fail("revision cycle or unknown ancestor")
            visited.add(node)
            previous = _obj(prior_issues[node], "revision_ancestor")
            node = previous.get("revision_of")

    observation = _obj(v["observation"], "observation")
    _keys(observation, {"as_of_utc", "items"}, set(), "observation")
    as_of = _ts(observation["as_of_utc"], "observation.as_of_utc")
    if as_of > cutoff:
        _fail("observation is newer than issue cutoff")
    items = observation["items"]
    if not isinstance(items, list):
        _fail("observation.items: array required")
    if status in {"SCENARIO_ONLY", "ABSTAIN"} and not items:
        _fail("supported/abstaining scenario must bind at least one observation")
    seen_items: set[str] = set()
    for item in items:
        item = _obj(item, "observation.item")
        _keys(item, {"id", "value_state", "settled", "source_first_known_utc"}, {"margin_note"}, "observation.item")
        item_id = _string(item["id"], "observation.id")
        if item_id in seen_items:
            _fail("duplicate observation identity")
        seen_items.add(item_id)
        _string(item["value_state"], "observation.value_state")
        if type(item["settled"]) is not bool:
            _fail("settled must be boolean")
        known = item["source_first_known_utc"]
        if status == "SCENARIO_ONLY" and (known is None or not item["settled"]):
            _fail("supported scenario cannot depend on unknown-time or unsettled observation")
        if known is not None:
            known_time = _ts(known, "source_first_known_utc")
            if known_time > as_of:
                _fail("source was not knowable by observation as_of")
            if known_time > cutoff:
                _fail("source was not knowable by cutoff")
        if item.get("margin_note") is not None:
            _string(item["margin_note"], "margin_note")

    families = v["hypothesis_families"]
    if not isinstance(families, list) or not families:
        _fail("hypothesis_families must be nonempty")
    seen_families: set[str] = set()
    for family in families:
        family = _obj(family, "family")
        _keys(family,
              {"family_id", "clock", "asset_id", "horizon", "scenarios", "invalidation", "falsifier_dates", "probability", "evidence_quality", "source_available"},
              {"contradiction_policy"}, "family")
        family_id = _string(family["family_id"], "family_id")
        if family_id in seen_families:
            _fail("duplicate family_id")
        seen_families.add(family_id)
        if family["clock"] not in CLOCKS or family["asset_id"] not in ASSETS or family["horizon"] not in HORIZONS:
            _fail("unsupported clock/asset/horizon")
        if family["probability"] is not None:
            _fail("no calibrated probabilities in candidate contract")
        if family["evidence_quality"] not in {"UNKNOWN", "LOW", "MEDIUM", "HIGH"}:
            _fail("invalid evidence_quality")
        if type(family["source_available"]) is not bool:
            _fail("source_available must be bool")
        if (status == "UNAVAILABLE" and family["source_available"]) or (status in {"ABSTAIN", "SCENARIO_ONLY"} and not family["source_available"]):
            _fail("inconsistent source availability and status")
        if family.get("contradiction_policy") is not None:
            _string(family["contradiction_policy"], "contradiction_policy")
        scenario_rows = family["scenarios"]
        if not isinstance(scenario_rows, list) or not (1 <= len(scenario_rows) <= 3):
            _fail("scenarios: 1 to 3 rows required")
        labels: set[str] = set()
        for row in scenario_rows:
            row = _obj(row, "scenario")
            _keys(row, {"scenario", "window_start_utc", "window_end_utc", "price_band_low", "price_band_high", "confirmation"}, set(), "scenario")
            label = row["scenario"]
            if label not in {"BASE", "DOWNSIDE", "UPSIDE"} or label in labels:
                _fail("scenario label invalid/duplicate")
            labels.add(label)
            start, end = _ts(row["window_start_utc"], "window_start_utc"), _ts(row["window_end_utc"], "window_end_utc")
            if start < issued or end <= start:
                _fail("scenario window must be future and strictly ordered")
            low, high = row["price_band_low"], row["price_band_high"]
            if (low is None) != (high is None):
                _fail("price band must be both present or both absent")
            if low is not None:
                if family["asset_id"] == "ROTATION_ENVIRONMENT" or status != "SCENARIO_ONLY":
                    _fail("unsupported prices in abstract/abstaining scenario")
                _price(low, "price_band_low")
                _price(high, "price_band_high")
                if low > high:
                    _fail("inverted price band")
            _strings(row["confirmation"], "confirmation")
        inval = family["invalidation"]
        if not isinstance(inval, list):
            _fail("invalidation must be array")
        if status == "SCENARIO_ONLY" and not inval:
            _fail("supported scenarios need explicit invalidation")
        for inv in inval:
            inv = _obj(inv, "invalidation")
            _keys(inv, {"rule", "settled_only"}, set(), "invalidation")
            _string(inv["rule"], "invalidation.rule")
            if inv["settled_only"] is not True:
                _fail("invalidation must be settled-only")
        falsifiers = family["falsifier_dates"]
        if not isinstance(falsifiers, list):
            _fail("falsifier_dates must be array")
        if status == "SCENARIO_ONLY" and not falsifiers:
            _fail("supported scenarios need dated falsifier")
        for falsifier in falsifiers:
            f = _obj(falsifier, "falsifier")
            _keys(f, {"date_utc", "test", "derived_from"}, set(), "falsifier")
            if _ts(f["date_utc"], "falsifier.date_utc") < issued:
                _fail("falsifier cannot predate issued forecast")
            _string(f["test"], "falsifier.test")
            if f["derived_from"] not in {"SOURCE_OWN_CLOCK", "PREREGISTERED_BY_OWNER", "HISTORICAL_INTERVAL_DESCRIPTIVE"}:
                _fail("falsifier provenance unsupported")



# Separate exact-point research contract. The original 1_3M/3_6M/... scenario
# taxonomy above describes event windows and carries no exact-point authority.
POINT_CONTRACT = "LONG_RANGE_EXACT_POINT_v1_CANDIDATE"
POINT_DAYS = (60, 90, 180)
POINT_QUOTES = {"BTC": "BTCUSDT", "ETH": "ETHUSDT"}


def _point_digest(value):
    import hashlib
    try:
        body = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    except (TypeError, ValueError, OverflowError):
        _fail("exact_point: invalid canonical JSON")
    return hashlib.sha256(body).hexdigest()


def exact_point_freeze_sha(value):
    """Digest the full issued packet, excluding its own digest."""
    frozen = dict(_obj(value["frozen_issue"], "frozen_issue"))
    frozen.pop("freeze_content_sha256", None)
    return _point_digest({**value, "frozen_issue": frozen})


def _point_clock(value, name):
    # Avoid silently truncating >6 fractional digits in datetime.fromisoformat.
    t = _ts(value, name)
    if "." in value and len(value.partition(".")[2][:-1]) > 6:
        _fail(f"{name}: unsupported fractional precision")
    return t


def _point_hash(value, name):
    _hash(value,name)
    if value == "0"*64: _fail(f"{name}: all-zero hash is not evidence")


def _point_slot(f):
    f = _obj(f, "slot")
    keys = ("asset", "quote", "venue", "instrument", "origin_utc", "horizon_days", "target_utc")
    if any(k not in f for k in keys): _fail("exact_point: incomplete prior slot")
    if type(f["horizon_days"]) is not int or f["horizon_days"] not in POINT_DAYS or any(type(f[k]) is not str for k in keys if k!="horizon_days"):
        _fail("exact_point: invalid prior slot types")
    return tuple(_point_clock(f[k], k).isoformat().replace("+00:00","Z") if k in ("origin_utc","target_utc") else f[k] for k in keys)



def _point_policy(f, prior, policy, *, status):
    """Check separately supplied predeclared policy and complete slot census.
    This detached check does not authenticate the supplying authority.
    """
    from datetime import timedelta
    p = _obj(policy, "independent_policy")
    _keys(p, {"authority","registered_at_utc","slot","primary_forecast_id",
              "primary_model_sha256","max_original_lag_seconds","delivery_deadline_utc",
              "census","census_sha256","current_forecast_id","current_model_sha256",
              "current_revision_of","current_freeze_sha256"}, set(), "independent_policy")
    origin = _point_clock(f["origin_utc"],"policy_origin")
    issued = _point_clock(f["issued_at_utc"],"policy_issue")
    lag = p["max_original_lag_seconds"]
    deadline = _point_clock(p["delivery_deadline_utc"],"policy_delivery_deadline")
    if (p["authority"] != "INDEPENDENT_DETACHED_POLICY_CENSUS_ONLY"
            or _point_clock(p["registered_at_utc"],"policy_registered") >= origin
            or p["slot"] != list(_point_slot(f))
            or type(lag) is not int or not 0 < lag <= 3600
            or not origin < deadline <= origin+timedelta(seconds=lag)):
        _fail("exact_point: predeclared original policy/slot/lag/deadline")
    _point_hash(p["primary_model_sha256"],"primary_policy_model")
    primary = _string(p["primary_forecast_id"],"primary_policy_id")
    _point_hash(p["census_sha256"],"prior_census_sha")
    census = _obj(p["census"],"independent_prior_census")
    if census != prior or p["census_sha256"] != _point_digest(census):
        _fail("exact_point: incomplete or mismatched prior census")
    if (p["current_forecast_id"] != f["forecast_id"] or p["current_model_sha256"] != f["model_sha256"]
            or p["current_revision_of"] != f["revision_of"] or p["current_freeze_sha256"] != f["freeze_content_sha256"]):
        _fail("exact_point: independent current identity/model/revision binding")
    roots = []
    for pid,row in census.items():
        row = _obj(row,"prior_issue")
        if _point_slot(row) != _point_slot(f):
            continue
        if row.get("forecast_id") != pid or "revision_of" not in row:
            _fail("exact_point: malformed prior same-slot identity")
        _point_hash(row.get("freeze_content_sha256"),"prior_sha256")
        if row["revision_of"] is None:
            roots.append(pid)
            if (pid != primary or row.get("model_sha256") != p["primary_model_sha256"]
                    or not origin <= _point_clock(row["issued_at_utc"],"prior_issue") <= deadline):
                _fail("exact_point: prior root violates predeclared primary policy")
    if len(roots) > 1:
        _fail("exact_point: ambiguous prior primary roots")
    if f["revision_of"] is None:
        if (f["forecast_id"] != primary or not origin <= issued <= deadline or
                (status != "UNAVAILABLE" and f["model_sha256"] != p["primary_model_sha256"])):
            _fail("exact_point: primary issue violates predeclared policy")
    elif roots != [primary]:
        _fail("exact_point: revision requires unique prior primary root")
    return deadline

def _validate_exact_point_candidate(value, *, independent_source=None, prior_issues=None, independent_policy=None):
    """Validate a separately registered exact UTC point, no production authority.

    Source and prior receipts must come from an independently authenticated
    original owner. This only checks detached fixture bindings; it cannot
    authenticate source rights, producer, model accuracy or actual issuance.
    """
    from datetime import timedelta
    v = _obj(value, "exact_point")
    _keys(v, {"contract", "authority", "status", "frozen_issue", "source_manifest", "point"}, set(), "exact_point")
    if v["contract"] != POINT_CONTRACT or v["authority"] != "SHADOW_EXACT_POINT_ONLY":
        _fail("exact_point: wrong contract/authority; event windows are distinct")
    status = v["status"]
    if status not in ("POINT_ONLY", "ABSTAIN", "UNAVAILABLE"):
        _fail("exact_point: unsupported status")
    f = _obj(v["frozen_issue"], "frozen_issue")
    _keys(f, {"forecast_id", "origin_utc", "target_utc", "issued_at_utc", "cutoff_utc", "horizon_days",
              "asset", "quote", "venue", "instrument", "model_sha256", "source_manifest_sha256",
              "freeze_content_sha256", "revision_of"}, set(), "frozen_issue")
    fid = _string(f["forecast_id"], "forecast_id")
    days = f["horizon_days"]
    if type(days) is not int or days not in POINT_DAYS or f["asset"] not in POINT_QUOTES or f["quote"] != "USDT" or f["venue"] != "BINANCE_SPOT" or f["instrument"] != POINT_QUOTES[f["asset"]]:
        _fail("exact_point: asset/quote/venue/horizon identity")
    origin, target, issued, cutoff = [_point_clock(f[k], k) for k in ("origin_utc", "target_utc", "issued_at_utc", "cutoff_utc")]
    if (origin.minute or origin.second or origin.microsecond or f["origin_utc"] != origin.isoformat().replace("+00:00", "Z")
            or f["target_utc"] != target.isoformat().replace("+00:00", "Z")
            or target != origin + timedelta(days=days) or not origin <= cutoff <= issued < target):
        _fail("exact_point: fixed settled UTC origin/target/cutoff")
    if f["model_sha256"] is not None or status != "UNAVAILABLE":
        _point_hash(f["model_sha256"], "model_sha256")
    _point_hash(f["freeze_content_sha256"], "freeze_content_sha256")
    if f["freeze_content_sha256"] != exact_point_freeze_sha(v):
        _fail("exact_point: frozen content digest mismatch")
    prior = {} if prior_issues is None else _obj(prior_issues, "prior_issues")
    if fid in prior and prior[fid] != f:
        _fail("exact_point: immutable prior ID mutation")
    revision = f["revision_of"]
    if revision is None:
        if any(pid != fid and _point_slot(p) == _point_slot(f) and p.get("revision_of") is None for pid,p in prior.items()):
            _fail("exact_point: duplicate primary slot")
    else:
        visited = {fid}
        last = f
        node = revision
        while node is not None:
            _string(node, "revision_of")
            if node in visited or node not in prior:
                _fail("exact_point: unknown or cyclic prior issue")
            visited.add(node)
            p = _obj(prior[node], "prior_issue")
            if p.get("forecast_id") != node or _point_slot(p) != _point_slot(f) or _point_clock(p["issued_at_utc"], "prior_issued") >= _point_clock(last["issued_at_utc"], "issued"):
                _fail("exact_point: revision moved slot or time")
            _point_hash(p.get("freeze_content_sha256"), "prior_sha256")
            last, node = p, p.get("revision_of")
    policy_deadline = _point_policy(f, prior, independent_policy, status=status)
    source = v["source_manifest"]
    point = v["point"]
    if status == "UNAVAILABLE":
        if source is not None or independent_source is not None or point is not None or f["source_manifest_sha256"] is not None:
            _fail("exact_point: unavailable cannot invent source or price")
    else:
        m = _obj(source, "source_manifest")
        _keys(m, {"origin_utc", "asset", "quote", "venue", "instrument", "model_sha256", "origin_reference", "items"}, set(), "source_manifest")
        if any(m[k] != f[k] for k in ("origin_utc", "asset", "quote", "venue", "instrument", "model_sha256")):
            _fail("exact_point: source identity mismatch")
        _point_hash(f["source_manifest_sha256"], "source_manifest_sha256")
        if f["source_manifest_sha256"] != _point_digest(m):
            _fail("exact_point: source manifest digest mismatch")
        proof = _obj(independent_source, "independent_source")
        _keys(proof, {"authority", "source_manifest_sha256", "model_sha256", "verified_by_utc", "max_issue_lag_seconds"}, set(), "independent_source")
        if (proof["authority"] != "INDEPENDENT_DETACHED_FIXTURE_ONLY" or proof["source_manifest_sha256"] != f["source_manifest_sha256"]
                or proof["model_sha256"] != f["model_sha256"] or type(proof["max_issue_lag_seconds"]) is not int or proof["max_issue_lag_seconds"] <= 0
                or (issued-origin).total_seconds() > proof["max_issue_lag_seconds"]
                or not origin <= _point_clock(proof["verified_by_utc"], "source_verified_by") <= cutoff):
            _fail("exact_point: independent source/clock/lag evidence")
        items = m["items"]
        if not isinstance(items, list) or not items:
            _fail("exact_point: source items absent")
        seen = set(); latest_known = origin
        for row in items:
            row = _obj(row, "source_item")
            _keys(row, {"source_id", "observation_at_utc", "vintage_at_utc", "first_known_at_utc", "settled", "payload_sha256"}, set(), "source_item")
            sid = _string(row["source_id"], "source_id")
            if sid in seen: _fail("exact_point: duplicate source")
            seen.add(sid)
            observed,vintage,known = [_point_clock(row[k],k) for k in ("observation_at_utc","vintage_at_utc","first_known_at_utc")]
            if row["settled"] is not True or not observed <= vintage <= known <= cutoff:
                _fail("exact_point: unsettled or future/revised source")
            latest_known = max(latest_known, known)
            _point_hash(row["payload_sha256"],"payload_sha256")
        if latest_known > _point_clock(proof["verified_by_utc"],"source_verified_by"):
            _fail("exact_point: source verified before first known")
        reference = _obj(m["origin_reference"], "origin_reference")
        _keys(reference, {"source_id", "settled_at_utc", "price"}, set(), "origin_reference")
        if reference["settled_at_utc"] != f["origin_utc"] or reference["source_id"] not in seen:
            _fail("exact_point: origin reference identity")
        refrow = next(row for row in items if row["source_id"] == reference["source_id"])
        if refrow["observation_at_utc"] != f["origin_utc"]:
            _fail("exact_point: reference row not exact settled origin")
        _price(reference["price"], "origin_reference.price")
        if status == "ABSTAIN":
            if point is not None: _fail("exact_point: abstain cannot carry point")
        else:
            p = _obj(point, "point")
            _keys(p, {"expected_close"}, set(), "point")
            _price(p["expected_close"], "expected_close")
    return {"status": status, "horizon_days": days, "forecast_id": fid, "slot": _point_slot(f),
            "primary": revision is None, "policy_deadline_utc": policy_deadline.isoformat().replace("+00:00","Z"), "authority": False, "source_admission": False, "forecast_issued": False}


def validate_exact_point_candidate(value, *, independent_source=None, prior_issues=None, independent_policy=None):
    """Fail closed on malformed detached candidate input."""
    try: return _validate_exact_point_candidate(value, independent_source=independent_source, prior_issues=prior_issues, independent_policy=independent_policy)
    except ValueError: raise
    except (TypeError, KeyError, AttributeError, OverflowError) as exc:
        raise ValueError("exact_point: malformed candidate") from exc


def _preview_exact_point_score(value, *, as_of_utc, independent_source=None, prior_issues=None, independent_policy=None,
                              original_delivery=None, outcome=None, independent_outcome_sha=None):
    """Detached structural score-eligibility preview only; never score or publish."""
    v = validate_exact_point_candidate(value, independent_source=independent_source, prior_issues=prior_issues, independent_policy=independent_policy)
    f = value["frozen_issue"]
    target = _point_clock(f["target_utc"], "target_utc")
    asof = _point_clock(as_of_utc, "as_of_utc")
    result = {"forecast_id":f["forecast_id"],"horizon_days":f["horizon_days"],"target_utc": f["target_utc"],
              "planned_primary_slot_retained": v["primary"],"primary_denominator_member": False,"eligible_for_research_score":False,
              "score":None,"authority":False,"eligible_for_canonical_score":False}
    if value["status"] != "POINT_ONLY":
        return {**result,"status":value["status"]}
    if not v["primary"]:
        return {**result,"status":"REVISION_SECONDARY_ONLY"}
    if asof < target:
        return {**result,"status":"PENDING_TARGET"}
    if original_delivery is None or outcome is None or independent_outcome_sha is None:
        return {**result,"status":"TARGET_OR_ORIGINAL_DELIVERY_UNKNOWN"}
    d = _obj(original_delivery,"original_delivery")
    _keys(d,{"authority","forecast_sha256","first_verified_at_utc","delivery_deadline_utc"},set(),"original_delivery")
    issued = _point_clock(f["issued_at_utc"],"issued")
    delivered,deadline= [_point_clock(d[k],k) for k in ("first_verified_at_utc","delivery_deadline_utc")]
    if d["authority"]!="INDEPENDENT_DETACHED_FIXTURE_ONLY" or d["forecast_sha256"]!=f["freeze_content_sha256"] or _point_clock(v["policy_deadline_utc"],"policy_deadline") != deadline or not issued <= delivered <= deadline < target:
        _fail("exact_point: original delivery identity/time")
    r = _obj(outcome,"outcome")
    _keys(r,{"asset","quote","venue","instrument","horizon_days","forecast_sha256","settled_target_utc",
             "vintage_at_utc","first_known_at_utc","settled","price","raw_payload_sha256"},set(),"outcome")
    _point_hash(independent_outcome_sha,"independent_outcome_sha")
    if independent_outcome_sha!=_point_digest(r) or any(r[k]!=f[k] or type(r[k]) is not type(f[k]) for k in ("asset","quote","venue","instrument","horizon_days")) or r["forecast_sha256"]!=f["freeze_content_sha256"]:
        _fail("exact_point: independent outcome identity")
    vintage,known=[_point_clock(r[k],k) for k in ("vintage_at_utc","first_known_at_utc")]
    if r["settled_target_utc"]!=f["target_utc"] or r["settled"] is not True or not target<=vintage<=known<=asof:
        _fail("exact_point: exact target settlement/vintage required")
    _price(r["price"],"outcome.price"); _point_hash(r["raw_payload_sha256"],"raw_payload_sha256")
    return {**result,"status":"SYNTHETIC_SCORE_ELIGIBILITY_PREVIEW_ONLY","eligible_for_research_score":True,"primary_denominator_member":True}


def preview_exact_point_score(value, *, as_of_utc, independent_source=None, prior_issues=None, independent_policy=None,
                              original_delivery=None, outcome=None, independent_outcome_sha=None):
    """Fail-closed, detached structural eligibility only, never actual score."""
    try:
        return _preview_exact_point_score(value, as_of_utc=as_of_utc, independent_source=independent_source,
            prior_issues=prior_issues, independent_policy=independent_policy, original_delivery=original_delivery, outcome=outcome,
            independent_outcome_sha=independent_outcome_sha)
    except ValueError: raise
    except (TypeError, KeyError, AttributeError, OverflowError) as exc:
        raise ValueError("exact_point: malformed score evidence") from exc


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate shadow-only long-range candidate JSON; no writes or model calls")
    parser.add_argument("scenario", type=Path)
    args = parser.parse_args()
    payload = json.loads(args.scenario.read_text(encoding="utf-8"), parse_constant=lambda x: _fail("nonfinite JSON constant"))
    validate_candidate(payload)
    print(json.dumps({"status": "PASS", "authority": "SHADOW_SCENARIO_ONLY", "forecast_id": payload["frozen_issue"]["forecast_id"]}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

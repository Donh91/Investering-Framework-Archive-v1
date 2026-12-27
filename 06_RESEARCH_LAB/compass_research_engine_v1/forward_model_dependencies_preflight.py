"""Detached research model-dependency preflight. No IO, model or issuance authority.
Pins and admission receipts are structural bindings, not independent authentication.
The original source owners and separate scientific approval must verify the bytes,
rights, publication clocks, lineage and coverage before any actual issue.
"""
import hashlib
import json
import re

CONTRACT = "FORWARD_MODEL_DEPENDENCIES_DETACHED_v1"
SOURCE_CONTRACT = "AUTO_MARKET_STATE_SOURCE_ADMISSION_REGISTRY_v1_1"
SENSOR_CONTRACT = "SHADOW_SENSOR_REGISTRY_RUNTIME_v1_1"
ADMITTED = {"ADMITTED_EXISTING_OWNER", "ADMITTED_EXISTING_PROXY"}
SPEC_KEYS = set("contract variant_id model_id model_version code_sha256 horizons_h source_registry_sha256 sensor_registry_sha256 features fallback_of_sha256 fallback_on_missing".split())
FEATURE_KEYS = set("feature_id subject_id transform_id transform_version source_name source_contract source_family owner_path sensor_id sensor_version dependency_group mode venue unit grain calendar lookback_ms required_count max_age_ms rights_receipt_sha256 research_admission_sha256".split())
ROW_KEYS = set("feature_id subject_id transform_id transform_version source_name source_contract source_family owner_path sensor_id sensor_version dependency_group venue unit grain calendar rights_receipt_sha256 research_admission_sha256 observed_oldest_ms observed_latest_ms first_known_ms vintage_received_ms row_count raw_sha256 coverage_sha256 lineage_sha256 feature_sha256 status".split())
BOUND_KEYS = set("feature_id subject_id transform_id transform_version source_name source_contract source_family owner_path sensor_id sensor_version dependency_group venue unit grain calendar rights_receipt_sha256 research_admission_sha256".split())
BYTE_SHA = re.compile(r"[0-9a-f]{64}")

def sha(raw):
    return hashlib.sha256(raw).hexdigest()

def seal(obj):
    return sha(json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False).encode())

def require(condition, reason):
    if not condition:
        raise ValueError(reason)

def is_sha(value):
    return type(value) is str and BYTE_SHA.fullmatch(value) is not None and value != "0"*64

def integer(value, minimum=0):
    return type(value) is int and value >= minimum

def label(value):
    return type(value) is str and 0 < len(value) <= 256

def unique_json(raw, expected_sha, contract):
    require(type(raw) is bytes and is_sha(expected_sha) and sha(raw) == expected_sha, "REGISTRY_PIN")
    def unique(pairs):
        out = {}
        for k, v in pairs:
            require(k not in out, "DUPLICATE_REGISTRY_KEY")
            out[k] = v
        return out
    def invalid(_):
        raise ValueError("NONFINITE_REGISTRY")
    doc = json.loads(raw, object_pairs_hook=unique, parse_constant=invalid)
    require(type(doc) is dict and doc.get("contract") == contract, "REGISTRY_CONTRACT")
    return doc

def index(items, key):
    result = {}
    require(type(items) is list, "REGISTRY_ITEMS")
    for item in items:
        require(type(item) is dict and label(item.get(key)) and item[key] not in result, "REGISTRY_IDENTITY")
        result[item[key]] = item
    return result

def validate_spec(spec, pin, source_bytes, sensor_bytes):
    require(type(spec) is dict and set(spec) == SPEC_KEYS and spec["contract"] == CONTRACT, "SPEC_KEYS")
    require(is_sha(pin) and seal(spec) == pin, "SPEC_PIN")
    require(all(label(spec[k]) for k in ("variant_id", "model_id", "model_version")) and is_sha(spec["code_sha256"]), "MODEL_IDENTITY")
    horizons = spec["horizons_h"]
    require(type(horizons) is list and horizons and all(integer(h, 1) for h in horizons) and len(horizons) == len(set(horizons)), "HORIZONS")
    source = index(unique_json(source_bytes, spec["source_registry_sha256"], SOURCE_CONTRACT)["sources"], "source_name")
    sensor = index(unique_json(sensor_bytes, spec["sensor_registry_sha256"], SENSOR_CONTRACT)["sensors"], "sensor_id")
    fallback = spec["fallback_of_sha256"]
    missing = spec["fallback_on_missing"]
    require(type(missing) is list and all(label(x) for x in missing) and len(set(missing)) == len(missing), "FALLBACK_SHAPE")
    require((fallback is None and not missing) or (is_sha(fallback) and bool(missing)), "FALLBACK_SHAPE")
    rows = index(spec["features"], "feature_id")
    require(rows and any(r.get("mode") == "REQUIRED" for r in rows.values()), "NO_REQUIRED_INPUTS")
    upstream_groups = {}
    semantic_features = set()
    for f in rows.values():
        require(set(f) == FEATURE_KEYS and f["mode"] in ("REQUIRED", "CONTEXT_ONLY"), "FEATURE_KEYS")
        require(all(label(f[k]) for k in ("subject_id", "transform_id", "transform_version", "source_name", "source_contract", "source_family", "owner_path", "dependency_group", "venue", "unit", "grain", "calendar")), "FEATURE_IDENTITY")
        require(integer(f["lookback_ms"], 1) and integer(f["required_count"], 2) and integer(f["max_age_ms"], 1), "FEATURE_COVERAGE_POLICY")
        require(is_sha(f["rights_receipt_sha256"]) and is_sha(f["research_admission_sha256"]), "FEATURE_RECEIPTS")
        # A feature label, role, receipt or transform version is not a new
        # semantic feature. Distinct asset/subject or named transformation
        # may coexist within one dependency group, not as independent votes.
        semantic = tuple(f[k] for k in ("subject_id", "transform_id", "source_name", "owner_path",
                                         "venue", "unit", "grain", "calendar", "lookback_ms", "required_count"))
        require(semantic not in semantic_features, "DUPLICATE_SEMANTIC_FEATURE")
        semantic_features.add(semantic)
        owner = source.get(f["source_name"], {})
        require(owner.get("admission_status") in ADMITTED or (
            f["mode"] == "CONTEXT_ONLY" and owner.get("admission_status") == "ADMITTED_DISCOVERY_ONLY"), "SOURCE_OWNER_STATUS")
        require(owner.get("normalization_contract") == f["source_contract"] and owner.get("owner_path") == f["owner_path"] and owner.get("upstream_family") == f["source_family"], "SOURCE_OWNER_BINDING")
        if f["sensor_id"] is None:
            require(f["sensor_version"] is None, "SENSOR_BINDING")
        else:
            require(label(f["sensor_id"]) and label(f["sensor_version"]), "SENSOR_BINDING")
            s = sensor.get(f["sensor_id"], {})
            require(s.get("definition_timestamp_or_version") == f["sensor_version"] and s.get("status") in ("ACTIVE_SHADOW", "ACTIVE_CANONICAL"), "SENSOR_BINDING")
            # No unrecovered sensor definition can be a numerical dependency.
            if f["mode"] == "REQUIRED":
                require(s.get("forward_observation_enabled") is True and "RECOVERY" not in f["sensor_version"], "SENSOR_RECOVERY_REQUIRED")
            # Registry version is necessary but insufficient: a claimed sensor
            # must actually declare the model's owner source. Exact paths only;
            # unresolved folder/pointer mappings require original-owner proof.
            sensor_inputs = s.get("input_sources")
            require(type(sensor_inputs) is list and f["owner_path"] in sensor_inputs, "SENSOR_SOURCE_CLOSURE_REQUIRED")
        # Conservatively group a combined owner with every explicitly named upstream atom.
        # This is NOT a statistical independence test; generic/derived upstreams need
        # qualification outside the helper before a real research/model claim.
        atoms = f["source_family"].split("+")
        unresolved = {"CONTEXT_OWNERS", "GITHUB_DERIVED_FROM_EXISTING_OWNERS", "DISCOVERY_WEB_SOURCES"}
        if f["mode"] == "REQUIRED":
            require(not (set(atoms) & unresolved), "UPSTREAM_READ_CLOSURE_REQUIRED")
        for atom in atoms:
            require(bool(atom), "SOURCE_FAMILY")
            # The pinned registry names BINANCE_SPOT vs BINANCE and
            # OKX_DERIVATIVES vs OKX; venue suffixes are not independence.
            normalized = re.sub(r"_(SPOT|DERIVATIVES)$", "", atom)
            prior = upstream_groups.setdefault(normalized, f["dependency_group"])
            require(prior == f["dependency_group"], "SHARED_UPSTREAM_DOUBLE_GROUP")
    return rows

def assess_feature(feature, row, cutoff):
    if row is None:
        return "MISSING"
    if type(row) is not dict or set(row) != ROW_KEYS:
        return "ROW_SCHEMA"
    if any(row[k] != feature[k] for k in BOUND_KEYS):
        return "FEATURE_SOURCE_VERSION_OR_RIGHTS"
    if row["status"] == "UNAVAILABLE":
        # Only required dependencies can select an explicit alternative.
        # An outage must be an empty observation, known and received by
        # cutoff. An omitted row remains MISSING. Neither proves an outage
        # without an independent source receipt and complete read closure.
        if feature["mode"] == "REQUIRED":
            known, received = row["first_known_ms"], row["vintage_received_ms"]
            if not (integer(known) and integer(received) and known <= received <= cutoff):
                return "UNAVAILABLE_CLOCK"
            if cutoff - known > feature["max_age_ms"]:
                return "UNAVAILABLE_STALE"
            if not integer(row["row_count"]) or row["row_count"] != 0 or any(
                row[k] is not None for k in ("observed_oldest_ms", "observed_latest_ms",
                                             "raw_sha256", "coverage_sha256",
                                             "lineage_sha256", "feature_sha256")
            ):
                return "UNAVAILABLE_PAYLOAD"
        return "UNAVAILABLE"
    if row["status"] != "PRESENT" or not all(is_sha(row[k]) for k in ("raw_sha256", "coverage_sha256", "lineage_sha256", "feature_sha256")):
        return "SOURCE_OR_LINEAGE"
    if not all(integer(row[k]) for k in ("observed_oldest_ms", "observed_latest_ms", "first_known_ms", "vintage_received_ms", "row_count")):
        return "CLOCK_OR_COVERAGE"
    oldest, newest, known, vintage = (row[k] for k in ("observed_oldest_ms", "observed_latest_ms", "first_known_ms", "vintage_received_ms"))
    if not oldest <= newest <= known <= vintage <= cutoff:
        return "CLOCK_OR_VINTAGE"
    if cutoff-newest > feature["max_age_ms"]:
        return "STALE"
    if newest-oldest != feature["lookback_ms"] or row["row_count"] != feature["required_count"]:
        return "COVERAGE"
    return None

def _assess(spec, pin, source_bytes, sensor_bytes, observations, *, cutoff_ms, horizon_h):
    """Check structure only. Never invoke a model or emit an admission receipt."""
    require(integer(cutoff_ms) and integer(horizon_h, 1), "EVALUATION_CLOCK")
    features = validate_spec(spec, pin, source_bytes, sensor_bytes)
    require(horizon_h in spec["horizons_h"], "HORIZON_NOT_DECLARED")
    # This function admits no fallback by itself. A separate exact variant may
    # only be evaluated through assess_explicit_fallback.
    indexed = index(observations, "feature_id")
    require(set(indexed) <= set(features), "UNDECLARED_FEATURE")
    errors, context = {}, {}
    inputs, groups = [], set()
    for key in sorted(features):
        f, row = features[key], indexed.get(key)
        reason = assess_feature(f, row, cutoff_ms)
        if f["mode"] == "CONTEXT_ONLY":
            context[key] = reason or "PRESENT_STRUCTURAL_ONLY"
        elif reason:
            errors[key] = reason
        else:
            inputs.append(row)
            groups.add(f["dependency_group"])
    manifest = {"spec_sha256": pin, "variant_id": spec["variant_id"], "cutoff_ms": cutoff_ms, "horizon_h": horizon_h,
                "feature_ids": [r["feature_id"] for r in inputs], "input_rows": inputs}
    return {"disposition": "HOLD" if errors else "DETACHED_STRUCTURAL_MATCH",
            "required_errors": errors, "context": context, "variant_id": spec["variant_id"],
            "required_feature_ids": manifest["feature_ids"], "input_manifest_sha256": None if errors else seal(manifest),
            "dependency_group_count": len(groups), "independent_vote_count": None,
            "source_authentication_verified": False, "scientific_admission": False,
            "forecast_issued": False, "publication_authority": False}

def assess_primary(spec, pin, source_bytes, sensor_bytes, observations, *, cutoff_ms, horizon_h):
    require(spec.get("fallback_of_sha256") is None, "EXPLICIT_FALLBACK_REQUIRED")
    return _assess(spec, pin, source_bytes, sensor_bytes, observations, cutoff_ms=cutoff_ms, horizon_h=horizon_h)

def assess_explicit_fallback(primary, primary_pin, fallback, fallback_pin, source_bytes, sensor_bytes, observations, *, cutoff_ms, horizon_h):
    """Explicit, predeclared variant only; missing numerical inputs cannot silently change V1."""
    require(primary.get("fallback_of_sha256") is None, "PRIMARY_NOT_PRIMARY")
    a = assess_primary(primary, primary_pin, source_bytes, sensor_bytes, observations, cutoff_ms=cutoff_ms, horizon_h=horizon_h)
    p = validate_spec(primary, primary_pin, source_bytes, sensor_bytes)
    f = validate_spec(fallback, fallback_pin, source_bytes, sensor_bytes)
    require(fallback["fallback_of_sha256"] == primary_pin and fallback["variant_id"] != primary["variant_id"], "FALLBACK_UNBOUND")
    require((fallback["model_id"], fallback["model_version"]) != (primary["model_id"], primary["model_version"]), "FALLBACK_VERSION_NOT_DISTINCT")
    require(fallback["horizons_h"] == primary["horizons_h"], "FALLBACK_HORIZON_DRIFT")
    removed = set(p)-set(f)
    require(set(f) <= set(p) and all(f[k] == p[k] for k in f), "FALLBACK_DEPENDENCY_DRIFT")
    require(removed == set(fallback["fallback_on_missing"]) and all(p[k]["mode"] == "REQUIRED" for k in removed), "FALLBACK_MASK_DRIFT")
    require(bool(removed) and set(a["required_errors"]) == removed and set(a["required_errors"].values()) <= {"MISSING", "UNAVAILABLE"}, "FALLBACK_TRIGGER_NOT_QUALIFIED")
    result = _assess(fallback, fallback_pin, source_bytes, sensor_bytes,
                    [row for row in observations if row["feature_id"] not in removed],
                    cutoff_ms=cutoff_ms, horizon_h=horizon_h)
    return {**result, "fallback_of_sha256": primary_pin, "omitted_required_features": sorted(removed)}

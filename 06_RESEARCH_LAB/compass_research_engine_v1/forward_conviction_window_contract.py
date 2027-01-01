"""KOMPAS forward-conviction window STATUS for 1_3d, 5_7d and 14_20d; never a score.

A pure, deterministic projection of one existing SHADOW_COMPASS_V2_INPUT_v1 (what the
single existing Shadow V2 invocation already binds). No I/O, no clock read, no
network, no model call. Every row is UNAVAILABLE in this version, with ordered
reasons. CRE research code only: nothing in the producer calls it. Wiring it into
the Shadow V2 producer (E1b/E2) is OWNER_GATED and needs a Chief allocation.

The gate, Cycle Navigator binding, owner-freshness and family-readiness rules mirror
the native slot SHADOW_FORWARD_CONVICTION_STATUS_v1 (scripts/learning/
shadow_compass_v2.py) without importing it, because CRE code must stay inside this
directory. Finding F-B: POSITIONING also requires the hourly_market lane, as the
native positioning() check does; the detached shadow contract reads only the
derivatives lane. A clock PASS is NOT source admission, and lineage counts are
not independent votes.
"""
from datetime import datetime, timedelta, timezone
import math
import re

from forward_conviction_preflight import WINDOWS as PREFLIGHT_WINDOWS
from forward_conviction_shadow_contract import FAMILIES as SHADOW_FAMILIES, sha

CONTRACT = "KOMPAS_FORWARD_CONVICTION_WINDOW_STATUS_v1"
INPUT_CONTRACT = "SHADOW_COMPASS_V2_INPUT_v1"
WINDOW_KEYS = ("1_3d", "5_7d", "14_20d")
WINDOWS = {window: PREFLIGHT_WINDOWS[window] for window in WINDOW_KEYS}
LEGACY_ENDPOINT = {"1_3d": "72h", "5_7d": "168h", "14_20d": None}
LEGACY_HOURS = {"72h": 72, "168h": 168}
LONGEST_DAYS = max(end for _start, end in WINDOWS.values())
FAMILY_NAMES = tuple(SHADOW_FAMILIES)

INPUT_BINDING_INVALID = "INPUT_BINDING_INVALID"
SOURCE_DEGRADED = "SOURCE_DEGRADED"
CN_SOURCE_UNAVAILABLE = "CN_SOURCE_UNAVAILABLE"
SOURCE_STALE_OR_UNAVAILABLE = "SOURCE_STALE_OR_UNAVAILABLE"
NO_EXACT_HORIZON_14_20D = "NO_EXACT_HORIZON_14_20D"
ROTATION_90D_NOT_CURRENT = "ROTATION_90D_NOT_CURRENT"
WINDOW_SEMANTICS_UNRATIFIED = "WINDOW_SEMANTICS_UNRATIFIED"
ORIGINAL_SOURCE_PROOF_UNAVAILABLE = "ORIGINAL_SOURCE_PROOF_UNAVAILABLE"
# Precedence: the first failing precondition is the row's reason. The first five reuse producer codes.
REASONS = (INPUT_BINDING_INVALID, SOURCE_DEGRADED, CN_SOURCE_UNAVAILABLE, SOURCE_STALE_OR_UNAVAILABLE,
           NO_EXACT_HORIZON_14_20D, ROTATION_90D_NOT_CURRENT, WINDOW_SEMANTICS_UNRATIFIED,
           ORIGINAL_SOURCE_PROOF_UNAVAILABLE)
APPLIES = {reason: frozenset(WINDOW_KEYS) for reason in REASONS}
APPLIES[NO_EXACT_HORIZON_14_20D] = frozenset({"14_20d"})
APPLIES[ROTATION_90D_NOT_CURRENT] = frozenset({"14_20d"})      # PROPOSAL: which family owns rotation is open
APPLIES[WINDOW_SEMANTICS_UNRATIFIED] = frozenset({"1_3d", "5_7d"})

READY = "FIRST_KNOWN_NOT_AUTHENTICATED"
INVALID = "OWNER_CLOCK_OR_OBSERVATION_INVALID"
LIQUIDITY_NOT_ADMITTED = "ORIGINAL_SETTLED_SOURCE_FRESHNESS_NOT_ADMITTED"

TARGET_DEFINITION = "UNRATIFIED"
ROW_SEMANTICS = "FORWARD_START_WINDOW_UNRATIFIED"
WINDOW_READINGS = {
    "CRE_CUTOFF_FORWARD_START": (
        "From cutoff + start days to cutoff + end days, as forward_conviction_preflight.identity defines a "
        "window. Row start_utc/end_utc use this reading with cutoff = the input issue clock."),
    "NATIVE_ISSUE_CLOCK_TO_ENDPOINT": (
        "Cumulative path from the issue clock to the legacy endpoint (72h for 1_3d, 168h for 5_7d), as the "
        "native Shadow V2 forward-conviction rows define it. No legacy endpoint exists for 14_20d."),
}
# PROPOSAL only, no skill claim: what each window would need beyond the common preconditions.
PROPOSED_WINDOW_PRECONDITIONS = {
    "1_3d": ("HOURLY_LINEAGE_WITHIN_3H",),
    "5_7d": ("HOURLY_LINEAGE_WITHIN_3H", "BREADTH_WITHIN_8H", "MACRO_CAPTURE_WITHIN_36H"),
    "14_20d": ("HOURLY_LINEAGE_WITHIN_3H", "BREADTH_WITHIN_8H", "MACRO_CAPTURE_WITHIN_36H",
               "ROTATION_90D_CURRENT", "SETTLED_LIQUIDITY_TTL_ADMITTED", "EXACT_MODEL_HORIZON_14_20D"),
}
_HEX64 = re.compile(r"[0-9a-f]{64}")
_FRESHNESS_LANES = ("pointer_freshness", "retrieval_freshness", "session_coverage_freshness",
                    "source_observation_freshness")


def _nested(value, *keys):
    for key in keys:
        if not isinstance(value, dict):
            return None
        value = value.get(key)
    return value


def _finite(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        out = float(value)
    except OverflowError:
        # Valid JSON integers can exceed the finite float range.
        return None
    return out if math.isfinite(out) else None


def _parse_utc(value):
    """Aware timestamp converted to UTC, else None (mirrors the native owner parser)."""
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.utcoffset() is None:
            return None
        return parsed.astimezone(timezone.utc)
    except (ValueError, OverflowError):
        return None


def _issue_clock(value):
    """Aware UTC issue clock whose longest window end (+20 days) is representable, else None."""
    if not isinstance(value, str):
        return None
    try:
        issued = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if issued.utcoffset() != timedelta(0):
            return None
        issued = issued.astimezone(timezone.utc)
        issued + timedelta(days=LONGEST_DAYS)
    except (ValueError, OverflowError, TypeError):
        return None
    return issued


def _z(moment):
    return None if moment is None else moment.isoformat().replace("+00:00", "Z")


def _strings(value):
    return [x for x in value if isinstance(x, str)] if isinstance(value, list) else None


def _binding_valid(value, issued):
    expected = value.get("input_sha256")
    if value.get("contract") != INPUT_CONTRACT or issued is None:
        return False
    if not isinstance(expected, str) or not _HEX64.fullmatch(expected):
        return False
    try:
        return sha({k: v for k, v in value.items() if k != "input_sha256"}) == expected
    except (TypeError, ValueError, RecursionError):
        return False


def _gate_pass(health):
    return (_nested(health, "validation_status") == "PASS"
            and _nested(health, "decision_context_status") == "PASS"
            and _nested(health, "blockers") == [])


def _gate_divergence(health):
    """OPTIONAL_LANE_ONLY: the slot gate fails, the core gate would not (a pending Chief decision)."""
    if (_nested(health, "validation_status") == "DEGRADED"
            and _nested(health, "decision_context_status") == "PASS"
            and _nested(health, "blockers") == []):
        return "OPTIONAL_LANE_ONLY"
    return "NONE"


def _cn_bound(value):
    cn = _nested(value, "source_bindings", "cycle_navigator")
    package = _nested(cn, "machine_package_sha256")
    return (_nested(cn, "status") == "PASS" and _nested(cn, "decision_projection_source") == "MACHINE_PACKAGE"
            and isinstance(package, str) and _HEX64.fullmatch(package) is not None)


def _owner_freshness_reasons(value, issued):
    """The upstream owner's own freshness contract at the issue clock; [] means PASS."""
    if issued is None:
        return ["ISSUE_CLOCK_INVALID"]
    packet_time = _parse_utc(_nested(value, "source_bindings", "auto_market_state", "packet_generated_at_utc"))
    freshness = _nested(value, "data_health", "source_health", "hourly_market", "freshness")
    reasons, max_ages = [], []
    if packet_time is None:
        reasons.append("PACKET_TIMESTAMP_MISSING")
    if not isinstance(freshness, dict):
        reasons.append("OWNER_FRESHNESS_POLICY_MISSING")
    else:
        if freshness.get("status") != "PASS":
            reasons.append("OWNER_FRESHNESS_STATUS_NOT_PASS")
        for lane in _FRESHNESS_LANES:
            row = freshness.get(lane)
            if not isinstance(row, dict):
                continue
            if row.get("status") == "UNAVAILABLE" and row.get("timestamp") is None and row.get("max_age_seconds") is None:
                continue
            maximum = _finite(row.get("max_age_seconds"))
            if maximum is None or maximum < 0:
                reasons.append(f"{lane.upper()}_MAX_AGE_UNAVAILABLE")
                continue
            max_ages.append(maximum)
            stamp = _parse_utc(row.get("timestamp"))
            if stamp is None:
                reasons.append(f"{lane.upper()}_TIMESTAMP_MISSING")
                continue
            age = (issued - stamp).total_seconds()
            if not (0 <= age <= maximum and row.get("status") == "PASS"):
                reasons.append(f"{lane.upper()}_STALE")
    if not max_ages:
        reasons.append("OWNER_FRESHNESS_MAX_AGE_UNAVAILABLE")
    if packet_time is not None and max_ages:
        age = (issued - packet_time).total_seconds()
        if not 0 <= age <= min(max_ages):
            reasons.append("PACKET_TIMESTAMP_STALE")
    return reasons


def _family_states(value, issued):
    """The producer's three per-family states. Owner clock only; never admission."""
    states = {family: INVALID for family in FAMILY_NAMES}
    states["LIQUIDITY"] = LIQUIDITY_NOT_ADMITTED          # no settled-liquidity TTL exists to admit
    if issued is None:
        return states
    market = value.get("market") or {}
    health = _nested(value, "data_health", "source_health") or {}

    def clock(stamp):
        parsed = _parse_utc(stamp)
        if parsed is None:
            raise ValueError("SOURCE_CLOCK")
        return parsed

    def fresh(stamp, hours):
        return timedelta(0) <= issued - clock(stamp) <= timedelta(hours=hours)

    def lane(name):
        return _nested(health, name, "status") == "PASS"

    def positive(*values):
        return all(_finite(v) is not None and float(v) > 0 for v in values)

    def numeric(*values):
        return all(_finite(v) is not None for v in values)

    def hourly(field):
        row = market.get(field) or {}
        opened = clock(row.get("observation_open_utc"))
        stamp = _nested(health, "hourly_market", "row", "timestamp_utc")
        return (lane("hourly_market") and _nested(health, "hourly_market", "row", "status") == "PASS"
                and clock(stamp) == opened
                and timedelta(0) <= issued - (opened + timedelta(hours=1)) <= timedelta(hours=3))

    def price():
        x = market.get("spot_hourly") or {}
        return (hourly("spot_hourly")
                and positive(*(_nested(x, k, "close") for k in ("BTCUSDT", "ETHUSDT", "ETHBTC")))
                and numeric(*(_nested(x, k, "return_1h_pct") for k in ("BTCUSDT", "ETHUSDT"))))

    def participation():
        x = market.get("current_breadth") or {}
        n = _nested(health, "breadth", "normalization") or {}
        t = _nested(health, "breadth", "temporal_selection") or {}
        return (lane("breadth") and n.get("status") == "PASS" and fresh(n.get("retrieved_at_utc"), 8)
                and t.get("observed_at_utc") == x.get("observed_at_utc") and fresh(x.get("observed_at_utc"), 8)
                and _finite(x.get("advance_ratio")) is not None and 0 <= x["advance_ratio"] <= 1
                and type(x.get("constituent_count")) is int and positive(x.get("constituent_count")))

    def positioning():
        x = market.get("derivatives_hourly") or {}
        # F-B: the derivatives lane alone is not enough; the hourly_market lane must be PASS too.
        return (lane("derivatives") and _nested(health, "derivatives", "hourly_status") == "PASS"
                and lane("hourly_market") and hourly("derivatives_hourly")
                and positive(x.get("btc_open_interest"), x.get("eth_open_interest"))
                and numeric(x.get("btc_oi_change_1h_pct"), x.get("eth_oi_change_1h_pct")))

    def regime():
        x = market.get("macro") or {}
        stamp = _nested(health, "macro_risk", "source_capture_utc")
        return (lane("macro_risk") and fresh(stamp, 36) and bool(x)
                and all(isinstance(v, dict) and v.get("status") == "PASS" and _finite(v.get("value")) is not None
                        and clock(v.get("source_timestamp")) <= clock(stamp) <= issued for v in x.values()))

    for family, check in (("PRICE", price), ("PARTICIPATION", participation),
                          ("POSITIONING", positioning), ("REGIME", regime)):
        try:
            states[family] = READY if check() else INVALID
        except (ValueError, TypeError, KeyError, AttributeError, OverflowError):
            states[family] = INVALID
    return states


def _lineages(states):
    """PRICE and POSITIONING read the same hourly row, so they count once. Not vote independence."""
    lineage_of = {"PRICE": "HOURLY_MARKET_ROW", "POSITIONING": "HOURLY_MARKET_ROW",
                  "PARTICIPATION": "BREADTH_OBSERVATION", "REGIME": "MACRO_CAPTURE"}
    groups = {}
    for family in sorted(lineage_of):
        if states.get(family) == READY:
            groups.setdefault(lineage_of[family], []).append(family)
    groups = {key: groups[key] for key in sorted(groups)}
    return {"count": len(groups), "groups": groups,
            "shared_hourly_row": groups.get("HOURLY_MARKET_ROW") == ["POSITIONING", "PRICE"],
            "independent_votes": False}


def _rotation_current(value):
    """BlockchainCenter 90-day lane PASS (not carry, not unavailable) with a value. CMC never substitutes."""
    lane = _nested(value, "data_health", "source_health", "altseason_context", "status") == "PASS"
    score = _nested(value, "market", "altseason", "blockchaincenter", "90d", "published_score")
    return lane and _finite(score) is not None


def window_status(input_value):
    """Return the window status for one Shadow V2 input. Total: malformed input never raises."""
    value = input_value if isinstance(input_value, dict) else {}
    health = value.get("data_health")
    issued = _issue_clock(value.get("issued_at_utc"))
    freshness = _owner_freshness_reasons(value, issued)
    failing = {
        INPUT_BINDING_INVALID: not _binding_valid(value, issued),
        SOURCE_DEGRADED: not _gate_pass(health),
        CN_SOURCE_UNAVAILABLE: not _cn_bound(value),
        SOURCE_STALE_OR_UNAVAILABLE: bool(freshness),
        NO_EXACT_HORIZON_14_20D: True,            # the single invocation has no 14-20 day model row
        ROTATION_90D_NOT_CURRENT: not _rotation_current(value),
        WINDOW_SEMANTICS_UNRATIFIED: True,        # CRE gate A is undecided
        ORIGINAL_SOURCE_PROOF_UNAVAILABLE: True,  # no authenticated first-known or per-family admission
    }
    rows = {}
    for window in WINDOW_KEYS:
        start_days, end_days = WINDOWS[window]
        legacy = LEGACY_ENDPOINT[window]
        start = None if issued is None else issued + timedelta(days=start_days)
        end = None if issued is None else issued + timedelta(days=end_days)
        native_end = None if issued is None or legacy is None else issued + timedelta(hours=LEGACY_HOURS[legacy])
        reasons = [reason for reason in REASONS if failing[reason] and window in APPLIES[reason]]
        rows[window] = {
            "status": "UNAVAILABLE", "bull": None, "bear": None,
            "reason": reasons[0], "reasons": reasons,
            "start_utc": _z(start), "end_utc": _z(end),
            "semantics": ROW_SEMANTICS, "legacy_endpoint": legacy,
            "readings": {"CRE_CUTOFF_FORWARD_START": {"start_utc": _z(start), "end_utc": _z(end)},
                         "NATIVE_ISSUE_CLOCK_TO_ENDPOINT": {"start_utc": _z(issued), "end_utc": _z(native_end)}},
            "proposed_window_preconditions": list(PROPOSED_WINDOW_PRECONDITIONS[window]),
        }
    states = _family_states(value, issued)
    expected = value.get("input_sha256")
    return {
        "contract": CONTRACT, "status": "UNAVAILABLE",
        "input_sha256": expected if isinstance(expected, str) else None,
        "target_definition": TARGET_DEFINITION, "window_readings": dict(WINDOW_READINGS),
        "rows": rows, "family_states": states, "independent_lineages": _lineages(states),
        "gate_divergence": _gate_divergence(health),
        "diagnostics": {
            "validation_status": _nested(health, "validation_status") if isinstance(_nested(health, "validation_status"), str) else None,
            "decision_context_status": _nested(health, "decision_context_status") if isinstance(_nested(health, "decision_context_status"), str) else None,
            "blockers": _strings(_nested(health, "blockers")),
            "optional_degraded_lanes": _strings(_nested(health, "optional_degraded_lanes")),
            "owner_freshness_reasons": freshness,
        },
        "probability": None, "first_known_authenticated": False, "scientific_admission": False,
        "production_authority": False, "publication_allowed": False,
    }

"""Task2/M06 synthetic-only forward-conviction candidate, not a forecast issuer."""
from datetime import datetime, timedelta, timezone
from math import fsum, isfinite
import re

WINDOWS = {"1_3d": (1, 3), "5_7d": (5, 7), "14_20d": (14, 20),
           "21_30d": (21, 30), "30_60d": (30, 60)}
FAMILIES = ("price_structure", "participation_rotation", "liquidity_flows",
            "positioning", "regime_context")
SEMANTICS = "CLOSE_ABOVE_REFERENCE_AT_WINDOW_END"
CONTRACT = "KOMPAS_FORWARD_CONVICTION_PREFLIGHT_v1"


def utc(value):
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", value):
        raise ValueError("CLOCK")
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def finite(value, low, high):
    if type(value) not in (int, float) or not low <= value <= high or not isfinite(value):
        raise ValueError("NUMBER")
    return value


def digest(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{64}", value):
        raise ValueError("DIGEST")
    return value


def identity(target):
    keys = ("asset", "quote", "venue", "reference_price", "reference_at", "cutoff_at",
            "window", "window_start", "window_end", "semantics")
    if set(target) != set(keys) or target["asset"] not in ("BTC", "ETH") or target["quote"] not in ("USD", "USDT"):
        raise ValueError("TARGET")
    if target["venue"] != "SYNTHETIC" or target["semantics"] != SEMANTICS:
        raise ValueError("SYNTHETIC_TARGET_ONLY")
    finite(target["reference_price"], 1e-12, 1e12)
    if target["window"] not in WINDOWS:
        raise ValueError("TARGET_WINDOW")
    start, end = WINDOWS[target["window"]]
    reference, cutoff = utc(target["reference_at"]), utc(target["cutoff_at"])
    if not reference <= cutoff < utc(target["window_start"]):
        raise ValueError("CUTOFF")
    if (utc(target["window_start"]) != cutoff + timedelta(days=start) or
            utc(target["window_end"]) != cutoff + timedelta(days=end)):
        raise ValueError("TARGET_WINDOW")
    return tuple(target[k] for k in keys)


def _base(target):
    return {"contract": CONTRACT, "target": dict(target), "status": "UNAVAILABLE",
            "bull": None, "bear": None, "analytic_confidence": "UNQUALIFIED",
            "probability": None, "scientific_admission": False,
            "production_authority": False, "trading_authority": False}


def conviction(target, rows):
    """Equal-family score hypothesis; never authenticate provenance or score outcomes.

    Inputs are synthetic typed *forward* views, not contemporaneous indicators.
    Exact duplicate source/lineage rejection is a guard, not independence proof.
    """
    key = identity(target)
    out = _base(target)
    seen, hashes, upstream, scores = set(), set(), set(), []
    cutoff = utc(target["cutoff_at"])
    for row in rows:
        family = row["family"]
        if family not in FAMILIES or family in seen:
            raise ValueError("FAMILY")
        if identity(row["target"]) != key or row["kind"] != "FORWARD_VIEW":
            raise ValueError("MISMATCHED_FORWARD_VIEW")
        stamp, known = utc(row["observed_at"]), utc(row["declared_known_at"])
        if not stamp <= known <= cutoff:
            raise ValueError("SOURCE_CLOCK")
        sha = digest(row["source_sha256"])
        lineage = row["upstream_families"]
        if (not isinstance(lineage, list) or not lineage or
                any(not isinstance(x, str) or not re.fullmatch(r"[a-z0-9_]{1,64}", x) for x in lineage) or
                len(set(lineage)) != len(lineage) or upstream.intersection(lineage) or sha in hashes):
            raise ValueError("SOURCE_OVERLAP")
        seen.add(family)
        hashes.add(sha)
        upstream.update(lineage)
        if row["score"] is not None:
            scores.append(finite(row["score"], -1, 1))
    out["available_families"] = len(scores)
    out["required_families"] = len(FAMILIES)
    if len(scores) != len(FAMILIES):
        out["reason"] = "MISSING_FORWARD_EVIDENCE"
        return out
    mean = fsum(scores) / len(FAMILIES)
    bull = min(99, max(1, round(50 + 50 * mean, 1)))
    gross = fsum(abs(x) for x in scores) / len(FAMILIES)
    positive, negative = sum(x > 0 for x in scores), sum(x < 0 for x in scores)
    out.update(status="SYNTHETIC_CANDIDATE_ONLY", bull=bull, bear=round(100-bull, 1),
               signed_strength=mean, gross_strength=gross, supporting_bull=positive,
               supporting_bear=negative, neutral_families=len(FAMILIES)-positive-negative,
               evidence_relationship="CONFLICTING" if positive and negative else
               "ONE_SIDED" if positive or negative else "ALL_NEUTRAL",
               directional_coherence=abs(mean)/gross if gross else None)
    return out


def compare_challenger(target, rows, b1):
    """Compare directional signs only; B1 probability is not conviction.

    The upstream B1 adapter is not implemented here. A missing/mismatched target
    never becomes a neutral B1 view. No new B1 issuance or official scale change.
    """
    key = identity(target)
    candidate = conviction(target, rows)
    result = {"status": "UNAVAILABLE", "scientific_admission": False,
              "production_authority": False, "b1_probability": None}
    if candidate["status"] != "SYNTHETIC_CANDIDATE_ONLY" or b1 is None:
        return result
    if (identity(b1["target"]) != key or b1["formula_version"] != "B1" or
            b1["semantics"] != SEMANTICS or b1["applied"] is not True or
            b1["has_directional_view"] is not True):
        return result
    digest(b1["source_sha256"])
    if not utc(b1["issued_at"]) <= utc(b1["declared_known_at"]) <= utc(target["cutoff_at"]):
        raise ValueError("B1_SOURCE_CLOCK")
    p = finite(b1["p_up"], 0, 1)
    strength = finite(candidate["signed_strength"], -1, 1)
    sign = lambda x: (x > 0) - (x < 0)
    result.update(status="SYNTHETIC_COMPARISON_ONLY", b1_probability=p,
                  relationship="AGREE" if sign(strength) == sign(p-.5) else
                  "NEUTRAL_OR_DIFFERENT" if not sign(strength) or p == .5 else "DISAGREE")
    return result


def synthetic_path_geometry(target, observations):
    """Proposed cumulative path target, synthetic counterexamples only.

    This is not a forecast issuer, market-wide label, or registered outcome scorer.
    Separate path level, terminal level and adverse excursion; no price extrapolation.
    """
    from math import log
    if (set(target) != {"venue", "asset", "quote", "issue_at", "reference_at", "reference_price", "hours"}
            or target["venue"] != "SYNTHETIC" or target["asset"] not in ("BTC", "ETH")
            or target["quote"] not in ("USD", "USDT") or type(target["hours"]) is not int
            or target["hours"] not in (72, 168)):
        raise ValueError("SYNTHETIC_PATH_TARGET")
    issue, reference = utc(target["issue_at"]), utc(target["reference_at"])
    floor = issue.replace(minute=0, second=0, microsecond=0)
    if reference != floor:
        raise ValueError("REFERENCE_CLOCK")
    p0 = finite(target["reference_price"], 1e-12, 1e12)
    expected = [floor + timedelta(hours=i) for i in range(1, target["hours"]+1)]
    if not isinstance(observations, list) or len(observations) != len(expected):
        raise ValueError("PATH_GRID")
    levels = []
    for row, end in zip(observations, expected):
        if set(row) != {"end_utc", "close", "source"} or row["source"] != "SYNTHETIC" or utc(row["end_utc"]) != end:
            raise ValueError("PATH_GRID")
        levels.append(log(finite(row["close"], 1e-12, 1e12)/p0))
    mean = fsum(levels)/len(levels)
    return {"status": "SYNTHETIC_PATH_GEOMETRY_ONLY", "mean_log_level": mean,
            "terminal_log_level": levels[-1], "min_log_level": min(0.0, *levels),
            "max_log_level": max(0.0, *levels), "observations": len(levels),
            "scientific_admission": False, "production_authority": False}

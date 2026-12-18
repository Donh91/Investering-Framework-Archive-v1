"""Shadow S1-to-Chief handoff. No network, writes, approval or merge authority."""

import hashlib
import json
import re
from datetime import datetime

REPO = "Donh91/Investering-Framework-Archive-v1"
SCHEMA = "S1_CHIEF_HANDOFF_v1"


def _sha(value):
    return isinstance(value, str) and re.fullmatch(r"[a-f0-9]{40}", value) is not None


def _positive(value):
    return type(value) is int and value > 0


def _time(value):
    if not isinstance(value, str) or not value.endswith("Z"):
        raise ValueError("UTC timestamp required")
    return datetime.fromisoformat(value[:-1] + "+00:00")


def handoff(decision, brief, now):
    """Project a verified reader's snapshot; the caller authenticates its source.

    An empty result on invalid data is unknown, never permission to close a case.
    Only structured numbers and risk enums leave the projector; no PR text does.
    """
    out = {"schema": SCHEMA, "authority": "NONE", "merge_authorized": False,
           "owner_approval_requested": False, "cases": [], "status": "UNVERIFIED"}
    if not isinstance(decision, dict) or not isinstance(brief, dict):
        return out
    if (decision.get("schema") != "S1_DECISION_V1"
            or decision.get("observer") != "S1_OBSERVER_v10"
            or brief.get("schema") != "S1_TICK_BRIEF_V1"
            or brief.get("repo") != {"full_name": REPO, "id": 1289482022, "identity": True}
            or brief.get("complete") is not True or decision.get("pins_ok") is not True
            or not _sha(decision.get("main"))
            or any(decision.get(k) != brief.get(k)
                   for k in ("main", "run_id", "run_attempt", "generated_at"))
            or not _positive(decision.get("run_id"))
            or not _positive(decision.get("run_attempt"))
            or not isinstance(brief.get("prs"), list)):
        return out
    try:
        issued = _time(decision["generated_at"])
        current = _time(now)
        expiry = _time(decision.get("expires_at"))
        if not issued <= current < expiry or (current - issued).total_seconds() > 2700:
            return dict(out, status="STALE_OR_FUTURE")
    except (ValueError, KeyError, TypeError, OverflowError):
        return out
    cases = []
    seen = set()
    for entry in brief["prs"]:
        if not (isinstance(entry, dict) and _positive(entry.get("n"))
                and _sha(entry.get("head")) and entry["n"] not in seen
                and isinstance(entry.get("lane"), dict)
                and isinstance(entry.get("thin"), dict)):
            return out
        seen.add(entry["n"])
        risks = (entry["lane"].get("risk_floor"), entry["thin"].get("risk"))
        if not all(r in ("LOW", "MEDIUM", "HIGH", "HIGH_IMPACT", "OWNER_GATED",
                         "EXTREME", "UNCLEAR") for r in risks):
            return out
        if any(r not in ("LOW", "MEDIUM") for r in risks):
            pr, head = entry["n"], entry["head"]
            key = hashlib.sha256(f"{REPO}#{pr}:{head}:HIGH_EVIDENCE".encode()).hexdigest()
            cases.append({"pr": pr, "head": head, "key": key,
                          "next": "CHIEF_RECHECK_NON_OWNER_GATES",
                          "risk_floor": risks[0], "observed_risk": risks[1]})
    return dict(out, status="SHADOW_ONLY", cases=cases, run=decision["run_id"],
                attempt=decision["run_attempt"], main=decision["main"])


if __name__ == "__main__":
    import sys

    envelope = json.load(sys.stdin)
    print(json.dumps(handoff(envelope["decision"], envelope["brief"], envelope["now"]),
                     sort_keys=True))

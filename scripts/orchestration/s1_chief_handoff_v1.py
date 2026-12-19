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
    if not isinstance(value, str) or re.fullmatch(
            r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?Z", value) is None:
        raise ValueError("UTC timestamp required")
    return datetime.fromisoformat(value[:-1] + "+00:00")


def handoff(decision, brief, now):
    """Project a verified reader's snapshot; the caller authenticates its source.

    An empty result on invalid data is unknown, never permission to close a case.
    Only structured numbers and risk enums leave the projector; no PR text does.
    Only non-draft entries in the brief are evaluated. An invalid or partial
    result is never permission to close or clear existing Chief follow-up.
    """
    out = {"schema": SCHEMA, "authority": "NONE", "merge_authorized": False,
           "owner_approval_requested": False, "cases": [], "status": "UNVERIFIED"}
    if not isinstance(decision, dict) or not isinstance(brief, dict):
        return out
    repo = brief.get("repo")
    if (decision.get("schema") != "S1_DECISION_V1"
            or decision.get("observer") != "S1_OBSERVER_v10"
            or brief.get("schema") != "S1_TICK_BRIEF_V1"
            or not isinstance(repo, dict) or repo.get("full_name") != REPO
            or type(repo.get("id")) is not int or repo["id"] != 1289482022
            or repo.get("identity") is not True
            or brief.get("complete") is not True or decision.get("pins_ok") is not True
            or not _sha(decision.get("main"))
            or any(decision.get(k) != brief.get(k)
                   for k in ("main", "run_id", "run_attempt", "generated_at"))
            or not _positive(decision.get("run_id"))
            or not _positive(decision.get("run_attempt"))
            or not _positive(brief.get("run_id"))
            or not _positive(brief.get("run_attempt"))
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
    skipped = unknown = 0
    counts = {}
    for entry in brief["prs"]:
        if isinstance(entry, dict) and _positive(entry.get("n")):
            counts[entry["n"]] = counts.get(entry["n"], 0) + 1
    allowed = ("LOW", "MEDIUM", "HIGH", "HIGH_IMPACT", "OWNER_GATED",
               "EXTREME", "UNCLEAR")

    def risk(container, field, default="UNCLEAR"):
        value = container.get(field, default) if isinstance(container, dict) else default
        return value if value in allowed else "UNCLEAR"

    for entry in brief["prs"]:
        if not (isinstance(entry, dict) and _positive(entry.get("n"))
                and counts[entry["n"]] == 1 and _sha(entry.get("head"))):
            unknown += 1
            continue
        if entry.get("skip") == "B1:fork_head":
            skipped += 1
            continue
        item = entry.get("item")
        risks = (risk(entry.get("lane"), "risk_floor"),
                 risk(entry.get("thin"), "risk"),
                 "LOW" if item is None else risk(item, "risk"))
        if entry.get("skip") or "UNCLEAR" in risks:
            unknown += 1
        if entry.get("skip") or any(r not in ("LOW", "MEDIUM") for r in risks):
            pr, head = entry["n"], entry["head"]
            key = hashlib.sha256(f"{REPO}#{pr}:{head}:HIGH_EVIDENCE".encode()).hexdigest()
            cases.append({"pr": pr, "head": head, "key": key,
                          "next": "CHIEF_RECHECK_NON_OWNER_GATES",
                          "risk_floor": risks[0], "observed_risk": risks[1],
                          "item_risk": risks[2]})
    return dict(out, status="SHADOW_PARTIAL" if unknown else "SHADOW_ONLY",
                cases=cases, skipped_entries=skipped, unknown_entries=unknown,
                run=decision["run_id"], attempt=decision["run_attempt"], main=decision["main"])


if __name__ == "__main__":
    import sys

    envelope = json.load(sys.stdin)
    print(json.dumps(handoff(envelope["decision"], envelope["brief"], envelope["now"]),
                     sort_keys=True))

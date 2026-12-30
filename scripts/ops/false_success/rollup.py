"""Small receiver for the existing daily owner. Does not publish or start anything."""
import hashlib
import json
import subprocess
from collections import Counter
from datetime import datetime, time, timedelta

from .historical_truth import DAILY, ZONE, instant
from .weekly_completion import weekly

V2 = "DAILY_MACHINE_THROUGHPUT_RECEIPT_v2"


def prior_day(data, day, *, as_of=None):
    body = {k:v for k,v in data.items() if k != "receipt_sha256"}
    digest = hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":")).encode())
    w = data["window"]
    start = datetime.combine(day, time.min, tzinfo=ZONE)
    cutoff = as_of if as_of is not None else datetime.now(ZONE)
    collected, generated = instant(data["census_collected_at"]), instant(data["generated_at_utc"])
    if (not start + timedelta(days=1) <= collected <= generated <= cutoff
            or data["contract"] != V2 or data["receipt_sha256"] != digest.hexdigest()
            or data["authority"] != "OPERATIONAL_OBSERVABILITY_ONLY" or data["status"] != "PASS"
            or w["closed_window"] is not True or w["timezone"] != ZONE.key
            or w["local_date"] != str(day) or instant(w["start_utc"]) != start
            or instant(w["end_utc"]) != start + timedelta(days=1)):
        raise ValueError(f"Unverified v2 input {day}")
    return data["workflow_activity"]


def summarize(week, metrics):
    if len(metrics) != 7:
        raise ValueError("Incomplete week")
    durations = Counter()
    for m in metrics:
        if (m["coverage"] != "COMPLETE" or m["outcome_coverage"] != "COMPLETE" or m["faults"]
                or sum(g["runs"] for g in m["by_workflow_id"].values()) != m["runs_created"]):
            raise ValueError("Inconclusive workflow census")
        for wid, group in m["by_workflow_id"].items():
            durations[wid] += group.get("elapsed_seconds", 0)
    research, flow, learning = week["research"], week["flow"], week["learning"]
    blocked = research["nonadmission_affected_candidates_nonexclusive"]
    return {
        "authority": "OBSERVATION_ONLY", "revision": week["revision"],
        "start": week["start"], "end_exclusive": week["end_exclusive"],
        "largest_workflow_spans_seconds": durations.most_common(5),
        "billing_and_cpu": None, "dependencies_across_tasks": None,
        "new_validated_closures": flow["added_validated_closures_7d"],
        "lost_validated_closures": flow["lost_validated_closures_7d"],
        "use_verified": None, "lead_time_gain_pct": None,
        "research": research, "largest_research_blocker": max(blocked, key=blocked.get, default=None),
        "decision_impact": learning, "safe_removal": None,
        "priority_test": {k:week["replay"][k] for k in (
            "evaluable_weeks","changed_sets","queue_hits","challenger_hits","decision")},
        "next_check": ("VERIFY_ONE_SOURCE_ACCEPTANCE_CLOCK" if blocked.get("FORECAST_SOURCE_ANCHOR_REJECTED")
                       else "VERIFY_NEXT_CONSUMER_RECEIPT"),
    }


def closed_week(repo, day, current):
    """Call on the day closing a week. Previous six hashes come from the same Git tree."""
    rev = subprocess.check_output(["git","rev-parse","HEAD"], cwd=repo, text=True).strip()
    metrics = []
    missing = []
    for delta in range(6, 0, -1):
        d = day - timedelta(days=delta)
        path = f"{DAILY}/{d:%Y/%m}/{d}.json"
        try:
            raw = subprocess.check_output(["git","show",f"{rev}:{path}"], cwd=repo, stderr=subprocess.PIPE)
            metrics.append(prior_day(json.loads(raw), d))
        except (ValueError, KeyError, TypeError, subprocess.CalledProcessError):
            missing.append(str(d))
    if missing:
        return {"coverage":"UNKNOWN", "missing_or_unverified_days":missing}
    end = datetime.combine(day + timedelta(days=1), time.min, tzinfo=ZONE)
    return summarize(weekly(repo, rev, end), [*metrics, current])

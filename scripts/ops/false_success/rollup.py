"""Small receiver for the existing daily owner. Does not publish or start anything."""
import hashlib
import json
import subprocess
from collections import Counter, defaultdict
import re
from datetime import datetime, time, timedelta

from .historical_truth import DAILY, ZONE, instant
from .run_census import PR_FAILURES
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


def recurring_pr_failures(metrics):
    """Deduplicate revisions across dates. The number of still-blocked PRs is unknown."""
    heads, pending = defaultdict(set), Counter()
    if len(metrics) != 7:
        return None
    for m in metrics:
        failed = m.get("failed_pr_heads")
        if not isinstance(failed, dict):
            return None
        expected = {}
        for workflow, group in m["by_workflow_id"].items():
            n = group.get("latest_pr_failures", 0)
            held = group.get("pr_action_required", 0)
            if (type(n) is not int or type(held) is not int or n < 0 or held < 0
                    or n + held > group["runs"]):
                return None
            if held:
                pending[workflow] += held
            if n:
                expected[workflow] = n
        if failed.keys() != expected.keys():
            return None
        action_count = sum(g.get("pr_action_required", 0) for g in m["by_workflow_id"].values())
        if expected or action_count:
            events, results = m.get("by_event"), m.get("by_conclusion")
            if not isinstance(events, dict) or not isinstance(results, dict):
                return None
            holds = results.get("action_required", 0)
            if type(holds) is not int or action_count > holds:
                return None
            bounds = [events.get("pull_request", 0), m.get("failed_runs")]
            outcomes = [results.get(k, 0) for k in PR_FAILURES]
            if (any(type(n) is not int or n < 0 for n in bounds + outcomes)
                    or sum(expected.values()) + action_count > min(bounds)
                    or sum(expected.values()) > sum(outcomes)):
                return None
        for workflow, revisions in failed.items():
            if (not isinstance(revisions, list)
                    or not revisions or len(revisions) > expected[workflow]
                    or not all(isinstance(s, str) and re.fullmatch(r"[a-f0-9]{40}", s)
                               and int(s, 16) for s in revisions)
                    or len(revisions) != len(set(revisions))):
                return None
            heads[workflow].update(revisions)
    counts = Counter({k:len(v) for k,v in heads.items()})
    return {"by_distinct_failed_revision": counts.most_common(5),
            "action_required_runs_by_workflow": dict(pending), "currently_blocked_prs": None}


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
    failures = recurring_pr_failures(metrics)
    if failures is None:
        return {"coverage":"UNKNOWN", "reason":"UNVERIFIED_PR_FAILURES"}
    research, flow, learning = week["research"], week["flow"], week["learning"]
    blocked = research["nonadmission_affected_candidates_nonexclusive"]
    common = failures["by_distinct_failed_revision"]
    return {
        "coverage": "COMPLETE", "authority": "OBSERVATION_ONLY", "revision": week["revision"],
        "start": week["start"], "end_exclusive": week["end_exclusive"],
        "largest_workflow_spans_seconds": durations.most_common(5),
        "recurring_pull_request_failures": failures,
        "ready_to_receipt_proxy_median_hours": flow["ready_to_receipt_proxy_median_hours"],
        "ready_to_receipt_proxy_n": flow["ready_to_receipt_proxy_n"],
        "target_reduction_pct": flow["goal_reduction_pct"],
        "billing_and_cpu": None, "dependencies_across_tasks": None,
        "new_validated_closures": flow["added_validated_closures_7d"],
        "lost_validated_closures": flow["lost_validated_closures_7d"],
        "use_verified": None, "lead_time_gain_pct": None,
        "research": research, "largest_research_blocker": max(blocked, key=blocked.get, default=None),
        "decision_impact": learning, "safe_removal": None,
        "priority_test": {k:week["replay"][k] for k in (
            "evaluable_weeks","changed_sets","queue_hits","challenger_hits","decision")},
        "next_check": ("CHECK_CURRENT_PR_FAILURES_IN_S1" if common and common[0][1] > 1
                       else "VERIFY_ONE_SOURCE_ACCEPTANCE_CLOCK" if blocked.get("FORECAST_SOURCE_ANCHOR_REJECTED")
                       else "VERIFY_NEXT_CONSUMER_RECEIPT"),
    }


def closed_week(repo, day, current):
    """Call on the day closing a week. Previous six hashes come from the same Git tree."""
    rev = subprocess.check_output(["git","rev-parse","HEAD"], cwd=repo, text=True).strip()
    if current["outcome_coverage"] != "COMPLETE":
        return {"coverage":"UNKNOWN", "missing_or_unverified_days":[str(day)]}
    metrics = []
    missing = []
    for delta in range(6, 0, -1):
        d = day - timedelta(days=delta)
        path = f"{DAILY}/{d:%Y/%m}/{d}.json"
        try:
            raw = subprocess.check_output(["git","show",f"{rev}:{path}"], cwd=repo, stderr=subprocess.PIPE)
            metrics.append(prior_day(json.loads(raw), d))
        except (ValueError, KeyError, TypeError, AttributeError, subprocess.CalledProcessError):
            missing.append(str(d))
    if missing:
        return {"coverage":"UNKNOWN", "missing_or_unverified_days":missing}
    end = datetime.combine(day + timedelta(days=1), time.min, tzinfo=ZONE)
    return summarize(weekly(repo, rev, end), [*metrics, current])

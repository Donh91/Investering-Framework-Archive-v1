"""Join weekly operations with research and the original queue, without publishing.

Input: seven consecutive Actions census envelopes named YYYY-MM-DD.json, optionally
pr/<number>.json for independently collected native facts. No tokens or provider data.
"""
import argparse
import json
from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta
from pathlib import Path

from .historical_truth import REPO, ZONE, instant
from .reconcile import read
from .run_census import FAILURES, workflow_metrics
from .weekly_completion import weekly


def capacity(envelopes, first_day):
    if len(envelopes) != 7:
        raise ValueError("Expected seven daily censuses")
    seen, groups, totals, repeat = set(), defaultdict(Counter), Counter(), Counter()
    daily = []
    for i, payload in enumerate(envelopes):
        day = first_day + timedelta(days=i)
        start = datetime.combine(day, time.min, tzinfo=ZONE)
        m = workflow_metrics(payload, start, start + timedelta(days=1), repo=REPO)
        if m["coverage"] != "COMPLETE":
            raise ValueError(f"Unknown population {day}: {m['faults']}")
        daily.append(dict(day=str(day), **{k: m[k] for k in (
            "runs_created", "scheduled_runs", "scheduled_failed_runs", "scheduled_success_rate_pct",
            "outcome_coverage", "unresolved_run_ids")}))
        history = defaultdict(list)
        for previous in payload["attempts"]:
            history[previous["id"]].append(previous)
        for segment in payload["segments"]:
            if segment.get("split"):
                continue
            for r in segment["workflow_runs"]:
                key = r["id"]
                if key in seen:
                    raise ValueError("Id repeated across days")
                seen.add(key)
                path = r.get("path") or str(r["workflow_id"])
                g = groups[path]
                g["runs"] += 1
                if key in m["unresolved_run_ids"]:
                    g["unresolved"] += 1
                    continue
                if r["conclusion"] == "skipped":
                    g["skipped"] += 1
                    continue
                if r["event"] == "pull_request" and r.get("head_sha"):
                    repeat[(path, r["head_sha"])] += 1
                for a in history[key] + [r]:
                    if not a["run_started_at"] or a["conclusion"] == "skipped":
                        continue
                    seconds = int((instant(a["updated_at"])-instant(a["run_started_at"])).total_seconds())
                    g["elapsed_s"] += seconds
                    if a["run_attempt"] > 1:
                        g["retry_s"] += seconds
                    if a["conclusion"] in FAILURES:
                        g["failed_attempts"] += 1
                        g["failed_s"] += seconds
    for g in groups.values():
        totals.update(g)
    return dict(days=daily, totals=dict(totals), unit="non-skipped workflow span, not CPU or cost",
                extra_pr_runs_same_path_and_head=sum(n-1 for n in repeat.values()),
                avoidable_seconds=None, consumed_outputs=None,
                workflows=dict(sorted(groups.items(), key=lambda t: -t[1]["elapsed_s"])))


def link_native(flow, folder, end):
    """Match immutable merge, evidence timing and PR head. Comments do not establish use."""
    matched, ci, review, mentions = set(), set(), set(), set()
    for task in flow["lineage"]:
        n = task["pr"]
        if not n or not (folder/f"{n}.json").exists():
            continue
        p = read(folder/f"{n}.json")
        if (p["pr"] != n or not task["merge_on_lineage"] or p["base"] != "main"
                or task["merge_on_lineage"] != p["merge"] or not p["merged_at"]
                or instant(p["merged_at"]) >= end):
            continue
        matched.add(n)
        limit = instant(p["merged_at"])
        runs = [r for r in p.get("ci_by_head") or [] if r["head_sha"] == p["head"]
                and r["event"] == "pull_request" and instant(r["updated_at"]) <= limit]
        reviews = [r for r in p["head_reviews"] or [] if r["commit_id"] == p["head"]
                   and r["submitted_at"] and instant(r["submitted_at"]) <= limit]
        if runs:
            ci.add(n)
        if reviews:
            review.add(n)
        if any(r["kind"] == "S1_CONSUMER_COMPLETION_v1" and r["merge_ref"]
               and instant(r["updated"]) < end for r in p.get("receipt_mentions", [])):
            mentions.add(n)
        task["native"] = dict(head=p["head"], merged_at=p["merged_at"],
                              observed_ci_by_head={r["id"]:r["conclusion"] for r in runs} or None,
                              observed_reviews={r["id"]:r["state"] for r in reviews} or None,
                              verified_use=None)
    flow["native_pr_evidence"] = dict(merge_matches=len(matched), ci_present_by_head=len(ci),
                                      exact_head_review_present=len(review),
                                      consumer_mentions_for_review=sorted(mentions),
                                      required_test_coverage=None, review_acceptance=None)


def report(repo, revision, last_day, inputs):
    end = datetime.combine(last_day + timedelta(days=1), time.min, tzinfo=ZONE)
    first = last_day - timedelta(days=6)
    activity = capacity([read(inputs/f"{first+timedelta(days=i)}.json") for i in range(7)], first)
    data = weekly(repo, revision, end)
    link_native(data["flow"], inputs/"pr", end)
    data["capacity"] = activity
    data["use_by_chief_or_s1"] = None
    data["next_check"] = ("RECONCILE_UNKNOWN_ATTEMPTS" if activity["totals"].get("unresolved")
                          else "VERIFY_ONE_SOURCE_ACCEPTANCE_CLOCK" if
                          data["research"]["nonadmission_affected_candidates_nonexclusive"].get(
                              "FORECAST_SOURCE_ANCHOR_REJECTED") else "VERIFY_NEXT_CONSUMER_RECEIPT")
    return data


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path("."))
    parser.add_argument("--revision", required=True)
    parser.add_argument("--last-day", type=date.fromisoformat, required=True)
    parser.add_argument("--inputs", type=Path, required=True)
    print(json.dumps(report(**vars(parser.parse_args())), indent=2))

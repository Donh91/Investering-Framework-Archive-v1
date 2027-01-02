"""Read-only Actions inventory. One run per id in [created_start, created_end).

The API filters creation time, not start time. A run queued across midnight stays
in its creation cohort. Rates describe the API-visible attempts at collection,
not a historical snapshot of what was known at midnight. Keep the envelope
with the run artifact, not in the hot receipt. No model or dispatch calls.

Exit 0 certifies observation coverage only. Exit 2 indicates unusable input or
an incomplete inventory. Exit 3 preserves a complete inventory with at least
one unresolved outcome. Never publish a success rate for either gap.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import time
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

UTC = timezone.utc
SECOND = timedelta(seconds=1)
CAP = 1000
PAGE = 100
CONTRACT = "ACTIONS_CREATED_CENSUS_v1"
FAILURES = {"failure", "timed_out", "startup_failure", "action_required"}
# Retain the owner's adverse run count. An approval hold does not prove a job ran.
PR_FAILURES = FAILURES - {"action_required"}
TERMINAL = FAILURES | {"success", "skipped", "neutral", "cancelled", "stale"}
FIELDS = ("id", "workflow_id", "head_sha", "path", "event", "run_attempt", "status", "conclusion",
          "created_at", "run_started_at", "updated_at")


def _stamp(value):
    try:
        if isinstance(value, str):
            value = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if isinstance(value, datetime) and value.utcoffset() is not None:
            return value.astimezone(UTC)
    except (ValueError, OverflowError):
        pass
    return None


def _iso(dt):
    return dt.isoformat().replace("+00:00", "Z")


def _window(start, end):
    start, end = _stamp(start), _stamp(end)
    if not start or not end or start >= end or start.microsecond or end.microsecond:
        raise ValueError("Expected ordered timezone-aware whole-second bounds")
    return start, end


def _positive(value):
    return type(value) is int and value > 0


def _valid_repo(repo):
    return isinstance(repo, str) and re.fullmatch(r"[\w.-]+/[\w.-]+", repo) and ".." not in repo


def _gh(path, **params):
    query = []
    for key, value in params.items():
        query.extend(["-f", f"{key}={value}"])
    return json.loads(subprocess.run(["gh", "api", "--method", "GET", path, *query],
                                     check=True, capture_output=True, timeout=10).stdout)


def _project(raw):
    if not isinstance(raw, dict):
        return {}
    row = {key: raw.get(key) for key in FIELDS}
    repo = raw.get("repository")
    row["repository_name"] = repo.get("full_name") if isinstance(repo, dict) else None
    return row


def collect_runs(repo, start, end, *, fetch=_gh, max_calls=130):
    """Split saturated queries before paginating. Stop on transport or budget loss."""
    start, end = _window(start, end)
    if not _valid_repo(repo) or not _positive(max_calls):
        raise ValueError("Invalid repository or request budget")
    path = f"/repos/{repo}/actions/runs"
    segments, scheduled_segments, attempts, faults = [], [], [], []
    calls = 0
    deadline = time.monotonic() + 360

    class StopCollection(Exception):
        pass

    def get(endpoint, **fields):
        nonlocal calls
        if calls >= max_calls:
            raise StopCollection("CALL_BUDGET")
        if time.monotonic() >= deadline:
            raise StopCollection("TIME_BUDGET")
        calls += 1
        try:
            return fetch(endpoint, **fields)
        except (OSError, subprocess.SubprocessError, ValueError):
            # Do not log response bodies or retry 429s.
            raise StopCollection("REQUEST_ERROR") from None

    def walk(lo, hi, target, **filters):
        created = f"{_iso(lo)}..{_iso(hi - SECOND)}"
        segment = {"start": _iso(lo), "end": _iso(hi), "workflow_runs": []}
        target.append(segment)
        for number in range(1, CAP // PAGE + 1):
            data = get(path, created=created, per_page=PAGE, page=number, **filters)
            if not isinstance(data, dict) or not isinstance(data.get("workflow_runs"), list):
                faults.append("INVALID_PAGE")
                return
            rows = data["workflow_runs"]
            segment["workflow_runs"].extend(map(_project, rows))
            total = data.get("total_count")
            if type(total) is not int or total < 0 or segment.setdefault("total_count", total) != total:
                faults.append("INVALID_OR_CHANGED_TOTAL")
                return
            expected = min(PAGE, total - PAGE * (number - 1))
            if len(rows) != expected:
                faults.append("INVALID_PAGE_SIZE")
                return
            if total >= CAP:
                if hi - lo == SECOND:
                    faults.append("SATURATED_SECOND")
                    return
                mid = lo + ((hi - lo) // SECOND // 2) * SECOND
                segment["split"] = True
                walk(lo, mid, target, **filters)
                walk(mid, hi, target, **filters)
                return
            if PAGE * number >= total:
                return

    try:
        walk(start, end, segments)
        # A separate query detects dropped scheduled runs even if the primary
        # endpoint silently understates both total_count and the returned rows.
        walk(start, end, scheduled_segments, event="schedule")
        seen = set()
        for segment in segments + scheduled_segments:
            if segment.get("split"):
                continue
            for row in segment["workflow_runs"]:
                rid, latest = row.get("id"), row.get("run_attempt")
                if not _positive(rid) or not _positive(latest) or rid in seen:
                    continue
                seen.add(rid)
                for n in range(1, latest):
                    prior = _project(get(f"{path}/{rid}/attempts/{n}"))
                    if prior.get("id") != rid or prior.get("run_attempt") != n:
                        faults.append("ATTEMPT_ID_MISMATCH")
                    attempts.append(prior)
    except StopCollection as exc:
        faults.append(str(exc))
    return {"contract": CONTRACT, "repo": repo, "start": _iso(start), "end": _iso(end),
            "calls": calls, "collected_at": _iso(datetime.now(UTC)),
            "segments": segments, "scheduled_segments": scheduled_segments,
            "attempts": attempts, "faults": sorted(set(faults))}


def _inventory(data, segments, start, end, faults, conflicts):
    """Recount segment cardinality and distinct ids. A probe cannot certify a leaf."""
    runs, probes = {}, []
    cursor = start
    repo = data.get("repo")
    collected = _stamp(data.get("collected_at"))
    if (data.get("contract") != CONTRACT or not _valid_repo(repo)
            or data.get("start") != _iso(start) or data.get("end") != _iso(end)
            or not collected or not end <= collected <= datetime.now(UTC)):
        faults.add("INVALID_BINDING")
    for seg in segments:
        if (not isinstance(seg, dict) or not isinstance(seg.get("workflow_runs"), list)
                or type(seg.get("split", False)) is not bool):
            faults.add("INVALID_SEGMENT")
            continue
        lo, hi = _stamp(seg.get("start")), _stamp(seg.get("end"))
        if not lo or not hi or not start <= lo < hi <= end:
            faults.add("INVALID_RANGE")
            continue
        total, rows = seg.get("total_count"), seg["workflow_runs"]
        if seg.get("split") is True:
            probes.append((lo, hi, total, rows))
            continue
        if cursor != lo or type(total) is not int or total >= CAP or total != len(rows):
            faults.add("SEGMENT_COVERAGE")
        cursor = hi
        for row in rows:
            if not isinstance(row, dict) or not _positive(row.get("id")):
                faults.add("INVALID_RUN_ID")
                continue
            created = _stamp(row.get("created_at"))
            if not created or not lo <= created < hi or row.get("repository_name") != repo:
                faults.add("OUTSIDE_COHORT")
                continue
            if (not _positive(row.get("workflow_id")) or not isinstance(row.get("event"), str)
                    or not row["event"].strip()):
                faults.add("MISSING_WORKFLOW_OR_EVENT")
            if row["id"] in runs:
                faults.add("DUPLICATE_OR_CONFLICT")
                if runs[row["id"]] != row:
                    conflicts.add(row["id"])
            runs.setdefault(row["id"], row)
    if cursor != end:
        faults.add("INCOMPLETE_RANGE")
    for lo, hi, total, rows in probes:
        observed = sum(lo <= _stamp(r["created_at"]) < hi for r in runs.values())
        # Saturated totals are lower bounds (e.g. 2,500 for a larger day).
        # Every probe ID must still be present, and no leaf can use this rule.
        if (not _positive(total) or total < CAP or observed < total
                or len(rows) != PAGE or any(not isinstance(r, dict) or not _positive(r.get("id"))
                                            or runs.get(r["id"]) != r for r in rows)):
            faults.add("PROBE_DISAGREES")
    return runs


def _outcome(row):
    result = row.get("conclusion")
    if row.get("status") == "completed" and isinstance(result, str) and result in TERMINAL:
        return result
    return "UNKNOWN"


def workflow_metrics(payload, start, end, *, repo=None):
    """Return observed counts and withhold rates on any incomplete census or attempt."""
    start, end = _window(start, end)
    if (not isinstance(payload, dict) or not isinstance(payload.get("segments"), list)
            or not isinstance(payload.get("scheduled_segments"), list)
            or not isinstance(payload.get("attempts"), list) or not isinstance(payload.get("faults"), list)
            or not all(isinstance(item, str) for item in payload["faults"])):
        payload = {"segments": [], "scheduled_segments": [], "attempts": [], "faults": ["UNVERIFIED_INPUT"]}
    faults = set(payload["faults"])
    if repo is not None and repo != payload.get("repo"):
        faults.add("REPOSITORY_MISMATCH")
    conflicts = set()
    runs = _inventory(payload, payload["segments"], start, end, faults, conflicts)
    cross = _inventory(payload, payload["scheduled_segments"], start, end, faults, conflicts)
    if cross != {k: v for k, v in runs.items() if v.get("event") == "schedule"}:
        faults.add("SCHEDULE_DISAGREES")
        for rid, row in cross.items():
            if row.get("event") == "schedule" and runs.setdefault(rid, row) != row:
                conflicts.add(rid)
    complete = not faults
    collected = _stamp(payload.get("collected_at"))
    attempts = defaultdict(dict)
    for row in payload["attempts"]:
        if not isinstance(row, dict):
            faults.add("INVALID_ATTEMPT")
            continue
        rid, n = row.get("id"), row.get("run_attempt")
        current = runs.get(rid) if _positive(rid) else None
        recorded = _stamp(row.get("created_at"))
        if (not current or not recorded or not collected
                or not _stamp(current["created_at"]) <= recorded <= collected
                or not _positive(n) or not _positive(current.get("run_attempt"))
                or n >= current["run_attempt"] or n in attempts[rid]
                or (n == 1 and row.get("created_at") != current.get("created_at"))
                or any(row.get(k) != current.get(k) for k in ("repository_name", "workflow_id", "event", "head_sha"))):
            faults.add("INVALID_ATTEMPT")
            continue
        attempts[rid][n] = row

    events, conclusions, counts = Counter(), Counter(), Counter()
    by_workflow = defaultdict(Counter)
    failed_heads = defaultdict(set)
    missing_heads = 0
    unresolved = []
    for rid, row in runs.items():
        event, n = row.get("event"), row.get("run_attempt")
        event = event if isinstance(event, str) and event else "UNKNOWN"
        events[event] += 1
        conclusions[_outcome(row)] += 1
        group = by_workflow[str(row.get("workflow_id"))]
        group["runs"] += 1
        history = attempts[rid]
        if _positive(n):
            history[n] = row
        results = {_outcome(r) for r in history.values()}
        if not _positive(n) or len(history) != n or "UNKNOWN" in results or rid in conflicts:
            faults.add("UNRESOLVED_ATTEMPTS")
            unresolved.append(rid)
        counts["attempts"] += len(history)
        failed = bool(results & FAILURES)
        # A failed PR revision can have several failing jobs and repeat on later dates.
        # Only the last observed attempt is a failure signal for that run.
        if event == "pull_request" and _outcome(row) == "action_required":
            group["pr_action_required"] += 1
        if event == "pull_request" and _outcome(row) in PR_FAILURES and _positive(row.get("workflow_id")):
            group["latest_pr_failures"] += 1
            sha = row.get("head_sha")
            if isinstance(sha, str) and re.fullmatch(r"[a-f0-9]{40}", sha) and int(sha, 16):
                failed_heads[str(row["workflow_id"])].add(sha)
            else:
                missing_heads += 1
        counts["failed_runs"] += failed
        counts["cancelled_runs"] += "cancelled" in results
        if event == "schedule":
            counts["scheduled_failed_runs"] += failed
            counts["clean"] += results == {"success"}
            counts["first"] += _outcome(history.get(1, {})) == "success"
            counts["latest"] += _outcome(row) == "success"
        created = _stamp(row["created_at"])
        first = _stamp(history.get(1, {}).get("run_started_at"))
        if first and collected and created <= first <= collected:
            counts["inside" if first < end else "after"] += 1
            group["run_start_lag_samples"] += 1
            group["run_start_lag_seconds"] += (first - created).total_seconds()
        # A previous rerun's created_at can refer to its attempt record,
        # even several seconds after its start. Compare to the original run.
        preceding = created
        for number in sorted(history):
            attempt = history[number]
            began, updated = _stamp(attempt.get("run_started_at")), _stamp(attempt.get("updated_at"))
            if (began and updated and collected and preceding <= began <= updated <= collected
                    and _outcome(attempt) != "UNKNOWN"):
                preceding = began
                if _outcome(attempt) in {"skipped", "action_required"}:
                    group[_outcome(attempt) + "_attempts"] += 1
                    continue
                group["elapsed_samples"] += 1
                group["elapsed_seconds"] += (updated - began).total_seconds()
            elif (_outcome(attempt) not in {"cancelled", "skipped"} or attempt.get("run_started_at") is not None
                  or not updated or not collected or not created <= updated <= collected):
                faults.add("UNKNOWN_OR_INCONSISTENT_CLOCK")
                unresolved.append(rid)

    scheduled = events["schedule"]

    def rate(key):
        return round(counts[key] * 100 / scheduled, 3) if not faults and scheduled else None

    return {
        "coverage": "COMPLETE" if complete else "UNKNOWN",
        "outcome_coverage": "COMPLETE" if not faults else "UNKNOWN",
        "faults": sorted(faults), "unresolved_run_ids": sorted(set(unresolved)),
        "runs_created": len(runs), "attempts_observed": counts["attempts"],
        "started_coverage": "UNKNOWN_CARRY_IN",
        "first_starts_in_window_observed": counts["inside"],
        "first_starts_after_window": counts["after"],
        "scheduled_runs": scheduled, "failed_runs": counts["failed_runs"],
        "cancelled_runs": counts["cancelled_runs"],
        "scheduled_failed_runs": counts["scheduled_failed_runs"],
        "scheduled_success_rate_pct": rate("clean"),
        "scheduled_first_success_rate_pct": rate("first"),
        "scheduled_latest_success_rate_pct": rate("latest"),
        "by_event": dict(events), "by_conclusion": dict(conclusions),
        "by_workflow_id": dict(by_workflow),
        "failed_pr_heads": {k: sorted(v) for k,v in failed_heads.items()} if not faults and not missing_heads else None,
    }


def job_metrics(records, *, repo):
    """Recompute delays from previously source-bound first-attempt job samples.

    Bind the original Responses to the listed SHA-256 externally at collection.
    No claim of whole-day sampling, cause of a delay, billing or runner CPU.
    """
    rows, seen, jobs_seen = [], set(), set()
    if not _valid_repo(repo) or not isinstance(records, list) or not records:
        raise ValueError("Missing job sample or repository")
    for sample in records:
        run = sample["run"]
        rid, sha, jobs = run["id"], run["head_sha"], sample["jobs"]
        url = f"https://api.github.com/repos/{repo}/actions/runs/{rid}/attempts/1/jobs?per_page=100"
        created, began, updated, read = map(_stamp, (run["created_at"], run["run_started_at"],
                                                    run["updated_at"], sample["read_at"]))
        if (not _positive(rid) or rid in seen or not re.fullmatch(r"[a-f0-9]{40}", sha)
                or not _positive(run["run_attempt"]) or run["run_attempt"] != 1
                or sample["jobs_url"] != url or not re.fullmatch(r"[a-f0-9]{64}", sample["jobs_sha256"])
                or not isinstance(jobs, list) or not _positive(sample["total_count"])
                or sample["total_count"] != len(jobs) or len(jobs) > 100 or _outcome(run) == "UNKNOWN"
                or not all((created, began, updated, read)) or not created <= began <= updated <= read):
            raise ValueError(f"Unverified job sample for run {rid}")
        seen.add(rid)
        first, job_wait, duration = updated, 0, 0
        for job in jobs:
            queued, start, end = map(_stamp, (job["created_at"], job["started_at"], job["completed_at"]))
            if (not _positive(job["id"]) or job["id"] in jobs_seen or job["run_id"] != rid
                    or not _positive(job["run_attempt"]) or job["run_attempt"] != 1
                    or job["head_sha"] != sha or _outcome(job) == "UNKNOWN"
                    or not all((queued, start, end)) or not created <= queued <= start <= end <= updated):
                raise ValueError(f"Unverified job in run {rid}")
            jobs_seen.add(job["id"])
            first = min(first, start)
            job_wait += (start - queued).total_seconds()
            duration += (end - start).total_seconds()
        rows.append(dict(run_id=rid, workflow=run["path"], jobs=len(jobs),
                         run_start_lag_seconds=(began - created).total_seconds(),
                         first_job_start_lag_seconds=(first - created).total_seconds(),
                         job_creation_to_start_seconds=job_wait, job_elapsed_seconds=duration,
                         run_elapsed_seconds=(updated - began).total_seconds()))
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", help="Repository to query or verify on replay")
    parser.add_argument("--input", type=Path)
    parser.add_argument("--jobs", type=Path, help="Local job timing sample, requires --repo")
    parser.add_argument("--start")
    parser.add_argument("--end")
    parser.add_argument("--metrics", action="store_true")
    args = parser.parse_args()
    if args.jobs:
        if not args.repo or args.input or args.start or args.end or args.metrics:
            parser.error("Use --jobs with --repo only")
        records = json.loads(args.jobs.read_text(encoding="utf-8"))
        print(json.dumps(job_metrics(records, repo=args.repo), sort_keys=True))
        return 0
    if not (args.repo or args.input) or not args.start or not args.end:
        parser.error("Supply --start, --end and --repo or --input")
    try:
        start, end = _window(args.start, args.end)
        payload = (json.loads(args.input.read_text(encoding="utf-8")) if args.input
                   else collect_runs(args.repo, start, end))
    except (ValueError, OSError):
        parser.error("Cannot read the inventory or validate the requested window")
    metrics = workflow_metrics(payload, start, end, repo=args.repo)
    print(json.dumps(metrics if args.metrics else payload, sort_keys=True))
    if metrics["coverage"] != "COMPLETE":
        return 2
    return 0 if metrics["outcome_coverage"] == "COMPLETE" else 3


if __name__ == "__main__":
    raise SystemExit(main())

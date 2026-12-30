"""Reconcile first-published local-day receipts with Git's health witnesses.

Offline, metadata only. The sample cannot prove completeness. A completed
first attempt with creation and update in the same day brackets its start;
the creation date alone does not. This is a retrospective lower bound,
never a replacement for the native census.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import subprocess
from collections import defaultdict
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ZONE = ZoneInfo("Europe/Copenhagen")
REPO = "Donh91/Investering-Framework-Archive-v1"
HEALTH = "research/architecture_health/LATEST_AUTOMATION_HEALTH.json"
DAILY = "03_WEEKLY_OPERATIONS/automation_receipts/machine_throughput"
UNKNOWN = "UNKNOWN"


def instant(value):
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        raise ValueError("Timestamp has no timezone")
    return dt.astimezone(timezone.utc)


def local_day(stamp):
    return instant(stamp).astimezone(ZONE).date().isoformat()


def history(repo, revision, dates):
    """Read each mainline publication once. Include subsequently deleted files."""
    git = ["git", "-C", str(repo)]
    if subprocess.check_output(git + ["rev-parse", "--is-shallow-repository"]).strip() != b"false":
        raise ValueError("Full history required")
    if not re.fullmatch(r"[a-f0-9]{40}", revision):
        raise ValueError("Supply the full audited main commit")
    paths = {f"{DAILY}/{d:%Y/%m}/{d}.json": d for d in dates}
    log = subprocess.check_output(git + [
        "log", "--first-parent", "--reverse", "--format=%H", "--raw",
        "--no-renames", "--no-abbrev", revision, "--", HEALTH, DAILY,
    ], text=True)
    with subprocess.Popen(git + ["cat-file", "--batch"], stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE) as blobs:
        for line in log.splitlines():
            if not line:
                continue
            if not line.startswith(":"):
                commit = line
                continue
            fields, path = line.split("\t", 1)
            oid = fields.split()[3]
            if oid == "0" * 40 or (path != HEALTH and path not in paths):
                continue
            blobs.stdin.write((oid + "\n").encode())
            blobs.stdin.flush()
            size = int(blobs.stdout.readline().split()[2])
            raw = blobs.stdout.read(size + 1)
            try:
                data = json.loads(raw)
            except (ValueError, UnicodeError):
                if path == HEALTH:
                    raise
                data = None  # Preserve the first (unusable) version of this receipt.
            yield paths.get(path), commit, oid, data
        blobs.stdin.close()
        if blobs.wait():
            raise ValueError("Could not read all blobs")


def receipt(day, data):
    """Validate original semantic digest, window and comparison fields."""
    start = datetime.combine(day, time.min, tzinfo=ZONE)
    end = start + timedelta(days=1)
    w = data["window"]
    body = {k: v for k, v in data.items() if k != "receipt_sha256"}
    digest = hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":")).encode())
    if not (
        data["contract"] == "DAILY_MACHINE_THROUGHPUT_RECEIPT_v1"
        and data["receipt_sha256"] == digest.hexdigest()
        and w["closed_window"] is True and w["timezone"] == ZONE.key
        and w["local_date"] == str(day) and instant(w["start_utc"]) == start
        and instant(w["end_utc"]) == end and instant(data["generated_at_utc"]) >= end
    ):
        raise ValueError("Unbound receipt")
    values = data["workflow_activity"]
    total, scheduled, failed, rate = (values[k] for k in (
        "runs_started", "scheduled_runs", "scheduled_failed_runs", "scheduled_success_rate_pct"))
    if (any(type(n) is not int for n in (total, scheduled, failed))
            or not 0 <= failed <= scheduled <= total
            or (rate is not None and (type(rate) not in (int, float) or not 0 <= rate <= 100))
            or (scheduled == 0 and rate is not None)):
        raise ValueError("Unusable counts")
    return total, scheduled, failed, rate


def witnesses(snap, commit, dates, observations):
    if (snap["repository"] != REPO or snap["contract"] != "AUTOMATION_PRODUCTION_HEALTH_v2_1"
            or snap["workflow_count"] != len(snap["workflows"])):
        raise ValueError(f"Unverified health source {commit}")
    for workflow in snap["workflows"]:
        live = workflow.get("live") or {}
        for key in ("latest_run", "latest_scheduled_run"):
            row = live.get(key)
            if not row or row.get("event") != "schedule":
                continue
            if local_day(row["created_at"]) not in dates:
                continue
            rid, attempt = row["id"], row["run_attempt"]
            if (any(type(n) is not int or n < 1 for n in (rid, attempt))
                    or row["html_url"] != f"https://github.com/{REPO}/actions/runs/{rid}"
                    or not re.fullmatch(r"[a-f0-9]{40}", row["head_sha"])):
                raise ValueError(f"Unbound run in {commit}")
            observations[rid][attempt].append(dict(row, workflow=workflow["workflow"], commit=commit))


def reconcile(observations):
    """Reject identity conflicts across attempts and outcome conflicts within one."""
    for rid, attempts in sorted(observations.items()):
        identities = {(r["workflow"], instant(r["created_at"]), r["head_sha"])
                      for group in attempts.values() for r in group}
        for attempt, group in sorted(attempts.items()):
            terminal = [r for r in group if r["status"] == "completed"]
            row = max(terminal or group, key=lambda r: instant(r["updated_at"]))
            conflict = (len(identities) != 1 or len({r["conclusion"] for r in terminal}) > 1
                        or any(instant(r["updated_at"]) < instant(r["created_at"]) for r in group))
            day = local_day(row["created_at"]) if len(identities) == 1 else UNKNOWN
            result = row["conclusion"] if terminal and not conflict else UNKNOWN
            certain = (attempt == 1 and result in {"success", "failure"}
                       and day == local_day(row["updated_at"]))
            yield dict(id=rid, run_attempt=attempt, workflow=row["workflow"],
                       created_at=row["created_at"], updated_at=row["updated_at"],
                       status="CONFLICT" if conflict else row["status"],
                       conclusion=result or UNKNOWN, head_sha=row["head_sha"],
                       created_day=day, start_day=day if certain else UNKNOWN,
                       first_commit=group[0]["commit"], witness_commit=row["commit"],
                       observations=len(group))


def attempt_gaps(observations):
    """A later attempt implies prior attempts, but not their outcomes."""
    for rid, attempts in sorted(observations.items()):
        for missing in range(1, max(attempts)):
            if missing not in attempts:
                witness = attempts[max(attempts)][0]["commit"]
                yield dict(id=rid, run_attempt=missing, conclusion=UNKNOWN, witness_commit=witness)


def compare(day, versions, runs):
    total = scheduled = failed = rate = commit = digest = UNKNOWN
    if versions:
        commit, digest, data = versions[0]
        try:
            total, scheduled, failed, rate = receipt(day, data)
        except (ValueError, KeyError, TypeError, AttributeError):
            pass  # Keep the original day and source, withhold the comparison.
    created = {r["id"] for r in runs if r["created_day"] == str(day)}
    started = {r["id"] for r in runs if r["start_day"] == str(day)}
    failures = {r["id"] for r in runs if r["id"] in started
                and r["run_attempt"] == 1 and r["conclusion"] == "failure"}
    retries = {r["id"] for r in runs if r["run_attempt"] > 1}
    cancellations = {r["id"] for r in runs if r["id"] in created
                     and r["run_attempt"] == 1 and r["conclusion"] == "cancelled"
                     and local_day(r["updated_at"]) == str(day)}
    # A cancellation may precede execution. Include only as a sensitivity check.
    completed = len(started | cancellations)
    return dict(day=str(day), reported_total=total, reported_scheduled=scheduled,
                reported_failed=failed, reported_success_pct=rate,
                created_ids=len(created), start_floor=len(started), failure_floor=len(failures),
                missing_floor=max(0, len(started) - scheduled) if scheduled != UNKNOWN else UNKNOWN,
                false_perfect="PROVEN" if rate == 100 and failures - retries else UNKNOWN,
                failure_ids=" ".join(map(str, sorted(failures))),
                retried_failure_ids=" ".join(map(str, sorted(failures & retries))),
                completed_including_cancelled=completed,
                gap_including_cancelled=max(0, completed - scheduled) if scheduled != UNKNOWN else UNKNOWN,
                first_receipt_commit=commit, receipt_blob=digest, versions=len(versions),
                actual_success_pct=UNKNOWN)


def build(repo, revision, start, days):
    if days < 1:
        raise ValueError("Expected at least one local day")
    dates = [start + timedelta(days=i) for i in range(days)]
    keys = set(map(str, dates))
    observations = defaultdict(lambda: defaultdict(list))
    reports = defaultdict(list)
    snapshots = []
    for day, commit, oid, data in history(repo, revision, dates):
        if day:
            reports[day].append((commit, oid, data))
        elif local_day(data["generated_at_utc"]) >= str(start):
            snapshots.append(dict(commit=commit, blob=oid, generated=data["generated_at_utc"],
                                  api_error=data.get("api_error") is not None))
            witnesses(data, commit, keys, observations)
    runs = list(reconcile(observations))
    audit = [compare(d, reports[d], runs) for d in dates]
    return {"health_runs": runs, "health_days": audit, "health_sources": snapshots,
            "health_attempt_gaps": list(attempt_gaps(observations))}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path("."))
    parser.add_argument("--revision", required=True)
    parser.add_argument("--start", type=date.fromisoformat, required=True)
    parser.add_argument("--days", type=int, default=90)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    outputs = build(args.repo, args.revision, args.start, args.days)
    args.out.mkdir(exist_ok=True, parents=True)
    for name, rows in outputs.items():
        with (args.out / f"{name}.csv").open("w", newline="", encoding="utf-8") as file:
            if rows:
                writer = csv.DictWriter(file, fieldnames=rows[0], lineterminator="\n")
                writer.writeheader()
                writer.writerows(rows)
    print(json.dumps({"revision": args.revision, "complete_census": False,
                      **{k: len(v) for k, v in outputs.items()}}))


if __name__ == "__main__":
    main()

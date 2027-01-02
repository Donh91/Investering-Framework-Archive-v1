"""Reconcile immutable v1 receipts against native scheduled attempts and saved inputs.

Read-only. Never certify a full historical population from surviving evidence.
A missing contemporary result is UNKNOWN even when the latest result is good.
"""
from __future__ import annotations

import csv
import json
import subprocess
from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta
from pathlib import Path

from .historical_truth import UNKNOWN, ZONE, instant, local_day, receipt
from .run_census import FAILURES, TERMINAL

PRODUCER = ".github/workflows/daily-machine-throughput.yml"


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_csv(path, rows):
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def leaves(root, pattern, event, start, end):
    """Only contiguous, nonsaturated, independently retrieved leaves."""
    seen = set()
    cursor = instant(start)
    for path in sorted(root.glob(pattern)):
        part = read(path)
        rows = part["workflow_runs"]
        lo, hi = instant(part["start"]), instant(part["end"])
        if (lo != cursor or hi <= lo or part["event"] != event or
                part["total_count"] != len(rows) or len(rows) >= 1000 or
                not part["sources"]):
            raise ValueError(f"Unverified segment {path.name}")
        cursor = hi
        for row in rows:
            rid = row["id"]
            if (type(rid) is not int or rid <= 0 or rid in seen or
                    not lo <= instant(row["created_at"]) < hi or
                    (event and row["event"] != event)):
                raise ValueError(f"Duplicate or unbound run {rid}")
            seen.add(rid)
            yield row
    if cursor != instant(end):
        raise ValueError("Incomplete date range")


def attempts(run):
    result = {}
    for item in [*run.get("previous", []), run]:
        n = item["run_attempt"]
        if (type(n) is not int or n in result or not 1 <= n <= run["run_attempt"]
                or (n == 1 and item["created_at"] != run["created_at"]) or any(item[k] != run[k] for k in (
                    "id", "event", "workflow_id", "head_sha"))):
            raise ValueError(f"Attempt identity conflict {run['id']}")
        result[n] = item
    return result


def outcome(row):
    if (row and row.get("status") == "completed" and row.get("conclusion") in TERMINAL
            and row.get("run_started_at") and row.get("updated_at")
            and instant(row["created_at"]) <= instant(row["run_started_at"]) <= instant(row["updated_at"])):
        return row["conclusion"]
    return UNKNOWN


def at_publication(items, cutoff):
    """Latest attempt started by cutoff. Never borrow a subsequently revised outcome."""
    if len(items) != max(items) or any(not r.get("run_started_at") for r in items.values()):
        return None
    known = [n for n, r in items.items() if instant(r["run_started_at"]) <= cutoff]
    if not known:
        return None
    item = items[max(known)]
    return item if item.get("updated_at") and instant(item["updated_at"]) <= cutoff else None


def verdict(producer, day, generated, gaps, original, consumer=None):
    """One bounded detector. Green is never sufficient evidence of use."""
    if (not producer or producer["path"] != PRODUCER or outcome(producer) != "success"
            or not instant(producer["run_started_at"]) <= generated <= instant(producer["updated_at"])):
        return UNKNOWN
    if date.fromisoformat(local_day(generated.isoformat())) != date.fromisoformat(day) + timedelta(days=1):
        return "FALSE_GREEN_STALE_OR_EARLY"
    if gaps or (original and original["counts"][0] > len(original["workflow_runs"])):
        return "FALSE_GREEN_INCOMPLETE"
    if original is None:
        return UNKNOWN
    if consumer is False:
        return "GREEN_WITH_CONFIRMED_NONUSE"
    return "USE_UNKNOWN" if consumer is not True else "CHECKED_SCOPE_ONLY"


def artifacts(root, day, commit, rid, data):
    path = root / f"original-{day}.json"
    if not path.exists():
        return None
    source = read(path)
    rows = source["workflow_runs"]
    w = data["window"]
    selected = [r for r in rows if w["start_utc"] <= (r["run_started_at"] or r["created_at"]) < w["end_utc"]]
    if (source["commit"] != commit or int(source["producer"]) != rid or
            len({r["id"] for r in rows}) != len(rows) or
            len(selected) != data["workflow_activity"]["runs_started"] or
            Counter(r["event"] for r in selected) != data["workflow_activity"]["by_event"]):
        raise ValueError(f"Unbound original input {day}")
    return source


def reconcile(repo, inputs, health_days, health_runs):
    days = [d["day"] for d in health_days]
    first = datetime.combine(date.fromisoformat(days[0]), time.min, tzinfo=ZONE)
    end = datetime.combine(date.fromisoformat(days[-1]), time.min, tzinfo=ZONE) + timedelta(days=1)
    if days != [str((first+timedelta(days=i)).date()) for i in range((end-first).days)]:
        raise ValueError("Missing or repeated local date")
    native = {r["id"]: r for r in leaves(inputs, "schedule_*.json", "schedule",
                                         (first - timedelta(days=2)).isoformat(),
                                         end.isoformat())}
    extra = read(inputs / "producer.json")["row"]
    producers = {**native, extra["id"]: extra}
    runs, by_day = [], defaultdict(list)
    for rid, row in sorted(native.items()):
        history = attempts(row)
        # Run-level updated_at can change when logs expire. The per-attempt
        # endpoint may retain the original completion timestamp.
        saved = inputs / f"early-{rid}.json"
        if saved.exists():
            detail = read(saved)["row"]
            if any(detail[k] != history[1][k] for k in (
                    "id", "run_attempt", "workflow_id", "head_sha", "event",
                    "conclusion", "status", "run_started_at")):
                raise ValueError(f"Unbound early observation {rid}")
            history[1] = dict(detail, created_at=row["created_at"])
        first = history.get(1, {}).get("run_started_at")
        day = local_day(first) if first else UNKNOWN
        if day in days:
            by_day[day].append(history)
        runs.append(dict(id=rid, workflow=row["path"], first_start_day=day,
                         created_at=row["created_at"], attempts=row["run_attempt"],
                         first=outcome(history.get(1)), attempt_detail=saved.exists(), attempt_clock_diff=saved.exists() and detail["created_at"] != row["created_at"], latest=outcome(row),
                         head=row["head_sha"], at_publication=UNKNOWN, in_original=UNKNOWN, scope="IN" if day in days else (
                             UNKNOWN if day == UNKNOWN else "BUFFER")))
    unresolved = []
    for h in health_runs:
        r = native.get(int(h["id"]))
        a = attempts(r).get(int(h["run_attempt"])) if r else None
        if (not a or a["head_sha"] != h["head_sha"] or r["created_at"] != h["created_at"]
                or (h["conclusion"] not in (UNKNOWN, "") and outcome(a) != h["conclusion"])):
            unresolved.append(h)
    summary = []
    details = {r["id"]: r for r in runs}
    for d in health_days:
        day, commit = d["day"], d["first_receipt_commit"]
        def git(*args):
            return subprocess.check_output(["git", "-C", str(repo), *args], text=True)
        group = by_day[day]
        ids = {h[1]["id"] for h in group}
        first_failed = sum(outcome(h[1]) in FAILURES for h in group)
        retries = sum(len(h)-1 for h in group)
        try:
            if UNKNOWN in (commit, d["receipt_blob"]):
                raise ValueError("Missing receipt")
            data = json.loads(git("cat-file", "blob", d["receipt_blob"]))
            total, reported, failures, rate = receipt(date.fromisoformat(day), data)
            cutoff = instant(data["generated_at_utc"])
            message = git("show", "-s", "--format=%s", commit).strip()
        except (ValueError, KeyError, TypeError, AttributeError, subprocess.CalledProcessError):
            # No trustworthy cutoff. Do not project later outcomes back onto this day.
            summary.append(dict(
                day=day, reported_total=UNKNOWN, reported=UNKNOWN, observed_first_starts=len(ids),
                missing_floor=UNKNOWN, reported_failures=UNKNOWN, failures_by_publication=UNKNOWN,
                failure_ids=UNKNOWN, reported_pct=UNKNOWN, false_100=UNKNOWN, success=UNKNOWN,
                cancelled=UNKNOWN, other_non_success=UNKNOWN, unknown=len(ids), observed_pct=UNKNOWN,
                first_attempt_failed=first_failed, retries=retries, missing_from_original=UNKNOWN,
                producer=UNKNOWN, artifact=UNKNOWN, first_page_total=UNKNOWN, verdict=UNKNOWN,
                usage=UNKNOWN, receipt_commit=commit, population=UNKNOWN))
            continue
        suffix = message.removeprefix("ops: daily machine throughput " + day + " ")
        rid = int(suffix) if suffix != message and suffix.isdecimal() else None
        source = artifacts(inputs, day, commit, rid, data)
        original_ids = {r["id"] for r in source["workflow_runs"] if r["event"] == "schedule"} if source else set()
        observed = {h[1]["id"]: outcome(at_publication(h, cutoff)) for h in group}
        for key, value in observed.items():
            details[key]["at_publication"] = value
            details[key]["in_original"] = key in original_ids if source else UNKNOWN
        failed = sorted(k for k, v in observed.items() if v in FAILURES)
        counts = Counter(observed.values())
        non_success = len(ids) - counts["success"] - counts[UNKNOWN]
        gap = max(0, len(ids) - reported)
        false_rate = rate == 100 and non_success > 0
        summary.append(dict(
            day=day, reported_total=total, reported=reported, observed_first_starts=len(ids),
            missing_floor=gap, reported_failures=failures, failures_by_publication=len(failed),
            failure_ids=" ".join(map(str, failed)), reported_pct=rate,
            false_100=false_rate, success=counts["success"], cancelled=counts["cancelled"],
            other_non_success=non_success - len(failed) - counts["cancelled"], unknown=counts[UNKNOWN],
            observed_pct=round(100 * counts["success"]/len(ids), 3) if ids and not counts[UNKNOWN] else UNKNOWN,
            first_attempt_failed=first_failed, retries=retries,
            missing_from_original=" ".join(map(str, sorted(ids-original_ids))) if source else UNKNOWN,
            producer=rid, artifact=source["artifact"] if source else UNKNOWN,
            first_page_total=source["counts"][0] if source else UNKNOWN,
            verdict=verdict(producers.get(rid), day, cutoff, gap or false_rate or len(failed)>failures,
                            source), usage=UNKNOWN, receipt_commit=commit, population=UNKNOWN))
    return summary, runs, unresolved


def summarize(revision, daily, exceptions):
    missing = [d["day"] for d in daily if d["reported"] == UNKNOWN]
    def total(key):
        values = [d[key] for d in daily]
        return UNKNOWN if UNKNOWN in values else sum(values)

    return {"revision": revision, "coverage": "OBSERVED_ONLY",
            "unmatched_health": exceptions, "days": len(daily),
            "unknown_receipt_days": missing,
            "underreported_days": UNKNOWN if missing else sum(d["missing_floor"] > 0 for d in daily),
            **{key: total(key) for key in (
                "reported", "observed_first_starts", "missing_floor", "reported_failures",
                "failures_by_publication", "false_100", "success", "cancelled", "other_non_success",
                "unknown", "first_attempt_failed", "retries")}}


def main():
    import argparse
    from .historical_truth import build

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--repo", type=Path, default=Path("."))
    p.add_argument("--revision", required=True)
    p.add_argument("--inputs", required=True, type=Path)
    p.add_argument("--start", required=True, type=date.fromisoformat)
    p.add_argument("--days", type=int, default=90)
    p.add_argument("--out", required=True, type=Path)
    args = p.parse_args()
    evidence = build(args.repo, args.revision, args.start, args.days)
    daily, runs, exceptions = reconcile(args.repo, args.inputs, evidence["health_days"], evidence["health_runs"])
    args.out.mkdir(exist_ok=True, parents=True)
    for name, rows in dict(evidence, days=daily, runs=runs).items():
        if rows:
            write_csv(args.out/f"{name}.csv", rows)
    checks = summarize(args.revision, daily, exceptions)
    (args.out/"summary.json").write_text(json.dumps(checks, indent=2)+"\n")
    if exceptions or checks["unknown_receipt_days"] or any(r["scope"] == UNKNOWN for r in runs):
        raise SystemExit("UNKNOWN: missing receipt or unmatched evidence, do not use aggregate rates")


if __name__ == "__main__":
    main()

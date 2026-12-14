"""Census for the Entry Signal handoff guards: how many runs of one workflow are still in flight.

Used by the two guards that dispatch entry-signal-ledger.yml (hourly-sequence-capture.yml and
rich-breadth-checkpoint.yml) instead of their former inline `gh run list | jq` count:

    active=$(python3 scripts/orchestration/workflow_active_count_v1.py --workflow entry-signal-ledger.yml)

Census, through `gh api` (the job's GH_TOKEN; read-only GETs), on any branch:
  - every run in each active status (status=queued, in_progress, waiting, requested, pending, action_required),
    complete: a status page that does not hold all its runs (total_count > 100) is an unreadable census;
  - plus the newest 20 runs (what `gh run list --limit 20` read), so a status outside that list still counts.
Every run whose status is not "completed" in any of these reads counts, whatever the status says. The only run that
is not counted is one of the 2026-12-07 incident runs that framework_metronome_v1.verify_incident_stuck proves in
this call: same pinned fields, a fresh attempt-1 jobs answer with zero jobs, and a re-read of the run after it that
has not changed. That predicate is the metronome's own function, imported, not a copy.

stdout: the count (one integer). stderr: one line per incident run checked. Any unreadable, malformed or
incomplete runs page exits 2 with nothing on stdout, so the guard's `set -e` stops the step and nothing is
dispatched.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import framework_metronome_v1 as M  # noqa: E402

PER_PAGE = 20                 # newest runs, any status (the former `gh run list --limit 20`)
STATUS_PAGE = 100             # one complete page per active status, or the census is unreadable
ACTIVE_STATUS_FILTERS = ("queued", "in_progress", "waiting", "requested", "pending", "action_required")
GH_TIMEOUT_SECONDS = 30


def gh_api(endpoint: str) -> object:
    """One read-only `gh api` GET; a non-zero exit, timeout or non-JSON answer raises."""
    out = subprocess.run(["gh", "api", "-H", "Accept: application/vnd.github+json", endpoint],
                         capture_output=True, text=True, timeout=GH_TIMEOUT_SECONDS, check=False)
    if out.returncode != 0:
        raise RuntimeError("GH_API_EXIT_%d" % out.returncode)
    return json.loads(out.stdout)


def check_active_page(doc: object, per_page: int, status: str | None = None) -> list[dict]:
    """One census page, or ValueError: a page that contradicts itself is unread, never zero active runs.

    Within one page every id is a positive, distinct run id. A status-filtered page holds only rows of that
    status; GitHub's action_required filter matches the conclusion, so a completed row concluded
    action_required is the one allowed exception. The same id on two different pages is expected (one run seen
    by two reads) and is merged by the caller."""
    rows = M.check_runs_page(doc, per_page)
    ids: set[int] = set()
    for row in rows:
        if row["id"] < 1 or row["id"] in ids:
            raise ValueError("ACTIVE_PAGE_ID_CONTRADICTION")
        ids.add(row["id"])
        if status is not None and row["status"] != status and not (
                status == "action_required" and row["status"] == "completed"
                and row.get("conclusion") == "action_required"):
            raise ValueError("ACTIVE_PAGE_FILTER_CONTRADICTION:status=%s" % status)
    return rows


def active_runs(workflow: str, api=gh_api) -> list[dict]:
    """Every run of `workflow` that any census read shows as not completed (one row per id)."""
    base = f"repos/{M.REPO}/actions/workflows/{workflow}/runs"
    reads = [check_active_page(api(f"{base}?per_page={PER_PAGE}"), PER_PAGE)]
    for status in ACTIVE_STATUS_FILTERS:
        doc = api(f"{base}?status={status}&per_page={STATUS_PAGE}")
        rows = check_active_page(doc, STATUS_PAGE, status)
        if doc["total_count"] > STATUS_PAGE:
            raise ValueError("ACTIVE_CENSUS_INCOMPLETE:status=%s:count=%d" % (status, doc["total_count"]))
        reads.append(rows)
    active: dict[int, dict] = {}
    for rows in reads:
        for row in rows:
            if row["status"] != "completed":
                active.setdefault(row["id"], row)
    return list(active.values())


def active_count(workflow: str, now: dt.datetime, api=gh_api) -> tuple[int, list[str]]:
    rows = active_runs(workflow, api)
    proven, lines = M.incident_census(
        rows, "GUARD", workflow, now,
        lambda rid: api(f"repos/{M.REPO}/actions/runs/{int(rid)}/attempts/1/jobs?per_page=30"),
        lambda rid: api(f"repos/{M.REPO}/actions/runs/{int(rid)}"))
    return sum(1 for r in rows if r["id"] not in proven), lines


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--workflow", required=True)
    args = ap.parse_args(argv)
    if re.fullmatch(r"[a-z0-9][a-z0-9-]{0,80}\.yml", args.workflow) is None:
        print("WORKFLOW_ACTIVE_COUNT_UNREAD reason=WORKFLOW_NAME_INVALID", file=sys.stderr)
        return 2
    try:
        count, lines = active_count(args.workflow, dt.datetime.now(dt.timezone.utc))
    except Exception as exc:  # noqa: BLE001  (unread census: dispatch nothing)
        print("WORKFLOW_ACTIVE_COUNT_UNREAD workflow=%s kind=%s" % (args.workflow, type(exc).__name__), file=sys.stderr)
        return 2
    for line in lines:
        print(line, file=sys.stderr)
    print(count)
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Census for the Entry Signal handoff guards: how many runs of one workflow are still in flight.

Used by the two guards that dispatch entry-signal-ledger.yml (hourly-sequence-capture.yml and
rich-breadth-checkpoint.yml) instead of their former inline `gh run list | jq` count:

    active=$(python3 scripts/orchestration/workflow_active_count_v1.py --workflow entry-signal-ledger.yml)

It reads the newest 20 runs of the workflow on any branch (as `gh run list --limit 20` did) through `gh api`
(the job's GH_TOKEN; read-only GETs). Every run whose status is not "completed" counts, whatever the status says
(queued, in_progress, pending, waiting, requested or anything unknown). The only run that is not counted is one of
the 2026-12-07 incident runs that framework_metronome_v1.verify_incident_stuck proves in this call: same pinned
fields, a fresh attempt-1 jobs answer with zero jobs, and a re-read of the run after it that has not changed.
That predicate is the metronome's own function, imported, not a copy.

stdout: the count (one integer). stderr: one line per incident run checked. Any unreadable or malformed runs page
exits 2 with nothing on stdout, so the guard's `set -e` stops the step and nothing is dispatched.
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

PER_PAGE = 20
GH_TIMEOUT_SECONDS = 30


def gh_api(endpoint: str) -> object:
    """One read-only `gh api` GET; a non-zero exit, timeout or non-JSON answer raises."""
    out = subprocess.run(["gh", "api", "-H", "Accept: application/vnd.github+json", endpoint],
                         capture_output=True, text=True, timeout=GH_TIMEOUT_SECONDS, check=False)
    if out.returncode != 0:
        raise RuntimeError("GH_API_EXIT_%d" % out.returncode)
    return json.loads(out.stdout)


def active_count(workflow: str, now: dt.datetime, api=gh_api) -> tuple[int, list[str]]:
    rows = M.check_runs_page(api(f"repos/{M.REPO}/actions/workflows/{workflow}/runs?per_page={PER_PAGE}"), PER_PAGE)
    proven, lines = M.incident_census(
        rows, "GUARD", workflow, now,
        lambda rid: api(f"repos/{M.REPO}/actions/runs/{int(rid)}/attempts/1/jobs?per_page=30"),
        lambda rid: api(f"repos/{M.REPO}/actions/runs/{int(rid)}"))
    return sum(1 for r in rows if r["status"] != "completed" and r["id"] not in proven), lines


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

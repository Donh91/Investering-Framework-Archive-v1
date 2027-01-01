"""Existing native Provider Budget Readback transport. GitHub only, no provider calls.

Called by the existing trusted main workflow. All source bytes stay in memory;
only the existing provider-budget metadata contract is published. Never print
raw source, response headers, account balances, tokens or subprocess stderr.
"""
from __future__ import annotations

import json
import os
import re
import selectors
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlencode

from scripts.health import provider_budget_capture_binding as bind
from scripts.health import provider_budget_native_caller as caller
from scripts.health import provider_budget_status as budget

REPO = bind.REPO_NAME
MAX_CALLS = 100
MAX_PAGES = 10
MAX_COMMIT_PAGES = 5
MAX_JSON = 16 * 1024 * 1024
MAX_LOG = 32 * 1024 * 1024
CODE_PATHS = (
    ".github/workflows/provider-budget-readback.yml",
    "scripts/health/provider_budget_status.py",
    "scripts/health/provider_budget_capture_binding.py",
    "scripts/health/provider_budget_scope_final.py",
    "scripts/health/provider_budget_native_caller.py",
    "scripts/health/provider_budget_native_transport.py",
)
LATEST = Path(caller.LATEST_PATH)


def need(ok, reason):
    if not ok:
        raise ValueError(reason)


def bounded_command(argv, limit=MAX_JSON, timeout=45):
    """Bound elapsed time and stdout while not disclosing command/errors/data."""
    process = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                               stdin=subprocess.DEVNULL, env={**os.environ, 'GH_DEBUG':'', 'GH_PROMPT_DISABLED':'1'})
    data = bytearray()
    deadline = time.monotonic() + timeout
    try:
        with selectors.DefaultSelector() as sel:
            sel.register(process.stdout, selectors.EVENT_READ)
            while sel.get_map():
                remaining = deadline - time.monotonic()
                need(remaining > 0, "TRANSPORT_COMMAND_TIMEOUT")
                selected = sel.select(remaining)
                need(bool(selected), "TRANSPORT_COMMAND_TIMEOUT")
                chunk = os.read(process.stdout.fileno(), min(65536, limit + 1 - len(data)))
                if not chunk:
                    sel.unregister(process.stdout)
                    break
                data.extend(chunk)
                need(len(data) <= limit, "TRANSPORT_RESPONSE_OVERSIZE")
        code = process.wait(timeout=max(0.01, deadline - time.monotonic()))
        return code, bytes(data)
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()
        process.stdout.close()


class Native:
    def __init__(self, command=bounded_command):
        self.command = command
        self.calls = 0
        self.deadline = time.monotonic() + 420

    def timeout(self, requested):
        remaining = self.deadline - time.monotonic()
        need(remaining > 0, 'TRANSPORT_ABSOLUTE_TIME_CAP')
        return min(requested, remaining)

    def raw(self, endpoint, *, limit=MAX_JSON, timeout=45):
        need(type(endpoint) is str and endpoint.startswith("repos/" + REPO + "/")
             and not any(x in endpoint for x in ("\n", "\r", "://", "..")), "TRANSPORT_ENDPOINT_INVALID")
        self.calls += 1
        need(self.calls <= MAX_CALLS, "TRANSPORT_CALL_CAP")
        rc, data = self.command(["gh", "api", "--hostname", "github.com", "--method", "GET", endpoint],
                                limit=limit, timeout=self.timeout(timeout))
        need(rc == 0, "TRANSPORT_NATIVE_GET_FAILED")
        return data

    def api(self, suffix, query=None, *, limit=MAX_JSON):
        endpoint = "repos/" + REPO + "/" + suffix
        if query:
            endpoint += "?" + urlencode(query)
        obj = bind.parse(self.raw(endpoint, limit=limit))
        need(type(obj) is dict, "TRANSPORT_NATIVE_OBJECT_INVALID")
        return obj

    def collection(self, suffix, key, *, query=None):
        rows = []
        total = None
        for page in range(1, MAX_PAGES + 1):
            d = self.api(suffix, dict(query or {}, per_page=100, page=page))
            n, part = d.get("total_count"), d.get(key)
            need(type(n) is int and n >= 0 and type(part) is list
                 and (total is None or total == n), "TRANSPORT_CENSUS_CHANGED")
            total = n
            need(all(type(r) is dict for r in part) and len(rows) + len(part) <= total,
                 "TRANSPORT_CENSUS_INVALID")
            rows += part
            if len(rows) == total:
                # The native total is complete, including the final short page.
                need(len({r.get("id") for r in rows}) == total, "TRANSPORT_CENSUS_DUPLICATE")
                return {"total_count": total, key: rows}
            need(bool(part), "TRANSPORT_CENSUS_INCOMPLETE")
        raise ValueError("TRANSPORT_CENSUS_PAGE_CAP")

    def compare(self, base, head):
        need(all(type(v) is str and re.fullmatch(r"[a-f0-9]{40}", v) for v in (base, head)),
             "TRANSPORT_COMPARE_SHA")
        result = None
        commits = []
        for page in range(1, MAX_PAGES + 1):
            # compare syntax uses literal three dots; build only from verified SHAs.
            endpoint = "repos/" + REPO + "/compare/" + base + "..." + head
            self.calls += 1
            need(self.calls <= MAX_CALLS, "TRANSPORT_CALL_CAP")
            rc, raw = self.command(["gh", "api", "--hostname", "github.com", "--method", "GET",
                                    endpoint + "?" + urlencode({"per_page": 100, "page": page})],
                                   limit=MAX_JSON, timeout=self.timeout(45))
            need(rc == 0, "TRANSPORT_COMPARE_GET_FAILED")
            d = bind.parse(raw)
            stable = {k: d.get(k) for k in ("status", "ahead_by", "total_commits", "base_commit", "merge_base_commit")}
            part = d.get("commits")
            need(type(part) is list and (result is None or stable == result),
                 "TRANSPORT_COMPARE_CHANGED")
            result = stable
            commits += part
            n = stable["total_commits"]
            need(type(n) is int and n >= 0 and len(commits) <= n, "TRANSPORT_COMPARE_COUNT")
            if len(commits) == n:
                need(len({x.get("sha") for x in commits}) == n, "TRANSPORT_COMPARE_DUPLICATE")
                result["commits"] = commits
                bind.check_ancestry(result, base, head)
                return result
            need(bool(part), "TRANSPORT_COMPARE_INCOMPLETE")
        raise ValueError("TRANSPORT_COMPARE_PAGE_CAP")

    def commit(self, sha):
        need(type(sha) is str and re.fullmatch(r"[a-f0-9]{40}", sha), "TRANSPORT_COMMIT_SHA")
        result, files = None, []
        for page in range(1, MAX_COMMIT_PAGES + 1):
            d = self.api("commits/" + sha, {"per_page": 100, "page": page})
            part = d.get("files")
            stable = {"sha": d.get("sha"), "commit": d.get("commit")}
            need(type(part) is list and stable["sha"] == sha and (result is None or result == stable),
                 "TRANSPORT_COMMIT_CHANGED")
            result = stable
            files += part
            if len(part) < 100:
                need(len({x.get("filename") for x in files}) == len(files), "TRANSPORT_COMMIT_DUPLICATE")
                result["files"] = files
                return result
        raise ValueError("TRANSPORT_COMMIT_PAGE_CAP")


class Git:
    def __init__(self, command=bounded_command):
        self.command = command

    def get(self, *args, limit=MAX_JSON):
        rc, raw = self.command(["git", *args], limit=limit, timeout=45)
        need(rc == 0, "TRANSPORT_GIT_FAILED")
        return raw

    def main(self):
        self.get("fetch", "--no-tags", "origin", "refs/heads/main:refs/remotes/origin/main")
        sha = self.get("rev-parse", "origin/main").decode().strip()
        need(re.fullmatch(r"[a-f0-9]{40}", sha), "TRANSPORT_MAIN_SHA")
        return sha

    def blob_at(self, commit, path):
        return self.get("show", commit + ":" + path, limit=bind.LIMIT_UNPACKED)

    def prior(self, main):
        raw = self.get("ls-tree", "-z", main, "--", caller.LATEST_PATH)
        if not raw:
            return dict(main_sha=main, path=caller.LATEST_PATH, state="ABSENT", raw=None, git_blob_sha=None)
        parts = raw.decode().strip("\0").split("\t")
        need(len(parts) == 2 and parts[1] == caller.LATEST_PATH, "TRANSPORT_PRIOR_PATH")
        mode, kind, oid = parts[0].split()
        need(mode == "100644" and kind == "blob", "TRANSPORT_PRIOR_TYPE")
        body = self.blob_at(main, caller.LATEST_PATH)
        need(bind.git_blob(body) == oid, "TRANSPORT_PRIOR_HASH")
        return dict(main_sha=main, path=caller.LATEST_PATH, state="PRESENT", raw=body, git_blob_sha=oid)

    def find_capture(self, main, run_id, attempt):
        # Exact source writer subject plus actual initially-added case path;
        # never moving LATEST or time-nearest substitution.
        subject = f"data: log live anchor {run_id}"
        candidates = self.get("log", "--first-parent", "--max-count=8", "--format=%H",
                              "--fixed-strings", "--grep=" + subject, main).decode().splitlines()
        need(len(candidates) < 8, "TRANSPORT_CAPTURE_SEARCH_CAP")
        found = []
        suffix = f"_gh-{run_id}-{attempt}.json"
        for sha in candidates:
            if self.get("show", "--format=%s", "-s", sha).decode().strip() != subject:
                continue
            rows = self.get("diff-tree", "--no-commit-id", "--name-status", "-r", sha).decode().splitlines()
            for row in rows:
                if row.startswith("A\t03_DAILY_CAPTURE_LOGS/captures/") and row.endswith(suffix):
                    found.append((sha, row.split("\t", 1)[1]))
        need(len(found) == 1, "TRANSPORT_CAPTURE_ORIGINAL_NOT_UNIQUE")
        sha, path = found[0]
        self.get("merge-base", "--is-ancestor", sha, main)
        return sha, path

    def code_pins(self, sha):
        return {p: bind.git_blob(self.blob_at(sha, p)) for p in CODE_PATHS}


def read_source(native, git, main, run_id, attempt, *, legacy=False):
    need(type(run_id) is int and run_id > 0 and type(attempt) is int and attempt > 0,
         "TRANSPORT_RUN_ATTEMPT")
    run = native.api(f"actions/runs/{run_id}/attempts/{attempt}")
    artifacts = native.collection(f"actions/runs/{run_id}/artifacts", "artifacts")
    matching = [a for a in artifacts["artifacts"] if a.get("name") == f"daily-live-anchor-{run_id}-{attempt}"]
    need(len(matching) == 1, "TRANSPORT_ARTIFACT_NOT_UNIQUE")
    a = matching[0]
    need(a.get("expired") is False and type(a.get("id")) is int and a["id"] > 0
         and type(a.get("size_in_bytes")) is int and 0 < a["size_in_bytes"] <= bind.LIMIT_ZIP,
         "TRANSPORT_ARTIFACT_UNAVAILABLE")
    sha, path = git.find_capture(main, run_id, attempt)
    capture_raw = git.blob_at(sha, path)
    source_commit = native.commit(sha)
    metadata = dict(run=run, expected_run=run_id, expected_attempt=attempt, artifacts=artifacts,
                    capture_raw=capture_raw, capture_path=path, source_commit=source_commit,
                    source_compare=native.compare(run["head_sha"], sha), main_sha=main,
                    main_compare=native.compare(sha, main))
    binding, _, _ = bind.bind_metadata(**metadata)
    artifact_raw = native.raw(f"repos/{REPO}/actions/artifacts/{a['id']}/zip",
                              limit=bind.LIMIT_ZIP, timeout=60)
    # First verify actual artifact digest/ZIP safety before further use.
    bind.read_artifact(artifact_raw, binding)
    if legacy:
        return dict(artifact_raw=artifact_raw, **metadata)
    jobs = native.collection(f"actions/runs/{run_id}/attempts/{attempt}/jobs", "jobs")
    capture = [j for j in jobs["jobs"] if j.get("name") == "capture"]
    need(len(capture) == 1 and type(capture[0].get("id")) is int, "TRANSPORT_CAPTURE_JOB_NOT_UNIQUE")
    job_id = capture[0]["id"]
    job_log = native.raw(f"repos/{REPO}/actions/jobs/{job_id}/logs", limit=MAX_LOG, timeout=60).decode("utf-8")
    workflow_raw = git.blob_at(run["head_sha"], bind.WORKFLOW_PATH)
    return dict(artifact_raw=artifact_raw, workflow_raw=workflow_raw, jobs=jobs, log_job_id=job_id,
                job_log=job_log, **metadata)


def selection(native, event_name, event, now):
    if event_name == "workflow_run":
        wr = event.get("workflow_run", {})
        need(type(wr.get("id")) is int and type(wr.get("run_attempt")) is int, "TRANSPORT_EVENT_ATTEMPT_OMITTED")
        return wr["id"], wr["run_attempt"], None
    need(event_name == "workflow_dispatch", "TRANSPORT_EVENT_UNSUPPORTED")
    # Bounded current main window, every native attempt irrespective of conclusion.
    cutoff = (now - timedelta(days=2)).strftime("%Y-%m-%dT%H:%M:%SZ")
    runs = native.collection(f"actions/workflows/{bind.WORKFLOW_ID}/runs", "workflow_runs",
                             query={"branch": "main", "created": ">=" + cutoff})
    need(bool(runs["workflow_runs"]), "TRANSPORT_MANUAL_NO_CURRENT_SOURCE")
    latest = max(runs["workflow_runs"], key=lambda r: (bind.dt(r["created_at"]), r["id"], r["run_attempt"]))
    return latest["id"], latest["run_attempt"], runs


def legacy_for(native, git, main, prior):
    if prior["state"] != "PRESENT":
        return None
    previous = bind.parse(prior["raw"])
    if "source_binding" in previous:
        return None
    match = re.fullmatch(r"gh-([1-9]\d*)", previous.get("source_run_id", ""))
    need(match is not None, "TRANSPORT_LEGACY_ID_UNPROVEN")
    run_id = int(match[1])
    run = native.api(f"actions/runs/{run_id}")
    attempt = run.get("run_attempt")
    need(type(attempt) is int and attempt > 0, "TRANSPORT_LEGACY_ATTEMPT_UNPROVEN")
    return read_source(native, git, main, run_id, attempt, legacy=True)


def prepare_current(native, git, main, event_name, event, run_id, attempt, manual, now):
    prior = git.prior(main)
    source = read_source(native, git, main, run_id, attempt)
    legacy = legacy_for(native, git, main, prior)
    return caller.prepare(event_name=event_name, event=event, source_evidence=source,
                          remote_main_sha=main, prior_read=prior, now=now,
                          manual_runs=manual, legacy_source=legacy)


def stage_packet(git, packet, run_id, attempt):
    generated = bind.dt(packet["generated_at_utc"])
    dated = LATEST.parent / "runs" / generated.strftime("%Y/%m/%d") / (
        generated.strftime("%H%M%S_") + packet["status_sha256"][:12] + ".json")
    body = budget.canon(packet)
    need(not dated.exists() or dated.read_bytes() == body, "TRANSPORT_IMMUTABLE_COLLISION")
    dated.parent.mkdir(parents=True, exist_ok=True)
    dated.write_bytes(body)
    LATEST.write_bytes(body)
    git.get("config", "user.name", "framework-operations-bot")
    git.get("config", "user.email", "framework-operations-bot@users.noreply.github.com")
    git.get("add", "--", str(dated), str(LATEST))
    git.get("commit", "-m", f"ops: provider budget readback {run_id}-{attempt}")
    commit = git.get("rev-parse", "HEAD").decode().strip()
    need(re.fullmatch(r"[a-f0-9]{40}", commit), "TRANSPORT_COMMIT_SHA")
    return dated, body, commit


def publish(native, git, pins, event_name, event, run_id, attempt, manual,
            *, stage=stage_packet, output=lambda p: print(json.dumps(p, sort_keys=True))):
    """Existing serialized lane, no blind rebase/retry. Recompute on main drift."""
    for _ in range(2):
        main = git.main()
        need(git.code_pins(main) == pins, "TRANSPORT_CODE_DRIFT")
        need(not git.get("status", "--porcelain"), "TRANSPORT_DIRTY_RETRY")
        git.get("checkout", "--detach", main)
        if event_name == "workflow_dispatch":
            fresh_id, fresh_attempt, manual = selection(native, event_name, event, datetime.now(timezone.utc))
            need((fresh_id, fresh_attempt) == (run_id, attempt), "TRANSPORT_MANUAL_SOURCE_MOVED")
        plan, packet = prepare_current(native, git, main, event_name, event, run_id, attempt,
                                       manual, datetime.now(timezone.utc))
        # Fresh authenticated main and prior before staging. If drift, reprepare.
        if git.main() != main:
            continue
        if not plan["write_candidate"]:
            output(plan)
            need(not plan["action"].startswith("HOLD"), "TRANSPORT_PUBLICATION_HELD")
            return
        dated, body, commit = stage(git, packet, run_id, attempt)
        # Last remote ref check before nonforce push; a moved remote never gets
        # an already prepared older LATEST, even if a rebase could succeed.
        observed = git.main()
        if observed != main:
            continue
        rc, _ = git.command(["git", "push", "origin", "HEAD:main"], limit=MAX_JSON, timeout=60)
        remote = git.main()
        ancestor_rc, _ = git.command(["git", "merge-base", "--is-ancestor", commit, remote], limit=1024, timeout=10)
        if ancestor_rc == 0:
            need(git.blob_at(remote, str(dated)) == body and git.blob_at(remote, str(LATEST)) == body,
                 "TRANSPORT_REMOTE_READBACK_MISMATCH")
            output(plan)
            return
        # Only a moved main with no attempted commit present can be recomputed.
        need(rc != 0 and remote != main, "TRANSPORT_NONFORCE_PUSH_UNVERIFIED")
    raise ValueError("TRANSPORT_REPREPARE_CAP")


def run():
    need(os.environ.get("GITHUB_ACTIONS") == "true" and os.environ.get("GITHUB_REPOSITORY") == REPO
         and os.environ.get("GITHUB_REF") == "refs/heads/main", "TRANSPORT_MAIN_WORKFLOW_ONLY")
    event_name = os.environ.get("GITHUB_EVENT_NAME")
    event_path = os.environ.get("GITHUB_EVENT_PATH")
    need(type(event_path) is str and bool(event_path), "TRANSPORT_EVENT_PATH")
    event = bind.parse(Path(event_path).read_bytes())
    git, native = Git(), Native()
    need(not git.get("status", "--porcelain"), "TRANSPORT_DIRTY_CHECKOUT")
    initial_main = git.main()
    pins = git.code_pins(initial_main)
    need(all(bind.git_blob(Path(p).read_bytes()) == sha for p, sha in pins.items()),
         "TRANSPORT_RUNNING_CODE_DRIFT")
    run_id, attempt, manual = selection(native, event_name, event, datetime.now(timezone.utc))
    publish(native, git, pins, event_name, event, run_id, attempt, manual)


if __name__ == "__main__":
    try:
        run()
    except Exception as exc:
        # Never disclose paths, JSON, tokens, subprocess stderr or account values.
        message = str(exc)
        print(message if re.fullmatch(r"(?:TRANSPORT|CALLER|SCOPE|ANCESTRY|ARTIFACT|CAPTURE|SOURCE|LATEST|OWNER|CFGI|RUN)_[A-Z0-9_]+", message) else "TRANSPORT_READBACK_FAILED",
              file=sys.stderr)
        sys.exit(1)

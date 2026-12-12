"""WO-VA1 Part B: native Archive GET readback, not custody or release authority.

The existing interactive integrator supplies authenticated Archive-only GET and
job-log readers, plus an independently authenticated owner/scope check. Arbitrary
JSON cannot provide these callables. No secrets, Vault requests or writes here.
"""
from base64 import b64decode
from dataclasses import dataclass
from datetime import datetime, timedelta
from hashlib import sha1, sha256
import json
import re
from scripts.governance import vault_recovery_attest_v1 as v

POLICY_MARKER = "**WO-VA1 Part B (owner-present HIGH_IMPACT only).**"
LANE = "00_FMOS/S1/REVIEWED_MERGE_LANE.json"
CONTRACT = "00_FMOS/S1/RUNTIME_CONTRACT.json"
RUNNER = "scripts/governance/vault_recovery_attest_run_v1.py"
VERIFIER = "scripts/governance/vault_recovery_attest_v1.py"


class Hold(ValueError):
    """Only a bounded blocker; no response contents or credentials."""


@dataclass(frozen=True)
class PartBProof:
    head: str
    main: str
    policy: str
    source: str
    pr: int
    attest_comment_id: int
    scope_ref: str


def require(ok, reason):
    if not ok:
        raise Hold(reason)


def blob(get, path, ref):
    row = v.obj(get(f"contents/{path}?ref={ref}"))
    require(row.get("type") == "file" and row.get("encoding") == "base64", "BLOB")
    raw = b64decode("".join(v.text(row.get("content")).split()), validate=True)
    digest = sha1(b"blob %d\0" % len(raw) + raw).hexdigest()
    require(digest == row.get("sha"), "BLOB")
    return digest, raw.decode("utf-8")


def ancestor(get, source, main):
    row = v.obj(get(f"compare/{source}...{main}?per_page=1"))
    require(row.get("status") == ("identical" if source == main else "ahead")
            and row.get("behind_by") == 0
            and v.obj(row.get("merge_base_commit")).get("sha") == source, "ANCESTRY")


def attest_payload(comment):
    body = v.text(v.obj(comment).get("body"))
    require(0 < len(body) <= 16000, "ATTEST_BODY")
    m = re.fullmatch(r"<!-- VAULT_RECOVERY_ATTEST_v1:([1-9][0-9]{0,15}-[1-9][0-9]{0,5}) -->\n\n~~~json\n(.*?)\n~~~\n", body, re.S)
    require(m is not None, "ATTEST_BODY")
    p = v.obj(json.loads(m.group(2)))
    require(m.group(2) == json.dumps(p, sort_keys=True)
            and m.group(1) == f"{p.get('run_id')}-{p.get('run_attempt')}"
            and p.get("verdict") == "PASS" and p.get("failure_reasons") == []
            and p.get("release_permission") is False and p.get("custody") == "CUSTODY_UNATTESTED"
            and p.get("bypass_evidence") in ("VISIBLE_EMPTY", "PINNED_UNCHANGED_NEVER"), "ATTEST_BODY")
    return p, sha256(body.encode()).hexdigest()


def readback(record, get, logs, scope_check, now):
    """Call only with native authenticated readers. All results remain advisory.

    scope_check must independently verify current O1/O2/O3, release-actor scope,
    exact-head owner presence and the owner-confirmed standing policy on main;
    it must NOT derive those claims from record, a Vault 404 or the attester.
    """
    try:
        return _readback(record, get, logs, scope_check, now)
    except Hold:
        raise
    except Exception:
        raise Hold("NATIVE_READBACK_UNAVAILABLE") from None


def _readback(record, get, logs, scope_check, now):
    require(all(callable(x) for x in (get, logs, scope_check)), "NATIVE_READERS_REQUIRED")
    r, c = v.obj(record), v.obj(v.obj(record).get("current"))
    pr, request = r.get("pr_number"), v.obj(r.get("vault_part_b"))
    require(r.get("repo_full_name") == v.ARCHIVE and r.get("risk") == "HIGH"
            and v.positive(pr) and all(v.hexval(c.get(k), 40) for k in ("head", "main", "policy", "source"))
            and c["source"] == c["main"] and isinstance(now, datetime) and now.tzinfo is not None, "CURRENT_BINDING")
    main, cid, ref = c["main"], request.get("attest_comment_id"), v.text(request.get("safepoint_ref"))
    require(v.positive(cid) and re.fullmatch(r"refs/heads/backup-safepoint/\d{4}-\d{2}-\d{2}-pr" + str(pr) + "-" + main[:8], ref), "SAFEPOINT_IDENTITY")
    require(v.obj(v.obj(get("branches/main")).get("commit")).get("sha") == main, "MAIN_MOVED")
    p = v.obj(get(f"pulls/{pr}"))
    require(p.get("number") == pr and p.get("state") == "open" and p.get("draft") is False
            and v.obj(p.get("head")).get("sha") == c["head"]
            and v.obj(p.get("base")).get("ref") == "main", "PR_HEAD")
    lane_sha, lane_text = blob(get, LANE, main)
    _, contract_text = blob(get, CONTRACT, main)
    pins = v.obj(v.obj(json.loads(lane_text)).get("pins"))
    policy_sha, policy_text = blob(get, "AGENTS.md", main)
    require(v.obj(json.loads(contract_text)).get("lane_switch_blob") == lane_sha
            and pins.get("AGENTS.md") == policy_sha and policy_text.count(POLICY_MARKER) == 1, "PART_B_POLICY")
    comment = v.obj(get(f"issues/comments/{cid}"))
    require(comment.get("id") == cid, "ATTEST_ID")
    a, body_hash = attest_payload(comment)
    require(all(v.positive(a.get(k)) for k in ("native_comment_id", "final_comment_id", "attest_run_id", "attest_run_attempt")), "ATTEST_IDS")
    nrow = v.obj(get(f"issues/comments/{a['native_comment_id']}"))
    frow = v.obj(get(f"issues/comments/{a['final_comment_id']}"))
    n, f = v.receipt(nrow, v.NATIVE), v.receipt(frow, v.FINAL)
    require(n and f and nrow.get("id") == a["native_comment_id"] and frow.get("id") == a["final_comment_id"]
            and nrow["id"] < frow["id"] < cid and f.get("original_native_comment_id") == nrow["id"]
            and all(a.get(k) == n[k] == f[k] for k in v.CORE)
            and n.get("release_permission") is False and f.get("release_permission") is False
            and n.get("restore") == "PASS_ALL_FILES_AND_GIT_TREE" and f.get("final_state") == "CREATED_BY_THIS_FINALIZER"
            and f.get("ruleset_id") == 26489349, "SEALED_PAIR")
    at, sealed, posted = v.iso(n.get("verified_at_utc")), v.iso(f.get("verified_at_utc")), v.iso(frow.get("created_at"))
    require(at and sealed and posted and a.get("snapshot_at_utc") == n.get("verified_at_utc")
            and at <= sealed and sealed.replace(microsecond=0) <= posted <= now
            and now - at < timedelta(hours=24), "FRESHNESS")
    root = f"actions/runs/{a['attest_run_id']}/attempts/{a['attest_run_attempt']}"
    run = v.obj(get(root))
    run_head = run.get("head_sha")
    require(v.hexval(run_head, 40), "ATTEST_RUN")
    workflow, _ = blob(get, v.ATTEST_WORKFLOW, run_head)
    require(blob(get, v.ATTEST_WORKFLOW, main)[0] == pins.get(v.ATTEST_WORKFLOW)
            and v.verify_attest_run(comment, a, run, workflow, pins.get(v.ATTEST_WORKFLOW), now, frow["id"]), "ATTEST_RUN")
    for path in (RUNNER, VERIFIER):
        require(blob(get, path, run_head)[0] == blob(get, path, main)[0], "ATTEST_CODE_DRIFT")
    ancestor(get, run_head, main)
    page = v.obj(get(root + "/jobs?per_page=100"))
    jobs = page.get("jobs")
    require(isinstance(jobs, list) and page.get("total_count") == len(jobs), "ATTEST_JOBS")
    rows = [v.obj(j) for j in jobs if v.obj(j).get("name") == "attest"]
    require(len(rows) == 1, "ATTEST_JOB")
    job = rows[0]
    require(v.positive(job.get("id")) and job.get("run_id") == a["attest_run_id"]
            and job.get("run_attempt") == a["attest_run_attempt"] and job.get("head_sha") == run_head
            and job.get("head_branch") == "main" and job.get("conclusion") == "success"
            and job.get("status") == "completed", "ATTEST_JOB")
    steps = job.get("steps")
    require(isinstance(steps, list) and sum(v.obj(s).get("name") == "GET-only attest, one comment on #1593"
            and v.obj(s).get("conclusion") == "success" for s in steps) == 1, "ATTEST_STEP")
    lines = re.findall(r"(?m)^(?:\d{4}-\d{2}-\d{2}T[0-9:.]+Z )?VAULT_ATTEST_POST_v1 ([1-9][0-9]*) ([a-f0-9]{64})\r?$", logs(job["id"]))
    require(lines == [(str(cid), body_hash)], "ATTEST_POST_BINDING")
    src = v.obj(get("commits/" + n["source_sha"]))
    require(src.get("sha") == n["source_sha"] and v.obj(v.obj(src.get("commit")).get("tree")).get("sha") == n["source_tree_sha"], "SOURCE_TREE")
    ancestor(get, n["source_sha"], main)
    require(v.hexval(a.get("main_sha"), 40), "ATTEST_MAIN")
    ancestor(get, a["main_sha"], main)
    safe = v.obj(get("git/ref/" + ref.removeprefix("refs/")))
    require(safe.get("ref") == ref and v.obj(safe.get("object")).get("type") == "commit"
            and v.obj(safe.get("object")).get("sha") == main, "SAFEPOINT")
    scope = v.obj(scope_check(dict(c), pr, policy_sha, now))
    require(scope.get("current") == c and scope.get("pr") == pr and scope.get("policy_blob") == policy_sha
            and all(scope.get(k) is True for k in ("owner_present", "owner_confirmed_standing_policy", "actor_no_vault_write", "o1", "o2", "o3", "immediate_safepoint_created_readback"))
            and bool(v.text(scope.get("evidence_ref")).strip()), "OWNER_SCOPE_UNVERIFIED")
    last = v.obj(get(f"pulls/{pr}"))
    require(v.obj(v.obj(get("branches/main")).get("commit")).get("sha") == main
            and last.get("state") == "open" and last.get("draft") is False
            and v.obj(last.get("base")).get("ref") == "main"
            and v.obj(last.get("head")).get("sha") == c["head"], "MAIN_OR_HEAD_MOVED")
    return PartBProof(c["head"], main, c["policy"], c["source"], pr, cid, scope["evidence_ref"])

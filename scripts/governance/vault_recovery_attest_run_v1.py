"""WO-VA1 read-only Vault collector. Emits technical evidence, never release authority."""
from datetime import datetime, timezone
from hashlib import sha256
import importlib.util
import json
import os
from pathlib import Path
import re
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

# Isolated Python (-I) does not add the script directory to sys.path.
_spec = importlib.util.spec_from_file_location("vault_recovery_attest_v1", Path(__file__).with_name("vault_recovery_attest_v1.py"))
v = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(v)
BASE = "https://api.github.com/repos/"
COMMENT_PATH = "issues/1593/comments"
ARCHIVE_ID = 1289482022
MAX_BYTES = 8 * 1024 * 1024


class Failure(Exception):
    """Only a bounded machine reason is retained; never HTTP bodies or tokens."""


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class Client:
    def __init__(self, env, opener=None):
        self.tokens = {v.ARCHIVE: env.get("GH_TOKEN"), v.VAULT: env.get("VAULT_ATTEST_READ_TOKEN")}
        self.open = opener if opener is not None else build_opener(NoRedirect()).open
        self.post_attempted = False

    def request(self, repo, path, *, method="GET", body=None, raw=False):
        if repo not in self.tokens or not re.fullmatch(r"[A-Za-z0-9_./?=&-]+", path) or ".." in path.split("?")[0].split("/") or path.startswith("/"):
            raise Failure("SCHEMA")
        if method != "GET":
            if (repo, path, method) != (v.ARCHIVE, COMMENT_PATH, "POST") or self.post_attempted:
                raise Failure("METHOD_DENIED")
            self.post_attempted = True
        if not self.tokens[repo]:
            raise Failure("TOKEN_UNAVAILABLE")
        headers = {"Authorization": "Bearer " + self.tokens[repo], "User-Agent": "framework-vault-attest-v1",
                   "Accept": "application/vnd.github.raw+json" if raw else "application/vnd.github+json",
                   "X-GitHub-Api-Version": "2022-11-28"}
        if method == "POST":
            headers["Content-Type"] = "application/json"
        req = Request(BASE + repo + "/" + path, headers=headers, method=method,
                      data=json.dumps(body).encode() if method == "POST" else None)
        try:
            with self.open(req, timeout=20) as res:
                data = res.read(MAX_BYTES + 1)
                link = res.headers.get("Link", "")
        except HTTPError as exc:
            headers = exc.headers or {}
            rate = exc.code == 429 or (exc.code == 403 and (headers.get("X-RateLimit-Remaining") == "0" or headers.get("Retry-After")))
            raise Failure("RATE_LIMIT" if rate else f"HTTP_{exc.code}") from None
        except (URLError, TimeoutError, OSError):
            raise Failure("TRANSPORT") from None
        if len(data) > MAX_BYTES:
            raise Failure("RESPONSE_LIMIT")
        if raw:
            return data, link
        try:
            return json.loads(data), link
        except (ValueError, RecursionError):
            raise Failure("SCHEMA") from None

    def get(self, repo, path, raw=False):
        return self.request(repo, path, raw=raw)[0]


def require(condition, reason="SCHEMA"):
    if not condition:
        raise Failure(reason)


def newest_final(client):
    """Issue comments are oldest-first. Follow only a validated last-page number."""
    route = COMMENT_PATH + "?per_page=100&page="
    rows, link = client.request(v.ARCHIVE, route + "1")
    require(isinstance(rows, list) and isinstance(link, str))
    last = re.findall(r'<([^>]+)>;\s*rel="last"', link)
    if last:
        require(len(last) == 1)
        prefixes = (BASE + v.ARCHIVE + "/" + COMMENT_PATH,
                    f"https://api.github.com/repositories/{ARCHIVE_ID}/{COMMENT_PATH}")
        match = re.fullmatch("(?:" + "|".join(map(re.escape, prefixes)) + r")\?(?:per_page=100&page=([1-9][0-9]*)|page=([1-9][0-9]*)&per_page=100)", last[0])
        require(match is not None)
        page = int(match.group(1) or match.group(2))
        require(1 <= page <= 100)
    else:
        require('rel="next"' not in link)
        page = 1
    for n in range(page, max(0, page - 10), -1):
        candidates = rows if n == 1 else client.get(v.ARCHIVE, route + str(n))
        require(isinstance(candidates, list))
        for c in reversed(candidates):
            c = v.obj(c)
            if (v.obj(c.get("user")).get("id") == v.BOT_ID
                    and v.obj(c.get("performed_via_github_app")).get("id") == v.APP_ID
                    and v.text(c.get("body")).startswith(f"<!-- {v.FINAL}:")):
                return c
    raise Failure("RECEIPTS")


def collect(client, env, payload):
    if env["GITHUB_EVENT_NAME"] == "issue_comment":
        cid = env.get("TRIGGER_COMMENT_ID", "")
        require(re.fullmatch(r"[1-9][0-9]{0,19}", cid), "RECEIPTS")
        final = client.get(v.ARCHIVE, "issues/comments/" + cid)
        require(v.obj(final).get("id") == int(cid), "RECEIPTS")
    else:
        final = newest_final(client)
    f = v.receipt(final, v.FINAL)
    require(f and v.positive(f.get("original_native_comment_id")), "RECEIPTS")
    payload.update({k: f[k] for k in v.CORE})
    payload["final_comment_id"] = final["id"]
    native_id = f["original_native_comment_id"]
    native = client.get(v.ARCHIVE, f"issues/comments/{native_id}")
    n = v.receipt(native, v.NATIVE)
    require(n and native["id"] == native_id and all(n[k] == f[k] for k in v.CORE), "PAIR")
    payload["native_comment_id"] = native_id
    stamp = v.iso(n.get("verified_at_utc"))
    require(stamp is not None, "FRESHNESS")
    payload["snapshot_at_utc"] = n["verified_at_utc"]
    suffix = f"{n['run_id']}-{n['run_attempt']}"
    stage, seal, manifest = (v.text(n.get("snapshot_ref")), v.text(f.get("final_ref")), v.text(n.get("manifest_identity")))
    require(re.fullmatch(r"refs/heads/agent/task-[0-9]{8}-recovery-" + suffix, stage), "STAGING_REF")
    require(re.fullmatch(r"refs/heads/backup/vault-final-[0-9]{8}-" + suffix, seal), "SEALED_REF")
    require(re.fullmatch(r"manifests/[0-9]{4}-[0-9]{2}-[0-9]{2}-run-" + suffix + r"__snapshot-manifest\.json", manifest), "MANIFEST")
    root = f"actions/runs/{n['run_id']}/attempts/{n['run_attempt']}"
    source = client.get(v.ARCHIVE, "commits/" + n["source_sha"])
    main = v.obj(client.get(v.ARCHIVE, "commits/main")).get("sha")
    require(v.hexval(main, 40), "ANCESTRY")
    payload["main_sha"] = main
    comparison = client.get(v.ARCHIVE, f"compare/{n['source_sha']}...{main}?per_page=1")
    run = client.get(v.VAULT, root)
    jobs = client.get(v.VAULT, root + "/jobs?per_page=100")
    stage_row = client.get(v.VAULT, "git/ref/" + stage.removeprefix("refs/"))
    seal_row = client.get(v.VAULT, "git/ref/" + seal.removeprefix("refs/"))
    raw = client.get(v.VAULT, f"contents/{manifest}?ref={n['snapshot_commit']}", raw=True)
    try:
        document = json.loads(raw)
    except (ValueError, RecursionError):
        raise Failure("MANIFEST") from None
    rulesets = [client.get(v.VAULT, f"rulesets/{rid}") for rid in v.RULESET_PINS]
    return dict(native=native, final=final, run=run, jobs=jobs, stage=stage_row, seal=seal_row,
                manifest_digest=sha256(raw).hexdigest(), manifest=document, source=source,
                main=main, comparison=comparison, rulesets=rulesets)


def execute(env, now, opener=None):
    require(env.get("GITHUB_REPOSITORY") == v.ARCHIVE and env.get("GITHUB_REF") == "refs/heads/main"
            and env.get("GITHUB_EVENT_NAME") in ("issue_comment", "workflow_dispatch")
            and v.hexval(env.get("GITHUB_SHA"), 40)
            and re.fullmatch(r"[1-9][0-9]{0,15}", env.get("GITHUB_RUN_ID", ""))
            and re.fullmatch(r"[1-9][0-9]{0,5}", env.get("GITHUB_RUN_ATTEMPT", "")), "EXECUTION_CONTEXT")
    client = Client(env, opener)
    require(bool(env.get("GH_TOKEN")), "TOKEN_UNAVAILABLE")
    payload = {"verdict": "FAIL", "failure_reasons": [], "final_comment_id": None,
               "native_comment_id": None, **{k: None for k in v.CORE}, "main_sha": None,
               "snapshot_at_utc": None, "attest_run_id": int(env["GITHUB_RUN_ID"]),
               "attest_run_attempt": int(env["GITHUB_RUN_ATTEMPT"]), "attest_workflow_path": v.ATTEST_WORKFLOW,
               "attest_workflow_sha": env["GITHUB_SHA"], "attest_event": env["GITHUB_EVENT_NAME"],
               "bypass_evidence": None, "release_permission": False, "custody": "CUSTODY_UNATTESTED"}
    try:
        require(bool(env.get("VAULT_ATTEST_READ_TOKEN")), "TOKEN_UNAVAILABLE")
        evidence = collect(client, env, payload)
        payload["failure_reasons"] = v.verify_pair(evidence, now)
        if not payload["failure_reasons"]:
            payload["verdict"] = "PASS"
            payload["bypass_evidence"] = ("VISIBLE_EMPTY" if all("bypass_actors" in r for r in evidence["rulesets"])
                                          else "PINNED_UNCHANGED_NEVER")
    except Failure as exc:
        payload["failure_reasons"] = [str(exc)]
    except (KeyError, TypeError, ValueError, OverflowError, RecursionError):
        payload["failure_reasons"] = ["SCHEMA"]
    marker_run = payload["run_id"] or payload["attest_run_id"]
    marker_attempt = payload["run_attempt"] or payload["attest_run_attempt"]
    comment = f"<!-- VAULT_RECOVERY_ATTEST_v1:{marker_run}-{marker_attempt} -->\n\n~~~json\n{json.dumps(payload, sort_keys=True)}\n~~~\n"
    response, _ = client.request(v.ARCHIVE, COMMENT_PATH, method="POST", body={"body": comment})
    require(v.positive(v.obj(response).get("id")), "POST_UNVERIFIED")
    # Bind this exact native job to the comment it actually created. The digest
    # is over the public comment body; neither the body nor any token is logged.
    return {**payload, "_post_comment_id": response["id"],
            "_post_body_sha256": sha256(comment.encode()).hexdigest()}


def main():
    try:
        result = execute(os.environ, datetime.now(timezone.utc))
        print("VAULT_ATTEST_POST_v1", result["_post_comment_id"], result["_post_body_sha256"])
        print(result["verdict"], ",".join(result["failure_reasons"]))
        return 0 if result["verdict"] == "PASS" else 1
    except Failure as exc:
        print("FAIL", str(exc))
        return 1
    except Exception:
        print("FAIL SCHEMA")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

"""WO-VA1 native readback fixtures. No network, tokens, or real release permission."""
from base64 import b64encode
from datetime import datetime, timezone
from hashlib import sha1, sha256
import json
import unittest
from scripts.governance import vault_release_readback_v1 as rb
from tests.governance.test_vault_recovery_attest_run_v1 import fixture, A, SRC, TREE, SNAP, MAIN, RUN, ATTEMPT, NOW

HEAD, POLICY, ATTEST = "1" * 40, "2" * 40, "3" * 40
ATTEST_ID, JOB, PR = 88, 123, 2451


def content(text):
    raw = text.encode()
    return {"type": "file", "encoding": "base64", "content": b64encode(raw).decode(),
            "sha": sha1(b"blob %d\0" % len(raw) + raw).hexdigest()}


def body(p):
    return f"<!-- VAULT_RECOVERY_ATTEST_v1:{RUN}-{ATTEMPT} -->\n\n~~~json\n{json.dumps(p, sort_keys=True)}\n~~~\n"


def packet():
    source = fixture()
    c = dict(head=HEAD, main=MAIN, policy=POLICY, source=MAIN)
    record = dict(repo_full_name=rb.v.ARCHIVE, risk="HIGH", pr_number=PR, current=c,
                  vault_part_b=dict(attest_comment_id=ATTEST_ID, safepoint_ref=f"refs/heads/backup-safepoint/2026-12-03-pr{PR}-{MAIN[:8]}"))
    ag = content(rb.POLICY_MARKER)
    wf = content("pinned workflow")
    lane = content(json.dumps({"pins": {"AGENTS.md": ag["sha"], rb.v.ATTEST_WORKFLOW: wf["sha"]}}))
    contract = content(json.dumps({"lane_switch_blob": lane["sha"]}))
    rows = {"branches/main": {"commit": {"sha": MAIN}},
            f"pulls/{PR}": {"number": PR, "state": "open", "draft": False, "head": {"sha": HEAD}, "base": {"ref": "main"}},
            f"contents/AGENTS.md?ref={MAIN}": ag, f"contents/{rb.LANE}?ref={MAIN}": lane,
            f"contents/{rb.CONTRACT}?ref={MAIN}": contract}
    for path in (rb.v.ATTEST_WORKFLOW, rb.RUNNER, rb.VERIFIER):
        for ref in (ATTEST, MAIN):
            rows[f"contents/{path}?ref={ref}"] = wf if path == rb.v.ATTEST_WORKFLOW else content(path)
    for cid in (41, 42):
        comment = source[A + f"issues/comments/{cid}"]
        p = json.loads(comment["body"].split("~~~json\n")[1].split("\n~~~")[0]); p["release_permission"] = False
        comment["body"] = comment["body"].split("~~~json\n")[0] + "~~~json\n" + json.dumps(p) + "\n~~~\n"
        rows[f"issues/comments/{cid}"] = comment
    n = rb.v.receipt(rows["issues/comments/41"], rb.v.NATIVE)
    a = {**{k: n[k] for k in rb.v.CORE}, "snapshot_at_utc": n["verified_at_utc"], "main_sha": ATTEST,
         "native_comment_id": 41, "final_comment_id": 42, "attest_run_id": 555, "attest_run_attempt": 1,
         "attest_workflow_path": rb.v.ATTEST_WORKFLOW, "attest_workflow_sha": ATTEST, "attest_event": "issue_comment",
         "verdict": "PASS", "failure_reasons": [], "release_permission": False, "custody": "CUSTODY_UNATTESTED",
         "bypass_evidence": "PINNED_UNCHANGED_NEVER"}
    rows[f"issues/comments/{ATTEST_ID}"] = {"id": ATTEST_ID, "body": body(a), "issue_url": rb.v.LINK,
        "created_at": "2026-12-03T00:41:30Z", "updated_at": "2026-12-03T00:41:30Z",
        "user": {"id": 41898282, "login": "github-actions[bot]", "type": "Bot"}}
    root = "actions/runs/555/attempts/1"
    rows[root] = {"id": 555, "run_attempt": 1, "path": rb.v.ATTEST_WORKFLOW, "head_branch": "main", "status": "completed",
                  "conclusion": "success", "repository": {"full_name": rb.v.ARCHIVE}, "event": "issue_comment",
                  "head_sha": ATTEST, "run_started_at": "2026-12-03T00:41:00Z", "updated_at": "2026-12-03T00:42:00Z"}
    rows[root + "/jobs?per_page=100"] = {"total_count": 1, "jobs": [{"id": JOB, "run_id": 555, "run_attempt": 1, "name": "attest",
        "status": "completed", "conclusion": "success", "head_sha": ATTEST, "head_branch": "main", "steps": [{"name": "GET-only attest, one comment on #1593", "conclusion": "success"}]}]}
    rows[f"commits/{SRC}"] = {"sha": SRC, "commit": {"tree": {"sha": TREE}}}
    for ref in (ATTEST, SRC):
        rows[f"compare/{ref}...{MAIN}?per_page=1"] = {"status": "ahead", "behind_by": 0, "merge_base_commit": {"sha": ref}}
    safe = record["vault_part_b"]["safepoint_ref"]
    rows["git/ref/" + safe.removeprefix("refs/")] = {"ref": safe, "object": {"type": "commit", "sha": MAIN}}
    scope = {"current": dict(c), "pr": PR, "policy_blob": ag["sha"], "evidence_ref": "owner authenticated settings readback",
             **{k: True for k in ("owner_present", "owner_confirmed_standing_policy", "actor_no_vault_write", "o1", "o2", "o3", "immediate_safepoint_created_readback")}}
    log = f"2026-12-03T00:41:30.123Z VAULT_ATTEST_POST_v1 {ATTEST_ID} {sha256(body(a).encode()).hexdigest()}\n"
    return record, rows, scope, log


class NativeReadbackTests(unittest.TestCase):
    def evaluate(self, edit=None, reason=None, now=NOW):
        record, rows, scope, log = packet()
        if edit:
            record, rows, scope, log = edit(record, rows, scope, log)
        invoke = lambda: rb.readback(record, rows.__getitem__, lambda _: log, lambda *args: scope, now)
        if reason:
            with self.assertRaisesRegex(rb.Hold, "^" + reason + "$"):
                invoke()
        else:
            self.assertEqual(invoke(), rb.PartBProof(HEAD, MAIN, POLICY, MAIN, PR, ATTEST_ID, scope["evidence_ref"]))

    def test_native_positive(self):
        self.evaluate()

    def test_untrusted_record_does_not_supply_native_reader(self):
        r, _, _, _ = packet()
        r["vault_part_b"].update(verified=True, independent_custody=True)
        with self.assertRaisesRegex(rb.Hold, "NATIVE_READERS_REQUIRED"):
            rb.readback(r, None, None, None, NOW)

    def test_exact_native_negative_controls(self):
        edits = [
            ("MAIN_MOVED", "branches/main", lambda x: x["commit"].update(sha=HEAD)),
            ("PR_HEAD", f"pulls/{PR}", lambda x: x["head"].update(sha=SRC)),
            ("PART_B_POLICY", f"contents/{rb.CONTRACT}?ref={MAIN}", lambda x: x.update(content(json.dumps({"lane_switch_blob": HEAD})))),
            ("ATTEST_RUN", "actions/runs/555/attempts/1", lambda x: x.update(run_attempt=2)),
            ("ATTEST_CODE_DRIFT", f"contents/{rb.RUNNER}?ref={ATTEST}", lambda x: x.update(content("other runner"))),
            ("ATTEST_JOB", "actions/runs/555/attempts/1/jobs?per_page=100", lambda x: x["jobs"][0].update(run_attempt=2)),
            ("ATTEST_STEP", "actions/runs/555/attempts/1/jobs?per_page=100", lambda x: x["jobs"][0]["steps"][0].update(conclusion="skipped")),
            ("SOURCE_TREE", f"commits/{SRC}", lambda x: x["commit"]["tree"].update(sha=HEAD)),
            ("ANCESTRY", f"compare/{SRC}...{MAIN}?per_page=1", lambda x: x.update(status="diverged")),
            ("SAFEPOINT", f"git/ref/heads/backup-safepoint/2026-12-03-pr{PR}-{MAIN[:8]}", lambda x: x["object"].update(sha=HEAD)),
        ]
        for reason, key, change in edits:
            def edit(r, rows, scope, log):
                change(rows[key]); return r, rows, scope, log
            with self.subTest(reason=reason):
                self.evaluate(edit, reason)

    def test_no_bot_name_only_or_replayed_log(self):
        for log in ("", "VAULT_ATTEST_POST_v1 88 " + "0" * 64, "VAULT_ATTEST_POST_v1 89 " + "0" * 64):
            with self.subTest(log=log):
                self.evaluate(lambda r, rows, scope, _: (r, rows, scope, log), "ATTEST_POST_BINDING")
        self.evaluate(lambda r, rows, scope, log: (r, rows, scope, log + log), "ATTEST_POST_BINDING")

    def test_scope_and_standing_owner_acceptance_required(self):
        for key in ("owner_present", "owner_confirmed_standing_policy", "actor_no_vault_write", "o1", "o2", "o3", "immediate_safepoint_created_readback"):
            def edit(r, rows, scope, log):
                scope[key] = False; return r, rows, scope, log
            with self.subTest(key=key):
                self.evaluate(edit, "OWNER_SCOPE_UNVERIFIED")

    def test_stale_pair(self):
        self.evaluate(reason="FRESHNESS", now=datetime(2026, 12, 4, 0, 38, 44, tzinfo=timezone.utc))

    def test_no_native_readback_is_hold(self):
        def edit(r, rows, scope, log):
            rows.pop("issues/comments/42"); return r, rows, scope, log
        self.evaluate(edit, "NATIVE_READBACK_UNAVAILABLE")

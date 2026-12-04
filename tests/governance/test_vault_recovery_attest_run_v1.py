"""Offline wire tests for the WO-VA1 attester. No real network or credentials."""
from datetime import datetime, timezone
from hashlib import sha256
from io import BytesIO
import json
import unittest
from urllib.error import HTTPError

from scripts.governance import vault_recovery_attest_run_v1 as runner

A = "/repos/Donh91/Investering-Framework-Archive-v1/"
V = "/repos/Donh91/Investering-Framework-Vault/"
SRC, TREE, SNAP, MAIN = ("a" * 40, "b" * 40, "c" * 40, "d" * 40)
STAMP, SEALED = "2026-12-03T00:38:44Z", "2026-12-03T00:40:00Z"
NOW = datetime(2026, 12, 3, 8, tzinfo=timezone.utc)
RUN, ATTEMPT = "47004020852", "1"
STAGE = f"refs/heads/agent/task-20261203-recovery-{RUN}-{ATTEMPT}"
FINAL = f"refs/heads/backup/vault-final-20261203-{RUN}-{ATTEMPT}"
MANIFEST = f"manifests/2026-12-03-run-{RUN}-{ATTEMPT}__snapshot-manifest.json"
RAW = json.dumps({"source_sha": SRC, "source_tree_sha": TREE}).encode()
ENV = {"GH_TOKEN": "archive-fake", "VAULT_ATTEST_READ_TOKEN": "vault-fake",
       "GITHUB_REPOSITORY": runner.v.ARCHIVE, "GITHUB_REF": "refs/heads/main",
       "GITHUB_SHA": MAIN, "GITHUB_RUN_ID": "555", "GITHUB_RUN_ATTEMPT": "1",
       "GITHUB_EVENT_NAME": "issue_comment", "TRIGGER_COMMENT_ID": "42"}


def comment(cid, marker, payload):
    return {"id": cid, "issue_url": "https://api.github.com" + A + "issues/1593",
            "created_at": SEALED, "updated_at": SEALED,
            "user": {"id": runner.v.BOT_ID, "type": "Bot", "login": "framework-vault-receipts[bot]"},
            "performed_via_github_app": {"id": runner.v.APP_ID, "slug": "framework-vault-receipts"},
            "body": f"<!-- {marker}:{RUN}-{ATTEMPT} -->\n\n~~~json\n{json.dumps(payload)}\n~~~\n"}


def fixture():
    core = {"run_id": RUN, "run_attempt": ATTEMPT, "source_sha": SRC, "source_tree_sha": TREE,
            "snapshot_commit": SNAP, "manifest_sha256": sha256(RAW).hexdigest()}
    native = {**core, "schema": runner.v.NATIVE, "verified_at_utc": STAMP,
              "restore": "PASS_ALL_FILES_AND_GIT_TREE", "snapshot_ref": STAGE, "manifest_identity": MANIFEST}
    final = {**core, "schema": runner.v.FINAL, "verified_at_utc": SEALED,
             "original_native_comment_id": 41, "ruleset_id": 26489349,
             "final_state": "CREATED_BY_THIS_FINALIZER", "final_ref": FINAL}
    runpath = f"actions/runs/{RUN}/attempts/{ATTEMPT}"
    data = {A + "issues/comments/42": comment(42, runner.v.FINAL, final),
            A + "issues/comments/41": comment(41, runner.v.NATIVE, native),
            A + f"commits/{SRC}": {"sha": SRC, "commit": {"tree": {"sha": TREE}}},
            A + "commits/main": {"sha": MAIN},
            A + f"compare/{SRC}...{MAIN}?per_page=1": {"status": "ahead", "merge_base_commit": {"sha": SRC}},
            V + runpath: {"id": int(RUN), "run_attempt": 1, "path": runner.v.WORKFLOW,
                          "status": "completed", "conclusion": "success", "repository": {"full_name": runner.v.VAULT}},
            V + runpath + "/jobs?per_page=100": {"total_count": 2, "jobs": [
                {"name": name, "status": "completed", "conclusion": "success"}
                for name in ("snapshot", "publish_archive_receipt")]},
            V + "git/ref/" + STAGE.removeprefix("refs/"): {"ref": STAGE, "object": {"type": "commit", "sha": SNAP}},
            V + "git/ref/" + FINAL.removeprefix("refs/"): {"ref": FINAL, "object": {"type": "commit", "sha": SNAP}},
            V + f"contents/{MANIFEST}?ref={SNAP}": RAW}
    for rid, (pattern, types, updated) in runner.v.RULESET_PINS.items():
        data[V + f"rulesets/{rid}"] = {"id": rid, "enforcement": "active", "target": "branch",
            "current_user_can_bypass": "never", "updated_at": updated,
            "conditions": {"ref_name": {"include": [pattern], "exclude": []}},
            "rules": [{"type": k} for k in types]}
    return data


class Response(BytesIO):
    def __init__(self, value, headers=None):
        super().__init__(value if isinstance(value, bytes) else json.dumps(value).encode())
        self.headers = headers or {}


class FakeHTTP:
    def __init__(self, data=None):
        self.data = fixture() if data is None else data
        self.calls = []
        self.posts = []

    def __call__(self, req, timeout):
        url, method = req.full_url, req.get_method()
        assert url.startswith("https://api.github.com/repos/")
        path = url.removeprefix("https://api.github.com")
        self.calls.append((path, method, req.get_header("Authorization")))
        if method == "POST":
            assert path == A + "issues/1593/comments"
            self.posts.append(json.loads(req.data)["body"])
            return Response({"id": 88})
        assert method == "GET"
        value = self.data[path]
        if isinstance(value, int):
            raise HTTPError(url, value, "private secret text", {}, None)
        if isinstance(value, tuple):
            return Response(*value)
        return Response(value)


class RunnerTests(unittest.TestCase):
    def run_case(self, env=None, fake=None):
        fake = fake or FakeHTTP()
        payload = runner.execute(dict(ENV if env is None else env), NOW, fake)
        return payload, fake

    def test_pass_exact_resources_and_token_separation(self):
        p, fake = self.run_case()
        self.assertEqual(p["verdict"], "PASS")
        self.assertEqual(p["bypass_evidence"], "PINNED_UNCHANGED_NEVER")
        self.assertFalse(p["release_permission"])
        self.assertEqual(p["custody"], "CUSTODY_UNATTESTED")
        self.assertEqual(p["main_sha"], MAIN)
        self.assertEqual(p["snapshot_at_utc"], STAMP)
        self.assertEqual(len(fake.posts), 1)
        self.assertEqual(p["_post_comment_id"], 88)
        self.assertEqual(p["_post_body_sha256"], sha256(fake.posts[0].encode()).hexdigest())
        self.assertNotIn("_post_comment_id", fake.posts[0])
        self.assertEqual(fake.posts[0].splitlines()[0], f"<!-- VAULT_RECOVERY_ATTEST_v1:{RUN}-{ATTEMPT} -->")
        self.assertEqual({path for path, method, _ in fake.calls if method == "GET"}, set(fixture()))
        for path, method, auth in fake.calls:
            if path.startswith(V):
                self.assertEqual((method, auth), ("GET", "Bearer vault-fake"))
            else:
                self.assertEqual(auth, "Bearer archive-fake")
        self.assertNotIn("-fake", fake.posts[0])

    def test_missing_vault_token_fails_with_one_archive_post(self):
        p, fake = self.run_case({**ENV, "VAULT_ATTEST_READ_TOKEN": ""})
        self.assertEqual(p["failure_reasons"], ["TOKEN_UNAVAILABLE"])
        self.assertEqual(len(fake.posts), 1)
        self.assertFalse(any(path.startswith(V) for path, _, _ in fake.calls))

    def test_http_errors_redacted(self):
        for code, reason in ((404, "HTTP_404"), (500, "HTTP_500"), (429, "RATE_LIMIT")):
            with self.subTest(code=code):
                fake = FakeHTTP()
                fake.data[V + f"actions/runs/{RUN}/attempts/{ATTEMPT}"] = code
                p, fake = self.run_case(fake=fake)
                self.assertEqual(p["failure_reasons"], [reason])
                self.assertEqual(len(fake.posts), 1)
                self.assertNotIn("private secret text", fake.posts[0])

    def test_malformed_path_never_requested(self):
        fake = FakeHTTP()
        native = fake.data[A + "issues/comments/41"]
        native["body"] = native["body"].replace(MANIFEST, "../private/token")
        p, fake = self.run_case(fake=fake)
        self.assertEqual(p["verdict"], "FAIL")
        self.assertFalse(any(path.startswith(V) for path, _, _ in fake.calls))
        self.assertEqual(len(fake.posts), 1)

    def test_digest_mismatch_and_ruleset_drift(self):
        for path, value, reason in ((V + f"contents/{MANIFEST}?ref={SNAP}", RAW + b" ", "MANIFEST"),
                                    (V + "rulesets/26489349", {}, "RULESETS")):
            fake = FakeHTTP()
            fake.data[path] = value
            p, fake = self.run_case(fake=fake)
            self.assertIn(reason, p["failure_reasons"])
            self.assertEqual(len(fake.posts), 1)

    def test_wrong_event_no_http(self):
        fake = FakeHTTP()
        with self.assertRaises(runner.Failure):
            self.run_case({**ENV, "GITHUB_REF": "refs/heads/not-main"}, fake)
        self.assertEqual(fake.calls, [])

    def test_dispatch_reads_newest_page(self):
        fake = FakeHTTP()
        page1 = A + "issues/1593/comments?per_page=100&page=1"
        page2 = A + "issues/1593/comments?per_page=100&page=2"
        fake.data[page1] = ([], {"Link": f'<https://api.github.com{page2}>; rel="last"'})
        fake.data[page2] = [fake.data[A + "issues/comments/42"]]
        p, fake = self.run_case({**ENV, "GITHUB_EVENT_NAME": "workflow_dispatch", "TRIGGER_COMMENT_ID": ""}, fake)
        self.assertEqual(p["verdict"], "PASS")
        self.assertTrue(any(path == page2 for path, _, _ in fake.calls))

    def test_dispatch_numeric_repository_link_and_foreign_link(self):
        page1 = A + "issues/1593/comments?per_page=100&page=1"
        page2 = A + "issues/1593/comments?per_page=100&page=2"
        for host, verdict in ((f"https://api.github.com/repositories/{runner.ARCHIVE_ID}", "PASS"),
                              ("https://example.invalid/repositories/1289482022", "FAIL")):
            fake = FakeHTTP()
            fake.data[page1] = ([], {"Link": f'<{host}/issues/1593/comments?page=2&per_page=100>; rel="last"'})
            fake.data[page2] = [fake.data[A + "issues/comments/42"]]
            p, fake = self.run_case({**ENV, "GITHUB_EVENT_NAME": "workflow_dispatch"}, fake)
            self.assertEqual(p["verdict"], verdict)
            self.assertEqual(len(fake.posts), 1)

    def test_redirect_denial_and_one_post_guard(self):
        self.assertIsNone(runner.NoRedirect().redirect_request(None, None, 302, "", {}, "https://example.invalid"))
        fake = FakeHTTP()
        c = runner.Client(ENV, fake)
        c.request(runner.v.ARCHIVE, runner.COMMENT_PATH, method="POST", body={"body": "fixture"})
        with self.assertRaises(runner.Failure):
            c.request(runner.v.ARCHIVE, runner.COMMENT_PATH, method="POST", body={"body": "fixture"})
        self.assertEqual(len(fake.posts), 1)

    def test_vault_post_refused_before_network(self):
        fake = FakeHTTP()
        c = runner.Client(ENV, fake)
        with self.assertRaises(runner.Failure):
            c.request(runner.v.VAULT, "issues/1593/comments", method="POST", body={})
        self.assertEqual(fake.calls, [])


if __name__ == "__main__":
    unittest.main()

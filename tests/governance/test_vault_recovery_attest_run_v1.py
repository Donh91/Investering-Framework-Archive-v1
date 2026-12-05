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


class SequencedHTTP(FakeHTTP):
    """Serve successive GET responses for one path; later reads repeat the last value."""

    def __init__(self, path, values):
        super().__init__()
        self.path, self.values = path, list(values)

    def __call__(self, req, timeout):
        path = req.full_url.removeprefix("https://api.github.com")
        if req.get_method() == "GET" and path == self.path:
            self.data[path] = self.values.pop(0) if len(self.values) > 1 else self.values[0]
        return super().__call__(req, timeout)


def mutated_final(mutate):
    c = json.loads(json.dumps(fixture()[A + "issues/comments/42"]))
    mutate(c)
    return c


def body_json(c):
    return json.loads(c["body"].split("~~~json\n", 1)[1].split("\n~~~", 1)[0])


def with_fields(c, **changes):
    fields = {**body_json(c), **changes}
    c["body"] = c["body"].split("~~~json\n", 1)[0] + "~~~json\n" + json.dumps(fields) + "\n~~~\n"


class RunnerTests(unittest.TestCase):
    def run_case(self, env=None, fake=None):
        fake = fake or FakeHTTP()
        self.sleeps = []
        payload = runner.execute(dict(ENV if env is None else env), NOW, fake, sleep=self.sleeps.append)
        return payload, fake

    def trigger_reads(self, fake):
        return sum(path == A + "issues/comments/42" and method == "GET" for path, method, _ in fake.calls)

    def posted(self, fake):
        self.assertEqual(len(fake.posts), 1)
        return json.loads(fake.posts[0].split("~~~json\n", 1)[1].split("\n~~~", 1)[0])

    def test_pass_has_no_detail_and_one_trigger_read(self):
        p, fake = self.run_case()
        self.assertEqual((p["verdict"], p["failure_detail"], p["trigger_reads"]), ("PASS", None, 1))
        self.assertEqual(self.sleeps, [])
        self.assertEqual(self.trigger_reads(fake), 1)
        self.assertEqual(self.posted(fake)["failure_detail"], None)

    def test_each_receipt_predicate_has_its_own_bounded_label(self):
        long_body = lambda c: c.update(body=c["body"] + " " * 16001)
        cases = {
            "BOT_IDENTITY": [lambda c: c["user"].update(id=1), lambda c: c["user"].update(type="User"),
                             lambda c: c["user"].update(login="someone[bot]"), lambda c: c.pop("user")],
            "APP_IDENTITY": [lambda c: c.update(performed_via_github_app=None),
                             lambda c: c["performed_via_github_app"].update(slug="other"),
                             lambda c: c["performed_via_github_app"].update(id=1)],
            "ISSUE_BINDING": [lambda c: c.update(issue_url=c["issue_url"].replace("/1593", "/1156"))],
            "EDIT_OR_TIMESTAMP": [lambda c: c.update(updated_at="2026-12-03T00:41:00Z"),
                                  lambda c: c.update(created_at="not-a-time", updated_at="not-a-time")],
            "BODY_LIMIT": [long_body],
            "JSON_BLOCK": [lambda c: c.update(body=c["body"] + "\n~~~json\n{}\n~~~\n"),
                           lambda c: c.update(body=c["body"].replace('{"run_id"', '{"run_id" oops'))],
            "MARKER_SCHEMA": [lambda c: c.update(body=c["body"].replace(runner.v.FINAL + ":", "OTHER:", 1)),
                              lambda c: with_fields(c, schema=runner.v.NATIVE),
                              lambda c: with_fields(c, run_id=int(RUN))],
            "CORE_SHA": [lambda c: with_fields(c, source_sha="a" * 39),
                         lambda c: with_fields(c, manifest_sha256="f" * 63)],
        }
        for label, mutations in cases.items():
            for i, mutate in enumerate(mutations):
                with self.subTest(label=label, case=i):
                    bad = mutated_final(mutate)
                    self.assertEqual(runner.v.receipt(bad, runner.v.FINAL), {})
                    self.assertEqual(runner.receipt_detail(bad, runner.v.FINAL), label)
                    fake = FakeHTTP()
                    fake.data[A + "issues/comments/42"] = bad
                    p, fake = self.run_case(fake=fake)
                    self.assertEqual((p["failure_reasons"], p["failure_detail"]), (["RECEIPTS"], label))
                    self.assertEqual((p["trigger_reads"], self.sleeps), (2, [runner.REREAD_DELAY_S]))
                    self.assertEqual(self.trigger_reads(fake), 2)
                    self.assertFalse(any(path.startswith(V) for path, _, _ in fake.calls))
                    self.assertEqual(self.posted(fake)["failure_detail"], label)

    def test_transient_first_read_passes_on_the_single_reread(self):
        good = fixture()[A + "issues/comments/42"]
        transient = mutated_final(lambda c: c.update(performed_via_github_app=None))
        fake = SequencedHTTP(A + "issues/comments/42", [transient, good])
        p, fake = self.run_case(fake=fake)
        self.assertEqual((p["verdict"], p["trigger_reads"], p["failure_detail"]), ("PASS", 2, None))
        self.assertEqual(self.sleeps, [runner.REREAD_DELAY_S])
        self.assertEqual(self.trigger_reads(fake), 2)

    def test_reread_never_relaxes_and_never_repeats(self):
        bad = mutated_final(lambda c: c.update(performed_via_github_app=None))
        fake = SequencedHTTP(A + "issues/comments/42", [bad, bad, fixture()[A + "issues/comments/42"]])
        p, fake = self.run_case(fake=fake)
        self.assertEqual((p["verdict"], p["failure_reasons"], p["failure_detail"]), ("FAIL", ["RECEIPTS"], "APP_IDENTITY"))
        self.assertEqual((self.trigger_reads(fake), self.sleeps), (2, [runner.REREAD_DELAY_S]))

    def test_trigger_and_returned_id_labels_without_reread(self):
        p, fake = self.run_case({**ENV, "TRIGGER_COMMENT_ID": "0042"})
        self.assertEqual((p["failure_detail"], self.sleeps), ("TRIGGER_ID", []))
        self.assertFalse(any(method == "GET" for _, method, _ in fake.calls))
        fake = FakeHTTP()
        fake.data[A + "issues/comments/42"] = {**fake.data[A + "issues/comments/42"], "id": 43}
        p, fake = self.run_case(fake=fake)
        self.assertEqual((p["failure_reasons"], p["failure_detail"], self.sleeps), (["RECEIPTS"], "RETURNED_ID", []))

    def test_native_link_label(self):
        for value in ("41", 0, None):
            with self.subTest(value=value):
                fake = FakeHTTP()
                c = fake.data[A + "issues/comments/42"]
                with_fields(c, original_native_comment_id=value)
                p, fake = self.run_case(fake=fake)
                self.assertEqual((p["failure_reasons"], p["failure_detail"], self.sleeps), (["RECEIPTS"], "NATIVE_LINK", []))

    def test_dispatch_without_final_is_labelled_and_never_sleeps(self):
        fake = FakeHTTP()
        fake.data[A + "issues/1593/comments?per_page=100&page=1"] = ([fake.data[A + "issues/comments/41"]], {"Link": ""})
        p, fake = self.run_case({**ENV, "GITHUB_EVENT_NAME": "workflow_dispatch"}, fake)
        self.assertEqual((p["failure_reasons"], p["failure_detail"], p["trigger_reads"], self.sleeps),
                         (["RECEIPTS"], "NO_FINAL", None, []))

    def test_detail_is_a_closed_enum(self):
        self.assertIsNone(runner.Failure("RECEIPTS", "free text from a response").detail)
        self.assertEqual(str(runner.Failure("RECEIPTS", "APP_IDENTITY")), "RECEIPTS")
        self.assertIsNone(runner.Failure("HTTP_404").detail)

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

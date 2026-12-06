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
PAGE1 = "/repos/Donh91/Investering-Framework-Archive-v1/issues/1593/comments?per_page=100&page=1"
PAGE2 = "/repos/Donh91/Investering-Framework-Archive-v1/issues/1593/comments?per_page=100&page=2"
SINGLE = ("/repos/Donh91/Investering-Framework-Archive-v1/issues/comments/41",
          "/repos/Donh91/Investering-Framework-Archive-v1/issues/comments/42")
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
        if path == PAGE1 and PAGE1 not in self.data:
            return Response([self.data[A + "issues/comments/41"], self.data[A + "issues/comments/42"]], {"Link": ""})
        value = self.data[path]
        if isinstance(value, int):
            raise HTTPError(url, value, "private secret text", {}, None)
        if isinstance(value, tuple):
            return Response(*value)
        return Response(value)


def mutated(cid, mutate):
    c = json.loads(json.dumps(fixture()[A + f"issues/comments/{cid}"]))
    mutate(c)
    return c


def body_json(c):
    return json.loads(c["body"].split("~~~json\n", 1)[1].split("\n~~~", 1)[0])


def with_fields(c, **changes):
    fields = {**body_json(c), **changes}
    c["body"] = c["body"].split("~~~json\n", 1)[0] + "~~~json\n" + json.dumps(fields) + "\n~~~\n"


def token_view(fake):
    """What the Actions token was observed to get from GET issues/comments/{id}: no App identity."""
    for path in SINGLE:
        fake.data[path] = {**fake.data[path], "performed_via_github_app": None}
    good = [fixture()[SINGLE[0]], fixture()[SINGLE[1]]]
    fake.data[PAGE1] = (good, {"Link": ""})
    return fake


class RunnerTests(unittest.TestCase):
    def run_case(self, env=None, fake=None):
        fake = fake or FakeHTTP()
        payload = runner.execute(dict(ENV if env is None else env), NOW, fake)
        return payload, fake

    def single_reads(self, fake):
        return [path for path, method, _ in fake.calls if method == "GET" and path in SINGLE]

    def posted(self, fake):
        self.assertEqual(len(fake.posts), 1)
        return json.loads(fake.posts[0].split("~~~json\n", 1)[1].split("\n~~~", 1)[0])

    def test_receipts_come_from_the_list_never_from_single_comment_reads(self):
        for event in ("issue_comment", "workflow_dispatch"):
            with self.subTest(event=event):
                p, fake = self.run_case({**ENV, "GITHUB_EVENT_NAME": event})
                self.assertEqual((p["verdict"], p["failure_detail"]), ("PASS", None))
                self.assertEqual(self.single_reads(fake), [])
                self.assertEqual(self.posted(fake)["failure_detail"], None)

    def test_actions_token_view_passes_on_both_paths(self):
        # Red-first: the old runner read GET issues/comments/{id} and failed RECEIPTS (event)
        # or PAIR (dispatch) on exactly this view, as native runs 47511900166, 47639348446 and 47614703960 did.
        for event in ("issue_comment", "workflow_dispatch"):
            with self.subTest(event=event):
                p, fake = self.run_case({**ENV, "GITHUB_EVENT_NAME": event}, token_view(FakeHTTP()))
                self.assertEqual((p["verdict"], p["failure_reasons"]), ("PASS", []))
                self.assertEqual((p["final_comment_id"], p["native_comment_id"]), (42, 41))

    def test_each_final_predicate_has_its_own_bounded_label(self):
        cases = {
            "BOT_IDENTITY": [lambda c: c["user"].update(id=1), lambda c: c["user"].update(type="User"),
                             lambda c: c["user"].update(login="someone[bot]")],
            "APP_IDENTITY": [lambda c: c.update(performed_via_github_app=None),
                             lambda c: c["performed_via_github_app"].update(slug="other")],
            "ISSUE_BINDING": [lambda c: c.update(issue_url=c["issue_url"].replace("/1593", "/1156"))],
            "EDIT_OR_TIMESTAMP": [lambda c: c.update(updated_at="2026-12-03T00:41:00Z"),
                                  lambda c: c.update(created_at="not-a-time", updated_at="not-a-time")],
            "BODY_LIMIT": [lambda c: c.update(body=c["body"] + " " * 16001)],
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
                    bad = mutated(42, mutate)
                    self.assertEqual(runner.v.receipt(bad, runner.v.FINAL), {})
                    self.assertEqual(runner.receipt_detail(bad, runner.v.FINAL), label)
                    fake = FakeHTTP()
                    fake.data[A + "issues/comments/42"] = bad
                    p, fake = self.run_case(fake=fake)
                    self.assertEqual((p["failure_reasons"], p["failure_detail"]), (["RECEIPTS"], label))
                    self.assertFalse(any(path.startswith(V) for path, _, _ in fake.calls))
                    self.assertEqual(self.posted(fake)["failure_detail"], label)

    def test_each_native_predicate_has_its_own_bounded_label(self):
        cases = {"APP_IDENTITY": lambda c: c.update(performed_via_github_app=None),
                 "EDIT_OR_TIMESTAMP": lambda c: c.update(updated_at="2026-12-03T00:41:00Z"),
                 "MARKER_SCHEMA": lambda c: with_fields(c, schema=runner.v.FINAL),
                 "CORE_SHA": lambda c: with_fields(c, snapshot_commit="c" * 39)}
        for label, mutate in cases.items():
            with self.subTest(label=label):
                fake = FakeHTTP()
                fake.data[A + "issues/comments/41"] = mutated(41, mutate)
                p, fake = self.run_case(fake=fake)
                self.assertEqual((p["failure_reasons"], p["failure_detail"]), (["PAIR"], label))
                self.assertFalse(any(path.startswith(V) for path, _, _ in fake.calls))
        fake = FakeHTTP()
        with_fields(fake.data[A + "issues/comments/41"], source_tree_sha="e" * 40)
        p, _ = self.run_case(fake=fake)
        self.assertEqual((p["failure_reasons"], p["failure_detail"]), (["PAIR"], "CORE_MISMATCH"))

    def test_ids_must_be_in_the_bounded_pages(self):
        p, fake = self.run_case({**ENV, "TRIGGER_COMMENT_ID": "0042"})
        self.assertEqual(p["failure_detail"], "TRIGGER_ID")
        self.assertFalse(any(method == "GET" for _, method, _ in fake.calls))
        p, _ = self.run_case({**ENV, "TRIGGER_COMMENT_ID": "43"})
        self.assertEqual((p["failure_reasons"], p["failure_detail"]), (["RECEIPTS"], "NOT_IN_PAGES"))
        fake = FakeHTTP()
        with_fields(fake.data[A + "issues/comments/42"], original_native_comment_id=40)
        p, _ = self.run_case(fake=fake)
        self.assertEqual((p["failure_reasons"], p["failure_detail"]), (["PAIR"], "NOT_IN_PAGES"))

    def test_native_link_label(self):
        for value in ("41", 0, None):
            with self.subTest(value=value):
                fake = FakeHTTP()
                with_fields(fake.data[A + "issues/comments/42"], original_native_comment_id=value)
                p, _ = self.run_case(fake=fake)
                self.assertEqual((p["failure_reasons"], p["failure_detail"]), (["RECEIPTS"], "NATIVE_LINK"))

    def test_dispatch_without_final_is_labelled(self):
        fake = FakeHTTP()
        fake.data[PAGE1] = ([fake.data[A + "issues/comments/41"]], {"Link": ""})
        p, _ = self.run_case({**ENV, "GITHUB_EVENT_NAME": "workflow_dispatch"}, fake)
        self.assertEqual((p["failure_reasons"], p["failure_detail"]), (["RECEIPTS"], "NO_FINAL"))

    def test_page_window_is_bounded(self):
        fake = FakeHTTP()
        fake.data[PAGE1] = ([], {"Link": f'<https://api.github.com{A}issues/1593/comments?per_page=100&page=30>; rel="last"'})
        for n in range(2, 31):
            fake.data[A + f"issues/1593/comments?per_page=100&page={n}"] = []
        fake.data[A + "issues/1593/comments?per_page=100&page=20"] = [fake.data[A + "issues/comments/41"], fake.data[A + "issues/comments/42"]]
        p, fake = self.run_case(fake=fake)
        self.assertEqual((p["failure_reasons"], p["failure_detail"]), (["RECEIPTS"], "NOT_IN_PAGES"))
        pages = sorted(int(path.rsplit("=", 1)[1]) for path, method, _ in fake.calls if "issues/1593/comments?" in path and method == "GET")
        self.assertEqual(pages, [1] + list(range(21, 31)))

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
        self.assertEqual({path for path, method, _ in fake.calls if method == "GET"},
                         (set(fixture()) - set(SINGLE)) | {PAGE1})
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
        fake.data[page1] = ([fake.data[A + "issues/comments/41"]], {"Link": f'<https://api.github.com{page2}>; rel="last"'})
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
            fake.data[page1] = ([fake.data[A + "issues/comments/41"]], {"Link": f'<{host}/issues/1593/comments?page=2&per_page=100>; rel="last"'})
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

"""Offline tests: ORACLE #722 R4, the read-only custody inputs (custody_readers_v1).

LocalMainSnapshot runs against real temporary repositories whose history is
written with fast-import (candidate CP041, #2479/7540126578). CustodyReadApi runs
against an in-memory opener (candidate CP042, #2479/7540203378); its URL is
compared with the one the existing consumer's own transport builds, so no host
is restated here. Then both feed the unchanged make_authenticated_custody, the
existing owner reader and settle_receipt_target to MATURED, and a read budget
that runs out defers each remaining target with a typed reason and a count.
SYNTHETIC fixtures only; socket connect and DNS are tripwired.
"""
from __future__ import annotations

import inspect
import io
import json
import os
import shutil
import subprocess
import tempfile
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

from scripts.learning import forecast_settlement_price_owner as owner
from scripts.learning import strategic_compass_outcomes as scm
from scripts.oracle import custody_readers_v1 as readers
from scripts.oracle import custody_receipt_v1 as cr
from tests.oracle import synthetic_chain_v1 as syn
from tests.oracle import test_default_off_v1 as off

ROOT = syn.ROOT
SOURCE = ROOT / "scripts/oracle/custody_readers_v1.py"
KEY_BTC = "CN38-" + "a" * 64 + "-BTC-14d"
KEY_ETHBTC = "CN38-" + "b" * 64 + "-ETHBTC-21d"
NEW_MODULES = ("owner_kline_source_v1", "receipt_targets_v1", "custody_readers_v1")


class Link:
    def __init__(self, target: str):
        self.target = target


def history(commits) -> bytes:
    """fast-import stream. commits: [(ref, parent_mark or None, {path: bytes | Link})], marks 1..n."""
    out = []
    for mark, (ref, parent, files) in enumerate(commits, 1):
        out += [b"commit " + ref.encode() + b"\n", b"mark :%d\n" % mark,
                b"committer Fixture <fixture@example.invalid> %d +0000\n" % (1700000000 + mark), b"data 8\nfixture\n"]
        if parent:
            out.append(b"from :%d\n" % parent)
        for path, raw in sorted(files.items()):
            mode, data = (b"120000", raw.target.encode()) if isinstance(raw, Link) else (b"100644", raw)
            out += [b"M " + mode + b" inline " + path.encode() + b"\n", b"data %d\n" % len(data), data, b"\n"]
    out.append(b"done\n")
    return b"".join(out)


class RepoCase(syn.ChainCase):
    """A disposable checkout of `main` with a tracking ref, like actions/checkout with fetch-depth 0."""

    def setUp(self):
        super().setUp()
        (self.tmp / "home").mkdir()
        self.env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(self.tmp / "home"),
                    "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull, "LC_ALL": "C"}

    def vcs(self, cwd, *args, stdin=None):
        proc = subprocess.run(["git", *args], cwd=cwd, env=self.env, input=stdin, capture_output=True, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr.decode(errors="replace"))
        return proc.stdout.decode().strip()

    def make(self, root: Path, commits) -> dict[int, str]:
        root.mkdir(parents=True, exist_ok=True)
        self.vcs(root, "init", "-q", "--initial-branch=main", str(root))
        marks = self.tmp / ("marks-" + root.name)
        self.vcs(root, "fast-import", "--quiet", "--done", "--export-marks=" + str(marks), stdin=history(commits))
        self.vcs(root, "update-ref", "refs/remotes/origin/main", "refs/heads/main")
        self.vcs(root, "reset", "-q", "--hard", "refs/heads/main")
        return {int(m.split()[0][1:]): m.split()[1] for m in marks.read_text().splitlines()}

    def spy(self):
        calls = []
        real = subprocess.run

        def run(cmd, *args, **kwargs):
            calls.append(list(cmd))
            return real(cmd, *args, **kwargs)
        patcher = mock.patch.object(readers.subprocess, "run", side_effect=run)
        patcher.start()
        self.addCleanup(patcher.stop)
        return calls


class SnapshotTests(RepoCase):
    def setUp(self):
        super().setUp()
        self.evidence = cr.evidence_path(KEY_BTC)
        self.raw = cr.raw_path(KEY_BTC, "BTCUSDT")
        self.root = self.tmp / "checkout"
        self.files = {self.evidence: b'{"evidence":1}\n', self.raw: b'[[1,"2"]]\n',
                      cr.raw_path(KEY_ETHBTC, "BTCUSDT"): b'[[3,"4"]]\n'}
        self.marks = self.make(self.root, [
            ("refs/heads/main", None, {"README.md": b"seed\n"}),                         # :1 A
            ("refs/heads/main", 1, self.files),                                           # :2 B (main)
            ("refs/heads/later", 2, {self.evidence: b'{"evidence":2}\n'}),                # :3 C, after B
            ("refs/heads/unrelated", None, {"other.md": b"other\n"}),                     # :4 U, no common root
        ])
        self.a, self.b, self.c_sha, self.u = (self.marks[i] for i in (1, 2, 3, 4))

    def snapshot(self, event=None, root=None):
        return readers.LocalMainSnapshot(root or self.root, event or self.b)

    def test_exact_blob_at_the_pinned_commit(self):
        snap = self.snapshot()
        self.assertEqual((snap.repository, snap.commit_sha), (cr.COMPASS_OUTCOMES_RECEIPTS.repository, self.b))
        for path, raw in self.files.items():
            obj = snap.read_object(path)
            self.assertEqual((obj.path, obj.commit_sha, obj.raw), (path, self.b, raw))
            self.assertEqual(obj.git_blob_sha, self.vcs(self.root, "rev-parse", f"{self.b}:{path}"))
            self.assertEqual(obj.git_blob_sha, cr.git_blob_sha1(raw))

    def test_worktree_edits_are_ignored(self):
        snap = self.snapshot()
        (self.root / self.evidence).write_bytes(b'{"edited":true}\n')
        self.assertEqual(snap.read_object(self.evidence).raw, self.files[self.evidence])

    def test_the_pin_survives_a_later_head_and_tracking_move(self):
        snap = self.snapshot()
        self.vcs(self.root, "update-ref", "refs/heads/main", self.c_sha)
        self.vcs(self.root, "update-ref", "refs/remotes/origin/main", self.c_sha)
        self.vcs(self.root, "reset", "-q", "--hard", "refs/heads/main")
        obj = snap.read_object(self.evidence)
        self.assertEqual((obj.commit_sha, obj.raw), (self.b, self.files[self.evidence]))

    def test_event_and_tracking_drift_are_refused(self):
        self.assertCode("ORACLE_CUSTODY_SNAPSHOT_EVENT_DRIFT", lambda: self.snapshot(event=self.a))
        self.vcs(self.root, "update-ref", "refs/remotes/origin/main", self.a)
        self.assertCode("ORACLE_CUSTODY_SNAPSHOT_NOT_MAIN", lambda: self.snapshot())
        self.vcs(self.root, "update-ref", "-d", "refs/remotes/origin/main")
        self.assertCode("ORACLE_CUSTODY_SNAPSHOT_READ_FAILED", lambda: self.snapshot())

    def test_arguments_and_roots_are_refused(self):
        for event in (None, "", self.b.upper(), self.b[:39], self.b + "0", 7):
            with self.subTest(event=event):
                self.assertCode("ORACLE_CUSTODY_ARGUMENT_INVALID",
                                lambda: readers.LocalMainSnapshot(self.root, event))
        bare = self.tmp / "not-a-checkout"
        bare.mkdir()
        self.assertCode("ORACLE_CUSTODY_SNAPSHOT_READ_FAILED", lambda: self.snapshot(root=bare))
        self.assertCode("ORACLE_CUSTODY_SNAPSHOT_READ_FAILED", lambda: self.snapshot(root=self.tmp / "missing"))
        (self.root / "sub").mkdir()
        self.assertCode("ORACLE_CUSTODY_SNAPSHOT_INVALID", lambda: self.snapshot(root=self.root / "sub"))

    def test_paths_outside_the_oracle_layout_are_refused_before_any_command(self):
        snap = self.snapshot()
        calls = self.spy()
        refused = [
            "README.md", "/" + self.evidence, "./" + self.evidence, self.evidence + "/",
            cr.EVIDENCE_ROOT + "/../oracle/" + KEY_BTC + ".json",
            cr.EVIDENCE_ROOT + "/" + KEY_BTC + ".JSON", cr.EVIDENCE_ROOT + "/x.json",
            cr.raw_path(KEY_ETHBTC, "BTCUSDT").replace(KEY_ETHBTC, KEY_ETHBTC + "/.."),
            cr.RAW_ROOT + "/" + KEY_BTC + "/ETHUSDT.json",                     # a leg BTC does not have
            cr.RAW_ROOT + "/" + KEY_BTC + "/ETHBTC.json",                      # never the direct instrument
            cr.RAW_ROOT + "/" + KEY_BTC + ".json", None, b"bytes", 7,
        ]
        for path in refused:
            with self.subTest(path=path):
                self.assertCode("ORACLE_CUSTODY_SNAPSHOT_PATH_INVALID", lambda: snap.read_object(path))
        self.assertEqual(calls, [])

    def test_a_missing_leg_is_refused(self):
        self.assertCode("ORACLE_CUSTODY_SNAPSHOT_INVALID",
                        lambda: self.snapshot().read_object(cr.raw_path(KEY_ETHBTC, "ETHUSDT")))

    def blob_reads(self, calls):
        return [c for c in calls if "cat-file" in c and "blob" in c]

    def test_symlinks_and_oversize_or_empty_blobs_are_refused_before_the_blob_is_read(self):
        root = self.tmp / "hostile"
        big = cr.raw_path(KEY_ETHBTC, "BTCUSDT")
        marks = self.make(root, [("refs/heads/main", None, {
            self.evidence: Link("../../../../README.md"), "README.md": b"seed\n",
            self.raw: b"", big: b"x" * (cr.RAW_LIMIT + 1), cr.raw_path(KEY_ETHBTC, "ETHUSDT"): b"y" * cr.RAW_LIMIT})])
        snap = readers.LocalMainSnapshot(root, marks[1])
        calls = self.spy()
        for path in (self.evidence, self.raw, big):
            with self.subTest(path=path):
                self.assertCode("ORACLE_CUSTODY_SNAPSHOT_INVALID", lambda: snap.read_object(path))
        self.assertEqual(self.blob_reads(calls), [])
        self.assertEqual(len(snap.read_object(cr.raw_path(KEY_ETHBTC, "ETHUSDT")).raw), cr.RAW_LIMIT)
        self.assertEqual(len(self.blob_reads(calls)), 1)

    def test_ancestry_answers_from_the_pinned_commit(self):
        snap = self.snapshot()
        self.assertIs(snap.is_ancestor(self.b), True)
        self.assertIs(snap.is_ancestor(self.a), True)
        self.assertIs(snap.is_ancestor(self.c_sha), False)              # after the pin
        self.assertIs(snap.is_ancestor(self.u), False)                  # unrelated history
        self.assertCode("ORACLE_CUSTODY_SNAPSHOT_READ_FAILED", lambda: snap.is_ancestor("f" * 40))
        for bad in ("HEAD", self.b[:12], None, self.b.upper()):
            with self.subTest(candidate=bad):
                self.assertCode("ORACLE_CUSTODY_ARGUMENT_INVALID", lambda: snap.is_ancestor(bad))

    def test_a_hostile_repository_environment_is_not_inherited(self):
        other = self.tmp / "other"
        self.make(other, [("refs/heads/main", None, {"README.md": b"other\n"})])
        hostile = {"GIT_DIR": str(other / ".git"), "GIT_WORK_TREE": str(other),
                   "GIT_OBJECT_DIRECTORY": str(other / ".git" / "objects")}
        with mock.patch.dict(os.environ, hostile):
            snap = self.snapshot()
            self.assertEqual(snap.read_object(self.evidence).raw, self.files[self.evidence])

    def test_bytes_that_do_not_hash_to_the_listed_blob_id_are_refused(self):
        snap = self.snapshot()
        real = subprocess.run

        def run(cmd, *args, **kwargs):                     # a damaged object store: same length, other bytes
            proc = real(cmd, *args, **kwargs)
            if "cat-file" in cmd and "blob" in cmd:
                proc = subprocess.CompletedProcess(proc.args, proc.returncode, proc.stdout[:-1] + b"X", proc.stderr)
            return proc
        with mock.patch.object(readers.subprocess, "run", side_effect=run):
            self.assertCode("ORACLE_CUSTODY_SNAPSHOT_INVALID", lambda: snap.read_object(self.evidence))

    def test_replacement_objects_are_ignored(self):
        oid = self.vcs(self.root, "rev-parse", f"{self.b}:{self.evidence}")
        other = self.vcs(self.root, "hash-object", "-w", "--stdin", stdin=b'{"replaced":true}\n')
        self.vcs(self.root, "replace", "-f", oid, other)
        self.assertEqual(self.snapshot().read_object(self.evidence).raw, self.files[self.evidence])


# ------------------------------------------------------------------------------------------------- read-only API
class FakeHttpResponse:
    def __init__(self, url, raw, status=200, final_url=None):
        self.url, self.raw, self.status, self.final = url, raw, status, final_url or url
        self.reads = []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def geturl(self):
        return self.final

    def read(self, amount=-1):
        self.reads.append(amount)
        return self.raw if amount is None or amount < 0 else self.raw[:amount]


class FakeOpener:
    """The injected opener: answers full URLs from `answers` (doc, bytes, response or exception)."""

    def __init__(self, answers=None):
        self.answers = answers if answers is not None else {}
        self.requests = []

    def open(self, request, timeout=None):
        self.requests.append({"method": request.get_method(), "url": request.full_url, "timeout": timeout,
                              "headers": dict(request.header_items()), "data": request.data})
        answer = self.answers.get(request.full_url)
        if answer is None:
            raise urllib.error.URLError("no synthetic route")
        if isinstance(answer, BaseException):
            raise answer
        if isinstance(answer, FakeHttpResponse):
            return answer
        raw = answer if isinstance(answer, bytes) else json.dumps(answer).encode()
        return FakeHttpResponse(request.full_url, raw)


class ApiTests(syn.ChainCase):
    LISTING = "issues/722/comments?per_page=100&page=1"

    def api(self, answers=None, max_reads=5):
        self.opener = FakeOpener(answers)
        return readers.CustodyReadApi(max_reads=max_reads, opener=self.opener)

    def test_twelve_due_targets_reuse_only_shared_completed_run_metadata(self):
        api = self.api(max_reads=60)
        index = "issues/722/comments?per_page=100&page=1"
        publisher = "issues/comments/2001"
        shared = {
            "actions/runs/811": {"status": "completed", "conclusion": "success"},
            "actions/runs/811/attempts/1/jobs?per_page=100": {
                "jobs": [{"status": "completed", "conclusion": "success"}]},
            "actions/runs/822": {"status": "completed", "conclusion": "success"},
        }
        paths = {**shared, index: [], publisher: {"body": "synthetic"}}
        paths.update({f"issues/comments/{1100 + i}": {"body": "synthetic"}
                      for i in range(12)})
        self.opener.answers.update({api.url(k): v for k, v in paths.items()})
        for i in range(12):
            for path in (index, f"issues/comments/{1100 + i}",
                         "actions/runs/811", "actions/runs/811/attempts/1/jobs?per_page=100",
                         publisher, "actions/runs/822"):
                self.assertEqual(api.get_json(path), paths[path])
        self.assertEqual((api.reads, api.refused_over_budget), (39, 0))
        urls = [r["url"] for r in self.opener.requests]
        self.assertEqual((urls.count(api.url(index)), urls.count(api.url(publisher))), (12, 12))

    def test_one_invocation_reads_a_run_as_of_its_first_completed_readback(self):
        # Same-invocation semantics (R8): a rerun that starts after the first completed readback is seen by the
        # next invocation, which re-reads everything; this one stays on the state it already verified against.
        api = self.api(max_reads=60)
        run = "actions/runs/811"
        done = {"status": "completed", "conclusion": "success", "run_attempt": 1}
        self.opener.answers[api.url(run)] = done
        self.assertEqual(api.get_json(run), done)
        self.opener.answers[api.url(run)] = {"status": "queued", "conclusion": None, "run_attempt": 2}
        self.assertEqual((api.get_json(run), api.reads), (done, 1))
        nxt = readers.CustodyReadApi(max_reads=60, opener=self.opener)
        self.assertEqual(nxt.get_json(run)["run_attempt"], 2)

    def test_only_finished_successful_metadata_is_kept_and_never_shared_by_reference(self):
        api = self.api(max_reads=60)
        cases = {"actions/runs/1": {"status": "in_progress", "conclusion": None},
                 "actions/runs/2": {"status": "completed", "conclusion": "failure"},
                 "actions/runs/3/attempts/1/jobs?per_page=100": {"jobs": [{"status": "in_progress",
                                                                           "conclusion": None}]},
                 "actions/runs/4/attempts/1/jobs?per_page=100": {"jobs": []},
                 "actions/runs/9/attempts/1/jobs?per_page=100": {"jobs": [{"status": "completed",
                                                                           "conclusion": None}]},
                 "issues/comments/5": {"status": "completed", "conclusion": "success"}}
        for path, answer in cases.items():
            self.opener.answers[api.url(path)] = answer
            api.get_json(path)
            api.get_json(path)
        self.assertEqual(api.reads, 2 * len(cases))
        self.opener.answers[api.url("actions/runs/6")] = {"status": "completed", "conclusion": "success"}
        api.get_json("actions/runs/6")["status"] = "tampered"
        self.assertEqual((api.get_json("actions/runs/6")["status"], api.reads), ("completed", 2 * len(cases) + 1))

    def test_retained_metadata_is_bounded_in_bytes(self):
        api = self.api(max_reads=60)
        for n in (7, 8):
            self.opener.answers[api.url(f"actions/runs/{n}")] = {"status": "completed", "conclusion": "success"}
        one = len(json.dumps({"status": "completed", "conclusion": "success"}).encode())
        with mock.patch.object(readers, "MAX_COMPLETED_METADATA_BYTES", one):
            for path in ("actions/runs/7", "actions/runs/8", "actions/runs/7", "actions/runs/8"):
                api.get_json(path)
        self.assertEqual(api.reads, 3)                                 # 7 kept, 8 over the bound, read again

    def test_exact_get_without_credentials_and_strict_json(self):
        api = self.api()
        url = api.url("actions/runs/5")
        self.opener.answers[url] = {"id": 5}
        self.assertEqual(api.get_json("actions/runs/5"), {"id": 5})
        (request,) = self.opener.requests
        self.assertEqual((request["method"], request["url"], request["timeout"], request["data"]),
                         ("GET", url, 8, None))
        self.assertEqual(request["headers"], {"Accept": "application/vnd.github+json",
                                              "User-agent": "CN-original-outcome-writer"})
        self.assertEqual((api.reads, api.refused_over_budget, api.failures), (1, 0, 0))

    def test_the_url_is_the_one_the_existing_consumer_transport_builds(self):
        captured = []

        def urlopen(request, timeout=None):
            captured.append(request.full_url)
            return FakeHttpResponse(request.full_url, b'{"id":5}')
        with mock.patch.object(urllib.request, "urlopen", side_effect=urlopen):
            scm._receipt_api("actions/runs/5")
            scm._receipt_api("issues/1593/comments?per_page=100&page=2")
        api = self.api()
        self.assertEqual(captured, [api.url("actions/runs/5"),
                                    api.url("issues/1593/comments?per_page=100&page=2")])

    def test_paths_outside_the_fixed_endpoints_are_refused_before_any_read(self):
        api = self.api(max_reads=60)
        refused = [
            "issues/1593/comments?per_page=100&page=1",                  # only the receipt index is listed here
            "issues/721/comments?per_page=100&page=1",
            "issues/722/comments?per_page=100&page=21",                  # beyond max_comment_pages
            "issues/722/comments?per_page=100&page=0",
            "issues/722/comments?per_page=50&page=1",
            "issues/comments/0", "actions/runs/1?x=1", "actions/runs/1/logs", "pulls/1", "contents/README.md",
            "../actions/runs/1", "actions/runs/1/attempts/1/jobs", None, b"actions/runs/1", 7,
        ]
        for path in refused:
            with self.subTest(path=path):
                self.assertCode("ORACLE_CUSTODY_API_PATH_INVALID", lambda: api.get_json(path))
        self.assertEqual((self.opener.requests, api.reads), ([], 0))
        allowed = ["issues/722/comments?per_page=100&page=20", "issues/comments/7", "actions/runs/9",
                   "actions/runs/9/attempts/1/jobs?per_page=100"]
        for path in allowed:
            self.opener.answers[api.url(path)] = []
            self.assertEqual(api.get_json(path), [])

    def test_the_read_budget_defers_without_reading(self):
        api = self.api(max_reads=2)
        self.opener.answers.update({api.url("actions/runs/1"): {}, api.url("actions/runs/2"): {}})
        api.get_json("actions/runs/1")
        api.get_json("actions/runs/2")
        for _ in range(2):
            self.assertCode("ORACLE_CUSTODY_API_BUDGET_EXHAUSTED", lambda: api.get_json("actions/runs/1"))
        self.assertEqual((len(self.opener.requests), api.reads, api.refused_over_budget), (2, 2, 2))
        for bad in (0, 61, -1, True, 1.0, "5", None):
            with self.subTest(max_reads=bad):
                self.assertCode("ORACLE_CUSTODY_ARGUMENT_INVALID",
                                lambda: readers.CustodyReadApi(max_reads=bad, opener=FakeOpener()))
        for good in (1, readers.MAX_READS):
            self.assertEqual(readers.CustodyReadApi(max_reads=good, opener=FakeOpener()).max_reads, good)
        self.assertEqual(readers.MAX_READS, 60)
        self.assertCode("ORACLE_CUSTODY_ARGUMENT_INVALID",
                        lambda: readers.CustodyReadApi(max_reads=1, opener=object()))
        self.assertCode("ORACLE_CUSTODY_EXPECTED_INVALID",
                        lambda: readers.CustodyReadApi(max_reads=1, expected=object(), opener=FakeOpener()))

    def test_bad_responses_are_refused_after_one_read_each(self):
        api = self.api(max_reads=60)
        url = api.url("actions/runs/1")
        # Oversized but VALID json of exactly limit + 1 bytes: only the size check can refuse it.
        big = b'"' + b"a" * (readers.RESPONSE_LIMIT - 1) + b'"'
        self.assertEqual(len(big), readers.RESPONSE_LIMIT + 1)
        self.assertEqual(len(json.loads(big)), readers.RESPONSE_LIMIT - 1)
        cases = {
            "status_201": FakeHttpResponse(url, b"{}", status=201),
            "status_304": FakeHttpResponse(url, b"{}", status=304),
            "redirected": FakeHttpResponse(url, b"{}", final_url=url + "/elsewhere"),
            "oversized": big, "empty": b"", "not_json": b"<html>", "duplicate_key": b'{"a":1,"a":2}',
            "nan": b'{"a":NaN}', "infinity": b"[Infinity]",
        }
        for name, answer in cases.items():
            with self.subTest(case=name):
                self.opener.answers[url] = answer
                before = len(self.opener.requests)
                self.assertCode("ORACLE_CUSTODY_API_RESPONSE_INVALID", lambda: api.get_json("actions/runs/1"))
                self.assertEqual(len(self.opener.requests), before + 1)
        oversized = FakeHttpResponse(url, big)
        self.opener.answers[url] = oversized
        self.assertCode("ORACLE_CUSTODY_API_RESPONSE_INVALID", lambda: api.get_json("actions/runs/1"))
        self.assertEqual(oversized.reads, [readers.RESPONSE_LIMIT + 1])            # a bounded read
        self.assertEqual(api.failures, len(cases) + 1)

    def test_transport_errors_are_typed_with_no_retry(self):
        api = self.api(max_reads=60)
        url = api.url("actions/runs/1")
        for name, error in (("http_429", urllib.error.HTTPError(url, 429, "slow", {}, io.BytesIO(b""))),
                            ("http_302", urllib.error.HTTPError(url, 302, "Found", {"Location": "x"}, io.BytesIO(b""))),
                            ("url_error", urllib.error.URLError("down")), ("timeout", TimeoutError()),
                            ("os_error", OSError("reset")), ("value_error", ValueError("bad"))):
            with self.subTest(case=name):
                self.opener.answers[url] = error
                before = len(self.opener.requests)
                self.assertCode("ORACLE_CUSTODY_API_UNAVAILABLE", lambda: api.get_json("actions/runs/1"))
                self.assertEqual(len(self.opener.requests), before + 1)

    def test_the_default_opener_refuses_redirects_and_carries_no_credentials(self):
        api = readers.CustodyReadApi(max_reads=1)
        handlers = api._opener.handlers
        redirects = [h for h in handlers if isinstance(h, urllib.request.HTTPRedirectHandler)]
        self.assertEqual([type(h) for h in redirects], [readers._RefuseRedirects])
        request = urllib.request.Request(api.url("actions/runs/1"))
        for code in (301, 302, 303, 307, 308):
            self.assertIsNone(redirects[0].redirect_request(request, None, code, "moved", {}, "https://example.invalid/"))
        for kind in (urllib.request.HTTPBasicAuthHandler, urllib.request.HTTPDigestAuthHandler,
                     urllib.request.HTTPCookieProcessor, urllib.request.ProxyBasicAuthHandler):
            self.assertFalse(any(isinstance(h, kind) for h in handlers), kind)


# ---------------------------------------------------------------------------------------- custody, end to end
class ConsumerCustodyTests(RepoCase):
    """make_authenticated_custody over LocalMainSnapshot + CustodyReadApi, through the existing owner reader."""

    def setUp(self):
        super().setUp()
        self.c = self.chain()
        self.cohort = self.c.cohort()
        self.binding = self.c.binding(self.cohort)
        self.c.write(self.c.produce(self.binding))
        files = {p.relative_to(self.repo).as_posix(): p.read_bytes()
                 for p in sorted(self.repo.rglob("*")) if p.is_file()}
        self.marks = self.make(self.repo, [("refs/heads/main", None, {"README.md": b"seed\n"}),
                                           ("refs/heads/main", 1, files)])
        self.head_a, self.main_b = self.marks[1], self.marks[2]
        # The settlement run's head is the earlier commit; its evidence is on the later main.
        for doc in (self.c.run_fx, self.c.settlement_run, self.c.mature_job):
            doc["head_sha"] = self.head_a
        self.body = self.c.plan_receipt([self.binding["target_key"]])
        self.routes = self.c.api(self.body).routes
        self.opener = FakeOpener()

    def custody(self, max_reads=20, event=None):
        counted = readers.consumer_custody(self.repo, event_sha=event or self.main_b, max_reads=max_reads,
                                           opener=self.opener)
        if counted.api is not None:
            self.opener.answers.update({counted.api.url(p): doc for p, doc in self.routes.items()})
        return counted

    def settle(self, custody):
        with mock.patch.object(owner, "fetch_bytes", side_effect=AssertionError("unexpected price request")):
            return scm.settle_receipt_target(self.repo, self.cohort, self.c.bound(self.cohort), as_of=self.c.as_of,
                                             authenticated_custody=custody)

    def followup(self, custody):
        with self.c.consumer_transport(), \
                mock.patch.object(owner, "fetch_bytes", side_effect=AssertionError("unexpected price request")):
            return scm.receipt_followup(self.repo, self.c.as_of, [self.c.publication], authenticated_custody=custody)

    def test_the_new_readers_verify_to_matured_and_rerun_reads_again(self):
        custody = self.custody()
        row = self.settle(custody)
        self.assertEqual((row["status"], row["storage_status"]), ("MATURED", "CREATED"))
        urls = [r["url"] for r in self.opener.requests]
        self.assertEqual(sorted(urls), sorted(custody.api.url(p) for p in self.routes))
        self.assertEqual({r["method"] for r in self.opener.requests}, {"GET"})
        self.assertEqual(custody.counts(), {"custody_verified": 1, "no_receipt": 0, "deferred": 0, "errors": {},
                                            "reads": 6, "max_reads": 20, "refused_over_budget": 0})
        again = self.settle(custody)
        self.assertEqual((again["status"], again["storage_status"]), ("MATURED", "DUPLICATE_NOOP"))
        self.assertEqual(custody.counts()["reads"], 9)
        reread = [r["url"] for r in self.opener.requests[6:]]
        self.assertEqual(sorted(reread), sorted(custody.api.url(p) for p in self.routes
                         if p.startswith("issues/")))  # fresh listing and exact comment bodies
        next_run = self.custody()
        fresh = self.settle(next_run)
        self.assertEqual((fresh["status"], fresh["storage_status"]), ("MATURED", "DUPLICATE_NOOP"))
        self.assertEqual(next_run.counts()["reads"], 6)  # no cache across invocations

    def test_an_exhausted_budget_defers_each_target_explicitly(self):
        custody = self.custody(max_reads=3)
        row = self.settle(custody)
        self.assertEqual((row["status"], row["reason"]),
                         ("PENDING_ORIGINAL_SOURCE_ADMISSION", "ORACLE_CUSTODY_API_BUDGET_EXHAUSTED"))
        self.assertFalse(self.c.outcome_path(self.cohort).exists())
        self.assertEqual(custody.counts()["deferred"], 1)
        rows = self.followup(self.custody(max_reads=1))
        self.assertEqual(len(rows), 3)
        self.assertEqual({(r["status"], r.get("reason")) for r in rows},
                         {("PENDING_ORIGINAL_SOURCE_ADMISSION", "ORACLE_CUSTODY_API_BUDGET_EXHAUSTED")})

    def test_counts_distinguish_verified_no_receipt_and_deferred(self):
        custody = self.custody(max_reads=20)
        rows = self.followup(custody)
        self.assertEqual(sorted(r["status"] for r in rows),
                         ["MATURED", "PENDING_ORIGINAL_SOURCE_ADMISSION", "PENDING_ORIGINAL_SOURCE_ADMISSION"])
        self.assertEqual(custody.counts(), {"custody_verified": 1, "no_receipt": 2, "deferred": 0, "errors": {},
                                            "reads": 8, "max_reads": 20, "refused_over_budget": 0})
        tight = self.custody(max_reads=1)
        self.followup(tight)
        self.assertEqual(tight.counts(), {"custody_verified": 0, "no_receipt": 0, "deferred": 3, "errors": {},
                                          "reads": 1, "max_reads": 1, "refused_over_budget": 3})
        line = tight.summary()
        self.assertTrue(line.startswith("ORACLE_CUSTODY_COUNTS "))
        self.assertEqual(json.loads(line.split(" ", 1)[1]), tight.counts())

    def test_a_snapshot_refusal_is_a_typed_reason_per_target_with_no_reads(self):
        custody = self.custody(event=self.head_a)
        self.assertIsNone(custody.api)
        rows = self.followup(custody)
        self.assertEqual({r.get("reason") for r in rows}, {"ORACLE_CUSTODY_SNAPSHOT_EVENT_DRIFT"})
        self.assertEqual(self.opener.requests, [])
        self.assertEqual(custody.counts(), {"custody_verified": 0, "no_receipt": 0, "deferred": 0,
                                            "errors": {"ORACLE_CUSTODY_SNAPSHOT_EVENT_DRIFT": 3},
                                            "reads": 0, "max_reads": 0, "refused_over_budget": 0})

    def test_a_worktree_edit_after_the_pin_never_settles(self):
        custody = self.custody()
        raw = self.repo / cr.raw_path(self.binding["target_key"], "BTCUSDT")
        raw.write_bytes(raw.read_bytes().replace(b"125.5", b"999.9"))
        row = self.settle(custody)
        self.assertEqual(row["status"], "PENDING_ORIGINAL_SOURCE_ADMISSION")
        self.assertFalse(self.c.outcome_path(self.cohort).exists())


class BoundaryTests(unittest.TestCase):
    def test_reachable_only_by_explicit_injection(self):
        text = SOURCE.read_text()
        for forbidden in ("environ.get", "environ[", "getenv", "argparse", "sys.argv", "fetch_bytes", "socket",
                          "http.client", "Authorization", "Cookie"):
            self.assertNotIn(forbidden, text)
        self.assertEqual(text.count("environ"), 1)                    # the inherited GIT_* overrides are dropped
        for existing in ("scripts/oracle/settlement_producer_v1.py", "scripts/oracle/custody_receipt_v1.py",
                         "scripts/learning/strategic_compass_outcomes.py",
                         "scripts/learning/forecast_settlement_price_owner.py"):
            source = (ROOT / existing).read_text()
            for module in NEW_MODULES:
                if (existing, module) == ("scripts/learning/strategic_compass_outcomes.py", "custody_readers_v1"):
                    # R4 native entrypoint (Chief #2479/7815265184): exactly one lazy import, only inside
                    # _native_cli_custody, reached only with CN_ORACLE_RECEIPT_FOLLOWUP exactly "1" in the
                    # exact job (default-off no-import proof: test_native_cli_custody_v1).
                    lazy = "        from scripts.oracle.custody_readers_v1 import consumer_custody"
                    self.assertEqual([line for line in source.splitlines() if module in line], [lazy], existing)
                    self.assertIn(lazy.strip(), inspect.getsource(scm._native_cli_custody))
                    continue
                self.assertNotIn(module, source, existing)
        # The R2/R3 caller (Chief #2479/7814720341) is imported by the producer CLI only lazily, under the switch.
        producer = (ROOT / "scripts/oracle/settlement_producer_v1.py").read_text().splitlines()
        self.assertEqual([line for line in producer if "import" in line and "production_runner_v1" in line],
                         ["        from scripts.oracle.production_runner_v1 import run"])

    def test_every_new_custody_code_is_recorded_by_the_existing_consumer(self):
        for code in ("ORACLE_CUSTODY_API_BUDGET_EXHAUSTED", "ORACLE_CUSTODY_API_RESPONSE_INVALID",
                     "ORACLE_CUSTODY_SNAPSHOT_EVENT_DRIFT", "ORACLE_CUSTODY_SNAPSHOT_NOT_MAIN",
                     "ORACLE_CUSTODY_SNAPSHOT_PATH_INVALID"):
            self.assertIn(code, cr.ERROR_CODES)
            self.assertEqual(str(cr.CustodyError(code)), code)


class DefaultOffWithAdaptersTests(unittest.TestCase):
    """The default-off child of test_default_off_v1, with the three adapter modules imported too."""

    def test_importing_the_adapters_changes_no_existing_output(self):
        base = Path(tempfile.mkdtemp(prefix="oracle-default-off-adapters-"))
        self.addCleanup(shutil.rmtree, base, True)
        before_state = syn.production_state()
        inputs = off.build_inputs(base)
        flags = {flag: "0" for flag in off.FLAGS}
        before = off.run_child(ROOT, "before", inputs, base, flags)
        marker = "    import scripts.oracle.settlement_producer_v1  # noqa: F401\n"
        self.assertIn(marker, off.CHILD)
        extra = "".join(f"    import scripts.oracle.{name}  # noqa: F401\n" for name in NEW_MODULES)
        extra += f"    assert all('scripts.oracle.' + n in sys.modules for n in {NEW_MODULES!r})\n"
        with mock.patch.object(off, "CHILD", off.CHILD.replace(marker, marker + extra)):
            after = off.run_child(ROOT, "after", inputs, base, flags)
        self.assertEqual(before["blocked"], [])
        self.assertEqual(before, after)
        self.assertEqual(syn.production_state(), before_state)

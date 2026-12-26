"""Real capped custody verifier, synthetic native endpoints; no network or market writes."""
from collections import Counter
import copy
import unittest
from pathlib import Path

from scripts.oracle import custody_receipt_v1 as cr
from scripts.oracle import custody_readers_v1 as rd
from tests.oracle.test_custody_receipt_v1 import (
    World, PRICES, RUN_ID, RECEIPT_ID, REPO, HEAD, SNAPSHOT_SHA, EXPECTED, AS_OF,
    blob, sha, bot_comment, make_evidence, OfflineCase,
)
from scripts.data_ping.truth_integrity import GitHubObject
import json

INDEX = "issues/722/comments?per_page=100&page=1"


class Response:
    status = 200

    def __init__(self, url, row):
        self.url = url
        self.raw = json.dumps(row).encode()

    def geturl(self):
        return self.url

    def read(self, size):
        return self.raw[:size]

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False


class Stub:
    def __init__(self, routes):
        self.routes = routes
        self.calls = []
        self.url_prefix = None

    def open(self, request, *, timeout):
        assert self.url_prefix and request.full_url.startswith(self.url_prefix)
        assert request.get_method() == "GET" and request.data is None
        path = request.full_url.removeprefix(self.url_prefix)
        self.calls.append(path)
        return Response(request.full_url, self.routes[path])


def fixtures(n=72):
    worlds, routes, files, comments = [], {}, {}, []
    for i in range(n):
        asset = ("BTC", "ETH", "ETHBTC")[i % 3]
        w = World(asset)
        freeze = sha(f"synthetic-freeze-{i // 3}".encode())
        w.binding.update(freeze_sha256=freeze, machine_issue_number=39 + i // 3,
                         target_key=f"CN{39 + i // 3}-{freeze}-{asset}-14d")
        w.key = w.binding["target_key"]
        w.set_evidence(*make_evidence(w.binding, w.admission, PRICES[asset]))
        rid = RUN_ID + i
        w.fields["run_id"] = w.run["id"] = rid
        for job in w.jobs["jobs"]:
            job["run_id"] = rid
        cid = RECEIPT_ID + i
        comment = bot_comment(cid, 722, w.body(), w.posted)
        for key, value in w.api().routes.items():
            if (key not in (f"issues/comments/{RECEIPT_ID}", f"actions/runs/{RUN_ID}")
                    and not key.startswith(("issues/722/comments", f"actions/runs/{RUN_ID}/"))):
                routes[key] = value
        comments.append(comment)
        routes[f"issues/comments/{cid}"] = copy.deepcopy(comment)
        routes[f"actions/runs/{rid}"] = w.run
        routes[f"actions/runs/{rid}/attempts/1/jobs?per_page=100"] = w.jobs
        worlds.append(w)
        files.update(w.files)
    routes[INDEX] = comments

    def snapshot_read(path, commit):
        data = files[path]
        return GitHubObject(path=path, commit_sha=commit, raw=data, git_blob_sha=blob(data))

    snapshot = cr.ReaderSnapshot(REPO, SNAPSHOT_SHA, snapshot_read, lambda s, t: s == HEAD and t == SNAPSHOT_SHA)
    return [w.binding for w in worlds], routes, snapshot


def reader(routes, snapshot, cap=60):
    opener = Stub(routes)
    api = rd.CustodyReadApi(max_reads=cap, expected=EXPECTED, opener=opener)
    opener.url_prefix = api.url("")
    return rd.CountedCustody(cr.make_authenticated_custody(api, snapshot, EXPECTED), api=api), opener


def run_window(bindings, routes, snapshot, *, cap=60, cursor=None, prior=None):
    custody_reader, opener = reader(routes, snapshot, cap)
    if hasattr(rd, "read_custody_window"):
        def verified_prior(repo, *, queue_sha256, as_of):
            assert repo == Path(".") and as_of == AS_OF
            if prior is not None and prior["queue_sha256"] == queue_sha256:
                return prior
            return None

        value = rd.read_custody_window(Path("."), bindings, as_of=AS_OF, reader=custody_reader,
                                       cursor=cursor, verified_prior=verified_prior)
    else:
        # Red-first: the previous invocation retries the whole sorted queue.
        results = []
        for binding in sorted(bindings, key=lambda row: row["target_key"]):
            try:
                pins = custody_reader(Path("."), binding, as_of=AS_OF)
            except cr.CustodyError:
                continue
            results.append((binding["target_key"], ("VERIFIED" if pins else "NO_RECEIPT")))
        value = {"attempts": results, "cursor": None, "pass_complete": False,
                 "budget_deferred_target": None, "state": "LEGACY_REPLAY"}
    return value, custody_reader.counts(), Counter(opener.calls)


class TestCustodyWindow(OfflineCase):
    def test_exact_native_verifier_services_all_72_without_increasing_cap(self):
        bindings, routes, snapshot = fixtures()
        observed, reads, sizes, cursors = [], [], [], []
        cursor = prior = None
        for _ in range(8):
            result, counts, _ = run_window(bindings, routes, snapshot, cursor=cursor, prior=prior)
            reads.append(counts["reads"])
            sizes.append(len(result["attempts"]))
            observed.extend(key for key, status in result["attempts"] if status == "VERIFIED")
            assert counts["reads"] <= 60
            if result["pass_complete"]:
                break
            next_cursor = result["cursor"]
            cursors.append((next_cursor, result["budget_deferred_target"]))
            cursor, prior = next_cursor, result
        assert result["pass_complete"] and result["cursor"] is None
        assert observed == sorted(b["target_key"] for b in bindings)
        # Invocation-local metadata reuse can change window sizes. Require
        # complete forward coverage within the old read/window allowance, not
        # the previous cache implementation's exact number of requests.
        assert 1 <= len(sizes) <= 8 and all(size > 0 for size in sizes)
        assert sum(sizes) == len(bindings)
        assert sum(reads) <= 60 * 7 + 12
        for idx, (saved, deferred) in enumerate(cursors):
            boundary = sum(sizes[:idx + 1])
            assert saved["after_target_key"] == observed[boundary - 1]
            assert deferred == observed[boundary]

    def test_missing_receipt_is_not_a_verified_or_settled_outcome(self):
        bindings, routes, snapshot = fixtures(3)
        routes[INDEX].pop(0)
        result, _, _ = run_window(bindings, routes, snapshot)
        assert result["pass_complete"]
        assert dict(result["attempts"])[bindings[0]["target_key"]] == "NO_RECEIPT"
        assert set(dict(result["attempts"]).values()) == {"NO_RECEIPT", "VERIFIED"}

    def test_budget_partial_target_does_not_advance_cursor(self):
        bindings, routes, snapshot = fixtures(2)
        first, counts, _ = run_window(bindings, routes, snapshot, cap=1)
        assert first["state"] == "BLOCKED_BUDGET_NO_PROGRESS"
        assert first["cursor"] is None and not first["attempts"]
        assert counts["reads"] == 1 and counts["refused_over_budget"] == 1

    def test_dedup_and_changed_binding_fail_before_receipt_reads(self):
        bindings, routes, snapshot = fixtures(3)
        result, _, _ = run_window(bindings, routes, snapshot, cap=7)
        assert result["cursor"]
        changed = copy.deepcopy(bindings)
        changed[-1]["machine_issue_number"] += 1
        for bad, cursor in ((changed, result["cursor"]), (bindings + bindings[:1], None),
                            (bindings, {**result["cursor"], "after_target_key": bindings[0]["target_key"][:-3]})):
            custody_reader, opener = reader(routes, snapshot)
            with self.assertRaises(cr.CustodyError):
                rd.read_custody_window(Path("."), bad, as_of=AS_OF, reader=custody_reader, cursor=cursor)
            assert not opener.calls

    def test_invalid_prior_receipt_cannot_be_substituted_after_resume(self):
        bindings, routes, snapshot = fixtures(3)
        result, _, _ = run_window(bindings, routes, snapshot, cap=7)
        key = result["budget_deferred_target"]
        target = next(i for i, binding in enumerate(bindings) if key == binding["target_key"])
        path = f"issues/comments/{RECEIPT_ID + target}"
        routes[path]["body"] += "\n"  # fresh individual read differs from listing
        result, _, reads = run_window(list(reversed(bindings)), routes, snapshot, cursor=result["cursor"],
                                      prior=result)
        assert result["pass_complete"]
        assert dict(result["attempts"])[key] == "ORACLE_CUSTODY_COMMENT_READBACK_MISMATCH"
        assert reads[path] == 1  # fresh read despite preceding invocation

    def test_existing_queue_key_is_not_itself_a_trusted_boundary(self):
        bindings, routes, snapshot = fixtures(9)
        first, _, _ = run_window(bindings, routes, snapshot, cap=7)
        keys = sorted(b["target_key"] for b in bindings)
        jumped = dict(first["cursor"], after_target_key=keys[-2])
        custody_reader, opener = reader(routes, snapshot)
        with self.assertRaises(cr.CustodyError):
            rd.read_custody_window(Path("."), bindings, as_of=AS_OF, reader=custody_reader, cursor=jumped)
        self.assertEqual(opener.calls, [])

    def test_resume_rejects_mixed_boundaries_before_reads(self):
        bindings, routes, snapshot = fixtures(9)
        first, _, _ = run_window(bindings, routes, snapshot, cap=7)
        keys = sorted(b["target_key"] for b in bindings)
        cursor = first["cursor"]
        jumped = dict(cursor, after_target_key=keys[-2])
        for supplied, receipt in (
            (jumped, first), (cursor, None), (cursor, dict(first, state="PASS_INSPECTED")),
            (cursor, dict(first, cursor=dict(cursor, queue_sha256="0" * 64))),
            (cursor, dict(first, budget_deferred_target=keys[-1])),
            (cursor, dict(first, pass_complete=True)), (cursor, dict(first, queue_sha256="0" * 64)),
        ):
            custody_reader, opener = reader(routes, snapshot)
            with self.assertRaises(cr.CustodyError) as error:
                rd.read_custody_window(Path("."), bindings, as_of=AS_OF, reader=custody_reader, cursor=supplied,
                                       verified_prior=lambda repo, **kw: receipt)
            self.assertEqual(error.exception.code, "ORACLE_CUSTODY_ADMISSION_UNVERIFIED")
            self.assertEqual(opener.calls, [])

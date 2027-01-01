"""The prefetch and the read meter together: a tree that git already proved costs no REST reservation, every other tree costs
one, both caps hold, and the stage totals still add up. The real GitHub client and the real meter; offline: urlopen answers
from a synthetic history, and the fetch itself is replaced (test_s1_c1b_prefetch_v1 covers it)."""
import json
import sys
import unittest
import urllib.parse
from pathlib import Path
from unittest import mock

for _p in ("scripts/governance", "tests/governance"):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / _p))
import s1_tick_brief_v1 as B  # noqa: E402
import test_s1_brief_c1b_v1 as C  # noqa: E402

FIRST = 3                                                        # the previous brief, its run, one page of commits


class Answer:
    headers = {}

    def __init__(self, doc):
        self.doc = doc

    def read(self):
        return json.dumps(self.doc).encode()

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def history(n=12, direct=None):
    h = C.History()
    for i in range(n):
        h.commit("direct" if i == direct else f"data: {i}", code=("scripts",) if i == direct else ())
    return h


def proven(h, share):
    """What the fetch may return: the trees of every `share`-th key that was asked for (0: none)."""
    return lambda keys, *_: {k: tuple(h.trees[k].get(d) for d in B.T3_TREE_DIRS) for i, k in enumerate(keys) if share and i % share == 0}


class Meter(unittest.TestCase):
    def read(self, h, share=None, budget=B.MAX_API_CALLS, used=0, **kw):
        """One read_c1b: (its result, the meter's document, the tree reads that reached the network, the client)."""
        issue, run = C.previous(h.base)
        served, sent = C.Gh(h, issue, run), []

        def urlopen(req, timeout):
            url = urllib.parse.urlsplit(req.full_url)
            path = url.path.split(f"/repos/{B.REPO}/", 1)[1]
            sent.append(path)
            params = {k: int(v) if k == "per_page" else v for k, v in urllib.parse.parse_qsl(url.query)}
            return Answer(served.get(path, params))
        gh = B.GitHub("token", budget=budget)
        gh.calls = used
        meter = B.ReadBudgetTelemetry(gh)
        meter.mark("c1b")
        with mock.patch.object(B.urllib.request, "urlopen", urlopen):
            out = B.read_c1b(gh, h.main, [], C.NOW, trees=None if share is None else proven(h, share), read_meter=meter, **kw)
        doc = meter.finish(True)
        self.assertEqual(doc["reservation_delta"], gh.calls - used)
        self.assertEqual(doc["phase_reservations"], {"setup": 0, "c1b": gh.calls - used})
        self.assertEqual(len(sent), gh.calls - used - sum(doc["phase_over_cap"].values()))
        return out, doc, [p for p in sent if p.startswith("git/trees/")], gh

    def test_a_proven_tree_reserves_nothing_and_every_other_tree_one(self):
        for direct in (None, 7):
            h = history(direct=direct)
            want, plain, rest, _gh = self.read(h)
            self.assertEqual(plain["c1b_tree_cache_miss_lookups"], len(rest))
            lookups = plain["c1b_tree_cache_hit_lookups"] + len(rest)
            for share in (1, 2, 3, 0):
                with self.subTest(direct=direct, share=share):
                    got, doc, sent, gh = self.read(h, share)
                    self.assertEqual(got, want)
                    self.assertEqual(gh.calls, FIRST + len(sent))
                    self.assertEqual(len(sent), len(set(sent)))
                    self.assertEqual(doc["c1b_tree_cache_miss_lookups"], len(sent))
                    self.assertEqual(doc["c1b_tree_cache_hit_lookups"], lookups - len(sent))
                    self.assertTrue(set(sent) <= set(rest))
                    if share == 1:
                        self.assertEqual(sent, [])
                    elif share == 0:
                        self.assertEqual(sent, rest)
                    else:
                        self.assertTrue(0 < len(sent) < len(rest))

    def test_the_c1b_share_holds(self):
        h = history(40)
        for share in (None, 0, 3, 1):
            with self.subTest(share=share):
                out, doc, sent, gh = self.read(h, share, max_calls=8)
                self.assertLessEqual(gh.calls, 8)
                self.assertEqual(gh.calls, FIRST + len(sent))
                self.assertEqual(doc["phase_over_cap"], {"setup": 0, "c1b": 0})
                self.assertEqual(out["open"] is None, share == 1)
                if share != 1:
                    self.assertEqual((gh.calls, out["open"]["reason"]), (8, "C1b:budget"))

    def test_the_cap_of_the_whole_build_holds(self):
        h = history(40)
        used = B.MAX_API_CALLS - 5
        for share in (None, 0, 3, 1):
            with self.subTest(share=share):
                out, doc, _sent, gh = self.read(h, share, used=used)
                stopped = share != 1
                self.assertEqual((out["complete"], out["stop"]), (not stopped, "api_budget" if stopped else None))
                self.assertEqual(doc["phase_over_cap"], {"setup": 0, "c1b": int(stopped)})
                self.assertEqual(gh.calls, B.MAX_API_CALLS + 1 if stopped else used + FIRST)


class Wiring(unittest.TestCase):
    """collect(): who may use the fetch, with which token, and what it does to the totals of every stage."""

    def collect(self, share, own=True, repo=B.REPO):
        replay = C.TB.CollectReplay("test_replay_builds_a_complete_brief_from_this_checkout")
        real, docs, fetch, kept = B.collect, [], mock.Mock(), {}

        def mutate(fake):
            h = history(9)
            row, old = h.rows[0], h.rows[0]["sha"]
            row["sha"], h.trees[fake.main] = fake.main, h.trees[old]
            served, plain = C.Gh(h, *C.previous(h.base)), fake.get
            fetch.side_effect = proven(h, share)
            fake.token, fake.repo, fake.budget = "job-token", repo, B.MAX_API_CALLS
            kept.update(fake=fake, served=served)
            if own:
                fake.__class__ = type("Own", (fake.__class__, B.GitHub), {})

            def get(path, params=None):
                if path in ("issues", "commits", "actions/runs/554") or path.startswith("git/trees/"):
                    fake.calls += 1
                    return served.get(path, params)
                return plain(path, params)
            fake.get = get

        def metered(gh, *a, **k):
            meter = B.ReadBudgetTelemetry(gh)
            snap = real(gh, *a, **k, read_meter=meter)
            docs.append(meter.finish(True))
            return snap
        with mock.patch.object(B, "collect", metered), mock.patch.object(B, "prefetched_trees", fetch):
            snap, fake, _seen = replay.run_collect(mutate)
        snap["timing"], snap["ledger_read_at"] = {}, None
        self.assertEqual(docs[0]["reservation_delta"], fake.calls)
        self.assertEqual(sum(docs[0]["phase_reservations"].values()), fake.calls)
        self.assertEqual(docs[0]["c1b_tree_cache_miss_lookups"], kept["served"].tree_reads())
        self.assertGreaterEqual(docs[0]["c1b_tree_cache_hit_lookups"] + kept["served"].tree_reads(), 10)
        return snap, docs[0], kept["served"].tree_reads(), fetch

    def test_only_the_c1b_stage_gets_cheaper(self):
        want, before, rest, _fetch = self.collect(0)
        self.assertEqual(rest, 10)
        self.assertTrue(want["c1b"]["complete"])
        for share, left in ((1, 0), (2, 5)):
            with self.subTest(share=share):
                got, after, reads, fetch = self.collect(share)
                self.assertEqual((got, reads), (want, left))
                less = {k: v - after["phase_reservations"][k] for k, v in before["phase_reservations"].items()}
                self.assertEqual({k: v for k, v in less.items() if v}, {"c1b": rest - left})
                self.assertEqual([c.args[1] for c in fetch.call_args_list], ["job-token"])

    def test_another_client_or_repository_never_fetches(self):
        want, _doc, rest, _fetch = self.collect(0)
        for kw in ({"own": False}, {"repo": "someone/else"}):
            with self.subTest(kw):
                got, _doc, reads, fetch = self.collect(1, **kw)
                fetch.assert_not_called()
                self.assertEqual((got["c1b"], reads), (want["c1b"], rest))


if __name__ == "__main__":
    unittest.main()

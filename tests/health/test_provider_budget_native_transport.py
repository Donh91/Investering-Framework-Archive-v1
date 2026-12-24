from __future__ import annotations

import copy
import json
import sys
import unittest
from unittest.mock import patch
from scripts.health import provider_budget_capture_binding as bind
from scripts.health import provider_budget_native_transport as transport
from scripts.health import provider_budget_scope_final as scope
from scripts.health import provider_budget_status as budget
from tests.health.test_provider_budget_scope_final import make
from tests.health.test_provider_budget_capture_binding import with_zip, NOW

A = "a" * 40
B = "b" * 40
C = "c" * 40
PINS = {"workflow": "same"}


def response(data):
    return 0, json.dumps(data).encode()


class NativeTransportTests(unittest.TestCase):
    def test_collection_exact_and_changed_or_partial(self):
        rows = [{"id": i} for i in range(101)]
        outputs = iter([response({"total_count": 101, "artifacts": rows[:100]}),
                        response({"total_count": 101, "artifacts": rows[100:]})])
        native = transport.Native(lambda *a, **k: next(outputs))
        self.assertEqual(native.collection("actions/runs/1/artifacts", "artifacts")["total_count"], 101)
        for last in ({ "total_count": 102, "artifacts": rows[100:]},
                     { "total_count": 101, "artifacts": []},
                     { "total_count": 101, "artifacts": rows[:1]}):
            outputs = iter([response({"total_count": 101, "artifacts": rows[:100]}), response(last)])
            native = transport.Native(lambda *a, **k: next(outputs))
            with self.assertRaises(ValueError):
                native.collection("actions/runs/1/artifacts", "artifacts")

    def test_compare_complete_pages_and_malformed_ancestry(self):
        rows = [{"sha": f"{i:040x}"} for i in range(100)] + [{"sha": B}]
        base = {"status": "ahead", "ahead_by": 101, "total_commits": 101,
                "base_commit": {"sha": A}, "merge_base_commit": {"sha": A}}
        outputs = iter([response(dict(base, commits=rows[:100])), response(dict(base, commits=rows[100:]))])
        native = transport.Native(lambda *a, **k: next(outputs))
        self.assertEqual(len(native.compare(A, B)["commits"]), 101)
        outputs = iter([response(dict(base, commits=rows[:100])), response(dict(base, commits=[]))])
        with self.assertRaises(ValueError):
            transport.Native(lambda *a, **k: next(outputs)).compare(A, B)

    def test_bounded_subprocess_and_native_path(self):
        rc, data = transport.bounded_command([sys.executable, "-c", "print('x')"], limit=4, timeout=5)
        self.assertEqual((rc, data), (0, b"x\n"))
        with self.assertRaises(ValueError):
            transport.bounded_command([sys.executable, "-c", "print('x'*100)"], limit=4, timeout=5)
        with self.assertRaises(ValueError):
            transport.bounded_command([sys.executable, "-c", "import time;time.sleep(2)"], limit=4, timeout=.1)
        fake = transport.Native(lambda *a, **k: self.fail("unexpected native call"))
        for endpoint in ("https://cfgi.io/api", "repos/other/repo/actions/runs/1", "repos/" + bind.REPO_NAME + "/../secret"):
            with self.assertRaises(ValueError):
                fake.raw(endpoint)

    def test_native_legacy_original_zip_path(self):
        for slow, want in ((True, "HOLD_SAME_ATTEMPT_SCOPE_PROOF_CONFLICT"), (False, "NOOP_LEGACY_SAME_ATTEMPT")):
            md, entries, ev, _ = make(slow)
            clone, raw = with_zip(md, entries)
            evidence = dict(artifact_raw=raw, **ev, **clone)
            new = scope.materialize_final(now=NOW, **evidence)
            old_rec = bind.parse(dict(entries)[bind.RECEIPT])
            old = budget.build(old_rec, "gh-" + str(md["expected_run"]), now=NOW)
            legacy = dict(artifact_raw=raw, **clone)
            proof = bind.qualify_legacy_order_native(previous=old, **legacy)
            self.assertTrue(proof["actions_zip_body_attested"])
            self.assertEqual(scope.latest_action_final(new, old, source_evidence=evidence, legacy_source=legacy), want)
            with self.assertRaises(ValueError):
                bind.qualify_legacy_order_native(previous=old, **dict(legacy, artifact_raw=raw+b"x"))

    def test_event_attempt_missing_refuses(self):
        with self.assertRaises(ValueError):
            transport.selection(None, "workflow_run", {"workflow_run": {"id": 5}}, NOW)


class FakeGit:
    def __init__(self, mains, push_codes=(), ancestors=(), bad_read=False):
        self.mains = iter(mains); self.push_codes = iter(push_codes); self.ancestors = iter(ancestors)
        self.pushes = []; self.checkouts = []; self.body = None; self.bad_read = bad_read

    def main(self):
        return next(self.mains)

    def code_pins(self, sha):
        return PINS

    def get(self, *args, **kw):
        if args[:2] == ("checkout", "--detach"):
            self.checkouts.append(args[2])
        return b""

    def command(self, argv, **kw):
        if argv[:2] == ["git", "push"]:
            self.pushes.append(argv)
            return next(self.push_codes), b""
        if argv[:3] == ["git", "merge-base", "--is-ancestor"]:
            return next(self.ancestors), b""
        raise AssertionError(argv[0])

    def blob_at(self, remote, path):
        return b"wrong" if self.bad_read else self.body


class PublicationTransportTests(unittest.TestCase):
    def fixture(self, mains, push_codes, ancestors, bad_read=False):
        git = FakeGit(mains, push_codes, ancestors, bad_read)
        prepared, staged, outputs = [], [], []
        def prepare(native, git, main, event_name, event, run_id, attempt, manual, now):
            prepared.append(main)
            return {"write_candidate": True, "action": "WRITE_NEWER_BOUND", "main": main}, {"main": main}
        def stage(g, packet, run_id, attempt):
            staged.append(packet["main"]); g.body = packet["main"].encode()
            return "dated.json", g.body, "d"*40
        return git, prepared, staged, outputs, prepare, stage

    def test_remote_moves_after_stage_recomputes_before_first_push(self):
        g, prep, staged, output, fn, stage = self.fixture([A,A,B,B,B,B,C], [0], [0])
        with patch.object(transport,"prepare_current",side_effect=fn):
            transport.publish(None,g,PINS,"workflow_run",{},1,1,None,stage=stage,output=output.append)
        self.assertEqual(prep,[A,B]); self.assertEqual(staged,[A,B]); self.assertEqual(len(g.pushes),1)
        self.assertEqual(output[0]["main"], B)
        self.assertEqual(g.pushes[0],["git","push","origin","HEAD:main"])

    def test_failed_nonforce_push_after_move_recomputes_second_attempt(self):
        g, prep, staged, output, fn, stage = self.fixture([A,A,A,B,B,B,B,C], [1,0], [1,0])
        with patch.object(transport,"prepare_current",side_effect=fn):
            transport.publish(None,g,PINS,"workflow_run",{},1,1,None,stage=stage,output=output.append)
        self.assertEqual(prep,[A,B]); self.assertEqual(staged,[A,B]); self.assertEqual(len(g.pushes),2)
        self.assertEqual(output[0]["main"],B)

    def test_readback_mismatch_or_ambiguous_push_stops(self):
        g, prep, staged, output, fn, stage = self.fixture([A,A,A,C], [0], [0], True)
        with patch.object(transport,"prepare_current",side_effect=fn), self.assertRaises(ValueError):
            transport.publish(None,g,PINS,"workflow_run",{},1,1,None,stage=stage,output=output.append)
        self.assertEqual(output, [])
        g, prep, staged, output, fn, stage = self.fixture([A,A,A,A], [1], [1])
        with patch.object(transport,"prepare_current",side_effect=fn), self.assertRaises(ValueError):
            transport.publish(None,g,PINS,"workflow_run",{},1,1,None,stage=stage,output=output.append)
        self.assertEqual(len(g.pushes),1)
        self.assertEqual(prep,[A])

    def test_noop_preserves_and_hold_does_not_stage(self):
        for action in ("NOOP_IDENTICAL_ATTEMPT","HOLD_SAME_ATTEMPT_SCOPE_PROOF_CONFLICT"):
            g = FakeGit([A,A]); out=[]
            with patch.object(transport,"prepare_current",return_value=({"write_candidate":False,"action":action},{})):
                if action.startswith("HOLD"):
                    with self.assertRaises(ValueError):
                        transport.publish(None,g,PINS,"workflow_run",{},1,1,None,stage=lambda *a:self.fail("stage"),output=out.append)
                else:
                    transport.publish(None,g,PINS,"workflow_run",{},1,1,None,stage=lambda *a:self.fail("stage"),output=out.append)
            self.assertEqual(out,[{"write_candidate":False,"action":action}]);self.assertEqual(g.pushes,[])


if __name__ == "__main__":
    unittest.main()

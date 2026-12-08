"""S1 pin re-chain helper (scripts/governance/s1_pin_rechain_v1.py): offline, values only, fail closed.

The fixture repositories are throwaway `git init` directories under a TemporaryDirectory. `git add -A`, `git write-tree`
and (for the --base and rollback proofs) `git commit` run only there, to obtain git's own hashes and refs. Nothing touches
this repository's .git, and there is no push or network access.
"""
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "governance"))
import s1_pin_rechain_v1 as P  # noqa: E402

PINS = ("AGENTS.md", ".github", ".github/workflows/vault-recovery-attest.yml", "scripts/governance", "00_FMOS/S1/OPERATING_MANIFEST.json")
FILES = {
    "AGENTS.md": b"# agents\n",
    ".github/workflows/vault-recovery-attest.yml": b"name: attest\n",
    ".github/workflows/gate.yml": b"name: gate\n",
    "scripts/governance/x.py": b"print('x')\n",
    "scripts/governance/a.b": b"dot\n",
    "scripts/governance/a-b": b"dash\n",
    "scripts/governance/a/c.py": b"nested\n",          # git orders the tree "a" as "a/": after "a-b" and "a.b"
    "scripts/governance/a0": b"zero\n",
    "scripts/governance/sub/deep/y.py": b"y\n",
    "00_FMOS/S1/OPERATING_MANIFEST.json": b"{\"chat_task\": \"OBSERVER\"}\n",
    "00_FMOS/S1/TICK.md": b"tick\n",
    "00_FMOS/S1/ACTION_LOOP.md": b"loop\n",
    "00_FMOS/S1/BOOTSTRAP.txt": b"legacy bootstrap\n",
    "00_FMOS/S1/STEWARD_STATES.md": b"rubric\n",
    "00_FMOS/S1_DECISIONS/README.md": b"decisions\n",
    "unpinned/data.csv": b"a,b\n",
}


def git(root, *args):
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, check=True).stdout.decode().strip()


def git_hashes(root):
    """Git's own hashes of every pin path, as the next commit would record them (fixture repository only)."""
    git(root, "add", "-A")
    tree = git(root, "write-tree")
    return {p: git(root, "rev-parse", f"{tree}:{p}") for p in PINS}


def run(root, *args):
    out = io.StringIO()
    code = P.main(["--root", str(root), *args], out=out)
    return code, out.getvalue()


class Fixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name, "repo")
        self.root.mkdir()
        git(self.root, "init", "-q")
        for path, data in FILES.items():
            full = self.root / path
            full.parent.mkdir(parents=True, exist_ok=True)
            full.write_bytes(data)
        (self.root / "scripts/governance/x.py").chmod(0o755)
        os.symlink("x.py", self.root / "scripts/governance/link")
        self.write_docs(git_hashes(self.root))

    def tearDown(self):
        self.tmp.cleanup()

    def blob(self, path):
        return P.blob_sha((self.root / path).read_bytes())

    def write_docs(self, pins, chat_task="OBSERVER"):
        switch = {"contract": "S1_REVIEWED_MERGE_LANE_v1", "state": "ON", "steward_state": "ON", "clears_halt": None,
                  "max_merges_per_tick": 3, "pins": dict(pins)}
        switch_text = json.dumps(switch, indent=2) + "\n"
        (self.root / P.SWITCH_PATH).write_text(switch_text, encoding="utf-8")
        contract = {"contract": "S1_RUNTIME_CONTRACT_v1", "bootstrap_path": "00_FMOS/S1/BOOTSTRAP.txt",
                    "action_loop_path": "00_FMOS/S1/ACTION_LOOP.md", "action_loop_blob": self.blob("00_FMOS/S1/ACTION_LOOP.md"),
                    "tick_path": "00_FMOS/S1/TICK.md", "tick_blob": self.blob("00_FMOS/S1/TICK.md"),
                    "lane_switch_path": P.SWITCH_PATH, "lane_switch_blob": P.blob_sha(switch_text.encode()),
                    "rubric_blobs": {p: self.blob(p) for p in ("00_FMOS/S1/STEWARD_STATES.md", "00_FMOS/S1/OPERATING_MANIFEST.json")},
                    "decisions_blobs": {"00_FMOS/S1_DECISIONS/README.md": self.blob("00_FMOS/S1_DECISIONS/README.md")},
                    "chat_task": chat_task, "legacy_bootstrap_blob": self.blob("00_FMOS/S1/BOOTSTRAP.txt")}
        (self.root / P.CONTRACT_PATH).write_text(json.dumps(contract, indent=2) + "\n", encoding="utf-8")

    def docs(self):
        return ((self.root / P.SWITCH_PATH).read_bytes(), (self.root / P.CONTRACT_PATH).read_bytes())


class HashingTest(Fixture):
    def test_worktree_hash_equals_git_for_trees_blobs_modes_symlinks_and_sort_order(self):
        expected = git_hashes(self.root)
        for path in PINS:
            with self.subTest(path=path):
                self.assertEqual(P.worktree_sha(self.root, path), expected[path])

    def test_bytecode_is_never_hashed(self):
        expected = git_hashes(self.root)
        cache = self.root / "scripts/governance/__pycache__"
        cache.mkdir()
        (cache / "x.cpython-312.pyc").write_bytes(b"\0bytecode")
        (self.root / "scripts/governance/sub/z.pyc").write_bytes(b"\0bytecode")
        self.assertEqual(P.worktree_sha(self.root, "scripts/governance"), expected["scripts/governance"])
        code, out = run(self.root)
        self.assertEqual(code, P.OK, out)
        self.assertNotIn("__pycache__", out)

    def test_missing_pin_path_fails_closed(self):
        with self.assertRaises(P.RechainError):
            P.worktree_sha(self.root, "07_PROMPTS_AND_AGENTS")

    def test_unmerged_paths_fail_closed(self):
        real = P._git

        def fake(root, *args):
            if "--unmerged" in args:
                return b"100644 " + b"a" * 40 + b" 2\tscripts/governance/x.py\0"
            return real(root, *args)

        with mock.patch.object(P, "_git", fake):
            code, out = run(self.root)
        self.assertEqual(code, P.ERROR)
        self.assertIn("reason=unmerged_paths:", out)


class RechainTest(Fixture):
    def test_consistent_fixture_is_ok(self):
        code, out = run(self.root)
        self.assertEqual(code, P.OK, out)
        self.assertIn("result=OK pins_changed=0 contract_changed=0 runtime_mismatch=0", out)

    def test_check_reports_and_write_changes_only_the_two_values(self):
        (self.root / "scripts/governance/x.py").write_bytes(b"print('changed')\n")
        before_switch, before_contract = self.docs()
        code, out = run(self.root)
        self.assertEqual(code, P.RECHAIN_NEEDED, out)
        self.assertEqual(self.docs(), (before_switch, before_contract), "check never writes")
        self.assertEqual([line.split()[0:2] for line in out.splitlines()[:-1]],
                         [["pin", "scripts/governance"], ["contract", "lane_switch_blob"]])

        code, out = run(self.root, "--write")
        self.assertEqual(code, P.OK, out)
        self.assertIn("result=RECHAINED pins_changed=1 contract_changed=1", out)
        after_switch, after_contract = self.docs()
        changed = [(a, b) for a, b in zip(before_switch.splitlines(), after_switch.splitlines()) if a != b]
        self.assertEqual(len(before_switch.splitlines()), len(after_switch.splitlines()))
        self.assertEqual([a.split(b":")[0].strip() for a, _b in changed], [b'"scripts/governance"'])
        changed = [(a, b) for a, b in zip(before_contract.splitlines(), after_contract.splitlines()) if a != b]
        self.assertEqual([a.split(b":")[0].strip() for a, _b in changed], [b'"lane_switch_blob"'])

        new_switch, new_contract = json.loads(after_switch), json.loads(after_contract)
        self.assertEqual(new_switch["pins"]["scripts/governance"], git_hashes(self.root)["scripts/governance"])
        self.assertEqual(new_contract["lane_switch_blob"], P.blob_sha(after_switch))
        old_switch, old_contract = json.loads(before_switch), json.loads(before_contract)
        self.assertEqual({k: v for k, v in new_switch.items() if k != "pins"}, {k: v for k, v in old_switch.items() if k != "pins"})
        self.assertEqual({k: v for k, v in new_contract.items() if k != "lane_switch_blob"},
                         {k: v for k, v in old_contract.items() if k != "lane_switch_blob"})

        self.assertEqual(run(self.root)[0], P.OK)
        code, out = run(self.root, "--write")
        self.assertEqual((code, self.docs()), (P.OK, (after_switch, after_contract)), "a second --write is a no-op")

    def test_untracked_file_is_included_and_printed(self):
        git_hashes(self.root)                                    # everything so far is staged (tracked)
        (self.root / "scripts/governance/new_tool.py").write_bytes(b"new\n")
        code, out = run(self.root, "--write")
        self.assertEqual(code, P.OK, out)
        self.assertIn("untracked_included scripts/governance/new_tool.py", out)
        self.assertEqual(json.loads(self.docs()[0])["pins"]["scripts/governance"], git_hashes(self.root)["scripts/governance"])

    def test_deleted_tracked_file_is_dropped_like_git_add_all(self):
        git_hashes(self.root)
        (self.root / "scripts/governance/a0").unlink()
        self.assertEqual(run(self.root, "--write")[0], P.OK)
        self.assertEqual(json.loads(self.docs()[0])["pins"]["scripts/governance"], git_hashes(self.root)["scripts/governance"])


class RuntimeBoundaryTest(Fixture):
    """Runtime blobs are S1 runtime releases (ChatGPT/S1): the helper reports them and never writes."""

    def assert_refused(self, label):
        (self.root / "scripts/governance/x.py").write_bytes(b"also a lane change\n")
        before = self.docs()
        code, out = run(self.root, "--write")
        self.assertEqual(code, P.RUNTIME_RELEASE_REQUIRED, out)
        self.assertIn(f"runtime_release_required {label}", out)
        self.assertEqual(self.docs(), before, "nothing is written when a runtime release is required")

    def test_tick_change_refuses_write(self):
        (self.root / "00_FMOS/S1/TICK.md").write_bytes(b"tick v2\n")
        self.assert_refused("tick_blob")

    def test_action_loop_change_refuses_write(self):
        (self.root / "00_FMOS/S1/ACTION_LOOP.md").write_bytes(b"loop v2\n")
        self.assert_refused("action_loop_blob")

    def test_rubric_change_refuses_write_even_when_also_a_lane_pin(self):
        (self.root / "00_FMOS/S1/OPERATING_MANIFEST.json").write_bytes(b"{\"chat_task\": \"OBSERVER\", \"x\": 1}\n")
        self.assert_refused("rubric_blobs[00_FMOS/S1/OPERATING_MANIFEST.json]")

    def test_decisions_change_refuses_write(self):
        (self.root / "00_FMOS/S1_DECISIONS/README.md").write_bytes(b"decisions v2\n")
        self.assert_refused("decisions_blobs[00_FMOS/S1_DECISIONS/README.md]")

    def test_legacy_bootstrap_change_refuses_write(self):
        (self.root / "00_FMOS/S1/BOOTSTRAP.txt").write_bytes(b"edited\n")
        self.assert_refused("legacy_bootstrap_blob")

    def test_non_observer_contract_needs_bootstrap_3b_and_refuses(self):
        self.write_docs(git_hashes(self.root), chat_task="DIRECT")
        self.assert_refused("bootstrap_3b")


class FailClosedTest(Fixture):
    def edit_contract(self, **changes):
        doc = json.loads(self.docs()[1])
        doc.update(changes)
        (self.root / P.CONTRACT_PATH).write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")

    def test_redirected_lane_switch_path(self):
        self.edit_contract(lane_switch_path="00_FMOS/S1/OTHER.json")
        code, out = run(self.root, "--write")
        self.assertEqual(code, P.ERROR)
        self.assertIn("lane_switch_path_not_canonical", out)

    def test_duplicate_json_key(self):
        text = self.docs()[0].decode().replace('"state": "ON",', '"state": "ON",\n  "state": "OFF",', 1)
        (self.root / P.SWITCH_PATH).write_text(text, encoding="utf-8")
        self.assertEqual(run(self.root)[0], P.ERROR)

    def test_malformed_pin_value(self):
        doc = json.loads(self.docs()[0])
        doc["pins"]["AGENTS.md"] = "not-a-sha"
        (self.root / P.SWITCH_PATH).write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
        self.assertEqual(run(self.root, "--write")[0], P.ERROR)

    def test_write_with_ref_is_rejected(self):
        with self.assertRaises(SystemExit):
            run(self.root, "--write", "--ref", "HEAD")

    def test_git_calls_are_read_only(self):
        for verb in ("commit", "push", "add", "write-tree", "update-index", "config", "checkout"):
            with self.subTest(verb=verb), self.assertRaises(P.RechainError):
                P._git(self.root, verb)
        source = (ROOT / "scripts/governance/s1_pin_rechain_v1.py").read_text(encoding="utf-8")
        self.assertEqual(source.count("subprocess.run("), 1)
        for token in ("urllib", "http.client", "requests", "socket", "os.environ", "GITHUB_TOKEN", "GH_TOKEN", "api.github.com"):
            self.assertNotIn(token, source)


class DeltaTest(unittest.TestCase):
    SWITCH = {"contract": "S1_REVIEWED_MERGE_LANE_v1", "state": "ON", "pins": {"AGENTS.md": "a" * 40, ".github": "b" * 40}}
    CONTRACT = {"contract": "S1_RUNTIME_CONTRACT_v1", "lane_switch_blob": "c" * 40, "tick_blob": "d" * 40}

    def delta(self, switch=None, contract=None):
        enc = lambda d: (json.dumps(d, indent=2) + "\n").encode()
        return P.rechain_only_delta(enc(self.SWITCH), enc(self.CONTRACT), enc(switch or self.SWITCH), enc(contract or self.CONTRACT))

    def test_values_only_is_rechain_only(self):
        self.assertEqual(self.delta(dict(self.SWITCH, pins={"AGENTS.md": "e" * 40, ".github": "f" * 40}),
                                    dict(self.CONTRACT, lane_switch_blob="9" * 40)), [])

    def test_any_other_change_is_named(self):
        self.assertEqual(self.delta(dict(self.SWITCH, state="OFF")), [f"{P.SWITCH_PATH}:state"])
        self.assertEqual(self.delta(dict(self.SWITCH, pins={"AGENTS.md": "a" * 40})), [f"{P.SWITCH_PATH}:pins.keys"])
        self.assertEqual(self.delta(dict(self.SWITCH, clears_halt=123)), [f"{P.SWITCH_PATH}:clears_halt"])
        self.assertEqual(self.delta(contract=dict(self.CONTRACT, tick_blob="0" * 40)), [f"{P.CONTRACT_PATH}:tick_blob"])
        self.assertEqual(self.delta(contract=dict(self.CONTRACT, lane_switch_blob="xyz")), [f"{P.CONTRACT_PATH}:lane_switch_blob"])


class ScopeAndRollbackTest(Fixture):
    """Owner sprint 2026-12-08 qualification: the re-chain touches derived hash values only, refuses every other change,
    and a rollback (revert + re-chain) restores the base bytes exactly."""

    def commit(self, message):
        git(self.root, "add", "-A")
        git(self.root, "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-q", "-m", message)

    def set_switch(self, **changes):
        doc = json.loads(self.docs()[0])
        doc.update(changes)
        (self.root / P.SWITCH_PATH).write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")

    def test_forged_pin_on_an_untouched_path_is_detected_and_restored(self):
        true = json.loads(self.docs()[0])["pins"][".github"]
        doc = json.loads(self.docs()[0])
        doc["pins"][".github"] = "f" * 40                      # a well-formed SHA that matches nothing
        self.set_switch(pins=doc["pins"])
        self.commit("forged")
        code, out = run(self.root, "--ref", "HEAD")
        self.assertEqual(code, P.RECHAIN_NEEDED, out)
        self.assertIn(f"pin .github {'f' * 40} -> {true}", out)
        self.assertEqual(run(self.root, "--write")[0], P.OK)
        self.assertEqual(json.loads(self.docs()[0])["pins"][".github"], true, "a forged pin never survives a re-chain")

    def test_base_names_and_refuses_a_non_pin_switch_field(self):
        self.commit("base")
        (self.root / "scripts/governance/x.py").write_bytes(b"lane change\n")
        self.set_switch(state="OFF")
        before = self.docs()
        code, out = run(self.root, "--write", "--base", "HEAD")
        self.assertEqual(code, P.NOT_RECHAIN_ONLY, out)
        self.assertIn(f"OTHER({P.SWITCH_PATH}:state)", out)
        self.assertEqual(self.docs(), before, "nothing is written when the delta is not re-chain only")

    def test_base_names_an_added_pin_key_and_a_contract_field(self):
        self.commit("base")
        doc = json.loads(self.docs()[0])
        doc["pins"]["unpinned/data.csv"] = P.blob_sha(FILES["unpinned/data.csv"])
        self.set_switch(pins=doc["pins"])
        contract = json.loads(self.docs()[1])
        contract["schedule"] = "every minute"
        contract["lane_switch_blob"] = P.blob_sha(self.docs()[0])
        (self.root / P.CONTRACT_PATH).write_text(json.dumps(contract, indent=2) + "\n", encoding="utf-8")
        code, out = run(self.root, "--base", "HEAD")
        self.assertEqual(code, P.NOT_RECHAIN_ONLY, out)
        self.assertIn(f"OTHER({P.SWITCH_PATH}:pins.keys,{P.CONTRACT_PATH}:schedule)", out)

    def test_runtime_change_wins_over_base_and_write(self):
        self.commit("base")
        (self.root / "00_FMOS/S1/BOOTSTRAP.txt").write_bytes(b"edited bootstrap\n")
        before = self.docs()
        code, out = run(self.root, "--write", "--base", "HEAD")
        self.assertEqual(code, P.RUNTIME_RELEASE_REQUIRED, out)
        self.assertEqual(self.docs(), before)

    def test_a_wrong_base_fails_closed(self):
        self.commit("base")
        for ref in ("no-such-ref", "HEAD~5"):
            with self.subTest(ref=ref):
                before = self.docs()
                code, out = run(self.root, "--write", "--base", ref)
                self.assertEqual(code, P.ERROR, out)
                self.assertEqual(self.docs(), before)

    def test_ref_mode_proves_a_committed_rechain_and_flags_a_committed_policy_change(self):
        self.commit("base")
        (self.root / "scripts/governance/x.py").write_bytes(b"lane change\n")
        self.assertEqual(run(self.root, "--write", "--base", "HEAD")[0], P.OK)
        self.commit("rechained")
        code, out = run(self.root, "--ref", "HEAD", "--base", "HEAD~1")
        self.assertEqual(code, P.OK, out)
        self.assertIn("RECHAIN_ONLY", out)
        self.set_switch(max_merges_per_tick=1)
        self.assertEqual(run(self.root, "--write")[0], P.OK)  # values re-chained, but a policy field also moved
        self.commit("policy")
        code, out = run(self.root, "--ref", "HEAD", "--base", "HEAD~1")
        self.assertEqual(code, P.NOT_RECHAIN_ONLY, out)
        self.assertIn(f"{P.SWITCH_PATH}:max_merges_per_tick", out)

    def test_a_non_unique_value_fails_closed_before_any_rewrite(self):
        # A nested object that repeats a pin's exact "key": "value" pair: the helper refuses (value_not_unique) rather
        # than rewrite both occurrences; the values-only parse check behind it is the second, independent guard.
        old = json.loads(self.docs()[0])["pins"]["scripts/governance"]
        self.set_switch(canary={"scripts/governance": old})
        (self.root / "scripts/governance/x.py").write_bytes(b"lane change\n")
        before = self.docs()
        code, out = run(self.root, "--write")
        self.assertEqual(code, P.ERROR, out)
        self.assertIn("reason=value_not_unique:", out)
        self.assertEqual(self.docs(), before)

    def test_rollback_revert_plus_rechain_restores_the_base_bytes_exactly(self):
        self.commit("base")
        base = self.docs()
        original = (self.root / "scripts/governance/x.py").read_bytes()
        (self.root / "scripts/governance/x.py").write_bytes(b"the change\n")
        (self.root / "scripts/governance/new.py").write_bytes(b"new\n")
        self.assertEqual(run(self.root, "--write")[0], P.OK)
        self.assertNotEqual(self.docs(), base)
        self.commit("change")
        (self.root / "scripts/governance/x.py").write_bytes(original)     # the revert of the change
        (self.root / "scripts/governance/new.py").unlink()
        self.assertEqual(run(self.root, "--write")[0], P.OK)
        self.assertEqual(self.docs(), base, "revert + re-chain is byte-identical to the base pin files")


class RealFormatTest(unittest.TestCase):
    """On the real pin files: a re-chain of every pin changes exactly those lines and lane_switch_blob, nothing else."""

    def test_every_pin_rewritten_changes_only_hash_lines(self):
        class Fake(P.Worktree):
            def sha(self, path):
                return P.blob_sha(b"fake:" + path.encode())
        result = P.plan(Fake(ROOT))
        self.assertEqual(result["runtime"], [])
        old_switch = (ROOT / P.SWITCH_PATH).read_bytes().splitlines()
        new_switch = result["files"][P.SWITCH_PATH].splitlines()
        pins = json.loads((ROOT / P.SWITCH_PATH).read_bytes())["pins"]
        self.assertEqual(len(old_switch), len(new_switch))
        changed = [b.split(b'":')[0].strip().strip(b'"').decode() for a, b in zip(old_switch, new_switch) if a != b]
        self.assertEqual(sorted(changed), sorted(pins))
        old_contract = (ROOT / P.CONTRACT_PATH).read_bytes().splitlines()
        new_contract = result["files"][P.CONTRACT_PATH].splitlines()
        self.assertEqual([b.split(b'":')[0].strip().strip(b'"') for a, b in zip(old_contract, new_contract) if a != b],
                         [b"lane_switch_blob"])
        self.assertEqual(P.rechain_only_delta((ROOT / P.SWITCH_PATH).read_bytes(), (ROOT / P.CONTRACT_PATH).read_bytes(),
                                              result["files"][P.SWITCH_PATH], result["files"][P.CONTRACT_PATH]), [])


class RealTreeTest(unittest.TestCase):
    def test_committed_tree_is_consistent(self):
        # The same facts ContentPinsTest and S1RuntimeContractTest check, read through the helper at HEAD (git's own hashes).
        code, out = run(ROOT, "--ref", "HEAD")
        self.assertEqual(code, P.OK, out)


if __name__ == "__main__":
    unittest.main()

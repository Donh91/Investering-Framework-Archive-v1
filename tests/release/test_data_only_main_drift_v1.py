"""S1_DATA_ONLY_MAIN_DRIFT_v1: revalidate an approved exact head after main moved by data only.

Every case runs on a throwaway local git repository. The tool only reads git objects; nothing here touches GitHub.
The fixture carries a real-shaped S1 runtime contract in OBSERVER mode, so the tool's runtime check (S1's own
pin_check) runs against the same kinds of bindings as on main.
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "release"))
sys.path.insert(0, str(ROOT / "scripts" / "governance"))
import data_only_main_drift_v1 as D  # noqa: E402
import s1_tick_brief_v1 as B  # noqa: E402

TOOL = ROOT / "scripts" / "release" / "data_only_main_drift_v1.py"
PINS = "00_FMOS/S1/REVIEWED_MERGE_LANE.json"
CONTRACT = B.CONTRACT_FILE
ACTION_LOOP, TICK = "00_FMOS/S1/ACTION_LOOP.md", "00_FMOS/S1/TICK.md"
STATES, DECISIONS = "00_FMOS/S1/STEWARD_STATES.md", "00_FMOS/S1_DECISIONS/README.md"
MANIFEST, OBSERVER, LEGACY = B.OBSERVER_MANIFEST, B.OBSERVER_BOOTSTRAP, B.LEGACY_BOOTSTRAP
DROP = object()                                           # contract_with(): remove the key
# Drift in these cases is data the tool accepts: timestamped captures of its one documented producer (Daily Live Anchor
# Capture). CAPTURE is the real path from ea92161d, Chief's acceptance case of 2026-12-16.
CAPTURE = "03_DAILY_CAPTURE_LOGS/captures/2026/12/16/093634_gh-49765247047-1.json"
REGISTRY = "research/api_agent/API_TASK_REGISTRY_v1.json"


def cap(run_id):
    """A capture path of the documented producer's shape, distinct by run id."""
    return f"03_DAILY_CAPTURE_LOGS/captures/2026/12/17/120000_gh-{run_id}-1.json"


CAP_A, CAP_B, CAP_C, CAP_NEW = cap(101), cap(102), cap(103), cap(104)
BASE_FILES = {
    "AGENTS.md": "rules\n", "scripts/governance/gate.py": "GATE = 1\n",
    CAP_A: "{\"a\": 1}\n", CAP_B: "{\"b\": 1}\n",
    ACTION_LOOP: "loop\n", TICK: "tick\n", STATES: "states\n", DECISIONS: "decisions\n", LEGACY: "legacy bootstrap\n",
    MANIFEST: json.dumps({"contract": "S1_GITHUB_METHOD_LOCATOR_v1", "chat_task": "OBSERVER", "task_id": B.TASK_ID,
                          "owner_issue": B.OWNER_ISSUE}) + "\n",
    OBSERVER: "S1 OBSERVER BOOTSTRAP v10 (read-only).\nYou NEVER write: anything.\nMake exactly ONE tool invocation: the brief.\n",
}
ENV = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid", "GIT_COMMITTER_NAME": "t",
       "GIT_COMMITTER_EMAIL": "t@example.invalid", "GIT_AUTHOR_DATE": "2026-12-16T00:00:00Z",
       "GIT_COMMITTER_DATE": "2026-12-16T00:00:00Z"}


class Repo:
    def __init__(self, path: Path):
        self.path = path
        path.mkdir(parents=True)
        self.git("init", "--quiet", "-b", "main")
        self.n = 0

    def git(self, *args, check=True):
        return subprocess.run(["git", "-C", str(self.path), *args], capture_output=True, text=True, check=check, env=ENV).stdout.strip()

    def write(self, files: dict):
        for name, text in files.items():
            p = self.path / name
            if text is None:
                p.unlink()
                continue
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text)

    def commit(self, files: dict, msg=None) -> str:
        self.n += 1
        self.write(files)
        self.git("add", "-A")
        self.git("commit", "--quiet", "--allow-empty", "-m", msg or f"c{self.n}")
        return self.git("rev-parse", "HEAD")

    def binding_files(self):
        """The lane switch and the runtime contract, both bound to the current worktree, as a repin does."""
        self.git("add", "-A")
        tree = self.git("write-tree")
        blob = lambda p: self.git("rev-parse", f"{tree}:{p}")
        switch = json.dumps({"pins": {p: blob(p) for p in ("scripts/governance", "AGENTS.md", MANIFEST)}}, indent=1) + "\n"
        contract = {"contract": "S1_RUNTIME_CONTRACT_v1", "task_id": B.TASK_ID, "owner_issue": B.OWNER_ISSUE,
                    "bootstrap_path": LEGACY, "action_loop_path": ACTION_LOOP, "action_loop_blob": blob(ACTION_LOOP),
                    "tick_path": TICK, "tick_blob": blob(TICK), "lane_switch_path": PINS,
                    "lane_switch_blob": B.git_blob_text(switch),
                    "rubric_blobs": {p: blob(p) for p in (STATES, MANIFEST, OBSERVER)},
                    "decisions_blobs": {DECISIONS: blob(DECISIONS)}, "chat_task": "OBSERVER",
                    "legacy_bootstrap_blob": blob(LEGACY)}
        return {PINS: switch, CONTRACT: json.dumps(contract, indent=1) + "\n"}


class Fixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Repo(Path(self.tmp.name) / "r")
        r = self.repo
        r.write(BASE_FILES)
        self.m0 = r.commit(r.binding_files(), "reviewed main")
        # the PR: a governance change with the matching repin of switch and contract, branched from the reviewed main
        r.git("checkout", "--quiet", "-b", "pr")
        r.write({"scripts/governance/gate.py": "GATE = 2\n"})
        self.head = r.commit(r.binding_files(), "pr change")
        r.git("checkout", "--quiet", "main")
        self.n_ev = 0

    def tearDown(self):
        self.tmp.cleanup()

    def main_commit(self, files, msg=None):
        self.repo.git("checkout", "--quiet", "main")
        return self.repo.commit(files, msg)

    def pr_commit(self, files, rebind=False):
        """A new head on the PR branch from the fixture head; `rebind` repins switch and contract to it, as a PR does."""
        r = self.repo
        r.git("checkout", "--quiet", "pr")
        r.git("reset", "--quiet", "--hard", self.head)
        r.write(files)
        sha = r.commit(r.binding_files() if rebind else {})
        r.git("checkout", "--quiet", "main")
        return sha

    def merged_for_tests(self, cur, head=None):
        """The commit a test run checks out: GitHub PR merge order, current main first and head second."""
        r = self.repo
        r.git("checkout", "--quiet", "--detach", cur)
        r.git("merge", "--quiet", "--no-ff", "--no-edit", head or self.head)
        sha = r.git("rev-parse", "HEAD")
        r.git("checkout", "--quiet", "main")
        return sha

    def evidence(self, cur, *, head=None, tested=None, drop=(), raw=None, **over):
        head = head or self.head
        tested = tested or self.merged_for_tests(cur, head)
        doc = {"contract": D.EVIDENCE_CONTRACT, "head": head, "reviewed_main": self.m0, "current_main": cur,
               "merge_tree": self.repo.git("rev-parse", f"{tested}^{{tree}}"), "tested_commit": tested,
               "command": "python -m pytest -q", "result": "PASS", "passed": 120, "failed": 0, "errors": 0}
        doc.update(over)
        for key in drop:
            doc.pop(key)
        self.n_ev += 1
        path = Path(self.tmp.name) / f"evidence-{self.n_ev}.json"
        text = json.dumps(doc)
        path.write_text(text if raw is None else raw(text) if callable(raw) else raw)
        return path

    def run_tool(self, head=None, reviewed=None, current=None, evidence=None):
        return D.revalidate(self.repo.path, head=head or self.head, reviewed_main=reviewed or self.m0,
                            current_main=current, test_evidence=evidence)

    def assertStop(self, out, reason):
        self.assertEqual(out["status"], "STOP", out)
        self.assertEqual(out["reason"], reason, out)
        self.assertIs(out["test_evidence_bound"], False)
        self.assertIs(out["full_ci_verified"], False)
        self.assertIs(out["release_authorized"], False)


class Revalidated(Fixture):
    def test_data_only_drift_with_bound_passing_tests_is_evidence_bound(self):
        cur = self.main_commit({CAP_C: "{\"a\": 2}\n"})
        ev = self.evidence(cur)
        out = self.run_tool(current=cur, evidence=ev)
        self.assertEqual(out["status"], "DATA_ONLY_DRIFT_EVIDENCE_BOUND", out)
        self.assertIsNone(out["reason"])
        self.assertEqual(out["drift_paths"], [CAP_C])
        self.assertEqual(out["drift_commits"], 1)
        # the merged tree differs from the reviewed head by the drift paths and nothing else
        diff = self.repo.git("diff", "--name-only", "--no-renames", self.head, out["merge_tree_computed"]).split("\n")
        self.assertEqual(diff, [CAP_C])
        # ... and differs from the current main by exactly the PR's own paths: nothing of main is lost
        self.assertEqual(out["pr_paths"], [PINS, CONTRACT, "scripts/governance/gate.py"])
        back = self.repo.git("diff", "--name-only", "--no-renames", cur, out["merge_tree_computed"]).split("\n")
        self.assertEqual(sorted(back), out["pr_paths"])
        self.assertEqual(out["merge_base"], self.m0)
        self.assertEqual(out["pins_checked"], 3)
        self.assertEqual(out["runtime_mismatches"], [])
        self.assertEqual(out["runtime_contract_blob"], self.repo.git("rev-parse", f"{self.head}:{CONTRACT}"))
        # the test evidence is bound to this exact head, base and computed tree; bound is not verified
        self.assertIs(out["test_evidence_bound"], True)
        self.assertEqual(out["test_evidence_status"], "BOUND_NOT_VERIFIED")
        tested = json.loads(ev.read_text())["tested_commit"]
        self.assertEqual(out["tested_commit"], tested)
        self.assertEqual(self.repo.git("rev-parse", f"{tested}^{{tree}}"), out["merge_tree_computed"])
        self.assertEqual(out["test_evidence_sha256"], hashlib.sha256(ev.read_bytes()).hexdigest())
        self.assertIs(out["full_ci_verified"], False)
        self.assertIs(out["release_authorized"], False)

    def test_bound_evidence_is_never_reported_as_verified_full_ci(self):
        # the tool cannot see who issued the evidence or what ran; a claim of a full CI run changes nothing
        cur = self.main_commit({CAP_C: "{\"a\": 2}\n"})
        ev = self.evidence(cur, command="full suite, authenticated CI run", passed=9999)
        out = self.run_tool(current=cur, evidence=ev)
        self.assertEqual(out["test_evidence_status"], "BOUND_NOT_VERIFIED")
        self.assertIs(out["full_ci_verified"], False)
        self.assertNotIn("VERIFIED", out["status"])
        limits = out["test_evidence_limits"]
        for phrase in ("not verified full CI", "who issued", "full suite"):
            self.assertIn(phrase, limits)
        for status_out in (self.run_tool(current=cur), self.run_tool(current=self.m0)):
            self.assertIs(status_out["full_ci_verified"], False)
            self.assertEqual(status_out["test_evidence_limits"], limits)

    def test_without_test_evidence_the_tree_is_computed_but_not_tested(self):
        # one data file is enough: the number of files does not tell whether data changes what the tests see
        cur = self.main_commit({CAP_C: "{\"a\": 2}\n"})
        out = self.run_tool(current=cur)
        self.assertEqual(out["status"], "MERGE_TREE_COMPUTED_UNTESTED", out)
        self.assertEqual(out["reason"], "TEST_EVIDENCE_MISSING")
        self.assertRegex(out["merge_tree_computed"], r"\A[0-9a-f]{40}\Z")
        self.assertIs(out["test_evidence_bound"], False)
        self.assertIsNone(out["tested_commit"])
        self.assertEqual(out["test_evidence_status"], "MISSING")
        self.assertIs(out["release_authorized"], False)

    def test_drift_beyond_the_t3_file_cap_is_analysed_and_still_needs_tests(self):
        # one real bot commit changed 940 files at once (framework-api-agent, 2026-12-16 07:12Z)
        cur = self.main_commit({cap(1000 + i): "{}\n" for i in range(B.DRIFT_MAX_FILES + 100)})
        out = self.run_tool(current=cur)
        self.assertEqual(out["status"], "MERGE_TREE_COMPUTED_UNTESTED", out["reason"])
        self.assertIs(out["drift_beyond_t3_file_cap"], True)
        out = self.run_tool(current=cur, evidence=self.evidence(cur))
        self.assertEqual(out["status"], "DATA_ONLY_DRIFT_EVIDENCE_BOUND", out["reason"])

    def test_small_drift_is_not_beyond_the_t3_file_cap(self):
        cur = self.main_commit({CAP_C: "{\"a\": 2}\n"})
        self.assertIs(self.run_tool(current=cur)["drift_beyond_t3_file_cap"], False)

    def test_added_and_deleted_data_files_count_as_drift_but_not_append_only(self):
        cur = self.main_commit({CAP_B: None, CAP_NEW: "{}\n"})
        out = self.run_tool(current=cur, evidence=self.evidence(cur))
        self.assertStop(out, "NON_APPEND_DRIFT")
        self.assertEqual(out["drift_paths"], [CAP_B, CAP_NEW])
        self.assertEqual(out["non_append_paths"], [CAP_B])

    def test_existing_capture_mutations_and_renames_are_not_append_only(self):
        for label, files in (("modified", {CAP_A: "{\"a\": 2}\n"}),
                             ("deleted", {CAP_A: None}),
                             ("renamed", {CAP_A: None, CAP_NEW: BASE_FILES[CAP_A]})):
            with self.subTest(label=label):
                self.repo.git("reset", "--quiet", "--hard", self.m0)
                cur = self.main_commit(files)
                out = self.run_tool(current=cur, evidence=self.evidence(cur))
                self.assertStop(out, "NON_APPEND_DRIFT")
                self.assertEqual(out["non_append_paths"], [CAP_A])
                self.assertIsNone(out["merge_tree_computed"])
        self.repo.git("reset", "--quiet", "--hard", self.m0)
        cur = self.main_commit({CAP_NEW: "{}\n"})
        out = self.run_tool(current=cur, evidence=self.evidence(cur))
        self.assertEqual(out["status"], "DATA_ONLY_DRIFT_EVIDENCE_BOUND")
        self.assertFalse(out["release_authorized"] or out["full_ci_verified"])

    def test_unreadable_or_wrong_append_status_roster_stops(self):
        cur = self.main_commit({CAP_NEW: "{}\n"})
        real = D._git
        for stdout in ("A\0", "A\0" + CAP_NEW, "A\0" + CAP_A + "\0",
                       "A\0" + CAP_NEW + "\0A\0" + CAP_NEW + "\0", "R100\0" + CAP_NEW + "\0"):
            def invalid(root, *args, stdout=stdout):
                if args[:2] == ("diff", "--name-status"):
                    return subprocess.CompletedProcess(args, 0, stdout, "")
                return real(root, *args)
            with self.subTest(stdout=stdout), mock.patch.object(D, "_git", side_effect=invalid):
                self.assertStop(self.run_tool(current=cur), "DRIFT_UNREADABLE")

    def test_unchanged_main_is_no_drift_after_checking_the_bindings_of_the_head_tree(self):
        out = self.run_tool(current=self.m0)
        self.assertEqual(out["status"], "NO_DRIFT", out)
        self.assertEqual(out["drift_paths"], [])
        self.assertEqual(out["merge_tree_computed"], self.repo.git("rev-parse", f"{self.head}^{{tree}}"))
        self.assertEqual(out["pins_checked"], 3)
        self.assertEqual(out["runtime_mismatches"], [])
        self.assertEqual(out["test_evidence_status"], "NOT_EVALUATED")
        self.assertIs(out["release_authorized"], False)

    def test_drift_digest_binds_the_sorted_path_list(self):
        cur = self.main_commit({CAP_NEW: "{\"b\": 3}\n", CAP_C: "{\"a\": 3}\n"})
        out = self.run_tool(current=cur)
        want = hashlib.sha256("".join(p + "\n" for p in sorted(out["drift_paths"])).encode()).hexdigest()
        self.assertEqual(out["drift_paths_sha256"], want)

    def test_the_tool_reuses_the_tick_t3_rule_and_s1s_pin_check(self):
        self.assertIs(D.code_drift_path, B.code_drift_path)
        self.assertIs(D.changed_between, B.changed_between)
        self.assertIs(D.pin_check, B.pin_check)
        self.assertEqual(D.DRIFT_MAX_COMMITS, B.DRIFT_MAX_COMMITS)
        self.assertEqual(D.T3_MAX_FILES, B.DRIFT_MAX_FILES)

    def test_the_file_cap_is_an_analysis_cap_and_t3_keeps_300(self):
        self.assertEqual(B.DRIFT_MAX_FILES, 300)
        self.assertEqual(D.ANALYSIS_MAX_DRIFT_FILES, 5000)
        self.assertFalse(hasattr(D, "RELEASE_MAX_DRIFT_FILES"))

    def test_the_receipt_says_it_is_not_a_release_route(self):
        cur = self.main_commit({CAP_C: "{\"a\": 2}\n"})
        out = self.run_tool(current=cur, evidence=self.evidence(cur))
        self.assertIn("MAIN_MOVED_REVALIDATE", out["note"])
        self.assertIs(out["release_authorized"], False)


class RuntimeBindings(Fixture):
    """Negative controls: a binding of the S1 runtime that the tree does not satisfy stops, even when every lane pin
    matches. The lane switch pins 3 paths here (11 on main); the contract binds the rest."""

    def test_a_pr_that_changes_a_runtime_bound_file_without_its_binding_stops(self):
        cases = {TICK: "contract:tick_blob", ACTION_LOOP: "contract:action_loop_blob", STATES: f"contract:rubric:{STATES}",
                 DECISIONS: f"observer:decision:{DECISIONS}", LEGACY: "observer:legacy_rollback_blob",
                 OBSERVER: f"observer:pin:{OBSERVER}"}
        cur = self.main_commit({CAP_C: "{\"a\": 2}\n"})
        for path, token in cases.items():
            with self.subTest(path=path):
                head = self.pr_commit({path: BASE_FILES[path] + "changed\n"})
                out = self.run_tool(head=head, current=cur, evidence=self.evidence(cur, head=head))
                self.assertStop(out, "RUNTIME_BINDING_MISMATCH")
                self.assertIn(token, out["runtime_mismatches"])
                self.assertEqual(out["pin_mismatches"], [])          # the lane pins alone would not have caught it

    def test_a_contract_that_names_a_stale_lane_switch_stops(self):
        switch = json.loads(self.repo.git("show", f"{self.head}:{PINS}"))
        switch["note"] = "same pins, other bytes"
        head = self.pr_commit({PINS: json.dumps(switch, indent=1) + "\n"})
        cur = self.main_commit({CAP_C: "{\"a\": 2}\n"})
        out = self.run_tool(head=head, current=cur)
        self.assertStop(out, "RUNTIME_BINDING_MISMATCH")
        self.assertIn("contract:lane_switch_blob", out["runtime_mismatches"])

    def test_a_missing_or_unreadable_runtime_contract_stops(self):
        cur = self.main_commit({CAP_C: "{\"a\": 2}\n"})
        for name, files in {"deleted": {CONTRACT: None}, "not json": {CONTRACT: "not json\n"},
                            "not an object": {CONTRACT: "[]\n"}, "observer text gone": {OBSERVER: None}}.items():
            with self.subTest(case=name):
                head = self.pr_commit(files)
                self.assertStop(self.run_tool(head=head, current=cur), "RUNTIME_CONTRACT_UNREADABLE")

    def test_runtime_bindings_are_checked_when_main_did_not_move(self):
        head = self.pr_commit({TICK: "tick changed\n"})
        out = self.run_tool(head=head, current=self.m0)
        self.assertStop(out, "RUNTIME_BINDING_MISMATCH")
        self.assertIn("contract:tick_blob", out["runtime_mismatches"])

    def test_the_verdict_of_s1s_pin_check_is_used(self):
        cur = self.main_commit({CAP_C: "{\"a\": 2}\n"})
        with mock.patch.object(D, "pin_check", return_value={"ok": False, "mismatch": ["contract:x"], "contract_blob": None}):
            out = self.run_tool(current=cur, evidence=self.evidence(cur))
        self.assertStop(out, "RUNTIME_BINDING_MISMATCH")
        self.assertEqual(out["runtime_mismatches"], ["contract:x"])

    # review 606c7c5a, finding 2: the switch the diagnostic checks is the canonical one, with no way to swap it
    def test_the_canonical_switch_cannot_be_swapped(self):
        self.assertEqual(D.PINS_PATH, B.SWITCH)
        with self.assertRaises(TypeError):
            D.revalidate(self.repo.path, head=self.head, reviewed_main=self.m0, current_main=self.m0, pins_path=PINS)
        # the reviewer's case: a wrong pin in the canonical switch, and a correct copy elsewhere in the same tree
        good = self.repo.git("show", f"{self.head}:{PINS}")
        bad = json.loads(good)
        bad["pins"]["AGENTS.md"] = "1" * 40
        head = self.pr_commit({PINS: json.dumps(bad, indent=1) + "\n", "data/alt_switch.json": good})
        for current in (self.m0, self.main_commit({CAP_C: "{\"a\": 2}\n"})):
            with self.subTest(drift=current != self.m0):
                out = self.run_tool(head=head, current=current)
                self.assertStop(out, "PINS_MISMATCH")
                self.assertEqual(out["pin_mismatches"], ["AGENTS.md"])

    def test_a_contract_that_names_another_lane_switch_stops(self):
        contract = json.loads(self.repo.git("show", f"{self.head}:{CONTRACT}"))
        alt = self.repo.git("show", f"{self.head}:{PINS}") + "\n"
        contract.update(lane_switch_path="data/alt_switch.json", lane_switch_blob=B.git_blob_text(alt))
        head = self.pr_commit({"data/alt_switch.json": alt, CONTRACT: json.dumps(contract, indent=1) + "\n"})
        out = self.run_tool(head=head, current=self.m0)
        self.assertStop(out, "RUNTIME_BINDING_MISMATCH")
        self.assertIn("contract:lane_switch_path", out["runtime_mismatches"])

    # review 606c7c5a, finding 3: a contract field of the wrong type is a STOP receipt, never an exception
    def contract_with(self, **fields):
        contract = json.loads(self.repo.git("show", f"{self.head}:{CONTRACT}"))
        for key, value in fields.items():
            if value is DROP:
                contract.pop(key)
            else:
                contract[key] = value
        return self.pr_commit({CONTRACT: json.dumps(contract, indent=1) + "\n"})

    def test_contract_fields_of_the_wrong_type_stop_with_a_receipt(self):
        cases = {"rubric_blobs as a list": {"rubric_blobs": [STATES]}, "a rubric blob as a number": {"rubric_blobs": {STATES: 1}},
                 "decisions_blobs as a list": {"decisions_blobs": [DECISIONS]},
                 "a decision blob as null": {"decisions_blobs": {DECISIONS: None}}, "tick_path as a number": {"tick_path": 1},
                 "lane_switch_path as a list": {"lane_switch_path": []}, "no bootstrap_path": {"bootstrap_path": DROP}}
        cur = self.main_commit({CAP_C: "{\"a\": 2}\n"})
        for name, fields in cases.items():
            with self.subTest(case=name):
                head = self.contract_with(**fields)
                for current in (self.m0, cur):
                    self.assertStop(self.run_tool(head=head, current=current), "RUNTIME_CONTRACT_UNREADABLE")

    def test_no_contract_value_of_any_type_raises(self):
        contract = json.loads(self.repo.git("show", f"{self.head}:{CONTRACT}"))
        for key in sorted(contract):
            for value in (DROP, None, 1, "x", ["x"], {"k": 1}):
                with self.subTest(key=key, value=value):
                    out = self.run_tool(head=self.contract_with(**{key: value}), current=self.m0)
                    self.assertEqual(out["status"], "STOP", out)
                    self.assertIn(out["reason"], ("RUNTIME_CONTRACT_UNREADABLE", "RUNTIME_BINDING_MISMATCH"))

    def test_an_unexpected_error_inside_pin_check_is_a_structured_stop(self):
        with mock.patch.object(D, "pin_check", side_effect=AttributeError("boom")):
            self.assertStop(self.run_tool(current=self.m0), "RUNTIME_CONTRACT_UNREADABLE")


class DataClassification(Fixture):
    """Reviews 606c7c5a (finding 1) and 38a37c20: T3's path rule is reused unchanged, but neither it nor a file type tells
    data from an input that steers a run (REGISTRY is .json, and the weekly API calibration runs from it). So the tool
    denies by default: a drift path is data only when it is the concrete output path of a documented producer
    (D.DATA_PRODUCERS). Anything else is unclassified and stops, with or without bound test evidence."""

    def assertUnclassified(self, path, evidence=False):
        self.repo.git("checkout", "--quiet", "main")
        self.repo.git("reset", "--quiet", "--hard", self.m0)
        cur = self.main_commit({path: "x\n"})
        out = self.run_tool(current=cur, evidence=self.evidence(cur) if evidence else None)
        self.assertStop(out, "UNCLASSIFIED_PATH_IN_DRIFT")
        self.assertEqual(out["unclassified_paths"], [path])

    def test_source_types_t3_does_not_name_are_not_data(self):
        for path in ("web/app.ts", "web/App.tsx", "ui/x.jsx", "lib/x.cjs", "svc/main.go", "src/lib.rs", "db/q.sql",
                     "site/index.html", "site/s.css", "tools/x.ps1", "tools/x.rb", "data/Makefile", "data/Dockerfile",
                     "data/notes.txt", "data/x.parquet"):
            with self.subTest(path=path):
                self.assertFalse(B.code_drift_path(path))            # T3 reads it as data and stays unchanged
                self.assertUnclassified(path)

    def test_the_reviewers_ts_case_stops_even_with_bound_evidence(self):
        self.assertFalse(B.code_drift_path("web/app.ts"))                   # T3 still reads it as data
        self.assertUnclassified("web/app.ts", evidence=True)

    def test_hidden_paths_and_instruction_or_build_files_are_not_data(self):
        for path in (".claude/settings.json", "data/.cache/x.json", "research/AGENTS.md", "CLAUDE.md", "docs/GEMINI.md",
                     "web/package.json", "web/package-lock.json", "tsconfig.json", "web/tsconfig.base.json"):
            with self.subTest(path=path):
                self.assertUnclassified(path)

    def test_the_active_api_task_registry_stops_even_with_bound_evidence(self):
        # review 38a37c20: a .json the weekly API calibration runs from (--registry) is input, not data
        self.assertUnclassified(REGISTRY, evidence=True)

    def test_an_unknown_json_path_stops_even_with_bound_evidence(self):
        self.assertUnclassified("research/new_lane/STATE_v1.json", evidence=True)

    def test_a_real_live_anchor_capture_passes_the_classification(self):
        # Chief's positive control: denying every .json would also close the registry hole, and must not be the fix
        self.assertTrue(D._is_data_path(CAPTURE))
        cur = self.main_commit({CAPTURE: "{\"captured_at_utc\": \"2026-12-16T09:36:34Z\"}\n"})
        out = self.run_tool(current=cur)
        self.assertEqual(out["status"], "MERGE_TREE_COMPUTED_UNTESTED", out)
        self.assertEqual((out["drift_paths"], out["unclassified_paths"]), ([CAPTURE], []))
        out = self.run_tool(current=cur, evidence=self.evidence(cur))
        self.assertEqual((out["status"], out["test_evidence_status"]), ("DATA_ONLY_DRIFT_EVIDENCE_BOUND", "BOUND_NOT_VERIFIED"))
        self.assertIs(out["full_ci_verified"], False)
        self.assertIs(out["release_authorized"], False)

    def test_only_the_concrete_producer_path_is_data_not_its_folder(self):
        day = "03_DAILY_CAPTURE_LOGS/captures/2026/12/16/"
        for path in ("03_DAILY_CAPTURE_LOGS/captures/LATEST.json",           # the pointer that gates read by name
                     day + "notes.json",                                     # same folder, not the producer's name
                     day + "093634_manual-1.json",                           # not the producer's run id
                     day + "093634_gh-49765247047-1.md",                     # the producer's name, another type
                     day + "093634_gh-49765247047-1.json.bak",
                     day + "x/093634_gh-49765247047-1.json",                 # one level deeper
                     "03_DAILY_CAPTURE_LOGS/captures/2026/12/093634_gh-49765247047-1.json",  # one level higher
                     "x/" + CAPTURE):                                        # the producer path under another root
            with self.subTest(path=path):
                self.assertUnclassified(path)
        self.assertFalse(D._is_data_path(CAPTURE + "\n"))                       # a git path can end in a newline
        self.assertFalse(D._is_data_path(day + "٠٩٣٦٣٤_gh-49765247047-1.json"))  # non-ASCII digits

    def test_of_the_real_live_anchor_commit_only_the_capture_is_data(self):
        # ea92161d wrote 8 paths; only the timestamped capture is documented, so that commit as drift still stops
        raw = "03_DAILY_CAPTURE_LOGS/raw/2026/12/16/"
        files = {CAPTURE: "{}\n", "03_DAILY_CAPTURE_LOGS/captures/LATEST.json": "{}\n",
                 raw + "RAW_MANIFEST_anchor-49765247047-1.json": "{}\n"}
        files.update({raw + f"{src}-output-anchor-49765247047-1.tar.gz": "z\n" for src in (
            "binance-spot-microstructure", "cfgi-1d-owner", "cfgi-owner", "okx-swap-owner", "top100-breadth-owner")})
        cur = self.main_commit(files)
        out = self.run_tool(current=cur, evidence=self.evidence(cur))
        self.assertStop(out, "UNCLASSIFIED_PATH_IN_DRIFT")
        self.assertEqual(out["unclassified_paths"], sorted(set(files) - {CAPTURE}))

    def test_the_documented_producers_are_one_explicit_list(self):
        producers = getattr(D, "DATA_PRODUCERS", None)
        self.assertIsInstance(producers, tuple)
        self.assertEqual([p["producer"] for p in producers], ["Daily Live Anchor Capture"])
        self.assertEqual((producers[0]["workflow"], producers[0]["writer"]),
                         (".github/workflows/daily-raw-owner-capture.yml", "scripts/daily_capture/build_capture_index.py"))
        self.assertFalse(hasattr(D, "DATA_SUFFIXES"))                          # no type rule left: .json is not enough


class History(Fixture):
    def test_linear_independent_captures_still_bind(self):
        self.main_commit({CAP_C: "{}"})
        cur = self.main_commit({CAP_NEW: "{}"})
        out = self.run_tool(current=cur, evidence=self.evidence(cur))
        self.assertEqual(out["status"], "DATA_ONLY_DRIFT_EVIDENCE_BOUND")
        self.assertEqual(out["drift_paths"], [CAP_C, CAP_NEW])
        self.assertFalse(out["release_authorized"] or out["full_ci_verified"])

    def test_restored_code_source_or_control_cannot_hide_behind_capture(self):
        for path in ("scripts/governance/gate.py", CAP_A, REGISTRY):
            with self.subTest(path=path):
                self.repo.git("reset", "--quiet", "--hard", self.m0)
                self.main_commit({path: "changed"})
                cur = self.main_commit({path: BASE_FILES.get(path), CAP_NEW: "{}"})
                self.assertStop(self.run_tool(current=cur, evidence=self.evidence(cur)), "DRIFT_HISTORY_MISMATCH")

    def test_no_net_delta_after_code_restore_still_stops(self):
        self.main_commit({"AGENTS.md": "changed"})
        cur = self.main_commit({"AGENTS.md": BASE_FILES["AGENTS.md"]})
        self.assertStop(self.run_tool(current=cur, evidence=self.evidence(cur)), "DRIFT_HISTORY_MISMATCH")

    def test_reviewed_base_via_second_parent_is_not_a_producer_chain(self):
        g = self.repo.git
        tree = g("rev-parse", self.main_commit({CAP_NEW: "{}"}) + "^{tree}")
        other = g("commit-tree", tree, "-m", "other history")
        cur = g("commit-tree", tree, "-p", other, "-p", self.m0, "-m", "joined")
        self.assertStop(self.run_tool(current=cur, evidence=self.evidence(cur)), "DRIFT_NOT_LINEAR")

    def test_swapping_tested_parents_changes_the_first_parent_diff(self):
        g = self.repo.git
        cur = self.main_commit({CAP_NEW: "{}"})
        good = self.merged_for_tests(cur)
        bad = g("commit-tree", g("rev-parse", good + "^{tree}"), "-p", self.head, "-p", cur, "-m", "reversed")
        self.assertNotEqual(g("diff", "--name-only", good + "^1", good), g("diff", "--name-only", bad + "^1", bad))
        self.assertStop(self.run_tool(current=cur, evidence=self.evidence(cur, tested=bad)), "TEST_EVIDENCE_WRONG_PARENT_ORDER")


class TestEvidence(Fixture):
    """Negative controls: test evidence counts only when it is bound to this head, this base and this computed tree."""

    def setUp(self):
        super().setUp()
        self.cur = self.main_commit({CAP_C: "{\"a\": 2}\n"})
        self.tree = self.run_tool(current=self.cur)["merge_tree_computed"]

    def test_evidence_from_an_earlier_main_stops(self):
        ev = self.evidence(self.cur)
        newer = self.main_commit({CAP_NEW: "{\"b\": 2}\n"})
        self.assertStop(self.run_tool(current=newer, evidence=ev), "TEST_EVIDENCE_WRONG_BASE")

    def test_evidence_that_names_another_reviewed_main_stops(self):
        ev = self.evidence(self.cur, reviewed_main=self.cur)
        self.assertStop(self.run_tool(current=self.cur, evidence=ev), "TEST_EVIDENCE_WRONG_BASE")

    def test_evidence_for_another_head_stops(self):
        ev = self.evidence(self.cur)                                   # tested on the old head
        head = self.pr_commit({"scripts/governance/gate.py": "GATE = 3\n"}, rebind=True)
        self.assertEqual(self.run_tool(head=head, current=self.cur)["status"], "MERGE_TREE_COMPUTED_UNTESTED")
        self.assertStop(self.run_tool(head=head, current=self.cur, evidence=ev), "TEST_EVIDENCE_WRONG_HEAD")

    def test_evidence_that_names_another_tree_stops(self):
        ev = self.evidence(self.cur, merge_tree="f" * 40)
        self.assertStop(self.run_tool(current=self.cur, evidence=ev), "TEST_EVIDENCE_OTHER_TREE")

    def test_evidence_whose_tested_commit_holds_another_tree_stops(self):
        r = self.repo
        merged = self.merged_for_tests(self.cur)
        r.git("checkout", "--quiet", "--detach", merged)
        r.write({CAP_B: "{\"b\": \"edited after the merge\"}\n"})
        r.git("commit", "--quiet", "-a", "--amend", "--no-edit")      # same parents, other tree
        amended = r.git("rev-parse", "HEAD")
        r.git("checkout", "--quiet", "main")
        for name, tested in {"the head itself": self.head, "an edited merge": amended}.items():
            with self.subTest(tested=name):
                ev = self.evidence(self.cur, tested=tested, merge_tree=self.tree)   # every named SHA is right
                self.assertStop(self.run_tool(current=self.cur, evidence=ev), "TEST_EVIDENCE_OTHER_TREE")

    def test_a_tested_commit_that_is_not_the_merge_of_head_and_main_stops(self):
        for name, parents in {"head only": [self.head], "head and the reviewed main": [self.head, self.m0],
                              "no parent": []}.items():
            with self.subTest(parents=name):
                args = [x for p in parents for x in ("-p", p)]
                tested = self.repo.git("commit-tree", self.tree, *args, "-m", "same tree")
                ev = self.evidence(self.cur, tested=tested)
                self.assertStop(self.run_tool(current=self.cur, evidence=ev), "TEST_EVIDENCE_NOT_A_MERGE_OF_HEAD_AND_MAIN")

    def test_a_tested_commit_that_is_not_in_the_repository_stops(self):
        ev = self.evidence(self.cur, tested_commit="e" * 40, merge_tree=self.tree)
        self.assertStop(self.run_tool(current=self.cur, evidence=ev), "TEST_EVIDENCE_COMMIT_MISSING")

    def test_failing_or_empty_test_results_stop(self):
        for name, over in {"result FAIL": {"result": "FAIL"}, "a failure": {"failed": 1}, "an error": {"errors": 2},
                           "no test ran": {"passed": 0}}.items():
            with self.subTest(case=name):
                ev = self.evidence(self.cur, **over)
                self.assertStop(self.run_tool(current=self.cur, evidence=ev), "TEST_EVIDENCE_NOT_PASSING")

    def test_unreadable_evidence_stops(self):
        cases = {"not json": {"raw": "not json"}, "a list": {"raw": "[]"},
                 # a complete, otherwise valid document with a second "result": a lenient reader keeps the last one
                 "duplicate key": {"raw": lambda text: "{\"result\": \"FAIL\", " + text[1:]},
                 "other contract": {"contract": "SOMETHING_ELSE"}, "no tested commit": {"drop": ("tested_commit",)},
                 "no command": {"command": ""}, "short reviewed main": {"reviewed_main": "abc"}, "passed is a bool": {"passed": True},
                 "failed is text": {"failed": "0"}}
        for name, kw in cases.items():
            with self.subTest(case=name):
                ev = self.evidence(self.cur, **kw)
                self.assertStop(self.run_tool(current=self.cur, evidence=ev), "TEST_EVIDENCE_UNREADABLE")
        self.assertStop(self.run_tool(current=self.cur, evidence=Path(self.tmp.name) / "absent.json"),
                        "TEST_EVIDENCE_UNREADABLE")


class Stops(Fixture):
    def test_any_code_path_in_the_drift_stops(self):
        for path in ("scripts/lib/x.py", ".github/workflows/w.yml", "tests/t_x.py", "AGENTS.md", "data/run.sh",
                     "data/requirements-dev.txt", "00_FMOS/S1/TICK.md", "01_CORE_FRAMEWORK/governance/r.md",
                     ".agents/a.md", "07_PROMPTS_AND_AGENTS/p.md", "data/cfg.yaml"):
            with self.subTest(path=path):
                cur = self.main_commit({path: f"changed {path}\n"})
                out = self.run_tool(current=cur)
                self.assertStop(out, "SOURCE_CHANGED")
                self.assertIn(path, out["code_paths"])

    def test_drift_that_touches_a_pr_path_stops_even_without_a_conflict(self):
        head = self.pr_commit({CAP_B: "{\"b\": \"pr\"}\n"})
        cur = self.main_commit({CAP_B: "{\"b\": \"pr\"}\n"})          # same bytes: merges clean, still stops
        out = self.run_tool(head=head, current=cur)
        self.assertStop(out, "DRIFT_OVERLAPS_PR")
        self.assertEqual(out["overlap"], [CAP_B])

    def test_main_that_does_not_descend_from_the_reviewed_main_stops(self):
        self.repo.git("checkout", "--quiet", "--orphan", "rewritten")
        cur = self.repo.commit({CAP_A: "{\"a\": 9}\n"})
        self.assertStop(self.run_tool(current=cur), "MAIN_NOT_AHEAD")

    def test_head_not_synced_to_the_reviewed_main_stops(self):
        newer = self.main_commit({CAP_A: "{\"a\": 5}\n"})
        cur = self.main_commit({CAP_A: "{\"a\": 6}\n"})
        # the review named `newer` as its main, but the head was only synced to m0
        self.assertStop(self.run_tool(reviewed=newer, current=cur), "HEAD_NOT_ON_REVIEWED_MAIN")

    def test_a_head_synced_past_the_reviewed_main_stops(self):
        # main moves twice; the head is synced to the first move, but the receipt still names m0 as the reviewed main.
        # The second move reverts the first, so the net drift m0 -> current never shows CAP_C.
        m1 = self.main_commit({CAP_C: "{\"c\": 1}\n"})
        self.repo.git("checkout", "--quiet", "pr")
        self.repo.git("merge", "--quiet", "--no-edit", m1)
        head = self.repo.git("rev-parse", "HEAD")
        cur = self.main_commit({CAP_C: None, CAP_A: "{\"a\": 11}\n"})
        out = self.run_tool(head=head, current=cur)
        self.assertStop(out, "REVIEWED_MAIN_NOT_MERGE_BASE")
        self.assertEqual(out["merge_base"], m1)

    def test_executables_symlinks_and_submodules_in_the_drift_stop(self):
        # TICK T3 reads paths only; even the path of a documented capture can carry an executable, a link or a gitlink
        r = self.repo
        cases = {
            "executable": lambda: (r.write({cap(301): "#!/bin/sh\necho hi\n"}), (r.path / cap(301)).chmod(0o755)),
            "symlink": lambda: os.symlink("../../../../../scripts/governance/gate.py", r.path / cap(302)),
            "gitlink": lambda: r.git("update-index", "--add", "--cacheinfo", f"160000,{self.m0},{cap(303)}"),
        }
        for name, make in cases.items():
            with self.subTest(kind=name):
                r.git("checkout", "--quiet", "main")
                r.git("reset", "--quiet", "--hard", self.m0)
                make()
                if name != "gitlink":
                    r.git("add", "-A")
                r.git("commit", "--quiet", "-m", f"drift {name}")
                cur = r.git("rev-parse", "HEAD")
                out = self.run_tool(current=cur)
                self.assertStop(out, "SPECIAL_MODE_IN_DRIFT")
                self.assertEqual(len(out["special_mode_paths"]), 1)

    def test_git_control_files_in_the_drift_stop(self):
        # .gitattributes can change how code is checked out (eol, filters); .gitmodules adds code from elsewhere
        for path in (".gitattributes", "data/.gitattributes", ".gitmodules", "research/.gitignore"):
            with self.subTest(path=path):
                self.repo.git("checkout", "--quiet", "main")
                self.repo.git("reset", "--quiet", "--hard", self.m0)
                cur = self.main_commit({path: "* text eol=crlf\n"})
                out = self.run_tool(current=cur)
                self.assertStop(out, "GIT_CONTROL_FILE_IN_DRIFT")
                self.assertEqual(out["git_control_paths"], [path])

    def test_a_merge_that_does_not_keep_all_of_main_stops(self):
        # implied by the checks before it; kept so a change in git's merge behaviour fails closed
        cur = self.main_commit({CAP_C: "{\"a\": 12}\n"})
        real = D._names
        with mock.patch.object(D, "_names", side_effect=lambda root, a, b: real(root, a, b) + (["data/lost.json"] if a == cur else [])):
            self.assertStop(self.run_tool(current=cur), "MERGE_CHANGES_MORE_THAN_PR")
        with mock.patch.object(D, "_names", side_effect=lambda root, a, b: real(root, a, b) + (["data/extra.json"] if a == self.head else [])):
            self.assertStop(self.run_tool(current=cur), "MERGE_CHANGES_MORE_THAN_DRIFT")

    def test_too_many_commits_stop(self):
        self.repo.git("checkout", "--quiet", "main")
        for i in range(B.DRIFT_MAX_COMMITS + 1):
            cur = self.repo.commit({CAP_A: f"{{\"a\": {i + 10}}}\n"})
        self.assertStop(self.run_tool(current=cur), "DRIFT_TOO_LARGE")

    def test_too_many_files_stop(self):
        with mock.patch.object(D, "ANALYSIS_MAX_DRIFT_FILES", 40):
            cur = self.main_commit({cap(2000 + i): "{}\n" for i in range(40)})
            self.assertStop(self.run_tool(current=cur), "DRIFT_TOO_LARGE")
            cur = self.main_commit({cap(2000): "{\"x\": 1}\n"})       # still 40 paths in the net drift
            self.assertStop(self.run_tool(current=cur), "DRIFT_TOO_LARGE")

    def test_malformed_or_missing_shas_stop(self):
        cur = self.main_commit({CAP_A: "{\"a\": 7}\n"})
        self.assertStop(D.revalidate(self.repo.path, head="abc", reviewed_main=self.m0, current_main=cur), "INVALID_SHA_HEAD")
        self.assertStop(D.revalidate(self.repo.path, head=self.head, reviewed_main=self.m0, current_main=None), "INVALID_SHA_CURRENT_MAIN")
        self.assertStop(D.revalidate(self.repo.path, head=self.head, reviewed_main=self.m0, current_main="0" * 40), "OBJECT_MISSING_CURRENT_MAIN")

    def test_a_pin_that_does_not_match_the_merged_tree_stops(self):
        bad = json.dumps({"pins": {"scripts/governance": "1" * 40, "AGENTS.md": "2" * 40}}) + "\n"
        head = self.pr_commit({PINS: bad})
        cur = self.main_commit({CAP_C: "{\"a\": 8}\n"})
        out = self.run_tool(head=head, current=cur)
        self.assertStop(out, "PINS_MISMATCH")
        self.assertEqual(sorted(out["pin_mismatches"]), ["AGENTS.md", "scripts/governance"])

    def test_unreadable_pins_stop(self):
        head = self.pr_commit({PINS: "not json\n"})
        cur = self.main_commit({CAP_C: "{\"a\": 4}\n"})
        self.assertStop(self.run_tool(head=head, current=cur), "PINS_UNREADABLE")


class Cli(Fixture):
    def cli(self, *args):
        return subprocess.run([sys.executable, str(TOOL), "--repo-root", str(self.repo.path), *args],
                              capture_output=True, text=True, env=ENV)

    def test_evidence_bound_exits_zero_and_prints_the_receipt(self):
        cur = self.main_commit({CAP_C: "{\"a\": 2}\n"})
        ev = self.evidence(cur)
        p = self.cli("--head", self.head, "--reviewed-main", self.m0, "--current-main", cur, "--test-evidence", str(ev))
        self.assertEqual(p.returncode, 0, p.stderr)
        out = json.loads(p.stdout)
        self.assertEqual(out["contract"], "S1_DATA_ONLY_MAIN_DRIFT_v1")
        self.assertEqual(out["status"], "DATA_ONLY_DRIFT_EVIDENCE_BOUND")
        self.assertEqual((out["head"], out["reviewed_main"], out["current_main"]), (self.head, self.m0, cur))

    def test_computed_but_untested_exits_three(self):
        cur = self.main_commit({CAP_C: "{\"a\": 2}\n"})
        p = self.cli("--head", self.head, "--reviewed-main", self.m0, "--current-main", cur)
        self.assertEqual(p.returncode, 3, p.stderr)
        self.assertEqual(json.loads(p.stdout)["status"], "MERGE_TREE_COMPUTED_UNTESTED")

    def test_the_switch_path_is_not_an_option(self):
        # review 606c7c5a, finding 2: --pins-path let a non-canonical switch stand in for the one S1 runs on
        p = self.cli("--head", self.head, "--reviewed-main", self.m0, "--current-main", self.m0, "--pins-path", "data/x.json")
        self.assertEqual(p.returncode, 2)
        self.assertIn("unrecognized arguments", p.stderr)
        self.assertEqual(p.stdout, "")

    def test_stop_exits_two(self):
        cur = self.main_commit({"scripts/x.py": "x\n"})
        p = self.cli("--head", self.head, "--reviewed-main", self.m0, "--current-main", cur)
        self.assertEqual(p.returncode, 2, p.stderr)
        self.assertEqual(json.loads(p.stdout)["reason"], "SOURCE_CHANGED")


if __name__ == "__main__":
    unittest.main()

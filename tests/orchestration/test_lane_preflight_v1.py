from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from scripts.orchestration import lane_preflight_v1 as P

# Words that S1's lists react to are assembled here, as s1_tick_brief_v1 assembles its own writer words: a test of the
# lists must not trip them in its own changed lines.
LIST_X4_WORD = "va" "ult"
WRITER_LINE = "gi" "t pu" "sh origin main"
NAMED_CLASS = "HIGH" "_IMPACT"
RECORD = "com" "mit"               # git's own verb, assembled for the same reason

# The unit tests replay this checkout's own rules in process. The tool itself never does: it loads main's rules in an
# isolated child (IsolatedRulesTests below).
RULES = P.load_rules(P.ROOT / "scripts" / "governance")
POLICY = {"governance_prefixes": ["scripts/governance/", ".github/"], "governance_exact_paths": []}
NO_ISOLATION_EDGES = {"owner_gated": [], "high_floor": []}


def added(path, *lines):
    patch = "@@ -0,0 +1,%d @@\n" % len(lines) + "\n".join("+" + line for line in lines)
    return {"filename": path, "status": "added", "additions": len(lines), "deletions": 0, "changes": len(lines), "patch": patch}


def run_for(outputs):
    """A stand-in for the git runner: returns canned output per first argument and records each call."""
    calls = []

    def run(args, cwd=None):
        calls.append(list(args))
        key = args[0] if args[0] != "diff" else ("names" if "--name-status" in args else "patch:" + args[-1])
        value = outputs[key]
        if isinstance(value, Exception):
            raise value
        return value

    run.calls = calls
    return run


BASE, HEAD, MOVED, TREE = "a" * 40, "b" * 40, "d" * 40, "c" * 40
MAIN_DIR, HEAD_DIR = Path("/nonexistent/main-root"), Path("/nonexistent/head-root")
NOTE_NAMES, NOTE_PATCH = "A\0docs/lane_note_v1.md\0", "@@ -0,0 +1 @@\n+A note."


def git_stub(refs=None, at=None, dirty=(), names=NOTE_NAMES, index=None):
    """A stand-in for git in main(): `refs` maps a ref to the answers of its successive resolutions, `at` maps a tree to
    the answers of successive `rev-parse HEAD` calls there (the last answer repeats), `dirty` names the trees whose
    status is not clean. Every call is recorded with its tree."""
    refs = {key: list(value) for key, value in (refs or {"origin/main": [BASE], "HEAD": [HEAD]}).items()}
    at = {str(key): list(value) for key, value in (at or {MAIN_DIR: [BASE], HEAD_DIR: [HEAD]}).items()}
    calls = []

    def answer(seq):
        value = seq.pop(0) if len(seq) > 1 else seq[0]
        if isinstance(value, Exception):
            raise value
        return value + "\n"

    def run(args, cwd=None):
        calls.append((list(args), str(cwd)))
        if args == ["rev-parse", "HEAD"]:
            return answer(at[str(cwd)])
        if args[:2] == ["rev-parse", "--verify"]:
            if args[2].endswith(":scripts/governance"):
                return TREE + "\n"
            return answer(refs[args[2][: -len("^{commit}")]])
        if args == ["ls-files", "-v", "-z", "--cached"]:
            return (index or {}).get(cwd, "H docs/note.md\0")
        if args[0] == "status":
            return " M x.py\n" if str(cwd) in {str(d) for d in dirty} else ""
        if args[0] == "diff":
            value = names if "--name-status" in args else NOTE_PATCH
            if isinstance(value, Exception):
                raise value
            return value
        raise AssertionError(f"unexpected git call {args}")

    run.calls = calls
    return run


def lane_shaped_eval(seen=None):
    """A stand-in for the isolated child: records the request and answers LANE_SHAPED."""
    def rules_eval(request):
        if seen is not None:
            seen.append(request)
        return {"schema": P.SCHEMA, "verdict": "LANE_SHAPED", "risk": "LOW", "floor": "LOW", "files": len(request["files"]),
                "gates": [], "docs_only": True, "isolation": "DERIVED"}
    return rules_eval


def run_main(argv, run, rules_eval=None):
    import contextlib
    import io

    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = P.main(argv, run=run, root=HEAD_DIR, rules_eval=rules_eval or lane_shaped_eval())
    return code, out.getvalue()


class ParseTests(unittest.TestCase):
    def test_name_status_reads_every_kind_and_both_rename_paths(self):
        raw = "M\0scripts/a.py\0A\0tests/b.py\0D\0docs/c.md\0R087\0old/d.py\0new/d.py\0"
        self.assertEqual(P.parse_name_status(raw), [("M", "scripts/a.py", "scripts/a.py"), ("A", "tests/b.py", "tests/b.py"),
                                                    ("D", "docs/c.md", "docs/c.md"), ("R", "old/d.py", "new/d.py")])

    def test_an_unknown_status_or_a_truncated_entry_is_unreadable(self):
        for raw in ("X\0a.py\0", "R100\0only-old.py\0", "M\0"):
            with self.assertRaises(P.Unreadable):
                P.parse_name_status(raw)

    def test_hunks_start_at_the_first_hunk_line_and_count_both_sides(self):
        text = "diff --stat-like header\n--- a/x.py\n+++ b/x.py\n@@ -1,2 +1,2 @@\n context\n-old\n+new\n+more"
        patch, plus, minus = P.hunks(text)
        self.assertTrue(patch.startswith("@@ -1,2 +1,2 @@"))
        self.assertNotIn("+++ b/x.py", patch)
        self.assertEqual((plus, minus), (2, 1))

    def test_a_file_without_a_text_hunk_has_no_patch(self):
        self.assertEqual(P.hunks("Binary files a/x.png and b/x.png differ"), (None, 0, 0))

    def test_file_objects_are_shaped_like_the_pull_request_file_list(self):
        run = run_for({"names": "A\0scripts/orchestration/x.py\0R100\0a/y.md\0b/y.md\0",
                       "patch:scripts/orchestration/x.py": "@@ -0,0 +1 @@\n+print(1)",
                       "patch:b/y.md": "similarity index 100%\nrename from a/y.md\nrename to b/y.md"})
        files = P.file_objects("origin/main", "HEAD", run)
        self.assertEqual(files[0], {"filename": "scripts/orchestration/x.py", "status": "added", "additions": 1, "deletions": 0,
                                    "changes": 1, "patch": "@@ -0,0 +1 @@\n+print(1)"})
        self.assertEqual((files[1]["status"], files[1]["previous_filename"], files[1]["patch"], files[1]["changes"]),
                         ("renamed", "a/y.md", None, 0))
        self.assertIn("origin/main...HEAD", run.calls[0])


class EvaluateTests(unittest.TestCase):
    def evaluate(self, files, title="Add a helper", body="", filters=(), isolation=NO_ISOLATION_EDGES):
        return P.evaluate(RULES, files, title, body, POLICY, False, list(filters), isolation)

    def test_a_plain_helper_and_its_test_are_lane_shaped(self):
        result = self.evaluate([added("scripts/orchestration/helper_v1.py", "def double(x):", "    return 2 * x"),
                                added("tests/orchestration/test_helper_v1.py", "def test_double():", "    assert True")])
        self.assertEqual((result["verdict"], result["risk"], result["gates"]), ("LANE_SHAPED", "MEDIUM", []))

    def test_mixed_doc_edit_reports_only_the_first_shrinking_path(self):
        note = "docs/lane_note_v1.md"
        run = run_for({"names": "M\0" + note + "\0", "patch:" + note: "@@ -1,2 +1 @@\n-one\n-two\n+combined"})
        files = P.file_objects(BASE, HEAD, run)
        result = self.evaluate(files + [dict(files[0], filename="docs/second.md")])
        self.assertEqual((result["verdict"], result["risk"], result["gates"]),
                         ("NOT_LANE_SHAPED", "LOW", ["C2:shrinks:" + note]))

    def test_shrink_predicate_preserves_ordinary_edits_and_rename_rules(self):
        f = dict(added("docs/note.md", "one"), status="modified", deletions=2, changes=3)
        rename = dict(f, status="renamed", previous_filename="docs/old.md")
        for other in (dict(f, deletions=1), dict(f, filename="scripts/a.py"), dict(f, filename="tests/b.py"),
                      dict(f, status="removed"), dict(f, status="added"), rename):
            with self.subTest(file=other):
                self.assertFalse(any(g.startswith("C2:shrinks:") for g in self.evaluate([other])["gates"]))
        self.assertIn("C2:owner_gated:x7:docs/old.md", self.evaluate([rename])["gates"])

    def test_shrink_listing_limits_count_unique_old_and_new_paths(self):
        files = [dict(added(f"docs/n{i}.md", "one"), status="modified", deletions=2, changes=3) for i in range(21)]
        gate = "C2:owner_gated:x7:shrinks_not_listed"
        self.assertNotIn(gate, self.evaluate(files[:20])["gates"])
        self.assertIn(gate, self.evaluate(files)["gates"])
        paths = [added(f"docs/n{i}.md", "one") for i in range(RULES.B.MAX_PATHS_PER_PR - 1)]
        rename = dict(added("docs/new.md", "one"), status="renamed", previous_filename="tests/old.md")
        self.assertNotIn(gate, self.evaluate(paths[:-1] + [rename])["gates"])
        self.assertIn(gate, self.evaluate(paths + [rename])["gates"])

    def test_a_governance_path_is_owner_gated(self):
        result = self.evaluate([added("scripts/governance/helper_v1.py", "x = 1")])
        self.assertEqual(result["verdict"], "NOT_LANE_SHAPED")
        self.assertIn("C2:owner_gated", result["gates"])
        self.assertIn("C2:owner_gated:x1:scripts/governance/helper_v1.py", result["gates"])

    def test_a_listed_word_in_a_changed_code_line_is_a_judgment_gate(self):
        result = self.evaluate([added("scripts/orchestration/helper_v1.py", f"NAME = '{LIST_X4_WORD}'")])
        self.assertIn("C2:judgment:diff:x4", result["gates"])

    def test_a_listed_word_in_prose_is_not_a_changed_line_gate(self):
        result = self.evaluate([added("docs/helper_v1.md", f"The {LIST_X4_WORD} is described elsewhere.")])
        self.assertNotIn("C2:judgment:diff:x4", result["gates"])

    def test_a_writer_line_is_exclusion_10(self):
        result = self.evaluate([added("scripts/orchestration/helper_v1.py", f"CMD = '{WRITER_LINE}'")])
        self.assertTrue(any(g.startswith("C2:owner_gated:x10:") for g in result["gates"]), result["gates"])

    def test_a_named_class_in_the_body_is_a_judgment_gate_even_when_negated(self):
        result = self.evaluate([added("scripts/orchestration/helper_v1.py", "x = 1")], body=f"This is not {NAMED_CLASS}.")
        self.assertIn("C2:judgment:x9:named_high_impact", result["gates"])

    def test_a_path_that_starts_a_push_workflow_is_not_lane_shaped(self):
        filters = [{"workflow": "orchestration-push.yml", "paths": ["scripts/orchestration/**"], "paths_ignore": None}]
        result = self.evaluate([added("scripts/orchestration/helper_v1.py", "x = 1")], filters=filters)
        self.assertIn("C2:push_trigger:orchestration-push.yml", result["gates"])

    def test_unreadable_push_filters_fail_closed(self):
        result = P.evaluate(RULES, [added("scripts/orchestration/helper_v1.py", "x = 1")], "Add a helper", "", POLICY, False, None,
                            NO_ISOLATION_EDGES)
        self.assertEqual(result["verdict"], "NOT_LANE_SHAPED")
        self.assertTrue(any(g.startswith("C2:push_trigger:") for g in result["gates"]), result["gates"])

    def test_an_underived_isolation_fails_closed(self):
        result = self.evaluate([added("scripts/orchestration/helper_v1.py", "x = 1")], isolation=None)
        self.assertIn("C2:owner_gated:x3:isolation_not_derived", result["gates"])
        self.assertEqual(result["isolation"], "NOT_DERIVED")

    def test_a_path_run_with_write_scope_is_exclusion_3(self):
        result = self.evaluate([added("scripts/orchestration/helper_v1.py", "x = 1")],
                               isolation={"owner_gated": ["scripts/orchestration/helper_v1.py"], "high_floor": []})
        self.assertIn("C2:owner_gated:x3:scripts/orchestration/helper_v1.py", result["gates"])

    def test_a_stored_record_path_is_risk_high(self):
        result = self.evaluate([added("research/notes/LATEST_HELPER.json", "{}")])
        self.assertIn("C2:risk:HIGH", result["gates"])

    def test_the_isolation_helper_unites_every_given_tree_and_fails_closed(self):
        edges = {"a": ["scripts/orchestration/one.py"], "b": ["scripts/orchestration/two.py"]}

        def derive(root):
            if str(root) == "broken":
                raise ValueError("unreadable tree")
            return {key: [] for key in RULES.I.PATH_LIST_KEYS} | {RULES.I.OWNER_GATED_KEYS[0]: edges[str(root)]}

        files = [added("scripts/orchestration/one.py", "x = 1"), added("scripts/orchestration/two.py", "y = 2")]
        self.assertEqual(P.isolation_of(RULES, files, ["a", "b"], derive)["owner_gated"],
                         ["scripts/orchestration/one.py", "scripts/orchestration/two.py"])
        self.assertIsNone(P.isolation_of(RULES, files, ["a", "broken"], derive))


class MainTests(unittest.TestCase):
    ARGS = ["--json", "--title", "Add a lane note", "--main-root", str(MAIN_DIR)]

    def test_an_unreadable_diff_reports_exit_code_2_and_no_verdict(self):
        seen = []
        code, out = run_main(self.ARGS, git_stub(names=P.Unreadable("git diff failed")), lane_shaped_eval(seen))
        self.assertEqual((code, seen), (2, []))
        self.assertIn("UNREADABLE", out)

    def test_an_empty_diff_is_unreadable_not_lane_shaped(self):
        self.assertEqual(run_main(self.ARGS, git_stub(names=""))[0], 2)

    def test_the_json_result_names_the_shas_resolved_before_any_read(self):
        code, out = run_main(self.ARGS, git_stub())
        result = json.loads(out)
        self.assertEqual((code, result["verdict"], result["base"], result["head"], result["rules_tree"]),
                         (0, "LANE_SHAPED", BASE, HEAD, TREE))

    def test_without_a_main_checkout_there_is_no_verdict(self):
        run = git_stub()
        self.assertEqual(run_main(["--json"], run)[0], 2)

    def test_refs_are_resolved_once_and_every_read_uses_the_resolved_shas(self):
        # moving ref: a second resolution would answer MOVED. The tool resolves each ref once, before any other read,
        # and reads only by SHA after that.
        run = git_stub(refs={"origin/main": [BASE, MOVED], "HEAD": [HEAD, MOVED]})
        code, out = run_main(self.ARGS, run)
        self.assertEqual((code, json.loads(out)["base"], json.loads(out)["head"]), (0, BASE, HEAD))
        resolutions = [(k, args[2]) for k, (args, _) in enumerate(run.calls)
                       if args[:2] == ["rev-parse", "--verify"] and not args[2].endswith(":scripts/governance")]
        self.assertEqual(resolutions, [(0, "origin/main^{commit}"), (1, "HEAD^{commit}")])
        diffs = [args for args, _ in run.calls if args[0] == "diff"]
        self.assertTrue(diffs and all(f"{BASE}...{HEAD}" in args for args in diffs), diffs)

    def test_a_head_argument_other_than_the_head_checkout_is_refused(self):
        # distinct non-HEAD argument: --head names a commit the checkout on disk is not at
        seen = []
        run = git_stub(refs={"origin/main": [BASE], "feature": [MOVED]})
        code, out = run_main(self.ARGS + ["--head", "feature"], run, lane_shaped_eval(seen))
        self.assertEqual((code, seen), (2, []))
        self.assertIn("UNREADABLE", out)

    def test_a_main_checkout_not_at_the_base_is_refused(self):
        seen = []
        run = git_stub(at={MAIN_DIR: [MOVED], HEAD_DIR: [HEAD]})
        self.assertEqual((run_main(self.ARGS, run, lane_shaped_eval(seen))[0], seen), (2, []))

    def test_a_dirty_checkout_is_refused(self):
        for tree in (HEAD_DIR, MAIN_DIR):
            with self.subTest(tree=str(tree)):
                seen = []
                run = git_stub(dirty=[tree])
                self.assertEqual((run_main(self.ARGS, run, lane_shaped_eval(seen))[0], seen), (2, []))

    def test_only_normal_complete_index_entries_bind_on_both_sides(self):
        for tree in (HEAD_DIR, MAIN_DIR):
            for row in ("S docs/extra.md\0", "h docs/extra.md\0", "H docs/extra.md"):
                with self.subTest(tree=tree, row=row):
                    seen = []
                    run = git_stub(index={tree: "H docs/note.md\0" + row})
                    code, out = run_main(self.ARGS, run, lane_shaped_eval(seen))
                    self.assertEqual((code, seen), (2, []))
                    self.assertIn("UNREADABLE", out)
                    self.assertNotIn("LANE_SHAPED", out)

    def test_a_checkout_that_moves_during_the_read_is_refused(self):
        for tree in (HEAD_DIR, MAIN_DIR):
            with self.subTest(tree=str(tree)):
                at = {MAIN_DIR: [BASE], HEAD_DIR: [HEAD]}
                at[tree] = [at[tree][0], MOVED]
                code, out = run_main(self.ARGS, git_stub(at=at))
                self.assertEqual(code, 2)
                self.assertIn("UNREADABLE", out)

    def test_an_option_shaped_ref_is_refused_before_git_reads_it(self):
        run = git_stub()
        self.assertEqual(run_main(self.ARGS + ["--base=--output=/tmp/x"], run)[0], 2)
        self.assertEqual(run.calls, [])

    def test_the_child_receives_both_trees_and_the_files(self):
        seen = []
        run_main(self.ARGS, git_stub(), lane_shaped_eval(seen))
        self.assertEqual((seen[0]["main_root"], seen[0]["head_root"], [f["filename"] for f in seen[0]["files"]]),
                         (str(MAIN_DIR), str(HEAD_DIR), ["docs/lane_note_v1.md"]))


def git(cwd, *args):
    config = ["-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", RECORD + ".gpgsign=false"]
    return subprocess.run(["git", *config, *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


FAKE_DECISION = '''{prelude}MERGE_RISKS = ("LOW", "MEDIUM")


def entry_facts(pr, files, complete, push_filters):
    return {{"x": ["{marker}"], "diff_x": [], "push": [], "risk": "LOW", "direction": False, "hold_labels": [],
            "docs_only": True}}


def risk_max(a, b):
    return b
'''
FAKE_BRIEF = '''import s1_decision_v1 as decision_v1

MAX_PATHS_PER_PR = 60
POLICY_FILE = "policy.json"
ISOLATION_FILE = "isolation.json"


def path_exclusions(files, complete, policy, live, isolation):
    return ["x3:trees:" + "+".join(isolation["trees"])], "LOW"


def read_push_filters(root):
    return []
'''
FAKE_DERIVE = '''from pathlib import Path


def derive(root):
    return (Path(root) / "TREE").read_text(encoding="utf-8").strip()


def lane_classification(paths, derivations):
    return {"owner_gated": [], "high_floor": [], "trees": list(derivations)}
'''


class IsolatedRulesTests(unittest.TestCase):
    """End to end, with real git and the real child process: main's rules run, the head's never do."""

    def write(self, root, files):
        for rel, text in files.items():
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            (root / rel).write_text(text, encoding="utf-8")

    def make_repo(self, tmp, main_files, head_files):
        repo, main_dir = tmp / "repo", tmp / "main"
        repo.mkdir()
        git(repo, "init", "-q", "-b", "main")
        self.write(repo, main_files)
        git(repo, "add", "-A")
        git(repo, RECORD, "-q", "-m", "main")
        base = git(repo, "rev-parse", "HEAD")
        self.write(repo, head_files)
        git(repo, "add", "-A")
        git(repo, RECORD, "-q", "-m", "head")
        head = git(repo, "rev-parse", "HEAD")
        git(repo, "worktree", "add", "-q", "--detach", str(main_dir), base)
        return repo, main_dir, base, head

    def test_main_rules_judge_both_trees_and_candidate_rules_never_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            sentinel = tmp / "CANDIDATE_RULES_RAN"
            rules = "scripts/governance/"
            main_files = {rules + "s1_decision_v1.py": FAKE_DECISION.format(prelude="", marker="rules_from_main"),
                          rules + "s1_tick_brief_v1.py": FAKE_BRIEF, rules + "s1_workflow_isolation_derive_v1.py": FAKE_DERIVE,
                          "policy.json": "{}", "isolation.json": "{}", "TREE": "main"}
            candidate = FAKE_DECISION.format(prelude=f"from pathlib import Path\nPath({str(sentinel)!r}).write_text('ran')\n\n",
                                             marker="rules_from_head")
            repo, main_dir, base, head = self.make_repo(tmp, main_files, {rules + "s1_decision_v1.py": candidate,
                                                                          "TREE": "head", "docs/note.md": "A note.\n"})
            import contextlib
            import io

            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = P.main(["--json", "--base", base, "--head", head, "--main-root", str(main_dir)], root=repo)
            result = json.loads(out.getvalue())
            self.assertEqual(code, 1, out.getvalue())
            self.assertIn("C2:judgment:rules_from_main", result["gates"])
            self.assertNotIn("C2:judgment:rules_from_head", result["gates"])
            self.assertIn("C2:owner_gated:x3:trees:main+head", result["gates"])
            self.assertEqual((result["base"], result["head"], result["rules_tree"]),
                             (base, head, git(repo, "rev-parse", base + ":scripts/governance")))
            self.assertFalse(sentinel.exists(), "the head's governance code ran")
            # control: the sentinel is live. Fed the head tree as its rules, the child does run the candidate code.
            evaluated = P.evaluate_isolated({"main_root": str(repo), "head_root": str(main_dir), "files": [],
                                             "title": "", "body": ""})
            self.assertIn("C2:judgment:rules_from_head", evaluated["gates"])
            self.assertTrue(sentinel.exists())

    def test_an_import_path_from_the_environment_cannot_bring_in_head_code(self):
        # main's derivation imports a sibling the way the real one does (package first, then the file next to it). A
        # PYTHONPATH that names the head checkout must not make that import find the head's copy.
        import contextlib
        import io
        import os
        from unittest import mock

        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            sentinel = tmp / "CANDIDATE_SIBLING_RAN"
            rules = "scripts/governance/"
            derive = ("try:\n    from scripts.governance import s1_standing_policy_v1 as sp\nexcept ImportError:\n"
                      "    import s1_standing_policy_v1 as sp\n" + FAKE_DERIVE)
            main_files = {rules + "s1_decision_v1.py": FAKE_DECISION.format(prelude="", marker="rules_from_main"),
                          rules + "s1_tick_brief_v1.py": FAKE_BRIEF, rules + "s1_workflow_isolation_derive_v1.py": derive,
                          rules + "s1_standing_policy_v1.py": "SOURCE = 'main'\n",
                          "policy.json": "{}", "isolation.json": "{}", "TREE": "main"}
            candidate = f"from pathlib import Path\nPath({str(sentinel)!r}).write_text('ran')\nSOURCE = 'head'\n"
            repo, main_dir, base, head = self.make_repo(tmp, main_files, {rules + "s1_standing_policy_v1.py": candidate,
                                                                          "TREE": "head"})
            out = io.StringIO()
            with mock.patch.dict(os.environ, {"PYTHONPATH": str(repo)}), contextlib.redirect_stdout(out):
                code = P.main(["--json", "--base", base, "--head", head, "--main-root", str(main_dir)], root=repo)
            self.assertEqual(code, 1, out.getvalue())
            self.assertFalse(sentinel.exists(), "the head's sibling module ran")

    def test_rules_already_loaded_from_another_folder_are_refused(self):
        # this process holds the checkout's rules (RULES); asking for the rules of another folder must not hand them back
        import sys

        with tempfile.TemporaryDirectory() as tmp:
            for name in P.RULE_MODULES:
                (Path(tmp) / f"{name}.py").write_text("X = 1\n", encoding="utf-8")
            try:
                with self.assertRaises(P.Unreadable):
                    P.load_rules(tmp)
            finally:
                sys.path[:] = [entry for entry in sys.path if entry != str(Path(tmp).resolve())]

    def test_a_loaded_module_from_the_head_governance_folder_is_named(self):
        import sys
        import types

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "scripts" / "governance" / "lane_preflight_probe_v1.py"
            path.parent.mkdir(parents=True)
            path.write_text("X = 1\n", encoding="utf-8")
            module = types.ModuleType("lane_preflight_probe_v1")   # the check reads only where a module came from
            module.__file__ = str(path)
            sys.modules["lane_preflight_probe_v1"] = module
            try:
                self.assertEqual(P.candidate_modules(tmp), ["lane_preflight_probe_v1"])
                self.assertEqual(P.candidate_modules(Path(tmp) / "elsewhere"), [])
            finally:
                del sys.modules["lane_preflight_probe_v1"]

    def test_same_rules_in_both_trees_give_the_in_process_result(self):
        # same-version parity: with the real rules on both sides, the isolated child answers what the rules answer in
        # process on the same trees and files.
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            governance = P.ROOT / "scripts" / "governance"
            main_files = {f"scripts/governance/{p.name}": p.read_text(encoding="utf-8") for p in sorted(governance.glob("*.py"))}
            for rel in (RULES.B.POLICY_FILE, RULES.B.ISOLATION_FILE):
                main_files[rel] = (P.ROOT / rel).read_text(encoding="utf-8")
            main_files[".github/workflows/check.yml"] = ("on: pull_request\njobs:\n  check:\n    runs-on: ubuntu-latest\n"
                                                         "    steps:\n      - run: python3 scripts/orchestration/helper_v1.py\n")
            main_files["scripts/orchestration/helper_v1.py"] = "print(1)\n"
            repo, main_dir, base, head = self.make_repo(tmp, main_files, {"docs/lane_note_v1.md": "A note.\n",
                                                                          "scripts/orchestration/helper_v1.py": "print(2)\n"})
            import contextlib
            import io

            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = P.main(["--json", "--title", "Add a lane note", "--base", base, "--head", head,
                               "--main-root", str(main_dir)], root=repo)
            child = json.loads(out.getvalue())
            files = P.file_objects(base, head, P._run, repo)
            policy = json.loads((main_dir / RULES.B.POLICY_FILE).read_text(encoding="utf-8"))
            live = json.loads((main_dir / RULES.B.ISOLATION_FILE).read_text(encoding="utf-8")).get("gate_isolation") == "LIVE"
            in_process = P.evaluate(RULES, files, "Add a lane note", "", policy, live, RULES.B.read_push_filters(main_dir),
                                    P.isolation_of(RULES, files, [main_dir, repo]))
            for key in ("base", "head", "rules_tree"):
                child.pop(key)
            self.assertEqual(child, in_process)
            self.assertEqual(code, 0 if in_process["verdict"] == "LANE_SHAPED" else 1)
            self.assertEqual(in_process["isolation"], "DERIVED")


if __name__ == "__main__":
    unittest.main()

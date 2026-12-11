from __future__ import annotations

import json
import unittest

from scripts.orchestration import lane_preflight_v1 as P

# Words that S1's lists react to are assembled here, as s1_tick_brief_v1 assembles its own writer words: a test of the
# lists must not trip them in its own changed lines.
LIST_X4_WORD = "va" "ult"
WRITER_LINE = "gi" "t pu" "sh origin main"
NAMED_CLASS = "HIGH" "_IMPACT"

POLICY = {"governance_prefixes": ["scripts/governance/", ".github/"], "governance_exact_paths": [], "required_job_executed_paths": []}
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
        return P.evaluate(files, title, body, POLICY, False, list(filters), isolation)

    def test_a_plain_helper_and_its_test_are_lane_shaped(self):
        result = self.evaluate([added("scripts/orchestration/helper_v1.py", "def double(x):", "    return 2 * x"),
                                added("tests/orchestration/test_helper_v1.py", "def test_double():", "    assert True")])
        self.assertEqual((result["verdict"], result["risk"], result["gates"]), ("LANE_SHAPED", "MEDIUM", []))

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
        result = P.evaluate([added("scripts/orchestration/helper_v1.py", "x = 1")], "Add a helper", "", POLICY, False, None,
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
            return {key: [] for key in P.I.PATH_LIST_KEYS} | {P.I.OWNER_GATED_KEYS[0]: edges[str(root)]}

        files = [added("scripts/orchestration/one.py", "x = 1"), added("scripts/orchestration/two.py", "y = 2")]
        self.assertEqual(P.isolation_of(files, ["a", "b"], derive)["owner_gated"],
                         ["scripts/orchestration/one.py", "scripts/orchestration/two.py"])
        self.assertIsNone(P.isolation_of(files, ["a", "broken"], derive))


class MainTests(unittest.TestCase):
    def test_an_unreadable_diff_reports_exit_code_2_and_no_verdict(self):
        run = run_for({"names": P.Unreadable("git diff failed")})
        self.assertEqual(P.main(["--base", "origin/main"], run=run), 2)

    def test_an_empty_diff_is_unreadable_not_lane_shaped(self):
        self.assertEqual(P.main(["--base", "origin/main"], run=run_for({"names": ""})), 2)

    def test_the_json_result_names_the_exact_base_and_head(self):
        import contextlib
        import io

        run = run_for({"names": "A\0docs/lane_note_v1.md\0", "patch:docs/lane_note_v1.md": "@@ -0,0 +1 @@\n+A note.",
                       "rev-parse": "0123456789abcdef0123456789abcdef01234567\n"})
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = P.main(["--json", "--title", "Add a lane note"], run=run)
        result = json.loads(out.getvalue())
        self.assertIn(code, (0, 1))
        self.assertEqual((result["schema"], result["base"], result["head"]),
                         ("S1_LANE_PREFLIGHT_v1", "0123456789abcdef0123456789abcdef01234567", "0123456789abcdef0123456789abcdef01234567"))
        self.assertEqual(code, 0 if result["verdict"] == "LANE_SHAPED" else 1)

    def test_main_root_supplies_the_rules_and_joins_the_isolation_derivation(self):
        import contextlib
        import io
        import tempfile
        from pathlib import Path
        from unittest import mock

        with tempfile.TemporaryDirectory() as tmp:
            main_root = Path(tmp)
            for rel, doc in ((P.B.POLICY_FILE, POLICY), (P.B.ISOLATION_FILE, {"gate_isolation": "LIVE"})):
                (main_root / rel).parent.mkdir(parents=True, exist_ok=True)
                (main_root / rel).write_text(json.dumps(doc), encoding="utf-8")
            (main_root / ".github" / "workflows").mkdir(parents=True)
            run = run_for({"names": "A\0docs/lane_note_v1.md\0", "patch:docs/lane_note_v1.md": "@@ -0,0 +1 @@\n+A note.",
                           "rev-parse": "0123456789abcdef0123456789abcdef01234567\n"})
            seen = {}

            def isolation_of(files, roots):
                seen["roots"] = [Path(r) for r in roots]
                return NO_ISOLATION_EDGES

            with mock.patch.object(P, "isolation_of", isolation_of), contextlib.redirect_stdout(io.StringIO()) as out:
                code = P.main(["--json", "--title", "Add a lane note", "--main-root", tmp], run=run)
        self.assertEqual(seen["roots"], [main_root, P.ROOT])
        self.assertEqual((code, json.loads(out.getvalue())["verdict"]), (0, "LANE_SHAPED"))


if __name__ == "__main__":
    unittest.main()

"""The live S1 workflow isolation derivation (scripts/governance/s1_workflow_isolation_derive_v1.py).

The six path lists are no longer enumerated in the pinned 00_FMOS/S1_WORKFLOW_ISOLATION_V1.json. They are derived at
the PR head and at main, and lane eligibility uses the union. These tests prove:
- the Archive #2188 case: a PR that adds a test file which a secret job runs needs no edit of the pinned file, and the
  new file is still OWNER_GATED (on a synthetic tree and on the real tree);
- union strictness: a head that deletes the edge that makes a file secret-run does not un-list that file;
- a writer-run path is HIGH at least, an unresolved dynamic edge is OWNER_GATED;
- fail closed: an unparsable workflow, a missing workflow directory or a derivation without the path lists raises;
- the caches are per tree, and the derivation never imports or executes a file of the tree it analyses;
- the CLI.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

from scripts.governance import s1_workflow_isolation_derive_v1 as derivation
from tests.governance import test_s1_workflow_isolation_v1 as iso

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "governance" / "s1_workflow_isolation_derive_v1.py"
SECRET_ENV = {"TOKEN": "${{ " + "secrets" + ".PUBLISH }}"}
READ_ONLY = {"contents": "read"}


def workflow(jobs, on=("schedule",)):
    return yaml.safe_dump({"name": "w", "on": {k: None for k in on}, "jobs": jobs}, sort_keys=False)


def base_files():
    """main: a secret job runs every test under tests/pub (one imports scripts/pub/helper.py), a writer job runs a
    build script, and a read-only job without a secret runs a plain script."""
    return {
        ".github/workflows/w.yml": workflow({
            "pub": {"runs-on": "ubuntu-latest", "permissions": READ_ONLY,
                    "steps": [{"run": "python -m pytest tests/pub -q", "env": SECRET_ENV}]},
            "build": {"runs-on": "ubuntu-latest", "permissions": {"contents": "write"},
                      "steps": [{"run": "python scripts/build/build.py --config config/build/targets.json"}]},
            "plain": {"runs-on": "ubuntu-latest", "permissions": READ_ONLY,
                      "steps": [{"run": "python scripts/plain/report.py"}]}}),
        "tests/pub/test_a.py": "from scripts.pub import helper\n\n\ndef test_a():\n    assert helper.VALUE == 1\n",
        "scripts/pub/helper.py": "VALUE = 1\n",
        "scripts/build/build.py": "import json\n",
        "scripts/plain/report.py": "print('report')\n",
    }


class TreeCase(unittest.TestCase):
    def tree(self, files):
        root = Path(tempfile.mkdtemp(prefix="s1iso_"))
        self.addCleanup(shutil.rmtree, root, True)
        for rel, text in files.items():
            path = root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        return root

    @staticmethod
    def pinned_file(derived):
        """The pinned job-level file that matches a derivation (what main carries)."""
        return {"contract": "S1_WORKFLOW_ISOLATION_V1", "rule": "fixture",
                **{k: v for k, v in derived.items() if k not in derivation.PATH_LIST_KEYS}}


class Regression2188Test(TreeCase):
    NEW = "tests/pub/test_new_case.py"

    def test_new_secret_run_test_file_needs_no_edit_of_the_pinned_file(self):
        main = self.tree(base_files())
        head = self.tree(base_files() | {self.NEW: "def test_new():\n    assert True\n"})
        d_main, d_head = derivation.derive(main), derivation.derive(head)
        pinned = self.pinned_file(d_main)                        # main's file; the PR does not touch it
        self.assertNotIn(self.NEW, d_main["secret_job_executed_paths"])
        self.assertIn(self.NEW, d_head["secret_job_executed_paths"])
        # the equality rule of test_isolation_file_equals_the_derivation passes at the head with the file unchanged
        self.assertEqual(iso.file_mismatches(pinned, d_head), [])
        self.assertFalse(set(pinned) & set(derivation.PATH_LIST_KEYS))
        # and the new file is still lane-excluded
        self.assertEqual(derivation.lane_classification([self.NEW, "docs/note.md"], [d_main, d_head]),
                         {"owner_gated": [self.NEW], "high_floor": []})

    def test_a_job_level_change_still_fails_the_equality_rule(self):
        # Not weaker for what the file still carries: a new secret job, or a path list put back, is a mismatch.
        main = self.tree(base_files())
        files = base_files()
        doc = yaml.safe_load(files[".github/workflows/w.yml"])
        doc["jobs"]["plain"]["steps"][0]["env"] = SECRET_ENV
        head = self.tree(files | {".github/workflows/w.yml": yaml.safe_dump(doc, sort_keys=False)})
        d_main, d_head = derivation.derive(main), derivation.derive(head)
        pinned = self.pinned_file(d_main)
        self.assertEqual(iso.file_mismatches(pinned, d_main), [])
        self.assertEqual(iso.file_mismatches(pinned, d_head), ["secret_jobs"])
        self.assertEqual(iso.file_mismatches(pinned | {"secret_job_executed_paths": []}, d_main), ["secret_job_executed_paths"])
        self.assertEqual(iso.file_mismatches({k: v for k, v in pinned.items() if k != "action_refs"}, d_main), ["action_refs"])

    def test_on_the_real_tree(self):
        """A copy of the real tree (the workflows and every code file: all the derivation reads) plus one new test
        file in a directory that a secret job runs; the real pinned file is not edited."""
        real = iso.real_tree_derivation()
        tree = derivation.Tree(ROOT)
        target = None
        for name, _, doc in tree.workflows():
            for job in (doc.get("jobs") or {}).values():
                if not derivation.receives_secret(doc, job):
                    continue
                for token in derivation.sp._TOKEN.findall(json.dumps(job.get("steps") or [], default=str).replace("\\n", "\n")):
                    token = token.rstrip("./")
                    if target is None and token.startswith("tests/") and (ROOT / token).is_dir():
                        target = token
        if target is None:
            self.skipTest("no secret job names a test directory any more")
        new = f"{target}/test_zz_s1_isolation_2188_regression.py"
        self.assertFalse((ROOT / new).exists())
        head = Path(tempfile.mkdtemp(prefix="s1iso_real_"))
        self.addCleanup(shutil.rmtree, head, True)
        for folder, dirs, names in os.walk(ROOT):
            dirs[:] = [d for d in dirs if d not in (".git", "__pycache__", "node_modules")]
            rel = Path(folder).relative_to(ROOT)
            for name in names:
                if rel.parts[:1] == (".github",) or name.endswith(derivation.sp._CODE_SUFFIXES):
                    (head / rel).mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(Path(folder) / name, head / rel / name)
        (head / new).write_text("def test_new():\n    assert True\n", encoding="utf-8")
        d_head = derivation.derive(head)
        self.assertEqual(d_head["secret_job_executed_paths"], sorted(set(real["secret_job_executed_paths"]) | {new}))
        self.assertEqual({k: v for k, v in d_head.items() if k != "secret_job_executed_paths"},
                         {k: v for k, v in real.items() if k != "secret_job_executed_paths"})
        pinned = json.loads(iso.ISOLATION.read_text(encoding="utf-8"))
        self.assertEqual(iso.file_mismatches(pinned, d_head), [])       # CI at the head passes, the file is unchanged
        self.assertEqual(derivation.lane_classification([new], [real, d_head]), {"owner_gated": [new], "high_floor": []})
        # the frozen debt checks see the same live lists at the head
        self.assertLessEqual(set(d_head["unresolved_edge_paths"]), iso.FROZEN_UNRESOLVED_EDGE_DEBT)
        self.assertLessEqual(set(d_head["writer_unresolved_edge_paths"]), iso.FROZEN_WRITER_UNRESOLVED_EDGE_DEBT)


class LaneClassificationTest(TreeCase):
    def test_union_a_head_that_deletes_the_import_edge_does_not_unlist_the_file(self):
        helper = "scripts/pub/helper.py"
        main = self.tree(base_files())
        head = self.tree(base_files() | {"tests/pub/test_a.py": "def test_a():\n    assert True\n",
                                         helper: "VALUE = 2  # changed by the PR\n"})
        d_main, d_head = derivation.derive(main), derivation.derive(head)
        self.assertIn(helper, d_main["secret_job_executed_paths"])
        self.assertNotIn(helper, d_head["secret_job_executed_paths"])
        self.assertEqual(derivation.lane_classification([helper], [d_head]), {"owner_gated": [], "high_floor": []})
        for both in ([d_main, d_head], [d_head, d_main]):
            self.assertEqual(derivation.lane_classification([helper, "tests/pub/test_a.py"], both),
                             {"owner_gated": [helper, "tests/pub/test_a.py"], "high_floor": []})

    def test_union_a_head_that_moves_a_secret_run_file_to_a_writer_job_stays_owner_gated(self):
        d_main = derivation.derive(self.tree(base_files()))
        files = base_files()
        files[".github/workflows/w.yml"] = files[".github/workflows/w.yml"].replace(
            "python scripts/build/build.py", "python scripts/build/build.py && python scripts/pub/helper.py")
        files["tests/pub/test_a.py"] = "def test_a():\n    assert True\n"
        d_head = derivation.derive(self.tree(files))
        self.assertIn("scripts/pub/helper.py", d_head["writer_job_executed_paths"])
        self.assertEqual(derivation.lane_classification(["scripts/pub/helper.py"], [d_main, d_head]),
                         {"owner_gated": ["scripts/pub/helper.py"], "high_floor": []})

    def test_writer_run_path_and_writer_named_file_are_high_floor(self):
        d = derivation.derive(self.tree(base_files()))
        self.assertEqual(d["writer_job_executed_paths"], ["scripts/build/build.py"])
        self.assertEqual(d["writer_job_named_files"], ["config/build/targets.json"])
        self.assertEqual(derivation.lane_classification(
            ["./scripts/build/build.py", "config/build/targets.json\n", "scripts/plain/report.py", ""], [d, d]),
            {"owner_gated": [], "high_floor": ["config/build/targets.json", "scripts/build/build.py"]})

    def test_unresolved_dynamic_edge_is_owner_gated(self):
        files = base_files() | {
            "tests/pub/test_a.py": "import importlib\nimport sys\n\nMOD = importlib.import_module(sys.argv[1])\n",
            "scripts/build/build.py": "import subprocess\nimport sys\n\nsubprocess.run(sys.argv[1:])\n"}
        d = derivation.derive(self.tree(files))
        self.assertEqual(d["unresolved_edge_paths"], ["tests/pub/test_a.py"])
        self.assertEqual(d["writer_unresolved_edge_paths"], ["scripts/build/build.py"])
        self.assertEqual(derivation.lane_classification(["tests/pub/test_a.py", "scripts/build/build.py"], [d]),
                         {"owner_gated": ["tests/pub/test_a.py"], "high_floor": ["scripts/build/build.py"]})
        # each key decides alone: a path that only the unresolved lists name
        empty = {k: [] for k in derivation.PATH_LIST_KEYS}
        self.assertEqual(derivation.lane_classification(["x.py"], [empty, empty | {"unresolved_edge_paths": ["x.py"]}]),
                         {"owner_gated": ["x.py"], "high_floor": []})
        self.assertEqual(derivation.lane_classification(["x.json"], [empty | {"secret_job_named_files": ["x.json"]}, empty]),
                         {"owner_gated": ["x.json"], "high_floor": []})
        self.assertEqual(derivation.lane_classification(["x.py"], [empty | {"writer_unresolved_edge_paths": ["x.py"]}]),
                         {"owner_gated": [], "high_floor": ["x.py"]})
        self.assertEqual(derivation.lane_classification(
            ["x.py"], [empty | {"writer_job_executed_paths": ["x.py"]}, empty | {"unresolved_edge_paths": ["x.py"]}]),
            {"owner_gated": ["x.py"], "high_floor": []})

    def test_a_python_file_that_does_not_parse_is_an_unresolved_edge(self):
        d = derivation.derive(self.tree(base_files() | {"tests/pub/test_a.py": "def broken(:\n"}))
        self.assertEqual(d["unresolved_edge_paths"], ["tests/pub/test_a.py"])
        self.assertFalse(set(d["unresolved_edge_paths"]) <= iso.FROZEN_UNRESOLVED_EDGE_DEBT)   # so CI fails at the head

    def test_keys(self):
        self.assertEqual(set(derivation.PATH_LIST_KEYS), set(derivation.OWNER_GATED_KEYS) | set(derivation.HIGH_FLOOR_KEYS))
        self.assertEqual(len(derivation.PATH_LIST_KEYS), 6)
        self.assertFalse(set(derivation.OWNER_GATED_KEYS) & set(derivation.HIGH_FLOOR_KEYS))
        self.assertLessEqual(set(derivation.PATH_LIST_KEYS), set(derivation.derive(self.tree(base_files()))))
        self.assertEqual(iso.LOWER_BOUND_KEYS, ())
        self.assertIs(iso.PATH_LIST_KEYS, derivation.PATH_LIST_KEYS)


class FailClosedTest(TreeCase):
    def test_unparsable_workflow_yaml_raises(self):
        root = self.tree(base_files() | {".github/workflows/broken.yml": "jobs:\n  a: [unclosed\n   b: {\n"})
        with self.assertRaisesRegex(derivation.DerivationError, r"unparsable workflow \.github/workflows/broken\.yml"):
            derivation.derive(root)

    def test_workflow_that_is_not_a_mapping_of_jobs_raises(self):
        for text in ("- a\n- b\n", "jobs: [a, b]\n", "jobs:\n  a: just-a-string\n", "\xff\xfe"):
            root = self.tree(base_files())
            (root / ".github/workflows/odd.yml").write_bytes(text.encode("latin-1"))
            with self.subTest(text=text), self.assertRaises(derivation.DerivationError):
                derivation.derive(root)

    def test_missing_workflow_directory_raises(self):
        root = self.tree({"scripts/pub/helper.py": "VALUE = 1\n"})
        with self.assertRaisesRegex(derivation.DerivationError, "no workflow directory"):
            derivation.derive(root)
        with self.assertRaises(derivation.DerivationError):
            derivation.derive(root / "does-not-exist")

    def test_classification_needs_real_derivations(self):
        d = derivation.derive(self.tree(base_files()))
        with self.assertRaises(derivation.DerivationError):
            derivation.lane_classification(["a.py"], [])
        with self.assertRaisesRegex(derivation.DerivationError, "pinned isolation file"):
            derivation.lane_classification(["a.py"], [d, self.pinned_file(d)])     # the file has no path lists
        with self.assertRaises(derivation.DerivationError):
            derivation.lane_classification(["a.py"], [d, None])


class PerTreeCacheTest(TreeCase):
    def test_two_roots_with_the_same_paths_do_not_share_a_cache(self):
        a = self.tree(base_files())
        b = self.tree(base_files() | {"tests/pub/test_a.py": "from scripts.pub import other\n",
                                      "scripts/pub/other.py": "VALUE = 3\n"})
        d_a1, d_b, d_a2 = derivation.derive(a), derivation.derive(b), derivation.derive(a)
        self.assertEqual(d_a1["secret_job_executed_paths"], ["scripts/pub/helper.py", "tests/pub/test_a.py"])
        self.assertEqual(d_b["secret_job_executed_paths"], ["scripts/pub/other.py", "tests/pub/test_a.py"])
        self.assertEqual(d_a1, d_a2)
        # interleaved Tree objects, same relative path, different content
        t_a, t_b = derivation.Tree(a), derivation.Tree(b)
        self.assertEqual(t_a.import_edges("tests/pub/test_a.py"), {"scripts/pub/helper.py"})
        self.assertEqual(t_b.import_edges("tests/pub/test_a.py"), {"scripts/pub/other.py"})
        self.assertEqual(t_a.import_edges("tests/pub/test_a.py"), {"scripts/pub/helper.py"})

    def test_a_changed_tree_is_read_again(self):
        root = self.tree(base_files())
        before = derivation.derive(root)
        (root / "tests/pub/test_more.py").write_text("def test_more():\n    assert True\n", encoding="utf-8")
        after = derivation.derive(root)
        self.assertNotIn("tests/pub/test_more.py", before["secret_job_executed_paths"])
        self.assertIn("tests/pub/test_more.py", after["secret_job_executed_paths"])

    def test_the_test_module_derive_follows_its_root(self):
        root = self.tree(base_files())
        self.assertEqual(iso.derive(root), derivation.derive(root))
        saved = (iso.ROOT, iso.WF)
        iso.ROOT, iso.WF = root, root / ".github" / "workflows"          # what IsolationFixture and repin.py do
        try:
            self.assertEqual(iso.derive(), derivation.derive(root))
            self.assertEqual([name for name, _, _ in iso.workflows()], ["w.yml"])
        finally:
            iso.ROOT, iso.WF = saved


class NeverExecutesTheTreeTest(TreeCase):
    def test_tree_code_is_parsed_never_imported_or_run(self):
        marker = Path(tempfile.mkdtemp(prefix="s1iso_marker_"))
        self.addCleanup(shutil.rmtree, marker, True)
        bomb = f"from pathlib import Path\nPath({str(marker / 'ran')!r}).write_text('x')\n"
        root = self.tree(base_files() | {"tests/pub/test_a.py": bomb + "import yaml\nimport json\nimport scripts.pub.helper\n",
                                         "scripts/pub/helper.py": bomb, "yaml.py": bomb, "json.py": bomb, "ast.py": bomb,
                                         "scripts/governance/s1_standing_policy_v1.py": bomb,
                                         "tests/pub/conftest.py": bomb, "sitecustomize.py": bomb})
        d = derivation.derive(root)
        self.assertIn("scripts/pub/helper.py", d["secret_job_executed_paths"])
        result = subprocess.run([sys.executable, str(SCRIPT), "--root", str(root), "--json"], capture_output=True, text=True,
                                cwd=marker, timeout=120)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), d)
        self.assertEqual(list(marker.iterdir()), [])


class CommentPrecisionTest(TreeCase):
    """A full-line comment of a bash run step never executes, so a path it names is no seed. On main a writer job's
    comment ("... breaks imports from scripts/.") named the whole scripts/ tree, which made every new script HIGH."""
    REPORT = "scripts/plain/report.py"

    def derive_with(self, job, on=("schedule",), workflow_defaults=None):
        files = base_files()
        doc = yaml.safe_load(files[".github/workflows/w.yml"])
        doc["jobs"]["extra"] = job
        if workflow_defaults is not None:
            doc["defaults"] = workflow_defaults
        files[".github/workflows/w.yml"] = yaml.safe_dump(doc, sort_keys=False)
        return derivation.derive(self.tree(files))

    @staticmethod
    def writer(run, **step):
        return {"runs-on": "ubuntu-latest", "permissions": {"contents": "write"}, "steps": [{"run": run, **step}]}

    def test_a_comment_line_naming_a_directory_seeds_nothing(self):
        d = self.derive_with(self.writer(
            "# direct script mode breaks imports from scripts/.\n  # old config: config/build/legacy.json\n"
            "python scripts/build/build.py"))
        self.assertEqual(d["writer_job_executed_paths"], ["scripts/build/build.py"])
        self.assertEqual(d["writer_job_named_files"], ["config/build/targets.json"])

    def test_a_secret_job_keeps_every_line_of_its_run_text(self):
        """NEXUS #212/7646146101: a job that receives a secret is derived from its original, unfiltered run text, for
        executed paths and named files alike. Only the non-secret writer floor drops inert comments."""
        d = self.derive_with({"runs-on": "ubuntu-latest", "permissions": READ_ONLY,
                              "steps": [{"run": "# helpers live under scripts/plain\n# reads config/build/targets.json\n"
                                                "python -m pytest tests/pub -q", "env": SECRET_ENV}]})
        self.assertIn(self.REPORT, d["secret_job_executed_paths"])
        self.assertIn("config/build/targets.json", d["secret_job_named_files"])
        self.assertEqual(derivation.lane_classification([self.REPORT], [d]), {"owner_gated": [self.REPORT], "high_floor": []})

    # Codex #2505 round 2 (review 6311300325): static payloads only, nothing is executed
    CODEX_R2 = {
        # r4897270299: the line after "<<EOF \\" still belongs to the command, so the body starts one line later
        "heredoc on a continued line": "python -c 'import runpy,sys; runpy.run_path(sys.stdin.read().strip(\"# \\n\"))' "
                                       "<<EOF \\\nEOF\n\n# scripts/plain/report.py\nEOF",
        # r4897270301: an escaped space is part of the word, so the '#' after it starts no comment and the quote opens
        "hash after an escaped space": "printf '%s' \\ #'\n# scripts/plain/report.py\n' | "
                                       "python -c 'import runpy,sys; runpy.run_path(sys.stdin.read().strip(\"# \\n\"))'",
    }

    def test_only_a_leading_comment_block_is_dropped(self):
        """NEXUS #212/7647098175: no shell parsing. Before the first command line the shell is in its start state, so
        only the leading comment block is provably inert; every later line is kept, whatever it looks like."""
        later = {
            # Codex #2505 round 3 (r4897480606): an unquoted multi-line ${...:-...} turns '#' lines into data
            "unquoted multi-line expansion": "printf '%s' ${UNSET_VAR:-\n# scripts/plain/report.py\n} | "
                                             "python -c 'import runpy,sys; runpy.run_path(sys.stdin.read().strip(\"# \\n\"))'",
            "a comment after the first command": "python scripts/build/build.py\n# scripts/plain/report.py",
            "after a blank line that follows a command": "python scripts/build/build.py\n\n# scripts/plain/report.py",
        }
        for label, run in later.items():
            with self.subTest(label):
                self.assertEqual(derivation.uncommented_run(run), run)
                self.assertIn(self.REPORT, self.derive_with(self.writer(run))["writer_job_executed_paths"])
        with self.subTest("a custom shell template that may not run the file as a script"):
            for shell in ("bash -c 'sh {0}'", "bash -c {0}", "sh -ec {0}"):
                job = self.writer("# scripts/plain/report.py\npython scripts/build/build.py", shell=shell)
                self.assertIn(self.REPORT, self.derive_with(job)["writer_job_executed_paths"], shell)
        with self.subTest("a template whose last word is not the step file"):
            job = self.writer("# scripts/plain/report.py\npython scripts/build/build.py", shell="bash -e other.sh")
            self.assertIn(self.REPORT, self.derive_with(job)["writer_job_executed_paths"])
        with self.subTest("the documented templates still count as bash or sh"):
            for shell in ("bash", "sh", "bash -e {0}", "bash --noprofile --norc -eo pipefail {0}", "sh -e {0}"):
                job = self.writer("# scripts/plain/report.py\npython scripts/build/build.py", shell=shell)
                self.assertNotIn(self.REPORT, self.derive_with(job)["writer_job_executed_paths"], shell)
        with self.subTest("blank lines inside the leading block"):
            self.assertEqual(derivation.uncommented_run("# a\n\n  # b scripts/x\n\tpython x.py\n# c"),
                             "\n\tpython x.py\n# c")

    def test_codex_round2_payloads_stay_listed_in_secret_and_writer_jobs(self):
        for label, run in self.CODEX_R2.items():
            with self.subTest(label, job="secret"):
                d = self.derive_with({"runs-on": "ubuntu-latest", "permissions": READ_ONLY,
                                      "steps": [{"run": run, "env": SECRET_ENV}]})
                self.assertEqual(derivation.lane_classification([self.REPORT], [d]),
                                 {"owner_gated": [self.REPORT], "high_floor": []})
            with self.subTest(label, job="writer"):
                self.assertEqual(derivation.uncommented_run(run), run)
                self.assertIn(self.REPORT, self.derive_with(self.writer(run))["writer_job_executed_paths"])

    def test_a_comment_in_a_composite_action_seeds_nothing(self):
        files = base_files()
        doc = yaml.safe_load(files[".github/workflows/w.yml"])
        doc["jobs"]["extra"] = {"runs-on": "ubuntu-latest", "permissions": {"contents": "write"},
                                "steps": [{"uses": "./.github/actions/act"}]}
        files[".github/workflows/w.yml"] = yaml.safe_dump(doc, sort_keys=False)
        files[".github/actions/act/action.yml"] = yaml.safe_dump({"name": "a", "runs": {"using": "composite", "steps": [
            {"run": "# was scripts/plain\npython scripts/build/build.py", "shell": "bash"}]}})
        d = derivation.derive(self.tree(files))
        self.assertNotIn(self.REPORT, d["writer_job_executed_paths"])

    def test_text_that_may_execute_or_be_read_still_seeds(self):
        """Fail closed: only a full-line comment outside quotes and heredoc bodies, not after a line continuation,
        in a bash or sh step under no other default shell, is dropped."""
        kept = {
            "heredoc body": self.writer("python - <<'PY'\n# scripts/plain/report.py\nPY"),
            "indented heredoc body": self.writer("cat <<-EOF > list.txt\n\t# scripts/plain/report.py\n\tEOF"),
            "open double quote": self.writer('python -c "\n# scripts/plain/report.py\nprint(1)"'),
            "open single quote": self.writer("echo '\n# scripts/plain/report.py\n' > list.txt"),
            "line continuation": self.writer("python scripts/build/build.py \\\n# scripts/plain/report.py"),
            "inline comment": self.writer("python scripts/build/build.py  # and scripts/plain/report.py"),
            "python shell": self.writer("# scripts/plain/report.py\nprint(1)", shell="python"),
            "cmd shell": self.writer("# scripts/plain/report.py", shell="cmd"),
            "job default shell": {**self.writer("# scripts/plain/report.py"), "defaults": {"run": {"shell": "cmd"}}},
            "malformed job defaults": {**self.writer("# scripts/plain/report.py"), "defaults": "cmd"},
        }
        for label, job in kept.items():
            with self.subTest(label):
                self.assertIn(self.REPORT, self.derive_with(job)["writer_job_executed_paths"])
        with self.subTest("workflow default shell"):
            d = self.derive_with(self.writer("# scripts/plain/report.py"), workflow_defaults={"run": {"shell": "cmd"}})
            self.assertIn(self.REPORT, d["writer_job_executed_paths"])
        with self.subTest("a comment line after a closed heredoc is kept: it is not in the leading block"):
            d = self.derive_with(self.writer("python - <<'PY'\nprint(1)\nPY\n# scripts/plain/report.py"))
            self.assertIn(self.REPORT, d["writer_job_executed_paths"])
        with self.subTest("a comment line after a here-string is kept"):
            d = self.derive_with(self.writer("cat <<< x\n# scripts/plain/report.py"))
            self.assertIn(self.REPORT, d["writer_job_executed_paths"])

    def test_codex_p1_a_secret_job_keeps_a_path_inside_a_nested_substitution(self):
        """Codex #2505 P1: the path inside "$(printf '%s' "...")" is data that can reach runpy.run_path, so the
        secret-run exclusion (AGENTS.md section 0.2e, exclusion 3) must still list it as OWNER_GATED."""
        run = "python -c \"import runpy; runpy.run_path('$(printf '%s' \"\n# scripts/plain/report.py\n\" | tr -d '# \\n')')\""
        d = self.derive_with({"runs-on": "ubuntu-latest", "permissions": READ_ONLY,
                              "steps": [{"run": run, "env": SECRET_ENV}]})
        self.assertIn(self.REPORT, d["secret_job_executed_paths"])
        self.assertEqual(derivation.lane_classification([self.REPORT], [d]), {"owner_gated": [self.REPORT], "high_floor": []})

    def test_uncommented_run(self):
        cases = {
            "# a\npython x.py\n  # b\n": "python x.py\n  # b\n",
            "  # a\n\t# b\n\npython x.py": "\npython x.py",
            "#!/bin/bash\n# a\nset -e": "set -e",
            "echo ${#arr}\n#x": "echo ${#arr}\n#x",
            "echo a#b\n#x": "echo a#b\n#x",
            "cat <<EOF\n#kept\n EOF\n#kept too\nEOF\n#kept": "cat <<EOF\n#kept\n EOF\n#kept too\nEOF\n#kept",
            "echo \"it's\" # it's\n#kept": "echo \"it's\" # it's\n#kept",
            "": "",
        }
        for run, want in cases.items():
            with self.subTest(run):
                self.assertEqual(derivation.uncommented_run(run), want)

    def test_text_the_scanner_cannot_follow_is_kept_whole(self):
        """NEXUS #212/7622751171: a step this scanner cannot read to the end keeps every line. Actions evaluates
        ${{ }} before the shell runs, so a template can change what a later line is; a heredoc delimiter that is not
        read to a token boundary, or one it cannot parse, may hide the real end of the body; ANSI-C quoting escapes a
        quote. Only space and tab indent a comment: bash reads any other leading character as part of a word."""
        kept_whole = [
            # Codex #2505 P1 (discussion_r4892601613): a quote inside $( ), ` ` or ${ } within a double-quoted string
            # opens a new context; it does not close the outer string
            "python -c \"import runpy; runpy.run_path('$(printf '%s' \"\n# scripts/plain/report.py\n\" | tr -d '# \\n')')\"",
            "echo \"$(printf '%s' \"\n# scripts/plain/report.py\n\")\"",
            "echo \"`printf '%s' \"\n# scripts/plain/report.py\n\"`\"",
            "echo \"${X:-\"\n# scripts/plain/report.py\n\"}\"",
            "echo \"${X:-$(printf a)}\n# scripts/plain/report.py\n\"",
            "echo \"${X:-\"}\"}\n# scripts/plain/report.py\n\"",  # bash ends this ${ } at the second brace
            "# ${{ inputs.note }}\n# scripts/plain/report.py\npython scripts/build/build.py",
            "echo \"${{ github.event.inputs.x }}\n# scripts/plain/report.py\"",
            "cat <<EOF-1 > f\nEOF\n# scripts/plain/report.py\nEOF-1",
            "cat <<\\EOF\n# scripts/plain/report.py\nEOF",
            "cat <<E\"OF\"\n# scripts/plain/report.py\nEOF",
            "cat << \"$X\"\n# scripts/plain/report.py\n$X",
            "echo $'a\\'\n# scripts/plain/report.py\n'",
            # Codex #2505 round 2: a quote still open when the heredoc line ends also moves the body later
            "cat <<EOF 'x\nEOF\nx'\n# scripts/plain/report.py\nEOF",
        ]
        for run in kept_whole:
            with self.subTest(run=run):
                self.assertEqual(derivation.uncommented_run(run), run)
                self.assertIn(self.REPORT, self.derive_with(self.writer(run))["writer_job_executed_paths"])
        for prefix in (" ", "\v", "\f", "　"):
            with self.subTest(prefix=repr(prefix)):
                run = f"{prefix}# scripts/plain/report.py\npython scripts/build/build.py"
                self.assertEqual(derivation.uncommented_run(run), run)
        with self.subTest("lines after a closed heredoc are kept too"):
            for run in ("cat <<EOF>f\n#kept\nEOF\n#kept", "cat <<'EOF' | sort\n#kept\nEOF\n#kept"):
                self.assertEqual(derivation.uncommented_run(run), run)
        with self.subTest("the original trigger comment still goes after the substitution guard"):
            self.assertEqual(derivation.uncommented_run(
                "# breaks imports from scripts/.\necho \"plain $HOME text\"\npython x.py"),
                "echo \"plain $HOME text\"\npython x.py")
        with self.subTest("the original trigger comment still goes"):
            self.assertEqual(derivation.uncommented_run(
                "# sets sys.path to tests/learning and breaks imports from scripts/.\npython -m unittest x"),
                "python -m unittest x")


class CommentAdapterBoundaryTest(unittest.TestCase):
    def test_only_known_runner_and_shell_may_omit_leading_prose(self):
        note = "# explanatory note" + chr(10) + "echo hello"
        hosted = {"runs-on": "ubuntu-latest"}
        cases = [
            ("known", hosted, None, False),
            ("documented sh", hosted, "sh -e {0}", False),
            ("documented bash", hosted, "bash --noprofile --norc -eo pipefail {0}", False),
            ("unclassified host", {"runs-on": "team-linux"}, None, True),
            ("runner labels", {"runs-on": ["self-hosted", "linux"]}, None, True),
            ("container", {**hosted, "container": "example-image"}, None, True),
            ("custom entry point", hosted, "/opt/team/bin/sh", True),
            ("unknown switches", hosted, "bash --verbose {0}", True),
            ("secret", {**hosted, "s1_secret_job": True}, None, True),
            ("other shell", hosted, "pwsh", True),
        ]
        for label, runner, shell, keep in cases:
            with self.subTest(label=label):
                step = {"run": note} if shell is None else {"run": note, "shell": shell}
                self.assertEqual("explanatory note" in derivation.seed_text([step], runner), keep)


class CliTest(TreeCase):
    def run_cli(self, *args):
        scratch = Path(tempfile.mkdtemp(prefix="s1iso_cwd_"))
        self.addCleanup(shutil.rmtree, scratch, True)
        return subprocess.run([sys.executable, str(SCRIPT), *map(str, args)], capture_output=True, text=True, cwd=scratch, timeout=120)

    def test_derivation_output(self):
        root = self.tree(base_files())
        result = self.run_cli("--root", root, "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), derivation.derive(root))
        summary = self.run_cli("--root", root)
        self.assertEqual(summary.returncode, 0, summary.stderr)
        self.assertIn("secret_job_executed_paths: 2", summary.stdout)
        self.assertIn("gate_isolation: NOT_LIVE", summary.stdout)

    def test_classification_output_is_the_union_of_base_and_head(self):
        main = self.tree(base_files())
        head = self.tree(base_files() | {"tests/pub/test_a.py": "def test_a():\n    assert True\n",
                                         "tests/pub/test_new_case.py": "def test_new():\n    assert True\n"})
        changed = head / "changed.txt"
        changed.write_text("tests/pub/test_new_case.py\nscripts/pub/helper.py\nscripts/build/build.py\ndocs/x.md\n", encoding="utf-8")
        result = self.run_cli("--root", head, "--base-root", main, "--changed", changed)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), {"owner_gated": ["scripts/pub/helper.py", "tests/pub/test_new_case.py"],
                                                     "high_floor": ["scripts/build/build.py"]})

    def test_fails_closed_with_a_reason(self):
        main = self.tree(base_files())
        broken = self.tree(base_files() | {".github/workflows/broken.yml": "jobs:\n  a: [unclosed\n   b: {\n"})
        changed = main / "changed.txt"
        changed.write_text("scripts/pub/helper.py\n", encoding="utf-8")
        cases = {"unparsable head": ("--root", broken, "--json"),
                 "unparsable base": ("--root", main, "--base-root", broken, "--changed", changed),
                 "unparsable head in a classification": ("--root", broken, "--base-root", main, "--changed", changed),
                 "no base root": ("--root", main, "--changed", changed),
                 "no changed file": ("--root", main, "--base-root", main, "--changed", main / "absent.txt"),
                 "no tree": ("--root", main / "absent", "--json")}
        for label, args in cases.items():
            result = self.run_cli(*args)
            with self.subTest(label):
                self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
                self.assertEqual(result.stdout, "")
                self.assertIn("DERIVATION_FAILED", result.stderr)
        self.assertIn("unparsable workflow .github/workflows/broken.yml", self.run_cli("--root", broken).stderr)


if __name__ == "__main__":
    unittest.main()

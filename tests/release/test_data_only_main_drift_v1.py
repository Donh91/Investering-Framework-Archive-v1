"""S1_DATA_ONLY_MAIN_DRIFT_v1: revalidate an approved exact head after main moved by data only.

Every case runs on a throwaway local git repository. The tool only reads git objects; nothing here touches GitHub.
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

    def pin_files(self):
        """Rewrite the pins file so it pins the current worktree's scripts/governance and AGENTS.md."""
        self.git("add", "-A")
        tree = self.git("write-tree")
        pins = {"scripts/governance": self.git("rev-parse", f"{tree}:scripts/governance"),
                "AGENTS.md": self.git("rev-parse", f"{tree}:AGENTS.md")}
        return {PINS: json.dumps({"pins": pins}, indent=1) + "\n"}


class Fixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Repo(Path(self.tmp.name) / "r")
        r = self.repo
        r.write({"AGENTS.md": "rules\n", "scripts/governance/gate.py": "GATE = 1\n", "data/a.json": "{\"a\": 1}\n",
                 "data/b.json": "{\"b\": 1}\n"})
        self.m0 = r.commit(r.pin_files(), "reviewed main")
        # the PR: a governance change and the matching repin, branched from the reviewed main
        r.git("checkout", "--quiet", "-b", "pr")
        r.write({"scripts/governance/gate.py": "GATE = 2\n"})
        self.head = r.commit(r.pin_files(), "pr change")
        r.git("checkout", "--quiet", "main")

    def tearDown(self):
        self.tmp.cleanup()

    def main_commit(self, files, msg=None):
        self.repo.git("checkout", "--quiet", "main")
        return self.repo.commit(files, msg)

    def run_tool(self, head=None, reviewed=None, current=None):
        return D.revalidate(self.repo.path, head=head or self.head, reviewed_main=reviewed or self.m0, current_main=current)


class Revalidated(Fixture):
    def test_data_only_drift_is_revalidated_and_merges_exactly_the_reviewed_code(self):
        cur = self.main_commit({"data/a.json": "{\"a\": 2}\n"})
        out = self.run_tool(current=cur)
        self.assertEqual(out["status"], "DATA_ONLY_DRIFT_REVALIDATED", out)
        self.assertEqual(out["drift_paths"], ["data/a.json"])
        self.assertEqual(out["drift_commits"], 1)
        # the merged tree differs from the reviewed head by the drift paths and nothing else
        diff = self.repo.git("diff", "--name-only", "--no-renames", self.head, out["merge_tree"]).split("\n")
        self.assertEqual(diff, ["data/a.json"])
        # ... and differs from the current main by exactly the PR's own paths: nothing of main is lost
        self.assertEqual(out["pr_paths"], [PINS, "scripts/governance/gate.py"])
        back = self.repo.git("diff", "--name-only", "--no-renames", cur, out["merge_tree"]).split("\n")
        self.assertEqual(sorted(back), out["pr_paths"])
        self.assertEqual(out["merge_base"], self.m0)
        self.assertEqual(out["pins_checked"], 2)
        self.assertIs(out["release_authorized"], False)

    def test_added_and_deleted_data_files_count_as_drift(self):
        cur = self.main_commit({"data/b.json": None, "data/new.json": "{}\n"})
        out = self.run_tool(current=cur)
        self.assertEqual(out["status"], "DATA_ONLY_DRIFT_REVALIDATED", out)
        self.assertEqual(out["drift_paths"], ["data/b.json", "data/new.json"])

    def test_unchanged_main_is_no_drift(self):
        out = self.run_tool(current=self.m0)
        self.assertEqual(out["status"], "NO_DRIFT", out)
        self.assertEqual(out["drift_paths"], [])
        self.assertIs(out["release_authorized"], False)

    def test_drift_digest_binds_the_sorted_path_list(self):
        cur = self.main_commit({"data/b.json": "{\"b\": 3}\n", "data/a.json": "{\"a\": 3}\n"})
        out = self.run_tool(current=cur)
        want = hashlib.sha256("".join(p + "\n" for p in sorted(out["drift_paths"])).encode()).hexdigest()
        self.assertEqual(out["drift_paths_sha256"], want)

    def test_the_tool_reuses_the_tick_t3_path_rule_and_commit_limit(self):
        self.assertIs(D.code_drift_path, B.code_drift_path)
        self.assertIs(D.changed_between, B.changed_between)
        self.assertEqual(D.DRIFT_MAX_COMMITS, B.DRIFT_MAX_COMMITS)
        # the file cap is the release's own: T3's 300 is a REST readability limit of the brief, not a safety rule
        self.assertEqual(D.T3_MAX_FILES, B.DRIFT_MAX_FILES)
        self.assertGreater(D.RELEASE_MAX_DRIFT_FILES, B.DRIFT_MAX_FILES)

    def test_small_drift_needs_no_merged_tree_tests(self):
        cur = self.main_commit({"data/a.json": "{\"a\": 2}\n"})
        self.assertIs(self.run_tool(current=cur)["requires_merged_tree_tests"], False)

    def test_drift_beyond_the_t3_file_cap_is_revalidated_but_requires_merged_tree_tests(self):
        # one real bot commit changed 940 files at once (framework-api-agent, 2026-12-16 07:12Z)
        cur = self.main_commit({f"data/bulk/{i}.json": "{}\n" for i in range(B.DRIFT_MAX_FILES + 100)})
        out = self.run_tool(current=cur)
        self.assertEqual(out["status"], "DATA_ONLY_DRIFT_REVALIDATED", out["reason"])
        self.assertIs(out["requires_merged_tree_tests"], True)


class Stops(Fixture):
    def assertStop(self, out, reason):
        self.assertEqual(out["status"], "STOP", out)
        self.assertEqual(out["reason"], reason, out)
        self.assertIs(out["release_authorized"], False)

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
        self.repo.git("checkout", "--quiet", "pr")
        head = self.repo.commit({"data/b.json": "{\"b\": \"pr\"}\n"})
        cur = self.main_commit({"data/b.json": "{\"b\": \"pr\"}\n"})          # same bytes: merges clean, still stops
        out = self.run_tool(head=head, current=cur)
        self.assertStop(out, "DRIFT_OVERLAPS_PR")
        self.assertEqual(out["overlap"], ["data/b.json"])

    def test_main_that_does_not_descend_from_the_reviewed_main_stops(self):
        self.repo.git("checkout", "--quiet", "--orphan", "rewritten")
        cur = self.repo.commit({"data/a.json": "{\"a\": 9}\n"})
        self.assertStop(self.run_tool(current=cur), "MAIN_NOT_AHEAD")

    def test_head_not_synced_to_the_reviewed_main_stops(self):
        newer = self.main_commit({"data/a.json": "{\"a\": 5}\n"})
        cur = self.main_commit({"data/a.json": "{\"a\": 6}\n"})
        # the review named `newer` as its main, but the head was only synced to m0
        self.assertStop(self.run_tool(reviewed=newer, current=cur), "HEAD_NOT_ON_REVIEWED_MAIN")

    def test_a_head_synced_past_the_reviewed_main_stops(self):
        # main moves twice; the head is synced to the first move, but the receipt still names m0 as the reviewed main.
        # The second move reverts the first, so the net drift m0 -> current never shows data/c.json.
        m1 = self.main_commit({"data/c.json": "{\"c\": 1}\n"})
        self.repo.git("checkout", "--quiet", "pr")
        self.repo.git("merge", "--quiet", "--no-edit", m1)
        head = self.repo.git("rev-parse", "HEAD")
        cur = self.main_commit({"data/c.json": None, "data/a.json": "{\"a\": 11}\n"})
        out = self.run_tool(head=head, current=cur)
        self.assertStop(out, "REVIEWED_MAIN_NOT_MERGE_BASE")
        self.assertEqual(out["merge_base"], m1)

    def test_executables_symlinks_and_submodules_in_the_drift_stop(self):
        # TICK T3 reads paths only; a data path can still carry an extensionless executable, a link or a gitlink
        r = self.repo
        cases = {
            "executable": lambda: (r.write({"data/tool": "#!/bin/sh\necho hi\n"}), (r.path / "data/tool").chmod(0o755)),
            "symlink": lambda: os.symlink("../scripts/governance/gate.py", r.path / "data/link"),
            "gitlink": lambda: r.git("update-index", "--add", "--cacheinfo", f"160000,{self.m0},data/sub"),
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
        cur = self.main_commit({"data/a.json": "{\"a\": 12}\n"})
        real = D._names
        with mock.patch.object(D, "_names", side_effect=lambda root, a, b: real(root, a, b) + (["data/lost.json"] if a == cur else [])):
            self.assertStop(self.run_tool(current=cur), "MERGE_CHANGES_MORE_THAN_PR")
        with mock.patch.object(D, "_names", side_effect=lambda root, a, b: real(root, a, b) + (["data/extra.json"] if a == self.head else [])):
            self.assertStop(self.run_tool(current=cur), "MERGE_CHANGES_MORE_THAN_DRIFT")

    def test_too_many_commits_stop(self):
        self.repo.git("checkout", "--quiet", "main")
        for i in range(B.DRIFT_MAX_COMMITS + 1):
            cur = self.repo.commit({"data/a.json": f"{{\"a\": {i + 10}}}\n"})
        self.assertStop(self.run_tool(current=cur), "DRIFT_TOO_LARGE")

    def test_too_many_files_stop(self):
        with mock.patch.object(D, "RELEASE_MAX_DRIFT_FILES", 40):
            cur = self.main_commit({f"data/many/{i}.json": "{}\n" for i in range(40)})
            self.assertStop(self.run_tool(current=cur), "DRIFT_TOO_LARGE")
            cur = self.main_commit({"data/many/0.json": "{\"x\": 1}\n"})       # still 40 paths in the net drift
            self.assertStop(self.run_tool(current=cur), "DRIFT_TOO_LARGE")

    def test_malformed_or_missing_shas_stop(self):
        cur = self.main_commit({"data/a.json": "{\"a\": 7}\n"})
        self.assertStop(D.revalidate(self.repo.path, head="abc", reviewed_main=self.m0, current_main=cur), "INVALID_SHA_HEAD")
        self.assertStop(D.revalidate(self.repo.path, head=self.head, reviewed_main=self.m0, current_main=None), "INVALID_SHA_CURRENT_MAIN")
        self.assertStop(D.revalidate(self.repo.path, head=self.head, reviewed_main=self.m0, current_main="0" * 40), "OBJECT_MISSING_CURRENT_MAIN")

    def test_a_pin_that_does_not_match_the_merged_tree_stops(self):
        self.repo.git("checkout", "--quiet", "pr")
        bad = json.dumps({"pins": {"scripts/governance": "1" * 40, "AGENTS.md": "2" * 40}}) + "\n"
        head = self.repo.commit({PINS: bad})
        cur = self.main_commit({"data/a.json": "{\"a\": 8}\n"})
        out = self.run_tool(head=head, current=cur)
        self.assertStop(out, "PINS_MISMATCH")
        self.assertEqual(sorted(out["pin_mismatches"]), ["AGENTS.md", "scripts/governance"])

    def test_unreadable_pins_stop(self):
        self.repo.git("checkout", "--quiet", "pr")
        head = self.repo.commit({PINS: "not json\n"})
        cur = self.main_commit({"data/a.json": "{\"a\": 4}\n"})
        self.assertStop(self.run_tool(head=head, current=cur), "PINS_UNREADABLE")


class Cli(Fixture):
    def cli(self, *args):
        return subprocess.run([sys.executable, str(TOOL), "--repo-root", str(self.repo.path), *args],
                              capture_output=True, text=True, env=ENV)

    def test_revalidated_exits_zero_and_prints_the_receipt(self):
        cur = self.main_commit({"data/a.json": "{\"a\": 2}\n"})
        p = self.cli("--head", self.head, "--reviewed-main", self.m0, "--current-main", cur)
        self.assertEqual(p.returncode, 0, p.stderr)
        out = json.loads(p.stdout)
        self.assertEqual(out["contract"], "S1_DATA_ONLY_MAIN_DRIFT_v1")
        self.assertEqual(out["status"], "DATA_ONLY_DRIFT_REVALIDATED")
        self.assertEqual((out["head"], out["reviewed_main"], out["current_main"]), (self.head, self.m0, cur))

    def test_stop_exits_two(self):
        cur = self.main_commit({"scripts/x.py": "x\n"})
        p = self.cli("--head", self.head, "--reviewed-main", self.m0, "--current-main", cur)
        self.assertEqual(p.returncode, 2, p.stderr)
        self.assertEqual(json.loads(p.stdout)["reason"], "SOURCE_CHANGED")


if __name__ == "__main__":
    unittest.main()

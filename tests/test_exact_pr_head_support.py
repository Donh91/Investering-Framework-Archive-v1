"""The exact-PR-head helper must never turn the shared full-history checkout shallow.

Regression for #2340: `git fetch --depth=1 origin <head>` inside the full-suite checkout made
the repository shallow, so a later full-history replay failed with
PINNED_GIT_HISTORY_INCOMPLETE_OR_REWRITTEN: shallow=True. Disposable repositories only.
"""
from pathlib import Path
import subprocess
import tempfile
import unittest

from tests.exact_pr_head_support import ensure_exact_pr_head


def _git(root, *args, check=True):
    return subprocess.run(["git", "-C", str(root), "-c", "user.name=Fixture",
                           "-c", "user.email=fixture@example.invalid", *args],
                          check=check, capture_output=True, text=True, timeout=60)


def _out(root, *args):
    return _git(root, *args).stdout.strip()


class PullRequestFixture:
    """origin: old -> base -> main-side commit, PR branch from base, merge ref = main + PR."""

    def __init__(self, directory):
        self.origin = Path(directory) / "origin"
        self.origin.mkdir()
        _git(self.origin, "init", "-q")
        (self.origin / "f").write_text("old")
        _git(self.origin, "add", "f")
        _git(self.origin, "commit", "-qm", "old")
        self.old = _out(self.origin, "rev-parse", "HEAD")
        (self.origin / "f").write_text("base")
        _git(self.origin, "commit", "-qam", "base")
        self.base = _out(self.origin, "rev-parse", "HEAD")
        _git(self.origin, "checkout", "-qb", "pr")
        (self.origin / "f").write_text("pr")
        _git(self.origin, "commit", "-qam", "pr")
        self.head = _out(self.origin, "rev-parse", "HEAD")
        _git(self.origin, "checkout", "-qb", "merge-ref", self.base)
        (self.origin / "g").write_text("main")
        _git(self.origin, "add", "g")
        _git(self.origin, "commit", "-qm", "main side")
        self.main = _out(self.origin, "rev-parse", "HEAD")
        _git(self.origin, "merge", "-q", "--no-ff", "--no-edit", "pr")
        self.merge = _out(self.origin, "rev-parse", "HEAD")

    def clone(self, destination, *options):
        subprocess.run(["git", "clone", "-q", *options, "--branch", "merge-ref",
                        self.origin.as_uri(), str(destination)],
                       check=True, capture_output=True, timeout=60)
        return destination


class ExactPrHeadFullHistory(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.fx = PullRequestFixture(self.tmp.name)
        self.repo = self.fx.clone(Path(self.tmp.name) / "full")

    def test_old_depth_one_fetch_is_the_defect(self):
        # Red baseline: the removed command flips a full clone to shallow and hides ancestry.
        self.assertEqual(_out(self.repo, "rev-parse", "--is-shallow-repository"), "false")
        _git(self.repo, "fetch", "-q", "--no-tags", "--depth=1", "origin", self.fx.head)
        self.assertEqual(_out(self.repo, "rev-parse", "--is-shallow-repository"), "true")
        self.assertEqual(_git(self.repo, "merge-base", "--is-ancestor", self.fx.old, self.fx.head,
                              check=False).returncode, 1)

    def test_full_history_is_never_mutated(self):
        head_before = _out(self.repo, "rev-parse", "HEAD")
        self.assertEqual(ensure_exact_pr_head(self.repo, self.fx.head), self.fx.head)
        self.assertEqual(_out(self.repo, "rev-parse", "--is-shallow-repository"), "false")
        self.assertFalse((Path(self.repo) / ".git" / "shallow").exists())
        self.assertEqual(_out(self.repo, "rev-parse", "HEAD"), head_before)
        self.assertEqual(_git(self.repo, "merge-base", "--is-ancestor", self.fx.old, self.fx.head,
                              check=False).returncode, 0)
        self.assertEqual(_out(self.repo, "status", "--porcelain"), "")

    def test_full_history_rejects_invalid_missing_and_non_ancestor_heads(self):
        with self.assertRaisesRegex(ValueError, "EXACT_PR_HEAD_INVALID"):
            ensure_exact_pr_head(self.repo, "HEAD")
        with self.assertRaises(subprocess.CalledProcessError):
            ensure_exact_pr_head(self.repo, "0" * 40)          # missing: fail closed, no fetch
        _git(self.repo, "checkout", "-q", "--detach", self.fx.main)
        with self.assertRaises(subprocess.CalledProcessError):
            ensure_exact_pr_head(self.repo, self.fx.head)     # not an ancestor of HEAD
        self.assertEqual(_out(self.repo, "rev-parse", "--is-shallow-repository"), "false")

    def test_checkout_and_restore_keep_history_complete(self):
        # The S1 host class: helper, detached checkout of the PR head, then restore.
        original = _out(self.repo, "rev-parse", "HEAD")
        ensure_exact_pr_head(self.repo, self.fx.head)
        _git(self.repo, "checkout", "-q", "--detach", self.fx.head)
        _git(self.repo, "checkout", "-q", "--detach", original)
        self.assertEqual(_out(self.repo, "rev-parse", "HEAD"), original)
        self.assertEqual(_out(self.repo, "rev-parse", "--is-shallow-repository"), "false")
        self.assertEqual(_git(self.repo, "merge-base", "--is-ancestor", self.fx.old, original,
                              check=False).returncode, 0)


class ExactPrHeadShallowStandalone(unittest.TestCase):
    def test_depth_one_merge_checkout_accepts_only_bound_second_parent(self):
        with tempfile.TemporaryDirectory() as directory:
            fx = PullRequestFixture(directory)
            repo = fx.clone(Path(directory) / "shallow", "--depth=1")
            self.assertEqual(_out(repo, "rev-parse", "--is-shallow-repository"), "true")
            for invalid in (fx.main, fx.base, fx.old, "0" * 40):
                with self.assertRaisesRegex(ValueError, "NOT_RAW_MERGE_PARENT"):
                    ensure_exact_pr_head(repo, invalid)
            self.assertEqual(ensure_exact_pr_head(repo, fx.head), fx.head)
            self.assertEqual(_out(repo, "rev-parse", "HEAD"), fx.merge)
            self.assertEqual(_out(repo, "rev-parse", "--is-shallow-repository"), "true")
            self.assertEqual(_out(repo, "rev-parse", fx.head + "^{commit}"), fx.head)


if __name__ == "__main__":
    unittest.main()

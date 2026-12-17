"""A successful Shadow Registry Weekly rerun is never treated as a merged main version.

Regression guard for run 47908236151 (attempt 2 success, weekly PR closed
unmerged): the WIRE-0 receipt reader requires a merged PR with the exact merge
SHA, and a later successful run on a different main head stays unverified.
"""
from __future__ import annotations

import unittest

from scripts.research import research_action_receipt_v1 as receipt

REPO = "Donh91/Investering-Framework-Archive-v1"
RUN_ID = 47908236151
MERGE_SHA = "a" * 40


def run(head_sha: str) -> dict:
    return {"id": RUN_ID, "head_sha": head_sha, "head_branch": "main",
            "repository": {"full_name": REPO}, "path": ".github/workflows/shadow-registry-weekly.yml",
            "status": "completed", "conclusion": "success"}


def pr(merged: bool) -> dict:
    return {"number": 2357, "merged": merged, "merge_commit_sha": MERGE_SHA if merged else None,
            "base": {"ref": "main", "repo": {"full_name": REPO}}}


def getter(pr_row: dict, run_row: dict):
    return lambda path: pr_row if path.startswith("pulls/") else run_row


class ShadowRerunReceiptTests(unittest.TestCase):
    DATA = {"pr": 2357, "native_run_id": RUN_ID, "merge_sha": MERGE_SHA}

    def test_unmerged_pr_with_successful_rerun_is_mismatch(self):
        got = receipt.verify_native_metadata(self.DATA, get=getter(pr(False), run("250a3b2a01cc6b306ed3fa964a73509c84a4b2a5")))
        self.assertEqual(got, "NATIVE_METADATA_MISMATCH")

    def test_later_successful_run_on_other_head_is_not_custody(self):
        got = receipt.verify_native_metadata(self.DATA, get=getter(pr(True), run("250a3b2a01cc6b306ed3fa964a73509c84a4b2a5")))
        self.assertEqual(got, "NATIVE_RUN_HEAD_DIFFERS_CUSTODY_UNVERIFIED")

    def test_exact_merged_head_is_only_metadata_match(self):
        got = receipt.verify_native_metadata(self.DATA, get=getter(pr(True), run(MERGE_SHA)))
        self.assertEqual(got, "NATIVE_METADATA_MATCH_INDEPENDENCE_UNVERIFIED")


if __name__ == "__main__":
    unittest.main()

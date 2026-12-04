"""Pin WO-VA1 Part B guards that the stage-B suite leaves unasserted (detached review patch draft)."""
from dataclasses import replace
import unittest
from urllib.request import OpenerDirector

from scripts.governance import vault_recovery_attest_run_v1 as runner
from scripts.governance import vault_release_readback_v1 as rb
from scripts.governance.s1_general_release_evidence_v1 import classify as general
from tests.governance.test_vault_release_readback_v1 import NativeReadbackTests as _Native, PR, HEAD, MAIN, POLICY, ATTEST_ID


class PartBGuardGapTests(unittest.TestCase):
    evaluate = _Native.evaluate

    def test_draft_pr_is_hold(self):
        def edit(r, rows, scope, log):
            rows[f"pulls/{PR}"]["draft"] = True; return r, rows, scope, log
        self.evaluate(edit, "PR_HEAD")

    def test_source_must_equal_current_main(self):
        def edit(r, rows, scope, log):
            r["current"]["source"] = HEAD; scope["current"]["source"] = HEAD; return r, rows, scope, log
        self.evaluate(edit, "CURRENT_BINDING")

    def test_main_moved_during_readback_is_hold(self):
        def edit(r, rows, scope, log):
            reads = {"n": 0}
            class Rows(dict):
                def __getitem__(self, key):
                    if key == "branches/main":
                        reads["n"] += 1
                        if reads["n"] > 1:
                            return {"commit": {"sha": HEAD}}
                    return dict.__getitem__(self, key)
            return r, Rows(rows), scope, log
        self.evaluate(edit, "MAIN_OR_HEAD_MOVED")

    def test_default_opener_refuses_redirects(self):
        opener = runner.Client({}).open.__self__
        self.assertIsInstance(opener, OpenerDirector)
        self.assertTrue(any(isinstance(h, runner.NoRedirect) for h in opener.handlers))


class GeneralPartBBindingTests(unittest.TestCase):
    def snapshot(self, high=True):
        h = HEAD
        return {"head": h, "main": MAIN, "review_head": h, "owner_head": h, "ci_head": h,
                "owner_authenticated": True, "effective_write": True, "one_editor_lease": True,
                "rules_verified": True, "native_reviews_satisfied": True, "source_and_science_satisfied": True,
                "high_impact": high, "independent_custody": False, "remote_write_state": "CONFIRMED",
                "main_unchanged": True, "required_tests": ["t"], "executed_tests": ["t"],
                "ci_pr_event": True, "ci_success": True}

    def test_proof_for_other_head_or_low_risk_is_refused(self):
        proof = rb.PartBProof(HEAD, MAIN, POLICY, MAIN, PR, ATTEST_ID, "ref")
        self.assertEqual(general(self.snapshot(), part_b=proof)["status"], "EVIDENCE_COMPLETE_RECHECK_NATIVE")
        self.assertEqual(general(self.snapshot(), part_b=replace(proof, head="9" * 40))["reason"], "PART_B_BINDING_UNVERIFIED")
        self.assertEqual(general(self.snapshot(high=False), part_b=proof)["reason"], "PART_B_BINDING_UNVERIFIED")

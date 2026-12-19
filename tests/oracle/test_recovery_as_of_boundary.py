"""Existing ORACLE verifier, exact fixture/transport; no calls to live providers."""
from datetime import timedelta
from tests.oracle.test_custody_receipt_v1 import OfflineCase, World, POSTED
from scripts.oracle import custody_receipt_v1 as cr

class SettlementTerminalEvidenceAtCutoff(OfflineCase):
    def deny(self,w):
        self.assertCode("ORACLE_CUSTODY_RESULT_AFTER_AS_OF",w.verify)

    def test_receipt_posted_but_the_workflow_had_not_finished_at_cutoff(self):
        w=World()
        w.as_of=POSTED+timedelta(seconds=30)   # 09:32:45; terminal read is 09:33:05
        w.mature["completed_at"]="2026-12-28T09:32:40Z"   # isolate the later workflow end
        self.deny(w)

    def test_nominal_success_does_not_make_a_later_job_completion_available(self):
        w=World()
        w.as_of=POSTED+timedelta(minutes=1)
        w.mature["completed_at"]="2026-12-28T09:34:00Z"
        self.deny(w)

    def test_nominal_success_does_not_make_a_later_receipt_step_available(self):
        w=World()
        w.as_of=POSTED+timedelta(minutes=1)
        next(s for s in w.mature["steps"] if s["name"]==w.expected.step_name)[
            "completed_at"]="2026-12-28T09:35:00Z"
        self.deny(w)

    def test_the_exact_last_completion_instant_is_admissible(self):
        w=World()
        w.as_of=POSTED+timedelta(seconds=50)
        self.assertIsInstance(w.verify(),cr.CustodyResult)

    def test_earlier_cutoff_still_requires_the_visible_comment(self):
        w=World()
        w.as_of=POSTED-timedelta(seconds=1)
        self.assertCode("ORACLE_CUSTODY_POSTED_AFTER_AS_OF",w.verify)

"""WO-VA1 integration into both existing advisory classifiers; no network or authority."""
from datetime import datetime
import unittest
from unittest.mock import patch

from scripts.governance import s1_release_evidence_classifier_v1 as classifier
from scripts.governance.s1_general_release_evidence_v1 import classify as general
from tests.governance.test_s1_release_evidence_classifier_v1 import decision_fixture
from tests.governance.test_vault_release_readback_v1 import packet, NOW


class PartBClassifierTests(unittest.TestCase):
    def fixture(self):
        record, rows, scope, log = packet()
        r = decision_fixture()
        r.update(record)
        r["evaluated"] = dict(r["current"])
        r["review"] = {**r["current"], "state": "APPROVED", "independent": True}
        r["pr_jobs"][0]["head"] = r["current"]["head"]
        r["safepoint_source"] = r["current"]["main"]
        r.pop("recovery")
        r.pop("release_assessment")
        return r, (rows.__getitem__, lambda _: log, lambda *args: scope), scope

    def classify(self, r, readers):
        with patch.object(classifier, "datetime", wraps=datetime) as clock:
            clock.now.return_value = NOW
            out = classifier.classify_pr_disposition(r, vault_readers=readers)
        self.assertIs(out["authorized"], False)
        self.assertIs(out["externally_authenticated"], False)
        return out

    def test_part_b_ready_is_advisory_only(self):
        r, readers, _ = self.fixture()
        self.assertEqual(self.classify(r, readers)["disposition"], "READY_TO_MERGE")
        self.assertNotIn("recovery", r)
        self.assertNotIn("release_assessment", r)

    def test_json_and_missing_scope_cannot_fallback_to_legacy_recovery(self):
        r, readers, scope = self.fixture()
        r.update(recovery=decision_fixture()["recovery"], release_assessment=decision_fixture()["release_assessment"])
        r["vault_part_b"]["verified"] = True
        self.assertEqual(self.classify(r, None)["reason"], "PART_B_NATIVE_READERS_REQUIRED")
        scope["o2"] = False
        self.assertEqual(self.classify(r, readers)["reason"], "PART_B_OWNER_SCOPE_UNVERIFIED")

    def test_no_owner_review_or_ci_bypass(self):
        for key, value, reason in (("owner_authorized", False, "OWNER_RELEASE_MANDATE_UNVERIFIED"),
                                    ("review", {}, "REQUIRED_INDEPENDENT_APPROVAL_MISSING_OR_STALE")):
            r, readers, _ = self.fixture()
            r[key] = value
            self.assertEqual(self.classify(r, readers)["reason"], reason)
        r, readers, _ = self.fixture()
        r["pr_jobs"][0]["executed_test_steps"] = 0
        self.assertEqual(self.classify(r, readers)["reason"], "CURRENT_PR_TEST_EXECUTION_UNPROVEN")

    def test_general_preflight_uses_distinct_proof_not_custody_flag(self):
        r, readers, _ = self.fixture()
        h, m = r["current"]["head"], r["current"]["main"]
        r["s1_general_preflight_required"] = True
        r["pr_jobs"][0]["executed_test_ids"] = ["positive", "negative"]
        s = r["s1_general_preflight"] = {
            "head": h, "main": m, "review_head": h, "owner_head": h, "ci_head": h,
            "owner_authenticated": True, "effective_write": True, "one_editor_lease": True,
            "rules_verified": True, "native_reviews_satisfied": True, "source_and_science_satisfied": True,
            "high_impact": True, "independent_custody": False, "remote_write_state": "CONFIRMED",
            "main_unchanged": True, "required_tests": ["positive", "negative"],
            "executed_tests": ["positive", "negative"], "ci_pr_event": True, "ci_success": True,
        }
        self.assertEqual(general(s)["reason"], "HIGH_IMPACT_CUSTODY_UNATTESTED")
        self.assertEqual(general(s, part_b={"head": h, "main": m})["reason"], "PART_B_BINDING_UNVERIFIED")
        self.assertEqual(self.classify(r, readers)["disposition"], "READY_TO_MERGE")
        self.assertIs(s["independent_custody"], False)
        s["main_unchanged"] = False
        self.assertEqual(self.classify(r, readers)["reason"], "S1_GENERAL_MAIN_MOVED_REVALIDATE")

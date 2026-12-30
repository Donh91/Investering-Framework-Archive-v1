"""A calm ordinal risk state is not a verified, issued negative warning."""
from datetime import datetime, timedelta, timezone
import unittest

from scripts.learning import pullback_warning_timeliness_shadow as m


class StrictNoWarningReadinessTest(unittest.TestCase):
    def test_strict_readiness_does_not_promote_loose_freeze_metadata(self):
        issued = datetime(2026, 12, 9, 12, tzinfo=timezone.utc)
        h = timedelta(hours=1)
        for label, risk, metadata, legacy_n in (
            ("missing", "BUILDING", {}, 1),
            ("inherited", "BUILDING", {"cn_protection_state_basis": "INHERITED_FROM_PRIOR_ISSUE"}, 1),
            ("stale", "BUILDING", {"risk_freshness": {"status": "STALE"}}, 1),
            ("unavailable", "UNAVAILABLE", {}, 0),
            ("fresh_source_old_risk", "NORMAL", {
                "source_freshness": {"status": "FRESH"},
                "risk_freshness": {"status": "INHERITED", "risk_last_evaluated_at_utc": m.iso(issued - 48*h)},
            }, 1),
            ("at_issue_close", "NORMAL", {}, 1),
            ("future_reference", "NORMAL", {}, 0),
            ("fresh_looking_but_unbound_negative", "NORMAL", {
                "source_freshness": {"status": "FRESH"},
                "risk_freshness": {"status": "FRESH", "risk_last_evaluated_at_utc": m.iso(issued)},
                "warning_state": "NO_WARNING", "original_provider_first_known_verified": True,
                "negative_receipt": {"status": "VERIFIED", "sha256": "a"*64},
            }, 1),
        ):
            with self.subTest(label=label):
                opened = issued if label == "future_reference" else issued - h
                result = m.evaluate([{
                    "issued": issued, "path": "fixture", "sha256": "b"*64,
                    "data": {
                        "contract": "OFFICIAL_DAILY_COMPASS_v1", "data_status": "OK",
                        "protection_tracker": {"contract": "COMPASS_PROTECTION_TRACKER_v1",
                                               "data_quality": "OK", "pullback_risk_state": risk},
                        "market_reference": {"observation_open_utc": m.iso(opened),
                                             "btc_usdt": 100, "eth_usdt": 20},
                        **metadata,
                    },
                }], {}, issued)
                legacy = result["no_warning_snapshot_controls"]
                self.assertEqual(legacy["all_qualified_no_warning_issuances_n"], legacy_n)
                self.assertEqual(legacy["status"], "DESCRIPTIVE_AT_ISSUE_NOT_MATCHED_CONTROLS")
                strict = result.get("strict_no_warning_readiness", {})
                self.assertEqual(strict.get("status"), "BLOCKED_NO_AUTHENTICATED_AT_ISSUE_NEGATIVE_RECEIPT")
                self.assertEqual(strict["legacy_descriptive_candidates_n"], legacy_n)
                self.assertEqual(strict["legacy_descriptive_slots_n"], legacy["slot_candidate_count"])
                self.assertEqual(strict["strict_negative_slots_n"], 0)
                self.assertIs(strict["matched_control_credit_allowed"], False)
                self.assertIsNone(strict["false_negative_recall"])

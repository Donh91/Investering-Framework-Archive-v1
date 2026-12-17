"""Master Monday Shadow Registry freshness: owner hold (b) vs. stale pointer (c).

A rerun that succeeds, or a weekly PR closed unmerged, must never look like a
new reviewed main version. The additive freshness fields make the pointer's
currency explicit while the existing status, reason and lanes are unchanged.
"""
from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/framework_intelligence/framework_learning_supervisor.py"
spec = importlib.util.spec_from_file_location("framework_learning_supervisor_shadow_freshness", SCRIPT)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


def snapshot(week: str = "2026-W48", generated_at_utc: str = "2026-11-23T18:43:42.637499+00:00") -> dict:
    lane = {"source_status": "SOURCE_OBSERVED", "scientific_edge": "UNPROVEN",
            "paper_or_live_trading_authorized": False, "review_question": "WAIT_FOR_MATURATION"}
    return {
        "contract": "SHADOW_WEEKLY_RELEVANCE_SNAPSHOT_v1",
        "authority": "RESEARCH_ONLY_NON_CANONICAL",
        "portfolio_execution": False,
        "week": week,
        "generated_at_utc": generated_at_utc,
        "cross_domain_review": {
            "contract": "SHADOW_CROSS_DOMAIN_WEEKLY_REVIEW_v1",
            "week": week,
            "authority": "RESEARCH_ONLY_NON_CANONICAL",
            "cost_and_execution": {
                "external_llm_calls": 0,
                "incremental_paid_api_usd": 0,
                "incremental_provider_calls": 0,
                "new_schedulers": 0,
                "automatic_execution": False,
                "automatic_market_rule_change": False,
                "automatic_model_promotion": False,
                "wallet_signing": False,
            },
            "lanes": [
                {**lane, "lane_id": "COMPASS", "owner": "Official Compass #1530"},
                {**lane, "lane_id": "AUTO_TRADING", "owner": "AUTO_TRADING #1557"},
                {**lane, "lane_id": "ALPHA_LAB", "owner": "MAL #88",
                 "source_status": "PRIVATE_REPO_SOURCE_NOT_IMPORTED"},
            ],
        },
    }


HOLD = {"state": "HELD", "since": "2026-12-03", "reason": "OWNER_CLOSED_W49_W50_UNMERGED"}


class ShadowRegistryFreshnessTest(unittest.TestCase):
    def test_w48_pointer_in_w50_without_hold_is_stale_not_a_new_version(self):
        got = mod.admit_cross_domain_shadow_weekly(snapshot(), "2026-W50")
        self.assertEqual(got["status"], "PENDING_REVIEWED_WEEKLY_SNAPSHOT")
        self.assertEqual(got["reason"], "WEEKLY_REVIEW_NOT_MERGED_OR_STALE")
        self.assertEqual(got["week"], "2026-W50")
        self.assertEqual(got["lanes"], [])
        self.assertEqual(got["pointer_week"], "2026-W48")
        self.assertEqual(got["pointer_generated_at_utc"], "2026-11-23T18:43:42.637499+00:00")
        self.assertEqual(got["weeks_behind"], 2)
        self.assertEqual(got["freshness_state"], "STALE_MULTI_CYCLE")
        self.assertIsNone(got["hold_reason"])

    def test_closed_unmerged_without_owner_declaration_fails_closed_as_stale(self):
        # GitHub PR state is not an input: with no owner hold, a closed-unmerged
        # weekly PR is indistinguishable from a stale pointer, and stays STALE.
        closed_unmerged = mod.admit_cross_domain_shadow_weekly(snapshot(), "2026-W50")
        no_pr_at_all = mod.admit_cross_domain_shadow_weekly(snapshot(), "2026-W50")
        self.assertEqual(closed_unmerged, no_pr_at_all)
        self.assertEqual(closed_unmerged["freshness_state"], "STALE_MULTI_CYCLE")

    def test_owner_declared_hold_is_distinguishable_and_admits_nothing(self):
        held = mod.admit_cross_domain_shadow_weekly(snapshot(), "2026-W50", HOLD)
        stale = mod.admit_cross_domain_shadow_weekly(snapshot(), "2026-W50")
        self.assertEqual(held["status"], stale["status"])
        self.assertEqual(held["reason"], stale["reason"])
        self.assertEqual(held["freshness_state"], "HELD_BY_OWNER")
        self.assertEqual(held["hold_reason"], "OWNER_CLOSED_W49_W50_UNMERGED")
        self.assertEqual(held["lanes"], [])

    def test_incomplete_hold_declaration_is_ignored(self):
        for hold in ({"state": "HELD"}, {"state": "RELEASED", "reason": "X"}, "HELD", []):
            got = mod.admit_cross_domain_shadow_weekly(snapshot(), "2026-W50", hold)
            self.assertEqual(got["freshness_state"], "STALE_MULTI_CYCLE", hold)
            self.assertIsNone(got["hold_reason"], hold)
            self.assertEqual(got["lanes"], [], hold)

    def test_future_pointer_is_invalid_not_current(self):
        for hold in (None, HOLD):
            got = mod.admit_cross_domain_shadow_weekly(snapshot(), "2026-W46", hold)
            self.assertEqual(got["freshness_state"], "POINTER_IN_FUTURE_INVALID", hold)
            self.assertEqual(got["weeks_behind"], -2)
            self.assertIsNone(got["hold_reason"])

    def test_one_cycle_behind_is_review_pending(self):
        got = mod.admit_cross_domain_shadow_weekly(snapshot(), "2026-W49")
        self.assertEqual(got["freshness_state"], "ONE_CYCLE_REVIEW_PENDING")
        self.assertEqual(got["weeks_behind"], 1)
        self.assertEqual(got["lanes"], [])

    def test_current_pointer_is_admitted_unchanged_even_with_hold(self):
        for hold in (None, HOLD):
            got = mod.admit_cross_domain_shadow_weekly(snapshot(), "2026-W48", hold)
            self.assertEqual(got["freshness_state"], "CURRENT")
            self.assertEqual(got["weeks_behind"], 0)
            self.assertEqual(got["status"], "WEEKLY_RESEARCH_ADVISORY_ONLY")
            self.assertEqual(len(got["lanes"]), 3)

    def test_missing_or_invalid_pointer(self):
        for snap in ({}, None, {"week": "not-a-week"}, {"week": "2026-W54"}):
            got = mod.admit_cross_domain_shadow_weekly(snap, "2026-W50")
            self.assertEqual(got["freshness_state"], "POINTER_MISSING_OR_INVALID", snap)
            self.assertIsNone(got["weeks_behind"])
            self.assertEqual(got["status"], "PENDING_REVIEWED_WEEKLY_SNAPSHOT")

    def test_iso_year_boundary(self):
        self.assertEqual(mod._shadow_weeks_behind("2026-W53", "2027-W01"), 1)
        self.assertEqual(mod._shadow_weeks_behind("2026-W52", "2027-W02"), 3)


if __name__ == "__main__":
    unittest.main()

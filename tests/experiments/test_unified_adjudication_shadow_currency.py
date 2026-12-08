"""Unified adjudication marks whether its Shadow Registry input is current.

A W48 main pointer consumed by a W50 adjudication is still reported as
available (unchanged), but now carries its own clock, the expected week and
current=false, so downstream readers cannot mistake it for current evidence.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[2] / "scripts" / "experiments"))
import unified_experimental_adjudication as adjudication

LIFECYCLE = {"contract": "EXPERIMENT_LIFECYCLE_REGISTRY_v1", "candidates": []}
ADMISSIONS = {"contract": "EXPERIMENT_SCIENTIFIC_ADMISSION_REGISTRY_v1", "candidates": []}


def shadow(week):
    return {"contract": "SHADOW_WEEKLY_RELEVANCE_SNAPSHOT_v1", "week": week,
            "generated_at_utc": "2026-11-23T18:43:42.637499+00:00", "summary": {"n": 1}}


class UnifiedAdjudicationShadowCurrencyTest(unittest.TestCase):
    def test_w48_input_in_w50_is_marked_not_current(self):
        out = adjudication.build(LIFECYCLE, ADMISSIONS, shadow("2026-W48"), {}, "2026-12-07T21:33:59Z")
        snap = out["shadow_registry_snapshot"]
        self.assertEqual(snap["week"], "2026-W48")
        self.assertEqual(snap["expected_week"], "2026-W50")
        self.assertEqual(snap["generated_at_utc"], "2026-11-23T18:43:42.637499+00:00")
        self.assertIs(snap["current"], False)
        self.assertEqual(snap["summary"], {"n": 1})

    def test_same_week_input_is_current(self):
        out = adjudication.build(LIFECYCLE, ADMISSIONS, shadow("2026-W50"), {}, "2026-12-07T21:33:59Z")
        self.assertIs(out["shadow_registry_snapshot"]["current"], True)

    def test_missing_shadow_input_is_never_current(self):
        for value in ({}, None):
            snap = adjudication.build(LIFECYCLE, ADMISSIONS, value, {}, "2026-12-07T21:33:59Z")["shadow_registry_snapshot"]
            self.assertIsNone(snap["week"])
            self.assertIs(snap["current"], False)

    def test_unparseable_generation_clock_has_no_expected_week(self):
        snap = adjudication.build(LIFECYCLE, ADMISSIONS, shadow("2026-W48"), {}, "not-a-time")["shadow_registry_snapshot"]
        self.assertIsNone(snap["expected_week"])
        self.assertIs(snap["current"], False)

    def test_missing_week_with_unparseable_clock_is_never_current(self):
        # None == None must not read as current (review F2).
        weekless = {"contract": "SHADOW_WEEKLY_RELEVANCE_SNAPSHOT_v1", "summary": {"n": 1}}
        snap = adjudication.build(LIFECYCLE, ADMISSIONS, weekless, {}, "not-a-time")["shadow_registry_snapshot"]
        self.assertIsNone(snap["week"])
        self.assertIsNone(snap["expected_week"])
        self.assertIs(snap["current"], False)


if __name__ == "__main__":
    unittest.main()

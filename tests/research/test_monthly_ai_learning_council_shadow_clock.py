"""The monthly council's frozen context carries the Shadow Registry clock.

The shadow summary is passed through unchanged; its week and generation time
travel with it so a stale summary is never presented as clockless evidence.
"""
from __future__ import annotations

import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from scripts.research.monthly_ai_learning_council import build_context
from tests.research.test_monthly_ai_learning_council import dump, seed_repo

UTC = timezone.utc


class MonthlyCouncilShadowClockTests(unittest.TestCase):
    def test_shadow_summary_carries_week_and_generation_time(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            seed_repo(root, prior_month="2026-12")
            dump(root / "04_MARKET_LEARNING/shadow_registry/LATEST.json", {
                "contract": "SHADOW_WEEKLY_RELEVANCE_SNAPSHOT_v1", "week": "2026-W48",
                "generated_at_utc": "2026-11-23T18:43:42.637499+00:00", "summary": {"n": 1}})
            census = build_context(root, datetime(2026, 12, 8, 6, 15, tzinfo=UTC))["evidence_census"]
            self.assertEqual(census["shadow_registry_summary"], {"n": 1})
            self.assertEqual(census["shadow_registry_clock"],
                             {"week": "2026-W48", "generated_at_utc": "2026-11-23T18:43:42.637499+00:00"})

    def test_missing_shadow_clock_is_explicit_none(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            seed_repo(root, prior_month="2026-12")
            census = build_context(root, datetime(2026, 12, 8, 6, 15, tzinfo=UTC))["evidence_census"]
            self.assertEqual(census["shadow_registry_clock"], {"week": None, "generated_at_utc": None})


if __name__ == "__main__":
    unittest.main()

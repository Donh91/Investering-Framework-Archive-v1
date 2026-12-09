"""VERITAS WP03: the daily throughput receipt shows conflict reviews the budget guard skipped.

A skipped DAILY_CONFLICT_REVIEW leaves no API receipt, only review_status=SKIPPED_BUDGET_GUARD in the
Director's API_CONFLICT_ROUTER.json. These tests build a throwaway git repository offline.
"""
from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from datetime import date
from pathlib import Path
from zoneinfo import ZoneInfo

from scripts.health.build_daily_machine_throughput import _conflict_router_metrics

ZONE = ZoneInfo("Europe/Copenhagen")
BASE = "research/api_agent/outputs/daily"


def _repo(files: dict[str, object]) -> tuple[Path, str, tempfile.TemporaryDirectory]:
    tmp = tempfile.TemporaryDirectory()
    root = Path(tmp.name)
    git = ["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@t"]
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    for rel, value in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(value if isinstance(value, str) else json.dumps(value))
    subprocess.run(git + ["add", "-A"], check=True)
    subprocess.run(git + ["commit", "-q", "-m", "x"], check=True)
    sha = subprocess.check_output(git[:3] + ["rev-parse", "HEAD"], text=True).strip()
    return root, sha, tmp


SKIPPED = {"conflict_review": True, "review_status": "SKIPPED_BUDGET_GUARD", "review_requested": True}
REVIEWED = {"conflict_review": True}
NO_CONFLICT = {"conflict_review": False}


class ConflictRouterMetrics(unittest.TestCase):
    def _metrics(self, files, day=date(2026, 12, 8)):
        root, sha, tmp = _repo(files)
        self.addCleanup(tmp.cleanup)
        return _conflict_router_metrics(root, sha, set(files), day, ZONE)

    def test_counts_requested_and_budget_skipped_for_the_local_day(self):
        files = {
            f"{BASE}/2026/12/08/034902/API_CONFLICT_ROUTER.json": REVIEWED,
            f"{BASE}/2026/12/08/075117/API_CONFLICT_ROUTER.json": SKIPPED,
            f"{BASE}/2026/12/08/215048/API_CONFLICT_ROUTER.json": SKIPPED,
            f"{BASE}/2026/12/08/120000/API_CONFLICT_ROUTER.json": NO_CONFLICT,
        }
        self.assertEqual(self._metrics(files), {
            "daily_conflict_reviews_requested": 3,
            "daily_conflict_reviews_skipped_budget_guard": 2,
        })

    def test_utc_stamp_is_mapped_to_the_copenhagen_day(self):
        # 23:30Z on 12-07 is 00:30 local on 12-08; 23:30Z on 12-08 is 12-09 local.
        files = {
            f"{BASE}/2026/12/07/233000/API_CONFLICT_ROUTER.json": SKIPPED,
            f"{BASE}/2026/12/08/233000/API_CONFLICT_ROUTER.json": SKIPPED,
        }
        self.assertEqual(self._metrics(files)["daily_conflict_reviews_skipped_budget_guard"], 1)

    def test_other_files_and_bad_json_are_ignored(self):
        files = {
            f"{BASE}/2026/12/08/075117/DAILY_DIRECTOR_OUTPUT.json": SKIPPED,
            f"{BASE}/2026/12/08/075118/API_CONFLICT_ROUTER.json": "{not json",
            f"{BASE}/2026/12/08/075119/API_CONFLICT_ROUTER.json": ["list"],
            f"{BASE}/2026/12/08/999999/API_CONFLICT_ROUTER.json": SKIPPED,
            f"research/api_agent/outputs/conflicts/2026/12/08/075117/API_CONFLICT_ROUTER.json": SKIPPED,
        }
        self.assertEqual(self._metrics(files), {
            "daily_conflict_reviews_requested": 0,
            "daily_conflict_reviews_skipped_budget_guard": 0,
        })

    def test_review_status_counts_only_with_a_real_conflict(self):
        files = {f"{BASE}/2026/12/08/075117/API_CONFLICT_ROUTER.json": {"conflict_review": "true", "review_status": "SKIPPED_BUDGET_GUARD"}}
        self.assertEqual(self._metrics(files)["daily_conflict_reviews_requested"], 0)


if __name__ == "__main__":
    unittest.main()

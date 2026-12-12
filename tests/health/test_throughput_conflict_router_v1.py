"""VERITAS WP03: the daily throughput receipt accounts for every Director conflict from same-stamp evidence.

A detected conflict is only a candidate. daily-director-shadow.yml attempts a review only when delta_ready and fresh_ready;
otherwise it writes a DAILY_DIRECTOR_SHADOW receipt with a SKIPPED_ status. A budget-guard skip leaves no review receipt,
only review_status=SKIPPED_BUDGET_GUARD in API_CONFLICT_ROUTER.json. These tests build a throwaway git repository offline.
"""
from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from datetime import date
from pathlib import Path
from zoneinfo import ZoneInfo

from scripts.health.build_daily_machine_throughput import (
    CONFLICT_METRIC_KEYS,
    _conflict_router_metrics,
    render_markdown,
)

ZONE = ZoneInfo("Europe/Copenhagen")
DAILY = "research/api_agent/outputs/daily"
CONFLICTS = "research/api_agent/outputs/conflicts"

ROUTER_CONFLICT = {"conflict_review": True}
ROUTER_BUDGET = {"conflict_review": True, "review_status": "SKIPPED_BUDGET_GUARD", "review_requested": True}
ROUTER_NONE = {"conflict_review": False}


def receipt(task: str, status: str) -> dict:
    return {"contract": "API_AGENT_RECEIPT_v3", "task": task, "status": status}


DIRECTOR_PASS = receipt("DAILY_DIRECTOR_SHADOW", "PASS")
DIRECTOR_NO_DELTA = receipt("DAILY_DIRECTOR_SHADOW", "SKIPPED_NO_DELTA")
DIRECTOR_ANALYZED = receipt("DAILY_DIRECTOR_SHADOW", "SKIPPED_OWNER_RUN_ALREADY_ANALYZED")
REVIEW_PASS = receipt("DAILY_CONFLICT_REVIEW", "PASS")
REVIEW_FAIL = receipt("DAILY_CONFLICT_REVIEW", "API_OUTPUT_INVALID")  # api_gateway.py: PASS | API_OUTPUT_INVALID | COST_EXCEEDED


def run(stamp: str, router: object, director: object = None, review: object = None) -> dict[str, object]:
    files: dict[str, object] = {f"{DAILY}/{stamp}/API_CONFLICT_ROUTER.json": router}
    if director is not None:
        files[f"{DAILY}/{stamp}/DAILY_DIRECTOR_RECEIPT.json"] = director
    if review is not None:
        files[f"{CONFLICTS}/{stamp}/DAILY_CONFLICT_RECEIPT.json"] = review
    return files


def expected(**nonzero: int) -> dict[str, int]:
    out = dict.fromkeys(CONFLICT_METRIC_KEYS, 0)
    for key, value in nonzero.items():
        full = key if key in out else f"daily_conflict_reviews_{key}"
        assert full in out, key
        out[full] = value
    return out


class ConflictRouterMetrics(unittest.TestCase):
    def _metrics(self, *runs: dict[str, object], day: date = date(2026, 12, 8)) -> dict[str, int]:
        files: dict[str, object] = {}
        for r in runs:
            files.update(r)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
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
        return _conflict_router_metrics(root, sha, set(files), day, ZONE)

    # The NEXUS reproduction: a flagged Director run that skipped for no delta is not a review request.
    def test_no_delta_conflict_is_detected_but_not_eligible(self):
        got = self._metrics(run("2026/12/08/080000", ROUTER_CONFLICT, DIRECTOR_NO_DELTA))
        self.assertEqual(got, expected(daily_conflicts_detected=1, not_eligible=1))

    def test_already_analyzed_owner_run_is_not_eligible(self):
        got = self._metrics(run("2026/12/08/080000", ROUTER_CONFLICT, DIRECTOR_ANALYZED))
        self.assertEqual(got, expected(daily_conflicts_detected=1, not_eligible=1))

    def test_budget_skip_on_an_eligible_run(self):
        got = self._metrics(run("2026/12/08/080000", ROUTER_BUDGET, DIRECTOR_PASS))
        self.assertEqual(got, expected(daily_conflicts_detected=1, eligible=1, skipped_budget_guard=1))

    def test_completed_and_failed_reviews_need_a_same_stamp_receipt(self):
        got = self._metrics(
            run("2026/12/08/080000", ROUTER_CONFLICT, DIRECTOR_PASS, REVIEW_PASS),
            run("2026/12/08/120000", ROUTER_CONFLICT, DIRECTOR_PASS, REVIEW_FAIL),
        )
        self.assertEqual(got, expected(daily_conflicts_detected=2, eligible=2, completed=1, failed=1))

    def test_review_receipt_at_another_stamp_does_not_count(self):
        files = run("2026/12/08/080000", ROUTER_CONFLICT, DIRECTOR_PASS)
        files[f"{CONFLICTS}/2026/12/08/080001/DAILY_CONFLICT_RECEIPT.json"] = REVIEW_PASS
        self.assertEqual(self._metrics(files), expected(daily_conflicts_detected=1, eligible=1, unaccounted=1))

    def test_eligible_conflict_without_review_or_budget_marker_is_unaccounted(self):
        got = self._metrics(run("2026/12/08/080000", ROUTER_CONFLICT, DIRECTOR_PASS))
        self.assertEqual(got, expected(daily_conflicts_detected=1, eligible=1, unaccounted=1))

    def test_missing_or_mismatched_director_receipt_is_unproven_not_eligible(self):
        got = self._metrics(
            run("2026/12/08/080000", ROUTER_BUDGET),
            run("2026/12/08/090000", ROUTER_CONFLICT, receipt("DAILY_CONFLICT_REVIEW", "PASS")),
            run("2026/12/08/100000", ROUTER_CONFLICT, {"task": "DAILY_DIRECTOR_SHADOW", "status": "PASS"}),
            run("2026/12/08/110000", ROUTER_CONFLICT, "{not json"),
        )
        # the first run carries a budget marker without Director evidence: unproven and contradictory (see below)
        self.assertEqual(got, expected(daily_conflicts_detected=4, director_evidence_missing=4,
                                       daily_conflict_review_evidence_conflicts=1))

    def test_missing_director_evidence_keeps_contradictory_review_and_budget_evidence(self):
        # NEXUS #212/7647356341: a review receipt or a budget marker exists only on the eligible path, so either one at a
        # stamp without Director evidence contradicts that missing evidence. It stays unproven (never eligible) and is
        # counted as contradictory, as on the other branches. A bare missing receipt is not a contradiction.
        got = self._metrics(
            run("2026/12/08/080000", ROUTER_CONFLICT, review=REVIEW_PASS),
            run("2026/12/08/090000", ROUTER_BUDGET),
            run("2026/12/08/100000", ROUTER_CONFLICT, review=REVIEW_FAIL),
            run("2026/12/08/110000", ROUTER_CONFLICT),
        )
        self.assertEqual(got, expected(daily_conflicts_detected=4, director_evidence_missing=4,
                                       daily_conflict_review_evidence_conflicts=3))

    def test_mismatched_review_receipt_does_not_count_as_a_review(self):
        got = self._metrics(run("2026/12/08/080000", ROUTER_CONFLICT, DIRECTOR_PASS, receipt("DAILY_DIRECTOR_SHADOW", "PASS")))
        self.assertEqual(got, expected(daily_conflicts_detected=1, eligible=1, unaccounted=1))

    # VERITAS (Bridge #212/7559039120): only the exact receipt contract and documented statuses are evidence.
    def test_only_the_exact_receipt_contract_is_director_evidence(self):
        got = self._metrics(*(
            run(f"2026/12/08/0{i}0000", ROUTER_CONFLICT, {**DIRECTOR_PASS, "contract": contract})
            for i, contract in enumerate(("INVALID_API_AGENT_RECEIPT", "API_AGENT_RECEIPT_v2", "API_AGENT_RECEIPT_v3x",
                                          "api_agent_receipt_v3", None, ["API_AGENT_RECEIPT_v3"]))
        ))
        self.assertEqual(got, expected(daily_conflicts_detected=6, director_evidence_missing=6))

    def test_missing_boolean_or_undocumented_director_status_is_unproven(self):
        statuses = (None, True, False, "", "pass", "SKIPPED_SOMETHING_NEW", "FAILED", 0, {"status": "PASS"})
        runs = [run(f"2026/12/08/0{i}0000", ROUTER_BUDGET, {**DIRECTOR_PASS, "status": status})
                for i, status in enumerate(statuses)]
        runs.append(run("2026/12/08/100000", ROUTER_BUDGET, {k: v for k, v in DIRECTOR_PASS.items() if k != "status"}))
        # every run also carries a budget marker, which without valid Director evidence is contradictory
        self.assertEqual(self._metrics(*runs), expected(daily_conflicts_detected=10, director_evidence_missing=10,
                                                        daily_conflict_review_evidence_conflicts=10))

    def test_every_documented_attempted_director_status_is_eligible(self):
        got = self._metrics(*(
            run(f"2026/12/08/0{i}0000", ROUTER_BUDGET, receipt("DAILY_DIRECTOR_SHADOW", status))
            for i, status in enumerate(("PASS", "API_OUTPUT_INVALID", "COST_EXCEEDED"))
        ))
        self.assertEqual(got, expected(daily_conflicts_detected=3, eligible=3, skipped_budget_guard=3))

    def test_a_review_receipt_needs_the_exact_contract_and_a_documented_status(self):
        bad = ({**REVIEW_PASS, "contract": "INVALID_API_AGENT_RECEIPT"}, {**REVIEW_PASS, "status": None},
               {**REVIEW_PASS, "status": True}, {**REVIEW_PASS, "status": "FAILED"},
               {k: v for k, v in REVIEW_PASS.items() if k != "status"})
        got = self._metrics(*(run(f"2026/12/08/0{i}0000", ROUTER_CONFLICT, DIRECTOR_PASS, review)
                              for i, review in enumerate(bad)))
        self.assertEqual(got, expected(daily_conflicts_detected=5, eligible=5, unaccounted=5))
        got = self._metrics(
            run("2026/12/08/080000", ROUTER_CONFLICT, DIRECTOR_PASS, receipt("DAILY_CONFLICT_REVIEW", "API_OUTPUT_INVALID")),
            run("2026/12/08/090000", ROUTER_CONFLICT, DIRECTOR_PASS, receipt("DAILY_CONFLICT_REVIEW", "COST_EXCEEDED")),
        )
        self.assertEqual(got, expected(daily_conflicts_detected=2, eligible=2, failed=2))

    def test_contradictory_evidence_is_flagged(self):
        got = self._metrics(
            run("2026/12/08/080000", ROUTER_BUDGET, DIRECTOR_NO_DELTA),
            run("2026/12/08/090000", ROUTER_CONFLICT, DIRECTOR_NO_DELTA, REVIEW_PASS),
            run("2026/12/08/100000", ROUTER_BUDGET, DIRECTOR_PASS, REVIEW_PASS),
        )
        self.assertEqual(got, expected(
            daily_conflicts_detected=3, not_eligible=2, eligible=1, completed=1, daily_conflict_review_evidence_conflicts=3,
        ))

    def test_utc_stamp_is_mapped_to_the_copenhagen_day(self):
        # 23:30Z on 12-07 is 00:30 local on 12-08; 23:30Z on 12-08 is 12-09 local.
        got = self._metrics(
            run("2026/12/07/233000", ROUTER_BUDGET, DIRECTOR_PASS),
            run("2026/12/08/233000", ROUTER_BUDGET, DIRECTOR_PASS),
        )
        self.assertEqual(got, expected(daily_conflicts_detected=1, eligible=1, skipped_budget_guard=1))

    def test_non_conflicts_other_files_and_bad_routers_are_ignored(self):
        files = run("2026/12/08/080000", ROUTER_NONE, DIRECTOR_PASS)
        files[f"{DAILY}/2026/12/08/080001/DAILY_DIRECTOR_OUTPUT.json"] = ROUTER_BUDGET
        files[f"{DAILY}/2026/12/08/080002/API_CONFLICT_ROUTER.json"] = "{not json"
        files[f"{DAILY}/2026/12/08/080003/API_CONFLICT_ROUTER.json"] = ["list"]
        files[f"{DAILY}/2026/12/08/999999/API_CONFLICT_ROUTER.json"] = ROUTER_BUDGET
        files[f"{DAILY}/2026/12/08/080004/API_CONFLICT_ROUTER.json"] = {"conflict_review": "true"}
        files[f"{CONFLICTS}/2026/12/08/080005/API_CONFLICT_ROUTER.json"] = ROUTER_BUDGET
        self.assertEqual(self._metrics(files), expected())


class _Zero(dict):
    def __missing__(self, key):
        return _Zero()

    def __format__(self, spec):
        return format(0, spec)

    def __str__(self):
        return "0"


class ConflictMarkdown(unittest.TestCase):
    def _render(self, **metrics: int) -> str:
        r = _Zero()
        r["ai_analysis"] = _Zero({**expected(), "estimated_cost_usd": 0.0, **metrics})
        return render_markdown(r)

    def test_markdown_shows_detection_eligibility_and_outcomes(self):
        md = self._render(daily_conflicts_detected=5, daily_conflict_reviews_eligible=4,
                          daily_conflict_reviews_not_eligible=1, daily_conflict_reviews_completed=1,
                          daily_conflict_reviews_skipped_budget_guard=3)
        self.assertIn("Director conflicts detected: **5** (4 eligible for review, 1 not eligible, 0 without Director evidence)", md)
        self.assertIn("Conflict reviews: **1 completed, 0 failed, 3 skipped by the budget guard, 0 unaccounted**", md)
        self.assertNotIn("contradictory", md)

    def test_markdown_flags_contradictory_evidence(self):
        self.assertIn("(2 with contradictory evidence)", self._render(daily_conflict_review_evidence_conflicts=2))


if __name__ == "__main__":
    unittest.main()

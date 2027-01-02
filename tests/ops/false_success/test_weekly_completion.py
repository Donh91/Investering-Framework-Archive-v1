"""Small synthetic controls. Do not rely on a live remote or on the current queue."""
import unittest
from unittest.mock import Mock

from scripts.ops.false_success.weekly_completion import (
    Archive, QUALIFIED, compare, funnel, identity, learning_signal, package_hash,
    task_contract_hash, unique, utc,
)


def task(sig, **kw):
    row = {"signature": sig, "state": "CODEX_READY", **kw}
    row["task_contract_sha256"] = task_contract_hash(row)
    return row


class CompletionTests(unittest.TestCase):
    def setUp(self):
        time = "2026-12-10T00:00:00Z"
        self.row = dict(candidate_id="c", scientific_admission_status=QUALIFIED,
                        semantic_fingerprint="fp", forecast_ids=["f"], matured_outcome_count=2,
                        scientific_score_eligible_outcome_count=0, outcome_evidence_state="MATURED_SOME",
                        scientific_score_nonadmission_counts_v1={"ANCHOR": 2})
        self.registry = dict(contract="EXPERIMENT_LIFECYCLE_REGISTRY_v1", generated_at_utc=time,
                             outcome_count_contract="EXPERIMENT_OUTCOME_COUNTS_v2",
                             candidate_count=1, candidates=[self.row])
        self.admission = dict(contract="EXPERIMENT_SCIENTIFIC_ADMISSION_REGISTRY_v1",
                              candidate_count=1, generated_at_utc=time,
                              candidates=[dict(candidate_id="c", status=QUALIFIED, duplicate_of=None,
                                               semantic_fingerprint="fp")])

    def test_matured_and_multiple_rejections_do_not_mean_score_or_use(self):
        result = funnel(self.registry, self.admission)
        self.assertEqual(result["nonadmission_affected_candidates_nonexclusive"], {"ANCHOR": 1})
        self.assertEqual(result["nonadmission_outcomes"], {"ANCHOR": 2})
        self.assertEqual(result["eligible_outcomes"], 0)
        self.assertIsNone(result["decision_improvements"])

    def test_wrong_admission_generation(self):
        self.admission["generated_at_utc"] = "2026-12-01T00:00:00Z"
        with self.assertRaises(ValueError):
            funnel(self.registry, self.admission)

    def test_ambiguous_or_impossible_counts(self):
        self.row["scientific_score_eligible_outcome_count"] = 3
        with self.assertRaises(ValueError):
            funnel(self.registry, self.admission)
        with self.assertRaises(ValueError):
            unique([self.row, self.row], "candidate_id")

    def test_learning_receipt_tampering(self):
        common = dict(iso_year=2026, iso_week=51)
        impact = dict(common, contract="LEARNING_DECISION_IMPACT_v1", learning_input_present=True,
                      assessment_status="EVALUABLE_NO_INCREMENTAL_INPUT",
                      changed_calibration_decision=False, potential_incremental_inputs=[])
        machine = dict(common, contract="MASTER_MONDAY_MACHINE_PACKAGE_v1",
                       learning_decision_impact=impact)
        machine["package_sha256"] = package_hash(machine)
        pointer = dict(common, contract="MASTER_MONDAY_DELIVERY_POINTER_v1",
                       machine_package_sha256=machine["package_sha256"],
                       learning_decision_impact_status=impact["assessment_status"],
                       learning_changed_calibration_decision=False)
        self.assertEqual(learning_signal(2026, 51, pointer, machine, impact), "REPORTED_NO_INCREMENTAL_INPUT")
        machine["consumer_receipt"] = {"status": "PASS"}
        self.assertEqual(learning_signal(2026, 51, pointer, machine, impact), "UNKNOWN_BINDING")

    def test_selection_is_blind_to_future_receipts_and_contract_changes(self):
        q = [task("a"), task("b", requested_priority="EXPEDITED"), task("c"), task("d")]
        state = unique(q + [task("e", depends_on_signatures=["d", "d"])], "signature")
        before = compare(q, state, set(), set(), 2)
        after = compare(q, state, set(), {identity(q[1]), ("d", "other")}, 2)
        self.assertEqual(before["challenger"], ["d", "b"])
        self.assertEqual(before["challenger"], after["challenger"])
        self.assertEqual(after["challenger_hits"], 1)
        self.assertEqual(after["queue_order"], ["a", "b"])
        self.assertEqual(after["dependency_edges"], 1)
        with self.assertRaises(ValueError):
            compare(q, {**state, "a": task("a", state="RESOLVED")}, set(), set())

    def test_merge_reference_requires_pre_cut_subject_and_test_addition(self):
        a = Archive.__new__(Archive)
        old, newer = "a" * 40, "b" * 40
        sig = "12345678" + "0" * 12
        q = [task(sig, allowed_change_scope=["tests/test_s.py"],
                  candidate_id="codex-s", first_observed_at_utc="2026-12-01T00:00:00Z")]
        a.times = {newer: utc("2026-12-08T00:00:00Z"), old: utc("2026-12-02T00:00:00Z")}
        a.order = {newer: 0, old: 1}
        a.titles = [newer + " fix 12345678 (#10)", old + " unrelated"]
        a.git = Mock(return_value=b"+ cites codex-s.")
        self.assertEqual(a.recheck(old, q), {})
        self.assertEqual(a.recheck(newer, q), {sig: newer})
        for patch in (b"- cites codex-s", b"+ cites codex-s-1"):
            a.git.return_value = patch
            self.assertEqual(a.recheck(newer, q), {})

    def test_half_open_cut_with_offset_and_naive_time_rejected(self):
        a = Archive.__new__(Archive)
        a.times = {"after": utc("2026-12-30T00:00:00Z"), "at": utc("2026-12-29T23:00:00Z"),
                   "before": utc("2026-12-29T22:59:59Z")}
        self.assertEqual(a.cut(utc("2026-12-30T00:00:00+01:00")), "before")
        with self.assertRaises(ValueError):
            a.cut(utc("2026-12-31T00:00:00+01:00"))
        with self.assertRaises(ValueError):
            utc("2026-12-30T00:00:00")


if __name__ == "__main__":
    unittest.main()


class LocalWindow(unittest.TestCase):
    def test_calendar_week_preserves_both_clock_transitions(self):
        from datetime import datetime
        from scripts.ops.false_success.historical_truth import ZONE
        from scripts.ops.false_success.weekly_completion import week_window
        for month, day, hours in [(3, 30, 167), (10, 26, 169)]:
            start, end = week_window(datetime(2026, month, day, tzinfo=ZONE))
            self.assertEqual((end-start).total_seconds(), hours*3600)
            self.assertEqual(start.astimezone(ZONE).hour, 0)

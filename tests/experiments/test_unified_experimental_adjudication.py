import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[2] / "scripts" / "experiments"))
import unified_experimental_adjudication as adjudication


class UnifiedExperimentalAdjudicationTest(unittest.TestCase):
    def test_supported_candidate_routes_to_incremental_value_review_without_promotion(self):
        lifecycle = {
            "contract": "EXPERIMENT_LIFECYCLE_REGISTRY_v1",
            "candidates": [{"candidate_id": "EC-1", "title": "candidate", "kind": "SENSOR_COMBINATION", "state": "MATURED_SUPPORTED", "matured_outcome_count": 5, "scientific_score_eligible_outcome_count": 5, "replication_receipts": ["REPLICATED_FIRED"]}],
        }
        admissions = {"contract": "EXPERIMENT_SCIENTIFIC_ADMISSION_REGISTRY_v1", "candidates": [{"candidate_id": "EC-1", "status": "QUALIFIED_FOR_FORWARD_TEST"}]}
        out = adjudication.build(lifecycle, admissions, {}, {}, "2026-08-24T07:05:00Z")
        self.assertFalse(out["canonical_effect"])
        self.assertFalse(out["portfolio_execution"])
        self.assertEqual(out["candidate_actions"][0]["selected_action"], "RUN_INCREMENTAL_VALUE_AND_ADVERSARIAL_REVIEW")

    def test_false_maturity_never_gives_support(self):
        row = {"candidate_id": "CENSORED", "state": "MATURED_SUPPORTED",
               "matured_outcome_count": 25, "scientific_score_eligible_outcome_count": 0}
        got = adjudication.candidate_action(row, {"status": "QUALIFIED_FOR_FORWARD_TEST"})
        self.assertEqual(got["selected_action"], "WAIT_FOR_MORE_PROSPECTIVE_EVIDENCE")
        self.assertEqual(got["matured_outcome_count"], 25)
        self.assertEqual(got["scientific_score_eligible_outcome_count"], 0)

    def test_bad_eligible_counter_fails_closed(self):
        for bad in (None, "25", True, -1, 26):
            row = {"candidate_id": "BAD", "state": "MATURED_SUPPORTED",
                   "matured_outcome_count": 25, "scientific_score_eligible_outcome_count": bad}
            self.assertEqual(adjudication.candidate_action(row, None)["scientific_score_eligible_outcome_count"], 0)

    def test_duplicate_is_archived_without_new_execution_authority(self):
        lifecycle = {"contract": "EXPERIMENT_LIFECYCLE_REGISTRY_v1", "candidates": [{"candidate_id": "EC-2", "title": "duplicate", "kind": "SENSOR_COMBINATION", "state": "INCUBATING"}]}
        admissions = {"contract": "EXPERIMENT_SCIENTIFIC_ADMISSION_REGISTRY_v1", "candidates": [{"candidate_id": "EC-2", "status": "SEMANTIC_DUPLICATE_KEEP_SHADOW"}]}
        out = adjudication.build(lifecycle, admissions, {}, {}, "2026-08-24T07:05:00Z")
        self.assertEqual(out["candidate_actions"][0]["selected_action"], "ARCHIVE_ONLY_DUPLICATE")
        self.assertEqual(out["summary"]["escalation_review_count"], 0)


class NonadmissionDiagnosticTest(unittest.TestCase):
    stamp = "2026-12-28T14:46:09Z"
    issued = "2026-12-28T18:46:55Z"
    field = "nonadmission_diagnostic_v1"
    clock = "FORECAST_SOURCE_ANCHOR_REJECTED"
    binding = "BINDING_OR_OTHER_VALIDATION_REJECTED"
    prerequisite = "OUTCOME_PREREQUISITE_NOT_MET"

    def inputs(self, reasons):
        rows, admissions = [], []
        for i, counts in enumerate(reasons):
            identity = {"candidate_id": f"EC-{i:020x}", "semantic_fingerprint": f"{i:064x}"}
            status = "QUALIFIED_FOR_FORWARD_TEST"
            rows.append({**identity, "scientific_admission_status": status,
                         "state": "MATURED_INCONCLUSIVE", "matured_state_reason_v1": None,
                         "matured_outcome_count": sum(counts.values()),
                         "scientific_score_eligible_outcome_count": 0,
                         "scientific_score_nonadmission_counts_v1": counts})
            admissions.append({**identity, "status": status})
        common = {"candidate_count": len(rows), "generated_at_utc": self.stamp}
        return (
            {**common, "contract": "EXPERIMENT_LIFECYCLE_REGISTRY_v1", "candidates": rows,
             "authority": "SHADOW_ONLY_NO_AUTOMATIC_PROMOTION",
             "outcome_count_contract": "EXPERIMENT_OUTCOME_COUNTS_v2"},
            {**common, "contract": "EXPERIMENT_SCIENTIFIC_ADMISSION_REGISTRY_v1",
             "authority": "RESEARCH_ONLY_NON_CANONICAL", "candidates": admissions},
        )

    def build(self, lifecycle, admissions):
        return adjudication.build(lifecycle, admissions, {"week": "2026-W51"}, {}, self.issued)

    def test_december_shape_with_synthetic_counts_preserves_all_prior_products(self):
        # Aggregate regression only. These rows are not historical forecasts.
        rows = ([{self.clock: 235}, {self.clock: 1369}] + [{self.clock: 1}] * 310
                + [{self.clock: 1, self.binding: 1}] * 18
                + [{self.clock: 1, self.binding: 185, self.prerequisite: 204}, {self.prerequisite: 1}])
        lifecycle, admissions = self.inputs(rows)
        output = self.build(lifecycle, admissions)
        diagnostic = output.pop(self.field)
        self.assertEqual(diagnostic["status"], "RECONCILED")
        self.assertEqual(diagnostic["first_refusal_outcome_counts"],
                         {self.clock: 1933, self.binding: 203, self.prerequisite: 205})
        self.assertEqual(diagnostic["candidate_groups"], {self.clock: 312, "MIXED": 19, self.prerequisite: 1})
        self.assertEqual(diagnostic["first_refusals_by_candidate"]["EC-" + "0" * 20], {self.clock: 235})
        self.assertEqual(diagnostic["candidates_without_decision_rule"], 0)
        self.assertFalse(output["shadow_registry_snapshot"]["current"])
        self.assertEqual(output["summary"]["action_counts"], {"KEEP_SHADOW_INCONCLUSIVE": 332})
        self.assertEqual(output["escalation_queue"], [])
        for row in lifecycle["candidates"]:
            del row["scientific_score_nonadmission_counts_v1"]
        legacy = self.build(lifecycle, admissions)
        self.assertEqual(legacy.pop(self.field), {"status": "UNAVAILABLE"})
        self.assertEqual(output, legacy)

    def test_missing_rule_is_not_an_additional_refusal(self):
        lifecycle, admissions = self.inputs([{"SETTLEMENT_SOURCE_ANCHOR_REJECTED": 1}, {}])
        for row in lifecycle["candidates"]:
            row["matured_outcome_count"] += 1
            row["scientific_score_eligible_outcome_count"] = 1
            row["matured_state_reason_v1"] = "NO_PREREGISTERED_DECISION_RULE"
        output = self.build(lifecycle, admissions)
        self.assertEqual(output[self.field]["candidates_without_decision_rule"], 2)
        self.assertEqual(output[self.field]["first_refusal_outcome_counts"],
                         {"SETTLEMENT_SOURCE_ANCHOR_REJECTED": 1})
        self.assertEqual(output["escalation_queue"], [])
        row["matured_state_reason_v1"] = None
        self.assertEqual(self.build(lifecycle, admissions)[self.field], {"status": "UNAVAILABLE"})

    def test_incomplete_or_unrecognized_reasons_never_supply_totals(self):
        for bad in (None, {}, {"unknown": 1}, {self.clock: -1}, {self.clock: True},
                    {self.clock: 1.0}, {self.clock: "1"}, {self.clock: 2}, {self.clock: 0}):
            lifecycle, admissions = self.inputs([{self.clock: 1}])
            lifecycle["candidates"][0]["scientific_score_nonadmission_counts_v1"] = bad
            self.assertEqual(self.build(lifecycle, admissions)[self.field], {"status": "UNAVAILABLE"})

    def test_incompatible_inputs_cannot_reconcile(self):
        lifecycle, admissions = self.inputs([{self.clock: 1}, {self.binding: 1}])
        row = lifecycle["candidates"][0]
        for target, key, wrong in (
            (row, "scientific_score_eligible_outcome_count", False),
            (row, "matured_outcome_count", True),
            (row, "semantic_fingerprint", "f" * 64),
            (row, "candidate_id", lifecycle["candidates"][1]["candidate_id"]),
            (admissions["candidates"][0], "candidate_id", "EC-" + "f" * 20),
            (admissions, "generated_at_utc", "2026-12-28T14:46:10Z"),
            (admissions, "candidate_count", 1),
        ):
            previous, target[key] = target[key], wrong
            self.assertEqual(self.build(lifecycle, admissions)[self.field], {"status": "UNAVAILABLE"})
            target[key] = previous
        lifecycle["generated_at_utc"] = admissions["generated_at_utc"] = "2026-12-29T00:00:00Z"
        self.assertEqual(self.build(lifecycle, admissions)[self.field], {"status": "UNAVAILABLE"})


if __name__ == "__main__":
    unittest.main()

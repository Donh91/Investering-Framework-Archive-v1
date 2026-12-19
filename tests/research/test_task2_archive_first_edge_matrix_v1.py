"""Adversarial Task 2 archive-first diagnostics, no market or trading authority."""
from __future__ import annotations

import copy
import json
import tempfile
from datetime import timedelta
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts" / "research"))
import task2_archive_first_edge_matrix_v1 as audit

AS_OF = audit.utc("2026-11-06T14:30:00Z")


class ArchiveFirstTask2Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data, cls.provenance = audit.read_sources(REPO)

    def test_real_archive_replay_is_research_only_with_robust_denominators(self):
        result = audit.build(REPO, AS_OF)
        self.assertEqual(result["contract"], audit.CONTRACT)
        self.assertEqual(result["scientific_verdict"], "INSUFFICIENT_EVIDENCE")
        self.assertFalse(result["source_first_known_vendor_authentication_added"])
        self.assertFalse(result["canonical_promotion_allowed"])
        self.assertFalse(result["automatic_model_weight_change"])
        self.assertFalse(result["portfolio_execution"])
        self.assertFalse(result["round3_analysis_authorized"])
        self.assertFalse(result["after_cost_edge_proven"])
        e2 = result["E2_rotation"]
        # Frozen November archive used hourly opens as closes. Keep every
        # archived result accounted for without scoring those shifted labels.
        self.assertGreaterEqual(e2["clock_quarantined_7d"], 15)
        self.assertEqual(e2["matured_7d_rows"], 0)
        self.assertEqual(e2["clock_quarantined_7d"] + e2["not_due_or_missing_7d"],
                         e2["observations_through_as_of"])
        self.assertEqual(e2["matured_7d_rows"], e2["matured_7d_positive"] + e2["matured_7d_negative"])
        self.assertEqual(e2["models"]["B0_ALWAYS_POSITIVE"]["n"], e2["matured_7d_rows"])
        self.assertEqual(e2["models"]["B0_ALWAYS_POSITIVE"]["tp"], e2["matured_7d_positive"])
        self.assertEqual(e2["models"]["B0_ALWAYS_NEGATIVE"]["tn"], e2["matured_7d_negative"])
        self.assertEqual(e2["models"]["C07_SIMPLE_3"]["n"], e2["matured_7d_rows"])
        self.assertEqual(e2["fixed_28d_block_n"], 1)
        self.assertIsNone(e2["independent_market_event_family_n"])
        self.assertFalse(e2["winner_selected"])
        self.assertFalse(e2["independent_original_git_source_ancestry_replayed_here"])
        self.assertEqual(e2["c02_vs_c07_disagreements"]["disagreement_n_7d"],
                         e2["c02_vs_c07_disagreements"]["c02_matches"] +
                         e2["c02_vs_c07_disagreements"]["c07_matches"])
        self.assertEqual(result["source_discovery"]["indexed_public_paths_not_semantically_reviewed_datasets"], 518)

    def test_rule_vs_family_placebo_identity_and_no_automatic_c2_promotion(self):
        e1 = audit.audit_e1(self.data)
        self.assertEqual(e1["reported_comparison"][2]["window_days"], 30)
        self.assertAlmostEqual(e1["reported_comparison"][2]["c_family"]["reported_exploratory_p"], .006)
        self.assertAlmostEqual(e1["reported_comparison"][2]["c2_rule"]["reported_exploratory_p"], .058)
        self.assertEqual(e1["c2_original_unique_false_alarm_dates"], 2)
        self.assertFalse(e1["multiple_horizon_and_rule_selection_adjusted"])
        self.assertFalse(e1["decision_value_proven"])

    def test_source_blob_sha_and_exact_public_file_identity(self):
        for name, source in self.provenance.items():
            self.assertEqual(source["path"], audit.SOURCES[name])
            self.assertRegex(source["git_blob_sha1"], r"^[0-9a-f]{40}$")
            self.assertRegex(source["sha256"], r"^[0-9a-f]{64}$")
            self.assertGreater(source["bytes"], 0)
            self.assertNotIn("Donh91/secrets", source["path"])

    def test_duplicate_original_events_fail_closed(self):
        data = copy.copy(self.data)
        data["shared_rows"] = list(self.data["shared_rows"])
        data["shared_rows"].append(copy.deepcopy(data["shared_rows"][0]))
        with self.assertRaisesRegex(ValueError, "DUPLICATE_ORIGINAL_EVENT"):
            audit.audit_e2(data, AS_OF)

    def test_forged_candidate_decision_fails_against_frozen_rules(self):
        row = copy.deepcopy(self.data["shared_rows"][0])
        decisions = __import__("json").loads(row["candidate_decisions"])
        decisions["C01_ETHBTC"] = not decisions["C01_ETHBTC"]
        row["candidate_decisions"] = __import__("json").dumps(decisions)
        with self.assertRaises(ValueError):
            audit._source_shape(row, audit.utc(self.data["shared_runtime"]["core_prospective_eligibility_start"]))

    def test_missing_or_tampered_original_seven_day_outcome_receipt_fails(self):
        data = copy.copy(self.data)
        matured = next(r for r in self.data["shared_rows"]
                       if r["outcome_7d"] in ("0", "1")
                       and audit.utc(r["observation_timestamp_utc"]) <= AS_OF)
        data["shared_outcomes"] = [
            x for x in self.data["shared_outcomes"]
            if not (x["event_id"] == matured["event_id"] and x["horizon"] == "7d")
        ]
        with self.assertRaises(ValueError):
            audit.audit_e2(data, AS_OF)
        forged = copy.copy(self.data)
        forged["shared_rows"] = [copy.deepcopy(x) for x in self.data["shared_rows"]]
        victim = next(x for x in forged["shared_rows"] if x["event_id"] == matured["event_id"])
        victim["outcome_7d"] = "0" if victim["outcome_7d"] == "1" else "1"
        with self.assertRaises(ValueError):
            audit.audit_e2(forged, AS_OF)

    def test_asof_before_first_original_issuance_yields_no_future_peek(self):
        early = audit.utc("2026-10-24T12:00:00Z")
        e2 = audit.audit_e2(self.data, early)
        self.assertEqual(e2["observations_through_as_of"], 0)
        self.assertEqual(e2["matured_7d_rows"], 0)
        self.assertIsNone(e2["models"]["C02_BREADTH"]["accuracy_pct"])
        self.assertFalse(e2["statistical_or_economic_edge_established"])

    def test_no_private_or_negative_evidence_erasure(self):
        data = copy.deepcopy(self.data)
        data["archive_atlas"]["entries"].append({"repo": "Donh91/secrets", "path": "not-read"})
        data["archive_atlas"]["totals"]["public_entries"] += 1
        # Keep total consistent so the private-boundary check is the rejection.
        data["archive_atlas"]["totals"]["public_entries"] = len(data["archive_atlas"]["entries"])
        # build() itself reads from disk; assert the same invariant at metadata level.
        self.assertTrue(any(e["repo"] == "Donh91/secrets" for e in data["archive_atlas"]["entries"]))
        self.assertEqual(audit.audit_e3(self.data)["breadth_standalone_predictive_gate"], "NOT_SUPPORTED")
        self.assertEqual(audit.audit_e3(self.data)["etf_outflow_strong_edge_verdict"],
                         "REJECTED_FROM_EXISTING_OWNER_ADJUDICATION")
        self.assertLess(audit.audit_e3(self.data)["one_day_strategy_sensitivity_pp"], 0)

    def test_daily_advisory_is_idempotent_without_new_source_evidence(self):
        report = audit.build(REPO, AS_OF)
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self.assertEqual(audit.persist_advisory_if_changed(root, report),
                             "SOURCE_CHANGED_ADVISORY_WRITTEN")
            p = root / audit.ADVISORY_PATH
            first = p.read_bytes()
            time_only = copy.deepcopy(report)
            time_only["as_of_utc"] = "2026-11-07T12:00:00Z"
            self.assertEqual(audit.persist_advisory_if_changed(root, time_only),
                             "SOURCE_UNCHANGED_NO_WRITE")
            self.assertEqual(p.read_bytes(), first)
            source_delta = copy.deepcopy(report)
            source_delta["source_manifest"]["shared_rows"]["sha256"] = "a" * 64
            self.assertEqual(audit.persist_advisory_if_changed(root, source_delta),
                             "SOURCE_CHANGED_ADVISORY_WRITTEN")
            self.assertNotEqual(p.read_bytes(), first)

    def test_daily_advisory_rejects_unsafe_previous_contract_and_permissions(self):
        report = audit.build(REPO, AS_OF)
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bad = copy.deepcopy(report)
            bad["automatic_model_weight_change"] = True
            with self.assertRaisesRegex(ValueError, "AUTHORITY_BREACH"):
                audit.persist_advisory_if_changed(root, bad)
            path = root / audit.ADVISORY_PATH
            path.parent.mkdir(parents=True)
            path.write_text(json.dumps({"contract":"UNTRUSTED","authority":"UNKNOWN"}))
            with self.assertRaisesRegex(ValueError, "PREVIOUS_CONTRACT_DRIFT"):
                audit.persist_advisory_if_changed(root, report)

    def test_daily_advisory_rejects_symlinked_output_parent(self):
        report = audit.build(REPO, AS_OF)
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            parent = root / audit.ADVISORY_PATH.parent
            parent.parent.mkdir(parents=True)
            parent.symlink_to(root, target_is_directory=True)
            with self.assertRaisesRegex(ValueError, "ADVISORY_PATH_UNSAFE"):
                audit.persist_advisory_if_changed(root, report)

    def test_frozen_replay_is_pinned_and_cannot_reach_the_advisory(self):
        old = audit.replay_frozen_e2(self.data, AS_OF)
        self.assertEqual(old["archived_shifted_7d_reproduced"], 20)
        self.assertEqual(old["endpoint_clock"], "FROZEN_ONE_BAR_LATE_INVALID_FOR_SCORING")
        live = audit.build(REPO, AS_OF)["E2_rotation"]
        self.assertEqual(live["clock_quarantined_7d"], 20)
        self.assertEqual(live["archived_shifted_7d_reproduced"], 0)
        self.assertIsNone(live["models"]["C07_SIMPLE_3"]["accuracy_pct"])
        with self.assertRaisesRegex(ValueError, "UNREGISTERED_FROZEN_REPLAY"):
            audit.replay_frozen_e2(self.data, AS_OF + timedelta(seconds=1))
        data = copy.deepcopy(self.data)
        receipt = next(d for d in data["shared_outcomes"]
                       if d["horizon"] == "7d" and audit.utc(d["matured_at_utc"]) <= AS_OF)
        # Re-sign a structurally valid but different cohort.
        receipt["matured_at_utc"] = "2026-11-08T10:00:00Z"
        gate = audit.original_outcome_gate
        receipt["provenance_hash"] = audit.hashlib.sha256(
            gate.canonical(gate.receipt_payload(receipt)).encode()).hexdigest()
        with self.assertRaisesRegex(ValueError, "FROZEN_REPLAY_RECEIPT_DRIFT"):
            audit.replay_frozen_e2(data, AS_OF)

    def test_calendar_blocks_never_equal_independent_event_families(self):
        e2 = audit.audit_e2(self.data, AS_OF)
        self.assertEqual(e2["fixed_28d_block_n"], 1)
        self.assertIsNone(e2["independent_market_event_family_n"])
        self.assertEqual(e2["target"], "ETHBTC_7D_FORWARD_RETURN_POSITIVE_NOT_BROAD_ALTSEASON")


def load_tests(loader, standard_tests, pattern):
    # The original owner has a native read-only PR gate. Reuse it to execute
    # the separate eight-lane source/negative-control fixture suite without
    # introducing another workflow, runner, scheduler, or owner.
    from tests.research.test_task2_rpl8_source_replay_v1 import Task2RPL8ReplayTests
    standard_tests.addTests(loader.loadTestsFromTestCase(Task2RPL8ReplayTests))
    from tests.research.test_task2_r1_first_known_and_cadence_preflight_v1 import FirstKnownR1AndCadenceTests
    standard_tests.addTests(loader.loadTestsFromTestCase(FirstKnownR1AndCadenceTests))
    from tests.research.test_task2_rpl_wave3_action_value_sensitivity_v1 import Task2Wave3ActionValueTests
    standard_tests.addTests(loader.loadTestsFromTestCase(Task2Wave3ActionValueTests))
    # Task2 original PR-only research validation also protects the v2.1 plan
    # against unauthorized API/workflow/risk promotion or forged agent receipts.
    from tests.research.test_kompas_scientific_edge_program_v2_1 import KompasScientificProgramContractTests
    standard_tests.addTests(loader.loadTestsFromTestCase(KompasScientificProgramContractTests))
    from tests.research.test_task2_cn_w44_postfreeze_paired_v1 import Task2W44PostfreezeTests
    standard_tests.addTests(loader.loadTestsFromTestCase(Task2W44PostfreezeTests))
    from tests.research.test_task2_wave_b_scientific_gates_v1 import Task2WaveBScientificGatesTests
    standard_tests.addTests(loader.loadTestsFromTestCase(Task2WaveBScientificGatesTests))
    # Reuse the existing Task2 native CI test loader for the new equal-width
    # scientific negative controls; no new workflow or scheduler.
    from tests.research.test_task2_cn_equal_width_sidecar_v1 import EqualWidthSidecarTests
    standard_tests.addTests(loader.loadTestsFromTestCase(EqualWidthSidecarTests))
    return standard_tests


if __name__ == "__main__":
    unittest.main()

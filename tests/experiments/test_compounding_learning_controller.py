import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parents[2] / "scripts" / "research"))
import compounding_learning_controller as controller

UTC = timezone.utc


def policy():
    return {
        "contract": "COMPOUNDING_LEARNING_CONTROLLER_POLICY_v1",
        "authority": "RESEARCH_ONLY_NON_CANONICAL",
        "default_profile": "STANDARD",
        "profiles": controller.PROFILE_DEFAULTS,
        "max_checkpoint_candidates_per_run": 25,
        "canonical_effect": False,
        "automatic_promotion": False,
        "automatic_canonical_write": False,
        "portfolio_execution": False,
        "model_weight_change": False,
        "automatic_threshold_change": False,
        "automatic_weight_change": False,
        "automatic_market_rule_change": False,
        "retrospective_rescore_allowed": False,
        "frozen_parent_rewrite_allowed": False,
    }


def candidate(**overrides):
    row = {
        "candidate_id": "EC-1",
        "title": "Prospective X",
        "kind": "FORECAST_TEST",
        "created_at_utc": "2026-01-01T00:00:00Z",
        "state": "INCUBATING",
        "matured_outcome_count": 0,
        "observation_count": 1,
        "scientific_admission_status": "QUALIFIED_FOR_FORWARD_TEST",
    }
    row.update(overrides)
    row.setdefault("scientific_score_eligible_outcome_count", row["matured_outcome_count"])
    return row


def admission(**overrides):
    row = {
        "candidate_id": "EC-1",
        "status": "QUALIFIED_FOR_FORWARD_TEST",
        "historical_candidate_requalification": False,
        "semantic_fingerprint": "abc",
    }
    row.update(overrides)
    return {
        "contract": "EXPERIMENT_SCIENTIFIC_ADMISSION_REGISTRY_v1",
        "candidate_count": 1,
        "candidates": [row],
    }


def registry(row):
    return {
        "contract": "EXPERIMENT_LIFECYCLE_REGISTRY_v1",
        "candidate_count": 1,
        "candidates": [row],
    }


def adjudication(action="WAIT_FOR_MORE_PROSPECTIVE_EVIDENCE", state="INCUBATING", matured=0, admission_status="QUALIFIED_FOR_FORWARD_TEST"):
    return {
        "contract": "UNIFIED_EXPERIMENTAL_LIFECYCLE_ADJUDICATION_v1",
        "authority": "RESEARCH_ONLY_NON_CANONICAL",
        "canonical_effect": False,
        "portfolio_execution": False,
        "automatic_threshold_change": False,
        "automatic_weight_change": False,
        "automatic_market_rule_change": False,
        "generated_at_utc": "2026-01-08T00:00:00Z",
        "candidate_actions": [{
            "candidate_id": "EC-1",
            "lifecycle_state": state,
            "matured_outcome_count": matured,
            "scientific_score_eligible_outcome_count": matured,
            "scientific_admission_status": admission_status,
            "selected_action": action,
            "reason": "test",
            "canonical_effect": False,
            "portfolio_execution": False,
        }],
    }


class CompoundingLearningControllerTest(unittest.TestCase):
    def test_week_checkpoint_is_descriptive_only(self):
        packets, keys = controller.evaluate_candidates(
            registry(candidate()), admission(), adjudication(), policy(), {}, datetime(2026, 1, 8, tzinfo=UTC)
        )
        self.assertEqual(len(packets), 1)
        self.assertIn("EC-1:CHECKPOINT:DAY:7", keys)
        self.assertFalse(packets[0]["proposal_eligible"])
        self.assertEqual(packets[0]["recommended_action"], "CONTINUE_OBSERVING")
        self.assertFalse(packets[0]["canonical_effect"])
        self.assertFalse(packets[0]["portfolio_execution"])

    def test_matured_checkpoint_is_event_driven(self):
        row = candidate(created_at_utc="2026-01-07T00:00:00Z", matured_outcome_count=10)
        packets, keys = controller.evaluate_candidates(
            registry(row), admission(), adjudication(matured=10), policy(), {}, datetime(2026, 1, 8, tzinfo=UTC)
        )
        self.assertEqual(len(packets), 1)
        self.assertIn("EC-1:CHECKPOINT:SCIENTIFIC_ELIGIBLE:5", keys)
        self.assertIn("EC-1:CHECKPOINT:SCIENTIFIC_ELIGIBLE:10", keys)

    def test_25_physical_1_eligible_never_unlocks_scientific_checkpoints(self):
        row = candidate(state="MATURED_SUPPORTED", matured_outcome_count=25,
                        scientific_score_eligible_outcome_count=1)
        adj = adjudication(action="RUN_INCREMENTAL_VALUE_AND_ADVERSARIAL_REVIEW",
                           state="MATURED_SUPPORTED", matured=25)
        adj["candidate_actions"][0]["scientific_score_eligible_outcome_count"] = 1
        packets, keys = controller.evaluate_candidates(
            registry(row), admission(), adj, policy(), {}, datetime(2026, 1, 8, tzinfo=UTC))
        self.assertFalse(any("SCIENTIFIC_ELIGIBLE" in k or ":ADJUDICATION:" in k for k in keys))
        self.assertTrue(all(not p["proposal_eligible"] for p in packets))
        family = controller.build_hypothesis_families(registry(row), admission(), adj)
        self.assertFalse(any(v["current_evidence_status"] == "SUPPORTED_NEEDS_INCREMENTAL_VALUE" for v in family))

    def test_bad_counter_cannot_become_scientific_evidence(self):
        for bad in (True, "25", -1, None, 26):
            row = candidate(matured_outcome_count=25, scientific_score_eligible_outcome_count=bad)
            packets, keys = controller.evaluate_candidates(
                registry(row), admission(), adjudication(matured=25), policy(), {},
                datetime(2026, 1, 8, tzinfo=UTC))
            self.assertFalse(any("SCIENTIFIC_ELIGIBLE" in k for k in keys))

    def test_inconclusive_physical_outcomes_do_not_create_material_evidence(self):
        row = candidate(state="MATURED_INCONCLUSIVE", matured_outcome_count=25,
                        scientific_score_eligible_outcome_count=0)
        adj = adjudication(action="KEEP_SHADOW_INCONCLUSIVE",
                           state="MATURED_INCONCLUSIVE", matured=25)
        adj["candidate_actions"][0]["scientific_score_eligible_outcome_count"] = 0
        families = controller.build_hypothesis_families(registry(row), admission(), adj)
        self.assertEqual(len(families), 1)
        self.assertFalse(families[0]["material_evidence"])
        self.assertEqual(families[0]["current_evidence_status"], "WAIT_FOR_MORE_PROSPECTIVE_EVIDENCE")
        self.assertEqual(families[0]["matured_outcome_count_total"], 25)
        self.assertEqual(families[0]["scientific_score_eligible_outcome_count_total"], 0)

    def test_fresh_but_below_science_floor_is_not_falsely_stale(self):
        row = candidate(state="MATURED_SUPPORTED", matured_outcome_count=25,
                        scientific_score_eligible_outcome_count=1)
        adj = adjudication(action="RUN_INCREMENTAL_VALUE_AND_ADVERSARIAL_REVIEW",
                           state="MATURED_SUPPORTED", matured=25)
        adj["candidate_actions"][0]["scientific_score_eligible_outcome_count"] = 1
        packets, keys = controller.evaluate_candidates(
            registry(row), admission(), adj, policy(), {}, datetime(2026, 1, 8, tzinfo=UTC))
        self.assertEqual(len(packets), 1)
        self.assertEqual(packets[0]["adjudication_freshness"], "CURRENT")
        self.assertEqual(packets[0]["learning_state"], "WAIT_FOR_MORE_PROSPECTIVE_EVIDENCE")
        self.assertEqual(packets[0]["unified_adjudication_action"], "RUN_INCREMENTAL_VALUE_AND_ADVERSARIAL_REVIEW")
        self.assertFalse(packets[0]["proposal_eligible"])
        self.assertFalse(any(":ADJUDICATION:" in x for x in keys))

    def test_confirmatory_day_checkpoint_keeps_freshness_without_promotion(self):
        row = candidate(title="CONFIRMATORY forecast", state="INCUBATING", matured_outcome_count=0)
        packets, _ = controller.evaluate_candidates(
            registry(row), admission(), adjudication(), policy(), {}, datetime(2026, 1, 8, tzinfo=UTC))
        self.assertEqual(packets[0]["learning_profile"], "CONFIRMATORY")
        self.assertEqual(packets[0]["adjudication_freshness"], "CURRENT")
        self.assertNotEqual(packets[0]["learning_state"], "WAIT_FOR_REFRESHED_UNIFIED_ADJUDICATION")
        self.assertFalse(packets[0]["proposal_eligible"])

    def test_stale_adjudication_cannot_reinterpret_newer_registry(self):
        row = candidate(state="MATURED_SUPPORTED", matured_outcome_count=10)
        stale = adjudication(
            action="RUN_INCREMENTAL_VALUE_AND_ADVERSARIAL_REVIEW",
            state="INCUBATING",
            matured=5,
        )
        packets, _ = controller.evaluate_candidates(
            registry(row), admission(), stale, policy(), {}, datetime(2026, 1, 8, tzinfo=UTC)
        )
        self.assertEqual(packets[0]["learning_state"], "WAIT_FOR_REFRESHED_UNIFIED_ADJUDICATION")
        self.assertFalse(packets[0]["proposal_eligible"])

    def test_supported_fresh_escalation_creates_child_proposal_only(self):
        row = candidate(state="MATURED_SUPPORTED", matured_outcome_count=10)
        fresh = adjudication(
            action="RUN_INCREMENTAL_VALUE_AND_ADVERSARIAL_REVIEW",
            state="MATURED_SUPPORTED",
            matured=10,
        )
        state, proposal = controller.build_state(
            registry(row), admission(), fresh, policy(), {}, datetime(2026, 1, 8, tzinfo=UTC)
        )
        self.assertEqual(state["primary_action"], "RUN_INCREMENTAL_VALUE_TEST")
        self.assertEqual(proposal["parent_candidate_id"], "EC-1")
        self.assertFalse(proposal["child_may_mutate_parent"])
        self.assertFalse(proposal["new_test_automatically_admitted"])
        self.assertFalse(proposal["automatic_promotion"])

    def test_duplicate_never_spawns_child(self):
        duplicate_admission = admission(status="SEMANTIC_DUPLICATE_KEEP_SHADOW")
        duplicate_adjudication = adjudication(
            action="ARCHIVE_ONLY_DUPLICATE",
            admission_status="SEMANTIC_DUPLICATE_KEEP_SHADOW",
        )
        state, proposal = controller.build_state(
            registry(candidate(matured_outcome_count=10)),
            duplicate_admission,
            duplicate_adjudication,
            policy(),
            {},
            datetime(2026, 1, 8, tzinfo=UTC),
        )
        self.assertEqual(state["primary_action"], "CONTINUE_OBSERVING")
        self.assertEqual(proposal["proposal_status"], "NO_NEW_SCIENTIFICALLY_ELIGIBLE_CHILD_TEST")

    def test_failure_review_can_only_propose_new_regime_stress_child(self):
        row = candidate(state="MATURED_NOT_SUPPORTED", matured_outcome_count=10)
        fresh = adjudication(
            action="RUN_FAILURE_AND_RETIREMENT_REVIEW",
            state="MATURED_NOT_SUPPORTED",
            matured=10,
        )
        state, proposal = controller.build_state(
            registry(row), admission(), fresh, policy(), {}, datetime(2026, 1, 8, tzinfo=UTC)
        )
        self.assertEqual(state["primary_action"], "STRESS_TEST_REGIME_SPECIFICITY")
        self.assertFalse(proposal["retrospective_rescore_allowed"])
        self.assertFalse(proposal["automatic_parameter_search"])
        self.assertFalse(proposal["child_may_mutate_parent"])

    def test_historical_requalification_has_no_retrospective_day_clock(self):
        old = candidate(created_at_utc="2020-01-01T00:00:00Z")
        historical = admission(historical_candidate_requalification=True)
        packets, keys = controller.evaluate_candidates(
            registry(old), historical, adjudication(), policy(), {}, datetime(2026, 1, 8, tzinfo=UTC)
        )
        self.assertEqual(packets, [])
        self.assertEqual(keys, [])

    def test_emitted_checkpoint_is_one_shot(self):
        previous = {"emitted_event_keys": ["EC-1:CHECKPOINT:DAY:7"]}
        packets, keys = controller.evaluate_candidates(
            registry(candidate()), admission(), adjudication(), policy(), previous, datetime(2026, 1, 8, tzinfo=UTC)
        )
        self.assertEqual(packets, [])
        self.assertEqual(keys, [])

    def test_t13_operational_checkpoints_never_emit_interim_skill_inference(self):
        activation = {
            "study_id": "FORECAST_SKILL_CONFIRMATORY_V1_3_1",
            "cohort_start_utc": "2026-09-05T00:00:00Z",
            "cohort_end_utc_exclusive": "2027-05-03T00:00:00Z",
            "freeze_accrual_window_days": 240,
            "forecast_skill_status": "UNPROVEN",
            "outcome_data_read": False,
        }
        study = {
            "forecast_skill_status": "UNPROVEN",
            "status": "NOT_STARTED_SCIENTIFIC_FIREWALL",
            "outcome_data_read": False,
        }

        def fake_load(path, default=None):
            if path == controller.T13_ACTIVATION:
                return activation
            if path == controller.T13_STATUS:
                return study
            return default

        with patch.object(controller, "load_json", side_effect=fake_load):
            pre = controller._t13_status(datetime(2026, 9, 4, 23, 5, tzinfo=UTC))
            day30 = controller._t13_status(datetime(2026, 10, 4, 12, tzinfo=UTC))
        self.assertEqual(pre["phase"], "PRE_START")
        self.assertIn(30, day30["operational_checkpoint_days_reached"])
        for result in (pre, day30):
            self.assertFalse(result["interim_performance_inference_allowed"])
            self.assertFalse(result["scientific_method_change_allowed"])
            self.assertFalse(result["automatic_child_experiment_allowed"])
            self.assertTrue(result.get("checkpoint_may_not_emit_skill_verdict", True))

    def test_published_week_and_next_split_generation(self):
        # Full-history CI replays the original inputs without rewriting any publication.
        repo = Path(__file__).resolve().parents[2]
        aligned = "240e6bf9334580b628e4e323eb6af35c99a4a16e"
        split = "4f2b57104e421a50d5b30a482169c75cec7a345d"
        parent = "811312cb92102eaaf688f239216972890f603a56"
        git = ["git", "--no-replace-objects"]
        for rev in (aligned, split, parent):
            if subprocess.run(git + ["cat-file", "-e", rev + "^{commit}"], cwd=repo,
                              capture_output=True, timeout=15).returncode:
                self.skipTest("published lifecycle history unavailable in this checkout")

        def published(rev, path):
            return json.loads(subprocess.check_output(
                git + ["show", rev + ":research/experiment_lifecycle/" + path], cwd=repo, timeout=15))

        with patch.object(sys, "path", [str(repo / "scripts/experiments"), *sys.path]):
            from unified_experimental_adjudication import build

        registry = published(aligned, "LATEST_EXPERIMENT_REGISTRY.json")
        admissions = published(aligned, "LATEST_SCIENTIFIC_ADMISSION_REGISTRY.json")
        week = published(aligned, "weekly_adjudication/LATEST.json")
        field = "nonadmission_diagnostic_v1"
        replay = build(registry, admissions, {}, {}, week["generated_at_utc"])
        self.assertEqual(replay["candidate_actions"], week["candidate_actions"])
        self.assertEqual(replay["escalation_queue"], week["escalation_queue"])
        self.assertEqual(replay["summary"]["action_counts"], week["summary"]["action_counts"])
        self.assertEqual(week["summary"]["action_counts"]["ARCHIVE_ONLY_DUPLICATE"], 558)
        diagnostic = replay[field]
        self.assertEqual(diagnostic["status"], "RECONCILED")
        self.assertEqual(diagnostic["registry_candidate_count"], 1026)
        anchor = "FORECAST_SOURCE_ANCHOR_REJECTED"
        other = "OUTCOME_PREREQUISITE_NOT_MET"
        self.assertEqual(diagnostic["candidate_groups"], {anchor: 312, "MIXED": 19, other: 1})
        self.assertEqual(diagnostic["first_refusal_outcome_counts"], {
            anchor: 1933, "BINDING_OR_OTHER_VALIDATION_REJECTED": 203, other: 205})
        self.assertEqual(diagnostic["first_refusals_by_candidate"]["EC-0258e3807909a4d1987f"], {anchor: 235})
        incoming = {**week, field: diagnostic}
        now = datetime(2026, 12, 29, 11, tzinfo=UTC)
        receipt = controller._weekly_diagnostic(registry, admissions, incoming, {}, now)
        self.assertEqual(receipt, {k: v for k, v in diagnostic.items() if k != "first_refusals_by_candidate"})

        # A later settlement refresh touches only one register. Both registries now have 1,032 IDs.
        latest = published(split, "LATEST_EXPERIMENT_REGISTRY.json")
        earlier = published(split, "LATEST_SCIENTIFIC_ADMISSION_REGISTRY.json")
        self.assertEqual((latest["candidate_count"], earlier["candidate_count"]), (1032, 1032))
        self.assertNotEqual(latest["generated_at_utc"], earlier["generated_at_utc"])
        at = "2026-12-29T11:00:00Z"
        raw = build(latest, earlier, {}, {}, at)
        self.assertEqual(raw[field], {"status": "UNAVAILABLE"})

        # Isolate the clock check. Model the rebuild's admission projection on the
        # actual settlement rows, without importing another branch or changing either clock.
        admission_by_id = {a["candidate_id"]: a for a in earlier["candidates"]}
        self.assertEqual(set(admission_by_id), {r["candidate_id"] for r in latest["candidates"]})
        enriched = []
        for row in latest["candidates"]:
            record = admission_by_id[row["candidate_id"]]
            enriched.append({**row, "scientific_admission_status": record["status"],
                             "semantic_fingerprint": record["semantic_fingerprint"]})
        restored = {**latest, "candidates": enriched,
                    "rules": {**latest["rules"], "new_forward_execution_requires": "QUALIFIED_FOR_FORWARD_TEST"},
                    "scientific_admission_registry_path": "research/experiment_lifecycle/LATEST_SCIENTIFIC_ADMISSION_REGISTRY.json"}
        self.assertEqual(sum(r["matured_outcome_count"] for r in enriched), 2362)
        projected = build(restored, earlier, {}, {}, at)
        self.assertEqual(projected, raw)
        self.assertEqual(controller._weekly_diagnostic(restored, earlier, projected, {field: receipt}, now),
                         {"status": "UNAVAILABLE", "last_reconciled": {
                             k: receipt[k] for k in ("adjudication_generated_at_utc", "registry_generated_at_utc", "inputs_sha256")
                         }})
        # The preceding Director pair shares that very same admission file.
        # Its valid totals can be read against its own source, never against the later rebuild.
        paired = published(parent, "LATEST_EXPERIMENT_REGISTRY.json")
        self.assertEqual(published(parent, "LATEST_SCIENTIFIC_ADMISSION_REGISTRY.json"), earlier)
        current = build(paired, earlier, {}, {}, at)
        verified = controller._weekly_diagnostic(paired, earlier, current, {field: receipt}, now)
        self.assertEqual(verified["status"], "RECONCILED")
        self.assertEqual(verified["registry_candidate_count"], 1032)
        self.assertEqual(sum(verified["first_refusal_outcome_counts"].values()), 2341)
        self.assertNotEqual(verified["inputs_sha256"], receipt["inputs_sha256"])
        drift = controller._weekly_diagnostic(restored, earlier, current, {field: verified}, now)
        self.assertEqual(drift["status"], "STALE_OR_INCONSISTENT")
        self.assertNotIn("first_refusal_outcome_counts", drift)
        self.assertEqual(drift["last_reconciled"]["inputs_sha256"], verified["inputs_sha256"])

        stale = controller._weekly_diagnostic(latest, earlier, incoming, {field: receipt}, now)
        self.assertEqual(stale["status"], "STALE_OR_INCONSISTENT")
        self.assertEqual(stale["last_reconciled"]["inputs_sha256"], receipt["inputs_sha256"])
        self.assertNotIn("first_refusal_outcome_counts", stale)

    def test_weekly_cli_to_controller_is_diagnostic_only(self):
        field = "nonadmission_diagnostic_v1"
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            repo = Path(__file__).resolve().parents[2]
            for name in ("research/compounding_learning_controller.py", "research/compounding_learning_v1_core.py",
                         "research/research_governance_common.py", "experiments/unified_experimental_adjudication.py"):
                dest = root / "scripts" / name
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(repo / "scripts" / name, dest)
            base = root / "00_ARCHIVE_CONTROL/research_governance_v1/compounding_learning_v1"
            base.mkdir(parents=True)
            (base / "POLICY.json").write_text(json.dumps(policy()))
            exp = root / "research/experiment_lifecycle"
            weekly = exp / "weekly_adjudication/LATEST.json"
            exp.mkdir(parents=True)
            source = exp / "LATEST_EXPERIMENT_REGISTRY.json"
            admission = exp / "LATEST_SCIENTIFIC_ADMISSION_REGISTRY.json"
            first = "FORECAST_SOURCE_ANCHOR_REJECTED"
            other = "OUTCOME_PREREQUISITE_NOT_MET"
            status = "QUALIFIED_FOR_FORWARD_TEST"
            common = {"candidate_count": 2, "generated_at_utc": "2025-01-01T00:00:00Z"}
            ids = [{"candidate_id": "EC-" + c * 20, "semantic_fingerprint": c * 64} for c in "ab"]
            rows = [{**identity, "scientific_admission_status": status,
                     "state": "MATURED_INCONCLUSIVE", "matured_state_reason_v1": None,
                     "matured_outcome_count": 1, "scientific_score_eligible_outcome_count": 0,
                     "scientific_score_nonadmission_counts_v1": {reason: 1}}
                    for identity, reason in zip(ids, [first, other])]
            lifecycle = {**common, "contract": "EXPERIMENT_LIFECYCLE_REGISTRY_v1",
                         "authority": "SHADOW_ONLY_NO_AUTOMATIC_PROMOTION", "candidates": rows,
                         "outcome_count_contract": "EXPERIMENT_OUTCOME_COUNTS_v2"}
            source.write_text(json.dumps(lifecycle))
            admission.write_text(json.dumps({
                **common, "contract": "EXPERIMENT_SCIENTIFIC_ADMISSION_REGISTRY_v1",
                "authority": "RESEARCH_ONLY_NON_CANONICAL",
                "candidates": [{**identity, "status": status} for identity in ids],
            }))

            def produce():
                subprocess.run([
                    sys.executable, "scripts/experiments/unified_experimental_adjudication.py",
                    "--lifecycle-registry", str(source), "--admission-registry", str(admission),
                    "--output", str(weekly), "--shadow-registry", str(root / "absent"),
                    "--shared-row-latest", str(root / "absent"),
                ], cwd=root, check=True)

            produce()
            out = json.loads(weekly.read_text())
            state_path = base / "STATE.json"

            def run(*extra):
                subprocess.run([sys.executable, "scripts/research/compounding_learning_controller.py", *extra],
                               cwd=root, check=True)
                return json.loads(state_path.read_text())

            def other_files():
                return {p: p.read_bytes() for p in base.rglob("*.json") if p != state_path}

            # A legacy weekly file produces no false zero. Add only the diagnostic,
            # without a new checkpoint, proposal, backlog entry or event.
            diagnostic = out.pop(field)
            diagnostic["adjudication_generated_at_utc"] = out["generated_at_utc"] = "2025-01-01T00:00:00Z"
            weekly.write_text(json.dumps(out))
            before = run()
            self.assertNotIn(field, before)
            original = other_files()
            out[field] = diagnostic
            weekly.write_text(json.dumps(out))
            self.assertEqual(run("--dry-run"), before)
            after = run()
            report = after.pop(field)
            self.assertEqual(after, before)
            self.assertEqual(report["status"], "RECONCILED")
            self.assertEqual(report["first_refusal_outcome_counts"], {first: 1, other: 1})
            self.assertNotIn("first_refusals_by_candidate", report)
            stable = state_path.read_bytes()
            run()
            self.assertEqual(state_path.read_bytes(), stable)

            # Same totals, switched reasons. Only a fresh matched pair restores the counts.
            for row, reason in zip(rows, [other, first]):
                row["scientific_score_nonadmission_counts_v1"] = {reason: 1}
            saved = source.read_text()
            source.write_text(json.dumps(lifecycle))
            self.assertEqual(run()[field]["status"], "STALE_OR_INCONSISTENT")
            source.write_text(saved)
            out[field]["first_refusal_outcome_counts"][first] = True
            weekly.write_text(json.dumps(out))
            self.assertEqual(run()[field]["status"], "STALE_OR_INCONSISTENT")
            out[field]["first_refusal_outcome_counts"][first] = 1
            out[field]["adjudication_generated_at_utc"] = out["generated_at_utc"] = "2025-01-08T00:00:00Z"
            weekly.write_text(json.dumps(out))
            refreshed = run()
            self.assertEqual(refreshed[field]["status"], "RECONCILED")
            self.assertEqual(refreshed["adjudication_generated_at_utc"], out["generated_at_utc"])
            self.assertEqual(refreshed["evidence_fingerprint"], before["evidence_fingerprint"])
            health = root / "health.json"

            def run_health():
                return subprocess.run([
                    sys.executable, "scripts/health/build_compounding_learning_health.py",
                    "--repo-root", str(root), "--output", str(health),
                ], cwd=repo).returncode

            self.assertEqual(run_health(), 0)
            self.assertEqual(json.loads(health.read_text())["status"], "PASS")
            out[field]["adjudication_generated_at_utc"] = out["generated_at_utc"] = "2025-01-02T00:00:00Z"
            weekly.write_text(json.dumps(out))
            rewind = run()
            self.assertEqual(rewind[field]["status"], "STALE_OR_INCONSISTENT")
            self.assertEqual(rewind["adjudication_generated_at_utc"], refreshed["adjudication_generated_at_utc"])
            self.assertEqual(run_health(), 1)
            self.assertIn("COMPOUNDING_LEARNING_ADJUDICATION_DRIFT", json.loads(health.read_text())["blockers"])
            # A newly available candidate file causes a coverage-only state write.
            # It must not turn a replay into a new current diagnostic on the next run.
            spec = {"kind": "FORECAST_TEST", "target_metric_path": "x", "target_direction": "RANGE",
                    "novelty_reason": "Y", "target_unit_contract_version": "v2", "components": []}
            cid = ids[0]["candidate_id"]
            path = exp / "candidates" / (cid + ".json")
            path.parent.mkdir()
            path.write_text(json.dumps({"contract": "EXPERIMENT_CANDIDATE_v1", "candidate_id": cid, "spec": spec}))
            for _ in range(2):
                rejected = run()
                self.assertNotEqual(rejected["coarse_family_coverage"], before["coarse_family_coverage"])
                self.assertEqual(rejected[field]["status"], "STALE_OR_INCONSISTENT")
                self.assertNotIn("first_refusal_outcome_counts", rejected[field])
                self.assertEqual(rejected[field]["last_reconciled"]["adjudication_generated_at_utc"],
                                 refreshed["adjudication_generated_at_utc"])
            # A newly rebuilt weekly file with different inputs at the old registry
            # timestamp must not displace the previously reconciled source binding.
            source.write_text(json.dumps(lifecycle))
            produce()
            self.assertEqual(json.loads(weekly.read_text())[field]["status"], "RECONCILED")
            self.assertEqual(run()[field]["status"], "STALE_OR_INCONSISTENT")
            self.assertEqual(other_files(), original)

    def test_policy_firewall_fails_closed(self):
        bad = policy()
        bad["automatic_promotion"] = True
        with self.assertRaises(RuntimeError):
            controller._validate_policy(bad)


if __name__ == "__main__":
    unittest.main()

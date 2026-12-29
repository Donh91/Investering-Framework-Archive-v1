import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).parents[2] / "scripts" / "health" / "build_compounding_learning_health.py"


class CompoundingLearningHealthTest(unittest.TestCase):
    def seed(self, root: Path, drift: bool = False) -> None:
        adjudication = {"contract": "UNIFIED_EXPERIMENTAL_LIFECYCLE_ADJUDICATION_v1", "generated_at_utc": "2026-01-01T00:00:00Z"}
        base = root / "00_ARCHIVE_CONTROL/research_governance_v1/compounding_learning_v1"
        base.mkdir(parents=True)
        adj_dir = root / "research/experiment_lifecycle/weekly_adjudication"
        adj_dir.mkdir(parents=True)
        (adj_dir / "LATEST.json").write_text(json.dumps(adjudication))
        state = {
            "contract": "COMPOUNDING_LEARNING_CONTROLLER_STATE_v1",
            "authority": "RESEARCH_ONLY_NON_CANONICAL",
            "scientific_interpretation_owner": "UNIFIED_EXPERIMENTAL_LIFECYCLE_ADJUDICATION_v1",
            "controller_role": "NEXT_LEARNING_STRATEGY_ONLY",
            "adjudication_generated_at_utc": "old" if drift else adjudication["generated_at_utc"],
            "descriptive_checkpoint_days": [7,14,30,60,90,120,180,240],
            "learning_event_ids": [],
            "hypothesis_families": [],
            "canonical_effect": False,
            "portfolio_execution": False,
            "automatic_promotion": False,
            "automatic_canonical_write": False,
            "automatic_threshold_change": False,
            "automatic_weight_change": False,
            "automatic_market_rule_change": False,
            "model_weight_change": False,
            "retrospective_rescore_allowed": False,
            "frozen_parent_rewrite_allowed": False,
        }
        proposal = {
            "contract": "NEXT_BEST_EXPERIMENT_PROPOSAL_v1",
            "proposal_status": "NO_NEW_SCIENTIFICALLY_ELIGIBLE_CHILD_TEST",
            "canonical_effect": False,
            "portfolio_execution": False,
            "model_weight_change": False,
            "automatic_promotion": False,
        }
        backlog = {"contract": "LEARNING_BACKLOG_v1", "entry_count": 0, "entries": []}
        for name, value in (("STATE.json", state), ("NEXT_BEST_EXPERIMENT.json", proposal), ("LEARNING_BACKLOG.json", backlog)):
            (base / name).write_text(json.dumps(value))

    def run_health(self, root: Path):
        output = root / "health.json"
        process = subprocess.run([sys.executable, str(SCRIPT), "--repo-root", str(root), "--output", str(output)], capture_output=True, text=True)
        return process, json.loads(output.read_text())

    def test_passes_when_wiring_is_current(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td); self.seed(root)
            process, output = self.run_health(root)
            self.assertEqual(process.returncode, 0)
            self.assertEqual(output["status"], "PASS")

    def test_weekly_cli_to_health_rejects_stale_or_altered_explanations(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self.seed(root)
            exp = root / "research/experiment_lifecycle"
            weekly = exp / "weekly_adjudication/LATEST.json"
            source = exp / "LATEST_EXPERIMENT_REGISTRY.json"
            admission = exp / "LATEST_SCIENTIFIC_ADMISSION_REGISTRY.json"
            state_path = root / "00_ARCHIVE_CONTROL/research_governance_v1/compounding_learning_v1/STATE.json"
            before = self.run_health(root)[1]
            field = "nonadmission_diagnostic_v1"
            self.assertEqual(before.pop(field), {"status": "UNAVAILABLE"})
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
            producer = SCRIPT.parents[1] / "experiments/unified_experimental_adjudication.py"
            subprocess.run([sys.executable, str(producer), "--lifecycle-registry", str(source),
                            "--admission-registry", str(admission), "--output", str(weekly),
                            "--shadow-registry", str(root / "absent"),
                            "--shared-row-latest", str(root / "absent")], check=True, capture_output=True)
            out = json.loads(weekly.read_text())
            state = json.loads(state_path.read_text())
            state["adjudication_generated_at_utc"] = out["generated_at_utc"]
            state_path.write_text(json.dumps(state))
            process, health = self.run_health(root)
            self.assertEqual(process.returncode, 0)
            report = health.pop(field)
            self.assertEqual(report["status"], "RECONCILED")
            self.assertEqual(report["first_refusal_outcome_counts"], {first: 1, other: 1})
            self.assertNotIn("first_refusals_by_candidate", report)
            for item in (health, before):
                del item["generated_at_utc"]
            self.assertEqual(health, before)

            def stale():
                process, result = self.run_health(root)
                self.assertEqual(process.returncode, 0)
                self.assertEqual(result[field], {"status": "STALE_OR_INCONSISTENT"})

            # Identical totals, different per-ID reasons.
            for row, reason in zip(rows, [other, first]):
                row["scientific_score_nonadmission_counts_v1"] = {reason: 1}
            original = source.read_text()
            source.write_text(json.dumps(lifecycle))
            stale()
            source.write_text(original)
            out[field]["first_refusal_outcome_counts"][first] = True
            weekly.write_text(json.dumps(out))
            stale()
            out[field]["first_refusal_outcome_counts"][first] = 1
            for target, key, wrong in (
                (out["candidate_actions"][0], "selected_action", "CONTINUE_OBSERVING"),
                (out["candidate_actions"][0], "portfolio_execution", True),
                (out["summary"], "candidate_count", 3),
                (out, "canonical_effect", True),
            ):
                old, target[key] = target[key], wrong
                weekly.write_text(json.dumps(out))
                stale()
                target[key] = old
            out["candidate_actions"].pop()
            weekly.write_text(json.dumps(out))
            stale()

    def test_fails_on_adjudication_drift(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td); self.seed(root, drift=True)
            process, output = self.run_health(root)
            self.assertNotEqual(process.returncode, 0)
            self.assertIn("COMPOUNDING_LEARNING_ADJUDICATION_DRIFT", output["blockers"])


if __name__ == "__main__":
    unittest.main()

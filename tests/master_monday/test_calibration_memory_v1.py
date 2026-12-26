"""Weekly calibration memory and the 2W/4W retrospective checkpoint.

Covers: ISO-week arithmetic across a 53-week year, the fixed checkpoint cadence, catch-up after a missed due verdict
(and no false catch-up during rollout), prior-week loading with every failure state, nested 1/2/4-week outcome
rollups with abstentions kept separate, verdict detection, fail-soft building, the gateway evidence enum, the governed
instruction, the publisher evidence rule, and a real-data token-size guard. Offline and deterministic.
"""
from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


cm = _load("calibration_memory_v1_test", ROOT / "scripts/master_monday/calibration_memory_v1.py")
gateway = _load("api_gateway_calibration_memory_test", ROOT / "scripts/api_agent/api_gateway.py")
publisher = _load("publisher_calibration_memory_test", ROOT / "scripts/master_monday/publish_master_monday_outputs.py")


def _machine(year: int, week: int, *, retrospective=None, cost=0.5, api_status="success", cohort=True) -> dict:
    value = {
        "contract": "MASTER_MONDAY_MACHINE_PACKAGE_v1", "iso_year": year, "iso_week": week, "api_status": api_status,
        "api_receipt": {"status": "PASS", "model": "gpt-6.1-terra", "estimated_cost_usd": cost},
        "analysis": "x" * 5000,
        "scorecard": {"status": "READY", "analysis_layer": {"research_only_scorecard": f"W{week} scorecard",
                      "evidence_keys": ["compass_learning"],
                      "experiment_outcome_counts": {"matured_outcome_count": 100 + week, "hit_count": 50, "miss_count": 50 + week}}},
        "operational_translation": {"status": "READY", "research_only_translation": f"W{week} hypotheses", "evidence_keys": ["daily_director_rows"]},
        "learning_decision_impact": {"assessment_status": "EVALUABLE_NO_INCREMENTAL_INPUT"},
    }
    if retrospective is not None:
        value["calibration_memory"] = retrospective
    if cohort:  # built after the calibration cohort gate existed
        value["calibration_cohort"] = {"contract": "CALIBRATION_COHORT_ELIGIBILITY_v1", "filter_applied": True,
                                       "lane_status": {"compass_learning": "EVALUABLE"}}
    return value


def _write_week(root: Path, year: int, week: int, value) -> None:
    path = root / "research/api_agent/outputs/weekly" / str(year) / f"W{week:02d}" / "MASTER_MONDAY_MACHINE_PACKAGE.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(value if isinstance(value, str) else json.dumps(value))


def _outcome(root: Path, family_dir: str, contract: str, name: str, matured: str, horizon: str, btc, eth=None) -> None:
    path = root / family_dir / f"{name}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    acc = {"btc": btc, "eth": eth if eth is not None else btc}
    path.write_text(json.dumps({"contract": contract, "horizon": horizon, "target_observation_at_utc": matured,
                                "direction_accuracy": acc}))


def _no_rollups(repo_root, end, cohort=None):
    return {"official": {}, "shadow_v2": {}}, []


class _AdmitAll:
    """Test double: admits every row so the rollup arithmetic is tested on its own (the gate: test_calibration_cohort_v1)."""
    def compass_row(self, family, value, cutoff=None): return True, family, None, "ADMITTED", []
    def week_open(self, *args): return True
    def record(self, *args): pass
    def lane_block(self, lane): return {"status": "EVALUABLE"}


class CadenceTests(unittest.TestCase):
    def test_previous_weeks_cross_a_53_week_year(self):
        self.assertEqual(cm.previous_weeks(2027, 1, 4), [(2026, 53), (2026, 52), (2026, 51), (2026, 50)])
        self.assertEqual(cm.previous_weeks(2026, 51, 2), [(2026, 50), (2026, 49)])

    def test_fixed_cadence_from_the_w51_anchor(self):
        kinds = [cm.scheduled_kind(y, w) for y, w in ((2026, 51), (2026, 52), (2026, 53), (2027, 1), (2027, 2), (2027, 4), (2027, 6))]
        self.assertEqual(kinds, ["CHECKPOINT_4W", "WEEKLY", "CHECKPOINT_2W", "WEEKLY", "CHECKPOINT_4W", "CHECKPOINT_2W", "CHECKPOINT_4W"])

    def test_missed_checkpoint_is_caught_up_the_next_week(self):
        missed = {"retrospective": {"checkpoint_kind": "CHECKPOINT_2W", "window_weeks": 2, "model_verdict_status": "API_UNAVAILABLE"}}
        delivered = {"retrospective": {"checkpoint_kind": "CHECKPOINT_4W", "window_weeks": 4, "model_verdict_status": "PRESENT",
                                       "evaluation_completed": True}}
        weekly = {"retrospective": {"checkpoint_kind": "WEEKLY", "window_weeks": 1, "model_verdict_status": "NOT_DUE"}}
        # 2026-W52 is scheduled WEEKLY; W51 was a due checkpoint that was not delivered. The last completion is three
        # weeks back, so the catch-up snaps to the 4W window the rollups carry (never an uncarried 3W window).
        cp = cm.checkpoint_for(2026, 52, [missed, weekly, delivered, weekly])
        self.assertEqual((cp["kind"], cp["due"], cp["window_weeks"]), ("CHECKPOINT_CATCHUP", True, 4))
        cp = cm.checkpoint_for(2026, 52, [missed, delivered, weekly, weekly])
        self.assertEqual((cp["kind"], cp["window_weeks"]), ("CHECKPOINT_CATCHUP", 2))
        cp = cm.checkpoint_for(2026, 52, [missed, weekly, weekly, weekly])
        self.assertEqual((cp["kind"], cp["window_weeks"]), ("CHECKPOINT_CATCHUP", 4))
        self.assertEqual(cm.checkpoint_for(2026, 52, [weekly, delivered, weekly, weekly])["kind"], "WEEKLY")

    def test_rollout_never_starts_overdue(self):
        legacy = [{"status": "PUBLISHED"}] * 4  # weeks published before memory existed carry no retrospective record
        self.assertEqual(cm.checkpoint_for(2026, 52, legacy)["kind"], "WEEKLY")
        self.assertEqual(cm.checkpoint_for(2026, 51, legacy)["kind"], "CHECKPOINT_4W")


class PriorWeekTests(unittest.TestCase):
    def test_every_prior_week_state_is_explicit(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            weekly = root / "research/api_agent/outputs/weekly"
            _write_week(root, 2026, 50, _machine(2026, 50))
            _write_week(root, 2026, 49, "{not json")
            _write_week(root, 2026, 48, _machine(2026, 47))  # wrong identity in the W48 slot
            self.assertEqual(cm.load_prior_week(weekly, 2026, 47)["status"], "MISSING")
            self.assertEqual(cm.load_prior_week(weekly, 2026, 49)["status"], "UNREADABLE")
            self.assertEqual(cm.load_prior_week(weekly, 2026, 48)["status"], "IDENTITY_MISMATCH")
            week = cm.load_prior_week(weekly, 2026, 50)
        self.assertEqual(week["status"], "PUBLISHED")
        self.assertEqual(len(week["machine_package_file_sha256"]), 64)
        self.assertEqual(week["scorecard"], {"status": "READY", "summary": "W50 scorecard", "evidence_keys": ["compass_learning"]})
        self.assertEqual(week["experiment_outcome_counts"], {"matured_outcome_count": 150, "hit_count": 50, "miss_count": 100})
        self.assertTrue(week["analysis"].endswith("[truncated]"))
        self.assertLessEqual(len(week["analysis"]), cm.SUMMARY_CHARS + len(" [truncated]"))

    def test_a_summary_built_without_the_cohort_gate_keeps_delivery_facts_only(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            weekly = root / "research/api_agent/outputs/weekly"
            _write_week(root, 2026, 50, _machine(2026, 50, cohort=False, retrospective={"checkpoint_kind": "WEEKLY"}))
            week = cm.load_prior_week(weekly, 2026, 50)
        self.assertEqual((week["status"], week["delivery_status"]), ("EXCLUDED_FROM_CALIBRATION", "PUBLISHED"))
        self.assertEqual(week["calibration_admission"], "EXCLUDED_BUILT_WITHOUT_COHORT_FILTER")
        for key in ("analysis", "scorecard", "operational_translation", "experiment_outcome_counts"):
            self.assertNotIn(key, week)
        self.assertNotIn("W50 scorecard", json.dumps(week))
        self.assertEqual((week["model"], week["estimated_cost_usd"], week["retrospective"]), ("gpt-6.1-terra", 0.5, {"checkpoint_kind": "WEEKLY"}))

    def test_memory_never_reads_the_current_or_a_later_week(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            for week in (47, 48, 49, 50, 51, 52):
                _write_week(root, 2026, week, _machine(2026, week))
            memory = cm.build_calibration_memory(root, 2026, 51, "2026-12-20T23:00:00Z", rollup_loader=_no_rollups)
        self.assertEqual([w["iso_week"] for w in memory["prior_weeks"]], [50, 49, 48, 47])
        self.assertEqual(memory["machine_health"]["weeks_published"], 4)
        self.assertEqual(memory["machine_health"]["cost_usd_total"], 2.0)
        self.assertEqual(memory["prior_weeks"][0]["source_path"], "research/api_agent/outputs/weekly/2026/W50/MASTER_MONDAY_MACHINE_PACKAGE.json")


class RollupTests(unittest.TestCase):
    def test_nested_windows_count_matured_outcomes_and_keep_abstentions_apart(self):
        off = ("04_MARKET_LEARNING/handlekompas/official/outcomes", "OFFICIAL_DAILY_COMPASS_OUTCOME_v1")
        sh = ("04_MARKET_LEARNING/handlekompas/shadow_v2/outcomes", "SHADOW_COMPASS_V2_OUTCOME_v1")
        ok = {"correct": True, "result": "CORRECT"}
        bad = {"correct": False, "result": "INCORRECT"}
        abst = {"correct": None, "result": "ABSTAINED"}
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            _outcome(root, *off, "a", "2026-12-19T00:00:00Z", "72h", ok)        # in 1W, 2W, 4W
            _outcome(root, *off, "b", "2026-12-10T00:00:00Z", "72h", bad)       # in 2W, 4W
            _outcome(root, *off, "c", "2026-11-25T00:00:00Z", "168h", abst)     # in 4W only
            _outcome(root, *off, "d", "2026-11-01T00:00:00Z", "72h", ok)        # outside 4W
            _outcome(root, *off, "e", "2026-12-21T00:00:00Z", "72h", ok)        # after the freeze window: excluded
            _outcome(root, *sh, "f", "2026-12-18T00:00:00Z", "12h", ok, bad)
            (root / off[0] / "junk.json").write_text("{")
            (root / off[0] / "other.json").write_text(json.dumps({"contract": "SOMETHING_ELSE", "horizon": "72h"}))
            rollups, diagnostics = cm.outcome_rollups(root, cm._utc("2026-12-20T23:00:00Z"), _AdmitAll())
        o = {name: cell["horizons"] for name, cell in rollups["official"].items()}
        self.assertTrue(all(cell["status"] == "EVALUABLE" for cell in rollups["official"].values()))
        self.assertEqual(o["1W"], {"72h": {a: {"n": 1, "correct": 1, "incorrect": 0, "abstained": 0, "other": 0} for a in ("btc", "eth")}})
        self.assertEqual(o["2W"]["72h"]["btc"], {"n": 2, "correct": 1, "incorrect": 1, "abstained": 0, "other": 0})
        self.assertEqual(o["4W"]["168h"]["eth"], {"n": 1, "correct": 0, "incorrect": 0, "abstained": 1, "other": 0})
        self.assertEqual(o["4W"]["72h"]["btc"]["n"], 2)
        self.assertEqual(rollups["shadow_v2"]["1W"]["horizons"]["12h"]["eth"]["incorrect"], 1)
        self.assertEqual(diagnostics, [{"path": f"{off[0]}/junk.json", "reason": "OUTCOME_UNREADABLE"}])


class VerdictAndFailSoftTests(unittest.TestCase):
    def _memory(self, kind="CHECKPOINT_2W", window=2, rows=3):
        return {"contract": cm.CONTRACT, "status": "AVAILABLE",
                "checkpoint": {"kind": kind, "due": kind != "WEEKLY", "window_weeks": window,
                               "population": {"status": "EVALUABLE", "admitted_rows": rows}}}

    def test_verdict_detection(self):
        good = {"scorecard": {"status": "READY", "summary": "RETROSPECTIVE 2W n=3: W49 claim HELD ...", "evidence_keys": ["calibration_memory", "compass_learning"]}}
        self.assertEqual(cm.model_verdict_status(self._memory(), "success", good), "PRESENT")
        wrong_window = {"scorecard": {**good["scorecard"], "summary": "RETROSPECTIVE 4W n=3: ..."}}
        no_key = {"scorecard": {**good["scorecard"], "evidence_keys": ["compass_learning"]}}
        self.assertEqual(cm.model_verdict_status(self._memory(), "success", wrong_window), "MISSING")
        self.assertEqual(cm.model_verdict_status(self._memory(), "success", no_key), "MISSING")
        self.assertEqual(cm.model_verdict_status(self._memory(), "failure", good), "API_UNAVAILABLE")
        self.assertEqual(cm.model_verdict_status(self._memory("WEEKLY", 1), "success", good), "NOT_DUE")
        self.assertEqual(cm.model_verdict_status(None, "success", good), "MEMORY_UNAVAILABLE")
        record = cm.checkpoint_record(self._memory(), "success", good)
        self.assertEqual((record["checkpoint_kind"], record["window_weeks"], record["model_verdict_status"]), ("CHECKPOINT_2W", 2, "PRESENT"))

    def test_due_verdict_requires_a_body_beyond_the_population_heading(self):
        memory = self._memory(rows=1)
        prefix = "RETROSPECTIVE 2W n=1:"
        cases = (
            ("blank", prefix, "MISSING"),
            ("whitespace", prefix + " \t\n  ", "MISSING"),
            ("markdown_heading_only", prefix + "\n## Sammenligning", "MISSING"),
            ("setext_heading_only", prefix + "\nSammenligning\n---", "MISSING"),
            ("secondary_label_only", prefix + "\n**Konklusion:**", "MISSING"),
            ("markup_only", prefix + "\n***", "MISSING"),
            ("inline_body", prefix + " The baseline disproved the original breadth claim.", "PRESENT"),
            ("heading_then_body", prefix + "\n### Kontrol\n- Baseline slog hypotesen", "PRESENT"),
            ("label_then_body", prefix + "\n**Konklusion:**\nBaseline slog hypotesen", "PRESENT"),
            ("wrong_n", "RETROSPECTIVE 2W n=2: The baseline disproved the original breadth claim.", "MISSING"),
        )
        for case, summary, expected in cases:
            with self.subTest(case=case):
                api = {"scorecard": {"status": "READY", "summary": summary, "evidence_keys": ["calibration_memory"]}}
                self.assertEqual(cm.model_verdict_status(memory, "success", api), expected)
                record = cm.checkpoint_record(memory, "success", api)
                self.assertEqual(record["evaluation_completed"], expected == "PRESENT")
                self.assertEqual(cm.checkpoint_completed({"retrospective": record}), expected == "PRESENT")

    def test_memory_failure_degrades_to_an_explicit_lane(self):
        def boom(repo_root, end, cohort=None):
            raise OSError("disk")
        with tempfile.TemporaryDirectory() as raw:
            memory = cm.safe_build_calibration_memory(Path(raw), 2026, 51, "2026-12-20T23:00:00Z", rollup_loader=boom)
        self.assertEqual(memory["status"], "UNAVAILABLE")
        self.assertIn("BUILD_FAILED:OSError", memory["reason"])
        self.assertEqual(cm.checkpoint_record(memory, "success", {})["checkpoint_kind"], "UNAVAILABLE")
        self.assertEqual(cm.build_calibration_memory(Path("."), 2026, 51, "not-a-time")["status"], "UNAVAILABLE")


class WiringTests(unittest.TestCase):
    def test_gateway_admits_calibration_memory_as_a_weekly_evidence_key(self):
        self.assertIn("calibration_memory", gateway.WEEKLY_EVIDENCE)
        gateway.validate_weekly_section({"status": "READY", "summary": "RETROSPECTIVE 4W: ok", "evidence_keys": ["calibration_memory"]})
        enum = gateway.output_schema(gateway.WEEKLY_TASK)["properties"]["scorecard"]["properties"]["evidence_keys"]["items"]["enum"]
        self.assertIn("calibration_memory", enum)

    def test_weekly_instruction_carries_the_checkpoint_contract_into_the_request(self):
        registry = json.loads((ROOT / "research/api_agent/API_TASK_REGISTRY_v1.json").read_text())
        task = registry["tasks"]["WEEKLY_CALIBRATION_SHADOW"]
        self.assertIn("RETROSPECTIVE <window_weeks>W n=<admitted_rows>:", task["governed_instruction"])
        self.assertIn("checkpoint population is NOT_EVALUABLE, write NOT_EVALUABLE", task["governed_instruction"])
        payload = gateway.build_request(gateway.WEEKLY_TASK, task, "p", {"calibration_memory": {}})
        text = payload.get("instructions") or payload["input"][0]["content"]
        self.assertIn("calibration_memory.checkpoint.due", text)
        for other in ("WEEKLY_SOL_ADVERSARIAL_REVIEW", "DAILY_DIRECTOR_SHADOW"):
            if other in registry["tasks"]:
                self.assertNotIn("calibration_memory", registry["tasks"][other].get("governed_instruction") or "")

    def test_publisher_counts_memory_as_evidence_only_when_a_prior_week_exists(self):
        section = {"status": "READY", "summary": "RETROSPECTIVE 4W: x", "evidence_keys": ["calibration_memory"]}
        available = {"calibration_memory": {"contract": cm.CONTRACT, "status": "AVAILABLE", "prior_weeks": [{"status": "PUBLISHED"}]}}
        self.assertTrue(publisher.weekly_section_has_evidence(available, section))
        evaluable = {"calibration_memory": {"contract": cm.CONTRACT, "status": "AVAILABLE", "prior_weeks": [],
                                            "outcome_rollups": {"official": {"2W": {"status": "EVALUABLE", "horizons": {}}}}}}
        self.assertTrue(publisher.weekly_section_has_evidence(evaluable, section))
        for lane in ({"contract": cm.CONTRACT, "status": "NO_PRIOR_PUBLISHED_WEEK", "prior_weeks": [{"status": "MISSING"}]},
                     {"contract": cm.CONTRACT, "status": "NOT_EVALUABLE", "prior_weeks": [{"status": "EXCLUDED_FROM_CALIBRATION"}],
                      "outcome_rollups": {"official": {"2W": {"status": "NOT_EVALUABLE"}}}},
                     {"contract": cm.CONTRACT, "status": "AVAILABLE", "prior_weeks": [{"status": "EXCLUDED_FROM_CALIBRATION"}],
                      "outcome_rollups": {"official": {"2W": {"status": "NOT_EVALUABLE"}}}},
                     {"contract": cm.CONTRACT, "status": "UNAVAILABLE"}, {"contract": "OTHER", "status": "AVAILABLE"}):
            self.assertFalse(publisher.weekly_section_has_evidence({"calibration_memory": lane}, section))


class RealDataTests(unittest.TestCase):
    def test_memory_on_the_repository_is_small_and_complete(self):
        memory = cm.build_calibration_memory(ROOT, 2026, 51, "2026-12-20T23:00:00Z")
        size = len(json.dumps(memory, sort_keys=True, separators=(",", ":")).encode())
        self.assertLess(size, 40_000, "memory must stay a small fraction of the weekly request")
        self.assertEqual(memory["contract"], cm.CONTRACT)
        self.assertEqual(len(memory["prior_weeks"]), 4)
        self.assertEqual(memory["checkpoint"]["kind"], "CHECKPOINT_4W")
        self.assertEqual(len(memory["memory_sha256"]), 64)
        # 2026-W51: every prior summary predates the cohort gate and every window spans an excluded week.
        self.assertEqual((memory["status"], memory["reason"]), ("NOT_EVALUABLE", "CLEAN_COHORT_EMPTY"))
        self.assertEqual({w["status"] for w in memory["prior_weeks"]}, {"EXCLUDED_FROM_CALIBRATION"})
        for family in ("official", "shadow_v2"):
            for name in ("1W", "2W", "4W"):
                self.assertEqual(memory["outcome_rollups"][family][name]["status"], "NOT_EVALUABLE")
                self.assertNotIn("horizons", memory["outcome_rollups"][family][name])
        self.assertEqual(cm.model_verdict_status(memory, "success", {}), "NOT_EVALUABLE")


if __name__ == "__main__":
    unittest.main()

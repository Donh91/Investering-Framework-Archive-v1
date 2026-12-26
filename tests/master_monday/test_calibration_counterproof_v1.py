"""Chief's exact-head counter-proofs on #2523 (Bridge #212/7749820137) and the experiment_learning lineage decision.

(a) The exclusive Monday 00:00 Europe/Copenhagen week end must not move a 1/2/4-week window one week forward.
(b) An outcome first known (matured_at_utc) after the freeze must not count; undocumented knowledge time fails closed.
(c) An empty admitted cohort, an empty filtered prior week or a headline alone never completes a checkpoint, and
    NOT_EVALUABLE survives when the next week reads the old receipt.
(d) experiment_learning: membership is bound to the original issuance week, forecast id, frozen source hash and first
    availability; Kompas/CN-dependent, derived-prior, mixed or unknown lineage is excluded; maturity alone never
    re-admits W46..W51; genuinely independent experiments are kept.

Every veto has a positive control. Offline and deterministic.
"""
from __future__ import annotations

import hashlib
import importlib
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
cc = importlib.import_module("scripts.master_monday.calibration_cohort_v1")
cm = importlib.import_module("scripts.master_monday.calibration_memory_v1")
builder = importlib.import_module("scripts.api_agent.build_weekly_calibration_context")

LEAK = 987.654321
KEEP = 123.456789
W50_FREEZE = ROOT / "research/master_monday_preflight/frozen/2026/W50/WEEKLY_EVIDENCE_FREEZE.json"
OFFICIAL_DIR = "04_MARKET_LEARNING/handlekompas/official/outcomes"


def _utc(raw: str) -> datetime:
    return datetime.fromisoformat(raw.replace("Z", "+00:00")).astimezone(timezone.utc)


def _put(root: Path, rel: str, value) -> bytes:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = value if isinstance(value, bytes) else (value if isinstance(value, str) else json.dumps(value)).encode()
    path.write_bytes(raw)
    return raw


def _cn_week(root: Path, year: int, week: int) -> None:
    week_dir = f"05_CYCLE_NAVIGATOR/weekly/{year}/W{week:02d}"
    _put(root, f"{week_dir}/CYCLE_NAVIGATOR_DELIVERY_POINTER.json", {"status": "READY", "status_reason_codes": []})
    _put(root, f"{week_dir}/CYCLE_NAVIGATOR_API_RECEIPT.json", {"model": "gpt-6.2-sol", "input_tokens": 70000})


def _admit(product: str, year: int, week: int, versions=("POLICY_V4",), horizons=("72h",)) -> dict:
    return {"product": product, "iso_year": year, "iso_week": week, "model_versions": list(versions), "horizons": list(horizons),
            "decision_refs": ["test"], "evidence": {"forecast_freeze_blob": "a" * 40, "delivery_pointer_blob": "b" * 40,
                                                    "api_receipt_blob": "c" * 40}}


LINEAGE = {
    "policy": "POSITIVE_ALLOWLIST_DEFAULT_DENY",
    "dependent_context_families": {"action_compass_exit_calibration": "KOMPAS_OFFICIAL", "research_governance_learning": "CN_WEEKLY_RANGE"},
    "derived_prior_context_families": ["experiment_learning", "compounding_learning"],
    "independent_context_families": ["latest_capture", "api_intelligence_v2"],
    "metadata_context_families": ["contract", "context_hash"],
    "decision_refs": ["test"],
}


def _registry(root: Path, admitted=(), tombstones=(), lineage=LINEAGE) -> None:
    value = {"contract": cc.REGISTRY_CONTRACT, "policy": cc.POLICY, "admitted": list(admitted), "tombstones": list(tombstones)}
    if lineage is not None:
        value["experiment_lineage"] = lineage
    _put(root, cc.REGISTRY_REL, value)


def _official(root: Path, cid: str, issued: str, observed: str, matured, value: float) -> None:
    fpath = f"04_MARKET_LEARNING/handlekompas/official/daily/x/{cid}.json"
    _put(root, fpath, {"compass_id": cid, "issued_at_utc": issued, "compass_sha256": "d" * 64, "bound_main_sha": "e" * 40,
                       "decision_policy_version": "POLICY_V4"})
    row = {"contract": "OFFICIAL_DAILY_COMPASS_OUTCOME_v1", "compass_id": cid, "issued_at_utc": issued, "compass_sha256": "d" * 64,
           "forecast_path": fpath, "horizon": "72h", "target_at_utc": observed, "target_observation_at_utc": observed,
           "outcome_sha256": "f" * 64, "source_data_status": "OK", "source_mapping_integrity_status": "PASS",
           "direction_accuracy": {"btc": {"correct": True}, "eth": {"correct": True}}, "realized": {"btc_return_pct": value}}
    if matured is not None:
        row["matured_at_utc"] = matured
    _put(root, f"{OFFICIAL_DIR}/x/{cid}.json", row)


class _AdmitAll:
    """Admits every row and closes every calendar week: isolates the window arithmetic from the cohort decision."""
    known_cutoff = None

    def __init__(self, open_weeks=True):
        self.open_weeks = open_weeks

    def compass_row(self, family, value, cutoff=None):
        return True, family, None, "ADMITTED", []

    def week_open(self, *args):
        return self.open_weeks

    def record(self, *args):
        pass

    def lane_block(self, lane):
        return {"status": "EVALUABLE"}


# ---------------------------------------------------------------------------------------------------------------------
class WindowBoundaryTests(unittest.TestCase):
    """(a) Half-open [Monday 00:00, next Monday 00:00) Europe/Copenhagen; the end instant belongs to the next week."""

    def test_real_w50_freeze_windows_end_in_w50(self):
        freeze = json.loads(W50_FREEZE.read_text())
        self.assertEqual(freeze["window_end_local"], "2026-12-14T00:00:00+01:00")
        with tempfile.TemporaryDirectory() as raw:
            rollups, _ = cm.outcome_rollups(Path(raw), _utc(freeze["window_end_utc"]), _AdmitAll(open_weeks=False))
        weeks = {name: cell["non_admitted_weeks"] for name, cell in rollups["official"].items()}
        self.assertEqual(weeks, {"1W": ["2026-W50"], "2W": ["2026-W49", "2026-W50"],
                                 "4W": ["2026-W47", "2026-W48", "2026-W49", "2026-W50"]})

    def test_the_exclusive_end_instant_is_outside_and_one_second_before_is_inside(self):
        end = "2026-12-13T23:00:00Z"
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            _official(root, "at-end", "2026-12-10T23:00:00Z", end, end, LEAK)
            _official(root, "before", "2026-12-10T22:59:59Z", "2026-12-13T22:59:59Z", "2026-12-13T22:59:59Z", KEEP)
            rollups, _ = cm.outcome_rollups(root, _utc(end), _AdmitAll())
        self.assertEqual(rollups["official"]["1W"]["admitted_rows"], 1)
        self.assertEqual(rollups["official"]["1W"]["horizons"]["72h"]["btc"]["n"], 1)

    def test_windows_start_on_the_local_monday_across_daylight_saving(self):
        end = "2027-04-04T22:00:00Z"  # Monday 2027-04-05 00:00 CEST: the 4W window is W10..W13, W10 starts 00:00 CET
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            _official(root, "w10-first-minutes", "2027-03-05T00:00:00Z", "2027-03-07T23:30:00Z", "2027-03-07T23:30:00Z", KEEP)
            _official(root, "w09-last-hour", "2027-03-05T00:00:00Z", "2027-03-07T22:30:00Z", "2027-03-07T22:30:00Z", LEAK)
            rollups, _ = cm.outcome_rollups(root, _utc(end), _AdmitAll())
        self.assertEqual(rollups["official"]["4W"]["admitted_rows"], 1)
        start, weeks = cm.window_bounds(_utc(end), 4)
        self.assertEqual(start, _utc("2027-03-07T23:00:00Z"))
        self.assertEqual(sorted(weeks), [(2027, 10), (2027, 11), (2027, 12), (2027, 13)])

    def test_compass_learning_uses_the_same_half_open_bound(self):
        end = "2026-12-13T23:00:00Z"
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            _official(root, "at-end", "2026-12-10T23:00:00Z", end, end, LEAK)
            _official(root, "inside", "2026-12-10T12:00:00Z", "2026-12-13T12:00:00Z", "2026-12-13T12:00:00Z", KEEP)
            out = builder.load_compass_learning(root, _utc("2026-12-06T23:00:00Z"), _utc(end), _AdmitAll())
        self.assertEqual([r["compass_id"] for r in out["tactical_outcomes"]], ["inside"])
        self.assertNotIn(str(LEAK), json.dumps(out))


# ---------------------------------------------------------------------------------------------------------------------
class KnownBeforeFreezeTests(unittest.TestCase):
    """(b) Only outcomes documented as known (matured_at_utc) no later than the freeze count."""

    def _root(self, root: Path) -> None:
        _cn_week(root, 2027, 10)
        _registry(root, admitted=[_admit("KOMPAS_OFFICIAL", 2027, 10)])
        _official(root, "known-before", "2027-03-08T03:00:00Z", "2027-03-11T03:00:00Z", "2027-03-11T04:00:00Z", KEEP)
        _official(root, "known-after", "2027-03-09T03:00:00Z", "2027-03-12T03:00:00Z", "2027-03-15T09:00:00Z", LEAK)

    def test_an_outcome_known_after_the_freeze_is_late_not_admitted_and_not_a_gap(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            self._root(root)
            cohort = cc.Cohort(root, known_cutoff=_utc("2027-03-15T01:48:03Z"))
            rollups, _ = cm.outcome_rollups(root, _utc("2027-03-14T23:00:00Z"), cohort)
            block = cohort.lane_block("calibration_memory")
        self.assertEqual(rollups["official"]["1W"]["status"], "EVALUABLE", "late evidence is next week's, not a gap")
        self.assertEqual(rollups["official"]["1W"]["admitted_rows"], 1)
        self.assertEqual((block["admitted_row_count"], block["late_after_freeze_count"]), (1, 1))
        self.assertEqual(block["known_cutoff_utc"], "2027-03-15T01:48:03Z")
        self.assertNotIn(str(LEAK), json.dumps(rollups))

    def test_compass_learning_rejects_the_late_row_and_keeps_the_positive_control(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            self._root(root)
            cohort = cc.Cohort(root, known_cutoff=_utc("2027-03-15T01:48:03Z"))
            out = builder.load_compass_learning(root, _utc("2027-03-07T23:00:00Z"), _utc("2027-03-14T23:00:00Z"), cohort)
        self.assertEqual([r["compass_id"] for r in out["tactical_outcomes"]], ["known-before"])
        self.assertIn(str(KEEP), json.dumps(out))
        self.assertNotIn(str(LEAK), json.dumps(out))

    def test_without_a_freeze_clock_the_window_end_is_the_cutoff(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            self._root(root)
            cohort = cc.Cohort(root)
            out = builder.load_compass_learning(root, _utc("2027-03-07T23:00:00Z"), _utc("2027-03-14T23:00:00Z"), cohort)
        self.assertEqual([r["compass_id"] for r in out["tactical_outcomes"]], ["known-before"])

    def test_undocumented_knowledge_time_fails_closed_as_a_gap(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            self._root(root)
            _official(root, "undocumented", "2027-03-10T03:00:00Z", "2027-03-13T03:00:00Z", None, LEAK)
            cohort = cc.Cohort(root, known_cutoff=_utc("2027-03-15T01:48:03Z"))
            rollups, _ = cm.outcome_rollups(root, _utc("2027-03-14T23:00:00Z"), cohort)
        self.assertEqual(rollups["official"]["1W"]["status"], "NOT_EVALUABLE")
        self.assertEqual(rollups["official"]["1W"]["non_admitted_weeks"], ["2027-W10"])

    def test_the_builder_binds_the_cutoff_to_the_freeze_clock(self):
        freeze = json.loads(W50_FREEZE.read_text())
        self.assertEqual(builder.known_cutoff_from_freeze(freeze), _utc("2026-12-14T01:48:03.373581Z"))
        self.assertEqual(builder.known_cutoff_from_freeze({**freeze, "created_at_utc": None}), _utc(freeze["window_end_utc"]))
        self.assertEqual(builder.known_cutoff_from_freeze({**freeze, "created_at_utc": "2026-12-01T00:00:00Z"}),
                         _utc(freeze["window_end_utc"]), "a freeze clock before the window end is not trusted")


# ---------------------------------------------------------------------------------------------------------------------
def _write_week(root: Path, year: int, week: int, machine: dict) -> None:
    _put(root, f"research/api_agent/outputs/weekly/{year}/W{week:02d}/MASTER_MONDAY_MACHINE_PACKAGE.json", machine)


def _machine(year: int, week: int, *, lanes=None, record=None) -> dict:
    lanes = lanes if lanes is not None else {"compass_learning": "NOT_EVALUABLE", "calibration_memory": "NOT_EVALUABLE"}
    value = {"contract": "MASTER_MONDAY_MACHINE_PACKAGE_v1", "iso_year": year, "iso_week": week, "api_status": "success",
             "api_receipt": {"status": "PASS", "model": "gpt-6.1-terra", "estimated_cost_usd": 0.5},
             "analysis": f"W{week} headline analysis", "scorecard": {"status": "READY", "analysis_layer": {"research_only_scorecard": f"W{week} card"}},
             "calibration_cohort": {"contract": cc.CONTRACT, "filter_applied": True, "status": "APPLIED", "lane_status": lanes}}
    if record is not None:
        value["calibration_memory"] = record
    return value


class EmptyCohortTests(unittest.TestCase):
    """(c) Empty is NOT_EVALUABLE everywhere, and only an evaluated non-empty population completes a checkpoint."""

    def test_an_open_window_with_zero_admitted_rows_is_not_evaluable(self):
        with tempfile.TemporaryDirectory() as raw:
            rollups, _ = cm.outcome_rollups(Path(raw), _utc("2026-12-20T23:00:00Z"), _AdmitAll())
            memory = cm.build_calibration_memory(Path(raw), 2026, 52, "2026-12-27T23:00:00Z", cohort=_AdmitAll())
        for family in ("official", "shadow_v2"):
            for name in ("1W", "2W", "4W"):
                self.assertEqual(rollups[family][name], {"status": "NOT_EVALUABLE", "reason": "EMPTY_ADMITTED_COHORT", "admitted_rows": 0})
        self.assertEqual((memory["status"], memory["reason"]), ("NOT_EVALUABLE", "CLEAN_COHORT_EMPTY"))

    def test_a_filtered_but_empty_prior_week_is_read_back_as_not_evaluable(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            _write_week(root, 2026, 52, _machine(2026, 52))
            week = cm.load_prior_week(root / "research/api_agent/outputs/weekly", 2026, 52)
            memory = cm.build_calibration_memory(root, 2026, 53, "2027-01-03T23:00:00Z", cohort=_AdmitAll())
        self.assertEqual((week["status"], week["calibration_admission"]), ("NOT_EVALUABLE", "NOT_EVALUABLE_EMPTY_ADMITTED_COHORT"))
        for key in ("analysis", "scorecard", "operational_translation", "experiment_outcome_counts"):
            self.assertNotIn(key, week)
        self.assertNotIn("headline analysis", json.dumps(week))
        self.assertEqual((memory["status"], memory["machine_health"]["weeks_admitted_for_calibration"]), ("NOT_EVALUABLE", 0))
        # Positive control: a prior week with an evaluable lane is admitted.
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            _write_week(root, 2026, 52, _machine(2026, 52, lanes={"compass_learning": "EVALUABLE"}))
            self.assertEqual(cm.load_prior_week(root / "research/api_agent/outputs/weekly", 2026, 52)["status"], "PUBLISHED")

    def _memory(self, population):
        return {"contract": cm.CONTRACT, "status": "AVAILABLE",
                "checkpoint": {"kind": "CHECKPOINT_2W", "due": True, "window_weeks": 2, "population": population}}

    def test_a_headline_on_an_empty_population_is_never_present(self):
        api = {"scorecard": {"status": "READY", "summary": "RETROSPECTIVE 2W: all claims held", "evidence_keys": ["calibration_memory"]}}
        empty = self._memory({"window": "2W", "status": "NOT_EVALUABLE", "admitted_rows": 0})
        self.assertEqual(cm.model_verdict_status(empty, "success", api), "NOT_EVALUABLE")
        record = cm.checkpoint_record(empty, "success", api)
        self.assertEqual((record["model_verdict_status"], record["evaluation_completed"], record["population_status"]),
                         ("NOT_EVALUABLE", False, "NOT_EVALUABLE"))

    def test_a_headline_must_name_the_evaluated_population(self):
        population = self._memory({"window": "2W", "status": "EVALUABLE", "admitted_rows": 3})
        bare = {"scorecard": {"status": "READY", "summary": "RETROSPECTIVE 2W: held", "evidence_keys": ["calibration_memory"]}}
        wrong = {"scorecard": {**bare["scorecard"], "summary": "RETROSPECTIVE 2W n=4: held"}}
        exact = {"scorecard": {**bare["scorecard"], "summary": "RETROSPECTIVE 2W n=3: W51 claim HELD on 3 admitted outcomes"}}
        self.assertEqual(cm.model_verdict_status(population, "success", bare), "MISSING")
        self.assertEqual(cm.model_verdict_status(population, "success", wrong), "MISSING")
        self.assertEqual(cm.model_verdict_status(population, "success", exact), "PRESENT")
        self.assertTrue(cm.checkpoint_record(population, "success", exact)["evaluation_completed"])

    def test_not_evaluable_survives_the_next_week_reading_the_old_receipt(self):
        api = {"scorecard": {"status": "READY", "summary": "RETROSPECTIVE 4W: fine", "evidence_keys": ["calibration_memory"]}}
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            memory = cm.build_calibration_memory(root, 2026, 51, "2026-12-20T23:00:00Z", cohort=_AdmitAll())
            record = cm.checkpoint_record(memory, "success", api)
            _write_week(root, 2026, 51, _machine(2026, 51, record=record))
            week = cm.load_prior_week(root / "research/api_agent/outputs/weekly", 2026, 51)
            nxt = cm.build_calibration_memory(root, 2026, 52, "2026-12-27T23:00:00Z", cohort=_AdmitAll())
        self.assertEqual((record["checkpoint_kind"], record["model_verdict_status"], record["evaluation_completed"]),
                         ("CHECKPOINT_4W", "NOT_EVALUABLE", False))
        self.assertEqual(week["status"], "NOT_EVALUABLE")
        self.assertEqual((week["retrospective"]["model_verdict_status"], week["retrospective"]["evaluation_completed"]), ("NOT_EVALUABLE", False))
        self.assertFalse(cm.checkpoint_completed(week))
        self.assertEqual((nxt["checkpoint"]["kind"], nxt["checkpoint"]["due"]), ("CHECKPOINT_CATCHUP", True),
                         "an unevaluable checkpoint stays open; it is never recorded as completed")
        self.assertEqual(nxt["status"], "NOT_EVALUABLE")

    def test_only_a_completed_evaluation_closes_the_cadence(self):
        done = {"status": "PUBLISHED", "retrospective": {"checkpoint_kind": "CHECKPOINT_4W", "model_verdict_status": "PRESENT", "evaluation_completed": True}}
        headline_only = {"status": "PUBLISHED", "retrospective": {"checkpoint_kind": "CHECKPOINT_4W", "model_verdict_status": "PRESENT"}}
        self.assertEqual(cm.checkpoint_for(2026, 52, [done])["kind"], "WEEKLY")
        self.assertEqual(cm.checkpoint_for(2026, 52, [headline_only])["kind"], "CHECKPOINT_CATCHUP")


# ---------------------------------------------------------------------------------------------------------------------
def _context(root: Path, rel: str, families: dict) -> str:
    return hashlib.sha256(_put(root, rel, families)).hexdigest()


def _candidate(root: Path, cid: str, families: dict | None, created: str, *, sha: str | None = None) -> None:
    ctx_rel = f"research/api_agent/outputs/daily/{cid}/context.json"
    digest = _context(root, ctx_rel, families) if families is not None else "0" * 64
    _put(root, f"research/experiment_lifecycle/candidates/2026/11/{cid}.json", {
        "contract": "EXPERIMENT_CANDIDATE_v1", "candidate_id": cid, "created_at_utc": created,
        "source": {"daily_context_path": ctx_rel, "daily_context_sha256": sha or digest, "source_run_id": "gh-1"}})


def _experiment(root: Path, fid: str, cid: str, frozen: str, created: str, value: float) -> None:
    forecast = {"contract": "FROZEN_FORECAST_v1", "forecast_id": fid, "source_candidate_id": cid, "source_observation_id": "EO-" + fid,
                "frozen_at_utc": frozen, "direction": "UP", "start_value": 1.0}
    _put(root, f"research/framework_memory/forecast_memory/2026/11/{fid}.json", forecast)
    evidence = {"contract": "TEST_EVIDENCE", "forecast_id": fid}
    _put(root, f"research/framework_memory/evidence/{fid}.json", evidence)
    _put(root, f"research/framework_memory/outcome_memory/{fid}.json", {
        "contract": "MATURED_OUTCOME_v3", "forecast_id": fid, "forecast_sha256": hashlib.sha256(builder.canonical(forecast)).hexdigest(),
        "status": "MATURED", "result": "HIT", "return_pct": value, "created_at_utc": created,
        "evidence_path": f"research/framework_memory/evidence/{fid}.json", "evidence_sha256": hashlib.sha256(builder.canonical(evidence)).hexdigest()})


INDEPENDENT = {"contract": "DAILY", "latest_capture": {"btc": 1}, "api_intelligence_v2": {"breadth": 0.8}}
DEPENDENT = {**INDEPENDENT, "action_compass_exit_calibration": {"rows": 1316}}


class ExperimentLineageTests(unittest.TestCase):
    def _fixture(self, root: Path) -> None:
        _cn_week(root, 2027, 10)
        _registry(root, admitted=[_admit(p, 2027, 10, versions=("x",), horizons=("x",)) for p in ("KOMPAS_OFFICIAL", "CN_WEEKLY_RANGE")],
                  tombstones=[{"product": "*", "iso_year": 2026, "iso_week": 47, "status": "EXCLUDE",
                               "reasons": ["EXCLUDED_SYSTEM_FALLBACK"], "decision_refs": ["test"]}])
        _candidate(root, "EC-ind", INDEPENDENT, "2026-08-20T10:00:00Z")
        _candidate(root, "EC-dep", DEPENDENT, "2026-11-17T10:00:00Z")
        _candidate(root, "EC-dep-clean-week", DEPENDENT, "2027-03-08T10:00:00Z")
        _candidate(root, "EC-prior", {**INDEPENDENT, "experiment_learning": {"rows": []}}, "2026-11-17T10:00:00Z")
        _candidate(root, "EC-unclassified", {**INDEPENDENT, "situation_room_shadow": {}}, "2026-11-17T10:00:00Z")
        _candidate(root, "EC-detected", {"contract": "DAILY", "latest_capture": {"note": "Kompas warning ELEVATED"}}, "2026-11-17T10:00:00Z")
        _candidate(root, "EC-hash", INDEPENDENT, "2026-11-17T10:00:00Z", sha="1" * 64)
        created = "2027-03-10T12:00:00Z"  # all outcomes mature inside the admitted, clean 2027-W10
        _experiment(root, "FC-ind-w47", "EC-ind", "2026-11-18T10:00:00Z", created, KEEP)   # independent, issued in a gap week
        _experiment(root, "FC-dep-w47", "EC-dep", "2026-11-18T10:00:00Z", created, LEAK)   # maturity in W10 must not re-admit it
        _experiment(root, "FC-dep-w10", "EC-dep-clean-week", "2027-03-08T11:00:00Z", created, LEAK)
        _experiment(root, "FC-prior", "EC-prior", "2026-11-18T10:00:00Z", created, LEAK)
        _experiment(root, "FC-unclassified", "EC-unclassified", "2026-11-18T10:00:00Z", created, LEAK)
        _experiment(root, "FC-detected", "EC-detected", "2026-11-18T10:00:00Z", created, LEAK)
        _experiment(root, "FC-hash", "EC-hash", "2026-11-18T10:00:00Z", created, LEAK)
        _experiment(root, "FC-orphan", "EC-missing", "2026-11-18T10:00:00Z", created, LEAK)
        _experiment(root, "FC-time", "EC-ind", "2027-03-11T10:00:00Z", created, LEAK)       # outcome before its own issuance
        states = {"EC-ind": "MATURED_SUPPORTED", "EC-dep": "MATURED_SUPPORTED", "EC-dep-clean-week": "MATURED_NOT_SUPPORTED",
                  "EC-prior": "MATURED_SUPPORTED", "EC-unclassified": "WAITING_FOR_MATURITY", "EC-detected": "MATURED_SUPPORTED",
                  "EC-hash": "MATURED_SUPPORTED"}
        _put(root, "research/experiment_lifecycle/LATEST_EXPERIMENT_REGISTRY.json", {
            "contract": "EXPERIMENT_LIFECYCLE_REGISTRY_v1", "candidate_count": 7, "state_counts": {"MATURED_SUPPORTED": 5},
            "candidates": [{"candidate_id": cid, "state": state, "created_at_utc": "2026-11-17T10:00:00Z", "matured_outcome_count": 9}
                           for cid, state in states.items()]})

    def _run(self, root: Path, cohort):
        return builder.load_experiment_learning(
            root / "research/experiment_lifecycle/LATEST_EXPERIMENT_REGISTRY.json", root / "research/framework_memory/outcome_memory",
            _utc("2027-03-07T23:00:00Z"), _utc("2027-03-14T23:00:00Z"), repo_root=root,
            forecast_root=root / "research/framework_memory/forecast_memory", cohort=cohort)

    def test_only_independent_lineage_survives_and_maturity_never_readmits(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            self._fixture(root)
            ungated = self._run(root, None)
            out = self._run(root, cc.Cohort(root, known_cutoff=_utc("2027-03-15T01:48:03Z")))
        self.assertEqual(len(ungated["new_matured_outcomes"]), 9, "positive control: every row is bound and readable")
        self.assertEqual([r["forecast_id"] for r in out["new_matured_outcomes"]], ["FC-ind-w47"])
        self.assertEqual((out["cohort"]["status"], out["cohort"]["admitted_row_count"]), ("EVALUABLE", 1))
        self.assertEqual(out["outcome_ingestion_diagnostics"], [], "excluded lineage is not an ingestion failure")
        reasons = {r for e in out["cohort"]["excluded_weeks"] for r in e["reasons"]}
        for code in ("KOMPAS_CN_CONTEXT:action_compass_exit_calibration", "MIXED_SOURCE_NOT_SEPARABLE", "EXCLUDED_SYSTEM_FALLBACK",
                     "DERIVED_PRIOR_CONTEXT:experiment_learning", "LINEAGE_FAMILY_UNCLASSIFIED:situation_room_shadow",
                     "KOMPAS_CN_CONTENT_DETECTED:latest_capture", "LINEAGE_SOURCE_HASH_MISMATCH",
                     "LINEAGE_CANDIDATE_MISSING_OR_AMBIGUOUS", "FIRST_AVAILABILITY_INCONSISTENT"):
            self.assertIn(code, reasons)
        weeks = {(e["week"], e["status"]) for e in out["cohort"]["excluded_weeks"]}
        self.assertIn(("2026-W47", "EXCLUDE"), weeks, "membership is bound to the original issuance week")
        self.assertIn(("2027-W10", "PENDING"), weeks, "a dependent forecast from a clean week is still mixed, never credited")
        text = json.dumps(out)
        self.assertIn(str(KEEP), text)
        self.assertNotIn(str(LEAK), text)

    def test_derived_counts_and_candidates_carry_independent_lineage_only(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            self._fixture(root)
            out = self._run(root, cc.Cohort(root))
        self.assertEqual([c["candidate_id"] for c in out["active_candidates"]], ["EC-ind"])
        self.assertEqual((out["candidate_count"], out["state_counts"]), (1, {"MATURED_SUPPORTED": 1}))
        self.assertEqual(out["lineage_excluded_candidate_count"], 6)

    def test_a_registry_without_a_lineage_policy_admits_no_experiment(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            self._fixture(root)
            _registry(root, lineage=None)
            cohort = cc.Cohort(root)
            out = self._run(root, cohort)
        self.assertIsNone(cohort.error, "the week lanes keep working")
        self.assertEqual((out["new_matured_outcomes"], out["cohort"]["status"]), ([], "NOT_EVALUABLE"))
        self.assertIn("EXPERIMENT_LINEAGE_POLICY_MISSING", {r for e in out["cohort"]["excluded_weeks"] for r in e["reasons"]})

    def test_an_invalid_lineage_policy_fails_the_whole_registry_closed(self):
        for bad in ({**LINEAGE, "policy": "ALLOW_ALL"},
                    {**LINEAGE, "dependent_context_families": {"action_compass_exit_calibration": "NOT_A_PRODUCT"}},
                    {**LINEAGE, "independent_context_families": ["latest_capture", "action_compass_exit_calibration"]}):
            with tempfile.TemporaryDirectory() as raw:
                root = Path(raw)
                _registry(root, lineage=bad)
                self.assertEqual(cc.Cohort(root).error, "REGISTRY_EXPERIMENT_LINEAGE_INVALID", bad)


class RepositoryTests(unittest.TestCase):
    def test_real_registry_lineage_policy_and_real_w50_experiment_lane(self):
        cohort = cc.Cohort(ROOT, known_cutoff=_utc("2026-12-14T01:48:03Z"))
        self.assertIsNone(cohort.error)
        policy = cohort.registry["experiment_lineage"]
        self.assertEqual(policy["dependent_context_families"]["action_compass_exit_calibration"], "KOMPAS_OFFICIAL")
        out = builder.load_experiment_learning(ROOT / "research/experiment_lifecycle/LATEST_EXPERIMENT_REGISTRY.json",
                                               ROOT / "research/framework_memory/outcome_memory", _utc("2026-12-06T23:00:00Z"),
                                               _utc("2026-12-13T23:00:00Z"), repo_root=ROOT, cohort=cohort)
        excluded = sum(1 for e in out["cohort"]["excluded_weeks"])
        self.assertGreater(excluded, 0)
        for row in out["new_matured_outcomes"]:
            forecast = json.loads(Path(row["forecast_path"]).read_text())
            lineage = cohort.experiment_candidate_lineage(forecast["source_candidate_id"])
            self.assertEqual(lineage["class"], "INDEPENDENT", row["forecast_id"])
        for candidate in out["active_candidates"]:
            self.assertEqual(cohort.experiment_candidate_lineage(candidate["candidate_id"])["class"], "INDEPENDENT")


if __name__ == "__main__":
    unittest.main()

"""Calibration cohort gate: positive allowlist, tombstones, fallback detectors and leak-proof lanes.

Acceptance criteria from the 2026-12-15 cohort decision: 2026-W46..W51 are excluded (system fallback), W44..W45
quarantined, earlier weeks pending; filtering happens before features, lookback, aggregates, peer comparison, the
model prompt and the multi-week memory; excluded weeks never count as zero, miss, success or population and no 2-4
week window bridges them; an empty clean cohort is NOT_EVALUABLE; no week (W52 included) turns green automatically.

Fixture repositories prove the mechanics (positive controls included); the repository tests prove the real
registry, the real weeks and the real pointers. Offline and deterministic.
"""
from __future__ import annotations

import hashlib
import importlib
import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
cc = importlib.import_module("scripts.master_monday.calibration_cohort_v1")
cm = importlib.import_module("scripts.master_monday.calibration_memory_v1")
builder = importlib.import_module("scripts.api_agent.build_weekly_calibration_context")
gateway = importlib.import_module("scripts.api_agent.api_gateway")

FALLBACK = "CN_OWNER_AUTHORIZED_API_FREE_SEVEN_DAY_v1"
LEAK = 987.654321   # only ever written into rows that must be excluded
KEEP = 123.456789   # only ever written into rows that must be admitted


def _put(root: Path, rel: str, value) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(value if isinstance(value, str) else json.dumps(value))


def _cn_week(root: Path, year: int, week: int, *, clean: bool = True, degraded: bool = False) -> None:
    week_dir = f"05_CYCLE_NAVIGATOR/weekly/{year}/W{week:02d}"
    if clean:
        codes, status = (["COVERAGE_LIMITATION"], "DEGRADED") if degraded else ([], "READY")
        receipt = {"contract": "CYCLE_NAVIGATOR_API_RECEIPT_v1", "model": "gpt-6.2-sol", "input_tokens": 70000}
    else:
        codes, status = ["CONTINUITY_FALLBACK", "COVERAGE_LIMITATION"], "DEGRADED"
        receipt = {"contract": "CYCLE_NAVIGATOR_API_RECEIPT_v1", "model": FALLBACK, "input_tokens": 0, "api_request_performed": False}
    _put(root, f"{week_dir}/CYCLE_NAVIGATOR_DELIVERY_POINTER.json", {"contract": "CYCLE_NAVIGATOR_DELIVERY_POINTER_v1",
         "iso_year": year, "iso_week": week, "status": status, "status_reason_codes": codes})
    _put(root, f"{week_dir}/CYCLE_NAVIGATOR_API_RECEIPT.json", receipt)
    _put(root, f"{week_dir}/CYCLE_NAVIGATOR_FORECAST_FREEZE.json",
         {"btc_range_low": 100.0, "btc_range_high": 120.0, "eth_range_low": 10.0, "eth_range_high": 12.0})
    base = (100.0, 120.0, 10.0, 12.0) if not clean else (95.0, 125.0, 9.0, 13.0)
    _put(root, f"05_CYCLE_NAVIGATOR/range_baselines/forecasts/{year}/W{week:02d}.json",
         {"assets": {"BTC": {"low": base[0], "high": base[1]}, "ETH": {"low": base[2], "high": base[3]}}})


def _admit(product: str, year: int, week: int, versions=("gpt-6.2-sol",), horizons=("7d",)) -> dict:
    return {"product": product, "iso_year": year, "iso_week": week, "model_versions": list(versions), "horizons": list(horizons),
            "decision_refs": ["test"], "evidence": {"forecast_freeze_blob": "a" * 40, "delivery_pointer_blob": "b" * 40,
                                                    "api_receipt_blob": "c" * 40}}


def _tomb(year: int, week: int, status: str = "EXCLUDE", product: str = "*") -> dict:
    return {"product": product, "iso_year": year, "iso_week": week, "status": status, "reasons": ["TEST_REASON"],
            "decision_refs": ["test"]}


def _registry(root: Path, admitted=(), tombstones=()) -> None:
    _put(root, cc.REGISTRY_REL, {"contract": cc.REGISTRY_CONTRACT, "policy": cc.POLICY, "admitted": list(admitted),
                                 "tombstones": list(tombstones)})


def _score(root: Path, year: int, week: int, value: float) -> None:
    _put(root, f"05_CYCLE_NAVIGATOR/range_baselines/scores/{year}/W{week:02d}.json", {
        "contract": "CN_DETERMINISTIC_RANGE_BASELINE_SCORE_v1", "target_iso_year": year, "target_iso_week": week,
        "baseline_sha256": f"sha-{week}", "assets": {"BTC": {"midpoint_error_pct_of_actual_open": value}}})


def _official(root: Path, cid: str, issued: str, horizon: str, matured: str, value: float, *, issuer=None, forecast_patch=None) -> None:
    fpath = f"04_MARKET_LEARNING/handlekompas/official/daily/x/{cid}.json"
    _put(root, fpath, {"contract": "OFFICIAL_DAILY_COMPASS_v1", "compass_id": cid, "issued_at_utc": issued, "compass_sha256": "d" * 64,
                       "bound_main_sha": "e" * 40, "decision_policy_version": "POLICY_V4", **(forecast_patch or {})})
    outcome = {"contract": "OFFICIAL_DAILY_COMPASS_OUTCOME_v1", "compass_id": cid, "issued_at_utc": issued, "compass_sha256": "d" * 64,
               "forecast_path": fpath, "horizon": horizon, "target_at_utc": matured, "target_observation_at_utc": matured,
               "matured_at_utc": matured, "outcome_sha256": "f" * 64, "source_data_status": "OK",
               "source_mapping_integrity_status": "PASS", "scoring_contract": "OFFICIAL_DAILY_COMPASS_SCORING_v3",
               "direction_accuracy": {"btc": {"correct": True}, "eth": {"correct": False}}, "realized": {"btc_return_pct": value}}
    if issuer:
        outcome["source_cn_issuer_method"] = issuer
    _put(root, f"04_MARKET_LEARNING/handlekompas/official/outcomes/x/{cid}_{horizon}.json", outcome)


def _git_blob(path: Path) -> str:
    data = path.read_bytes()
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def _utc(raw: str) -> datetime:
    return datetime.fromisoformat(raw.replace("Z", "+00:00")).astimezone(timezone.utc)


class RegistryOnRepositoryTests(unittest.TestCase):
    def test_registry_encodes_the_decision_and_is_bound_to_the_original_files(self):
        cohort = cc.Cohort(ROOT)
        self.assertIsNone(cohort.error)
        self.assertEqual(cohort.registry["admitted"], [], "no week is admitted until an independently reviewed admission exists")
        status = {t["iso_week"]: (t["status"], t.get("disposition")) for t in cohort.registry["tombstones"] if t["iso_year"] == 2026}
        for week in range(46, 52):
            self.assertEqual(status[week], ("EXCLUDE", "EXCLUDED_SYSTEM_FALLBACK"))
        self.assertEqual({status[44][0], status[45][0]}, {"QUARANTINE"})
        self.assertEqual({status[w][0] for w in range(38, 44)}, {"PENDING"})
        for tomb in cohort.registry["tombstones"]:
            refs = tomb["source_refs"]
            for key, name in (("forecast_freeze_blob", "CYCLE_NAVIGATOR_FORECAST_FREEZE.json"),
                              ("delivery_pointer_blob", "CYCLE_NAVIGATOR_DELIVERY_POINTER.json"),
                              ("api_receipt_blob", "CYCLE_NAVIGATOR_API_RECEIPT.json")):
                self.assertEqual(refs[key], _git_blob(ROOT / refs["week_dir"] / name), (tomb["iso_week"], key))
        w51 = next(t for t in cohort.registry["tombstones"] if (t["iso_year"], t["iso_week"]) == (2026, 51))
        self.assertEqual(w51["source_refs"]["forecast_freeze_blob"], "ebf2b750c55ebe22570019ac0ab521290935bf38")
        self.assertEqual(w51["source_refs"]["deterministic_baseline_blob"], "16176baff5afb8cf0e65939eab3ce16c41860253")

    def test_real_weeks_decide_as_decided_and_w52_is_not_green(self):
        cohort = cc.Cohort(ROOT)
        for product in cc.PRODUCTS:
            self.assertEqual(cohort.week_decision(product, 2026, 50)[:2], (False, "EXCLUDE"))
            self.assertEqual(cohort.week_decision(product, 2026, 45)[:2], (False, "QUARANTINE"))
            self.assertEqual(cohort.week_decision(product, 2026, 40)[:2], (False, "PENDING"))
            admitted, status, _ = cohort.week_decision(product, 2026, 52)
            self.assertFalse(admitted)
            self.assertIn(status, ("PENDING", "EXCLUDE"))
        # The detectors read the originals: W50 would be excluded even without its tombstone.
        fallback, degraded, model = cohort.cn_week_evidence(2026, 50)
        self.assertEqual(model, FALLBACK)
        self.assertIn("CONTINUITY_FALLBACK", fallback)
        self.assertIn("RANGE_IDENTICAL_TO_DETERMINISTIC_BASELINE", fallback)


class DecisionTests(unittest.TestCase):
    def test_positive_control_and_every_veto(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            _cn_week(root, 2027, 10)
            _cn_week(root, 2027, 11, clean=False)
            _cn_week(root, 2027, 12, degraded=True)
            _cn_week(root, 2027, 13)
            _registry(root, admitted=[_admit("CN_WEEKLY_RANGE", y, w) for y, w in ((2027, 10), (2027, 11), (2027, 12), (2027, 13))],
                      tombstones=[_tomb(2027, 13, "QUARANTINE")])
            c = cc.Cohort(root)
            self.assertEqual(c.week_decision("CN_WEEKLY_RANGE", 2027, 10, horizon="7d"), (True, "ADMITTED", []))
            self.assertEqual(c.week_decision("CN_WEEKLY_RANGE", 2027, 10, horizon="1d")[2], ["HORIZON_NOT_ADMITTED"])
            self.assertEqual(c.week_decision("CN_WEEKLY_RANGE", 2027, 10, model_version="gpt-5", horizon="7d")[2], ["MODEL_VERSION_NOT_ADMITTED"])
            admitted, status, reasons = c.week_decision("CN_WEEKLY_RANGE", 2027, 11, horizon="7d")
            self.assertEqual((admitted, status, reasons[0]), (False, "EXCLUDE", "DETECTED_SYSTEM_FALLBACK"), "an admission never overrides a fallback")
            self.assertEqual(c.week_decision("CN_WEEKLY_RANGE", 2027, 12, horizon="7d")[:2], (False, "QUARANTINE"))
            self.assertEqual(c.week_decision("CN_WEEKLY_RANGE", 2027, 13, horizon="7d"), (False, "QUARANTINE", ["TEST_REASON"]), "a tombstone wins")
            self.assertEqual(c.week_decision("CN_WEEKLY_RANGE", 2027, 14, horizon="7d")[:2], (False, "PENDING"))
            self.assertEqual(c.week_decision("KOMPAS_OFFICIAL", 2027, 10, horizon="72h")[2], ["NOT_ADMITTED_DEFAULT_DENY"])

    def test_missing_or_invalid_registry_admits_nothing(self):
        bad = [
            {"contract": "OTHER"},
            {"contract": cc.REGISTRY_CONTRACT, "policy": "ALLOW_ALL", "admitted": [], "tombstones": []},
            {"contract": cc.REGISTRY_CONTRACT, "policy": cc.POLICY, "admitted": [], "tombstones": [{**_tomb(2027, 10), "status": "OK"}]},
            {"contract": cc.REGISTRY_CONTRACT, "policy": cc.POLICY, "admitted": [], "tombstones": [_tomb(2027, 10), _tomb(2027, 10)]},
            {"contract": cc.REGISTRY_CONTRACT, "policy": cc.POLICY, "tombstones": [],
             "admitted": [{**_admit("CN_WEEKLY_RANGE", 2027, 10), "evidence": {}}]},
            {"contract": cc.REGISTRY_CONTRACT, "policy": cc.POLICY, "tombstones": [],
             "admitted": [{**_admit("CN_WEEKLY_RANGE", 2027, 10), "product": "*"}]},
        ]
        for value in [None, "{not json", *bad]:
            with tempfile.TemporaryDirectory() as raw:
                root = Path(raw)
                _cn_week(root, 2027, 10)
                if value is not None:
                    _put(root, cc.REGISTRY_REL, value)
                c = cc.Cohort(root)
                self.assertIsNotNone(c.error, value)
                self.assertEqual(c.week_decision("CN_WEEKLY_RANGE", 2027, 10, horizon="7d")[:2], (False, "PENDING"))
                self.assertFalse(c.week_open("CN_WEEKLY_RANGE", 2027, 10))
                self.assertEqual(c.summary()["status"], "REGISTRY_INVALID_FAIL_CLOSED")


class CompassRowTests(unittest.TestCase):
    def test_issuance_identity_and_upstream_fallback(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            _cn_week(root, 2027, 10)
            _registry(root, admitted=[_admit("KOMPAS_OFFICIAL", 2027, 10, versions=("POLICY_V4",), horizons=("72h",))])
            _official(root, "CMP-ok", "2027-03-09T03:00:00Z", "72h", "2027-03-12T03:00:00Z", KEEP)
            _official(root, "CMP-fb", "2027-03-09T04:00:00Z", "72h", "2027-03-12T04:00:00Z", LEAK, issuer=FALLBACK)
            _official(root, "CMP-hash", "2027-03-09T05:00:00Z", "72h", "2027-03-12T05:00:00Z", LEAK, forecast_patch={"compass_sha256": "0" * 64})
            _official(root, "CMP-24h", "2027-03-09T06:00:00Z", "24h", "2027-03-10T06:00:00Z", LEAK)
            c = cc.Cohort(root)
            rows = {p.stem: json.loads(p.read_text()) for p in (root / "04_MARKET_LEARNING/handlekompas/official/outcomes/x").glob("*.json")}
            self.assertEqual(c.compass_row("official", rows["CMP-ok_72h"]), (True, "KOMPAS_OFFICIAL", (2027, 10), "ADMITTED", []))
            self.assertEqual(c.compass_row("official", rows["CMP-fb_72h"])[3:], ("EXCLUDE", ["UPSTREAM_CN_FALLBACK_ISSUER"]))
            self.assertEqual(c.compass_row("official", rows["CMP-hash_72h"])[3:], ("PENDING", ["ISSUANCE_COMPASS_SHA256_MISMATCH"]))
            self.assertEqual(c.compass_row("official", rows["CMP-24h_24h"])[3:], ("PENDING", ["HORIZON_NOT_ADMITTED"]))

            out = builder.load_compass_learning(root, _utc("2027-03-08T00:00:00Z"), _utc("2027-03-14T22:59:59Z"), c)
        self.assertEqual([r["compass_id"] for r in out["tactical_outcomes"]], ["CMP-ok"])
        self.assertEqual((out["tactical_outcome_count"], out["cohort"]["status"], out["cohort"]["admitted_row_count"]), (1, "EVALUABLE", 1))
        text = json.dumps(out)
        self.assertIn(str(KEEP), text)
        self.assertNotIn(str(LEAK), text)


class LaneLeakTests(unittest.TestCase):
    """Excluded rows leave week-level facts only: no value reaches a lane, a count, the memory or the request."""

    def _fixture(self, root: Path) -> None:
        for week in (9, 10, 12):
            _cn_week(root, 2027, week)
        _cn_week(root, 2027, 11, clean=False)
        _registry(root, admitted=[_admit("CN_WEEKLY_RANGE", 2027, w) for w in (10, 12)]
                  + [_admit("KOMPAS_OFFICIAL", 2027, w, versions=("POLICY_V4",), horizons=("72h",)) for w in (10, 12)],
                  tombstones=[_tomb(2027, 9, "QUARANTINE")])
        _score(root, 2027, 9, LEAK)
        _score(root, 2027, 10, KEEP)
        _score(root, 2027, 11, LEAK)
        _score(root, 2027, 12, KEEP)
        _official(root, "CMP-w12", "2027-03-22T03:00:00Z", "72h", "2027-03-25T03:00:00Z", KEEP)
        _official(root, "CMP-w11", "2027-03-16T03:00:00Z", "72h", "2027-03-19T03:00:00Z", LEAK, issuer=FALLBACK)
        _official(root, "CMP-w10", "2027-03-09T03:00:00Z", "72h", "2027-03-12T03:00:00Z", KEEP)
        _put(root, "05_CYCLE_NAVIGATOR/LATEST_RANGE_SCORE.json", {"contract": "CN_LATEST_RANGE_SCORE_POINTER_v1",
             "forecast_week": "2027-W11", "price_range_score": LEAK})

    def test_filter_runs_before_lookback_count_and_label(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            self._fixture(root)
            c = cc.Cohort(root)
            out = builder.load_deterministic_range_learning(root, 2027, 12, limit=2, cohort=c)
        self.assertEqual([r["target_iso_week"] for r in out["recent_scores"]], [10, 12], "lookback counts admitted weeks, not the gap")
        self.assertEqual(out["score_count"], 2)
        weeks = {e["week"]: e for e in out["cohort"]["excluded_weeks"]}
        self.assertEqual((weeks["2027-W11"]["status"], weeks["2027-W09"]["status"]), ("EXCLUDE", "QUARANTINE"))
        self.assertIn("CN_COMPARISON_DEGENERATE_IDENTICAL", weeks["2027-W11"]["reasons"])
        self.assertNotIn(str(LEAK), json.dumps(out))

    def test_latest_range_pointer_needs_the_same_week_and_admission(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            self._fixture(root)
            c = cc.Cohort(root)
            mismatch = builder.load_latest_range_score(root, 2027, 12, c)
            not_admitted = builder.load_latest_range_score(root, 2027, 11, c)
            _put(root, "05_CYCLE_NAVIGATOR/LATEST_RANGE_SCORE.json", {"contract": "CN_LATEST_RANGE_SCORE_POINTER_v1",
                 "forecast_week": "2027-W12", "price_range_score": KEEP})
            admitted = builder.load_latest_range_score(root, 2027, 12, c)
        self.assertEqual(mismatch, {"status": "WEEK_MISMATCH", "expected_forecast_week": "2027-W12", "pointer_forecast_week": "2027-W11"})
        self.assertEqual((not_admitted["status"], not_admitted["cohort_status"]), ("NOT_ADMITTED", "EXCLUDE"))
        self.assertNotIn(str(LEAK), json.dumps([mismatch, not_admitted]))
        self.assertEqual((admitted["price_range_score"], admitted["cohort_status"]), (KEEP, "ADMITTED"))

    def test_multiweek_windows_never_bridge_a_gap_and_the_request_carries_no_excluded_value(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            self._fixture(root)
            c = cc.Cohort(root)
            end = "2027-03-28T21:59:59Z"  # end of 2027-W12 in Europe/Copenhagen (CEST)
            memory = cm.build_calibration_memory(root, 2027, 12, end, cohort=c)
            context = {
                "deterministic_range_baseline_learning": builder.load_deterministic_range_learning(root, 2027, 12, cohort=c),
                "cycle_navigator_range_score": builder.load_latest_range_score(root, 2027, 12, c),
                "compass_learning": builder.load_compass_learning(root, _utc("2027-03-01T00:00:00Z"), _utc(end), c),
                "calibration_memory": memory,
            }
            context["calibration_cohort"] = c.summary()
        official = memory["outcome_rollups"]["official"]
        self.assertEqual(official["1W"]["status"], "EVALUABLE")
        self.assertEqual(official["1W"]["horizons"]["72h"]["btc"], {"n": 1, "correct": 1, "incorrect": 0, "abstained": 0, "other": 0})
        self.assertEqual(official["2W"], {"status": "NOT_EVALUABLE", "reason": "WINDOW_SPANS_NON_ADMITTED_WEEK", "non_admitted_weeks": ["2027-W11"]})
        self.assertEqual(official["4W"]["non_admitted_weeks"], ["2027-W09", "2027-W11"])
        self.assertEqual(memory["status"], "AVAILABLE")
        self.assertEqual([r["compass_id"] for r in context["compass_learning"]["tactical_outcomes"]], ["CMP-w10", "CMP-w12"])
        self.assertEqual(context["compass_learning"]["shadow_official_pair_count"], 0)

        task = json.loads((ROOT / "research/api_agent/API_TASK_REGISTRY_v1.json").read_text())["tasks"]["WEEKLY_CALIBRATION_SHADOW"]
        payload = json.dumps(gateway.build_request(gateway.WEEKLY_TASK, task, "p", context))
        self.assertIn(str(KEEP), payload, "positive control: admitted values do reach the request")
        self.assertNotIn(str(LEAK), payload)
        self.assertIn("NOT_EVALUABLE", payload)

    def test_empty_clean_cohort_is_not_evaluable_and_never_a_completed_checkpoint(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            _cn_week(root, 2027, 11, clean=False)
            _registry(root)
            _score(root, 2027, 11, LEAK)
            c = cc.Cohort(root)
            ranges = builder.load_deterministic_range_learning(root, 2027, 11, cohort=c)
            memory = cm.build_calibration_memory(root, 2027, 11, "2027-03-21T22:59:59Z", cohort=c)
        self.assertEqual((ranges["score_count"], ranges["recent_scores"], ranges["cohort"]["status"]), (0, [], "NOT_EVALUABLE"))
        self.assertEqual(ranges["current_completed_week_score"]["status"], "NOT_ADMITTED")
        self.assertEqual((memory["status"], memory["reason"]), ("NOT_EVALUABLE", "CLEAN_COHORT_EMPTY"))
        not_evaluable = {"retrospective": {"checkpoint_kind": "CHECKPOINT_2W", "window_weeks": 2, "model_verdict_status": "NOT_EVALUABLE"}}
        # Bridge #212/7749820137 (c): NOT_EVALUABLE never completes a checkpoint, also when next week reads the old
        # receipt; the retrospective stays due (inside the one weekly call, no extra model call) until a clean one.
        checkpoint = cm.checkpoint_for(2026, 52, [not_evaluable])
        self.assertEqual((checkpoint["kind"], checkpoint["due"]), ("CHECKPOINT_CATCHUP", True), "an empty cohort never closes the cadence")


class RepositoryLaneTests(unittest.TestCase):
    def test_real_lanes_for_2026_w50_carry_no_excluded_numbers(self):
        cohort = cc.Cohort(ROOT)
        ranges = builder.load_deterministic_range_learning(ROOT, 2026, 50, cohort=cohort)
        latest = builder.load_latest_range_score(ROOT, 2026, 50, cohort)
        compass = builder.load_compass_learning(ROOT, _utc("2026-12-06T23:00:00Z"), _utc("2026-12-13T22:59:59Z"), cohort)
        self.assertEqual((ranges["score_count"], ranges["cohort"]["status"]), (0, "NOT_EVALUABLE"))
        self.assertEqual(latest, {"status": "WEEK_MISMATCH", "expected_forecast_week": "2026-W50", "pointer_forecast_week": "2026-W39"})
        self.assertNotIn("81.85", json.dumps(latest))
        for key in ("tactical_outcomes", "strategic_outcomes", "shadow_v2_outcomes"):
            self.assertEqual(compass[key], [], key)
        self.assertEqual((compass["shadow_official_pair_count"], compass["cohort"]["status"]), (0, "NOT_EVALUABLE"))
        self.assertTrue(compass["cohort"]["excluded_weeks"])
        self.assertEqual(cohort.summary()["status"], "APPLIED")


if __name__ == "__main__":
    unittest.main()

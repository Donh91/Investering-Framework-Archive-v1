"""CN repair item 6 (Reform 3): inert scorers are labelled, never rescored.

Red first: on main 348f83fa the validator flags five scorers over W46-W49 and every one is
UNLABELLED. The tests also prove that labelling changes no historical byte.
"""
from __future__ import annotations

import csv
import hashlib
import importlib
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from scripts.cycle_navigator import inert_scorer_validator as v

ROOT = Path(__file__).resolve().parents[2]
OFFLINE = "CN_OWNER_AUTHORIZED_API_FREE_SEVEN_DAY_v1"
ALL_FIVE = [v.STRATEGIC, v.V2_EDGE, v.BASELINE, v.AUTOCAL_LOOP, v.COVERAGE]


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def put(root: Path, rel: str, obj) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, sort_keys=True) + "\n", encoding="utf-8")
    return path


# Historical artifacts that labelling must never rewrite. Each is written once by its
# producer and never again, so its bytes are pinned (sha256 at main 348f83fa).
# history-scoreboard.json is rewritten every Monday by design, so it is covered by the
# before/after test below instead of a pin.
PINNED_SHA256 = {
    "05_CYCLE_NAVIGATOR/weekly/2026/W46/CYCLE_NAVIGATOR_SCORECARD.json": "de54392e79ea0ef2c2f51ca73a34422237277cbf7bd38f2340f1ec4a0b027bec",
    "05_CYCLE_NAVIGATOR/weekly/2026/W47/CYCLE_NAVIGATOR_SCORECARD.json": "69fc3c8bd0f521d162e5794d5c9ace3c1c440b7ed01e24ceba8fe58bd32c92c9",
    "05_CYCLE_NAVIGATOR/weekly/2026/W48/CYCLE_NAVIGATOR_SCORECARD.json": "fc706677561cefaa66752848c0153b086e2d5ae7c69c1c712446a82727ff04f9",
    "05_CYCLE_NAVIGATOR/weekly/2026/W49/CYCLE_NAVIGATOR_SCORECARD.json": "fb73177ad401f682eb63c1965e379625fb3ea0ab65e4c1f84a613fb6a857c2db",
    "05_CYCLE_NAVIGATOR/weekly/2026/W46/CYCLE_NAVIGATOR_V2_EDGE_FREEZE.json": "caa329a47678474e15ade4ecb4c6a9af9ce4f39fbba38b5f72fdd45e239f3989",
    "05_CYCLE_NAVIGATOR/weekly/2026/W47/CYCLE_NAVIGATOR_V2_EDGE_FREEZE.json": "e4b3e2e9460497d8ba4c8833d86f7104b06e4ac88c24d8ec0a5dba8a613b415e",
    "05_CYCLE_NAVIGATOR/weekly/2026/W48/CYCLE_NAVIGATOR_V2_EDGE_FREEZE.json": "1e3d05ef65ee7d4a2cd9a4d3956d1015728efae5a032c95a56742d65c1206876",
    "05_CYCLE_NAVIGATOR/weekly/2026/W49/CYCLE_NAVIGATOR_V2_EDGE_FREEZE.json": "ac1ad21e0f886ec488f3e586a4724d34c7235cf4f544183071c8a173ba8df3a7",
    "05_CYCLE_NAVIGATOR/public_scorecards/2026/W46/CN33_PUBLIC_SCORECARD.json": "34261c14df6f6a0a92d9a3fe8672ae443cd2d503804f78ee4793210bdf03be22",
    "05_CYCLE_NAVIGATOR/public_scorecards/2026/W47/CN34_PUBLIC_SCORECARD.json": "6290cc93a3bef7ca419a2273a2d52a3c48d2896d041f8ed092270154a5e589a7",
    "05_CYCLE_NAVIGATOR/public_scorecards/2026/W48/CN35_PUBLIC_SCORECARD.json": "69f04d37340a4d4b0d960a76f0549857780becea01bbe923fdd620675162b3aa",
    "04_MARKET_LEARNING/handlekompas/strategic/outcomes/2026/11/16/SC-20261116-976d10814106_14d.json": "3220ad854dffdefa7711eab016d2cd05abe69535431f9d0ca843dd33fb710063",
}


def protected_files() -> list[Path]:
    """Every scorecard, public scorecard and the history scoreboard, plus the artifacts this change labels."""
    cn = ROOT / "05_CYCLE_NAVIGATOR"
    files = set(cn.glob("weekly/*/*/CYCLE_NAVIGATOR_SCORECARD.json"))
    files |= set(cn.glob("weekly/*/*/CYCLE_NAVIGATOR_V2_EDGE_FREEZE.json"))
    files |= set(cn.glob("weekly/*/*/CYCLE_NAVIGATOR_INTERNAL_PRECISION_*"))
    files |= {p for p in (cn / "public_scorecards").rglob("*") if p.is_file()}
    files |= {p for p in (cn / "autonomous_calibration_v1").rglob("*") if p.is_file()}
    files |= {p for p in (cn / "range_baselines").rglob("*") if p.is_file()}
    files |= set((ROOT / "04_MARKET_LEARNING/handlekompas/strategic/outcomes").rglob("*.json"))
    files.add(cn / "site/history-scoreboard.json")
    return sorted(p for p in files if p.is_file())


class ValidatorOnRepositoryTests(unittest.TestCase):
    def test_red_first_window_w46_w49_flags_five_scorers_and_all_are_labelled(self):
        out = v.audit(ROOT, 4, until=(2026, 49))
        self.assertEqual(out["issues_audited"], ["2026-W46", "2026-W47", "2026-W48", "2026-W49"])
        by_id = {s["scorer_id"]: s for s in out["scorers"]}
        for sid in (v.STRATEGIC, v.V2_EDGE, v.BASELINE, v.COVERAGE):
            self.assertTrue(by_id[sid]["flagged"], sid)
        self.assertEqual(by_id[v.BASELINE]["required_since"], "2026-W46")
        self.assertEqual(by_id[v.STRATEGIC]["evidence"]["frozen_21_30d_inputs"], ["NO_EDGE/NO_EDGE/NO_EDGE/NO_EDGE"])
        self.assertIn(by_id[v.AUTOCAL_LOOP]["status"], {"LABELLED", "STALE_LABEL"})
        self.assertEqual(out["unlabelled"], [], json.dumps(out, indent=1, default=str))
        self.assertEqual(out["status"], "PASS")

    def test_current_window_has_no_unlabelled_scorer(self):
        out = v.audit(ROOT, 4)
        self.assertEqual(out["unlabelled"], [], json.dumps(out, indent=1, default=str))

    def test_w45_issued_by_the_api_is_not_identical_to_the_baseline(self):
        out = v.audit(ROOT, 4, until=(2026, 45))
        by_id = {s["scorer_id"]: s for s in out["scorers"]}
        self.assertFalse(by_id[v.BASELINE]["flagged"])
        self.assertFalse(by_id[v.STRATEGIC]["flagged"])

    def test_register_names_every_flagged_scorer_with_route_and_source(self):
        reg = json.loads((ROOT / v.REGISTER_PATH).read_text())
        self.assertEqual(reg["contract"], v.REGISTER_CONTRACT)
        self.assertEqual(sorted(reg["scorers"]), sorted(ALL_FIVE))
        for sid, entry in reg["scorers"].items():
            self.assertEqual(entry["label"], v.REQUIRED_LABEL[sid], sid)
            self.assertFalse(entry["score_or_forecast_change"], sid)
        self.assertEqual(reg["scorers"][v.BASELINE]["identical_since_iso_week"], "2026-W46")

    def test_validator_fails_when_the_register_is_missing(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            for rel in ("05_CYCLE_NAVIGATOR/weekly/2026", "05_CYCLE_NAVIGATOR/range_baselines",
                        "05_CYCLE_NAVIGATOR/autonomous_calibration_v1", "04_MARKET_LEARNING/handlekompas/strategic/anchors"):
                shutil.copytree(ROOT / rel, tmp / rel)
            shutil.copy(ROOT / "05_CYCLE_NAVIGATOR/LATEST_CYCLE_NAVIGATOR_POINTER.json", tmp / "05_CYCLE_NAVIGATOR/LATEST_CYCLE_NAVIGATOR_POINTER.json")
            out = v.audit(tmp, 4, until=(2026, 49))
            self.assertEqual(out["status"], "FAIL")
            self.assertTrue({v.STRATEGIC, v.V2_EDGE, v.BASELINE, v.COVERAGE} <= set(out["unlabelled"]))
            for s in out["scorers"]:
                if s["flagged"]:
                    self.assertIn("REGISTER_LABEL_MISSING_OR_WRONG", s["problems"])


class ValidatorSyntheticTests(unittest.TestCase):
    def fixture(self, root: Path, *, eligible_week=None, distinct_band_week=None, direction_week=None):
        put(root, "05_CYCLE_NAVIGATOR/LATEST_CYCLE_NAVIGATOR_POINTER.json", {"iso_year": 2026, "iso_week": 4})
        for w in range(1, 5):
            wd = f"05_CYCLE_NAVIGATOR/weekly/2026/W{w:02d}"
            put(root, f"{wd}/CYCLE_NAVIGATOR_MACHINE_PACKAGE.json", {"issue_number": w})
            claims = [{"declared_state": "ABSTAIN"}, {"declared_state": "ELIGIBLE" if w == eligible_week else "ABSTAIN"}]
            put(root, f"{wd}/CYCLE_NAVIGATOR_V2_EDGE_FREEZE.json", {"claims": claims})
            low = 100.0 + w + (1 if w == distinct_band_week else 0)
            put(root, f"{wd}/CYCLE_NAVIGATOR_FORECAST_FREEZE.json",
                {"btc_range_low": low, "btc_range_high": 120.0, "eth_range_low": 10.0, "eth_range_high": 12.0})
            put(root, f"05_CYCLE_NAVIGATOR/range_baselines/forecasts/2026/W{w:02d}.json",
                {"assets": {"BTC": {"low": 100.0 + w + 0.001, "high": 119.996}, "ETH": {"low": 10.0, "high": 12.0}}})
            d = "DOWN" if w == direction_week else "NO_EDGE"
            put(root, f"04_MARKET_LEARNING/handlekompas/strategic/anchors/2026/01/0{w}/SC-{w}.json", {
                "anchor_id": f"SC-{w}",
                "source_bindings": {"cycle_navigator": {"path": f"{wd}/CYCLE_NAVIGATOR_MACHINE_PACKAGE.json"}},
                "strategic_21_30d": {"direction": d, "btc_direction": d, "eth_direction": d, "ethbtc_direction": d},
            })

    def run_audit(self, **kw):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            self.fixture(root, **kw)
            return {s["scorer_id"]: s for s in v.audit(root, 4)["scorers"]}

    def test_constant_and_identical_inputs_are_flagged(self):
        got = self.run_audit()
        self.assertTrue(got[v.V2_EDGE]["flagged"])
        self.assertTrue(got[v.BASELINE]["flagged"])
        self.assertEqual(got[v.BASELINE]["required_since"], "2026-W01")
        self.assertTrue(got[v.STRATEGIC]["flagged"])
        self.assertEqual(got[v.STRATEGIC]["status"], "UNLABELLED")  # synthetic tree has no register

    def test_one_eligible_claim_unflags_the_edge_freeze(self):
        self.assertFalse(self.run_audit(eligible_week=3)[v.V2_EDGE]["flagged"])

    def test_one_distinct_band_unflags_the_baseline_comparison(self):
        self.assertFalse(self.run_audit(distinct_band_week=2)[v.BASELINE]["flagged"])

    def test_one_distinct_direction_unflags_the_strategic_outcomes(self):
        self.assertFalse(self.run_audit(direction_week=4)[v.STRATEGIC]["flagged"])

    def test_constant_non_abstaining_input_needs_a_different_label(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            self.fixture(root)
            for p in (root / "04_MARKET_LEARNING/handlekompas/strategic/anchors").rglob("SC-*.json"):
                a = json.loads(p.read_text())
                a["strategic_21_30d"] = {k: "DOWN" for k in ("direction", "btc_direction", "eth_direction", "ethbtc_direction")}
                p.write_text(json.dumps(a))
            s = {x["scorer_id"]: x for x in v.audit(root, 4)["scorers"]}[v.STRATEGIC]
            self.assertTrue(s["flagged"])
            self.assertEqual(s["required_label"], "CONSTANT_FORECAST_INPUT")
            self.assertEqual(s["status"], "UNLABELLED")


class StrategicOutcomeLabelTests(unittest.TestCase):
    def setUp(self):
        self.mod = importlib.import_module("scripts.learning.strategic_compass_outcomes")

    def anchor(self, root: Path, method: str | None, *, path="05_CYCLE_NAVIGATOR/weekly/2026/W47/CYCLE_NAVIGATOR_MACHINE_PACKAGE.json"):
        if method is not None:
            put(root, "05_CYCLE_NAVIGATOR/weekly/2026/W47/CYCLE_NAVIGATOR_SOURCE_MANIFEST.json", {"issuer_method": method})
        return {
            "anchor_id": "SC-20261116-test", "issued_at_utc": "2026-11-16T08:35:53Z",
            "scoring_contract": "STRATEGIC_COMPASS_SCORING_v1_1",
            "market_reference": {"btc_usdt": 100.0, "eth_usdt": 10.0, "ethbtc": 0.1},
            "source_bindings": {"cycle_navigator": {"path": path}},
            "strategic_21_30d": {"direction": "NO_EDGE", "btc_direction": "NO_EDGE", "eth_direction": "NO_EDGE", "ethbtc_direction": "NO_EDGE"},
            "cycle_4_8w": {"direction": "UNAVAILABLE"},
        }

    def label(self, root, anchor, lane="21_30d"):
        acc = self.mod.asset_direction_scores(anchor[{"21_30d": "strategic_21_30d", "4_8w": "cycle_4_8w"}[lane]], lane, -1.0, -2.0, 0.5)
        return self.mod.abstention_label(root, anchor, lane, acc)

    def test_offline_issuer_abstention_is_labelled_constant_rule(self):
        with tempfile.TemporaryDirectory() as d:
            got = self.label(Path(d), self.anchor(Path(d), OFFLINE))
            self.assertEqual(got["label"], "ABSTAIN_BY_CONSTANT_ISSUER_RULE")
            self.assertEqual(got["cn_issuer_method"], OFFLINE)

    def test_api_issued_abstention_is_not_labelled(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertIsNone(self.label(Path(d), self.anchor(Path(d), None)))

    def test_scored_direction_is_not_labelled(self):
        with tempfile.TemporaryDirectory() as d:
            a = self.anchor(Path(d), OFFLINE)
            a["strategic_21_30d"]["btc_direction"] = "DOWN"
            self.assertIsNone(self.label(Path(d), a))

    def test_4_8w_lane_is_not_labelled(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertIsNone(self.label(Path(d), self.anchor(Path(d), OFFLINE), lane="4_8w"))

    def test_escaping_binding_path_is_not_followed(self):
        with tempfile.TemporaryDirectory() as d:
            a = self.anchor(Path(d), OFFLINE, path="../outside/CYCLE_NAVIGATOR_MACHINE_PACKAGE.json")
            self.assertIsNone(self.label(Path(d), a))

    def test_matured_outcome_carries_the_label_and_keeps_its_score(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            anchor = self.anchor(root, OFFLINE)
            ap = put(root, "04_MARKET_LEARNING/handlekompas/strategic/anchors/2026/11/16/SC-20261116-test.json", anchor)
            hourly = root / "03_DAILY_CAPTURE_LOGS/hourly/2026/11"
            hourly.mkdir(parents=True)
            for day in range(16, 24):
                with (hourly / f"2026-11-{day}.csv").open("w", newline="") as f:
                    w = csv.writer(f)
                    w.writerow(["timestamp_utc", "btc_close", "eth_close", "ethbtc_close"])
                    for h in range(24):
                        w.writerow([f"2026-11-{day}T{h:02d}:00:00Z", 90.0, 9.0, 0.1])
            from datetime import datetime, timezone
            res = self.mod.mature(root, ap, "21_30d", "7d", 7, datetime(2026, 11, 24, tzinfo=timezone.utc))
            self.assertEqual(res["status"], "MATURED")
            out = json.loads((root / res["path"]).read_text())
            self.assertEqual(out["abstention_label"]["label"], "ABSTAIN_BY_CONSTANT_ISSUER_RULE")
            self.assertEqual({k: x["result"] for k, x in out["direction_accuracy"].items()},
                             {"btc": "ABSTAINED", "eth": "ABSTAINED", "ethbtc": "ABSTAINED"})
            body = dict(out)
            digest = body.pop("outcome_sha256")
            self.assertEqual(digest, hashlib.sha256(self.mod.canon(body)).hexdigest())


class EdgeFreezeLabelTests(unittest.TestCase):
    def test_all_abstain_week_is_marked(self):
        mod = importlib.import_module("scripts.cycle_navigator.build_v2_edge_forecast_freeze")
        got = mod.week_claim_label([{"declared_state": "ABSTAIN"}] * 10)
        self.assertEqual(got["label"], "ALL_ABSTAIN_NO_SCORABLE_CLAIM")
        self.assertEqual((got["eligible_claims"], got["abstained_claims"]), (0, 10))
        mixed = mod.week_claim_label([{"declared_state": "ABSTAIN"}, {"declared_state": "ELIGIBLE"}])
        self.assertEqual(mixed["label"], "HAS_ELIGIBLE_CLAIM")

    def test_built_bundle_carries_the_week_label(self):
        from tests.cycle_navigator.test_v2_edge_forecast_freeze import NOW, fixture
        mod = importlib.import_module("scripts.cycle_navigator.build_v2_edge_forecast_freeze")
        with tempfile.TemporaryDirectory() as d:
            fixture(Path(d), risk="ELEVATED")
            bundle, _ = mod.build(Path(d), NOW)
            self.assertEqual(bundle["week_claim_label"]["label"], "ALL_ABSTAIN_NO_SCORABLE_CLAIM")
            fixture(Path(d), risk="NORMAL")
            bundle, _ = mod.build(Path(d), NOW)
            self.assertEqual(bundle["week_claim_label"]["label"], "HAS_ELIGIBLE_CLAIM")


class BaselineComparisonLabelTests(unittest.TestCase):
    def test_repository_rows_since_w46_are_degenerate_identical(self):
        mod = importlib.import_module("scripts.api_agent.build_weekly_calibration_context")
        out = mod.load_deterministic_range_learning(ROOT, 2026, 48, 0)
        status = {r["target_iso_week"]: r["cn_comparison_status"] for r in out["recent_scores"] if r["target_iso_year"] == 2026}
        self.assertEqual([status[w] for w in (46, 47, 48)], ["DEGENERATE_IDENTICAL"] * 3)
        self.assertEqual(status[45], "DISTINCT")
        self.assertTrue(any("DEGENERATE_IDENTICAL" in rule for rule in out["rules"]))

    def test_master_monday_strategic_rows_carry_the_abstention_label_when_present(self):
        from datetime import datetime, timezone
        mod = importlib.import_module("scripts.api_agent.build_weekly_calibration_context")
        base = {"contract": "STRATEGIC_COMPASS_OUTCOME_v1", "anchor_id": "SC-x", "lane": "21_30d", "checkpoint": "7d",
                "target_at_utc": "2026-11-23T08:35:53Z", "direction_accuracy": {}}
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            put(root, "04_MARKET_LEARNING/handlekompas/strategic/outcomes/2026/11/16/SC-x_7d.json",
                {**base, "abstention_label": {"label": "ABSTAIN_BY_CONSTANT_ISSUER_RULE"}})
            put(root, "04_MARKET_LEARNING/handlekompas/strategic/outcomes/2026/11/16/SC-y_7d.json", {**base, "anchor_id": "SC-y"})
            out = mod.load_compass_learning(root, datetime(2026, 11, 16, tzinfo=timezone.utc), datetime(2026, 11, 30, tzinfo=timezone.utc))
            rows = {r["anchor_id"]: r for r in out["strategic_outcomes"]}
            self.assertEqual(rows["SC-x"]["abstention_label"]["label"], "ABSTAIN_BY_CONSTANT_ISSUER_RULE")
            self.assertNotIn("abstention_label", rows["SC-y"])

    def test_missing_cn_freeze_is_unavailable_not_identical(self):
        mod = importlib.import_module("scripts.api_agent.build_weekly_calibration_context")
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(mod.cn_weekly_range_comparison(Path(d), 2026, 48), "UNAVAILABLE")


class CalibrationLoopArchiveTests(unittest.TestCase):
    def test_marker_on_main_reads_archived_inert(self):
        mod = importlib.import_module("scripts.research.cycle_navigator_calibration_controller")
        got = mod.archive_status(ROOT / v.AUTOCAL)
        self.assertEqual(got["status"], "ARCHIVED_INERT")

    def test_persist_stamps_archived_state_and_keeps_data(self):
        mod = importlib.import_module("scripts.research.cycle_navigator_calibration_controller")
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            saved = (mod.BASE, mod.STATE_PATH, mod.ACTION_LEDGER, mod.ACTION_DIR)
            mod.BASE, mod.STATE_PATH, mod.ACTION_LEDGER, mod.ACTION_DIR = base, base / "STATE.json", base / "ACTION_LEDGER.csv", base / "research_actions"
            try:
                policy = json.loads((ROOT / v.AUTOCAL / "POLICY.json").read_text())
                decision = mod.evaluate_rows(policy, [])
                mod._persist(decision)
                self.assertEqual(json.loads((base / "STATE.json").read_text())["status"], "ACTIVE")
                shutil.copy(ROOT / v.AUTOCAL / "ARCHIVED.json", base / "ARCHIVED.json")
                mod._persist(decision)
                state = json.loads((base / "STATE.json").read_text())
                self.assertEqual(state["status"], "ARCHIVED_INERT")
                self.assertEqual(state["archive_marker"], "05_CYCLE_NAVIGATOR/autonomous_calibration_v1/ARCHIVED.json")
                self.assertEqual(state["eligible_verified_row_n"], decision["eligible_verified_row_n"])
            finally:
                mod.BASE, mod.STATE_PATH, mod.ACTION_LEDGER, mod.ACTION_DIR = saved

    def test_malformed_marker_is_not_archived(self):
        mod = importlib.import_module("scripts.research.cycle_navigator_calibration_controller")
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "ARCHIVED.json").write_text('{"status": "ACTIVE"}')
            self.assertIsNone(mod.archive_status(Path(d)))
            (Path(d) / "ARCHIVED.json").write_text("not json")
            self.assertIsNone(mod.archive_status(Path(d)))


class CoverageLabelTests(unittest.TestCase):
    def test_box_shows_scored_coverage_next_to_accounted(self):
        mod = importlib.import_module("scripts.cycle_navigator.build_internal_precision")
        card = json.loads((ROOT / "05_CYCLE_NAVIGATOR/weekly/2026/W49/CYCLE_NAVIGATOR_INTERNAL_PRECISION_SCORECARD.json").read_text())
        box = mod.build_box(card, {}, {"status": "UNAVAILABLE"}, 0)
        line = box.splitlines()[1]
        self.assertIn("Accounted 12/12 (100%)", line)
        self.assertIn("Scored 2/12 (16.7%)", line)
        self.assertNotIn("Mature coverage 12/12", line)
        self.assertLessEqual(len(box.splitlines()), 9)


class HistoricalBytesTests(unittest.TestCase):
    def test_pinned_historical_artifacts_are_byte_identical(self):
        for rel, digest in PINNED_SHA256.items():
            self.assertEqual(sha(ROOT / rel), digest, rel)

    def test_validator_and_label_functions_write_no_byte(self):
        files = protected_files()
        self.assertGreater(len(files), 50)
        before = {p: sha(p) for p in files}
        v.audit(ROOT, 4)
        v.audit(ROOT, 4, until=(2026, 49))
        importlib.import_module("scripts.api_agent.build_weekly_calibration_context").load_deterministic_range_learning(ROOT, 2026, 49, 0)
        importlib.import_module("scripts.research.cycle_navigator_calibration_controller").archive_status(ROOT / v.AUTOCAL)
        after = {p: sha(p) for p in protected_files()}
        self.assertEqual(before, after)


if __name__ == "__main__":
    unittest.main()

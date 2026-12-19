"""Owner receipt and clock counterexamples. No network or provider mocks."""

import datetime as dt
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts/research"))
import shared_row_tournament_weekly as weekly

from tests.research.test_shared_row_outcome_receipt_gate import fixture, signed

NOW = dt.datetime(2026, 11, 3, tzinfo=dt.UTC)


def sample():
    r, d = fixture()
    r["candidate_decisions"] = json.dumps(
        {
            "C01_ETHBTC": True,
            "C02_BREADTH": False,
            "C03_BTCD": True,
            "C04_ETHBTC_BREADTH": False,
            "C05_ETHBTC_BTCD": True,
            "C06_BREADTH_BTCD": False,
            "C07_SIMPLE_3": False,
        }
    )
    return r, d


class TestPairing(unittest.TestCase):
    def test_marker_is_not_a_label(self):
        r, _ = sample()
        pair = {
            "event_id": r["event_id"],
            "outcome_24h": "1",
            "matured_7d_utc": "forged",
        }
        self.assertEqual(
            weekly.resolved_pairs([r], [pair]), {"24h": 1, "72h": 0, "7d": 0}
        )

    def test_wrong_and_pending(self):
        r, d = sample()
        out = weekly.component_effects([r], [d], NOW)
        self.assertEqual(
            out["24h"]["disjoint"]["C05_ETHBTC_BTCD"], {"avoided_fp": 0, "added_fn": 1}
        )
        self.assertEqual(out["7d"]["pending"], 1)
        self.assertEqual(out["7d"]["disjoint_n"], 0)

    def test_order_and_overlapping_inclusive_bars(self):
        r, d = sample()
        other = dict(r, event_id="zz")
        other["candidate_decisions"] = json.dumps(
            dict.fromkeys(json.loads(r["candidate_decisions"]), True)
        )
        receipt = signed(dict(d, event_id="zz"))
        a = weekly.component_effects([other, r], [receipt, d], NOW)["24h"]
        self.assertEqual(a["observed"], 2)
        self.assertEqual(a["disjoint_n"], 1)
        self.assertEqual(a["disjoint"]["C05_ETHBTC_BTCD"]["added_fn"], 1)
        self.assertEqual(
            a, weekly.component_effects([r, other], [d, receipt], NOW)["24h"]
        )

    def test_reject_future_forged_and_missing_receipts(self):
        r, d = sample()
        for details in (
            [],
            [d, d],
            [dict(d, ethbtc_end=999)],
            [signed(dict(d, matured_at_utc="2026-11-04T00:00:00Z"))],
        ):
            with self.assertRaises(ValueError):
                weekly.component_effects([r], details, NOW)
        with self.assertRaises(ValueError):
            weekly.component_effects([r, r], [d], NOW)
        for v in (1, True, "false"):
            decisions = json.loads(r["candidate_decisions"])
            decisions["C07_SIMPLE_3"] = v
            with self.assertRaises(ValueError):
                weekly.component_effects(
                    [dict(r, candidate_decisions=json.dumps(decisions))], [d], NOW
                )


class TestReadback(unittest.TestCase):
    def setUp(self):
        import tempfile

        from research.pullback_forensics import sensor_observations as obs

        self.o = obs
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.archive = {
            "status": "INVENTORY_ONLY",
            "source_gate_open": False,
            "registered": {
                sid: {
                    "forward_enabled": False,
                    "shape": "RECOVERY_REQUIRED",
                    "missing": 0,
                }
                for sid in obs.FAMILIES
            },
        }
        self.cn = {
            "status": "NO_COMPLETE_PAIR",
            "census": {"DESCRIPTIVE_SOURCE_DRIFT": 1},
            "all": {"eligible": 14, "paired": {"rows": 0}},
        }
        self.report = {
            "contract": "SHARED_ROW_TOURNAMENT_WEEKLY_v1",
            "iso_year": 2026,
            "iso_week": 45,
            "generated_at_utc": "2026-11-02T13:00:00Z",
            "canonical_effect": False,
            "decision_quality_not_proven": True,
            "authority": "RESEARCH_ONLY_NON_CANONICAL",
            "status": "EVALUATING",
            "endpoint_clock": "FIRST_SETTLED_HOURLY_CLOSE_V1",
            "binary_outcome_semantics": weekly.TARGET_OUTCOME,
            "consumer_integrity_filter": {
                "raw_rows": 1,
                "raw_divergences": 3,
                "excluded": {"outcome_receipt": 0},
            },
            "eligible_rows_total": 1,
            "divergences_total": 3,
            "dependence_census": {
                "eligible_row_n": 1,
                "statistical_independence_verified": False,
                "fixed_28d_calendar_block_n": 1,
                "calendar_blocks": [{"observed_row_n": 1, "block_index": 0}],
            },
            "candidate_performance": {
                "C07_SIMPLE_3": {
                    h: {
                        "n": int(h == "24h"),
                        "fn": int(h == "24h"),
                        "fp": 0,
                        "tn": 0,
                        "tp": 0,
                    }
                    for h in weekly.outcome_gate.HORIZONS
                }
            },
        }
        r, d = sample()
        self.report["component_vetoes"] = {
            "status": "DESCRIPTIVE_ONLY",
            "candidate": "C07_SIMPLE_3",
            "unit": "ADMITTED_PARENT_NOT_PAIRWISE_COPIES",
            "horizons": weekly.component_effects([r], [d], NOW),
        }
        self.write()

    def write(self):
        folder = self.root / self.o.WEEKLY
        folder.mkdir(parents=True, exist_ok=True)
        for name in ("LATEST.json", "SHARED_ROW_TOURNAMENT_WEEKLY_2026-W45.json"):
            (folder / name).write_text(json.dumps(self.report))

    def test_isolation_and_no_legacy_upgrade(self):
        results = self.o.observe(self.root, NOW, self.archive, self.cn)
        self.assertEqual(len(results), 8)
        self.assertEqual(
            results["SHARED_ROW_MODEL_TOURNAMENT_V1"]["ethbtc_only"]["24h"]["disjoint"],
            1,
        )
        self.assertEqual(results["CYCLE_NAVIGATOR_RESEARCH_FAMILY"]["drift_weeks"], 1)
        self.assertEqual(
            sum(r["status"] == "UNKNOWN_RECHECK_OWNER" for r in results.values()), 6
        )
        self.archive["registered"]["SHARED_ROW_MODEL_TOURNAMENT_V1"][
            "forward_enabled"
        ] = True
        self.assertEqual(
            self.o.observe(self.root, NOW, self.archive, self.cn)[
                "SHARED_ROW_MODEL_TOURNAMENT_V1"
            ],
            {"status": "UNKNOWN_RECHECK_OWNER"},
        )

    def test_twin_stale_future_and_duplicate(self):
        for delta in (-2, 11):
            with self.assertRaises(ValueError):
                self.o.tournament(self.root, NOW + dt.timedelta(days=delta))
        (self.root / self.o.WEEKLY / "LATEST.json").write_text(
            json.dumps(self.report) + " "
        )
        with self.assertRaises(ValueError):
            self.o.tournament(self.root, NOW)
        (self.root / self.o.WEEKLY / "LATEST.json").write_text('{"k":true,"k":false}')
        with self.assertRaises(ValueError):
            self.o.tournament(self.root, NOW)

    def test_denominators_and_authority(self):
        import copy

        original = copy.deepcopy(self.report)
        for path, value in [
            ("eligible_rows_total", True),
            ("decision_quality_not_proven", False),
            ("consumer_integrity_filter.excluded.outcome_receipt", 1),
            ("component_vetoes.horizons.24h.disjoint_n", 2),
            ("component_vetoes.horizons.24h.pending", 1),
            ("component_vetoes.horizons.24h.clock_quarantined", 1),
            ("endpoint_clock", "bar open"),
            ("candidate_performance.C07_SIMPLE_3.24h.fn", 0),
            ("dependence_census.calendar_blocks", []),
        ]:
            self.report = copy.deepcopy(original)
            target = self.report
            *fields, final = path.split(".")
            for f in fields:
                target = target[f]
            target[final] = value
            self.write()
            with self.assertRaises(ValueError):
                self.o.tournament(self.root, NOW)

    def test_historical_source_drift(self):
        for p in self.o.PINS:
            dst = self.root / p
            dst.parent.mkdir(exist_ok=True, parents=True)
            dst.write_bytes((ROOT / p).read_bytes())
            self.o.packet(self.root, p)
            dst.write_bytes(dst.read_bytes() + b" ")
            with self.assertRaises(ValueError):
                self.o.packet(self.root, p)

    def test_prior_owner_format_never_leaks_bad_labels(self):
        self.report.pop("component_vetoes")
        self.report.pop("endpoint_clock")
        self.write()
        result = self.o.tournament(self.root, NOW)
        self.assertEqual(result["status"], "PRE_CLOCK_FIX_UNVERIFIED")
        self.assertNotIn("ethbtc_only", result)


class TestCutoff(unittest.TestCase):
    def test_receipt_must_be_known_at_report_time(self):
        from tests.research.test_shared_row_consumer_integrity import (
            row,
            runtime,
            verifier,
        )

        r, d = fixture()
        parent = {**row(r["event_id"], r["observation_timestamp_utc"]), **r}
        parent["provenance_hash"] = weekly.evidence.frozen_provenance_hash(parent)
        clock = weekly.outcome_gate.stamp(d["matured_at_utc"])

        def admitted(at):
            return weekly.filter_consumer_rows(
                [parent], [], runtime(), verifier, [d], as_of=at
            )

        self.assertEqual(len(admitted(clock)[0]), 1)
        self.assertEqual(
            admitted(clock - dt.timedelta(seconds=1))[2]["outcome_receipt"], 1
        )
        self.assertEqual(
            admitted(clock - dt.timedelta(days=2))[2]["pre_floor_or_timestamp"], 1
        )


class TestBarClock(unittest.TestCase):
    def test_exact_and_fractional_target_and_batch_delay(self):
        from shared_row_outcome_owner import select_end

        hour = dt.timedelta(hours=1)
        batch = NOW + 2 * hour
        records = {t: {"ts": t, "available": batch} for t in (NOW - hour, NOW)}
        self.assertIs(select_end(records, NOW, batch), records[NOW - hour])
        self.assertIs(select_end(records, NOW + dt.timedelta(seconds=1), batch), records[NOW])
        self.assertIsNone(select_end(records, NOW, batch - dt.timedelta(seconds=1)))
        del records[NOW - hour]
        self.assertIsNone(select_end(records, NOW, batch))

    def test_mixed_clocks_preserve_source_and_correct_horizon(self):
        import hashlib
        from tests.research.test_shared_row_consumer_integrity import (
            row, divergence, runtime, verifier,
        )

        r, d = fixture()
        late = signed(dict(d, selected_end_timestamp_utc="2026-11-02T10:00:00Z",
                           sample_count=26))
        good = signed(dict(d, horizon="72h", target_timestamp_utc="2026-11-04T10:00:00Z",
                           selected_end_timestamp_utc="2026-11-04T09:00:00Z",
                           matured_at_utc="2026-11-04T13:00:00Z", sample_count=73))
        key = r["event_id"]
        parent = {**row(key, r["observation_timestamp_utc"]), **r}
        for field in ("outcome", "mae", "mfe"):
            parent[f"{field}_72h"] = parent[f"{field}_24h"]
        parent["provenance_hash"] = weekly.evidence.frozen_provenance_hash(parent)
        pair = {**divergence(key, ""), **parent, "matured_24h_utc": "forged"}
        pair["provenance_hash"] = hashlib.sha256(
            (parent["provenance_hash"] + pair["divergence_id"]).encode()
        ).hexdigest()
        now = NOW + dt.timedelta(days=3)
        receipts = [late, good]
        gate = weekly.outcome_gate
        with self.assertRaises(gate.LateClose):
            gate.verify_row_outcomes(parent, gate.detail_index(receipts))
        before = json.dumps([parent, pair, receipts])
        rows, pairs, errors = weekly.filter_consumer_rows(
            [parent], [pair], runtime(), verifier, receipts, as_of=now
        )
        self.assertFalse(any(errors.values()), errors)
        self.assertEqual(pairs[0]["matured_24h_utc"], "")
        self.assertEqual(weekly.resolved_pairs(rows, pairs), {"24h": 0, "72h": 1, "7d": 0})
        for item in (rows[0], pairs[0]):
            for field in ("outcome", "mae", "mfe"):
                self.assertEqual(item[f"{field}_24h"], "")
                self.assertEqual(item[f"{field}_72h"], parent[f"{field}_72h"])
        results = weekly.component_effects([parent], receipts, now)
        for h, expected in (("24h", (0, 1, 0)), ("72h", (1, 0, 0)), ("7d", (0, 0, 1))):
            self.assertEqual(tuple(results[h][k] for k in ("observed", "clock_quarantined", "pending")),
                             expected)
        self.assertEqual(before, json.dumps([parent, pair, receipts]))
        with self.assertRaisesRegex(ValueError, "direction differs"):
            gate.verify_row_outcomes(dict(parent, outcome_24h="0"),
                                     gate.detail_index(receipts), quarantine_late=True)

"""Clock and source counterexamples for the optional daily observations."""
import datetime as dt
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from research.pullback_forensics import sensor_observations as obs
from tests.research.test_shared_row_outcome_receipt_gate import fixture, signed

ROOT = Path(__file__).resolve().parents[2]
NOW = dt.datetime(2026, 11, 3, tzinfo=dt.UTC)


class TestClock(unittest.TestCase):
    def test_exact_hour_and_one_bar_late(self):
        r, d = fixture()
        before = json.dumps([r, d])
        x = obs.endpoint_census([r], [d], NOW)
        self.assertEqual(x["24h"]["one_bar_late"], 1)
        self.assertEqual(x["72h"]["not_due"], 1)
        self.assertEqual(x["7d"]["not_due"], 1)
        self.assertEqual(before, json.dumps([r, d]))
        good = signed(dict(d, selected_end_timestamp_utc="2026-11-02T09:00:00Z", sample_count=25))
        self.assertEqual(obs.endpoint_census([r], [good], NOW)["24h"]["close_aligned"], 1)

    def test_fractional_target_and_maturity(self):
        r, d = fixture()
        for item in (r, d):
            item["information_cutoff_utc"] = item["observation_timestamp_utc"] = "2026-11-01T10:00:01Z"
        d["target_timestamp_utc"] = "2026-11-02T10:00:01Z"
        signed(d)
        at = obs.gate.stamp(d["matured_at_utc"])
        self.assertEqual(obs.endpoint_census([r], [d], at)["24h"]["close_aligned"], 1)
        with self.assertRaises(ValueError):
            obs.endpoint_census([r], [d], at - dt.timedelta(seconds=1))
        for field in ("mae_24h", "mfe_24h", "outcome_24h"):
            r[field] = ""
        self.assertEqual(obs.endpoint_census([r], [], at)["24h"]["due_without_receipt"], 1)
        self.assertEqual(obs.endpoint_census([r], [], at - dt.timedelta(seconds=1))["24h"]["not_due"], 1)

    def test_invalid_is_never_an_aligned_observation(self):
        r, d = fixture()
        for rows, details in (
            ([], []), ([r], []), ([r, r], [d]), ([r], [d, d]),
            ([r], [dict(d, ethbtc_end=999)]),
            ([r], [d, signed(dict(d, event_id="ghost"))]),
            ([r], [signed(dict(d, selected_end_timestamp_utc="2026-11-02T08:00:00Z"))]),
            ([r], [signed(dict(d, row_source_commit="5" * 40))]),
        ):
            with self.assertRaises(ValueError):
                obs.endpoint_census(rows, details, NOW)

    def test_duplicate_and_extra_fields(self):
        for raw in (b"a,a\n1,2", b"a,b\n1,2,3", b"a,b\n1"):
            with self.assertRaises(ValueError):
                list(obs.table(raw))


class TestCoverage(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def test_isolation_and_no_legacy_upgrade(self):
        archive = {"status": "INVENTORY_ONLY", "source_gate_open": False,
                   "registered": {sid: {"forward_enabled": False, "shape": "RECOVERY_REQUIRED",
                                       "missing": 0} for sid in obs.FAMILIES}}
        cn = {"status": "NO_COMPLETE_PAIR", "census": {"DESCRIPTIVE_SOURCE_DRIFT": 1},
              "all": {"eligible": 14, "paired": {"rows": 0}}}
        results = obs.observe(self.root, NOW, archive, cn)
        self.assertEqual(len(results), 8)
        key = "CYCLE_NAVIGATOR_RESEARCH_FAMILY"
        self.assertEqual(results[key]["drift_weeks"], 1)
        self.assertEqual(sum(r["status"] == "UNKNOWN_RECHECK_OWNER" for r in results.values()), 7)
        archive["registered"][key]["forward_enabled"] = True
        self.assertEqual(obs.observe(self.root, NOW, archive, cn)[key], {"status": "UNKNOWN_RECHECK_OWNER"})

    def test_historical_source_drift(self):
        for p in obs.PINS:
            dst = self.root / p
            dst.parent.mkdir(exist_ok=True, parents=True)
            dst.write_bytes((ROOT / p).read_bytes())
            obs.packet(self.root, p)
            dst.write_bytes(dst.read_bytes() + b" ")
            with self.assertRaises(ValueError):
                obs.packet(self.root, p)

    def test_breadth_old_membership_and_missing_or_changed_capture(self):
        folder = Path("03_DAILY_CAPTURE_LOGS/breadth_rich/2026/12/2026-12-19")
        dst = self.root / folder
        dst.mkdir(parents=True)
        for name in ("owner_snapshot.json", "receipt.json", "raw_source_payload.json"):
            shutil.copyfile(ROOT / folder / name, dst / name)
        baseline = {r["asset_id"] for r in obs.table(obs.packet(ROOT, obs.BREADTH)[0])
                    if r["universe_included"] == "YES"}
        at = dt.datetime(2026, 12, 19, 16, tzinfo=dt.UTC)
        days = obs.modern_breadth(self.root, at, baseline)
        self.assertEqual(len(days), 14)
        self.assertEqual(sum(d["status"] == "NO_CAPTURE" for d in days), 13)
        self.assertEqual(days[0]["status"], "PROXY_ONLY")
        self.assertEqual(days[0]["rotation_owner_status"], "DEGRADED")
        self.assertEqual(days[0]["overlap_with_july"], 65)
        for now in (at - dt.timedelta(hours=6), at):
            if now == at:
                with (dst / "raw_source_payload.json").open("ab") as f:
                    f.write(b" ")
            self.assertEqual(obs.modern_breadth(self.root, now, baseline)[0]["status"],
                             "UNKNOWN_RECHECK_OWNER")

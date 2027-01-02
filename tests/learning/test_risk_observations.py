"""Synthetic observations only. Never fetch live data in repository tests."""
import datetime as dt
import json
import os
import subprocess
import tempfile
import threading
import time
import unittest
from contextlib import chdir
from pathlib import Path
from unittest.mock import patch

from research.pullback_forensics import risk_observations as r

D = dt.datetime(2027, 1, 3, tzinfo=dt.UTC)
AT = D + dt.timedelta(hours=3)
LATER = AT + 9 * r.DAY
s = r.owner


def provider(step, first, count):
    return {"pair": "BTC/USD", "ohlc": [
        {"timestamp": str(first + i * step), "close": "100.00", "volume": "100.00000000"}
        for i in range(count)
    ]}


def git(*args, when=AT):
    subprocess.run(["git", *args], check=True, capture_output=True, env={
        **os.environ, "GIT_AUTHOR_DATE": when.isoformat(),
        "GIT_COMMITTER_DATE": when.isoformat(), "GIT_AUTHOR_NAME": "Fixture",
        "GIT_COMMITTER_NAME": "Fixture", "GIT_AUTHOR_EMAIL": "test@example.org",
        "GIT_COMMITTER_EMAIL": "test@example.org",
    })


class Risks(unittest.TestCase):
    def observe(self, at, receive=None):
        with patch.object(r, "registered"), patch.object(Path, "read_text", return_value=""), \
                patch.object(r, "clock", side_effect=[at, receive or at]), \
                patch.object(r, "fetch", side_effect=provider):
            return r.observe(at)

    def test_registration_closed(self):
        import hashlib
        example = r.TITLE + "\nfixture"
        with patch.object(r, "PIN", hashlib.sha256(example.encode()).hexdigest()):
            r.registered(example)
            with self.assertRaises(ValueError):
                r.registered("## cancelled " + example)
        for text in ("", r.TITLE, r.TITLE * 2, r.TITLE + "\nchanged"):
            with self.assertRaises(ValueError):
                r.registered(text)

    def test_no_backfill_or_offday_traffic(self):
        with patch.object(r, "registered"), patch.object(Path, "read_text", return_value=""), \
                patch.object(r, "fetch") as fetch:
            self.assertEqual(r.observe(D - dt.timedelta(minutes=15))["status"], "TOO_EARLY")
            self.assertEqual(r.observe(AT + r.DAY)["status"], "NOT_DUE")
            fetch.assert_not_called()

    def test_expired_collection(self):
        with self.assertRaises(ValueError):
            self.observe(AT, AT + dt.timedelta(minutes=5))

    def test_sunday_outputs_are_bounded_and_passive(self):
        row = self.observe(AT)
        self.assertEqual(row["status"], "PENDING")
        self.assertFalse(row["trading"] or row["promotion"])
        self.assertEqual(row["freeze"]["capital"]["stress_loss_t_bp"], 1000)
        self.assertNotIn("volume", json.dumps(row))
        self.assertLess(len(json.dumps(row, indent=2)), 1800)

    def test_provider_isolation(self):
        with patch.object(r, "registered"), patch.object(Path, "read_text", return_value=""), \
                patch.object(r, "clock", return_value=AT), \
                patch.object(r, "fetch", side_effect=OSError("sensitive")):
            self.assertEqual(s.guarded(r.observe, AT), {"status": "UNKNOWN", "error_class": "OSError"})

    def test_optional_io_cannot_hold_report(self):
        report = {"kept": True}
        event = threading.Event()
        with patch.object(r, "observe", side_effect=lambda now: event.wait(2)):
            try:
                start = time.monotonic()
                out = r.attach(report, AT, start - 59.95)
                self.assertLess(time.monotonic() - start, 1)
                self.assertTrue(out["kept"])
                self.assertEqual(out[r.FIELD]["error_class"], "TimeoutError")
                self.assertEqual(report, {"kept": True})
            finally:
                event.set()
        with patch.object(r, "observe") as observer:
            huge = {"text": "x"*98000}
            self.assertIs(r.attach(huge, AT, time.monotonic()), huge)
            self.assertEqual(r.attach(report, AT, time.monotonic()-61)[r.FIELD]["status"], "UNKNOWN")
            observer.assert_not_called()

    def test_bad_tapes(self):
        for key, value in (("close", "0"), ("close", "NaN"), ("volume", "-1"),
                           ("volume", "inf"), ("timestamp", "0"), ("timestamp", "99999999"),
                           ("close", True), ("volume", "0.000000001")):
            payload = provider(3600, 0, 721)
            payload["ohlc"][1][key] = value
            with self.subTest(key=key, val=value), patch.object(r, "fetch", return_value=payload):
                with self.assertRaises(ValueError):
                    r.bars(3600, 0, 721)
        for payload in (provider(3600, 0, 720), {**provider(3600, 0, 721), "pair": "ETH/USD"}):
            with patch.object(r, "fetch", return_value=payload), self.assertRaises(ValueError):
                r.bars(3600, 0, 721)

    def test_cross_resolution_drift(self):
        def changed(step, first, count):
            x = provider(step, first, count)
            if step == 3600:
                x["ohlc"][720]["close"] = "101.00"
            return x
        with patch.object(r, "fetch", side_effect=changed), self.assertRaises(ValueError):
            r.snapshot(D, True)

    def test_equal_28d_and_sma_boundary(self):
        p = [9900] * 171 + [10000] * 37
        v = [10**10] * 817
        frozen = r.commitment(D, p, v)
        self.assertEqual(frozen["capital"], {"stress_loss_b_bp": 2000, "stress_loss_t_bp": 1500})
        self.assertEqual(r.commitment(D, [10000]*200, v)["capital"]["stress_loss_b_bp"], 1000)
        self.assertEqual(r.commitment(D, p[:199]+[10001], v)["capital"]["stress_loss_t_bp"], 2000)
        p[-1] = 8000
        out = r.follow_up(D, p, v, frozen)
        self.assertEqual(out["capital"], {"worst_close_bp": -2000, "t_minus_b_net_bp": 509})
        self.assertEqual(out["execution"]["shortfall_72h"], {"10000": True, "100000": True})
        p[-1] = 13000
        self.assertEqual(r.follow_up(D, p, v, frozen)["capital"]["t_minus_b_net_bp"], -732)
        self.assertEqual(r.commitment(D, p, v), frozen)

    def test_missing_and_revised(self):
        p, v = [10000]*208, [1]*817
        frozen = r.commitment(D, p, v)
        for a,b in [(p[:-1], v), (p, v[:-1]), ([10001]+p[1:], v), (p,[2]+v[1:])]:
            with self.assertRaises(ValueError):
                r.follow_up(D, a, b, frozen)

    def test_capacity_units_and_last_hour(self):
        self.assertFalse(r.shortfall(100 * 10**8, 1000000)["10000"])
        self.assertTrue(r.shortfall(100 * 10**8 - 1, 1000000)["10000"])
        self.assertEqual(r.capacity([0] + [1]*72), 71)
        self.assertEqual(r.capacity([1]*72 + [0]), 71)
        self.assertEqual(r.capacity([1]*73), 72)
        with self.assertRaises(ValueError):
            r.capacity([1]*72)

    def test_git_lineage_and_late_seal(self):
        row = self.observe(AT)
        doc = {"scope": "rolling14", "contract": s.audit.rolling.CONTRACT,
               "generated_at_utc": s.iso(AT),
               s.FIELD: {"contract": s.CONTRACT, "status": "RESEARCH_ONLY",
                         "trading": False, "promotion": False, "fingerprints": {}, r.FIELD: row}}
        for phase in ["valid", "late", "missing", "same", "after"]:
            with tempfile.TemporaryDirectory() as td, chdir(td):
                git("init", "-b", "main")
                reg = Path(s.LIVE.REGISTRY)
                reg.parent.mkdir(parents=True)
                reg.write_text("fixture" if phase in ("valid", "late") else "missing")
                git("add", ".")
                git("commit", "-m", "parent", when=AT - r.DAY)
                if phase == "same":
                    reg.write_text("fixture")
                path = s.daily_path(D.date())
                path.parent.mkdir(parents=True)
                def save(data, when):
                    path.write_text(json.dumps(data))
                    git("add", ".")
                    git("commit", "-m", "fixture", when=when)
                save(doc, D + r.DAY if phase == "late" else AT + dt.timedelta(seconds=1))
                if phase == "after":
                    reg.write_text("fixture")
                    git("add", ".")
                    git("commit", "-m", "after", when=AT + r.DAY)
                if phase in ("missing", "same", "after"):
                    with patch.object(r, "registered", side_effect=lambda txt: r.require(txt == "fixture")):
                        with self.assertRaises(ValueError):
                            r.original(D, LATER)
                    continue
                if phase == "late":
                    with self.assertRaises(ValueError):
                        self.observe(LATER)
                    continue
                out = self.observe(LATER)
                self.assertEqual(out["status"], "DESCRIPTIVE_ONLY")
                self.assertEqual(len(out["source_blob"]), 40)
                self.assertFalse(out["promotion"] or out["trading"])
                save({}, AT + r.DAY)
                save(doc, AT + 2*r.DAY)
                with self.assertRaises(ValueError):
                    self.observe(LATER)

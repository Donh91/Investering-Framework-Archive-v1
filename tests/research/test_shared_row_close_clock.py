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


class TestBarClock(unittest.TestCase):
    def test_first_close_boundary_and_fractional_target(self):
        # Clock classification alone cannot authorize an otherwise invalid row.
        r, d = fixture()
        event = r["event_id"]
        stamp = weekly.outcome_gate.stamp
        def classify(target, selected):
            detail = dict(d, target_timestamp_utc=target, selected_end_timestamp_utc=selected)
            return weekly._shifted_horizons(event, {(event, "24h"): [detail]}, NOW)
        target = d["target_timestamp_utc"]
        self.assertEqual(classify(target, "2026-11-02T09:00:00Z"), set())
        self.assertEqual(classify(target, "2026-11-02T10:00:00Z"), {"24h"})
        self.assertEqual(classify("2026-11-02T10:00:01Z", "2026-11-02T10:00:00Z"), set())
        with self.assertRaises(ValueError):
            classify(target, "2026-11-02T08:00:00Z")
        with self.assertRaises(ValueError):
            classify(target, "2026-11-02T09:01:00Z")
        with self.assertRaises(ValueError):
            weekly._shifted_horizons(event, {(event, "24h"): [d]}, stamp(target))

    def test_quarantine_only_after_verifying_both_originals(self):
        import hashlib
        from tests.research.test_shared_row_consumer_integrity import (
            row, divergence, runtime, verifier,
        )

        r, d = fixture()
        key = r["event_id"]
        parent = {**row(key, r["observation_timestamp_utc"]), **r}
        parent["provenance_hash"] = weekly.evidence.frozen_provenance_hash(parent)
        pair = {**divergence(key, ""), **parent, "matured_24h_utc": "forged"}
        pair["provenance_hash"] = hashlib.sha256(
            (parent["provenance_hash"] + pair["divergence_id"]).encode()
        ).hexdigest()
        now = NOW + dt.timedelta(days=3)
        receipts = [d]
        gate = weekly.outcome_gate
        gate.verify_row_outcomes(parent, gate.detail_index(receipts))
        before = json.dumps([parent, pair, receipts])
        rows, pairs, errors = weekly.filter_consumer_rows(
            [parent], [pair], runtime(), verifier, receipts, as_of=now
        )
        self.assertEqual({k:v for k,v in errors.items() if v}, {"shifted_close_24h": 1})
        self.assertEqual(len(rows), 1)
        self.assertEqual(len(pairs), 1)
        self.assertEqual(pairs[0]["matured_24h_utc"], "")
        self.assertEqual(pairs[0]["matured_72h_utc"], "")
        self.assertEqual(pairs[0]["matured_7d_utc"], "")
        for item in (rows[0], pairs[0]):
            for field in ("outcome", "mae", "mfe"):
                self.assertEqual(item[f"{field}_24h"], "")
                self.assertEqual(item[f"{field}_72h"], "")
        premature = dt.datetime.fromisoformat(d["matured_at_utc"]) - dt.timedelta(seconds=1)
        early, early_pairs, errors = weekly.filter_consumer_rows(
            [parent], [pair], runtime(), verifier, receipts, as_of=premature
        )
        self.assertFalse(early or early_pairs)
        self.assertEqual(errors["outcome_receipt"], 1)
        altered = dict(pair, outcome_24h="0")
        _, rejected, errors = weekly.filter_consumer_rows(
            [parent], [altered], runtime(), verifier, receipts, as_of=now
        )
        self.assertFalse(rejected)
        self.assertEqual(errors["divergence_outcome"], 1)
        self.assertEqual(before, json.dumps([parent, pair, receipts]))
        for invalid in ([], [d, d], [dict(d, sample_count=25)],
                        [signed(dict(d, ethbtc_end=0.01))]):
            rejected, rejected_pairs, errors = weekly.filter_consumer_rows(
                [parent], [pair], runtime(), verifier, invalid, as_of=now
            )
            self.assertFalse(rejected or rejected_pairs)
            self.assertEqual(errors["outcome_receipt"], 1)
            self.assertEqual(errors["shifted_close_24h"], 0)

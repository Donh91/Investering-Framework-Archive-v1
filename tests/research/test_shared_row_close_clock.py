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
    def test_exact_and_fractional_target_and_batch_delay(self):
        from shared_row_outcome_owner import select_end

        hour = dt.timedelta(hours=1)
        batch = NOW + 2 * hour
        records = {t: {"ts": t, "available": batch} for t in (NOW - hour, NOW)}
        self.assertIs(select_end(records, NOW, batch), records[NOW - hour])
        self.assertIs(select_end(records, NOW + dt.timedelta(seconds=1), batch), records[NOW])
        self.assertIsNone(select_end(records, NOW, batch - dt.timedelta(seconds=1)))
        self.assertIs(select_end(records, NOW - dt.timedelta(microseconds=1), batch),
                      records[NOW - hour])
        records[NOW - hour]["available"] = NOW - dt.timedelta(seconds=1)
        self.assertIsNone(select_end(records, NOW, batch))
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
        self.assertEqual(pairs[0]["matured_72h_utc"], good["matured_at_utc"])
        self.assertEqual(pairs[0]["matured_7d_utc"], "")
        for item in (rows[0], pairs[0]):
            for field in ("outcome", "mae", "mfe"):
                self.assertEqual(item[f"{field}_24h"], "")
                self.assertEqual(item[f"{field}_72h"], parent[f"{field}_72h"])
        premature = dt.datetime.fromisoformat(good["matured_at_utc"]) - dt.timedelta(seconds=1)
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
        with self.assertRaisesRegex(ValueError, "direction differs"):
            gate.verify_row_outcomes(dict(parent, outcome_24h="0"),
                                     gate.detail_index(receipts), quarantine_late=True)

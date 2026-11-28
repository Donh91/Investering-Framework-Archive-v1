import unittest
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from scripts.daily_capture import pullback_forensics_collector as pfr
from scripts.daily_capture.c5_context import fred_from_payload, session_close, persisted_events, window_aggregates, valid_seal


class C5ContextTests(unittest.TestCase):
    def test_fred_current_and_gap_and_late(self):
        payload = b"DATE,VIXCLS,VXVCLS\n2026-11-23,18,20\n2026-11-24,19,20\n2026-11-25,21,20\n2026-11-26,.,.\n2026-11-27,22,20\n"
        capture = "2026-11-28T08:00:00Z"
        cutoff = "2026-11-28T08:00:01Z"
        result = fred_from_payload(payload, "gh-123-1", capture, cutoff)
        self.assertEqual(result["status"], "AVAILABLE")
        self.assertEqual(result["term_structure_class"], "INVERTED")
        self.assertEqual(result["vix_3m_ratio"], 1.1)
        self.assertFalse(result["scoring_allowed"])
        self.assertTrue(valid_seal(result))
        self.assertNotIn("rows", result)
        self.assertEqual(fred_from_payload(payload.replace(b"22,20", b".,20"), "gh-123-1", capture, cutoff)["reason"], "FRED_MATCHED_SESSION_GAP")
        self.assertEqual(fred_from_payload(payload, "gh-123-1", cutoff, capture)["status"], "UNAVAILABLE")
        self.assertEqual(fred_from_payload(payload, "gh-123-1", capture, cutoff, "CONSERVATIVE_RELEASE_LAG")["scoring_allowed"], False)

    def test_lagged_release_remains_bound_to_observed_capture(self):
        payload = b"DATE,VIXCLS,VXVCLS\n2026-11-16,18,20\n2026-11-17,19,20\n2026-11-18,21,20\n2026-11-19,22,20\n"
        for day in ("2026-11-21", "2026-11-23", "2026-11-25"):
            capture = day + "T06:13:00Z"
            result = fred_from_payload(payload, "gh-123-1", capture, day + "T06:13:01Z")
            self.assertEqual(result["session_date"], "2026-11-19")
            self.assertEqual(result["as_of_utc"], capture)
        result = fred_from_payload(payload, "gh-123-1", "2026-11-26T06:13:00Z", "2026-11-26T06:13:01Z")
        self.assertEqual(result["reason"], "FRED_MATCHED_SESSION_GAP")
        incomplete = payload.replace(b"2026-11-17,19,20", b"2026-11-17,.,20")
        result = fred_from_payload(incomplete, "gh-123-1", "2026-11-21T06:13:00Z", "2026-11-21T06:13:01Z")
        self.assertEqual(result["status"], "UNAVAILABLE")

    def test_capture_index_survives_adapter_failure(self):
        from scripts.daily_capture import build_capture_index as index

        args = Path("unused"), "gh-1-1", "2026-11-23T06:13:00Z", "2026-11-23T06:14:00Z", 0
        with patch("scripts.daily_capture.c5_context.capture_fred_context", side_effect=RecursionError):
            row = index.c5_vix_context(*args)
        self.assertEqual(
            (row["status"], row["reason"], row["scoring_allowed"]),
            ("UNAVAILABLE", "FRED_CAPTURE_UNVERIFIED", False),
        )
        self.assertTrue(valid_seal(row))

        with patch.dict("sys.modules", {"scripts.daily_capture.c5_context": None}):
            row = index.c5_vix_context(*args)
        self.assertEqual(
            (row["status"], row["reason"], row["scoring_allowed"]),
            ("UNAVAILABLE", "FRED_CAPTURE_UNVERIFIED", False),
        )

    def test_dst(self):
        from datetime import date
        self.assertEqual(session_close(date(2026, 11, 27)).hour, 21)
        self.assertEqual(session_close(date(2026, 7, 10)).hour, 20)

    def test_liquidation_dedup_and_missing_coverage(self):
        end = datetime(2026, 11, 28, 12, tzinfo=timezone.utc)
        event = {"event_id":"one", "event_timestamp_ms":int(end.timestamp()*1000), "inst_id":"BTC-USDT-SWAP",
                 "pos_side":"long","notional_usd":3000,"notional_method":"OKX_CONTRACT_UNIT_NORMALIZATION_v1","source_payload_sha256":"a"*64}
        captures = [{"observed_at_utc":end.isoformat(), "lane1_liquidations":{"BTC":{"status":"PASS",
            "persisted_rolling_aggregates":{"captured_event_count_24h":1,"event_count_24h":1,
                "long_liq_usd_24h":3000,"short_liq_usd_24h":0}}}}]
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            prior = root / "liquidations/2026/11/27.jsonl.gz"
            current = root / "liquidations/2026/11/28.jsonl.gz"
            pfr.write_deterministic_gzip_jsonl(prior, [])
            pfr.write_deterministic_gzip_jsonl(current, [event])
            result = window_aggregates([event, dict(event)], captures, end, "BTC", 24, 28, root)
            self.assertEqual(result["long_notional_usd"],3000)
            self.assertEqual(result["pressure_class"],"UNAVAILABLE")
            self.assertEqual(window_aggregates([event], [], end, "BTC", 24, 28, root)["status"],"UNAVAILABLE")
            with self.assertRaises(ValueError):
                window_aggregates([event, dict(event,notional_usd=5000)], captures, end, "BTC", 24, 28, root)
            # Even with PASS receipts, missing shards and truncated persisted
            # rows must not become 0 USD or LOW pressure.
            pfr.write_deterministic_gzip_jsonl(current, [event, dict(event)])
            self.assertEqual(persisted_events(root, end, 24), [event])
            pfr.write_deterministic_gzip_jsonl(current, [event, dict(event, notional_usd=5000)])
            with self.assertRaisesRegex(ValueError, "OKX_DUPLICATE_CONFLICT"):
                persisted_events(root, end, 24)
            current.unlink()
            missing = window_aggregates([event], captures, end, "BTC", 24, 28, root)
            self.assertEqual(missing["reason"],"OKX_PERSISTED_EVENT_EVIDENCE_UNVERIFIED")
            self.assertNotIn("long_notional_usd",missing)
            pfr.write_deterministic_gzip_jsonl(current, [])
            self.assertEqual(window_aggregates([], captures, end, "BTC", 24, 28, root)["status"],"UNAVAILABLE")
            self.assertEqual(window_aggregates([dict(event,notional_usd=1000)], captures, end, "BTC", 24, 28, root)["status"],"UNAVAILABLE")

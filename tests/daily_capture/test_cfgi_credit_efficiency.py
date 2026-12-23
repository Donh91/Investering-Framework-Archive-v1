import contextlib
import copy
import hashlib
import io
import json
import os
import sys
import urllib.error
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest import mock

from scripts.daily_capture.build_capture_index import compact_json_summary, owner_record
from scripts.daily_capture.build_weekly_cfgi_summary import cfgi_from_capture
from scripts.data_terminal import cfgi_owner_collector as collector


class CfgiCreditEfficiencyTests(unittest.TestCase):
    def test_daily_tiered_fields(self):
        # The Aug 2026 tiering (score-only plus one rich 23:11 run) was replaced on purpose by the
        # adaptive research profile (79f738d788): 10 fields x 3 symbols x limit 1 per 4H run, plus a
        # score-only 1D call on the slow lane. Pin that bound so credit use cannot silently grow.
        text = Path('.github/workflows/daily-raw-owner-capture.yml').read_text()
        self.assertIn('CFGI_FIELDS="score,volatility,volume,impulse,technical,social,dominance,trends,whales,orders"', text)
        self.assertEqual(text.count('cfgi_owner_collector.py'), 2)
        self.assertIn('--symbols MARKET,BTC,ETH --timeframe 4h --fields "${CFGI_FIELDS}" --limit 1', text)
        self.assertIn('--symbols MARKET,BTC,ETH --timeframe 1d --fields score --limit 1', text)
        slow = text.index('if [ "${RUN_SLOW_LANE}" = "true" ]; then\n            python scripts/data_terminal/cfgi_owner_collector.py')
        self.assertLess(slow, text.index('--timeframe 1d --fields score'))

    def test_weekly_summary_adds_no_api_calls(self):
        workflow = Path('.github/workflows/sunday-market-close-and-cfgi.yml').read_text()
        script = Path('scripts/daily_capture/build_weekly_cfgi_summary.py').read_text()
        self.assertNotIn('CFGI_API_KEY', workflow)
        self.assertIn('api_calls_added', script)
        self.assertIn('DAILY_RAW_CAPTURE_INDEX_v2_OWNER_SUMMARIES', script)

    def test_collector_persists_credit_headers(self):
        text = Path('scripts/data_terminal/cfgi_owner_collector.py').read_text()
        self.assertIn('X-Credits-Used', text)
        self.assertIn('X-Credits-Remaining', text)
        self.assertIn('CFGI_OWNER_RECEIPT_v3', text)

    def test_weekly_reader_accepts_current_live_anchor_cfgi_schema(self):
        packet = {
            'market_metrics': {
                'sentiment': {
                    'cfgi': {
                        'timeframe': '4h',
                        'symbols': {
                            'BTC': {
                                'score': 45,
                                'classification': 'Neutral',
                                'price': 77644.25,
                                'timestamp': '2026-09-03T04:19:02Z',
                                'owner_status': 'PASS',
                                'stale': False,
                            },
                            'MARKET': {
                                'score': 49.5,
                                'classification': 'Neutral',
                                'timestamp': '2026-09-03T04:19:02Z',
                            },
                        },
                    },
                },
            },
            'owners': [],
        }
        rows, billing = cfgi_from_capture(packet)
        self.assertEqual(billing, {})
        self.assertEqual([row['symbol'] for row in rows], ['BTC', 'MARKET'])
        self.assertEqual(rows[0]['score'], 45)
        self.assertEqual(rows[0]['timestamp'], '2026-09-03T04:19:02Z')

    def test_legacy_owner_rows_remain_preferred(self):
        packet = {
            'owners': [{
                'owner_id': 'cfgi_sentiment',
                'files': [{
                    'summary': {
                        'rows': [{'symbol': 'BTC', 'score': 40}],
                        'fields': ['score'],
                        'billing': {'credits_remaining': 100},
                    },
                }],
            }],
            'market_metrics': {
                'sentiment': {
                    'cfgi': {
                        'symbols': {'BTC': {'score': 99}},
                    },
                },
            },
        }
        rows, billing = cfgi_from_capture(packet)
        self.assertEqual(rows, [{'symbol': 'BTC', 'score': 40}])
        self.assertEqual(billing['credits_used'], 1)
        self.assertEqual(billing['usage_source'], 'DERIVED_FROM_FIELDS_X_ROWS')


class CfgiSourceMetadataTests(unittest.TestCase):
    @staticmethod
    def collect(root, payload, timeframe="4h", raw=None):
        output = root / "cfgi-owner-output"
        body = json.dumps(payload).encode() if raw is None else raw
        response = mock.MagicMock()
        response.__enter__.return_value = response
        response.read.return_value = body
        response.headers = {"X-Credits-Used": "1", "X-Credits-Remaining": "99"}
        args = ["cfgi", "--output-dir", str(output), "--symbols", "BTC",
                "--timeframe", timeframe, "--fields", "score", "--limit", "1"]
        with mock.patch.object(sys, "argv", args), mock.patch.dict(os.environ, {"CFGI_API_KEY": "fixture"}, clear=True):
            with mock.patch.object(collector.urllib.request, "urlopen", return_value=response) as opened:
                with mock.patch.object(collector.time, "sleep") as sleep, contextlib.redirect_stdout(io.StringIO()):
                    collector.main()
                sleep.assert_not_called()
            opened.assert_called_once()
        snapshot = json.loads((output / "owner_snapshot.json").read_bytes())
        receipt = json.loads((output / "receipt.json").read_bytes())
        return output, snapshot, receipt, body

    @staticmethod
    def fixture():
        return {"data": [{"symbol": "BTC", "score": 0, "stale": False, "price": 49000}],
                "meta": {"timeframe": "4h", "rows": 1, "symbols": 1}}

    @staticmethod
    def record(root):
        return owner_record(root, "cfgi_sentiment", "cfgi-owner-output", {"cfgi_sentiment": 0},
                            capture_cutoff=datetime.now(timezone.utc))

    @staticmethod
    def metadata_count(record):
        return sum("source_metadata" in item.get("summary", {}) for item in record["files"])

    def test_receipt_source_metadata_bound_to_exact_success(self):
        with TemporaryDirectory() as td:
            root = Path(td)
            output, snapshot, receipt, body = self.collect(root, self.fixture())
            meta = snapshot["source_metadata"]
            self.assertEqual(meta, receipt["source_metadata"])
            self.assertEqual(meta["raw_response_sha256"], hashlib.sha256(body).hexdigest())
            self.assertEqual(receipt["sha256"], hashlib.sha256((output / "owner_snapshot.json").read_bytes()).hexdigest())
            self.assertEqual(meta["status"], "MATCHED_REQUEST_METADATA")
            self.assertIs(meta["scientific_admission"], False)
            self.assertEqual(receipt["status"], "PASS")
            self.assertEqual(snapshot["rows"][0]["score"], 0)
            self.assertEqual(snapshot["billing"]["attempt_count"], 1)
            self.assertEqual(snapshot["billing"]["expected_credits"], 1)
            self.assertEqual(self.metadata_count(self.record(root)), 2)

    def test_metadata_conflict_and_missing_preserve_legacy_health(self):
        variants = [
            ({"timeframe": "1d", "rows": 1, "symbols": 1}, "CONFLICTED"),
            ({"timeframe": "4h", "rows": 10**100, "symbols": 10**120}, "CONFLICTED"),
            ({"timeframe": "4h", "rows": True, "symbols": 1}, "UNKNOWN"),
            ({}, "UNKNOWN"),
        ]
        for meta, status in variants:
            with self.subTest(meta=meta), TemporaryDirectory() as td:
                root = Path(td)
                payload = self.fixture()
                payload["meta"] = meta
                _, snapshot, receipt, _ = self.collect(root, payload)
                proof = snapshot["source_metadata"]
                self.assertEqual(proof["status"], status)
                self.assertNotIn("provider_rows", proof)
                self.assertNotIn("provider_symbols", proof)
                self.assertEqual(receipt["status"], "PASS")
                self.assertEqual(self.metadata_count(self.record(root)), 2)

    def test_score_only_daily_is_unchanged(self):
        with TemporaryDirectory() as td:
            root = Path(td)
            payload = self.fixture()
            payload["meta"]["timeframe"] = "1d"
            _, snapshot, receipt, _ = self.collect(root, payload, timeframe="1d")
            self.assertEqual(snapshot["fields"], ["score"])
            self.assertEqual(snapshot["source_metadata"]["status"], "MATCHED_REQUEST_METADATA")
            self.assertEqual(receipt["billing"]["expected_credits"], 1)

    def test_ambiguous_raw_json_is_unknown_not_retry(self):
        raw = b'{"data":[{"symbol":"BTC","score":0}],"meta":{"rows":1,"symbols":1,"timeframe":"1d","timeframe":"4h"}}'
        with TemporaryDirectory() as td:
            _, snapshot, receipt, _ = self.collect(Path(td), {}, raw=raw)
            self.assertEqual(snapshot["source_metadata"]["status"], "UNKNOWN")
            self.assertEqual(snapshot["source_metadata"]["raw_response_sha256"], hashlib.sha256(raw).hexdigest())
            self.assertEqual(receipt["billing"]["attempt_count"], 1)

    def test_summary_rejects_bad_metadata_clocks_status_and_coverage(self):
        with TemporaryDirectory() as td:
            root = Path(td)
            output, snapshot, _, _ = self.collect(root, self.fixture())
            attacks = [
                {"request_started_at_utc": "2099-01-01T00:00:00Z", "response_received_at_utc": "2099-01-01T00:00:01Z"},
                {"request_started_at_utc": "2026-02-30T00:00:00Z"},
                {"symbol_coverage_matches": False},
                {"provider_row_count_matches": None},
                {"provider_timeframe": "1d"},
                {"provider_row_count_matches": 1},
                {"url": "fixture-secret"},
            ]
            for change in attacks:
                with self.subTest(change=change):
                    bad = copy.deepcopy(snapshot)
                    bad["source_metadata"].update(change)
                    path = output / "probe.json"
                    path.write_bytes(collector.canonical(bad))
                    self.assertNotIn("source_metadata", compact_json_summary(path, allow_cfgi_metadata=True))
            bad = copy.deepcopy(snapshot)
            bad["rows"] = []
            path.write_bytes(collector.canonical(bad))
            self.assertNotIn("source_metadata", compact_json_summary(path, allow_cfgi_metadata=True))
            bad = copy.deepcopy(snapshot)
            bad["retrieved_at_utc"] = "2026-12-23T12:00:00Z"
            bad["source_metadata"]["request_started_at_utc"] = "2026-12-23T12:00:00Z"
            bad["source_metadata"]["response_received_at_utc"] = "2026-12-23T12:00:01Z"
            path.write_bytes(collector.canonical(bad))
            self.assertIn("source_metadata", compact_json_summary(path, allow_cfgi_metadata=True))
            bad["source_metadata"]["response_received_at_utc"] = "2026-12-23T12:00:01.000001Z"
            path.write_bytes(collector.canonical(bad))
            self.assertNotIn("source_metadata", compact_json_summary(path, allow_cfgi_metadata=True))

    def test_pair_conflicts_strip_only_new_metadata(self):
        with TemporaryDirectory() as td:
            root = Path(td)
            output, snapshot, receipt, _ = self.collect(root, self.fixture())
            receipt_path = output / "receipt.json"
            snapshot_path = output / "owner_snapshot.json"
            for change in ({"row_count": 2}, {"row_count": True}, {"sha256": "0"*64},
                           {"fields": ["score", "price"]}, {"timeframe": "1d"},
                           {"retrieved_at_utc": "2099-01-01T00:00:00Z"}):
                with self.subTest(change=change):
                    bad = dict(receipt, **change)
                    receipt_path.write_bytes(collector.canonical(bad))
                    rec = self.record(root)
                    self.assertEqual(self.metadata_count(rec), 0)
                    self.assertEqual(rec["status"], "PASS")
                    self.assertEqual(next(item["summary"]["rows"] for item in rec["files"]
                                          if item["path"].endswith("owner_snapshot.json")), snapshot["rows"])
            receipt_path.write_bytes(collector.canonical(receipt))
            bad = copy.deepcopy(receipt)
            bad["source_metadata"]["raw_response_sha256"] = "f"*64
            receipt_path.write_bytes(collector.canonical(bad))
            self.assertEqual(self.metadata_count(self.record(root)), 0)
            receipt_path.unlink()
            self.assertEqual(self.metadata_count(self.record(root)), 0)
            receipt_path.write_bytes(collector.canonical(receipt))
            snapshot_path.unlink()
            self.assertEqual(self.metadata_count(self.record(root)), 0)

    def test_valid_pair_strips_unexpected_third_artifact(self):
        with TemporaryDirectory() as td:
            root = Path(td)
            output, snapshot, _, _ = self.collect(root, self.fixture())
            (output / "unexpected.json").write_bytes(collector.canonical(snapshot))
            rec = self.record(root)
            self.assertEqual(self.metadata_count(rec), 2)
            extra = next(item for item in rec["files"] if item["path"].endswith("unexpected.json"))
            self.assertNotIn("source_metadata", extra["summary"])
            self.assertEqual(extra["summary"]["rows"], snapshot["rows"])

    def test_legacy_pair_without_metadata_still_consumed(self):
        with TemporaryDirectory() as td:
            root = Path(td)
            output, snapshot, receipt, _ = self.collect(root, self.fixture())
            snapshot.pop("source_metadata")
            receipt.pop("source_metadata")
            body = collector.canonical(snapshot)
            receipt["sha256"] = hashlib.sha256(body).hexdigest()
            (output / "owner_snapshot.json").write_bytes(body)
            (output / "receipt.json").write_bytes(collector.canonical(receipt))
            rec = self.record(root)
            self.assertEqual(self.metadata_count(rec), 0)
            self.assertEqual(rec["status"], "PASS")
            rows, billing = cfgi_from_capture({"owners": [rec]})
            self.assertEqual(rows, snapshot["rows"])
            self.assertEqual(billing["credits_used"], 1)

    def test_wrong_owner_and_directory_do_not_export_source_metadata(self):
        with TemporaryDirectory() as td:
            root = Path(td)
            output, snapshot, _, _ = self.collect(root, self.fixture())
            cutoff = datetime.now(timezone.utc)
            fred = root / "fred-owner-output"
            fred.mkdir()
            path = fred / "owner_snapshot.json"
            path.write_bytes(collector.canonical(snapshot))
            self.assertNotIn("source_metadata", compact_json_summary(path))
            rec = owner_record(root, "fred_macro", "fred-owner-output", {"fred_macro": 0},
                               capture_cutoff=cutoff)
            self.assertEqual(self.metadata_count(rec), 0)
            self.assertEqual(rec["files"][0]["summary"]["rows"], snapshot["rows"])
            rec = owner_record(root, "cfgi_sentiment", "fred-owner-output", {"cfgi_sentiment": 0},
                               capture_cutoff=cutoff)
            self.assertEqual(self.metadata_count(rec), 0)
            rec = owner_record(root, "fred_macro", "cfgi-owner-output", {"fred_macro": 0},
                               capture_cutoff=cutoff)
            self.assertEqual(self.metadata_count(rec), 0)
            self.assertEqual(self.metadata_count(self.record(root)), 2)

    def test_pair_requires_native_source_identity(self):
        with TemporaryDirectory() as td:
            root = Path(td)
            output, snapshot, receipt, _ = self.collect(root, self.fixture())
            snapshot["source"] = "OTHER_PROVIDER"
            body = collector.canonical(snapshot)
            receipt["sha256"] = hashlib.sha256(body).hexdigest()
            (output / "owner_snapshot.json").write_bytes(body)
            (output / "receipt.json").write_bytes(collector.canonical(receipt))
            record = self.record(root)
            self.assertEqual(self.metadata_count(record), 0)
            self.assertEqual(record["status"], "PASS")
            self.assertEqual(next(i["summary"]["rows"] for i in record["files"]
                                  if i["path"].endswith("owner_snapshot.json")), snapshot["rows"])

    def test_pair_requires_independent_capture_cutoff(self):
        with TemporaryDirectory() as td:
            root = Path(td)
            output, snapshot, receipt, _ = self.collect(root, self.fixture())
            for value in (snapshot, receipt):
                value["retrieved_at_utc"] = "2099-01-01T00:00:00Z"
                value["source_metadata"].update(
                    request_started_at_utc="2099-01-01T00:00:00Z",
                    response_received_at_utc="2099-01-01T00:00:00.500000Z")
            body = collector.canonical(snapshot)
            receipt["sha256"] = hashlib.sha256(body).hexdigest()
            (output / "owner_snapshot.json").write_bytes(body)
            (output / "receipt.json").write_bytes(collector.canonical(receipt))
            for cutoff in (None, datetime(2026, 12, 23, tzinfo=timezone.utc),
                           datetime(2099, 1, 1, microsecond=499999, tzinfo=timezone.utc),
                           datetime(2099, 1, 1)):
                with self.subTest(cutoff=cutoff):
                    rec = owner_record(root, "cfgi_sentiment", "cfgi-owner-output", {"cfgi_sentiment": 0},
                                       capture_cutoff=cutoff)
                    self.assertEqual(self.metadata_count(rec), 0)
                    self.assertEqual(rec["status"], "PASS")
            cutoff = datetime(2099, 1, 1, microsecond=500000, tzinfo=timezone.utc)
            rec = owner_record(root, "cfgi_sentiment", "cfgi-owner-output", {"cfgi_sentiment": 0},
                               capture_cutoff=cutoff)
            self.assertEqual(self.metadata_count(rec), 2)
            # Omitted replay clock must not fall back to wall time.
            rec = owner_record(root, "cfgi_sentiment", "cfgi-owner-output", {"cfgi_sentiment": 0})
            self.assertEqual(self.metadata_count(rec), 0)

    def test_http_error_keeps_code_without_provider_body_or_url(self):
        args = ["cfgi", "--output-dir", "/unused"]
        err = urllib.error.HTTPError("https://cfgi.io/?api_key=SECRET_FIXTURE", 429, "x", {},
                                     io.BytesIO(b"key SECRET_FIXTURE"))
        with mock.patch.object(sys, "argv", args), mock.patch.dict(os.environ, {"CFGI_API_KEY": "SECRET_FIXTURE"}, clear=True):
            with mock.patch.object(collector.urllib.request, "urlopen", side_effect=err) as opened:
                with mock.patch.object(collector.time, "sleep") as sleep:
                    with self.assertRaisesRegex(SystemExit, "^CFGI_HTTP_429$") as caught:
                        collector.main()
                sleep.assert_not_called()
            opened.assert_called_once()
        self.assertTrue(caught.exception.__suppress_context__)


    def assert_timeout_event(self, side_effect, expected_stage, expected_attempt, expected_sleeps):
        with TemporaryDirectory() as td:
            out = Path(td) / "cfgi-owner-output"
            args = ["cfgi", "--output-dir", str(out)]
            stdout = io.StringIO()
            with mock.patch.object(sys, "argv", args), mock.patch.dict(
                    os.environ, {"CFGI_API_KEY": "SECRET_TIMEOUT_FIXTURE"}, clear=True):
                with mock.patch.object(collector.urllib.request, "urlopen", side_effect=side_effect) as opened:
                    with mock.patch.object(collector.time, "sleep") as sleep, contextlib.redirect_stdout(stdout):
                        with self.assertRaises(SystemExit) as caught:
                            collector.main()
                    self.assertEqual(opened.call_count, expected_attempt)
                    self.assertEqual(sleep.call_count, expected_sleeps)
                    for call in sleep.call_args_list:
                        self.assertEqual(call.args, (30,))
            self.assertTrue(caught.exception.__suppress_context__)
            self.assertIsInstance(caught.exception.code, str)  # subprocess exit status 1
            event = json.loads(caught.exception.code)
            self.assertEqual(event, {
                "contract": "CFGI_OWNER_TIMEOUT_DIAGNOSTIC_v1",
                "authority": "DIAGNOSTIC_ONLY",
                "status": "FAIL",
                "reason": "READ_TIMEOUT" if expected_stage == "RESPONSE_READ" else "TIMEOUT",
                "failure_stage": expected_stage,
                "attempt_count": expected_attempt,
                "attempt_count_scope": "LOCAL_URLOPEN_INVOCATIONS",
                "billing": {"status": "UNKNOWN", "credits_used": None, "credits_remaining": None},
                "scientific_admission": False,
            })
            self.assertNotIn("SECRET_TIMEOUT_FIXTURE", caught.exception.code)
            self.assertNotIn("https://", caught.exception.code)
            self.assertEqual(stdout.getvalue(), "")
            self.assertFalse(out.exists())

    @staticmethod
    def timeout_response():
        response = mock.MagicMock()
        response.__enter__.return_value = response
        response.read.side_effect = TimeoutError("raw provider body https://cfgi.io/?api_key=SECRET_TIMEOUT_FIXTURE")
        response.headers = {"X-Credits-Used": "42", "X-Credits-Remaining": "1"}
        return response

    def test_timeout_body_known_stage_local_attempt_unknown_billing(self):
        self.assert_timeout_event([self.timeout_response()], "RESPONSE_READ", 1, 0)

    def test_timeout_open_stage_not_mislabeled_as_read(self):
        error = TimeoutError("https://cfgi.io/?api_key=SECRET_TIMEOUT_FIXTURE")
        self.assert_timeout_event([error], "OPEN_OR_REDIRECT", 1, 0)

    def test_wrapped_open_timeout_is_sanitized_without_retry(self):
        error = urllib.error.URLError(TimeoutError("SECRET_TIMEOUT_FIXTURE"))
        self.assert_timeout_event([error], "OPEN_OR_REDIRECT", 1, 0)

    def test_empty_success_then_timeout_counts_local_attempts_only(self):
        empty = mock.MagicMock()
        empty.__enter__.return_value = empty
        empty.read.return_value = b""
        empty.headers = {"X-Credits-Used": "1", "X-Credits-Remaining": "99"}
        self.assert_timeout_event([empty, self.timeout_response()], "RESPONSE_READ", 2, 1)

    def test_non_timeout_url_error_unchanged(self):
        err = urllib.error.URLError("non-timeout network failure")
        req = collector.urllib.request.Request("https://example.invalid/")
        with mock.patch.object(collector.urllib.request, "urlopen", side_effect=err) as opened:
            with mock.patch.object(collector.time, "sleep") as sleep:
                with self.assertRaises(urllib.error.URLError) as caught:
                    collector.read_with_empty_retries(req)
                self.assertIs(caught.exception, err)
                sleep.assert_not_called()
            opened.assert_called_once()



if __name__ == '__main__':
    unittest.main()

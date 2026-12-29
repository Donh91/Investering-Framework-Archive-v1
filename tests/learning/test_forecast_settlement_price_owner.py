from __future__ import annotations

import importlib.util
import copy
import json
import tempfile
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OWNER = ROOT / "scripts" / "learning" / "forecast_settlement_price_owner.py"
SPEC = importlib.util.spec_from_file_location("forecast_settlement_price_owner", OWNER)
owner = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(owner)


class SettlementOwnerTests(unittest.TestCase):
    def test_last_closed_minute_never_uses_in_progress_bar(self):
        target = datetime.fromisoformat("2026-08-15T14:01:34+00:00")
        self.assertEqual(owner.iso(owner.last_closed_minute_open(target)), "2026-08-15T14:00:00Z")
        exact = datetime.fromisoformat("2026-08-15T14:01:00+00:00")
        self.assertEqual(owner.iso(owner.last_closed_minute_open(exact)), "2026-08-15T14:00:00Z")

    def test_binance_requires_exact_expected_completed_bar(self):
        target = owner.parse_dt("2026-08-15T14:01:34Z")
        open_dt = owner.last_closed_minute_open(target)
        ot = owner.unix_ms(open_dt)
        ct = ot + 59_999
        payload = json.dumps([[ot, "100", "103", "99", "102", "1", ct, "0", 1, "0", "0", "0"]]).encode()
        row = owner.parse_binance(payload, "BTCUSDT", target, open_dt)
        self.assertEqual(row["close"], 102.0)
        self.assertTrue(row["confirmed"])
        bad = json.dumps([[ot + 60_000, "100", "103", "99", "102", "1", ct + 60_000, "0", 1, "0", "0", "0"]]).encode()
        with self.assertRaises(owner.SettlementSourceError):
            owner.parse_binance(bad, "BTCUSDT", target, open_dt)

    def test_okx_requires_confirmed_exact_expected_bar(self):
        target = owner.parse_dt("2026-08-17T09:01:38Z")
        open_dt = owner.last_closed_minute_open(target)
        ts = owner.unix_ms(open_dt)
        payload = json.dumps({"code": "0", "msg": "", "data": [[str(ts), "1870", "1885", "1860", "1880.2", "1"]]}).encode()
        row = owner.parse_okx(payload, "ETH-USDT-SWAP", target, open_dt)
        self.assertEqual(row["close"], 1880.2)
        self.assertEqual(row["candle_close_utc"], "2026-08-17T09:01:00Z")
        unconfirmed = json.dumps({"code": "0", "data": [[str(ts), "1", "2", "1", "1.5", "0"]]}).encode()
        with self.assertRaises(owner.SettlementSourceError):
            owner.parse_okx(unconfirmed, "ETH-USDT-SWAP", target, open_dt)

    def test_evidence_binds_forecast_raw_and_source_clock(self):
        forecast = {
            "contract": "FROZEN_FORECAST_v1",
            "forecast_id": "fc1",
            "settlement_contract_version": owner.SETTLEMENT_CONTRACT,
            "metric_path": "spot.BTCUSDT.close",
            "outcome_due_utc": "2026-08-15T14:01:34Z",
        }
        target = owner.parse_dt(forecast["outcome_due_utc"])
        raw = b"[]"
        raw_path = Path("raw/fc1/source.json")
        obs = {
            "source": "BINANCE_SPOT_MARKET_DATA_ONLY_KLINES",
            "instrument": "BTCUSDT",
            "candle_open_utc": "2026-08-15T14:00:00Z",
            "candle_close_utc": "2026-08-15T14:00:59.999000Z",
            "close": 102.0,
            "confirmed": True,
        }
        evidence = owner.build_evidence(
            forecast,
            "spot.BTCUSDT.close",
            owner.SUPPORTED["spot.BTCUSDT.close"],
            target,
            raw_path,
            raw,
            "fixture://BTCUSDT",
            obs,
            owner.parse_dt("2026-08-15T14:03:00Z"),
        )
        self.assertEqual(evidence["forecast_sha256"], owner.digest(forecast))
        self.assertEqual(evidence["source_raw_sha256"], owner.digest_bytes(raw))
        self.assertEqual(evidence["source_candle_offset_seconds"], -34.001)
        self.assertEqual(evidence["captured_at_semantics"], "ADJUDICATION_TARGET_TIME_NOT_SOURCE_OBSERVATION")
        self.assertEqual(evidence["market_metrics"]["spot"]["BTCUSDT"]["close"], 102.0)
        self.assertFalse(evidence["authority"]["scientific_skill_authority"])

    def test_batch_fixture_is_idempotent_and_future_safe(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            froot, out, raw, fixtures = root / "f", root / "out", root / "raw", root / "fixtures"
            froot.mkdir()
            fixtures.mkdir()
            due = "2026-08-15T14:01:34Z"
            forecast = {
                "contract": "FROZEN_FORECAST_v1",
                "forecast_id": "fc1",
                "settlement_contract_version": owner.SETTLEMENT_CONTRACT,
                "metric_path": "spot.BTCUSDT.close",
                "outcome_due_utc": due,
            }
            (froot / "fc1.json").write_text(json.dumps(forecast))
            target = owner.parse_dt(due)
            ot = owner.unix_ms(owner.last_closed_minute_open(target))
            ct = ot + 59_999
            (fixtures / "BINANCE_SPOT_1M__BTCUSDT.json").write_text(
                json.dumps([[ot, "100", "103", "99", "102", "1", ct, "0", 1, "0", "0", "0"]])
            )
            status = owner.run_one(froot / "fc1.json", out, raw, owner.parse_dt("2026-08-15T14:03:00Z"), fixtures)
            self.assertEqual(status, "CREATED")
            self.assertNotIn("local_response_v1", json.loads((out / "fc1.json").read_text()))
            self.assertEqual(
                owner.run_one(froot / "fc1.json", out, raw, owner.parse_dt("2026-08-15T14:04:00Z"), fixtures),
                "DUPLICATE_NOOP",
            )
            future = dict(forecast, forecast_id="fc2", outcome_due_utc="2026-08-16T14:01:34Z")
            (froot / "fc2.json").write_text(json.dumps(future))
            self.assertEqual(
                owner.run_one(froot / "fc2.json", out, raw, owner.parse_dt("2026-08-15T14:04:00Z"), fixtures),
                "PENDING_FUTURE_DUE",
            )

    def test_live_batch_clock_is_sampled_after_each_fetch_before_parse(self):
        target = owner.parse_dt("2027-01-01T03:44:15Z")
        cutoff = owner.parse_dt("2027-01-01T04:00:00Z")
        times = iter(cutoff + timedelta(seconds=n) for n in (1.7, 9.6, 8.3))
        events = []
        ts = owner.unix_ms(owner.last_closed_minute_open(target))
        payload = owner.canon({"code": "0", "data": [[str(ts), "1", "1", "1", "1", "1"]]})

        def sample():
            events.append("receipt")
            return next(times)

        parser = owner.parse_okx

        def parse(*args):
            events.append("parse")
            return parser(*args)

        clock = owner.ResponseClock(cutoff, sample)
        with tempfile.TemporaryDirectory() as td, patch.object(
            owner, "fetch_bytes", side_effect=lambda url: events.append("fetch") or payload
        ), patch.object(owner, "parse_okx", side_effect=parse):
            root = Path(td)

            def issue(key, due=target):
                path = root / (key + ".json")
                path.write_bytes(owner.canon({
                    "forecast_id": key, "contract": "FROZEN_FORECAST_v1",
                    "metric_path": "derivatives.ETH-USDT-SWAP.mark_price.mark_price",
                    "settlement_contract_version": owner.SETTLEMENT_CONTRACT,
                    "outcome_due_utc": owner.iso(due),
                }))
                return owner.run_one(path, root / "ev", root / "raw", cutoff, None, response_clock=clock)

            for key, delay in (("one", 1.7), ("two", 9.6)):
                self.assertEqual(issue(key), "CREATED")
                path = root / "ev" / (key + ".json")
                original = path.read_bytes()
                evidence = json.loads(original)
                self.assertEqual(evidence["source_retrieved_at_utc"], owner.iso(cutoff + timedelta(seconds=delay)))
                self.assertIsNone(evidence["source_publication_lag_seconds"])
                self.assertEqual(evidence["local_response_v1"], {
                    "batch_cutoff_utc": owner.iso(cutoff), "target_to_receipt_seconds": 945 + delay,
                    "independent_receipt_utc": None})
                self.assertEqual(evidence["source_candle_offset_seconds"], -15)
                self.assertEqual(evidence["captured_at_utc"], owner.iso(target))
                self.assertEqual(issue(key), "DUPLICATE_NOOP")
                self.assertEqual(path.read_bytes(), original)
            self.assertEqual(issue("future", cutoff + timedelta(seconds=1)), "PENDING_FUTURE_DUE")
            self.assertEqual(events, ["fetch", "receipt", "parse"] * 2)
            with self.assertRaisesRegex(owner.SettlementSourceError, "CLOCK_UNKNOWN_OR_REVERSED"):
                issue("reversed")
            self.assertFalse((root / "raw" / "reversed").exists())
            self.assertFalse((root / "ev" / "reversed.json").exists())
            self.assertEqual(events[-2:], ["fetch", "receipt"])

    def test_unclocked_replay_retains_original_as_of(self):
        target = owner.parse_dt("2026-09-11T08:13:52Z")
        cutoff = target + timedelta(seconds=115)
        ts = owner.unix_ms(owner.last_closed_minute_open(target))
        payload = owner.canon([[ts, "1", "2", "1", "2", "0", ts + 59999, "0", 1, "0", "0", "0"]])
        with tempfile.TemporaryDirectory() as td, patch.object(owner, "fetch_bytes", return_value=payload):
            root = Path(td)
            path = root / "replay.json"
            path.write_bytes(owner.canon({
                "forecast_id": "replay", "contract": "FROZEN_FORECAST_v1",
                "settlement_activation_semantics": "REPLAY_ONLY_NO_CANONICAL_FORECAST_MUTATION",
                "metric_path": "spot.BTCUSDT.close", "outcome_due_utc": owner.iso(target),
                "settlement_contract_version": owner.SETTLEMENT_CONTRACT,
            }))
            with patch.object(owner, "ResponseClock", side_effect=AssertionError("replay sampled live clock")):
                self.assertEqual(owner.run_one(path, root / "ev", root / "raw", cutoff, None), "CREATED")
            ev = json.loads((root / "ev" / "replay.json").read_text())
            self.assertNotIn("local_response_v1", ev)
            self.assertEqual(ev["source_retrieved_at_utc"], owner.iso(cutoff))
            self.assertEqual(ev["source_publication_lag_seconds"], 115.0)

    def test_reject_naive_missing_or_early_live_clock(self):
        cutoff = owner.parse_dt("2026-12-29T04:00:00Z")
        with patch.object(owner, "fetch_bytes", return_value=b"fixture"):
            for value in (None, cutoff.replace(tzinfo=None), cutoff - timedelta(microseconds=1)):
                with self.assertRaises(owner.SettlementSourceError):
                    owner.ResponseClock(cutoff, lambda: value).fetch("fixture")

    def test_unsupported_metric_fails_closed(self):
        forecast = {
            "contract": "FROZEN_FORECAST_v1",
            "forecast_id": "x",
            "settlement_contract_version": owner.SETTLEMENT_CONTRACT,
            "metric_path": "macro.VIXCLS.value",
            "outcome_due_utc": "2026-08-15T00:00:00Z",
        }
        with self.assertRaisesRegex(ValueError, "UNSUPPORTED_SETTLEMENT_METRIC"):
            owner.validate_forecast(forecast)



class OracleSettlementReaderTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.repo = Path(self.temp.name)
        self.issued = owner.parse_dt("2026-12-14T10:31:01Z")
        self.target = owner.parse_dt("2026-12-28T11:00:00Z")
        self.now = self.target + timedelta(minutes=3)
        self.binding = {
            "receipt_id": 123, "week": "2026-W51", "pages_run_id": 456,
            "site_checkout_sha": "1"*40, "machine_issue_number": 38,
            "public_issue_number": 37, "freeze_sha256": "a"*64,
            "manifest_sha256": "b"*64, "package_sha256": "c"*64,
            "issued_at_utc": owner.iso(self.issued),
            "first_verified_at_utc": owner.iso(self.issued+timedelta(minutes=3)),
            "target_key": "CN38-"+"a"*64+"-ETHBTC-14d",
            "target_at_utc": owner.iso(self.target), "asset": "ETHBTC",
            "quote": "ETHUSDT/BTCUSDT", "forecast_sha256": "d"*64,
        }
        self.fixture_dir = self.repo / "fixtures"
        self.fixture_dir.mkdir()
        self.raw_legs = {}
        self.legs = {}
        for symbol, price in (("BTCUSDT", 100), ("ETHUSDT", 10)):
            opened = owner.unix_ms(self.target-timedelta(minutes=1))
            (self.fixture_dir/f"BINANCE_SPOT_1M__{symbol}.json").write_text(
                json.dumps([[opened,"1","1","1",str(price),"1",opened+59999,"0",1,"0","0","0"]]))
            raw, url, obs = owner.source_observation(
                owner.SUPPORTED["spot."+symbol+".close"], self.target, self.fixture_dir)
            self.raw_legs[symbol] = raw
            self.legs[symbol] = {
                "source_id": obs["source"], "source_instrument": obs["instrument"],
                "source_candle_open_utc": obs["candle_open_utc"],
                "source_candle_close_utc": obs["candle_close_utc"],
                "source_candle_confirmed": obs["confirmed"], "source_request_url": url,
                "source_raw_sha256": owner.digest_bytes(raw), "source_raw_bytes": len(raw),
                "source_retrieved_at_utc": owner.iso(self.target+timedelta(minutes=1)),
            }
        self.admission = {"receipt_id": 999, "receipt_sha256": "e"*64}
        self.receipt = {
            "contract": owner.ORACLE_EVIDENCE_CONTRACT, "owner_contract": owner.OWNER_CONTRACT,
            "settlement_contract_version": owner.ORACLE_SETTLEMENT_CONTRACT,
            "oracle_binding": copy.deepcopy(self.binding), "admission": self.admission.copy(),
            "legs": copy.deepcopy(self.legs), "authority": owner.AUTHORITY.copy(),
        }
        self.write_fixture()

    def write_fixture(self):
        key = self.binding["target_key"]
        self.evidence = self.repo / owner._ORACLE_EVIDENCE_ROOT / (key+".json")
        self.raw_dir = self.repo / owner._ORACLE_RAW_ROOT / key
        self.evidence.parent.mkdir(parents=True, exist_ok=True)
        self.raw_dir.mkdir(parents=True, exist_ok=True)
        self.receipt.pop("evidence_sha256", None)
        self.receipt["evidence_sha256"] = owner.digest(self.receipt)
        self.evidence.write_bytes(owner.canon(self.receipt))
        for symbol, raw in self.raw_legs.items():
            (self.raw_dir/(symbol+".json")).write_bytes(raw)
        # Represents independent authenticated pins in this fixture ONLY.
        self.pins = {"binding_sha256": owner.digest(self.binding), "admission": self.admission.copy(),
                     "evidence_bytes_sha256": owner.digest_bytes(self.evidence.read_bytes()),
                     "raw_sha256": {symbol: owner.digest_bytes(raw) for symbol, raw in self.raw_legs.items()}}

    def trusted_fixture(self, repo, binding, *, as_of):
        self.assertEqual(repo, self.repo)
        self.assertEqual(binding, self.binding)
        self.assertEqual(as_of, self.now)
        return copy.deepcopy(self.pins)

    def read(self):
        return owner.read_verified_oracle_settlement(
            self.repo, self.binding, as_of=self.now, authenticated_custody=self.trusted_fixture)

    def test_missing_authority_never_reads_or_fetches_even_with_valid_self_hashes(self):
        with patch.object(owner, "_oracle_pinned_bytes", side_effect=AssertionError("unapproved read")), \
             patch.object(owner, "fetch_bytes", side_effect=AssertionError("unexpected network")):
            self.assertIsNone(owner.read_verified_oracle_settlement(self.repo,self.binding,as_of=self.now))
            self.assertIsNone(owner.read_verified_oracle_settlement(
                self.repo,self.binding,as_of=self.now,authenticated_custody=lambda *a, **k: None))
            self.assertIsNone(owner.read_verified_oracle_settlement(
                self.repo,self.binding,as_of=self.target-timedelta(seconds=1),
                authenticated_custody=lambda *a, **k: self.fail("premature admission lookup")))

    def test_original_fixture_exact_cross_and_idempotent_read(self):
        before = {p: (p.read_bytes(),p.stat().st_ino,p.stat().st_mtime_ns)
                  for p in (self.evidence, *self.raw_dir.iterdir())}
        with patch.object(owner,"fetch_bytes",side_effect=AssertionError("unexpected network")):
            receipt, raw = self.read()
            self.assertEqual((receipt,raw),self.read())
        self.assertEqual(receipt,self.receipt)
        self.assertEqual(raw,self.raw_legs)
        self.assertEqual(set(raw),{"BTCUSDT","ETHUSDT"})
        prices = {symbol: owner.parse_binance(payload,symbol,self.target,
                  self.target-timedelta(minutes=1))["close"] for symbol,payload in raw.items()}
        self.assertEqual(prices["ETHUSDT"]/prices["BTCUSDT"],.1)
        self.assertEqual(before,{p:(p.read_bytes(),p.stat().st_ino,p.stat().st_mtime_ns) for p in before})

    def test_single_asset_original_source(self):
        for asset,symbol in (("BTC","BTCUSDT"),("ETH","ETHUSDT")):
            with self.subTest(asset=asset):
                self.binding.update(asset=asset,quote="USDT",
                    target_key="CN38-"+"a"*64+"-"+asset+"-14d")
                self.raw_legs = {symbol: (self.fixture_dir/f"BINANCE_SPOT_1M__{symbol}.json").read_bytes()}
                self.receipt["oracle_binding"] = copy.deepcopy(self.binding)
                self.receipt["legs"] = {symbol:copy.deepcopy(self.legs[symbol])}
                self.write_fixture()
                self.assertEqual(set(self.read()[1]),{symbol})

    def test_wrong_week_key_quote_and_target_rejected_before_authority(self):
        for field,value in (("week","2026-W50"),("target_key","../bad"),
                            ("quote","ETHBTC"),("target_at_utc",owner.iso(self.target+timedelta(minutes=1))),
                            ("freeze_sha256","f"*64),("first_verified_at_utc",owner.iso(self.target))):
            with self.subTest(field=field):
                binding = {**self.binding,field:value}
                with self.assertRaises(ValueError):
                    owner.read_verified_oracle_settlement(
                        self.repo,binding,as_of=self.now,
                        authenticated_custody=lambda *a, **k: self.fail("invalid binding reached custody"))

    def test_external_pins_cannot_be_replaced_by_self_hash(self):
        before = self.pins.copy()
        self.receipt["admission"]["receipt_id"] = 1000
        self.write_fixture()
        self.pins = before
        with self.assertRaisesRegex(ValueError,"CUSTODY_HASH_MISMATCH"):
            self.read()

    def test_recomputed_receipt_wrong_target_or_old_contract_rejected(self):
        for field,value in (("package_sha256","f"*64),("forecast_sha256","f"*64),("public_issue_number",99)):
            with self.subTest(field=field):
                self.receipt["oracle_binding"] = {**self.binding,field:value}
                self.write_fixture()
                with self.assertRaisesRegex(ValueError,"RECEIPT_INVALID"):
                    self.read()
        self.receipt["oracle_binding"] = copy.deepcopy(self.binding)
        self.receipt["contract"] = owner.EVIDENCE_CONTRACT
        self.write_fixture()
        with self.assertRaisesRegex(ValueError,"RECEIPT_INVALID"):
            self.read()

    def test_missing_wrong_and_direct_cross_legs_rejected(self):
        for legs in ({"BTCUSDT":self.legs["BTCUSDT"]},
                     {"ETHBTC":self.legs["ETHUSDT"]},
                     {**self.legs,"ETHBTC":self.legs["ETHUSDT"]}):
            self.receipt["legs"] = legs
            self.write_fixture()
            with self.assertRaisesRegex(ValueError,"RECEIPT_INVALID"):
                self.read()
        self.receipt["legs"] = copy.deepcopy(self.legs)
        self.write_fixture()
        (self.raw_dir/"ETHUSDT.json").unlink()
        with self.assertRaises(FileNotFoundError):
            self.read()

    def test_wrong_raw_hash_clock_request_and_instrument_rejected(self):
        for field,value in (("source_raw_sha256","f"*64),
                            ("source_candle_close_utc",owner.iso(self.target)),
                            ("source_retrieved_at_utc",owner.iso(self.now+timedelta(seconds=1))),
                            ("source_request_url",self.legs["BTCUSDT"]["source_request_url"]),
                            ("source_instrument","ETHBTC")):
            with self.subTest(field=field):
                self.receipt["legs"] = copy.deepcopy(self.legs)
                self.receipt["legs"]["ETHUSDT"][field] = value
                self.write_fixture()
                with self.assertRaises(ValueError):
                    self.read()
        self.receipt["legs"] = copy.deepcopy(self.legs)
        self.write_fixture()
        (self.raw_dir/"ETHUSDT.json").write_bytes(self.raw_legs["ETHUSDT"]+b" ")
        with self.assertRaisesRegex(ValueError,"CUSTODY_HASH_MISMATCH"):
            self.read()

    def test_rehashed_wrong_actual_candle_rejected(self):
        raw = json.loads(self.raw_legs["ETHUSDT"])
        raw[0][6] -= 1
        self.raw_legs["ETHUSDT"] = json.dumps(raw).encode()
        self.receipt["legs"]["ETHUSDT"]["source_raw_sha256"] = owner.digest_bytes(self.raw_legs["ETHUSDT"])
        self.receipt["legs"]["ETHUSDT"]["source_raw_bytes"] = len(self.raw_legs["ETHUSDT"])
        self.write_fixture()
        with self.assertRaisesRegex(ValueError,"EXACT_CANDLE_INVALID"):
            self.read()

    def test_symlink_and_duplicate_json_rejected(self):
        p = self.raw_dir/"ETHUSDT.json"
        alternative = self.repo/"outside.json"
        alternative.write_bytes(p.read_bytes())
        p.unlink()
        p.symlink_to(alternative)
        with self.assertRaises(OSError):
            self.read()
        p.unlink()
        self.write_fixture()
        raw = self.evidence.read_bytes().replace(b'{"admission":',b'{"contract":"duplicate","admission":',1)
        self.evidence.write_bytes(raw)
        self.pins["evidence_bytes_sha256"] = owner.digest_bytes(raw)
        with self.assertRaisesRegex(ValueError,"DUPLICATE_JSON_KEY"):
            self.read()


if __name__ == "__main__":
    unittest.main()

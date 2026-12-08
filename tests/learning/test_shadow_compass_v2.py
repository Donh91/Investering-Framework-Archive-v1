from __future__ import annotations

import unittest
import contextlib
import io
import json
import sys
import tempfile
from unittest import mock

from scripts.learning import shadow_compass_v2 as subject
from datetime import datetime, timedelta, timezone
from pathlib import Path

from scripts.learning.shadow_compass_v2 import (
    MODEL_DEFAULT,
    TASK_ID,
    build_cost_receipt,
    governed_task_config,
    FORECAST_CONTRACT,
    INPUT_CONTRACT,
    MODEL_OUTPUT_CONTRACT,
    build_forecast,
    build_input,
    validate_model_output,
)


class ShadowCompassV2Tests(unittest.TestCase):
    def auto_state(self):
        return {
            "contract": "AUTO_MARKET_STATE_PACKET_v1",
            "packet_sha256": "auto-sha",
            "packet_generated_at_utc": "2026-09-30T19:09:59Z",
            "source_snapshot": {"exact_commit_sha": "source-sha"},
            "validation_status": "PASS",
            "decision_context_status": "PASS",
            "blockers": [],
            "optional_degraded_lanes": [],
            "missingness_policy": "MISSING_IS_UNKNOWN_DEGRADED_OR_UNAVAILABLE_NEVER_BEARISH",
            "source_health": {"hourly_market": {"status": "PASS"}},
            "deltas_since_prior_auto_packet": {
                "btc_usdt": {"pct": -1.0},
                "eth_usdt": {"pct": -1.5},
                "ethbtc": {"pct": -0.5},
            },
            "normalized_state": {
                "live_market": {"btc_usdt": 83000.0, "eth_usdt": 2660.0, "ethbtc": 0.032, "observation_open_utc": "2026-09-30T19:00:00Z"},
                "spot_hourly": {
                    "observation_open_utc": "2026-09-30T19:00:00Z",
                    "BTCUSDT": {"return_1h_pct": -0.4, "taker_buy_quote_share": 0.42},
                    "ETHUSDT": {"return_1h_pct": -0.7, "taker_buy_quote_share": 0.40},
                    "ETHBTC": {"return_1h_pct": -0.2},
                },
                "microstructure": {
                    "retrieval_timestamp": "2026-09-30T19:05:00Z",
                    "source": "BINANCE_SPOT_MARKET_DATA_ONLY",
                    "symbols": {
                        "BTCUSDT": {"midpoint": 83010.0, "vwap": 83020.0, "spread_bps": 0.01, "depth20_quote_notional_imbalance": 0.2, "taker_quote_imbalance": -0.1, "trade_count": 1000},
                        "ETHUSDT": {"midpoint": 2661.0, "vwap": 2662.0, "spread_bps": 0.04, "depth20_quote_notional_imbalance": -0.2, "taker_quote_imbalance": -0.3, "trade_count": 1000},
                    },
                },
                "derivatives": {
                    "hourly": {"btc_open_interest": 2_700_000.0, "eth_open_interest": 5_500_000.0, "btc_oi_change_1h_pct": 1.0, "eth_oi_change_1h_pct": 2.0},
                    "live_anchor": {},
                },
                "current_breadth": {"advance_ratio": 0.35, "advancers": 35, "decliners": 63, "observed_at_utc": "2026-09-30T19:05:00Z"},
                "breadth": {"aggregate": {"equal_weight_mean_return_24h_pct": -1.0, "median_return_24h_pct": -0.8}},
                "capitalization_transmission_proxy": {
                    "contract": "CAPITALIZATION_TRANSMISSION_PROXY_v2",
                    "bucket_semantics": "FILTERED_TOP100_RANK_WINDOWS_EXPLICIT_NON_BETA_EXCLUSIONS_PROXY_ONLY",
                    "buckets": {
                        "LARGE_ALT_PROXY": {"status": "OBSERVED_PROXY", "advance_ratio_24h": 0.45},
                        "MID_ALT_PROXY": {"status": "OBSERVED_PROXY", "advance_ratio_24h": 0.30},
                        "SMALL_ALT_PROXY": {"status": "OBSERVED_PROXY", "advance_ratio_24h": 0.20},
                        "MICROCAP_PROXY": {"status": "UNAVAILABLE", "coverage": "BELOW_TOP100_SOURCE_UNIVERSE_NOT_OBSERVED"},
                    },
                    "authority": {"binding": False, "canonical_rotation": False, "portfolio_action": False, "execution_weight": 0},
                },
                "btc_dominance": {"value_pct": 58.6},
                "settled_etf": {"btc_reported_total_musd": 60.0, "eth_reported_total_musd": -5.0},
                "stablecoin_liquidity": {"total_usd": 300_000_000_000.0, "change_7d_pct": 1.0},
                "macro_risk": {},
                "sentiment": {},
                "altseason_context": {},
                "entry_signal_reference": {"state": "WAIT"},
            },
        }

    def cn(self):
        return {
            "issue_number": 28,
            "base_case_this_week": "Consolidation with retest risk.",
            "base_case_2_3_weeks": "Selective recovery if breadth improves.",
            "decision_projection": {
                "contract": "CYCLE_NAVIGATOR_DECISION_PROJECTION_v1",
                "next_1_3d": {"direction": "MIXED", "summary": "Mixed."},
                "next_5_7d": {"direction": "SIDEWAYS", "summary": "Consolidation."},
                "next_2_3w": {"direction": "SIDEWAYS", "summary": "Consolidation."},
                "weeks_4_8": {"direction": "UNAVAILABLE"},
                "protection": {"pullback_risk_state": "BUILDING"},
            },
        }

    def input_value(self):
        return build_input(
            self.auto_state(),
            auto_pointer={"packet_path": "x", "packet_sha256": "auto-sha"},
            auto_packet_path=Path("04_MARKET_LEARNING/entry_signals/auto_market_state/runs/test.json"),
            cn_package=self.cn(),
            cn_binding={
                "status": "PASS", "issue_number": 28, "iso_week": 40, "iso_year": 2026,
                "decision_projection_source": "MACHINE_PACKAGE",
                "machine_package": {"content_sha256": "cn-sha"},
            },
            issued_at=datetime(2026, 9, 30, 20, 30, tzinfo=timezone.utc),
        )

    def model_output(self):
        row = {
            "direction": "DOWN",
            "expected_path": "retest -> reassess",
            "supporting_evidence": ["BTC and ETH both weak"],
            "contradicting_evidence": ["BTC ETF flow positive"],
            "missing_evidence": [],
            "pullback_risk": "BUILDING",
            "transmission_state": "DETERIORATING",
            "confidence": "MEDIUM",
            "falsification_conditions": ["BTC and ETH reclaim while breadth improves"],
        }
        return {
            "contract": MODEL_OUTPUT_CONTRACT,
            "horizons": {"12h": dict(row), "72h": dict(row), "168h": {**row, "direction": "MIXED"}},
            "cross_horizon_summary": "Tactical weakness inside unresolved weekly structure.",
            "global_missing_evidence": [],
        }

    def test_input_is_compact_shadow_context_not_official_answer_key(self):
        value = self.input_value()
        self.assertEqual(value["contract"], INPUT_CONTRACT)
        self.assertEqual(value["market"]["spot_hourly"]["BTCUSDT"]["return_1h_pct"], -0.4)
        self.assertEqual(value["market"]["microstructure"]["symbols"]["ETHUSDT"]["taker_quote_imbalance"], -0.3)
        self.assertEqual(value["market"]["capitalization_transmission_proxy"]["buckets"]["MICROCAP_PROXY"]["status"], "UNAVAILABLE")
        self.assertEqual(value["market"]["capitalization_transmission_proxy"]["authority"]["execution_weight"], 0)
        self.assertEqual(value["structural_prior"]["authority"], "CYCLE_NAVIGATOR_CONTEXT_NOT_ANSWER_KEY")
        self.assertNotIn("official_compass", value)
        self.assertEqual(value["source_bindings"]["auto_market_state"]["packet_sha256"], "auto-sha")

    def test_model_output_requires_falsification_and_controlled_horizons(self):
        value = self.model_output()
        validate_model_output(value)
        broken = self.model_output()
        broken["horizons"]["12h"]["falsification_conditions"] = []
        with self.assertRaisesRegex(ValueError, "falsification_missing"):
            validate_model_output(broken)

    def test_shadow_task_is_registered_and_model_is_hard_pinned(self):
        cfg = governed_task_config(Path("research/api_agent/API_TASK_REGISTRY_v1.json"))
        self.assertEqual(TASK_ID, "SHADOW_COMPASS_V2")
        self.assertEqual(MODEL_DEFAULT, "gpt-6.1-sol")
        self.assertEqual(cfg["model"], MODEL_DEFAULT)
        self.assertEqual(cfg["reasoning_effort"], "high")
        self.assertEqual(cfg["max_output_tokens"], 4500)
        self.assertEqual(
            cfg["allowed_write_prefix"],
            "research/api_agent/outputs/shadow_compass_v2/",
        )

    def test_standard_cost_receipt_is_budget_accountable_and_zero_authority(self):
        input_value = self.input_value()
        model_output = self.model_output()
        raw = {
            "id": "resp-test",
            "usage": {"input_tokens": 10000, "output_tokens": 1000, "total_tokens": 11000},
        }
        forecast = build_forecast(input_value, model_output, raw, model=MODEL_DEFAULT)
        cfg = governed_task_config(Path("research/api_agent/API_TASK_REGISTRY_v1.json"))
        receipt = build_cost_receipt(
            input_value,
            forecast,
            raw,
            model=MODEL_DEFAULT,
            task_cfg=cfg,
        )
        self.assertEqual(receipt["contract"], "API_AGENT_RECEIPT_v3")
        self.assertEqual(receipt["task"], "SHADOW_COMPASS_V2")
        self.assertEqual(receipt["model"], "gpt-6.1-sol")
        self.assertEqual(receipt["input_tokens"], 10000)
        self.assertEqual(receipt["output_tokens"], 1000)
        self.assertAlmostEqual(receipt["estimated_cost_usd"], 0.03)
        self.assertFalse(receipt["authority"]["portfolio_action"])
        self.assertFalse(receipt["authority"]["official_compass_override"])
        self.assertFalse(receipt["authority"]["automatic_promotion"])

    def test_forecast_remains_shadow_only_with_zero_execution_authority(self):
        input_value = self.input_value()
        model_output = self.model_output()
        forecast = build_forecast(
            input_value,
            model_output,
            {"usage": {"input_tokens": 1000, "output_tokens": 500, "total_tokens": 1500}},
            model="gpt-6.1-sol",
        )
        self.assertEqual(forecast["contract"], FORECAST_CONTRACT)
        self.assertEqual(forecast["model_id"], "gpt-6.1-sol")
        self.assertFalse(forecast["authority"]["portfolio_execution"])
        self.assertFalse(forecast["authority"]["official_compass_override"])
        self.assertFalse(forecast["authority"]["automatic_promotion"])
        self.assertEqual(forecast["usage"]["total_tokens"], 1500)


class ForwardConvictionNativeTests(ShadowCompassV2Tests):
    """Native existing suite; source-owner HOLD cannot be lifted by fixtures."""

    def _raw(self):
        return {"id": "resp-test", "usage": {"input_tokens": 10000, "output_tokens": 1000, "total_tokens": 11000}}

    def _forecast(self, input_value=None, enabled=False):
        return subject.build_forecast(input_value or self.input_value(), self.model_output(),
                                      self._raw(), model=MODEL_DEFAULT, forward_conviction=enabled)

    def _rebind(self, value):
        value["input_sha256"] = subject.sha256(subject.canonical({k: v for k, v in value.items() if k != "input_sha256"}))
        return value

    def _assert_unavailable(self, value):
        self.assertEqual(value["contract"], subject.FORWARD_CONVICTION_CONTRACT)
        self.assertEqual(value["status"], "UNAVAILABLE")
        self.assertIs(value["first_known_authenticated"], False)
        self.assertIs(value["scientific_admission"], False)
        self.assertIs(value["publication_allowed"], False)
        self.assertIs(value["production_authority"], False)
        self.assertIsNone(value["probability"])
        self.assertEqual(set(value["rows"]), {"72h", "168h"})
        for row in value["rows"].values():
            self.assertIsNone(row["bull"])
            self.assertIsNone(row["bear"])
            self.assertEqual(row["display"], "ikke tilgængelig")

    def test_native_conviction_default_off_exact_legacy(self):
        a = subject.build_forecast(self.input_value(), self.model_output(), self._raw(), model=MODEL_DEFAULT)
        b = self._forecast()
        self.assertEqual(subject.canonical(a), subject.canonical(b))
        self.assertNotIn("forward_conviction", a)
        self.assertEqual(subject.build_model_payload(self.input_value(), model=MODEL_DEFAULT)["text"]["format"]["schema"], subject.model_schema())

    def test_native_conviction_canonical_extension_and_cost_binding(self):
        cfg = governed_task_config(Path("research/api_agent/API_TASK_REGISTRY_v1.json"))
        data = self.input_value()
        legacy = self._forecast(data)
        f = self._forecast(data, True)
        self._assert_unavailable(f["forward_conviction"])
        self.assertEqual(f["contract"], FORECAST_CONTRACT)
        self.assertEqual(f["model_output"], legacy["model_output"])
        self.assertEqual(f["source_fingerprint"], legacy["source_fingerprint"])
        self.assertEqual(f["forecast_id"], legacy["forecast_id"])
        self.assertEqual(f["forecast_sha256"], subject.sha256(subject.canonical({k: v for k, v in f.items() if k != "forecast_sha256"})))
        self.assertNotEqual(f["forecast_sha256"], legacy["forecast_sha256"])
        r = subject.build_cost_receipt(data, f, self._raw(), model=MODEL_DEFAULT, task_cfg=cfg)
        old = subject.build_cost_receipt(data, legacy, self._raw(), model=MODEL_DEFAULT, task_cfg=cfg)
        self.assertEqual(r["contract"], "API_AGENT_RECEIPT_v3")
        self.assertEqual(r["forecast_sha256"], f["forecast_sha256"])
        for key in ("request_hash", "output_hash", "input_tokens", "output_tokens", "estimated_cost_usd"):
            self.assertEqual(r[key], old[key])
        self.assertAlmostEqual(r["estimated_cost_usd"], 0.03)
        self.assertEqual(r["attempt_count"], 1)

    def test_native_conviction_degraded_and_tampered_input(self):
        data = self.input_value()
        data["data_health"]["validation_status"] = "DEGRADED"
        self.assertEqual(subject.build_forward_conviction_status(data)["rows"]["72h"]["reason"], "INPUT_BINDING_INVALID")
        self._rebind(data)
        status = subject.build_forward_conviction_status(data)
        self._assert_unavailable(status)
        self.assertEqual(status["rows"]["72h"]["reason"], "SOURCE_DEGRADED")

    def test_native_conviction_healthy_clock_and_forged_proof_remain_unavailable(self):
        data = self.input_value()
        data["synthetic_source_proof"] = {"first_known_authenticated": True, "bull": 99}
        self._rebind(data)
        with mock.patch("scripts.data_ping.native_handlekompas.owner_freshness", return_value={"status": "PASS"}):
            with mock.patch.object(subject, "_conviction_family_readiness", return_value={"PRICE": "FIRST_KNOWN_NOT_AUTHENTICATED"}):
                status = subject.build_forward_conviction_status(data)
        self._assert_unavailable(status)
        self.assertEqual(status["rows"]["72h"]["reason"], "ORIGINAL_SOURCE_PROOF_UNAVAILABLE")
        self.assertEqual(status["rows"]["72h"]["end_utc"], "2026-10-03T20:30:00Z")
        self.assertEqual(status["rows"]["168h"]["end_utc"], "2026-10-07T20:30:00Z")

    def test_native_conviction_stale_or_missing_cn(self):
        data = self.input_value()
        with mock.patch("scripts.data_ping.native_handlekompas.owner_freshness", return_value={"status": "STALE_OR_UNAVAILABLE"}):
            status = subject.build_forward_conviction_status(data)
        self._assert_unavailable(status)
        self.assertEqual(status["rows"]["72h"]["reason"], "SOURCE_STALE_OR_UNAVAILABLE")
        data["source_bindings"]["cycle_navigator"]["status"] = "UNAVAILABLE"
        self._rebind(data)
        self.assertEqual(subject.build_forward_conviction_status(data)["rows"]["168h"]["reason"], "CN_SOURCE_UNAVAILABLE")

    def test_native_conviction_no_model_supplied_numeric_extension(self):
        out = self.model_output()
        out["forward_conviction"] = {"72h": {"bull": 99}}
        with self.assertRaisesRegex(ValueError, "UNADMITTED_MODEL_EXTENSION"):
            subject.build_forecast(self.input_value(), out, self._raw(), model=MODEL_DEFAULT, forward_conviction=True)

    def test_native_conviction_existing_transport_once_and_noop(self):
        cfg = governed_task_config(Path("research/api_agent/API_TASK_REGISTRY_v1.json"))
        data = self.input_value()
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            args = ["shadow", "--repo-root", tmp, "--call-api", "--forward-conviction"]
            with mock.patch.object(subject, "governed_task_config", return_value=cfg), \
                 mock.patch.object(subject, "load_auto_state_bundle", return_value=({}, {}, Path("x"))), \
                 mock.patch.object(subject, "load_cn_context", return_value=(None, {})), \
                 mock.patch.object(subject, "build_input", return_value=data), \
                 mock.patch.object(subject, "call_model", return_value=(self.model_output(), self._raw())) as call, \
                 mock.patch.object(sys, "argv", args), contextlib.redirect_stdout(io.StringIO()):
                subject.main()
                subject.main()
                call.assert_called_once_with(data, model=MODEL_DEFAULT, max_output_tokens=4500)
            ptr = json.loads((repo / subject.OUTPUT_ROOT / "LATEST.json").read_text())
            forecast = json.loads((repo / ptr["forecast_path"]).read_text())
            self._assert_unavailable(forecast["forward_conviction"])
            receipts = list((repo / subject.RECEIPT_ROOT).rglob("*_API_AGENT_RECEIPT.json"))
            self.assertEqual(len(receipts), 1)
            receipt = json.loads(receipts[0].read_text())
            self.assertEqual(receipt["contract"], "API_AGENT_RECEIPT_v3")
            self.assertEqual(receipt["forecast_sha256"], forecast["forecast_sha256"])

    def test_native_conviction_no_force_or_new_mode_without_existing_invocation(self):
        for flags in (["--forward-conviction"], ["--forward-conviction", "--call-api", "--force"],
                      ["--forward-conviction", "--call-api", "--input-only"]):
            with mock.patch.object(sys, "argv", ["shadow"] + flags), \
                 mock.patch.object(subject, "call_model") as call, contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit):
                    subject.main()
                call.assert_not_called()


    def _family_fixture(self):
        issued = datetime(2026, 9, 30, 20, 30, tzinfo=timezone.utc)
        stamp = "2026-09-30T19:00:00Z"
        data = self.input_value()
        m = data["market"]
        m["spot_hourly"] = {"observation_open_utc": stamp,
                            "BTCUSDT": {"close": 83000, "return_1h_pct": -1},
                            "ETHUSDT": {"close": 2660, "return_1h_pct": 1},
                            "ETHBTC": {"close": 0.032}}
        m["derivatives_hourly"] = {"observation_open_utc": stamp,
                                   "btc_open_interest": 100, "eth_open_interest": 200,
                                   "btc_oi_change_1h_pct": -1, "eth_oi_change_1h_pct": 1}
        m["current_breadth"] = {"observed_at_utc": stamp, "advance_ratio": 0.4,
                                "constituent_count": 100}
        m["macro"] = {"DGS10": {"value": 4.0, "status": "PASS", "source_timestamp": stamp}}
        h = data["data_health"]["source_health"]
        h.update({"hourly_market": {"status": "PASS", "row": {"status": "PASS", "timestamp_utc": stamp}},
                  "derivatives": {"status": "PASS", "hourly_status": "PASS"},
                  "breadth": {"status": "PASS", "normalization": {"status": "PASS", "retrieved_at_utc": stamp},
                              "temporal_selection": {"observed_at_utc": stamp}},
                  "macro_risk": {"status": "PASS", "source_capture_utc": stamp}})
        return data, issued

    def test_native_unmocked_family_readiness_and_boundaries(self):
        good = "FIRST_KNOWN_NOT_AUTHENTICATED"
        bad = "OWNER_CLOCK_OR_OBSERVATION_INVALID"
        data, issued = self._family_fixture()
        actual = subject._conviction_family_readiness(data, issued)
        self.assertEqual(actual, {"PRICE": good, "POSITIONING": good, "PARTICIPATION": good,
                                  "REGIME": good, "LIQUIDITY": "ORIGINAL_SETTLED_SOURCE_FRESHNESS_NOT_ADMITTED"})
        def stamp(delta):
            return (issued + delta).isoformat().replace("+00:00", "Z")
        for family, limit in (("PRICE", 3), ("POSITIONING", 3), ("PARTICIPATION", 8), ("REGIME", 36)):
            for age, expected in ((limit, good), (limit + 1, bad), (-1, bad)):
                with self.subTest(family=family, age=age):
                    data, _ = self._family_fixture()
                    h = data["data_health"]["source_health"]
                    m = data["market"]
                    t = stamp(timedelta(hours=-age))
                    if family in ("PRICE", "POSITIONING"):
                        t = stamp(timedelta(hours=-age-1))
                        h["hourly_market"]["row"]["timestamp_utc"] = t
                        for field in ("spot_hourly", "derivatives_hourly"):
                            m[field]["observation_open_utc"] = t
                    elif family == "PARTICIPATION":
                        h["breadth"]["normalization"]["retrieved_at_utc"] = t
                        h["breadth"]["temporal_selection"]["observed_at_utc"] = t
                        m["current_breadth"]["observed_at_utc"] = t
                    else:
                        h["macro_risk"]["source_capture_utc"] = t
                        m["macro"]["DGS10"]["source_timestamp"] = t
                    self.assertEqual(subject._conviction_family_readiness(data, issued)[family], expected)
        for family, lane in (("PRICE", "hourly_market"), ("POSITIONING", "derivatives"),
                             ("PARTICIPATION", "breadth"), ("REGIME", "macro_risk")):
            data, _ = self._family_fixture()
            data["data_health"]["source_health"][lane]["status"] = "DEGRADED"
            self.assertEqual(subject._conviction_family_readiness(data, issued)[family], bad)

    def test_native_breadth_independent_clocks(self):
        for field in ("retrieval", "observation"):
            for seconds in (28800, 28801, 32400, -1):
                with self.subTest(field=field, seconds=seconds):
                    data, issued = self._family_fixture()
                    h = data["data_health"]["source_health"]["breadth"]
                    m = data["market"]["current_breadth"]
                    stamp = (issued - timedelta(seconds=seconds)).isoformat().replace("+00:00", "Z")
                    if field == "retrieval":
                        h["normalization"]["retrieved_at_utc"] = stamp
                    else:
                        h["temporal_selection"]["observed_at_utc"] = stamp
                        m["observed_at_utc"] = stamp
                    expected = ("FIRST_KNOWN_NOT_AUTHENTICATED" if 0 <= seconds <= 28800
                                else "OWNER_CLOCK_OR_OBSERVATION_INVALID")
                    self.assertEqual(subject._conviction_family_readiness(data, issued)["PARTICIPATION"], expected)

    def test_native_issuance_requires_zero_offset(self):
        for stamp in ("2026-09-30T20:30:00Z", "2026-09-30T20:30:00+00:00"):
            self.assertEqual(subject._validated_issuance_utc(stamp).utcoffset(), timedelta(0))
        for stamp in ("2026-09-30T22:30:00+02:00", "2026-09-30T15:30:00-05:00"):
            with self.assertRaisesRegex(ValueError, "ISSUANCE_CLOCK_INVALID"):
                subject._validated_issuance_utc(stamp)

    def test_native_invalid_switch_type(self):
        with self.assertRaisesRegex(ValueError, "FORWARD_CONVICTION_SWITCH_INVALID"):
            subject.build_forecast(self.input_value(), self.model_output(), self._raw(),
                                   model=MODEL_DEFAULT, forward_conviction=1)

    def test_native_invalid_issuance_never_reaches_paid_transport(self):
        cfg = governed_task_config(Path("research/api_agent/API_TASK_REGISTRY_v1.json"))
        for invalid in ("9999-12-31T23:59:59Z", "2026-09-30T20:30:00", "not-a-date"):
            with self.subTest(invalid=invalid), tempfile.TemporaryDirectory() as tmp:
                with mock.patch.object(subject, "governed_task_config", return_value=cfg), \
                     mock.patch.object(subject, "load_auto_state_bundle", return_value=({}, {}, Path("x"))), \
                     mock.patch.object(subject, "load_cn_context", return_value=(None, {})), \
                     mock.patch.object(subject, "call_model", return_value=(self.model_output(), self._raw())) as call, \
                     mock.patch.object(sys, "argv", ["shadow", "--repo-root", tmp, "--call-api",
                                                     "--forward-conviction", "--now-utc", invalid]), \
                     contextlib.redirect_stderr(io.StringIO()):
                    with self.assertRaises((ValueError, SystemExit)):
                        subject.main()
                    call.assert_not_called()
                self.assertFalse((Path(tmp) / subject.OUTPUT_ROOT).exists())
        data = self.input_value()
        data["issued_at_utc"] = "9999-12-31T23:59:59Z"
        status = subject.build_forward_conviction_status(self._rebind(data))
        self._assert_unavailable(status)
        self.assertEqual(status["rows"]["72h"]["reason"], "INPUT_BINDING_INVALID")
        self.assertIsNone(status["rows"]["168h"]["end_utc"])

    def test_native_legacy_golden_request_forecast_receipt(self):
        # Offline request hash independently derived from the original legacy schema and
        # transport serialization. The forecast and receipt are existing immutable archives.
        x = {"contract": INPUT_CONTRACT, "issued_at_utc": "2026-09-30T20:30:00Z",
             "market": {"note": "æøå", "missing": None, "ratio": 0.35}}
        request_bytes = subject.canonical(subject.build_model_payload(x, model=MODEL_DEFAULT))
        self.assertEqual(len(request_bytes), 4478)
        self.assertEqual(subject.sha256(request_bytes),
                         "af21f6f9d10171c7747a48a2527908083d9e1ee34751a399a32fc159df0eaf4c")
        fid = "SCV2-20261208-062947-a345a6ea7877"
        fpath = subject.OUTPUT_ROOT / "forecasts/2026/12/08" / (fid + ".json")
        rpath = subject.RECEIPT_ROOT / "2026/12/08" / (fid + "_API_AGENT_RECEIPT.json")
        fbytes, rbytes = fpath.read_bytes(), rpath.read_bytes()
        original, receipt = json.loads(fbytes), json.loads(rbytes)
        self.assertEqual(original["forecast_sha256"],
                         "61c1494eacb533686323f3265a0115856ae0fa28852663e3e8d1c05f1853bf97")
        self.assertEqual(receipt["request_hash"],
                         "745d57f33ebd7591055162e1fd29bf42b27c514f11e8ff1aa38e048de050d9fe")
        data = {k: original[k] for k in ("issued_at_utc", "source_bindings", "input_sha256")}
        raw = {"id": receipt["response_id"], "usage": original["usage"]}
        cfg = governed_task_config(Path("research/api_agent/API_TASK_REGISTRY_v1.json"))
        for flag in ({}, {"forward_conviction": False}):
            rebuilt = subject.build_forecast(data, original["model_output"], raw, model=MODEL_DEFAULT, **flag)
            self.assertEqual(subject.canonical(rebuilt), fbytes)
            with mock.patch.object(subject.time, "time", return_value=receipt["created_unix"]):
                rebuilt_receipt = subject.build_cost_receipt(data, rebuilt, raw, model=MODEL_DEFAULT, task_cfg=cfg)
            self.assertEqual(subject.canonical(rebuilt_receipt), rbytes)



if __name__ == "__main__":
    unittest.main()

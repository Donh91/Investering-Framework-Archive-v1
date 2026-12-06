from __future__ import annotations

import unittest
from datetime import datetime, timezone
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

    def test_legacy_request_builder_and_transport_are_byte_identical(self):
        import json
        from unittest.mock import patch
        from scripts.learning import shadow_compass_v2 as original
        inp = self.input_value()
        payload = original.build_model_payload(inp, model=MODEL_DEFAULT, max_output_tokens=4500)
        self.assertEqual(payload["text"]["format"]["name"], "shadow_compass_v2_analysis")
        self.assertEqual(payload["text"]["format"]["schema"], original.model_schema())
        self.assertEqual(payload["input"], [{"role": "user", "content": [{"type": "input_text", "text": json.dumps(inp, sort_keys=True)}]}])
        self.assertEqual(payload["max_output_tokens"], 4500)
        self.assertEqual(payload["reasoning"], {"effort": "high"})
        self.assertIs(payload["store"], False)
        with patch.dict(original.os.environ, {"OPENAI_API_KEY": "offline-test-only"}):
            with patch.object(original.urllib.request, "urlopen") as mock:
                mock.return_value.__enter__.return_value.read.return_value = json.dumps(
                    {"status": "completed", "output_text": json.dumps(self.model_output())}
                ).encode()
                value, _ = original.call_model(inp, model=MODEL_DEFAULT, max_output_tokens=4500)
                req = mock.call_args.args[0]
                self.assertEqual(req.data, original.canonical(payload))
                self.assertEqual(req.method, "POST")
                self.assertEqual(value, self.model_output())
                self.assertEqual(mock.call_count, 1)


if __name__ == "__main__":
    unittest.main()

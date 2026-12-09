"""The CN weekly issuer renews the pullback risk state with the VDR_v1 floor (owner D1 2026-12-03).

Red-first against main 0af2130d, where the API-free issuer could only carry the state forward
(renewal NOT_RENEWED / NO_WEEKLY_RISK_ASSESSOR) and W50 still showed ELEVATED evaluated on 2026-11-02.
Fixtures: the REAL hash-bound W49 machine package and the committed hourly BTC tape.
"""
import ast
import copy
import json
import unittest
from datetime import datetime, timezone
from pathlib import Path

from scripts.cycle_navigator import daily_price_journey as cn_origin
from scripts.cycle_navigator import weekly_offline_issuer as issuer
from scripts.cycle_navigator.build_weekly_cycle_navigator import weekly_risk_renewal
from scripts.cycle_navigator.weekly_offline_issuer import VDR_PUBLIC_COPY, build_offline_value
from scripts.data_ping import native_handlekompas as nh

REPO = Path(__file__).resolve().parents[2]
UTC = timezone.utc
ISSUE_CLOCK = datetime(2026, 12, 7, 10, 31, tzinfo=UTC)


def real_package(week):
    return json.loads((REPO / f"05_CYCLE_NAVIGATOR/weekly/2026/W{week:02d}/CYCLE_NAVIGATOR_MACHINE_PACKAGE.json").read_bytes())


def w50_inputs():
    weekly = {
        "contract": "WEEKLY_RAW_CALIBRATION_PACK_v3", "readiness": "READY", "iso_year": 2026, "iso_week": 49,
        "source_capture_paths": ["03_DAILY_CAPTURE_LOGS/captures/2026/W49/fixture.json"],
        "hourly_gap_diagnostics": {"observed_hours": 168, "missing_hour_count": 0},
        "hourly_sequence": {
            "btc": {"week_range": {"open": 58000.0, "high": 61500.0, "low": 52200.0, "close": 55000.0}},
            "eth": {"week_range": {"open": 1650.0, "high": 1726.0, "low": 1505.9, "close": 1580.0}}}}
    baseline = {"status": "READY", "target_iso_year": 2026, "target_iso_week": 50, "anchor_contiguous": True,
                "assets": {"BTC": {"status": "READY", "low": 50000.0, "high": 60000.0},
                           "ETH": {"status": "READY", "low": 1400.0, "high": 1750.0}}}
    return {"completed_week_hourly_capture": weekly, "master_monday_pointer": {"iso_year": 2026, "iso_week": 49}}, baseline


def issue_w50(risk_renewal, *, as_of=ISSUE_CLOCK, previous=None):
    context, baseline = w50_inputs()
    origin = cn_origin.origin_for_week_dir(REPO, "05_CYCLE_NAVIGATOR/weekly/2026/W49", 37)
    return build_offline_value(context, baseline, previous or real_package(49), 2026, 50, 38, 37,
                               protection_origin=origin, as_of=as_of, risk_renewal=risk_renewal)


def w50_vdr():
    return weekly_risk_renewal(REPO, 2026, 50)


class RenewedTest(unittest.TestCase):
    def test_w50_is_renewed_high_by_the_deterministic_rule_not_inherited_elevated(self):
        value = issue_w50(w50_vdr())
        protection = value["decision_projection"]["protection"]
        self.assertEqual(protection["pullback_risk_state"], "HIGH")
        self.assertEqual(protection["state_basis"], "RENEWED_BY_DETERMINISTIC_RULE")
        self.assertEqual(protection["state_basis"], cn_origin.DETERMINISTIC_RENEWAL_BASIS)
        self.assertIsNone(protection["inherited_from_issue_number"])
        self.assertEqual(protection["risk_last_evaluated_at_utc"], "2026-12-07T10:31:00Z")
        self.assertEqual(protection["risk_age_days"], 0)
        self.assertEqual(protection["risk_origin"], {"status": "RESOLVED", "method": "EVALUATED_THIS_ISSUE",
                                                     "chain_issue_numbers": [38], "issues_carried": 0})
        renewal = protection["renewal"]
        self.assertEqual((renewal["status"], renewal["reason"], renewal["method"]), ("RENEWED", None, "VDR_v1"))
        self.assertEqual(renewal["data_as_of_utc"], "2026-12-07T00:00:00Z")
        self.assertEqual(round(renewal["inputs"]["drawdown_30d_pct"], 2), -39.07)
        self.assertEqual((protection["confidence_quality"], protection["eta_window"], protection["distribution_risk"]),
                         ("LOW", "UNAVAILABLE", "UNKNOWN"))
        self.assertLessEqual(len(protection["drivers"]), 4)

    def test_every_consumer_reads_it_as_evaluated_not_inherited(self):
        value = issue_w50(w50_vdr())
        self.assertFalse(cn_origin.protection_inherited(value, require_projection_contract=False))
        self.assertEqual(cn_origin.protection_state_basis(value, require_projection_contract=False),
                         "RENEWED_BY_DETERMINISTIC_RULE")
        self.assertFalse(nh._cn_protection_inherited(value))

    def test_public_copy_passes_the_public_filter_and_is_translated(self):
        value = issue_w50(w50_vdr())
        protection = value["decision_projection"]["protection"]
        self.assertIsNotNone(cn_origin.validated_public_copy(protection, 2026, 50))
        pairs = {x["en"]: x["da"] for x in value["public_translations"]}
        for key in ("summary", "watch_for", "weakens_if"):
            self.assertIn(protection["public_explanation"][key], pairs)
        for state, copy_pairs in VDR_PUBLIC_COPY.items():
            fake = {"pullback_risk_state": state, "pullback_class": "x", "public_explanation": {
                "contract": "CN_PUBLIC_PROTECTION_COPY_v1", "summary": copy_pairs[0][0], "watch_for": copy_pairs[1][0],
                "weakens_if": copy_pairs[2][0], "onset_start_day": None, "onset_end_day": None}}
            self.assertIsNotNone(cn_origin.validated_public_copy(fake, 2026, 50), state)

    def test_readable_text_names_the_rule_and_its_inputs(self):
        text = issue_w50(w50_vdr())["readable_markdown"]
        self.assertIn("## Pullback risk", text)
        self.assertIn("HIGH, renewed in this issue by the deterministic price-only rule VDR_v1 (uncalibrated)", text)

    def test_forecasts_and_bands_are_untouched_by_the_renewal(self):
        with_vdr, without = issue_w50(w50_vdr()), issue_w50(None)
        encode = lambda x: json.dumps(x, sort_keys=True).encode()
        for key in ("forecast_freeze", "evaluation", "market_state", "base_case_this_week"):
            self.assertEqual(encode(with_vdr[key]), encode(without[key]), key)
        a, b = copy.deepcopy(with_vdr["decision_projection"]), copy.deepcopy(without["decision_projection"])
        a.pop("protection"), b.pop("protection")
        self.assertEqual(encode(a), encode(b))


class NotRenewedTest(unittest.TestCase):
    def test_unavailable_rule_carries_the_state_and_says_why(self):
        unavailable = issuer.vdr_renew(REPO, datetime(2026, 11, 2, tzinfo=UTC))
        protection = issue_w50(unavailable)["decision_projection"]["protection"]
        self.assertEqual(protection["pullback_risk_state"], real_package(49)["decision_projection"]["protection"]["pullback_risk_state"])
        self.assertEqual(protection["state_basis"], "INHERITED_FROM_PRIOR_ISSUE")
        self.assertEqual(protection["inherited_from_issue_number"], 33)
        self.assertEqual(protection["renewal"]["status"], "NOT_RENEWED")
        self.assertEqual(protection["renewal"]["reason"], "DETERMINISTIC_RULE_UNAVAILABLE")
        self.assertIn(protection["renewal"]["reason"], cn_origin.RENEWAL_REASONS)

    def test_a_record_for_another_week_or_a_forged_state_is_never_consumed(self):
        good = w50_vdr()
        w49 = weekly_risk_renewal(REPO, 2026, 49)
        bad_state = dict(good, pullback_risk_state="CONFIRMED")
        bad_method = dict(good, method="PAID_v1")
        bad_contract = dict(good, contract="X")
        bad_inputs = dict(good, inputs=dict(good["inputs"], drawdown_30d_pct=float("nan")))
        for bad in (w49, bad_state, bad_method, bad_contract, bad_inputs, "HIGH", ["HIGH"]):
            protection = issue_w50(bad)["decision_projection"]["protection"]
            self.assertEqual(protection["state_basis"], "INHERITED_FROM_PRIOR_ISSUE")
            self.assertEqual(protection["renewal"]["reason"], "DETERMINISTIC_RULE_UNAVAILABLE")

    def test_no_renewal_supplied_keeps_the_existing_behaviour(self):
        protection = issue_w50(None)["decision_projection"]["protection"]
        self.assertEqual(protection["renewal"], {"status": "NOT_RENEWED", "reason": "NO_WEEKLY_RISK_ASSESSOR"})
        self.assertNotIn("## Pullback risk", issue_w50(None)["readable_markdown"])


class NextWeekTest(unittest.TestCase):
    def test_after_a_renewed_issue_an_unavailable_week_carries_from_that_issue(self):
        renewed = issue_w50(w50_vdr())
        renewed["contract"] = "CYCLE_NAVIGATOR_MACHINE_PACKAGE_v1"
        renewed["generated_unix"] = int(ISSUE_CLOCK.timestamp())
        renewed["forecast_freeze"] = real_package(49)["forecast_freeze"] | renewed["forecast_freeze"]
        context, baseline = w50_inputs()
        context["completed_week_hourly_capture"]["iso_week"] = 50
        context["master_monday_pointer"]["iso_week"] = 50
        baseline["target_iso_week"] = 51
        later = datetime(2026, 12, 14, 10, 31, tzinfo=UTC)
        value = build_offline_value(context, baseline, renewed, 2026, 51, 39, 38, as_of=later,
                                    risk_renewal={"status": "UNAVAILABLE", "reason": "MISSING_HOUR"})
        protection = value["decision_projection"]["protection"]
        self.assertEqual(protection["pullback_risk_state"], "HIGH")
        self.assertEqual(protection["state_basis"], "INHERITED_FROM_PRIOR_ISSUE")
        self.assertEqual(protection["inherited_from_issue_number"], 38)
        self.assertEqual(protection["risk_last_evaluated_at_utc"], "2026-12-07T10:31:00Z")
        self.assertEqual(protection["risk_age_days"], 7)
        self.assertEqual(protection["renewal"]["detail"], "MISSING_HOUR")


class PublisherWiringTest(unittest.TestCase):
    def test_the_publisher_passes_the_week_renewal_to_the_issuer(self):
        source = (REPO / "scripts/cycle_navigator/build_weekly_cycle_navigator.py").read_text()
        calls = [n for n in ast.walk(ast.parse(source)) if isinstance(n, ast.Call)
                 and getattr(n.func, "id", None) == "build_offline_value"]
        self.assertEqual(len(calls), 1)
        self.assertIn("risk_renewal", {k.arg for k in calls[0].keywords})
        record = w50_vdr()
        self.assertEqual((record["as_of_utc"], record["status"]), ("2026-12-07T00:00:00Z", "EVALUATED"))


if __name__ == "__main__":
    unittest.main()

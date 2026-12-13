"""VDR_v1 runs in SHADOW beside the CN weekly issue; the official pullback risk state is untouched.

DOT disposition on #2496 (Bridge #212/7553925346): owner D1 names the destination, but D2 (RISK_STATE_BRIER_v1
promotion_rule) calls VDR replacing the inherited state an official-output change that needs four valid scored
weeks and a retrospective adjudication, never an automatic switch. So the publisher writes one write-once VDR
shadow file per forecast week, evaluated at that week's Monday 00:00Z with the knowledge cutoff at the
publication slot clock, and binds its hash into the source manifest. Publication, bands, actions, public copy
and the protection state stay exactly as on main.

Red-first against #2496 head 9d252d76, whose issuer replaced the carried state with the VDR state.
Fixtures: the REAL hash-bound W49 machine package and the committed hourly BTC tape.
"""
import ast
import inspect
import json
import unittest
from datetime import datetime, timezone
from pathlib import Path

from scripts.cycle_navigator import daily_price_journey as cn_origin
from scripts.cycle_navigator import weekly_offline_issuer as issuer
from scripts.cycle_navigator.build_weekly_cycle_navigator import weekly_risk_shadow
from scripts.cycle_navigator.weekly_offline_issuer import build_offline_value
from scripts.data_ping import native_handlekompas as nh

REPO = Path(__file__).resolve().parents[2]
PUBLISHER = REPO / "scripts/cycle_navigator/build_weekly_cycle_navigator.py"
UTC = timezone.utc
ISSUE_CLOCK = datetime(2026, 12, 7, 10, 31, tzinfo=UTC)
FAR = datetime(2100, 1, 1, tzinfo=UTC)


def real_package(week):
    return json.loads((REPO / f"05_CYCLE_NAVIGATOR/weekly/2026/W{week:02d}/CYCLE_NAVIGATOR_MACHINE_PACKAGE.json").read_bytes())


def issue_w50():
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
    context = {"completed_week_hourly_capture": weekly, "master_monday_pointer": {"iso_year": 2026, "iso_week": 49}}
    origin = cn_origin.origin_for_week_dir(REPO, "05_CYCLE_NAVIGATOR/weekly/2026/W49", 37)
    return build_offline_value(context, baseline, real_package(49), 2026, 50, 38, 37,
                               protection_origin=origin, as_of=ISSUE_CLOCK)


def publisher_calls(name):
    return [n for n in ast.walk(ast.parse(PUBLISHER.read_text())) if isinstance(n, ast.Call)
            and (getattr(n.func, "id", None) == name or getattr(n.func, "attr", None) == name)]


class OfficialStateUntouchedTest(unittest.TestCase):
    def test_the_issuer_takes_no_risk_renewal_input(self):
        self.assertNotIn("risk_renewal", inspect.signature(build_offline_value).parameters)
        self.assertFalse(hasattr(issuer, "VDR_PUBLIC_COPY"))
        self.assertFalse(hasattr(cn_origin, "DETERMINISTIC_RENEWAL_BASIS"))
        self.assertNotIn("DETERMINISTIC_RULE_UNAVAILABLE", cn_origin.RENEWAL_REASONS)

    def test_w50_keeps_the_carried_state_its_age_and_main_copy(self):
        value = issue_w50()
        protection = value["decision_projection"]["protection"]
        carried = real_package(49)["decision_projection"]["protection"]["pullback_risk_state"]
        self.assertEqual(protection["pullback_risk_state"], carried)
        self.assertEqual(protection["state_basis"], "INHERITED_FROM_PRIOR_ISSUE")
        self.assertEqual(protection["inherited_from_issue_number"], 33)
        self.assertEqual(protection["renewal"], {"status": "NOT_RENEWED", "reason": "NO_WEEKLY_RISK_ASSESSOR"})
        self.assertTrue(cn_origin.protection_inherited(value, require_projection_contract=False))
        self.assertTrue(nh._cn_protection_inherited(value))
        self.assertNotIn("VDR", value["readable_markdown"])
        self.assertNotIn("VDR", json.dumps(value["public_translations"]))


class WeekShadowTest(unittest.TestCase):
    def test_the_week_shadow_is_evaluated_at_its_monday_and_carries_both_clocks(self):
        record = weekly_risk_shadow(REPO, 2026, 50, knowledge_cutoff=FAR, issued_at=FAR)
        self.assertEqual((record["mode"], record["status"], record["pullback_risk_state"]), ("SHADOW", "EVALUATED", "HIGH"))
        self.assertEqual(record["forecast_week"], "2026-W50")
        self.assertEqual(record["clocks"]["bar_window_end_utc"], "2026-12-07T00:00:00Z")
        self.assertEqual(record["clocks"]["knowledge_cutoff_utc"], "2100-01-01T00:00:00Z")
        self.assertRegex(record["clocks"]["input_commit"], r"^[0-9a-f]{40}$")
        self.assertFalse(record["authority"]["official_output"])
        self.assertFalse(record["authority"]["automatic_promotion"])


class PublisherWiringTest(unittest.TestCase):
    def test_the_issuer_call_carries_no_vdr_input(self):
        calls = publisher_calls("build_offline_value")
        self.assertEqual(len(calls), 1)
        self.assertNotIn("risk_renewal", {k.arg for k in calls[0].keywords})

    def test_the_shadow_is_cut_off_at_the_publication_slot_clock(self):
        calls = publisher_calls("weekly_risk_shadow")
        self.assertEqual(len(calls), 1)
        cutoff = {k.arg: k.value for k in calls[0].keywords}["knowledge_cutoff"]
        self.assertEqual((getattr(cutoff.func, "id", None), [getattr(a, "id", None) for a in cutoff.args]),
                         ("parse_utc", ["slot"]))

    def test_the_shadow_file_is_written_once_and_bound_into_the_source_manifest(self):
        # Write-once persistence and its manifest row: test_cn_vdr_shadow_publication_boundary_v1 (DOT CP03).
        source = PUBLISHER.read_text()
        self.assertEqual(len(publisher_calls("vdr_shadow_persist")), 1)
        self.assertIn('source_manifest["risk_shadow"] = vdr_shadow_persist(', source)
        self.assertEqual(publisher_calls("vdr_shadow_bytes"), [])
        self.assertEqual(issuer.VDR_SHADOW_FILE, "CYCLE_NAVIGATOR_RISK_SHADOW_VDR.json")


if __name__ == "__main__":
    unittest.main()

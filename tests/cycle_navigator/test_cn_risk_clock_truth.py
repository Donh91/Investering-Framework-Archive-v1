"""CN repair item 1, risk-clock truth (label-only). Red-first against main 977a24b0.

Fixtures are the REAL hash-bound weekly machine packages W44-W49 on main. Before this change:
- issuing W50 from the real W49 package declared inherited_from_issue_number 35 and carried no age or renewal
  fields, although the state was last evaluated in issue 33 (W45, 2026-11-02T08:19:08Z);
- the Compass origin walk reported the W49 chain as [37, 35, 34, 33] with issues_carried 3 (issue 36 skipped).
"""
import copy
import hashlib
import json
import shutil
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from scripts.cycle_navigator import daily_price_journey as cn_origin
from scripts.cycle_navigator.weekly_offline_issuer import build_offline_value
from scripts.data_ping import native_handlekompas as nh

REPO = Path(__file__).resolve().parents[2]
UTC = timezone.utc
W45_EVALUATED_AT = "2026-11-02T08:19:08Z"
LABEL_KEYS = {"state_basis", "inherited_from_issue_number", "risk_last_evaluated_at_utc", "risk_age_days",
              "risk_age_as_of_utc", "renewal", "risk_origin"}


def week_dir(week):
    return f"05_CYCLE_NAVIGATOR/weekly/2026/W{week:02d}"


def real_package(week):
    return json.loads((REPO / week_dir(week) / "CYCLE_NAVIGATOR_MACHINE_PACKAGE.json").read_bytes())


def w50_inputs():
    """Completed W49 source week and a W50 baseline. Synthetic prices: the W49 week is not complete on main yet,
    and the risk clock must not depend on them."""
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
    return context, baseline


ISSUE_CLOCK = datetime(2026, 12, 7, 8, 5, tzinfo=UTC)


def issue_w50(origin, as_of=ISSUE_CLOCK, previous=None):
    context, baseline = w50_inputs()
    return build_offline_value(context, baseline, previous or real_package(49), 2026, 50, 38, 37,
                               protection_origin=origin, as_of=as_of)


class OriginWalkTest(unittest.TestCase):
    def test_real_w49_chain_includes_issue_36_and_counts_four_carried_issues(self):
        origin = cn_origin.origin_for_week_dir(REPO, week_dir(49), 37)
        self.assertEqual(origin["status"], "RESOLVED")
        self.assertEqual(origin["issue_number"], 33)
        self.assertEqual(origin["evaluated_at_utc"], W45_EVALUATED_AT)
        self.assertEqual(origin["chain_issue_numbers"], [37, 36, 35, 34, 33])
        self.assertEqual(origin["issues_carried"], 4)

    def test_compass_walk_is_the_shared_walk(self):
        raw = (REPO / week_dir(49) / "CYCLE_NAVIGATOR_MACHINE_PACKAGE.json").read_bytes()
        binding = {"status": "PASS", "iso_year": 2026, "iso_week": 49,
                   "machine_package": {"content_sha256": hashlib.sha256(raw).hexdigest()}}
        compass = nh.cn_protection_origin(json.loads(raw), binding, REPO)
        self.assertEqual(compass, cn_origin.origin_for_week_dir(REPO, week_dir(49), 37))
        self.assertEqual((compass["chain_issue_numbers"], compass["issues_carried"]), ([37, 36, 35, 34, 33], 4))

    def test_w46_w47_without_state_basis_count_as_carried_by_their_method(self):
        for week in (46, 47):
            package = real_package(week)
            self.assertNotIn("state_basis", package["decision_projection"]["protection"])
            self.assertTrue(cn_origin.protection_inherited(package), week)
        self.assertFalse(cn_origin.protection_inherited(real_package(45)))

    def test_prior_week_dir_must_be_hash_bound_and_match_the_issue(self):
        self.assertEqual(cn_origin.origin_for_week_dir(REPO, week_dir(49), 36)["reason"], "PRIOR_ISSUE_NOT_HASH_BOUND")
        self.assertEqual(cn_origin.origin_for_week_dir(REPO, "../W49", 37)["reason"], "PRIOR_WEEK_DIR_INVALID")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for week in (45, 46, 47, 48, 49):
                shutil.copytree(REPO / week_dir(week), root / week_dir(week),
                                ignore=lambda d, names: [n for n in names if n not in {
                                    "CYCLE_NAVIGATOR_MACHINE_PACKAGE.json", "CYCLE_NAVIGATOR_DELIVERY_POINTER.json"}])
            self.assertEqual(cn_origin.origin_for_week_dir(root, week_dir(49), 37)["issues_carried"], 4)
            (root / week_dir(48) / "CYCLE_NAVIGATOR_DELIVERY_POINTER.json").unlink()
            origin = cn_origin.origin_for_week_dir(root, week_dir(49), 37)
            self.assertEqual((origin["status"], origin["reason"]), ("UNRESOLVED", "PRIOR_ISSUE_NOT_FOUND_HASH_BOUND"))


class IssuerRiskClockTest(unittest.TestCase):
    def test_w50_from_real_w49_reports_origin_33_not_renewed_and_its_age(self):
        protection = issue_w50(cn_origin.origin_for_week_dir(REPO, week_dir(49), 37))["decision_projection"]["protection"]
        self.assertEqual(protection["state_basis"], "INHERITED_FROM_PRIOR_ISSUE")
        self.assertEqual(protection["inherited_from_issue_number"], 33)
        self.assertEqual(protection["risk_last_evaluated_at_utc"], W45_EVALUATED_AT)
        self.assertEqual(protection["renewal"], {"status": "NOT_RENEWED", "reason": "NO_WEEKLY_RISK_ASSESSOR"})
        self.assertGreaterEqual(protection["risk_age_days"], 7)
        self.assertEqual(protection["risk_age_days"], 34)
        self.assertEqual(protection["risk_age_as_of_utc"], "2026-12-07T08:05:00Z")
        self.assertEqual(protection["risk_origin"]["status"], "RESOLVED")
        self.assertEqual(protection["risk_origin"]["chain_issue_numbers"], [38, 37, 36, 35, 34, 33])
        self.assertEqual(protection["risk_origin"]["issues_carried"], 5)

    def test_label_only_no_forecast_number_or_risk_state_changes(self):
        prior = real_package(49)
        with_origin = issue_w50(cn_origin.origin_for_week_dir(REPO, week_dir(49), 37))
        without = issue_w50(None, as_of=None)
        encode = lambda x: json.dumps(x, sort_keys=True, separators=(",", ":")).encode()
        for key in set(with_origin) - {"decision_projection"}:
            self.assertEqual(encode(with_origin[key]), encode(without[key]), key)
        a, b = copy.deepcopy(with_origin["decision_projection"]), copy.deepcopy(without["decision_projection"])
        for projection in (a, b):
            for key in LABEL_KEYS:
                projection["protection"].pop(key)
        self.assertEqual(encode(a), encode(b))
        for key in ("pullback_risk_state", "pullback_class", "distribution_risk", "public_explanation"):
            self.assertEqual(with_origin["decision_projection"]["protection"][key],
                             prior["decision_projection"]["protection"][key], key)

    def test_inherited_risk_is_never_relabelled_fresh(self):
        for origin in (cn_origin.origin_for_week_dir(REPO, week_dir(49), 37), None,
                       {"status": "UNRESOLVED", "reason": "PRIOR_ISSUE_NOT_HASH_BOUND", "chain_issue_numbers": []}):
            protection = issue_w50(origin)["decision_projection"]["protection"]
            self.assertEqual(protection["state_basis"], "INHERITED_FROM_PRIOR_ISSUE")
            self.assertEqual(protection["renewal"]["status"], "NOT_RENEWED")

    def test_supplied_unresolved_walk_never_falls_back_to_the_wrong_declaration(self):
        protection = issue_w50({"status": "UNRESOLVED", "reason": "PRIOR_ISSUE_NOT_HASH_BOUND",
                                "chain_issue_numbers": []})["decision_projection"]["protection"]
        self.assertIsNone(protection["inherited_from_issue_number"])
        self.assertIsNone(protection["risk_last_evaluated_at_utc"])
        self.assertIsNone(protection["risk_age_days"])
        self.assertEqual(protection["risk_origin"], {"status": "UNRESOLVED", "reason": "PRIOR_ISSUE_NOT_HASH_BOUND"})

    def test_an_origin_walked_from_another_issue_is_rejected(self):
        protection = issue_w50(cn_origin.origin_for_week_dir(REPO, week_dir(48), 36))["decision_projection"]["protection"]
        self.assertIsNone(protection["inherited_from_issue_number"])
        self.assertEqual(protection["risk_origin"]["reason"], "ORIGIN_NOT_FOR_PRIOR_ISSUE")

    def test_prior_issued_by_offline_method_without_state_basis_is_not_an_evaluation(self):
        # The real W47 package (#35) predates state_basis. The old rule took it as the evaluating issue (35).
        context, baseline = w50_inputs()
        w47 = real_package(47)
        protection = build_offline_value(context, baseline, w47, 2026, 50, 36, 35)["decision_projection"]["protection"]
        self.assertNotEqual(protection["inherited_from_issue_number"], 35)
        self.assertIsNone(protection["inherited_from_issue_number"])
        self.assertEqual(protection["risk_origin"]["reason"], "PRIOR_CARRIED_STATE_ORIGIN_UNKNOWN")
        walked = cn_origin.origin_for_week_dir(REPO, week_dir(47), 35)
        protection = build_offline_value(context, baseline, w47, 2026, 50, 36, 35,
                                         protection_origin=walked)["decision_projection"]["protection"]
        self.assertEqual(protection["inherited_from_issue_number"], 33)
        self.assertEqual(protection["risk_last_evaluated_at_utc"], W45_EVALUATED_AT)

    def test_prior_that_evaluated_the_state_is_the_origin(self):
        context, baseline = w50_inputs()
        w45 = real_package(45)
        protection = build_offline_value(context, baseline, w45, 2026, 50, 34, 33,
                                         as_of=ISSUE_CLOCK)["decision_projection"]["protection"]
        self.assertEqual(protection["inherited_from_issue_number"], 33)
        self.assertEqual(protection["risk_last_evaluated_at_utc"], W45_EVALUATED_AT)
        self.assertEqual(protection["risk_origin"]["method"], "PRIOR_ISSUE_EVALUATED")
        self.assertEqual(protection["renewal"]["status"], "NOT_RENEWED")

    def test_unknown_or_future_clock_has_no_age(self):
        origin = cn_origin.origin_for_week_dir(REPO, week_dir(49), 37)
        self.assertIsNone(issue_w50(origin, as_of=None)["decision_projection"]["protection"]["risk_age_days"])
        future = datetime(2026, 11, 1, tzinfo=UTC)
        self.assertIsNone(issue_w50(origin, as_of=future)["decision_projection"]["protection"]["risk_age_days"])

    def test_renewal_codes_are_the_registered_enums(self):
        self.assertEqual(cn_origin.RENEWAL_STATUSES, ("RENEWED", "NOT_RENEWED"))
        self.assertEqual(cn_origin.RENEWAL_REASONS, ("NO_WEEKLY_RISK_ASSESSOR", "SLOT_UNUSED", "BUDGET_BLOCKED",
                                              "LEDGER_UNREADABLE", "DETERMINISTIC_RULE_UNAVAILABLE", "UNKNOWN"))
        self.assertEqual(cn_origin.renewal_reason(real_package(49)), "NO_WEEKLY_RISK_ASSESSOR")
        self.assertEqual(cn_origin.renewal_reason(real_package(45)), "UNKNOWN")
        stated = real_package(49)
        stated["decision_projection"]["protection"]["renewal"] = {"status": "NOT_RENEWED", "reason": "BUDGET_BLOCKED"}
        self.assertEqual(cn_origin.renewal_reason(stated), "BUDGET_BLOCKED")
        stated["decision_projection"]["protection"]["renewal"]["reason"] = "MADE_UP"
        self.assertEqual(cn_origin.renewal_reason(stated), "NO_WEEKLY_RISK_ASSESSOR")


if __name__ == "__main__":
    unittest.main()

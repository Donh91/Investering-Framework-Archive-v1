"""Offline source-bound seven-day CN publisher regression and adversarial guards."""
import copy
import unittest
from pathlib import Path
from scripts.cycle_navigator import build_weekly_cycle_navigator
from scripts.cycle_navigator.weekly_offline_issuer import build_offline_value, check_prior_range_score, METHOD
from scripts.cycle_navigator.daily_price_journey import validate_daily_path, validate_daily_range_plan, daily_product_acceptance
from datetime import datetime, timezone


def fixtures():
    prior = {
        "contract": "CYCLE_NAVIGATOR_MACHINE_PACKAGE_v1", "issue_number": 33,
        "forecast_freeze": {
            "btc_range_low": 72000, "btc_range_high": 84000,
            "eth_range_low": 2000, "eth_range_high": 2500,
            "ethbtc_condition": "weak", "breadth_condition": "not confirmed",
            "structural_calls": ["a", "b", "c", "d", "e"],
            "intraday_map": {"day_1_2":"BTC $72000–$84000; ETH $2000–$2500",
                             "day_3_4":"BTC $72000–$84000; ETH $2000–$2500",
                             "day_5_7":"BTC $72000–$84000; ETH $2000–$2500"},
        },
        "decision_projection": {
            "next_21_30d": {"scenarios":[]}, "weeks_4_8": {},
            "protection": {"public_explanation":{
                "contract":"CN_PUBLIC_PROTECTION_COPY_v1",
                "summary":"Volatility remains elevated and source confirmation incomplete.",
                "watch_for":"Watch whether price holds and participation broadens.",
                "weakens_if":"Risk eases if price resilience and breadth recover together.",
                "onset_start_day":None,"onset_end_day":None
            }}
        }}
    weekly = {
        "contract":"WEEKLY_RAW_CALIBRATION_PACK_v3","readiness":"READY",
        "iso_year":2026,"iso_week":45,
        "source_capture_paths":["03_DAILY_CAPTURE_LOGS/captures/2026/W45/real.json"],
        "hourly_gap_diagnostics":{"observed_hours":168,"missing_hour_count":0},
        "hourly_sequence":{
            "btc":{"week_range":{"open":78354.01,"high":81196.01,"low":73510,"close":74851.44}},
            "eth":{"week_range":{"open":2275.3,"high":2450,"low":2060,"close":2127.46}}}}
    baseline = {
        "status":"READY","target_iso_year":2026,"target_iso_week":46,
        "anchor_contiguous":True,
        "assets":{"BTC":{"status":"READY","low":71200,"high":76200},
                  "ETH":{"status":"READY","low":1960,"high":2180}}}
    context={"completed_week_hourly_capture":weekly,"master_monday_pointer":{"iso_year":2026,"iso_week":45}}
    return context, baseline, prior


class OfflineIssuerTest(unittest.TestCase):
    def test_source_week_generates_seven_independent_btc_eth_points(self):
        v=build_offline_value(*fixtures(),2026,46,34,33)
        self.assertEqual(v["issue_number"],34)
        self.assertEqual(v["status"],"DEGRADED")
        self.assertEqual(len(v["evaluation"]["parameter_scores"]),12)
        self.assertEqual(v["evaluation"]["structural_score"],None)
        f=v["forecast_freeze"]
        validate_daily_path(f["daily_price_path"],f,2026,46)
        validate_daily_range_plan(f["daily_range_plan"],f,2026,46)
        for a in ("BTC","ETH"):
            path=f["daily_price_path"][a]["points"]
            range_=f["daily_range_plan"][a]["points"]
            self.assertEqual(len(path),7)
            self.assertEqual(len(range_),7)
            self.assertEqual([p["day"] for p in path],list(range(1,8)))
            self.assertGreater(len(set(p["expected_close"] for p in path)),3)
            self.assertEqual([(x["low"],x["high"]) for x in path],[(x["low"],x["high"]) for x in range_])
        receipt=daily_product_acceptance(f,2026,46,datetime(2026,11,9,10,0,tzinfo=timezone.utc))
        self.assertEqual(receipt["status"],"COMPLETE")
        self.assertIn("2026-11-15",v["readable_markdown"])
        self.assertIn(METHOD,v["readable_markdown"])

    def test_c5_context_on_off_preserves_frozen_forecast_bytes(self):
        import json
        c,b,p=fixtures()
        off=build_offline_value(c,b,p,2026,46,34,33)["forecast_freeze"]
        c["c5_context"]={"status":"AVAILABLE","authority":"CONTEXT_ONLY_NOT_DECISION_OR_SCORING","scoring_allowed":False,"macro":{"term_structure_class":"INVERTED"},"realized_liquidations":{"assets":{"BTC":{"24h":{"pressure_class":"HIGH"}}}}}
        on=build_offline_value(c,b,p,2026,46,34,33)["forecast_freeze"]
        encode=lambda x:json.dumps(x,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode()
        self.assertEqual(encode(off),encode(on))

    def test_not_backdated_and_source_contract_mismatch_fails_closed(self):
        c,b,p=fixtures()
        p_before=copy.deepcopy(p)
        build_offline_value(c,b,p,2026,46,34,33)
        self.assertEqual(p,p_before)
        bad=copy.deepcopy(c);bad["completed_week_hourly_capture"]["hourly_gap_diagnostics"]["observed_hours"]=167
        with self.assertRaisesRegex(ValueError,"CN_OFFLINE_SOURCE_UNQUALIFIED"):
            build_offline_value(bad,b,p,2026,46,34,33)
        bad=copy.deepcopy(c);bad["master_monday_pointer"]["iso_week"]=44
        with self.assertRaisesRegex(ValueError,"CN_OFFLINE_SOURCE_UNQUALIFIED"):
            build_offline_value(bad,b,p,2026,46,34,33)

    def test_week_and_quote_boundary_cannot_be_faked(self):
        c,b,p=fixtures()
        b=copy.deepcopy(b);b["target_iso_week"]=45
        with self.assertRaisesRegex(ValueError,"CN_OFFLINE_BASELINE_UNQUALIFIED"):
            build_offline_value(c,b,p,2026,46,34,33)
        c,b,p=fixtures()
        b=copy.deepcopy(b);b["assets"]["BTC"]["low"]=-1
        with self.assertRaisesRegex(ValueError,"CN_OFFLINE_NONFINITE_OR_INCONSISTENT"):
            build_offline_value(c,b,p,2026,46,34,33)
        v=build_offline_value(*fixtures(),2026,46,34,33)
        # Even complete week forecast cannot be backdated after day-one settlement.
        late=daily_product_acceptance(v["forecast_freeze"],2026,46,datetime(2026,11,10,0,1,tzinfo=timezone.utc))
        self.assertEqual(late["status"],"INCOMPLETE")


class IssuerMethodAndInheritedProtectionTest(unittest.TestCase):
    """K10/K11 (2026-11-19): the offline issuer is a deterministic rule and its protection state is carried forward."""

    def test_package_states_method_and_inherited_protection_basis(self):
        c, b, p = fixtures()
        v = build_offline_value(c, b, p, 2026, 46, 34, 33)
        self.assertEqual(v["issuer_method"], METHOD)
        self.assertEqual(v["decision_projection"]["issuer_method"], METHOD)
        prot = v["decision_projection"]["protection"]
        self.assertEqual(prot["state_basis"], "INHERITED_FROM_PRIOR_ISSUE")
        self.assertEqual(prot["inherited_from_issue_number"], 33)

    def test_inheritance_chain_keeps_the_original_evaluated_issue(self):
        c, b, p = fixtures()
        p = copy.deepcopy(p)
        p["decision_projection"]["protection"].update({"state_basis": "INHERITED_FROM_PRIOR_ISSUE", "inherited_from_issue_number": 31})
        v = build_offline_value(c, b, p, 2026, 46, 34, 33)
        self.assertEqual(v["decision_projection"]["protection"]["inherited_from_issue_number"], 31)


class MissedEditionTest(unittest.TestCase):
    """The prior issue is scored against the completed week only when it was frozen for that week.
    After a week without an edition the newest prior issue forecasts an earlier week."""

    @staticmethod
    def frozen_for(week):
        c, b, p = fixtures()
        if week:
            p["forecast_freeze"]["daily_price_path"] = {"forecast_week": week}
        return build_offline_value(c, b, p, 2026, 46, 34, 33)

    def test_the_completed_week_is_scored(self):
        e = self.frozen_for("2026-W45")["evaluation"]
        got = {r["parameter_id"]: r["status"] for r in e["parameter_scores"] if r["score"] is not None}
        self.assertEqual(got, {"btc_range": "SUPPORTED", "eth_range": "SUPPORTED"})
        self.assertEqual((e["price_range_score"], e["parameter_coverage_pct"]), (100.0, 16.666667))

    def test_another_or_unnamed_week_is_never_scored(self):
        for week in ("2026-W44", "2025-W45", None):
            with self.subTest(week=week):
                e = self.frozen_for(week)["evaluation"]
                self.assertEqual(len(e["parameter_scores"]), 12)
                self.assertEqual({(r["status"], r["score"]) for r in e["parameter_scores"]}, {("NOT_EVALUABLE", None)})
                self.assertEqual((e["price_range_score"], e["public_continuity_score"], e["parameter_coverage_pct"]), (None, None, 0))
                said = {r["parameter_id"]: r["evidence"] for r in e["parameter_scores"]}["btc_range"]
                self.assertIn(week or "no named week", said)
                self.assertIn("2026-W45", said)
                self.assertNotIn("actual", said)
                self.assertEqual(e["strengths"], [])

    def test_first_edition_of_2027_after_a_missed_week_53(self):
        for week, scored in (("2026-W52", 0), ("2026-W53", 2)):
            with self.subTest(prior=week):
                c, b, p = fixtures()
                p["forecast_freeze"]["daily_price_path"] = {"forecast_week": week}
                c["completed_week_hourly_capture"].update(iso_year=2026, iso_week=53)
                c["master_monday_pointer"].update(iso_year=2026, iso_week=53)
                b.update(target_iso_year=2027, target_iso_week=1)
                v = build_offline_value(c, b, p, 2027, 1, 41, 40)
                self.assertEqual(v["forecast_freeze"]["daily_price_path"]["forecast_week"], "2027-W01")
                self.assertEqual(len([r for r in v["evaluation"]["parameter_scores"] if r["score"] is not None]), scored)
                self.assertEqual(v["evaluation"]["score_status"], "REPRODUCIBLE" if scored else "UNAVAILABLE")
                if not scored:
                    self.assertIn("Not scored against another week", " ".join(v["uncertainties"]))
                    self.assertNotIn("previous-range rows scored", " ".join(v["uncertainties"]))
                check_prior_range_score(p["forecast_freeze"], v["evaluation"], 2026, 53)

    def test_the_new_forecast_does_not_depend_on_the_prior_week(self):
        a, b = self.frozen_for("2026-W45"), self.frozen_for("2026-W44")
        self.assertEqual(a["forecast_freeze"], b["forecast_freeze"])

    def test_only_the_documented_gap_can_publish_without_a_prior_score(self):
        import json
        import tempfile
        verify = build_weekly_cycle_navigator.verified_prior_for_score
        repo = Path(__file__).resolve().parents[2]
        prefix = Path("05_CYCLE_NAVIGATOR")
        where = prefix / "weekly/2026/W52"
        read = lambda name: json.loads((repo / where / name).read_bytes())
        ptr = read("CYCLE_NAVIGATOR_DELIVERY_POINTER.json")
        freeze = read("CYCLE_NAVIGATOR_FORECAST_FREEZE.json")
        cal = {"status": "UNAVAILABLE", "scored_week": "2026-W53", "reason": "PRIOR_FREEZE_WEEK_MISMATCH"}
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / where).mkdir(parents=True)
            for name in ("CYCLE_NAVIGATOR_FORECAST_FREEZE.json", "CYCLE_NAVIGATOR_MACHINE_PACKAGE.json"):
                (root / where / name).write_bytes((repo / where / name).read_bytes())
            series = root / prefix / "public_series/CN_PUBLIC_SERIES_INDEX.json"
            series.parent.mkdir()
            prior = {"machine_issue_number": 40, "public_issue_number": 39, "forecast_week": "2026-W52"}
            series.write_text(json.dumps({"current_public_projection": prior, "recent_lineage": [prior]}))
            self.assertEqual(verify(root, ptr, freeze, 40, 2026, 52, {}), 40)
            self.assertIsNone(verify(root, ptr, freeze, 40, 2026, 53, cal))
            for bad_ptr, bad_freeze, bad_cal in (
                ({**ptr, "machine_package_sha256": "0"*64}, freeze, cal),
                (ptr, {}, cal), (ptr, freeze, {}), (ptr, freeze, {**cal, "status": "SCORED"}),
            ):
                with self.assertRaisesRegex(SystemExit, "unverified_missing_prior_edition"):
                    verify(root, bad_ptr, bad_freeze, 40, 2026, 53, bad_cal)
            (root / prefix / "weekly/2026/W53").mkdir()
            with self.assertRaisesRegex(SystemExit, "unverified_missing_prior_edition"):
                verify(root, ptr, freeze, 40, 2026, 53, cal)

    def test_publisher_guard(self):
        prior = {"btc_range_low": 1, "btc_range_high": 2, "daily_price_path": {"forecast_week": "2026-W45"}}
        empty = {"price_range_score": None, "public_continuity_score": None, "structural_score": None,
                 "decision_utility_score": None, "parameter_coverage_pct": 0}

        def check(week, row=None, **fields):
            check_prior_range_score(prior, {**empty, "score_status": "UNAVAILABLE", **fields, "parameter_scores": [
                {"parameter_id": "btc_range", "score": row, "status": "NOT_EVALUABLE"}]}, 2026, week)
        check(45, 100, price_range_score=100, public_continuity_score=100, parameter_coverage_pct=100)
        check(46)
        for fields in ({"score_status": "REPRODUCIBLE"}, {"parameter_coverage_pct": False}, {"parameter_coverage_pct": None}):
            with self.assertRaisesRegex(ValueError, "prior_issue_scored_against_another_week"):
                check(46, **fields)
        with self.assertRaisesRegex(ValueError, "price_range_score_required_for_frozen_range"):
            check(45)
        for name in empty:
            for value in (50.0,) if name == "parameter_coverage_pct" else (0, 0.0, 50.0):
                with self.subTest(field=name, value=value), \
                        self.assertRaisesRegex(ValueError, "prior_issue_scored_against_another_week"):
                    check(46, **{name: value})
        with self.assertRaisesRegex(ValueError, "prior_issue_scored_against_another_week"):
            check(46, 0)
        builder = Path(build_weekly_cycle_navigator.__file__).read_text()
        self.assertIn("check_prior_range_score(prior_freeze, evaluation, completed_year, completed_week)", builder)


if __name__=="__main__":
    unittest.main()

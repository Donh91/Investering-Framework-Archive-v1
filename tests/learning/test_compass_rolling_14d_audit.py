from __future__ import annotations
import json
import tempfile
import subprocess
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from scripts.learning.compass_rolling_14d_audit import run, stamp, main, CONTRACT


START = datetime(2026,10,20,tzinfo=timezone.utc)
ASOF = datetime(2026,10,23,tzinfo=timezone.utc)


def put(root: Path, path: str, content: str):
    target=root/path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content,encoding="utf-8")


def sample_freeze(issue: datetime, name: str, signal="UP", risk="ELEVATED",
                  contract="OFFICIAL_DAILY_COMPASS_SCORING_v3", action="HOLD_WAIT",
                  hours_old=1, h72="MIXED", h168="MIXED"):
    open_at=issue-timedelta(hours=hours_old+1)
    return {
        "contract":"OFFICIAL_DAILY_COMPASS_v1",
        "scoring_contract":contract,
        "compass_id":name, "issued_at_utc":issue.isoformat().replace("+00:00","Z"),
        "market_reference":{
            "observation_open_utc":open_at.isoformat().replace("+00:00","Z"),
            "btc_usdt":100, "eth_usdt":200,
        },
        "data_status":"OK","run_reason":"EVENT_DRIVEN",
        "action_now":action,
        "protection_tracker":{"pullback_risk_state":risk},
        "horizons":{
            "NEXT_12H":{"expected_direction":signal},
            "NEXT_1_3D":{"expected_direction":h72},
            "NEXT_5_7D":{"expected_direction":h168},
        },
    }


def seed(root: Path):
    # 14-day step tested against real sequences with complete hourly candle closes.
    for day in range(19,24):
        d=datetime(2026,10,day,tzinfo=timezone.utc)
        p=f"03_DAILY_CAPTURE_LOGS/hourly/2026/10/{d:%Y-%m-%d}.csv"
        lines=["timestamp_utc,source_window_end_utc,btc_close,eth_close,spot_status"]
        for i in range(24):
            opened=d+timedelta(hours=i)
            end=opened+timedelta(hours=1)
            lines.append(f"{opened:%Y-%m-%dT%H:%M:%SZ},{end:%Y-%m-%dT%H:%M:%SZ},{100+i/100:.2f},{200+i/100:.2f},PASS")
        put(root,p,"\n".join(lines)+"\n")
    for t,name,sig in [
        (START+timedelta(hours=3),"a","UP"),
        (START+timedelta(hours=5),"b","DOWN"),
        (START+timedelta(hours=14),"c","MIXED"),
        (START+timedelta(days=1,hours=15),"d","DOWN"),
    ]:
        put(root,f"04_MARKET_LEARNING/handlekompas/official/daily/{t:%Y/%m/%d}/CMP-{name}.json",
            json.dumps(sample_freeze(t,name,signal=sig),sort_keys=True))


class RollingCompassAudit(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        seed(self.root)

    def test_direct_script_cli_import_and_publication(self):
        # Regression for CI failure: "python scripts/learning/...py" has no
        # top-level scripts package in its default sys.path.
        script=Path(__file__).resolve().parents[2]/"scripts/learning/compass_rolling_14d_audit.py"
        output="04_MARKET_LEARNING/handlekompas/research/rolling_14d/daily/2026/10/23/check_ROLLING14.json"
        ran=subprocess.run([sys.executable,str(script),"--repo",str(self.root),
                            "--scope","rolling14","--asof","2026-10-23T00:00:00Z",
                            "--output",output],capture_output=True,text=True,timeout=30)
        self.assertEqual(ran.returncode,0,ran.stderr)
        report=json.loads((self.root/output).read_text())
        self.assertEqual(report["contract"],CONTRACT)
        self.assertFalse(report["automatic_model_reweighting"])

    def test_recover_every_frozen_release_and_deduplicate_independent_slots(self):
        report=run(self.root,ASOF,"rolling14")
        self.assertEqual(report["contract"],CONTRACT)
        self.assertEqual(report["all_issuances"]["forecasts"],4)
        self.assertEqual(report["deduplicated_12h_slots"]["forecasts"],3)
        self.assertEqual(len(report["all_issuance_rows"]),4)
        self.assertFalse(report["automatic_model_reweighting"])
        self.assertEqual(report["trade_permission"],"NONE")
        self.assertIsNone(report["certified_predictive_skill"])

    def test_12h_up_and_down_only_count_actual_direction_calls(self):
        r=run(self.root,ASOF,"rolling14")
        h=r["all_issuances"]["horizons"]["12h"]
        self.assertEqual(h["issuances"],4)
        self.assertEqual(h["directional_testable_n"],3)
        self.assertEqual(h["abstention_count"],1)
        self.assertIsNone(h["point_in_time_certified_edge"])

    def test_mixed_is_abstention_not_accuracy_win(self):
        r=run(self.root,ASOF,"rolling14")
        mixed=next(x for x in r["all_issuance_rows"] if x["id"]=="c")
        self.assertEqual(mixed["horizons"]["12h"]["descriptive_direction_result"],
                         "ABSTAIN_NO_DIRECTIONAL_CLAIM")

    def test_6h_and_24h_followups_are_not_scored_as_issued_forecasts(self):
        r=run(self.root,ASOF,"rolling14")
        item=r["all_issuance_rows"][0]
        self.assertEqual(item["additional_expost_6_24_72h"]["6h"]["status"],
                         "EXPOST_OBSERVED_NOT_ISSUED_FORECAST")
        self.assertEqual(item["horizons"]["12h"]["expected_direction"],"UP")
        self.assertNotIn("6h",r["all_issuances"]["horizons"])

    def test_future_horizon_is_pending_never_claimed_matured(self):
        r=run(self.root,ASOF,"rolling14")
        self.assertEqual(r["all_issuances"]["horizons"]["168h"]["matured_expost_n"],0)
        self.assertTrue(r["all_issuances"]["horizons"]["168h"]["status_counts"].get("PENDING_NOT_MATURE",0)>0)

    def test_future_observation_reference_is_quarantined(self):
        t=START+timedelta(hours=4)
        f=sample_freeze(t,"future",hours_old=-2)
        put(self.root,f"04_MARKET_LEARNING/handlekompas/official/daily/{t:%Y/%m/%d}/CMP-future.json",
            json.dumps(f))
        r=run(self.root,ASOF,"rolling14")
        item=next(x for x in r["all_issuance_rows"] if x["id"]=="future")
        self.assertEqual(item["horizons"]["12h"]["status"],
                         "QUARANTINE_INVALID_REFERENCE_OR_FUTURE_REFERENCE")

    def test_legacy_contract_not_silently_rescored(self):
        t=START+timedelta(hours=6)
        f=sample_freeze(t,"legacy",contract="OFFICIAL_DAILY_COMPASS_SCORING_v2")
        put(self.root,f"04_MARKET_LEARNING/handlekompas/official/daily/{t:%Y/%m/%d}/CMP-legacy.json",
            json.dumps(f))
        r=run(self.root,ASOF,"rolling14")
        item=next(x for x in r["all_issuance_rows"] if x["id"]=="legacy")
        self.assertEqual(item["horizons"]["12h"]["status"],"LEGACY_SCORING_CONTRACT_NOT_REINTERPRETED")

    def test_missing_target_candle_remains_unavailable(self):
        path=self.root/"03_DAILY_CAPTURE_LOGS/hourly/2026/10/2026-10-20.csv"
        raw=path.read_text()
        raw=raw.replace("2026-10-20T13:00:00Z,2026-10-20T14:00:00Z","2026-10-20T13:30:00Z,2026-10-20T14:30:00Z")
        path.write_text(raw)
        r=run(self.root,ASOF,"rolling14")
        item=next(x for x in r["all_issuance_rows"] if x["id"]=="a")
        self.assertEqual(item["horizons"]["12h"]["status"],"UNAVAILABLE_TARGET_CANDLE")

    def test_identical_recollected_candle_with_later_batch_clock_is_not_conflicting(self):
        # source_window_end_utc is a batch collection time, not the candle's
        # identity. An identical-price row may be recollected later.
        before = run(self.root, ASOF, "rolling14")
        path = self.root / "03_DAILY_CAPTURE_LOGS/hourly/2026/10/2026-10-20.csv"
        with path.open("a", encoding="utf-8") as handle:
            handle.write("2026-10-20T13:00:00Z,2026-10-20T15:00:00Z,100.13,200.13,PASS\n")
        after = run(self.root, ASOF, "rolling14")
        self.assertEqual(after["complete_spot_close_rows"], before["complete_spot_close_rows"])
        self.assertEqual(after["price_source_quality"].get("conflicting_candle_clocks"), 0)
        self.assertEqual(after["price_source_quality"].get("matching_recollected_hour_rows"), 1)
        row = next(x for x in after["all_issuance_rows"] if x["id"] == "a")
        self.assertEqual(row["horizons"]["12h"]["status"], "MATURED_EXPOST_ONLY")

    def test_distinct_prices_for_same_candle_still_quarantined(self):
        path = self.root / "03_DAILY_CAPTURE_LOGS/hourly/2026/10/2026-10-20.csv"
        with path.open("a", encoding="utf-8") as handle:
            handle.write("2026-10-20T13:00:00Z,2026-10-20T15:00:00Z,103.13,200.13,PASS\n")
        report = run(self.root, ASOF, "rolling14")
        self.assertEqual(report["price_source_quality"]["conflicting_candle_clocks"], 1)
        item = next(x for x in report["all_issuance_rows"] if x["id"] == "a")
        self.assertEqual(item["horizons"]["12h"]["status"], "UNAVAILABLE_TARGET_CANDLE")

    def test_all_history_includes_old_freezes_excluded_by_14d(self):
        old=datetime(2026,9,1,tzinfo=timezone.utc)
        put(self.root,"04_MARKET_LEARNING/handlekompas/official/daily/2026/09/01/CMP-old.json",
            json.dumps(sample_freeze(old,"old")))
        new=run(self.root,ASOF,"rolling14")
        old_report=run(self.root,ASOF,"all")
        self.assertEqual(new["all_issuances"]["forecasts"],4)
        self.assertEqual(old_report["all_issuances"]["forecasts"],5)
        self.assertTrue(old_report["data_inventory"]["all_discovered_files"]>=5)
        self.assertFalse(old_report["first_known_publication_verified"])

    def test_source_manifest_is_sha256_bound_not_just_filename(self):
        r=run(self.root,ASOF,"rolling14")
        self.assertEqual(len(r["source_manifest"]["official_freezes"]),4)
        self.assertTrue(all(len(x["sha256"])==64 for x in r["source_manifest"]["official_freezes"]))
        self.assertGreater(len(r["source_manifest"]["hourly_csv"]),0)

    def test_no_automatic_recalibration_even_if_success_rate_is_high(self):
        r=run(self.root,ASOF,"rolling14")
        s=r["scientific_decision"]
        self.assertEqual(s["admissible_automatic_calibration_changes"],[])
        self.assertEqual(s["status"],"HOLD_UNTIL_ORIGINAL_PIT_RECEIPTS_AND_PRE_REGISTERED_HOLDOUT")
        self.assertFalse(r["research_only"] is False)

    def test_frozen_momentum_baseline_is_matched_only_on_same_matured_slot(self):
        t=START+timedelta(hours=22)
        f=sample_freeze(t,"with_momentum",signal="UP")
        f["market_now"]={"btc_delta_pct":0.4}
        put(self.root,f"04_MARKET_LEARNING/handlekompas/official/daily/{t:%Y/%m/%d}/CMP-mom.json",
            json.dumps(f))
        report=run(self.root,ASOF,"rolling14")
        row=next(r for r in report["all_issuance_rows"] if r["id"]=="with_momentum")
        h=row["horizons"]["12h"]
        self.assertEqual(h["frozen_momentum_baseline_direction"],"UP")
        self.assertIn(h["momentum_baseline_result"],("CORRECT","INCORRECT"))
        paired=report["all_issuances"]["horizons"]["12h"]["matched_momentum_control"]
        self.assertEqual(paired["matched_n"],1)
        self.assertIsNone(paired["incremental_certified_edge"])

    def test_daily_risk_and_calibration_flags_never_change_parameters(self):
        report=run(self.root,ASOF,"rolling14")
        daily=report["all_issuances"]["by_copenhagen_day"]
        self.assertTrue(any("2026-10-20" in d for d in daily))
        self.assertTrue(all("12h_direction_correct_n" in d for d in daily.values()))
        self.assertTrue(all(not flag["automatic_weight_change"]
                            for flag in report["nonbinding_calibration_research_flags"]))
        self.assertFalse(report["descriptive_market_path"]["point_in_time_prediction_or_performance"])

    def test_official_sideways_is_scored_not_abstention(self):
        # Official scoring v3 awards a SIDEWAYS prediction inside the 1.5%
        # band. Task2 legacy and abstention controls must not erase this call.
        t=START+timedelta(hours=22)
        f=sample_freeze(t,"sideways",signal="SIDEWAYS")
        put(self.root,f"04_MARKET_LEARNING/handlekompas/official/daily/{t:%Y/%m/%d}/CMP-sideways.json",
            json.dumps(f))
        report=run(self.root,ASOF,"rolling14")
        row=next(x for x in report["all_issuance_rows"] if x["id"]=="sideways")
        self.assertEqual(row["horizons"]["12h"]["descriptive_direction_result"],"CORRECT")
        self.assertEqual(row["horizons"]["12h"]["official_sideways_tolerance_pct"],1.5)
        summary=report["all_issuances"]["horizons"]["12h"]
        self.assertEqual(summary["sideways_testable_n"],1)
        self.assertEqual(summary["sideways_correct_n"],1)
        self.assertEqual(summary["abstention_count"],1)

    def test_source_age_thresholds_are_diagnostic_not_a_data_gate(self):
        result=run(self.root,ASOF,"rolling14")
        d=result["all_issuances"]["reference_age_at_issuance"]
        self.assertEqual(d["available_n"],4)
        self.assertEqual(d["over_30m_n"],4)
        self.assertGreaterEqual(d["over_60m_n"],0)
        self.assertIn("NOT_PROVIDER_FIRST_KNOWN",d["clock_type"])
        self.assertEqual(result["all_issuances"]["horizons"]["12h"]["directional_testable_n"],3)
        self.assertFalse(result["automatic_model_reweighting"])

    def test_oversized_report_fails_before_any_publication(self):
        from unittest.mock import patch
        from scripts.learning.compass_rolling_14d_audit import main as cli_main
        output="04_MARKET_LEARNING/handlekompas/research/rolling_14d/daily/2026/10/23/test.json"
        with patch("sys.argv",["audit","--repo",str(self.root),"--asof",
                               "2026-10-23T00:00:00Z","--scope","rolling14","--output",output]):
            with patch("scripts.learning.compass_rolling_14d_audit.run",
                       return_value={"payload":"x"*8_000_001}):
                with self.assertRaisesRegex(ValueError,"RESEARCH_REPORT_TOO_LARGE"):
                    cli_main()
        self.assertFalse((self.root/output).exists())

    def test_no_future_files_are_read_into_historical_replay(self):
        r1=run(self.root,ASOF,"rolling14")
        put(self.root,"03_DAILY_CAPTURE_LOGS/hourly/2026/10/2026-10-30.csv",
            "timestamp_utc,source_window_end_utc,btc_close,eth_close,spot_status\n"
            "2026-10-30T00:00:00Z,2026-10-30T01:00:00Z,1000000,999999,PASS\n")
        r2=run(self.root,ASOF,"rolling14")
        self.assertEqual(r1["all_issuances"]["horizons"],
                         r2["all_issuances"]["horizons"])

    def test_late_collection_window_is_not_admitted_by_earlier_analysis_asof(self):
        path=self.root/"03_DAILY_CAPTURE_LOGS/hourly/2026/10/2026-10-20.csv"
        raw=path.read_text().replace("2026-10-20T13:00:00Z,2026-10-20T14:00:00Z",
                                     "2026-10-20T13:00:00Z,2026-10-24T14:00:00Z")
        path.write_text(raw)
        r=run(self.root,ASOF,"rolling14")
        item=next(x for x in r["all_issuance_rows"] if x["id"]=="a")
        self.assertEqual(item["horizons"]["12h"]["status"],"UNAVAILABLE_TARGET_CANDLE")



class PullbackTimeboxResearchTests(unittest.TestCase):
    """Adversarial policy controls. They are NOT historical edge claims."""

    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        seed(self.root)

    @staticmethod
    def freeze(when, state="ELEVATED", quality="OK", path=None):
        f=sample_freeze(when,str(when.timestamp()),risk=state)
        f["protection_tracker"]["data_quality"]=quality
        f["protection_tracker"]["contract"]="COMPASS_PROTECTION_TRACKER_v1"
        return {"issued":when,"path":path or f"CMP-{int(when.timestamp())}.json",
                "sha256":"a"*64,"data":f}

    @staticmethod
    def tape(start, hours=90, base=100.0, fall_at=None, fall_to=96.0):
        from scripts.learning.pullback_warning_timeliness_shadow import target_close_after
        anchor=target_close_after(start)
        return {anchor+timedelta(hours=i):
                {"btc":fall_to if fall_at is not None and i >= fall_at else base,
                 "eth":200.0,
                 "source_window_end_utc":(anchor+timedelta(hours=i)).isoformat()}
                for i in range(hours)}

    def test_repeated_elevated_is_not_six_months_of_forecast_credit(self):
        from scripts.learning.pullback_warning_timeliness_shadow import evaluate, CONTRACT
        t=START+timedelta(hours=3)
        items=[self.freeze(t+timedelta(hours=i),"ELEVATED") for i in (0,12,24,48,72,96)]
        result=evaluate(items,self.tape(t,110,fall_at=100),t+timedelta(hours=110))
        self.assertEqual(result["contract"],CONTRACT)
        self.assertEqual(result["new_warning_or_escalation_events"],0)
        self.assertEqual(result["warning_state_counts"]["LEFT_CENSORED_NO_TRANSITION_PROOF"],1)
        self.assertEqual(result["warning_state_counts"]["REPEAT_STATE_NOT_NEW_WARNING"],5)
        self.assertIsNone(result["horizons"]["72h"]["hit_rate_descriptive"])
        self.assertTrue(result["expired_alert_cannot_be_credited_from_later_drop"])

    def test_flapping_normal_elevated_cannot_multiply_one_drawdown(self):
        # Grok Bridge #113 P1 reproduction: 72 apparent fresh alerts in six
        # days despite one market shock. At most one per 72h episode.
        from scripts.learning.pullback_warning_timeliness_shadow import evaluate
        t=START+timedelta(hours=3)
        freezes=[self.freeze(t+timedelta(hours=i),
                             "NORMAL" if i%2==0 else "ELEVATED")
                 for i in range(144)]
        market=self.tape(t,205,fall_at=148,fall_to=95.0)
        r=evaluate(freezes,market,t+timedelta(hours=205))
        self.assertEqual(r["new_warning_or_escalation_events"],2)
        self.assertEqual(r["warning_state_counts"]["NEW_WARNING"],2)
        self.assertEqual(r["warning_state_counts"]["RETRIGGER_WITHIN_OPEN_WINDOW_NOT_SCORED"],70)
        self.assertEqual(r["horizons"]["72h"]["hit_n"],0)
        self.assertEqual(r["horizons"]["72h"]["false_alarm_n"],2)
        self.assertIsNone(r["horizons"]["72h"]["warning_skill_or_edge"])
        self.assertFalse(r["independent_event_clustering_verified"])

    def test_flapping_high_elevated_cannot_recredit_same_shock(self):
        from scripts.learning.pullback_warning_timeliness_shadow import evaluate
        t=START+timedelta(hours=3)
        freezes=[self.freeze(t,"NORMAL"),self.freeze(t+timedelta(hours=1),"ELEVATED")]
        freezes += [self.freeze(t+timedelta(hours=i),
                                "HIGH" if i%2==0 else "ELEVATED")
                    for i in range(2,82)]
        r=evaluate(freezes,self.tape(t,180,fall_at=160),t+timedelta(hours=180))
        alerts=[x for x in r["alerts"] if x["new_alert_class"]=="ESCALATION"]
        self.assertEqual(r["new_warning_or_escalation_events"],3)
        self.assertEqual(len(alerts),2)  # first actual HIGH plus a fresh episode
        self.assertEqual(r["warning_state_counts"]["RETRIGGER_WITHIN_OPEN_WINDOW_NOT_SCORED"],38)
        self.assertEqual(r["horizons"]["72h"]["hit_n"],0)

    def test_truly_separate_events_after_expiry_can_be_counted(self):
        from scripts.learning.pullback_warning_timeliness_shadow import evaluate
        t=START+timedelta(hours=3)
        freeze=[self.freeze(t,"NORMAL"),self.freeze(t+timedelta(hours=1),"ELEVATED"),
                self.freeze(t+timedelta(hours=80),"NORMAL"),
                self.freeze(t+timedelta(hours=81),"ELEVATED")]
        # Insert a fresh NORMAL just before second to avoid stale (>24h)
        # lookback and keep both events independently observable.
        r=evaluate(freeze,self.tape(t,170),t+timedelta(hours=170))
        self.assertEqual(r["new_warning_or_escalation_events"],2)
        self.assertEqual(r["warning_state_counts"].get("RETRIGGER_WITHIN_OPEN_WINDOW_NOT_SCORED", 0),0)

    def test_suppressed_retrigger_never_resets_expiry_clock(self):
        from scripts.learning.pullback_warning_timeliness_shadow import evaluate
        t=START+timedelta(hours=3)
        freezes=[self.freeze(t,"NORMAL"),self.freeze(t+timedelta(hours=1),"ELEVATED"),
                 self.freeze(t+timedelta(hours=2),"NORMAL"),
                 self.freeze(t+timedelta(hours=3),"ELEVATED"),
                 self.freeze(t+timedelta(hours=4),"ELEVATED"),
                 self.freeze(t+timedelta(hours=75),"ELEVATED")]
        r=evaluate(freezes,self.tape(t,165,fall_at=90),t+timedelta(hours=165))
        self.assertEqual(r["new_warning_or_escalation_events"],1)
        self.assertEqual(r["warning_state_counts"]["RETRIGGER_WITHIN_OPEN_WINDOW_NOT_SCORED"],1)
        # No fresh valid evidence around t+75; the old episode has expired
        # and a late fall cannot be credited to it.
        self.assertEqual(r["horizons"]["72h"]["hit_n"],0)

    def test_fresh_transition_counted_once_and_timeboxed(self):
        from scripts.learning.pullback_warning_timeliness_shadow import evaluate
        t=START+timedelta(hours=3)
        freezes=[self.freeze(t,"NORMAL"),self.freeze(t+timedelta(hours=1),"ELEVATED"),
                 self.freeze(t+timedelta(hours=3),"ELEVATED")]
        market=self.tape(t,90)
        r=evaluate(freezes,market,t+timedelta(hours=90))
        self.assertEqual(r["new_warning_or_escalation_events"],1)
        self.assertEqual(r["warning_state_counts"]["NEW_WARNING"],1)
        self.assertEqual(r["warning_state_counts"]["REPEAT_STATE_NOT_NEW_WARNING"],1)
        self.assertEqual(r["horizons"]["12h"]["false_alarm_n"],1)
        self.assertEqual(r["horizons"]["24h"]["false_alarm_n"],1)
        self.assertEqual(r["horizons"]["72h"]["false_alarm_n"],1)
        self.assertIsNone(r["horizons"]["24h"]["warning_skill_or_edge"])
        self.assertFalse(r["automatic_model_reweighting"])
        self.assertEqual(r["trade_permission"],"NONE")

    def test_dip_inside_24h_counts_but_post_expiry_dip_does_not(self):
        from scripts.learning.pullback_warning_timeliness_shadow import evaluate
        t=START+timedelta(hours=3)
        issued=t+timedelta(hours=1)
        freezes=[self.freeze(t,"NORMAL"),self.freeze(issued,"ELEVATED")]
        # First full post-issue anchor starts after issuance.
        market=self.tape(issued,90,fall_at=16,fall_to=96.0)
        r=evaluate(freezes,market,issued+timedelta(hours=80))
        self.assertEqual(r["horizons"]["12h"]["false_alarm_n"],1)
        self.assertEqual(r["horizons"]["24h"]["hit_n"],1)
        self.assertEqual(r["horizons"]["72h"]["hit_n"],1)
        self.assertGreater(r["alerts"][0]["outcomes"]["24h"]["lead_hours"],0)
        # Late decline after the 72h expiry is not retrospectively credited.
        late=evaluate(freezes,self.tape(issued,100,fall_at=80,fall_to=60.0),
                      issued+timedelta(hours=99))
        self.assertEqual(late["horizons"]["72h"]["hit_n"],0)
        self.assertEqual(late["horizons"]["72h"]["false_alarm_n"],1)

    def test_no_lookahead_in_partially_completed_hour(self):
        from scripts.learning.pullback_warning_timeliness_shadow import target_close_after, evaluate_path
        t=START+timedelta(hours=3,minutes=59)
        anchor=target_close_after(t)
        self.assertEqual(anchor,t.replace(minute=0)+timedelta(hours=2))
        market={t.replace(minute=0)+timedelta(hours=1):{"btc":50},
                anchor:{"btc":100}}
        for i in range(1,13):
            market[anchor+timedelta(hours=i)]={"btc":100}
        r=evaluate_path(t,t+timedelta(hours=14),market,12,-1.5)
        self.assertEqual(r["maturity"],"MATURED_EXPOST_ONLY")
        self.assertFalse(r["hit_within_window"])
        self.assertEqual(r["anchor_close_utc"],anchor.isoformat().replace("+00:00","Z"))

    def test_missing_candle_quarantines_entire_horizon_not_false_alarm(self):
        from scripts.learning.pullback_warning_timeliness_shadow import evaluate
        t=START+timedelta(hours=3)
        freezes=[self.freeze(t,"NORMAL"),self.freeze(t+timedelta(hours=1),"HIGH")]
        issued=t+timedelta(hours=1)
        market=self.tape(issued,90)
        del market[next(k for k in sorted(market) if k > issued+timedelta(hours=4))]
        r=evaluate(freezes,market,issued+timedelta(hours=80))
        for h in ("12h","24h","72h"):
            self.assertEqual(r["horizons"][h]["unknown_n"],1)
            self.assertEqual(r["horizons"][h]["false_alarm_n"],0)
            self.assertIsNone(r["horizons"][h]["hit_rate_descriptive"])

    def test_pending_window_cannot_become_false_alarm(self):
        from scripts.learning.pullback_warning_timeliness_shadow import evaluate
        t=START+timedelta(hours=3)
        freezes=[self.freeze(t,"NORMAL"),self.freeze(t+timedelta(hours=1),"HIGH")]
        issued=t+timedelta(hours=1)
        r=evaluate(freezes,self.tape(issued,100),issued+timedelta(hours=13))
        self.assertEqual(r["horizons"]["24h"]["pending_n"],1)
        self.assertEqual(r["horizons"]["24h"]["false_alarm_n"],0)
        self.assertEqual(r["horizons"]["72h"]["pending_n"],1)

    def test_stale_previous_state_never_authorizes_alert(self):
        from scripts.learning.pullback_warning_timeliness_shadow import evaluate
        t=START+timedelta(hours=3)
        r=evaluate([self.freeze(t,"NORMAL"),
                    self.freeze(t+timedelta(hours=25),"HIGH")],
                   self.tape(t,120),t+timedelta(hours=120))
        self.assertEqual(r["new_warning_or_escalation_events"],0)
        self.assertEqual(r["warning_state_counts"]["LEFT_CENSORED_NO_TRANSITION_PROOF"],1)

    def test_real_escalation_not_unlimited_repeats(self):
        from scripts.learning.pullback_warning_timeliness_shadow import evaluate
        t=START+timedelta(hours=3)
        freeze=[self.freeze(t,"BUILDING"),
                self.freeze(t+timedelta(hours=1),"ELEVATED"),
                self.freeze(t+timedelta(hours=2),"HIGH"),
                self.freeze(t+timedelta(hours=3),"HIGH")]
        r=evaluate(freeze,self.tape(t,110),t+timedelta(hours=100))
        self.assertEqual(r["new_warning_or_escalation_events"],2)
        self.assertEqual(r["warning_state_counts"]["ESCALATION"],1)
        self.assertEqual(r["warning_state_counts"]["REPEAT_STATE_NOT_NEW_WARNING"],1)

    def test_data_degradation_cannot_be_used_as_prior_normal_state(self):
        from scripts.learning.pullback_warning_timeliness_shadow import evaluate
        t=START+timedelta(hours=3)
        freeze=[self.freeze(t,"NORMAL"),
                self.freeze(t+timedelta(hours=1),"UNAVAILABLE","BAD"),
                self.freeze(t+timedelta(hours=2),"ELEVATED")]
        r=evaluate(freeze,self.tape(t,100),t+timedelta(hours=100))
        self.assertEqual(r["new_warning_or_escalation_events"],0)
        self.assertEqual(r["warning_state_counts"]["SOURCE_UNAVAILABLE_OR_UNQUALIFIED"],1)
        self.assertEqual(r["warning_state_counts"]["LEFT_CENSORED_NO_TRANSITION_PROOF"],1)

    def test_future_reference_candle_cannot_issue_retroactive_warning(self):
        from scripts.learning.pullback_warning_timeliness_shadow import evaluate
        t=START+timedelta(hours=3)
        earlier=self.freeze(t,"NORMAL")
        future=self.freeze(t+timedelta(hours=1),"ELEVATED")
        future["data"]["market_reference"]["observation_open_utc"]=(t+timedelta(hours=2)).isoformat()
        r=evaluate([earlier,future],self.tape(t,100),t+timedelta(hours=100))
        self.assertEqual(r["new_warning_or_escalation_events"],0)
        self.assertEqual(r["warning_state_counts"]["INVALID_REFERENCE_CLOCK_OR_PRICE"],1)

    def test_invalid_reference_price_and_uncontracted_tracker_fail_closed(self):
        from scripts.learning.pullback_warning_timeliness_shadow import evaluate
        t=START+timedelta(hours=3)
        earlier=self.freeze(t,"NORMAL")
        invalid=self.freeze(t+timedelta(hours=1),"ELEVATED")
        invalid["data"]["market_reference"]["btc_usdt"]=float("nan")
        uncontracted=self.freeze(t+timedelta(hours=2),"HIGH")
        del uncontracted["data"]["protection_tracker"]["contract"]
        r=evaluate([earlier,invalid,uncontracted],self.tape(t,100),t+timedelta(hours=100))
        self.assertEqual(r["new_warning_or_escalation_events"],0)
        self.assertEqual(r["warning_state_counts"]["INVALID_REFERENCE_CLOCK_OR_PRICE"],1)
        self.assertEqual(r["warning_state_counts"]["SOURCE_UNAVAILABLE_OR_UNQUALIFIED"],1)

    def test_no_warning_controls_dedupe_12h_slots_without_fake_recall(self):
        from scripts.learning.pullback_warning_timeliness_shadow import evaluate
        t=START+timedelta(hours=3)
        items=[self.freeze(t,"NORMAL"),self.freeze(t+timedelta(hours=1),"BUILDING"),
               self.freeze(t+timedelta(hours=2),"NORMAL"),
               self.freeze(t+timedelta(hours=13),"NORMAL")]
        result=evaluate(items,self.tape(t,110,fall_at=4,fall_to=96.0),t+timedelta(hours=110))
        controls=result["no_warning_snapshot_controls"]
        self.assertEqual(controls["all_qualified_no_warning_issuances_n"],4)
        self.assertEqual(controls["slot_candidate_count"],2)
        self.assertEqual(controls["horizons"]["12h"]["matured_n"],2)
        self.assertEqual(controls["horizons"]["12h"]["observed_downside_n"],1)
        self.assertEqual(controls["horizons"]["12h"]["no_downside_n"],1)
        self.assertIsNone(controls["false_negative_recall"])
        self.assertIsNone(controls["horizons"]["72h"]["independent_event_n"])
        self.assertFalse(controls["regime_matched_no_warning_controls_completed"])
        self.assertTrue(result["false_negative_recall_unknown_without_matched_no_alert_grid"])
        self.assertEqual(result["new_warning_or_escalation_events"],0)
        self.assertEqual(result["warning_state_counts"]["NO_WARNING"],4)

    def test_no_warning_control_bad_reference_excluded_and_pending_not_a_miss(self):
        from scripts.learning.pullback_warning_timeliness_shadow import evaluate
        t=START+timedelta(hours=3)
        bad=self.freeze(t+timedelta(hours=1),"NORMAL")
        bad["data"]["market_reference"]["observation_open_utc"]=(t+timedelta(hours=2)).isoformat()
        result=evaluate([self.freeze(t,"BUILDING"),bad],self.tape(t,100),t+timedelta(hours=8))
        controls=result["no_warning_snapshot_controls"]
        self.assertEqual(controls["slot_candidate_count"],1)
        self.assertEqual(controls["horizons"]["12h"]["pending_n"],1)
        self.assertEqual(controls["horizons"]["12h"]["matured_n"],0)
        self.assertIsNone(controls["horizons"]["12h"]["prospective_false_negative_rate"])
        self.assertEqual(result["warning_state_counts"]["INVALID_REFERENCE_CLOCK_OR_PRICE"],1)

    def test_control_followed_by_real_new_warning_is_flagged_not_false_negative(self):
        from scripts.learning.pullback_warning_timeliness_shadow import evaluate
        t=START+timedelta(hours=3)
        result=evaluate([self.freeze(t,"NORMAL"),self.freeze(t+timedelta(hours=1),"ELEVATED")],
                        self.tape(t,110,fall_at=4,fall_to=95.0),t+timedelta(hours=110))
        controls=result["no_warning_snapshot_controls"]
        self.assertEqual(controls["slot_candidate_count"],1)
        self.assertTrue(controls["snapshots"][0]["subsequent_new_warning_within_72h"])
        self.assertEqual(controls["horizons"]["12h"]["observed_downside_n"],1)
        self.assertIsNone(controls["false_negative_recall"])
        self.assertEqual(result["new_warning_or_escalation_events"],1)

    def test_both_warning_and_no_warning_use_same_close_only_trough_and_reclaim(self):
        from scripts.learning.pullback_warning_timeliness_shadow import evaluate
        t=START+timedelta(hours=3)
        market=self.tape(t,100)
        from scripts.learning.pullback_warning_timeliness_shadow import target_close_after
        anchor=target_close_after(t)
        market[anchor+timedelta(hours=1)]["btc"]=94.0
        market[anchor+timedelta(hours=2)]["btc"]=92.0
        market[anchor+timedelta(hours=3)]["btc"]=101.0
        controls=evaluate([self.freeze(t,"NORMAL")],market,t+timedelta(hours=100))
        c=controls["no_warning_snapshot_controls"]["snapshots"][0]["outcomes"]["12h"]
        self.assertEqual(c["observed_worst_close_at_utc"],(anchor+timedelta(hours=2)).isoformat().replace("+00:00","Z"))
        self.assertAlmostEqual(c["observed_worst_btc_close_drawdown_pct"],-8.0)
        self.assertAlmostEqual(c["time_from_worst_close_to_reclaim_hours"],1.0)
        self.assertEqual(c["recovery_status"],"OBSERVED_FIRST_LATER_CLOSE_RECLAIM")
        self.assertFalse(c["recovery_right_censored"])
        warned=evaluate([self.freeze(t-timedelta(hours=1),"NORMAL"),
                         self.freeze(t,"ELEVATED")],market,t+timedelta(hours=100))
        a=warned["alerts"][0]["outcomes"]["12h"]
        self.assertEqual(a["observed_worst_close_at_utc"],c["observed_worst_close_at_utc"])
        self.assertEqual(a["time_from_worst_close_to_reclaim_hours"],c["time_from_worst_close_to_reclaim_hours"])
        self.assertIsNone(controls["no_warning_snapshot_controls"]["false_negative_recall"])

    def test_close_only_recovery_censored_and_invalid_price_unknown(self):
        from scripts.learning.pullback_warning_timeliness_shadow import evaluate
        t=START+timedelta(hours=3)
        market=self.tape(t,100,fall_at=3,fall_to=94.0)
        control=evaluate([self.freeze(t,"NORMAL")],market,t+timedelta(hours=100))
        h=control["no_warning_snapshot_controls"]["snapshots"][0]["outcomes"]["12h"]
        self.assertEqual(h["recovery_status"],"RIGHT_CENSORED_AT_HORIZON")
        self.assertTrue(h["recovery_right_censored"])
        self.assertIsNone(h["first_later_reclaim_close_at_utc"])
        from scripts.learning.pullback_warning_timeliness_shadow import target_close_after
        anchor=target_close_after(t)
        market[anchor+timedelta(hours=1)]["btc"]=True
        invalid=evaluate([self.freeze(t,"NORMAL")],market,t+timedelta(hours=100))
        self.assertEqual(invalid["no_warning_snapshot_controls"]["horizons"]["12h"]["unknown_n"],1)
        self.assertEqual(invalid["no_warning_snapshot_controls"]["horizons"]["12h"]["matured_n"],0)

    def test_price_only_prior24h_clocked_context_is_same_on_warning_and_control(self):
        from scripts.learning.pullback_warning_timeliness_shadow import (
            evaluate, price_only_24h_context, iso, target_close_after)
        t=START+timedelta(hours=3)
        market=self.tape(t,100)
        # These 25 hourly closes were collected by their own completion times,
        # before either decision. No post-issue price can enter the feature.
        for i in range(25):
            close=t-timedelta(hours=23)+timedelta(hours=i)
            value=94.0 if i>=24 else 95.0 if i==23 else 100.0
            market[close]={"btc":value,"eth":200.0,"source_window_end_utc":iso(close)}
        control=evaluate([self.freeze(t,"NORMAL")],market,t+timedelta(hours=100))
        control_row=control["no_warning_snapshot_controls"]["snapshots"][0]
        control_base=control_row["price_only_prior24h"]
        self.assertEqual(control_base["status"],"OBSERVABLE_AT_COLLECTOR_CLOCK_NOT_PROVIDER_VERIFIED")
        self.assertEqual(control_base["prior24h_peak_price"],100.0)
        self.assertEqual(control_base["last_known_close_price"],95.0)
        self.assertTrue(control_base["price_only_5pct_drawdown_context"])
        self.assertFalse(control_base["provider_first_known_verified"])
        warning=evaluate([self.freeze(t,"NORMAL"), self.freeze(t+timedelta(hours=1),"HIGH")],
                         market,t+timedelta(hours=100))
        alert_base=warning["alerts"][0]["price_only_prior24h"]
        self.assertTrue(alert_base["price_only_5pct_drawdown_context"])
        self.assertEqual(alert_base["last_known_close_price"],94.0)
        self.assertIsNone(warning["same_issuance_price_only_context"]["paired_predictive_skill"])
        self.assertFalse(warning["same_issuance_price_only_context"]["equal_sampling_or_alert_budget_verified"])

    def test_price_only_context_fails_closed_if_backfilled_after_issue_or_unclocked(self):
        from scripts.learning.pullback_warning_timeliness_shadow import (
            price_only_24h_context, iso)
        t=START+timedelta(hours=3)
        market={}
        for i in range(24):
            close=t-timedelta(hours=23-i)
            market[close]={"btc":100.0,"source_window_end_utc":iso(close)}
        good=price_only_24h_context(t,market)
        self.assertEqual(good["status"],"OBSERVABLE_AT_COLLECTOR_CLOCK_NOT_PROVIDER_VERIFIED")
        market[t-timedelta(hours=1)]["source_window_end_utc"]=iso(t+timedelta(hours=1))
        self.assertEqual(price_only_24h_context(t,market)["status"],
                         "UNKNOWN_CANDLE_NOT_COLLECTED_BY_ISSUE")
        market[t-timedelta(hours=1)]["source_window_end_utc"]=None
        self.assertEqual(price_only_24h_context(t,market)["status"],
                         "UNKNOWN_MISSING_OR_INVALID_COLLECTION_CLOCK")
        market[t-timedelta(hours=1)]["source_window_end_utc"]=iso(t-timedelta(hours=1))
        market[t-timedelta(hours=2)]["btc"]=float("nan")
        self.assertEqual(price_only_24h_context(t,market)["status"],
                         "UNKNOWN_INVALID_PRIOR_HOURLY_PRICE")
        del market[t-timedelta(hours=2)]
        self.assertEqual(price_only_24h_context(t,market)["status"],
                         "UNKNOWN_MISSING_PRIOR_HOURLY_CLOSE")

    def test_price_only_context_never_uses_partly_open_hour_or_future_tape(self):
        from scripts.learning.pullback_warning_timeliness_shadow import (
            price_only_24h_context, iso)
        t=START+timedelta(hours=3,minutes=25)
        last=t.replace(minute=0)
        market={}
        for i in range(24):
            close=last-timedelta(hours=23-i)
            market[close]={"btc":100.0,"source_window_end_utc":iso(close)}
        future=last+timedelta(hours=1)
        market[future]={"btc":1.0,"source_window_end_utc":iso(future)}
        p=price_only_24h_context(t,market)
        self.assertEqual(p["status"],"OBSERVABLE_AT_COLLECTOR_CLOCK_NOT_PROVIDER_VERIFIED")
        self.assertEqual(p["source_window_end_at_utc"],iso(last))
        self.assertFalse(p["price_only_5pct_drawdown_context"])
        self.assertEqual(p["last_known_close_price"],100.0)

    def test_no_embedded_research_result_can_change_original_forecast(self):
        result=run(self.root,ASOF,"rolling14")
        radar=result["pullback_warning_timebox_shadow"]
        self.assertEqual(radar["trade_permission"],"NONE")
        self.assertFalse(radar["first_known_publication_verified"])
        self.assertFalse(radar["prospective_holdout_completed"])
        self.assertFalse(radar["automatic_model_reweighting"])
        self.assertEqual(result["scientific_decision"]["admissible_automatic_calibration_changes"],[])


class StormwatchAdmissionTests(unittest.TestCase):
    """STORMWATCH SW1: a freeze the producer marked DEGRADED is not learning evidence.

    Same admission rule as the M6 owner (`eligible_freezes`): the top-level
    `data_status` must be exactly "OK", in addition to the tracker quality.
    """

    freeze=staticmethod(PullbackTimeboxResearchTests.freeze)
    tape=staticmethod(PullbackTimeboxResearchTests.tape)

    def status(self, when, state, data_status="OK", drop=False):
        item=self.freeze(when,state)
        if drop:
            del item["data"]["data_status"]
        else:
            item["data"]["data_status"]=data_status
        return item

    def run_eval(self, items, t):
        from scripts.learning.pullback_warning_timeliness_shadow import evaluate
        return evaluate(items,self.tape(t,100),t+timedelta(hours=100))

    def test_healthy_normal_to_elevated_transition_is_retained(self):
        t=START+timedelta(hours=3)
        r=self.run_eval([self.status(t,"NORMAL"),self.status(t+timedelta(hours=1),"ELEVATED")],t)
        self.assertEqual(r["new_warning_or_escalation_events"],1)
        self.assertEqual(r["alerts"][0]["new_alert_class"],"NEW_WARNING")
        self.assertNotIn("SOURCE_UNAVAILABLE_OR_UNQUALIFIED",r["warning_state_counts"])

    def test_degraded_warning_is_excluded(self):
        t=START+timedelta(hours=3)
        r=self.run_eval([self.status(t,"NORMAL"),
                         self.status(t+timedelta(hours=1),"ELEVATED","DEGRADED")],t)
        self.assertEqual(r["new_warning_or_escalation_events"],0)
        self.assertEqual(r["warning_state_counts"]["SOURCE_UNAVAILABLE_OR_UNQUALIFIED"],1)

    def test_degraded_normal_cannot_seed_a_new_warning(self):
        t=START+timedelta(hours=3)
        r=self.run_eval([self.status(t,"NORMAL","DEGRADED"),
                         self.status(t+timedelta(hours=1),"ELEVATED")],t)
        self.assertEqual(r["new_warning_or_escalation_events"],0)
        self.assertEqual(r["warning_state_counts"]["LEFT_CENSORED_NO_TRANSITION_PROOF"],1)
        self.assertEqual(r["no_warning_snapshot_controls"]["all_qualified_no_warning_issuances_n"],0)

    def test_degraded_middle_breaks_continuity(self):
        t=START+timedelta(hours=3)
        r=self.run_eval([self.status(t,"NORMAL"),
                         self.status(t+timedelta(hours=1),"NORMAL","DEGRADED"),
                         self.status(t+timedelta(hours=2),"ELEVATED")],t)
        self.assertEqual(r["new_warning_or_escalation_events"],0)
        self.assertEqual(r["warning_state_counts"]["SOURCE_UNAVAILABLE_OR_UNQUALIFIED"],1)
        self.assertEqual(r["warning_state_counts"]["LEFT_CENSORED_NO_TRANSITION_PROOF"],1)

    def test_degraded_high_is_not_an_escalation(self):
        t=START+timedelta(hours=3)
        r=self.run_eval([self.status(t,"NORMAL"),
                         self.status(t+timedelta(hours=1),"ELEVATED"),
                         self.status(t+timedelta(hours=2),"HIGH","DEGRADED")],t)
        self.assertEqual([a["new_alert_class"] for a in r["alerts"]],["NEW_WARNING"])
        self.assertEqual(r["warning_state_counts"]["SOURCE_UNAVAILABLE_OR_UNQUALIFIED"],1)

    def test_missing_unknown_or_wrapped_status_is_excluded(self):
        t=START+timedelta(hours=3)
        for bad in ("UNKNOWN","ok",None,True,{"status":"OK"}):
            r=self.run_eval([self.status(t,"NORMAL"),
                             self.status(t+timedelta(hours=1),"ELEVATED",bad)],t)
            self.assertEqual(r["new_warning_or_escalation_events"],0,bad)
            self.assertEqual(r["warning_state_counts"]["SOURCE_UNAVAILABLE_OR_UNQUALIFIED"],1,bad)
        r=self.run_eval([self.status(t,"NORMAL"),
                         self.status(t+timedelta(hours=1),"ELEVATED",drop=True)],t)
        self.assertEqual(r["new_warning_or_escalation_events"],0)
        self.assertEqual(r["warning_state_counts"]["SOURCE_UNAVAILABLE_OR_UNQUALIFIED"],1)

    def test_healthy_controls_and_bad_tracker_are_unchanged(self):
        t=START+timedelta(hours=3)
        r=self.run_eval([self.status(t,"NORMAL"),self.status(t+timedelta(hours=13),"BUILDING")],t)
        self.assertEqual(r["no_warning_snapshot_controls"]["all_qualified_no_warning_issuances_n"],2)
        bad=self.freeze(t+timedelta(hours=1),"ELEVATED","BAD")
        r=self.run_eval([self.status(t,"NORMAL"),bad],t)
        self.assertEqual(r["new_warning_or_escalation_events"],0)
        self.assertEqual(r["warning_state_counts"]["SOURCE_UNAVAILABLE_OR_UNQUALIFIED"],1)


class StormwatchProtectReviewBandTests(unittest.TestCase):
    """STORMWATCH SW1: frozen shadow PROTECT REVIEW band, ELEVATED to HIGH, before CONFIRMED.

    Policy controls only. Nothing here is a hit rate, an edge or a sell rule.
    """

    freeze=staticmethod(PullbackTimeboxResearchTests.freeze)
    tape=staticmethod(PullbackTimeboxResearchTests.tape)
    KEY="protect_review_action_band_shadow"

    def market(self, t, last=100.0, hours=100, fall_at=None, fall_to=96.0, collected_late=False):
        """Post-issue tape plus 24 completed prior closes; `last` is the newest one known at t."""
        from scripts.learning.pullback_warning_timeliness_shadow import iso
        market=self.tape(t,hours,fall_at=fall_at,fall_to=fall_to)
        for i in range(24):
            close=t-timedelta(hours=23)+timedelta(hours=i)
            clock=close+timedelta(hours=48) if collected_late and i==23 else close
            market[close]={"btc":last if i==23 else 100.0,"eth":200.0,
                           "source_window_end_utc":iso(clock)}
        return market

    def band(self, items, market, asof):
        from scripts.learning.pullback_warning_timeliness_shadow import evaluate
        return evaluate(items,market,asof)[self.KEY]

    def test_elevated_without_worsening_price_is_watch_not_review(self):
        t=START+timedelta(hours=3)
        b=self.band([self.freeze(t,"ELEVATED")],self.market(t,last=96.0),t+timedelta(hours=100))
        self.assertEqual(b["band_state_counts"],{"IN_BAND_WATCH":1})
        self.assertEqual(b["decisions"],[])
        self.assertEqual(b["review_episodes_n"],0)

    def test_elevated_with_prior24h_5pct_drawdown_opens_protect_review(self):
        from scripts.learning.pullback_warning_timeliness_shadow import iso, EXPIRY_HOURS
        t=START+timedelta(hours=3)
        item=self.freeze(t,"ELEVATED")
        item["data"]["sell_assessment"]={"contract":"COMPASS_SELL_ASSESSMENT_v1","state":"UNAVAILABLE"}
        item["data"]["protection_tracker"]["reentry_state"]="INACTIVE"
        item["data"]["cn_protection_state_basis"]="INHERITED_FROM_PRIOR_ISSUE"
        b=self.band([item],self.market(t,last=95.0),t+timedelta(hours=100))
        self.assertEqual(b["band_state_counts"],{"PROTECT_REVIEW":1})
        self.assertEqual(b["review_episodes_n"],1)
        d=b["decisions"][0]
        self.assertEqual(d["action_band"],"PROTECT_REVIEW")
        self.assertEqual(d["canonical_risk_state"],"ELEVATED")
        self.assertIn("PRICE_ONLY_PRIOR24H_PEAK_DRAWDOWN_AT_OR_BEYOND_5PCT",d["reasons"])
        self.assertIn("CANONICAL_STATE_INHERITED_NOT_REEVALUATED",d["contrary_evidence"])
        self.assertIn("NO_GOVERNED_SELL_OWNER_BOUND",d["contrary_evidence"])
        self.assertEqual(d["sell_owner_state"],"UNAVAILABLE")
        self.assertEqual(d["protection_owner_reentry_state"],"INACTIVE")
        self.assertEqual(d["reassess_by_utc"],iso(t+timedelta(hours=EXPIRY_HOURS)))
        self.assertTrue(d["manual_review_only"])
        self.assertFalse(d["sell_authority"])
        self.assertFalse(d["portfolio_action"])
        self.assertFalse(b["canonical_risk_state_changed"])
        self.assertEqual(b["trade_permission"],"NONE")
        self.assertIsNone(b["calibrated_probability"])
        self.assertIsNone(b["economically_executable_edge"])

    def test_exactly_at_threshold_boundary_follows_the_m6_proxy(self):
        t=START+timedelta(hours=3)
        just_inside=self.band([self.freeze(t,"ELEVATED")],self.market(t,last=95.01),t+timedelta(hours=100))
        self.assertEqual(just_inside["band_state_counts"],{"IN_BAND_WATCH":1})
        exactly=self.band([self.freeze(t,"ELEVATED")],self.market(t,last=95.0),t+timedelta(hours=100))
        self.assertEqual(exactly["band_state_counts"],{"PROTECT_REVIEW":1})

    def test_high_is_inside_the_band_and_confirmed_is_past_it(self):
        t=START+timedelta(hours=3)
        items=[self.freeze(t,"ELEVATED"),self.freeze(t+timedelta(hours=1),"HIGH"),
               self.freeze(t+timedelta(hours=2),"CONFIRMED")]
        b=self.band(items,self.market(t,last=100.0),t+timedelta(hours=100))
        self.assertEqual(b["band_state_counts"],
                         {"IN_BAND_WATCH":1,"PROTECT_REVIEW":1,"PAST_BAND_CONFIRMED":1})
        self.assertEqual(len(b["decisions"]),1)
        self.assertEqual(b["decisions"][0]["canonical_risk_state"],"HIGH")
        self.assertIn("CANONICAL_RISK_HIGH",b["decisions"][0]["reasons"])
        self.assertIn("PRICE_NOT_WORSENING",b["decisions"][0]["contrary_evidence"])

    def test_confirmed_never_opens_a_review(self):
        t=START+timedelta(hours=3)
        b=self.band([self.freeze(t,"CONFIRMED")],self.market(t,last=90.0),t+timedelta(hours=100))
        self.assertEqual(b["band_state_counts"],{"PAST_BAND_CONFIRMED":1})
        self.assertEqual(b["decisions"],[])

    def test_price_drop_alone_below_the_band_is_not_a_review(self):
        t=START+timedelta(hours=3)
        for state in ("NORMAL","BUILDING"):
            b=self.band([self.freeze(t,state)],self.market(t,last=90.0),t+timedelta(hours=100))
            self.assertEqual(b["band_state_counts"],{"NOT_IN_BAND":1},state)
            self.assertEqual(b["decisions"],[],state)

    def test_elevated_with_unknown_price_context_abstains(self):
        t=START+timedelta(hours=3)
        missing=self.band([self.freeze(t,"ELEVATED")],self.tape(t,100),t+timedelta(hours=100))
        self.assertEqual(missing["band_state_counts"],{"ABSTAIN_EVIDENCE_GAP":1})
        self.assertEqual(missing["decisions"],[])
        late=self.band([self.freeze(t,"ELEVATED")],
                       self.market(t,last=90.0,collected_late=True),t+timedelta(hours=100))
        self.assertEqual(late["band_state_counts"],{"ABSTAIN_EVIDENCE_GAP":1})
        self.assertEqual(late["decisions"],[])

    def test_high_with_unknown_price_context_still_reviews_and_says_so(self):
        t=START+timedelta(hours=3)
        b=self.band([self.freeze(t,"HIGH")],self.tape(t,100),t+timedelta(hours=100))
        self.assertEqual(b["band_state_counts"],{"PROTECT_REVIEW":1})
        self.assertIn("PRICE_CONTEXT_UNKNOWN",b["decisions"][0]["contrary_evidence"])

    def test_degraded_or_unqualified_freeze_never_enters_the_band(self):
        t=START+timedelta(hours=3)
        degraded=self.freeze(t,"HIGH")
        degraded["data"]["data_status"]="DEGRADED"
        bad_tracker=self.freeze(t+timedelta(hours=1),"HIGH","BAD")
        future=self.freeze(t+timedelta(hours=2),"HIGH")
        future["data"]["market_reference"]["observation_open_utc"]=(t+timedelta(hours=5)).isoformat()
        b=self.band([degraded,bad_tracker,future],self.market(t,last=90.0),t+timedelta(hours=100))
        self.assertEqual(b["band_state_counts"],{})
        self.assertEqual(b["decisions"],[])
        self.assertEqual(b["slot_census"]["slots_n"],0)

    def test_repeats_inside_the_72h_window_are_one_episode_and_expiry_reopens(self):
        t=START+timedelta(hours=3)
        items=[self.freeze(t+timedelta(hours=h),"HIGH") for h in (0,12,24,71,73,150)]
        b=self.band(items,self.market(t,hours=260),t+timedelta(hours=250))
        self.assertEqual(b["band_state_counts"],{"PROTECT_REVIEW":6})
        self.assertEqual(b["review_episodes_n"],3)
        self.assertEqual(b["repeat_within_open_review_n"],3)
        stamp_of=lambda h:(t+timedelta(hours=h)).isoformat().replace("+00:00","Z")
        self.assertEqual([d["issued_at_utc"] for d in b["decisions"]],[stamp_of(h) for h in (0,73,150)])
        self.assertEqual([r["issued_at_utc"] for r in b["decisions"][0]["repeats_in_this_report"]],
                         [stamp_of(h) for h in (12,24,71)])
        self.assertEqual({d["episode_role_in_this_report"] for d in b["decisions"]},{"OPENS_REVIEW_EPISODE"})

    def test_exactly_72h_later_is_a_new_episode_not_a_repeat(self):
        t=START+timedelta(hours=3)
        b=self.band([self.freeze(t,"HIGH"),self.freeze(t+timedelta(hours=72),"HIGH")],
                    self.market(t,hours=180),t+timedelta(hours=170))
        self.assertEqual((b["review_episodes_n"],b["repeat_within_open_review_n"]),(2,0))
        inside=self.band([self.freeze(t,"HIGH"),self.freeze(t+timedelta(hours=71),"HIGH")],
                         self.market(t,hours=180),t+timedelta(hours=170))
        self.assertEqual((inside["review_episodes_n"],inside["repeat_within_open_review_n"]),(1,1))

    def test_escalation_to_high_inside_an_open_review_is_shown_without_moving_the_clock(self):
        from scripts.learning.pullback_warning_timeliness_shadow import iso, EXPIRY_HOURS
        t=START+timedelta(hours=3)
        items=[self.freeze(t,"ELEVATED"),self.freeze(t+timedelta(hours=5),"HIGH"),
               self.freeze(t+timedelta(hours=6),"ELEVATED"),self.freeze(t+timedelta(hours=7),"HIGH")]
        market=self.market(t,last=94.0,hours=100)
        for when,row in market.items():
            if when>t:
                row["btc"]=94.0
        b=self.band(items,market,t+timedelta(hours=90))
        self.assertEqual((b["review_episodes_n"],b["escalation_within_open_review_n"],
                          b["repeat_within_open_review_n"]),(1,1,2))
        first,second=b["decisions"]
        self.assertEqual((first["canonical_risk_state"],first["episode_role_in_this_report"]),
                         ("ELEVATED","OPENS_REVIEW_EPISODE"))
        self.assertEqual((second["canonical_risk_state"],second["episode_role_in_this_report"]),
                         ("HIGH","ESCALATION_WITHIN_OPEN_REVIEW_CORRELATED"))
        self.assertEqual(second["episode_opened_at_utc"],iso(t))
        self.assertEqual(second["reassess_by_utc"],iso(t+timedelta(hours=EXPIRY_HOURS)))
        self.assertEqual(len(second["repeats_in_this_report"]),2)

    def test_decision_id_is_the_same_whichever_window_the_report_covers(self):
        t=START+timedelta(hours=3)
        items=[self.freeze(t+timedelta(hours=h),"HIGH") for h in (0,48,96,144,192)]
        market=self.market(t,hours=300)
        def ids(rows):
            b=self.band(rows,market,t+timedelta(hours=290))
            out,openers={},[]
            for d in b["decisions"]:
                out[d["issued_at_utc"]]=d["decision_id"]
                openers.append(d["issued_at_utc"])
                for r in d["repeats_in_this_report"]:
                    out[r["issued_at_utc"]]=r["decision_id"]
            return out,openers,b
        full,full_openers,full_band=ids(items)
        late,late_openers,_=ids(items[1:])
        self.assertEqual(len(full),5)
        self.assertEqual(len(set(full.values())),5)
        self.assertEqual(late,{k:v for k,v in full.items() if k in late})
        # The grouping does move with the window, and the report says so.
        self.assertNotEqual(late_openers,[k for k in full_openers if k in late])
        self.assertEqual(full_band["decision_id_scope"],"AT_ISSUE_INPUTS_OF_ONE_ISSUANCE_STABLE_ACROSS_REPORTS")
        self.assertEqual(full_band["episode_grouping_scope"],
                         "RELATIVE_TO_THE_ROWS_IN_THIS_REPORT_FULL_HISTORY_IS_REFERENCE")
        # A different prior row (NORMAL before HIGH is a fresh transition) must not change the id either.
        seeded,_,_=ids([self.freeze(t+timedelta(hours=47),"NORMAL")]+items[1:])
        self.assertEqual(seeded,late)

    def test_slots_are_fixed_utc_12h_buckets(self):
        day=START+timedelta(days=1)
        same=self.band([self.freeze(day+timedelta(hours=3),"HIGH"),self.freeze(day+timedelta(hours=11),"HIGH")],
                       self.market(day+timedelta(hours=3),hours=120),day+timedelta(hours=110))
        self.assertEqual(same["slot_census"]["slots_n"],1)
        split=self.band([self.freeze(day+timedelta(hours=3),"HIGH"),self.freeze(day+timedelta(hours=13),"HIGH")],
                        self.market(day+timedelta(hours=3),hours=120),day+timedelta(hours=110))
        self.assertEqual(split["slot_census"]["slots_n"],2)

    def test_decision_is_frozen_against_later_market_data(self):
        t=START+timedelta(hours=3)
        early=self.band([self.freeze(t,"ELEVATED")],self.market(t,last=94.0,hours=5),t+timedelta(hours=2))
        late=self.band([self.freeze(t,"ELEVATED")],
                       self.market(t,last=94.0,hours=100,fall_at=3,fall_to=80.0),t+timedelta(hours=100))
        a,b=early["decisions"][0],late["decisions"][0]
        self.assertEqual(a["decision_id"],b["decision_id"])
        self.assertEqual(a["decision_inputs_sha256"],b["decision_inputs_sha256"])
        self.assertRegex(a["decision_id"],r"^PRV-[0-9a-f]{16}$")
        self.assertEqual(a["outcomes"]["12h"]["maturity"],"PENDING")
        self.assertEqual(b["outcomes"]["12h"]["maturity"],"MATURED_EXPOST_ONLY")
        frozen=lambda d:{k:v for k,v in d.items() if k!="outcomes"}
        self.assertEqual(frozen(a),frozen(b))
        other=self.band([self.freeze(t,"ELEVATED")],self.market(t,last=93.0,hours=5),t+timedelta(hours=2))
        self.assertNotEqual(other["decisions"][0]["decision_id"],a["decision_id"])

    def test_slot_census_counts_hits_false_alarms_misses_and_pending(self):
        t=START+timedelta(hours=3)
        # t:      ELEVATED, already -6% from the prior 24h peak; falls to 90 at +4h: review, hit.
        # t+12h:  the 24h window still holds the peak: review; flat at 90 through +84h: false alarm.
        # t+36h:  flat 24h window: watch only; the fall to 80 at +85h is a missed downside.
        # t+130h: watch; its windows are still open at the analysis clock: pending.
        market=self.market(t,last=94.0,hours=140)
        for when,row in market.items():
            hours=(when-t).total_seconds()/3600
            if 4<=hours<85:
                row["btc"]=90.0
            elif hours>=85:
                row["btc"]=80.0
        items=[self.freeze(t+timedelta(hours=h),"ELEVATED") for h in (0,12,36,130)]
        b=self.band(items,market,t+timedelta(hours=135))
        census=b["slot_census"]
        self.assertEqual(census["slots_n"],4)
        h=census["horizons"]["72h"]
        self.assertEqual((h["matured_n"],h["pending_n"],h["unknown_n"]),(3,1,0))
        self.assertEqual(h["observed_downside_n"],2)
        self.assertEqual(h["protect_review_n"],2)
        self.assertEqual(h["protect_review_hit_n"],1)
        self.assertEqual(h["protect_review_false_alarm_n"],1)
        self.assertEqual(h["missed_downside_n"],1)
        self.assertEqual(h["always_hold_missed_downside_n"],2)
        self.assertEqual(h["always_protect_false_alarm_n"],1)
        self.assertIsNone(h["skill_or_edge"])
        self.assertEqual(h["price_only_alert_n"],h["protect_review_n"])

    def test_pending_review_is_never_a_false_alarm(self):
        t=START+timedelta(hours=3)
        b=self.band([self.freeze(t,"HIGH")],self.market(t,hours=5),t+timedelta(hours=2))
        for name in ("12h","24h","72h"):
            h=b["slot_census"]["horizons"][name]
            self.assertEqual((h["matured_n"],h["pending_n"]),(0,1),name)
            self.assertEqual(h["protect_review_false_alarm_n"],0,name)
            self.assertEqual(h["protect_review_n"],0,name)


if __name__ == "__main__":
    unittest.main()

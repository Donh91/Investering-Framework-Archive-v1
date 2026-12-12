import unittest
from datetime import datetime, timedelta, timezone

from scripts.data_ping.compass_event_refresh import _ladder_materially_changed, _missing_scheduled_freeze, _public_refresh_message, evaluate, heat_state, hourly_source_liveness


NOW = datetime(2026, 9, 18, 16, 0, tzinfo=timezone.utc)


def auto_state(*, source_sha="new-source", breadth=0.60, ethbtc=0.031, validation="PASS", fresh_minutes=10, observation_open="2026-09-18T15:00:00Z", predecessor_observation="2026-09-18T14:00:00Z", deltas=None):
    fresh=(NOW-timedelta(minutes=fresh_minutes)).isoformat().replace("+00:00","Z")
    return {
        "packet_sha256": source_sha,
        "packet_generated_at_utc": fresh,
        "validation_status": validation,
        "decision_context_status": "PASS",
        "blockers": [],
        "normalized_state": {
            "live_market": {"btc_usdt": 80000.0, "eth_usdt": 2500.0, "ethbtc": ethbtc, "observation_open_utc": observation_open},
            "breadth": {"aggregate": {"advance_ratio": breadth}},
            "entry_signal_reference": {"state": "WAIT"},
        },
        "predecessor": {
            "status": "AVAILABLE",
            "market_observation_open_utc": predecessor_observation,
        },
        "deltas_since_prior_auto_packet": deltas if deltas is not None else {
            "btc_usdt": {"pct": 0.2},
            "eth_usdt": {"pct": 0.3},
            "ethbtc": {"pct": 0.1},
        },
        "source_health": {
            "hourly_market": {
                "freshness": {
                    "status": "PASS",
                    "pointer_freshness": {"status": "PASS", "timestamp": fresh, "max_age_seconds": 10800},
                    "retrieval_freshness": {"status": "PASS", "timestamp": fresh, "max_age_seconds": 10800},
                    "session_coverage_freshness": {"status": "PASS", "timestamp": fresh, "max_age_seconds": 10800},
                    "source_observation_freshness": {"status": "PASS", "timestamp": fresh, "max_age_seconds": 10800},
                }
            }
        },
    }


def entry(*, temp="NORMAL", btc=1.0, eth=1.5, median=1.0):
    return {
        "execution_temperature": temp,
        "market_snapshot": {
            "btc_return_24h_pct": btc,
            "eth_return_24h_pct": eth,
            "median_return_24h_pct": median,
        },
    }


def cn_package(*, risk="NORMAL", risk_class="UNKNOWN", distribution="NONE", direction="NO_EDGE"):
    return {
        "market_state": "Structured test context.",
        "base_case_this_week": "Narrative context only.",
        "base_case_2_3_weeks": "Narrative context only.",
        "base_case_4_8_weeks": "Narrative context only.",
        "decision_projection": {
            "contract": "CYCLE_NAVIGATOR_DECISION_PROJECTION_v1",
            "next_1_3d": {"direction": direction, "summary": "Structured test lane."},
            "next_5_7d": {"direction": direction, "summary": "Structured test lane."},
            "weeks_4_8": {
                "state": "UNCLEAR",
                "warning": "NONE",
                "direction": "NO_EDGE",
                "action_posture": "HOLD",
                "summary": "Structured test lane.",
                "through_date": None,
                "horizon_days": None,
                "eta": "UNKNOWN",
                "confidence": "LOW",
            },
            "protection": {
                "pullback_risk_state": risk,
                "pullback_class": risk_class,
                "distribution_risk": distribution,
                "eta_window": "UNKNOWN",
                "confidence_quality": "HIGH" if risk in {"HIGH", "CONFIRMED"} else "MEDIUM",
                "drivers": ["Structured test protection state."],
                "invalidation": "Later structured evidence must explicitly change this state.",
            },
        },
    }

def compass(*, source_sha="old-source", action="HOLD_WAIT", data_status="OK", issued_at=None, protection=None):
    out = {
        "issued_at_utc": issued_at or (NOW-timedelta(hours=6)).isoformat().replace("+00:00","Z"),
        "source_bindings": {"auto_market_state": {"packet_sha256": source_sha}},
        "data_status": data_status,
        "action_now": action,
        "market_now": {"directional_state": "BULLISH", "regime": "HOLD_WAIT"},
        "capitalization_ladder": [
            {"segment": "BTC", "status": "HOLD", "action": "HOLD"},
            {"segment": "ETH", "status": "HOLD", "action": "HOLD"},
            {"segment": "LARGE_CAPS", "status": "WAIT", "action": "WAIT"},
            {"segment": "MID_CAPS", "status": "WAIT", "action": "WAIT"},
            {"segment": "SMALL_CAPS", "status": "WAIT", "action": "WAIT"},
            {"segment": "MICROCAPS", "status": "HARD_WAIT", "action": "HARD_WAIT"},
        ],
    }
    if protection is not None:
        out["protection_tracker"] = protection
    return out


def decision(**kwargs):
    a=kwargs.pop("auto", auto_state())
    return evaluate(
        auto_state=a,
        auto_pointer={"packet_sha256": a["packet_sha256"]},
        latest_compass=kwargs.pop("latest", compass()),
        entry_latest=kwargs.pop("entry_latest", entry()),
        prior_state=kwargs.pop("prior_state", {"last_heat_state": "NORMAL"}),
        cn_package=cn_package(),
        cn_binding={"status": "PASS"},
        now=NOW,
        hourly_pointer=kwargs.pop("hourly_pointer", None),
    )


def hourly_fixture(*, minutes_old=40):
    observed = (NOW - timedelta(minutes=minutes_old)).isoformat().replace("+00:00", "Z")
    retrieved = (NOW - timedelta(minutes=5)).isoformat().replace("+00:00", "Z")
    return {
        "contract": "HOURLY_SEQUENCE_LATEST_POINTER_v2_2",
        "status": "COMPLETE",
        "window_end_utc": observed,
        "retrieved_at_utc": retrieved,
        "requested_hours": 26,
        "spot_complete_hours": 26,
        "spot_flow_complete_hours": 26,
        "derivatives_oi_complete_hours": 26,
        "long_short_complete_hours": 26,
    }


class CompassEventRefreshTests(unittest.TestCase):
    def test_hourly_stale_even_when_compass_owner_packet_is_fresh(self):
        # Exact incident class: 101.25-minute-old source, but source packet TTL
        # still PASS. Hourly recovery must precede any new Compass dispatch.
        pointer = hourly_fixture(minutes_old=101.25)
        a = auto_state(fresh_minutes=10)
        out = decision(auto=a, hourly_pointer=pointer, latest=compass(source_sha="old-source"))
        self.assertFalse(out["dispatch"])
        self.assertTrue(out["upstream_refresh_required"])
        self.assertEqual(out["reason"], "HOURLY_OWNER_OBSERVATION_STALE")
        self.assertEqual(out["hourly_source_reason"], "HOURLY_OBSERVATION_OLDER_THAN_65M")
        self.assertFalse(out["authority"]["portfolio_execution"])
        self.assertFalse(out["authority"]["forecast_change"])

    def test_hourly_missing_malformed_or_incomplete_is_recovery_only(self):
        cases = ({}, {"contract": "HOURLY_SEQUENCE_LATEST_POINTER_v2_2"},
                 dict(hourly_fixture(minutes_old=40), spot_complete_hours=25),
                 dict(hourly_fixture(minutes_old=40), status="DEGRADED"),
                 dict(hourly_fixture(minutes_old=40), retrieved_at_utc="2099-01-01T00:00:00Z"))
        for pointer in cases:
            with self.subTest(pointer=pointer):
                out = decision(hourly_pointer=pointer)
                self.assertTrue(out["upstream_refresh_required"])
                self.assertFalse(out["dispatch"])
                self.assertEqual(out["reason"], "HOURLY_OWNER_OBSERVATION_STALE")

    def test_hourly_65m_boundary_and_observation_from_future(self):
        self.assertEqual(hourly_source_liveness(hourly_fixture(minutes_old=65), NOW)["status"], "PASS")
        self.assertEqual(hourly_source_liveness(hourly_fixture(minutes_old=65.01), NOW)["status"], "STALE")
        self.assertEqual(hourly_source_liveness(hourly_fixture(minutes_old=-1), NOW)["status"], "STALE")

    def test_fresh_hourly_does_not_change_existing_compass_semantics(self):
        out = decision(auto=auto_state(source_sha="same"),
                       latest=compass(source_sha="same"),
                       hourly_pointer=hourly_fixture(minutes_old=40))
        self.assertFalse(out["dispatch"])
        self.assertFalse(out["upstream_refresh_required"])
        self.assertEqual(out["reason"], "LATEST_COMPASS_ALREADY_BINDS_CURRENT_OWNER_PACKET")


    def test_schema_only_unavailable_rung_is_not_material(self):
        previous = [
            {"segment": "BTC", "status": "HOLD"},
            {"segment": "ETH", "status": "HOLD"},
            {"segment": "MICROCAPS", "status": "HARD_WAIT"},
        ]
        current = previous + [{"segment": "MEMES", "status": "UNAVAILABLE"}]
        self.assertFalse(_ladder_materially_changed(previous, current))
        promoted = previous + [{"segment": "MEMES", "status": "PREPARE"}]
        self.assertTrue(_ladder_materially_changed(previous, promoted))

    def test_missed_morning_freeze_triggers_current_time_recovery_not_sell(self):
        zeros = {k: {"pct": 0.0} for k in ("btc_usdt", "eth_usdt", "ethbtc")}
        a = auto_state(
            observation_open="2026-09-18T15:00:00Z",
            predecessor_observation="2026-09-18T15:00:00Z",
            deltas=zeros,
        )
        latest = compass(
            issued_at=(NOW - timedelta(hours=14)).isoformat().replace("+00:00", "Z")
        )
        result = decision(auto=a, latest=latest)
        self.assertTrue(result["dispatch"])
        self.assertIn("SCHEDULED_FREEZE_MISSING", result["cause_codes"])
        self.assertEqual(result["missing_scheduled_freeze"], "MORNING")
        self.assertFalse(result["authority"]["portfolio_execution"])
        self.assertFalse(result["authority"]["forecast_change"])

    def test_latest_issue_after_slot_does_not_trigger_recovery(self):
        a = auto_state(
            observation_open="2026-09-18T15:00:00Z",
            predecessor_observation="2026-09-18T15:00:00Z",
            deltas={k: {"pct": 0.0} for k in ("btc_usdt", "eth_usdt", "ethbtc")},
        )
        result = decision(auto=a, latest=compass(
            issued_at=(NOW - timedelta(hours=6)).isoformat().replace("+00:00", "Z")
        ))
        self.assertFalse(result["dispatch"])
        self.assertIsNone(result["missing_scheduled_freeze"])
        self.assertEqual(result["reason"], "NO_MATERIAL_CHANGE")

    def test_missed_freeze_respects_existing_inflight_request(self):
        old = (NOW-timedelta(hours=14)).isoformat().replace("+00:00","Z")
        result = decision(latest=compass(issued_at=old), prior_state={
            "last_heat_state": "NORMAL",
            "last_requested_source_sha": "new-source",
            "last_request_at_utc": (NOW - timedelta(minutes=5)).isoformat().replace("+00:00", "Z"),
        })
        self.assertFalse(result["dispatch"])
        self.assertEqual(result["reason"], "REQUEST_IN_FLIGHT")
        self.assertIn("SCHEDULED_FREEZE_MISSING", result["suppressed_cause_codes"])

    def test_missed_freeze_grace_and_dst_boundary(self):
        issue = "2026-03-29T06:16:00Z"  # 08:16 Europe/Copenhagen CEST
        self.assertIsNone(_missing_scheduled_freeze(
            datetime(2026, 3, 29, 6, 59, tzinfo=timezone.utc), issue))
        self.assertEqual(_missing_scheduled_freeze(
            datetime(2026, 3, 29, 7, 3, tzinfo=timezone.utc), issue), "MORNING")
        self.assertIsNone(_missing_scheduled_freeze(
            datetime(2026, 3, 29, 7, 3, tzinfo=timezone.utc),
            "2026-03-29T06:17:00Z"
        ))
        # After transition to CET, 08:17 local is 07:17 UTC.
        self.assertEqual(_missing_scheduled_freeze(
            datetime(2026, 10, 25, 8, 3, tzinfo=timezone.utc),
            "2026-10-25T07:16:00Z"), "MORNING")
        self.assertIsNone(_missing_scheduled_freeze(
            datetime(2026, 10, 25, 7, 59, tzinfo=timezone.utc),
            "2026-10-25T07:16:00Z"))

    def test_previous_evening_miss_survives_midnight(self):
        # Oct 11 02:55 CPH is Oct 11 00:55Z: yesterday's 20:17 slot
        # was missed, even though today's 08:17 slot is not due.
        now = datetime(2026, 10, 11, 0, 55, tzinfo=timezone.utc)
        morning_only = "2026-10-10T06:20:00Z"
        self.assertEqual(
            _missing_scheduled_freeze(now, morning_only), "PREVIOUS_EVENING")
        # Genuine late evening/current-time issue supersedes missed slot.
        self.assertIsNone(_missing_scheduled_freeze(
            now, "2026-10-10T22:35:49Z"))
        # A short delay before the 20:17+45m grace should not alarm.
        before_grace = datetime(2026, 10, 10, 18, 45, tzinfo=timezone.utc)
        self.assertIsNone(_missing_scheduled_freeze(before_grace, morning_only))

    def test_missed_publication_message_is_not_fake_market_move(self):
        text = _public_refresh_message(["SCHEDULED_FREEZE_MISSING"])
        self.assertIn("Scheduled Compass update missed", text)
        self.assertIn("does not indicate a new market move", text)
        self.assertNotIn("Material market move or decision-state", text)
        retry = _public_refresh_message(["PRIOR_REQUEST_NOT_BOUND_RETRY", "SCHEDULED_FREEZE_MISSING"])
        self.assertEqual(retry, text)
        mixed = _public_refresh_message(["SCHEDULED_FREEZE_MISSING", "MARKET_STATE_CHANGED"])
        self.assertNotEqual(mixed, text)
        market = _public_refresh_message(["MARKET_STATE_CHANGED"])
        self.assertIn("reassessment", market)
        protective = _public_refresh_message(["PROTECTION_STATE_CHANGED"])
        self.assertIn("Protection or re-entry", protective)

    def test_no_recovery_without_verifiable_original_issue_time(self):
        self.assertIsNone(_missing_scheduled_freeze(NOW, None))
        self.assertIsNone(_missing_scheduled_freeze(NOW, "not-utc"))
        self.assertIsNone(_missing_scheduled_freeze(NOW, "2099-01-01T00:00:00Z"))

    def test_same_fresh_source_does_not_hide_missed_scheduled_publication(self):
        # As-of clocks are internally consistent: this SAME immutable packet
        # existed BEFORE the 08:17 CPH slot, is still fresh at 09:05 CPH,
        # but the last issued forecast was 08:16 CPH. A missed publication
        # is a different event from new market-data materiality.
        a = auto_state(source_sha="same")
        src = "2026-09-18T06:14:00Z"
        a["packet_generated_at_utc"] = src
        for status in a["source_health"]["hourly_market"]["freshness"].values():
            if isinstance(status, dict):
                status["timestamp"] = src
        a["normalized_state"]["live_market"]["observation_open_utc"] = "2026-09-18T06:00:00Z"
        a["predecessor"]["market_observation_open_utc"] = "2026-09-18T05:00:00Z"
        kw = dict(auto_state=a, auto_pointer={"packet_sha256": "same"},
                  latest_compass=compass(source_sha="same",
                                        issued_at="2026-09-18T06:16:00Z"),
                  entry_latest=entry(), prior_state={"last_heat_state": "NORMAL"},
                  cn_package=cn_package(), cn_binding={"status": "PASS"})
        before_grace = evaluate(**kw, now=datetime(2026, 9, 18, 7, 0, tzinfo=timezone.utc))
        self.assertFalse(before_grace["dispatch"])
        self.assertEqual(before_grace["reason"], "LATEST_COMPASS_ALREADY_BINDS_CURRENT_OWNER_PACKET")
        missed = evaluate(**kw, now=datetime(2026, 9, 18, 7, 5, tzinfo=timezone.utc))
        self.assertTrue(missed["dispatch"])
        self.assertEqual(missed["missing_scheduled_freeze"], "MORNING")
        self.assertIn("SCHEDULED_FREEZE_MISSING", missed["cause_codes"])
        self.assertFalse(missed["authority"]["portfolio_execution"])
        self.assertFalse(missed["authority"]["forecast_change"])

    def test_same_source_missed_slot_tracks_inflight_and_retries_after_20m(self):
        # Temporal replay: source 08:14 CPH, issued 08:16, 08:17 scheduled
        # slot missing, 09:05 current-time refresh request never bound.
        a = auto_state(source_sha="same")
        original = "2026-09-18T06:14:00Z"
        a["packet_generated_at_utc"] = original
        for value in a["source_health"]["hourly_market"]["freshness"].values():
            if isinstance(value, dict):
                value["timestamp"] = original
        a["normalized_state"]["live_market"]["observation_open_utc"] = "2026-09-18T06:00:00Z"
        a["predecessor"]["market_observation_open_utc"] = "2026-09-18T05:00:00Z"
        kw = dict(
            auto_state=a,
            auto_pointer={"packet_sha256": "same"},
            latest_compass=compass(source_sha="same", issued_at="2026-09-18T06:16:00Z"),
            entry_latest=entry(),
            prior_state={
                "last_heat_state": "NORMAL",
                "last_requested_source_sha": "same",
                "last_request_at_utc": "2026-09-18T07:05:00Z",
            },
            cn_package=cn_package(), cn_binding={"status": "PASS"},
        )
        in_flight = evaluate(**kw, now=datetime(2026, 9, 18, 7, 15, tzinfo=timezone.utc))
        self.assertFalse(in_flight["dispatch"])
        self.assertEqual(in_flight["reason"], "REQUEST_IN_FLIGHT")
        self.assertIn("SCHEDULED_FREEZE_MISSING", in_flight["suppressed_cause_codes"])

        retry = evaluate(**kw, now=datetime(2026, 9, 18, 7, 25, tzinfo=timezone.utc))
        self.assertTrue(retry["dispatch"])
        self.assertEqual(retry["reason"], "MATERIAL_REASSESSMENT_REQUIRED")
        self.assertIn("PRIOR_REQUEST_NOT_BOUND_RETRY", retry["cause_codes"])
        self.assertIn("SCHEDULED_FREEZE_MISSING", retry["cause_codes"])
        self.assertFalse(retry["authority"]["portfolio_execution"])
        self.assertIn("Scheduled Compass update missed",
                      _public_refresh_message(retry["cause_codes"]))

        # Requests for other source identities cannot create false same-SHA
        # retry evidence against the unchanged current packet.
        unrelated = dict(kw, prior_state={
            "last_heat_state": "NORMAL",
            "last_requested_source_sha": "different-source",
            "last_request_at_utc": "2026-09-18T07:05:00Z",
        })
        fresh = evaluate(**unrelated, now=datetime(2026, 9, 18, 7, 25, tzinfo=timezone.utc))
        self.assertNotIn("PRIOR_REQUEST_NOT_BOUND_RETRY", fresh.get("cause_codes", []))

    def test_persistent_downside_heat_does_not_duplicate_missed_slot_recovery(self):
        # Accepted same-source recovery at 09:05 CPH; a persistent HOT
        # downside episode is NOT a new protection deterioration.
        a = auto_state(source_sha="same")
        original = "2026-09-18T06:14:00Z"
        a["packet_generated_at_utc"] = original
        for value in a["source_health"]["hourly_market"]["freshness"].values():
            if isinstance(value, dict):
                value["timestamp"] = original
        a["normalized_state"]["live_market"]["observation_open_utc"] = "2026-09-18T06:00:00Z"
        a["predecessor"]["market_observation_open_utc"] = "2026-09-18T05:00:00Z"
        prior = {
            "last_heat_state": "HOT_DOWNSIDE_REASSESSMENT",
            "last_requested_source_sha": "same",
            "last_request_at_utc": "2026-09-18T07:05:00Z",
        }
        kw = dict(
            auto_state=a, auto_pointer={"packet_sha256": "same"},
            latest_compass=compass(source_sha="same", issued_at="2026-09-18T06:16:00Z"),
            entry_latest=entry(temp="NORMAL", btc=-8.5, eth=-5, median=-2),
            prior_state=prior, cn_package=cn_package(), cn_binding={"status": "PASS"},
        )
        in_flight = evaluate(**kw, now=datetime(2026, 9, 18, 7, 10, tzinfo=timezone.utc))
        self.assertFalse(in_flight["dispatch"])
        self.assertEqual(in_flight["reason"], "REQUEST_IN_FLIGHT")
        self.assertFalse(in_flight["protective_bypass"])
        self.assertIn("SCHEDULED_FREEZE_MISSING", in_flight["suppressed_cause_codes"])

        retry = evaluate(**kw, now=datetime(2026, 9, 18, 7, 26, tzinfo=timezone.utc))
        self.assertTrue(retry["dispatch"])
        self.assertIn("PRIOR_REQUEST_NOT_BOUND_RETRY", retry["cause_codes"])
        self.assertIn("SCHEDULED_FREEZE_MISSING", retry["cause_codes"])
        self.assertFalse(retry["protective_bypass"])

        # A genuinely NEW downside episode still bypasses the in-flight
        # cooldown so urgent protective reassessment remains possible.
        newly_hot = evaluate(
            **dict(kw, prior_state=dict(prior, last_heat_state="NORMAL")),
            now=datetime(2026, 9, 18, 7, 10, tzinfo=timezone.utc),
        )
        self.assertTrue(newly_hot["dispatch"])
        self.assertTrue(newly_hot["protective_bypass"])
        self.assertIn("MARKET_HEAT_ENTERED", newly_hot["cause_codes"])

    def test_same_source_never_dispatches(self):
        a=auto_state(source_sha="same")
        out=decision(auto=a, latest=compass(source_sha="same"), entry_latest=entry(temp="HOT", btc=9))
        self.assertFalse(out["dispatch"])
        self.assertFalse(out["upstream_refresh_required"])
        self.assertEqual(out["reason"], "LATEST_COMPASS_ALREADY_BINDS_CURRENT_OWNER_PACKET")

    def test_stale_owner_evidence_requests_upstream_recovery_before_same_source_noop(self):
        a=auto_state(source_sha="same", fresh_minutes=240)
        out=decision(auto=a, latest=compass(source_sha="same"))
        self.assertFalse(out["dispatch"])
        self.assertTrue(out["upstream_refresh_required"])
        self.assertEqual(out["reason"], "UPSTREAM_OWNER_FRESHNESS_STALE")
        self.assertTrue(out["owner_freshness_reasons"])

    def test_action_change_dispatches_without_masquerading_as_market_change(self):
        out=decision(latest=compass(action="PREPARE"))
        self.assertTrue(out["dispatch"])
        self.assertIn("ACTION_STATE_CHANGED", out["cause_codes"])
        self.assertNotIn("MARKET_STATE_CHANGED", out["cause_codes"])

    def test_repeated_same_price_observation_does_not_emit_market_state_change(self):
        zeros = {
            "btc_usdt": {"pct": 0.0},
            "eth_usdt": {"pct": 0.0},
            "ethbtc": {"pct": 0.0},
        }
        a=auto_state(
            observation_open="2026-09-18T15:00:00Z",
            predecessor_observation="2026-09-18T15:00:00Z",
            deltas=zeros,
        )
        latest=compass()
        out=decision(auto=a, latest=latest)
        self.assertFalse(out["dispatch"])
        self.assertEqual(out["reason"], "NO_MATERIAL_CHANGE")
        self.assertEqual(
            out["current_market_state"]["directional_state"],
            "UNCHANGED_NO_NEW_OBSERVATION",
        )
        self.assertFalse(out["current_market_state"]["new_price_observation"])
        self.assertNotIn("MARKET_STATE_CHANGED", out.get("cause_codes", []))

    def test_hot_episode_enters_once(self):
        out=decision(entry_latest=entry(temp="HOT", btc=9), prior_state={"last_heat_state": "NORMAL"})
        self.assertTrue(out["dispatch"])
        self.assertIn("MARKET_HEAT_ENTERED", out["cause_codes"])

        second=decision(
            entry_latest=entry(temp="HOT", btc=9),
            prior_state={"last_heat_state": "HOT_UPSIDE_REASSESSMENT"},
        )
        self.assertFalse(second["dispatch"])

    def test_symmetric_downside_heat_is_reassessment_only(self):
        state, detail=heat_state(entry(temp="NORMAL", btc=-8.2, eth=-4, median=-2))
        self.assertEqual(state, "HOT_DOWNSIDE_REASSESSMENT")
        self.assertEqual(
            detail["downside_semantics"],
            "SYMMETRIC_REUSE_OF_EXISTING_HEAT_MAGNITUDES_EVENT_ONLY",
        )
        out=decision(
            entry_latest=entry(temp="NORMAL", btc=-8.2, eth=-4, median=-2),
            prior_state={"last_heat_state": "NORMAL"},
        )
        self.assertTrue(out["dispatch"])
        self.assertIn("MARKET_HEAT_ENTERED", out["cause_codes"])

    def test_heat_does_not_dispatch_from_degraded_evidence(self):
        a=auto_state(validation="FAIL")
        latest=compass(data_status="DEGRADED", action="HOLD_WAIT_DATA_DEGRADED")
        latest["market_now"]={"directional_state":"UNAVAILABLE","regime":"DATA_DEGRADED"}
        latest["capitalization_ladder"]=[
            {"segment":seg,"status":"UNAVAILABLE"}
            for seg in ["BTC","ETH","LARGE_CAPS","MID_CAPS","SMALL_CAPS","MICROCAPS"]
        ]
        out=decision(
            auto=a,
            latest=latest,
            entry_latest=entry(temp="HOT", btc=9),
            prior_state={"last_heat_state": "NORMAL"},
        )
        self.assertFalse(out["dispatch"])
        self.assertNotIn("MARKET_HEAT_ENTERED", out.get("cause_codes", []))

    def test_degraded_owner_health_dispatches_fail_closed_update(self):
        a=auto_state(validation="FAIL")
        out=decision(auto=a)
        self.assertTrue(out["dispatch"])
        self.assertIn("DATA_HEALTH_CHANGED", out["cause_codes"])
        self.assertEqual(out["current_data_status"], "DEGRADED")

    def test_nonprotective_market_change_inside_cooldown_is_suppressed(self):
        latest=compass(issued_at=(NOW-timedelta(minutes=30)).isoformat().replace("+00:00","Z"))
        latest["market_now"]={"directional_state":"MIXED","regime":"HOLD_WAIT"}
        out=decision(
            latest=latest,
            prior_state={
                "last_heat_state": "NORMAL",
                "last_requested_source_sha": "previous-request",
                "last_request_at_utc": (NOW-timedelta(hours=1)).isoformat().replace("+00:00","Z"),
            },
        )
        self.assertFalse(out["dispatch"])
        self.assertEqual(out["reason"], "COOLDOWN_ACTIVE")
        self.assertIn("MARKET_STATE_CHANGED", out["suppressed_cause_codes"])

    def test_data_health_degradation_bypasses_cooldown(self):
        a=auto_state(validation="FAIL")
        out=decision(
            auto=a,
            latest=compass(issued_at=(NOW-timedelta(minutes=30)).isoformat().replace("+00:00","Z")),
            prior_state={
                "last_heat_state": "NORMAL",
                "last_requested_source_sha": "previous-request",
                "last_request_at_utc": (NOW-timedelta(hours=1)).isoformat().replace("+00:00","Z"),
            },
        )
        self.assertTrue(out["dispatch"])
        self.assertTrue(out["protective_bypass"])
        self.assertIn("DATA_HEALTH_CHANGED", out["cause_codes"])

    def test_downside_heat_bypasses_cooldown(self):
        out=decision(
            latest=compass(issued_at=(NOW-timedelta(minutes=30)).isoformat().replace("+00:00","Z")),
            entry_latest=entry(temp="NORMAL", btc=-8.5, eth=-5, median=-2),
            prior_state={
                "last_heat_state": "NORMAL",
                "last_requested_source_sha": "previous-request",
                "last_request_at_utc": (NOW-timedelta(hours=1)).isoformat().replace("+00:00","Z"),
            },
        )
        self.assertTrue(out["dispatch"])
        self.assertTrue(out["protective_bypass"])
        self.assertIn("MARKET_HEAT_ENTERED", out["cause_codes"])

    def test_request_in_flight_suppresses_duplicate_risk_on_dispatch(self):
        out=decision(
            latest=(lambda x: (x.update({"market_now":{"directional_state":"MIXED","regime":"HOLD_WAIT"}}) or x))(compass()),
            prior_state={
                "last_heat_state": "NORMAL",
                "last_requested_source_sha": "new-source",
                "last_request_at_utc": (NOW-timedelta(minutes=5)).isoformat().replace("+00:00","Z"),
            },
        )
        self.assertFalse(out["dispatch"])
        self.assertEqual(out["reason"], "REQUEST_IN_FLIGHT")
        self.assertIn("MARKET_STATE_CHANGED", out["suppressed_cause_codes"])

    def test_nonprotective_event_defers_to_imminent_scheduled_slot(self):
        near=datetime(2026, 9, 18, 18, 0, tzinfo=timezone.utc)  # 20:00 CPH, 17m before fixed slot
        a=auto_state()
        out=evaluate(
            auto_state=a,
            auto_pointer={"packet_sha256": a["packet_sha256"]},
            latest_compass=(lambda x: (x.update({"market_now":{"directional_state":"MIXED","regime":"HOLD_WAIT"}}) or x))(compass()),
            entry_latest=entry(),
            prior_state={"last_heat_state": "NORMAL"},
            cn_package=cn_package(),
            cn_binding={"status": "PASS"},
            now=near,
        )
        self.assertFalse(out["dispatch"])
        self.assertEqual(out["reason"], "SCHEDULED_SLOT_IMMINENT")
        self.assertIn("MARKET_STATE_CHANGED", out["suppressed_cause_codes"])
        self.assertLessEqual(out["seconds_to_next_scheduled_compass"], 30*60)

    def test_protective_event_does_not_wait_for_imminent_slot(self):
        near=datetime(2026, 9, 18, 18, 0, tzinfo=timezone.utc)
        a=auto_state(validation="FAIL")
        out=evaluate(
            auto_state=a,
            auto_pointer={"packet_sha256": a["packet_sha256"]},
            latest_compass=compass(),
            entry_latest=entry(),
            prior_state={"last_heat_state": "NORMAL"},
            cn_package=cn_package(),
            cn_binding={"status": "PASS"},
            now=near,
        )
        self.assertTrue(out["dispatch"])
        self.assertTrue(out["protective_bypass"])

    def test_protection_escalation_bypasses_cooldown(self):
        a=auto_state()
        latest=compass(
            protection={
                "pullback_risk_state": "NORMAL",
                "pullback_class": "UNKNOWN",
                "distribution_risk": "NONE",
                "eta_window": "UNKNOWN",
                "confidence_quality": "MEDIUM",
                "reentry_state": "INACTIVE",
                "last_material_change_at": (NOW-timedelta(hours=6)).isoformat().replace("+00:00","Z"),
            }
        )
        out=evaluate(
            auto_state=a,
            auto_pointer={"packet_sha256": a["packet_sha256"]},
            latest_compass=latest,
            entry_latest=entry(),
            prior_state={
                "last_heat_state": "NORMAL",
                "last_requested_source_sha": "previous-request",
                "last_request_at_utc": (NOW-timedelta(hours=1)).isoformat().replace("+00:00","Z"),
            },
            cn_package=cn_package(risk="HIGH", risk_class="DISTRIBUTION", distribution="CONFIRMED", direction="DOWN"),
            cn_binding={"status": "PASS"},
            now=NOW,
        )
        self.assertTrue(out["dispatch"])
        self.assertTrue(out["protective_bypass"])
        self.assertIn("PROTECTION_STATE_CHANGED", out["cause_codes"])
        self.assertEqual(out["current_protection_tracker"]["pullback_risk_state"], "HIGH")

    def test_reentry_watch_persists_without_ungoverned_confirmation(self):
        a=auto_state()
        latest=compass(
            protection={
                "pullback_risk_state": "NORMAL",
                "pullback_class": "UNKNOWN",
                "distribution_risk": "NONE",
                "eta_window": "UNKNOWN",
                "confidence_quality": "MEDIUM",
                "reentry_state": "WAIT_FOR_RECLAIM",
                "last_material_change_at": (NOW-timedelta(hours=6)).isoformat().replace("+00:00","Z"),
            }
        )
        out=evaluate(
            auto_state=a,
            auto_pointer={"packet_sha256": a["packet_sha256"]},
            latest_compass=latest,
            entry_latest=entry(),
            prior_state={"last_heat_state": "NORMAL"},
            cn_package=cn_package(),
            cn_binding={"status": "PASS"},
            now=NOW,
        )
        self.assertFalse(out["dispatch"])
        self.assertEqual(out["current_protection_tracker"]["reentry_state"], "WAIT_FOR_RECLAIM")
        self.assertFalse(out["current_protection_tracker"]["authority"]["portfolio_execution"])


    def _source_continuity_case(self, *, now=None, original_minutes_old=165,
                                current_open=None, prior_open=None,
                                source_sha="new-source", original_sha="old-source"):
        now = now or datetime(2026, 10, 22, 12, 0, tzinfo=timezone.utc)
        old_clock = now - timedelta(minutes=original_minutes_old)
        new_clock = now - timedelta(minutes=5)
        origin = old_clock.isoformat().replace("+00:00", "Z")
        actual = new_clock.isoformat().replace("+00:00", "Z")
        prev_obs = prior_open or (now - timedelta(hours=4)).replace(
            minute=0, second=0, microsecond=0).isoformat().replace("+00:00", "Z")
        next_obs = current_open or (now - timedelta(hours=1)).replace(
            minute=0, second=0, microsecond=0).isoformat().replace("+00:00", "Z")
        a = auto_state(source_sha=source_sha, observation_open=next_obs,
                       predecessor_observation=prev_obs,
                       deltas={k: {"pct": 0} for k in ("btc_usdt", "eth_usdt", "ethbtc")})
        a["packet_generated_at_utc"] = actual
        for row in a["source_health"]["hourly_market"]["freshness"].values():
            if isinstance(row, dict):
                row["timestamp"] = actual
        latest = compass(source_sha=original_sha, issued_at=(
            now - timedelta(hours=2)).isoformat().replace("+00:00", "Z"))
        latest["market_now"]["market_observation_open_utc"] = prev_obs
        latest["source_bindings"]["auto_market_state"]["freshness"] = {
            "status": "PASS",
            "checks": [{"lane": lane, "timestamp": origin, "status": "PASS",
                        "max_age_seconds": 10800}
                       for lane in ("pointer_freshness", "retrieval_freshness",
                                    "session_coverage_freshness",
                                    "source_observation_freshness", "auto_market_state_packet")],
        }
        return dict(auto_state=a, auto_pointer={"packet_sha256": source_sha},
                    latest_compass=latest, entry_latest=entry(),
                    prior_state={"last_heat_state": "NORMAL"},
                    cn_package=cn_package(), cn_binding={"status": "PASS"}, now=now)

    def test_temporary_source_continuity_new_verified_hour(self):
        out = evaluate(**self._source_continuity_case())
        self.assertTrue(out["dispatch"])
        self.assertIn("OFFICIAL_SOURCE_REFRESH_DUE", out["cause_codes"])
        self.assertIsNone(out["temporary_source_continuity"]["expires_local_date"])
        self.assertFalse(out["authority"]["forecast_change"])
        self.assertFalse(out["authority"]["portfolio_execution"])
        self.assertIn("does not imply a material market move",
                      _public_refresh_message(["OFFICIAL_SOURCE_REFRESH_DUE"]))

    def test_temporary_source_continuity_requires_new_source_and_hour(self):
        kw = self._source_continuity_case()
        kw["auto_state"]["normalized_state"]["live_market"]["observation_open_utc"] = (
            kw["latest_compass"]["market_now"]["market_observation_open_utc"])
        self.assertNotIn("OFFICIAL_SOURCE_REFRESH_DUE",
                         evaluate(**kw).get("cause_codes", []))
        same = self._source_continuity_case(source_sha="same", original_sha="same")
        self.assertFalse(evaluate(**same)["dispatch"])
        self.assertEqual(evaluate(**same)["reason"], "LATEST_COMPASS_ALREADY_BINDS_CURRENT_OWNER_PACKET")

    def test_temporary_source_continuity_never_rewrites_invalid_clock(self):
        for change in ("missing", "failed", "future", "no_approaching_expiry"):
            with self.subTest(change=change):
                kw = self._source_continuity_case()
                checks = kw["latest_compass"]["source_bindings"]["auto_market_state"]["freshness"]
                if change == "missing":
                    checks.pop("checks")
                elif change == "failed":
                    checks["checks"][0]["status"] = "FAIL"
                elif change == "future":
                    checks["checks"][0]["timestamp"] = "2099-01-01T00:00:00Z"
                else:
                    for row in checks["checks"]:
                        row["max_age_seconds"] = 18000
                self.assertNotIn("OFFICIAL_SOURCE_REFRESH_DUE",
                                 evaluate(**kw).get("cause_codes", []))

    def test_source_continuity_rebounded_window_expires(self):
        # P-1a: the standing rule has no end date. A re-bounded window must
        # still expire exactly as the original 1 Nov bridge did.
        from datetime import date
        from unittest import mock
        from scripts.data_ping import compass_event_refresh as cer
        nov = datetime(2026, 11, 1, 12, 0, tzinfo=timezone.utc)
        with mock.patch.object(cer, "SOURCE_CONTINUITY_END", date(2026, 11, 1)):
            out = evaluate(**self._source_continuity_case(now=nov))
        self.assertNotIn("OFFICIAL_SOURCE_REFRESH_DUE", out.get("cause_codes", []))
        self.assertFalse(out["temporary_source_continuity"]["active"])

    def test_temporary_source_continuity_respects_inflight_dedupe(self):
        kw = self._source_continuity_case()
        kw["prior_state"] = {
            "last_heat_state": "NORMAL",
            "last_requested_source_sha": "new-source",
            "last_request_at_utc": (kw["now"] - timedelta(minutes=5)).isoformat().replace("+00:00", "Z"),
        }
        out = evaluate(**kw)
        self.assertFalse(out["dispatch"])
        self.assertEqual(out["reason"], "REQUEST_IN_FLIGHT")
        self.assertIn("OFFICIAL_SOURCE_REFRESH_DUE", out["suppressed_cause_codes"])

    def test_temporary_source_continuity_rejects_degraded_required_lane(self):
        kw = self._source_continuity_case()
        kw["cn_binding"] = {"status": "FAIL"}
        out = evaluate(**kw)
        self.assertNotIn("OFFICIAL_SOURCE_REFRESH_DUE", out.get("cause_codes", []))

    def test_unbound_request_retries_after_timeout(self):
        out=decision(
            latest=(lambda x: (x.update({"market_now":{"directional_state":"MIXED","regime":"HOLD_WAIT"}}) or x))(compass()),
            prior_state={
                "last_heat_state": "NORMAL",
                "last_requested_source_sha": "new-source",
                "last_request_at_utc": (NOW-timedelta(minutes=30)).isoformat().replace("+00:00","Z"),
            },
        )
        self.assertTrue(out["dispatch"])
        self.assertIn("PRIOR_REQUEST_NOT_BOUND_RETRY", out["cause_codes"])
        self.assertIn("MARKET_STATE_CHANGED", out["cause_codes"])


    def _bound_cn_change_case(self, *, risk="HIGH", new_hash="b", old_hash="a", status="PASS", prior_state=None):
        def binding(value, st="PASS"):
            return {"status": st, "machine_package": {"content_sha256": value * 64},
                    "decision_projection_source": "MACHINE_PACKAGE", "issue_number": 47}
        previous = compass(source_sha="same", protection={
            "pullback_risk_state": "ELEVATED", "pullback_class": "UNKNOWN",
            "distribution_risk": "NONE", "eta_window": "UNKNOWN",
            "confidence_quality": "MEDIUM", "reentry_state": "INACTIVE",
        })
        previous["compass_id"] = "CMP-fixture-original"
        previous["source_bindings"]["cycle_navigator"] = binding(old_hash)
        a = auto_state(source_sha="same")
        return dict(auto_state=a, auto_pointer={"packet_sha256": "same"},
                    latest_compass=previous, entry_latest=entry(),
                    prior_state=prior_state or {"last_heat_state": "NORMAL"},
                    cn_package=cn_package(risk=risk), cn_binding=binding(new_hash, status),
                    now=NOW)

    def test_same_auto_new_bound_cn_escalation_is_admitted(self):
        out = evaluate(**self._bound_cn_change_case())
        self.assertTrue(out["dispatch"])
        self.assertTrue(out["protective_bypass"])
        self.assertTrue(out["cn_only_context_change"])
        self.assertEqual(out["cause_codes"], ["PROTECTION_STATE_CHANGED"])
        self.assertEqual(out["current_protection_tracker"]["pullback_risk_state"], "HIGH")
        self.assertTrue(out["protection_event_sha256"])

    def test_same_auto_same_or_ineligible_cn_does_not_dispatch(self):
        for change in ("same", "rejected", "missing_hash", "legacy_prior"):
            with self.subTest(change=change):
                kw = self._bound_cn_change_case()
                if change == "same":
                    kw["cn_binding"]["machine_package"]["content_sha256"] = "a" * 64
                elif change == "rejected":
                    kw["cn_binding"]["status"] = "FAIL"
                elif change == "missing_hash":
                    kw["cn_binding"].pop("machine_package")
                else:
                    kw["latest_compass"]["source_bindings"].pop("cycle_navigator")
                out = evaluate(**kw)
                self.assertFalse(out["dispatch"])
                self.assertEqual(out["reason"], "LATEST_COMPASS_ALREADY_BINDS_CURRENT_OWNER_PACKET")

    def test_cn_change_without_material_protection_change_stays_silent(self):
        out = evaluate(**self._bound_cn_change_case(risk="ELEVATED"))
        self.assertTrue(out["cn_only_context_change"])
        self.assertFalse(out["dispatch"])

    def test_rejected_cn_cannot_supply_high_on_fresh_auto(self):
        kw = self._bound_cn_change_case(status="FAIL")
        kw["auto_state"]["packet_sha256"] = "fresh"
        kw["auto_pointer"]["packet_sha256"] = "fresh"
        out = evaluate(**kw)
        self.assertEqual(out["current_protection_tracker"]["pullback_risk_state"], "UNAVAILABLE")
        self.assertIsNone(out["protection_event_sha256"])

    def test_pending_cn_episode_dedupes_but_worse_state_reassesses(self):
        first = evaluate(**self._bound_cn_change_case())
        state = {
            "last_heat_state": "NORMAL",
            "last_requested_source_sha": "same",
            "last_request_at_utc": NOW.isoformat(),
            "last_requested_cn_context_sha256": first["cn_context_sha256"],
            "last_requested_protection_event_sha256": first["protection_event_sha256"],
        }
        for risk, digest in (("HIGH", "b"), ("HIGH", "c"), ("CONFIRMED", "c")):
            with self.subTest(risk=risk, digest=digest):
                kw = self._bound_cn_change_case(risk=risk, new_hash=digest, prior_state=state)
                kw["now"] = NOW + timedelta(minutes=5)
                out = evaluate(**kw)
                if risk == "HIGH":
                    self.assertFalse(out["dispatch"])
                    self.assertEqual(out["reason"], "PROTECTION_REQUEST_IN_FLIGHT")
                else:
                    self.assertTrue(out["dispatch"])
                    self.assertTrue(out["protective_bypass"])
                    self.assertNotEqual(out["protection_event_sha256"], first["protection_event_sha256"])
        kw = self._bound_cn_change_case(prior_state=state)
        kw["now"] = NOW + timedelta(minutes=25)
        out = evaluate(**kw)
        self.assertTrue(out["dispatch"])
        self.assertIn("PRIOR_REQUEST_NOT_BOUND_RETRY", out["cause_codes"])

    def test_workflow_persists_candidate_only_after_actual_dispatch_acceptance(self):
        from pathlib import Path
        workflow = (Path(__file__).resolve().parents[2] / ".github/workflows/compass-event-refresh.yml").read_text()
        block = workflow.split("- name: Persist event watcher state after request acceptance", 1)[1].split("- name:", 1)[0]
        self.assertIn("if: steps.decide.outputs.dispatch != 'true' || steps.compass_dispatch.outputs.accepted == 'true'", block)


# ---------------------------------------------------------------------------
# WO-CN2-01: preregistration lock (scoreboard #1596) and P1 evidence hygiene.
# Spec: Bridge CN-CRITICAL-REDESIGN-20261203 sections 3, 3.1, 4.4 and 5.
# ---------------------------------------------------------------------------
import hashlib  # noqa: E402
import json  # noqa: E402
import math  # noqa: E402
import os  # noqa: E402
import subprocess  # noqa: E402
import tempfile  # noqa: E402
from pathlib import Path  # noqa: E402
from unittest import mock  # noqa: E402

from scripts.data_ping import compass_event_refresh as cer  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
SCOREBOARD = REPO / "06_RESEARCH_LAB" / "scoreboard_1596"
REGISTRATIONS = SCOREBOARD / "registrations"
REGISTRATION_IDS = ("E1_CN_DAILY_CLOSE_BAND_v1", "P1_GATE_4W_v1", "P1_KILL_8W_v1", "RISK_STATE_BRIER_v1")
# Registrations locked after the WO-CN2-01 batch, each with its own lock deadline (WO-CN2-06: RISK_VDR_v1).
LATER_REGISTRATION_DEADLINES = {"RISK_VDR_v1": datetime(2026, 12, 14, tzinfo=timezone.utc)}


def _canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def _schema_errors(instance, schema, path="$"):
    """Stdlib validator for the JSON Schema keywords REGISTRATION_SCHEMA_v1 uses.

    The native Compass Event Refresh job runs plain unittest without
    third-party packages; when jsonschema is installed the full validator
    runs as well (see test_registrations_validate_against_json_schema).
    """
    errors = []
    types = {"object": dict, "array": list, "string": str, "boolean": bool, "null": type(None)}

    def is_type(value, name):
        if name == "number":
            return isinstance(value, (int, float)) and not isinstance(value, bool)
        if name == "integer":
            return isinstance(value, int) and not isinstance(value, bool)
        return isinstance(value, types[name])

    if "type" in schema:
        names = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
        if not any(is_type(instance, n) for n in names):
            return [f"{path}: type {type(instance).__name__} not in {names}"]
    if "const" in schema and instance != schema["const"]:
        errors.append(f"{path}: {instance!r} != const {schema['const']!r}")
    if "enum" in schema and instance not in schema["enum"]:
        errors.append(f"{path}: {instance!r} not in enum")
    if isinstance(instance, str):
        if len(instance) < schema.get("minLength", 0):
            errors.append(f"{path}: shorter than minLength")
        if "pattern" in schema:
            import re
            if re.search(schema["pattern"], instance) is None:
                errors.append(f"{path}: {instance!r} does not match {schema['pattern']}")
    if is_type(instance, "number"):
        if "minimum" in schema and instance < schema["minimum"]:
            errors.append(f"{path}: below minimum")
        if "maximum" in schema and instance > schema["maximum"]:
            errors.append(f"{path}: above maximum")
        if "exclusiveMinimum" in schema and instance <= schema["exclusiveMinimum"]:
            errors.append(f"{path}: not above exclusiveMinimum")
        if "exclusiveMaximum" in schema and instance >= schema["exclusiveMaximum"]:
            errors.append(f"{path}: not below exclusiveMaximum")
    if isinstance(instance, dict):
        for key in schema.get("required", []):
            if key not in instance:
                errors.append(f"{path}: missing required {key}")
        if len(instance) < schema.get("minProperties", 0):
            errors.append(f"{path}: fewer than minProperties")
        for key, sub in schema.get("properties", {}).items():
            if key in instance:
                errors += _schema_errors(instance[key], sub, f"{path}.{key}")
    for sub in schema.get("allOf", []):
        errors += _schema_errors(instance, sub, path)
    if "if" in schema and not _schema_errors(instance, schema["if"], path):
        errors += _schema_errors(instance, schema.get("then", {}), path)
    if isinstance(instance, list):
        if len(instance) < schema.get("minItems", 0):
            errors.append(f"{path}: fewer than minItems")
        if "items" in schema:
            for i, item in enumerate(instance):
                errors += _schema_errors(item, schema["items"], f"{path}[{i}]")
    return errors


def _first_commit_holding_blob(rel, raw):
    """Committer time of the oldest commit in HEAD's ancestry whose tree holds
    exactly these bytes at rel; "SHALLOW" when history is incomplete (CI
    checkouts are shallow), None when no commit holds the blob yet."""
    git = ["git", "-c", "core.hooksPath=" + os.devnull, "-C", str(REPO)]
    try:
        shallow = subprocess.run(git + ["rev-parse", "--is-shallow-repository"],
                                 capture_output=True, text=True, check=False)
    except OSError:
        return "SHALLOW"
    if shallow.returncode != 0 or shallow.stdout.strip() != "false":
        return "SHALLOW"
    blob = hashlib.sha1(b"blob %d\0" % len(raw) + raw).hexdigest()
    log = subprocess.run(git + ["log", "--reverse", "--format=%H %cI", "HEAD", "--", rel],
                         capture_output=True, text=True, check=False)
    for line in log.stdout.splitlines():
        commit, when = line.split(" ", 1)
        held = subprocess.run(git + ["rev-parse", "--verify", "--quiet", commit + ":" + rel],
                              capture_output=True, text=True, check=False)
        if held.stdout.strip() == blob:
            return datetime.fromisoformat(when.strip()).astimezone(timezone.utc)
    return None


def _binomial_tail(wins, n):
    return sum(math.comb(n, k) for k in range(wins, n + 1)) / 2 ** n


class ScoreboardRegistrationLockTests(unittest.TestCase):
    """WO-CN2-01: four locked registrations plus their sha256 index; later registrations carry their own deadline."""

    @classmethod
    def setUpClass(cls):
        cls.schema = json.loads((SCOREBOARD / "REGISTRATION_SCHEMA_v1.json").read_text(encoding="utf-8"))
        cls.raw = {i: (REGISTRATIONS / f"{i}.json").read_bytes() for i in REGISTRATION_IDS}
        cls.regs = {i: json.loads(b) for i, b in cls.raw.items()}
        cls.later_raw = {i: (REGISTRATIONS / f"{i}.json").read_bytes() for i in LATER_REGISTRATION_DEADLINES}
        cls.all_regs = {**cls.regs, **{i: json.loads(b) for i, b in cls.later_raw.items()}}
        cls.index = json.loads((REGISTRATIONS / "REGISTRY_INDEX.json").read_text(encoding="utf-8"))

    def test_registration_files_are_exactly_the_four_plus_later_ones_plus_index(self):
        names = sorted(p.name for p in REGISTRATIONS.iterdir())
        self.assertEqual(names, sorted([f"{i}.json" for i in (*REGISTRATION_IDS, *LATER_REGISTRATION_DEADLINES)]
                                       + ["REGISTRY_INDEX.json"]))

    def test_registrations_validate_against_schema_stdlib(self):
        for rid, doc in self.all_regs.items():
            with self.subTest(rid=rid):
                self.assertEqual(_schema_errors(doc, self.schema), [])
                self.assertEqual(doc["id"], rid)

    def test_schema_validator_rejects_broken_registrations(self):
        doc = self.regs["P1_GATE_4W_v1"]
        for label, broken in (
                ("missing_kill_rule", {k: v for k, v in doc.items() if k != "kill_rule"}),
                ("bad_family", {**doc, "family": "F-XYZ"}),
                ("bad_week", {**doc, "first_week": "2026-W54"}),
                ("authority_trading", {**doc, "authority": {**doc["authority"], "trading": True}}),
                ("bad_sha", {**doc, "prereg_sha256": "x" * 64}),
                ("alpha_one", {**doc, "alpha": 1.0})):
            with self.subTest(label=label):
                self.assertNotEqual(_schema_errors(broken, self.schema), [])

    def test_registrations_validate_against_json_schema(self):
        try:
            import jsonschema
        except ImportError:  # the native stdlib-only job runs the validator above instead
            self.skipTest("jsonschema not installed; stdlib validator covers this job")
        validator = jsonschema.Draft202012Validator(self.schema)
        jsonschema.Draft202012Validator.check_schema(self.schema)
        for rid, doc in self.all_regs.items():
            with self.subTest(rid=rid):
                self.assertEqual([e.message for e in validator.iter_errors(doc)], [])

    def test_prereg_sha256_is_the_canonical_body_hash(self):
        for rid, doc in self.all_regs.items():
            with self.subTest(rid=rid):
                body = {k: v for k, v in doc.items() if k != "prereg_sha256"}
                self.assertEqual(doc["prereg_sha256"], hashlib.sha256(_canonical(body)).hexdigest())

    def test_index_sha256_matches_every_registered_file(self):
        self.assertEqual(self.index["contract"], "SCOREBOARD_1596_REGISTRY_INDEX_v1")
        entries = {e["path"]: e for e in self.index["entries"]}
        expected = {f"06_RESEARCH_LAB/scoreboard_1596/registrations/{i}.json"
                    for i in (*REGISTRATION_IDS, *LATER_REGISTRATION_DEADLINES)}
        expected.add("06_RESEARCH_LAB/scoreboard_1596/REGISTRATION_SCHEMA_v1.json")
        self.assertEqual(set(entries), expected)
        for rel, entry in entries.items():
            with self.subTest(path=rel):
                raw = (REPO / rel).read_bytes()
                self.assertEqual(entry["sha256"], hashlib.sha256(raw).hexdigest())
                self.assertEqual(entry["bytes"], len(raw))
                doc = json.loads(raw)
                self.assertEqual(entry["prereg_sha256"], doc.get("prereg_sha256"))

    def test_locked_before_first_scored_week(self):
        """The lock time is the first commit holding the exact blob, never a
        declared string: locked_at_utc is null and the rule says so. Where the
        history is complete the real first commit is checked against the deadline."""
        for rid, doc in self.regs.items():
            with self.subTest(rid=rid):
                self.assertIsNone(doc["locked_at_utc"])
                self.assertEqual(doc["lock_effective"], "FIRST_MAIN_COMMIT_CONTAINING_THIS_BLOB")
                self.assertIn("first commit on main whose tree holds this exact blob", doc["lock_time_rule"])
                self.assertIn("lock_deadline_utc", doc["lock_time_rule"])
                deadline = datetime.fromisoformat(doc["lock_deadline_utc"].replace("Z", "+00:00"))
                self.assertEqual(deadline, datetime(2026, 12, 7, tzinfo=timezone.utc))
                rel = f"06_RESEARCH_LAB/scoreboard_1596/registrations/{rid}.json"
                first = _first_commit_holding_blob(rel, self.raw[rid])
                if isinstance(first, datetime):
                    self.assertLess(first, deadline, f"{rid} first committed at {first}, after the lock deadline")
        for label, broken in (("declared_string", {**self.regs["E1_CN_DAILY_CLOSE_BAND_v1"],
                                                   "locked_at_utc": "2026-12-03T22:30:00Z"}),
                              ("no_rule", {k: v for k, v in self.regs["E1_CN_DAILY_CLOSE_BAND_v1"].items()
                                           if k != "lock_time_rule"})):
            with self.subTest(label=label):
                self.assertNotEqual(_schema_errors(broken, self.schema), [])
        for rid in ("E1_CN_DAILY_CLOSE_BAND_v1", "P1_GATE_4W_v1", "RISK_STATE_BRIER_v1"):
            year, week = self.regs[rid]["first_week"].split("-W")
            monday = datetime.fromisocalendar(int(year), int(week), 1).replace(tzinfo=timezone.utc)
            self.assertEqual(monday, datetime(2026, 12, 7, tzinfo=timezone.utc))

    def test_later_registrations_locked_before_their_own_first_week(self):
        for rid, deadline in LATER_REGISTRATION_DEADLINES.items():
            with self.subTest(rid=rid):
                doc = self.all_regs[rid]
                self.assertIsNone(doc["locked_at_utc"])
                self.assertEqual(doc["lock_effective"], "FIRST_MAIN_COMMIT_CONTAINING_THIS_BLOB")
                self.assertEqual(datetime.fromisoformat(doc["lock_deadline_utc"].replace("Z", "+00:00")), deadline)
                year, week = doc["first_week"].split("-W")
                self.assertEqual(datetime.fromisocalendar(int(year), int(week), 1).replace(tzinfo=timezone.utc),
                                 deadline)
                rel = f"06_RESEARCH_LAB/scoreboard_1596/registrations/{rid}.json"
                first = _first_commit_holding_blob(rel, self.later_raw[rid])
                if isinstance(first, datetime):
                    self.assertLess(first, deadline, f"{rid} first committed at {first}, after the lock deadline")

    def test_e1_numbers_match_the_spec(self):
        e1 = self.regs["E1_CN_DAILY_CLOSE_BAND_v1"]
        self.assertEqual(e1["family"], "F-INT")
        self.assertEqual(e1["alpha"], 0.2)
        self.assertEqual(e1["tie_epsilon"], 1e-9)
        self.assertEqual(e1["week_validity"]["min_rows"], 8)
        self.assertEqual([(lk["valid_weeks"], lk["min_wins"], lk["earliest_utc"]) for lk in e1["looks"]],
                         [(8, 7, "2027-02-01T00:00:00Z"), (16, 12, "2027-03-29T00:00:00Z")])
        self.assertEqual(e1["decision_rule"]["coverage_band"], [0.70, 0.90])
        self.assertEqual(e1["decision_rule"]["coverage_bounds"], "inclusive")
        self.assertEqual({c["id"] for c in e1["comparators"]}, {"B_EQW", "B_RW"})
        self.assertEqual(e1["first_week"], "2026-W50")
        sign = e1["decision_rule"]["sign_test"]
        self.assertEqual(sign["p_7_of_8"], _binomial_tail(7, 8))
        self.assertEqual(sign["p_7_of_8"], 0.03515625)
        self.assertEqual(sign["p_12_of_16"], _binomial_tail(12, 16))

    def test_p1_gate_numbers_match_section_4_4(self):
        gate = self.regs["P1_GATE_4W_v1"]
        self.assertEqual(gate["family"], "F-EVT")
        wv = gate["week_validity"]
        self.assertEqual((wv["bars_per_week"], wv["min_bars_evaluated"], wv["max_consecutive_unevaluated_bars"]),
                         (168, 152, 6))
        win = gate["window"]
        self.assertEqual(win["nominal_weeks"], ["2026-W50", "2026-W51", "2026-W52", "2026-W53"])
        self.assertEqual((win["required_valid_weeks"], win["max_calendar_weeks"]), (4, 8))
        self.assertEqual(win["nominal_verdict_utc"], "2027-01-04T00:00:00Z")
        rule = gate["decision_rule"]
        self.assertEqual(rule["G2_max_unconfirmed_per_week"], 2)
        self.assertEqual((rule["G3_min_joint_firings"], rule["G3_max_short_lead_share"]), (3, 0.80))
        self.assertEqual(gate["metric"]["confirmation"]["factor"], 0.985)
        self.assertEqual(gate["metric"]["confirmation"]["window_hours"], 12)
        self.assertEqual(gate["metric"]["joint"]["short_lead_minutes"], 30)
        self.assertEqual(gate["subject"]["cause"], cer.P1_CAUSE)
        self.assertEqual(gate["subject"]["firing"]["threshold_pct"], cer.P1_DRAWDOWN_PCT)
        self.assertEqual(set(rule["G4_authority_flags"]), set(cer.SHADOW_AUTHORITY) - {"purpose"})
        # 2026 has 53 ISO weeks: W53 is Dec 28 - Jan 3.
        self.assertEqual(datetime.fromisocalendar(2026, 53, 1).date().isoformat(), "2026-12-28")

    def test_p1_kill_and_risk_brier_numbers(self):
        kill = self.regs["P1_KILL_8W_v1"]
        self.assertEqual(kill["window"]["start_utc"], "2026-12-03T15:00:00Z")
        self.assertEqual(kill["window"]["end_utc"], "2027-02-01T00:00:00Z")
        self.assertEqual(len(kill["window"]["full_weeks"]), 8)
        self.assertEqual(kill["decision_rule"]["clause_a_max_unconfirmed_per_week"], 2)
        self.assertEqual(kill["decision_rule"]["clause_b_max_short_lead_share"], 0.80)
        brier = self.regs["RISK_STATE_BRIER_v1"]
        self.assertEqual(brier["state_probability_map"],
                         {"NORMAL": 0.10, "BUILDING": 0.20, "ELEVATED": 0.35, "HIGH": 0.55, "CONFIRMED": 0.70})
        self.assertEqual({c["id"]: c["probability"] for c in brier["comparators"]},
                         {"CONSTANT_ELEVATED": 0.35, "CLIMATOLOGY": 0.14})
        self.assertEqual(brier["outcome"]["level_pct"], -10.0)
        self.assertEqual(brier["outcome"]["horizon_hours"], 168)
        self.assertEqual([(lk["valid_weeks"], lk["min_wins"]) for lk in brier["looks"]], [(8, 7), (16, 12)])

    def test_registrations_grant_no_authority(self):
        for rid, doc in self.regs.items():
            with self.subTest(rid=rid):
                auth = doc["authority"]
                self.assertTrue(auth["research_only"])
                for flag in ("official_forecast", "trading", "paid_call", "dispatch", "automatic_promotion"):
                    self.assertIs(auth[flag], False)

    def test_owner_d2_amendment_promotion_rule_in_every_registration(self):
        for rid, doc in self.regs.items():
            with self.subTest(rid=rid):
                rule = doc["promotion_rule"]
                self.assertEqual(rule["source"], "owner 2026-12-03 D2 amendment")
                self.assertIs(rule["promotion_allowed"], False)
                self.assertIs(rule["this_registration"]["automatic_promotion"], False)
                self.assertEqual(rule["adjudication"]["kind"], "RETROSPECTIVE_BACKWARD_LOOKING_ANALYSIS")
                self.assertEqual(rule["adjudication"]["adjudicated_by"], ["DOT (ChatGPT chief of staff)", "supervisor"])
                self.assertEqual(rule["adjudication"]["owner"], "informed")
                calibration = rule["non_e1_upgrade_calibration"]
                self.assertEqual((calibration["minor_min_valid_scored_weeks"],
                                  calibration["official_output_change_min_valid_scored_weeks"],
                                  calibration["never_on_weeks"]), (2, 4, 1))
        e1 = self.regs["E1_CN_DAILY_CLOSE_BAND_v1"]["promotion_rule"]["this_registration"]
        self.assertIs(e1["no_switching_between_looks"], True)
        self.assertEqual(e1["min_valid_scored_weeks"], 8)
        doc = self.regs["E1_CN_DAILY_CLOSE_BAND_v1"]
        for label, broken in (
                ("promotion_allowed", {**doc, "promotion_rule": {**doc["promotion_rule"], "promotion_allowed": True}}),
                ("one_week_minor", {**doc, "promotion_rule": {**doc["promotion_rule"], "non_e1_upgrade_calibration": {
                    **doc["promotion_rule"]["non_e1_upgrade_calibration"], "minor_min_valid_scored_weeks": 1}}}),
                ("missing", {k: v for k, v in doc.items() if k != "promotion_rule"})):
            with self.subTest(label=label):
                self.assertNotEqual(_schema_errors(broken, self.schema), [])

    def test_arrival_rule_in_every_registration(self):
        """Review fix: a window stays PENDING until its close plus a stated grace;
        data committed after that cutoff is ignored, so verdicts never change
        after the fact and commit lag never counts as unconfirmed."""
        for rid, doc in self.regs.items():
            with self.subTest(rid=rid):
                rule = doc["arrival_rule"]
                self.assertEqual(rule["grace_hours"], 6)
                self.assertIn("PENDING until its close plus grace_hours", rule["principle"])
                self.assertIn("ignored", rule["principle"])
                self.assertIn("10-25 minutes", rule["justification"])
                self.assertIn("week end + grace_hours", rule["family_application"])
        for rid in ("P1_GATE_4W_v1", "P1_KILL_8W_v1"):
            app = self.regs[rid]["arrival_rule"]["family_application"]
            self.assertIn("bar_open + 13 h", app)
            self.assertIn("A P1 receipt is never ignored", app)
            self.assertIn("arrival_rule.grace_hours", self.regs[rid]["metric"]["confirmation"]["pending_rule"])
        self.assertIn("final under arrival_rule", self.regs["P1_GATE_4W_v1"]["decision_rule"]["FAIL"])
        self.assertIn("final under arrival_rule", self.regs["P1_KILL_8W_v1"]["decision_rule"]["KILLED"])
        self.assertNotIn("as soon as it is certain", json.dumps(self.regs))
        self.assertIn("missing evidence is failed evidence", self.regs["P1_GATE_4W_v1"]["decision_rule"]["G4_missing_evidence"])
        self.assertIn("UNCONFIRMED firing", self.regs["P1_KILL_8W_v1"]["decision_rule"]["missing_evidence"])
        brier = self.regs["RISK_STATE_BRIER_v1"]["unit"]
        self.assertEqual(brier["knowledge_max_commit_lag_minutes"], 60)
        self.assertIn("LATE_FORECAST_COMMIT", brier["knowledge_rule"])
        doc = self.regs["P1_GATE_4W_v1"]
        for label, broken in (("missing", {k: v for k, v in doc.items() if k != "arrival_rule"}),
                              ("zero_grace", {**doc, "arrival_rule": {**doc["arrival_rule"], "grace_hours": 0}}),
                              ("float_grace", {**doc, "arrival_rule": {**doc["arrival_rule"], "grace_hours": 6.5}})):
            with self.subTest(label=label):
                self.assertNotEqual(_schema_errors(broken, self.schema), [])

    def test_p1_gate_pass_is_eligibility_for_adjudication_never_a_switch(self):
        on_pass = self.regs["P1_GATE_4W_v1"]["decision_rule"]["on_PASS"]
        self.assertIn("ELIGIBLE for adjudication", on_pass)
        self.assertIn("never an automatic switch", on_pass)
        self.assertIn("DOT (ChatGPT chief of staff) and the supervisor", on_pass)
        self.assertIn("owner informed", on_pass)
        self.assertIn("merged with the owner present", on_pass)
        self.assertNotIn("canonical-eligible from the first claim", on_pass)

    def test_schema_pins_d2_adjudicators_e1_minimum_and_evidence_rule(self):
        e1 = self.regs["E1_CN_DAILY_CLOSE_BAND_v1"]
        gate = self.regs["P1_GATE_4W_v1"]

        def with_rule(doc, **changes):
            rule = dict(doc["promotion_rule"])
            for key, value in changes.items():
                rule[key] = value
            return {**doc, "promotion_rule": rule}

        for rid, doc in self.regs.items():
            with self.subTest(rid=rid):
                self.assertIn("shared scorer", doc["promotion_rule"]["evidence_rule"])
        broken_cases = (
            ("adjudicated_by_the_owner_alone", with_rule(gate, adjudication={**gate["promotion_rule"]["adjudication"],
                                                                         "adjudicated_by": ["owner"]})),
            ("owner_decides", with_rule(gate, adjudication={**gate["promotion_rule"]["adjudication"],
                                                             "owner": "decides"})),
            ("e1_min_7", with_rule(e1, this_registration={**e1["promotion_rule"]["this_registration"],
                                                          "min_valid_scored_weeks": 7})),
            ("e1_min_missing", with_rule(e1, this_registration={
                k: v for k, v in e1["promotion_rule"]["this_registration"].items() if k != "min_valid_scored_weeks"})),
            ("e1_switching", with_rule(e1, this_registration={**e1["promotion_rule"]["this_registration"],
                                                              "no_switching_between_looks": False})),
            ("evidence_rule_missing", {**gate, "promotion_rule": {k: v for k, v in gate["promotion_rule"].items()
                                                                   if k != "evidence_rule"}}),
            ("evidence_rule_loosened", with_rule(gate, evidence_rule="any shadow output counts")),
            ("automatic_promotion", with_rule(gate, this_registration={**gate["promotion_rule"]["this_registration"],
                                                                       "automatic_promotion": True})),
        )
        for label, broken in broken_cases:
            with self.subTest(label=label):
                self.assertNotEqual(_schema_errors(broken, self.schema), [])
        # The E1 minimum is conditional on F-INT: other families carry no such field and stay valid.
        self.assertNotIn("min_valid_scored_weeks", gate["promotion_rule"]["this_registration"])
        self.assertEqual(_schema_errors(gate, self.schema), [])

    def test_source_names_owner_decisions_without_double_numbering(self):
        source = self.regs["E1_CN_DAILY_CLOSE_BAND_v1"]["source"]
        self.assertNotIn("D2:", source["owner_decision"])
        self.assertNotIn("D3:", source["owner_decision"])
        self.assertIn("D1 YES", source["owner_decisions_d1_d4"])
        comparators = {c["id"]: c["construction"] for c in self.regs["E1_CN_DAILY_CLOSE_BAND_v1"]["comparators"]}
        self.assertEqual(comparators, {"B_EQW": "EQUAL_WIDTH_AROUND_ROW_P0_WITH_SUBJECT_WIDTH",
                                       "B_RW": "FROZEN_FORECAST_BAND"})

    def test_owner_d1_d3_d4_are_encoded(self):
        gate = self.regs["P1_GATE_4W_v1"]
        self.assertEqual(gate["on_fail"]["source"], "owner 2026-12-03 D3")
        self.assertEqual(gate["on_fail"]["paid_renewal_triggers"], ["HOT_DOWNSIDE", "SUNDAY_FALLBACK"])
        self.assertIn("retired as a trigger", gate["on_fail"]["p1"])
        brier = self.regs["RISK_STATE_BRIER_v1"]
        hierarchy = brier["renewal_hierarchy"]
        self.assertEqual(hierarchy["source"], "owner 2026-12-03 D1")
        self.assertEqual([step["state_basis"] for step in hierarchy["order"]],
                         ["RENEWED_BY_WEEKLY_RISK_ASSESSMENT", "RENEWED_BY_DETERMINISTIC_RULE", "NOT_RENEWED"])
        self.assertIn("VDR", hierarchy["order"][1]["source"])
        for doc in (gate, brier):
            budget = doc["paid_budget_rule"]
            self.assertEqual(budget["source"], "owner 2026-12-03 D4")
            self.assertIn("CN paid risk renewal (CN-05) only", budget["rule"])
            self.assertEqual(budget["outside_the_cn_paid_budget"], ["Master Monday"])


def _ledger_rows(root, out):
    base = Path(root) / out / cer.SHADOW_P1_DIR / "decisions"
    return [json.loads(line) for p in sorted(base.rglob("*.jsonl")) for line in p.read_text().splitlines()]


class DecisionLedgerCauseDedupeTests(unittest.TestCase):
    """KOM-01 P2-2: the decision ledger dedupes on (bar_open, cause), not on the bar alone."""

    BAR = "2026-12-03T05:00:00Z"
    OUT = Path("out")

    def persist(self, root, *, heat="NORMAL", dispatch=False, causes=(), suppressed=(), reason="NO_MATERIAL_CHANGE",
                shadow_status="EVALUATED", shadow_bar=BAR, at="2026-12-03T06:21:22Z"):
        decision = {"evaluated_at_utc": at, "dispatch": dispatch, "reason": reason,
                    "cause_codes": list(causes), "suppressed_cause_codes": list(suppressed), "heat_state": heat}
        market = {"new_price_observation": True, "market_observation_open_utc": self.BAR,
                  "directional_state": "BEARISH"}
        shadow = {"status": shadow_status, "bar_open_utc": shadow_bar, "receipt_ids": [],
                  "p1": {"status": "USABLE"}, "heat": {"state": "UNKNOWN"}}
        now = datetime.fromisoformat(at.replace("Z", "+00:00"))
        return cer.persist_decision_ledger(Path(root), self.OUT, decision, market, shadow, now)

    def test_one_bar_two_causes_gives_two_rows(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertTrue(self.persist(tmp))
            # Later evaluation of the SAME bar: the live gate turned HOT and dispatched.
            self.assertTrue(self.persist(tmp, heat="HOT_DOWNSIDE_REASSESSMENT", dispatch=True,
                                         causes=["MARKET_HEAT_ENTERED"], reason="MATERIAL_REASSESSMENT_REQUIRED",
                                         shadow_status="BAR_ALREADY_EVALUATED", at="2026-12-03T06:41:00Z"))
            rows = _ledger_rows(tmp, self.OUT)
            self.assertEqual([r["market_observation_open_utc"] for r in rows], [self.BAR, self.BAR])
            self.assertEqual([r["heat_state"] for r in rows], ["NORMAL", "HOT_DOWNSIDE_REASSESSMENT"])
            self.assertEqual(len({r["ledger_cause"] for r in rows}), 2)

    def test_same_bar_and_cause_twice_gives_one_row(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertTrue(self.persist(tmp))
            # Same cause, different reason text and a benign re-read: not a new cause.
            self.assertFalse(self.persist(tmp, reason="COOLDOWN_ACTIVE", shadow_status="BAR_ALREADY_EVALUATED",
                                          at="2026-12-03T06:55:00Z"))
            self.assertFalse(self.persist(tmp, at="2026-12-03T07:01:00Z"))
            self.assertEqual(len(_ledger_rows(tmp, self.OUT)), 1)

    def test_suppressed_cause_and_first_evaluated_shadow_read_are_new_causes(self):
        with tempfile.TemporaryDirectory() as tmp:
            # First evaluation: the hourly pointer was stale, so the shadow evaluated nothing.
            self.assertTrue(self.persist(tmp, shadow_status="HOURLY_SOURCE_STALE", shadow_bar=None))
            # Second evaluation of the same live bar: the shadow's first EVALUATED read must reach the ledger.
            self.assertTrue(self.persist(tmp, at="2026-12-03T06:40:00Z"))
            # Third: a suppressed cause appears.
            self.assertTrue(self.persist(tmp, suppressed=["MARKET_STATE_CHANGED"], reason="COOLDOWN_ACTIVE",
                                         shadow_status="BAR_ALREADY_EVALUATED", at="2026-12-03T06:50:00Z"))
            # Fourth: the same suppressed cause again is a duplicate.
            self.assertFalse(self.persist(tmp, suppressed=["MARKET_STATE_CHANGED"], reason="COOLDOWN_ACTIVE",
                                          shadow_status="BAR_ALREADY_EVALUATED", at="2026-12-03T06:58:00Z"))
            rows = _ledger_rows(tmp, self.OUT)
            self.assertEqual([r["shadow_p1"]["status"] for r in rows],
                             ["HOURLY_SOURCE_STALE", "EVALUATED", "BAR_ALREADY_EVALUATED"])

    def test_repeated_evaluated_shadow_read_of_one_bar_is_recorded_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertTrue(self.persist(tmp))
            # Shadow state lost: the same bar is EVALUATED again with the same live cause.
            self.assertFalse(self.persist(tmp, at="2026-12-03T06:50:00Z"))
            self.assertEqual(len(_ledger_rows(tmp, self.OUT)), 1)

    def test_rows_written_before_the_fix_dedupe_by_their_fields(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertTrue(self.persist(tmp))
            path = next((Path(tmp) / self.OUT / cer.SHADOW_P1_DIR / "decisions").rglob("*.jsonl"))
            legacy = json.loads(path.read_text())
            legacy.pop("ledger_cause")
            path.write_text(json.dumps(legacy, sort_keys=True) + "\n")
            self.assertFalse(self.persist(tmp, at="2026-12-03T06:55:00Z"))
            self.assertEqual(len(_ledger_rows(tmp, self.OUT)), 1)

    def test_ledger_cause_is_order_insensitive_and_reason_free(self):
        a = {"heat_state": "NORMAL", "dispatch": True, "cause_codes": ["B", "A"], "suppressed_cause_codes": [],
             "reason": "X", "shadow_p1": {"status": "BAR_ALREADY_EVALUATED", "bar_open_utc": self.BAR}}
        b = {**a, "cause_codes": ["A"], "suppressed_cause_codes": ["B"], "reason": "Y",
             "shadow_p1": {"status": "HOURLY_SOURCE_STALE"}}
        self.assertEqual(cer.ledger_cause(a), cer.ledger_cause(b))
        self.assertEqual(cer.ledger_cause(a), "heat=NORMAL|dispatch=1|causes=A+B")
        self.assertNotEqual(cer.ledger_cause(a), cer.ledger_cause({**a, "dispatch": False}))


class ShadowReceiptCauseDedupeTests(unittest.TestCase):
    """Receipts are write-once per (bar_open, cause)."""

    def test_one_bar_two_causes_gives_two_receipts_and_reruns_add_none(self):
        from tests.data_ping import test_compass_event_shadow_p1 as sp1
        with tempfile.TemporaryDirectory() as tmp:
            repo = sp1.ReplayRepo(tmp)
            now = sp1.utc("2026-12-03T06:21:22Z")
            repo.set_pointer(sp1.pointer("2026-12-03T06:00:00Z", "2026-12-03T06:07:58Z"))
            # A fresh median at -4.9 % crosses its leg on the same 05:00 bar on which P1 fires.
            repo.set_breadth(sp1.breadth_doc(sp1.z(now - timedelta(minutes=5)), -4.9))
            first = repo.shadow(now)
            keys = sorted((r["bar_open_utc"], r["cause_code"]) for r in repo.receipts())
            self.assertEqual(keys, sorted([("2026-12-03T05:00:00Z", cer.HEAT_ENTERED_CAUSE),
                                           ("2026-12-03T05:00:00Z", cer.P1_CAUSE)]))
            self.assertEqual(len(first["receipt_ids"]), 2)
            # Same bar again, and again with the shadow state lost: still exactly one receipt per (bar, cause).
            self.assertEqual(repo.shadow(now + timedelta(minutes=30))["receipt_ids"], [])
            (repo.root / repo.output_root / cer.SHADOW_P1_DIR / "STATE.json").unlink()
            self.assertEqual(repo.shadow(now + timedelta(minutes=31))["receipt_ids"], [])
            self.assertEqual(sorted((r["bar_open_utc"], r["cause_code"]) for r in repo.receipts()), keys)


class P1KillRuleSurvivingMutantTests(unittest.TestCase):
    """Kill the KOM-01 surviving mutants M2, M14 and M19 of the #2447 review."""

    @staticmethod
    def flat_tape(current):
        latest = datetime(2026, 12, 3, 5, tzinfo=timezone.utc)
        rows = {latest - timedelta(hours=k): {"btc": 60000.0, "eth": 1700.0} for k in range(1, 25)}
        rows[latest] = {"btc": current, "eth": 1700.0}
        return rows, latest

    def test_m2_drawdown_exactly_at_the_line_is_below_the_line(self):
        # M6 Lane C: a close >=5 % below the running peak; the registered rule is drawdown <= threshold.
        self.assertEqual(cer.P1_DRAWDOWN_PCT, -5.0)
        rows, latest = self.flat_tape(57000.0)
        at_line = (57000.0 / 60000.0 - 1.0) * 100.0
        # No float price ratio gives exactly -5.0, so pin the operator at an attainable line.
        with mock.patch.object(cer, "P1_DRAWDOWN_PCT", at_line):
            self.assertTrue(cer._p1_observation(rows, latest)["below_line"])
        with mock.patch.object(cer, "P1_DRAWDOWN_PCT", math.nextafter(at_line, -math.inf)):
            self.assertFalse(cer._p1_observation(rows, latest)["below_line"])
        rows, latest = self.flat_tape(57000.6)  # -4.999 %
        self.assertFalse(cer._p1_observation(rows, latest)["below_line"])

    def _run(self, tmp, decision, **patches):
        from tests.data_ping import test_compass_event_shadow_p1 as sp1
        harness = sp1.ShadowDecisionLedgerTests("test_no_new_price_observation_is_not_persisted")
        with mock.patch.multiple(cer, **patches) if patches else _null():
            return harness.run_once(tmp, decision, sp1.utc("2026-12-03T06:21:22Z"))

    def _dispatch_decision(self):
        from tests.data_ping import test_compass_event_shadow_p1 as sp1
        harness = sp1.ShadowDecisionLedgerTests("test_no_new_price_observation_is_not_persisted")
        return harness.decision(dispatch=True, reason="MATERIAL_REASSESSMENT_REQUIRED")

    def test_m14_ledger_failure_never_changes_the_live_decision_or_writes(self):
        decision = self._dispatch_decision()
        with tempfile.TemporaryDirectory() as tmp:
            out = self._run(tmp, decision, persist_decision_ledger=mock.Mock(side_effect=OSError("disk")))
            self.assertEqual(out, decision)
            live = Path(tmp) / "out"
            for name in ("STATE.json", "LATEST.json", "PUBLIC_STATUS.json"):
                self.assertTrue((live / name).exists(), name)
            self.assertEqual(len(list((live / "runs").rglob("*.json"))), 1)

    def test_m19_shadow_and_ledger_run_after_every_live_write(self):
        decision = self._dispatch_decision()
        seen = {}
        real_shadow, real_ledger = cer.run_shadow_p1, cer.persist_decision_ledger

        def snapshot(label, root):
            live = Path(root) / "out"
            seen[label] = {name: (live / name).exists() for name in ("STATE.json", "LATEST.json", "PUBLIC_STATUS.json")}
            seen[label]["runs"] = bool(list((live / "runs").rglob("*.json"))) if (live / "runs").exists() else False

        def shadow_spy(repo_root, *args, **kwargs):
            snapshot("shadow", repo_root)
            return real_shadow(repo_root, *args, **kwargs)

        def ledger_spy(repo_root, *args, **kwargs):
            snapshot("ledger", repo_root)
            return real_ledger(repo_root, *args, **kwargs)

        with tempfile.TemporaryDirectory() as tmp:
            out = self._run(tmp, decision, run_shadow_p1=shadow_spy, persist_decision_ledger=ledger_spy)
            self.assertEqual(out, decision)
        everything = {"STATE.json": True, "LATEST.json": True, "PUBLIC_STATUS.json": True, "runs": True}
        self.assertEqual(seen, {"shadow": everything, "ledger": everything})


class ShadowOnlyLedgerRowTests(unittest.TestCase):
    """Review of #2452 (MAJOR): a fresh shadow EVALUATED bar is recorded even without a new market observation."""

    OUT = Path("out")
    DECISION = {"evaluated_at_utc": "2026-12-03T21:21:10Z", "dispatch": True,
                "reason": "MATERIAL_REASSESSMENT_REQUIRED", "cause_codes": ["DATA_HEALTH_CHANGED"],
                "heat_state": "HOT_DOWNSIDE_REASSESSMENT"}
    UNAVAILABLE = {"new_price_observation": None, "market_observation_open_utc": None}
    UNCHANGED = {"new_price_observation": False, "market_observation_open_utc": "2026-12-03T19:00:00Z"}

    @staticmethod
    def shadow(bar, drawdown=-2.0, status="EVALUATED", fired=False):
        return {"status": status, "bar_open_utc": bar, "receipt_ids": [],
                "p1": {"status": "USABLE", "drawdown_from_prior24h_peak_pct": drawdown, "fired": fired},
                "heat": {"state": "NORMAL"}}

    def persist(self, root, market, shadow, at="2026-12-03T21:21:10Z"):
        now = datetime.fromisoformat(at.replace("Z", "+00:00"))
        decision = {**self.DECISION, "evaluated_at_utc": at}
        return cer.persist_decision_ledger(Path(root), self.OUT, decision, market, shadow, now)

    def test_unavailable_and_unchanged_market_still_record_the_shadow_bar(self):
        for label, market in (("UNAVAILABLE", self.UNAVAILABLE), ("UNCHANGED_NO_NEW_OBSERVATION", self.UNCHANGED)):
            with self.subTest(label=label), tempfile.TemporaryDirectory() as tmp:
                self.assertTrue(self.persist(tmp, market, self.shadow("2026-12-03T20:00:00Z")))
                [row] = _ledger_rows(tmp, self.OUT)
                self.assertIsNone(row["market_observation_open_utc"])
                self.assertEqual(row["new_price_observation"], market["new_price_observation"])
                self.assertEqual(row["shadow_p1"]["status"], "EVALUATED")
                self.assertEqual(row["shadow_p1"]["bar_open_utc"], "2026-12-03T20:00:00Z")
                self.assertEqual(row["shadow_p1"]["p1_drawdown_from_prior24h_peak_pct"], -2.0)
                self.assertEqual(row["authority"], {"shadow_record_only": True, **cer.SHADOW_AUTHORITY})
                path = Path(tmp) / self.OUT / cer.SHADOW_P1_DIR / "decisions" / "2026" / "12" / "2026-12-03.jsonl"
                self.assertTrue(path.exists())
                # The same shadow bar read again, or an already evaluated bar, adds nothing.
                self.assertFalse(self.persist(tmp, market, self.shadow("2026-12-03T20:00:00Z"),
                                              at="2026-12-03T21:41:00Z"))
                self.assertFalse(self.persist(tmp, market, self.shadow("2026-12-03T20:00:00Z",
                                                                       status="BAR_ALREADY_EVALUATED"),
                                              at="2026-12-03T21:51:00Z"))
                self.assertEqual(len(_ledger_rows(tmp, self.OUT)), 1)

    def test_no_new_observation_and_no_fresh_shadow_bar_writes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            for status in ("HOURLY_SOURCE_STALE", "BAR_ALREADY_EVALUATED", None):
                self.assertFalse(self.persist(tmp, self.UNAVAILABLE, self.shadow("2026-12-03T20:00:00Z", status=status)))
            self.assertFalse(self.persist(tmp, self.UNCHANGED, None))
            self.assertFalse(self.persist(tmp, None, {"status": "EVALUATED", "bar_open_utc": "not-a-time"}))
            self.assertEqual(_ledger_rows(tmp, self.OUT), [])

    def test_shadow_only_row_is_filed_under_the_shadow_bar_date(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertTrue(self.persist(tmp, self.UNAVAILABLE, self.shadow("2026-12-03T23:00:00Z"),
                                         at="2026-12-04T00:21:00Z"))
            files = sorted(p.name for p in (Path(tmp) / self.OUT / cer.SHADOW_P1_DIR / "decisions").rglob("*.jsonl"))
            self.assertEqual(files, ["2026-12-03.jsonl"])
            # The bar's EVALUATED read already recorded under its own date is not recorded again
            # when a later run files a live row under the next day.
            # The live row of the new bar carries no EVALUATED read, so only the 2026-12-03 file
            # proves the shadow bar was already recorded.
            market = {"new_price_observation": True, "market_observation_open_utc": "2026-12-04T00:00:00Z"}
            self.assertTrue(self.persist(tmp, market, self.shadow("2026-12-03T23:00:00Z", status="BAR_ALREADY_EVALUATED"),
                                         at="2026-12-04T00:41:00Z"))
            self.assertFalse(self.persist(tmp, market, self.shadow("2026-12-03T23:00:00Z"), at="2026-12-04T00:51:00Z"))
            rows = _ledger_rows(tmp, self.OUT)
            self.assertEqual([r["market_observation_open_utc"] for r in rows], [None, "2026-12-04T00:00:00Z"])

    def test_the_above_line_read_between_two_firings_is_kept_for_the_rearm_check(self):
        # Bar A fires, bar B is read above the line while the live market is UNAVAILABLE, bar C fires.
        # Before the fix B was dropped, so the only re-arm evidence between A and C was missing.
        with tempfile.TemporaryDirectory() as tmp:
            live = {"new_price_observation": True}
            self.assertTrue(self.persist(tmp, {**live, "market_observation_open_utc": "2026-12-08T05:00:00Z"},
                                         self.shadow("2026-12-08T05:00:00Z", -6.0, fired=True), "2026-12-08T06:20:00Z"))
            self.assertTrue(self.persist(tmp, self.UNAVAILABLE, self.shadow("2026-12-08T06:00:00Z", -3.0),
                                         "2026-12-08T07:20:00Z"))
            self.assertTrue(self.persist(tmp, {**live, "market_observation_open_utc": "2026-12-08T07:00:00Z"},
                                         self.shadow("2026-12-08T07:00:00Z", -5.5, fired=True), "2026-12-08T08:20:00Z"))
            rows = _ledger_rows(tmp, self.OUT)
            rearm = [r for r in rows if r["shadow_p1"]["status"] == "EVALUATED"
                     and r["shadow_p1"]["p1_status"] == "USABLE"
                     and r["shadow_p1"]["p1_drawdown_from_prior24h_peak_pct"] > cer.P1_DRAWDOWN_PCT
                     and "2026-12-08T05:00:00Z" < r["shadow_p1"]["bar_open_utc"] < "2026-12-08T07:00:00Z"]
            self.assertEqual([r["shadow_p1"]["bar_open_utc"] for r in rearm], ["2026-12-08T06:00:00Z"])

    def test_live_decision_and_live_files_are_unchanged(self):
        from tests.data_ping import test_compass_event_shadow_p1 as sp1
        harness = sp1.ShadowDecisionLedgerTests("test_no_new_price_observation_is_not_persisted")
        decision = harness.decision(new=False)
        shadow = self.shadow("2026-12-03T05:00:00Z")
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(cer, "run_shadow_p1", return_value=shadow):
            out = harness.run_once(tmp, decision, sp1.utc("2026-12-03T06:21:22Z"))
            self.assertEqual(json.dumps(out, sort_keys=True), json.dumps(harness.decision(new=False), sort_keys=True))
            rows = harness.ledger(tmp)
            self.assertEqual([(r["market_observation_open_utc"], r["new_price_observation"]) for r in rows],
                             [(None, False)])
            live = Path(tmp) / "out"
            for name in ("LATEST.json", "PUBLIC_STATUS.json", "runs"):
                self.assertFalse((live / name).exists(), name)


class _null:
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def load_tests(loader, standard_tests, pattern):
    """Execute source-continuity standing guards in the existing native CI job.

    The original Compass Event Refresh workflow runs only this module via
    python -m unittest. The new source-bound Fable test module is explicitly
    included without a new workflow, schedule or runner. Keep all native
    tests on the current PR HEAD, not merely collect-only.
    """
    from tests.data_ping import test_compass_source_continuity_standing as standing
    # P1 shadow acceptance tests (Bridge CRASH-POSTMORTEM-20261203 SYNTHESIS P1)
    # run in the same native job, without a new workflow.
    from tests.data_ping import test_compass_event_shadow_p1 as shadow_p1
    combined = unittest.TestSuite()
    combined.addTests(standard_tests)
    combined.addTests(loader.loadTestsFromModule(standing))
    combined.addTests(loader.loadTestsFromModule(shadow_p1))
    return combined


if __name__ == "__main__":
    unittest.main()

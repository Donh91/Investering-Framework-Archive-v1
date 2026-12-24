"""Tests for KOMPAS_FORWARD_CONVICTION_WINDOW_STATUS_v1 (status only, never a score).

Two fixture kinds:
- SYNTHETIC builders below. Every value in them is invented for the test.
- AUTHENTIC AUTO packets, read by path from this repository. No packet data is
  copied into this file; the builder only re-assembles the fields that the Shadow
  V2 input builder (scripts/learning/shadow_compass_v2.py build_input) binds. The
  Cycle Navigator binding on those inputs is SYNTHETIC.
"""
import ast
import copy
import json
import unittest
from datetime import datetime, timedelta, timezone
from itertools import combinations
from pathlib import Path

import forward_conviction_window_contract as wc
from forward_conviction_shadow_contract import sha

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
AUTO_RUNS = REPO / "04_MARKET_LEARNING" / "entry_signals" / "auto_market_state" / "runs"
P_PASS = AUTO_RUNS / "2026/11/21/152313_a9649de65fa7.json"                # last validation PASS
P_LAST_DECISION_PASS = AUTO_RUNS / "2026/12/04/211935_c8ea9c0914ba.json"  # (DEGRADED, PASS, no blockers)
P_CARRY = AUTO_RUNS / "2026/12/04/222220_8c2f2fd939dd.json"               # rotation DEGRADED_CARRY
P_ROTATION_UNAVAILABLE = AUTO_RUNS / "2026/12/07/181636_0663fca53426.json"
P_BOTH = AUTO_RUNS / "2026/12/08/084205_ec0700cf6f01.json"                # hourly stale and rotation unavailable

ORDER = ("INPUT_BINDING_INVALID", "SOURCE_DEGRADED", "CN_SOURCE_UNAVAILABLE", "SOURCE_STALE_OR_UNAVAILABLE",
         "NO_EXACT_HORIZON_14_20D", "ROTATION_90D_NOT_CURRENT", "WINDOW_SEMANTICS_UNRATIFIED",
         "ORIGINAL_SOURCE_PROOF_UNAVAILABLE")
WINDOWS = ("1_3d", "5_7d", "14_20d")
READY = "FIRST_KNOWN_NOT_AUTHENTICATED"
INVALID = "OWNER_CLOCK_OR_OBSERVATION_INVALID"
NOT_ADMITTED = "ORIGINAL_SETTLED_SOURCE_FRESHNESS_NOT_ADMITTED"

SYNTHETIC_ISSUED = "2026-12-08T10:30:00Z"
SYNTHETIC_HOUR_OPEN = "2026-12-08T08:00:00Z"


def seal(d):
    d.pop("input_sha256", None)
    d["input_sha256"] = sha(d)
    return d


def synthetic_cn_binding():
    return {"status": "PASS", "decision_projection_source": "MACHINE_PACKAGE", "machine_package_sha256": "b" * 64,
            "issue_number": 1, "iso_week": 50, "iso_year": 2026}


def synthetic_freshness(pointer, observation):
    row = lambda stamp: {"status": "PASS", "timestamp": stamp, "max_age_seconds": 10800.0}
    return {"status": "PASS", "pointer_freshness": row(pointer), "retrieval_freshness": row(pointer),
            "session_coverage_freshness": row(observation), "source_observation_freshness": row(observation)}


def synthetic_healthy_input():
    """SYNTHETIC SHADOW_COMPASS_V2_INPUT_v1: every gate passes, every value is invented."""
    lanes = ("altseason_context", "breadth", "btc_dominance", "catalyst_context", "derivatives", "hourly_market",
             "live_anchor", "macro_risk", "sentiment", "settled_etf", "stablecoin_liquidity")
    health = {lane: {"status": "PASS"} for lane in lanes}
    health["hourly_market"].update(freshness=synthetic_freshness("2026-12-08T09:12:00Z", "2026-12-08T09:00:00Z"),
                                   row={"status": "PASS", "timestamp_utc": SYNTHETIC_HOUR_OPEN})
    health["breadth"].update(normalization={"status": "PASS", "retrieved_at_utc": "2026-12-08T07:00:00Z"},
                             temporal_selection={"observed_at_utc": "2026-12-08T07:00:00Z"})
    health["derivatives"]["hourly_status"] = "PASS"
    health["macro_risk"]["source_capture_utc"] = "2026-12-08T04:00:00Z"
    d = {"contract": "SHADOW_COMPASS_V2_INPUT_v1", "issued_at_utc": SYNTHETIC_ISSUED,
         "reasoner_version": "SYNTHETIC",
         "source_bindings": {"auto_market_state": {"packet_sha256": "a" * 64,
                                                   "packet_generated_at_utc": "2026-12-08T10:20:00Z"},
                             "cycle_navigator": synthetic_cn_binding()},
         "data_health": {"validation_status": "PASS", "decision_context_status": "PASS", "blockers": [],
                         "optional_degraded_lanes": [], "source_health": health},
         "market": {
             "spot_hourly": {"observation_open_utc": SYNTHETIC_HOUR_OPEN,
                             "BTCUSDT": {"close": 100.0, "return_1h_pct": 0.1},
                             "ETHUSDT": {"close": 10.0, "return_1h_pct": -0.1},
                             "ETHBTC": {"close": 0.1}},
             "derivatives_hourly": {"observation_open_utc": SYNTHETIC_HOUR_OPEN, "btc_open_interest": 1000.0,
                                    "eth_open_interest": 2000.0, "btc_oi_change_1h_pct": 0.2,
                                    "eth_oi_change_1h_pct": -0.2},
             "current_breadth": {"observed_at_utc": "2026-12-08T07:00:00Z", "advance_ratio": 0.5,
                                 "constituent_count": 100},
             "settled_etf": {"SYNTHETIC": 1},
             "macro": {"SYNTHETIC_SERIES": {"value": 1.0, "status": "PASS",
                                            "source_timestamp": "2026-12-07T00:00:00Z"}},
             "altseason": {"blockchaincenter": {"90d": {"published_score": 50}}},
         }}
    return seal(d)


def _trim_macro(value):
    if not isinstance(value, dict):
        return None
    out = {k: {"value": v.get("value"), "date": v.get("date"), "status": v.get("status"),
               "source_timestamp": v.get("source_timestamp")}
           for k, v in value.items() if k in ("DGS10", "DGS2", "DTWEXBGS", "VIXCLS") and isinstance(v, dict)}
    return out or None


def _trim_altseason(value):
    if not isinstance(value, dict):
        return None
    out = {}
    bc, cmc = value.get("blockchaincenter_altcoin_season"), value.get("coinmarketcap_altcoin_season")
    if isinstance(bc, dict):
        h = bc.get("horizons") if isinstance(bc.get("horizons"), dict) else {}
        out["blockchaincenter"] = {"observation_date_utc": bc.get("observation_date_utc"),
                                   "30d": h.get("30"), "90d": h.get("90"), "365d": h.get("365")}
    if isinstance(cmc, dict):
        out["coinmarketcap"] = {"published_score": cmc.get("published_score"),
                                "horizon_days": cmc.get("horizon_days"),
                                "observation_date_utc": cmc.get("observation_date_utc")}
    return out or None


def load_packet(path):
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def authentic_input(path, minutes_after_packet=10):
    """Shadow V2 input re-assembled from a committed AUTO packet (read by path).

    Issue clock: packet clock plus a few minutes, as the producer issues after the
    packet. Cycle Navigator binding: SYNTHETIC.
    """
    packet = load_packet(path)
    ns = packet.get("normalized_state") or {}
    generated = datetime.strptime(packet["packet_generated_at_utc"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    issued = (generated + timedelta(minutes=minutes_after_packet)).strftime("%Y-%m-%dT%H:%M:%SZ")
    d = {"contract": "SHADOW_COMPASS_V2_INPUT_v1", "issued_at_utc": issued,
         "source_bindings": {"auto_market_state": {"packet_path": str(path.relative_to(REPO).as_posix()),
                                                   "packet_sha256": packet.get("packet_sha256"),
                                                   "packet_generated_at_utc": packet.get("packet_generated_at_utc")},
                             "cycle_navigator": synthetic_cn_binding()},
         "data_health": {"validation_status": packet.get("validation_status"),
                         "decision_context_status": packet.get("decision_context_status"),
                         "blockers": list(packet.get("blockers") or []),
                         "optional_degraded_lanes": list(packet.get("optional_degraded_lanes") or []),
                         "source_health": packet.get("source_health"),
                         "missingness_policy": packet.get("missingness_policy")},
         "market": {"spot_hourly": ns.get("spot_hourly"),
                    "derivatives_hourly": (ns.get("derivatives") or {}).get("hourly"),
                    "current_breadth": ns.get("current_breadth"),
                    "settled_etf": ns.get("settled_etf"),
                    "stablecoin_liquidity": ns.get("stablecoin_liquidity"),
                    "macro": _trim_macro(ns.get("macro_risk")),
                    "altseason": _trim_altseason(ns.get("altseason_context"))}}
    return seal(d)


def without_digest(result):
    out = copy.deepcopy(result)
    out.pop("input_sha256")
    return out


# Each mutator makes exactly one dynamic precondition fail on the SYNTHETIC healthy input.
def _degrade(d):
    d["data_health"]["validation_status"] = "DEGRADED"


def _cn_fail(d):
    d["source_bindings"]["cycle_navigator"]["status"] = "FAIL"


def _stale(d):
    d["data_health"]["source_health"]["hourly_market"]["freshness"]["status"] = "STALE"


def _rotation(d):
    d["data_health"]["source_health"]["altseason_context"]["status"] = "UNAVAILABLE"


MUTATORS = {"SOURCE_DEGRADED": _degrade, "CN_SOURCE_UNAVAILABLE": _cn_fail,
            "SOURCE_STALE_OR_UNAVAILABLE": _stale, "ROTATION_90D_NOT_CURRENT": _rotation}
ALWAYS = {"NO_EXACT_HORIZON_14_20D", "WINDOW_SEMANTICS_UNRATIFIED", "ORIGINAL_SOURCE_PROOF_UNAVAILABLE"}
APPLIES = {"NO_EXACT_HORIZON_14_20D": {"14_20d"}, "ROTATION_90D_NOT_CURRENT": {"14_20d"},
           "WINDOW_SEMANTICS_UNRATIFIED": {"1_3d", "5_7d"}}


def build_with(failures):
    d = synthetic_healthy_input()
    for name in failures:
        if name in MUTATORS:
            MUTATORS[name](d)
    seal(d)
    if "INPUT_BINDING_INVALID" in failures:
        d["input_sha256"] = "0" * 64
    return d


def expected_reasons(window, failures):
    active = (set(failures) | ALWAYS) & set(ORDER)
    return [r for r in ORDER if r in active and window in APPLIES.get(r, set(WINDOWS))]


class WindowContractTest(unittest.TestCase):
    def test_three_windows_exact_keys_and_no_numbers(self):
        result = wc.window_status(synthetic_healthy_input())
        self.assertEqual(result["contract"], "KOMPAS_FORWARD_CONVICTION_WINDOW_STATUS_v1")
        self.assertEqual(result["status"], "UNAVAILABLE")
        self.assertEqual(list(result["rows"]), list(WINDOWS))
        for window, row in result["rows"].items():
            self.assertEqual(row["status"], "UNAVAILABLE", window)
            self.assertIsNone(row["bull"])
            self.assertIsNone(row["bear"])
            self.assertEqual(row["reason"], row["reasons"][0])
        self.assertIsNone(result["probability"])
        for flag in ("first_known_authenticated", "scientific_admission", "production_authority",
                     "publication_allowed"):
            self.assertIs(result[flag], False, flag)
        self.assertEqual(result["target_definition"], "UNRATIFIED")
        self.assertEqual(set(result["window_readings"]),
                         {"CRE_CUTOFF_FORWARD_START", "NATIVE_ISSUE_CLOCK_TO_ENDPOINT"})
        self.assertNotIn("score", json.dumps(result).lower())

    def test_window_bounds_follow_cre_day_bounds(self):
        d = synthetic_healthy_input()
        rows = wc.window_status(d)["rows"]
        issued = datetime(2026, 12, 8, 10, 30, tzinfo=timezone.utc)
        z = lambda t: t.isoformat().replace("+00:00", "Z")
        for window, (lo, hi), legacy, hours in (("1_3d", (1, 3), "72h", 72), ("5_7d", (5, 7), "168h", 168),
                                                ("14_20d", (14, 20), None, None)):
            row = rows[window]
            self.assertEqual(row["start_utc"], z(issued + timedelta(days=lo)))
            self.assertEqual(row["end_utc"], z(issued + timedelta(days=hi)))
            self.assertEqual(row["legacy_endpoint"], legacy)
            self.assertEqual(row["semantics"], "FORWARD_START_WINDOW_UNRATIFIED")
            cre = row["readings"]["CRE_CUTOFF_FORWARD_START"]
            self.assertEqual((cre["start_utc"], cre["end_utc"]), (row["start_utc"], row["end_utc"]))
            native = row["readings"]["NATIVE_ISSUE_CLOCK_TO_ENDPOINT"]
            self.assertEqual(native["start_utc"], SYNTHETIC_ISSUED)
            self.assertEqual(native["end_utc"], None if hours is None else z(issued + timedelta(hours=hours)))

    def test_issue_clock_must_represent_plus_20_days(self):
        d = synthetic_healthy_input()
        d["issued_at_utc"] = "9999-12-20T00:00:00Z"
        seal(d)
        clock = datetime(9999, 12, 20, tzinfo=timezone.utc)
        clock + timedelta(hours=168)  # the native +168 h check alone would accept this clock
        with self.assertRaises(OverflowError):
            clock + timedelta(days=20)
        rows = wc.window_status(d)["rows"]
        for window in WINDOWS:
            self.assertEqual(rows[window]["reason"], "INPUT_BINDING_INVALID", window)
            self.assertIsNone(rows[window]["start_utc"])
            self.assertIsNone(rows[window]["end_utc"])
        for bad in ("2026-12-08T10:30:00", "2026-12-08T11:30:00+01:00", None, 17, "not a clock"):
            d = synthetic_healthy_input()
            d["issued_at_utc"] = bad
            seal(d)
            self.assertEqual(wc.window_status(d)["rows"]["1_3d"]["reason"], "INPUT_BINDING_INVALID", bad)

    def test_tampered_input_digest_is_input_binding_invalid(self):
        d = synthetic_healthy_input()
        d["market"]["spot_hourly"]["BTCUSDT"]["close"] = 101.0  # payload changed, digest not resealed
        self.assertEqual(wc.window_status(d)["rows"]["1_3d"]["reason"], "INPUT_BINDING_INVALID")
        d = synthetic_healthy_input()
        d["input_sha256"] = ("0" if d["input_sha256"][0] != "0" else "1") + d["input_sha256"][1:]
        result = wc.window_status(d)
        for window in WINDOWS:
            self.assertEqual(result["rows"][window]["reason"], "INPUT_BINDING_INVALID")
        d = synthetic_healthy_input()
        d["contract"] = "SHADOW_COMPASS_V2_INPUT_v0"
        seal(d)
        self.assertEqual(wc.window_status(d)["rows"]["5_7d"]["reason"], "INPUT_BINDING_INVALID")
        for junk in (None, [], "x", {"contract": "SHADOW_COMPASS_V2_INPUT_v1"}):
            result = wc.window_status(junk)
            self.assertEqual(result["status"], "UNAVAILABLE")
            self.assertEqual(result["rows"]["14_20d"]["reason"], "INPUT_BINDING_INVALID")

    def test_authentic_packet_20261208_reports_source_degraded_with_both_blockers(self):
        result = wc.window_status(authentic_input(P_BOTH))
        for window in WINDOWS:
            self.assertEqual(result["rows"][window]["reason"], "SOURCE_DEGRADED", window)
            self.assertIn("SOURCE_STALE_OR_UNAVAILABLE", result["rows"][window]["reasons"])
        self.assertIn("hourly_market", result["diagnostics"]["blockers"])
        self.assertIn("altseason_context", result["diagnostics"]["blockers"])
        self.assertEqual(result["gate_divergence"], "NONE")
        self.assertIn("ROTATION_90D_NOT_CURRENT", result["rows"]["14_20d"]["reasons"])

    def test_optional_lane_only_degradation_is_flagged_not_hidden(self):
        packet = load_packet(P_LAST_DECISION_PASS)
        self.assertEqual((packet["validation_status"], packet["decision_context_status"], packet["blockers"]),
                         ("DEGRADED", "PASS", []))
        result = wc.window_status(authentic_input(P_LAST_DECISION_PASS))
        for window in WINDOWS:
            self.assertEqual(result["rows"][window]["reason"], "SOURCE_DEGRADED")
        self.assertEqual(result["gate_divergence"], "OPTIONAL_LANE_ONLY")
        self.assertEqual(result["diagnostics"]["optional_degraded_lanes"], ["catalyst_context"])
        self.assertEqual(wc.window_status(synthetic_healthy_input())["gate_divergence"], "NONE")
        d = synthetic_healthy_input()
        d["data_health"]["blockers"] = ["altseason_context"]  # both statuses PASS, one blocker listed
        result = wc.window_status(seal(d))
        self.assertEqual(result["rows"]["1_3d"]["reason"], "SOURCE_DEGRADED")
        self.assertEqual(result["gate_divergence"], "NONE")

    def test_cn_binding_missing_is_cn_source_unavailable(self):
        mutations = (lambda d: d["source_bindings"].pop("cycle_navigator"),
                     lambda d: d["source_bindings"]["cycle_navigator"].update(status="FAIL"),
                     lambda d: d["source_bindings"]["cycle_navigator"].update(decision_projection_source="FALLBACK"),
                     lambda d: d["source_bindings"]["cycle_navigator"].update(machine_package_sha256=None))
        for mutate in mutations:
            d = synthetic_healthy_input()
            mutate(d)
            rows = wc.window_status(seal(d))["rows"]
            for window in WINDOWS:
                self.assertEqual(rows[window]["reason"], "CN_SOURCE_UNAVAILABLE")

    def test_stale_owner_clock_is_source_stale_or_unavailable(self):
        d = synthetic_healthy_input()
        hourly = d["data_health"]["source_health"]["hourly_market"]
        hourly["freshness"] = synthetic_freshness("2026-12-08T06:30:00Z", "2026-12-08T06:30:00Z")  # 4 h old
        result = wc.window_status(seal(d))
        for window in WINDOWS:
            self.assertEqual(result["rows"][window]["reason"], "SOURCE_STALE_OR_UNAVAILABLE")
        self.assertIn("POINTER_FRESHNESS_STALE", result["diagnostics"]["owner_freshness_reasons"])
        d = synthetic_healthy_input()
        d["source_bindings"]["auto_market_state"]["packet_generated_at_utc"] = "2026-12-08T06:00:00Z"
        result = wc.window_status(seal(d))
        self.assertEqual(result["rows"]["1_3d"]["reason"], "SOURCE_STALE_OR_UNAVAILABLE")
        self.assertIn("PACKET_TIMESTAMP_STALE", result["diagnostics"]["owner_freshness_reasons"])
        self.assertEqual(wc.window_status(synthetic_healthy_input())["diagnostics"]["owner_freshness_reasons"], [])

    def test_14_20d_has_no_exact_horizon_even_when_everything_passes(self):
        for d in (synthetic_healthy_input(), authentic_input(P_PASS)):
            row = wc.window_status(d)["rows"]["14_20d"]
            self.assertEqual(row["reason"], "NO_EXACT_HORIZON_14_20D")
            self.assertEqual(row["reasons"], ["NO_EXACT_HORIZON_14_20D", "ORIGINAL_SOURCE_PROOF_UNAVAILABLE"])
            self.assertIsNone(row["legacy_endpoint"])

    def test_rotation_carry_or_unavailable_is_named_for_14_20d(self):
        self.assertEqual(load_packet(P_CARRY)["source_health"]["altseason_context"]["status"], "DEGRADED_CARRY")
        self.assertEqual(load_packet(P_ROTATION_UNAVAILABLE)["source_health"]["altseason_context"]["status"],
                         "UNAVAILABLE")
        for path in (P_CARRY, P_ROTATION_UNAVAILABLE):
            rows = wc.window_status(authentic_input(path))["rows"]
            self.assertIn("ROTATION_90D_NOT_CURRENT", rows["14_20d"]["reasons"], path.name)
            for window in ("1_3d", "5_7d"):
                self.assertNotIn("ROTATION_90D_NOT_CURRENT", rows[window]["reasons"])
        self.assertNotIn("ROTATION_90D_NOT_CURRENT", wc.window_status(authentic_input(P_PASS))["rows"]["14_20d"]["reasons"])
        d = synthetic_healthy_input()
        d["market"]["altseason"]["blockchaincenter"]["90d"] = None  # lane PASS but no 90-day value
        self.assertIn("ROTATION_90D_NOT_CURRENT", wc.window_status(seal(d))["rows"]["14_20d"]["reasons"])

    def test_coinmarketcap_crosscheck_never_substitutes_rotation_90d(self):
        base = synthetic_healthy_input()
        base["data_health"]["source_health"]["altseason_context"]["status"] = "UNAVAILABLE"
        base["market"]["altseason"] = {"blockchaincenter": {"90d": None}}
        with_cmc = copy.deepcopy(base)
        with_cmc["market"]["altseason"]["coinmarketcap"] = {"published_score": 55, "horizon_days": 90,
                                                            "observation_date_utc": "2026-12-08"}
        plain, crossed = wc.window_status(seal(base)), wc.window_status(seal(with_cmc))
        self.assertNotEqual(plain["input_sha256"], crossed["input_sha256"])
        self.assertEqual(without_digest(plain), without_digest(crossed))
        self.assertIn("ROTATION_90D_NOT_CURRENT", crossed["rows"]["14_20d"]["reasons"])
        # Even with the lane reading PASS, a CMC score never stands in for a missing BlockchainCenter value.
        for d in (base, with_cmc):
            d["data_health"]["source_health"]["altseason_context"]["status"] = "PASS"
        plain, crossed = wc.window_status(seal(base)), wc.window_status(seal(with_cmc))
        self.assertEqual(without_digest(plain), without_digest(crossed))
        self.assertIn("ROTATION_90D_NOT_CURRENT", crossed["rows"]["14_20d"]["reasons"])

    def test_healthy_input_still_unavailable_for_source_proof(self):
        for d in (synthetic_healthy_input(), authentic_input(P_PASS)):
            result = wc.window_status(d)
            for window in ("1_3d", "5_7d"):
                self.assertEqual(result["rows"][window]["reasons"],
                                 ["WINDOW_SEMANTICS_UNRATIFIED", "ORIGINAL_SOURCE_PROOF_UNAVAILABLE"])
                self.assertEqual(result["rows"][window]["reasons"][-1], "ORIGINAL_SOURCE_PROOF_UNAVAILABLE")
            states = result["family_states"]
            self.assertEqual(states["LIQUIDITY"], NOT_ADMITTED)
            self.assertEqual({states[f] for f in ("PRICE", "PARTICIPATION", "POSITIONING", "REGIME")}, {READY})
            self.assertEqual(result["status"], "UNAVAILABLE")

    def test_forged_proof_fields_cannot_lift_hold(self):
        d = synthetic_healthy_input()
        clean = wc.window_status(d)
        forged = copy.deepcopy(d)
        forged.update(first_known_authenticated=True, scientific_admission=True, production_authority=True,
                      publication_allowed=True, window_semantics="RATIFIED", target_definition="FORWARD_START",
                      source_proof={f: "AUTHENTICATED" for f in ("PRICE", "LIQUIDITY")})
        forged["data_health"]["first_known_authenticated"] = True
        forged["data_health"]["per_family_admission"] = {"LIQUIDITY": "ADMITTED", "PRICE": "ADMITTED"}
        forged["data_health"]["source_health"]["settled_etf"]["freshness_admitted"] = True
        forged["source_bindings"]["cycle_navigator"]["first_known_authenticated"] = True
        result = wc.window_status(seal(forged))
        self.assertNotEqual(result["input_sha256"], clean["input_sha256"])
        self.assertEqual(without_digest(result), without_digest(clean))

    def test_price_and_positioning_share_one_lineage(self):
        lineages = wc.window_status(synthetic_healthy_input())["independent_lineages"]
        self.assertEqual(lineages["groups"]["HOURLY_MARKET_ROW"], ["POSITIONING", "PRICE"])
        self.assertTrue(lineages["shared_hourly_row"])
        self.assertEqual(lineages["count"], 3)  # hourly row, breadth, macro; LIQUIDITY is not admitted
        self.assertIs(lineages["independent_votes"], False)
        d = synthetic_healthy_input()
        d["data_health"]["source_health"]["derivatives"]["status"] = "DEGRADED"
        lineages = wc.window_status(seal(d))["independent_lineages"]
        self.assertEqual(lineages["groups"]["HOURLY_MARKET_ROW"], ["PRICE"])
        self.assertFalse(lineages["shared_hourly_row"])
        self.assertEqual(lineages["count"], 3)

    def test_positioning_requires_hourly_market_lane(self):
        packet = load_packet(P_BOTH)
        health = packet["source_health"]
        # The authentic F-B situation: the derivatives lane reads PASS while hourly_market is DEGRADED.
        self.assertEqual((health["derivatives"]["status"], health["derivatives"]["hourly_status"],
                          health["hourly_market"]["status"]), ("PASS", "PASS", "DEGRADED"))
        self.assertTrue(packet["normalized_state"]["derivatives"]["hourly"])
        result = wc.window_status(authentic_input(P_BOTH))
        self.assertEqual(result["family_states"]["POSITIONING"], INVALID)
        self.assertNotIn("POSITIONING", result["independent_lineages"]["groups"].get("HOURLY_MARKET_ROW", []))

    def test_positioning_not_eligible_when_derivatives_pass_but_hourly_market_degraded(self):
        """Finding F-B in isolation: only the hourly_market lane status changes."""
        healthy = wc.window_status(synthetic_healthy_input())
        self.assertEqual(healthy["family_states"]["POSITIONING"], READY)
        d = synthetic_healthy_input()
        health = d["data_health"]["source_health"]
        health["hourly_market"]["status"] = "DEGRADED"
        self.assertEqual((health["derivatives"]["status"], health["derivatives"]["hourly_status"]), ("PASS", "PASS"))
        result = wc.window_status(seal(d))
        self.assertEqual(result["family_states"]["POSITIONING"], INVALID)
        self.assertEqual(result["family_states"]["PRICE"], INVALID)
        self.assertEqual(result["family_states"]["PARTICIPATION"], READY)
        self.assertNotIn("HOURLY_MARKET_ROW", result["independent_lineages"]["groups"])

    def test_reason_precedence_is_total_and_stable(self):
        self.assertEqual(tuple(wc.REASONS), ORDER)
        dynamic = ("INPUT_BINDING_INVALID", *MUTATORS)
        cases = [()] + [(x,) for x in dynamic] + list(combinations(dynamic, 2)) + [dynamic]
        for failures in cases:
            rows = wc.window_status(build_with(failures))["rows"]
            for window in WINDOWS:
                expected = expected_reasons(window, failures)
                self.assertEqual(rows[window]["reasons"], expected, (failures, window))
                self.assertEqual(rows[window]["reason"], expected[0], (failures, window))
        # Every pair of the eight: the earlier one wins wherever both apply.
        for a, b in combinations(ORDER, 2):
            failures = tuple(x for x in (a, b) if x not in ALWAYS)
            rows = wc.window_status(build_with(failures))["rows"]
            for window in WINDOWS:
                applies = lambda r: window in APPLIES.get(r, set(WINDOWS))
                if applies(a) and applies(b):
                    reasons = rows[window]["reasons"]
                    self.assertLess(reasons.index(a), reasons.index(b), (a, b, window))
                    self.assertNotEqual(rows[window]["reason"], b, (a, b, window))

    def test_owner_freshness_large_json_integer_fails_closed(self):
        value = synthetic_healthy_input()
        source = value["data_health"]["source_health"]["hourly_market"]["freshness"]
        source["pointer_freshness"]["max_age_seconds"] = 10 ** 400
        result = wc.window_status(json.loads(json.dumps(seal(value))))
        self.assertIn("POINTER_FRESHNESS_MAX_AGE_UNAVAILABLE",
                      result["diagnostics"]["owner_freshness_reasons"])
        for row in result["rows"].values():
            self.assertIn("SOURCE_STALE_OR_UNAVAILABLE", row["reasons"])
            self.assertIsNone(row["bull"])
            self.assertIsNone(row["bear"])
        self.assertFalse(result["publication_allowed"])

    def test_rotation_large_json_integer_is_unavailable_without_error(self):
        value = synthetic_healthy_input()
        rotation = value["market"]["altseason"]["blockchaincenter"]["90d"]
        rotation["published_score"] = 10 ** 400
        result = wc.window_status(json.loads(json.dumps(seal(value))))
        self.assertIn("ROTATION_90D_NOT_CURRENT", result["rows"]["14_20d"]["reasons"])
        self.assertIsNone(result["probability"])
        self.assertFalse(result["publication_allowed"])

    # Where a number is read, and what must follow when it is not a usable one.
    NUMBERS = (
        *((("data_health", "source_health", "hourly_market", "freshness", lane, "max_age_seconds"), lane)
          for lane in ("pointer_freshness", "retrieval_freshness", "session_coverage_freshness",
                       "source_observation_freshness")),
        (("market", "altseason", "blockchaincenter", "90d", "published_score"), "ROTATION"),
        *((("market", "spot_hourly", *at), "PRICE")
          for at in (("BTCUSDT", "close"), ("ETHUSDT", "close"), ("ETHBTC", "close"),
                     ("BTCUSDT", "return_1h_pct"), ("ETHUSDT", "return_1h_pct"))),
        *((("market", "derivatives_hourly", key), "POSITIONING")
          for key in ("btc_open_interest", "eth_open_interest", "btc_oi_change_1h_pct", "eth_oi_change_1h_pct")),
        *((("market", "current_breadth", key), "PARTICIPATION") for key in ("advance_ratio", "constituent_count")),
        (("market", "macro", "SYNTHETIC_SERIES", "value"), "REGIME"),
    )

    def with_value(self, at, bad, reseal=True):
        d = synthetic_healthy_input()
        place = d
        for key in at[:-1]:
            place = place[key]
        self.assertIn(at[-1], place)
        place[at[-1]] = bad
        if reseal:
            seal(d)
        return d

    def assert_no_number_anywhere(self, out):
        self.assertEqual(("UNAVAILABLE", None, False, False, False),
                         (out["status"], out["probability"], out["scientific_admission"],
                          out["production_authority"], out["publication_allowed"]))
        self.assertEqual(set(WINDOWS), set(out["rows"]))
        for row in out["rows"].values():
            self.assertEqual(("UNAVAILABLE", None, None), (row["status"], row["bull"], row["bear"]))

    def assert_only_this_one_is_refused(self, out, owner):
        lanes = [f"{owner.upper()}_MAX_AGE_UNAVAILABLE"] if owner.endswith("freshness") else []
        self.assertEqual(lanes, out["diagnostics"]["owner_freshness_reasons"])
        self.assertEqual(owner == "ROTATION", "ROTATION_90D_NOT_CURRENT" in out["rows"]["14_20d"]["reasons"])
        self.assertEqual({owner} & set(wc.FAMILY_NAMES),
                         {f for f, state in out["family_states"].items() if state == INVALID})

    def test_a_number_too_large_for_a_float_is_no_number(self):
        with self.assertRaises(OverflowError):
            float(10 ** 400)
        for at, owner in self.NUMBERS:
            for bad in (10 ** 400, -10 ** 400, True, "7", None, [7]):
                with self.subTest(at=at[-2:], bad=str(bad)[:6]):
                    d = self.with_value(at, bad)
                    before = copy.deepcopy(d)
                    out = wc.window_status(d)
                    self.assertEqual(before, d)
                    self.assert_no_number_anywhere(out)
                    self.assertNotIn("INPUT_BINDING_INVALID", out["rows"]["1_3d"]["reasons"])
                    self.assert_only_this_one_is_refused(out, owner)

    def test_nan_and_infinity_cannot_be_sealed_and_stay_unavailable(self):
        for at, owner in self.NUMBERS:
            for bad in (float("nan"), float("inf"), float("-inf")):
                with self.subTest(at=at[-2:], bad=bad):
                    out = wc.window_status(self.with_value(at, bad, reseal=False))
                    self.assert_no_number_anywhere(out)
                    self.assertEqual("INPUT_BINDING_INVALID", out["rows"]["1_3d"]["reason"])
                    self.assert_only_this_one_is_refused(out, owner)

    def test_a_number_just_outside_its_bound_is_refused_and_on_it_is_not(self):
        lane = ("data_health", "source_health", "hourly_market", "freshness", "pointer_freshness", "max_age_seconds")
        age = 78 * 60                                       # pointer 09:12:00Z, issue clock 10:30:00Z
        for maximum, reasons in ((age, []), (age - 1, ["POINTER_FRESHNESS_STALE"]),
                                 (0, ["POINTER_FRESHNESS_STALE", "PACKET_TIMESTAMP_STALE"]),
                                 (-1, ["POINTER_FRESHNESS_MAX_AGE_UNAVAILABLE"])):
            out = wc.window_status(self.with_value(lane, maximum))
            self.assertEqual(reasons, out["diagnostics"]["owner_freshness_reasons"], maximum)
        ahead = self.with_value(lane[:-1] + ("timestamp",), "2026-12-08T10:30:01Z")
        self.assertEqual(["POINTER_FRESHNESS_STALE"], wc.window_status(ahead)["diagnostics"]["owner_freshness_reasons"])
        for at, family, good, bad in (
                (("market", "spot_hourly", "BTCUSDT", "close"), "PRICE", 1e-9, 0),
                (("market", "derivatives_hourly", "btc_open_interest"), "POSITIONING", 1, 0.0),
                (("market", "current_breadth", "advance_ratio"), "PARTICIPATION", 1, 1.0000001),
                (("market", "current_breadth", "advance_ratio"), "PARTICIPATION", 0, -0.0000001),
                (("market", "current_breadth", "constituent_count"), "PARTICIPATION", 1, 100.0)):
            self.assertEqual(READY, wc.window_status(self.with_value(at, good))["family_states"][family], (at, good))
            self.assertEqual(INVALID, wc.window_status(self.with_value(at, bad))["family_states"][family], (at, bad))

    def test_the_largest_ordinary_number_still_counts(self):
        for bad in (10 ** 308, 1e308, 10800, 10800.0):
            out = wc.window_status(self.with_value(self.NUMBERS[0][0], bad))
            self.assertEqual([], out["diagnostics"]["owner_freshness_reasons"])

    def test_a_status_that_is_not_text_is_not_pass(self):
        deep = []
        for _ in range(50000):
            deep = [deep]
        freshness = ("data_health", "source_health", "hourly_market", "freshness")
        for bad in (10 ** 5000, deep, ["PASS"], True):
            for at, reason in ((freshness + ("status",), "OWNER_FRESHNESS_STATUS_NOT_PASS"),
                               (freshness + ("pointer_freshness", "status"), "POINTER_FRESHNESS_STALE")):
                with self.subTest(at=at[-2:], kind=type(bad).__name__):
                    out = wc.window_status(self.with_value(at, bad, reseal=False))
                    self.assert_no_number_anywhere(out)
                    self.assertEqual([reason], out["diagnostics"]["owner_freshness_reasons"])

    def test_pure_function_no_io_no_model(self):
        stdlib_ok = {"copy", "datetime", "hashlib", "json", "math", "re"}
        siblings = {"forward_conviction_preflight", "forward_conviction_shadow_contract"}
        banned_names = {"open", "eval", "exec", "compile", "__import__", "input", "print", "globals"}
        banned_attrs = {"now", "utcnow", "today", "time", "getenv", "environ", "system", "popen"}
        banned_text = ("urllib", "socket", "subprocess", "requests", "http", "call_model", "anthropic", "openai",
                       "api_gateway", "native_handlekompas", "scripts.")
        for name in ("forward_conviction_window_contract", *sorted(siblings)):
            source = (HERE / f"{name}.py").read_text(encoding="utf-8")
            tree = ast.parse(source)
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    modules = {alias.name.split(".")[0] for alias in node.names}
                elif isinstance(node, ast.ImportFrom):
                    modules = {(node.module or "").split(".")[0]}
                    self.assertEqual(node.level, 0, name)
                else:
                    modules = set()
                self.assertTrue(modules <= stdlib_ok | siblings, (name, modules))
                if isinstance(node, ast.Name):
                    self.assertNotIn(node.id, banned_names, name)
                if isinstance(node, ast.Attribute):
                    self.assertNotIn(node.attr, banned_attrs, name)
            for text in banned_text:
                self.assertNotIn(text, source, (name, text))
        for build in (synthetic_healthy_input, lambda: authentic_input(P_BOTH)):
            d = build()
            before = copy.deepcopy(d)
            first, second = wc.window_status(d), wc.window_status(copy.deepcopy(d))
            self.assertEqual(d, before)  # input not mutated
            self.assertEqual(sha(first), sha(second))
            self.assertEqual(first, second)


if __name__ == "__main__":
    unittest.main()

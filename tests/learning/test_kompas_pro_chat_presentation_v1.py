"""P0 chat display contracts: original authority stays separate from analysis."""
import unittest

from scripts.learning.kompas_pro_chat_presentation_v1 import (
    render_chat,
    validate_analysis_overlay,
)
from scripts.learning.kompas_pro_horizon_readback_v2 import HORIZON_IDS

AS_OF = "2026-11-07T15:20:00Z"


def ledger():
    return {"horizons": [{"id": i, "label": i} for i in HORIZON_IDS]}


def official(state="OK"):
    return {
        "contract": "OFFICIAL_DAILY_COMPASS_v1", "data_status": state,
        "compass_id": "CMP-TEST", "compass_sha256": "a" * 64,
        "source_bindings": {
            "auto_market_state": {"freshness": {"status": "PASS"}, "packet_sha256": "c" * 64},
            "cycle_navigator": {"status": "PASS", "issue_number": 33, "iso_year": 2026, "iso_week": 45},
        },
        "capitalization_ladder": [
            {"segment": "BTC", "direction": "BEARISH", "action": "HOLD"},
            {"segment": "MICROCAPS", "direction": "MIXED", "action": "HARD_WAIT"},
            {"segment": "MEMES", "direction": "UNAVAILABLE", "action": "UNAVAILABLE"},
        ],
        "issued_at_utc": "2026-11-07T14:40:49Z", "action_now": "HOLD_WAIT",
        "market_reference": {"btc_usdt": 75936.02, "observation_open_utc": "2026-11-07T13:00:00Z"},
        "horizons": {
            "NEXT_12H": {"expected_direction": "DOWN", "action_posture": "HOLD"},
            "NEXT_1_3D": {"expected_direction": "MIXED", "action_posture": "WAIT"},
            "NEXT_5_7D": {"expected_direction": "MIXED", "action_posture": "WAIT"},
            "NEXT_2_3W": {"expected_direction": "MIXED", "action_posture": "WAIT"},
        },
        "protection_tracker": {"pullback_risk_state": "ELEVATED", "confidence_quality": "LOW"},
        "risk_freshness": {
            "contract": "COMPASS_RISK_FRESHNESS_v1", "status": "FRESH",
            "displayed_pullback_risk_state": "ELEVATED",
            "authority": "DESCRIPTIVE_ONLY_NO_SCORE_RISK_OR_ACTION",
            "source_freshness_status": "FRESH",
            "basis": ["EVALUATED_IN_BOUND_WEEKLY_ISSUE"],
            "renewal": {"status": "RENEWED", "reason": None},
            "risk_last_evaluated_at_utc": "2026-11-02T08:19:08Z",
            "inheritance": {"state_basis": "UNSTATED", "issuer_method": "CN_WEEKLY_MODEL_FIXTURE",
                "origin": {"status": "RESOLVED", "issue_number": 33, "forecast_week": "2026-W45",
                           "issues_carried": 0, "evaluated_at_utc": "2026-11-02T08:19:08Z"}},
        },
        "sell_assessment": {"state": "UNAVAILABLE"},
    }


def pointer(state="OK"):
    return {"contract": "OFFICIAL_DAILY_COMPASS_LATEST_POINTER_v1",
            "compass_id": "CMP-TEST", "compass_sha256": "a" * 64,
            "issued_at_utc": "2026-11-07T14:40:49Z", "data_status": state,
            "source_packet_sha256": "c" * 64}


def row(method="STRUCTURE_AND_LIQUIDITY"):
    return {
        "classification": "PRO_ANALYSIS_NONBINDING_UNCALIBRATED", "asset": "BTC",
        "quote": "USD", "method": method, "direction": "MIXED",
        "assessed_at_utc": "2026-11-07T15:14:00Z",
        "source_observed_at_utc": "2026-11-07T14:00:00Z",
        "source_refs": ["https://www.coingecko.com/en/coins/bitcoin"],
        "assumptions": ["Retest possible", "Macro/liquidity conditional"],
        "falsifier": "Sustained original close above breakout and improving breadth",
        "cases": {
            "bear": {"low": 70000, "high": 75000},
            "base": {"low": 73500, "high": 78500},
            "bull": {"low": 78500, "high": 84000},
        },
    }


class TestKompasProChatView(unittest.TestCase):
    def test_full_14_rows_two_tables_and_distinct_pro_analysis(self):
        text = render_chat(ledger(), official(), official_pointer=pointer(), as_of_utc=AS_OF,
                           analyst={"H1_3D": row(), "H1_3M": row("CONDITIONAL_MACRO_CYCLE")},
                           interpretation="Neutral to cautious short-term interpretation.")
        self.assertIn("**Officiel handling:** HOLD_WAIT", text)
        self.assertIn("OBSERVATION DOWN", text)
        self.assertIn("OFFICIAL MIXED", text)
        self.assertIn("PRO ANALYSIS, base 73.500–78.500 USD", text)
        self.assertIn("75.936 USDT", text)
        self.assertIn("## Mit taktiske Kompas", text)
        self.assertIn("## Aktivklasser", text)
        self.assertIn("Pullback Radar:** UKENDT", text)
        self.assertIn("SELL UNAVAILABLE", text)
        self.assertIn("| BTC | BEARISH | HOLD |", text)
        self.assertIn("| MICROCAPS | MIXED | HARD_WAIT |", text)
        self.assertIn("H1_3M: bear", text)
        self.assertIn("Kildeobserveret 2026-11-07T14:00:00Z", text)
        self.assertTrue(text.rstrip().endswith("Neutral to cautious short-term interpretation."))
        horizon_lines = text.split("## Horisonter, BTC\n")[1].split("\n## Mit taktiske Kompas")[0]
        self.assertEqual(sum(s.startswith("|") and len(s.split("|")) > 2 and s.split("|")[1].strip() in HORIZON_IDS for s in horizon_lines.splitlines()), 14)

    def test_inherited_risk_is_never_presented_as_a_current_score(self):
        o = official()
        o["risk_freshness"].update(
            status="INHERITED", renewal={"status": "NOT_RENEWED"},
            risk_age_days=999,  # derive display age from the original clock
        )
        text = render_chat(ledger(), o, official_pointer=pointer(), as_of_utc=AS_OF)
        radar = next(line for line in text.splitlines() if line.startswith("**Pullback Radar:**"))
        self.assertIn("Arvet vurdering, ikke fornyet", radar)
        self.assertIn("ELEVATED (3/5)", radar)
        self.assertIn("2026-11-02T08:19:08Z", radar)
        self.assertIn("5 dage ved udstedelse", radar)
        self.assertNotIn("999", radar)
        self.assertIn("**Officiel handling:** HOLD_WAIT", text)

    def test_unverified_risk_does_not_inherit_the_price_packet_status(self):
        original = official()["risk_freshness"]
        cases = (
            None, ["invalid"], {},
            {**original, "renewal": []},
            {**original, "contract": "OTHER"},
            {**original, "displayed_pullback_risk_state": "HIGH"},
            {**original, "status": ["FRESH"]},
            {**original, "status": "STALE"},
            {**original, "status": "DEGRADED"},
            {**original, "risk_last_evaluated_at_utc": "2026-11-08T00:00:00Z"},
        )
        for risk in cases:
            with self.subTest(risk=risk):
                o = {**official(), "risk_freshness": risk}
                text = render_chat(ledger(), o, official_pointer=pointer(), as_of_utc=AS_OF)
                radar = next(line for line in text.splitlines() if line.startswith("**Pullback Radar:**"))
                self.assertIn("UKENDT", radar)
                self.assertNotIn("3/5", radar)
                self.assertIn("**Officiel handling:** HOLD_WAIT", text)

    def test_unbound_renderer_never_promotes_a_fresh_claim(self):
        output = render_chat(ledger(), official(), official_pointer=pointer(), as_of_utc=AS_OF)
        self.assertIn("**Pullback Radar:** UKENDT", output)
        self.assertIn("**Officiel handling:** HOLD_WAIT", output)

    def test_current_risk_binds_actual_weekly_issue_through_chat_entrypoint(self):
        import hashlib
        from copy import deepcopy
        from pathlib import Path
        from scripts.data_ping.truth_integrity import GitHubObject, canonical_json, normalized_sha256
        from scripts.learning.kompas_pro_chat_presentation_v1 import render_from_canonical_main

        root = Path(__file__).resolve().parents[2]
        prefix = "05_CYCLE_NAVIGATOR/weekly/2026/W45"
        machine = f"{prefix}/CYCLE_NAVIGATOR_MACHINE_PACKAGE.json"
        delivery = f"{prefix}/CYCLE_NAVIGATOR_DELIVERY_POINTER.json"
        official_root = "04_MARKET_LEARNING/handlekompas/official/"
        official_path = official_root + "daily/2026/11/07/CMP-20261107-000000000001.json"
        sha = "a" * 40
        stamp = "2026-11-01T22:00:00Z"  # Valid pre-week freeze.
        package = {"contract": "CYCLE_NAVIGATOR_MACHINE_PACKAGE_v1",
                   "generated_unix": 1793570400, "issue_number": 33,
                   "public_issue_number": 32, "issuer_method": "CN_WEEKLY_MODEL_FIXTURE",
                   "status": "OK",
                   "decision_projection": {"contract": "CYCLE_NAVIGATOR_DECISION_PROJECTION_v1",
                       "protection": {"pullback_risk_state": "ELEVATED"}}}
        package_raw = canonical_json(package)
        machine_sha = hashlib.sha256(package_raw).hexdigest()
        weekly_pointer = {"contract": "CYCLE_NAVIGATOR_DELIVERY_POINTER_v1", "week_dir": prefix,
                          "iso_year": 2026, "iso_week": 45, "issue_number": 33, "public_issue_number": 32,
                          "status": "OK", "machine_package_sha256": machine_sha}
        good = official()
        good["compass_id"] = "CMP-20261107-000000000001"
        good["source_bindings"]["cycle_navigator"]["decision_projection_source"] = "MACHINE_PACKAGE"
        good["source_bindings"]["cycle_navigator"]["machine_package"] = {
            "path": machine, "content_sha256": machine_sha}
        r = good["risk_freshness"]
        r.update(risk_age_days=5, risk_last_evaluated_at_utc=stamp,
                 since={"kind": "RISK_STATE_LAST_EVALUATED_BY_WEEKLY_ISSUER", "at_utc": stamp,
                        "issue_number": 33, "public_issue_number": 32, "forecast_week": "2026-W45"})
        r["inheritance"]["origin"].update(
            public_issue_number=32, evaluated_at_utc=stamp, machine_package_sha256=machine_sha,
            issuer_method=package["issuer_method"], chain_issue_numbers=[33])
        def both_clocks(o):
            f = o["risk_freshness"]
            old = "2026-09-21T22:00:00Z"
            f.update(risk_last_evaluated_at_utc=old, risk_age_days=46)
            f["since"]["at_utc"] = old
            f["inheritance"]["origin"]["evaluated_at_utc"] = old

        cases = {
            "valid pre-week issue": None,
            "both older clocks plus consistent age and since": both_clocks,
            "explicit expired basis": lambda o: o["risk_freshness"]["basis"].append("CN_FORECAST_WEEK_EXPIRED"),
            "explicit inherited basis": lambda o: o["risk_freshness"]["basis"].append("INHERITED_FROM_PRIOR_ISSUE"),
            "no weekly assessor": lambda o: o["risk_freshness"]["renewal"].update(reason="NO_WEEKLY_RISK_ASSESSOR"),
            "offline issuer": lambda o: o["risk_freshness"]["inheritance"].update(
                issuer_method="CN_OWNER_AUTHORIZED_API_FREE_SEVEN_DAY_v1"),
            "carried origin": lambda o: o["risk_freshness"]["inheritance"]["origin"].update(issues_carried=5),
            "different issue": lambda o: o["risk_freshness"]["inheritance"]["origin"].update(issue_number=32),
            "unverified identity": lambda o: o["source_bindings"]["cycle_navigator"].update(status="UNKNOWN"),
            "unverified source clock": lambda o: o["risk_freshness"].update(source_freshness_status="UNKNOWN"),
            "future evaluation": lambda o: o["risk_freshness"].update(risk_last_evaluated_at_utc="2026-11-08T22:00:00Z"),

            "conflicting age": lambda o: o["risk_freshness"].update(risk_age_days=41),
            "conflicting since": lambda o: o["risk_freshness"]["since"].update(issue_number=32),
            "missing issuer": lambda o: o["risk_freshness"]["inheritance"].pop("issuer_method"),
            "different assessor": lambda o: o["risk_freshness"]["inheritance"]["origin"].update(issuer_method="OTHER"),
            "missing projection provenance": lambda o: o["source_bindings"]["cycle_navigator"].pop(
                "decision_projection_source"),
            "wrong projection provenance": lambda o: o["source_bindings"]["cycle_navigator"].update(
                decision_projection_source="LEGACY_PROJECTION"),
            "declared renewed without reason": None,
            "legacy machine without renewal": None,
            "machine valid renewal": None,
            "machine no assessor with renewal": None,
            "machine reason without status": None,
            "machine explicit nonrenewal": None,
            "machine null renewal": None,
            "machine blank issuer": None,
            "different machine bytes": None,
            "missing machine": None,
        }
        machine_renewals = {
            "declared renewed without reason": {"status": "RENEWED"},
            "machine valid renewal": {"status": "RENEWED", "reason": None},
            "machine no assessor with renewal": {"status": "RENEWED", "reason": "NO_WEEKLY_RISK_ASSESSOR"},
            "machine reason without status": {"reason": "NO_WEEKLY_RISK_ASSESSOR"},
            "machine explicit nonrenewal": {"status": "NOT_RENEWED", "reason": "NO_WEEKLY_RISK_ASSESSOR"},
            "machine null renewal": None,
        }
        positive = {"valid pre-week issue", "legacy machine without renewal", "machine valid renewal"}
        for label, mutate in cases.items():
            value = deepcopy(good)
            if mutate is not None:
                mutate(value)
            candidate = deepcopy(package)
            if label in machine_renewals:
                candidate["decision_projection"]["protection"]["renewal"] = machine_renewals[label]
            if label == "machine blank issuer":
                candidate["issuer_method"] = "  "
                value["risk_freshness"]["inheritance"]["issuer_method"] = "  "
                value["risk_freshness"]["inheritance"]["origin"]["issuer_method"] = "  "
            candidate_raw = canonical_json(candidate)
            candidate_sha = hashlib.sha256(candidate_raw).hexdigest()
            value["source_bindings"]["cycle_navigator"]["machine_package"]["content_sha256"] = candidate_sha
            value["risk_freshness"]["inheritance"]["origin"]["machine_package_sha256"] = candidate_sha
            bound_pointer = {**weekly_pointer, "machine_package_sha256": candidate_sha}
            value.pop("compass_sha256")
            value["compass_sha256"] = normalized_sha256(value)
            raw = canonical_json(value)
            ref_pointer = pointer()
            ref_pointer.update(compass_id=value["compass_id"], compass_path=official_path,
                               compass_sha256=value["compass_sha256"],
                               compass_content_sha256=hashlib.sha256(raw).hexdigest())
            objects = {official_path: raw, official_root + "LATEST_COMPASS.json": canonical_json(ref_pointer),
                       delivery: canonical_json(bound_pointer)}
            if label != "missing machine":
                objects[machine] = candidate_raw + (b" " if label == "different machine bytes" else b"")

            def read(path, ref):
                blob = objects.get(path)
                if blob is None:
                    blob = (root / path).read_bytes()
                git_hash = hashlib.sha1(f"blob {len(blob)}\0".encode() + blob, usedforsecurity=False).hexdigest()
                return GitHubObject(path, ref, blob, git_hash)

            with self.subTest(case=label):
                output, receipt = render_from_canonical_main(
                    "Kompas", resolve_main=lambda: sha, read_object=read, as_of_utc=AS_OF)
                self.assertEqual(receipt["official_status"], "BOUND_CURRENT")
                self.assertIn("**Officiel handling:** HOLD_WAIT", output)
                self.assertIn("75.936 USDT", output)
                radar = next(line for line in output.splitlines() if line.startswith("**Pullback Radar:**"))
                self.assertIn("3/5 (ELEVATED)" if label in positive else "UKENDT", radar)

    def test_nonrenewal_cannot_be_overridden_by_conflicting_fresh_label(self):
        o = official()
        o["risk_freshness"].update(
            status="FRESH", renewal={"status": "NOT_RENEWED"},
            risk_last_evaluated_at_utc="invalid",
        )
        text = render_chat(ledger(), o, official_pointer=pointer(), as_of_utc=AS_OF)
        radar = next(line for line in text.splitlines() if line.startswith("**Pullback Radar:**"))
        self.assertIn("Arvet vurdering, ikke fornyet", radar)
        self.assertIn("Tidspunkt ikke verificeret", radar)
        self.assertNotIn("3/5", radar)

    def test_malformed_nested_official_never_crashes_or_admits_action(self):
        def changed(path, value):
            o = official()
            target = o
            for key in path[:-1]:
                target = target[key]
            target[path[-1]] = value
            return o

        cases = (
            (("source_bindings",), ["bad"]),
            (("source_bindings", "auto_market_state"), "bad"),
            (("source_bindings", "auto_market_state", "freshness"), ["PASS"]),
            (("market_reference",), ["bad"]),
            (("horizons",), ["bad"]),
            (("horizons", "NEXT_12H"), "DOWN"),
            (("protection_tracker",), ["bad"]),
            (("protection_tracker", "pullback_risk_state"), ["HIGH"]),
            (("protection_tracker", "confidence_quality"), {}),
            (("sell_assessment",), ["bad"]),
            (("sell_assessment", "state"), ["SELL"]),
        )
        for path, value in cases:
            with self.subTest(path=path):
                text = render_chat(ledger(), changed(path, value), official_pointer=pointer(),
                                   as_of_utc=AS_OF, analyst={"H1_3D": row()})
                self.assertIn("OFFICIEL HANDLING IKKE TILGÆNGELIG", text)
                self.assertNotIn("**Officiel handling:** HOLD_WAIT", text)
                self.assertIn("PRO ANALYSIS, base", text)
                self.assertIn("Pullback Radar:** UKENDT", text)

    def test_degraded_official_does_not_remove_pro_analysis(self):
        text = render_chat(ledger(), official("DEGRADED"), official_pointer=pointer("DEGRADED"), as_of_utc=AS_OF,
                           analyst={"H1_3D": row()})
        self.assertIn("Official DEGRADED/EXPIRED", text)
        self.assertNotIn("**Officiel handling:** HOLD_WAIT", text)
        self.assertIn("PRO ANALYSIS, base 73.500–78.500 USD", text)
        self.assertNotIn("OFFICIAL MIXED", text)

    def test_missing_or_mismatched_pointer_fails_closed(self):
        x = render_chat(ledger(), official(), as_of_utc=AS_OF, analyst={"H1_3D": row()})
        self.assertNotIn("**Officiel handling:** HOLD_WAIT", x)
        bad_pointer = pointer()
        bad_pointer["compass_sha256"] = "b" * 64
        x = render_chat(ledger(), official(), official_pointer=bad_pointer, as_of_utc=AS_OF)
        self.assertNotIn("OFFICIAL MIXED", x)

    def test_pointer_packet_mismatch_fails_closed(self):
        bad_pointer = pointer()
        bad_pointer["source_packet_sha256"] = "d" * 64
        x = render_chat(ledger(), official(), official_pointer=bad_pointer, as_of_utc=AS_OF)
        self.assertIn("Official DEGRADED/EXPIRED", x)
        self.assertNotIn("| BTC | BEARISH | HOLD |", x)

    def test_stale_actual_market_observation_cannot_keep_official_action_alive(self):
        x = official()
        x["market_reference"]["observation_open_utc"] = "2026-11-07T11:00:00Z"
        text = render_chat(ledger(), x, official_pointer=pointer(), as_of_utc=AS_OF)
        self.assertIn("Official DEGRADED/EXPIRED", text)
        self.assertNotIn("**Officiel handling:** HOLD_WAIT", text)

    def test_older_weekly_analyst_assessment_cannot_be_current(self):
        x = row("CONDITIONAL_MACRO_CYCLE")
        x["assessed_at_utc"] = "2026-10-27T15:14:00Z"
        x["source_observed_at_utc"] = "2026-10-27T14:00:00Z"
        with self.assertRaisesRegex(ValueError, "ASSESSMENT_EXPIRED"):
            validate_analysis_overlay({"H9_12M": x}, as_of_utc=AS_OF)

    def test_private_source_reference_rejected(self):
        x = row()
        x["source_refs"] = ["https://github.com/Donh91/secrets/blob/main/private.json"]
        with self.assertRaisesRegex(ValueError, "SOURCE_REFERENCES"):
            validate_analysis_overlay({"H1_3D": x}, as_of_utc=AS_OF)

    def test_long_range_cannot_be_naive_volatility_extrapolation(self):
        with self.assertRaisesRegex(ValueError, "LONG_RANGE_EXTRAPOLATION"):
            validate_analysis_overlay({"H9_12M": row("VOLATILITY_BASELINE_ONLY")}, as_of_utc=AS_OF)

    def test_analyst_cannot_claim_official_or_probabilities(self):
        for forbidden, value in (("public_issuance_verified", True), ("official_action", "BUY"), ("probability", 0.9)):
            candidate = row()
            candidate[forbidden] = value
            with self.subTest(forbidden=forbidden), self.assertRaisesRegex(ValueError, "AUTHORITY"):
                validate_analysis_overlay({"H1_3D": candidate}, as_of_utc=AS_OF)

    def test_stale_and_future_analyst_input_rejected(self):
        a = row()
        a["source_observed_at_utc"] = "2026-11-05T14:00:00Z"
        with self.assertRaisesRegex(ValueError, "SOURCE_FUTURE_OR_STALE"):
            validate_analysis_overlay({"H1_3D": a}, as_of_utc=AS_OF)
        b = row()
        b["assessed_at_utc"] = "2026-11-08T15:14:00Z"
        with self.assertRaisesRegex(ValueError, "SOURCE_FUTURE_OR_STALE"):
            validate_analysis_overlay({"H1_3D": b}, as_of_utc=AS_OF)

    def test_invalid_bound_and_missing_bull_case_rejected(self):
        a = row()
        a["cases"]["base"] = {"low": 100000, "high": 1}
        with self.assertRaisesRegex(ValueError, "PRICE_BOUNDS_REVERSED"):
            validate_analysis_overlay({"H1_3D": a}, as_of_utc=AS_OF)
        b = row()
        del b["cases"]["bull"]
        with self.assertRaisesRegex(ValueError, "ALL_THREE"):
            validate_analysis_overlay({"H1_3D": b}, as_of_utc=AS_OF)

    def test_no_analysis_does_not_invent_prices(self):
        text = render_chat(ledger(), official(), official_pointer=pointer(), as_of_utc=AS_OF)
        self.assertNotIn("PRO ANALYSIS, base", text)
        self.assertIn("Ikke udstedt / ingen selvstændig analyse", text)
        self.assertIn("Official OK", text)

    def test_expired_official_cannot_produce_action_or_stale_direction(self):
        x = official()
        x["issued_at_utc"] = "2026-11-06T14:40:49Z"
        text = render_chat(ledger(), x, official_pointer=pointer(), as_of_utc=AS_OF, analyst={"H1_3D": row()})
        self.assertIn("Official DEGRADED/EXPIRED", text)
        self.assertNotIn("OFFICIAL MIXED", text)
        self.assertIn("PRO ANALYSIS, base", text)


    def test_explicit_qualitative_midrange_without_fabricated_prices(self):
        x = row()
        x.update(qualitative_only=True, direction="CAUTIOUS_DOWN")
        del x["cases"]
        text = render_chat(ledger(), official(), official_pointer=pointer(), as_of_utc=AS_OF,
                           analyst={"H8_14D": x})
        self.assertIn("| H8_14D | IKKE UDSTEDT | PRO ANALYSIS, retning CAUTIOUS_DOWN (ingen pris udstedt) |", text)
        self.assertIn("H8_14D: retning CAUTIOUS_DOWN; ingen prisestimat", text)
        self.assertIn("Retest possible", text)
        self.assertIn("**Officiel handling:** HOLD_WAIT", text)
        self.assertNotIn("73.500", text)

    def test_qualitative_longrange_preserves_method_and_authority_guards(self):
        x = row("CONDITIONAL_MACRO_CYCLE")
        x.update(qualitative_only=True, direction="UP", cases=None)
        text = render_chat(ledger(), official("DEGRADED"), official_pointer=pointer("DEGRADED"),
                           as_of_utc=AS_OF, analyst={"H1_3M": x})
        self.assertIn("PRO ANALYSIS, retning UP (ingen pris udstedt)", text)
        self.assertNotIn("**Officiel handling:** HOLD_WAIT", text)
        self.assertNotIn("OFFICIAL UP", text)
        self.assertNotIn("OFFICIAL MIXED", text)
        for field, value, reason in (("method", "VOLATILITY_BASELINE_ONLY", "LONG_RANGE_EXTRAPOLATION"),
                                     ("official_action", "BUY", "AUTHORITY"),
                                     ("probability", 0.9, "AUTHORITY"),
                                     ("assumptions", [], "ASSUMPTIONS_REQUIRED")):
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, reason):
                validate_analysis_overlay({"H1_3M": {**x, field: value}}, as_of_utc=AS_OF)

    def test_qualitative_mode_must_be_explicit_and_price_free(self):
        x = row()
        for flag in (1, "true", None):
            with self.subTest(flag=flag), self.assertRaisesRegex(ValueError, "QUALITATIVE_MODE_INVALID"):
                validate_analysis_overlay({"H8_14D": {**x, "qualitative_only": flag}}, as_of_utc=AS_OF)
        with self.assertRaisesRegex(ValueError, "QUALITATIVE_PRICE_CONFLICT"):
            validate_analysis_overlay({"H8_14D": {**x, "qualitative_only": True}}, as_of_utc=AS_OF)
        del x["cases"]
        with self.assertRaisesRegex(ValueError, "ALL_THREE"):
            validate_analysis_overlay({"H8_14D": x}, as_of_utc=AS_OF)

    def test_no_edge_unavailable_and_not_issued_are_distinct(self):
        x = official()
        x["horizons"]["NEXT_2_3W"]["expected_direction"] = "NO_EDGE"
        x["horizons"]["NEXT_5_7D"]["expected_direction"] = "UNAVAILABLE"
        text = render_chat(ledger(), x, official_pointer=pointer(), as_of_utc=AS_OF)
        self.assertIn("| H2_3W | OFFICIAL NO_EDGE |", text)
        self.assertIn("| H5_7D | OFFICIAL UNAVAILABLE |", text)
        self.assertIn("| H8_14D | IKKE UDSTEDT |", text)
        self.assertIn("| H2_3W | OFFICIAL NO_EDGE | WAIT |", text)

    def test_numeric_overlay_direction_does_not_replace_official_signal(self):
        x = row()
        x["direction"] = "UP"
        y = official()
        y["horizons"]["NEXT_1_3D"]["expected_direction"] = "DOWN"
        text = render_chat(ledger(), y, official_pointer=pointer(), as_of_utc=AS_OF,
                           analyst={"H1_3D": x})
        self.assertIn("| H1_3D | OFFICIAL DOWN | PRO ANALYSIS, base 73.500–78.500 USD; retning UP |", text)
        self.assertIn("| H1_3D | OFFICIAL DOWN | WAIT |", text)
        self.assertIn("**Officiel handling:** HOLD_WAIT", text)

    def test_stale_official_is_not_an_unissued_forecast(self):
        text = render_chat(ledger(), official(), official_pointer=pointer(),
                           as_of_utc="2026-11-07T18:00:00Z")
        self.assertIn("| H1_3D | OFFICIAL KILDE UTILGÆNGELIG / FORÆLDET |", text)
        self.assertIn("| H8_14D | IKKE UDSTEDT |", text)
        self.assertNotIn("OFFICIAL MIXED", text)
        self.assertNotIn("**Officiel handling:** HOLD_WAIT", text)


    def test_qualitative_three_cases_render_without_price_or_action_authority(self):
        x = row("CONDITIONAL_MACRO_CYCLE")
        x.update(qualitative_only=True, cases=None, direction="NO_EDGE",
                 qualitative_cases={"base": "Retest then stabilization",
                                    "bull": "Broad recovery confirms",
                                    "bear": "Contraction persists"})
        result = validate_analysis_overlay({"H21_30D": x}, as_of_utc=AS_OF)
        self.assertEqual(result["H21_30D"]["qualitative_cases"], x["qualitative_cases"])
        text = render_chat(ledger(), official(), official_pointer=pointer(),
                           as_of_utc=AS_OF, analyst={"H21_30D": x})
        self.assertIn("base: Retest then stabilization", text)
        self.assertIn("bull: Broad recovery confirms", text)
        self.assertIn("bear: Contraction persists", text)
        self.assertIn("ingen prisestimat", text)
        self.assertIn("**Officiel handling:** HOLD_WAIT", text)
        self.assertNotIn("73.500", text)

    def test_qualitative_case_contract_rejects_partial_or_structured_authority(self):
        x = row()
        x.update(qualitative_only=True, cases=None)
        cases = {"base": "Stabilization", "bull": "Recovery", "bear": "Contraction"}
        for invalid in ({"base": "Stabilization"}, {**cases, "bear": " "},
                        {**cases, "bull": {"probability": 0.9}},
                        {**cases, "extra": "Unqualified"}):
            with self.subTest(invalid=invalid), self.assertRaisesRegex(ValueError, "QUALITATIVE_CASES_INVALID"):
                validate_analysis_overlay({"H8_14D": {**x, "qualitative_cases": invalid}}, as_of_utc=AS_OF)
        with self.assertRaisesRegex(ValueError, "QUALITATIVE_CASES_REQUIRE_QUALITATIVE_MODE"):
            validate_analysis_overlay({"H8_14D": {**row(), "qualitative_cases": cases}}, as_of_utc=AS_OF)

    def test_tactical_table_includes_longer_analyst_direction_without_new_action(self):
        x = row()
        x.update(qualitative_only=True, cases=None, direction="CAUTIOUS_DOWN")
        text = render_chat(ledger(), official(), official_pointer=pointer(),
                           as_of_utc=AS_OF, analyst={"H8_14D": x})
        tactical = text.split("## Mit taktiske Kompas")[1].split("## Aktivklasser")[0]
        self.assertIn("| H8_14D | IKKE UDSTEDT; PRO ANALYSIS CAUTIOUS_DOWN | Ingen ny officiel handling |", tactical)
        self.assertIn("| H15_21D | IKKE UDSTEDT | Ingen ny officiel handling |", tactical)
        self.assertIn("| H21_30D | IKKE UDSTEDT | Ingen ny officiel handling |", tactical)

    def test_strategic_anchor_real_archive_readback_without_analyst_relabel(self):
        import json
        from pathlib import Path
        root = Path(__file__).resolve().parents[2]
        path = "04_MARKET_LEARNING/handlekompas/strategic/anchors/2026/12/07/SC-20261207-e6469007c24d.json"
        anchor = json.loads((root / path).read_text(encoding="utf-8"))
        p = {"contract": "STRATEGIC_COMPASS_LATEST_POINTER_v1",
             "anchor_path": path, "anchor_id": anchor["anchor_id"],
             "anchor_sha256": anchor["anchor_sha256"],
             "issued_at_utc": anchor["issued_at_utc"],
             "source_fingerprint": anchor["source_fingerprint"],
             "source_binding_status": "VERIFIED",
             "cn_expected_package_sha256": anchor["source_bindings"]["cycle_navigator"]["expected_package_sha256"],
             "strategic_21_30d_direction": "NO_EDGE",
             "cycle_4_8w_direction": "UNAVAILABLE"}
        text = render_chat(ledger(), official(), as_of_utc="2026-12-09T12:21:00Z",
                           strategic_anchor=anchor, strategic_pointer=p)
        self.assertIn("STRATEGIC CONTEXT NO_EDGE", text)
        self.assertIn("STRATEGIC CONTEXT UNAVAILABLE", text)
        self.assertIn("base: No proven edge.", text)
        self.assertIn("bull: Broad recovery confirms.", text)
        self.assertIn("bear: Contraction persists.", text)
        self.assertIn(anchor["issued_at_utc"], text)
        self.assertIn(anchor["anchor_id"], text)
        self.assertNotIn("PRO ANALYSIS, retning", text)
        self.assertNotIn("50%", text)
        self.assertNotIn("**Officiel handling:** HOLD_WAIT", text)
        self.assertIn("| H8_14D | IKKE UDSTEDT |", text)
        # Direction and BTC direction are distinct source fields. Present the pointer-bound one.
        divergent = {**anchor, "strategic_21_30d": {**anchor["strategic_21_30d"], "btc_direction": "UP"}}
        bound = render_chat(ledger(), official(), as_of_utc="2026-12-09T12:21:00Z",
                            strategic_anchor=divergent, strategic_pointer=p)
        self.assertIn("H21_30D: NO_EDGE", bound)
        self.assertNotIn("H21_30D: UP", bound)
        for bad in ({**p, "anchor_sha256": "0"*64},
                    {**p, "source_fingerprint": "0"*64},
                    {**p, "cn_expected_package_sha256": "0"*64},
                    {**p, "source_binding_status": "UNAVAILABLE"}):
            with self.subTest(bad=bad):
                rejected = render_chat(ledger(), official(), as_of_utc="2026-12-09T12:21:00Z",
                                       strategic_anchor=anchor, strategic_pointer=bad)
                self.assertNotIn("Broad recovery confirms.", rejected)
                self.assertIn("Strategisk kilde kunne ikke verificeres", rejected)
        for clock in ("2026-12-07T09:30:00Z", "2026-12-16T12:00:00Z"):
            rejected = render_chat(ledger(), official(), as_of_utc=clock,
                                   strategic_anchor=anchor, strategic_pointer=p)
            self.assertNotIn("Broad recovery confirms.", rejected)

    def test_existing_trigger_reads_one_pinned_source_chain(self):
        import hashlib
        import json
        from pathlib import Path
        from scripts.data_ping.truth_integrity import GitHubObject, canonical_json
        from scripts.learning.kompas_pro_chat_presentation_v1 import render_from_canonical_main

        root = Path(__file__).resolve().parents[2]
        scope = "04_MARKET_LEARNING/handlekompas/"
        anchor_path = scope + "strategic/anchors/2026/12/07/SC-20261207-e6469007c24d.json"
        official_path = scope + "official/daily/2026/12/09/CMP-20261209-be3b87525449.json"
        anchor = json.loads((root / anchor_path).read_bytes())
        official_raw = (root / official_path).read_bytes()
        o = json.loads(official_raw)
        cn = anchor["source_bindings"]["cycle_navigator"]
        # Reconstruct the two moving pointers from immutable archive items;
        # CI must not depend on which day or week main is currently serving.
        pinned_pointers = {
            scope + "strategic/LATEST_STRATEGIC_COMPASS.json": {
                "contract": "STRATEGIC_COMPASS_LATEST_POINTER_v1", "anchor_path": anchor_path,
                **{k: anchor[k] for k in ("anchor_id", "anchor_sha256", "source_fingerprint",
                                          "issued_at_utc", "source_binding_status")},
                "strategic_21_30d_direction": anchor["strategic_21_30d"]["direction"],
                "cycle_4_8w_direction": anchor["cycle_4_8w"]["direction"],
                "cn_expected_package_sha256": cn["expected_package_sha256"],
            },
            scope + "official/LATEST_COMPASS.json": {
                "contract": "OFFICIAL_DAILY_COMPASS_LATEST_POINTER_v1", "compass_path": official_path,
                **{k: o[k] for k in ("compass_id", "compass_sha256", "issued_at_utc", "data_status")},
                "compass_content_sha256": hashlib.sha256(official_raw).hexdigest(),
                "source_packet_sha256": o["source_bindings"]["auto_market_state"]["packet_sha256"],
            },
        }
        # Do not let future LATEST updates change the immutable test week.
        cn_pointer = cn["path"].replace("MACHINE_PACKAGE", "DELIVERY_POINTER")
        pinned_pointers["05_CYCLE_NAVIGATOR/LATEST_CYCLE_NAVIGATOR_POINTER.json"] = json.loads(
            (root / cn_pointer).read_bytes())
        sha = "a" * 40
        for edit in (None, cn["path"], anchor_path, official_path):
            calls, resolutions = [], []
            def resolve():
                resolutions.append(sha)
                return sha
            def read_pinned(path, ref):
                calls.append(ref)
                payload = canonical_json(pinned_pointers[path]) if path in pinned_pointers else (root / path).read_bytes()
                if path == edit and path == cn["path"]:
                    payload += b" "
                blob = hashlib.sha1(f"blob {len(payload)}\0".encode() + payload, usedforsecurity=False).hexdigest()
                if path == edit and path != cn["path"]:
                    blob = "f"*40  # right format, wrong bytes; canonical JSON still valid
                return GitHubObject(path, ref, payload, blob)
            with self.subTest(changed_path=edit):
                text, receipt = render_from_canonical_main("Kompas!", resolve_main=resolve, read_object=read_pinned,
                                                          as_of_utc="2026-12-09T06:18:33Z")
                self.assertEqual(resolutions, [sha])
                self.assertEqual(set(calls), {sha})
                if edit is None:
                    self.assertEqual(len(calls), 12)
                    self.assertEqual(receipt["source_package_status"], "DEGRADED")
                    self.assertEqual(receipt["weekly_range_status"], "CURRENT_FROZEN_WEEK")
                    self.assertIn("44.680,35–47.072,13 USDT", text)
                    self.assertIn("1.372,52–1.457,32 USDT", text)
                self.assertEqual(receipt["official_status"], "FAILED_BINDING" if edit == official_path else "BOUND_CURRENT")
                self.assertEqual("H21_30D: NO_EDGE" in text, edit not in (cn["path"], anchor_path))

        with self.assertRaisesRegex(ValueError, "KOMPAS_PRO_ROUTE_REQUIRED"):
            render_from_canonical_main("Handlekompas", resolve_main=lambda: sha, read_object=read_pinned,
                                       as_of_utc="2026-12-09T06:18:33Z")


    def test_existing_cn_ranges_remain_independent_with_temporal_and_custody_controls(self):
        import hashlib
        import json
        from pathlib import Path
        from scripts.data_ping.truth_integrity import GitHubObject, canonical_json
        from scripts.learning.kompas_pro_chat_presentation_v1 import render_from_canonical_main

        root = Path(__file__).resolve().parents[2]
        prefix = "05_CYCLE_NAVIGATOR/weekly/2026/W50"
        latest = "05_CYCLE_NAVIGATOR/LATEST_CYCLE_NAVIGATOR_POINTER.json"
        pointer = f"{prefix}/CYCLE_NAVIGATOR_DELIVERY_POINTER.json"
        freeze = f"{prefix}/CYCLE_NAVIGATOR_FORECAST_FREEZE.json"
        receipt = f"{prefix}/CYCLE_NAVIGATOR_SITE_PUBLIC_FREEZE_RECEIPT.json"
        sha = "a" * 40
        cases = (
            ("2026-12-09T14:15:23Z", None, "CURRENT_FROZEN_WEEK"),
            ("2026-12-07T10:31:00Z", None, "UNAVAILABLE"),
            ("2026-12-14T00:00:00Z", None, "HISTORICAL_FROZEN_WEEK"),
            ("2026-12-09T14:15:23Z", latest, "UNAVAILABLE"),
            ("2026-12-09T14:15:23Z", freeze, "UNAVAILABLE"),
            ("2026-12-09T14:15:23Z", receipt, "UNAVAILABLE"),
        )
        for at, corrupt, expected in cases:
            with self.subTest(at=at, corrupt=corrupt):
                reads = []
                def read(path, ref):
                    reads.append(path)
                    # Only the CN lane is available here; the other two must fail closed.
                    if path not in (latest, pointer, freeze, receipt) and not path.startswith("07_PROMPTS_AND_AGENTS/action_compass/"):
                        raise FileNotFoundError(path)
                    b = (root / (pointer if path == latest else path)).read_bytes()
                    if corrupt == path:
                        value = json.loads(b)
                        if path == latest:
                            value["public_issue_number"] += 1
                        elif path == freeze:
                            value["daily_price_path"]["BTC"]["points"][0]["high"] += 1
                        else:
                            value["daily_product_acceptance"]["no_backward_reconstruction"] = False
                        b = canonical_json(value)
                    blob = hashlib.sha1(f"blob {len(b)}\0".encode()+b, usedforsecurity=False).hexdigest()
                    return GitHubObject(path, ref, b, blob)
                chat, result = render_from_canonical_main("Kompas", resolve_main=lambda: sha,
                                                          read_object=read, as_of_utc=at)
                self.assertEqual(len(reads), len(set(reads)))
                self.assertEqual(result["weekly_range_status"], expected)
                self.assertEqual(result["official_status"], "FAILED_BINDING")
                self.assertEqual(result["strategic_status"], "FAILED_BINDING")
                self.assertIn("OFFICIEL HANDLING IKKE TILGÆNGELIG", chat)
                has_range = expected != "UNAVAILABLE"
                self.assertEqual("44.680,35–47.072,13 USDT" in chat, has_range)
                self.assertEqual("Historisk uge" in chat, expected == "HISTORICAL_FROZEN_WEEK")
                if has_range:
                    self.assertEqual(sum("| " + date + "/12 |" in chat for date in ("07", "08", "09", "10", "11", "12", "13")), 7)
                    self.assertIn("Ikke sandsynligheder eller ny prognose", chat)


    def test_existing_cn_range_outcomes_use_complete_pinned_utc_days(self):
        import hashlib
        from datetime import datetime, timedelta, timezone
        from pathlib import Path
        from scripts.data_ping.truth_integrity import GitHubObject
        from scripts.learning.kompas_pro_chat_presentation_v1 import render_from_canonical_main

        # Test-only capture rows, never evidence of production market prices.
        root = Path(__file__).resolve().parents[2]
        prefix = "05_CYCLE_NAVIGATOR/weekly/2026/W50"
        latest = "05_CYCLE_NAVIGATOR/LATEST_CYCLE_NAVIGATOR_POINTER.json"
        pointer = f"{prefix}/CYCLE_NAVIGATOR_DELIVERY_POINTER.json"
        tape = "03_DAILY_CAPTURE_LOGS/hourly/2026/12/"
        at = "2026-12-09T14:30:00Z"
        cases = ((None, "2026-12-09T14:20:00Z", 4), (None, None, 0),
                 (None, "2026-12-09T14:31:00Z", 0),
                 ("late_window", "2026-12-09T14:20:00Z", 2),
                 ("partial", "2026-12-09T14:20:00Z", 2),
                 ("duplicate", "2026-12-09T14:20:00Z", 2),
                 ("bad_hash", "2026-12-09T14:20:00Z", 2),
                 ("wrong_commit", "2026-12-09T14:20:00Z", 2))
        for mode, known, count in cases:
            with self.subTest(mode=mode, known=known):
                reads = []
                def read(path, ref):
                    reads.append(path)
                    origin = ref
                    if path.startswith(tape):
                        label = path.rsplit("/", 1)[-1].removesuffix(".csv")
                        start = datetime.fromisoformat(label).replace(tzinfo=timezone.utc)
                        rows = ["timestamp_utc,source_window_end_utc,spot_status,btc_low,btc_high,btc_close,eth_low,eth_high,eth_close"]
                        def iso(dt):
                            return dt.isoformat().replace("+00:00", "Z")
                        last = (start + timedelta(days=1))  # capture batches can span several bars
                        is_first = label.endswith("-07")
                        if is_first and mode == "late_window":
                            last = datetime(2026, 12, 9, 14, 21, tzinfo=timezone.utc)
                        for hour in range(23 if is_first and mode == "partial" else 24):
                            rows.append(f"{iso(start+timedelta(hours=hour))},{iso(last)},PASS,47000,48000,47428.06,1400,1450,1442.96")
                        if is_first and mode == "duplicate":
                            rows.append(rows[-1])
                        b = ("\n".join(rows)+"\n").encode()
                        if is_first and mode == "wrong_commit":
                            origin = "e"*40
                    else:
                        b = (root / (pointer if path == latest else path)).read_bytes()
                    blob = hashlib.sha1(f"blob {len(b)}\0".encode()+b, usedforsecurity=False).hexdigest()
                    if path == tape+"2026-12-07.csv" and mode == "bad_hash":
                        blob = "f"*40
                    return GitHubObject(path, origin, b, blob)

                chat, result = render_from_canonical_main("Kompas", resolve_main=lambda: "a"*40, read_object=read,
                                                          as_of_utc=at, snapshot_observed_at_utc=known)
                self.assertEqual(result["weekly_outcome_count"], count)
                self.assertEqual(result["weekly_range_status"], "CURRENT_FROZEN_WEEK")
                self.assertIn("Afventer døgnluk", chat)
                self.assertNotIn(tape+"2026-12-09.csv", reads)
                self.assertEqual([p for p in reads if p.startswith(tape)],
                                 [tape+"2026-12-07.csv", tape+"2026-12-08.csv"] if count else [])
                self.assertEqual("47.428,06 USDT (over)" in chat, bool(count))
                self.assertEqual("1.442,96 USDT (i interval)" in chat, bool(count))



class KompasWeekContinuityLabelTest(unittest.TestCase):
    def test_verified_frozen_week_identifies_continuity_fallback(self):
        import hashlib
        import json
        from datetime import datetime
        from pathlib import Path
        from scripts.learning.kompas_pro_chat_presentation_v1 import _render_original_weekly_ranges

        root = Path(__file__).resolve().parents[2]
        prefix = "05_CYCLE_NAVIGATOR/weekly/2026/W51"
        delivery = f"{prefix}/CYCLE_NAVIGATOR_DELIVERY_POINTER.json"
        latest = "05_CYCLE_NAVIGATOR/LATEST_CYCLE_NAVIGATOR_POINTER.json"
        cases = (
            ("DEGRADED", ["CONTINUITY_FALLBACK", "COVERAGE_LIMITATION"], "2026-12-17T14:26:31+00:00", True, True),
            ("DEGRADED", ["CONTINUITY_FALLBACK"], "2026-12-21T00:00:00+00:00", True, False),
            ("DEGRADED", ["COVERAGE_LIMITATION"], "2026-12-17T14:26:31+00:00", False, True),
            ("DEGRADED", "CONTINUITY_FALLBACK", "2026-12-17T14:26:31+00:00", False, True),
            ("OK", ["CONTINUITY_FALLBACK"], "2026-12-17T14:26:31+00:00", False, False),
        )
        for status, reasons, observed, fallback, limited in cases:
            with self.subTest(status=status, reasons=reasons, observed=observed):
                def read(path, canonical_bytes=True):
                    raw = (root / (delivery if path == latest else path)).read_bytes()
                    data = json.loads(raw)
                    if path in (latest, delivery):
                        # Immutable W51 freeze/receipt; only pointer variants are synthetic.
                        data.update(status=status, status_reason_codes=reasons)
                    return data, hashlib.sha256(raw).hexdigest()

                rendered, lane, _ = _render_original_weekly_ranges(read, datetime.fromisoformat(observed))
                header = next(line for line in rendered.splitlines() if "2026-W51" in line)
                self.assertEqual("kontinuitetsfallback" in header, fallback)
                self.assertEqual("begrænset kildedækning" in header, limited)
                self.assertEqual(lane, "HISTORICAL_FROZEN_WEEK" if observed.startswith("2026-12-21") else "CURRENT_FROZEN_WEEK")
                self.assertIn("Ikke sandsynligheder eller ny prognose.", rendered)

if __name__ == "__main__":
    unittest.main()

"""Offline unit and git integration tests. No network or operational writes."""

import datetime as dt
import json
import os
import subprocess
import tempfile
import unittest
from contextlib import chdir
from pathlib import Path
from unittest.mock import patch

from research.pullback_forensics import daily_shadow as s
from scripts.learning import compass_rolling_14d_audit as rolling

AT = s.utc("2026-12-19T23:27:00Z")
H = s.H
CLOSE = AT.replace(minute=0) - H
KEY = int((CLOSE - H).timestamp() * 1000)
BAR = [40, 51, 35, 44]
TAPES = {a: {str(KEY): BAR} for a in s.CN.ASSETS}
PASSIVE = {
    "contract": s.CONTRACT,
    "promotion": False,
    "trading": False,
    "status": "RESEARCH_ONLY",
}


def candles():
    return {
        CLOSE - i * H: {
            "btc": 100 + i,
            "eth": 120 + i,
            "source_window_end_utc": s.iso(CLOSE - i * H),
        }
        for i in range(-1, 721)
    }


class Provider(unittest.TestCase):
    def test_per_request_clock_is_bound_to_the_actual_response(self):
        from unittest.mock import MagicMock

        opener = MagicMock()
        response = opener.open.return_value.__enter__.return_value
        response.status = 200
        data = {"data": [[KEY, *BAR]], "continuation": None}
        raw = json.dumps({"result": data}).encode()
        response.read.return_value = raw
        reads = {}
        with patch.object(s.urllib.request, "build_opener", return_value=opener):
            for asset in s.CN.ASSETS:
                self.assertEqual(s.tape(asset, AT, reads), TAPES[asset])
        self.assertEqual(opener.open.call_count, 2)
        for asset in s.CN.ASSETS:
            receipt = reads[asset]
            self.assertLessEqual(s.utc(receipt["request_started_utc"]), s.utc(receipt["body_read_utc"]))
            self.assertEqual(receipt["sha256"], s.LIVE.K.sha256_bytes(raw))
        self.assertLessEqual(s.utc(reads["BTC"]["body_read_utc"]), s.utc(reads["ETH"]["request_started_utc"]))

    def test_strict_closed_bars(self):
        row = [KEY, *BAR]
        result = {"data": [row], "continuation": None}
        with patch.object(s, "endpoint", return_value={"result": result}):
            self.assertEqual(s.tape("BTC", AT), TAPES["BTC"])
            for rows in (
                [row, row],
                [[KEY + 1, *BAR]],
                [[KEY + 3600000, *BAR]],
                [[KEY, 1, 1, 2, 2]],
                [[KEY, 1, 2, 1, True]],
                [],
            ):
                result["data"] = rows
                with self.assertRaises(ValueError):
                    s.tape("BTC", AT)
            result.update(data=[row], continuation=1)
            with self.assertRaises(ValueError):
                s.tape("BTC", AT)

    def test_causal_market_and_source_gap(self):
        market = candles()
        actual = s.inputs(AT, "BTC", market, TAPES)
        self.assertEqual((actual["P0"], actual["DVOL"]), (100, 0.44))
        self.assertGreater(actual["RV30"], 0)
        market[CLOSE - H]["source_window_end_utc"] = s.iso(AT + H)
        later = s.inputs(AT, "BTC", market, {"BTC": {}})
        self.assertIsNone(later["RV7h"])
        self.assertIsNone(later["DVOL"])
        self.assertEqual(later["RV30"], actual["RV30"])

    def test_redact(self):
        def failure():
            raise OSError("sensitive source detail")

        self.assertEqual(
            s.guarded(failure), {"status": "UNKNOWN", "error_class": "OSError"}
        )


class Commitments(unittest.TestCase):
    def test_strict_issuance_and_age(self):
        record = (AT, AT + H, {"BTC": {"DVOL": 0.7}}, "id")
        for t in (AT, AT + H, CLOSE + 31 * H):
            self.assertFalse(s.available([record], t, "BTC"))
        self.assertEqual(s.available([record], CLOSE + 30 * H, "BTC"), {"DVOL": 0.7})
        self.assertEqual(
            s.available(
                [(AT + 2 * H, AT + 3 * H, {"BTC": {}}, "later"), record],
                AT + 4 * H,
                "BTC",
            ),
            {},
        )

    def test_real_main_introduction_then_change_restore_rejected(self):
        market = candles()
        doc = {
            "scope": "rolling14",
            "contract": rolling.CONTRACT,
            "generated_at_utc": s.iso(AT),
            s.FIELD: {
                **PASSIVE,
                "fingerprints": {
                    a: s.fingerprints(AT, a, s.inputs(AT, a, market, TAPES))
                    for a in s.CN.ASSETS
                },
            },
        }
        with tempfile.TemporaryDirectory() as work, chdir(work):

            def git(*args):
                subprocess.run(
                    [
                        "git",
                        "-c",
                        "user.name=Fixture",
                        "-c",
                        "user.email=fixture@example.invalid",
                        *args,
                    ],
                    env={
                        "PATH": os.environ["PATH"],
                        "GIT_COMMITTER_DATE": s.iso(AT + H),
                        "GIT_AUTHOR_DATE": s.iso(AT + H),
                        "GIT_CONFIG_NOSYSTEM": "1",
                    },
                    check=True,
                    capture_output=True,
                )

            git("init", "-b", "main")
            path = s.daily_path(AT.astimezone(s.LOCAL).date())
            self.assertEqual(path.name, "2026-12-20_ROLLING14.json")
            path.parent.mkdir(parents=True)
            original = json.dumps(doc)
            path.write_text(original)
            git("add", str(path))
            git("commit", "-m", "introduce")
            records, census = s.history(AT + s.DAY, market, TAPES)
            self.assertEqual(census, {"verified_reports": 1, "no_report": 30})
            self.assertEqual(s.available(records, AT + H * 2, "BTC")["DVOL"], 0.44)
            altered = {"BTC": {str(KEY): [40, 51, 35, 45]}, "ETH": TAPES["ETH"]}
            records, census = s.history(AT + s.DAY, market, altered)
            self.assertEqual(census["DVOL_changed"], 1)
            self.assertIsNone(s.available(records, AT + 2 * H, "BTC")["DVOL"])
            self.assertEqual(s.available(records, AT + 2 * H, "ETH")["DVOL"], 0.44)
            path.write_text(original + " ")
            self.assertEqual(
                s.history(AT + s.DAY, market, TAPES)[1]["rejected_report"], 1
            )
            git("commit", "-am", "edit")
            path.write_text(original)
            git("commit", "-am", "restore")
            self.assertEqual(
                s.history(AT + s.DAY, market, TAPES)[1]["rejected_report"], 1
            )


class Metrics(unittest.TestCase):
    def test_pairing_equal_weight_and_return_inside(self):
        rows = []
        for i in range(5):
            s.observe(
                rows,
                "BTC",
                AT,
                AT + (24 if i == 4 else 12) * H,
                95,
                105,
                100,
                100,
                94 if i != 4 else 96,
                104,
                100,
                0.5,
                dict.fromkeys(s.MODELS, 0.5),
                0.1,
            )
        s.observe(
            rows,
            "ETH",
            AT,
            AT + 12 * H,
            95,
            105,
            100,
            100,
            96,
            104,
            100,
            0.5,
            {"RV30": 0.3, "RV7h": 0.4},
            0.1,
        )
        panel = s.summarize(rows, {})
        self.assertEqual(len(panel["paired_target_keys"]), 2)
        self.assertEqual(panel["all"]["paired"]["rows"], 5)
        self.assertEqual(panel["all"]["price_only"]["rows"], 6)
        self.assertEqual(panel["all"]["paired"]["means"]["original"]["returned"], 0.5)
        self.assertEqual(panel["by_hours_up_to"]["12"]["paired"]["rows"], 4)
        self.assertEqual(panel["by_asset"]["ETH"]["paired"]["means"], None)

    def test_native_loss_drift_refused(self):
        with self.assertRaises(ValueError):
            s.observe(
                [],
                "BTC",
                AT,
                AT + 24 * H,
                95,
                105,
                100,
                100,
                94,
                104,
                100,
                0.5,
                {},
                0.01,
            )

    def test_radar_common_rows_and_no_future_vintage(self):
        f = {
            "compass_id": "x",
            "market_reference": {
                "observation_open_utc": s.iso(CLOSE),
                "btc_usdt": 100,
                "eth_usdt": 120,
            },
            "contract": "OFFICIAL_DAILY_COMPASS_v1",
            "data_status": "OK",
            "protection_tracker": {
                "contract": "COMPASS_PROTECTION_TRACKER_v1",
                "pullback_risk_state": "HIGH",
                "data_quality": "OK",
            },
        }
        evidence = (
            [{"data": f, "issued": AT, "path": "x", "sha256": "0" * 64}],
            {"excluded": {"OUTSIDE_14D_ISSUANCE_WINDOW": 1}},
        )
        future = {
            "maturity": "MATURED_EXPOST_ONLY",
            "hit_within_window": True,
            "lead_hours": 3.0,
        }
        with (
            patch.object(rolling, "parse_freezes", return_value=evidence),
            patch.object(s.RADAR, "evaluate_path", return_value=future),
        ):
            for commit, n in ((AT, 0), (AT - H, 1)):
                prior = (AT - 2 * H, commit, {"BTC": {"DVOL": 0.2, "RV30": 0.3}}, "x")
                panel = s.radar(AT + s.DAY, candles(), [prior])["12h"]["controls"]
                self.assertEqual(panel["paired_review"]["hits"], n)
                self.assertEqual(panel["paired_review_dvol_above_rv30"]["missed"], n)
                self.assertEqual(panel["paired_price"]["n"], n)


class DailyGate(unittest.TestCase):
    def test_only_existing_native_daily_writer(self):
        root = Path(rolling.__file__).resolve().parents[2]
        now = dt.datetime.now(dt.UTC)
        output = root / s.daily_path(now.astimezone(s.LOCAL).date())
        env = {
            "GITHUB_REF": "refs/heads/main",
            "GITHUB_WORKFLOW": "Official Compass Outcomes",
            "GITHUB_EVENT_NAME": "schedule",
            "GITHUB_ACTIONS": "true",
            "GITHUB_REPOSITORY": "Donh91/Investering-Framework-Archive-v1",
            "GITHUB_TOKEN": "excluded",
        }
        with (
            patch.dict(os.environ, env),
            patch.object(rolling.subprocess, "run") as run,
        ):
            for field in env.keys() - {"GITHUB_TOKEN"}:
                with patch.dict(os.environ, {field: "different"}):
                    self.assertIsNone(
                        rolling.daily_supplement(root, output, now, "rolling14")
                    )
            self.assertIsNone(rolling.daily_supplement(root, output, now, "all"))
            self.assertIsNone(
                rolling.daily_supplement(root, output.parent, now, "rolling14")
            )
            self.assertIsNone(
                rolling.daily_supplement(root, output, now - H, "rolling14")
            )
            run.assert_not_called()
            run.return_value.stdout = json.dumps(PASSIVE)
            self.assertEqual(
                rolling.daily_supplement(root, output, now, "rolling14"), PASSIVE
            )
            self.assertNotIn("GITHUB_TOKEN", run.call_args.kwargs["env"])
            for bad in (
                {"trading": True},
                {"promotion": True},
                {"extra": "z" * 100001},
            ):
                run.return_value.stdout = json.dumps({**PASSIVE, **bad})
                self.assertEqual(
                    rolling.daily_supplement(root, output, now, "rolling14")["status"],
                    "UNKNOWN_OBSERVER_UNAVAILABLE",
                )
            run.side_effect = subprocess.TimeoutExpired("observer", 75)
            self.assertEqual(
                rolling.daily_supplement(root, output, now, "rolling14")["status"],
                "UNKNOWN_OBSERVER_UNAVAILABLE",
            )


class Archive(unittest.TestCase):
    def test_suspended_or_duplicated_registration_cannot_observe(self):
        path = Path(rolling.__file__).resolve().parents[2] / s.LIVE.REGISTRY
        text = path.read_text(encoding="utf-8")
        s.registration(text + "\n## New entry\nIndependent question")
        for changed in (
            text.replace("PASSIVE_DESCRIPTIVE_ONLY", "SUSPENDED"),
            text * 2,
        ):
            with self.assertRaises(ValueError):
                s.registration(changed)

    def test_rebound_census_includes_empty_hours_and_pending_outcomes(self):
        from scripts.research import rebound_quality_shadow as rqs
        from tests.research.test_rebound_quality_shadow import fixture

        with patch.object(rqs, "read_public_owner", return_value=[]):
            empty = s.rebound(AT)
            self.assertEqual(sum(empty["excluded"].values()), 168)
            self.assertEqual(empty["eligible"], 0)
        with patch.object(rqs, "read_public_owner", return_value=fixture()):
            panel = s.rebound(s.utc("2026-10-30T16:00:00Z"))
            self.assertEqual(panel["eligible"], 1)
            self.assertEqual(panel["candidate_hours"], 1)
            for group in panel["overlapping_groupings"].values():
                self.assertEqual(group["episodes"], 1)
                self.assertEqual(group["follow_up"]["6h"], {"PENDING_NOT_MATURE": 1})


class SkewCoverage(unittest.TestCase):
    def setUp(self):
        from scripts.daily_capture import pullback_forensics_collector as pilot

        self.pilot = pilot
        self.t0 = s.utc("2026-12-01T08:00:00Z")
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        base = Path(root.name)
        patched = patch.object(s, "ROOT", base)
        patched.start()
        self.addCleanup(patched.stop)
        self.folder = base / "03_DAILY_CAPTURE_LOGS/pullback_forensics"
        self.run = self.folder / "runs/2026/12/01/pfr-100-1/PULLBACK_FORENSICS.json"
        self.run.parent.mkdir(parents=True)
        self.doc = {
            "authority": pilot.AUTHORITY,
            "contract": "PULLBACK_FORENSICS_PASSIVE_CAPTURE_v1",
            "run_id": "pfr-100-1",
            "observed_at_utc": s.iso(self.t0),
            "lane2b_moneyness_skew": {},
        }
        for a in s.CN.ASSETS:
            self.doc["lane2b_moneyness_skew"][a] = {
                "status": "PASS",
                "method": "MONEYNESS_BUCKET_SKEW_NOT_25_DELTA",
                "source_receipts": {
                    k: {
                        "retrieved_at_utc": s.iso(self.t0 + dt.timedelta(seconds=1)),
                        "url": pilot.DERIBIT + "/public/" + suffix,
                        "http_status": 200,
                        "payload_sha256": "a" * 64,
                        "payload_bytes": 100,
                    }
                    for k, suffix in {
                        "summary": f"get_book_summary_by_currency?currency={a}&kind=option",
                        "instruments": f"get_instruments?currency={a}&kind=option&expired=false",
                    }.items()
                },
                "expiries_1_to_60d": [self.leg(a, d) for d in (8, 6, 30)],
            }
        self.btc = self.doc["lane2b_moneyness_skew"]["BTC"]

    def leg(self, a, d):
        return {
            "expiration_timestamp_utc": s.iso(self.t0 + d * s.DAY),
            "days_to_expiry": d,
            "put_90m_instrument": f"{a}-{1 + d}DEC26-900-P",
            "call_110m_instrument": f"{a}-{1 + d}DEC26-1100-C",
            "put_90m_actual_moneyness": 0.88,
            "call_110m_actual_moneyness": 1.12,
            "put_90m_mark_iv": 58.2,
            "call_110m_mark_iv": 53,
            "moneyness_skew_points": 5.2,
        }

    def project(self, age=H, write=True):
        p = self.pilot
        doc = dict(self.doc, payload_sha256=p.sha256_bytes(p.canonical_bytes(self.doc)))
        raw = p.canonical_bytes(doc) + b"\n"
        (self.folder / "LATEST.json").write_bytes(raw)
        if write:
            self.run.write_bytes(raw)
        return s.guarded(s.skew_health, self.t0 + age)

    def test_calendar_tie_inclusive_boundaries_and_no_reselection(self):
        out = self.project(s.DAY)
        self.assertEqual(out["status"], "COVERAGE_ONLY")
        self.assertTrue(out["common_expiry_coverage"]["7d"])
        self.assertTrue(out["common_expiry_coverage"]["30d"])
        self.assertEqual(out["nearest"]["BTC"]["7d"]["offset_hours"], -24)
        self.btc["expiries_1_to_60d"][1]["put_90m_actual_moneyness"] = 0.879999
        self.assertFalse(self.project()["common_expiry_coverage"]["7d"])

    def test_mismatched_dates_and_missing_tenor(self):
        self.btc["expiries_1_to_60d"] = [self.leg("BTC", 8)]
        out = self.project()
        self.assertTrue(out["nearest"]["BTC"]["7d"]["within_window"])
        self.assertFalse(out["common_expiry_coverage"]["7d"])
        self.assertFalse(out["common_expiry_coverage"]["30d"])
        self.assertFalse(out["nearest"]["BTC"]["30d"]["within_window"])

    def test_degraded_capture_not_a_zero_or_a_match(self):
        for age in (s.DAY + dt.timedelta(seconds=1), dt.timedelta(0)):
            self.assertEqual(self.project(age)["status"], "UNKNOWN")
        self.btc["expiries_1_to_60d"].append(self.leg("BTC", 8))
        self.assertEqual(self.project()["status"], "UNKNOWN")
        self.btc["expiries_1_to_60d"] = []
        self.assertEqual(self.project()["status"], "UNKNOWN")

    def test_integrity_of_link_and_legs(self):
        self.project()
        self.doc["unbound"] = True
        self.assertEqual(self.project(write=False)["status"], "UNKNOWN")
        for field, value in [
            ("days_to_expiry", 9),
            ("moneyness_skew_points", 0),
            ("put_90m_instrument", "ETH-9DEC26-900-P"),
            ("put_90m_instrument", "BTC-8DEC26-900-P"),
            ("call_110m_instrument", "BTC-9DEC26-1100-P"),
            ("call_110m_actual_moneyness", True),
            ("put_90m_mark_iv", 0),
        ]:
            with (
                self.subTest(field=field),
                patch.dict(self.btc["expiries_1_to_60d"][0], {field: value}),
            ):
                self.assertEqual(self.project()["status"], "UNKNOWN")
        receipt = self.btc["source_receipts"]["summary"]
        for field, value in [
            ("http_status", 400),
            ("url", "wrong"),
            ("payload_sha256", "x" * 64),
            ("retrieved_at_utc", s.iso(self.t0 - H)),
        ]:
            with patch.dict(receipt, {field: value}):
                self.assertEqual(self.project()["status"], "UNKNOWN")

    # Exercise the prospective output separately from the original nearest-tenor panel.
    def freeze(self, *, now=None, tapes=None, market=None, completed=None, registry=None):
        now = now or self.t0 + H
        anchor = self.t0.replace(hour=0) + s.DAY
        closed = now.replace(minute=0, second=0, microsecond=0) - H
        key = str(int((anchor - 169 * H).timestamp()) * 1000)
        if tapes is None:
            tapes = {a: {key: BAR} for a in s.CN.ASSETS}
        if market is None:
            market = {closed + (c - CLOSE): dict(v, source_window_end_utc=s.iso(closed + (c - CLOSE)))
                      for c, v in candles().items()}
        if registry is None:
            registry = (Path(rolling.__file__).resolve().parents[2] / s.LIVE.REGISTRY).read_text()
        self.project(age=now - self.t0)
        with patch.object(s.audit.a, "_git", return_value="b" * 40), patch.object(
            s, "endpoint", side_effect=AssertionError("no extra request")
        ):
            reads = {a: {"request_started_utc": now.isoformat(),
                         "body_read_utc": now.isoformat(), "sha256": "c" * 64}
                     for a in s.CN.ASSETS}
            return s.freeze_seven(now, market, tapes, completed or now, registry, reads)

    def test_locked_terms_and_original_registration(self):
        registry = (Path(rolling.__file__).resolve().parents[2] / s.LIVE.REGISTRY).read_text()
        old = registry.split(s.SEVEN_TITLE)[0]
        s.registration(registry)
        self.assertEqual(s.LIVE.validate_registry_text(old), s.LIVE.validate_registry_text(registry))
        result = self.freeze()
        self.assertEqual(result["issue_hour_utc"], "2026-12-02T00:00:00Z")
        self.assertEqual(result["target_end_utc"], "2026-12-09T00:00:00Z")
        self.assertEqual(result["lag_close_utc"], "2026-11-25T00:00:00Z")
        self.assertEqual(result["decision"], "INSUFFICIENT_EVIDENCE")
        self.assertEqual(result["options"]["offset_hours"], [-40, 8])
        for a in s.CN.ASSETS:
            self.assertAlmostEqual(result["controls"][a]["DVOL_lag7"], .44 * (168/8760)**.5)
            self.assertGreater(result["controls"][a]["RV30"], 0)
            self.assertAlmostEqual(result["options"]["q"][a],
                                   ((.582**2 + .53**2) / 2 * 168/8760)**.5)
        for key in ("put_90m_mark_iv", "expiries_1_to_60d", "interval_score", "close_price"):
            self.assertNotIn(key, json.dumps(result))
        for bad in (old, registry + registry, registry.replace("≥2%", "≥1%")):
            with self.assertRaises(ValueError):
                self.freeze(registry=bad)

    def test_total_variance_not_mean_iv(self):
        with patch.dict(self.btc["expiries_1_to_60d"][0],
                        {"put_90m_mark_iv": 90, "call_110m_mark_iv": 60,
                         "moneyness_skew_points": 30}):
            x = self.freeze()["options"]
        self.assertAlmostEqual(x["q"]["BTC"] ** 2,
                               (8/48 * 128 * (.582**2 + .53**2)/2
                                + 40/48 * 176 * (.90**2 + .60**2)/2) / 8760)

    def test_no_farther_pair_no_extrapolation_no_cross_asset_substitution(self):
        legs = self.btc["expiries_1_to_60d"]
        legs.append(self.leg("BTC", 5))
        self.doc["lane2b_moneyness_skew"]["ETH"]["expiries_1_to_60d"].append(self.leg("ETH", 5))
        with patch.dict(legs[1], {"call_110m_actual_moneyness": 1.12001}):
            self.assertEqual(self.freeze()["options"]["status"], "ABSTAIN_LEGS")
        self.btc["expiries_1_to_60d"] = [legs[0]]
        self.assertEqual(self.freeze()["options"]["status"], "ABSTAIN_BRACKET")
        self.btc["expiries_1_to_60d"] = legs[1:]
        self.assertEqual(self.freeze()["options"]["status"], "ABSTAIN_DISTANCE")
        for a, entry in self.doc["lane2b_moneyness_skew"].items():
            entry["expiries_1_to_60d"] = [self.leg(a, d) for d in (1, 8)]
        self.assertEqual(self.freeze()["options"]["offset_hours"], [-160, 8])

    def test_missing_lag_and_rv_do_not_select_another_sample(self):
        key = str(int((self.t0.replace(hour=0) + s.DAY - 168 * H).timestamp()) * 1000)
        x = self.freeze(tapes={"BTC": {key: BAR}, "ETH": {}}, market={})
        for a in s.CN.ASSETS:
            self.assertEqual(x["controls"][a], {"DVOL_lag7": None, "RV30": None})
        self.assertEqual(x["options"]["status"], "FROZEN")
        self.assertEqual(self.freeze(now=self.t0 + 17 * H)["options"]["status"], "ABSTAIN_AGE")
        with self.assertRaises(ValueError):
            self.freeze(completed=self.t0.replace(hour=0) + s.DAY)
        with self.assertRaises(ValueError):
            self.freeze(completed=self.t0)

    def test_existing_writer_isolates_the_freeze_and_reuses_both_tapes(self):
        from contextlib import ExitStack

        root = Path(rolling.__file__).resolve().parents[2]
        with ExitStack() as stack:
            stack.enter_context(patch.object(s, "ROOT", root))
            stack.enter_context(patch.object(s.audit.rolling, "load_market",
                                             return_value=(candles(), [], {})))
            for name in ("retrospective", "weekly", "inventory", "recovery_coverage",
                         "radar", "rebound", "skew_health"):
                stack.enter_context(patch.object(s, name, return_value={"original": name}))
            stack.enter_context(patch.object(s, "history", return_value=([], {})))
            tape = stack.enter_context(patch.object(s, "tape", side_effect=lambda a, *_: TAPES[a]))
            freeze = stack.enter_context(patch.object(s, "freeze_seven", side_effect=ValueError()))
            out = s.run(AT)
            self.assertEqual(tape.call_count, 2)
            self.assertEqual(freeze.call_args.args[2], TAPES)
            self.assertEqual(out["seven_day_width"]["status"], "UNKNOWN")
            self.assertEqual(out["public_moneyness_skew"], {"original": "skew_health"})
            self.assertEqual(out["t14"], {"original": "retrospective"})
            self.assertEqual(out["radar"], {"original": "radar"})
            self.assertFalse(out["promotion"] or out["trading"])
            for a in s.CN.ASSETS:
                self.assertEqual(out["fingerprints"][a],
                                 s.fingerprints(AT, a, s.inputs(AT, a, candles(), TAPES)))

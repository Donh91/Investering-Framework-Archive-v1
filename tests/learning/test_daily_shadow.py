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

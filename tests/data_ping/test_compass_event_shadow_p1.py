"""P1 shadow: react faster to an observed fall (shadow only, no authority).

Source: Bridge CRASH-POSTMORTEM-20261203 SYNTHESIS section 3 P1, and the DOT
offline replay. Fixtures are built from committed Archive data; see
fixtures/compass_p1_shadow_20261203/manifest.json for blob and commit ids.
3 December 2026 is a development fixture, never an out-of-sample result.
"""
import csv
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from scripts.data_ping import compass_event_refresh as cer

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "compass_p1_shadow_20261203"
MANIFEST = json.loads((FIXTURE / "manifest.json").read_text())
H = timedelta(hours=1)


def utc(text):
    return datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone(timezone.utc)


def z(dt):
    return dt.isoformat().replace("+00:00", "Z")


def fixture_rows():
    doc = json.loads((FIXTURE / "hourly_btc_eth_closes.json").read_text())
    return [dict(zip(doc["columns"], row)) for row in doc["rows"]]


def pointer(window_end, retrieved, run_id="HOURLY_SEQUENCE_TEST", run_path="03_DAILY_CAPTURE_LOGS/hourly/runs/test.json"):
    return {
        "contract": "HOURLY_SEQUENCE_LATEST_POINTER_v2_2",
        "status": "COMPLETE",
        "window_end_utc": window_end,
        "retrieved_at_utc": retrieved,
        "run_id": run_id,
        "run_path": run_path,
        "requested_hours": 26,
        "spot_complete_hours": 26,
        "spot_flow_complete_hours": 26,
        "derivatives_oi_complete_hours": 26,
        "long_short_complete_hours": 26,
    }


def breadth_doc(retrieved_at, median, contract="RICH_BREADTH_CHECKPOINT_v1"):
    return {
        "contract": contract,
        "retrieved_at_utc": retrieved_at,
        "observation": {"retrieval_timestamp_utc": retrieved_at,
                        "window_semantics": "SOURCE_REPORTED_ROLLING_24H_AT_RETRIEVAL"},
        "aggregate": {"median_return_24h_pct": median},
    }


class ReplayRepo:
    """A temporary repository holding the committed hourly tape and inputs."""

    def __init__(self, root, rows=None):
        self.root = Path(root)
        self.output_root = Path("event_refresh_out")
        by_day = {}
        for row in rows if rows is not None else fixture_rows():
            by_day.setdefault(row["timestamp_utc"][:10], []).append(row)
        for day, day_rows in by_day.items():
            path = self.root / cer.HOURLY_ROOT / day[:4] / day[5:7] / f"{day}.csv"
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("w", newline="") as fh:
                writer = csv.DictWriter(fh, fieldnames=list(day_rows[0].keys()), lineterminator="\n")
                writer.writeheader()
                writer.writerows(day_rows)

    def set_pointer(self, doc):
        path = self.root / cer.HOURLY_POINTER
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(doc))

    def set_breadth(self, doc):
        path = self.root / cer.BREADTH_LATEST
        path.parent.mkdir(parents=True, exist_ok=True)
        if doc is None:
            if path.exists():
                path.unlink()
            return
        path.write_text(json.dumps(doc))

    def shadow(self, now, *, live_heat="NORMAL", prior_live_heat="NORMAL", source_commit=None):
        decision = {"dispatch": False, "reason": "NO_MATERIAL_CHANGE", "cause_codes": [],
                    "heat_state": live_heat}
        return cer.run_shadow_p1(
            self.root, self.output_root, now, decision=decision,
            prior_live_heat_state=prior_live_heat, source_commit=source_commit,
            source_commit_basis="CALLER_SUPPLIED_REPLAY_COMMIT")

    def receipts(self):
        base = self.root / self.output_root / cer.SHADOW_P1_DIR / "receipts"
        return sorted((json.loads(p.read_text()) for p in base.rglob("*.json")),
                      key=lambda r: (r["evaluated_at_utc"], r["cause_code"]))


def latest_breadth_at(now):
    """Breadth LATEST as main held it at `now` (by commit time)."""
    best = None
    for snap in MANIFEST["breadth_rich_latest_history"]["snapshots"]:
        if utc(snap["committed_at_utc"]) <= now:
            best = snap
    if best is None:
        return None
    return breadth_doc(best["retrieved_at_utc"], best["median_return_24h_pct"], best["contract"])


def replay_3dec(repo, until=None):
    """Replay the 3 Dec event-refresh evaluations in order. Returns per-evaluation results.

    Live heat follows what the existing gate actually decided on 3 Dec: NORMAL
    until the 08:23:59Z HOT_DOWNSIDE_REASSESSMENT, then HOT (track A section 2).
    """
    times = MANIFEST["event_refresh_evaluations_20261203"]["times_utc"]
    results = {}
    prior_live = "NORMAL"
    for item in MANIFEST["hourly_pointer_commits_20261203"]:
        now = utc(times[item["window_end_utc"]])
        if until is not None and now > until:
            break
        repo.set_pointer(pointer(item["window_end_utc"], item["retrieved_at_utc"], item["run_id"], item["run_path"]))
        repo.set_breadth(latest_breadth_at(now))
        live = "HOT_DOWNSIDE_REASSESSMENT" if now >= utc("2026-12-03T08:23:59Z") else "NORMAL"
        results[z(now)] = repo.shadow(now, live_heat=live, prior_live_heat=prior_live, source_commit=item["commit"])
        prior_live = live
    return results


class ShadowP1ReplayTests(unittest.TestCase):
    def test_3dec_would_trigger_at_first_evaluation_after_0608_commit(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = ReplayRepo(tmp)
            results = replay_3dec(repo, until=utc("2026-12-03T07:30:00Z"))
            receipts = repo.receipts()
            p1 = [r for r in receipts if r["cause_code"] == "PRICE_ONLY_PRIOR24H_PEAK_5PCT"]
            self.assertEqual(len(p1), 1, receipts)
            r = p1[0]
            # 05:41 (bar 04:00, -2.47 %) is silent; 06:21:22 is the first evaluation after the 06:08:04Z commit.
            self.assertEqual(results["2026-12-03T05:41:00Z"]["receipt_ids"], [])
            self.assertEqual(r["evaluated_at_utc"], "2026-12-03T06:21:22Z")
            self.assertEqual(r["kind"], "WOULD_TRIGGER")
            obs = r["triggering_observation"]
            self.assertEqual(obs["asset"], "BTC")
            self.assertEqual(obs["bar_open_utc"], "2026-12-03T05:00:00Z")
            self.assertEqual(obs["bar_close_utc"], "2026-12-03T06:00:00Z")
            self.assertAlmostEqual(obs["close"], 56836.31)
            self.assertAlmostEqual(obs["prior24h_peak_close"], 60190.0)
            self.assertEqual(obs["prior24h_peak_bar_open_utc"], "2026-12-02T07:00:00Z")
            self.assertAlmostEqual(obs["drawdown_from_prior24h_peak_pct"], -5.572, places=3)
            self.assertEqual(obs["source"]["source_commit"], "8d59f7d5fc3875282933eee2fed32d7bb24214e2")
            self.assertEqual(obs["source"]["hourly_run_id"], "HOURLY_SEQUENCE_20261203T060758Z_3da050aaa5b1")
            self.assertEqual(obs["source"]["hourly_window_end_utc"], "2026-12-03T06:00:00Z")
            self.assertTrue(all(len(b["sha256"]) == 64 for b in obs["source"]["tape_bindings"]))
            # The existing gate did not dispatch at this evaluation: the comparator is recorded.
            self.assertEqual(r["live_comparator"]["heat_state"], "NORMAL")
            self.assertFalse(r["live_comparator"]["dispatch"])
            # 07:21:45 is still below the line (-5.30 %) but the cause has not re-armed.
            self.assertEqual(results["2026-12-03T07:21:45Z"]["receipt_ids"], [])

    def test_receipts_carry_no_authority(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = ReplayRepo(tmp)
            replay_3dec(repo)
            receipts = repo.receipts()
            self.assertTrue(receipts)
            for r in receipts:
                self.assertTrue(r["shadow"])
                self.assertEqual(r["authority"], {
                    "user_notification": False, "paid_call": False, "compass_dispatch": False,
                    "official_compass_change": False, "published_state_change": False,
                    "portfolio_execution": False,
                    "purpose": "SHADOW_WOULD_REQUEST_REASSESSMENT_ONLY"})
                self.assertIn("kill_rule", r)
            # Shadow writes only below its own directory.
            written = {p.relative_to(repo.root / repo.output_root).parts[0]
                       for p in (repo.root / repo.output_root).rglob("*") if p.is_file()}
            self.assertEqual(written, {cer.SHADOW_P1_DIR})

    def test_same_bar_evaluated_twice_gives_no_second_trigger(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = ReplayRepo(tmp)
            replay_3dec(repo, until=utc("2026-12-03T06:30:00Z"))
            first = repo.receipts()
            path = next((repo.root / repo.output_root / cer.SHADOW_P1_DIR / "receipts").rglob("*.json"))
            before = path.read_bytes()
            # The 06:55 fallback (or any retry) reads the same 05:00 bar again.
            again = repo.shadow(utc("2026-12-03T06:55:00Z"), source_commit="8d59f7d5fc3875282933eee2fed32d7bb24214e2")
            self.assertEqual(again["status"], "BAR_ALREADY_EVALUATED")
            self.assertEqual(again["receipt_ids"], [])
            self.assertEqual(repo.receipts(), first)
            self.assertEqual(path.read_bytes(), before)
            # Even with the shadow state lost, the immutable receipt is never rewritten or duplicated.
            (repo.root / repo.output_root / cer.SHADOW_P1_DIR / "STATE.json").unlink()
            lost = repo.shadow(utc("2026-12-03T06:56:00Z"), source_commit="other")
            self.assertEqual(lost["receipt_ids"], [])
            self.assertEqual(len(repo.receipts()), len(first))
            self.assertEqual(path.read_bytes(), before)

    def test_heat_entered_at_0823_with_fresh_median(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = ReplayRepo(tmp)
            results = replay_3dec(repo, until=utc("2026-12-03T08:30:00Z"))
            # Before 07:24:34 the shadow reads the 04:17:49 median: stale, so heat is UNKNOWN, never NORMAL.
            for t in ("2026-12-03T06:21:22Z", "2026-12-03T07:21:45Z"):
                heat = results[t]["heat"]
                self.assertEqual(heat["state"], "UNKNOWN")
                self.assertEqual(heat["reason"], "HEAT_INPUT_STALE")
                self.assertEqual(heat["legs"]["median_24h"]["status"], "HEAT_INPUT_STALE")
            heat = results["2026-12-03T08:23:59Z"]["heat"]
            self.assertEqual(heat["state"], "HOT_DOWNSIDE_REASSESSMENT")
            self.assertEqual(heat["legs"]["median_24h"]["status"], "USABLE")
            self.assertLess(heat["legs"]["median_24h"]["age_seconds"], cer.HEAT_INPUT_FRESHNESS_MAX_AGE_SECONDS)
            entered = [r for r in repo.receipts() if r["cause_code"] == "SHADOW_HEAT_DOWNSIDE_ENTERED"]
            self.assertEqual([r["evaluated_at_utc"] for r in entered], ["2026-12-03T08:23:59Z"])
            self.assertEqual(entered[0]["triggering_observation"]["legs_fired"], ["median_24h"])

    def test_second_leg_1009_bar_gives_escalation_receipt(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = ReplayRepo(tmp)
            results = replay_3dec(repo)
            esc = [r for r in repo.receipts() if r["kind"] == "ESCALATION"]
            self.assertEqual(len(esc), 1, repo.receipts())
            r = esc[0]
            self.assertEqual(r["cause_code"], "SHADOW_HEAT_DOWNSIDE_ESCALATION")
            self.assertEqual(r["evaluated_at_utc"], "2026-12-03T10:19:26Z")
            obs = r["triggering_observation"]
            self.assertEqual(obs["legs_fired"], ["btc_24h_tape"])
            leg = obs["legs"]["btc_24h_tape"]
            self.assertEqual(leg["bar_open_utc"], "2026-12-03T09:00:00Z")
            self.assertAlmostEqual(leg["value_pct"], -11.171, places=3)
            self.assertEqual(obs["source"]["source_commit"], "2c0689ab1369aaa10fc6f3e61f84424a56619f3e")
            self.assertEqual(r["heat_already_hot_because"], ["LIVE_HEAT_ALREADY_HOT_DOWNSIDE", "SHADOW_LEG_ALREADY_FIRED:median_24h"])
            # 09:15 (bar 08:00, BTC 24h -6.96 %) adds no leg: no receipt.
            self.assertEqual(results["2026-12-03T09:15:00Z"]["receipt_ids"], [])
            # Full replay emits exactly: P1 at 06:21:22, heat entered at 08:23:59, escalation at 10:19:26.
            self.assertEqual([(x["evaluated_at_utc"], x["cause_code"]) for x in repo.receipts()], [
                ("2026-12-03T06:21:22Z", "PRICE_ONLY_PRIOR24H_PEAK_5PCT"),
                ("2026-12-03T08:23:59Z", "SHADOW_HEAT_DOWNSIDE_ENTERED"),
                ("2026-12-03T10:19:26Z", "SHADOW_HEAT_DOWNSIDE_ESCALATION"),
            ])

    def test_quiet_control_29nov_to_2dec_has_no_would_trigger(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = ReplayRepo(tmp)
            bar = utc("2026-11-29T00:00:00Z")
            evaluated = 0
            states = set()
            while bar <= utc("2026-12-02T23:00:00Z"):
                close = bar + H
                now = close + timedelta(minutes=15)
                repo.set_pointer(pointer(z(close), z(close + timedelta(minutes=7))))
                repo.set_breadth(latest_breadth_at(now))
                out = repo.shadow(now)
                self.assertEqual(out["status"], "EVALUATED", out)
                self.assertEqual(out["receipt_ids"], [], out)
                self.assertNotEqual(out["heat"]["state"], "HOT_DOWNSIDE_REASSESSMENT")
                states.add(out["heat"]["state"])
                evaluated += 1
                bar += H
            self.assertEqual(evaluated, 96)
            self.assertEqual(repo.receipts(), [])
            self.assertTrue(states <= {"NORMAL", "UNKNOWN"})


class ShadowP1FreshnessTests(unittest.TestCase):
    NOW = utc("2026-12-03T08:23:59Z")

    def heat_with_median(self, doc, now=None):
        with tempfile.TemporaryDirectory() as tmp:
            repo = ReplayRepo(tmp)
            repo.set_pointer(pointer("2026-12-03T08:00:00Z", "2026-12-03T08:13:50Z"))
            repo.set_breadth(doc)
            return repo.shadow(now or self.NOW)["heat"]

    def test_freshness_limit_is_a_separate_named_rule(self):
        self.assertEqual(cer.HEAT_INPUT_FRESHNESS_MAX_AGE_SECONDS, 65 * 60)
        self.assertNotEqual(cer.HEAT_INPUT_FRESHNESS_MAX_AGE_SECONDS, 10800)

    def test_boundaries_under_at_over_and_missing(self):
        limit = cer.HEAT_INPUT_FRESHNESS_MAX_AGE_SECONDS
        for age, expected in ((limit - 1, "USABLE"), (limit, "HEAT_INPUT_STALE"), (limit + 1, "HEAT_INPUT_STALE")):
            with self.subTest(age=age):
                heat = self.heat_with_median(breadth_doc(z(self.NOW - timedelta(seconds=age)), -4.864985))
                self.assertEqual(heat["legs"]["median_24h"]["status"], expected)
                self.assertEqual(heat["legs"]["median_24h"]["age_seconds"], age)
                if expected == "USABLE":
                    self.assertEqual(heat["state"], "HOT_DOWNSIDE_REASSESSMENT")
                else:
                    self.assertEqual(heat["state"], "UNKNOWN")
                    self.assertEqual(heat["reason"], "HEAT_INPUT_STALE")
        for label, doc in (("missing_file", None),
                           ("missing_value", breadth_doc(z(self.NOW - timedelta(minutes=5)), None)),
                           ("missing_clock", {"aggregate": {"median_return_24h_pct": -1.0}}),
                           ("future_clock", breadth_doc(z(self.NOW + timedelta(minutes=5)), -1.0))):
            with self.subTest(label=label):
                heat = self.heat_with_median(doc)
                self.assertEqual(heat["legs"]["median_24h"]["status"], "UNKNOWN")
                self.assertEqual(heat["state"], "UNKNOWN")
                self.assertNotEqual(heat["state"], "NORMAL")

    def test_stale_or_missing_median_never_reads_normal_on_benign_tape(self):
        # Quiet bar (29 Nov 12:00 open): tape legs are benign. Only a usable median can make NORMAL.
        def heat(doc):
            with tempfile.TemporaryDirectory() as tmp:
                repo = ReplayRepo(tmp)
                repo.set_pointer(pointer("2026-11-29T13:00:00Z", "2026-11-29T13:07:00Z"))
                repo.set_breadth(doc)
                return repo.shadow(utc("2026-11-29T13:15:00Z"))["heat"]
        now = utc("2026-11-29T13:15:00Z")
        self.assertEqual(heat(breadth_doc(z(now - timedelta(minutes=10)), -0.9))["state"], "NORMAL")
        self.assertEqual(heat(breadth_doc(z(now - timedelta(hours=3)), -0.9))["state"], "UNKNOWN")
        self.assertEqual(heat(None)["state"], "UNKNOWN")


class ShadowP1GuardTests(unittest.TestCase):
    def test_no_lookahead_beyond_pointer_window(self):
        # The tape file already holds later bars; the 06:00 pointer must only see bars closed by 06:00.
        with tempfile.TemporaryDirectory() as tmp:
            repo = ReplayRepo(tmp)
            repo.set_pointer(pointer("2026-12-03T05:00:00Z", "2026-12-03T05:15:27Z"))
            out = repo.shadow(utc("2026-12-03T05:41:00Z"))
            self.assertEqual(out["bar_open_utc"], "2026-12-03T04:00:00Z")
            self.assertAlmostEqual(out["p1"]["drawdown_from_prior24h_peak_pct"], -2.469, places=3)
            self.assertEqual(out["receipt_ids"], [])
            tape, _ = cer.load_hourly_tape(repo.root, utc("2026-12-03T04:00:00Z"))
            self.assertEqual(max(tape), utc("2026-12-03T04:00:00Z"))
            self.assertEqual(min(tape), utc("2026-12-02T04:00:00Z"))
            self.assertEqual(len(tape), 25)

    def test_stale_hourly_pointer_evaluates_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = ReplayRepo(tmp)
            repo.set_pointer(pointer("2026-12-03T06:00:00Z", "2026-12-03T06:07:58Z"))
            out = repo.shadow(utc("2026-12-03T07:30:00Z"))  # 90 min after window end
            self.assertEqual(out["status"], "HOURLY_SOURCE_STALE")
            self.assertEqual(out["receipt_ids"], [])
            # The bar is not consumed: a fresh evaluation of it still triggers.
            again = repo.shadow(utc("2026-12-03T06:21:22Z"))
            self.assertEqual(len(again["receipt_ids"]), 1)

    def test_tape_gap_is_unknown_not_quiet(self):
        rows = [r for r in fixture_rows() if r["timestamp_utc"] != "2026-12-02T07:00:00Z"]  # drop the 24h peak bar
        with tempfile.TemporaryDirectory() as tmp:
            repo = ReplayRepo(tmp, rows)
            repo.set_pointer(pointer("2026-12-03T06:00:00Z", "2026-12-03T06:07:58Z"))
            out = repo.shadow(utc("2026-12-03T06:21:22Z"))
            self.assertEqual(out["p1"]["status"], "UNKNOWN")
            self.assertEqual(out["p1"]["reason"], "HOURLY_TAPE_INCOMPLETE")
            self.assertEqual(out["receipt_ids"], [])

    def test_conflicting_duplicate_bar_fails_closed(self):
        rows = fixture_rows()
        dup = dict(next(r for r in rows if r["timestamp_utc"] == "2026-12-03T05:00:00Z"))
        dup["btc_close"] = "59000.0"
        with tempfile.TemporaryDirectory() as tmp:
            repo = ReplayRepo(tmp, rows + [dup])
            repo.set_pointer(pointer("2026-12-03T06:00:00Z", "2026-12-03T06:07:58Z"))
            out = repo.shadow(utc("2026-12-03T06:21:22Z"))
            self.assertEqual(out["status"], "HOURLY_TAPE_INCOMPLETE")
            self.assertEqual(out["receipt_ids"], [])

    def test_p1_rearms_only_after_an_observed_close_above_the_line(self):
        rows = fixture_rows()
        idx = {r["timestamp_utc"]: r for r in rows}
        # Synthetic continuation after 3 Dec 09:00: recover above the line, then fall again.
        base = utc("2026-12-03T10:00:00Z")
        for i, price in enumerate([59500.0, 59600.0, 56000.0]):
            t = z(base + i * H)
            idx[t] = {"timestamp_utc": t, "spot_status": "PASS", "btc_close": str(price), "eth_close": "1600.0"}
        rows = sorted(idx.values(), key=lambda r: r["timestamp_utc"])
        with tempfile.TemporaryDirectory() as tmp:
            repo = ReplayRepo(tmp, rows)
            fired = []
            for close in ["2026-12-03T06:00:00Z", "2026-12-03T07:00:00Z", "2026-12-03T08:00:00Z",
                          "2026-12-03T09:00:00Z", "2026-12-03T10:00:00Z", "2026-12-03T11:00:00Z",
                          "2026-12-03T12:00:00Z", "2026-12-03T13:00:00Z"]:
                now = utc(close) + timedelta(minutes=15)
                repo.set_pointer(pointer(close, z(utc(close) + timedelta(minutes=7))))
                out = repo.shadow(now)
                if out["p1"].get("fired"):
                    fired.append(out["bar_open_utc"])
            # Fires at 05:00, stays silent while below the line, re-arms on the 11:00 recovery close
            # (-1.0 % below its prior-24h peak), and fires again on the 12:00 fall.
            self.assertEqual(fired, ["2026-12-03T05:00:00Z", "2026-12-03T12:00:00Z"])


class ShadowDecisionLedgerTests(unittest.TestCase):
    """R2: persist every decision with new_price_observation=true, deduplicated by bar open."""

    def run_once(self, root, decision, now):
        root = Path(root)
        (root / "auto.json").write_text("{}")
        for rel, doc in ((cer.AUTO_POINTER, {"packet_path": "auto.json"}),
                         (cer.ENTRY_LATEST, {}),
                         (cer.HOURLY_POINTER, {})):
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            (root / rel).write_text(json.dumps(doc))
        with mock.patch.object(cer.nh, "load_prior_compass", return_value={}), \
             mock.patch.object(cer.nh, "load_cn_context", return_value=(None, {})), \
             mock.patch.object(cer, "evaluate", return_value=json.loads(json.dumps(decision))):
            return cer.run(root, Path("out"), now=now)

    def decision(self, *, bar="2026-12-03T05:00:00Z", new=True, dispatch=False, reason="NO_MATERIAL_CHANGE"):
        return {
            "contract": cer.CONTRACT, "evaluated_at_utc": "2026-12-03T06:21:22Z",
            "dispatch": dispatch, "reason": reason, "cause_codes": [], "suppressed_cause_codes": [],
            "upstream_refresh_required": False, "heat_state": "NORMAL",
            "heat_detail": {"btc_return_24h_pct": -1.22871, "eth_return_24h_pct": -0.56272,
                            "median_return_24h_pct": -0.377875},
            "source_packet_sha256": "a" * 64,
            "current_market_state": {"directional_state": "BEARISH", "market_observation_open_utc": bar,
                                     "new_price_observation": new},
        }

    def ledger(self, root):
        base = Path(root) / "out" / cer.SHADOW_P1_DIR / "decisions"
        return [json.loads(line) for p in sorted(base.rglob("*.jsonl")) for line in p.read_text().splitlines()]

    def test_no_material_change_is_persisted_once_per_bar(self):
        now = utc("2026-12-03T06:21:22Z")
        with tempfile.TemporaryDirectory() as tmp:
            first = self.run_once(tmp, self.decision(), now)
            self.assertEqual(first, self.decision())  # the live decision is returned unchanged
            rows = self.ledger(tmp)
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["reason"], "NO_MATERIAL_CHANGE")
            self.assertEqual(rows[0]["market_observation_open_utc"], "2026-12-03T05:00:00Z")
            self.assertEqual(rows[0]["contract"], cer.DECISION_LEDGER_CONTRACT)
            self.assertFalse(rows[0]["dispatch"])
            # The live no-dispatch path still writes no public status, LATEST or run file.
            out = Path(tmp) / "out"
            self.assertFalse((out / "PUBLIC_STATUS.json").exists())
            self.assertFalse((out / "LATEST.json").exists())
            self.assertFalse((out / "runs").exists())
            # Same bar again (fallback cron): no second row.
            self.run_once(tmp, self.decision(reason="COOLDOWN_ACTIVE"), now + timedelta(minutes=30))
            self.assertEqual(len(self.ledger(tmp)), 1)
            # Next bar: appended, earlier row untouched.
            before = (Path(tmp) / "out" / cer.SHADOW_P1_DIR / "decisions").rglob("*.jsonl").__next__().read_text()
            self.run_once(tmp, self.decision(bar="2026-12-03T06:00:00Z"), now + H)
            rows = self.ledger(tmp)
            self.assertEqual([r["market_observation_open_utc"] for r in rows],
                             ["2026-12-03T05:00:00Z", "2026-12-03T06:00:00Z"])
            after = (Path(tmp) / "out" / cer.SHADOW_P1_DIR / "decisions").rglob("*.jsonl").__next__().read_text()
            self.assertTrue(after.startswith(before))

    def test_no_new_price_observation_is_not_persisted(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.run_once(tmp, self.decision(new=False), utc("2026-12-03T06:21:22Z"))
            self.assertEqual(self.ledger(tmp), [])

    def test_shadow_failure_never_changes_live_decision(self):
        with tempfile.TemporaryDirectory() as tmp, \
             mock.patch.object(cer, "run_shadow_p1", side_effect=RuntimeError("boom")):
            out = self.run_once(tmp, self.decision(), utc("2026-12-03T06:21:22Z"))
            self.assertEqual(out, self.decision())


if __name__ == "__main__":
    unittest.main()

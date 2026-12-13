"""VDR_v1, the deterministic weekly pullback risk rule, qualified in SHADOW first (DOT disposition on #2496).

Red-first against main 0af2130d and, for the point-in-time binding, against #2496 head 9d252d76, whose reader
filtered bar clocks only: a Sunday 23:00Z bar first committed at Monday 02:00Z flipped UNAVAILABLE to EVALUATED
under the same as_of. The shadow record now reads the tape from one immutable input commit, the last commit of
the checked-out line at or before the knowledge cutoff, and records the bar-window end, the knowledge cutoff,
the input commit clock and the issue clock separately.

Rule (Bridge CN-CRITICAL-REDESIGN-20261203 section 4.3, pre-registered round numbers, never fitted):
  d30  = close / max(close over the last 30 days) - 1
  vpct = weak percentile of sigma168h among its daily samples over the trailing 90 days
  r7   = 7-day return
  HIGH if d30 <= -20% or (vpct >= 0.90 and r7 <= -10%); ELEVATED if d30 <= -10% or vpct >= 0.80;
  BUILDING if d30 <= -5% or vpct >= 0.60; NORMAL otherwise. Never CONFIRMED. A missing hour gives UNAVAILABLE.
"""
import csv
import json
import math
import os
import subprocess
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from scripts.cycle_navigator import weekly_offline_issuer as issuer

REPO = Path(__file__).resolve().parents[2]
UTC = timezone.utc
H = timedelta(hours=1)
AS_OF = datetime(2026, 12, 14, tzinfo=UTC)
WINDOW_HOURS = 89 * 24 + 169


def series(amplitude, *, as_of=AS_OF, hours=WINDOW_HOURS, start=100.0, extra=None):
    """Hourly closes for bars opening as_of-hours .. as_of-1h. amplitude(age) is the size of the alternating
    log return into the bar ``age`` hours before as_of; ``extra`` maps age -> close override."""
    closes, price = {}, start
    for age in range(hours, 0, -1):
        sign = 1 if age % 2 else -1
        price *= math.exp(sign * amplitude(age))
        closes[as_of - age * H] = price
    for age, value in (extra or {}).items():
        closes[as_of - age * H] = value
    return closes


def calm_now(age):
    # Volatility grows with age, so the current sigma168h is the lowest daily sample (vpct 1/90).
    return 0.001 * (1 + age / 500)


def hot_now(age):
    # Volatility shrinks with age, so the current sigma168h is the highest daily sample (vpct 1.0).
    return 0.001 * (1 + (WINDOW_HOURS - age) / 500)


class ClassifyBoundaryTest(unittest.TestCase):
    def test_each_threshold_is_inclusive(self):
        c = issuer.vdr_classify
        self.assertEqual(c(-0.20, 0.0, 0.0), "HIGH")
        self.assertEqual(c(-0.1999, 0.0, 0.0), "ELEVATED")
        self.assertEqual(c(0.0, 0.90, -0.10), "HIGH")
        self.assertEqual(c(0.0, 0.8999, -0.10), "ELEVATED")
        self.assertEqual(c(0.0, 0.90, -0.0999), "ELEVATED")
        self.assertEqual(c(-0.10, 0.0, 0.0), "ELEVATED")
        self.assertEqual(c(-0.0999, 0.0, 0.0), "BUILDING")
        self.assertEqual(c(0.0, 0.80, 0.0), "ELEVATED")
        self.assertEqual(c(0.0, 0.7999, 0.0), "BUILDING")
        self.assertEqual(c(-0.05, 0.0, 0.0), "BUILDING")
        self.assertEqual(c(-0.0499, 0.0, 0.0), "NORMAL")
        self.assertEqual(c(0.0, 0.60, 0.0), "BUILDING")
        self.assertEqual(c(0.0, 0.5999, 0.0), "NORMAL")

    def test_never_confirmed(self):
        for d30 in (-0.9, -0.3, -0.2, 0.0):
            for vpct in (0.0, 0.6, 0.9, 1.0):
                for r7 in (-0.9, -0.1, 0.0):
                    self.assertIn(issuer.vdr_classify(d30, vpct, r7), {"NORMAL", "BUILDING", "ELEVATED", "HIGH"})

    def test_weak_percentile_counts_the_current_sample(self):
        self.assertEqual(issuer.vdr_weak_percentile([3.0, 1.0, 2.0, 3.0]), 1.0)
        self.assertEqual(issuer.vdr_weak_percentile([1.0, 2.0, 3.0, 4.0]), 0.25)
        self.assertEqual(issuer.vdr_weak_percentile([2.0, 1.0, 3.0, 4.0]), 0.5)


class ExactBoundaryEvaluateTest(unittest.TestCase):
    """Codex P2 on #2496 (discussion_r4869835480): on complete positive tapes a close exactly on a threshold keeps the
    inclusive state. In floats 80,000 / 100,000 - 1 is -0.19999999999999996 (ELEVATED instead of HIGH) and
    90,000 / 100,000 - 1 is -0.09999999999999998 (BUILDING instead of ELEVATED), while the record shows -20 and -10."""

    @staticmethod
    def drawdown_tape(close, base):
        # The last nine days sit flat at ``close`` (so sigma168h is the lowest daily sample, vpct 2/90) after a
        # calm tape around ``base`` with one 100,000 close 400 hours back as the 30-day peak.
        return series(calm_now, start=base, extra={**{age: close for age in range(1, 217)}, 400: 100000.0})

    def test_exact_drawdown_thresholds_are_inclusive(self):
        for close, base, state in ((80000.0, 90000.0, "HIGH"), (90000.0, 95000.0, "ELEVATED"),
                                   (95000.0, 97000.0, "BUILDING")):
            with self.subTest(close=close):
                result = issuer.vdr_evaluate(self.drawdown_tape(close, base), AS_OF)
                self.assertEqual(result["inputs"]["btc_max_close_30d"], 100000.0)
                self.assertEqual(result["inputs"]["drawdown_30d_pct"], round(100 * (close / 100000.0 - 1), 6))
                self.assertLess(result["inputs"]["sigma_168h_percentile_90d"], 0.6)
                self.assertEqual(result["pullback_risk_state"], state)

    def test_one_cent_inside_a_threshold_keeps_the_lower_state(self):
        for close, base, state in ((80000.01, 90000.0, "ELEVATED"), (90000.01, 95000.0, "BUILDING"),
                                   (95000.01, 97000.0, "NORMAL")):
            with self.subTest(close=close):
                self.assertEqual(issuer.vdr_evaluate(self.drawdown_tape(close, base), AS_OF)["pullback_risk_state"],
                                 state)

    def test_an_exact_seven_day_return_threshold_is_inclusive(self):
        for close, state in ((90000.0, "HIGH"), (90000.01, "ELEVATED")):
            with self.subTest(close=close):
                closes = series(hot_now, start=95000.0, extra={169: 100000.0, 1: close})
                result = issuer.vdr_evaluate(closes, AS_OF)
                self.assertGreaterEqual(result["inputs"]["sigma_168h_percentile_90d"], 0.9)
                self.assertGreater(result["inputs"]["drawdown_30d_pct"], -20)
                self.assertEqual(result["pullback_risk_state"], state)

    def test_classification_reads_floats_as_written(self):
        c = issuer.vdr_classify
        self.assertEqual(c(80000.0 / 100000.0 - 1 + 0.0, 0.0, 0.0), "ELEVATED")  # a float a hair above -0.2 stays so
        self.assertEqual(c(0.0, 54 / 90, 0.0), "BUILDING")  # 0.6 exactly, as the weak percentile gives it
        self.assertEqual(c(0.0, 0.6, 0.0), "BUILDING")


class EvaluateTest(unittest.TestCase):
    def test_quiet_flat_tape_is_normal_with_ninety_daily_samples(self):
        result = issuer.vdr_evaluate(series(calm_now), AS_OF)
        self.assertEqual(result["status"], "EVALUATED")
        self.assertEqual(result["pullback_risk_state"], "NORMAL")
        self.assertEqual(result["inputs"]["sigma_168h_daily_samples"], 90)
        self.assertAlmostEqual(result["inputs"]["sigma_168h_percentile_90d"], 1 / 90, places=6)
        self.assertEqual(result["as_of_utc"], "2026-12-14T00:00:00Z")
        self.assertEqual(result["last_bar_open_utc"], "2026-12-13T23:00:00Z")

    def test_hot_volatility_alone_is_elevated(self):
        result = issuer.vdr_evaluate(series(hot_now), AS_OF)
        self.assertEqual(result["inputs"]["sigma_168h_percentile_90d"], 1.0)
        self.assertEqual(result["pullback_risk_state"], "ELEVATED")

    def test_daily_samples_are_twenty_four_hours_apart(self):
        # A spike at age 2300 sits only in the oldest daily sample (k = 89 covers ages 2137..2305), so exactly
        # one sample exceeds the current one. Any other spacing moves that sample off the spike.
        closes = series(hot_now)
        closes[AS_OF - 2300 * H] *= 1.5
        self.assertAlmostEqual(issuer.vdr_evaluate(closes, AS_OF)["inputs"]["sigma_168h_percentile_90d"], 89 / 90, places=6)

    def test_thirty_day_window_includes_its_oldest_bar_and_nothing_older(self):
        inside = issuer.vdr_evaluate(series(calm_now, extra={720: 130.0}), AS_OF)
        self.assertEqual(inside["pullback_risk_state"], "HIGH")
        self.assertLess(inside["inputs"]["drawdown_30d_pct"], -20)
        outside = issuer.vdr_evaluate(series(calm_now, extra={721: 130.0}), AS_OF)
        self.assertEqual(outside["pullback_risk_state"], "NORMAL")

    def test_seven_day_fall_on_hot_volatility_is_high_through_the_return_branch(self):
        closes = series(hot_now)
        for age in range(168, 0, -1):  # an 11% drift down over exactly the last 168 bars, volatility kept
            closes[AS_OF - age * H] *= 0.89 ** ((169 - age) / 168)
        result = issuer.vdr_evaluate(closes, AS_OF)
        self.assertGreater(result["inputs"]["drawdown_30d_pct"], -20)
        self.assertLessEqual(result["inputs"]["return_7d_pct"], -10)
        self.assertGreaterEqual(result["inputs"]["sigma_168h_percentile_90d"], 0.9)
        self.assertEqual(result["pullback_risk_state"], "HIGH")

    def test_a_missing_hour_anywhere_in_the_window_is_unavailable_never_normal(self):
        for age in (1, 168, 720, WINDOW_HOURS):
            closes = series(calm_now)
            del closes[AS_OF - age * H]
            result = issuer.vdr_evaluate(closes, AS_OF)
            self.assertEqual(result["status"], "UNAVAILABLE", age)
            self.assertEqual(result["pullback_risk_state"], "UNAVAILABLE", age)
            self.assertEqual(result["reason"], "MISSING_HOUR", age)
            self.assertEqual(result["missing_hour_count"], 1, age)

    def test_the_window_is_exactly_ninety_daily_samples(self):
        closes = series(calm_now)
        self.assertEqual(len(closes), WINDOW_HOURS)
        self.assertEqual(issuer.vdr_evaluate(closes, AS_OF)["status"], "EVALUATED")
        older = series(calm_now, hours=WINDOW_HOURS + 500, extra={WINDOW_HOURS + 1: 1000.0})
        self.assertEqual(issuer.vdr_evaluate(older, AS_OF)["pullback_risk_state"], "NORMAL")

    def test_bad_values_and_clocks_fail_closed(self):
        for bad in (0.0, -1.0, float("nan"), float("inf"), None, "x"):
            closes = series(calm_now)
            closes[AS_OF - 5 * H] = bad
            self.assertEqual(issuer.vdr_evaluate(closes, AS_OF)["status"], "UNAVAILABLE", bad)
        for as_of in (None, datetime(2026, 12, 14), datetime(2026, 12, 14, 0, 30, tzinfo=UTC)):
            self.assertEqual(issuer.vdr_evaluate(series(calm_now), as_of)["reason"], "AS_OF_INVALID")


def write_tape(root, closes, *, status=lambda t: "PASS", duplicate=None):
    by_day = {}
    for t, c in sorted(closes.items()):
        by_day.setdefault(t.date(), []).append((t, c))
    if duplicate is not None:
        by_day[duplicate.date()].append((duplicate, closes[duplicate] * 1.01))
    for day, rows in by_day.items():
        path = Path(root) / "03_DAILY_CAPTURE_LOGS/hourly" / f"{day.year:04d}" / f"{day.month:02d}" / f"{day.isoformat()}.csv"
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(["timestamp_utc", "btc_close", "eth_close", "spot_status"])
            for t, c in rows:
                writer.writerow([t.strftime("%Y-%m-%dT%H:%M:%SZ"), repr(c), "1.0", status(t)])


UTC_FAR = datetime(2100, 1, 1, tzinfo=UTC)


def git(root, *args, when=None):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_AUTHOR_NAME="tape", GIT_AUTHOR_EMAIL="tape@example.invalid",
               GIT_COMMITTER_NAME="tape", GIT_COMMITTER_EMAIL="tape@example.invalid",
               GIT_CONFIG_NOSYSTEM="1", HOME=str(root))
    if when is not None:
        env["GIT_AUTHOR_DATE"] = env["GIT_COMMITTER_DATE"] = when.strftime("%Y-%m-%dT%H:%M:%S+0000")
    return subprocess.run(["git", "-C", str(root), "-c", "commit.gpgsign=false", *args], env=env,
                          check=True, capture_output=True, text=True).stdout.strip()


def commit(root, when):
    git(root, "add", "-A")
    git(root, "commit", "-q", "--allow-empty", "-m", "tape", when=when)
    return git(root, "rev-parse", "HEAD")


def tape_repo(root, closes, when, **kwargs):
    git(root, "init", "-q")
    write_tape(root, closes, **kwargs)
    return commit(root, when)


def shadow(root, cutoff, issued=None):
    return issuer.vdr_shadow(Path(root), AS_OF, cutoff, issued or cutoff)


def stamp(t):
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def encode(record):
    return json.dumps(record, sort_keys=True)


class ShadowTapeTest(unittest.TestCase):
    def test_reads_the_tape_at_the_input_commit_and_records_every_clock(self):
        committed, cutoff, issued = AS_OF + timedelta(minutes=40), AS_OF + 2 * H, AS_OF + 3 * H
        with tempfile.TemporaryDirectory() as root:
            sha = tape_repo(root, series(calm_now), committed)
            record = issuer.vdr_shadow(Path(root), AS_OF, cutoff, issued)
        self.assertEqual((record["contract"], record["method"], record["mode"]), ("CN_RISK_SHADOW_VDR_v1", "VDR_v1", "SHADOW"))
        self.assertEqual((record["status"], record["pullback_risk_state"]), ("EVALUATED", "NORMAL"))
        self.assertEqual(record["forecast_week"], "2026-W51")
        self.assertEqual(record["clocks"], {
            "bar_window_end_utc": stamp(AS_OF), "knowledge_cutoff_utc": stamp(cutoff), "issued_at_utc": stamp(issued),
            "input_commit": sha, "input_commit_committed_at_utc": stamp(committed)})
        self.assertEqual(record["source"]["input_commit"], sha)
        self.assertEqual(record["source"]["hours"], WINDOW_HOURS)
        self.assertRegex(record["source"]["rows_sha256"], r"^[0-9a-f]{64}$")
        flags = {k: v for k, v in record["authority"].items() if isinstance(v, bool)}
        self.assertTrue(flags and not any(flags.values()), record["authority"])
        self.assertIn("official_output", flags)

    def test_a_bar_first_committed_after_the_cutoff_never_changes_the_record(self):
        late = AS_OF - H  # the Sunday 23:00Z bar
        closes = series(calm_now)
        early = {t: c for t, c in closes.items() if t != late}
        with tempfile.TemporaryDirectory() as root:
            first = tape_repo(root, early, AS_OF + timedelta(minutes=20))
            before = shadow(root, AS_OF + H)
            write_tape(root, closes)
            second = commit(root, AS_OF + 2 * H)
            after_insert = shadow(root, AS_OF + H)
            later_cutoff = shadow(root, AS_OF + 3 * H)
        self.assertEqual((before["status"], before["reason"]), ("UNAVAILABLE", "MISSING_HOUR"))
        self.assertEqual(before["pullback_risk_state"], "UNAVAILABLE")
        self.assertEqual(before["clocks"]["input_commit"], first)
        self.assertEqual(encode(after_insert), encode(before))
        self.assertEqual((later_cutoff["status"], later_cutoff["clocks"]["input_commit"]), ("EVALUATED", second))
        self.assertEqual(later_cutoff["clocks"]["bar_window_end_utc"], stamp(AS_OF))
        self.assertEqual(later_cutoff["clocks"]["knowledge_cutoff_utc"], stamp(AS_OF + 3 * H))

    def test_a_correction_committed_after_the_cutoff_never_changes_the_record(self):
        target = AS_OF - 30 * H
        closes = series(calm_now)
        corrected = dict(closes)
        corrected[target] = closes[target] * 1.02
        with tempfile.TemporaryDirectory() as root:
            tape_repo(root, closes, AS_OF + timedelta(minutes=20))
            before = shadow(root, AS_OF + H)
            write_tape(root, corrected)
            fixed = commit(root, AS_OF + 2 * H)
            same_cutoff = shadow(root, AS_OF + H)
            after_fix = shadow(root, AS_OF + 3 * H)
            write_tape(root, corrected, duplicate=target)
            commit(root, AS_OF + 4 * H)
            after_duplicate = shadow(root, AS_OF + 5 * H)
        self.assertEqual(before["status"], "EVALUATED")
        self.assertEqual(encode(same_cutoff), encode(before))
        self.assertEqual((after_fix["status"], after_fix["clocks"]["input_commit"]), ("EVALUATED", fixed))
        self.assertNotEqual(after_fix["source"]["rows_sha256"], before["source"]["rows_sha256"])
        self.assertEqual((after_duplicate["status"], after_duplicate["reason"]), ("UNAVAILABLE", "MISSING_HOUR"))

    def test_uncommitted_tape_edits_are_never_read(self):
        with tempfile.TemporaryDirectory() as root:
            tape_repo(root, series(calm_now), AS_OF + timedelta(minutes=20))
            before = shadow(root, AS_OF + H)
            write_tape(root, series(hot_now))
            for path in sorted((Path(root) / "03_DAILY_CAPTURE_LOGS").rglob("*.csv"))[-3:]:
                path.unlink()
            after = shadow(root, AS_OF + H)
        self.assertEqual(encode(after), encode(before))

    def test_non_pass_rows_and_conflicting_duplicates_are_missing(self):
        target = AS_OF - 30 * H
        with tempfile.TemporaryDirectory() as root:
            tape_repo(root, series(calm_now), AS_OF, status=lambda t: "FAIL" if t == target else "PASS")
            self.assertEqual(shadow(root, AS_OF + H)["reason"], "MISSING_HOUR")
        with tempfile.TemporaryDirectory() as root:
            tape_repo(root, series(calm_now), AS_OF, duplicate=target)
            self.assertEqual(shadow(root, AS_OF + H)["reason"], "MISSING_HOUR")

    def test_no_commit_at_or_before_the_cutoff_is_unavailable(self):
        with tempfile.TemporaryDirectory() as root:
            tape_repo(root, series(calm_now), AS_OF + 5 * H)
            record = shadow(root, AS_OF + H)
        self.assertEqual((record["status"], record["reason"]), ("UNAVAILABLE", "INPUT_COMMIT_UNAVAILABLE"))
        self.assertIsNone(record["clocks"]["input_commit"])
        self.assertEqual(record["pullback_risk_state"], "UNAVAILABLE")

    def test_a_cutoff_before_the_bar_window_end_is_unavailable(self):
        with tempfile.TemporaryDirectory() as root:
            tape_repo(root, series(calm_now), AS_OF - 2 * H)
            record = shadow(root, AS_OF - timedelta(minutes=1))
        self.assertEqual(record["reason"], "KNOWLEDGE_CUTOFF_BEFORE_WINDOW_END")

    def test_not_a_repository_or_bad_clocks_are_unavailable_never_raised(self):
        with tempfile.TemporaryDirectory() as root:
            self.assertEqual(shadow(root, AS_OF + H)["reason"], "INPUT_COMMIT_UNAVAILABLE")
            for cutoff in (None, "2026-12-14T01:00:00Z", datetime(2026, 12, 14, 1)):
                self.assertEqual(issuer.vdr_shadow(Path(root), AS_OF, cutoff, AS_OF + H)["reason"],
                                 "KNOWLEDGE_CUTOFF_INVALID", cutoff)
            self.assertEqual(issuer.vdr_shadow(Path(root), AS_OF + timedelta(minutes=30), AS_OF + H,
                                               AS_OF + H)["reason"], "AS_OF_INVALID")


class WriteOnceTest(unittest.TestCase):
    def test_the_first_shadow_of_a_week_is_kept_so_unavailable_stays_unavailable(self):
        with tempfile.TemporaryDirectory() as root:
            unavailable = issuer.vdr_shadow(Path(root), AS_OF, AS_OF + H, AS_OF + H)
            self.assertEqual(unavailable["reason"], "INPUT_COMMIT_UNAVAILABLE")
            evaluated = {**unavailable, "status": "EVALUATED", "reason": None, "pullback_risk_state": "HIGH"}
            path = Path(root) / issuer.VDR_SHADOW_FILE
            row = issuer.vdr_shadow_persist(path, unavailable)
            data = path.read_bytes()
            self.assertEqual((row["binding"], row["origin"]), ("BOUND", "WRITTEN"))
            self.assertEqual(json.loads(data), unavailable)
            again = issuer.vdr_shadow_persist(path, evaluated)
            self.assertEqual((again["binding"], again["origin"], again["sha256"]), ("BOUND", "EXISTING", row["sha256"]))
            self.assertEqual(path.read_bytes(), data)


class CommittedTapeTest(unittest.TestCase):
    """The committed hourly tape at fixed past clocks gives pinned states (spec test 1), read at HEAD."""

    def test_w49_monday_reads_high(self):
        record = issuer.vdr_shadow(REPO, datetime(2026, 11, 30, tzinfo=UTC), UTC_FAR, UTC_FAR)
        self.assertEqual(record["status"], "EVALUATED")
        self.assertEqual(record["pullback_risk_state"], "HIGH")
        self.assertEqual(round(record["inputs"]["drawdown_30d_pct"], 2), -25.66)
        self.assertEqual(round(record["inputs"]["return_7d_pct"], 2), -2.05)
        self.assertEqual(record["inputs"]["sigma_168h_percentile_90d"], 0.9)

    def test_w50_monday_reads_high(self):
        record = issuer.vdr_shadow(REPO, datetime(2026, 12, 7, tzinfo=UTC), UTC_FAR, UTC_FAR)
        self.assertEqual(record["pullback_risk_state"], "HIGH")
        self.assertEqual(round(record["inputs"]["drawdown_30d_pct"], 2), -39.07)
        self.assertEqual(round(record["inputs"]["return_7d_pct"], 2), -22.64)
        self.assertEqual(record["inputs"]["sigma_168h_percentile_90d"], 1.0)

    def test_before_ninety_six_days_of_tape_it_is_unavailable(self):
        record = issuer.vdr_shadow(REPO, datetime(2026, 11, 2, tzinfo=UTC), UTC_FAR, UTC_FAR)
        self.assertEqual(record["status"], "UNAVAILABLE")


if __name__ == "__main__":
    unittest.main()

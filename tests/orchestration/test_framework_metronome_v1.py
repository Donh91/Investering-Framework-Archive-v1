"""Tests for the framework metronome (pure decision + allowlists + loop safety)."""
import datetime as dt
import pathlib
import re
import unittest

from scripts.orchestration import framework_metronome_v1 as M

UTC = dt.timezone.utc
ROOT = pathlib.Path(__file__).resolve().parents[2]
ENV_OK = {"protection_rules": [{"type": "wait_timer", "wait_timer": 10}]}


def run(created, status="completed", rid=1, conclusion="success"):
    return {"id": rid, "status": status, "conclusion": conclusion if status == "completed" else None,
            "created_at": created.strftime("%Y-%m-%dT%H:%M:%SZ")}


FINAL_OK_W47 = run(dt.datetime(2026, 11, 16, 1, 7, tzinfo=UTC))  # 02:07 CET Monday, succeeded


def plan(now, mode="ACTIVE", hourly=(), monday=(), self_runs=(), env=ENV_OK, self_id=99, recovery=(), close=None,
         s1brief=()):
    if close is None:
        close = [FINAL_OK_W47]
    return M.decide(now, mode=mode, hourly_runs=list(hourly), monday_runs=list(monday),
                    self_runs=list(self_runs), self_run_id=self_id, environment=env,
                    recovery_runs=list(recovery), close_runs=list(close), s1brief_runs=list(s1brief))


class MetronomeTest(unittest.TestCase):
    def test_hourly_due_from_minute_5_once_per_hour(self):
        now = dt.datetime(2026, 11, 15, 10, 7, tzinfo=UTC)
        p = plan(now, hourly=[run(now - dt.timedelta(minutes=70))])
        self.assertEqual([d["workflow"] for d in p["dispatch"]], ["hourly-sequence-capture.yml"])
        self.assertEqual(p["dispatch"][0]["inputs"], {"chain_entry_signal": "true"})
        self.assertEqual(plan(now.replace(minute=4))["targets"]["HOURLY"], "BEFORE_MINUTE_05")
        self.assertEqual(plan(now, hourly=[run(now.replace(minute=3))])["targets"]["HOURLY"], "ALREADY_RAN_THIS_HOUR")
        self.assertEqual(plan(now, hourly=[run(now.replace(minute=2))])["targets"]["HOURLY"], "DUE")  # :02 is last hour's straggler
        self.assertEqual(plan(now, hourly=[run(now - dt.timedelta(hours=2), "in_progress")])["targets"]["HOURLY"], "TARGET_ACTIVE")

    def test_monday_slot_in_copenhagen_time_both_dst_states(self):
        winter = dt.datetime(2026, 11, 16, 1, 41, tzinfo=UTC)  # 02:41 CET
        self.assertEqual(plan(winter)["targets"]["MONDAY"], "DUE")
        self.assertEqual(plan(winter - dt.timedelta(minutes=2))["targets"]["MONDAY"], "BEFORE_MONDAY_SLOT")
        summer = dt.datetime(2026, 6, 1, 0, 41, tzinfo=UTC)  # 02:41 CEST
        final_summer = run(dt.datetime(2026, 6, 1, 0, 10, tzinfo=UTC))  # 02:10 CEST
        self.assertEqual(plan(summer, close=[final_summer])["targets"]["MONDAY"], "DUE")
        self.assertEqual(plan(winter + dt.timedelta(days=1))["targets"]["MONDAY"], "NOT_MONDAY_CPH")
        ran = run(dt.datetime(2026, 11, 15, 23, 30, tzinfo=UTC))  # 00:30 CET Monday counts
        self.assertEqual(plan(winter, monday=[ran])["targets"]["MONDAY"], "ALREADY_RAN_THIS_MONDAY")
        last_week = run(dt.datetime(2026, 11, 9, 8, 37, tzinfo=UTC))
        self.assertEqual(plan(winter, monday=[last_week])["targets"]["MONDAY"], "DUE")

    def test_recovery_hourly_from_minute_26(self):
        now = dt.datetime(2026, 11, 15, 10, 36, tzinfo=UTC)
        self.assertEqual(plan(now)["targets"]["RECOVERY"], "DUE")
        self.assertEqual(plan(now.replace(minute=25))["targets"]["RECOVERY"], "BEFORE_MINUTE_26")
        self.assertEqual(plan(now, recovery=[run(now.replace(minute=33))])["targets"]["RECOVERY"], "ALREADY_RAN_THIS_HOUR")
        # an on-time :24 recovery cron run already serves the hour: no second, metronome-dispatched recovery
        self.assertEqual(plan(now.replace(minute=36), recovery=[run(now.replace(minute=24))])["targets"]["RECOVERY"],
                         "ALREADY_RAN_THIS_HOUR")

    def test_s1_brief_once_per_hour_from_minute_20_before_the_s1_task(self):
        # 2026-11-19: the brief's '18 * * * *' cron started twice in 20 h; S1 at :45 needs a brief < 45 min old.
        # 2026-11-20: dispatch moved from :15 to :20 (fresher brief at :45) while one deferred tick still makes :45.
        now = dt.datetime(2026, 11, 19, 11, 32, tzinfo=UTC)
        ev = lambda t, e, **k: dict(run(t, **k), event=e, head_branch="main")  # noqa: E731
        p = plan(now, mode="ACTIVE_DATA", hourly=[run(now - dt.timedelta(hours=2))],
                 recovery=[run(now - dt.timedelta(hours=2))])
        self.assertEqual(p["targets"]["S1BRIEF"], "DUE")
        self.assertIn({"workflow": "s1-tick-brief.yml", "inputs": {}}, p["dispatch"])
        self.assertIn("s1-tick-brief.yml", M.DISPATCH_ALLOWLIST)
        self.assertEqual(plan(now.replace(minute=19))["targets"]["S1BRIEF"], "BEFORE_MINUTE_20")
        self.assertEqual(plan(now.replace(minute=20))["targets"]["S1BRIEF"], "DUE")
        # 10.5 min tick period: first due tick < from+10.5; one TARGET_ACTIVE deferral adds 10.5; a 4 min build must
        # still publish before :45. An on-time '18 * * * *' cron serves the hour (no double build).
        self.assertLessEqual(M.S1BRIEF["from_minute"] + 2 * 10.5 + 4, 45)
        self.assertLessEqual(M.S1BRIEF["serves_from_minute"], 18)
        self.assertGreaterEqual(M.S1BRIEF["from_minute"], 20)
        # a cron or manual run created this hour from :18 serves the hour (an on-time cron included; it always builds)
        for e in ("schedule", "workflow_dispatch"):
            self.assertEqual(plan(now, s1brief=[ev(now.replace(minute=18), e)])["targets"]["S1BRIEF"], "ALREADY_RAN_THIS_HOUR")
            self.assertEqual(plan(now, s1brief=[ev(now.replace(minute=17), e)])["targets"]["S1BRIEF"], "DUE")
            self.assertEqual(plan(now, s1brief=[ev(now - dt.timedelta(minutes=50), e)])["targets"]["S1BRIEF"], "DUE")
        # a completed push or workflow_run fallback never serves the hour: its row cannot show whether it built
        for e in ("push", "workflow_run"):
            self.assertEqual(plan(now, s1brief=[ev(now.replace(minute=21), e)])["targets"]["S1BRIEF"], "DUE")
        # anything still in flight (also a fallback's short due check) waits for the next tick
        self.assertEqual(plan(now, s1brief=[ev(now.replace(minute=21), "push", status="in_progress")])["targets"]["S1BRIEF"],
                         "TARGET_ACTIVE")
        # a row without an event counts as building (suppresses, never doubles); an unreadable row suppresses too
        self.assertEqual(plan(now, s1brief=[run(now.replace(minute=19))])["targets"]["S1BRIEF"], "ALREADY_RAN_THIS_HOUR")
        self.assertEqual(plan(now, s1brief=[{"id": 1, "status": "completed", "created_at": "x", "event": "schedule"}])
                         ["targets"]["S1BRIEF"], "RUN_ROW_UNREADABLE")
        # SHADOW only logs it; ACTIVE dispatches it too
        self.assertIn({"workflow": "s1-tick-brief.yml", "inputs": {}}, plan(now, mode="SHADOW")["would_dispatch"])
        self.assertIn({"workflow": "s1-tick-brief.yml", "inputs": {}}, plan(now, mode="ACTIVE")["dispatch"])

    def test_s1_brief_runs_are_read_and_filtered_and_fail_closed(self):
        now = dt.datetime(2026, 11, 19, 11, 27, tzinfo=UTC)

        class Fake:
            def __init__(self, brief_runs=(), fail=False):
                self.calls, self.read, self.brief_runs, self.fail = [], [], list(brief_runs), fail

            def mode(self):
                return {"mode": "ACTIVE_DATA"}

            def runs(self, wf):
                self.read.append(wf)
                if wf == M.S1BRIEF["workflow"]:
                    if self.fail:
                        raise RuntimeError("boom")
                    return self.brief_runs
                return [dict(run(now - dt.timedelta(hours=2)), head_branch="main", event="schedule")] \
                    if wf != M.SELF_WORKFLOW else []

            def environment(self):
                return ENV_OK

            def dispatch(self, wf, inputs):
                self.calls.append(wf)

        gh = Fake()
        M.run(gh, now, 99)
        self.assertIn(M.S1BRIEF["workflow"], gh.read)
        self.assertEqual(gh.calls, ["hourly-sequence-capture.yml", "native-market-recovery.yml", "s1-tick-brief.yml",
                                    "framework-metronome.yml"])
        # a branch run is not a production run and never serves the hour
        branch = dict(run(now.replace(minute=16)), head_branch="fix-x", event="workflow_dispatch")
        gh = Fake([branch])
        M.run(gh, now, 99)
        self.assertIn("s1-tick-brief.yml", gh.calls)
        # an unreadable brief run census dispatches no target at all (fail closed), and the loop goes on
        gh = Fake(fail=True)
        p = M.run(gh, now, 99)
        self.assertIn("S1BRIEF", p["failed_reads"])
        self.assertEqual(gh.calls, ["framework-metronome.yml"])

    def test_sunday_preclose_window_before_midnight_only(self):
        sun = dt.datetime(2026, 11, 15, 22, 36, tzinfo=UTC)  # 23:36 CET Sunday
        p = plan(sun, close=[])
        self.assertEqual(p["targets"]["PRECLOSE"], "DUE")
        self.assertIn({"workflow": M.CLOSE_WORKFLOW, "inputs": {"mode": "preclose"}}, p["dispatch"])
        self.assertEqual(plan(sun.replace(minute=20), close=[])["targets"]["PRECLOSE"], "BEFORE_PRECLOSE_SLOT")
        self.assertEqual(plan(sun.replace(minute=59), close=[])["targets"]["PRECLOSE"], "TOO_CLOSE_TO_MIDNIGHT")
        self.assertEqual(plan(sun, close=[run(sun.replace(minute=35))])["targets"]["PRECLOSE"], "ALREADY_RAN_THIS_SLOT")
        self.assertEqual(plan(sun - dt.timedelta(days=1), close=[])["targets"]["PRECLOSE"], "NOT_SUNDAY_CPH")

    def test_final_close_then_master_monday_strictly_in_order(self):
        t0205 = dt.datetime(2026, 11, 16, 1, 6, tzinfo=UTC)  # 02:06 CET Monday
        p = plan(t0205, close=[])
        self.assertEqual(p["targets"]["FINAL"], "DUE")
        self.assertIn({"workflow": M.CLOSE_WORKFLOW, "inputs": {"mode": "final"}}, p["dispatch"])
        self.assertEqual(plan(t0205.replace(minute=0), close=[])["targets"]["FINAL"], "BEFORE_FINAL_SLOT")
        t0241 = t0205.replace(minute=41)
        # Master Monday waits until FINAL has SUCCEEDED this Monday.
        self.assertEqual(plan(t0241, close=[])["targets"]["MONDAY"], "WAITING_FOR_SUNDAY_FINAL")
        running = run(t0205, "in_progress")
        self.assertEqual(plan(t0241, close=[running])["targets"]["MONDAY"], "WAITING_FOR_SUNDAY_FINAL")
        self.assertEqual(plan(t0241, close=[running])["targets"]["FINAL"], "TARGET_ACTIVE")
        self.assertEqual(plan(t0241)["targets"]["FINAL"], "FINAL_SUCCEEDED_THIS_MONDAY")
        self.assertEqual(plan(t0241)["targets"]["MONDAY"], "DUE")

    def test_late_preclose_cron_on_monday_never_counts_as_final(self):
        """GitHub fires the Sunday 23:35 preclose cron ~7 h late; on Monday it fails (rollover unbound)."""
        t = dt.datetime(2026, 11, 16, 6, 0, tzinfo=UTC)  # 07:00 CET Monday
        late_preclose_failed = run(dt.datetime(2026, 11, 16, 5, 50, tzinfo=UTC), conclusion="failure")
        p = plan(t, close=[late_preclose_failed])
        self.assertEqual(p["targets"]["FINAL"], "FINAL_RETRY_COOLDOWN")
        self.assertEqual(plan(t + dt.timedelta(minutes=25), close=[late_preclose_failed])["targets"]["FINAL"], "DUE")
        self.assertEqual(p["targets"]["MONDAY"], "WAITING_FOR_SUNDAY_FINAL")
        sunday_preclose_ok = run(dt.datetime(2026, 11, 15, 22, 40, tzinfo=UTC))  # Sunday's own preclose
        self.assertEqual(plan(t, close=[sunday_preclose_ok])["targets"]["MONDAY"], "WAITING_FOR_SUNDAY_FINAL")
        # A success between Monday 00:00 and 02:00 CET is not the final close either.
        early_ok = run(dt.datetime(2026, 11, 16, 0, 30, tzinfo=UTC))  # 01:30 CET Monday
        self.assertEqual(plan(t, close=[early_ok])["targets"]["FINAL"], "DUE")

    def test_native_final_has_bounded_retries_and_no_paid_monday_replay(self):
        # Source-final is a free data owner, but a persistent upstream break
        # must not become an unbounded series of GitHub Actions dispatches.
        now = dt.datetime(2026, 11, 16, 2, 0, tzinfo=UTC)  # 03:00 Copenhagen
        failed = [
            run(dt.datetime(2026, 11, 16, 1, minute, tzinfo=UTC), rid=i, conclusion="failure")
            for i, minute in enumerate((6, 25, 39), 1)
        ]
        self.assertEqual(M.MAX_FINAL_ATTEMPTS_PER_MONDAY, 3)
        self.assertEqual(plan(now, close=failed)["targets"]["FINAL"], "FINAL_RETRY_BUDGET_EXHAUSTED")
        self.assertEqual(plan(now, close=failed[:2])["targets"]["FINAL"], "DUE")
        self.assertEqual(plan(now.replace(minute=40), close=failed[:2])["targets"]["FINAL"], "DUE")
        self.assertEqual(plan(dt.datetime(2026, 11, 16, 1, 43, tzinfo=UTC),
                              close=failed[:2])["targets"]["FINAL"], "FINAL_RETRY_COOLDOWN")
        # An in-flight close is not duplicated even when a retry is due.
        active = run(dt.datetime(2026, 11, 16, 1, 55, tzinfo=UTC), status="in_progress")
        self.assertEqual(plan(now, close=[*failed[:2],active])["targets"]["FINAL"], "TARGET_ACTIVE")
        # The paid weekly shadow owner is never retried after one failed or
        # ambiguous attempt: its own weekly model idempotency stays authoritative.
        monday_failed = run(dt.datetime(2026, 11, 16, 1, 43, tzinfo=UTC), conclusion="failure")
        p = plan(now, mode="ACTIVE", monday=[monday_failed])
        self.assertEqual(p["targets"]["MONDAY"], "ALREADY_RAN_THIS_MONDAY")
        self.assertNotIn(M.MONDAY["workflow"], [row["workflow"] for row in p["dispatch"]])

    def test_shadow_mode_dispatches_nothing_but_the_loop(self):
        now = dt.datetime(2026, 11, 16, 1, 45, tzinfo=UTC)
        p = plan(now, mode="SHADOW")
        self.assertEqual(p["dispatch"], [])
        self.assertEqual([d["workflow"] for d in p["would_dispatch"]],
                         ["hourly-sequence-capture.yml", "native-market-recovery.yml", "weekly-api-calibration-shadow.yml",
                          "s1-tick-brief.yml"])
        self.assertTrue(p["next_tick"])
        self.assertEqual(M.read_mode({"mode": "ACTIVE"}), "ACTIVE")
        self.assertEqual(M.read_mode({"mode": "ACTIVE_DATA"}), "ACTIVE_DATA")
        for doc in ({"mode": "active_data"}, {"mode": "ACTIVE_DATA "}, {"mode": ["ACTIVE_DATA"]}):
            self.assertEqual(M.read_mode(doc), "SHADOW")
        for doc in (None, {}, {"mode": "active"}, {"mode": "ON"}, "ACTIVE"):
            self.assertEqual(M.read_mode(doc), "SHADOW")

    def test_active_data_dispatches_only_free_hourly_owners(self):
        # Monday 09:40 CET: Master Monday is due, as are hourly and recovery.
        now = dt.datetime(2026, 11, 16, 8, 40, tzinfo=UTC)
        p = plan(now, mode="ACTIVE_DATA", hourly=[run(now - dt.timedelta(hours=2))],
                 recovery=[run(now - dt.timedelta(hours=2))])
        sent = {x["workflow"] for x in p["dispatch"]}
        logged = {x["workflow"] for x in p["would_dispatch"]}
        self.assertEqual(sent, {M.HOURLY["workflow"], M.RECOVERY["workflow"], M.S1BRIEF["workflow"]})
        self.assertNotIn(M.MONDAY["workflow"], sent)
        self.assertTrue(sent.isdisjoint(logged))
        full = plan(now, mode="ACTIVE", hourly=[run(now - dt.timedelta(hours=2))],
                    recovery=[run(now - dt.timedelta(hours=2))])
        self.assertTrue(sent <= {x["workflow"] for x in full["dispatch"]})
        # Sunday preclose (22:40Z = 23:40 CET) and Monday final close (01:10Z) are due: ACTIVE_DATA logs them only.
        for t, close in ((dt.datetime(2026, 11, 15, 22, 40, tzinfo=UTC), []),
                         (dt.datetime(2026, 11, 16, 1, 10, tzinfo=UTC), [])):
            p = plan(t, mode="ACTIVE_DATA", hourly=[run(t - dt.timedelta(hours=2))],
                     recovery=[run(t - dt.timedelta(hours=2))], close=close)
            full = plan(t, mode="ACTIVE", hourly=[run(t - dt.timedelta(hours=2))],
                        recovery=[run(t - dt.timedelta(hours=2))], close=close)
            self.assertIn(M.CLOSE_WORKFLOW, {x["workflow"] for x in full["dispatch"]})
            self.assertNotIn(M.CLOSE_WORKFLOW, {x["workflow"] for x in p["dispatch"]})
            self.assertIn(M.CLOSE_WORKFLOW, {x["workflow"] for x in p["would_dispatch"]})

    def test_never_spins_without_a_valid_wait_timer(self):
        now = dt.datetime(2026, 11, 15, 10, 7, tzinfo=UTC)
        for env in (None, {}, {"protection_rules": []}, {"protection_rules": [{"type": "wait_timer", "wait_timer": 0}]},
                    {"protection_rules": [{"type": "wait_timer", "wait_timer": 4}]},
                    {"protection_rules": [{"type": "wait_timer", "wait_timer": 31}]},
                    {"protection_rules": [{"type": "wait_timer", "wait_timer": True}]}):
            p = plan(now, env=env)
            self.assertFalse(p["next_tick"])
            self.assertEqual(p["next_tick_reason"], "WAIT_TIMER_MISSING_OR_OUT_OF_RANGE")

    def test_exactly_one_loop(self):
        now = dt.datetime(2026, 11, 15, 10, 7, tzinfo=UTC)
        mine = run(now, "in_progress", rid=99)
        self.assertTrue(plan(now, self_runs=[mine])["next_tick"])
        other = run(now, "queued", rid=100)
        p = plan(now, self_runs=[mine, other])
        self.assertFalse(p["next_tick"])
        self.assertEqual(p["next_tick_reason"], "ANOTHER_METRONOME_RUN_ACTIVE")
        self.assertTrue(plan(now, self_runs=[mine, run(now, "completed", rid=100)])["next_tick"])

    def test_client_route_and_dispatch_allowlists(self):
        gh = M.Github("t")
        for method, route in (("POST", "/repos/Donh91/Investering-Framework-Vault/actions/workflows/x.yml/dispatches"),
                              ("POST", f"/repos/{M.REPO}/actions/workflows/daily-compass.yml/dispatches"),
                              ("DELETE", f"/repos/{M.REPO}/actions/runs/1"),
                              ("POST", f"/repos/{M.REPO}/issues/1156/comments"),
                              ("GET", f"/repos/{M.REPO}/contents/README.md?ref=main")):
            with self.assertRaises(ValueError):
                gh._req(method, route)

    def test_run_dispatches_targets_then_next_tick_and_reports_errors(self):
        class Fake:
            def __init__(self, fail=()):
                self.calls, self.fail = [], set(fail)

            def mode(self):
                return {"mode": "ACTIVE"}

            def runs(self, wf):
                return [FINAL_OK_W47] if wf == M.CLOSE_WORKFLOW else []

            def environment(self):
                return ENV_OK

            def dispatch(self, wf, inputs):
                if wf in self.fail:
                    raise RuntimeError("boom")
                self.calls.append(wf)

        now = dt.datetime(2026, 11, 16, 1, 45, tzinfo=UTC)
        gh = Fake()
        p = M.run(gh, now, 99)
        self.assertEqual(gh.calls, ["hourly-sequence-capture.yml", "native-market-recovery.yml",
                                    "weekly-api-calibration-shadow.yml", "s1-tick-brief.yml", "framework-metronome.yml"])
        self.assertEqual(p["errors"], [])
        gh = Fake(fail={"hourly-sequence-capture.yml"})
        p = M.run(gh, now, 99)
        self.assertEqual(p["errors"], ["hourly-sequence-capture.yml:RuntimeError"])
        self.assertIn("framework-metronome.yml", gh.calls)  # one failed target never kills the loop
        gh = Fake(fail={"framework-metronome.yml"})
        p = M.run(gh, now, 99)
        self.assertFalse(p["next_tick"])  # a failed self-dispatch is reported, never hidden
        self.assertEqual(p["next_tick_reason"], "SELF_DISPATCH_FAILED")
        self.assertEqual(p["errors"], ["framework-metronome.yml:RuntimeError"])

    def test_only_main_non_pr_runs_serve_or_occupy_a_slot(self):  # Codex P2 on #2146
        now = dt.datetime(2026, 11, 16, 1, 45, tzinfo=UTC)
        recent = now - dt.timedelta(minutes=5)
        pr_run = dict(run(recent, status="in_progress", rid=7), head_branch="fix-x", event="pull_request")
        branch_run = dict(run(recent, rid=8), head_branch="fix-x", event="workflow_dispatch")
        main_run = dict(run(recent, rid=9), head_branch="main", event="schedule")
        self.assertEqual(M.production_runs([pr_run, branch_run, main_run, "junk"]), [main_run])

        class Fake:
            calls: list = []

            def mode(self):
                return {"mode": "ACTIVE"}

            def runs(self, wf):
                if wf == M.SELF_WORKFLOW:
                    return []  # the loop's own runs stay unfiltered: exactly one loop, conservatively
                return [FINAL_OK_W47] if wf == M.CLOSE_WORKFLOW else [pr_run, branch_run]

            def environment(self):
                return ENV_OK

            def dispatch(self, wf, inputs):
                self.calls.append(wf)

        gh = Fake()
        M.run(gh, now, 99)
        self.assertEqual(gh.calls, ["hourly-sequence-capture.yml", "native-market-recovery.yml",
                                    "weekly-api-calibration-shadow.yml", "s1-tick-brief.yml", "framework-metronome.yml"])
        routes = []
        client = M.Github("t")
        client._req = lambda method, route, payload=None: routes.append(route) or {"workflow_runs": [], "total_count": 0}
        client.runs(M.RECOVERY["workflow"])
        self.assertTrue(routes[0].endswith("/runs?per_page=30&branch=main"))

    def test_transient_target_read_fails_closed_but_preserves_single_loop(self):
        class Fake:
            calls = []

            def mode(self):
                return {"mode": "ACTIVE"}

            def runs(self, wf):
                if wf == M.HOURLY["workflow"]:
                    raise TimeoutError("temporary failure")
                return [FINAL_OK_W47] if wf == M.CLOSE_WORKFLOW else []

            def environment(self):
                return ENV_OK

            def dispatch(self, wf, inputs):
                self.calls.append(wf)

        fake = Fake()
        result = M.run(fake, dt.datetime(2026, 11, 16, 1, 45, tzinfo=UTC), 99)
        self.assertEqual(fake.calls, [M.SELF_WORKFLOW])
        self.assertEqual(result["dispatch"], [])
        self.assertEqual(result["read_status"], "DEGRADED")
        self.assertIn("HOURLY", result["failed_reads"])
        self.assertTrue(result["next_tick"])
        self.assertIn("READ_HOURLY:TimeoutError", result["errors"])

    def test_missing_self_census_or_wait_timer_never_restarts_unverified(self):
        class Fake:
            calls = []

            def mode(self):
                return {"mode": "ACTIVE"}

            def runs(self, wf):
                if wf == M.SELF_WORKFLOW:
                    raise ConnectionError("self census unavailable")
                return []

            def environment(self):
                return ENV_OK

            def dispatch(self, wf, inputs):
                self.calls.append(wf)

        fake = Fake()
        result = M.run(fake, dt.datetime(2026, 11, 15, 10, 10, tzinfo=UTC), 99)
        self.assertEqual(fake.calls, [])
        self.assertFalse(result["next_tick"])
        self.assertEqual(result["next_tick_reason"], "LOOP_SAFETY_READ_UNVERIFIED")

        class BadEnv(Fake):
            def runs(self, wf):
                return []

            def environment(self):
                raise TimeoutError("wait timer unavailable")

        fake2 = BadEnv()
        result2 = M.run(fake2, dt.datetime(2026, 11, 15, 10, 10, tzinfo=UTC), 99)
        self.assertFalse(result2["next_tick"])
        self.assertEqual(fake2.calls, [])

    def test_unreadable_active_mode_degrades_to_shadow_and_next_tick(self):
        class Fake:
            calls = []

            def mode(self):
                raise TimeoutError("mode read unavailable")

            def runs(self, wf):
                return []

            def environment(self):
                return ENV_OK

            def dispatch(self, wf, inputs):
                self.calls.append(wf)

        fake = Fake()
        result = M.run(fake, dt.datetime(2026, 11, 15, 10, 10, tzinfo=UTC), 99)
        self.assertEqual(result["mode"], "SHADOW")
        self.assertEqual(result["dispatch"], [])
        self.assertEqual(fake.calls, [M.SELF_WORKFLOW])

    def test_retry_get_only_never_post(self):
        from unittest import mock
        import io
        import urllib.error

        route = f"/repos/{M.REPO}/actions/workflows/{M.HOURLY['workflow']}/runs?per_page=30&branch=main"
        class Resp:
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False
            def read(self):
                return b'{"workflow_runs": []}'

        gh = M.Github("placeholder")
        calls = []
        def fake_urlopen(req, timeout):
            calls.append(req.get_method())
            if len(calls) < 3:
                raise urllib.error.HTTPError(req.full_url, 503, "retry", {}, io.BytesIO())
            return Resp()
        with mock.patch.object(M.urllib.request, "urlopen", side_effect=fake_urlopen), mock.patch.object(M.time, "sleep") as sleep:
            self.assertEqual(gh._req("GET", route), {"workflow_runs": []})
        self.assertEqual(calls, ["GET", "GET", "GET"])
        self.assertEqual(sleep.call_count, 2)

        calls.clear()
        def fail_post(req, timeout):
            calls.append(req.get_method())
            raise urllib.error.HTTPError(req.full_url, 503, "ambiguous", {}, io.BytesIO())
        with mock.patch.object(M.urllib.request, "urlopen", side_effect=fail_post), mock.patch.object(M.time, "sleep") as sleep:
            with self.assertRaises(urllib.error.HTTPError):
                gh._req("POST", f"/repos/{M.REPO}/actions/workflows/{M.SELF_WORKFLOW}/dispatches", {"ref": "main", "inputs": {}})
        self.assertEqual(calls, ["POST"])
        sleep.assert_not_called()

    def test_malformed_200_run_census_fails_closed(self):
        gh = M.Github("t")
        for invalid in (
            None, [], {"total_count": 1}, {"workflow_runs": None},
            {"workflow_runs": {}, "total_count": 0},
            {"workflow_runs": [1]}, {"workflow_runs": [], "total_count": 1},
            {"workflow_runs": [{"id": 1}], "total_count": 0},
            # independent review P2-1: partial 200s must not read as a good census
            {"workflow_runs": [{"id": 7}], "total_count": 1},
            {"workflow_runs": [{"id": 7, "status": None, "created_at": "?"}], "total_count": 1},
            {"workflow_runs": [{"id": 7, "status": "queued", "created_at": "not-a-time"}], "total_count": 1},
            {"workflow_runs": [{"id": True, "status": "queued", "created_at": "2026-11-15T10:00:00Z"}], "total_count": 1},
            {"workflow_runs": [{"id": 7, "status": None, "created_at": "2026-11-15T10:00:00Z"}], "total_count": 1},
            {"workflow_runs": [run(dt.datetime(2026, 11, 15, 10, tzinfo=UTC))], "total_count": 50},
            {"workflow_runs": [], "total_count": 1.0},
            {"workflow_runs": []},
        ):
            with self.subTest(invalid=invalid):
                gh._req = lambda method, route, payload=None, body=invalid: body
                with self.assertRaises(ValueError):
                    gh.runs(M.HOURLY["workflow"])
        gh._req = lambda method, route, payload=None: {"workflow_runs": [], "total_count": 0}
        self.assertEqual(gh.runs(M.SELF_WORKFLOW), [])
        gh._req = lambda method, route, payload=None: {"workflow_runs": [], "total_count": 3}
        with self.assertRaisesRegex(ValueError, "COUNT_CONTRADICTION:count=3:len=0"):
            gh.runs(M.SELF_WORKFLOW)
        good = [run(dt.datetime(2026, 11, 15, 10, tzinfo=UTC), rid=i) for i in range(30)]
        gh._req = lambda method, route, payload=None: {"workflow_runs": good, "total_count": 75}
        self.assertEqual(len(gh.runs(M.SELF_WORKFLOW)), 30)

    def test_read_budget_never_blocks_a_post(self):
        from unittest import mock
        gh = M.Github("t", budget_seconds=0)
        calls = []

        class Resp:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def read(self):
                return b""
        with mock.patch.object(M.urllib.request, "urlopen", side_effect=lambda req, timeout: calls.append(req.get_method()) or Resp()):
            gh._req("POST", f"/repos/{M.REPO}/actions/workflows/{M.SELF_WORKFLOW}/dispatches", {"ref": "main", "inputs": {}})
        self.assertEqual(calls, ["POST"])  # the self-dispatch after slow reads must still go out

    def test_loop_safety_reads_come_first(self):
        order = []

        class Fake:
            def environment(self):
                order.append("ENVIRONMENT")
                return ENV_OK

            def mode(self):
                order.append("MODE")
                return {"mode": "SHADOW"}

            def runs(self, wf):
                order.append(wf)
                return []

            def dispatch(self, wf, inputs):
                pass
        M.run(Fake(), dt.datetime(2026, 11, 15, 12, 7, tzinfo=UTC), 99)
        self.assertEqual(order[:3], ["ENVIRONMENT", "MODE", M.SELF_WORKFLOW])

    def test_read_budget_and_clock_drift_fail_closed(self):  # independent review P2-2
        from unittest import mock
        gh = M.Github("t", budget_seconds=0)
        route = f"/repos/{M.REPO}/actions/workflows/{M.HOURLY['workflow']}/runs?per_page=30&branch=main"
        with mock.patch.object(M.urllib.request, "urlopen") as op:
            with self.assertRaises(TimeoutError):
                gh._req("GET", route)
            op.assert_not_called()

        start = dt.datetime(2026, 11, 16, 9, 6, tzinfo=UTC)
        hourly_due = [run(start - dt.timedelta(hours=2))]

        class Fake:
            posts = []

            def mode(self):
                return {"mode": "ACTIVE"}

            def runs(self, wf):
                return hourly_due if wf == M.HOURLY["workflow"] else []

            def environment(self):
                return ENV_OK

            def dispatch(self, wf, inputs):
                self.posts.append(wf)

        late = Fake()
        p = M.run(late, start, 99, clock=lambda: start + dt.timedelta(seconds=31))
        self.assertIn("CLOCK", p["failed_reads"])
        self.assertEqual(p["dispatch"], [])
        self.assertEqual(p["would_dispatch"], [])
        self.assertEqual(late.posts, [M.SELF_WORKFLOW])  # the loop survives; no target is dispatched

        ok = Fake()
        ok.posts = []
        p = M.run(ok, start, 99, clock=lambda: start + dt.timedelta(seconds=5))
        self.assertNotIn("CLOCK", p["failed_reads"])

        # The decision uses the re-sampled clock: 09:04:58 is before the hourly slot, 09:05:03 is inside it.
        edge = dt.datetime(2026, 11, 16, 9, 4, 58, tzinfo=UTC)
        before = Fake(); before.posts = []
        M.run(before, edge, 99)
        after = Fake(); after.posts = []
        M.run(after, edge, 99, clock=lambda: edge + dt.timedelta(seconds=5))
        self.assertNotIn(M.HOURLY["workflow"], before.posts)
        self.assertIn(M.HOURLY["workflow"], after.posts)

    def test_post_ambiguous_network_errors_are_never_retried(self):
        import urllib.error
        from unittest import mock

        gh = M.Github("t")
        route = f"/repos/{M.REPO}/actions/workflows/{M.SELF_WORKFLOW}/dispatches"
        for err in (urllib.error.URLError("unknown POST result"), TimeoutError("ambiguous")):
            with self.subTest(error=type(err).__name__):
                with mock.patch.object(M.urllib.request, "urlopen", side_effect=err) as request:
                    with mock.patch.object(M.time, "sleep") as sleep:
                        with self.assertRaises(type(err)):
                            gh._req("POST", route, {"ref": "main", "inputs": {}})
                    self.assertEqual(request.call_count, 1)
                    sleep.assert_not_called()

    def test_native_main_shadow_end_to_end_and_ci_runner_contract(self):
        import io
        from contextlib import redirect_stdout
        from unittest import mock

        class Fake:
            calls = []

            def mode(self):
                return {"mode": "SHADOW"}

            def runs(self, wf):
                return []

            def environment(self):
                return ENV_OK

            def dispatch(self, wf, inputs):
                if wf != M.SELF_WORKFLOW:
                    raise AssertionError("SHADOW_MUST_NOT_DISPATCH_TARGET")
                self.calls.append(wf)

        fake = Fake()
        output = io.StringIO()
        # Pin the Sunday -> Monday timeline, rather than accidentally
        # passing a 'would_dispatch' mutant based on the runner's wall clock.
        fixed = dt.datetime(2026, 11, 16, 1, 45, tzinfo=UTC)
        class FrozenDatetime(dt.datetime):
            @classmethod
            def now(cls, tz=None):
                return fixed.astimezone(tz) if tz is not None else fixed
        with mock.patch.object(M.dt, "datetime", FrozenDatetime):
            with mock.patch.object(M, "Github", return_value=fake):
                with mock.patch.dict(M.os.environ, {"GITHUB_TOKEN": "synthetic-token"}):
                    with redirect_stdout(output):
                        code = M.main([])
        self.assertEqual(code, 0, output.getvalue())
        self.assertEqual(fake.calls, [M.SELF_WORKFLOW])
        self.assertIn('"mode": "SHADOW"', output.getvalue())
        plan = M.json.loads(output.getvalue().split(" ", 1)[1])
        self.assertEqual(plan["dispatch"], [])
        self.assertEqual([item["workflow"] for item in plan["would_dispatch"]],
                         [M.HOURLY["workflow"], M.RECOVERY["workflow"], M.CLOSE_WORKFLOW, M.S1BRIEF["workflow"]])
        self.assertNotIn("synthetic-token", output.getvalue())

        wf = (ROOT / ".github/workflows/master-monday-preflight-gate.yml").read_text(encoding="utf-8")
        self.assertIn("python -m unittest -v tests.orchestration.test_framework_metronome_v1", wf)
        self.assertNotIn("python -m unittest --collect-only -v tests.orchestration.test_framework_metronome_v1", wf)

    def test_workflow_is_bounded_and_minimal(self):
        wf = (ROOT / ".github/workflows/framework-metronome.yml").read_text(encoding="utf-8")
        self.assertIn("environment: framework-metronome", wf)
        self.assertIn("group: framework-metronome", wf)
        self.assertIn("cancel-in-progress: false", wf)
        self.assertIn("actions: write", wf)
        self.assertNotIn("contents: write", wf)
        self.assertNotIn("secrets.", wf)
        self.assertNotIn("framework-market-owner-writer", wf)  # never holds the data writer lock
        self.assertIn("timeout-minutes: 5", wf)



# ---- 2026-12-07 incident: exact, pinned exemption of three permanently unstarted runs (Bridge #212, OQ-11, #2486) ----
REPO_DOC = {"full_name": "Donh91/Investering-Framework-Archive-v1"}


# Literal copy of the three runs as GET actions/runs/<id> returned them on 2026-12-08 and 2026-12-09 (independent of
# the module, so the same tests also run against the pre-fix code; test_pins_match_the_observed_runs ties them).
OBSERVED = {
    47899572581: {"workflow": "entry-signal-ledger.yml", "workflow_id": 338639062,
                  "head_sha": "876c345355cc87bdfd91253b7c86c831739d0c31", "created_at": "2026-12-07T19:12:43Z"},
    47900189397: {"workflow": "s1-tick-brief.yml", "workflow_id": 422174605,
                  "head_sha": "3e65e699a04fa029457f6aa6237d849ac7dc7e9d", "created_at": "2026-12-07T19:21:34Z"},
    47900190765: {"workflow": "framework-metronome.yml", "workflow_id": 419036278,
                  "head_sha": "3e65e699a04fa029457f6aa6237d849ac7dc7e9d", "created_at": "2026-12-07T19:21:35Z"},
}


def incident_row(rid):
    """The run exactly as GET actions/runs/<rid> returned it on 2026-12-08 and 2026-12-09 (fields the guard reads)."""
    pin = OBSERVED[rid]
    return {"id": rid, "name": "x", "path": ".github/workflows/" + pin["workflow"], "workflow_id": pin["workflow_id"],
            "event": "workflow_dispatch", "head_branch": "main", "head_sha": pin["head_sha"], "status": "queued",
            "conclusion": None, "run_attempt": 1, "created_at": pin["created_at"], "updated_at": pin["created_at"],
            "run_started_at": pin["created_at"], "repository": dict(REPO_DOC), "head_repository": dict(REPO_DOC)}


ENTRY, BRIEF, SELF_STUCK = 47899572581, 47900189397, 47900190765
ZERO_JOBS = {"total_count": 0, "jobs": []}
ONE_JOB = {"total_count": 1, "jobs": [{"id": 9, "status": "queued", "run_attempt": 1}]}
INCIDENT_NOW = dt.datetime(2026, 12, 9, 3, 25, tzinfo=UTC)


class IncidentPredicateTest(unittest.TestCase):
    """verify_incident_stuck is the ONE predicate: the metronome and both Entry Signal guards call it."""

    def check(self, row, workflow, jobs=ZERO_JOBS, reread="same", now=INCIDENT_NOW):
        def read_jobs(rid):
            if isinstance(jobs, Exception):
                raise jobs
            return jobs

        def read_run(rid):
            if isinstance(reread, Exception):
                raise reread
            return dict(row) if reread == "same" else reread
        return M.verify_incident_stuck(row, workflow, now, read_jobs, read_run)

    def test_pins_match_the_observed_runs(self):
        self.assertEqual(M.INCIDENT_STUCK_RUNS, OBSERVED)
        self.assertEqual(M.INCIDENT_MIN_AGE, dt.timedelta(hours=6))

    def test_each_real_incident_run_is_exempt_only_in_its_own_workflow(self):
        for rid in (ENTRY, BRIEF, SELF_STUCK):
            wf = OBSERVED[rid]["workflow"]
            with self.subTest(rid=rid):
                self.assertEqual(self.check(incident_row(rid), wf), (True, "EXEMPT"))
                for other in {p["workflow"] for p in OBSERVED.values()} - {wf}:
                    self.assertEqual(self.check(incident_row(rid), other), (False, "WORKFLOW_MISMATCH"))

    def test_any_changed_pinned_field_keeps_the_run_blocking(self):
        wf = "entry-signal-ledger.yml"
        cases = {
            "run_attempt": ((2, "1", True, None), "ATTEMPT_NOT_1"),
            "status": (("waiting", "requested", "pending", "in_progress", "completed", None), "STATUS_NOT_QUEUED"),
            "conclusion": (("cancelled", "success", ""), "CONCLUSION_NOT_NULL"),
            "created_at": (("2026-12-07T19:12:44Z",), "TIMESTAMPS_NOT_INCIDENT"),
            "run_started_at": (("2026-12-07T19:13:00Z", None), "TIMESTAMPS_NOT_INCIDENT"),
            "updated_at": (("2026-12-09T01:00:00Z",), "TIMESTAMPS_NOT_INCIDENT"),
            "path": ((".github/workflows/s1-tick-brief.yml", "dynamic/x"), "WORKFLOW_MISMATCH"),
            "workflow_id": ((422174605, "338639062", None), "WORKFLOW_MISMATCH"),
            "head_sha": (("0" * 40,), "TRIGGER_MISMATCH"),
            "head_branch": (("claude/x", None), "TRIGGER_MISMATCH"),
            "event": (("schedule", "push"), "TRIGGER_MISMATCH"),
            "repository": (({"full_name": "someone/fork"}, None), "REPOSITORY_MISMATCH"),
            "head_repository": (({"full_name": "someone/fork"},), "REPOSITORY_MISMATCH"),
            "id": ((47899572582, "47899572581"), "NOT_PINNED"),
        }
        for field, (values, reason) in cases.items():
            for value in values:
                with self.subTest(field=field, value=value):
                    row = dict(incident_row(ENTRY), **{field: value})
                    self.assertEqual(self.check(row, wf), (False, reason))
        for field in ("conclusion", "run_attempt", "run_started_at", "status"):
            with self.subTest(missing=field):
                row = {k: v for k, v in incident_row(ENTRY).items() if k != field}
                self.assertFalse(self.check(row, wf)[0])
        self.assertEqual(self.check("not a row", wf), (False, "ROW_UNREADABLE"))

    def test_strictly_older_than_six_hours_at_the_decision_clock(self):
        made = dt.datetime(2026, 12, 7, 19, 12, 43, tzinfo=UTC)
        wf = "entry-signal-ledger.yml"
        self.assertEqual(self.check(incident_row(ENTRY), wf, now=made + dt.timedelta(hours=6)),
                         (False, "NOT_OLDER_THAN_6H"))
        self.assertEqual(self.check(incident_row(ENTRY), wf, now=made + dt.timedelta(hours=6, seconds=1)),
                         (True, "EXEMPT"))
        self.assertEqual(self.check(incident_row(ENTRY), wf, now=None), (False, "NOT_OLDER_THAN_6H"))
        self.assertEqual(self.check(incident_row(ENTRY), wf, now=dt.datetime(2026, 12, 9, 3, 25)),
                         (False, "NOT_OLDER_THAN_6H"))   # naive clock: unreadable

    def test_jobs_answer_must_be_complete_and_zero(self):
        wf = "entry-signal-ledger.yml"
        for jobs in (ONE_JOB, {"total_count": 0}, {"jobs": []}, {"total_count": False, "jobs": []},
                     {"total_count": "0", "jobs": []}, {"total_count": 0.0, "jobs": []},
                     {"total_count": 0, "jobs": [{"id": 1}]}, {"total_count": 0, "jobs": None}, [], None):
            with self.subTest(jobs=jobs):
                self.assertEqual(self.check(incident_row(ENTRY), wf, jobs=jobs), (False, "JOBS_NOT_PROVEN_ZERO"))
        self.assertEqual(self.check(incident_row(ENTRY), wf, jobs=TimeoutError("budget")),
                         (False, "JOBS_UNREAD:TimeoutError"))

    def test_reread_after_jobs_must_show_the_same_stuck_run(self):
        wf = "entry-signal-ledger.yml"
        row = incident_row(ENTRY)
        for change, reason in (({"run_attempt": 2}, "REREAD_ATTEMPT_NOT_1"),
                               ({"status": "in_progress"}, "REREAD_STATUS_NOT_QUEUED"),
                               ({"updated_at": "2026-12-09T03:24:00Z"}, "REREAD_TIMESTAMPS_NOT_INCIDENT"),
                               ({"conclusion": "cancelled"}, "REREAD_CONCLUSION_NOT_NULL")):
            with self.subTest(change=change):
                self.assertEqual(self.check(row, wf, reread=dict(row, **change)), (False, reason))
        self.assertEqual(self.check(row, wf, reread=OSError("502")), (False, "RUN_REREAD_UNREAD:OSError"))
        self.assertEqual(self.check(row, wf, reread=None), (False, "REREAD_ROW_UNREADABLE"))
        # a field outside the pin that still changed between the two reads (e.g. a different name) is ambiguity
        self.assertEqual(self.check(dict(row, path=row["path"]), wf, reread=dict(row)), (True, "EXEMPT"))

    def test_no_age_rule_for_any_other_run(self):
        ancient = {"id": 5, "status": "queued", "conclusion": None, "created_at": "2026-01-01T00:00:00Z",
                   "run_started_at": "2026-01-01T00:00:00Z", "updated_at": "2026-01-01T00:00:00Z", "run_attempt": 1}
        self.assertTrue(M.any_active([ancient]))
        self.assertEqual(M.incident_census([ancient], "SELF", M.SELF_WORKFLOW, INCIDENT_NOW,
                                           lambda r: ZERO_JOBS, lambda r: ancient), (set(), []))
        self.assertFalse(hasattr(M, "STUCK_UNSTARTED_AFTER"))


class IncidentFakeGithub:
    """The metronome's client surface, offline; jobs/run answers per run id. SHADOW by default, so the only dispatch
    is the loop's own next tick (the loop rule under test); the S1 brief cases run ACTIVE."""

    def __init__(self, runs=None, jobs=None, rerun=None, mode="SHADOW"):
        self.runs_by_wf, self.jobs_by_id, self.rerun_by_id, self.mode_name = runs or {}, jobs or {}, rerun or {}, mode
        self.calls, self.reads = [], []

    def mode(self):
        return {"mode": self.mode_name}

    def environment(self):
        return ENV_OK

    def runs(self, wf):
        return [dict(r) for r in self.runs_by_wf.get(wf, [])]

    def jobs_document(self, rid, attempt):
        self.reads.append(("jobs", rid, attempt))
        answer = self.jobs_by_id.get(rid, ZERO_JOBS)
        if isinstance(answer, Exception):
            raise answer
        return answer

    def run_document(self, rid):
        self.reads.append(("run", rid))
        answer = self.rerun_by_id.get(rid)
        if answer is None:
            return incident_row(rid)
        if isinstance(answer, Exception):
            raise answer
        return answer

    def jobs(self, rid, attempt):
        return []

    def log(self, job_id):
        return ""

    def dispatch(self, wf, inputs):
        self.calls.append(wf)


class IncidentMetronomeRunTest(unittest.TestCase):
    """run(): the incident runs free the SELF loop and the S1 brief, and nothing else."""

    NOW = dt.datetime(2026, 12, 9, 3, 7, tzinfo=UTC)   # :07, S1BRIEF not yet due; :21 for the brief cases
    BRIEF_NOW = dt.datetime(2026, 12, 9, 3, 21, tzinfo=UTC)

    def tick(self, gh, now=None):
        return M.run(gh, now or self.NOW, 99)

    def test_known_self_hanger_lets_exactly_one_loop_continue(self):
        gh = IncidentFakeGithub(runs={M.SELF_WORKFLOW: [run(self.NOW, "in_progress", rid=99), incident_row(SELF_STUCK)]})
        p = self.tick(gh)
        self.assertEqual((p["next_tick"], p["next_tick_reason"]), (True, "LOOP_CONTINUES"))
        self.assertEqual(gh.calls.count(M.SELF_WORKFLOW), 1)
        self.assertEqual(p["incident_stuck_runs"],
                         ["INCIDENT_STUCK_RUN_EXEMPT run_id=47900190765 census=SELF workflow=framework-metronome.yml"])
        self.assertEqual(gh.reads, [("jobs", SELF_STUCK, 1), ("run", SELF_STUCK)])   # jobs first, then the re-read
        # next tick: the loop's own new queued run is a normal run and blocks a second loop
        nxt = run(self.NOW + dt.timedelta(minutes=10), "queued", rid=100)
        gh2 = IncidentFakeGithub(runs={M.SELF_WORKFLOW: [run(self.NOW, "in_progress", rid=101), nxt,
                                                          incident_row(SELF_STUCK)]})
        p2 = self.tick(gh2, self.NOW + dt.timedelta(minutes=11))
        self.assertEqual((p2["next_tick"], p2["next_tick_reason"]), (False, "ANOTHER_METRONOME_RUN_ACTIVE"))
        self.assertEqual(gh2.calls, [])

    def test_known_brief_hanger_lets_exactly_one_brief_run(self):
        gh = IncidentFakeGithub(runs={M.S1BRIEF["workflow"]: [incident_row(BRIEF)]}, mode="ACTIVE")
        p = self.tick(gh, self.BRIEF_NOW)
        self.assertEqual(p["targets"]["S1BRIEF"], "DUE")
        self.assertEqual(gh.calls.count("s1-tick-brief.yml"), 1)
        self.assertIn("INCIDENT_STUCK_RUN_EXEMPT run_id=47900189397 census=S1BRIEF workflow=s1-tick-brief.yml",
                      p["incident_stuck_runs"])
        # the brief it dispatched now serves the hour: no second brief
        served = dict(run(self.BRIEF_NOW, "queued", rid=200), event="workflow_dispatch")
        gh2 = IncidentFakeGithub(runs={M.S1BRIEF["workflow"]: [served, incident_row(BRIEF)]}, mode="ACTIVE")
        p2 = self.tick(gh2, self.BRIEF_NOW + dt.timedelta(minutes=10))
        self.assertEqual(p2["targets"]["S1BRIEF"], "TARGET_ACTIVE")
        self.assertNotIn("s1-tick-brief.yml", gh2.calls)

    def test_every_unproven_case_keeps_blocking(self):
        mine = run(self.NOW, "in_progress", rid=99)
        cases = {
            "legit_retry": dict(runs={M.SELF_WORKFLOW: [mine, dict(incident_row(SELF_STUCK), run_attempt=2)]}),
            "job_created": dict(runs={M.SELF_WORKFLOW: [mine, incident_row(SELF_STUCK)]}, jobs={SELF_STUCK: ONE_JOB}),
            "waiting": dict(runs={M.SELF_WORKFLOW: [mine, dict(incident_row(SELF_STUCK), status="waiting")]}),
            "jobs_error": dict(runs={M.SELF_WORKFLOW: [mine, incident_row(SELF_STUCK)]},
                               jobs={SELF_STUCK: TimeoutError("READ_BUDGET_EXCEEDED")}),
            "jobs_incomplete": dict(runs={M.SELF_WORKFLOW: [mine, incident_row(SELF_STUCK)]},
                                    jobs={SELF_STUCK: {"total_count": 0}}),
            "race_reread_attempt": dict(runs={M.SELF_WORKFLOW: [mine, incident_row(SELF_STUCK)]},
                                        rerun={SELF_STUCK: dict(incident_row(SELF_STUCK), run_attempt=2)}),
            "race_reread_started": dict(runs={M.SELF_WORKFLOW: [mine, incident_row(SELF_STUCK)]},
                                        rerun={SELF_STUCK: dict(incident_row(SELF_STUCK), status="in_progress",
                                                                run_started_at="2026-12-09T03:06:59Z")}),
            # the Entry run is pinned to entry-signal-ledger.yml: in the metronome's own census it proves nothing
            "wrong_workflow": dict(runs={M.SELF_WORKFLOW: [mine, dict(incident_row(ENTRY))]}),
            "old_unpinned": dict(runs={M.SELF_WORKFLOW: [mine, dict(run(self.NOW - dt.timedelta(days=3), "queued", rid=7))]}),
        }
        for name, kw in cases.items():
            with self.subTest(case=name):
                gh = IncidentFakeGithub(**kw)
                p = self.tick(gh)
                self.assertEqual((p["next_tick"], p["next_tick_reason"]), (False, "ANOTHER_METRONOME_RUN_ACTIVE"))
                self.assertEqual(gh.calls, [])
        # S1 brief: an unproven hanger still holds TARGET_ACTIVE
        gh = IncidentFakeGithub(runs={M.S1BRIEF["workflow"]: [incident_row(BRIEF)]}, jobs={BRIEF: ONE_JOB}, mode="ACTIVE")
        self.assertEqual(self.tick(gh, self.BRIEF_NOW)["targets"]["S1BRIEF"], "TARGET_ACTIVE")

    def test_hanger_never_frees_another_active_run_or_target(self):
        mine = run(self.NOW, "in_progress", rid=99)
        other = run(self.NOW - dt.timedelta(minutes=3), "queued", rid=100)
        gh = IncidentFakeGithub(runs={M.SELF_WORKFLOW: [mine, incident_row(SELF_STUCK), other]})
        self.assertEqual(self.tick(gh)["next_tick_reason"], "ANOTHER_METRONOME_RUN_ACTIVE")   # one loop, still
        # a pinned id in a target census the metronome does not verify (HOURLY) is never exempt there
        hourly = dict(incident_row(SELF_STUCK), path=".github/workflows/hourly-sequence-capture.yml")
        gh = IncidentFakeGithub(runs={M.SELF_WORKFLOW: [mine], M.HOURLY["workflow"]: [hourly]})
        p = self.tick(gh)
        self.assertEqual(p["targets"]["HOURLY"], "TARGET_ACTIVE")
        self.assertEqual([r for r in gh.reads], [])   # no verification reads outside SELF and S1BRIEF

    def test_failed_census_read_never_verifies_or_exempts(self):
        class Broken(IncidentFakeGithub):
            def runs(self, wf):
                if wf == M.SELF_WORKFLOW:
                    raise TimeoutError("READ_BUDGET_EXCEEDED")
                return super().runs(wf)
        gh = Broken(runs={M.S1BRIEF["workflow"]: [incident_row(BRIEF)]})
        p = self.tick(gh, self.BRIEF_NOW)
        self.assertEqual(p["next_tick_reason"], "LOOP_SAFETY_READ_UNVERIFIED")
        self.assertEqual(p["dispatch"], [])
        self.assertEqual(gh.calls, [])

    def test_client_allows_only_the_exact_run_reread_route(self):
        gh = M.Github("t")
        allowed = f"/repos/{M.REPO}/actions/runs/47900190765"
        self.assertTrue(re.fullmatch(r"/repos/[^/]+/[^/]+/actions/runs/\d{1,20}", allowed))
        for method, route in (("GET", allowed + "/logs"), ("GET", allowed + "/cancel"), ("POST", allowed + "/cancel"),
                              ("POST", allowed + "/force-cancel"), ("DELETE", allowed), ("GET", allowed + "?x=1"),
                              ("GET", f"/repos/Donh91/Investering-Framework-Vault/actions/runs/1")):
            with self.subTest(method=method, route=route):
                with self.assertRaises(ValueError):
                    gh._req(method, route)


# ---- the two real Entry Signal handoff guards, executed with bash against a fake `gh` (offline fixtures) ----
GUARDS = {"hourly": ".github/workflows/hourly-sequence-capture.yml",
          "rich_breadth": ".github/workflows/rich-breadth-checkpoint.yml"}
FAKE_GH = r"""#!{python}
import json, os, subprocess, sys
fx = json.load(open(os.environ["FAKE_GH_FIXTURE"]))
args = sys.argv[1:]
with open(os.environ["FAKE_GH_LOG"], "a") as log:
    log.write(json.dumps(args) + "\n")
if args[:2] == ["workflow", "run"]:
    sys.exit(0)
if args[:2] == ["run", "list"]:          # the pre-fix guards: gh's --json/--jq, emulated with the real jq
    limit = int(args[args.index("--limit") + 1])
    rows = [{{"status": r["status"], "createdAt": r["created_at"], "databaseId": r["id"]}}
            for r in fx["api"]["RUNS"][0]["workflow_runs"][:limit]]
    out = subprocess.run(["jq", "-c", args[args.index("--jq") + 1]], input=json.dumps(rows), capture_output=True, text=True)
    sys.stdout.write(out.stdout); sys.stderr.write(out.stderr); sys.exit(out.returncode)
if args and args[0] == "api":
    endpoint = args[-1]
    status = endpoint.split("status=")[1].split("&")[0] if "status=" in endpoint else None
    key = (("RUNS:" + status if status else "RUNS") if "/actions/workflows/" in endpoint
           else "JOBS:" + endpoint.split("/")[-4] if "/jobs" in endpoint else "RUN:" + endpoint.rsplit("/", 1)[-1])
    if status and key not in fx["api"]:  # GitHub's status filter over the same runs, unless a case overrides it
        page = fx["api"]["RUNS"][0]
        rows = [r for r in page["workflow_runs"] if r.get("status") == status] if isinstance(page, dict) else []
        fx["api"][key] = [page if not isinstance(page, dict) else {{"total_count": len(rows), "workflow_runs": rows}}]
    state = os.environ["FAKE_GH_LOG"] + ".n." + key.replace(":", "_")
    n = int(open(state).read()) if os.path.exists(state) else 0
    open(state, "w").write(str(n + 1))
    seq = fx["api"].get(key, ["ERROR"])
    answer = seq[min(n, len(seq) - 1)]
    if answer == "ERROR":
        sys.stderr.write("HTTP 502: Bad Gateway\n"); sys.exit(1)
    print(json.dumps(answer)); sys.exit(0)
sys.exit(3)
"""


def guard_script(path):
    """The guard text of the real workflow step: from the `active=$(` line to the end of that run block."""
    lines = (ROOT / path).read_text().splitlines()
    start = next(i for i, line in enumerate(lines) if "entry-signal-ledger.yml" in line and "active=$(" in line)
    indent = len(lines[start]) - len(lines[start].lstrip())
    block = []
    for line in lines[start:]:
        if line.strip() and len(line) - len(line.lstrip()) < indent:
            break
        block.append(line[indent:])
    return "set -euo pipefail\n" + "\n".join(block).rstrip() + "\n"


def runs_page(*rows):
    return {"total_count": len(rows), "workflow_runs": [dict(r) for r in rows]}


class EntrySignalGuardShellTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        import sys
        import tempfile
        cls.tmp = tempfile.TemporaryDirectory()
        cls.bin = pathlib.Path(cls.tmp.name) / "bin"
        cls.bin.mkdir()
        (cls.bin / "gh").write_text(FAKE_GH.format(python=sys.executable))
        (cls.bin / "python3").symlink_to(sys.executable)
        (cls.bin / "gh").chmod(0o755)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def guard(self, name, api):
        import json
        import os
        import subprocess
        import tempfile
        work = pathlib.Path(tempfile.mkdtemp(dir=self.tmp.name))
        (work / "fx.json").write_text(json.dumps({"api": api}))
        env = dict(os.environ, PATH=f"{self.bin}:{os.environ['PATH']}", GH_TOKEN="offline-fixture",
                   GITHUB_RUN_ID="123", FAKE_GH_FIXTURE=str(work / "fx.json"), FAKE_GH_LOG=str(work / "gh.log"))
        out = subprocess.run(["bash", "-c", guard_script(GUARDS[name])], cwd=ROOT, env=env, capture_output=True,
                             text=True, timeout=60)
        calls = [json.loads(line) for line in (work / "gh.log").read_text().splitlines()] if (work / "gh.log").exists() else []
        dispatched = [c for c in calls if c[:2] == ["workflow", "run"]]
        return out, dispatched, calls

    def assert_blocked(self, api, count=1):
        for name in GUARDS:
            with self.subTest(guard=name):
                out, dispatched, _ = self.guard(name, api)
                self.assertEqual(out.returncode, 0, out.stderr)
                self.assertEqual(dispatched, [], out.stdout + out.stderr)
                self.assertIn("ALREADY_ACTIVE count=%d" % count, out.stdout)

    def assert_dispatched_once(self, api):
        for name in GUARDS:
            with self.subTest(guard=name):
                out, dispatched, _ = self.guard(name, api)
                self.assertEqual(out.returncode, 0, out.stderr)
                self.assertEqual(dispatched, [["workflow", "run", "entry-signal-ledger.yml", "--ref", "main"]])
                self.assertIn("DISPATCHED source_", out.stdout)

    def test_both_guards_run_the_same_census_line(self):
        hourly = (ROOT / GUARDS["hourly"]).read_text()
        self.assertEqual(guard_script(GUARDS["hourly"]).splitlines()[1],
                         "active=$(python3 scripts/orchestration/workflow_active_count_v1.py --workflow entry-signal-ledger.yml)")
        self.assertEqual(guard_script(GUARDS["hourly"]).splitlines()[1], guard_script(GUARDS["rich_breadth"]).splitlines()[1])
        # the hourly step is ONLY this guard (whole step executed), and both use set -euo pipefail
        self.assertIn("        run: |\n          set -euo pipefail\n          active=$(python3 scripts/orchestration/"
                      "workflow_active_count_v1.py --workflow entry-signal-ledger.yml)\n", hourly)
        self.assertNotIn("gh run list --workflow entry-signal-ledger.yml", hourly)

    def test_known_entry_hanger_lets_exactly_one_normal_run_through(self):
        stuck = incident_row(ENTRY)
        api = {"RUNS": [runs_page(stuck)], f"JOBS:{ENTRY}": [ZERO_JOBS], f"RUN:{ENTRY}": [stuck]}
        self.assert_dispatched_once(api)
        out, _, calls = self.guard("hourly", api)
        self.assertIn("INCIDENT_STUCK_RUN_EXEMPT run_id=47899572581 census=GUARD workflow=entry-signal-ledger.yml", out.stderr)
        # complete census first, then the jobs read for attempt 1, then the re-read of the exact run; nothing else
        base = f"repos/{M.REPO}/actions/workflows/entry-signal-ledger.yml/runs"
        self.assertEqual([c[-1] for c in calls if c[0] == "api"], [f"{base}?per_page=20"] + [
            f"{base}?status={st}&per_page=100"
            for st in ("queued", "in_progress", "waiting", "requested", "pending", "action_required")] + [
            f"repos/{M.REPO}/actions/runs/{ENTRY}/attempts/1/jobs?per_page=30",
            f"repos/{M.REPO}/actions/runs/{ENTRY}"])
        # the next cycle: the run just dispatched is queued and blocks a second one
        fresh = {"id": 48200000000, "status": "queued", "created_at": "2026-12-09T03:05:12Z", "conclusion": None}
        self.assert_blocked({"RUNS": [runs_page(fresh, stuck)], f"JOBS:{ENTRY}": [ZERO_JOBS], f"RUN:{ENTRY}": [stuck]})

    def test_normal_census_behaviour_is_unchanged(self):
        done = {"id": 1, "status": "completed", "conclusion": "success", "created_at": "2026-12-09T02:05:00Z"}
        self.assert_dispatched_once({"RUNS": [runs_page()]})
        self.assert_dispatched_once({"RUNS": [runs_page(done)]})
        for status in ("in_progress", "queued", "pending", "waiting", "requested", "action_required"):
            with self.subTest(status=status):
                self.assert_blocked({"RUNS": [runs_page(done, dict(done, id=2, status=status, conclusion=None))]})

    def test_every_unproven_hanger_case_stays_blocked(self):
        stuck = incident_row(ENTRY)
        base = {"RUNS": [runs_page(stuck)], f"JOBS:{ENTRY}": [ZERO_JOBS], f"RUN:{ENTRY}": [stuck]}
        old = {"id": 47000000001, "status": "queued", "conclusion": None, "run_attempt": 1,
               "created_at": "2026-12-01T00:00:00Z", "run_started_at": "2026-12-01T00:00:00Z",
               "updated_at": "2026-12-01T00:00:00Z"}
        cases = {
            "old_run_legit_retry": dict(base, RUNS=[runs_page(dict(stuck, run_attempt=2))]),
            "job_already_created": dict(base, **{f"JOBS:{ENTRY}": [ONE_JOB]}),
            "waiting": dict(base, RUNS=[runs_page(dict(stuck, status="waiting"))]),
            "jobs_read_error": dict(base, **{f"JOBS:{ENTRY}": ["ERROR"]}),
            "jobs_incomplete_no_jobs": dict(base, **{f"JOBS:{ENTRY}": [{"total_count": 0}]}),
            "jobs_incomplete_no_count": dict(base, **{f"JOBS:{ENTRY}": [{"jobs": []}]}),
            "wrong_workflow": dict(base, RUNS=[runs_page(dict(incident_row(BRIEF)))],
                                   **{f"JOBS:{BRIEF}": [ZERO_JOBS], f"RUN:{BRIEF}": [incident_row(BRIEF)]}),
            "race_attempt_changed": dict(base, **{f"RUN:{ENTRY}": [dict(stuck, run_attempt=2)]}),
            "race_now_running": dict(base, **{f"RUN:{ENTRY}": [dict(stuck, status="in_progress",
                                                                     run_started_at="2026-12-09T03:00:00Z")]}),
            "reread_error": dict(base, **{f"RUN:{ENTRY}": ["ERROR"]}),
            "old_unpinned_queued_run": {"RUNS": [runs_page(old)]},
        }
        for case, api in cases.items():
            with self.subTest(case=case):
                self.assert_blocked(api)

    def test_active_run_older_than_the_newest_20_still_blocks(self):
        # 1859 runs: the newest 20 are completed, an older run is still in progress (only the status census sees it)
        newest = [{"id": 48300000000 - i, "status": "completed", "conclusion": "success",
                   "created_at": "2026-12-09T02:%02d:00Z" % i} for i in range(20)]
        older = {"id": 48000000000, "status": "in_progress", "conclusion": None, "created_at": "2026-12-08T09:00:00Z"}
        self.assert_blocked({"RUNS": [{"total_count": 1859, "workflow_runs": newest}],
                             "RUNS:in_progress": [{"total_count": 1, "workflow_runs": [older]}]})
        # a status page that cannot hold all its runs is an incomplete census: the step stops, nothing dispatched
        many = [dict(older, id=48000000000 + i, status="queued") for i in range(100)]
        for name in GUARDS:
            with self.subTest(guard=name):
                out, dispatched, _ = self.guard(name, {"RUNS": [{"total_count": 1859, "workflow_runs": newest}],
                                                       "RUNS:queued": [{"total_count": 101, "workflow_runs": many}]})
                self.assertNotEqual(out.returncode, 0)
                self.assertEqual(dispatched, [])
                self.assertIn("WORKFLOW_ACTIVE_COUNT_UNREAD", out.stderr)

    def test_unreadable_census_stops_the_step_before_any_dispatch(self):
        good = incident_row(ENTRY)
        for case, api in {"runs_http_error": {"RUNS": ["ERROR"]},
                          "count_contradiction": {"RUNS": [{"total_count": 5, "workflow_runs": [good]}]},
                          "row_without_created_at": {"RUNS": [runs_page({"id": 3, "status": "queued"})]},
                          "row_without_status": {"RUNS": [runs_page({"id": 3, "created_at": "2026-12-09T00:00:00Z"})]},
                          "not_a_page": {"RUNS": [[]]},
                          "status_page_error": {"RUNS": [runs_page()], "RUNS:waiting": ["ERROR"]},
                          "status_page_contradiction": {"RUNS": [runs_page()],
                                                        "RUNS:pending": [{"total_count": 2, "workflow_runs": []}]}}.items():
            for name in GUARDS:
                with self.subTest(case=case, guard=name):
                    out, dispatched, _ = self.guard(name, api)
                    self.assertNotEqual(out.returncode, 0)
                    self.assertEqual(dispatched, [])
                    self.assertIn("WORKFLOW_ACTIVE_COUNT_UNREAD", out.stderr)


    def test_census_page_contradictions_are_unread_not_zero(self):
        done = {"id": 7, "status": "completed", "conclusion": "success", "created_at": "2026-12-09T02:05:00Z"}
        queued = {"id": 8, "status": "queued", "conclusion": None, "created_at": "2026-12-09T02:06:00Z"}
        cases = {
            # a status=queued page that returns a completed row: the filter answer contradicts itself
            "filter_returns_completed_row": {"RUNS": [runs_page()], "RUNS:queued": [runs_page(done)]},
            "filter_returns_other_status": {"RUNS": [runs_page()], "RUNS:waiting": [runs_page(queued)]},
            "duplicate_id_within_newest_page": {"RUNS": [runs_page(done, dict(done))]},
            "duplicate_id_within_status_page": {"RUNS": [runs_page()],
                                                "RUNS:queued": [runs_page(queued, dict(queued))]},
            "id_zero": {"RUNS": [runs_page(dict(done, id=0))]},
            "negative_id": {"RUNS": [runs_page(dict(done, id=-4))]},
        }
        for case, api in cases.items():
            for name in GUARDS:
                with self.subTest(case=case, guard=name):
                    out, dispatched, _ = self.guard(name, api)
                    self.assertNotEqual(out.returncode, 0)
                    self.assertEqual(dispatched, [])
                    self.assertIn("WORKFLOW_ACTIVE_COUNT_UNREAD", out.stderr)

    def test_census_page_controls_that_stay_valid(self):
        done = {"id": 7, "status": "completed", "conclusion": "success", "created_at": "2026-12-09T02:05:00Z"}
        approval = dict(done, id=9, conclusion="action_required")
        running = {"id": 8, "status": "in_progress", "conclusion": None, "created_at": "2026-12-09T02:06:00Z"}
        # GitHub's action_required filter matches the conclusion: a completed row there is not a contradiction
        self.assert_dispatched_once({"RUNS": [runs_page(done)], "RUNS:action_required": [runs_page(approval)]})
        # the same active run seen by the newest page AND its status page is one run, still blocking
        self.assert_blocked({"RUNS": [runs_page(running, done)], "RUNS:in_progress": [runs_page(running)]})


# ---- the shell callers: only a clean decimal count may decide (stub helper output, real bash branches) ----
class EntrySignalGuardCountShapeTest(unittest.TestCase):

    def run_with_helper_output(self, name, output, code=0):
        import json
        import os
        import subprocess
        import sys
        import tempfile
        work = pathlib.Path(tempfile.mkdtemp())
        (work / "python3").write_text("#!/bin/sh\nprintf '%%s' \"$FAKE_ACTIVE\"\nexit %d\n" % code)
        (work / "python3").chmod(0o755)
        (work / "gh").write_text(FAKE_GH.format(python=sys.executable))
        (work / "gh").chmod(0o755)
        (work / "fx.json").write_text(json.dumps({"api": {}}))
        env = dict(os.environ, PATH=f"{work}:{os.environ['PATH']}", GH_TOKEN="offline-fixture", GITHUB_RUN_ID="123",
                   FAKE_ACTIVE=output, FAKE_GH_FIXTURE=str(work / "fx.json"), FAKE_GH_LOG=str(work / "gh.log"))
        out = subprocess.run(["bash", "-c", guard_script(GUARDS[name])], cwd=ROOT, env=env, capture_output=True,
                             text=True, timeout=60)
        calls = [json.loads(line) for line in (work / "gh.log").read_text().splitlines()] if (work / "gh.log").exists() else []
        return out, [c for c in calls if c[:2] == ["workflow", "run"]]

    def test_malformed_count_stops_the_step_without_dispatch(self):
        for output in ("", "abc", "1\n2", "-1", "01", "+1", "1 ", " 1", "0x1", "1.0", "\n"):
            for name in GUARDS:
                with self.subTest(output=output, guard=name):
                    out, dispatched = self.run_with_helper_output(name, output)
                    self.assertEqual(out.returncode, 2, out.stdout + out.stderr)
                    self.assertEqual(dispatched, [])
                    self.assertIn("ENTRY_SIGNAL_ACTIVE_COUNT_INVALID", out.stderr)

    def test_clean_counts_keep_their_branches(self):
        for name in GUARDS:
            with self.subTest(guard=name):
                out, dispatched = self.run_with_helper_output(name, "0")
                self.assertEqual((out.returncode, len(dispatched)), (0, 1), out.stderr)
                for output in ("1", "3", "99999999999999999999999"):   # huge: nonzero without integer conversion
                    out, dispatched = self.run_with_helper_output(name, output)
                    self.assertEqual((out.returncode, dispatched), (0, []), out.stderr)
                    self.assertIn("ALREADY_ACTIVE count=%s" % output, out.stdout)
                out, dispatched = self.run_with_helper_output(name, "", code=2)   # helper failure: set -e stops
                self.assertNotEqual(out.returncode, 0)
                self.assertEqual(dispatched, [])


if __name__ == "__main__":
    unittest.main()

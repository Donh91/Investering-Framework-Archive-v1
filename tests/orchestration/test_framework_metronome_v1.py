"""Tests for the framework metronome (pure decision + allowlists + loop safety)."""
import datetime as dt
import pathlib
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


def unstarted(created, status="queued", rid=47900190765, started="same"):
    """A run row as GitHub returns it for a run that never started: run_started_at equals created_at."""
    row = run(created, status, rid=rid)
    if started == "same":
        row["run_started_at"] = row["created_at"]
    elif started is not None:
        row["run_started_at"] = started
    return row


class StuckUnstartedRunTest(unittest.TestCase):
    """2026-12-07 19:12-19:21Z: GitHub left three dispatched runs in its pre-queue "requested" state for good (API
    status queued, 0 jobs, run_started_at == created_at) and refused to cancel (409) or delete (403) them. The
    metronome counted its own stuck run 47900190765 as ANOTHER_METRONOME_RUN_ACTIVE and its loop died
    (Bridge #212/7527633790). A never-started run older than 6 h no longer counts as active, and is never skipped
    silently."""

    NOW = dt.datetime(2026, 12, 8, 10, 7, tzinfo=UTC)
    # The real stuck row of the metronome itself, as GET actions/runs/47900190765 returned it on 2026-12-08.
    REAL = {"id": 47900190765, "status": "queued", "conclusion": None, "event": "workflow_dispatch",
            "head_branch": "main", "created_at": "2026-12-07T19:21:35Z", "run_started_at": "2026-12-07T19:21:35Z",
            "updated_at": "2026-12-07T19:21:35Z", "run_attempt": 1}

    def test_stuck_unstarted_run_older_than_6h_no_longer_blocks(self):
        mine = run(self.NOW, "in_progress", rid=99)
        p = plan(self.NOW, self_runs=[mine, dict(self.REAL)])
        self.assertTrue(p["next_tick"])
        self.assertEqual(p["next_tick_reason"], "LOOP_CONTINUES")
        self.assertEqual(M.STUCK_UNSTARTED_AFTER, dt.timedelta(hours=6))
        old = self.NOW - dt.timedelta(hours=6, seconds=1)
        for status in ("queued", "requested", "pending"):
            for started in ("same", None, ""):
                with self.subTest(status=status, started=started):
                    row = unstarted(old, status, rid=100, started=started)
                    if started is None:
                        self.assertNotIn("run_started_at", row)
                    self.assertFalse(M.any_active([row], now=self.NOW))
                    self.assertTrue(plan(self.NOW, self_runs=[mine, row])["next_tick"])
                    self.assertEqual(plan(self.NOW, hourly=[row])["targets"]["HOURLY"], "DUE")
                    self.assertEqual(plan(self.NOW.replace(minute=36), recovery=[row])["targets"]["RECOVERY"], "DUE")
                    self.assertEqual(plan(self.NOW.replace(minute=32), s1brief=[row])["targets"]["S1BRIEF"], "DUE")
        # exactly 6 h is not yet "more than 6 h": it still blocks
        edge = unstarted(self.NOW - dt.timedelta(hours=6), rid=100)
        self.assertTrue(M.any_active([edge], now=self.NOW))
        self.assertEqual(plan(self.NOW, self_runs=[mine, edge])["next_tick_reason"], "ANOTHER_METRONOME_RUN_ACTIVE")

    def test_stuck_run_frees_every_guard_that_reads_any_active(self):
        stuck = unstarted(dt.datetime(2026, 11, 15, 9, 0, tzinfo=UTC), rid=5)
        sun = dt.datetime(2026, 11, 15, 22, 36, tzinfo=UTC)          # 23:36 CET Sunday
        self.assertEqual(plan(sun, close=[stuck])["targets"]["PRECLOSE"], "DUE")
        mon = dt.datetime(2026, 11, 16, 1, 41, tzinfo=UTC)           # 02:41 CET Monday
        self.assertEqual(plan(mon, monday=[stuck])["targets"]["MONDAY"], "DUE")
        self.assertEqual(plan(mon.replace(minute=6), close=[stuck])["targets"]["FINAL"], "DUE")
        exec_now = dt.datetime(2026, 11, 16, 1, 45, tzinfo=UTC)
        self.assertNotEqual(M.s1exec_due(exec_now, [], [stuck])[1], "TARGET_ACTIVE")
        self.assertEqual(M.s1exec_due(exec_now, [], [unstarted(exec_now - dt.timedelta(hours=1))])[1], "TARGET_ACTIVE")

    def test_queued_run_5h_old_still_blocks(self):
        five = unstarted(self.NOW - dt.timedelta(hours=5), rid=100)
        self.assertTrue(M.any_active([five], now=self.NOW))
        self.assertEqual(plan(self.NOW, hourly=[five])["targets"]["HOURLY"], "TARGET_ACTIVE")
        p = plan(self.NOW, self_runs=[run(self.NOW, "in_progress", rid=99), five])
        self.assertFalse(p["next_tick"])
        self.assertEqual(p["next_tick_reason"], "ANOTHER_METRONOME_RUN_ACTIVE")
        self.assertEqual(p["stuck_unstarted_ignored"], [])

    def test_in_progress_run_of_any_age_blocks(self):
        for started in ("same", None):
            with self.subTest(started=started):
                ancient = unstarted(self.NOW - dt.timedelta(days=30), "in_progress", rid=100, started=started)
                self.assertTrue(M.any_active([ancient], now=self.NOW))
                self.assertEqual(plan(self.NOW, hourly=[ancient])["targets"]["HOURLY"], "TARGET_ACTIVE")
                self.assertEqual(plan(self.NOW, self_runs=[ancient])["next_tick_reason"], "ANOTHER_METRONOME_RUN_ACTIVE")

    def test_waiting_run_of_any_age_blocks(self):
        # environment wait timers and approvals can legitimately hold a run in "waiting" for a long time
        waiting = unstarted(self.NOW - dt.timedelta(days=2), "waiting", rid=100)
        self.assertTrue(M.any_active([waiting], now=self.NOW))
        self.assertEqual(plan(self.NOW, hourly=[waiting])["targets"]["HOURLY"], "TARGET_ACTIVE")
        self.assertEqual(plan(self.NOW, self_runs=[waiting])["next_tick_reason"], "ANOTHER_METRONOME_RUN_ACTIVE")

    def test_started_run_blocks_even_if_old_and_queued(self):
        created = self.NOW - dt.timedelta(hours=10)
        started = (created + dt.timedelta(minutes=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
        requeued = unstarted(created, "queued", rid=100, started=started)
        self.assertTrue(M.any_active([requeued], now=self.NOW))
        self.assertEqual(plan(self.NOW, hourly=[requeued])["targets"]["HOURLY"], "TARGET_ACTIVE")
        self.assertEqual(plan(self.NOW, self_runs=[requeued])["next_tick_reason"], "ANOTHER_METRONOME_RUN_ACTIVE")

    def test_unreadable_clock_or_no_now_keeps_counting(self):
        # an unreadable created_at or run_started_at is never read as "stuck": it suppresses, never doubles
        old = self.NOW - dt.timedelta(hours=10)
        for row in (dict(unstarted(old), created_at="not-a-time"), dict(unstarted(old), run_started_at="?"),
                    dict(unstarted(old), created_at=None), {k: v for k, v in unstarted(old).items() if k != "created_at"}):
            with self.subTest(row=row):
                self.assertTrue(M.any_active([row], now=self.NOW))
        # without a clock there is no age bound (the old rule)
        self.assertTrue(M.any_active([dict(self.REAL)], now=None))

    def test_stuck_unstarted_ignored_marker_is_emitted(self):
        mine = run(self.NOW, "in_progress", rid=99)
        hourly = dict(self.REAL, id=47899572581, created_at="2026-12-07T19:12:43Z", run_started_at="2026-12-07T19:12:43Z")
        p = plan(self.NOW, self_runs=[mine, dict(self.REAL)], hourly=[hourly])
        self.assertEqual(p["stuck_unstarted_ignored"], [
            "STUCK_UNSTARTED_IGNORED run_id=47899572581 census=HOURLY status=queued created_at=2026-12-07T19:12:43Z",
            "STUCK_UNSTARTED_IGNORED run_id=47900190765 census=SELF status=queued created_at=2026-12-07T19:21:35Z",
        ])
        # fresh, in_progress, waiting and started runs are not stuck and get no marker
        fresh = [unstarted(self.NOW - dt.timedelta(hours=5), rid=1), unstarted(self.NOW - dt.timedelta(days=3), "in_progress", rid=2),
                 unstarted(self.NOW - dt.timedelta(days=3), "waiting", rid=3),
                 unstarted(self.NOW - dt.timedelta(hours=9), rid=4, started="2026-12-08T01:10:00Z")]
        self.assertEqual(plan(self.NOW, hourly=fresh)["stuck_unstarted_ignored"], [])

        # end to end: the tick line printed by main() carries the marker, and the loop goes on
        import io
        from contextlib import redirect_stdout
        from unittest import mock
        real = dict(self.REAL)

        class Fake:
            calls = []

            def mode(self):
                return {"mode": "SHADOW"}

            def runs(self, wf):
                return [real] if wf == M.SELF_WORKFLOW else []

            def environment(self):
                return ENV_OK

            def dispatch(self, wf, inputs):
                self.calls.append(wf)

        fake, output, fixed = Fake(), io.StringIO(), self.NOW

        class FrozenDatetime(dt.datetime):
            @classmethod
            def now(cls, tz=None):
                return fixed.astimezone(tz) if tz is not None else fixed
        with mock.patch.object(M.dt, "datetime", FrozenDatetime), mock.patch.object(M, "Github", return_value=fake), \
                mock.patch.dict(M.os.environ, {"GITHUB_TOKEN": "synthetic-token"}), redirect_stdout(output):
            code = M.main(["--self-run-id", "99"])
        self.assertEqual(code, 0, output.getvalue())
        self.assertEqual(fake.calls, [M.SELF_WORKFLOW])
        self.assertIn("STUCK_UNSTARTED_IGNORED run_id=47900190765 census=SELF", output.getvalue())

    def test_w49_shadow_plan_reports_a_stuck_run_and_still_fails_closed(self):
        now = dt.datetime(2026, 12, 8, 7, 30, tzinfo=UTC)
        runs = {k: [] for k in M.W49_SHADOW_DISPATCH_ALLOWLIST}
        runs["daily-compass.yml"] = [dict(self.REAL, id=7)]
        p = M.w49_shadow_owner_plan(now, runs, now - dt.timedelta(hours=5))
        self.assertNotEqual(p["targets"]["COMPASS_MORNING"]["status"], "TARGET_ACTIVE")
        self.assertNotIn("daily-compass.yml", [x["workflow"] for x in p["would_dispatch"]])  # not completed: no proof
        self.assertEqual(p["stuck_unstarted_ignored"],
                         ["STUCK_UNSTARTED_IGNORED run_id=7 census=daily-compass.yml status=queued created_at=2026-12-07T19:21:35Z"])
        runs["daily-compass.yml"] = [unstarted(now - dt.timedelta(hours=1), rid=8)]
        self.assertEqual(M.w49_shadow_owner_plan(now, runs, now)["targets"]["COMPASS_MORNING"]["status"], "TARGET_ACTIVE")


if __name__ == "__main__":
    unittest.main()

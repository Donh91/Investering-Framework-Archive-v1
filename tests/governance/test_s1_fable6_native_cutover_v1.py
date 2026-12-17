"""Fable6 WO-01/02 red-first acceptance controls. Offline fixtures; no merge or network."""
import copy
import io
import json
import urllib.error
import unittest
from scripts.governance import s1_decision_v1 as D
from scripts.governance import s1_vault_watchdog_v1 as W
from scripts.governance import s1_tick_brief_v1 as B
from datetime import datetime, timedelta, timezone

NOW = datetime(2026, 12, 2, 9, 0, tzinfo=timezone.utc)

def effective_brief():
    return {"repo": {"identity": True}, "lane": {"state": "ON"}, "main_protected": True,
            "main_classic_protection": False,
            "rulesets": {"stable": True, "active": 1, "census": [[28264162, "branch", "active", "t"]],
                         "effective": {"stable": True, "ids": [28264162], "fingerprints": [[28264162, "a" * 64]],
                                       "types": ["deletion", "non_fast_forward"],
                                       "unsupported": [], "token_bypass": "never",
                                       "others_bypass": "NOT_VISIBLE", "classic": "EXPLICIT_ABSENCE",
                                       "corroboration": "MATCH"}}}

def native_comment(body=None, login="github-actions[bot]", uid=41898282, edited=False):
    at = "2026-12-02T08:50:00Z"
    return {"body": body or ("S1_NATIVE_HEARTBEAT_v1 main=12345678 contract=87654321 run=123 mode=LIVE\n"
                             "decision: S1_TICK NOOP - - NOTHING_ACTIONABLE\nlane: OPEN\n"
                             "executor_watch: OK\nlast_native_merge: NONE\ntask: " + B.TASK_ID),
            "user": {"login": login, "id": uid, "type": "Bot"},
            "created_at": at, "updated_at": "2026-12-02T08:55:00Z" if edited else at}

class EffectiveRules(unittest.TestCase):
    def test_only_safe_rules_with_proven_no_token_bypass(self):
        self.assertEqual(D.lane_gates(effective_brief()), [])

    def test_unknown_or_unsafe_rules_never_pass(self):
        for key, value in (("stable", False), ("ids", []), ("fingerprints", []), ("unsupported", [28264162]),
                           ("types", ["deletion", "pull_request"]), ("types", ["required_status_checks"]),
                           ("types", None), ("token_bypass", "always"), ("token_bypass", "exempt"),
                           ("token_bypass", None), ("others_bypass", "PRESENT_OR_MALFORMED"),
                           ("others_bypass", None)):
            with self.subTest(key=key, value=value):
                b = effective_brief()
                b["rulesets"]["effective"][key] = value
                self.assertTrue(any(x.startswith("C8:") for x in D.lane_gates(b)))

    def test_missing_token_bypass_never_passes(self):
        b = effective_brief()
        del b["rulesets"]["effective"]["token_bypass"]
        self.assertTrue(any(x.startswith("C8:") for x in D.lane_gates(b)))

    def test_classic_protection_not_proven_absent_never_passes(self):
        for value in (True, None, "false"):
            with self.subTest(value=value):
                b = effective_brief()
                b["main_classic_protection"] = value
                self.assertTrue(any(x.startswith("C8:") for x in D.lane_gates(b)))
        b = effective_brief()
        b["rulesets"]["effective"]["classic"] = "HTTP_403"
        self.assertTrue(any(x.startswith("C8:") for x in D.lane_gates(b)))

    def test_protected_without_active_rules_never_passes(self):
        b = effective_brief()
        b["rulesets"]["active"] = 0
        self.assertIn("C8:main_protected", D.lane_gates(b))

class NativeRulesRead(unittest.TestCase):
    def setUp(self):
        self.branch = {"name": "main", "protected": True, "protection": {"enabled": False}, "commit": {"sha": "a" * 40}}
        self.row = {"id": 28264162, "target": "branch", "enforcement": "active", "updated_at": "t",
                    "source_type": "Repository", "source": B.REPO}
        self.detail = dict(self.row, conditions={"ref_name": {"include": ["~DEFAULT_BRANCH"], "exclude": []}},
                           rules=[{"type": "deletion"}, {"type": "non_fast_forward"}], current_user_can_bypass="never")
        self.classic = 404
        self.optional = None
        self.drift = False
        self.detail_reads = 0

    def get(self, path, params=None):
        if path == "rulesets/28264162":
            self.detail_reads += 1
            doc = copy.deepcopy(self.detail)
            if self.drift and self.detail_reads == 2:
                doc["current_user_can_bypass"] = "always"
            return doc
        if path == "rules/branches/main":
            if self.optional:
                raise urllib.error.HTTPError(path, self.optional, "error", {}, io.BytesIO(b"{}"))
            return [{"type": "deletion"}, {"type": "non_fast_forward"}]
        if path == "branches/main/protection":
            raise urllib.error.HTTPError(path, self.classic, "error", {}, io.BytesIO(json.dumps({"message": "Branch not protected"}).encode()))
        if path == "branches/main":
            return copy.deepcopy(self.branch)
        raise AssertionError(path)

    def pages(self, path, params=None, max_pages=30):
        assert path == "rulesets" and params == {"includes_parents": "true"} and max_pages == 2
        return [copy.deepcopy(self.row)], True

    def protection_get(self, path, params=None):
        return self.get(path, params)  # explicit offline proof fixture

    def effective(self):
        self.detail_reads = 0
        return B.effective_main_rules(self, self.branch, [self.row], [copy.deepcopy(self.row)], True)

    def gate(self):
        b = effective_brief()
        b["rulesets"]["effective"] = self.effective()
        return D.c8_gate(b)

    def test_native_reads_are_bound_and_classic_is_explicit(self):
        self.assertIsNone(self.gate())
        self.assertEqual(self.detail_reads, 2)
        self.optional = 403
        self.assertIsNone(self.gate())
        self.classic = 403
        self.assertEqual(self.gate(), "C8:classic_unproven")
        self.classic = 404
        self.drift = True
        self.assertEqual(self.gate(), "C8:ruleset_census")

    def test_unsafe_scope_and_bypass_are_not_admitted(self):
        original = copy.deepcopy(self.detail)
        for key, value in (("rules", [{"type": "deletion", "parameters": {}}]),
                           ("rules", [{"type": "pull_request"}]), ("conditions", {}),
                           ("current_user_can_bypass", "always"), ("bypass_actors", None),
                           ("bypass_actors", [{"actor_id": 1}])):
            with self.subTest(key=key, value=value):
                self.detail = dict(original, **{key: value})
                self.assertIsNotNone(self.gate())
        self.detail = copy.deepcopy(original)
        self.detail.pop("current_user_can_bypass")
        self.assertEqual(self.gate(), "C8:bypass_unproven")

    def test_incomplete_or_duplicate_census_fails_closed(self):
        for rows, complete in (([self.row], False), ([self.row, self.row], True),
                               ([dict(self.row, enforcement="unknown")], True)):
            self.assertFalse(B.ruleset_census(rows, rows, complete)["stable"])

    def test_rule_suite_bound_to_merge_commit_and_failure_dominates(self):
        class Suite:
            def __init__(self, rows): self.rows = rows
            def protection_get(self, path, params=None): return self.rows
        sha = "a" * 40
        for rows, expected in (([{"after_sha": "b" * 40, "result": "pass"}], "UNREAD"),
                               ([{"after_sha": sha, "result": "pass"}], "pass"),
                               ([{"after_sha": sha, "result": "pass"}, {"after_sha": sha, "result": "bypass"}], "bypass"),
                               ([{"after_sha": sha, "result": "fail"}], "fail")):
            self.assertEqual(B.postmerge_rule_suite(Suite(rows), sha), expected)


class NativeClock(unittest.TestCase):
    def test_native_bot_identity_unedited_only(self):
        self.assertTrue(W.is_native_heartbeat(native_comment()))
        for c in (native_comment(login="Donh91"), native_comment(uid=99),
                  native_comment(edited=True), native_comment(body="S1_HEARTBEAT_v1 main=12345678"),
                  native_comment(body="S1_NATIVE_HEARTBEAT_v1_fake")):
            with self.subTest(comment=c):
                self.assertFalse(W.is_native_heartbeat(c))

    def test_native_clock_never_becomes_chat_clock(self):
        self.assertEqual(B.heartbeats([native_comment()]), [])

    def test_native_due_once_per_copenhagen_day(self):
        self.assertTrue(B.native_heartbeat_due([], NOW))
        self.assertFalse(B.native_heartbeat_due([native_comment()], NOW))
        self.assertTrue(B.native_heartbeat_due([native_comment(login="Donh91")], NOW))

    def test_native_clock_before_copenhagen_cutoff_and_edited_record(self):
        self.assertFalse(B.native_heartbeat_due([], datetime(2026, 12, 2, 7, 44, tzinfo=timezone.utc)))
        self.assertTrue(B.native_heartbeat_due([native_comment(edited=True)], NOW))

    def test_observer_stale_native_clock_and_legacy_chat_clock(self):
        c = native_comment()
        c["created_at"] = c["updated_at"] = (NOW - timedelta(hours=27)).isoformat()
        self.assertIn("S1_NATIVE_CLOCK_STALE", [x["cause"] for x in W.evaluate([c], [], NOW, chat_task="OBSERVER")])
        self.assertIn("S1_HEARTBEAT_MISSING", [x["cause"] for x in W.evaluate([native_comment()], [], NOW)])

    def test_observer_uses_native_clock_and_preserves_vault_checks(self):
        causes = W.evaluate([native_comment()], [], NOW, chat_task="OBSERVER")
        self.assertEqual([x["cause"] for x in causes], ["VAULT_APP_RECEIPT_MISSING"])
        causes = W.evaluate([], [], NOW, chat_task="OBSERVER")
        self.assertIn("S1_NATIVE_CLOCK_MISSING", [x["cause"] for x in causes])

    def test_native_watch_every_non_ok_state_alerts(self):
        for state in ("OFF", "FAILED", "MISSING", "STALE", "NONE", "UNREAD", "UNVERIFIED", "DEGRADED", "AMBIGUOUS", "NOHEALTH", "MANY"):
            c = native_comment()
            c["body"] = c["body"].replace("executor_watch: OK", f"executor_watch: NOT_OK({state})")
            self.assertIn("S1_NATIVE_EXECUTOR_NOT_OK", [x["cause"] for x in W.evaluate([c], [], NOW, chat_task="OBSERVER")])

    def test_observer_lane_alarm_after_24_consecutive_decisions(self):
        c = native_comment()
        c["body"] = c["body"].replace("lane: OPEN", "lane: BLOCKED(C8:ruleset_active) x30 consecutive decisions")
        causes = W.evaluate([c], [], NOW, chat_task="OBSERVER")
        self.assertIn("S1_LANE_BLOCKED", [x["cause"] for x in causes])
        c["body"] = c["body"].replace("x30", "x23")
        self.assertNotIn("S1_LANE_BLOCKED", [x["cause"] for x in W.evaluate([c], [], NOW, chat_task="OBSERVER")])

if __name__ == "__main__":
    unittest.main()

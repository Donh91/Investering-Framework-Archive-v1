"""Fable6 WO-01/02 red-first acceptance controls. Offline fixtures; no merge or network."""
import copy
import unittest
from scripts.governance import s1_decision_v1 as D
from scripts.governance import s1_vault_watchdog_v1 as W
from scripts.governance import s1_tick_brief_v1 as B
from datetime import datetime, timedelta, timezone

NOW = datetime(2026, 12, 2, 9, 0, tzinfo=timezone.utc)

def effective_brief():
    return {"repo": {"identity": True}, "lane": {"state": "ON"}, "main_protected": True,
            "main_classic_protection": False,
            "rulesets": {"stable": True, "active": 1,
                         "effective": {"stable": True, "types": ["deletion", "non_fast_forward"],
                                       "unsupported": [], "token_bypass": "never",
                                       "others_bypass": "NOT_VISIBLE", "classic": "EXPLICIT_ABSENCE"}}}

def native_comment(body=None, login="github-actions[bot]", uid=41898282, edited=False):
    at = "2026-12-02T08:50:00Z"
    return {"body": body or ("S1_NATIVE_HEARTBEAT_v1 main=12345678 contract=87654321 run=123 mode=LIVE\n"
                             "decision: S1_TICK NOOP - - NOTHING_ACTIONABLE\nlane: OPEN\n"
                             "last_native_merge: NONE\ntask: " + B.TASK_ID),
            "user": {"login": login, "id": uid, "type": "Bot"},
            "created_at": at, "updated_at": "2026-12-02T08:55:00Z" if edited else at}

class EffectiveRules(unittest.TestCase):
    def test_only_safe_rules_with_proven_no_token_bypass(self):
        self.assertEqual(D.lane_gates(effective_brief()), [])

    def test_unknown_or_unsafe_rules_never_pass(self):
        for key, value in (("stable", False), ("unsupported", [28264162]),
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

    def test_observer_lane_alarm_after_24_consecutive_decisions(self):
        c = native_comment()
        c["body"] = c["body"].replace("lane: OPEN", "lane: BLOCKED(C8:ruleset_active) x30 consecutive decisions")
        causes = W.evaluate([c], [], NOW, chat_task="OBSERVER")
        self.assertIn("S1_LANE_BLOCKED", [x["cause"] for x in causes])
        c["body"] = c["body"].replace("x30", "x23")
        self.assertNotIn("S1_LANE_BLOCKED", [x["cause"] for x in W.evaluate([c], [], NOW, chat_task="OBSERVER")])

if __name__ == "__main__":
    unittest.main()

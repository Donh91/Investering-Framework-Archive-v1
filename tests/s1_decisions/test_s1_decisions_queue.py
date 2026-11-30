"""S1 decisions: the owner decision queue, its escalation levels, the bold banner and precedent health."""
import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "s1_decisions"))

import owner_queue as Q  # noqa: E402
import precedent_health as H  # noqa: E402
import precedent_ledger as PL  # noqa: E402
import render_banner as B  # noqa: E402
import route_escalation as RE  # noqa: E402

HERE = Path(__file__).resolve().parent
LEDGER_PATH = ROOT / "00_FMOS" / "S1_DECISIONS" / "PRECEDENT_LEDGER.json"
QUEUE_PATH = ROOT / "00_FMOS" / "S1_DECISIONS" / "OWNER_DECISION_QUEUE.json"
FIXTURE = HERE / "fixtures" / "escalation_20261130_branch_update.json"
SNAPSHOT = HERE / "fixtures" / "banner_da_snapshot.md"
THREAD_SNAPSHOT = HERE / "fixtures" / "banner_thread_snapshot.md"
SRC = "https://github.com/Donh91/Investering-Framework-Archive-v1/issues/1156#issuecomment-3"
T0 = "2026-11-30T13:45:00Z"


def ledger():
    return json.loads(LEDGER_PATH.read_text(encoding="utf-8"))


def empty_queue():
    return json.loads(QUEUE_PATH.read_text(encoding="utf-8"))


def no_freeze(**changes):
    e = json.loads(FIXTURE.read_text(encoding="utf-8"))
    e["gates"]["research_freeze"] = False
    e["s1_recommendation"] = "PARK:STALE_RESEARCH"
    e.update(changes)
    return e


def raised(queue=None, esc=None, now=T0):
    esc = esc or no_freeze(now_utc=now)
    receipt = RE.route(esc, ledger())
    return Q.add(queue or empty_queue(), receipt, esc, now)


def paid_api(now="2026-11-28T12:00:00Z"):
    return {"contract": "S1_ESCALATION_v1", "now_utc": now, "action": "PAID_API", "targets": [],
            "gates": {"research_freeze": True, "budget_state": "NORMAL"}, "s1_recommendation": "AUTO_DENY",
            "s1_evidence": ["research freeze: no paid calls", "no budget line for the call"],
            "subject": "CoinGlass Pro", "cost_of_waiting": "Ingen nye data fra kilden, indtil du svarer."}


class QueueOperations(unittest.TestCase):
    def test_repository_queue_is_valid_and_empty(self):
        self.assertEqual(Q.validate_queue(empty_queue()), [])
        self.assertEqual(empty_queue()["items"], [])

    def test_add_is_idempotent_by_action_and_targets(self):
        q1, added = raised()
        self.assertTrue(added)
        self.assertEqual(len(q1["items"]), 1)
        q2, added = raised(q1, now="2026-11-30T14:45:00Z")
        self.assertFalse(added)
        self.assertEqual(q2, q1)
        reordered = no_freeze(now_utc="2026-11-30T15:45:00Z")
        reordered["targets"].reverse()
        q3, added = raised(q1, esc=reordered, now="2026-11-30T15:45:00Z")
        self.assertFalse(added)
        self.assertEqual(q3["items"][0]["first_raised_utc"], T0)

    def test_item_carries_question_recommendation_evidence_and_cost(self):
        q, _ = raised()
        item = q["items"][0]
        self.assertEqual(item["action"], "BRANCH_UPDATE")
        self.assertEqual(item["targets"], [2161, 2331])
        self.assertIn("#2161 #2331", item["question_da"])
        self.assertIn("#2161 #2331", item["question_en"])
        self.assertEqual(item["s1_recommendation"], "PARK:STALE_RESEARCH")
        self.assertEqual(item["rule_result"], "NO_MATCH")
        self.assertEqual(len(item["evidence"]), 3)
        self.assertTrue(item["cost_of_waiting"])
        self.assertEqual((item["times_shown"], item["level"]), (0, "L1"))
        self.assertRegex(item["id"], r"^Q-[0-9a-f]{12}$")
        self.assertEqual(Q.validate_queue(q), [])

    def test_only_owner_required_receipts_enter_the_queue(self):
        esc = json.loads(FIXTURE.read_text(encoding="utf-8"))
        receipt = RE.route(esc, ledger())
        with self.assertRaises(ValueError):
            Q.add(empty_queue(), receipt, esc, T0)
        receipt = RE.route(no_freeze(), ledger())
        forged = dict(receipt, decision="OWNER_REQUIRED", reasons=["X"])
        with self.assertRaises(ValueError):
            Q.add(empty_queue(), forged, no_freeze(), T0)        # self-hash no longer verifies

    def test_escalation_levels(self):
        q, _ = raised()
        item = q["items"][0]
        for now, shown, level in (("2026-12-01T12:45:00Z", 0, "L1"),     # 23 h
                                  ("2026-12-01T13:45:00Z", 0, "L2"),     # 24 h
                                  ("2026-12-03T12:45:00Z", 0, "L2"),     # 71 h
                                  ("2026-12-03T13:45:00Z", 0, "L3"),     # 72 h
                                  ("2026-11-30T14:45:00Z", 2, "L1"),
                                  ("2026-11-30T14:45:00Z", 3, "L2")):    # shown 3 times
            with self.subTest(now=now, shown=shown):
                self.assertEqual(Q.level(dict(item, times_shown=shown), PL.parse_utc(now)), level)

    def test_mark_shown_counts_and_refreshes_levels(self):
        q, _ = raised()
        for _ in range(3):
            q = Q.mark_shown(q, "2026-11-30T15:00:00Z")
        self.assertEqual((q["items"][0]["times_shown"], q["items"][0]["level"]), (3, "L2"))

    def test_resolve_needs_owner_text_and_source(self):
        q, _ = raised()
        item_id = q["items"][0]["id"]
        for text, src in (("", SRC), ("#2161 PARKÉR", ""), (None, SRC)):
            with self.subTest(text=text, src=src):
                with self.assertRaises(ValueError):
                    Q.resolve(q, ledger(), item_id, text, src, "2026-11-30T16:00:00Z")
        q2, l2 = Q.resolve(q, ledger(), item_id, "#2161 #2331 PARKÉR", SRC, "2026-11-30T16:00:00Z")
        self.assertEqual(q2["items"], [])
        self.assertEqual(q2["resolved"][0]["resolution"], "OWNER_DECIDED")
        self.assertEqual(q2["resolved"][0]["owner_decision"], "#2161 #2331 PARKÉR")
        self.assertEqual(l2, ledger())                                     # no rule minted without "remember this"
        with self.assertRaises(KeyError):
            Q.resolve(q2, ledger(), item_id, "x", SRC, "2026-11-30T16:00:00Z")

    def test_resolve_with_remember_mints_a_valid_rule_that_then_auto_resolves(self):
        q, _ = raised()
        remember = {"outcome": "PARK:STALE_RESEARCH", "predicates": {"path_classes_subset": ["RESEARCH"], "target_state": "open", "min_behind": 1000},
                    "reversible": True}
        q2, l2 = Q.resolve(q, ledger(), q["items"][0]["id"], "#2161 #2331 PARKÉR, husk det", SRC, "2026-11-30T16:00:00Z", remember=remember)
        new = l2["rules"][-1]
        self.assertEqual(new["id"], "R4")
        self.assertEqual(new["source"], SRC)
        self.assertEqual(new["scope"]["actions"], ["BRANCH_UPDATE"])
        self.assertEqual(l2["version"], 2)
        self.assertEqual(PL.validate_ledger(l2)[0], [])
        self.assertEqual(q2["resolved"][0]["minted_rule"], "R4")
        r = RE.route(no_freeze(now_utc="2026-12-02T10:00:00Z"), l2)
        self.assertEqual((r["decision"], r["matched_rule"]), ("PARK:STALE_RESEARCH", "R4"))

    def test_resolve_refuses_a_remembered_rule_that_crosses_a_hard_line(self):
        q, _ = raised(esc=paid_api(), now="2026-11-28T12:00:00Z")
        item_id = q["items"][0]["id"]
        cases = (("PAID_API", {}),                                          # money stays with the owner
                 ("FUND_MOVEMENT", {}),                                     # a hard line
                 ("MERGE", {"path_classes_subset": ["PRIVATE"]}),           # private paths
                 ("MERGE", {"max_risk_class": "HIGH_IMPACT"}))              # a HIGH_IMPACT merge
        for action, predicates in cases:
            with self.subTest(action=action, predicates=predicates):
                bad_q = copy.deepcopy(q)
                bad_q["items"][0]["action"] = action
                with self.assertRaises(ValueError):
                    Q.resolve(bad_q, ledger(), item_id, "JA", SRC, "2026-11-28T13:00:00Z",
                              remember={"outcome": "AUTO_APPROVE", "predicates": predicates, "reversible": True})
                self.assertEqual(len(bad_q["items"]), 1)                    # nothing changed: resolve is atomic

    def test_expire_drops_items_whose_prs_are_gone(self):
        q, _ = raised()
        q2 = Q.expire(q, {"2161": "closed", "2331": "open"}, "2026-12-01T00:00:00Z")
        self.assertEqual(len(q2["items"]), 1)                 # one target still open
        q3 = Q.expire(q, {"2161": "closed", "2331": "merged"}, "2026-12-01T00:00:00Z")
        self.assertEqual(q3["items"], [])
        self.assertEqual(q3["resolved"][0]["resolution"], "EXPIRED_FACTS_GONE")
        q4 = Q.expire(q, {}, "2026-12-01T00:00:00Z")          # unknown state never expires an item
        self.assertEqual(len(q4["items"]), 1)

    def test_queue_rejects_wallet_like_text(self):
        q, _ = raised()
        q["items"][0]["evidence"].append("0x" + "ab" * 20)
        self.assertTrue(any("PRIVATE_LOOKING_TEXT" in e for e in Q.validate_queue(q)))


class Overrides(unittest.TestCase):
    def test_override_marks_the_rule_contested_and_reconfirm_clears_it(self):
        receipt = RE.route(json.loads(FIXTURE.read_text(encoding="utf-8")), ledger())
        l2 = Q.override(ledger(), receipt, "#2161 OPDATÉR", SRC, "2026-11-30T15:00:00Z")
        self.assertEqual(PL.rule_status(l2["rules"][0], l2, PL.parse_utc("2026-11-30T16:00:00Z")), "CONTESTED")
        with self.assertRaises(ValueError):
            Q.override(ledger(), RE.route(no_freeze(), ledger()), "x", SRC, "2026-11-30T15:00:00Z")   # not an auto receipt
        l3 = Q.reconfirm(l2, "R1", SRC, "2026-11-30T15:30:00Z")
        self.assertEqual(PL.rule_status(l3["rules"][0], l3, PL.parse_utc("2026-11-30T16:00:00Z")), "ACTIVE")
        self.assertEqual(PL.validate_ledger(l3)[0], [])


class Banner(unittest.TestCase):
    def two_items(self):
        q, _ = raised(esc=paid_api(), now="2026-11-28T12:00:00Z")
        q, _ = raised(q)
        return q

    def test_empty_queue_is_exactly_one_line(self):
        for mode in ("owner", "thread", "heartbeat"):
            with self.subTest(mode=mode):
                self.assertEqual(B.render(empty_queue(), "2026-11-30T14:00:00Z", mode), "S1_OWNER_QUEUE: 0")

    def test_bold_danish_banner_snapshot(self):
        out = B.render(self.two_items(), "2026-12-01T14:00:00Z", "owner")
        self.assertEqual(out, SNAPSHOT.read_text(encoding="utf-8").rstrip("\n"))
        lines = out.splitlines()
        self.assertTrue(lines[0].startswith("**⚠️ AFVENTER DIN BESLUTNING (2) — ældste 3 d**"))
        self.assertIn('Svar: "#2161 #2331 PARKÉR" / "#2161 #2331 OPDATÉR"', out)
        for line in lines:
            if line.startswith("**"):
                self.assertTrue(line.endswith("**"), line)

    def test_thread_banner_shows_only_l2_and_up(self):
        q = self.two_items()
        out = B.render(q, "2026-11-30T14:00:00Z", "thread")     # paid API 50 h (L2), branch update 15 min (L1)
        self.assertEqual(out, THREAD_SNAPSHOT.read_text(encoding="utf-8").rstrip("\n"))
        self.assertNotIn("#2161", out)
        q1, _ = raised()
        self.assertEqual(B.render(q1, "2026-11-30T14:00:00Z", "thread"), "S1_OWNER_QUEUE: 1 (L1, kun i S1-output)")

    def test_heartbeat_line(self):
        out = B.render(self.two_items(), "2026-12-01T14:00:00Z", "heartbeat")
        self.assertEqual(out.count("\n"), 0)
        self.assertTrue(out.startswith("S1_OWNER_QUEUE: 2 L1=0 L2=1 L3=1 oldest=3d"))

    def test_cli_render(self):
        import subprocess
        out = subprocess.run([sys.executable, str(ROOT / "scripts" / "s1_decisions" / "render_banner.py"), "--queue", str(QUEUE_PATH),
                              "--now", "2026-11-30T14:00:00Z", "--thread"], capture_output=True, text=True, check=True)
        self.assertEqual(out.stdout, "S1_OWNER_QUEUE: 0\n")


class Health(unittest.TestCase):
    def test_counts_auto_decisions_overrides_and_escalation_rate(self):
        auto = RE.route(json.loads(FIXTURE.read_text(encoding="utf-8")), ledger())
        owner = RE.route(no_freeze(), ledger())
        bad = dict(auto, decision="AUTO_APPROVE")
        l2 = Q.override(ledger(), auto, "#2161 OPDATÉR", SRC, "2026-11-30T15:00:00Z")
        h = H.health(l2, [auto, auto, owner, bad], "2026-11-30T16:00:00Z")
        self.assertEqual(h["contract"], "S1_PRECEDENT_HEALTH_v1")
        self.assertEqual(h["receipts_valid"], 3)
        self.assertEqual(h["receipts_invalid"], 1)
        self.assertEqual(h["owner_required"], 1)
        self.assertEqual(h["escalation_rate"], "0.3333")
        self.assertEqual(h["rules"]["R1"], {"auto_decisions": 2, "overrides": 1, "status": "CONTESTED"})
        self.assertEqual(h["rules"]["R2"]["status"], "ACTIVE")
        self.assertEqual(h["contested"], ["R1"])
        self.assertTrue(H.verify(h))
        self.assertEqual(H.health(ledger(), [], "2026-11-30T16:00:00Z")["escalation_rate"], None)


if __name__ == "__main__":
    unittest.main()

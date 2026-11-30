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

    def test_a_changed_escalation_refreshes_the_pending_item_and_keeps_its_age_and_showings(self):
        # Codex 4738652267: re-adding the same action and PR set with a new head, recommendation or evidence returned early,
        # so the banner kept the first recommendation, evidence, cost and receipt hash for ever.
        q, _ = raised(esc=no_freeze(now_utc=T0, s1_recommendation="AUTO_APPROVE"))
        q = Q.mark_shown(Q.mark_shown(q, "2026-11-30T14:00:00Z"), "2026-11-30T15:00:00Z")
        first = copy.deepcopy(q["items"][0])
        later = "2026-11-30T16:45:00Z"
        changed = no_freeze(now_utc=later, s1_recommendation="AUTO_DENY", s1_evidence=["#2331 got a new commit", "still research-only"],
                            cost_of_waiting="Ny pris ved at vente.")
        changed["targets"][1]["head"] = "c" * 40
        receipt = RE.route(changed, ledger())
        q2, added = Q.add(q, receipt, changed, later)
        self.assertFalse(added)
        self.assertEqual(len(q2["items"]), 1)
        item = q2["items"][0]
        for kept in ("id", "key", "first_raised_utc", "times_shown", "last_shown_utc", "question_da", "reply_da"):
            self.assertEqual(item[kept], first[kept], kept)
        self.assertEqual(item["s1_recommendation"], "AUTO_DENY")
        self.assertEqual(item["evidence"], ["#2331 got a new commit", "still research-only"])
        self.assertEqual(item["cost_of_waiting"], "Ny pris ved at vente.")
        self.assertEqual(item["target_heads"]["2331"], "c" * 40)
        self.assertEqual(item["receipt_sha256"], receipt["receipt_sha256"])
        self.assertEqual((q2["version"], q2["updated_utc"]), (q["version"] + 1, later))
        self.assertEqual(Q.validate_queue(q2), [])
        self.assertIn("S1 anbefaler: PARKÉR.", B.render(q2, later))
        self.assertNotIn("OPDATÉR.", B.render(q2, later).splitlines()[1].split("Svar:")[0])
        # a clock tick alone (same decision-bearing fields) still changes nothing
        q3, added = Q.add(q2, RE.route(dict(changed, now_utc="2026-11-30T17:45:00Z"), ledger()), dict(changed, now_utc="2026-11-30T17:45:00Z"),
                          "2026-11-30T17:45:00Z")
        self.assertFalse(added)
        self.assertEqual(q3, q2)
        # reworded evidence or cost alone refresh nothing: S1 rewrites them every run, and a re-post each run is no new work
        reworded = dict(changed, now_utc="2026-11-30T18:45:00Z", s1_evidence=["#2331: one new commit"], cost_of_waiting="Anden ordlyd.")
        self.assertEqual(Q.add(q2, RE.route(reworded, ledger()), reworded, "2026-11-30T18:45:00Z"), (q2, False))
        for name, change in (("rule result", {"gates": {"research_freeze": True, "budget_state": "NORMAL"}, "s1_recommendation": "AUTO_DENY"}),
                             ("recommendation", {"s1_recommendation": "OWNER_REQUIRED"})):
            with self.subTest(trigger=name):
                e = dict(copy.deepcopy(changed), now_utc="2026-11-30T19:45:00Z", **change)
                q5, _ = Q.add(q2, RE.route(e, ledger()), e, "2026-11-30T19:45:00Z")
                self.assertNotEqual(q5["items"][0]["receipt_sha256"], q2["items"][0]["receipt_sha256"])
                self.assertEqual(q5["items"][0]["first_raised_utc"], T0)

    def test_cli_add_reports_a_refresh(self):
        import subprocess
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            qp, ep, rp = Path(tmp, "q.json"), Path(tmp, "e.json"), Path(tmp, "r.json")
            qp.write_text(QUEUE_PATH.read_text(encoding="utf-8"), encoding="utf-8")
            outputs = []
            for now, rec in ((T0, "AUTO_APPROVE"), ("2026-11-30T14:45:00Z", "AUTO_APPROVE"), ("2026-11-30T15:45:00Z", "AUTO_DENY")):
                e = no_freeze(now_utc=now, s1_recommendation=rec)
                ep.write_text(json.dumps(e), encoding="utf-8")
                rp.write_text(json.dumps(RE.route(e, ledger())), encoding="utf-8")
                out = subprocess.run([sys.executable, str(ROOT / "scripts" / "s1_decisions" / "owner_queue.py"), "add", "--queue", str(qp),
                                      "--ledger", str(LEDGER_PATH), "--receipt", str(rp), "--escalation", str(ep), "--now", now],
                                     capture_output=True, text=True, check=True)
                outputs.append(out.stdout.strip())
            self.assertEqual(outputs, ["ADDED", "ALREADY_QUEUED", "REFRESHED"])
            self.assertEqual(json.loads(qp.read_text(encoding="utf-8"))["items"][0]["s1_recommendation"], "AUTO_DENY")

    def test_an_escalation_with_an_invalid_action_reaches_the_owner_queue(self):
        # Codex 4738652276: the router now gives a receipt for any action; the queue must take it, or one malformed
        # escalation would make step 5's queue write fail and blank the whole banner.
        for action in ([], {"x": 1}, "REBOOT", None):
            with self.subTest(action=action):
                e = no_freeze(action=action)
                receipt = RE.route(e, ledger())
                q, added = Q.add(empty_queue(), receipt, e, T0)
                self.assertTrue(added)
                item = q["items"][0]
                self.assertEqual(item["action"], Q.UNKNOWN_ACTION)
                self.assertEqual(Q.validate_queue(q), [])
                self.assertTrue(any("S1_ESCALATION_INCOMPLETE" in line for line in item["evidence"]), item["evidence"])
                self.assertIn("#2161 #2331", B.render(q, T0))
                # its owner answer is never executed: no escalation names the UNKNOWN action
                q2, _ = Q.resolve(q, ledger(), item["id"], "JA", SRC, "2026-11-30T16:00:00Z")
                r = RE.route(dict(e, now_utc="2026-11-30T16:45:00Z"), ledger(), queue=q2)
                self.assertIsNone(r["owner_answer"])
                self.assertEqual(r["decision"], "OWNER_REQUIRED")
        bad = copy.deepcopy(q)
        for action in ([], {"x": 1}, "REBOOT"):
            with self.subTest(queue_action=action):
                bad["items"][0]["action"] = action
                self.assertIn(f"{item['id']}:BAD_ACTION", Q.validate_queue(bad))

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

    def test_a_recovered_stale_queue_reports_its_staleness(self):
        # Codex 4738652250: after an S1 outage of more than 26 h the queue comment is outside the freshness window. S1
        # recovers it (README section (a)) instead of starting from the empty seed, and the banner says how old it was.
        q = self.two_items()
        now = "2026-12-01T14:00:00Z"
        fresh = B.render(q, now, "owner")
        self.assertEqual(B.render(q, now, "owner", posted_utc="2026-11-30T14:00:01Z"), fresh)      # 24 h: not stale
        for mode in ("owner", "thread"):
            with self.subTest(mode=mode):
                out = B.render(q, now, mode, posted_utc="2026-11-30T12:00:00Z")                   # 26 h: stale
                self.assertEqual(out.splitlines()[0], "**⚠️ S1_OWNER_QUEUE: GENOPRETTET — køen blev sidst skrevet for 1 d siden: "
                                                      "S1 har ikke opdateret den siden**")
                self.assertEqual(out.split("\n", 1)[1], B.render(q, now, mode))
        beat = B.render(q, now, "heartbeat", posted_utc="2026-11-28T13:00:00Z")
        self.assertEqual(beat, B.render(q, now, "heartbeat") + " recovered=3d")
        self.assertEqual(beat.count("\n"), 0)
        empty = B.render(empty_queue(), now, "owner", posted_utc="2026-11-29T00:00:00Z")          # nothing pending, still stale
        self.assertEqual(empty.splitlines()[1:], ["S1_OWNER_QUEUE: 0"])
        self.assertIn("GENOPRETTET", empty.splitlines()[0])
        with self.assertRaises(ValueError):
            B.render(q, now, "owner", posted_utc="yesterday")

    def test_cli_render_posted(self):
        import subprocess
        out = subprocess.run([sys.executable, str(ROOT / "scripts" / "s1_decisions" / "render_banner.py"), "--queue", str(QUEUE_PATH),
                              "--now", "2026-12-02T14:00:00Z", "--posted", "2026-11-30T14:00:00Z"], capture_output=True, text=True, check=True)
        self.assertEqual(out.stdout.splitlines(), ["**⚠️ S1_OWNER_QUEUE: GENOPRETTET — køen blev sidst skrevet for 2 d siden: "
                                                   "S1 har ikke opdateret den siden**", "S1_OWNER_QUEUE: 0"])

    def test_readme_step5_recovers_the_newest_queue_at_any_age(self):
        # Codex 4738652250: "comments?since=<now minus 26 h> ... if none, start from OWNER_DECISION_QUEUE.json" replaced the
        # live queue with the empty seed after a 26 h outage and dropped every pending item, its age and its resolutions.
        readme = (ROOT / "00_FMOS" / "S1_DECISIONS" / "README.md").read_text(encoding="utf-8")
        step5 = next(line for line in readme.splitlines() if line.startswith("5. DECISIONS (S1_DECISIONS v1)."))
        for needle in ("the newest S1_OWNER_DECISION_QUEUE_v1 comment on Archive issue #1156, at any age",
                       "comments?since=<now minus 26 h>",
                       "if none is there, recover it: fetch https://api.github.com/repos/Donh91/Investering-Framework-Archive-v1/issues/1156 "
                       "and read its comments?per_page=100&page=<p> for p from ceil(comments/100) down to 1, stopping at the first page that holds one",
                       "Start from 00_FMOS/S1_DECISIONS/OWNER_DECISION_QUEUE.json at M only when no page holds one.",
                       "If any of these reads fails, the queue is unknown: route without --queue, add and post nothing, and keep each "
                       "OWNER_REQUIRED entry on the OWNER APPROVAL REQUIRED line.",
                       "render_banner.py --posted <created_at of the queue comment>"):
            self.assertIn(needle, step5)
        self.assertNotIn("take the last such comment; if none, start from", step5)
        self.assertLess(step5.index("comments?since="), step5.index("recover it"))
        self.assertLess(step5.index("recover it"), step5.index("only when no page holds one"))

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

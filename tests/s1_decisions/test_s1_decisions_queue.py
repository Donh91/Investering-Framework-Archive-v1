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

    def test_from_seed_banner_marks_a_possibly_lost_queue(self):
        # No queue comment in the last 40 comments of #1156: S1 starts from the seed and says so, and never posts an empty
        # queue over a possibly lost one without the recovered_from_seed=true mark.
        now = "2026-12-01T14:00:00Z"
        line = "**S1_OWNER_QUEUE: GENOPRETTET_FRA_SEED (kø ikke fundet i de seneste 40 kommentarer)**"
        self.assertEqual(B.render(empty_queue(), now, "owner", from_seed=True).splitlines(), [line, "S1_OWNER_QUEUE: 0"])
        q = self.two_items()
        self.assertEqual(B.render(q, now, "owner", from_seed=True), line + "\n" + B.render(q, now, "owner"))
        both = B.render(q, now, "owner", posted_utc="2026-11-29T12:00:00Z", from_seed=True).splitlines()
        self.assertEqual(both[0], line)
        self.assertIn("GENOPRETTET —", both[1])
        self.assertEqual(B.render(q, now, "heartbeat", from_seed=True), B.render(q, now, "heartbeat") + " recovered_from_seed=true")
        self.assertEqual(B.render(q, now, "owner", from_seed=False), B.render(q, now, "owner"))
        import subprocess
        out = subprocess.run([sys.executable, str(ROOT / "scripts" / "s1_decisions" / "render_banner.py"), "--queue", str(QUEUE_PATH),
                              "--now", now, "--from-seed"], capture_output=True, text=True, check=True)
        self.assertEqual(out.stdout.splitlines(), [line, "S1_OWNER_QUEUE: 0"])

    def test_readme_step5_reads_at_most_the_last_40_comments(self):
        # Codex 4738652250 (queue reset after a 26 h outage), bounded for the connector payload: an unbounded walk of #1156
        # (about 1620 comments, several MB) can exhaust a ChatGPT task's context, so S1 reads the issue for its comment count,
        # then at most 4 pages of 10 comments, newest first, and starts from the seed, marked, only when none holds a queue.
        readme = (ROOT / "00_FMOS" / "S1_DECISIONS" / "README.md").read_text(encoding="utf-8")
        step5 = next(line for line in readme.splitlines() if line.startswith("5. DECISIONS (S1_DECISIONS v1)."))
        for needle in ("the newest S1_OWNER_DECISION_QUEUE_v1 comment by Donh91 in the last 40 comments of Archive issue #1156",
                       "fetch https://api.github.com/repos/Donh91/Investering-Framework-Archive-v1/issues/1156 for its comments count N, "
                       "then its comments?per_page=10&page=<p> for each p that scripts/s1_decisions/owner_queue.py pages --comments N prints",
                       "stopping at the first page that holds one",
                       "If none of those pages holds one, start from 00_FMOS/S1_DECISIONS/OWNER_DECISION_QUEUE.json at M and post it in this "
                       "run even if unchanged, with recovered_from_seed=true on its first line",
                       "If any of these reads fails, the queue is unknown: route without --queue, add and post nothing, and keep each "
                       "OWNER_REQUIRED entry on the OWNER APPROVAL REQUIRED line.",
                       "or the queue comment is older than 20 h or not on the first two of those pages",
                       "render_banner.py --posted <created_at of the queue comment>", "--from-seed"):
            self.assertIn(needle, step5)
        for gone in ("since=", "per_page=100", "at any age", "take the last such comment; if none, start from"):
            self.assertNotIn(gone, step5)
        self.assertLess(step5.index("pages --comments N"), step5.index("If none of those pages holds one"))
        thread = next(line for line in readme.splitlines() if line.startswith("S1 OWNER QUEUE (every thread"))
        self.assertNotIn("since=", thread)
        self.assertIn("comments?per_page=10&page=<p> for p = ceil(N/10) and at most 3 earlier pages", thread)


class QueueRecovery(unittest.TestCase):
    """The bounded #1156 walk: the issue read gives N, then pages of 10 comments from ceil(N/10) back, at most 4 pages."""

    @staticmethod
    def stream(n, queue_at=None, author="Donh91", flagged=False):
        """n comments of #1156, oldest first; comment number queue_at (1-based) is a queue comment."""
        rows = [{"id": i, "user": {"login": "Donh91" if i % 3 else "github-actions[bot]"}, "created_at": "2026-11-30T10:00:00Z",
                 "body": f"S1_HEARTBEAT_v1 n={i}"} for i in range(1, n + 1)]
        if queue_at is not None:
            q, _ = raised()
            first = "S1_OWNER_DECISION_QUEUE_v1 contract=S1_OWNER_DECISION_QUEUE_v1" + (" recovered_from_seed=true" if flagged else "")
            rows[queue_at - 1] = {"id": queue_at, "user": {"login": author}, "created_at": "2026-11-30T12:00:00Z",
                                  "body": first + "\n```json\n" + json.dumps(q, ensure_ascii=False, indent=2) + "\n```"}
        return rows

    def reader(self, rows, log=None):
        def read(page):
            if log is not None:
                log.append(page)
            return rows[(page - 1) * Q.RECOVERY_PER_PAGE: page * Q.RECOVERY_PER_PAGE]
        return read

    def test_page_arithmetic(self):
        for n, pages in ((0, []), (1, [1]), (9, [1]), (10, [1]), (11, [2, 1]), (20, [2, 1]), (30, [3, 2, 1]), (40, [4, 3, 2, 1]),
                         (41, [5, 4, 3, 2]), (50, [5, 4, 3, 2]), (51, [6, 5, 4, 3]), (1620, [162, 161, 160, 159]),
                         (1621, [163, 162, 161, 160])):
            with self.subTest(n=n):
                self.assertEqual(Q.recovery_pages(n), pages)
                self.assertLessEqual(len(pages), 4)
                covered = [i for p in pages for i in range((p - 1) * 10 + 1, min(p * 10, n) + 1)]
                self.assertEqual(sorted(covered), list(range(max(1, n - len(covered) + 1), n + 1)))   # the newest comments
                self.assertLessEqual(len(covered), 40)
        for bad in (-1, True, "10", 1.0, None):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    Q.recovery_pages(bad)

    def test_a_queue_on_the_4th_last_page_is_found_and_on_the_5th_last_page_is_not(self):
        n = 100                                                       # pages 1-10; the 4th-last page is 7, the 5th-last is 6
        for queue_at, page in ((61, 7), (70, 7), (100, 10), (91, 10), (81, 9)):
            with self.subTest(queue_at=queue_at):
                log = []
                q, how = Q.recover(n, self.reader(self.stream(n, queue_at), log), empty_queue())
                self.assertEqual((how["source"], how["page"], how["comment_id"], how["from_seed"]), ("comment", page, queue_at, False))
                self.assertEqual(len(q["items"]), 1)
                self.assertEqual(log, list(range(10, page - 1, -1)))  # newest first, stopping at the first page with a queue
                self.assertEqual(how["posted_utc"], "2026-11-30T12:00:00Z")
                self.assertEqual(how["repost"], page < 9)               # not on the first two pages read: re-post it
        for queue_at in (60, 51, 1, None):                            # the 5th-last page or older: never read
            with self.subTest(queue_at=queue_at):
                log = []
                q, how = Q.recover(n, self.reader(self.stream(n, queue_at), log), empty_queue())
                self.assertEqual(log, [10, 9, 8, 7])
                self.assertEqual((how["source"], how["from_seed"], how["repost"], how["comment_id"]), ("seed", True, True, None))
                self.assertEqual(q, empty_queue())

    def test_a_short_last_page_still_reads_at_most_four_pages(self):
        n = 101                                                       # the last page holds one comment: 31 comments are read
        log = []
        _q, how = Q.recover(n, self.reader(self.stream(n, 71), log), empty_queue())
        self.assertEqual((log, how["source"]), ([11, 10, 9, 8], "comment"))
        _q, how = Q.recover(n, self.reader(self.stream(n, 70), []), empty_queue())
        self.assertEqual(how["source"], "seed")
        self.assertEqual(Q.recover(0, self.reader([]), empty_queue())[1]["source"], "seed")   # no comment at all

    def test_only_the_owner_accounts_queue_comment_counts_and_the_newest_on_a_page_wins(self):
        rows = self.stream(20, 18, author="someone-else")
        self.assertEqual(Q.recover(20, self.reader(rows), empty_queue())[1]["source"], "seed")
        rows = self.stream(20, 12)
        newer = copy.deepcopy(rows[11])
        newer["id"] = 15
        rows[14] = newer
        self.assertEqual(Q.recover(20, self.reader(rows), empty_queue())[1]["comment_id"], 15)
        rows = self.stream(20, 19, flagged=True)                      # the seed-recovery mark survives until the next re-post
        self.assertTrue(Q.recover(20, self.reader(rows), empty_queue())[1]["from_seed"])

    def test_a_failed_read_or_a_broken_queue_leaves_q_unknown(self):
        def refused(page):
            raise OSError("connector refused")
        with self.assertRaises(OSError):
            Q.recover(30, refused, empty_queue())
        for broken in ("S1_OWNER_DECISION_QUEUE_v1\nno block", "S1_OWNER_DECISION_QUEUE_v1\n```json\n{not json\n```",
                       "S1_OWNER_DECISION_QUEUE_v1\n```json\n{\"contract\": \"X\"}\n```"):
            with self.subTest(broken=broken[:40]):
                rows = self.stream(30)
                rows[25] = {"id": 26, "user": {"login": "Donh91"}, "created_at": "2026-11-30T12:00:00Z", "body": broken}
                with self.assertRaises(ValueError):
                    Q.recover(30, self.reader(rows), empty_queue())
        with self.assertRaises(ValueError):
            Q.recover(30, lambda page: {"message": "Not Found"}, empty_queue())

    def test_cli_pages(self):
        import subprocess
        for n, pages in ((0, []), (1620, [162, 161, 160, 159])):
            with self.subTest(n=n):
                out = subprocess.run([sys.executable, str(ROOT / "scripts" / "s1_decisions" / "owner_queue.py"), "pages", "--comments", str(n)],
                                     capture_output=True, text=True, check=True)
                self.assertEqual(json.loads(out.stdout), pages)

    def test_cli_render(self):
        import subprocess
        out = subprocess.run([sys.executable, str(ROOT / "scripts" / "s1_decisions" / "render_banner.py"), "--queue", str(QUEUE_PATH),
                              "--now", "2026-11-30T14:00:00Z", "--thread"], capture_output=True, text=True, check=True)
        self.assertEqual(out.stdout, "S1_OWNER_QUEUE: 0\n")


class QueueCompaction(unittest.TestCase):
    """The posted queue stays bounded: every pending item, plus the 20 newest resolved entries and none older than 14 days
    (whichever bound is hit first). A dropped entry is first folded into rule_stats, so no learning is lost."""

    @staticmethod
    def esc_for(i, now):
        e = no_freeze(now_utc=now)
        e["targets"][0]["pr"], e["targets"][1]["pr"] = 10000 + i, 20000 + i
        return e

    def raise_item(self, q, i, now):
        e = self.esc_for(i, now)
        q, added = Q.add(q, RE.route(e, ledger()), e, now)
        self.assertTrue(added)
        return q, e, next(it["id"] for it in q["items"] if it["targets"] == [10000 + i, 20000 + i])

    def test_size_stays_bounded_across_500_resolutions_and_counters_are_preserved(self):
        clock = PL.parse_utc(T0)
        stamp = lambda h: PL.fmt_utc(clock + __import__("datetime").timedelta(hours=h))
        q = empty_queue()
        for i in range(25):                                          # pending items that are never answered
            q, _e, _id = self.raise_item(q, 900 + i, stamp(0))
        pending = sorted(it["id"] for it in q["items"])
        want = {"decided": 0, "auto": 0, "expired": 0}
        sizes = []
        for i in range(500):                                         # one per hour: 500 h is more than 14 days
            now = stamp(1 + i)
            q, e, item_id = self.raise_item(q, i, now)
            if i % 5 == 4:
                q = Q.expire(q, {str(10000 + i): "closed", str(20000 + i): "merged"}, now)
                want["expired"] += 1
            else:
                q, _l = Q.resolve(q, ledger(), item_id, "PARKÉR", f"{SRC}{i}", now)
                want["decided"] += 1
                if i % 2 == 0:                                       # S1 executes the answer and spends it
                    r = RE.route(dict(e, now_utc=now), ledger(), queue=q)
                    self.assertEqual(r["matched_rule"], f"OWNER_ANSWER:{item_id}")
                    q = Q.consume(q, r, now)
                    want["auto"] += 1
            # the bound itself, not the module constants: 20 full entries, plus at most 20 slim unspent owner answers
            self.assertLessEqual(len(q["resolved"]), 40)
            self.assertLessEqual(sum("question_da" in r["item"] for r in q["resolved"]), 20)
            self.assertEqual(Q.validate_queue(q), [])
            totals = Q.resolution_totals(q)
            self.assertEqual((totals["OWNER_ANSWER"]["resolved"], totals["OWNER_ANSWER"]["auto"], totals["EXPIRED_FACTS_GONE"]["resolved"]),
                             (want["decided"], want["auto"], want["expired"]), i)
            self.assertEqual(totals["OWNER_ANSWER"]["minted"], 0)
            sizes.append(len(json.dumps(q, ensure_ascii=False)))
        self.assertEqual(sorted(it["id"] for it in q["items"]), pending)           # pending items are never dropped
        self.assertEqual(len(q["resolved"]), 40)
        self.assertLessEqual(max(sizes), int(1.05 * sizes[80]))                     # flat once the cap is reached
        self.assertLess(max(sizes), 80_000)

    def test_the_oldest_resolved_entry_is_dropped_first(self):
        q = empty_queue()
        sources = []
        for i in range(20 + 1):
            now = f"2026-11-30T{14 + i // 60:02d}:{i % 60:02d}:00Z"
            q, e, item_id = self.raise_item(q, i, now)
            q, _l = Q.resolve(q, ledger(), item_id, "PARKÉR", f"{SRC}{i}", now)
            q = Q.consume(q, RE.route(dict(e, now_utc=now), ledger(), queue=q), now)   # spent: an unspent one is kept
            sources.append(f"{SRC}{i}")
        self.assertEqual([r["source"] for r in q["resolved"]], sources[1:])          # the first one went, nothing else
        self.assertEqual(q["rule_stats"], {"OWNER_ANSWER": {"resolved": 1, "auto": 1, "minted": 0}})

    def test_resolved_entries_older_than_14_days_are_dropped_before_the_count_cap(self):
        q = empty_queue()
        for i, now in enumerate(("2026-11-01T10:00:00Z", "2026-11-16T09:59:59Z", "2026-11-16T10:00:00Z", "2026-11-29T10:00:00Z")):
            q, _e, item_id = self.raise_item(q, i, now)
            q, _l = Q.resolve(q, ledger(), item_id, "PARKÉR", f"{SRC}{i}", now)
        q, _e, _id = self.raise_item(q, 99, "2026-11-30T10:00:00Z")               # any later queue change compacts
        self.assertEqual([r["source"] for r in q["resolved"]], [f"{SRC}2", f"{SRC}3"])  # 14 d before 11-30T10:00 is kept
        self.assertEqual(q["rule_stats"]["OWNER_ANSWER"]["resolved"], 2)
        self.assertEqual(len(q["items"]), 1)

    def test_a_minted_rule_and_an_expiry_are_counted_when_dropped(self):
        q = empty_queue()
        remember = {"outcome": "PARK:STALE_RESEARCH", "predicates": {"path_classes_subset": ["RESEARCH"]}, "reversible": True}
        q, _e, item_id = self.raise_item(q, 0, "2026-11-01T10:00:00Z")
        q, l2 = Q.resolve(q, ledger(), item_id, "PARKÉR, husk det", SRC, "2026-11-01T10:00:00Z", remember=remember)
        self.assertEqual(l2["rules"][-1]["id"], "R4")                                 # the rule itself lives in the ledger
        q, _e, _id = self.raise_item(q, 1, "2026-11-01T11:00:00Z")
        q = Q.expire(q, {"10001": "closed", "20001": "closed"}, "2026-11-01T11:00:00Z")
        before = Q.resolution_totals(q)
        q, _e, _id = self.raise_item(q, 2, "2026-11-30T10:00:00Z")
        self.assertEqual(q["resolved"], [])
        self.assertEqual(q["rule_stats"], {"OWNER_ANSWER": {"resolved": 1, "auto": 0, "minted": 1}, "EXPIRED_FACTS_GONE": {"resolved": 1}})
        self.assertEqual(Q.resolution_totals(q), before)

    def test_compaction_never_resurfaces_an_older_answer(self):
        # find_owner_answer lets the newest entry for the same heads hide every older one. Compaction keeps a suffix of the
        # resolved list, so it can drop a newer entry only together with every older one.
        q = empty_queue()
        e = self.esc_for(0, "2026-11-30T10:00:00Z")
        q, _ = Q.add(q, RE.route(e, ledger()), e, "2026-11-30T10:00:00Z")
        old = q["items"][0]
        q, _l = Q.resolve(q, ledger(), old["id"], "PARKÉR", SRC, "2026-11-30T10:00:00Z")
        newer = copy.deepcopy(q["resolved"][0])
        newer.update(owner_decision="måske", source=SRC + "x", resolved_utc="2026-11-30T11:00:00Z")
        q["resolved"].append(newer)                                                   # an unclear, newer answer for the same heads
        for i in range(20 - 1):
            q, _e, item_id = self.raise_item(q, 100 + i, "2026-11-30T12:00:00Z")
            q, _l = Q.resolve(q, ledger(), item_id, "PARKÉR", f"{SRC}{i}", "2026-11-30T12:00:00Z")
        self.assertNotIn(SRC, [r["source"] for r in q["resolved"]])
        self.assertIn(SRC + "x", [r["source"] for r in q["resolved"]])
        self.assertIsNone(RE.route(dict(e, now_utc="2026-11-30T13:00:00Z"), ledger(), queue=q)["owner_answer"])

    def test_rule_stats_are_validated(self):
        q, _ = raised()
        self.assertEqual(Q.validate_queue(dict(q, rule_stats={})), [])
        self.assertEqual(Q.validate_queue(dict(q, rule_stats={"OWNER_ANSWER": {"resolved": 3, "auto": 1, "minted": 0}})), [])
        for bad in ([], {"R1": {"resolved": 1}}, {"OWNER_ANSWER": {"resolved": -1, "auto": 0, "minted": 0}},
                    {"OWNER_ANSWER": {"resolved": True, "auto": 0, "minted": 0}}, {"OWNER_ANSWER": {"resolved": 1}},
                    {"EXPIRED_FACTS_GONE": {"resolved": 1, "auto": 1}}):
            with self.subTest(bad=bad):
                self.assertIn("BAD_RULE_STATS", Q.validate_queue(dict(q, rule_stats=bad)))
        self.assertIn("BAD_FIELDS", Q.validate_queue(dict(q, other=1)))

    def test_health_reports_the_queue_counters_across_compaction(self):
        q = empty_queue()
        for i in range(20 + 5):
            now = "2026-11-30T15:00:00Z"
            q, e, item_id = self.raise_item(q, i, now)
            q, _l = Q.resolve(q, ledger(), item_id, "PARKÉR", f"{SRC}{i}", now)
            q = Q.consume(q, RE.route(dict(e, now_utc=now), ledger(), queue=q), now)
        for i in (50, 51, 52):
            q, _e, _id = self.raise_item(q, i, "2026-11-30T15:30:00Z")
        q = Q.expire(q, {"10050": "closed", "20050": "merged", "10051": "closed", "20051": "closed"}, "2026-11-30T15:30:00Z")
        self.assertEqual(len(q["resolved"]), 20)
        h = H.health(ledger(), [], "2026-11-30T16:00:00Z", queue=q)
        self.assertEqual(h["queue"], {"pending": 1, "owner_answers": {"resolved": 25, "auto": 25, "minted": 0}, "expired": 2})
        self.assertTrue(H.verify(h))
        self.assertNotIn("queue", H.health(ledger(), [], "2026-11-30T16:00:00Z"))


class AutoDispositionSettles(unittest.TestCase):
    """Codex 4743729655 (#2416) and 4743752182 (#2419): a pending item that later became automatically resolvable stayed in
    the queue after S1 acted on the auto decision, so the banner kept asking the owner and climbed to L3."""

    def queued_then_frozen(self):
        q, added = raised()                                             # research freeze off: no precedent, the owner is asked
        self.assertTrue(added)
        later = "2026-11-30T16:45:00Z"
        e = json.loads(FIXTURE.read_text(encoding="utf-8"))
        e["now_utc"] = later                                            # the freeze came on: R1 parks it, and S1 agrees
        r = RE.route(e, ledger(), queue=q)
        self.assertEqual((r["decision"], r["auto"], r["matched_rule"]), ("PARK:RESEARCH_FREEZE_HOLD", True, "R1"))
        return q, r, e, later

    def test_settle_retires_the_pending_item_after_the_auto_disposition(self):
        q, r, e, later = self.queued_then_frozen()
        item = q["items"][0]
        q2, settled = Q.settle(q, r, e, later)
        self.assertTrue(settled)
        self.assertEqual(q2["items"], [])
        entry = q2["resolved"][-1]
        self.assertEqual((entry["resolution"], entry["item"]["id"], entry["decision"], entry["matched_rule"], entry["receipt_sha256"],
                          entry["resolved_utc"]), ("AUTO_DECIDED", item["id"], "PARK:RESEARCH_FREEZE_HOLD", "R1", r["receipt_sha256"], later))
        self.assertIsNone(entry["owner_decision"])
        self.assertEqual((q2["version"], q2["updated_utc"]), (q["version"] + 1, later))
        self.assertEqual(Q.validate_queue(q2), [])
        self.assertEqual(B.render(q2, "2026-12-04T16:45:00Z"), B.EMPTY)             # no banner, no L3 days later
        self.assertEqual(Q.resolution_totals(q2)["AUTO_DECIDED"], {"resolved": 1})
        self.assertIsNone(RE.route(dict(e, now_utc="2026-11-30T17:45:00Z"), ledger(), queue=q2)["owner_answer"])
        self.assertEqual(Q.settle(q2, r, e, later), (q2, False))                    # nothing pending: nothing changes

    def test_settle_matches_the_item_by_action_targets_and_subject_only(self):
        q, r, e, later = self.queued_then_frozen()
        other = no_freeze(now_utc=T0)
        other["targets"] = other["targets"][:1]                                      # #2161 alone is another item
        q, _ = Q.add(q, RE.route(other, ledger()), other, T0)
        self.assertEqual(len(q["items"]), 2)
        q2, settled = Q.settle(q, r, e, later)
        self.assertTrue(settled)
        self.assertEqual([it["targets"] for it in q2["items"]], [[2161]])
        q3, settled = Q.settle(q, r, e, later)                                       # the same settle is deterministic
        self.assertEqual(q3, q2)

    def test_settle_refuses_anything_but_a_verified_auto_receipt_of_this_escalation(self):
        q, r, e, later = self.queued_then_frozen()
        owner = RE.route(no_freeze(now_utc=later), ledger())
        tampered = dict(r, decision="AUTO_APPROVE")
        for name, receipt, esc in (("owner required", owner, no_freeze(now_utc=later)), ("tampered", tampered, e),
                                   ("other escalation", r, dict(e, now_utc="2026-11-30T17:00:00Z")), ("not a receipt", None, e)):
            with self.subTest(name):
                with self.assertRaises(ValueError):
                    Q.settle(q, receipt, esc, later)
        with self.assertRaises(ValueError):
            Q.settle(q, r, e, "later")

    def test_a_settled_entry_is_compacted_and_counted(self):
        q, r, e, later = self.queued_then_frozen()
        q, _ = Q.settle(q, r, e, later)
        q, _ = raised(q, esc=dict(no_freeze(now_utc="2026-12-20T10:00:00Z"), subject="later"), now="2026-12-20T10:00:00Z")
        self.assertEqual(q["resolved"], [])
        self.assertEqual(q["rule_stats"], {"AUTO_DECIDED": {"resolved": 1}})
        self.assertEqual(Q.validate_queue(q), [])

    def test_cli_settle(self):
        import subprocess
        import tempfile
        q, r, e, later = self.queued_then_frozen()
        with tempfile.TemporaryDirectory() as tmp:
            qp, ep, rp = Path(tmp, "q.json"), Path(tmp, "e.json"), Path(tmp, "r.json")
            qp.write_text(json.dumps(q), encoding="utf-8")
            ep.write_text(json.dumps(e), encoding="utf-8")
            rp.write_text(json.dumps(r), encoding="utf-8")
            outs = [subprocess.run([sys.executable, str(ROOT / "scripts" / "s1_decisions" / "owner_queue.py"), "settle", "--queue", str(qp),
                                    "--ledger", str(LEDGER_PATH), "--receipt", str(rp), "--escalation", str(ep), "--now", later],
                                   capture_output=True, text=True, check=True).stdout.strip() for _ in range(2)]
            self.assertEqual(outs, ["SETTLED", "NOTHING_PENDING"])
            self.assertEqual(json.loads(qp.read_text(encoding="utf-8"))["items"], [])

    def test_readme_step5_settles_after_an_auto_disposition(self):
        text = (ROOT / "00_FMOS" / "S1_DECISIONS" / "README.md").read_text(encoding="utf-8")
        step5 = text.split("```text\n5. DECISIONS", 1)[1].split("\n```", 1)[0]
        self.assertIn("owner_queue.py settle", step5)


class UnconsumedAnswersSurviveCompaction(unittest.TestCase):
    """Codex 4743729663: the 20-entry history cap dropped owner answers that S1 had not executed yet, so the owner's
    decision was lost. An executable, unspent answer stays until it is spent or 14 days old, outside the 20 newest."""

    esc_for = staticmethod(QueueCompaction.esc_for)

    def answer(self, q, i, now, words="PARKÉR"):
        e = self.esc_for(i, now)
        q, added = Q.add(q, RE.route(e, ledger()), e, now)
        self.assertTrue(added)
        item_id = next(it["id"] for it in q["items"] if it["targets"] == [10000 + i, 20000 + i])
        q, _l = Q.resolve(q, ledger(), item_id, words, f"{SRC}{i}", now)
        return q, e, item_id

    def test_21_unspent_answers_are_all_still_executed(self):
        q = empty_queue()
        answers = []
        for i in range(21):
            q, e, item_id = self.answer(q, i, f"2026-11-30T14:{i:02d}:00Z")
            answers.append((e, item_id))
        self.assertEqual(q["items"], [])
        for e, item_id in answers:                                          # the first one too, though 20 newer were resolved
            r = RE.route(dict(e, now_utc="2026-11-30T15:00:00Z"), ledger(), queue=q)
            self.assertEqual((r["auto"], r["matched_rule"]), (True, f"OWNER_ANSWER:{item_id}"))
            q = Q.consume(q, r, "2026-11-30T15:00:00Z")
        self.assertLessEqual(len(q["resolved"]), Q.RESOLVED_KEEP)       # once spent they are ordinary history again
        self.assertEqual(Q.resolution_totals(q)["OWNER_ANSWER"], {"resolved": 21, "auto": 21, "minted": 0})

    def test_kept_answers_are_slim_and_still_spendable(self):
        q, e0, id0 = self.answer(empty_queue(), 0, "2026-11-30T14:00:00Z")
        first = (e0, id0)
        for i in range(1, 25):
            q, _e, _id = self.answer(q, i, "2026-11-30T14:00:00Z")
        kept = next(entry for entry in q["resolved"] if entry["item"]["id"] == first[1])
        self.assertEqual(set(kept["item"]), set(Q.ANSWER_ITEM_FIELDS))
        self.assertEqual(Q.validate_queue(q), [])
        r = RE.route(dict(first[0], now_utc="2026-11-30T15:00:00Z"), ledger(), queue=q)
        self.assertEqual(r["matched_rule"], f"OWNER_ANSWER:{first[1]}")
        q2 = Q.consume(q, r, "2026-11-30T15:00:00Z")
        self.assertEqual(Q.resolution_totals(q2)["OWNER_ANSWER"], {"resolved": 25, "auto": 1, "minted": 0})
        self.assertNotIn(first[1], [x["item"]["id"] for x in q2["resolved"]])        # spent, so ordinary history: dropped
        self.assertIsNone(RE.route(dict(first[0], now_utc="2026-11-30T16:00:00Z"), ledger(), queue=q2)["owner_answer"])

    def test_spent_held_unclear_and_hidden_answers_are_still_capped(self):
        for name, words, spend in (("spent", "PARKÉR", True), ("held: an irreversible approval", "OPDATÉR", False),
                                   ("unclear", "PARKÉR ikke", False)):
            with self.subTest(name):
                q = empty_queue()
                for i in range(Q.RESOLVED_KEEP + 5):
                    q, e, _id = self.answer(q, i, "2026-11-30T14:00:00Z", words)
                    if spend:
                        q = Q.consume(q, RE.route(dict(e, now_utc="2026-11-30T14:00:00Z"), ledger(), queue=q), "2026-11-30T14:00:00Z")
                self.assertEqual(len(q["resolved"]), Q.RESOLVED_KEEP)
                self.assertEqual(Q.resolution_totals(q)["OWNER_ANSWER"]["resolved"], Q.RESOLVED_KEEP + 5)

    def test_a_hidden_answer_is_never_kept_without_the_entry_that_hides_it(self):
        # find_owner_answer stops at the newest entry for the same heads. An older clear answer behind a newer unclear one
        # is dead: if compaction kept it and dropped the newer one, it would be executed.
        q = empty_queue()
        e = self.esc_for(0, "2026-11-30T10:00:00Z")
        q, _ = Q.add(q, RE.route(e, ledger()), e, "2026-11-30T10:00:00Z")
        q, _l = Q.resolve(q, ledger(), q["items"][0]["id"], "PARKÉR", SRC, "2026-11-30T10:00:00Z")
        newer = copy.deepcopy(q["resolved"][0])
        newer.update(owner_decision="PARKÉR, måske", source=SRC + "x", resolved_utc="2026-11-30T11:00:00Z")
        q["resolved"].append(newer)
        for i in range(1, Q.RESOLVED_KEEP + 1):
            q, _e, _id = self.answer(q, i, "2026-11-30T12:00:00Z", "OPDATÉR")
        self.assertNotIn(SRC, [r["source"] for r in q["resolved"]])
        self.assertIsNone(RE.route(dict(e, now_utc="2026-11-30T13:00:00Z"), ledger(), queue=q)["owner_answer"])

    def test_an_unspent_answer_is_void_after_14_days_and_the_extra_set_is_bounded(self):
        q = empty_queue()
        q, e, item_id = self.answer(q, 0, "2026-11-01T10:00:00Z")
        for i in range(1, Q.RESOLVED_KEEP + 1):
            q, _e, _id = self.answer(q, i, "2026-11-10T10:00:00Z", "OPDATÉR")
        self.assertIn(item_id, [x["item"]["id"] for x in q["resolved"]])
        q, _e, _id = self.answer(q, 99, "2026-11-15T10:00:01Z", "OPDATÉR")
        self.assertNotIn(item_id, [x["item"]["id"] for x in q["resolved"]])
        self.assertIsNone(RE.route(dict(e, now_utc="2026-11-15T11:00:00Z"), ledger(), queue=q)["owner_answer"])
        q = empty_queue()
        n = Q.RESOLVED_KEEP + Q.ANSWER_KEEP + 3
        for i in range(n):
            q, _e, _id = self.answer(q, i, "2026-11-30T14:00:00Z")
        self.assertEqual(len(q["resolved"]), Q.RESOLVED_KEEP + Q.ANSWER_KEEP)
        self.assertEqual([x["source"] for x in q["resolved"]], [f"{SRC}{i}" for i in range(3, n)])   # the oldest go first
        self.assertEqual(Q.resolution_totals(q)["OWNER_ANSWER"]["resolved"], n)
        self.assertLess(len(json.dumps(q, ensure_ascii=False)), 80_000)


class ShowingsAreCounted(unittest.TestCase):
    """Codex 4743752211: step 5 never counted a showing, so three showings never made L2. S1 now runs shown once per
    printed banner. The count stops at the L2 threshold, so an unanswered item does not re-post the queue every hour."""

    def test_showings_saturate_at_the_l2_threshold(self):
        q, _ = raised()
        versions = []
        for h in range(5):
            q = Q.mark_shown(q, f"2026-11-30T{14 + h:02d}:45:00Z")
            versions.append(q["version"])
        self.assertEqual((q["items"][0]["times_shown"], q["items"][0]["level"], q["items"][0]["last_shown_utc"]),
                         (Q.SHOWN_SATURATE, "L2", "2026-11-30T16:45:00Z"))
        self.assertEqual(versions[2:], [versions[2]] * 3)                        # the 4th and 5th showing change nothing
        self.assertEqual(Q.mark_shown(empty_queue(), T0), empty_queue())         # nothing pending: no new version, no re-post
        self.assertIn("vist 3+×", B.render(q, "2026-11-30T19:45:00Z"))

    def test_readme_step5_counts_each_banner_showing(self):
        text = (ROOT / "00_FMOS" / "S1_DECISIONS" / "README.md").read_text(encoding="utf-8")
        step5 = text.split("```text\n5. DECISIONS", 1)[1].split("\n```", 1)[0]
        self.assertIn("owner_queue.py shown", step5)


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

"""S1 decisions: an owner answer recorded in the queue is executed on the next run (key 1 = owner authority).

When Q holds a resolved item for the same action, the same targets and the same target heads, the owner's answer is the
decision: S1's recommendation and the precedent rules are ignored. The router returns auto=true with
matched_rule=OWNER_ANSWER:<item id> only when the decision is reversible and no hard line is hit. Otherwise the owner acts
manually and the item goes back to the queue with a note. An answer is single use (owner_queue.py consume after S1 acted)
and bound to the target heads, so a new head makes it stale.
"""
import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "s1_decisions"))

import owner_queue as Q  # noqa: E402
import precedent_ledger as PL  # noqa: E402
import route_escalation as RE  # noqa: E402

HERE = Path(__file__).resolve().parent
LEDGER_PATH = ROOT / "00_FMOS" / "S1_DECISIONS" / "PRECEDENT_LEDGER.json"
QUEUE_PATH = ROOT / "00_FMOS" / "S1_DECISIONS" / "OWNER_DECISION_QUEUE.json"
FIXTURE = HERE / "fixtures" / "escalation_20261130_branch_update.json"
SRC = "https://github.com/Donh91/Investering-Framework-Archive-v1/issues/1156#issuecomment-9"
T0, T1, T2 = "2026-11-30T13:45:00Z", "2026-11-30T16:00:00Z", "2026-11-30T16:45:00Z"


def ledger():
    return json.loads(LEDGER_PATH.read_text(encoding="utf-8"))


def esc(now=T0, freeze=False, rec="PARK:STALE_RESEARCH", **changes):
    e = json.loads(FIXTURE.read_text(encoding="utf-8"))
    e["gates"]["research_freeze"] = freeze
    e["now_utc"], e["s1_recommendation"] = now, rec
    e.update(changes)
    return e


def research_target(pr=7, head="a" * 40, files=("06_RESEARCH_LAB/x/NOTE.md",), risk="LOW"):
    return {"pr": pr, "head": head, "state": "open", "draft": False, "labels": [], "risk_class": risk,
            "ahead": 1, "behind": 5, "files": [{"path": f, "status": "modified", "additions": 1, "deletions": 1} for f in files]}


def rehash(receipt, **changes):
    """A receipt's self-hash is not a signature: anyone can edit a receipt and recompute it."""
    out = {k: v for k, v in receipt.items() if k != "receipt_sha256"}
    out.update(changes)
    out["receipt_sha256"] = PL.canonical_sha256(out)
    return out


def answered(words, escalation=None, now=T0, at=T1):
    """Raise the escalation to the owner, then resolve its item with the owner's words, as step 5 does."""
    e = escalation or esc(now=now)
    receipt = RE.route(e, ledger())
    assert receipt["decision"] == "OWNER_REQUIRED", receipt["reasons"]
    q, added = Q.add(json.loads(QUEUE_PATH.read_text(encoding="utf-8")), receipt, e, now)
    assert added
    item_id = q["items"][0]["id"]
    q, _l = Q.resolve(q, ledger(), item_id, words, SRC, at)
    return q, item_id


class OwnerAnswerIsExecuted(unittest.TestCase):
    def test_owner_parker_is_executed_on_the_next_run(self):
        q, item_id = answered("#2161 #2331 PARKÉR")
        r = RE.route(esc(now=T2), ledger(), queue=q)
        self.assertEqual((r["decision"], r["auto"], r["matched_rule"]), ("PARK:OWNER_ANSWER", True, f"OWNER_ANSWER:{item_id}"))
        self.assertEqual(r["owner_answer"]["item"], item_id)
        self.assertEqual(r["owner_answer"]["source"], SRC)
        self.assertIsNone(r["owner_item"])
        self.assertTrue(RE.verify_receipt(r))

    def test_without_the_queue_nothing_changes(self):
        q, _ = answered("#2161 #2331 PARKÉR")
        r = RE.route(esc(now=T2), ledger())
        self.assertEqual(r["decision"], "OWNER_REQUIRED")
        self.assertIsNone(r["owner_answer"])

    def test_s1_recommendation_is_ignored(self):
        q, item_id = answered("#2161 #2331 PARKÉR")
        for rec in ("OWNER_REQUIRED", "AUTO_APPROVE", "AUTO_DENY", "PARK:SOMETHING_ELSE"):
            with self.subTest(rec=rec):
                r = RE.route(esc(now=T2, rec=rec), ledger(), queue=q)
                self.assertEqual((r["decision"], r["matched_rule"]), ("PARK:OWNER_ANSWER", f"OWNER_ANSWER:{item_id}"))

    def test_owner_answer_outranks_a_rule(self):
        # The freeze came on after the owner answered: R1 matches and S1 agrees with R1, but the owner's PARKÉR decides.
        q, item_id = answered("#2161 #2331 parker")                    # accents and case do not matter
        r = RE.route(esc(now=T2, freeze=True, rec="PARK:RESEARCH_FREEZE_HOLD"), ledger(), queue=q)
        self.assertEqual((r["decision"], r["matched_rule"]), ("PARK:OWNER_ANSWER", f"OWNER_ANSWER:{item_id}"))
        self.assertEqual(r["matched_rules"], ["R1"])                   # recorded, not used

    def test_a_reversible_owner_approval_is_executed(self):
        e = esc(action="REQUEST_REVIEW", targets=[research_target()], rec="OWNER_REQUIRED")
        q, item_id = answered("#7 ANMOD", escalation=e)
        r = RE.route(dict(e, now_utc=T2), ledger(), queue=q)
        self.assertEqual((r["decision"], r["auto"], r["matched_rule"]), ("AUTO_APPROVE", True, f"OWNER_ANSWER:{item_id}"))

    def test_a_keep_answer_is_an_auto_deny(self):
        e = esc(action="CLOSE", targets=[research_target()], rec="AUTO_APPROVE")
        q, item_id = answered("#7 BEHOLD", escalation=e)
        r = RE.route(dict(e, now_utc=T2), ledger(), queue=q)
        self.assertEqual((r["decision"], r["auto"], r["matched_rule"]), ("AUTO_DENY", True, f"OWNER_ANSWER:{item_id}"))


class OwnerAnswerIsBounded(unittest.TestCase):
    def test_a_stale_head_is_not_executed(self):
        q, _ = answered("#2161 #2331 PARKÉR")
        e = esc(now=T2)
        e["targets"][1]["head"] = "b" * 40                             # #2331 got a new commit after the answer
        r = RE.route(e, ledger(), queue=q)
        self.assertEqual(r["decision"], "OWNER_REQUIRED")
        self.assertFalse(r["auto"])
        self.assertIsNone(r["owner_answer"])
        self.assertIn("NO_PRECEDENT", r["reasons"])
        q2, added = Q.add(q, r, e, T2)                                  # the owner is asked again, about the new head
        self.assertTrue(added)
        self.assertEqual(q2["items"][0]["target_heads"]["2331"], "b" * 40)

    def test_a_target_without_a_valid_head_never_matches(self):
        q, _ = answered("#2161 #2331 PARKÉR")
        e = esc(now=T2)
        e["targets"][0]["head"] = "not-a-sha"
        self.assertIsNone(RE.route(e, ledger(), queue=q)["owner_answer"])
        raised_headless = esc()                                         # raised without a head, answered, asked again without one
        raised_headless["targets"][0]["head"] = None
        q, _ = answered("#2161 #2331 PARKÉR", escalation=raised_headless)
        self.assertIsNone(q["resolved"][0]["item"]["target_heads"]["2161"])
        self.assertIsNone(RE.route(dict(raised_headless, now_utc=T2), ledger(), queue=q)["owner_answer"])

    def test_a_hard_line_stays_owner_required_even_with_an_owner_answer(self):
        e = esc(action="MERGE", targets=[research_target(risk="HIGH_IMPACT")], rec="OWNER_REQUIRED")
        for words in ("#7 MERGE", "#7 PARKÉR"):
            with self.subTest(words=words):
                q, item_id = answered(words, escalation=e)
                r = RE.route(dict(e, now_utc=T2), ledger(), queue=q)
                self.assertEqual(r["decision"], "OWNER_REQUIRED")
                self.assertFalse(r["auto"])
                self.assertIsNone(r["matched_rule"])
                self.assertIn("HARD_LINE:HIGH_IMPACT_MERGE", r["reasons"])
                self.assertIn(f"OWNER_ANSWER_HELD:{item_id}", r["reasons"])
                self.assertEqual(r["owner_item"]["owner_answer"]["item"], item_id)
                q2, added = Q.add(q, r, dict(e, now_utc=T2), T2)       # back to the owner, who acts manually
                self.assertTrue(added)
                self.assertTrue(any("manuelt" in line for line in q2["items"][0]["evidence"]), q2["items"][0]["evidence"])

    def test_every_hard_line_flag_holds_an_owner_answer(self):
        q, item_id = answered("#2161 #2331 PARKÉR")
        for flag in ("moves_funds", "publishes_private_data", "touches_credentials", "deletes_data", "workflow_permissions_changed"):
            with self.subTest(flag=flag):
                r = RE.route(esc(now=T2, facts={flag: True}), ledger(), queue=q)
                self.assertEqual(r["decision"], "OWNER_REQUIRED")
                self.assertIn(f"OWNER_ANSWER_HELD:{item_id}", r["reasons"])

    def test_an_irreversible_owner_approval_is_held_and_no_rule_overrules_it(self):
        # OPDATÉR approves a branch update, which only a force-push undoes. R1 would park it and S1 agrees with R1:
        # the owner's answer still wins, so nothing is done automatically and the owner updates the branch himself.
        q, item_id = answered("#2161 #2331 OPDATÉR")
        r = RE.route(esc(now=T2, freeze=True, rec="PARK:RESEARCH_FREEZE_HOLD"), ledger(), queue=q)
        self.assertEqual(r["decision"], "OWNER_REQUIRED")
        self.assertFalse(r["auto"])
        self.assertIn("IRREVERSIBLE", r["reasons"])
        self.assertIn(f"OWNER_ANSWER_HELD:{item_id}", r["reasons"])
        self.assertEqual(r["owner_answer"]["outcome"], "AUTO_APPROVE")
        self.assertFalse(any(x.startswith("HARD_LINE") for x in r["reasons"]))
        r = RE.route(esc(now=T2, freeze=True, rec="PARK:RESEARCH_FREEZE_HOLD", facts={"reversible": False}), ledger(),
                     queue=answered("#2161 #2331 PARKÉR")[0])
        self.assertIn("IRREVERSIBLE", r["reasons"])                     # S1 can still lower reversibility

    def test_no_cross_target_leakage(self):
        q, _ = answered("#2161 #2331 PARKÉR")
        base = esc(now=T2)
        only_one = copy.deepcopy(base)
        only_one["targets"] = only_one["targets"][:1]
        one_more = copy.deepcopy(base)
        one_more["targets"].append(research_target(pr=9999, head="c" * 40))
        other_pr = copy.deepcopy(base)
        other_pr["targets"][1]["pr"] = 2332
        cases = {"subset of the targets": only_one, "superset of the targets": one_more, "another PR": other_pr,
                 "another action": dict(copy.deepcopy(base), action="REQUEST_REVIEW"),
                 "another subject": dict(copy.deepcopy(base), subject="other")}
        for name, e in cases.items():
            with self.subTest(name):
                r = RE.route(e, ledger(), queue=q)
                self.assertIsNone(r["owner_answer"])
                self.assertFalse(str(r["matched_rule"]).startswith("OWNER_ANSWER"))

    def test_an_ambiguous_or_mismatched_answer_is_not_executed(self):
        for words in ("#2161 #2331 OPDATÉR eller PARKÉR", "#2161 #2331 måske", "#2161 PARKÉR", "#2161 #2331 #9999 PARKÉR",
                      "PARKÉRING af #2161 #2331"):
            with self.subTest(words=words):
                q, _ = answered(words)
                r = RE.route(esc(now=T2), ledger(), queue=q)
                self.assertEqual(r["decision"], "OWNER_REQUIRED")
                self.assertIsNone(r["owner_answer"])
        q, item_id = answered("PARKÉR")                                 # no PR named: the answer names the item itself
        self.assertEqual(RE.route(esc(now=T2), ledger(), queue=q)["matched_rule"], f"OWNER_ANSWER:{item_id}")

    def test_an_item_whose_targets_disagree_with_its_heads_never_matches(self):
        q, _ = answered("PARKÉR")
        q["resolved"][0]["item"]["targets"] = [2161]                    # a forged or broken item: heads still name both PRs
        self.assertIsNone(RE.route(esc(now=T2), ledger(), queue=q)["owner_answer"])

    def test_a_broken_ledger_holds_an_owner_answer(self):
        q, item_id = answered("#2161 #2331 PARKÉR")
        r = RE.route(esc(now=T2), None, validate=False, queue=q)
        self.assertEqual((r["decision"], r["flags"]), ("OWNER_REQUIRED", ["LEDGER_INVALID"]))
        self.assertIn(f"OWNER_ANSWER_HELD:{item_id}", r["reasons"])

    def test_the_newest_answer_for_the_same_heads_decides(self):
        q, item_id = answered("#2161 #2331 PARKÉR")
        newer = copy.deepcopy(q["resolved"][0])
        newer["owner_decision"], newer["source"] = "#2161 #2331 hmm, vent", SRC + "0"
        q["resolved"].append(newer)
        self.assertIsNone(RE.route(esc(now=T2), ledger(), queue=q)["owner_answer"])

    def test_an_expired_entry_is_no_owner_answer(self):
        q, _ = answered("#2161 #2331 PARKÉR")
        q["resolved"][0]["resolution"] = "EXPIRED_FACTS_GONE"
        self.assertIsNone(RE.route(esc(now=T2), ledger(), queue=q)["owner_answer"])

    def test_an_incomplete_escalation_still_goes_to_the_owner(self):
        q, _ = answered("#2161 #2331 PARKÉR")
        r = RE.route(esc(now=T2, s1_evidence=[]), ledger(), queue=q)
        self.assertEqual(r["decision"], "OWNER_REQUIRED")
        self.assertIn("S1_ESCALATION_INCOMPLETE", r["flags"])

    def test_the_reply_words_come_from_the_action_not_from_the_queue_item(self):
        # The queue is a comment anyone posting as Donh91 can forge: a forged reply_da never turns PARKÉR into an approval.
        e = esc(action="REQUEST_REVIEW", targets=[research_target()], rec="OWNER_REQUIRED")
        q, _ = answered("#7 PARKÉR", escalation=e)
        q["resolved"][0]["item"]["reply_da"] = {"yes": "PARKÉR", "no": "ANMOD"}
        r = RE.route(dict(e, now_utc=T2), ledger(), queue=q)
        self.assertEqual(r["decision"], "PARK:OWNER_ANSWER")


class SingleUse(unittest.TestCase):
    def test_consume_spends_the_answer(self):
        q, item_id = answered("#2161 #2331 PARKÉR")
        r = RE.route(esc(now=T2), ledger(), queue=q)
        q2 = Q.consume(q, r, T2)
        self.assertEqual(q2["resolved"][0]["consumed_utc"], T2)
        self.assertEqual(q2["resolved"][0]["consumed_receipt_sha256"], r["receipt_sha256"])
        self.assertEqual(q2["version"], q["version"] + 1)
        self.assertEqual(Q.validate_queue(q2), [])
        again = RE.route(esc(now="2026-11-30T17:45:00Z"), ledger(), queue=q2)
        self.assertIsNone(again["owner_answer"])
        self.assertEqual(again["decision"], "OWNER_REQUIRED")
        with self.assertRaises(KeyError):
            Q.consume(q2, r, T2)                                        # an answer is spent once

    def test_consume_refuses_anything_but_a_verified_owner_answer_receipt(self):
        q, item_id = answered("#2161 #2331 PARKÉR")
        rule_receipt = RE.route(esc(now=T2, freeze=True, rec="PARK:RESEARCH_FREEZE_HOLD"), ledger())
        owner_receipt = RE.route(esc(now=T2), ledger())
        good = RE.route(esc(now=T2), ledger(), queue=q)
        forged = dict(good, matched_rule="OWNER_ANSWER:Q-000000000000")
        held = RE.route(esc(now=T2, facts={"deletes_data": True}), ledger(), queue=q)
        self.assertFalse(held["auto"])
        cases = (("rule receipt", rule_receipt), ("owner required", owner_receipt), ("forged", forged),
                 ("re-hashed held receipt", rehash(held, matched_rule=f"OWNER_ANSWER:{item_id}")),
                 ("re-hashed rule name", rehash(good, matched_rule="R1")),
                 ("re-hashed other item", rehash(good, matched_rule="OWNER_ANSWER:Q-000000000000")),
                 ("re-hashed without the answer", rehash(good, owner_answer=None)))
        for name, receipt in cases:
            with self.subTest(name):
                with self.assertRaises(ValueError):
                    Q.consume(q, receipt, T2)
        with self.assertRaises(ValueError):
            Q.consume(q, good, "now")

    def test_an_owner_answer_receipt_cannot_be_overridden_as_a_rule(self):
        q, _ = answered("#2161 #2331 PARKÉR")
        with self.assertRaises(ValueError):
            Q.override(ledger(), RE.route(esc(now=T2), ledger(), queue=q), "#2161 OPDATÉR", SRC, T2)


class QueueBindsHeads(unittest.TestCase):
    def test_add_records_the_target_heads(self):
        e = esc()
        q, _ = Q.add(json.loads(QUEUE_PATH.read_text(encoding="utf-8")), RE.route(e, ledger()), e, T0)
        self.assertEqual(q["items"][0]["target_heads"], {"2161": "829e1650f1932c45b2f27c484192753dc9ec9128",
                                                         "2331": "95645f245203b8cb4d136b5511be648f8bf8c24f"})
        self.assertEqual(Q.validate_queue(q), [])
        bad = copy.deepcopy(q)
        bad["items"][0]["target_heads"] = {"2161": "829e1650f1932c45b2f27c484192753dc9ec9128"}
        self.assertIn(f"{q['items'][0]['id']}:BAD_TARGET_HEADS", Q.validate_queue(bad))

    def test_cli_route_with_queue_and_consume(self):
        import subprocess
        import tempfile
        q, item_id = answered("#2161 #2331 PARKÉR")
        with tempfile.TemporaryDirectory() as tmp:
            qp, ep, rp = Path(tmp, "q.json"), Path(tmp, "e.json"), Path(tmp, "r.json")
            qp.write_text(json.dumps(q), encoding="utf-8")
            ep.write_text(json.dumps(esc(now=T2)), encoding="utf-8")
            out = subprocess.run([sys.executable, str(ROOT / "scripts" / "s1_decisions" / "route_escalation.py"), "--escalation", str(ep),
                                  "--ledger", str(LEDGER_PATH), "--queue", str(qp)], capture_output=True, text=True, check=True)
            r = json.loads(out.stdout)
            self.assertEqual(r["matched_rule"], f"OWNER_ANSWER:{item_id}")
            rp.write_text(out.stdout, encoding="utf-8")
            subprocess.run([sys.executable, str(ROOT / "scripts" / "s1_decisions" / "owner_queue.py"), "consume", "--queue", str(qp),
                            "--ledger", str(LEDGER_PATH), "--receipt", str(rp), "--now", T2], capture_output=True, text=True, check=True)
            self.assertEqual(json.loads(qp.read_text(encoding="utf-8"))["resolved"][0]["consumed_utc"], T2)


class StrictReplyFormat(unittest.TestCase):
    """Codex 4743729643 (#2416) and 4743752190 (#2419): a reply word inside a longer sentence was read as the decision, so
    "#7 LUK ikke" closed #7. Only the controlled format counts: target references and exactly one reply word."""

    def test_negated_conditional_or_qualified_text_is_no_answer(self):
        for action, words in (("CLOSE", "#7 LUK ikke"), ("CLOSE", "ikke LUK #7"), ("CLOSE", "#7 LUK, men først i morgen"),
                              ("BRANCH_UPDATE", "#7 PARKÉR ikke"), ("PARK", "PARKÉR ikke #7"), ("REQUEST_REVIEW", "ANMOD kun hvis CI er grøn"),
                              ("REQUEST_REVIEW", "#7 ANMOD hvis Codex er færdig"), ("CLOSE", "#7 LUK LUK"), ("CLOSE", "#7: LUK"),
                              ("CLOSE", "#7 LUK " + "#7 " * 80)):
            with self.subTest(action=action, words=words):
                self.assertIsNone(RE.owner_answer_outcome(action, [7], words))

    def test_a_negated_close_is_never_executed(self):
        e = esc(action="CLOSE", targets=[research_target()], rec="OWNER_REQUIRED")
        for words in ("#7 LUK ikke", "LUK ikke", "#7 LUK, hvis den er forældet"):
            with self.subTest(words=words):
                q, item_id = answered(words, escalation=e)
                r = RE.route(dict(e, now_utc=T2), ledger(), queue=q)
                self.assertEqual((r["decision"], r["auto"], r["owner_answer"]), ("OWNER_REQUIRED", False, None))
                self.assertNotIn(f"OWNER_ANSWER_HELD:{item_id}", r["reasons"])

    def test_the_controlled_format_is_still_an_answer(self):
        for words, outcome in (("#7 LUK", "AUTO_APPROVE"), ("LUK", "AUTO_APPROVE"), ("#7 luk", "AUTO_APPROVE"), ("#7, LUK.", "AUTO_APPROVE"),
                               ('"#7 LUK"', "AUTO_APPROVE"), ("  #7   BEHOLD!  ", "AUTO_DENY"), ("BEHOLD #7", "AUTO_DENY")):
            with self.subTest(words=words):
                self.assertEqual(RE.owner_answer_outcome("CLOSE", [7], words), outcome)
        self.assertEqual(RE.owner_answer_outcome("BRANCH_UPDATE", [2161, 2331], "#2161, #2331 PARKÉR"), "PARK:OWNER_ANSWER")
        # the banner offers "Q-<id> <word>" for an item without PRs: the id must be the item's own
        self.assertEqual(RE.owner_answer_outcome("CLOSE", [7], "Q-0123456789ab LUK", item_id="Q-0123456789ab"), "AUTO_APPROVE")
        self.assertIsNone(RE.owner_answer_outcome("CLOSE", [7], "Q-0123456789ab LUK", item_id="Q-ba9876543210"))

    def test_an_answer_naming_the_item_id_is_executed(self):
        e = esc(action="CLOSE", targets=[research_target()], rec="OWNER_REQUIRED")
        receipt = RE.route(e, ledger())
        q, _ = Q.add(json.loads(QUEUE_PATH.read_text(encoding="utf-8")), receipt, e, T0)
        item_id = q["items"][0]["id"]
        for words, rule in ((f"{item_id} LUK", f"OWNER_ANSWER:{item_id}"), ("Q-000000000000 LUK", None)):
            with self.subTest(words=words):
                q2, _l = Q.resolve(q, ledger(), item_id, words, SRC, T1)
                self.assertEqual(RE.route(dict(e, now_utc=T2), ledger(), queue=q2)["matched_rule"], rule)


if __name__ == "__main__":
    unittest.main()

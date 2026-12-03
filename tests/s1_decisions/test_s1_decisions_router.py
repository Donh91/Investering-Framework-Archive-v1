"""S1 decisions: precedent ledger validator and the two-key router.

Every case is deterministic: the clock is the escalation's now_utc, never the wall clock.
"""
import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "s1_decisions"))

import precedent_ledger as PL  # noqa: E402
import route_escalation as RE  # noqa: E402

LEDGER_PATH = ROOT / "00_FMOS" / "S1_DECISIONS" / "PRECEDENT_LEDGER.json"
FIXTURE = Path(__file__).resolve().parent / "fixtures" / "escalation_20261130_branch_update.json"


def ledger():
    return json.loads(LEDGER_PATH.read_text(encoding="utf-8"))


def escalation(**changes):
    out = json.loads(FIXTURE.read_text(encoding="utf-8"))
    out.update(changes)
    return out


def rule(rule_id="R9", actions=("MERGE",), predicates=None, outcome="AUTO_APPROVE", reversible=True, **extra):
    out = {"id": rule_id, "source": "https://github.com/Donh91/Investering-Framework-Archive-v1/issues/1156#issuecomment-1",
           "owner_decision": "test rule", "scope": {"actions": list(actions), "predicates": dict(predicates or {})},
           "outcome": outcome, "reversible": reversible, "created_utc": "2026-11-30T00:00:00Z", "expires_utc": None,
           "condition": None, "status": "ACTIVE", "reconfirmed_utc": None}
    out.update(extra)
    return out


def with_rules(*rules):
    doc = ledger()
    doc["rules"] = list(rules)
    return doc


def research_target(pr=7, files=("06_RESEARCH_LAB/x/NOTE.md",), status="modified", risk="LOW"):
    return {"pr": pr, "head": "a" * 40, "state": "open", "draft": False, "labels": [], "risk_class": risk,
            "ahead": 1, "behind": 5, "files": [{"path": f, "status": status, "additions": 1, "deletions": 1} for f in files]}


class LedgerValidator(unittest.TestCase):
    def test_repository_ledger_is_valid(self):
        errors, warnings = PL.validate_ledger(ledger())
        self.assertEqual(errors, [])
        self.assertEqual(warnings, [])        # R1 cites Bridge #173 comment 7276646407

    def test_seed_rules_are_the_three_owner_decisions(self):
        doc = ledger()
        self.assertEqual([r["id"] for r in doc["rules"]], ["R1", "R2", "R3"])
        self.assertEqual(doc["rules"][0]["outcome"], "PARK:RESEARCH_FREEZE_HOLD")
        self.assertEqual(doc["rules"][1]["outcome"], "PARK:WEEKLY_FREEZE")
        self.assertEqual(doc["rules"][2]["outcome"], "OWNER_REQUIRED")
        self.assertEqual([h["id"] for h in doc["hard_lines"]], list(PL.HARD_LINE_IDS))

    def test_rejects_a_rule_that_auto_resolves_a_hard_line_action(self):
        for action in sorted(PL.HARD_LINE_ACTIONS):
            for outcome in ("AUTO_APPROVE", "AUTO_DENY", "PARK:WHATEVER"):
                with self.subTest(action=action, outcome=outcome):
                    errors, _w = PL.validate_ledger(with_rules(rule(actions=(action,), outcome=outcome)))
                    self.assertTrue(any(e.startswith("R9:HARD_LINE_ACTION") for e in errors), errors)
            errors, _w = PL.validate_ledger(with_rules(rule(actions=(action,), outcome="OWNER_REQUIRED", reversible=False)))
            self.assertEqual(errors, [], action)               # a rule may always send a hard line to the owner

    def test_rejects_a_rule_that_admits_private_or_governance_paths_or_high_impact_risk(self):
        for preds, code in (({"path_classes_subset": ["RESEARCH", "PRIVATE"]}, "HARD_LINE_PATH_CLASS"),
                            ({"path_classes_subset": ["CUSTODY"]}, "HARD_LINE_PATH_CLASS"),
                            ({"max_risk_class": "HIGH_IMPACT"}, "HARD_LINE_RISK"),
                            ({"max_risk_class": "EXTREME"}, "HARD_LINE_RISK")):
            with self.subTest(preds=preds):
                errors, _w = PL.validate_ledger(with_rules(rule(predicates=preds)))
                self.assertTrue(any(code in e for e in errors), errors)

    def test_rejects_weakened_hard_lines(self):
        doc = ledger()
        doc["hard_lines"] = doc["hard_lines"][:-1]
        self.assertIn("HARD_LINES_ALTERED", PL.validate_ledger(doc)[0])
        doc = ledger()
        doc["hard_lines"][0]["overridable"] = True
        self.assertIn("HARD_LINES_ALTERED", PL.validate_ledger(doc)[0])
        doc = with_rules(rule(overrides_hard_lines=True))
        self.assertTrue(any("UNKNOWN_RULE_FIELD" in e for e in PL.validate_ledger(doc)[0]))

    def test_rejects_malformed_rules(self):
        cases = {
            "DUPLICATE_ID": with_rules(rule(), rule()),
            "BAD_OUTCOME": with_rules(rule(outcome="PARK:")),
            "UNKNOWN_ACTION": with_rules(rule(actions=("REBOOT",))),
            "UNKNOWN_PREDICATE": with_rules(rule(predicates={"moon_phase": "full"})),
            "NO_SOURCE": with_rules(rule(source="")),
            "BAD_TIME": with_rules(rule(created_utc="yesterday")),
            "BAD_REVERSIBLE": with_rules(rule(reversible="yes")),
        }
        for code, doc in cases.items():
            with self.subTest(code=code):
                self.assertTrue(any(code in e for e in PL.validate_ledger(doc)[0]), PL.validate_ledger(doc)[0])


class TodaysCase(unittest.TestCase):
    """2026-11-30: S1 printed OWNER APPROVAL REQUIRED: BRANCH_UPDATE(#2161 #2331) with no recommendation."""

    def test_research_freeze_parks_both_prs_by_r1_and_nothing_reaches_the_owner(self):
        r = RE.route(escalation(), ledger())
        self.assertEqual(r["decision"], "PARK:RESEARCH_FREEZE_HOLD")
        self.assertTrue(r["auto"])
        self.assertEqual(r["matched_rule"], "R1")
        self.assertEqual(r["keys"]["rule_key"]["outcomes"], ["PARK:RESEARCH_FREEZE_HOLD"])
        self.assertEqual(r["keys"]["s1_key"]["recommendation"], "PARK:RESEARCH_FREEZE_HOLD")
        self.assertTrue(r["keys"]["agree"])
        self.assertIsNone(r["owner_item"])
        self.assertEqual(r["hard_lines_hit"], [])
        self.assertEqual([t["pr"] for t in r["targets"]], [2161, 2331])
        self.assertTrue(RE.verify_receipt(r))

    def test_freeze_off_has_no_precedent_and_goes_to_the_owner_with_the_recommendation(self):
        e = escalation(gates={"research_freeze": False, "budget_state": "NORMAL"}, s1_recommendation="PARK:STALE_RESEARCH")
        r = RE.route(e, ledger())
        self.assertEqual(r["decision"], "OWNER_REQUIRED")
        self.assertFalse(r["auto"])
        self.assertIsNone(r["matched_rule"])
        self.assertIn("NO_PRECEDENT", r["reasons"])
        self.assertEqual(r["owner_item"]["s1_recommendation"], "PARK:STALE_RESEARCH")
        self.assertEqual(r["owner_item"]["rule_result"], "NO_MATCH")

    def test_s1_disagreeing_with_the_rule_goes_to_the_owner(self):
        r = RE.route(escalation(s1_recommendation="AUTO_APPROVE"), ledger())
        self.assertEqual(r["decision"], "OWNER_REQUIRED")
        self.assertIn("KEYS_DISAGREE", r["reasons"])
        self.assertFalse(r["keys"]["agree"])
        self.assertEqual(r["owner_item"]["rule_result"], ["PARK:RESEARCH_FREEZE_HOLD"])
        self.assertEqual(r["owner_item"]["s1_recommendation"], "AUTO_APPROVE")

    def test_a_non_research_file_breaks_the_match(self):
        e = escalation()
        e["targets"][1]["files"].append({"path": "scripts/cycle_navigator/x.py", "status": "modified"})
        r = RE.route(e, ledger())
        self.assertEqual(r["decision"], "OWNER_REQUIRED")
        self.assertIn("NO_PRECEDENT", r["reasons"])

    def test_s1_cannot_lower_the_path_class_it_reports(self):
        e = escalation()
        e["targets"][0]["path_classes"] = ["RESEARCH"]
        e["targets"][0]["files"] = [{"path": "00_FMOS/S1/TICK.md", "status": "modified"}]
        r = RE.route(e, ledger())
        self.assertEqual(r["decision"], "OWNER_REQUIRED")
        self.assertEqual(r["targets"][0]["path_classes"], ["GOVERNANCE", "RESEARCH"])
        self.assertEqual(r["targets"][0]["risk_class"], "HIGH_IMPACT")

    def test_a_closed_target_breaks_the_match(self):
        e = escalation()
        e["targets"][0]["state"] = "closed"
        self.assertEqual(RE.route(e, ledger())["decision"], "OWNER_REQUIRED")

    def test_inside_the_weekly_window_r1_and_r2_both_park_and_s1_picks_the_reason(self):
        e = escalation(now_utc="2026-11-29T21:00:00Z")
        r = RE.route(e, ledger())
        self.assertEqual(r["decision"], "PARK:RESEARCH_FREEZE_HOLD")
        self.assertEqual(r["matched_rule"], "R1")
        self.assertEqual(r["matched_rules"], ["R1", "R2"])
        r = RE.route(escalation(now_utc="2026-11-29T21:00:00Z", s1_recommendation="PARK:WEEKLY_FREEZE"), ledger())
        self.assertEqual((r["decision"], r["matched_rule"]), ("PARK:WEEKLY_FREEZE", "R2"))


class TwoKeyGuards(unittest.TestCase):
    def test_every_hard_line_goes_to_the_owner_even_under_an_auto_approve_rule(self):
        # The validator would refuse these ledgers; route() must still hold if it is handed one (defence in depth).
        merge_target = research_target()
        cases = {
            "LIVE_TRADING_OR_FUND_MOVEMENT": ("FUND_MOVEMENT", [], {}),
            "PRIVATE_DATA_PUBLICATION": ("MERGE", [research_target(files=("private/owner/positions.csv",))], {}),
            "CREDENTIALS_SECRETS_PERMISSIONS_SETTINGS": ("SETTINGS_CHANGE", [], {}),
            "DATA_DELETION": ("MERGE", [research_target(files=("04_MARKET_LEARNING/x/LEDGER.jsonl",), status="removed")], {}),
            "WORKFLOW_PERMISSION_CHANGE": ("MERGE", [research_target(files=(".github/workflows/x.yml",))], {}),
            "HIGH_IMPACT_MERGE": ("MERGE", [research_target(risk="HIGH_IMPACT")], {}),
        }
        for line, (action, targets, facts) in cases.items():
            with self.subTest(line=line):
                doc = with_rules(rule(actions=(action,), predicates={}, outcome="AUTO_APPROVE", reversible=True))
                e = escalation(action=action, targets=targets or [merge_target], s1_recommendation="AUTO_APPROVE", facts=facts)
                r = RE.route(e, doc, validate=False)
                self.assertEqual(r["decision"], "OWNER_REQUIRED")
                self.assertIn(line, r["hard_lines_hit"])
                self.assertIn(f"HARD_LINE:{line}", r["reasons"])

    def test_a_merge_that_moves_a_tracked_file_away_hits_data_deletion(self):
        # Codex 4738652260, AGENTS.md section 0.2e item 7: "deleting, moving away or truncating any tracked file outside
        # scripts/ and tests/". Only status "removed" was checked, so a rename moved a data file away unseen and R2 parked the
        # merge in the weekly window with auto=true and no hard line.
        def moved(new, old):
            t = research_target(files=(new,), risk="MEDIUM")
            t["files"] = [{"path": new, "status": "renamed", "previous_filename": old, "additions": 0, "deletions": 0}]
            return t

        def route(target, action="MERGE"):
            e = escalation(action=action, targets=[target], now_utc="2026-11-29T22:00:00Z", s1_recommendation="PARK:WEEKLY_FREEZE")
            return RE.route(e, ledger())

        for new, old in (("research/new.jsonl", "research/old.jsonl"), ("scripts/moved/LEDGER.jsonl", "04_MARKET_LEARNING/x/LEDGER.jsonl"),
                         ("tests/fixtures/receipt.json", "05_CYCLE_NAVIGATOR/receipts/receipt.json")):
            with self.subTest(old=old, new=new):
                r = route(moved(new, old))
                self.assertEqual((r["decision"], r["auto"]), ("OWNER_REQUIRED", False))
                self.assertIn("DATA_DELETION", r["hard_lines_hit"])
                self.assertIn("HARD_LINE:DATA_DELETION", r["reasons"])
        for name, target in (("no previous_filename", moved("research/new.jsonl", None)),     # an unknown origin fails closed
                             ("a non-string previous_filename", moved("research/new.jsonl", ["research/old.jsonl"]))):
            with self.subTest(name):
                self.assertIn("DATA_DELETION", route(target)["hard_lines_hit"])
        for new, old in (("scripts/b.py", "scripts/a.py"), ("research/x/fixture.json", "tests/fixtures/x.json")):
            with self.subTest(code_move=old):                                                  # moving code is not deletion
                r = route(moved(new, old))
                self.assertNotIn("DATA_DELETION", r["hard_lines_hit"])
                self.assertEqual(r["decision"], "PARK:WEEKLY_FREEZE")
        # a branch update brings main into the PR and lands nothing on main: no deletion there
        self.assertNotIn("DATA_DELETION", route(moved("research/new.jsonl", "research/old.jsonl"), "BRANCH_UPDATE")["hard_lines_hit"])

    def test_hard_line_flags_reported_by_s1_are_honoured(self):
        for flag, line in (("moves_funds", "LIVE_TRADING_OR_FUND_MOVEMENT"), ("publishes_private_data", "PRIVATE_DATA_PUBLICATION"),
                           ("touches_credentials", "CREDENTIALS_SECRETS_PERMISSIONS_SETTINGS"), ("deletes_data", "DATA_DELETION"),
                           ("workflow_permissions_changed", "WORKFLOW_PERMISSION_CHANGE")):
            with self.subTest(flag=flag):
                r = RE.route(escalation(facts={flag: True}), ledger())
                self.assertEqual(r["decision"], "OWNER_REQUIRED")
                self.assertIn(line, r["hard_lines_hit"])

    def test_branch_update_of_a_governance_pr_is_no_hard_line_but_has_no_rule(self):
        e = escalation(targets=[research_target(files=("00_FMOS/S1/TICK.md",))])
        r = RE.route(e, ledger())
        self.assertEqual(r["hard_lines_hit"], [])
        self.assertEqual(r["decision"], "OWNER_REQUIRED")

    def test_an_irreversible_action_is_never_auto_resolved(self):
        doc = with_rules(rule(actions=("MERGE",), predicates={"path_classes_subset": ["RESEARCH"], "max_risk_class": "MEDIUM"}))
        e = escalation(action="MERGE", targets=[research_target()], s1_recommendation="AUTO_APPROVE")
        r = RE.route(e, doc)
        self.assertEqual(r["decision"], "OWNER_REQUIRED")
        self.assertIn("IRREVERSIBLE", r["reasons"])
        # a reversible action under a rule marked irreversible is not auto either
        doc = with_rules(rule(actions=("REQUEST_REVIEW",), outcome="AUTO_APPROVE", reversible=False))
        r = RE.route(escalation(action="REQUEST_REVIEW", s1_recommendation="AUTO_APPROVE"), doc)
        self.assertIn("IRREVERSIBLE", r["reasons"])
        # and S1 can lower reversibility, never raise it
        r = RE.route(escalation(facts={"reversible": False}), ledger())
        self.assertIn("IRREVERSIBLE", r["reasons"])
        r = RE.route(escalation(action="MERGE", targets=[research_target()], s1_recommendation="AUTO_APPROVE", facts={"reversible": True}),
                     with_rules(rule(actions=("MERGE",), predicates={"path_classes_subset": ["RESEARCH"]})))
        self.assertIn("IRREVERSIBLE", r["reasons"])

    def test_a_reversible_auto_approve_resolves(self):
        doc = with_rules(rule(actions=("REQUEST_REVIEW",), predicates={"path_classes_subset": ["RESEARCH"]}, outcome="AUTO_APPROVE"))
        r = RE.route(escalation(action="REQUEST_REVIEW", targets=[research_target()], s1_recommendation="AUTO_APPROVE"), doc)
        self.assertEqual((r["decision"], r["auto"], r["matched_rule"]), ("AUTO_APPROVE", True, "R9"))

    def test_rules_that_disagree_go_to_the_owner(self):
        doc = with_rules(rule("R8", actions=("BRANCH_UPDATE",), outcome="PARK:HOLD"), rule("R9", actions=("BRANCH_UPDATE",), outcome="AUTO_DENY"))
        r = RE.route(escalation(s1_recommendation="PARK:HOLD"), doc)
        self.assertEqual(r["decision"], "OWNER_REQUIRED")
        self.assertIn("RULES_DISAGREE", r["reasons"])

    def test_a_rule_that_says_owner_goes_to_the_owner_even_when_s1_agrees(self):
        e = escalation(action="PAID_API", targets=[], s1_recommendation="OWNER_REQUIRED")
        r = RE.route(e, ledger())
        self.assertEqual(r["decision"], "OWNER_REQUIRED")
        self.assertEqual(r["matched_rules"], ["R3"])
        self.assertIn("RULE_REQUIRES_OWNER", r["reasons"])

    def test_expired_and_dormant_rules_do_not_match(self):
        doc = ledger()
        doc["rules"][0]["expires_utc"] = "2026-11-30T13:44:59Z"
        r = RE.route(escalation(), doc)
        self.assertEqual(r["decision"], "OWNER_REQUIRED")
        doc["rules"][0]["expires_utc"] = "2026-11-30T13:45:01Z"
        self.assertEqual(RE.route(escalation(), doc)["decision"], "PARK:RESEARCH_FREEZE_HOLD")
        doc = ledger()
        doc["rules"][0]["scope"]["predicates"].pop("research_freeze")        # only the condition keeps it to the freeze
        r = RE.route(escalation(gates={"research_freeze": False, "budget_state": "NORMAL"}), doc)
        self.assertEqual(r["decision"], "OWNER_REQUIRED")
        self.assertEqual(r["matched_rules"], [])

    def test_a_rule_expires_at_its_exact_second(self):
        doc = ledger()
        doc["rules"][0]["expires_utc"] = "2026-11-30T13:45:00Z"
        self.assertEqual(RE.route(escalation(), doc)["decision"], "OWNER_REQUIRED")

    def test_target_predicates_never_hold_without_targets_or_facts(self):
        for preds in ({"path_classes_subset": ["RESEARCH"]}, {"max_risk_class": "LOW"}, {"target_state": "open"},
                      {"draft": False}, {"min_behind": 0}, {"research_freeze": True}, {"budget_state": ["NORMAL"]}):
            with self.subTest(preds=preds):
                self.assertFalse(PL.predicates_hold(preds, {"targets": []}))
        self.assertFalse(PL.predicates_hold({"path_classes_subset": ["RESEARCH"]}, {"targets": [{"path_classes": []}]}))

    def test_a_contested_rule_stops_auto_resolving_until_reconfirmed(self):
        doc = ledger()
        doc["overrides"].append({"rule_id": "R1", "receipt_sha256": "c" * 64, "owner_decision": "#2161 OPDATÉR",
                                 "source": "https://github.com/Donh91/Investering-Framework-Archive-v1/issues/1156#issuecomment-2",
                                 "at_utc": "2026-11-30T15:00:00Z"})
        e = escalation(now_utc="2026-11-30T16:00:00Z")
        r = RE.route(e, doc)
        self.assertEqual(r["decision"], "OWNER_REQUIRED")
        self.assertIn("RULE_CONTESTED:R1", r["reasons"])
        doc["rules"][0]["reconfirmed_utc"] = "2026-11-30T15:30:00Z"
        self.assertEqual(RE.route(e, doc)["decision"], "PARK:RESEARCH_FREEZE_HOLD")

    def test_an_invalid_ledger_resolves_nothing(self):
        doc = with_rules(rule(actions=("BRANCH_UPDATE",), outcome="PARK:RESEARCH_FREEZE_HOLD", source=""))
        r = RE.route(escalation(), doc)
        self.assertEqual(r["decision"], "OWNER_REQUIRED")
        self.assertIn("LEDGER_INVALID", r["flags"])


class EscalationContract(unittest.TestCase):
    def test_missing_recommendation_or_evidence_is_incomplete(self):
        for change in ({"s1_recommendation": None}, {"s1_recommendation": ""}, {"s1_evidence": []}, {"s1_evidence": None},
                       {"s1_evidence": ["", "  "]}, {"s1_recommendation": "maybe park"}):
            with self.subTest(change=change):
                r = RE.route(escalation(**change), ledger())
                self.assertEqual(r["decision"], "OWNER_REQUIRED")
                self.assertIn("S1_ESCALATION_INCOMPLETE", r["flags"])

    def test_today_without_recommendation_is_exactly_what_s1_printed_and_is_now_flagged(self):
        e = escalation()
        del e["s1_recommendation"], e["s1_evidence"]
        r = RE.route(e, ledger())
        self.assertEqual(r["decision"], "OWNER_REQUIRED")
        self.assertEqual(r["flags"], ["S1_ESCALATION_INCOMPLETE"])
        self.assertIsNone(r["owner_item"]["s1_recommendation"])
        self.assertEqual(r["owner_item"]["rule_result"], ["PARK:RESEARCH_FREEZE_HOLD"])  # the rule still tells the owner

    def test_other_malformed_input_is_incomplete(self):
        for change in ({"now_utc": "today"}, {"action": "REBOOT"}, {"targets": []}, {"targets": [{"pr": "x"}]},
                       {"gates": {}}, {"gates": {"research_freeze": "yes", "budget_state": "NORMAL"}}, {"contract": "X"}):
            with self.subTest(change=change):
                r = RE.route(escalation(**change), ledger())
                self.assertEqual(r["decision"], "OWNER_REQUIRED")
                self.assertIn("S1_ESCALATION_INCOMPLETE", r["flags"])
        self.assertIn("S1_ESCALATION_INCOMPLETE", RE.route("not a dict", ledger())["flags"])

    def test_a_non_string_action_is_incomplete_not_a_crash(self):
        # Codex 4738652276: an array or object in "action" raised TypeError (unhashable) in the set membership test, so the
        # CLI printed no receipt and the escalation never reached the owner. Every invalid action is normalised to None.
        empty_q = {"contract": "S1_OWNER_DECISION_QUEUE_v1", "version": 1, "updated_utc": "2026-11-30T14:00:00Z", "items": [], "resolved": []}
        for action in ([], ["MERGE"], {}, {"action": "MERGE"}, 7, None, True, "REBOOT", "merge"):
            for queue in (None, empty_q):
                with self.subTest(action=action, queue=queue is not None):
                    r = RE.route(escalation(action=action), ledger(), queue=queue)
                    self.assertEqual((r["decision"], r["auto"]), ("OWNER_REQUIRED", False))
                    self.assertIn("S1_ESCALATION_INCOMPLETE", r["flags"])
                    self.assertIn("ESCALATION_MISSING:action", r["reasons"])
                    self.assertIsNone(r["action"])
                    self.assertTrue(RE.verify_receipt(r))

    def test_cli_prints_a_receipt_for_a_non_string_action(self):
        import subprocess
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            for action in ([], {"x": 1}):
                with self.subTest(action=action):
                    path = Path(tmp, "e.json")
                    path.write_text(json.dumps(escalation(action=action)), encoding="utf-8")
                    out = subprocess.run([sys.executable, str(ROOT / "scripts" / "s1_decisions" / "route_escalation.py"),
                                          "--escalation", str(path), "--ledger", str(LEDGER_PATH)], capture_output=True, text=True)
                    self.assertEqual(out.returncode, 0, out.stderr)
                    r = json.loads(out.stdout)
                    self.assertEqual(r["decision"], "OWNER_REQUIRED")
                    self.assertIn("S1_ESCALATION_INCOMPLETE", r["flags"])

    def test_a_missing_risk_class_is_extreme(self):
        e = escalation()
        del e["targets"][0]["risk_class"]
        r = RE.route(e, ledger())
        self.assertEqual(r["targets"][0]["risk_class"], "EXTREME")


class WeeklyWindow(unittest.TestCase):
    def test_boundaries(self):
        for stamp, inside in (("2026-11-29T19:59:59Z", False), ("2026-11-29T20:00:00Z", True), ("2026-11-30T11:59:59Z", True),
                              ("2026-11-30T12:00:00Z", False), ("2026-11-28T21:00:00Z", False), ("2026-12-01T03:00:00Z", False)):
            with self.subTest(stamp=stamp):
                self.assertIs(RE.weekly_freeze_window(PL.parse_utc(stamp)), inside)

    def test_r2_parks_a_merge_inside_the_window_and_not_outside(self):
        t = research_target(files=("scripts/cycle_navigator/x.py",), risk="MEDIUM")
        for stamp, decision in (("2026-11-29T19:59:00Z", "OWNER_REQUIRED"), ("2026-11-29T20:00:00Z", "PARK:WEEKLY_FREEZE"),
                                ("2026-11-30T11:59:00Z", "PARK:WEEKLY_FREEZE"), ("2026-11-30T12:00:00Z", "OWNER_REQUIRED")):
            with self.subTest(stamp=stamp):
                e = escalation(action="MERGE", targets=[t], now_utc=stamp, s1_recommendation="PARK:WEEKLY_FREEZE")
                self.assertEqual(RE.route(e, ledger())["decision"], decision)

    def test_a_high_impact_merge_in_the_window_still_goes_to_the_owner(self):
        e = escalation(action="MERGE", targets=[research_target(risk="HIGH_IMPACT")], now_utc="2026-11-29T22:00:00Z",
                       s1_recommendation="PARK:WEEKLY_FREEZE")
        r = RE.route(e, ledger())
        self.assertEqual(r["decision"], "OWNER_REQUIRED")
        self.assertIn("HIGH_IMPACT_MERGE", r["hard_lines_hit"])

    def test_s1_can_raise_but_not_lower_the_window(self):
        t = research_target(files=("scripts/cycle_navigator/x.py",), risk="MEDIUM")
        e = escalation(action="MERGE", targets=[t], now_utc="2026-11-29T22:00:00Z", s1_recommendation="PARK:WEEKLY_FREEZE")
        e["gates"]["weekly_freeze_window"] = False
        self.assertEqual(RE.route(e, ledger())["decision"], "PARK:WEEKLY_FREEZE")
        e = escalation(action="MERGE", targets=[t], now_utc="2026-12-01T10:00:00Z", s1_recommendation="PARK:WEEKLY_FREEZE")
        e["gates"]["weekly_freeze_window"] = True
        self.assertEqual(RE.route(e, ledger())["decision"], "PARK:WEEKLY_FREEZE")


class Receipt(unittest.TestCase):
    def test_self_hash_verifies_and_detects_any_edit(self):
        r = RE.route(escalation(), ledger())
        self.assertEqual(r["contract"], "S1_DECISION_RECEIPT_v1")
        self.assertRegex(r["receipt_sha256"], r"^[0-9a-f]{64}$")
        self.assertTrue(RE.verify_receipt(r))
        for key, value in (("decision", "AUTO_APPROVE"), ("auto", False), ("matched_rule", "R2"), ("reasons", ["X"])):
            with self.subTest(key=key):
                bad = copy.deepcopy(r)
                bad[key] = value
                self.assertFalse(RE.verify_receipt(bad))
        self.assertFalse(RE.verify_receipt({"contract": "S1_DECISION_RECEIPT_v1"}))
        self.assertFalse(RE.verify_receipt("x"))

    def test_deterministic(self):
        self.assertEqual(RE.route(escalation(), ledger()), RE.route(escalation(), ledger()))

    def test_receipt_binds_ledger_and_escalation(self):
        r = RE.route(escalation(), ledger())
        self.assertEqual(r["ledger_sha256"], PL.canonical_sha256(ledger()))
        self.assertEqual(r["escalation_sha256"], PL.canonical_sha256(escalation()))
        self.assertEqual(r["ledger_version"], 1)

    def test_cli(self):
        import subprocess
        out = subprocess.run([sys.executable, str(ROOT / "scripts" / "s1_decisions" / "route_escalation.py"),
                              "--escalation", str(FIXTURE), "--ledger", str(LEDGER_PATH)], capture_output=True, text=True, check=True)
        r = json.loads(out.stdout)
        self.assertEqual(r["decision"], "PARK:RESEARCH_FREEZE_HOLD")
        self.assertTrue(RE.verify_receipt(r))


class CodexRound2(unittest.TestCase):
    WINDOW = "2026-11-29T22:00:00Z"

    def merge_in_window(self, target):
        e = escalation(action="MERGE", targets=[target], now_utc=self.WINDOW, s1_recommendation="PARK:WEEKLY_FREEZE")
        return RE.route(e, ledger())

    def test_prompt_and_canonical_files_are_governance(self):
        # Codex 4743729674: AGENTS.md section 0.2e item 1 names 07_PROMPTS_AND_AGENTS/** and **/*__canonical.* as governance,
        # but they are not manifest prefixes, so a LOW risk from S1 kept them OTHER and R2 parked such a merge with auto=true.
        governance = PL.load_governance_paths()
        for path in ("07_PROMPTS_AND_AGENTS/S1/prompt.md", "07_PROMPTS_AND_AGENTS/x",
                     "02_DATA_PING/protocols/2026-08-25__three-horizon-action-compass-output-contract-v1__canonical.md",
                     "research/x/model__canonical.json", "a__canonical.txt"):
            with self.subTest(path=path):
                self.assertEqual(PL.classify_path(path, ["research/"], governance), "GOVERNANCE")
        for path in ("research/canonical_notes.md", "research/x_canonical.md", "research/__canonical/notes.md",
                     "research/07_PROMPTS_AND_AGENTS/x.md", "06_RESEARCH_LAB/x/canonical.json",
                     "research/x__canonical.d/notes.md"):
            with self.subTest(not_governance=path):
                self.assertNotEqual(PL.classify_path(path, ["research/", "06_RESEARCH_LAB/"], governance), "GOVERNANCE")
        for path in ("02_DATA_PING/protocols/2026-08-25__three-horizon-action-compass-output-contract-v1__canonical.md",
                     "07_PROMPTS_AND_AGENTS/S1/prompt.md"):
            with self.subTest(merge=path):
                r = self.merge_in_window(research_target(files=(path,), risk="LOW"))
                self.assertEqual((r["decision"], r["auto"]), ("OWNER_REQUIRED", False))
                self.assertIn("HIGH_IMPACT_MERGE", r["hard_lines_hit"])
                self.assertEqual(r["targets"][0]["path_classes"], ["GOVERNANCE"])
                self.assertEqual(r["targets"][0]["risk_class"], "HIGH_IMPACT")

    def test_a_merge_that_truncates_a_tracked_file_hits_data_deletion(self):
        # Codex 4743752200: emptying or cutting a data file is status "modified", so only a removal or rename hit the hard
        # line. AGENTS.md section 0.2e item 7 includes truncating a tracked file outside scripts/ and tests/.
        def edited(path, adds, dels, **extra):
            t = research_target(files=(path,), risk="MEDIUM")
            t["files"][0].update(additions=adds, deletions=dels, **extra)
            return t

        for name, target in (("emptied", edited("research/receipts/R.json", 0, 40)),
                             ("lines cut", edited("04_MARKET_LEARNING/x/LEDGER.jsonl", 0, 3)),
                             ("flagged by S1", edited("research/receipts/R.json", 5, 1, truncated=True))):
            with self.subTest(name):
                r = self.merge_in_window(target)
                self.assertEqual((r["decision"], r["auto"]), ("OWNER_REQUIRED", False))
                self.assertIn("DATA_DELETION", r["hard_lines_hit"])
        for name, target in (("an edit that adds", edited("research/receipts/R.json", 3, 1)),
                             ("code cut", edited("scripts/x/tool.py", 0, 40)), ("test cut", edited("tests/x/test_a.py", 0, 9)),
                             ("added lines only", edited("research/notes.md", 4, 0)),
                             ("no line changed", edited("research/notes.md", 0, 0))):
            with self.subTest(name):
                r = self.merge_in_window(target)
                self.assertNotIn("DATA_DELETION", r["hard_lines_hit"])
                self.assertEqual(r["decision"], "PARK:WEEKLY_FREEZE")
        # a merge must give the line counts: without them a truncation cannot be seen, so the escalation is incomplete
        for counts in ({}, {"additions": 1}, {"additions": "0", "deletions": 3}, {"additions": 0, "deletions": -1},
                       {"additions": True, "deletions": 0}):
            with self.subTest(counts=counts):
                t = research_target(files=("research/receipts/R.json",), risk="MEDIUM")
                t["files"] = [dict({"path": "research/receipts/R.json", "status": "modified"}, **counts)]
                r = self.merge_in_window(t)
                self.assertEqual(r["decision"], "OWNER_REQUIRED")
                self.assertIn("S1_ESCALATION_INCOMPLETE", r["flags"])
                self.assertIn("ESCALATION_MISSING:target_0_file_counts", r["reasons"])
        t = research_target(files=("research/receipts/R.json",))
        t["files"] = ["research/receipts/R.json"]                       # a bare path is fine where nothing lands on main
        self.assertEqual(RE.route(escalation(targets=[t], s1_recommendation="OWNER_REQUIRED"), ledger())["flags"], [])


if __name__ == "__main__":
    unittest.main()

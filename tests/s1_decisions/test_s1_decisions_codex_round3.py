"""S1 decisions: Codex round at #2416 00e35893 (4745234843, 4745234855, 4745234866, 4745234875, 4745234888) and #2425
6e1b84a4 (4745725668, the same expiry finding)."""
import copy
import json
import subprocess
import sys
import tempfile
import unittest
from datetime import timedelta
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
SRC = "https://github.com/Donh91/Investering-Framework-Archive-v1/issues/1156#issuecomment-77"
T0 = "2026-11-30T13:45:00Z"


def ledger():
    return json.loads(LEDGER_PATH.read_text(encoding="utf-8"))


def seed():
    return json.loads(QUEUE_PATH.read_text(encoding="utf-8"))


def target(pr=7, head="a" * 40, files=("06_RESEARCH_LAB/x/NOTE.md",), risk="LOW"):
    return {"pr": pr, "head": head, "state": "open", "draft": False, "labels": [], "risk_class": risk, "ahead": 1, "behind": 5,
            "files": [{"path": f, "status": "modified", "additions": 1, "deletions": 1} for f in files]}


def esc(now=T0, **changes):
    e = json.loads(FIXTURE.read_text(encoding="utf-8"))
    e.update(now_utc=now, action="CLOSE", targets=[target()], s1_recommendation="OWNER_REQUIRED")
    e["gates"]["research_freeze"] = False
    e.update(changes)
    return e


def answered(words="#7 LUK", at="2026-11-01T10:00:00Z", e=None):
    e = e or esc(now=at)
    q, _ = Q.add(seed(), RE.route(e, ledger()), e, at)
    item = q["items"][0]["id"]
    q, _l = Q.resolve(q, ledger(), item, words, SRC, at)
    return q, item


class CiSurfacesAreGovernance(unittest.TestCase):
    """4745234843: AGENTS.md section 0.2e item 2 (the lane's own CI and what the gate jobs read) is OWNER_GATED, but those
    paths classed OTHER, so a LOW merge of scripts/health/** in the weekly window was parked with auto=true."""

    def test_owner_gated_ci_surfaces_classify_as_governance(self):
        g = PL.load_governance_paths()
        for path in ("scripts/health/automation_health_resolution.py", "scripts/data_governance/x.py", "scripts/data_storage/gate.py",
                     "tests/data_governance/test_x.py", "tests/data_storage/test_y.py", "research/data_governance/policy.json",
                     "pytest.ini", "pyproject.toml", "setup.cfg", "tox.ini", "requirements.txt", "requirements-dev.txt",
                     "research/x/requirements.in", "tool.py", "sitecustomize.py", "research/x/usercustomize.py", "research/lib/x.pth",
                     "tests/research/__init__.py", "scripts/research/__init__.py", "research/x/conftest.py"):
            with self.subTest(path=path):
                self.assertEqual(PL.classify_path(path, ["research/"], g), "GOVERNANCE")
        for path in ("research/x/model.py", "research/x/__init__.py", "06_RESEARCH_LAB/x/pyproject_notes.md", "scripts/healthy/x.py",
                     "research/x/setup.cfg.md", "research/requirements_review.md"):
            with self.subTest(not_governance=path):
                self.assertNotEqual(PL.classify_path(path, ["research/", "06_RESEARCH_LAB/"], g), "GOVERNANCE")

    def test_a_low_merge_of_a_health_script_in_the_window_goes_to_the_owner(self):
        e = esc(now="2026-11-29T22:00:00Z", action="MERGE", targets=[target(files=("scripts/health/automation_health_resolution.py",))],
                s1_recommendation="PARK:WEEKLY_FREEZE")
        r = RE.route(e, ledger())
        self.assertEqual((r["decision"], r["auto"]), ("OWNER_REQUIRED", False))
        self.assertIn("HIGH_IMPACT_MERGE", r["hard_lines_hit"])


class QueueFitsOneComment(unittest.TestCase):
    """4745234855: 20 maximal resolved entries serialised to about 72,600 characters, past GitHub's 65,536-character
    comment limit, so the whole-queue post failed. Every queue change now fits QUEUE_CHARS_MAX."""

    @staticmethod
    def big(i, now):
        e = esc(now=now, targets=[target(pr=1000 + i)], s1_evidence=[f"{i}:{k} " + "x" * 290 for k in range(8)],
                cost_of_waiting="c" * 300)
        return e

    def test_twenty_maximal_resolved_entries_fit(self):
        q = seed()
        for i in range(Q.RESOLVED_KEEP):
            e = self.big(i, T0)
            q, _ = Q.add(q, RE.route(e, ledger()), e, T0)
            q, _l = Q.resolve(q, ledger(), q["items"][-1]["id"], "BEHOLD", f"{SRC}{i}", T0)
            self.assertLessEqual(Q.serialized_chars(q), Q.QUEUE_CHARS_MAX)
        self.assertLessEqual(Q.QUEUE_CHARS_MAX + 200, 65536)                     # header line and fences fit too
        self.assertEqual(Q.resolution_totals(q)["OWNER_ANSWER"]["resolved"], Q.RESOLVED_KEEP)
        e0 = self.big(0, "2026-11-30T14:00:00Z")                                 # every kept answer still executes
        self.assertEqual(RE.route(e0, ledger(), queue=q)["owner_answer"]["outcome"], "AUTO_DENY")

    def test_many_maximal_pending_items_fit_or_are_refused_whole(self):
        q = seed()
        for i in range(30):
            e = self.big(i, T0)
            q, added = Q.add(q, RE.route(e, ledger()), e, T0)
            self.assertTrue(added)
            self.assertLessEqual(Q.serialized_chars(q), Q.QUEUE_CHARS_MAX)
        self.assertEqual(len(q["items"]), 30)                                     # active work is never dropped
        self.assertEqual(Q.validate_queue(q), [])
        with self.assertRaises(Q.QueueOverBudget):                                # past what even a trimmed queue holds
            for i in range(30, 400):
                e = esc(now=T0, targets=[target(pr=1000 + i)], subject="s" * 300)
                q, _ = Q.add(q, RE.route(e, ledger()), e, T0)

    def test_a_small_queue_is_not_trimmed(self):
        e = esc()
        q, _ = Q.add(seed(), RE.route(e, ledger()), e, T0)
        self.assertEqual(q["items"][0]["evidence"], e["s1_evidence"])


class OwnerAnswersExpire(unittest.TestCase):
    """4745234866 and #2425 4745725668: the router executed an unspent answer at any age; compaction alone did not expire
    it, because routing reads Q before any queue change."""

    def test_an_answer_older_than_14_days_is_not_executed(self):
        q, item = answered(at="2026-11-01T10:00:00Z")
        for now, rule in (("2026-11-15T10:00:00Z", f"OWNER_ANSWER:{item}"), ("2026-11-15T10:00:01Z", None), ("2026-11-30T10:00:00Z", None)):
            with self.subTest(now=now):
                r = RE.route(esc(now=now), ledger(), queue=q)
                self.assertEqual(r["matched_rule"], rule)
                if rule is None:
                    self.assertEqual(r["decision"], "OWNER_REQUIRED")

    def test_an_answer_without_a_readable_or_with_a_future_time_is_not_executed(self):
        q, _item = answered(at="2026-11-01T10:00:00Z")
        for bad in (None, "yesterday", "2026-11-02T10:00:00Z"):
            with self.subTest(resolved_utc=bad):
                q2 = copy.deepcopy(q)
                q2["resolved"][-1]["resolved_utc"] = bad
                self.assertIsNone(RE.route(esc(now="2026-11-01T12:00:00Z"), ledger(), queue=q2)["owner_answer"])


class SafetyFactsAreBooleans(unittest.TestCase):
    """4745234875: facts.reversible "false" (a string) was accepted and then ignored, so an owner answer executed."""

    def test_a_non_boolean_safety_fact_is_incomplete(self):
        q, _item = answered(at="2026-11-30T10:00:00Z")
        for flag in RE.FACT_FLAGS:
            for value in ("false", "true", 0, 1, None, [], {}):
                with self.subTest(flag=flag, value=value):
                    r = RE.route(esc(now="2026-11-30T11:00:00Z", facts={flag: value}), ledger(), queue=q)
                    self.assertEqual((r["decision"], r["auto"]), ("OWNER_REQUIRED", False))
                    self.assertIn("S1_ESCALATION_INCOMPLETE", r["flags"])
                    self.assertIn(f"ESCALATION_MISSING:facts.{flag}", r["reasons"])
        r = RE.route(esc(now="2026-11-30T11:00:00Z", facts={"reversible": True, "deletes_data": False}), ledger(), queue=q)
        self.assertEqual((r["auto"], r["flags"]), (True, []))


class DelayedRepliesAreBound(unittest.TestCase):
    """4745234888: a reply to the question about head A, arriving after the item was refreshed to head B, was resolved
    against B and executed there. A reply now counts only when it is newer than the item's last decision change."""

    def test_a_reply_older_than_the_refresh_is_stale(self):
        e = esc(now="2026-11-30T10:00:00Z")
        q, _ = Q.add(seed(), RE.route(e, ledger()), e, "2026-11-30T10:00:00Z")
        item = q["items"][0]
        self.assertEqual(item["revised_utc"], "2026-11-30T10:00:00Z")
        b = esc(now="2026-11-30T12:00:00Z", targets=[target(head="b" * 40)])
        q, _ = Q.add(q, RE.route(b, ledger()), b, "2026-11-30T12:00:00Z")
        self.assertEqual((q["items"][0]["revised_utc"], q["items"][0]["first_raised_utc"]), ("2026-11-30T12:00:00Z", "2026-11-30T10:00:00Z"))
        for answered_at in ("2026-11-30T11:00:00Z", "2026-11-30T12:00:00Z"):       # sent before (or at) the refresh: stale
            with self.subTest(answered_at=answered_at):
                with self.assertRaises(Q.StaleReply):
                    Q.resolve(q, ledger(), item["id"], "#7 LUK", SRC, "2026-11-30T13:00:00Z", answered_utc=answered_at)
        q2, _l = Q.resolve(q, ledger(), item["id"], "#7 LUK", SRC, "2026-11-30T13:00:00Z", answered_utc="2026-11-30T12:30:00Z")
        r = RE.route(dict(b, now_utc="2026-11-30T13:30:00Z"), ledger(), queue=q2)
        self.assertEqual(r["matched_rule"], f"OWNER_ANSWER:{item['id']}")

    def test_the_queue_validates_revised_utc(self):
        e = esc(now="2026-11-30T10:00:00Z")
        q, _ = Q.add(seed(), RE.route(e, ledger()), e, "2026-11-30T10:00:00Z")
        for bad in (None, "today", 5):
            with self.subTest(revised_utc=bad):
                q2 = copy.deepcopy(q)
                q2["items"][0]["revised_utc"] = bad
                self.assertIn(f"{q['items'][0]['id']}:BAD_TIME", Q.validate_queue(q2))
        q3 = copy.deepcopy(q)
        del q3["items"][0]["revised_utc"]
        self.assertIn("BAD_ITEM_FIELDS", Q.validate_queue(q3))

    def test_a_clock_tick_does_not_revise_the_item(self):
        e = esc(now="2026-11-30T10:00:00Z")
        q, _ = Q.add(seed(), RE.route(e, ledger()), e, "2026-11-30T10:00:00Z")
        e2 = esc(now="2026-11-30T11:00:00Z", s1_evidence=["reworded"])
        q2, _ = Q.add(q, RE.route(e2, ledger()), e2, "2026-11-30T11:00:00Z")
        self.assertEqual(q2["items"][0]["revised_utc"], "2026-11-30T10:00:00Z")

    def test_the_cli_needs_the_reply_time_and_reports_a_stale_reply(self):
        e = esc(now="2026-11-30T10:00:00Z")
        q, _ = Q.add(seed(), RE.route(e, ledger()), e, "2026-11-30T10:00:00Z")
        with tempfile.TemporaryDirectory() as tmp:
            qp = Path(tmp, "q.json")
            qp.write_text(json.dumps(q), encoding="utf-8")
            base = [sys.executable, str(ROOT / "scripts" / "s1_decisions" / "owner_queue.py"), "resolve", "--queue", str(qp), "--ledger",
                    str(LEDGER_PATH), "--item", q["items"][0]["id"], "--decision", "#7 LUK", "--source", SRC, "--now", "2026-11-30T13:00:00Z"]
            self.assertNotEqual(subprocess.run(base, capture_output=True, text=True).returncode, 0)          # --answered required
            out = subprocess.run(base + ["--answered", "2026-11-30T09:00:00Z"], capture_output=True, text=True, check=True)
            self.assertEqual(out.stdout.strip(), "STALE_REPLY")
            self.assertEqual(json.loads(qp.read_text(encoding="utf-8")), q)                                    # nothing written
            subprocess.run(base + ["--answered", "2026-11-30T10:30:00Z"], capture_output=True, text=True, check=True)
            self.assertEqual(json.loads(qp.read_text(encoding="utf-8"))["items"], [])

    def test_readme_step5_passes_the_reply_time(self):
        text = (ROOT / "00_FMOS" / "S1_DECISIONS" / "README.md").read_text(encoding="utf-8")
        self.assertIn("--answered <its created_at>", text)


if __name__ == "__main__":
    unittest.main()

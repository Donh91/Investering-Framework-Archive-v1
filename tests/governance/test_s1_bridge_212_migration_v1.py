"""S1 Bridge transport migration: Bridge #173 -> #212 (Archive #2419, owner-authorized handoff 7291036805).

Bridge #173 reached GitHub's 2,500-comment cap on 2026-11-30 and answers HTTP 403 to every new comment. Every new S1 post
on the Bridge, and every request, receipt and queue read, moves to the successor issue #212. #173 stays a frozen,
read-only history: a #173 comment is used only by its exact id, never by listing #173. #202 stays research only.

MIGRATION below is the whole text change, as (file, old, new) with each `new` present exactly once. The rollback test
applies it in reverse to the current files and gets back, byte for byte, the pre-migration blobs that #2419 pinned at
c9926512c2 (TICK, ACTION_LOOP, the rubrics, AGENTS.md, the lane switch, RUNTIME_CONTRACT.json and BOOTSTRAP.txt): a
revert of the migration restores #173 routing exactly. A later edit of one of these files updates this module.
"""
import hashlib
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
S1 = ROOT / "00_FMOS" / "S1"
BRIDGE = "Donh91/Investering-AI-Audit-Bridge"

# The frozen #173 boundary, read on 2026-11-30 from its fixed tail (comments?per_page=100, pages 25 and 24), and the last
# S1-authored #173 comment: pages 25, 24 and 23 hold no comment whose first token starts with S1_ after it.
FROZEN = {"issue": 212, "frozen_issue": 173, "frozen_comment_count": 2500, "frozen_last_comment_id": 7288826237,
          "frozen_last_created_at": "2026-11-30T19:05:23Z", "previous_bridge_last_consumed_comment_id": 7253008560,
          "previous_bridge_last_consumed_created_at": "2026-11-29T08:17:26Z", "research_issue_never_release": 202}

BRIDGE_PARAGRAPH = (
    "BRIDGE ISSUE (2026-11-30: #173 hit GitHub's 2,500-comment cap; C.bridge). Every new S1 Bridge post (S1_REVIEW_REQUEST_v1"
    ', S1_CLAUDE_ACK_v1, S1_BRIDGE_CUTOVER_v1) goes to #212, and new requests, receipts and queue items are read there. #173 '
    'is frozen history: its last comment is C.bridge.frozen_last_comment_id (created C.bridge.frozen_last_created_at); a #173'
    ' comment counts only by its exact id, never by listing #173. Never list #173 or #212 in full; #202 is research only. A C'
    " without the bridge block posts nothing on the Bridge. CUTOVER, before S1's first post on #212: (1) fetch https://api.gi"
    'thub.com/repos/Donh91/Investering-AI-Audit-Bridge/issues/comments/<C.bridge.previous_bridge_last_consumed_comment_id>: b'
    'y Donh91, never edited, issue_url ends /issues/173, first token starts with S1_, created_at equals C.bridge.previous_bri'
    'dge_last_consumed_created_at; otherwise that id is UNKNOWN and S1 posts nothing on #212 in this run (skipped=<PR>:BR:las'
    't_consumed_unknown). (2) fetch https://api.github.com/repos/Donh91/Investering-AI-Audit-Bridge/issues/212/comments?per_p'
    'age=100&page=1 (one page, oldest first): an S1_BRIDGE_CUTOVER_v1 by Donh91 there naming that id is the cutover, and S1 p'
    'osts no other; with none on a page of fewer than 100 rows, first post one S1_BRIDGE_CUTOVER_v1 on #212 (lines previous_b'
    'ridge: Donh91/Investering-AI-Audit-Bridge#173, previous_bridge_last_comment_id: <C.bridge.frozen_last_comment_id>, previ'
    "ous_bridge_last_consumed_comment_id: <that id>, contract=<8>), then the action's post; a full page without one, or an un"
    'readable page: skipped=<PR>:BR:cutover_unproven, no #212 post. A duplicate cutover after an interrupted run is harmless:'
    ' the oldest counts.\n')

T, A = "00_FMOS/S1/TICK.md", "00_FMOS/S1/ACTION_LOOP.md"
MIGRATION = (
    (T, "never page #173 for a verdict, that read is hundreds of KB", "never page #173 or #212 for a verdict, that read is hundreds of KB"),
    (T, "- A PR in B.prs with skip, or with a non-empty open list, is never merged in this run, whatever else you read.\n",
     "- A PR in B.prs with skip, or with a non-empty open list, is never merged in this run, whatever else you read.\n" + BRIDGE_PARAGRAPH),
    (T, "is not marked PROACTIVE, issue_url ends /issues/173, a CLAUDE_REVIEW_v1",
     "is not marked PROACTIVE, issue_url ends /issues/212, or /issues/173 for a receipt on the frozen #173 (BRIDGE ISSUE), a CLAUDE_REVIEW_v1"),
    (T, "by Donh91, never edited, issue_url ends /issues/173, an S1_REVIEW_REQUEST_v1",
     "by Donh91, never edited, issue_url ends /issues/212 or /issues/173 (BRIDGE ISSUE), an S1_REVIEW_REQUEST_v1"),
    (T, "post ONE new S1_REVIEW_REQUEST_v1 for this head on Bridge #173 that names",
     "post ONE new S1_REVIEW_REQUEST_v1 for this head on Bridge #212 (after BRIDGE ISSUE's CUTOVER) that names"),
    (T, "BEFORE it posts the #173 receipt", "BEFORE it posts the Bridge receipt"),
    (T, "fetch https://api.github.com/repos/Donh91/Investering-AI-Audit-Bridge/issues/173/comments?since=<V.generated_at minus 15 minutes>"
        "&per_page=100 (one page): a CLAUDE_REVIEW_v1 there",
     "fetch https://api.github.com/repos/Donh91/Investering-AI-Audit-Bridge/issues/212/comments?since=<V.generated_at minus 15 minutes>"
     "&per_page=100 (one page), and the same one page of #173 only when V.generated_at minus 15 minutes is not later than "
     "C.bridge.frozen_last_created_at (after it #173 has no new comment): a CLAUDE_REVIEW_v1 there"),
    (T, "with a ledger_blob that differs from the sha of APPROVALS.jsonl at L, or an unreadable LEDGER LAG page: skipped=<PR>:C5:veto_unreadable",
     "with a ledger_blob that differs from the sha of APPROVALS.jsonl at L, an unreadable LEDGER LAG page, or a C without its bridge "
     "block: skipped=<PR>:C5:veto_unreadable"),
    (T, "is an unedited S1_REVIEW_REQUEST_v1 by Donh91 on #173 whose own head field",
     "is an unedited S1_REVIEW_REQUEST_v1 by Donh91 on #212 or #173 (BRIDGE ISSUE) whose own head field"),
    (T, "Never page #173 and never compare a commit date for this", "Never page #173 or #212 and never compare a commit date for this"),
    (T, "Then post one S1_REVIEW_REQUEST_v1 on Bridge #173 (repo,", "Then post one S1_REVIEW_REQUEST_v1 on Bridge #212, after BRIDGE ISSUE's CUTOVER (repo,"),
    (A, "comments live on Bridge PR #173, never on the Archive PRs.",
     "comments live on Bridge issue #212 (and, by exact id only, on the frozen Bridge PR #173: TICK.md BRIDGE ISSUE), never on the Archive PRs."),
    (A, "an ACK request for a Claude result on Bridge #173 (S1_CLAUDE_ACK_v1, citing task and report_sha256)",
     "an ACK request for a Claude result on Bridge #212 (S1_CLAUDE_ACK_v1, citing task and report_sha256, posted there after TICK.md "
     "BRIDGE ISSUE's CUTOVER; the frozen #173 takes no reply)"),
    (A, "post one S1_REVIEW_REQUEST_v1 on Bridge #173 (repo, PR, full 40-character head SHA",
     "post one S1_REVIEW_REQUEST_v1 on Bridge #212, after TICK.md BRIDGE ISSUE's CUTOVER (repo, PR, full 40-character head SHA"),
    (A, "5 PACKAGE. One CLAUDE_FIX_QUEUE_v1 on Bridge #173 that contains", "5 PACKAGE. One CLAUDE_FIX_QUEUE_v1 on Bridge #212 (TICK.md BRIDGE ISSUE) that contains"),
    (A, "never page #173 for a verdict (a refusal is in the ledger before its receipt)",
     "never page #173 or #212 for a verdict (a refusal is in the ledger before its receipt)"),
    (A, "Claude VAULT_FINALIZE_LIVE_CHECK_v1 = PASS on #173 within 30 h", "Claude VAULT_FINALIZE_LIVE_CHECK_v1 = PASS on Bridge #212 within 30 h"),
    ("00_FMOS/S1/EVIDENCE_BINDINGS.md", "S1 writes there only comments on #173, as ACTION_LOOP.md allows.",
     "S1 writes there only comments on #212 (TICK.md BRIDGE ISSUE; #173 is frozen), as ACTION_LOOP.md allows."),
    ("00_FMOS/S1/REVIEW_ADMISSION.md", "(ii) CLAUDE. A CLAUDE_REVIEW_v1 on Bridge #173 exactly as",
     "(ii) CLAUDE. A CLAUDE_REVIEW_v1 on Bridge #212, or on the frozen #173 by its exact id (TICK.md BRIDGE ISSUE), exactly as"),
    ("00_FMOS/S1/REVIEW_ADMISSION.md", "one S1_REVIEW_REQUEST_v1 marked post_merge_audit on Bridge #173, and",
     "one S1_REVIEW_REQUEST_v1 marked post_merge_audit on Bridge #212 (after TICK.md BRIDGE ISSUE's CUTOVER), and"),
    ("00_FMOS/S1/STEWARD_STATES.md", "CLAUDE_FINDING_v1 or Grok report on #173)",
     "CLAUDE_FINDING_v1 or Grok report on #212; a key from the frozen #173 keeps its id)"),
    ("00_FMOS/S1/STEWARD_STATES.md", "Bridge #173 CLAUDE_FIX_QUEUE_v1 (s1_package: v1)", "Bridge #212 CLAUDE_FIX_QUEUE_v1 (s1_package: v1)"),
    ("AGENTS.md", "  - it is on Bridge #173 and authored by `Donh91`;",
     "  - it is on Bridge #212, or on the frozen Bridge #173 cited by its exact comment id (#173 reached GitHub's 2,500-comment cap "
     "on 2026-11-30), and authored by `Donh91`;"),
)
ROUTING = (T, A, "00_FMOS/S1/EVIDENCE_BINDINGS.md", "00_FMOS/S1/REVIEW_ADMISSION.md", "00_FMOS/S1/STEWARD_STATES.md",
           "00_FMOS/S1/OWNER_VISIBILITY.md", "00_FMOS/S1/EDGE_LEDGER.md", "00_FMOS/S1/OBSERVER_BOOTSTRAP.txt", "00_FMOS/S1/BOOTSTRAP.txt")

# The pre-migration blobs: #2419 at c9926512c2, except AGENTS.md (#2424 section 4) and the lane switch (.github pin of the
# hourly append step), which umbrella #2425 pinned at 21a6691091. Contract and BOOTSTRAP are checked by structure below.
PRE = {T: "71ffad63cd8756c1445c0ba5c604a4f057e8cb9b", A: "e20e57aea53081c04d97c805777089904044ed82",
       "00_FMOS/S1/EVIDENCE_BINDINGS.md": "41f19f5e652576de4125a6ef11812a73be83b477",
       "00_FMOS/S1/REVIEW_ADMISSION.md": "b6ec7cd1259ee66d3f1cddf785b073c4de3f1fc5",
       "00_FMOS/S1/STEWARD_STATES.md": "f9bba0fa8cdba5cf92c24e25ac2911f37abe87e9",
       "AGENTS.md": "787005c97952034e93603d868bede01836b70030",
       "00_FMOS/S1/REVIEWED_MERGE_LANE.json": "6c63a727c89f6552c13750b75ede8945fa10d639"}
# RUNTIME_CONTRACT.json and BOOTSTRAP.txt also carry later, unrelated pins (decisions_blobs, step 5), so their revert is
# checked by structure: the contract without its bridge block and with the routing pins above, and BOOTSTRAP chained to it.
CHAINED = ("00_FMOS/S1/RUNTIME_CONTRACT.json", "00_FMOS/S1/BOOTSTRAP.txt")


def git_blob(data: bytes) -> str:
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def text(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


def contract() -> dict:
    return json.loads(text("00_FMOS/S1/RUNTIME_CONTRACT.json"))


def bridge_block_text() -> str:
    return ',\n  "bridge": ' + json.dumps(FROZEN) + "\n}\n"


def reverted() -> dict:
    """Every migrated file with MIGRATION undone and the pins it moved put back, as a revert of the migration would."""
    out = {p: text(p) for p in (*PRE, *CHAINED)}
    for path, old, new in MIGRATION:
        out[path] = out[path].replace(new, old)
    # Restore the later A01 TICK clarification only for this historical migration rollback.
    out[T] = out[T].replace("ends BRIEF_INCOMPLETE(<step>:<what failed>) with no write other than the T3H heartbeat when its own conditions permit it after 3b.", "ends BRIEF_INCOMPLETE(<step>:<what failed>) with no write.")
    lane, c = out["00_FMOS/S1/REVIEWED_MERGE_LANE.json"], out["00_FMOS/S1/RUNTIME_CONTRACT.json"]
    # A01 changed only the later governance-tree pin; restore its historical value for this migration-only rollback.
    out["00_FMOS/S1/REVIEWED_MERGE_LANE.json"] = lane.replace(git_blob(text("AGENTS.md").encode()), PRE["AGENTS.md"]).replace(
        json.loads(lane)["pins"]["scripts/governance"], "7185e67c67a46868fde977bb547a2cc87fd802f8")
    for path in (T, A, "00_FMOS/S1/EVIDENCE_BINDINGS.md", "00_FMOS/S1/REVIEW_ADMISSION.md", "00_FMOS/S1/STEWARD_STATES.md",
                 "00_FMOS/S1/REVIEWED_MERGE_LANE.json"):
        c = c.replace(git_blob(text(path).encode()), PRE[path])
    out["00_FMOS/S1/RUNTIME_CONTRACT.json"] = c.replace(bridge_block_text(), "\n}\n")
    out["00_FMOS/S1/BOOTSTRAP.txt"] = out["00_FMOS/S1/BOOTSTRAP.txt"].replace(
        git_blob(text("00_FMOS/S1/RUNTIME_CONTRACT.json").encode()), git_blob(out["00_FMOS/S1/RUNTIME_CONTRACT.json"].encode()))
    return out


class BridgeContract(unittest.TestCase):
    def test_the_contract_names_the_live_issue_and_pins_the_frozen_boundary(self):
        self.assertEqual(contract()["bridge"], FROZEN)
        self.assertEqual(list(contract())[-1], "bridge")
        self.assertTrue(text("00_FMOS/S1/RUNTIME_CONTRACT.json").endswith(bridge_block_text()))
        b = contract()["bridge"]
        self.assertLess(b["previous_bridge_last_consumed_comment_id"], b["frozen_last_comment_id"])
        self.assertLess(b["previous_bridge_last_consumed_created_at"], b["frozen_last_created_at"])

    def test_bootstrap_has_no_bridge_routing(self):
        boot = text("00_FMOS/S1/BOOTSTRAP.txt")
        self.assertNotIn("#173", boot)
        self.assertNotIn("#212", boot)


class NewWritesGoTo212(unittest.TestCase):
    def test_every_migration_edit_is_in_place_exactly_once(self):
        for path, old, new in MIGRATION:
            with self.subTest(path=path, new=new[:60]):
                self.assertEqual(text(path).count(new), 1)
                if old not in new:
                    self.assertEqual(text(path).count(old), 0)

    def test_every_remaining_173_in_the_routing_files_is_history_by_id(self):
        # a #173 that remains is a frozen-history reference: an exact comment id, the frozen boundary, or "by id" reading
        allowed = ("#173 6858975671", "on the frozen #173", "frozen Bridge PR #173", "or /issues/173", "the frozen #173",
                   "#173 is frozen", "Bridge #173 reached", "#173 hit GitHub", "#212 or #173 (BRIDGE ISSUE)", "#173 or #212", "listing #173",
                   "#173 comment", "#173 has no new comment", "one page of #173", "Investering-AI-Audit-Bridge#173",
                   "/issues/173,", "/issues/173 (BRIDGE ISSUE)")
        for path in ROUTING:
            body = text(path)
            for m in re.finditer(r"#173|/issues/173", body):
                window = body[max(0, m.start() - 40):m.end() + 40]
                with self.subTest(path=path, at=window):
                    self.assertTrue(any(a in window for a in allowed), window)

    def test_no_post_or_write_sentence_names_173(self):
        for path in ROUTING:
            for sentence in re.split(r"(?<=[.;:])\s", text(path)):
                if re.search(r"\b(post|posts|writes|reply|Reply)\b", sentence) and "#173" in sentence:
                    with self.subTest(path=path, sentence=sentence[:120]):
                        self.assertRegex(sentence, r"#212|frozen|no reply|takes no reply|by its exact id|counts only")
        tick = text(T)
        for post in ("post ONE new S1_REVIEW_REQUEST_v1 for this head on Bridge #212", "post one S1_REVIEW_REQUEST_v1 on Bridge #212"):
            self.assertIn(post, tick)
        self.assertIn("post one S1_REVIEW_REQUEST_v1 on Bridge #212", text(A))

    def test_ledger_lag_stays_bounded_and_fails_closed(self):
        tick = text(T)
        lag = tick[tick.index("LEDGER LAG, every merge:"):tick.index("- DIRECTION (ACTION_LOOP.md C5)")]
        self.assertIn("/issues/212/comments?since=<V.generated_at minus 15 minutes>&per_page=100 (one page)", lag)
        self.assertIn("the same one page of #173 only when V.generated_at minus 15 minutes is not later than C.bridge.frozen_last_created_at", lag)
        self.assertIn("or a full page of 100 rows, vetoes too", lag)
        self.assertIn("an unreadable LEDGER LAG page, or a C without its bridge block: skipped=<PR>:C5:veto_unreadable", lag)
        for unbounded in ("every page", "page=2", "per_page=100&page", "all comments"):
            self.assertNotIn(unbounded, lag)

    def test_cutover_is_verified_bounded_idempotent_and_fails_closed(self):
        tick = text(T)
        self.assertEqual(tick.count(BRIDGE_PARAGRAPH), 1)
        p = BRIDGE_PARAGRAPH
        self.assertLess(p.index("(1) fetch"), p.index("(2) fetch"))
        self.assertIn("otherwise that id is UNKNOWN and S1 posts nothing on #212 in this run (skipped=<PR>:BR:last_consumed_unknown)", p)
        self.assertIn("/issues/212/comments?per_page=100&page=1 (one page, oldest first)", p)
        self.assertIn("naming that id is the cutover, and S1 posts no other", p)
        self.assertIn("a full page without one, or an unreadable page: skipped=<PR>:BR:cutover_unproven, no #212 post", p)
        self.assertIn("previous_bridge_last_consumed_comment_id: <that id>", p)
        self.assertEqual(p.count("api.github.com"), 2)
        self.assertNotRegex(p, r"[0-9a-f]{40}|\d{9,}")          # no id or SHA in the text: C carries them, step 3b pins C


class Rollback(unittest.TestCase):
    def test_reverting_the_migration_restores_the_173_routing_byte_for_byte(self):
        back = reverted()
        for path, blob in PRE.items():
            with self.subTest(path=path):
                self.assertEqual(git_blob(back[path].encode()), blob)
        for path in (T, A):
            self.assertNotIn("#212", back[path])
            self.assertNotIn("BRIDGE ISSUE", back[path])
        self.assertIn("Then post one S1_REVIEW_REQUEST_v1 on Bridge #173 (repo,", back[T])
        c, now = json.loads(back["00_FMOS/S1/RUNTIME_CONTRACT.json"]), contract()
        self.assertNotIn("bridge", c)
        self.assertEqual((c["tick_blob"], c["action_loop_blob"], c["lane_switch_blob"]), (PRE[T], PRE[A], PRE["00_FMOS/S1/REVIEWED_MERGE_LANE.json"]))
        for path in ("00_FMOS/S1/EVIDENCE_BINDINGS.md", "00_FMOS/S1/REVIEW_ADMISSION.md", "00_FMOS/S1/STEWARD_STATES.md"):
            self.assertEqual(c["rubric_blobs"][path], PRE[path])
        moved = {"tick_blob", "action_loop_blob", "lane_switch_blob", "rubric_blobs"}
        self.assertEqual({k: v for k, v in c.items() if k not in moved}, {k: v for k, v in now.items() if k not in moved | {"bridge"}})
        boot = back["00_FMOS/S1/BOOTSTRAP.txt"]
        self.assertIn(f"must equal {git_blob(back['00_FMOS/S1/RUNTIME_CONTRACT.json'].encode())}.", boot)
        self.assertEqual(re.sub(r"must equal [0-9a-f]{40}\.", "", boot), re.sub(r"must equal [0-9a-f]{40}\.", "", text("00_FMOS/S1/BOOTSTRAP.txt")))


if __name__ == "__main__":
    unittest.main()

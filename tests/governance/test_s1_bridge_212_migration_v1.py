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


# T3' and owner decision A (2026-12-01) are later than the migration: undone here, as a revert of that release would.
T3P_LATER = [
    ("- T1 to T3 are at most 6 tool calls besides the ONE grouped orchestration invocation of T3 (c), whose path queries are one per path it names; T3 never reads a tree (the C1b halt test of the drift is the brief's, B.c1b, verified in HALT)",
     "- T1 to T3 are at most 4 tool calls; T3 never reads a tree (the C1b halt test of the drift is the brief's, B.c1b, verified in HALT)"),
    ("T3 MAIN DRIFT (T3', 2026-12-01: the compare of v3.3 returned about 221 KB of data patches and left no budget for T3H, step 5 or T6). If B.main equals M, continue. Otherwise D is B.main_committed_at, or, when the brief has none, the committer.date of one fetch API/git/commits/<B.main> (the Git object, no file patches). (b) DRIFT: fetch API/commits?sha=M&since=<D>&per_page=100 (newest first; since= also lists B.main). Not a list: BRIEF_INCOMPLETE(T3:commits_unreadable). Empty, or its first sha is not M: BRIEF_UNVERIFIED(main_not_ahead). Walk it from M: every walked commit has exactly one parent (squash-only main; else BRIEF_UNVERIFIED(main_not_ahead)), and that parent is B.main, which ends the walk, or the next listed sha; a walk that does not reach B.main (a full page of 100, or a list that ends or turns away first): BRIEF_STALE(drift_unreadable). DRIFT is the walked commits, M down to the child of B.main. (c) PATHS: read 00_FMOS/S1/REVIEWED_MERGE_LANE.json at M now (the bootstrap verified its blob; never use B.pins.paths for this). Then, in ONE grouped orchestration invocation, fetch API/commits?sha=M&path=<p>&since=<D>&per_page=1 for each p of AGENTS.md, 00_FMOS, .github, .agents, scripts and tests and each pin path of that switch. A first commit that is in DRIFT: BRIEF_STALE(source_changed) (a first commit outside DRIFT, such as B.main, is older than all of DRIFT: no drift commit touched p). A query that cannot be read: BRIEF_INCOMPLETE(T3:paths_unreadable). (d) CODE ANYWHERE: a path query cannot see a file ending .py, .sh, .yml, .yaml, .toml, .cfg, .ini, .pth, .mjs or .js, or named requirements*.txt, elsewhere. DRIFT is data-only when, for every DRIFT commit, commit.author and commit.committer (name and email) are both one entry of B.data_writers and the first line of commit.message starts with one of that entry's prefixes and a space (the brief derived them from the identity settings and commit-message lines of its workflows at B.main). Otherwise, in this run only, read the connector's compare_commits B.main...M (status, total_commits, too_large, files; no commit list): status not ahead: BRIEF_UNVERIFIED(main_not_ahead); too_large, or 300 or more files: BRIEF_STALE(drift_unreadable); a changed path or previous_filename that is AGENTS.md, lies under 00_FMOS/, .github/, .agents/, scripts/ or tests/, has one of those endings or names anywhere, tests/ included (the brief's path classes were derived from that code at B.main), or equals or lies under a pin path of the switch: BRIEF_STALE(source_changed); its changed paths are the DRIFT PATHS. Data-only drift is fine",
     "T3 MAIN DRIFT. If B.main equals M, continue. Otherwise read the connector's compare_commits B.main...M (status, total_commits, too_large, files; no commit list). Status not ahead: BRIEF_UNVERIFIED(main_not_ahead); over 100 commits, too_large, or 300 or more files: BRIEF_STALE(drift_unreadable). A changed path that is AGENTS.md, lies under 00_FMOS/, .github/, .agents/, scripts/ or tests/, or ends .py, .sh, .yml, .yaml, .toml, .cfg, .ini, .pth, .mjs or .js or is named requirements*.txt, anywhere, tests/ included (the brief's path classes were derived from that code at B.main), or equals or lies under a pin path of the switch (read 00_FMOS/S1/REVIEWED_MERGE_LANE.json at M now; the bootstrap verified its blob; never use B.pins.paths for this): BRIEF_STALE(source_changed); data-only drift is fine; keep the list of changed paths as DRIFT"),
    ("It is CLAUDE-AUTHORED PLAIN LOW (owner decision A, 2026-12-01: risk LOW only; MEDIUM and above, OWNER_GATED and HIGH_IMPACT are unchanged) when, whatever author.claude_package says, lane.risk_floor is LOW, the item's risk is not above LOW, ci.state is GREEN and E.independence_class is DETACHED_CLAUDE_SELF_AUTHORED_REPO; it then counts as PLAIN LOW below, and F4 (a) and (d) prove the detached session. An APPROVED slot is PROMOTED when it also has ready true, E.lane_eligible is YES, and E.independence_class is INDEPENDENT_DETACHED or the PR is PLAIN LOW",
     "An APPROVED slot is PROMOTED when it also has ready true, E.lane_eligible is YES, and E.independence_class is INDEPENDENT_DETACHED or the PR is PLAIN LOW"),
    ("No DRIFT path equals a path of the PR (else skipped=<PR>:C2:needs_branch_update); the DRIFT paths are the DRIFT PATHS of T3 (d), or, when T3 kept DRIFT as a commit list only, the files of one compare_commits B.main...M read here for this check.",
     "No DRIFT path equals a path of the PR (else skipped=<PR>:C2:needs_branch_update)."),
    ("F6 MERGE: fetch API/branches/main; if main is no longer M, apply T3 (b) to (d) to the range M...<new main> (M in the place of B.main, with M's committer date as D) and add its commits and paths to DRIFT, then check F1's DRIFT sentence again for B.main...<new main>; ACTION_LOOP.md C1b also stands for that range (its halt for a commit that is not a squash merge and changes code), and the stricter result wins",
     "F6 MERGE: fetch API/branches/main; if main is no longer M, apply T3 to the range M...<new main> and add its paths to DRIFT, then check F1's DRIFT sentence again; ACTION_LOOP.md C1b also stands for that range (its halt for a commit that is not a squash merge and changes code), and the stricter result wins"),
    (", or, for a CLAUDE-AUTHORED PLAIN LOW PR (T4), the lines independence: DETACHED_CLAUDE_SELF_AUTHORED_REPO and reviewer_session: <S> (S of at least 8 characters) (here and in T4",
     " (here and in T4"),
    ("INDEPENDENT_DETACHED is required when author.claude_package is true or the request or review says the head implements a Claude-authored package, and also whenever the risk of F2 is MEDIUM or higher (REVIEW_ADMISSION.md). For a CLAUDE-AUTHORED PLAIN LOW PR whose F2 risk is LOW, DETACHED_CLAUDE_SELF_AUTHORED_REPO takes its place, and (d) fetch API/pul" "ls/<pr>/commits?per_page=100: one page of fewer than 100 rows in which no commit.message has a Claude-Session: line that contains S (the reviewing session committed no commit of this PR).",
     "INDEPENDENT_DETACHED is required when author.claude_package is true or the request or review says the head implements a Claude-authored package, and also whenever the risk of F2 is MEDIUM or higher (REVIEW_ADMISSION.md)."),
]
A3_LATER = (" A CLAUDE-AUTHORED PLAIN LOW head (TICK.md T4; owner decision A, 2026-12-01; risk LOW only) may instead carry "
            "independence: DETACHED_CLAUDE_SELF_AUTHORED_REPO from a separately launched reviewer session that committed no commit of the PR (TICK.md F4 (d)).")


# WP01 (#2497) is a later one-line required-job dependency admission, not a
# Bridge routing change. Verify the actual current manifest and both pins before
# reversing precisely that historical delta on the rollback copies only.
WP01_POLICY = "00_FMOS/S1_REQUIRED_PR_JOBS_POLICY_V1.json"
WP01_POLICY_BEFORE = "44aea7baa306a8058fed2d760f5154f5ee7f7fad"
WP01_POLICY_AFTER = "b70237c81e57b11cf1885d22bac4cf806d4d9513"
WP01_ADDED_LINE = '    "scripts/data_ping/truth_integrity.py",\n'


def reverse_wp01_policy_pin(lane, current, policy_text):
    actual = git_blob(policy_text.encode())
    assert lane["pins"][WP01_POLICY] == actual, "WP01 lane manifest pin"
    assert current["decisions_blobs"][WP01_POLICY] == actual, "WP01 runtime manifest pin"
    if actual == WP01_POLICY_BEFORE:
        return
    assert actual == WP01_POLICY_AFTER, "WP01 unexpected manifest bytes"
    assert policy_text.count(WP01_ADDED_LINE) == 1, "WP01 delta not unique"
    assert git_blob(policy_text.replace(WP01_ADDED_LINE, "", 1).encode()) == WP01_POLICY_BEFORE
    lane["pins"][WP01_POLICY] = WP01_POLICY_BEFORE
    current["decisions_blobs"][WP01_POLICY] = WP01_POLICY_BEFORE


def before_observer_cutover():
    """Reverse only the later WO-01/02 change, and authenticate the exact pre-cutover bytes.
    Historical Bridge migration rollback is then still exercised on the original input, not waived."""
    out = {p: text(p) for p in (*PRE, *CHAINED)}
    current = contract()
    if current.get("chat_task") != "OBSERVER":
        return out
    for path in (T, A):
        rows = out[path].splitlines(keepends=True)
        matches = [i for i, line in enumerate(rows) if line.startswith("FABLE 6 OWNER-GATED OBSERVER CUTOVER:")]
        assert len(matches) == 1 and rows[matches[0]-1] == "\n"
        del rows[matches[0]-1:matches[0]+1]
        out[path] = "".join(rows)
    ag = out["AGENTS.md"]
    # Reverse exactly the later WO-VA1 policy paragraph, not a hash waiver.
    part_b = next(x for x in ag.splitlines() if x.startswith("**WO-VA1 Part B (owner-present HIGH_IMPACT only).**"))
    assert ag.count(part_b + "\n\n") == 1
    ag = ag.replace(part_b + "\n\n", "")
    # Reverse WO-C8P's two exact later sentence changes before the historical observer cutover.
    # The WO-C8P paragraph itself is within the observer paragraph removed below.
    c8p = (("only the build step receives the owner-approved, Archive-only Administration-read `S1_PROTECTION_READ_TOKEN` (WO-C8P); the due and publish steps receive no separate secret", "it uses no secret"),
           ("only the execute step receives the same restricted WO-C8P read-only protection proof token", "it holds no secret"))
    for later, earlier in c8p:
        assert ag.count(later) == 1, later
        ag = ag.replace(later, earlier)
    line = next(x for x in ag.splitlines() if x.startswith("- **Fable 6 WO-01/02 observer cutover"))
    assert ag.count("\n\n" + line) == 1
    out["AGENTS.md"] = ag.replace("\n\n" + line, "")
    lane_path, contract_path = CHAINED[0].replace("RUNTIME_CONTRACT", "REVIEWED_MERGE_LANE"), CHAINED[0]
    lane = json.loads(out[lane_path])
    reverse_wp01_policy_pin(lane, current, text(WP01_POLICY))
    del lane["pins"]["00_FMOS/S1/OPERATING_MANIFEST.json"]
    # WO-VA1 adds a direct attester workflow blob pin after the observer cutover.
    # Undo exactly that later addition before proving the historical #173 rollback.
    del lane["pins"][".github/workflows/vault-recovery-attest.yml"]
    lane["pins"]["AGENTS.md"] = git_blob(out["AGENTS.md"].encode())
    lane["pins"]["scripts/governance"] = "8dde36d3214582766e99a948a85099871fcc1948"
    # Reverse the later #2435 health recovery tree before checking historic bytes.
    lane["pins"]["scripts/health"] = "043efc7782c854d5c3414e7107bf92728fbc06e4"
    # Restore the pre-WO-C8P workflow and isolation pins; still authenticate the original bytes below.
    lane["pins"][".github"] = "c2f13ac4bd5ab2790fd5b3642418cc84e355dfb2"
    lane["pins"]["00_FMOS/S1_WORKFLOW_ISOLATION_V1.json"] = "03986ee7a3a8fd10fd62f9eb6202b7b4b5fcea8c"
    out[lane_path] = re.sub(r'"canary": \{\n.*?\n  \},', '"canary": ' + json.dumps(lane["canary"]) + ",", json.dumps(lane, indent=2) + "\n", flags=re.S)
    del current["chat_task"]
    del current["legacy_bootstrap_blob"]
    del current["rubric_blobs"]["00_FMOS/S1/OPERATING_MANIFEST.json"]
    for key, path in (("tick_blob", T), ("action_loop_blob", A), ("lane_switch_blob", lane_path)):
        current[key] = git_blob(out[path].encode())
    out[contract_path] = re.sub(r'"bridge": \{\n.*?\n  \}', '"bridge": ' + json.dumps(current["bridge"]), json.dumps(current, indent=2) + "\n", flags=re.S)
    expected = {T: "8505b1a793d560711f6d3cc543ab73cd77f1f13f", A: "6f605c9fadf6ad59a2affca664f6f544bc5ff8ec",
                "AGENTS.md": "be85be4051a74c5eabe99d23a43d7873f5139d09", lane_path: "6871e9e1dadff4db6069e149fd1b997f93f63930",
                contract_path: "536d48788f5406de7b88edca0c52bb163c58d5e5", CHAINED[1]: "cfae8f905c0509a1889b0fa94b909b4dee2b33d1"}
    for path, want in expected.items():
        assert git_blob(out[path].encode()) == want, path
    return out


def reverted() -> dict:
    """Every migrated file with MIGRATION undone and the pins it moved put back, as a revert of the migration would."""
    original = before_observer_cutover()
    out = dict(original)
    for path, old, new in MIGRATION:
        out[path] = out[path].replace(new, old)
    # Restore the later A01 TICK clarification only for this historical migration rollback.
    out[T] = out[T].replace("ends BRIEF_INCOMPLETE(<step>:<what failed>) with no write other than the T3H heartbeat when its own conditions permit it after 3b.", "ends BRIEF_INCOMPLETE(<step>:<what failed>) with no write.")
    for later, earlier in T3P_LATER:
        assert out[T].count(later) == 1, later[:60]
        out[T] = out[T].replace(later, earlier)
    out["00_FMOS/S1/REVIEW_ADMISSION.md"] = out["00_FMOS/S1/REVIEW_ADMISSION.md"].replace(A3_LATER, "")
    lane, c = out["00_FMOS/S1/REVIEWED_MERGE_LANE.json"], out["00_FMOS/S1/RUNTIME_CONTRACT.json"]
    # A01 changed only the later governance-tree pin; restore its historical value for this migration-only rollback.
    out["00_FMOS/S1/REVIEWED_MERGE_LANE.json"] = lane.replace(git_blob(original["AGENTS.md"].encode()), PRE["AGENTS.md"]).replace(
        json.loads(lane)["pins"]["scripts/governance"], "7185e67c67a46868fde977bb547a2cc87fd802f8").replace(
        json.loads(lane)["pins"]["scripts/health"], "a0ea5e97be8129a796d35213a796f0f852941be0")   # T3' folds in #2429 (scripts/health)
    for path in (T, A, "00_FMOS/S1/EVIDENCE_BINDINGS.md", "00_FMOS/S1/REVIEW_ADMISSION.md", "00_FMOS/S1/STEWARD_STATES.md",
                 "00_FMOS/S1/REVIEWED_MERGE_LANE.json"):
        c = c.replace(git_blob(original[path].encode()), PRE[path])
    out["00_FMOS/S1/RUNTIME_CONTRACT.json"] = c.replace(bridge_block_text(), "\n}\n")
    out["00_FMOS/S1/BOOTSTRAP.txt"] = out["00_FMOS/S1/BOOTSTRAP.txt"].replace(
        git_blob(original["00_FMOS/S1/RUNTIME_CONTRACT.json"].encode()), git_blob(out["00_FMOS/S1/RUNTIME_CONTRACT.json"].encode()))
    return out


class BridgeContract(unittest.TestCase):
    def test_the_contract_names_the_live_issue_and_pins_the_frozen_boundary(self):
        self.assertEqual(contract()["bridge"], FROZEN)
        original = before_observer_cutover()["00_FMOS/S1/RUNTIME_CONTRACT.json"]
        self.assertEqual(list(json.loads(original))[-1], "bridge")
        self.assertTrue(original.endswith(bridge_block_text()))
        b = contract()["bridge"]
        self.assertLess(b["previous_bridge_last_consumed_comment_id"], b["frozen_last_comment_id"])
        self.assertLess(b["previous_bridge_last_consumed_created_at"], b["frozen_last_created_at"])

    def test_wp01_reverses_only_the_known_manifest_delta(self):
        lane_path = "00_FMOS/S1/REVIEWED_MERGE_LANE.json"
        lane, current = json.loads(text(lane_path)), contract()
        policy = text(WP01_POLICY)
        reverse_wp01_policy_pin(lane, current, policy)
        self.assertEqual(lane["pins"][WP01_POLICY], WP01_POLICY_BEFORE)
        self.assertEqual(current["decisions_blobs"][WP01_POLICY], WP01_POLICY_BEFORE)
        self.assertEqual(git_blob(text(WP01_POLICY).encode()), git_blob(policy.encode()))

    def test_wp01_refuses_bad_current_pins_or_unrelated_manifest_changes(self):
        lane_path = "00_FMOS/S1/REVIEWED_MERGE_LANE.json"
        policy = text(WP01_POLICY)
        for field in ("lane", "runtime", "bytes"):
            with self.subTest(field=field):
                lane, current = json.loads(text(lane_path)), contract()
                bad_policy = policy
                if field == "lane":
                    lane["pins"][WP01_POLICY] = "0" * 40
                elif field == "runtime":
                    current["decisions_blobs"][WP01_POLICY] = "0" * 40
                else:
                    bad_policy += " "
                    lane["pins"][WP01_POLICY] = current["decisions_blobs"][WP01_POLICY] = git_blob(bad_policy.encode())
                with self.assertRaises(AssertionError):
                    reverse_wp01_policy_pin(lane, current, bad_policy)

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
        c, now = json.loads(back["00_FMOS/S1/RUNTIME_CONTRACT.json"]), json.loads(before_observer_cutover()["00_FMOS/S1/RUNTIME_CONTRACT.json"])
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

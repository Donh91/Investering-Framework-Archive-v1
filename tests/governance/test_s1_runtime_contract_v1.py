"""S1 runtime contract: the saved task is a thin bootstrap; GitHub main holds the rules.

Any edit to 00_FMOS/S1/ACTION_LOOP.md without the matching action_loop_blob in
RUNTIME_CONTRACT.json fails CI, so S1 behaviour can only change deliberately
through a reviewed PR (00_FMOS/ is release-sensitive, never LOW).
"""
import hashlib
import importlib.util
import io
import json
import re
import shutil
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
S1 = ROOT / "00_FMOS" / "S1"
KEYS = ["contract", "task_id", "owner_issue", "schedule", "bootstrap_path",
        "bootstrap_version", "action_loop_path", "action_loop_blob", "tick_path", "tick_blob", "lane_switch_path", "lane_switch_blob", "rubric_blobs",
        "decisions_blobs", "bridge", "chat_task", "legacy_bootstrap_blob"]
RUBRICS = ["00_FMOS/S1/STEWARD_STATES.md", "00_FMOS/S1/REVIEW_ADMISSION.md", "00_FMOS/S1/OWNER_VISIBILITY.md",
           "00_FMOS/S1/DAILY_SUMMARY_BOOTSTRAP.txt", "00_FMOS/S1/EVIDENCE_BINDINGS.md", "00_FMOS/S1/EDGE_LEDGER.md",
           "00_FMOS/S1/OBSERVER_BOOTSTRAP.txt", "00_FMOS/S1/OPERATING_MANIFEST.json"]   # section 0.2i: the read-only task text for when the executor is LIVE
# Every file BOOTSTRAP step 5 (S1_DECISIONS, Archive #2416) reads at M. Step 5 verifies each fetched blob against its
# decisions_blobs entry (v10.1; v10 listed their parent directories in step 3), so a change to any of them needs a contract
# update, a 3b re-chain and an owner paste, like a rubric.
DECISIONS = ["00_FMOS/S1_DECISIONS/OWNER_DECISION_QUEUE.json", "00_FMOS/S1_DECISIONS/PRECEDENT_LEDGER.json",
             "00_FMOS/S1_DECISIONS/README.md", "00_FMOS/S1_REQUIRED_PR_JOBS_POLICY_V1.json",
             "scripts/s1_decisions/owner_queue.py", "scripts/s1_decisions/precedent_ledger.py",
             "scripts/s1_decisions/render_banner.py", "scripts/s1_decisions/route_escalation.py"]
# Files in those directories that step 5 never reads (no S1 behaviour depends on them).
DECISIONS_UNREAD = {"scripts/s1_decisions/precedent_health.py"}     # #2416 dropped the scoped .gitignore files
# Every file under 00_FMOS/S1/ is pinned (contract, bootstrap 3b or rubric_blobs) or is a legacy locator file.
PINNED_BY_CHAIN = {"ACTION_LOOP.md", "TICK.md", "BOOTSTRAP.txt", "RUNTIME_CONTRACT.json", "REVIEWED_MERGE_LANE.json"}
LEGACY = {"MISSION.md", "README.md", "OPERATING_MANIFEST.json"}


def _no_dupes(pairs):
    keys = [k for k, _ in pairs]
    if len(keys) != len(set(keys)):
        raise ValueError("duplicate JSON key")
    return dict(pairs)


def _git_blob(data: bytes) -> str:
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


class S1RuntimeContractTest(unittest.TestCase):
    def setUp(self):
        raw = (S1 / "RUNTIME_CONTRACT.json").read_text(encoding="utf-8")
        self.c = json.loads(raw, object_pairs_hook=_no_dupes)

    def test_exact_keys_and_identity(self):
        self.assertEqual(list(self.c), KEYS)
        self.assertEqual(self.c["contract"], "S1_RUNTIME_CONTRACT_v1")
        self.assertEqual(self.c["task_id"], "6ae5fd466b48819187abc224ec0f1c5f")
        self.assertEqual(self.c["owner_issue"], 1156)
        self.assertEqual(self.c["bootstrap_version"], "S1_BOOTSTRAP_v10")
        self.assertEqual(self.c["tick_path"], "00_FMOS/S1/TICK.md")
        self.assertEqual(self.c["bootstrap_path"], "00_FMOS/S1/BOOTSTRAP.txt")
        self.assertEqual(self.c["action_loop_path"], "00_FMOS/S1/ACTION_LOOP.md")

    def test_lane_switch_blob_pins_the_exact_bytes(self):
        # The lane switch (state, max merges, clears_halt and the content pins over AGENTS.md etc.) is S1 policy input:
        # it is pinned here, so a change needs a contract update, a BOOTSTRAP update and an owner paste.
        self.assertEqual(self.c["lane_switch_path"], "00_FMOS/S1/REVIEWED_MERGE_LANE.json")
        data = (ROOT / self.c["lane_switch_path"]).read_bytes()
        self.assertEqual(_git_blob(data), self.c["lane_switch_blob"],
                         "REVIEWED_MERGE_LANE.json changed without updating lane_switch_blob in RUNTIME_CONTRACT.json")
        boot = (ROOT / self.c["bootstrap_path"]).read_text(encoding="utf-8")
        self.assertIn("the Git blob SHA of the file at lane_switch_path must equal lane_switch_blob", boot)

    def test_bootstrap_pins_the_exact_contract_blob(self):
        # BOOTSTRAP v3 step 3b: the owner-pasted task text holds RUNTIME_CONTRACT.json's Git blob, so any contract or
        # ACTION_LOOP change without a matching BOOTSTRAP update (and an owner paste) fails CI here.
        data = (S1 / "RUNTIME_CONTRACT.json").read_bytes()
        boot = (ROOT / self.c["bootstrap_path"]).read_text(encoding="utf-8")
        if self.c.get("chat_task") == "OBSERVER":
            self.assertEqual(self.c["legacy_bootstrap_blob"], "cfae8f905c0509a1889b0fa94b909b4dee2b33d1")
            self.assertEqual(_git_blob((S1 / "BOOTSTRAP.txt").read_bytes()), self.c["legacy_bootstrap_blob"])
            manifest = S1 / "OPERATING_MANIFEST.json"
            observer = S1 / "OBSERVER_BOOTSTRAP.txt"
            loc = json.loads(manifest.read_text(encoding="utf-8"), object_pairs_hook=_no_dupes)
            switch = json.loads((S1 / "REVIEWED_MERGE_LANE.json").read_text(encoding="utf-8"), object_pairs_hook=_no_dupes)
            self.assertEqual(loc["chat_task"], "OBSERVER")
            self.assertEqual((loc["task_id"], loc["owner_issue"]), (self.c["task_id"], self.c["owner_issue"]))
            self.assertEqual(_git_blob(manifest.read_bytes()), self.c["rubric_blobs"]["00_FMOS/S1/OPERATING_MANIFEST.json"])
            self.assertEqual(switch["pins"]["00_FMOS/S1/OPERATING_MANIFEST.json"], _git_blob(manifest.read_bytes()))
            self.assertEqual(_git_blob(observer.read_bytes()), self.c["rubric_blobs"]["00_FMOS/S1/OBSERVER_BOOTSTRAP.txt"])
            self.assertNotIn("must equal " + _git_blob(data) + ".", observer.read_text(encoding="utf-8"))
        else:
            self.assertIn(f"RUNTIME_CONTRACT.json at that same main SHA (as GitHub reports it) must equal {_git_blob(data)}.", boot,
                          "update the RUNTIME_CONTRACT blob in BOOTSTRAP.txt step 3b")

    def test_rubric_blobs_pin_the_exact_bytes(self):
        self.assertEqual(list(self.c["rubric_blobs"]), RUBRICS)
        for path, blob in self.c["rubric_blobs"].items():
            with self.subTest(path=path):
                self.assertEqual(_git_blob((ROOT / path).read_bytes()), blob, f"{path} changed without updating rubric_blobs")
        boot = (ROOT / self.c["bootstrap_path"]).read_text(encoding="utf-8")
        self.assertIn("every rubric_blobs path must have its listed blob", boot)
        # v6 (v3.1): the rubric files are verified by blob from ONE directory listing; their text is read only where
        # TICK.md names it. v5 read every rubric file in full before the first decision (about 120 KB).
        self.assertIn("list the directory 00_FMOS/S1", boot)
        self.assertIn("each entry's sha is that file's Git blob SHA", boot)
        self.assertIn("Read no other file yet.", boot)
        self.assertNotIn("every path in its rubric_blobs", boot)

    def test_every_s1_file_is_pinned(self):
        names = {p.name for p in S1.iterdir()}
        rubric_names = {Path(p).name for p in self.c["rubric_blobs"]}
        self.assertEqual(names - PINNED_BY_CHAIN - LEGACY - rubric_names, set(), "pin every new 00_FMOS/S1/ file in rubric_blobs")

    def test_daily_summary_bootstrap_is_thin_and_read_only(self):
        text = (S1 / "DAILY_SUMMARY_BOOTSTRAP.txt").read_text(encoding="utf-8")
        self.assertLessEqual(len(text), 1500)
        for needle in ("Daily at 20:40 Europe/Copenhagen", "Read-only except one comment on Archive issue #1156",
                       "must equal its entry in rubric_blobs of RUNTIME_CONTRACT.json", "write nothing",
                       "follow the DAILY SUMMARY section of OWNER_VISIBILITY.md exactly",
                       "Never merge, close, label, dispatch, review or post anything else"):
            self.assertIn(needle, text)

    def test_task_id_matches_shadow_locator(self):
        shadow = json.loads((S1 / "OPERATING_MANIFEST.json").read_text(encoding="utf-8"))
        self.assertEqual(shadow["task_id"], self.c["task_id"])

    def test_action_loop_blob_pins_the_exact_bytes(self):
        data = (ROOT / self.c["action_loop_path"]).read_bytes()
        self.assertEqual(_git_blob(data), self.c["action_loop_blob"],
                         "ACTION_LOOP.md changed without updating RUNTIME_CONTRACT.json")

    def test_tick_blob_pins_the_exact_bytes(self):
        data = (ROOT / self.c["tick_path"]).read_bytes()
        self.assertEqual(_git_blob(data), self.c["tick_blob"], "TICK.md changed without updating RUNTIME_CONTRACT.json")
        boot = (ROOT / self.c["bootstrap_path"]).read_text(encoding="utf-8")
        self.assertIn("that of TICK.md must equal tick_blob", boot)
        self.assertIn("4. Otherwise execute 00_FMOS/S1/TICK.md exactly.", boot)
        self.assertIn("read ACTION_LOOP.md or a rubric file only where TICK.md names it", boot)

    def test_bootstrap_is_thin_and_points_only_to_github(self):
        boot = (ROOT / self.c["bootstrap_path"]).read_text(encoding="utf-8")
        # v5 (first live v2.2 tick, 2026-11-17: the step-1 fetch was routed into a code sandbox with no network and
        # the run ended SOURCE_UNVERIFIED): step 1 names the tools. The text grew by one sentence, so the cap is 1750.
        # v6: step 2 names the directory listing (one more URL of the same repository). Cap 2100.
        # v8 rev 2026-11-19 (S1_STEP1_PROBE_v1: web.run DisabledError, connector fetch returns current main in <1 s;
        # one run used a 3 h stale SHA): steps 1-2 name the connector, forbid web fetch, and bind M to this run's fetch.
        # No commit-age stop (S1_SELF_DIAGNOSIS_V1 7008602091: a quiet main would deadlock; an older M is caught by T3
        # main_not_ahead against a fresh brief and by F6's re-read of main before any merge).
        # Same rev, S1_T1T2_PROBE_v1: the connector's issue list returns user {"login": "github-actions"} without type and
        # id, so T1's author check can never pass on it (BRIEF_INCOMPLETE(T1:brief_not_verified)); the connector's fetch of
        # the raw REST URLs returns every field T1 and T2 check. Step 4 binds every fetch of TICK.md to it. Cap 2800.
        # Same rev, ticks 2026-11-19 19:45Z-21:45Z (BRIEF_UNVERIFIED(body) three times): S1 read "that block is one JSON
        # object B" in TICK.md T1 literally and rejected the ```json fence that render() always writes and parse_body()
        # always strips. Step 4 states the fence is the published format. Bootstrap-only: no contract, TICK or pin change.
        # Reliability candidate: bounded orchestration and precise failure attribution, no additional source or authority.
        # v9 (C6 ARM, owner-approved measurement): the preamble alternates grouped and direct connector calls by the
        # Copenhagen hour and prints S1_ARM / S1_STEP chat lines; no check, call limit or ending changes; the grouped arm keeps
        # v8's wording verbatim; after the 2026-11-24 JSON.parse failure inside the grouped orchestration it runs only every
        # 4th hour, then (2026-11-25, three direct runs stopped at steps 1-3 with read_not_executed) grouped only, and
        # OUTPUT AT END: every v9 run that printed S1_STEP between tool calls stopped after one call (v8 printed nothing
        # before its calls and reached T1-T3), so every print is held until the single final message. Cap 4600.
        # v9 rev 2026-11-29 (CONNECTOR RESULT): from 2026-11-27 every run ended "S1_STEP 1-3b fail TICK response parsing:
        # connector returned raw text instead of expected JSON" -> SOURCE_UNVERIFIED(3): mcp__GitHub__fetch returns an
        # object whose result.content is GitHub's raw JSON as a string, and step 4 said the fetch "returns GitHub's raw
        # JSON". One paragraph says to parse that string exactly once; every failure keeps its ending. Bootstrap-only, like
        # the v8 fence rev: no contract, TICK, pin or version change. Cap 5500.
        # v10 (2026-11-30, S1_DECISIONS, Archive #2416): step 5 DECISIONS routes every OWNER APPROVAL REQUIRED entry through
        # the two-key precedent router and keeps the owner queue on #1156; the banner block prints first; step 4's instruction
        # set and CONNECTOR RESULT name step 5. A new step and new writes, so a version bump and an owner paste. Cap 8000.
        # Same v10 (decisions pins and owner answers): step 3 lists the parent directory of every decisions_blobs path, step 5
        # checks each fetched blob and routes with --queue on Q, then consumes an executed owner answer. Cap 8600.
        # Same v10 (Codex 4738652250 on #2416, queue recovery): Q is the newest queue comment at any age (since-window, then
        # the comment pages from the last one back), the seed only when no page holds one, an unreadable Q writes no queue,
        # and the banner gets --posted to report a recovered stale Q. Cap 9000.
        # Same v10 (bounded #1156 read, connector payload): one issue read for N, then at most 4 pages of 10 comments from
        # ceil(N/10) back (owner_queue.py pages), no since= window; the seed is marked recovered_from_seed=true and posted,
        # and --from-seed marks the banner; the queue is re-posted before it leaves the first two pages. Cap 9200.
        # Codex round at #2419 a27fac6c: settle after an auto action, shown before the post, line counts. Cap 9300.
        # v10.1 (2026-12-01, budget): every v10 run ended S1_STEP T1 fail read_not_completed with no heartbeat, because
        # step 3's listings of 00_FMOS, 00_FMOS/S1_DECISIONS and scripts/s1_decisions roughly doubled the payload before T1.
        # Step 3 lists no other directory; step 5 checks each fetched decisions blob, is skipped on a failed brief and reads
        # README.md only for the manual two-key rule; EXECUTION TRUTH and FINALIZATION (owner/ChatGPT hardening 01, 02, 04)
        # make the step lines and the heartbeat honest. The pasted text grows; the connector payload before T1 shrinks.
        # No contract change (bootstrap_version stays S1_BOOTSTRAP_v10, 3b unchanged). Cap 12200.
        # Round 2 (detached reviews of 8007dae7): T3H right after the T1-T3 group and before step 5 (its queue line
        # DEFERRED(step5)), TICK NOOP RESULTS "with no write" never suppresses T3H after 3b, ok <chars> is an estimate. Cap 12700.
        # v10.4 (2026-12-01): every v10.3 tick printed S1_STEP 1-3b ok and then T1/T2/T3/T3H fail not_called: the host ended the
        # run after the 1-3b invocation instead of building the grouped T1-T3 invocation. DIRECT FROM T1 (one connector call per
        # tool invocation from T1 on, T3' path queries included, with precedence over TICK.md's grouped wording) and
        # CONTINUATION (not_called only after an earlier failure; host_refused for a refused call) add about 880 characters
        # and remove the grouped T1-T3 clause; no contract change. Cap 13600.
        self.assertLessEqual(len(boot), 13600)
        self.assertIn("In T1 the block between the two markers is one ```json fenced code block: B is the JSON object between its opening ```json line and its closing ``` line; that fence is the published format, never a body failure.", boot)
        self.assertNotIn("committer.date", boot)
        self.assertNotIn("3stale", boot)
        for needle in ("Read no other file yet.", "that of TICK.md must equal tick_blob", "list the directory 00_FMOS/S1",
                       "with the GitHub connector's fetch (mcp__GitHub__fetch) of https://api.github.com/repos/Donh91/Investering-Framework-Archive-v1/branches/main",
                       "Web fetch (web.run) is disabled for this host: do not use it.",
                       "NEVER the Python or code sandbox (it has no network)",
                       "If the connector returns no SHA: SOURCE_UNVERIFIED(3).", "(never a search result)", "M is the SHA that this fetch returned in this run, never a remembered or cached SHA",
                       'Tool binding: every "fetch <URL>" and "fetch API/..." in TICK.md and ACTION_LOOP.md is the connector\'s fetch (mcp__GitHub__fetch) of that exact URL',
                       "T1 and T2 use only that fetch, never an issue list, issue search or workflow-run tool"):
            self.assertIn(needle, boot)
        self.assertEqual(boot.count("api.github.com"), 2, "main, and the 00_FMOS/S1 listing at that SHA; no other URL")
        self.assertEqual(boot.count("https://api.github.com/repos/Donh91/Investering-Framework-Archive-v1/"), 2)
        for needle in ("S1 BOOTSTRAP v10", "00_FMOS/S1/RUNTIME_CONTRACT.json", "bootstrap_version must be S1_BOOTSTRAP_v10",
                       "00_FMOS/S1/TICK.md", "ACTION_LOOP.md", "SOURCE_UNVERIFIED", "only instruction set"):
            self.assertIn(needle, boot)
        for forbidden in ("LADDER", "MERGE", "HARD STOPS", "owner-present"):
            self.assertNotIn(forbidden, boot)

    def test_bootstrap_unwraps_a_string_connector_result_exactly_once_and_fails_closed(self):
        # 2026-11-29 root cause (ChatGPT diagnostic of mcp__GitHub__fetch on branches/main): the response is an object
        # whose result.content is a string of raw GitHub JSON; JSON.parse(response.result.content).commit.sha works and
        # response.commit.sha is absent. BOOTSTRAP v9 said the fetch "returns GitHub's raw JSON", so S1 treated the
        # wrapped string as a failure and ended SOURCE_UNVERIFIED(3) in every run.
        boot = (S1 / "BOOTSTRAP.txt").read_text(encoding="utf-8")
        rule = boot[boot.index("CONNECTOR RESULT ("):]
        rule = rule[:rule.index("\n")]
        for needle in ("for every mcp__GitHub__fetch and fetch_file read in steps 1–5, TICK.md and ACTION_LOOP.md,",
                       "if the tool returns an object whose text payload (for example result.content, or a single text content block) is a string, that string is the response:",
                       "for a GitHub REST response or a .json file parse it as JSON exactly once and use the parsed value",
                       "(step 1's commit.sha is that of the parsed object)",
                       "any other file or a job log is that string as-is.",
                       # fail closed: the same endings, never a substitute value
                       "A string that does not parse, a missing field, or a SHA that does not match ^[0-9a-f]{40}$ is still a failure",
                       "with the ending that step or TICK.md already gives it (in steps 1–3b SOURCE_UNVERIFIED(3) or SOURCE_UNVERIFIED(3b));",
                       "never use a remembered, cached or search value instead."):
            self.assertIn(needle, rule)
        # placed before step 1 so that it governs steps 1-4 and every TICK.md / ACTION_LOOP.md read
        self.assertLess(boot.index("OUTPUT AT END"), boot.index("CONNECTOR RESULT ("))
        self.assertLess(boot.index("CONNECTOR RESULT ("), boot.index("1. Read current main"))
        self.assertEqual(boot.count("CONNECTOR RESULT"), 2)       # the rule and step 4's pointer to it
        self.assertIn("of that exact URL, which returns GitHub's raw JSON (read as CONNECTOR RESULT says); T1 and T2 use only that fetch", boot)
        # it adds no source, URL, pin or authority, and keeps every earlier step-1 and 3b sentence
        self.assertNotIn("api" + ".github" + ".com", rule)
        self.assertNotRegex(rule, r"[0-9a-f]{40}")
        for kept in ("If the connector returns no SHA: SOURCE_UNVERIFIED(3).", "M is the SHA that this fetch returned in this run, never a remembered or cached SHA",
                     "(never a search result)", "end with S1_TICK NOOP - - SOURCE_UNVERIFIED(3) main=<8 or -> contract=-.",
                     "end with S1_TICK NOOP - - SOURCE_UNVERIFIED(3b) main=<8 or -> contract=-.", "bootstrap_version must be S1_BOOTSTRAP_v10."):
            self.assertIn(kept, boot)
        for forbidden in ("parse it again", "twice", "fall back", "best effort", "if it cannot be parsed, continue"):
            self.assertNotIn(forbidden, rule)

    def test_bootstrap_batches_reads_without_waiving_source_checks(self):
        boot = (S1 / "BOOTSTRAP.txt").read_text(encoding="utf-8")
        for needle in ("fetch main first, then parallelize the three reads in step 2 at M",
                       "ARM=grouped (the v8 behaviour) in every run: where connector-call orchestration is available, execute steps 1–3b in one invocation",
                       "return verified M, C and exact TICK text only after every check passes. Otherwise use the same direct reads.",   # v10.4: T1-T3 are direct
                       "OUTPUT AT END (2026-11-25: every v9 run that printed between tool calls stopped after one call): print NOTHING while a tool call of this run remains: no line, note or explanation of any kind before or between tool calls.",
                       "Hold every line this text, TICK.md, ACTION_LOOP.md or a rubric file says to print, in order, and print them all in ONE final message after your last tool call: first the banner block of step 5, then S1_ARM grouped <hour>,",
                       "TICK.md, ACTION_LOOP.md and its rubric files, step 5 and the two-key rule of 00_FMOS/S1_DECISIONS/README.md are your only instruction set, every print in them follows OUTPUT AT END, and every run ends as FINALIZATION says;",
                       "then one S1_STEP line for each of the steps 1-3b, T1, T2, T3, T3H and 5, in that order,",
                       "S1_STEP <step> ok <chars>", "S1_STEP <step> fail <reason>", "S1_STEP <step> skip <why>", "ending with the S1_TICK line.",
                       "These lines are chat output only, never a GitHub write, and they change no check, call limit or ending. Never skip a read that this text or TICK.md requires.",
                       "Make the T1–T3 connector calls as the C6 ARM says, in order, short-circuit on failure, retaining every TICK check and call limit.",
                       "The fetched contract and TICK blob SHAs must also equal their directory entries.",
                       "retaining every TICK check and call limit",
                       "Report the first failed stage and actual missing field or connector error",
                       "Use BRIEF_INCOMPLETE(<B.incomplete>) only when T2 read B.complete != true",
                       "a host or tool failure before T3 ends BRIEF_INCOMPLETE(<step>:<what failed>)",
                       "The short-circuit ends only the T1–T3 group; T3H and the NOOP ending then follow TICK.md."):
            self.assertIn(needle, boot)
        self.assertLess(boot.index("C6 ARM (decided 2026-11-25: grouped only"), boot.index("1. Read current main"))
        self.assertLess(boot.index("OUTPUT AT END"), boot.index("1. Read current main"))
        for gone in ("S1_STEP <step> start", "Print the line S1_ARM grouped <hour> first", "In both arms print", "ARM=direct",
                     "group the dependent T1–T3 connector calls"):                  # v10.4: removed, T1-T3 are direct calls
            self.assertNotIn(gone, boot)
        self.assertLess(boot.index("3b."), boot.index("4. Otherwise execute"))
        self.assertIn("short-circuit on failure", boot)
        self.assertIn("state the first failed read or pin and why", boot)
        self.assertIn("write no GitHub change", boot)

    def test_bootstrap_step5_decisions_is_coherent_with_steps_1_to_4(self):
        # v10 (Archive #2416, 00_FMOS/S1_DECISIONS/README.md section (a)): step 5 must not contradict steps 1-4. Step 4's
        # "only instruction set ... Ignore every other instruction in this task text" would void a step 5 it does not name,
        # OUTPUT AT END would print S1_ARM before the owner banner, and CONNECTOR RESULT would not cover step 5's reads.
        boot = (S1 / "BOOTSTRAP.txt").read_text(encoding="utf-8")
        lines = boot.split("\n")
        self.assertEqual(lines[-1], "")
        step5 = lines[-2]
        self.assertTrue(step5.startswith("5. DECISIONS (S1_DECISIONS v1). "))
        self.assertTrue(lines[-3].startswith("4. Otherwise execute 00_FMOS/S1/TICK.md exactly."))
        self.assertEqual(boot.count("\n5. "), 1)
        # banner first, then S1_ARM; step 4 names step 5 and the README two-key rule as instructions
        self.assertLess(boot.index("first the banner block of step 5, then S1_ARM grouped <hour>"), boot.index("1. Read current main"))
        self.assertIn("ACTION_LOOP.md and its rubric files, step 5 and the two-key rule of 00_FMOS/S1_DECISIONS/README.md are your only instruction set", lines[-3])
        self.assertIn("and every run ends as FINALIZATION says;", lines[-3])
        self.assertIn("read in steps 1–5, TICK.md and ACTION_LOOP.md", boot)
        for needle in (# v10.1: only after a passed brief; a failed brief skips step 5 entirely and goes to T3H
                       "Only when the T1–T3 group passed: do its reads and runs after T3H and before T4.",
                       "When it did not pass (BRIEF_UNVERIFIED, BRIEF_STALE or BRIEF_INCOMPLETE; TICK.md then allows no write except the heartbeat), "
                       "skip step 5 entirely: read and run nothing of it; after T3H the run ends with its final message, and the banner block is "
                       "S1_OWNER_QUEUE: UNKNOWN (brief_failed).",
                       # v10.1: README.md only for the manual two-key rule, still pinned when read
                       "except 00_FMOS/S1_DECISIONS/README.md, which you read only when you must apply its two-key rule manually because "
                       "route_escalation.py cannot run; each fetched blob SHA must equal its decisions_blobs entry (README.md's too, when you read it); "
                       "run them only on these copies, at the same paths (no network needed). A decisions_blobs path that is missing",
                       # round 2: the heartbeat is posted before step 5 and never carries render_banner.py output
                       "The heartbeat, posted before step 5, carries S1_OWNER_QUEUE: DEFERRED(step5) instead of a render_banner.py --heartbeat line, "
                       "and the final message prints the full banner block. If step 5 cannot complete for any reason, the banner block is UNKNOWN and "
                       "the run continues with T4.",
                       "With the connector's fetch_file at M read", "run them only on these copies, at the same paths (no network needed).",
                       # Codex 4738652250 (queue reset after an outage), bounded because S1 runs as a ChatGPT task: at most 40 comments
                       "the newest S1_OWNER_DECISION_QUEUE_v1 comment by Donh91 in the last 40 comments of #1156: fetch API/issues/1156 "
                       "(API as in TICK.md) for its comments count N, then API/issues/1156/comments?per_page=10&page=<p> for each p that "
                       "owner_queue.py pages --comments N prints, newest first, stopping at the first page that holds one; fetch no other comment page.",
                       "If none holds one, Q is 00_FMOS/S1_DECISIONS/OWNER_DECISION_QUEUE.json at M (Q from seed).",
                       "If any of these reads fails, Q is unknown: route without --queue, change and post no Q, and keep each "
                       "OWNER_REQUIRED entry on the OWNER APPROVAL REQUIRED line.",
                       "For each unedited S1_OWNER_ANSWER_v1 by Donh91 in those reads, newer than Q's comment,",
                       "The banner block is the output of render_banner.py --posted <created_at of Q's comment> on Q (no --posted for the seed; "
                       "--from-seed when Q is from seed or its comment's first line has recovered_from_seed=true), exactly as printed",
                       "unedited S1_OWNER_ANSWER_v1 by Donh91", "never --remember",
                       "For each entry of this run's OWNER APPROVAL REQUIRED line build one S1_ESCALATION_v1",
                       "apply the two-key rule of 00_FMOS/S1_DECISIONS/README.md exactly and print ROUTER_MANUAL with that entry",
                       "auto=true: do not queue it; in T6, at rule 6(a)'s place and inside the T6 budget, act on that decision",
                       "read every decisions_blobs path (", "each fetched blob SHA must equal its decisions_blobs entry",
                       "decide it with route_escalation.py --queue on Q, so an owner answer in Q for the same action, targets and heads is key 1",
                       "once you acted on a matched_rule OWNER_ANSWER:<id>, owner_queue.py consume that receipt on Q.",
                       # Codex 4743752182: an item queued earlier that is now decided automatically leaves Q once S1 acted on it
                       "After any auto action, owner_queue.py settle that receipt with its escalation on Q.",
                       # Codex 4743752211: every printed banner counts as a showing, persisted through the queue post
                       "Before the post, owner_queue.py shown on Q (counts to 3).",
                       # Codex 4745234888: a reply is bound to the question the owner saw (resolve refuses one not newer than the item's last change)
                       "owner_queue.py resolve with that item, its words, its comment id as source and its created_at as --answered, never --remember",
                       # Codex 4743752200: a merge must carry line counts, so a truncation hits DATA_DELETION
                       "changed files with status, additions, deletions;",
                       "After the action, as T7 does,",
                       "That disposition and this comment are step 5's only writes, and H1 and every TICK.md write rule apply to both; write no file on GitHub.",
                       "when Q changed or is from seed, or its comment is older than 20 h or not on the first two pages read, post Q on #1156: "
                       "first line S1_OWNER_DECISION_QUEUE_v1 (plus recovered_from_seed=true when Q is from seed), then Q in one ```json block.",
                       "(nothing pending: S1_OWNER_QUEUE: 0)", "it is S1_OWNER_QUEUE: UNKNOWN (<why>)",
                       "A receipt is never release authority, and no rule resolves a hard line."):
            self.assertIn(needle, step5)
        self.assertNotIn("; if none, 00_FMOS/S1_DECISIONS/OWNER_DECISION_QUEUE.json at M.", step5)   # the pre-fix seed fallback
        for unbounded in ("since=", "per_page=100", "every page", "at any age", "ceil(comments/100)"):
            self.assertNotIn(unbounded, step5)
        self.assertEqual(step5.count("per_page="), 1)
        self.assertLess(step5.index("for its comments count N"), step5.index("&page=<p>"))
        self.assertLess(step5.index("&page=<p>"), step5.index("(Q from seed)"))
        self.assertLess(step5.index("(Q from seed)"), step5.index("in those reads, newer than Q's comment"))
        self.assertLess(step5.index("owner_queue.py consume"), step5.index("owner_queue.py settle"))
        self.assertLess(step5.index("owner_queue.py settle"), step5.index("owner_queue.py shown"))
        self.assertLess(step5.index("owner_queue.py shown"), step5.index("post Q on #1156"))
        self.assertLess(step5.index("post Q on #1156"), step5.index("The banner block is the output of render_banner.py"))
        # no new host, URL or pin: the two api.github.com reads of steps 1-2 stay the only URLs, and 3b the only hex
        self.assertNotIn("http", step5)
        self.assertNotRegex(step5, r"[0-9a-f]{40}")
        for path in ("00_FMOS/S1_DECISIONS/PRECEDENT_LEDGER.json", "00_FMOS/S1_DECISIONS/OWNER_DECISION_QUEUE.json",
                     "00_FMOS/S1_DECISIONS/README.md", "00_FMOS/S1_REQUIRED_PR_JOBS_POLICY_V1.json"):
            self.assertIn(path, step5)
            self.assertTrue((ROOT / path).is_file(), path)
        for name in ("route_escalation.py", "precedent_ledger.py", "owner_queue.py", "render_banner.py"):
            self.assertIn(name, step5)
            self.assertTrue((ROOT / "scripts" / "s1_decisions" / name).is_file(), name)
        self.assertIn("### The two keys", (ROOT / "00_FMOS" / "S1_DECISIONS" / "README.md").read_text(encoding="utf-8"))

    def test_decisions_blobs_pin_the_exact_bytes(self):
        # Every file step 5 reads is pinned through 3b: a change to the precedent ledger, the router, the queue code, the
        # banner, the two-key rule in the README or the policy manifest needs a contract update, a BOOTSTRAP re-chain and an
        # owner paste. v10.1: step 5 verifies each fetched blob; a missing or mismatching one is a failed step-5 read (no
        # script, no Q, banner UNKNOWN (pin <path>)), and step 3 lists no decisions directory (the v10 budget failure).
        self.assertEqual(list(self.c["decisions_blobs"]), DECISIONS)
        for path, blob in self.c["decisions_blobs"].items():
            with self.subTest(path=path):
                self.assertRegex(blob, r"^[0-9a-f]{40}$")
                self.assertEqual(_git_blob((ROOT / path).read_bytes()), blob, f"{path} changed without updating decisions_blobs")
        boot = (ROOT / self.c["bootstrap_path"]).read_text(encoding="utf-8")
        step3 = next(line for line in boot.split("\n") if line.startswith("3. "))
        step5 = next(line for line in boot.split("\n") if line.startswith("5. "))
        for needle in ("List no other directory: step 5 verifies every decisions_blobs file by the blob SHA of its own fetch. If any check fails or cannot be verified:",
                       "end with S1_TICK NOOP - - SOURCE_UNVERIFIED(3) main=<8 or -> contract=-."):
            self.assertIn(needle, step3)
        for gone in ("parent directory", "decisions_blobs path must have its listed blob", "in place of 00_FMOS/S1"):
            self.assertNotIn(gone, boot)
        self.assertIn("A decisions_blobs path that is missing from the contract, cannot be read, or whose fetched blob SHA differs from its "
                      "entry is a failed read: run no decisions script, post no Q, act on no step-5 decision, keep each OWNER_REQUIRED entry "
                      "on the OWNER APPROVAL REQUIRED line, and the banner block is S1_OWNER_QUEUE: UNKNOWN (pin <path>); the run then "
                      "continues with T4.", step5)

    def test_bootstrap_v10_1_execution_truth_and_finalization(self):
        # Owner/ChatGPT S1 production hardening items 02 and 04 (and 01 in part): an S1_STEP ok line only for a call that
        # returned a payload, with its byte count; the heartbeat attempted in every run that passed 3b and carrying steps=.
        # A SOURCE_UNVERIFIED run still writes nothing (ACTION_LOOP.md line 13 is unchanged and stricter).
        boot = (S1 / "BOOTSTRAP.txt").read_text(encoding="utf-8")
        lines = boot.split("\n")
        self.assertTrue(lines[0].startswith("S1 BOOTSTRAP v10.4. Do not edit this text."))   # v10.4: DIRECT FROM T1 and CONTINUATION (v10.3: header and 3b only)
        self.assertEqual(self.c["bootstrap_version"], "S1_BOOTSTRAP_v10")          # a text-only release: no contract change
        self.assertIn("bootstrap_version must be S1_BOOTSTRAP_v10.", boot)
        for needle in ("EXECUTION TRUTH (v10.1): S1_STEP <step> ok <chars> is allowed only when every call of that step actually returned "
                       "a payload in this run and every check of that step passed; <chars> is the approximate size in characters of the text those "
                       "calls returned (an estimate is allowed), never - and never 0 for a returned payload.",
                       "A step that by its own rule needs no call prints S1_STEP <step> skip <why>",
                       "Every other step prints S1_STEP <step> fail <reason>: not_called when its call was not made in this run; "
                       "connector_error:<msg>, timeout, truncated or parse when its call failed that way; check:<the first failed check> "
                       "when its calls returned and a check failed.",
                       "Never print a check as passed that this run did not execute."):
            self.assertIn(needle, boot)
        final = next(line for line in lines if line.startswith("FINALIZATION ("))
        for needle in ("the T3H heartbeat and the final message are the finalization phase of every run.",
                       # round 2 F1: right after the T1-T3 group and BEFORE step 5 (ACTION_LOOP.md line 13: "right after T3")
                       "In every run that passed 3b, T3H runs right after the T1–T3 group, passed or failed, and before step 5 and every later read,",
                       "whatever happened after 3b (a failed T1–T3 group, a tool failure, a connector error, a timeout, a budget concern or a short-circuit);",
                       "(its reads and its post; H1 still applies before the write)",
                       "a run that must stop early for any reason after 3b still makes the T3H reads and post first and prints its lines.",
                       "Order: when the T1–T3 group passed, T3H, then step 5, then T4 onward; when it did not pass, T3H, then the final message (step 5 skipped).",
                       # round 2 P1: TICK.md line 80 "with no write" read with "stricter wins" must not cancel the heartbeat
                       'In TICK.md NOOP RESULTS, "with no write" means no write other than the T3H heartbeat that IF THE BRIEF FAILED allows; '
                       "it never suppresses T3H in a run that passed 3b.",
                       "A run that ended in steps 1–3b (SOURCE_UNVERIFIED) writes nothing, the heartbeat included",
                       "T3H's S1_HEARTBEAT_v1 adds the line steps=<comma list of step:ok, step:skip or step:fail>, taken from this run's "
                       "S1_STEP lines of the steps before T3H, and the queue line S1_OWNER_QUEUE: DEFERRED(step5) when the T1–T3 group passed "
                       "or S1_OWNER_QUEUE: UNKNOWN (brief_failed) when it did not; the heartbeat never waits for step 5."):
            self.assertIn(needle, final)
        self.assertNotIn("step 5, then T3H", boot)
        self.assertNotIn("before T3H.", boot)
        self.assertIn("ends BRIEF_INCOMPLETE(<step>:<what failed>) with no write other than the T3H heartbeat when its own conditions permit it after 3b.", (S1 / "TICK.md").read_text(encoding="utf-8"))  # native T3H exception, same behavior
        self.assertLess(boot.index("CONNECTOR RESULT ("), boot.index("FINALIZATION ("))
        self.assertLess(boot.index("FINALIZATION ("), boot.index("1. Read current main"))
        self.assertNotIn("ok <bytes or ->", boot)
        self.assertNotRegex(final, r"[0-9a-f]{40}")
        self.assertNotIn("http", final)
        # the stricter pinned rules it defers to are still on main, unchanged
        loop = (S1 / "ACTION_LOOP.md").read_text(encoding="utf-8")
        self.assertIn("All of them are suppressed in H1 and in any SOURCE_UNVERIFIED run", loop)
        self.assertIn("it runs whether T1 to T3 passed or failed", (S1 / "TICK.md").read_text(encoding="utf-8"))

    def test_bootstrap_v10_4_direct_calls_from_t1_and_continuation(self):
        # 2026-12-01: every v10.3 tick (contract 536d4878, TICK T3' "in ONE grouped orchestration invocation") printed
        # S1_ARM grouped, S1_STEP 1-3b ok and then S1_STEP T1/T2/T3/T3H fail not_called with budget left: the host ended the
        # run after the proven 1-3b invocation. Hypothesis (not proven): the grouped T1-T3 invocation is not built. v10.4
        # keeps 1-3b grouped and makes every later connector call directly; it changes no contract, TICK or ACTION_LOOP byte.
        boot = (S1 / "BOOTSTRAP.txt").read_text(encoding="utf-8")
        arm = next(line for line in boot.split("\n") if line.startswith("C6 ARM ("))
        for needle in ("where connector-call orchestration is available, execute steps 1–3b in one invocation: fetch main first, "
                       "then parallelize the three reads in step 2 at M; return verified M, C and exact TICK text only after every check passes. "
                       "Otherwise use the same direct reads.",
                       "DIRECT FROM T1 (v10.4, 2026-12-01: every v10.3 run stopped after the 1–3b invocation and printed T1 not_called): "
                       "from T1 on, make every connector call directly, one call per tool invocation, never grouped: T1, T2, T3 "
                       "(each T3' path query is its own direct call, in TICK.md order, short-circuit on the first query whose first commit "
                       "is in DRIFT or that cannot be read), then T3H, then step 5 and T4 onward.",
                       # precedence over TICK.md, limits unchanged
                       "This rule overrides every \"grouped\" or \"one orchestration invocation\" wording in TICK.md for T1–T3 and T3'; "
                       "every call limit is counted per call as before, and the T3' path queries stay outside TICK.md's 6 T1–T3 calls.",
                       # continuation: the run never ends after 1-3b by itself
                       "CONTINUATION: once the 1–3b invocation has returned verified M, C and the TICK text, the run continues with T1; "
                       "S1_STEP <step> fail not_called is allowed only when an earlier call of this run failed or the host refused a further call; "
                       "a step whose call the host refused prints S1_STEP <step> fail host_refused, and T3H is still attempted when 3b passed."):
            self.assertIn(needle, arm)
        self.assertNotIn("group the dependent T1–T3", boot)
        self.assertLess(arm.index("execute steps 1–3b in one invocation"), arm.index("DIRECT FROM T1"))
        self.assertLess(arm.index("DIRECT FROM T1"), arm.index("CONTINUATION:"))
        self.assertLess(arm.index("CONTINUATION:"), arm.index("OUTPUT AT END"))
        self.assertNotRegex(arm, r"[0-9a-f]{40}")
        self.assertNotIn("http", arm)
        # the TICK.md wording it takes precedence over is still there, unchanged (no TICK change in v10.4)
        tick = (S1 / "TICK.md").read_text(encoding="utf-8")
        self.assertIn("- T1 to T3 are at most 6 tool calls besides the ONE grouped orchestration invocation of T3 (c)", tick)
        self.assertIn("Then, in ONE grouped orchestration invocation, fetch API/commits?sha=M&path=<p>&since=<D>&per_page=1", tick)
        # zero-outage: the pasted v10.3 keeps passing, because the contract and its 3b value are unchanged
        self.assertEqual(self.c["bootstrap_version"], "S1_BOOTSTRAP_v10")
        self.assertIn("must equal 536d48788f5406de7b88edca0c52bb163c58d5e5.", boot)
        # every other EXECUTION TRUTH, FINALIZATION and step-4 sentence is kept
        for kept in ("not_called when its call was not made in this run;", "Make the T1–T3 connector calls as the C6 ARM says, in order, short-circuit on failure",
                     "a run that must stop early for any reason after 3b still makes the T3H reads and post first and prints its lines.",
                     "then S1_ARM grouped <hour>, then one S1_STEP line for each of the steps 1-3b, T1, T2, T3, T3H and 5, in that order,"):
            self.assertIn(kept, boot)

    def test_decisions_blobs_cover_everything_step5_reads(self):
        # Closed set: every decisions file step 5 names, every local module a pinned script imports, and every default path a
        # pinned script opens is pinned; the only unpinned files in the two directories are ones step 5 never reads.
        boot = (ROOT / self.c["bootstrap_path"]).read_text(encoding="utf-8")
        step5 = next(line for line in boot.split("\n") if line.startswith("5. "))
        named = set(re.findall(r"00_FMOS/S1_DECISIONS/[A-Z_]+\.(?:json|md)|00_FMOS/S1_REQUIRED_PR_JOBS_POLICY_V1\.json", step5))
        named |= {f"00_FMOS/S1_DECISIONS/{n}" for n in re.findall(r"\b(OWNER_DECISION_QUEUE\.json|README\.md)\b", step5)}
        named |= {f"scripts/s1_decisions/{n}" for n in re.findall(r"\b([a-z_]+\.py)\b", step5)}
        self.assertLessEqual(named, set(DECISIONS))
        self.assertEqual(named, set(DECISIONS), "step 5 names every pinned decisions file")
        pinned = set(self.c["decisions_blobs"])
        for path in [p for p in DECISIONS if p.endswith(".py")]:
            text = (ROOT / path).read_text(encoding="utf-8")
            for module in re.findall(r"^import (\w+) as \w+  # noqa: E402$", text, flags=re.M):
                with self.subTest(path=path, module=module):
                    self.assertIn(f"scripts/s1_decisions/{module}.py", pinned)
            for parts in re.findall(r'REPO_ROOT / ((?:"[^"]+" / )*"[^"]+")', text):
                with self.subTest(path=path, opens=parts):
                    self.assertIn("/".join(re.findall(r'"([^"]+)"', parts)), pinned)
        on_disk = {p.relative_to(ROOT).as_posix() for d in ("00_FMOS/S1_DECISIONS", "scripts/s1_decisions") for p in (ROOT / d).iterdir() if p.is_file()}
        self.assertEqual(on_disk - pinned, DECISIONS_UNREAD, "pin every new file step 5 reads in decisions_blobs")

    def test_an_edit_to_a_decisions_file_without_a_rechain_fails_the_pin_suite(self):
        # Proof on a copy of the tree: the pin tests of THIS file, loaded from the copy, fail for every one-byte edit of a
        # pinned decisions file; updating decisions_blobs alone then fails 3b; only the full re-chain (decisions_blobs and
        # the 3b value in BOOTSTRAP.txt, which the owner must paste) passes again.
        pins = ("test_decisions_blobs_pin_the_exact_bytes", "test_bootstrap_pins_the_exact_contract_blob")

        def run(root):
            spec = importlib.util.spec_from_file_location(f"pin_copy_{abs(hash(str(root)))}", root / "tests" / "governance" / Path(__file__).name)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            suite = unittest.TestSuite(module.S1RuntimeContractTest(name) for name in pins)
            result = unittest.TextTestRunner(stream=io.StringIO(), verbosity=0).run(suite)
            return {getattr(test, "test_case", test)._testMethodName for test, _tb in result.failures + result.errors}   # a subTest names its test

        def rechain(root, contract=True, bootstrap=True):
            rc = root / "00_FMOS" / "S1" / "RUNTIME_CONTRACT.json"
            if contract:
                doc = json.loads(rc.read_text(encoding="utf-8"))
                doc["decisions_blobs"] = {p: _git_blob((root / p).read_bytes()) for p in doc["decisions_blobs"]}
                rc.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
            if bootstrap:
                bp = root / "00_FMOS" / "S1" / "BOOTSTRAP.txt"
                text = bp.read_text(encoding="utf-8")
                bp.write_text(re.sub(r"(as GitHub reports it\) must equal )[0-9a-f]{40}\.", lambda m: m.group(1) + _git_blob(rc.read_bytes()) + ".", text),
                              encoding="utf-8")

        with tempfile.TemporaryDirectory() as tmp:
            for path in DECISIONS + ["00_FMOS/S1", f"tests/governance/{Path(__file__).name}"]:
                src, dst = ROOT / path, Path(tmp, "base", path)
                dst.parent.mkdir(parents=True, exist_ok=True)
                (shutil.copytree if src.is_dir() else shutil.copyfile)(src, dst)
            base = Path(tmp, "base")
            self.assertEqual(run(base), set(), "the copied tree passes the pin tests")
            for i, path in enumerate(DECISIONS):
                with self.subTest(path=path):
                    root = Path(tmp, f"edit{i}")
                    shutil.copytree(base, root)
                    with (root / path).open("ab") as f:
                        f.write(b"\n")
                    self.assertEqual(run(root), {"test_decisions_blobs_pin_the_exact_bytes"})
                    rechain(root, bootstrap=False)
                    if self.c.get("chat_task") == "OBSERVER":
                        self.assertEqual(run(root), set())
                        self.assertEqual((root / "00_FMOS/S1/BOOTSTRAP.txt").read_bytes(), (base / "00_FMOS/S1/BOOTSTRAP.txt").read_bytes())
                    else:
                        self.assertEqual(run(root), {"test_bootstrap_pins_the_exact_contract_blob"})
                        rechain(root)
                        self.assertEqual(run(root), set())

    def test_observer_chain_rejects_modified_rollback_manifest_and_observer_text(self):
        if self.c.get("chat_task") != "OBSERVER":
            self.skipTest("legacy mode")
        with tempfile.TemporaryDirectory() as tmp:
            original = S1
            base = Path(tmp) / "00_FMOS/S1"
            shutil.copytree(original, base)
            for name in ("BOOTSTRAP.txt", "OPERATING_MANIFEST.json", "OBSERVER_BOOTSTRAP.txt"):
                with self.subTest(path=name):
                    path = base / name
                    raw = path.read_bytes()
                    try:
                        path.write_bytes(raw + b"\n")
                        if name == "BOOTSTRAP.txt":
                            self.assertNotEqual(_git_blob(path.read_bytes()), self.c["legacy_bootstrap_blob"])
                        else:
                            self.assertNotEqual(_git_blob(path.read_bytes()), self.c["rubric_blobs"]["00_FMOS/S1/" + name])
                    finally:
                        path.write_bytes(raw)
            self.assertEqual((base / "BOOTSTRAP.txt").read_bytes(), original.joinpath("BOOTSTRAP.txt").read_bytes())

    def test_action_loop_keeps_hard_stops_and_observability(self):
        loop = (ROOT / self.c["action_loop_path"]).read_text(encoding="utf-8")
        for needle in ("H1 Monday 09:30-10:30", "H2 No HIGH/EXTREME merge", "H3 Never enable live trading",
                       "H4 Never publish private-plane data", "H5 ", "H6 ", "H7 ", "H8 ",
                       "CHANGE CONTROL", "S1_PROMPT_DRIFT", "HEARTBEAT", "S1_HEARTBEAT_v1",
                       "contract=<first 8 of action_loop_blob>", "Never dispatch, rerun or pass inputs to any Vault workflow",
                       "CLAUDE_PROACTIVE_PREVIEW_v1", "ticks_24h=", "last_noop=",
                       "WAITING_ONLY_FOR_OWNER", "STEWARD_STATES.md", "REVIEW_ADMISSION.md", "OWNER_VISIBILITY.md",
                       "EVIDENCE_BINDINGS.md", "EDGE_LEDGER.md", "V3 EVIDENCE BINDINGS", "never a pass"):

            self.assertIn(needle, loop)

    def test_proactive_review_cannot_deadlock_rule_three(self):
        loop = (S1 / "ACTION_LOOP.md").read_text(encoding="utf-8")
        self.assertIn("Ignore ALL PROACTIVE receipts for rule-3 deduplication", loop)
        self.assertIn("prior exact-head S1_REVIEW_REQUEST_v1", loop)
        self.assertIn("never blocks rule 3", loop)

    def test_daily_heartbeat_not_suppressed_by_interactive_posts(self):
        loop = (S1 / "ACTION_LOOP.md").read_text(encoding="utf-8")
        self.assertIn("EVERY Copenhagen calendar day", loop)
        self.assertIn("regardless of ANY owner-interactive, RUN_NOW", loop)
        self.assertIn("Deduplicate only against today's prior S1_HEARTBEAT_v1", loop)
        self.assertIn("ticks_24h=UNKNOWN", loop)
        self.assertIn("last_noop", loop)

    def test_high_batch_requires_all_gates_and_owner_answer(self):
        loop = (S1 / "ACTION_LOOP.md").read_text(encoding="utf-8")
        # Detached review R1 P2-3: every gate of the v1.6.9 owner batch is required again.
        for token in ("HIGH EVIDENCE below all PASS", "native exact-head green required CI",
                      "zero unmitigated P0/P1 (H8)", "no CHANGES_REQUESTED on H",
                      "stating INDEPENDENT_DETACHED when H implements a Claude-authored package",
                      "WAITING_ONLY_FOR_OWNER", "S1 still never merges an OWNER_GATED PR",
                      "is HIGH_IMPACT BLOCKED with its first missing gate, never WAITING_ONLY_FOR_OWNER"):
            self.assertIn(token, loop)
        self.assertNotIn("high_evidence=PASS or HOLD", loop)
        vis = (S1 / "OWNER_VISIBILITY.md").read_text(encoding="utf-8")
        for token in ("high_evidence=PASS, and the owner action", "Never repost an identical set", "An entry is never release authority"):
            self.assertIn(token, vis)
        self.assertNotIn("PASS or HOLD", vis)


    def test_recovery_requires_bound_restore_evidence_and_bot(self):
        loop = (S1 / "ACTION_LOOP.md").read_text(encoding="utf-8")
        for token in ("newest VAULT_FINAL_REF_RECEIPT_v1", "user type Bot",
                      "performed_via_github_app.slug framework-vault-receipts", "user id 356654356",
                      "unedited (updated_at equals created_at)",
                      "restore drill PASS", "source_tree_sha must equal",
                      "release_permission=false does not itself prove",
                      "Until the App's first VAULT_FINAL_REF_RECEIPT_v1 exists", "If any evidence or binding is missing, HOLD",
                      "comments by any other author are ignored", "Watchdog silence alone proves none of these",
                      "Any App-authored comment on #1593 edited within 30 h means HOLD"):
            self.assertIn(token, loop)


if __name__ == "__main__":
    unittest.main()

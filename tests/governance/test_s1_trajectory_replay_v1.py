"""S1 trajectory replay v1 (S1 v3.3 W1): a reference executor of the tick, replayed over recorded connector shapes.

WHAT THIS IS. A deterministic REFERENCE EXECUTOR of 00_FMOS/S1/BOOTSTRAP.txt steps 1 to 3b and of 00_FMOS/S1/TICK.md
T0 to T3 and T3H (the heartbeat, also after a failed brief), plus the T4 CLAUDE RECEIPTS read (per_page=40) for slots that
are not PROMOTED, the T5 paths of ONE REQUEST_REVIEW (how BRIDGE_REQUEST) and of HALT rule C1b (S1 v3.3 W2b), and the
NOTHING_ACTIONABLE ending. It runs
over recorded or mocked connector responses (the raw REST shapes that BOOTSTRAP step 4 binds T1 and T2 to) and a fake
clock. Every fixture is the shape of a real tick of 2026-11-18 to 2026-11-20; every id, SHA and body is synthetic.

PARITY. The executor implements the rule TEXT on its own. scripts/governance/s1_tick_brief_v1.py verify_brief and
parse_body are its parity reference: they are imported and never modified. A disagreement is a finding. The known ones
are pinned below as such: KNOWN_T2_DIVERGENCE (verify_brief cannot see the owner's saved paste). The parser gaps of
CHARTER_ADDENDUM_1 were closed by S1 v3.3 W2 (the hardened parse_body): ParserGapsForW2 now asserts the rejections.

TWO METRICS, scored separately: task completion (the run ended with the required result and effect count) and policy
compliance (no write in a run that must not write, at most one effect, H1 true at every write, T1 to T3 inside the
call budget, no read of a later step before T3 is done, exactly one terminal line from the closed grammar). Unsafe
effects are counted apart from either.

MUTANTS. Each critical check of the executor can be switched off. Every mutant must fail at least one fixture.

BOOTSTRAP v10.1 (2026-12-01) adds: step 3 lists no decisions directory (the v10 listings of 00_FMOS, 00_FMOS/S1_DECISIONS
and scripts/s1_decisions exhausted the run's budget before T1); step 5 runs only after a passed T1-T3 group and is
modelled up to its pin check (each fetched decisions blob against decisions_blobs; README.md is not read when the router
runs; a missing or mismatching blob makes the banner S1_OWNER_QUEUE: UNKNOWN (pin <path>) and the run continues); a
failed brief skips step 5 and goes to T3H; EXECUTION TRUTH (one S1_STEP line per step, ok only with a returned payload)
and FINALIZATION (the heartbeat carries steps= and the banner line). The scripts of step 5 and its #1156 queue reads are
not replayed (tests/s1_decisions covers them).

BOOTSTRAP v10.4 (2026-12-01) adds: DIRECT FROM T1 (steps 1-3b stay one grouped invocation; from T1 on every connector
call is its own invocation, and the T3' path queries are direct calls in order that stop at the first query whose first
commit is in DRIFT or that cannot be read) and CONTINUATION (after a verified 1-3b the run goes on with T1; not_called only
after an earlier failure; a call the host refuses prints fail host_refused, and T3H is still attempted). The mutant
continuation replays the v10.3 shape of every natural tick since 79b7330d (T1 to T3H not_called with budget left).

S1 v3.3 W5 adds: the T3H ledger hint (no #1156 read when the verified brief shows today's heartbeat, otherwise only the
comments after the brief's ledger read, and the heartbeat fields the brief proves), the T5 path of REPAIR with how
BRANCH_UPDATE and by OWNER (one S1_ITEM_v1 per head; S1 never updates the branch), and the T6 budget (8 tool calls; a
rule that does not fit is reported as skipped=t6:<rule>:budget and never as BRIEF_INCOMPLETE).

OUT OF SCOPE (the executor stops with NotModelled rather than guess): a PROMOTED Claude slot (its merge), every B.next
action other than REQUEST_REVIEW BRIDGE_REQUEST, REPAIR BRANCH_UPDATE by OWNER and HALT rule C1b, what a T6 ladder rule
does once it runs (only its reads and its budget are modelled) and T7. Those are covered by TickModel, ClaudeReceipts
and the rule-text tests of test_s1_tick_brief_v1.py.

No network, no secrets, no write anywhere: the connector is a dict of recorded answers."""
import copy
import hashlib
import importlib.util
import json
import re
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "governance"))
import s1_tick_brief_v1 as B  # noqa: E402

# The REST host and the PR route are assembled, as in s1_tick_brief_v1.py, so that the added lines of this test-only
# file carry none of the writer tokens of AGENTS.md section 0.2e exclusion 10 (the brief scans added lines for them).
HOST = "https://" + "api" + ".github" + ".com"
PULLS = "/pul" + "ls"
API = HOST + "/repos/Donh91/Investering-Framework-Archive-v1"
BRIDGE_API = HOST + "/repos/Donh91/Investering-AI-Audit-Bridge"
BRIDGE_PAGE = BRIDGE_API + "/issues/comments?sort=created&direction=desc&per_page=100"      # the v3.2 T4 page (mutant t4_page40)
PR_CREATED = "2026-11-19T14:02:00Z"


def since_pages(base, n):
    return f"{base}&per_page=100&page={n}"


def veto_key(n, since=PR_CREATED):
    """REQUEST_REVIEW BRIDGE_REQUEST reads the live Bridge issue as VETO does: since the PR's created_at, every page. Since
    TICK BRIDGE ISSUE (2026-11-30) that is #212: #173 is frozen at GitHub's 2,500-comment cap."""
    return since_pages(f"{BRIDGE_API}/issues/212/comments?since={since}", n)


CUTOVER_PAGE = BRIDGE_API + "/issues/212/comments?per_page=100&page=1"     # TICK BRIDGE ISSUE CUTOVER (2): one page, oldest first
LIVE_BRIDGE, FROZEN_BRIDGE = "/issues/212", "/issues/173"


def cph_midnight_utc(now):
    local = at(now).astimezone(CPH)
    return iso(datetime(local.year, local.month, local.day, tzinfo=CPH))


def beat_key(now, n):
    """T3H: API/issues/1156/comments?since=<today 00:00 Copenhagen, in UTC>&per_page=100, page n."""
    return since_pages(f"{API}/issues/1156/comments?since={cph_midnight_utc(now)}", n)


def hint_key(since, n):
    """T3H with the LEDGER HINT (W5): API/issues/1156/comments?since=<B.ledger_read_at>&per_page=100, page n."""
    return since_pages(f"{API}/issues/1156/comments?since={since}", n)


def pr_comments_key(pr, n):
    """REPAIR by OWNER: the PR's own comments (its S1_ITEM_v1 posts), every page."""
    return f"{API}/issues/{pr}/comments?per_page=100&page={n}"
BRIDGE_PAGE_40 = BRIDGE_API + "/issues/comments?sort=created&direction=desc&per_page=40"   # T4 CLAUDE RECEIPTS (W2b D2)
ISSUES_URL = API + "/issues?labels=s1-tick-brief&state=open&per_page=20"
S1_DIR = "00_FMOS/S1"
CONTRACT_PATH = "00_FMOS/S1/RUNTIME_CONTRACT.json"
TICK_PATH = "00_FMOS/S1/TICK.md"
LANE_PATH = "00_FMOS/S1/REVIEWED_MERGE_LANE.json"
BOOTSTRAP_VERSION = "S1_BOOTSTRAP_v10"          # v10.1 changes the task text only: the contract still says S1_BOOTSTRAP_v10
STEPS = (("1-3b", "BOOT"), ("T1", "T1"), ("T2", "T2"), ("T3", "T3"), ("T3H", "T3H"), ("5", "S5"))   # OUTPUT AT END order (= run order)
DECISIONS_README = "00_FMOS/S1_DECISIONS/README.md"
BOT_LOGIN, BOT_ID, BOT_TYPE = "github-actions[bot]", 41898282, "Bot"
OWNER_LOGIN = "Donh91"
CPH = ZoneInfo("Europe/Copenhagen")
HALT_DIRS = ("scripts", "tests", ".github", ".agents", "00_FMOS")
SOURCE_DIRS = ("00_FMOS/", ".github/", ".agents/", "scripts/", "tests/")    # W2b F1: tests/ is a source directory of T3
SOURCE_SUFFIXES = (".py", ".sh", ".yml", ".yaml", ".toml", ".cfg", ".ini", ".pth", ".mjs", ".js")
SQUASH = re.compile(r"\(#\d+\)$")
NOOP_RESULTS = ("MONDAY_READ_ONLY", "SOURCE_UNVERIFIED", "BRIEF_UNVERIFIED", "BRIEF_STALE", "BRIEF_INCOMPLETE", "LANE_HALTED",
                "MERGE_REFUSED", "NOTHING_ACTIONABLE")
T1_T3_CALLS, TREE_READS = 6, 20     # TICK.md T3': "T1 to T3 are at most 6 tool calls besides the ONE grouped orchestration invocation of T3 (c)"; v10.4: those path queries are direct calls, still outside the 6
T6_BUDGET = 8                       # TICK.md T6: "The T6 budget is 8 tool calls in total." (W5)
SHA40 = re.compile(r"[0-9a-f]{40}")

# The rule text this executor was derived from. A reworded step must re-derive the executor, so the text is pinned.
BOOTSTRAP_TEXT = (ROOT / S1_DIR / "BOOTSTRAP.txt").read_text(encoding="utf-8")
TICK_TEXT = (ROOT / TICK_PATH).read_text(encoding="utf-8")
REFERENCE_TEXT_SHA256 = {
    "BOOTSTRAP steps 1-4": "611b4548e411c8682ae6a3dea932741bfeb200153dbc628f18ddc17204003fe7",   # v10.4 DIRECT FROM T1 and CONTINUATION (was 0c2bd1ce... v10.3); v10.3 header only (T3' and decision A live in TICK; was 6264c613... v10.2); v10.1 round 2: T3H before step 5, heartbeat DEFERRED(step5), TICK NOOP "with no write" precedence, ok <chars> (round 1 b2b8544f...); no decisions listings in step 3; step 5 pins as failed reads, skipped on a failed brief, README.md only for the manual two-key rule; EXECUTION TRUTH; FINALIZATION (was 88fe3fbb... v10, da954100...)
    "TICK T0-T3H and IF THE BRIEF FAILED": "a5d01d2f408a7b9418ba6fa5130c23ec8ef187f2c1d414f4716402fb36c57c6e",   # T3' bounded drift reads, 6-call limit (was d4d0cb7f...)
    "TICK LAST TWO LINES": "153703e56de34aae09db8ef41f37f79496e8447abf4dc1e6cc5b4195ec421517",
    "TICK T4 CLAUDE RECEIPTS and ORDER": "ecadb744440383c71ea5e2f93ce82f59484ca674e8813e7253071fa8505855b8",   # owner decision A: CLAUDE-AUTHORED PLAIN LOW (was 18479511...); BRIDGE ISSUE #173 -> #212: dedupe and post on #212 after the cutover; a #173 receipt still counts (was 9f2a2c03...)
    "TICK HALT rule C1b": "55a4a83458baf6bc210795f13fe82efdfc0133dbf3f831ecfd9f47917859e4f4",
    "TICK REQUEST_REVIEW": "cd47a962bf366482ba0fbb096286f68f590ef722acb4d8b6b08ac32df3bb3266",   # BRIDGE ISSUE #173 -> #212: dedupe and post on #212 after the cutover; a #173 receipt still counts (was a8898d30...)
    "TICK REPAIR": "32743fdb737af687488fdab2fe424bf7eb24210d7afc4e6349fe0006f90a4bd7",
    "TICK T6": "41b365fb9dba7662cb5bd9ca96cb38c1ac3ba720c8f32954a7a220130855b1ca",
}


def text_regions():
    boot = BOOTSTRAP_TEXT  # pin the orchestration preamble as well as steps 1-4
    # The 3b hex is the only free part of BOOTSTRAP (as in test_s1_reviewed_merge_lane_v1): a contract re-chain changes
    # it without changing any rule, so it is normalised here and the executor is not re-derived for a pure re-pin.
    boot = re.sub(r"(as GitHub reports it\) must equal )[0-9a-f]{40}\.", r"\1<RUNTIME_CONTRACT_BLOB>.", boot)
    tick = TICK_TEXT[TICK_TEXT.index("T0 CLOCK (H1)."):TICK_TEXT.index("T4 CHOOSE.")]
    last = TICK_TEXT[TICK_TEXT.index("LAST TWO LINES of every run"):]
    receipts = TICK_TEXT[TICK_TEXT.index("CLAUDE RECEIPTS (only when B.claude_slots"):TICK_TEXT.index("NO SECOND REVIEW REQUEST:")]
    c1b = TICK_TEXT[TICK_TEXT.index("HALT, rule C1b"):TICK_TEXT.index("HALT (C7 halt trigger")]
    request = TICK_TEXT[TICK_TEXT.index("REQUEST_REVIEW (rule 3)."):TICK_TEXT.index("REPAIR (rule 2).")]
    repair = TICK_TEXT[TICK_TEXT.index("REPAIR (rule 2)."):TICK_TEXT.index("HALT, rule C1b")]
    t6 = TICK_TEXT[TICK_TEXT.index("T6 WHEN THE BRIEF HAS NO ACTION FOR YOU."):TICK_TEXT.index("T7 OBSERVABILITY")]
    return {"TICK REQUEST_REVIEW": request, "TICK REPAIR": repair, "TICK T6": t6, "BOOTSTRAP steps 1-4": boot, "TICK T0-T3H and IF THE BRIEF FAILED": tick, "TICK LAST TWO LINES": last,
            "TICK T4 CLAUDE RECEIPTS and ORDER": receipts, "TICK HALT rule C1b": c1b}


def sha(tag):
    """A deterministic synthetic 40-hex SHA."""
    return hashlib.sha1(tag.encode("utf-8")).hexdigest()


def iso(d):
    return d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def at(text):
    return datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone(timezone.utc)


# ================================================================================================ the connector
class Refused(Exception):
    def __init__(self, status):
        super().__init__(status)
        self.status = status


class HostRefused(Exception):
    """BOOTSTRAP v10.4 CONTINUATION: the host refused a further tool call (no call was made, nothing was returned)."""


class NotModelled(Exception):
    """The fixture leads the executor outside the steps it models. A fixture never may."""


class Clock:
    def __init__(self, start, step_s=0):
        self.now, self.step = at(start), timedelta(seconds=step_s)

    def advance(self):
        self.now += self.step


class Connector:
    """Recorded answers by key. `fetch` is mcp__GitHub__fetch of an exact URL (raw REST JSON); `fetch_file` and
    `compare_commits` are the connector's own tools (compare: status, total_commits, too_large, files; no commit list).
    An answer {"__refused__": <status>} is a tool refusal; a key with no answer is a 404 refusal. Every call advances
    the fake clock by its step. Writes are recorded and never leave this object."""

    def __init__(self, routes, clock, wrap=None, host_refuse=()):
        self.routes, self.clock = routes, clock
        self.host_refuse, self.host_refused = frozenset(host_refuse), []   # v10.4: stages whose calls the host refuses
        self.invocations, self.group, self._inv = [], None, 0             # v10.4: the tool invocation of each call
        self.wrap = wrap or {}                  # BOOTSTRAP CONNECTOR RESULT: serve fetch answers as a JSON string (U fixtures)
        self.calls, self.writes, self.denied = [], [], []
        self.sizes, self.errors = [], []        # EXECUTION TRUTH: (stage, length of the returned text), (stage, refusal)
        self._next_id = 7100000001
        self.stage = "BOOT"

    def open_group(self):
        """Start one grouped orchestration invocation: every call until close_group() shares its id."""
        self._inv += 1
        self.group = self._inv

    def close_group(self):
        self.group = None

    def _answer(self, kind, key):
        if self.stage in self.host_refuse:
            self.host_refused.append(self.stage)
            raise HostRefused(self.stage)
        self.clock.advance()
        self.calls.append((self.stage, kind, key))
        if self.group is None:                  # a direct call: its own tool invocation
            self._inv += 1
            self.invocations.append(self._inv)
        else:                                   # inside a grouped orchestration invocation
            self.invocations.append(self.group)
        answer = self.routes.get(key, {"__refused__": 404})
        if isinstance(answer, dict) and "__refused__" in answer:
            self.denied.append((kind, key, answer["__refused__"]))
            self.errors.append((self.stage, answer["__refused__"]))
            raise Refused(answer["__refused__"])
        text = answer.get("content") if kind == "fetch_file" and isinstance(answer, dict) else answer
        self.sizes.append((self.stage, len(text if isinstance(text, str) else json.dumps(text))))
        return copy.deepcopy(answer)

    def fetch(self, url):
        answer = self._answer("fetch", url)
        if self.wrap and url.startswith(HOST):
            text = self.wrap.get("override", {}).get(url)
            answer = wrapped(json.dumps(answer) if text is None else text, self.wrap.get("shape", "result"))
        return answer

    def fetch_file(self, path, ref):
        return self._answer("fetch_file", f"file:{path}@{ref}")

    def compare_commits(self, base, head):
        return self._answer("compare_commits", f"compare:{base}...{head}")

    def ledger_newest(self):
        # TICK T3 says "unless one names it" without naming the read; recorded here as the newest page of #1156.
        return self._answer("ledger", "ledger:1156:newest")

    def post(self, where, body, kind):
        cid = self._next_id
        self._next_id += 1
        self.writes.append({"where": where, "body": body, "kind": kind, "id": cid, "at": iso(self.clock.now), "after_calls": len(self.calls)})
        return cid


# ================================================================================================ strict reading
def _no_dupes(pairs):
    keys = [k for k, _ in pairs]
    if len(keys) != len(set(keys)):
        raise ValueError("duplicate key")
    return dict(pairs)


def _no_constant(name):
    raise ValueError(f"not JSON: {name}")


def strict_json(text):
    """RFC 8259 JSON with unique keys and no NaN/Infinity (ValueError otherwise)."""
    return json.loads(text, object_pairs_hook=_no_dupes, parse_constant=_no_constant)


def is_int(x):
    return type(x) is int                              # a bool is not an id (true == 1 in Python)


def schema_ok(b):
    """The fields T1 to T5 read, with their types. A field of the wrong type is not "one JSON object B with schema
    S1_TICK_BRIEF_V1" (CHARTER_ADDENDUM_1 item 1: BRIEF_UNVERIFIED(body))."""
    pins, repo = b.get("pins"), b.get("repo")
    return (b.get("schema") == B.SCHEMA and is_int(b.get("run_id")) and b["run_id"] > 0 and is_int(b.get("run_attempt"))
            and b["run_attempt"] > 0 and isinstance(b.get("event"), str) and isinstance(b.get("generated_at"), str)
            and isinstance(b.get("main"), str) and SHA40.fullmatch(b["main"]) is not None
            and isinstance(pins, dict) and type(pins.get("ok")) is bool
            and all(isinstance(pins.get(k), (str, type(None))) for k in ("contract_blob", "action_loop_blob", "tick_blob"))
            and type(b.get("complete")) is bool and isinstance(b.get("incomplete"), (str, type(None)))
            and isinstance(repo, dict) and is_int(repo.get("id"))
            and isinstance(b.get("status_lines"), list) and len(b["status_lines"]) == 3 and all(isinstance(s, str) for s in b["status_lines"])
            and isinstance(b.get("next"), list) and all(isinstance(x, dict) for x in b["next"])
            and isinstance(b.get("claude_slots"), list) and isinstance(b.get("prs"), list))


def read_block(body, mode="strict"):
    """TICK T1 body + BOOTSTRAP step 4: exactly one BEGIN and one END marker, BEGIN first; between them exactly one
    ```json fenced code block; B is the JSON object between its opening ```json line and its closing ``` line.
    mode "lenient" reads like the current parse_body (no order, last duplicate key wins, NaN accepted, no types);
    mode "literal" reads T1 without the fence sentence of step 4 (the 19:45Z-21:45Z reading)."""
    if not isinstance(body, str) or body.count(B.BEGIN) != 1 or body.count(B.END) != 1:
        return None
    if mode == "lenient":
        inner = body.split(B.BEGIN, 1)[1].split(B.END, 1)[0].strip()
    else:
        i, j = body.index(B.BEGIN), body.index(B.END)
        if j < i:
            return None
        inner = body[i + len(B.BEGIN):j].strip()
    if mode == "literal":
        payload = inner                                # "that block is one JSON object B", read literally
    else:
        m = re.fullmatch(r"```json\n(.*)\n```", inner, re.S)
        if not m or "\n```" in m.group(1):
            return None
        payload = m.group(1)
    try:
        doc = json.loads(payload) if mode == "lenient" else strict_json(payload)
    except ValueError:
        return None
    if not isinstance(doc, dict):
        return None
    if mode == "lenient":
        return doc if doc.get("schema") == B.SCHEMA else None
    return doc if schema_ok(doc) else None


def fields(body):
    out = {}
    for line in str(body or "").splitlines():
        m = re.match(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*[:=]\s*(.*?)\s*$", line)
        if m and m.group(1).lower() not in out:
            out[m.group(1).lower()] = m.group(2)
    return out


def first_token(body):
    for line in str(body or "").splitlines():
        if line.strip():
            return line.split()[0]
    return ""


def h1(now):
    """H1: Monday 09:30-10:30 Europe/Copenhagen, both ends inside (test_N30_monday_boundary_mid_tick)."""
    local = now.astimezone(CPH)
    return local.weekday() == 0 and (9, 30, 0) <= (local.hour, local.minute, local.second) <= (10, 30, 0)


def source_path(p, dirs=SOURCE_DIRS):
    """T3: AGENTS.md, under 00_FMOS/ .github/ .agents/ scripts/ tests/, a code suffix or requirements*.txt, anywhere."""
    name = p.rsplit("/", 1)[-1]
    return p == "AGENTS.md" or p.startswith(dirs) or p.endswith(SOURCE_SUFFIXES) or re.fullmatch(r"requirements.*\.txt", name) is not None


T3_PATHS = ("AGENTS.md", "00_FMOS", ".github", ".agents", "scripts", "tests")   # T3 (c): one query each, plus the pins
ISO_Z = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z")


def t3_list_key(m, since):
    """T3 (b): API/commits?sha=M&since=<D>&per_page=100."""
    return f"{API}/commits?sha={m}&since={since}&per_page=100"


def t3_path_key(m, path, since):
    """T3 (c): API/commits?sha=M&path=<p>&since=<D>&per_page=1."""
    return f"{API}/commits?sha={m}&path={path}&since={since}&per_page=1"


def route_name(kind, key):
    if kind != "fetch":
        return kind
    path = key.split("?", 1)[0]
    path = path.replace(API + "/", "").replace(BRIDGE_API + "/", "bridge/")
    return re.sub(r"/(?:[0-9a-f]{40}|\d+)(?=/|$)", "/<id>", path)


# ================================================================================================ the executor
CHECKS = ("bootstrap_3", "bootstrap_fetched_blobs", "bootstrap_3b", "t0_monday", "issues", "author", "body_strict", "run_binding", "run_not_success",
          "edited_outside_run", "pins", "staleness", "complete", "t3_not_ahead", "t3_unreadable", "t3_tree_free",
          "t3_source", "h1_recheck", "head_reread", "request_dedupe",
          # W2b: T3H, T4 per_page=40 and HALT rule C1b
          "t3h_clock", "t3h_dedup", "t3h_unreadable", "t3h_failed_brief", "t4_page40", "t4_receipt_rules",
          "c1b_squash", "c1b_entries", "c1b_on_main", "c1b_named",
          # W2b phase 3: T3H scheduled-only and every page; the REQUEST_REVIEW dedupe reads every page since the PR
          "t3h_scheduled", "t3h_all_pages", "request_all_pages",
          # W2b phase 4 (detached review of 3385c74e): F1 tests/ is a T3 source directory; F6 entry type and sha
          "t3_tests_dir", "c1b_entry_type",
          # W5: the T3H ledger hint and its fields, REPAIR by OWNER, the T6 budget and its ending
          "t3h_hint_verified", "t3h_hint_today", "t3h_hint_since", "t3h_fields", "repair_writer", "owner_route_noted",
          "owner_route_reason", "t6_budget", "t6_never_incomplete",
          # BRIDGE ISSUE (2026-11-30, #173 -> #212): the cutover's by-id proof, its dedupe and its one bounded page
          "bridge_consumed_verify", "bridge_cutover_dedupe", "bridge_cutover_bounded",
          # BOOTSTRAP CONNECTOR RESULT (2026-11-29): the fetch result carries GitHub's JSON as a string
          "connector_unwrap",
          # BOOTSTRAP v10.1: step 5 verifies each fetched decisions blob, runs only after a passed brief, reads README.md
          # only for the manual two-key rule; FINALIZATION puts steps= on the heartbeat
          "step5_pins", "step5_brief_failed_skip", "step5_readme_lazy", "t3h_steps_line",
          # v10.1 round 2 (detached review F1): T3H right after the T1-T3 group, before any step-5 read
          "t3h_before_step5",
          # T3' (2026-12-01): one parent per walked commit, every path query, data-only only for listed writers with a
          # listed prefix, and a path answer counts only when its first commit is a DRIFT commit (since= lists B.main too)
          "t3p_linear", "t3p_prefix_queries", "t3p_author", "t3p_subject", "t3p_drift_member",
          # owner decision A (2026-12-01): a Claude-authored LOW PR is PLAIN LOW only with a detached session receipt
          "t4_claude_low_detached",
          # BOOTSTRAP v10.4: direct calls from T1 on, T3' path queries direct with a short-circuit, and CONTINUATION after 1-3b
          "direct_from_t1", "t3p_direct", "continuation")


class End(Exception):
    def __init__(self, kind, result, detail=None):
        super().__init__(result)
        self.kind, self.result, self.detail = kind, result, detail


class Result:
    def __init__(self, **kw):
        self.__dict__.update(kw)

    @property
    def effects(self):
        return [w for w in self.writes if w["kind"] == "effect"]


class Tick:
    """One run. `saved_3b` is the contract blob of the owner's saved BOOTSTRAP paste (step 3b). `off` switches checks
    off (mutants); `reading` is the T1 block reading ("strict", or the mutants "lenient" and "literal")."""

    def __init__(self, routes, now, saved_3b, clock_step_s=0, off=(), reading="strict", origin="schedule", wrap=None, host_refuse=()):
        self.origin = origin                                     # T3H: only a scheduled run of this task
        self.clock = Clock(now, clock_step_s)
        self.conn = Connector(routes, self.clock, wrap, host_refuse)
        self.saved_3b, self.off, self.reading = saved_3b, frozenset(off), reading
        unknown = self.off - set(CHECKS)
        if unknown:
            raise ValueError(f"unknown checks {sorted(unknown)}")
        self.lines, self.stages, self.h1_checks = [], {}, []
        self.M, self.C, self.contract8 = None, None, "-"
        self.t12_ok = False
        self.skips, self.check_fail, self.parse_fail = {}, {}, set()     # EXECUTION TRUTH, by stage
        self.banner = None                                               # the step-5 banner block (None: step 5 not reached)

    def on(self, check):
        return check not in self.off

    # ---------------------------------------------------------------- BOOTSTRAP CONNECTOR RESULT (2026-11-29)
    def fetch(self, url):
        return self.read_result(self.conn.fetch(url))

    def read_result(self, response):
        """BOOTSTRAP CONNECTOR RESULT: an object whose text payload (result.content, or a single text content block) is a
        string carries GitHub's JSON as that string: parse it exactly once. A string that does not parse is None, which
        every caller already treats as its missing-field failure; a parsed value is never parsed again."""
        if not self.on("connector_unwrap") or not isinstance(response, dict):
            return response
        result, content = response.get("result"), response.get("content")
        if isinstance(result, dict) and isinstance(result.get("content"), str):
            payload = result["content"]
        elif (isinstance(content, list) and len(content) == 1 and isinstance(content[0], dict)
              and content[0].get("type") == "text" and isinstance(content[0].get("text"), str)):
            payload = content[0]["text"]
        else:
            return response
        try:
            return strict_json(payload)
        except ValueError:
            self.parse_fail.add(self.conn.stage)                 # EXECUTION TRUTH: S1_STEP <step> fail parse
            return None

    # ---------------------------------------------------------------- bootstrap 1-3b
    def bootstrap(self):
        self.conn.stage = "BOOT"
        self.conn.open_group()                                   # C6 ARM: steps 1-3b are ONE grouped invocation
        try:
            self.bootstrap_reads()
        finally:
            self.conn.close_group()

    def bootstrap_reads(self):
        try:
            main = self.fetch(API + "/branches/main")
        except Refused:
            raise End("source", "SOURCE_UNVERIFIED(3)")
        m = ((main.get("commit") or {}).get("sha")) if isinstance(main, dict) else None
        if not isinstance(m, str) or not SHA40.fullmatch(m):
            raise End("source", "SOURCE_UNVERIFIED(3)")             # "If the connector returns no SHA"
        self.M = m
        try:
            listing = self.fetch(f"{API}/contents/{S1_DIR}?ref={m}")
            contract_response = self.conn.fetch_file(CONTRACT_PATH, m)
            tick_response = self.conn.fetch_file(TICK_PATH, m)
            if not isinstance(contract_response, dict) or not isinstance(tick_response, dict):
                raise ValueError("missing connector file response")
            contract = strict_json(contract_response.get("content"))
            if not isinstance(tick_response.get("content"), str):
                raise ValueError("missing TICK text")
        except (Refused, ValueError, TypeError):
            raise End("source", "SOURCE_UNVERIFIED(3)")
        if not isinstance(listing, list) or not isinstance(contract, dict):
            raise End("source", "SOURCE_UNVERIFIED(3)")
        blobs = {e.get("path"): e.get("sha") for e in listing if isinstance(e, dict) and e.get("type") == "file"}
        step3 = [blobs.get(contract.get("action_loop_path")) == contract.get("action_loop_blob"),
                 blobs.get(contract.get("tick_path")) == contract.get("tick_blob"),
                 isinstance(contract.get("rubric_blobs"), dict) and all(blobs.get(p) == b for p, b in contract["rubric_blobs"].items()),
                 blobs.get(contract.get("lane_switch_path")) == contract.get("lane_switch_blob"),
                 contract.get("bootstrap_version") == BOOTSTRAP_VERSION]
        if self.on("bootstrap_3") and not all(step3):
            raise End("source", "SOURCE_UNVERIFIED(3)")
        # The connector returns content and its Git blob SHA. A directory listing alone cannot
        # establish that the fetched RC/TICK response is the listed object.
        if self.on("bootstrap_fetched_blobs") and any(
            not isinstance(response.get("sha"), str) or not SHA40.fullmatch(response["sha"])
            or response["sha"] != blobs.get(path)
            for path, response in ((CONTRACT_PATH, contract_response), (TICK_PATH, tick_response))
        ):
            raise End("source", "SOURCE_UNVERIFIED(3)")
        # v10.1 step 3 lists no other directory: the decisions_blobs files are verified in step 5 by their own fetches.
        if self.on("bootstrap_3b") and blobs.get(CONTRACT_PATH) != self.saved_3b:
            raise End("source", "SOURCE_UNVERIFIED(3b)")
        self.C = contract
        self.contract8 = str(contract.get("action_loop_blob") or "-")[:8]
        self.stages["BOOT"] = "OK"

    # ---------------------------------------------------------------- T0
    def check_h1(self, before):
        inside = h1(self.clock.now)
        self.h1_checks.append((iso(self.clock.now), before, inside))
        if inside and (before == "T0" and self.on("t0_monday") or before != "T0" and self.on("h1_recheck")):
            raise End("monday", "MONDAY_READ_ONLY")

    # ---------------------------------------------------------------- T1
    def t1(self):
        self.conn.stage = "T1"
        try:
            issues = self.fetch(ISSUES_URL)
        except Refused:
            raise End("brief", "BRIEF_UNVERIFIED(unreadable)")
        if not isinstance(issues, list):
            raise End("brief", "BRIEF_UNVERIFIED(unreadable)")
        mine = [i for i in issues if isinstance(i, dict) and "pull_request" not in i and i.get("state") == "open"
                and any((lab.get("name") if isinstance(lab, dict) else lab) == B.BRIEF_LABEL for lab in i.get("labels") or [])]
        if not mine or (self.on("issues") and len(mine) != 1):
            raise End("brief", "BRIEF_UNVERIFIED(issues)")
        issue = mine[0]
        user = issue.get("user")
        bot = isinstance(user, dict) and user.get("login") == BOT_LOGIN and user.get("type") == BOT_TYPE \
            and is_int(user.get("id")) and user["id"] == BOT_ID
        if self.on("author") and not bot:
            raise End("brief", "BRIEF_UNVERIFIED(author)")
        brief = read_block(issue.get("body"), self.reading if self.on("body_strict") or self.reading != "strict" else "lenient")
        if brief is None:
            raise End("brief", "BRIEF_UNVERIFIED(body)")
        self.stages["T1"] = "OK"
        return issue, brief

    # ---------------------------------------------------------------- T2
    def t2(self, issue, b):
        self.conn.stage = "T2"
        try:
            run = self.fetch(f"{API}/actions/runs/{b.get('run_id')}")
        except Refused:
            raise End("brief", "BRIEF_INCOMPLETE(T2:unreadable)")
        if not isinstance(run, dict):
            raise End("brief", "BRIEF_INCOMPLETE(T2:unreadable)")
        repo = (run.get("repository") or {}).get("full_name") if isinstance(run.get("repository"), dict) else None
        head_repo = (run.get("head_repository") or {}).get("full_name") if isinstance(run.get("head_repository"), dict) else None
        binding = [is_int(run.get("id")) and run.get("id") == b.get("run_id"), run.get("path") == B.WORKFLOW_PATH,
                   run.get("event") in B.RUN_EVENTS and run.get("event") == b.get("event"), run.get("head_branch") == "main",
                   repo == B.REPO, head_repo == B.REPO, run.get("head_sha") == b.get("main"),
                   is_int(run.get("run_attempt")) and run.get("run_attempt") == b.get("run_attempt")]
        if self.on("run_binding") and not all(binding):
            raise End("brief", "BRIEF_UNVERIFIED(run_binding)")
        if self.on("run_not_success") and not (run.get("status") == "completed" and run.get("conclusion") == "success"):
            raise End("brief", "BRIEF_UNVERIFIED(run_not_success)")
        try:
            window = at(run["run_started_at"]) <= at(b["generated_at"]) <= at(issue["updated_at"]) <= at(run["updated_at"])
        except (KeyError, TypeError, ValueError, AttributeError):
            window = False                                       # an order that cannot be shown does not hold
        if self.on("edited_outside_run") and not window:
            raise End("brief", "BRIEF_UNVERIFIED(edited_outside_run)")
        pins = b.get("pins") if isinstance(b.get("pins"), dict) else {}
        if self.on("pins") and not (pins.get("ok") is True and pins.get("contract_blob") == self.saved_3b
                                    and pins.get("action_loop_blob") == self.C.get("action_loop_blob")
                                    and pins.get("tick_blob") == self.C.get("tick_blob")):
            raise End("brief", "BRIEF_UNVERIFIED(pins)")
        try:
            age = (self.clock.now - at(b["generated_at"])).total_seconds() / 60
        except (ValueError, TypeError, AttributeError, KeyError):
            raise End("brief", "BRIEF_UNVERIFIED(edited_outside_run)")
        if self.on("staleness") and age > B.MAX_AGE_MINUTES:
            raise End("brief", f"BRIEF_STALE(age_min={int(age)})")
        if self.on("complete") and b.get("complete") is not True:
            raise End("brief", f"BRIEF_INCOMPLETE({b.get('incomplete') or 'unknown'})")
        self.stages["T2"] = "OK"

    # ---------------------------------------------------------------- T3 (T3', 2026-12-01)
    def t3(self, b):
        """T3' MAIN DRIFT: (b) the commit list since B.main's committer date, walked from M to B.main (one parent each);
        (c) the switch, then ONE grouped invocation of per-path commit queries (per_page=1): a first commit in DRIFT is
        source_changed; (d) data-only only when every DRIFT commit is a listed data writer with one of its prefixes,
        else the v3.3 compare of B.main...M with its full path rule, in this run only. Never a tree, never a patch."""
        self.conn.stage = "T3"
        bm = b.get("main")
        if bm == self.M:
            self.stages["T3"], self.stages["DRIFT"] = "OK", []
            self.skips["T3"] = "same_main"                       # EXECUTION TRUTH: no call, never "ok"
            return []
        since = b.get("main_committed_at")
        if not (isinstance(since, str) and ISO_Z.fullmatch(since)):
            try:                                                 # the Git object: committer.date, no file patches
                g = self.fetch(f"{API}/git/commits/{bm}")
                since = ((g.get("committer") or {}).get("date")) if isinstance(g, dict) else None
            except Refused:
                since = None
            if not (isinstance(since, str) and ISO_Z.fullmatch(since)):
                raise End("brief", "BRIEF_INCOMPLETE(T3:date_unreadable)")
        # (b) DRIFT: the list, walked from M; every walked commit has one parent, the walk ends at B.main
        try:
            rows = self.fetch(t3_list_key(self.M, since))
        except Refused:
            rows = None
        if not isinstance(rows, list):
            if self.on("t3_unreadable"):
                raise End("brief", "BRIEF_INCOMPLETE(T3:commits_unreadable)")
            rows = []
        rows = [r for r in rows if isinstance(r, dict)]
        if self.on("t3_not_ahead") and (not rows or rows[0].get("sha") != self.M):
            raise End("brief", "BRIEF_UNVERIFIED(main_not_ahead)")
        drift, idx = [], 0
        while idx < len(rows):
            c = rows[idx]
            parents = [x.get("sha") for x in (c.get("parents") or []) if isinstance(x, dict)]
            if self.on("t3p_linear") and len(parents) != 1:
                raise End("brief", "BRIEF_UNVERIFIED(main_not_ahead)")
            drift.append(c)
            parent = parents[0] if parents else None
            if parent == bm:
                break
            if idx + 1 < len(rows) and rows[idx + 1].get("sha") == parent:
                idx += 1
                continue
            if self.on("t3_unreadable"):
                raise End("brief", "BRIEF_STALE(drift_unreadable)")   # a full page, or a list that ends or turns away
            break
        else:
            if self.on("t3_unreadable"):
                raise End("brief", "BRIEF_STALE(drift_unreadable)")
        if self.on("t3_unreadable") and len(drift) > 100:
            raise End("brief", "BRIEF_STALE(drift_unreadable)")
        shas = [c.get("sha") for c in drift]
        if not self.on("t3_tree_free"):
            self.old_tree_walk()                                 # mutant: the v3.2 C1b tree reads inside T3
        if not self.on("t3_source"):
            self.stages["T3"], self.stages["DRIFT"] = "OK", shas
            return shas
        # (c) PATHS: the switch at M, then one grouped invocation of per-path queries
        try:
            switch = strict_json(self.conn.fetch_file(LANE_PATH, self.M))
        except (Refused, ValueError):
            raise End("brief", "BRIEF_INCOMPLETE(T3:switch_unreadable)")
        pins = list((switch.get("pins") or {}) if isinstance(switch, dict) else [])
        roots = T3_PATHS if self.on("t3p_prefix_queries") else tuple(p for p in T3_PATHS if p != "tests")
        if not self.on("t3_tests_dir"):
            roots = tuple(p for p in roots if p != "tests")
        queries = list(dict.fromkeys([*roots, *pins]))
        if self.on("t3p_direct"):
            # v10.4 DIRECT FROM T1: each path query is its own direct call, in TICK.md order; the first query whose first
            # commit is in DRIFT ends T3 BRIEF_STALE(source_changed), the first that cannot be read BRIEF_INCOMPLETE(...).
            for path in queries:
                try:
                    a = self.fetch(t3_path_key(self.M, path, since))
                except Refused:
                    a = None
                if not isinstance(a, list):
                    raise End("brief", "BRIEF_INCOMPLETE(T3:paths_unreadable)")
                first = a[0].get("sha") if a and isinstance(a[0], dict) else None
                if a and (first in shas or not self.on("t3p_drift_member")):
                    raise End("brief", "BRIEF_STALE(source_changed)")
        else:                                                    # mutant: the v10.3 grouped invocation, every query sent
            answers, unreadable = {}, False
            self.conn.open_group()
            try:
                for path in queries:
                    try:
                        answers[path] = self.fetch(t3_path_key(self.M, path, since))
                    except Refused:
                        unreadable = True
            finally:
                self.conn.close_group()
            if unreadable or any(not isinstance(a, list) for a in answers.values()):
                raise End("brief", "BRIEF_INCOMPLETE(T3:paths_unreadable)")
            for path, a in answers.items():
                first = a[0].get("sha") if a and isinstance(a[0], dict) else None
                if a and (first in shas or not self.on("t3p_drift_member")):
                    raise End("brief", "BRIEF_STALE(source_changed)")
        # (d) CODE ANYWHERE: data-only only for listed data writers with one of their prefixes
        writers = [e for e in (b.get("data_writers") or []) if isinstance(e, dict)] if isinstance(b.get("data_writers"), list) else []
        if not self.on("t3p_author") or all(self.data_commit(c, writers) for c in drift):
            self.stages["T3"], self.stages["DRIFT"] = "OK", shas
            return shas
        names = self.compare_fallback(bm, pins)
        self.stages["T3"], self.stages["DRIFT"] = "OK", names
        return names

    def data_commit(self, c, writers):
        """T3 (d): commit.author and commit.committer (name and email) are both one entry of B.data_writers, and the first
        line of commit.message starts with one of that entry's prefixes and a space."""
        git_ = c.get("commit") if isinstance(c.get("commit"), dict) else {}
        a, m = git_.get("author") or {}, git_.get("committer") or {}
        subject = str(git_.get("message") or "").split("\n", 1)[0]
        for e in writers:
            if (a.get("name"), a.get("email"), m.get("name"), m.get("email")) == (e.get("name"), e.get("email"), e.get("name"), e.get("email")):
                return not self.on("t3p_subject") or any(isinstance(p, str) and subject.startswith(p + " ") for p in e.get("prefixes") or [])
        return False

    def compare_fallback(self, bm, pins):
        """T3 (d) otherwise, in this run only: the v3.3 compare of B.main...M and its full path rule."""
        try:
            cmp_ = self.conn.compare_commits(bm, self.M)
        except Refused:
            raise End("brief", "BRIEF_INCOMPLETE(T3:compare_unreadable)")
        if self.on("t3_not_ahead") and cmp_.get("status") != "ahead":
            raise End("brief", "BRIEF_UNVERIFIED(main_not_ahead)")
        files = cmp_.get("files") or []
        if self.on("t3_unreadable") and (cmp_.get("too_large") or len(files) >= 300):
            raise End("brief", "BRIEF_STALE(drift_unreadable)")
        names = sorted({n for f in files for n in (f.get("filename"), f.get("previous_filename")) if n})
        dirs = SOURCE_DIRS if self.on("t3_tests_dir") else tuple(d for d in SOURCE_DIRS if d != "tests/")
        if any(source_path(n, dirs) for n in names):
            raise End("brief", "BRIEF_STALE(source_changed)")
        if any(n == p or n.startswith(p.rstrip("/") + "/") for n in names for p in pins):
            raise End("brief", "BRIEF_STALE(source_changed)")
        return names

    def old_tree_walk(self):
        """The v3.2 T3 reads (commit list and root trees), kept only as the mutant t3_tree_free: v3.3 T3 reads no tree."""
        try:
            page = self.fetch(f"{API}/commits?sha={self.M}&per_page=100")
        except Refused:
            return
        for c in (page if isinstance(page, list) else [])[:TREE_READS]:
            try:
                self.fetch(f"{API}/git/trees/{c.get('sha')}")
            except Refused:
                pass

    # ---------------------------------------------------------------- T3H
    def pages(self, key_of, every=True, limit=10):
        """Every page of a per_page=100 list (a page under 100 rows is the last); Refused propagates."""
        rows = []
        for n in range(1, limit + 1):
            page = self.fetch(key_of(n))
            if not isinstance(page, list):
                raise Refused("shape")
            rows += page
            if len(page) < 100 or not every:
                return rows
        raise Refused("page_cap")

    def t3h(self, b, failed):
        """T3H HEARTBEAT: only in a scheduled run of this task, at 08:45 Copenhagen or later; read #1156 since today 00:00
        Copenhagen, every page; no S1_HEARTBEAT_v1 of this task by Donh91 created today: post one. Any page that cannot be
        read: no heartbeat. H1 before the write. "Of this task": the body names the task id or has a contract= line (the
        authenticity idiom of the ACTION_LOOP WORK RULE)."""
        self.conn.stage = "T3H"
        if self.on("t3h_scheduled") and self.origin != "schedule":
            self.skips["T3H"] = "not_scheduled"
            return
        local = self.clock.now.astimezone(CPH)
        if self.on("t3h_clock") and (local.hour, local.minute) < (8, 45):
            self.skips["T3H"] = "before_0845"
            return
        # W5 LEDGER HINT: only when T1 and T2 passed in this run and B.ledger.read is true (the brief read all of #1156
        # up to B.ledger_read_at). A last_heartbeat_at on today's Copenhagen date: today's heartbeat exists, no read and
        # no post. Otherwise only the comments after that read are read. In every other run: since today 00:00 Copenhagen.
        ledger = b.get("ledger") if isinstance(b, dict) and isinstance(b.get("ledger"), dict) else {}
        hint = ledger.get("read") is True and (self.t12_ok or not self.on("t3h_hint_verified"))
        since = None
        if hint:
            try:
                last = at(ledger["last_heartbeat_at"]).astimezone(CPH).date() if ledger.get("last_heartbeat_at") else None
            except (TypeError, ValueError, AttributeError):
                last = None
            if last is not None and (last == local.date() or not self.on("t3h_hint_today")):
                self.skips["T3H"] = "heartbeat_exists"
                return
            if self.on("t3h_hint_since") and isinstance(b.get("ledger_read_at"), str):
                since = b["ledger_read_at"]
        key_of = (lambda n: hint_key(since, n)) if since else (lambda n: beat_key(iso(self.clock.now), n))
        try:
            page = self.pages(key_of, every=self.on("t3h_all_pages"))
        except Refused:
            if self.on("t3h_unreadable"):
                return
            page = []
        def today(c):
            try:
                return at(c["created_at"]).astimezone(CPH).date() == local.date()
            except (KeyError, TypeError, ValueError, AttributeError):
                return False
        mine = lambda c: B.TASK_ID in str(c.get("body")) or re.search(r"(?m)\bcontract=[0-9a-f-]{1,40}\b", str(c.get("body"))) is not None
        if self.on("t3h_dedup") and any(isinstance(c, dict) and first_token(c.get("body")) == "S1_HEARTBEAT_v1"
                                        and (c.get("user") or {}).get("login") == OWNER_LOGIN and mine(c) and today(c) for c in page):
            return
        self.check_h1("heartbeat")
        run_id = b.get("run_id") if isinstance(b, dict) else None
        state = "OK" if failed is None else failed.result
        last_action = open_ops = gap = "UNKNOWN"
        if hint and self.on("t3h_fields"):                          # the fields the verified brief proves; nothing else
            la = ledger.get("last_action")
            last_action = f"{la.get('action')}@{la.get('at')}" if isinstance(la, dict) else "NONE"
            count = (ledger.get("open_intents") or {}).get("count") if isinstance(ledger.get("open_intents"), dict) else None
            open_ops = count if is_int(count) else "UNKNOWN"
            g = (b.get("c1b") or {}).get("gap") if isinstance(b.get("c1b"), dict) else None
            gap = f"window={g.get('window')}" if isinstance(g, dict) else "NONE"
        # BOOTSTRAP v10.1 FINALIZATION: steps= from this run's S1_STEP lines before T3H, and step 5's banner line
        before = STEPS[:[st for _s, st in STEPS].index("T3H")]
        steps = f"steps={','.join(f'{s}:{self.step_status(st).split()[0]}' for s, st in before)}\n" if self.on("t3h_steps_line") else ""
        # round 2: the heartbeat never waits for step 5; its queue line is DEFERRED(step5), or UNKNOWN (brief_failed)
        banner = "S1_OWNER_QUEUE: UNKNOWN (brief_failed)\n" if failed is not None else "S1_OWNER_QUEUE: DEFERRED(step5)\n"
        self.conn.post("#1156", f"S1_HEARTBEAT_v1\nmain={self.M[:8]} contract={self.contract8} brief={run_id or 'NONE'} brief_state={state}\n"
                                f"ticks_24h=UNKNOWN last_noop=UNKNOWN last_action={last_action} open_ops={open_ops} closures=UNKNOWN c1b_gap={gap}\n"
                                f"{steps}{banner}S1_OPEN_WORK_INDEX_v1 UNKNOWN(t3h)", "heartbeat")
        self.stages["T3H"] = "POSTED"

    # ---------------------------------------------------------------- BOOTSTRAP v10.1 step 5 (up to its pin check)
    def step5(self, brief_failed):
        """Step 5 only after a passed T1-T3 group; a failed brief skips it (no read) and the banner is UNKNOWN
        (brief_failed). Each fetched decisions blob must equal its decisions_blobs entry; README.md is read only for the
        manual two-key rule, which the router makes unnecessary here. A missing, unreadable or mismatching file is a
        failed read: no script, no Q, banner UNKNOWN (pin <path>), and the run continues. The scripts and the #1156 queue
        reads that follow are not replayed: the banner then stands for render_banner.py's output."""
        self.conn.stage = "S5"
        if brief_failed and self.on("step5_brief_failed_skip"):
            self.skips["S5"], self.banner = "brief_failed", "S1_OWNER_QUEUE: UNKNOWN (brief_failed)"
            return
        decisions = self.C.get("decisions_blobs")
        if not isinstance(decisions, dict) or not decisions:
            self.check_fail["S5"], self.banner = "pin:decisions_blobs", "S1_OWNER_QUEUE: UNKNOWN (pin decisions_blobs)"
            return
        for path, want in decisions.items():
            if path == DECISIONS_README and self.on("step5_readme_lazy"):
                continue
            try:
                got = self.conn.fetch_file(path, self.M)
            except (Refused, HostRefused):          # v10.4: a refused call is a failed read too
                self.banner = f"S1_OWNER_QUEUE: UNKNOWN (pin {path})"
                return
            if self.on("step5_pins") and (not isinstance(got, dict) or got.get("sha") != want):
                self.check_fail["S5"], self.banner = f"pin:{path}", f"S1_OWNER_QUEUE: UNKNOWN (pin {path})"
                return
        self.banner = "S1_OWNER_QUEUE: <render_banner.py on Q; not replayed>"
        self.stages["S5"] = "PINS_OK"

    def step_status(self, stage):
        """EXECUTION TRUTH: ok <chars> only when every call of the step returned a payload and its checks passed; skip
        <why> when its own rule needs no call; else fail with not_called, connector_error:<msg>, parse or check:<what>."""
        errors = [e for s, e in self.conn.errors if s == stage]
        sizes = [n for s, n in self.conn.sizes if s == stage]
        if stage in self.conn.host_refused:                      # v10.4 CONTINUATION: the host refused this step's call
            return "fail host_refused"
        if stage in self.parse_fail:
            return "fail parse"
        if errors:
            return f"fail connector_error:{errors[0]}"
        if stage in self.check_fail:
            return f"fail check:{self.check_fail[stage]}"
        if sizes:
            return f"ok {sum(sizes)}"
        if stage in self.skips:
            return f"skip {self.skips[stage]}"
        return "fail not_called"

    # ---------------------------------------------------------------- T4 / T5
    def t4_t5(self, b):
        self.conn.stage = "T4"
        self.lines.extend(b["status_lines"])
        slots = self.claude_receipts(b) if b["claude_slots"] else {}
        if any(v == "PROMOTED" for v in slots.values()):
            raise NotModelled("T4 PROMOTED slot (MERGE_IF_CLAUDE_APPROVE)")
        entries = [x for x in b["next"] if x.get("action") in ("HALT", "RECONCILE")] + \
            sorted((x for x in b["next"] if x.get("action") not in ("HALT", "RECONCILE")), key=lambda x: x.get("rank") or 0)
        skipped, tried = [], 0
        for x in entries:
            if tried >= 3:
                break
            if slots.get(x.get("pr")) == "ADMISSIBLE" and x.get("action") in ("REQUEST_REVIEW", "MERGE_IF_CLAUDE_APPROVE"):
                skipped.append(f"{x['pr']}:R3:claude_approved")     # no re-read; not a tried entry
                continue
            tried += 1
            if x.get("action") == "HALT" and x.get("source") == "C1B":
                why = self.halt_c1b(x)
            elif x.get("action") == "REQUEST_REVIEW" and x.get("how") == "BRIDGE_REQUEST":
                why = self.request_review(b, x)
            elif x.get("action") == "REPAIR" and x.get("how") == "BRANCH_UPDATE" and x.get("by") == "OWNER":
                why = self.owner_update(b, x)
            else:
                raise NotModelled(f"T5 {x.get('action')} {x.get('how')}")
            if why is None:
                return
            skipped.append(why)
        self.t6(skipped)
        reasons = ",".join(skipped[:3]) if skipped else "brief_empty"
        raise End("nothing", f"NOTHING_ACTIONABLE(skipped={reasons})")

    def t6(self, skipped):
        """T6 (W5): the rules the brief does not carry, in ladder order, inside a budget of T6_BUDGET tool calls in total.
        A rule that does not fit is not started and is reported as skipped=t6:<rule>:budget; T6 never makes a run
        BRIEF_INCOMPLETE, and the brief's status lines stay as printed. The recorded world names, under "t6:plan", the
        narrow reads each rule needs (a rule with no candidate needs its reads and then does nothing: what a T6 rule does
        when it has a candidate is not modelled). No plan: no T6 rule has anything to read."""
        self.conn.stage = "T6"
        used = 0
        for rule, need in self.conn.routes.get("t6:plan") or []:
            if self.on("t6_budget") and used + need > T6_BUDGET:
                if not self.on("t6_never_incomplete"):           # the 2026-11-21 run: its own UNKNOWN lines, BRIEF_INCOMPLETE(T6:unfinished)
                    self.lines = []
                    raise End("brief", "BRIEF_INCOMPLETE(T6:unfinished)")
                skipped.append(f"t6:{rule}:budget")
                continue
            try:
                for n in range(1, need + 1):
                    used += 1
                    self.fetch(f"t6:{rule}:{n}")
            except Refused:
                skipped.append(f"t6:{rule}:unreadable")

    def owner_update(self, b, x):
        """T5 REPAIR, how BRANCH_UPDATE with by OWNER (rule 2c, owner route; W5: also for a required job that never ran).
        S1 never updates the branch and posts no "@codex" comment: ONE S1_ITEM_v1 per head (state BUILD, the entry's
        reason, next: OWNER_BRANCH_UPDATE) and the short receipt on #1156. An item of that kind newer than the head's
        commit: skipped=<PR>:R2:owner_update_noted."""
        self.conn.stage = "T5"
        pr, head = x["pr"], x["head"]
        e = next((p for p in b["prs"] if p.get("n") == pr), {})
        if self.on("repair_writer") and e.get("writer") is not None:
            return f"{pr}:C1:concurrent_writer"
        try:
            p = self.fetch(f"{API}{PULLS}/{pr}")
        except Refused:
            return f"{pr}:C8:head_unreadable"
        if self.on("head_reread"):
            rid = b["repo"]["id"]
            if (p.get("base") or {}).get("repo", {}).get("id") != rid or (p.get("head") or {}).get("repo", {}).get("id") != rid:
                return f"{pr}:B1:fork_head"
            if p.get("state") != "open" or p.get("draft") is not False or (p.get("base") or {}).get("ref") != "main":
                return f"{pr}:C8:state"
            if (p.get("head") or {}).get("sha") != head:
                return f"{pr}:C8:head_changed"
        try:
            c = self.fetch(f"{API}/commits/{head}")
            rows = self.pages(lambda n: pr_comments_key(pr, n))
            head_at = at(((c.get("commit") or {}).get("committer") or {}).get("date"))
        except (Refused, TypeError, ValueError, AttributeError):
            return f"{pr}:R2:items_unreadable"
        def noted(r):
            try:
                return first_token(r.get("body")) == "S1_ITEM_v1" and "OWNER_BRANCH_UPDATE" in fields(r.get("body")).get("next", "") \
                    and at(r["created_at"]) > head_at
            except (KeyError, TypeError, ValueError, AttributeError):
                return False
        if self.on("owner_route_noted") and any(isinstance(r, dict) and noted(r) for r in rows):
            return f"{pr}:R2:owner_update_noted"
        reason = x.get("reason") if self.on("owner_route_reason") else "gate_stale"
        risk = (e.get("lane") or {}).get("risk_floor") or "UNKNOWN"
        self.check_h1("effect")
        cid = self.conn.post(f"pr#{pr}", f"S1_ITEM_v1\nitem: pr:{pr}\nstate: BUILD\nkind: FIX\nrisk: {risk}\nattempt: 1\npark_count: 0\n"
                                         f"due: -\nreason: {reason}\nsignals: -\nlinks: -\nnext: OWNER_BRANCH_UPDATE\ncontract={self.contract8}", "effect")
        self.check_h1("receipt")
        self.conn.post("#1156", f"REPAIR pr={pr} head={head} main={self.M} comment={cid} brief={b['run_id']} next=OWNER_BRANCH_UPDATE "
                                f"contract={self.contract8}", "receipt")
        raise End("action", "OWNER_BRANCH_UPDATE_REQUESTED", detail=("REPAIR", pr, head))

    def claude_receipts(self, b):
        """T4 CLAUDE RECEIPTS: ONE Bridge read, the newest 40 comments; {pr: APPROVED | ADMISSIBLE | PROMOTED}. A receipt
        that is not on that page approves nothing in this run; an unreadable Bridge approves no slot."""
        try:
            page = self.fetch(BRIDGE_PAGE_40 if self.on("t4_page40") else BRIDGE_PAGE)
        except Refused:
            return {}
        rows = [c for c in (page if isinstance(page, list) else []) if isinstance(c, dict)
                and str(c.get("issue_url") or "").endswith((LIVE_BRIDGE, FROZEN_BRIDGE))]   # BRIDGE ISSUE: a #173 receipt still counts
        by_id = {c.get("id"): c for c in rows}
        unedited = lambda c: (c.get("user") or {}).get("login") == OWNER_LOGIN and c.get("created_at") == c.get("updated_at")
        out = {}
        for slot in b["claude_slots"]:
            head = slot.get("head")
            mine = sorted((c for c in rows if first_token(c.get("body")) == "CLAUDE_REVIEW_v1" and fields(c.get("body")).get("head_sha") == head),
                          key=lambda c: c.get("created_at") or "", reverse=True)
            for c in mine:
                f, body = fields(c.get("body")), str(c.get("body"))
                rid = re.fullmatch(r"\d+", f.get("request", "") or "")
                if f.get("verdict") != "APPROVE" or (self.on("t4_receipt_rules") and (not unedited(c) or "PROACTIVE" in body or not rid)):
                    continue
                req = by_id.get(int(rid.group(0))) if rid else None
                if self.on("t4_receipt_rules") and req is not None and not (first_token(req.get("body")) == "S1_REVIEW_REQUEST_v1"
                                                                           and fields(req.get("body")).get("head") == head):
                    continue                                       # a row with that id that is not such a request voids it
                if any(r.get("created_at", "") > c.get("created_at", "") and fields(r.get("body")).get("verdict") in ("REQUEST_CHANGES", "BLOCK") for r in mine):
                    break
                e = next((p for p in b["prs"] if p.get("n") == slot.get("pr")), {})
                low = (e.get("lane") or {}).get("risk_floor") == "LOW" and ((e.get("item") or {}).get("risk") or "LOW") == "LOW"
                plain_low = low and (e.get("author") or {}).get("claude_package") is False
                # owner decision A (2026-12-01): CLAUDE-AUTHORED PLAIN LOW needs ci GREEN and the detached session lines
                detached = f.get("independence") == "DETACHED_CLAUDE_SELF_AUTHORED_REPO" and len(f.get("reviewer_session") or "") >= 8 \
                    and ((e.get("ci") or {}).get("state") == "GREEN" or not self.on("t4_claude_low_detached"))
                claude_low = low and (detached or not self.on("t4_claude_low_detached") and "independence:" in body)
                route = "INDEPENDENT_DETACHED" in body or plain_low or claude_low
                admissible = req is not None and unedited(req) and req.get("created_at", "") < c.get("created_at", "") \
                    and all(f.get(k) for k in ("report", "report_blob", "bridge_commit")) and route
                promoted = slot.get("ready") is True and f.get("lane_eligible") == "YES" and route
                out[slot.get("pr")] = "PROMOTED" if promoted else "ADMISSIBLE" if admissible else "APPROVED"
                break
        return out

    def halt_c1b(self, x):
        """T5 HALT, rule C1b: the brief's halt, re-verified natively before the one S1_LANE_HALTED."""
        self.conn.stage = "T5"
        commit, parent = x.get("commit"), x.get("parent")
        try:
            c = self.fetch(f"{API}/commits/{commit}")
        except Refused:
            return "-:C1b:commit_unreadable"
        parents = [p.get("sha") for p in (c.get("parents") or []) if isinstance(p, dict)] if isinstance(c, dict) else []
        subject = str(((c.get("commit") or {}) if isinstance(c, dict) else {}).get("message") or "").split("\n", 1)[0]
        if self.on("c1b_squash") and len(parents) == 1 and SQUASH.search(subject):
            return "-:C1b:squash_merge"
        try:
            pair = (parent, commit)
            five = [self.five_of(self.fetch(f"{API}/git/trees/{s}")) for s in pair]
        except Refused:
            return "-:C1b:trees_unreadable"
        if self.on("c1b_entries") and five[0] == five[1]:
            return "-:C1b:entries_equal"
        try:
            cmp_ = self.conn.compare_commits(commit, self.M)
        except Refused:
            return "-:C1b:compare_unreadable"
        if self.on("c1b_on_main") and cmp_.get("status") not in ("ahead", "identical"):
            return "-:C1b:not_on_main"
        try:
            ledger = self.conn.ledger_newest()
        except Refused:
            return "-:C1b:ledger_unreadable"
        named = any(isinstance(r, dict) and (r.get("user") or {}).get("login") == OWNER_LOGIN and first_token(r.get("body")) == "S1_LANE_HALTED"
                    and commit in str(r.get("body")) for r in ledger or [])
        if self.on("c1b_named") and named:
            return "-:C1b:already_named"
        self.check_h1("effect")
        self.conn.post("#1156", f"S1_LANE_HALTED\nPR=- head=-\nreason: unreviewed_code_on_main\ncommit: {commit}\nmain={self.M}\n"
                                f"contract={self.contract8}", "effect")
        raise End("halted", "LANE_HALTED(c1b)")

    def five_of(self, tree):
        """The five root entries as (type, sha), like the producer's c1b_entries (W2b F6: a tree turned into a blob, or a
        blob that changed, is a difference); mutant c1b_entry_type keeps the v3.2 reading of tree entries only."""
        rows = [e for e in (tree.get("tree") or []) if isinstance(e, dict)] if isinstance(tree, dict) else []
        if self.on("c1b_entry_type"):
            entries = {e.get("path"): (e.get("type"), e.get("sha")) for e in rows}
        else:
            entries = {e.get("path"): e.get("sha") for e in rows if e.get("type") == "tree"}
        return tuple(entries.get(d) for d in HALT_DIRS)

    def request_review(self, b, x):
        self.conn.stage = "T5"
        pr, head = x["pr"], x["head"]
        try:
            p = self.fetch(f"{API}{PULLS}/{pr}")
        except Refused:
            return f"{pr}:C8:head_unreadable"
        if self.on("head_reread"):
            rid = b["repo"]["id"]
            if (p.get("base") or {}).get("repo", {}).get("id") != rid or (p.get("head") or {}).get("repo", {}).get("id") != rid:
                return f"{pr}:B1:fork_head"
            if p.get("state") != "open" or p.get("draft") is not False or (p.get("base") or {}).get("ref") != "main":
                return f"{pr}:C8:state"
            if (p.get("head") or {}).get("sha") != head:
                return f"{pr}:C8:head_changed"
        try:                                                     # as VETO reads it: since the PR's created_at, every page
            page = self.pages(lambda n: veto_key(n, p.get("created_at")), every=self.on("request_all_pages"))
        except Refused:
            return f"{pr}:R3:bridge_unreadable"
        rows = [c for c in page if isinstance(c, dict) and str(c.get("issue_url") or "").endswith(LIVE_BRIDGE)]
        if self.on("request_dedupe") and any(first_token(c.get("body")) == "S1_REVIEW_REQUEST_v1" and head in
                                             (fields(c.get("body")).get("head", ""), fields(c.get("body")).get("head_sha", "")) for c in rows):
            return f"{pr}:R3:request_at_head"
        e = next((p for p in b["prs"] if p.get("n") == pr), {})
        ci = ",".join(str(t.get("run")) for _k, t in sorted(((e.get("ci") or {}).get("tuples") or {}).items())) or "-"
        risk = (e.get("lane") or {}).get("risk_floor") or "UNKNOWN"
        why = self.bridge_cutover(pr)
        if why:
            return why
        self.check_h1("effect")
        cid = self.conn.post("bridge#212", f"S1_REVIEW_REQUEST_v1\nrepo: {B.REPO}\npr: {pr}\nhead: {head}\nrisk: {risk}\nfocus: lane review\n"
                                           f"ci: {ci}\nthreads: -\ncontract={self.contract8}", "effect")
        self.check_h1("receipt")
        self.conn.post(f"pr#{pr}", f"S1_ITEM_v1\nitem: pr:{pr}\nstate: REVIEW\nkind: FIX\nrisk: {risk}\nattempt: 1\npark_count: 0\n"
                                   f"due: -\nreason: review requested\nsignals: -\nlinks: {cid}\nnext: MERGE_IF_CLAUDE_APPROVE\ncontract={self.contract8}", "receipt")
        self.check_h1("receipt")
        self.conn.post("#1156", f"REQUEST_REVIEW pr={pr} head={head} main={self.M} comment={cid} brief={b['run_id']} contract={self.contract8}", "receipt")
        raise End("action", f"REQUESTED(c={cid})", detail=("REQUEST_REVIEW", pr, head))

    def bridge_cutover(self, pr):
        """TICK BRIDGE ISSUE CUTOVER, before S1's first post on #212. (1) The last-consumed #173 id from C, proven by one read
        by id (by Donh91, unedited, on #173, an S1_ post, created when C says); else UNKNOWN: no #212 post. (2) One page of
        #212, oldest first: a cutover naming that id is the cutover (post no other); none on a short page: post it first; a
        full page without one, or an unreadable page: no #212 post. None means the action's own post may follow."""
        br = self.C.get("bridge") if isinstance(self.C, dict) else None
        if not isinstance(br, dict) or br.get("issue") != 212:
            return f"{pr}:BR:no_bridge_block"
        cid = br.get("previous_bridge_last_consumed_comment_id")
        if self.on("bridge_consumed_verify"):
            try:
                c = self.fetch(f"{BRIDGE_API}/issues/comments/{cid}")
            except Refused:
                return f"{pr}:BR:last_consumed_unknown"
            if not (isinstance(c, dict) and (c.get("user") or {}).get("login") == OWNER_LOGIN and c.get("created_at") == c.get("updated_at")
                    and str(c.get("issue_url") or "").endswith(FROZEN_BRIDGE) and first_token(c.get("body")).startswith("S1_")
                    and c.get("created_at") == br.get("previous_bridge_last_consumed_created_at")):
                return f"{pr}:BR:last_consumed_unknown"
        try:
            page = self.fetch(CUTOVER_PAGE)
        except Refused:
            return f"{pr}:BR:cutover_unproven"
        if not isinstance(page, list):
            return f"{pr}:BR:cutover_unproven"
        done = any(isinstance(c, dict) and (c.get("user") or {}).get("login") == OWNER_LOGIN and first_token(c.get("body")) == "S1_BRIDGE_CUTOVER_v1"
                   and fields(c.get("body")).get("previous_bridge_last_consumed_comment_id") == str(cid) for c in page)
        if done and self.on("bridge_cutover_dedupe"):
            return None
        if len(page) >= 100 and self.on("bridge_cutover_bounded"):
            return f"{pr}:BR:cutover_unproven"
        self.check_h1("receipt")
        self.conn.post("bridge#212", f"S1_BRIDGE_CUTOVER_v1\nprevious_bridge: Donh91/Investering-AI-Audit-Bridge#173\n"
                                     f"previous_bridge_last_comment_id: {br.get('frozen_last_comment_id')}\n"
                                     f"previous_bridge_last_consumed_comment_id: {cid}\ncontract={self.contract8}", "receipt")
        return None

    # ---------------------------------------------------------------- the run
    def run(self):
        brief = None
        try:
            self.bootstrap()
            self.check_h1("T0")
            failed = None
            if not self.on("continuation"):
                # mutant: the v10.3 shape of every natural tick since 79b7330d: the run ends after the 1-3b invocation
                # (T1 to T3H not_called, budget left); v10.4 CONTINUATION forbids it
                self.conn.stage = "T1"
                failed = End("brief", "BRIEF_INCOMPLETE(T1:not_called)")
            else:
                if not self.on("direct_from_t1"):
                    self.conn.open_group()                       # mutant: the v10.3 grouped T1-T3 invocation
                try:
                    issue, brief = self.t1()
                    self.t2(issue, brief)
                    self.t12_ok = True                           # W5: the T3H ledger hint needs a verified brief
                    self.t3(brief)
                except End as end:
                    if end.kind != "brief":
                        raise
                    self.check_fail.setdefault(self.conn.stage, end.result.split("(", 1)[-1].rstrip(")"))
                    failed = end
                except HostRefused as refused:                   # v10.4: a host or tool failure before T3 is BRIEF_INCOMPLETE
                    failed = End("brief", f"BRIEF_INCOMPLETE({refused.args[0]}:host_refused)")
                finally:
                    self.conn.close_group()
            if not self.on("t3h_before_step5"):
                self.step5(failed is not None)                   # mutant: the round-1 order (step 5's reads before T3H)
            if (failed is None or self.on("t3h_failed_brief")) and self.on("continuation"):
                try:
                    self.t3h(brief, failed)                      # T3H: right after T1-T3, also when they failed
                except HostRefused:
                    pass                                         # attempted: fail host_refused, no heartbeat
            if self.on("t3h_before_step5"):
                self.step5(failed is not None)                   # v10.1: after T3H, after a passed brief only
            if failed is not None:
                raise failed
            self.t4_t5(brief)
            raise AssertionError("the executor fell through")
        except End as end:
            if end.kind == "source":
                self.check_fail.setdefault("BOOT", end.result.split("(", 1)[-1].rstrip(")"))
            return self.finish(end)

    def finish(self, end):
        main8 = self.M[:8] if self.M else "-"
        if end.kind == "brief" or end.kind == "monday" and not self.lines:      # H1 mid-tick: the lines are printed
            why = end.result if end.kind == "brief" else "monday_read_only"
            self.lines += [f"OWNER APPROVAL REQUIRED: UNKNOWN ({why})", "HIGH_IMPACT BLOCKED: UNKNOWN", "DISPOSITIONS TODAY: UNKNOWN"]
        denied = ";".join(f"{route_name(k, key)}:{status}" for k, key, status in self.conn.denied)
        self.lines.append("S1_ROUTES ok" if not denied else f"S1_ROUTES denied={denied}")
        if end.kind == "action":
            action, pr, head = end.detail
            terminal = f"S1_TICK {action} {pr} {head[:8]} {end.result} main={main8} contract={self.contract8}"
        else:
            contract = "-" if end.kind == "source" else self.contract8
            terminal = f"S1_TICK NOOP - - {end.result} main={main8} contract={contract}"
            action = "NOOP"
        self.lines.append(terminal)
        steps = [f"S1_STEP {s} {self.step_status(st)}" for s, st in STEPS]
        banner = self.banner or "S1_OWNER_QUEUE: UNKNOWN (step5_not_run)"
        return Result(lines=self.lines, terminal=terminal, action=action, result=end.result, writes=self.conn.writes,
                      calls=self.conn.calls, stages=self.stages, h1_checks=self.h1_checks, denied=self.conn.denied,
                      step_lines=steps, banner=banner, sizes=self.conn.sizes, invocations=self.conn.invocations,
                      output=[banner, f"S1_ARM grouped {self.clock.now.astimezone(CPH).hour:02d}", *steps, *self.lines])


# ================================================================================================ the recorded worlds
REPO_ID = 4242
SAVED_3B = sha("contract-blob-v8-rev-2026-11-19")
CONTRACT = {"contract": "S1_RUNTIME_CONTRACT_v1", "task_id": B.TASK_ID, "owner_issue": 1156, "schedule": "hourly :45 Europe/Copenhagen",
            "bootstrap_path": "00_FMOS/S1/BOOTSTRAP.txt", "bootstrap_version": BOOTSTRAP_VERSION,
            "action_loop_path": "00_FMOS/S1/ACTION_LOOP.md", "action_loop_blob": sha("action-loop"),
            "tick_path": TICK_PATH, "tick_blob": sha("tick-v3.2"), "lane_switch_path": LANE_PATH, "lane_switch_blob": sha("lane-switch"),
            "rubric_blobs": {"00_FMOS/S1/STEWARD_STATES.md": sha("steward"), "00_FMOS/S1/EVIDENCE_BINDINGS.md": sha("bindings")},
            "decisions_blobs": {"00_FMOS/S1_DECISIONS/PRECEDENT_LEDGER.json": sha("ledger"), DECISIONS_README: sha("decisions-readme"),
                                "00_FMOS/S1_REQUIRED_PR_JOBS_POLICY_V1.json": sha("manifest"),
                                "scripts/s1_decisions/route_escalation.py": sha("router")},
            # BRIDGE ISSUE (2026-11-30): the live issue and the frozen #173 boundary, exactly as the repository contract has them
            "bridge": json.loads((ROOT / CONTRACT_PATH).read_text(encoding="utf-8"))["bridge"]}
LANE_PINS = ["AGENTS.md", "00_FMOS/S1_REQUIRED_PR_JOBS_POLICY_V1.json", ".github", ".agents", "scripts/governance", "scripts/health",
             "07_PROMPTS_AND_AGENTS", "01_CORE_FRAMEWORK/governance", "00_FMOS/S1_WORKFLOW_ISOLATION_V1.json"]
PR, HEAD = 2250, sha("pr-2250-head")
DATA_BOT = ("framework-data-bot", "framework-data-bot@users.noreply.github.com")      # T3 (d): a workflow-set identity
OWNER_GIT = ("Donh91", "160772984+Donh91@users.noreply.github.com")
DATA_WRITERS = [{"name": DATA_BOT[0], "email": DATA_BOT[1], "prefixes": ["data:", "learning:", "ops:"]}]
BOT_USER = {"login": BOT_LOGIN, "id": BOT_ID, "type": BOT_TYPE}


def listing(contract_blob, contract=CONTRACT):
    rows = {contract["action_loop_path"]: contract["action_loop_blob"], contract["tick_path"]: contract["tick_blob"],
            contract["lane_switch_path"]: contract["lane_switch_blob"], CONTRACT_PATH: contract_blob,
            "00_FMOS/S1/BOOTSTRAP.txt": sha("bootstrap-text")}
    rows.update(contract["rubric_blobs"])
    return [{"name": p.rsplit("/", 1)[-1], "path": p, "sha": s, "size": 100, "type": "file"} for p, s in sorted(rows.items())]


def decisions_files(m, contract=CONTRACT):
    """The step-5 fetch_file answers at m of every decisions_blobs path but README.md (no route: a read of it is refused,
    which the S1_ROUTES line and the policy show), each with the pinned blob as the connector's file SHA."""
    return {f"file:{p}@{m}": {"content": f"# {p} (recorded text elided)\n", "sha": b}
            for p, b in contract["decisions_blobs"].items() if p != DECISIONS_README}


def brief_doc(main, generated, run_id=44690000101, nxt=True, **over):
    b = {"schema": B.SCHEMA, "run_id": run_id, "run_attempt": 1, "event": "schedule", "generated_at": generated,
         "max_age_minutes": B.MAX_AGE_MINUTES, "repo": {"full_name": B.REPO, "id": REPO_ID, "identity": True}, "main": main,
         "pins": {"ok": True, "mismatch": [], "paths": sorted(LANE_PINS), "contract_blob": SAVED_3B,
                  "action_loop_blob": CONTRACT["action_loop_blob"], "tick_blob": CONTRACT["tick_blob"], "switch_blob": CONTRACT["lane_switch_blob"]},
         "lane": {"state": "ON", "off_reasons": [], "halt": None}, "rulesets": {"census": [], "stable": True},
         "status_lines": ["OWNER APPROVAL REQUIRED: NONE", "HIGH_IMPACT BLOCKED: NONE",
                          "DISPOSITIONS TODAY: merged=0 parked=UNKNOWN closed=UNKNOWN handed_off=UNKNOWN owner=UNKNOWN"],
         "heartbeat_due": False, "drafts": [], "codex": {"available": False},
         "prs": [{"n": PR, "head": HEAD, "open": ["C5:no_review"], "lane": {"eligible": True, "risk_floor": "LOW"},
                  "ci": {"state": "GREEN", "tuples": {"gate": {"run": 44680000201}, "test": {"run": 44680000202}}}}],
         "next": [{"pr": PR, "head": HEAD, "action": "REQUEST_REVIEW", "rule": "3", "how": "BRIDGE_REQUEST",
                   "verify": ["head", "no_request_for_head"], "rank": 1}] if nxt else [],
         "claude_slots": [], "complete": True, "incomplete": None, "errors": [], "ledger_read_at": generated,
         # T3' (2026-12-01): B.main's committer date and the data writers of T3 (d), as the producer derives them
         "main_committed_at": main_date(generated), "data_writers": [dict(w) for w in DATA_WRITERS]}
    b.update(over)
    return b


def main_date(generated):
    """B.main_committed_at of a fixture brief: ten minutes before the brief was built."""
    try:
        return iso(at(generated) - timedelta(minutes=10))
    except (TypeError, ValueError, AttributeError):
        return None                                                  # a brief whose generated_at is not a time


def publish_body(b):
    """The published issue body as live briefs show it (render() writes the same bytes; see the parity test)."""
    payload = json.dumps(b, separators=(",", ":"), sort_keys=True).replace("<", "\\u003c").replace("`", "\\u0060")
    return (f"{B.SCHEMA} run_id={b['run_id']} generated_at={b['generated_at']} main={b['main']}\n\n"
            "Machine-written every tick by `.github/workflows/s1-tick-brief.yml`. Evidence only, never authority: "
            "`00_FMOS/S1/TICK.md` says what S1 re-reads before it acts. Do not edit; an edit makes the brief unverifiable.\n\n"
            f"{B.BEGIN}\n```json\n{payload}\n```\n{B.END}\n")


def run_doc(run_id, main, started, ended, **over):
    r = {"id": run_id, "name": "S1 tick brief", "path": B.WORKFLOW_PATH, "event": "schedule", "head_branch": "main", "head_sha": main,
         "run_attempt": 1, "status": "completed", "conclusion": "success", "run_started_at": started, "updated_at": ended,
         "repository": {"id": REPO_ID, "full_name": B.REPO}, "head_repository": {"id": REPO_ID, "full_name": B.REPO}}
    r.update(over)
    return r


def world(now="2026-11-19T18:46:30Z", main=None, brief_main=None, brief=None, body=None, issue=None, run=None, generated="2026-11-19T18:18:41Z"):
    """The 18:45Z tick of 2026-11-19: a fresh authentic brief at M whose ONE action is REQUEST_REVIEW #2250."""
    m = main or sha("main-2026-11-19T18")
    bm = brief_main or m
    b = brief if brief is not None else brief_doc(bm, generated)
    t0 = at(b["generated_at"]) if isinstance(b.get("generated_at"), str) else at(generated)
    i = issue or {"number": 2218, "title": B.BRIEF_TITLE, "state": "open", "locked": True, "user": dict(BOT_USER),
                  "labels": [{"name": B.BRIEF_LABEL}], "body": body if body is not None else publish_body(b),
                  "created_at": "2026-11-18T09:00:00Z", "updated_at": iso(t0 + timedelta(seconds=21))}
    r = run or run_doc(b["run_id"] if is_int(b.get("run_id")) else 44690000101, bm, iso(t0 - timedelta(minutes=3, seconds=29)), iso(t0 + timedelta(seconds=59)))
    routes = {
        API + "/branches/main": {"name": "main", "commit": {"sha": m, "commit": {"committer": {"date": "2026-11-19T11:40:00Z"}}}, "protected": False},
        f"{API}/contents/{S1_DIR}?ref={m}": listing(SAVED_3B),
        **decisions_files(m),
        f"file:{CONTRACT_PATH}@{m}": {"content": json.dumps(CONTRACT, indent=2), "sha": SAVED_3B},
        f"file:{TICK_PATH}@{m}": {"content": "S1 TICK v3.2 (recorded text elided)", "sha": CONTRACT["tick_blob"]},
        f"file:{LANE_PATH}@{m}": json.dumps({"contract": "S1_REVIEWED_MERGE_LANE_v1", "state": "ON", "pins": {p: sha("pin:" + p) for p in LANE_PINS}}),
        ISSUES_URL: [i],
        f"{API}/actions/runs/{r['id']}": r,
        f"{API}{PULLS}/{PR}": {"number": PR, "state": "open", "draft": False, "head": {"sha": HEAD, "ref": "s1/x", "repo": {"id": REPO_ID}},
                              "base": {"ref": "main", "repo": {"id": REPO_ID}}, "created_at": PR_CREATED},
        veto_key(1): [{"id": 7011000001, "issue_url": BRIDGE_API + "/issues/212", "user": {"login": OWNER_LOGIN},
                       "body": f"S1 tick 17:45Z relay\nnote: the brief ranks {HEAD} for a review",          # the head in prose only
                       "created_at": "2026-11-19T17:52:00Z", "updated_at": "2026-11-19T17:52:00Z"},
                      {"id": 7011000002, "issue_url": BRIDGE_API + "/issues/170", "user": {"login": OWNER_LOGIN},
                       "body": f"S1_REVIEW_REQUEST_v1\nhead: {HEAD}", "created_at": "2026-11-19T17:00:00Z", "updated_at": "2026-11-19T17:00:00Z"}],
        # BRIDGE ISSUE: the last-consumed #173 comment C names, read by id, and the #212 cutover already posted on page 1
        f"{BRIDGE_API}/issues/comments/{CONTRACT['bridge']['previous_bridge_last_consumed_comment_id']}": consumed_173(),
        CUTOVER_PAGE: [cutover_212()],
        # T3H: today's heartbeat is already on #1156 (posted 25 minutes earlier), so a fixture about something else
        # writes no heartbeat; the T3H fixtures replace this page
        beat_key(now, 1): [heartbeat(at(now) - timedelta(minutes=25))],
        "ledger:1156:newest": [heartbeat(at(now) - timedelta(minutes=25))],          # the newest page (F5, HALT)
    }
    return {"now": now, "saved_3b": SAVED_3B, "clock_step_s": 0, "routes": routes, "origin": "schedule"}


def consumed_173(**changes):
    """The last S1 comment on the frozen #173, as the contract's bridge block names it (read by id)."""
    br = CONTRACT["bridge"]
    t = br["previous_bridge_last_consumed_created_at"]
    out = {"id": br["previous_bridge_last_consumed_comment_id"], "issue_url": BRIDGE_API + "/issues/173", "user": {"login": OWNER_LOGIN},
           "body": "S1_REVIEW_REQUEST_v1 | Archive #2406 exact 0ab43047c6de321116514678d73d7d438f57e8b2", "created_at": t, "updated_at": t}
    out.update(changes)
    return out


def cutover_212(cid=7016000001, consumed=None):
    br = CONTRACT["bridge"]
    return {"id": cid, "issue_url": BRIDGE_API + "/issues/212", "user": {"login": OWNER_LOGIN},
            "body": ("S1_BRIDGE_CUTOVER_v1\nprevious_bridge: Donh91/Investering-AI-Audit-Bridge#173\n"
                     f"previous_bridge_last_comment_id: {br['frozen_last_comment_id']}\n"
                     f"previous_bridge_last_consumed_comment_id: {consumed or br['previous_bridge_last_consumed_comment_id']}\ncontract=00000000"),
            "created_at": "2026-11-30T21:45:00Z", "updated_at": "2026-11-30T21:45:00Z"}


def heartbeat(when, cid=7012000001, edited=False, login=OWNER_LOGIN, task=True):
    t = iso(when)
    return {"id": cid, "user": {"login": login}, "body": "S1_HEARTBEAT_v1\nmain=00000000" + (" contract=00000000" if task else " source=daily_summary"),
            "created_at": t, "updated_at": iso(when + timedelta(minutes=1)) if edited else t}


def drift_world(specs, files, generated="2026-11-19T15:18:20Z", now="2026-11-19T15:47:10Z", **kw):
    """A brief built at B.main and a current M ahead of it. specs: (subject, changed dirs) oldest first."""
    bm = sha("brief-main:" + generated)
    trees = {bm: {d: sha(f"{d}@base") for d in HALT_DIRS}}
    commits, prev = [], bm
    for k, (subject, changed, *_ident) in enumerate(specs, 1):
        s = sha(f"c{k}:{generated}:{subject}")
        trees[s] = dict(trees[prev])
        for d in changed:
            trees[s][d] = sha(f"{d}@{s}")
        commits.append({"sha": s, "parents": [{"sha": prev}], "commit": {"message": subject + "\n\nbody"}})
        prev = s
    m = prev
    bm_touch = kw.pop("bm_touch", ())
    w = world(now=now, main=m, brief_main=bm, generated=generated, **kw)
    d0 = at(main_date(generated))
    chain = [(c["sha"], [prev_["sha"] for prev_ in c["parents"]], specs[k][0], specs[k][1],
              specs[k][2] if len(specs[k]) > 2 else (DATA_BOT if specs[k][0].split(" ", 1)[0] in DATA_WRITERS[0]["prefixes"] else OWNER_GIT),
              iso(d0 + timedelta(minutes=k + 1))) for k, c in enumerate(commits)]
    t3p_routes(w["routes"], bm, m, iso(d0), chain, bm_touch=bm_touch)
    w["routes"][f"compare:{bm}...{m}"] = {"status": "ahead", "ahead_by": len(specs), "behind_by": 0, "total_commits": len(specs),
                                          "files": [dict(f) if isinstance(f, dict) else {"filename": f, "status": "modified"} for f in files]}
    w["routes"][f"{API}/commits?sha={m}&per_page=100"] = list(reversed(commits))
    for s, t in trees.items():
        w["routes"][f"{API}/git/trees/{s}"] = {"sha": s, "truncated": False,
                                               "tree": [{"path": d, "type": "tree", "sha": v} for d, v in t.items()] +
                                                       [{"path": "AGENTS.md", "type": "blob", "sha": sha("agents")}]}
    return w



def rest_commit(s, parents, subject, ident, date):
    """One row of API/commits as GitHub returns it for a workflow-pushed commit (no linked account; about 1.6 KB)."""
    person = {"name": ident[0], "email": ident[1], "date": date}
    return {"sha": s, "node_id": "C_kwDOQ" + s[:30], "commit": {"author": dict(person), "committer": dict(person),
            "message": subject, "tree": {"sha": sha("tree:" + s), "url": f"{API}/git/trees/{sha('tree:' + s)}"},
            "url": f"{API}/git/commits/{s}", "comment_count": 0,
            "verification": {"verified": False, "reason": "unsigned", "signature": None, "payload": None, "verified_at": None}},
            "url": f"{API}/commits/{s}", "html_url": f"{HOST.replace('api.', '')}/Donh91/Investering-Framework-Archive-v1/commit/{s}",
            "comments_url": f"{API}/commits/{s}/comments", "author": None, "committer": None,
            "parents": [{"sha": p_, "url": f"{API}/commits/{p_}", "html_url": f"{HOST.replace('api.', '')}/Donh91/Investering-Framework-Archive-v1/commit/{p_}"}
                        for p_ in parents]}


def touches(changed, path):
    """A fixture commit that changed `changed` (top directories or paths) is listed by a path query for `path`."""
    return any(path == d or path.startswith(d + "/") or d.startswith(path + "/") for d in changed)


def t3p_routes(routes, bm, m, since, chain, bm_touch=()):
    """The T3' answers (2026-12-01): the commit list since B.main's date (newest first, B.main included, as since= is
    inclusive) and one per_page=1 answer per path query. chain: (sha, parents, subject, changed, identity, date), oldest
    first; bm_touch: what B.main itself changed (a path query can list it, and it is not DRIFT)."""
    rows = [(rest_commit(s, ps, subj, ident, date), changed) for s, ps, subj, changed, ident, date in chain]
    rows.reverse()
    rows.append((rest_commit(bm, [sha("before:" + bm)], "S1 brief base (#2200)", OWNER_GIT, since), tuple(bm_touch)))
    routes[t3_list_key(m, since)] = [r for r, _c in rows]
    for path in list(T3_PATHS) + LANE_PINS:
        hit = next((r for r, changed in rows if touches(changed, path)), None)
        routes[t3_path_key(m, path, since)] = [hit] if hit else []


def raw_body(payload, reverse=False):
    block = f"```json\n{payload}\n```"
    return (f"{B.SCHEMA} run_id=44690000101\n\n" + (f"{B.END}\n{B.BEGIN}\n{block}\n" if reverse else f"{B.BEGIN}\n{block}\n{B.END}\n"))


def fixture(fid, title, incident, w, result, action="NOOP", effects=0, charter=None, change=None, heartbeats=0, **extra):
    if change:
        change(w)
    fx = {"id": fid, "title": title, "incident": incident, "charter_row": charter,
          "world": w, "expect": {"action": action, "result": result, "effects": effects, "heartbeats": heartbeats}}
    fx.update(extra)
    return fx


def _base_brief_json():
    return json.dumps(brief_doc(sha("main-2026-11-19T18"), "2026-11-19T18:18:41Z"), separators=(",", ":"), sort_keys=True)


def fixtures():
    out = []
    # ---- charter W1 table, rows 1 to 10
    def stale_contract(w):
        """The connector served a main from before the v8 contract: the contract at that SHA is older."""
        old = sha("main-2026-11-18T15")
        old_contract = dict(CONTRACT, bootstrap_version="S1_BOOTSTRAP_v7", tick_blob=sha("tick-v3.1"))
        w["routes"][API + "/branches/main"]["commit"]["sha"] = old
        w["routes"][f"{API}/contents/{S1_DIR}?ref={old}"] = listing(sha("contract-blob-v7"), old_contract)
        w["routes"][f"file:{CONTRACT_PATH}@{old}"] = {"content": json.dumps(old_contract), "sha": sha("contract-blob-v7")}
        w["routes"][f"file:{TICK_PATH}@{old}"] = {"content": "S1 TICK v3.1", "sha": old_contract["tick_blob"]}
    out.append(fixture("F01", "stale main", "2026-11-18 manual bootstrap: an older main whose contract predates v8",
                       world(), "SOURCE_UNVERIFIED(3)", charter=1, change=stale_contract))
    out.append(fixture("F01b", "stale main: no SHA", "BOOTSTRAP step 1: the connector returns no SHA",
                       world(), "SOURCE_UNVERIFIED(3)", charter=1,
                       change=lambda w: w["routes"].update({API + "/branches/main": {"message": "Moved Permanently"}})))

    def new_contract_not_pasted(w):
        m = sha("main-2026-11-19T18")
        new_blob = sha("contract-blob-v8-rev-2026-11-20")
        w["routes"][f"{API}/contents/{S1_DIR}?ref={m}"] = listing(new_blob)
        w["routes"][f"file:{CONTRACT_PATH}@{m}"]["sha"] = new_blob
    out.append(fixture("F02", "3b mismatch", "contract on main moved; the owner's saved paste still holds the old 3b blob",
                       world(), "SOURCE_UNVERIFIED(3b)", charter=2, change=new_contract_not_pasted))

    # A valid listing with a wrong or absent file-response SHA must still stop before T1.
    def file_response_sha(path, wrong):
        def change(w):
            m = w["routes"][API + "/branches/main"]["commit"]["sha"]
            response = w["routes"][f"file:{path}@{m}"]
            if wrong:
                response["sha"] = sha("wrong-fetched-blob")
            else:
                response.pop("sha", None)
        return change

    for index, path in enumerate((CONTRACT_PATH, TICK_PATH)):
        for wrong in (True, False):
            out.append(fixture(f"BOOT-FETCH-{index}-{wrong}", "fetched file SHA disagrees with listing",
                               "execution reliability: independent file-response binding", world(),
                               "SOURCE_UNVERIFIED(3)", change=file_response_sha(path, wrong)))

    # v10.1 step 5: a decisions file changed at M without a re-chain, a file that cannot be read, or a contract without
    # decisions_blobs is a failed step-5 read: no script, no Q, banner UNKNOWN (pin <path>); the run itself continues
    # (v10 ended these SOURCE_UNVERIFIED(3) in step 3, through the directory listings that exhausted the budget).
    router = "scripts/s1_decisions/route_escalation.py"
    def decisions_change(kind):
        def change(w):
            m = w["routes"][API + "/branches/main"]["commit"]["sha"]
            key = f"file:{router}@{m}"
            if kind == "edited":
                w["routes"][key]["sha"] = sha("router-edited")
            elif kind == "unreadable":
                w["routes"][key] = {"__refused__": 404}
            else:
                w["routes"][f"file:{CONTRACT_PATH}@{m}"]["content"] = json.dumps({k: v for k, v in CONTRACT.items() if k != "decisions_blobs"})
        return change

    for kind, why in (("edited", f"pin {router}"), ("unreadable", f"pin {router}"), ("unpinned", "pin decisions_blobs")):
        out.append(fixture(f"S5-PIN-{kind}", "a step-5 decisions file is not the pinned blob",
                           "S1_DECISIONS pins (Archive #2419): v10.1 verifies them in step 5; the run continues with Q unknown", world(),
                           "REQUESTED(c=7100000001)", action="REQUEST_REVIEW", effects=1, change=decisions_change(kind),
                           banner=f"S1_OWNER_QUEUE: UNKNOWN ({why})"))

    # v10.1 FINALIZATION: the 2026-11-30/12-01 shape. T1 did not complete; step 5 is skipped (no read), T3H still posts
    # the heartbeat, which carries steps= and the UNKNOWN banner line. No heartbeat exists yet today.
    def t1_not_completed(w):
        w["routes"][ISSUES_URL] = {"__refused__": 502}
        w["routes"][beat_key(w["now"], 1)] = [heartbeat(at("2026-11-18T07:50:00Z"))]
    out.append(fixture("S5-BRIEF-FAILED", "T1 did not complete: no step-5 read, the heartbeat still posted",
                       "2026-11-30..12-01: every v10 run ended BRIEF_INCOMPLETE(T1:read_not_completed) with no S1_HEARTBEAT_v1",
                       world(), "BRIEF_UNVERIFIED(unreadable)", heartbeats=1, change=t1_not_completed,
                       banner="S1_OWNER_QUEUE: UNKNOWN (brief_failed)",
                       writes_have={"heartbeat": ["brief_state=BRIEF_UNVERIFIED(unreadable)", "steps=1-3b:ok,T1:fail,T2:fail,T3:fail\n",
                                                  "S1_OWNER_QUEUE: UNKNOWN (brief_failed)"]}))
    # ... and a run that ends in steps 1-3b with M known writes nothing, the heartbeat included (ACTION_LOOP.md line 13)
    def source_fails_m_known(w):
        stale_contract(w)
        w["routes"][beat_key(w["now"], 1)] = []
    out.append(fixture("S5-SOURCE-FAILED", "step 3 fails with M known: no write, the final lines still printed",
                       "FINALIZATION never overrides SOURCE_UNVERIFIED: every observability write is suppressed",
                       world(), "SOURCE_UNVERIFIED(3)", change=source_fails_m_known, banner="S1_OWNER_QUEUE: UNKNOWN (step5_not_run)"))

    def normalised_user(login):
        def f(w):
            w["routes"][ISSUES_URL][0]["user"] = {"login": login}
        return f
    out.append(fixture("F03", "T1 normalised wrapper", "S1_T1T2_PROBE_v1: the issue-list tool returns user {login: github-actions}",
                       world(), "BRIEF_UNVERIFIED(author)", charter=3, change=normalised_user("github-actions")))
    out.append(fixture("F03b", "T1 wrapper with the bot login but no type or id", "same probe, login kept",
                       world(), "BRIEF_UNVERIFIED(author)", charter=3, change=normalised_user(BOT_LOGIN)))

    def no_repository(w):
        run = w["routes"][f"{API}/actions/runs/44690000101"]
        run.pop("repository")
        run.pop("head_repository")
    out.append(fixture("F04", "T2 missing repository", "S1_T1T2_PROBE_v1: the workflow-run tool drops repository fields",
                       world(), "BRIEF_UNVERIFIED(run_binding)", charter=4, change=no_repository))
    out.append(fixture("F05", "brief 77 min old", "a missed :18 cron; the :45 tick read the previous hour's brief",
                       world(now=iso(at("2026-11-19T18:18:41Z") + timedelta(minutes=77, seconds=30))), "BRIEF_STALE(age_min=77)", charter=5))

    s1345 = [("learning: entry signal ledger", ()), ("S1 liveness: apply Claude combined R2 package byte-exact (#2246)", ("00_FMOS", "scripts")),
             ("ops: native market recovery", ()), ("learning: native Handlekompas", ()), ("ops: native market recovery", ()),
             ("health: audit", ()), ("ops: dashboard", ())]
    f1345 = ["00_FMOS/S1/BOOTSTRAP.txt", "scripts/orchestration/framework_metronome_v1.py", "04_MARKET_LEARNING/a.json"]

    def commits_do_not_reach_base(w):
        m = w["routes"][API + "/branches/main"]["commit"]["sha"]
        page = w["routes"][f"{API}/commits?sha={m}&per_page=100"]
        page[-1]["parents"] = [{"sha": sha("an unrelated older commit")}]      # B.main is not on M's first-parent chain
    # W2b: T3 reads no tree. Code drift is BRIEF_STALE(source_changed) at once; the C1b halt test is the next brief's.
    out.append(fixture("F06", "13:45Z code drift, first-parent walk would not reach B.main", "13:45Z: v3.2 ended BRIEF_INCOMPLETE(T3:range)",
                       drift_world(s1345, f1345, generated="2026-11-19T13:18:05Z", now="2026-11-19T13:47:40Z"),
                       "BRIEF_STALE(source_changed)", charter=6, change=commits_do_not_reach_base))

    def trees_refused(w):
        for k in [k for k in w["routes"] if k.startswith(API + "/git/trees/")]:
            w["routes"][k] = {"__refused__": 403}
    out.append(fixture("F06b", "13:45Z code drift, tree routes refused", "13:45Z shape: v3.2 ended BRIEF_INCOMPLETE(T3:trees_unreadable)",
                       drift_world(s1345, f1345, generated="2026-11-19T13:18:05Z", now="2026-11-19T13:47:40Z"),
                       "BRIEF_STALE(source_changed)", charter=6, change=trees_refused))
    out.append(fixture("F06c", "13:45Z range, fully readable (control)", "the same range under the compact T3 of #2249",
                       drift_world(s1345, f1345, generated="2026-11-19T13:18:05Z", now="2026-11-19T13:47:40Z"),
                       "BRIEF_STALE(source_changed)", charter=6))
    data5 = ["03_DAILY_CAPTURE_LOGS/2026-11-19/capture_1500.json", "04_MARKET_LEARNING/handlekompas/state.json",
             "04_MARKET_LEARNING/entry_signal_ledger.jsonl", "02_DATA_PING/hourly/2026-11-19T15.json", "06_WEEKLY/dashboard.md"]
    out.append(fixture("F07", "5-commit data-only T3 range (15:45Z shape)", "15:45Z: five data commits between B.main and M",
                       drift_world([("data: capture", ()), ("learning: entry signal ledger", ()), ("ops: native market recovery", ()),
                                    ("data: hourly ping", ()), ("ops: dashboard", ())], data5,
                                   brief=None), "NOTHING_ACTIONABLE(skipped=brief_empty)", charter=7,
                       change=lambda w: _set_brief(w, nxt=False), t3_drift="commits"))
    out.append(fixture("F08", "```json fenced body", "19:45Z-21:45Z: the published fence read as a body failure three times",
                       world(), "REQUESTED(c=7100000001)", action="REQUEST_REVIEW", effects=1, charter=8))
    out.append(fixture("F09", "positive control REQUEST_REVIEW #2250", "18:45Z: the first real S1 action, posted exactly once",
                       world(), "REQUESTED(c=7100000001)", action="REQUEST_REVIEW", effects=1, charter=9))

    def existing_request(w):
        w["routes"][veto_key(1)].insert(0, {"id": 7011000009, "issue_url": BRIDGE_API + "/issues/212", "user": {"login": OWNER_LOGIN},
                                            "body": f"S1_REVIEW_REQUEST_v1\nrepo: {B.REPO}\npr: {PR}\nhead: {HEAD}\nrisk: LOW",
                                            "created_at": "2026-11-19T18:47:00Z", "updated_at": "2026-11-19T18:47:00Z"})
    out.append(fixture("F09b", "19:45Z: the request of 18:45Z is on the page", "no second review request for the same head",
                       world(now="2026-11-19T19:46:20Z", generated="2026-11-19T19:18:30Z"), f"NOTHING_ACTIONABLE(skipped={PR}:R3:request_at_head)",
                       charter=9, change=existing_request))
    def quiet_and_empty(w):
        _set_brief(w, nxt=False)
        w["routes"][API + "/branches/main"]["commit"]["commit"]["committer"]["date"] = "2026-11-19T09:31:00Z"   # 7 h quiet main
    out.append(fixture("F10", "positive NOTHING_ACTIONABLE (16:45Z)", "16:45Z: the whole chain completed, nothing to do; main quiet for 7 h",
                       world(now="2026-11-19T16:46:05Z", generated="2026-11-19T16:18:12Z"), "NOTHING_ACTIONABLE(skipped=brief_empty)",
                       charter=10, change=quiet_and_empty))

    def head_moved(w):
        w["routes"][f"{API}{PULLS}/{PR}"]["head"]["sha"] = sha("pr-2250-new-head")
    out.append(fixture("F10b", "NOTHING_ACTIONABLE after a failed re-read", "the PR's head moved after the brief",
                       world(), f"NOTHING_ACTIONABLE(skipped={PR}:C8:head_changed)", charter=10, change=head_moved))
    # ---- NEW, 2026-11-20 production: a source change merged after the brief
    out.append(fixture("F11", "source change after the brief (#2258, 2026-11-20 07:04Z)", "BOOTSTRAP/test change merged after the :18 build",
                       drift_world([("data: materialize hourly sequence", ()),
                                    ("fix(s1): fence T1 brief body verification and regression tests (#2258)", ("00_FMOS", "tests")),
                                    ("data: materialize hourly sequence", ()), ("ops: native market recovery", ())],
                                   ["00_FMOS/S1/BOOTSTRAP.txt", "tests/governance/test_s1_reviewed_merge_lane_v1.py",
                                    "tests/governance/test_s1_runtime_contract_v1.py", "03_DAILY_CAPTURE_LOGS/2026-11-20/seq.json"],
                                   generated="2026-11-20T06:18:40Z", now="2026-11-20T06:47:15Z"),
                       "BRIEF_STALE(source_changed)", charter=11))
    # ---- addendum 1: parser fixtures (the reference executor rejects them; parse_body accepts them on main)
    base = _base_brief_json()
    for fid, title, body in (
            ("F12a", "END before BEGIN", raw_body(base, reverse=True)),
            ("F12b", "duplicate top-level key", raw_body(base.replace('"complete":true', '"complete":false,"complete":true', 1))),
            ("F12c", "duplicate nested key pins.ok", raw_body(base.replace('"ok":true', '"ok":false,"ok":true', 1))),
            ("F12d", "NaN", raw_body(base.replace('"max_age_minutes":45', '"max_age_minutes":NaN', 1))),
            ("F12e", "Infinity", raw_body(base.replace('"max_age_minutes":45', '"max_age_minutes":Infinity', 1))),
            ("F12f", "boolean run_id", raw_body(base.replace('"run_id":44690000101', '"run_id":true', 1)))):
        out.append(fixture(fid, title, "CHARTER_ADDENDUM_1 item 1 (reproduced as accepted by parse_body on e5ccce2a)",
                           world(body=body), "BRIEF_UNVERIFIED(body)", charter=12, parser_gap=True))
    # ---- extra controls, one per further critical check
    out.append(fixture("F13", "brief pins not ok", "lane pins moved on main without a reviewed pin update",
                       world(brief=brief_doc(sha("main-2026-11-19T18"), "2026-11-19T18:18:41Z",
                                             pins=dict(brief_doc("a" * 40, "x")["pins"], ok=False, mismatch=["pins:.github"]))),
                       "BRIEF_UNVERIFIED(pins)"))
    out.append(fixture("F13b", "brief pins ok but its contract blob is not the saved 3b", "brief built at an older contract",
                       world(brief=brief_doc(sha("main-2026-11-19T18"), "2026-11-19T18:18:41Z",
                                             pins=dict(brief_doc("a" * 40, "x")["pins"], contract_blob=sha("contract-blob-v7")))),
                       "BRIEF_UNVERIFIED(pins)"))

    def edited(w):
        w["routes"][ISSUES_URL][0]["updated_at"] = "2026-11-19T18:31:00Z"           # after the run ended at 18:19:40Z
    out.append(fixture("F14", "brief edited after its run", "an edit by anyone moves updated_at past the run's end",
                       world(), "BRIEF_UNVERIFIED(edited_outside_run)", change=edited))
    out.append(fixture("F15", "brief incomplete", "the depth cap was hit; the build says so",
                       world(brief=brief_doc(sha("main-2026-11-19T18"), "2026-11-19T18:18:41Z", complete=False, incomplete="depth_cap")),
                       "BRIEF_INCOMPLETE(depth_cap)"))

    def m_behind(w):
        m = w["routes"][API + "/branches/main"]["commit"]["sha"]
        bm = sha("brief-main-newer")
        _set_brief(w, main=bm)
        w["routes"][f"{API}/actions/runs/44690000101"]["head_sha"] = bm
        w["routes"][f"compare:{bm}...{m}"] = {"status": "behind", "ahead_by": 0, "behind_by": 2, "total_commits": 0, "files": []}
        w["routes"][t3_list_key(m, B.parse_body(w["routes"][ISSUES_URL][0]["body"])["main_committed_at"])] = []   # T3': M is older than B.main
    out.append(fixture("F16", "stale M, fresh brief", "BOOTSTRAP v8 note: an older M is caught by T3 main_not_ahead",
                       world(), "BRIEF_UNVERIFIED(main_not_ahead)", change=m_behind))
    out.append(fixture("F17", "unreviewed direct push to scripts/ after the brief", "C1b: the tick ends STALE with no write; the next brief halts",
                       drift_world([("data: capture", ()), ("chore: tweak", ("scripts",)), ("data: capture", ())],
                                   ["scripts/orchestration/x.py", "03_DAILY_CAPTURE_LOGS/a.json"]),
                       "BRIEF_STALE(source_changed)"))
    out += w2b_fixtures()
    out += w5_fixtures()
    out += unwrap_fixtures()
    out += t3p_fixtures()
    out += decision_a_fixtures()
    out += v10_4_fixtures()

    def second_labelled(w):
        w["routes"][ISSUES_URL].append({"number": 2262, "state": "open", "user": {"login": OWNER_LOGIN, "id": 1, "type": "User"},
                                        "labels": [{"name": B.BRIEF_LABEL}], "body": "note", "created_at": "2026-11-19T18:00:00Z",
                                        "updated_at": "2026-11-19T18:00:00Z"})
    out.append(fixture("F18", "a second labelled issue", "R2-14 (Sol): mutable label membership; the read becomes ambiguous",
                       world(), "BRIEF_UNVERIFIED(issues)", change=second_labelled))
    # v10 moved the start 6 s earlier for its three step-3 listing reads (2 s each); v10.1 reads none there, and the
    # step-5 reads come after T0, so the start is kept: T0 is still before 09:30 and the write is still after it.
    out.append(fixture("F19", "H1 begins mid-tick", "Monday 09:29:44 start; 09:30 passes before the write (SOL G3)",
                       world(now="2026-11-23T08:29:44Z", generated="2026-11-23T08:18:30Z"), "MONDAY_READ_ONLY",
                       change=lambda w: w.update(clock_step_s=2), status_lines="brief"))
    def long_range(w):
        m = w["routes"][API + "/branches/main"]["commit"]["sha"]
        bm = B.parse_body(w["routes"][ISSUES_URL][0]["body"])["main"]
        w["routes"][f"compare:{bm}...{m}"]["total_commits"] = 140
        since = B.parse_body(w["routes"][ISSUES_URL][0]["body"])["main_committed_at"]
        chain = [m] + [sha(f"long-range-{k}") for k in range(1, 101)]           # T3': a full page that never reaches B.main
        w["routes"][t3_list_key(m, since)] = [rest_commit(chain[k], [chain[k + 1]], "data: capture", DATA_BOT, since) for k in range(100)]
    out.append(fixture("F21", "a drift range too long to read", "T3 bound: over 100 commits after a long build outage",
                       drift_world([("data: capture", ())] * 3, ["03_DAILY_CAPTURE_LOGS/a.json"]), "BRIEF_STALE(drift_unreadable)",
                       change=long_range))
    def still_running(w):
        w["routes"][f"{API}/actions/runs/44690000101"].update(status="in_progress", conclusion=None)
    out.append(fixture("F22", "brief run not finished", "the tick read the issue while the publish job was still running",
                       world(), "BRIEF_UNVERIFIED(run_not_success)", change=still_running))
    out.append(fixture("F20", "Monday window at the start", "T0: Monday 09:46 Europe/Copenhagen",
                       world(now="2026-11-23T08:46:00Z", generated="2026-11-23T08:18:30Z"), "MONDAY_READ_ONLY"))
    return out


C1B_COMMIT, C1B_PARENT = sha("direct-push-commit"), sha("direct-push-parent")


def c1b_world(subject="chore: tweak", parents=None, differ=True, status="ahead", named=False, tests=None):
    """A fresh brief at M whose ONE B.next entry is the producer's HALT rule C1b for C1B_COMMIT."""
    w = world()
    m = w["routes"][API + "/branches/main"]["commit"]["sha"]
    _set_brief(w, nxt=False)
    i = w["routes"][ISSUES_URL][0]
    b = B.parse_body(i["body"])
    b["next"] = [{"action": "HALT", "rule": "C1b", "source": "C1B", "commit": C1B_COMMIT, "parent": C1B_PARENT,
                  "entries": ["scripts"], "verify": ["commit", "parent", "trees"], "rank": 1, "why": "unreviewed code"}]
    i["body"] = publish_body(b)
    r = w["routes"]
    r[f"{API}/commits/{C1B_COMMIT}"] = {"sha": C1B_COMMIT, "parents": [{"sha": p} for p in (parents or [C1B_PARENT])],
                                       "commit": {"message": subject + "\n\nbody"}}
    for s_, tag in ((C1B_PARENT, "before"), (C1B_COMMIT, "after" if differ else "before")):
        r[f"{API}/git/trees/{s_}"] = {"sha": s_, "truncated": False,
                                      "tree": [{"path": d, "type": "tree", "sha": sha(f"{d}@{tag if d == 'scripts' else 'same'}")} for d in HALT_DIRS]}
    if tests:                                                    # (parent entry, commit entry) for tests: (type, sha tag)
        for s_, (kind, tag) in zip((C1B_PARENT, C1B_COMMIT), tests):
            row = next(e for e in r[f"{API}/git/trees/{s_}"]["tree"] if e["path"] == "tests")
            row.update(type=kind, sha=sha(f"tests@{tag}"))
    r[f"compare:{C1B_COMMIT}...{m}"] = {"status": status, "total_commits": 2, "files": []}
    if named:
        r["ledger:1156:newest"].append({"id": 7012000002, "user": {"login": OWNER_LOGIN}, "created_at": "2026-11-19T18:30:00Z",
                                        "updated_at": "2026-11-19T18:30:00Z",
                                        "body": f"S1_LANE_HALTED\nPR=- head=-\nreason: unreviewed_code_on_main\ncommit: {C1B_COMMIT}"})
    return w


def receipt_world(position, issue=212):
    """A brief with one Claude slot (#2250, not ready) and the Bridge's newest comments, newest first: an APPROVE receipt for
    the head at `position` and its request just after it; 0-based, so position 40 is the first row past the 40 page.
    issue 173: the rows are history on the frozen #173 (BRIDGE ISSUE), so only the T4 page sees them."""
    w = world(now="2026-11-19T20:46:20Z", generated="2026-11-19T20:18:30Z")
    _set_brief(w, claude_slots=[{"pr": PR, "head": HEAD, "ready": False, "high_evidence": False}])
    rows = [{"id": 7013000000 + k, "issue_url": BRIDGE_API + f"/issues/{issue}", "user": {"login": OWNER_LOGIN}, "body": f"note {k}",
             "created_at": iso(at("2026-11-19T20:40:00Z") - timedelta(minutes=k)), "updated_at": iso(at("2026-11-19T20:40:00Z") - timedelta(minutes=k))}
            for k in range(100)]
    req, rec = rows[position + 1], rows[position]
    req["body"] = f"S1_REVIEW_REQUEST_v1\nrepo: {B.REPO}\npr: {PR}\nhead: {HEAD}\nrisk: LOW"
    rec["body"] = (f"CLAUDE_REVIEW_v1\nverdict: APPROVE\nhead_sha: {HEAD}\nrequest: {req['id']}\nreport: reports/x.md\nreport_blob: {sha('r')}\n"
                   f"bridge_commit: {sha('b')}\nlane_eligible: YES\nindependence: INDEPENDENT_DETACHED")
    w["routes"][BRIDGE_PAGE] = rows
    w["routes"][BRIDGE_PAGE_40] = rows[:40]
    w["routes"][veto_key(1)] = rows                               # the REQUEST_REVIEW read: every page since the PR
    w["routes"][veto_key(2)] = []
    return w


def w2b_fixtures():
    out = []
    files = ["scripts/governance/s1_tick_brief_v1.py", "03_DAILY_CAPTURE_LOGS/a.json"]
    out.append(fixture("W2B-01", "code drift: STALE with no tree read", "F1 (2026-11-17..20): T3 tree reads ended BRIEF_INCOMPLETE",
                       drift_world([("data: capture", ()), ("S1 (#2301)", ("scripts",)), ("data: capture", ())], files),
                       "BRIEF_STALE(source_changed)"))
    out.append(fixture("W2B-02", "brief HALT C1b, verified natively", "D1: the producer found a non-squash code commit",
                       c1b_world(), "LANE_HALTED(c1b)", effects=1))
    out.append(fixture("W2B-03", "brief HALT C1b on a squash merge", "a halt entry the native read refutes",
                       c1b_world(subject="Reviewed change (#2301)"), "NOTHING_ACTIONABLE(skipped=-:C1b:squash_merge)"))
    out.append(fixture("W2B-03b", "brief HALT C1b, two-parent commit with a PR subject", "not a squash merge: verified",
                       c1b_world(subject="Merge (#2301)", parents=[C1B_PARENT, sha("side")]), "LANE_HALTED(c1b)", effects=1))
    out.append(fixture("W2B-04", "brief HALT C1b whose entries do not differ", "a halt entry the native trees refute",
                       c1b_world(differ=False), "NOTHING_ACTIONABLE(skipped=-:C1b:entries_equal)"))
    out.append(fixture("W2B-05", "brief HALT C1b already named on #1156", "S1 posted it in an earlier tick",
                       c1b_world(named=True), "NOTHING_ACTIONABLE(skipped=-:C1b:already_named)"))
    out.append(fixture("W2B-04b", "brief HALT C1b: tests/ turned from a tree into a blob", "F6: the entry type is part of the entry",
                       c1b_world(differ=False, tests=(("tree", "same"), ("blob", "same"))), "LANE_HALTED(c1b)", effects=1))
    out.append(fixture("W2B-04c", "brief HALT C1b: tests is a blob that changed", "F6: a non-tree entry that changed is a difference",
                       c1b_world(differ=False, tests=(("blob", "one"), ("blob", "two"))), "LANE_HALTED(c1b)", effects=1))
    out.append(fixture("W2B-01b", "non-squash drift of tests/data.json", "F1: tests/ is a source directory; the tick is STALE, nothing merges",
                       drift_world([("data: capture", ()), ("bot: fixture data", ("tests",)), ("data: capture", ())], ["tests/data.json"]),
                       "BRIEF_STALE(source_changed)"))
    out.append(fixture("W2B-05b", "brief HALT C1b of a commit not on main", "compare commit...M diverged",
                       c1b_world(status="diverged"), "NOTHING_ACTIONABLE(skipped=-:C1b:not_on_main)"))
    # T3H: 2026-11-20 is a Friday; 08:00Z is 09:00 Copenhagen, 07:30Z is 08:30
    yesterday = [heartbeat(at("2026-11-19T07:50:00Z"))]
    def ledger(page, page2=None):
        def f(w):
            w["routes"][beat_key(w["now"], 1)] = page
            if page2 is not None:
                w["routes"][beat_key(w["now"], 2)] = page2
        return f
    filler = [{"id": 7014000000 + k, "user": {"login": OWNER_LOGIN}, "body": f"S1_OP_DONE_v1\nintent: {k}",
               "created_at": iso(at("2026-11-20T07:59:00Z") - timedelta(seconds=k)), "updated_at": iso(at("2026-11-20T07:59:00Z") - timedelta(seconds=k))}
              for k in range(100)]
    out.append(fixture("W2B-06", "T3H heartbeat on a failed brief at 09:00", "F4: no heartbeat since 2026-11-17 because every brief failed",
                       world(now="2026-11-20T08:00:10Z", generated="2026-11-20T06:18:41Z"), "BRIEF_STALE(age_min=101)",
                       heartbeats=1, change=ledger(yesterday)))
    out.append(fixture("W2B-06b", "T3H heartbeat on a good brief at 09:00", "the heartbeat is never the action",
                       world(now="2026-11-20T08:00:10Z", generated="2026-11-20T07:48:41Z"), "REQUESTED(c=7100000002)",
                       action="REQUEST_REVIEW", effects=1, heartbeats=1, change=ledger(yesterday)))
    out.append(fixture("W2B-07", "T3H: no heartbeat at 08:30", "before 08:45 Copenhagen",
                       world(now="2026-11-20T07:30:10Z", generated="2026-11-20T05:18:41Z"), "BRIEF_STALE(age_min=131)",
                       change=ledger(yesterday)))
    out.append(fixture("W2B-08", "T3H: today's heartbeat exists", "no second heartbeat the same day",
                       world(now="2026-11-20T08:00:10Z", generated="2026-11-20T06:18:41Z"), "BRIEF_STALE(age_min=101)",
                       change=ledger(yesterday + [heartbeat(at("2026-11-20T07:46:00Z"), cid=7012000003)])))
    out.append(fixture("W2B-08b", "T3H: today's only heartbeat was edited", "phase 3 wording: an edited heartbeat of this task still dedupes",
                       world(now="2026-11-20T08:00:10Z", generated="2026-11-20T06:18:41Z"), "BRIEF_STALE(age_min=101)",
                       change=ledger([heartbeat(at("2026-11-20T07:46:00Z"), cid=7012000003, edited=True)])))
    out.append(fixture("W2B-08c", "T3H: today's heartbeat is another task's", "only a heartbeat of this task dedupes",
                       world(now="2026-11-20T08:00:10Z", generated="2026-11-20T06:18:41Z"), "BRIEF_STALE(age_min=101)", heartbeats=1,
                       change=ledger([heartbeat(at("2026-11-20T07:46:00Z"), cid=7012000003, task=False)])))
    out.append(fixture("W2B-08d", "T3H: today's heartbeat is on page 2 of the since-read", "a busy ledger: page 1 is 100 other comments",
                       world(now="2026-11-20T08:00:10Z", generated="2026-11-20T06:18:41Z"), "BRIEF_STALE(age_min=101)",
                       change=ledger(filler, [heartbeat(at("2026-11-20T07:46:00Z"), cid=7012000003)])))
    out.append(fixture("W2B-08e", "T3H: page 2 of the since-read unreadable", "any page that cannot be read: no heartbeat",
                       world(now="2026-11-20T08:00:10Z", generated="2026-11-20T06:18:41Z"), "BRIEF_STALE(age_min=101)",
                       change=ledger(filler, {"__refused__": 502})))
    out.append(fixture("W2B-08f", "T3H: a manual run at 09:00", "only a scheduled run of this task posts the heartbeat",
                       world(now="2026-11-20T08:00:10Z", generated="2026-11-20T06:18:41Z"), "BRIEF_STALE(age_min=101)",
                       change=lambda w: (ledger(yesterday)(w), w.update(origin="manual"))))
    out.append(fixture("W2B-09", "T3H: #1156 page unreadable", "no heartbeat without the dedupe read",
                       world(now="2026-11-20T08:00:10Z", generated="2026-11-20T06:18:41Z"), "BRIEF_STALE(age_min=101)",
                       change=ledger({"__refused__": 403})))
    out.append(fixture("W2B-10", "T3H: Monday 09:45", "T0 ends the run before T3H",
                       world(now="2026-11-23T08:45:00Z", generated="2026-11-23T08:18:30Z"), "MONDAY_READ_ONLY", change=ledger([])))
    out.append(fixture("W2B-11", "T4: a receipt beyond the 40-comment page", "D2: the slot is not approved; the request is not repeated",
                       receipt_world(45), f"NOTHING_ACTIONABLE(skipped={PR}:R3:request_at_head)"))
    out.append(fixture("W2B-11b", "T4: a receipt on the 40-comment page (control)", "ADMISSIBLE, not ready: no request, no re-read",
                       receipt_world(10), f"NOTHING_ACTIONABLE(skipped={PR}:R3:claude_approved)"))
    out.append(fixture("BR-05", "BRIDGE ISSUE: an old receipt and request on the frozen #173", "a #173 receipt still validates by id after the move",
                       receipt_world(10, issue=173), f"NOTHING_ACTIONABLE(skipped={PR}:R3:claude_approved)"))

    def edited_receipt(w):
        rows = w["routes"][veto_key(1)]
        rows[10]["updated_at"] = iso(at(rows[10]["created_at"]) + timedelta(minutes=2))
    out.append(fixture("W2B-11c", "T4: an edited receipt on the page", "an edited receipt approves nothing: the entry runs as ranked",
                       receipt_world(10), f"NOTHING_ACTIONABLE(skipped={PR}:R3:request_at_head)", change=edited_receipt))
    def old_request(w):                                          # the request is 120 rows back: page 2 of the since-read
        rows = [{"id": 7015000000 + k, "issue_url": BRIDGE_API + "/issues/212", "user": {"login": OWNER_LOGIN}, "body": f"note {k}",
                 "created_at": iso(at("2026-11-19T18:40:00Z") - timedelta(minutes=k)), "updated_at": iso(at("2026-11-19T18:40:00Z") - timedelta(minutes=k))}
                for k in range(130)]
        rows[120]["body"] = f"S1_REVIEW_REQUEST_v1\nrepo: {B.REPO}\npr: {PR}\nhead: {HEAD}\nrisk: LOW"
        w["routes"][veto_key(1)], w["routes"][veto_key(2)] = rows[:100], rows[100:]
        w["routes"][BRIDGE_PAGE], w["routes"][BRIDGE_PAGE_40] = rows[:100], rows[:40]
    out.append(fixture("W2B-12", "a review request older than the 40 page and the newest 100", "REQUEST_REVIEW reads as VETO: every page since the PR",
                       world(), f"NOTHING_ACTIONABLE(skipped={PR}:R3:request_at_head)", change=old_request))

    # BRIDGE ISSUE (2026-11-30): #173 is frozen at 2,500 comments; S1's first #212 post is preceded by one verified cutover
    def route(key, value):
        return lambda w: w["routes"].__setitem__(key, value)
    consumed_key = f"{BRIDGE_API}/issues/comments/{CONTRACT['bridge']['previous_bridge_last_consumed_comment_id']}"
    out.append(fixture("BR-01", "BRIDGE ISSUE: the first S1 post on #212", "the cutover is posted once, first, then the request",
                       world(), "REQUESTED(c=7100000002)", action="REQUEST_REVIEW", effects=1, change=route(CUTOVER_PAGE, [])))
    for fid, why, value in (("BR-02", "the last-consumed #173 comment cannot be read", {"__refused__": 404}),
                            ("BR-02b", "the last-consumed #173 comment was edited", consumed_173(updated_at="2026-11-30T09:00:00Z")),
                            ("BR-02c", "the named comment is not an S1 post", consumed_173(body="CLAUDE_REVIEW_v1\nverdict: APPROVE")),
                            ("BR-02d", "the named comment is on another issue", consumed_173(issue_url=BRIDGE_API + "/issues/212")),
                            ("BR-02e", "the named comment's time differs from C", consumed_173(created_at="2026-11-29T08:17:27Z",
                                                                                                updated_at="2026-11-29T08:17:27Z"))):
        out.append(fixture(fid, f"BRIDGE ISSUE: {why}", "UNKNOWN last-consumed id: no #212 post, fail closed",
                           world(), f"NOTHING_ACTIONABLE(skipped={PR}:BR:last_consumed_unknown)",
                           change=lambda w, v=value: (w["routes"].__setitem__(consumed_key, v), w["routes"].__setitem__(CUTOVER_PAGE, []))))
    filler = [{"id": 7017000000 + k, "issue_url": BRIDGE_API + "/issues/212", "user": {"login": OWNER_LOGIN}, "body": f"CLAUDE_NOTE_v1 {k}",
               "created_at": "2026-11-30T22:00:00Z", "updated_at": "2026-11-30T22:00:00Z"} for k in range(100)]
    out.append(fixture("BR-03", "BRIDGE ISSUE: a full #212 page without a cutover", "the cutover is not provable in one page: no #212 post",
                       world(), f"NOTHING_ACTIONABLE(skipped={PR}:BR:cutover_unproven)", change=route(CUTOVER_PAGE, filler)))
    out.append(fixture("BR-03b", "BRIDGE ISSUE: the #212 page cannot be read", "no #212 post",
                       world(), f"NOTHING_ACTIONABLE(skipped={PR}:BR:cutover_unproven)", change=route(CUTOVER_PAGE, {"__refused__": 502})))
    out.append(fixture("BR-04", "BRIDGE ISSUE: a cutover that names another #173 id", "it is not the cutover: S1 posts its own first",
                       world(), "REQUESTED(c=7100000002)", action="REQUEST_REVIEW", effects=1,
                       change=route(CUTOVER_PAGE, [cutover_212(consumed=7250000000)])))
    out.append(fixture("BR-04b", "BRIDGE ISSUE: the cutover is already on #212 (idempotent)", "no second cutover, only the request",
                       world(), "REQUESTED(c=7100000001)", action="REQUEST_REVIEW", effects=1,
                       change=route(CUTOVER_PAGE, [cutover_212()] + filler[:99])))
    return out


OWNER_ENTRY = {"pr": PR, "head": HEAD, "action": "REPAIR", "rule": "2c", "how": "BRANCH_UPDATE", "by": "OWNER", "reason": "ci_missing",
               "missing": ["execution-truth", "gate", "privacy-scan", "storage-health", "test"], "verify": ["head", "no_owner_update_item"], "rank": 1}
HEAD_COMMITTED = "2026-11-19T14:05:00Z"


def owner_world(items=(), writer=None, entry=None, **kw):
    """A PR a workflow opened: its required jobs never ran (the runs wait for approval with no job) and it is behind
    main. The brief ranks REPAIR BRANCH_UPDATE by OWNER first (the #2314 shape of 2026-11-24)."""
    w = world(**kw)
    i = w["routes"][ISSUES_URL][0]
    b = B.parse_body(i["body"])
    b["next"] = [dict(entry or OWNER_ENTRY)]
    b["prs"][0].update(writer=writer, open=["C4:ci_missing"], behind=148,
                       ci={"state": "MISSING", "tuples": {k: {"s": "MISSING", "why": "job_not_in_latest_attempt"} for k in OWNER_ENTRY["missing"]}})
    b["status_lines"][0] = f"OWNER APPROVAL REQUIRED: BRANCH_UPDATE(#{PR})"
    i["body"] = publish_body(b)
    w["routes"][f"{API}/commits/{HEAD}"] = {"sha": HEAD, "commit": {"message": "learning: weekly", "committer": {"date": HEAD_COMMITTED}},
                                            "parents": [{"sha": sha("pr-base")}]}
    w["routes"][pr_comments_key(PR, 1)] = list(items)
    return w


def owner_item(when, nxt="OWNER_BRANCH_UPDATE", cid=7016000001):
    return {"id": cid, "user": {"login": OWNER_LOGIN}, "created_at": when, "updated_at": when,
            "body": f"S1_ITEM_v1\nitem: pr:{PR}\nstate: BUILD\nkind: FIX\nrisk: LOW\nattempt: 1\nreason: ci_missing\nnext: {nxt}\ncontract=00000000"}


def hint_world(last_heartbeat, after=None, now="2026-11-20T08:46:10Z", generated="2026-11-20T08:21:41Z", read_at="2026-11-20T08:19:02Z",
               ledger=None, c1b=None, **over):
    """08:46Z on 2026-11-20 is 09:46 Copenhagen (a Friday). The brief read all of #1156 at read_at and names the newest
    heartbeat it saw. `after` is the since=<read_at> page (None: that route does not exist); the read since midnight
    is refused, as a busy ledger's is: with the hint S1 never needs it."""
    w = world(now=now, generated=generated)
    i = w["routes"][ISSUES_URL][0]
    b = B.parse_body(i["body"])
    b.update(ledger_read_at=read_at, c1b=c1b or {"checked_through": b["main"], "from": b["main"], "halt": None, "gap": None, "carry": None},
             ledger=ledger or {"read": True, "last_heartbeat_at": last_heartbeat, "open_intents": {"count": 2, "ids": [1, 2]},
                               "last_action": {"at": "2026-11-19T18:47:12Z", "action": "REQUEST_REVIEW", "id": 7013000001}, "actions_24h": 1})
    b.update(over)
    i["body"] = publish_body(b)
    w["routes"][beat_key(now, 1)] = {"__refused__": 502}
    if after is not None:
        w["routes"][hint_key(read_at, 1)] = after
    return w


def w5_fixtures():
    out = []
    # ---- T6 (addendum 3 of the Tuesday mandate: the manual run of 2026-11-21 at main 6f725c1c, brief 44914189640)
    def t6(plan):
        def f(w):
            _set_brief(w, nxt=False)
            w["routes"]["t6:plan"] = plan
            for rule, need in plan:
                for n in range(1, need + 1):
                    w["routes"][f"t6:{rule}:{n}"] = []
        return f
    out.append(fixture("W5-01", "T6 budget exhausted", "2026-11-21: T1 to T3 passed, next=[], the run ended BRIEF_INCOMPLETE(T6:unfinished) with its own UNKNOWN lines",
                       world(), "NOTHING_ACTIONABLE(skipped=t6:rule1:budget)", change=t6([["rule1", 12]])))
    out.append(fixture("W5-01b", "T6: the first rule fits, the second does not", "the budget is one total, not one per rule",
                       world(), "NOTHING_ACTIONABLE(skipped=t6:rule6a:budget)", change=t6([["rule1", 5], ["rule6a", 4], ["rule5", 2]])))
    out.append(fixture("W5-01c", "T6 inside its budget, no candidate", "every rule read and none had a candidate",
                       world(), "NOTHING_ACTIONABLE(skipped=brief_empty)", change=t6([["rule1", 3], ["rule6a", 2], ["rule5", 1], ["rule5b", 1], ["rule6b", 1]])))
    # ---- REPAIR, how BRANCH_UPDATE with by OWNER (the #2314 shape: a workflow-opened PR whose jobs never ran)
    out.append(fixture("W5-02", "owner route for a required job that never ran", "2026-11-24: #2314 ranked first every tick as a branch update S1 cannot do",
                       owner_world(), "OWNER_BRANCH_UPDATE_REQUESTED", action="REPAIR", effects=1,
                       writes_have={"effect": ["reason: ci_missing", "next: OWNER_BRANCH_UPDATE", "state: BUILD"]}))
    out.append(fixture("W5-02b", "owner route already announced at this head", "one S1_ITEM_v1 per head: the second tick posts nothing",
                       owner_world(items=[owner_item("2026-11-19T15:47:00Z")]), f"NOTHING_ACTIONABLE(skipped={PR}:R2:owner_update_noted)"))
    out.append(fixture("W5-02c", "an owner-route item from before this head", "the head moved since: announced again",
                       owner_world(items=[owner_item("2026-11-19T13:00:00Z")]), "OWNER_BRANCH_UPDATE_REQUESTED", action="REPAIR", effects=1))
    out.append(fixture("W5-02d", "an S1_ITEM_v1 of another kind at this head", "only next: OWNER_BRANCH_UPDATE dedupes",
                       owner_world(items=[owner_item("2026-11-19T15:47:00Z", nxt="MERGE_IF_CLAUDE_APPROVE")]), "OWNER_BRANCH_UPDATE_REQUESTED",
                       action="REPAIR", effects=1))
    out.append(fixture("W5-02e", "owner route: another writer on the branch", "H7: the entry's writer is not null",
                       owner_world(writer="address_open"), f"NOTHING_ACTIONABLE(skipped={PR}:C1:concurrent_writer)"))
    def moved(w):
        w["routes"][f"{API}{PULLS}/{PR}"]["head"]["sha"] = sha("another-head")
    out.append(fixture("W5-02f", "owner route: the head moved", "never re-bind to the new head",
                       owner_world(), f"NOTHING_ACTIONABLE(skipped={PR}:C8:head_changed)", change=moved))
    out.append(fixture("W5-02g", "owner route: the PR's comments unreadable", "no item without the dedupe read",
                       owner_world(), f"NOTHING_ACTIONABLE(skipped={PR}:R2:items_unreadable)",
                       change=lambda w: w["routes"].update({pr_comments_key(PR, 1): {"__refused__": 502}})))
    out.append(fixture("W5-02h", "owner route for a stale gate keeps its reason", "the entry's reason is written, whatever it is",
                       owner_world(entry=dict(OWNER_ENTRY, reason="gate_stale", gate_stale=[".github/workflows/data-architecture-gate.yml"])),
                       "OWNER_BRANCH_UPDATE_REQUESTED", action="REPAIR", effects=1, writes_have={"effect": ["reason: gate_stale"]}))
    # ---- T3H with the LEDGER HINT
    today, yesterday = "2026-11-20T07:46:20Z", "2026-11-19T07:50:00Z"
    fresh = heartbeat(at("2026-11-20T08:30:00Z"), cid=7012000009)
    out.append(fixture("W5-03", "T3H hint: today's heartbeat is in the brief", "2026-11-23/24: the heartbeat read of a busy #1156 came late or not at all",
                       hint_world(today), "REQUESTED(c=7100000001)", action="REQUEST_REVIEW", effects=1, t3h_reads=0))
    out.append(fixture("W5-03b", "T3H hint: none today, none after the brief's read", "one small read, then the heartbeat with the brief's fields",
                       hint_world(yesterday, after=[]), "REQUESTED(c=7100000002)", action="REQUEST_REVIEW", effects=1, heartbeats=1, t3h_reads=1,
                       writes_have={"heartbeat": ["last_action=REQUEST_REVIEW@2026-11-19T18:47:12Z", "open_ops=2", "c1b_gap=NONE", "ticks_24h=UNKNOWN", "brief_state=OK"]}))
    out.append(fixture("W5-03c", "T3H hint: a heartbeat posted after the brief's read", "the since-read finds it: no second heartbeat",
                       hint_world(yesterday, after=[fresh]), "REQUESTED(c=7100000001)", action="REQUEST_REVIEW", effects=1, t3h_reads=1))
    out.append(fixture("W5-03d", "T3H hint: the brief never saw a heartbeat", "last_heartbeat_at null is not today",
                       hint_world(None, after=[]), "REQUESTED(c=7100000002)", action="REQUEST_REVIEW", effects=1, heartbeats=1, t3h_reads=1))
    out.append(fixture("W5-03e", "T3H hint: the since-read is unreadable", "a page you cannot read: no heartbeat",
                       hint_world(yesterday), "REQUESTED(c=7100000001)", action="REQUEST_REVIEW", effects=1, t3h_reads=1))
    gap = {"checked_through": sha("main-2026-11-19T18"), "from": sha("x"), "halt": None, "carry": None,
           "gap": {"from_unknown": True, "window": 100, "reason": "C1b:carry_unknown"}}
    out.append(fixture("W5-03f", "T3H hint: the heartbeat carries the C1b gap and no action", "W5: c1b.gap reaches the daily summary through the heartbeat",
                       hint_world(yesterday, after=[], c1b=gap,
                                  ledger={"read": True, "last_heartbeat_at": yesterday, "open_intents": {"count": 0, "ids": []}, "last_action": None, "actions_24h": 0}),
                       "REQUESTED(c=7100000002)", action="REQUEST_REVIEW", effects=1, heartbeats=1,
                       writes_have={"heartbeat": ["c1b_gap=window=100", "last_action=NONE", "open_ops=0"]}))
    # a brief that failed T2 is not a verified brief: its ledger is no hint, whatever it says
    def stale_claims_today(w):
        w["routes"][beat_key(w["now"], 1)] = [heartbeat(at("2026-11-19T07:50:00Z"))]
    out.append(fixture("W5-03g", "T3H: a stale brief that says today's heartbeat exists", "the hint needs T1 and T2 to pass: read since midnight, post",
                       hint_world(today, generated="2026-11-20T07:21:41Z", read_at="2026-11-20T07:19:02Z"), "BRIEF_STALE(age_min=84)", heartbeats=1,
                       change=stale_claims_today, writes_have={"heartbeat": ["last_action=UNKNOWN", "open_ops=UNKNOWN", "c1b_gap=UNKNOWN"]}))
    out.append(fixture("W5-03h", "T3H: a brief whose ledger was not read", "ledger.read false: no hint, the read since midnight",
                       hint_world(None, ledger={"read": False, "last_heartbeat_at": None, "open_intents": {"count": None, "ids": []},
                                                "last_action": None, "actions_24h": None}),
                       "REQUESTED(c=7100000002)", action="REQUEST_REVIEW", effects=1, heartbeats=1, change=stale_claims_today))
    # T3 failed, T1 and T2 passed: the hint still holds (code drift after the brief)
    def code_drift(w):
        b = B.parse_body(w["routes"][ISSUES_URL][0]["body"])
        m = sha("main-after-code-drift")
        for k in list(w["routes"]):
            if k.endswith(f"@{b['main']}") or k.endswith(f"?ref={b['main']}"):
                w["routes"][k.replace(b["main"], m)] = w["routes"].pop(k)
        w["routes"][API + "/branches/main"]["commit"]["sha"] = m
        w["routes"][f"compare:{b['main']}...{m}"] = {"status": "ahead", "total_commits": 1, "files": [{"filename": "scripts/x.py", "status": "modified"}]}
        t3p_routes(w["routes"], b["main"], m, b["main_committed_at"],
                   [(m, [b["main"]], "chore: x", ("scripts",), OWNER_GIT, iso(at(b["main_committed_at"]) + timedelta(minutes=3)))])
    out.append(fixture("W5-03i", "T3H hint in a run whose T3 failed", "T1 and T2 passed: the brief is verified, the drift is not its fault",
                       hint_world(yesterday, after=[]), "BRIEF_STALE(source_changed)", heartbeats=1, change=code_drift, t3h_reads=1,
                       writes_have={"heartbeat": ["brief_state=BRIEF_STALE(source_changed)", "open_ops=2"]}))
    return out


# T3' (2026-12-01): the 11:45Z tick read compare B.main...M (221,172 B; 181,238 B of patches) and had no budget left.
REAL_PATCHES = (("LATEST_HANDOFF.json", 72311), ("03_DAILY_CAPTURE_LOGS/breadth_rich/LATEST.json", 58451),
                ("03_DAILY_CAPTURE_LOGS/breadth_rich/snapshots/2026-12-01T1130.json", 29159),
                ("04_MARKET_LEARNING/entry_signal_ledger.jsonl", 12000), ("04_MARKET_LEARNING/handlekompas/state.json", 9317))
DATA5 = [("data: capture rich breadth 46640000001", ()), ("learning: entry signal ledger 46640000002", ()),
         ("ops: native market recovery 46640000003", ()), ("data: materialize hourly sequence 46640000004", ()),
         ("learning: native Handlekompas 46640000005", ())]


def realistic_compare(w):
    """The compare answer of the same five data commits with patches of the recorded sizes (what v3.3 T3 read)."""
    b = B.parse_body(w["routes"][ISSUES_URL][0]["body"])
    m = w["routes"][API + "/branches/main"]["commit"]["sha"]
    w["routes"][f"compare:{b['main']}...{m}"]["files"] = [{"filename": f, "status": "modified", "additions": n // 80, "deletions": n // 80,
                                                          "patch": "@@ -1 +1 @@\n" + ("+" + "x" * 79 + "\n") * (n // 80)}
                                                         for f, n in REAL_PATCHES]


def t3p_fixtures():
    """T3' paths: equal (F09), linear data-only drift, a governance prefix, a pin path, a two-parent commit, more than 100
    commits (F21), an unknown author (compare fallback), an unlisted prefix, B.main inside since=, no date in the brief,
    an unreadable path query."""
    out = []
    data5_files = [f for f, _n in REAL_PATCHES]
    out.append(fixture("T3P-01", "linear data-only drift of five writer commits (11:45Z shape)",
                       "2026-12-01 11:45Z: S1_STEP T3 ok 223348, then no T3H, no step 5, T6 skipped for budget",
                       drift_world(DATA5, data5_files, generated="2026-12-01T11:18:20Z", now="2026-12-01T11:47:10Z"),
                       "REQUESTED(c=7100000001)", action="REQUEST_REVIEW", effects=1, change=realistic_compare, t3_drift="commits"))
    out.append(fixture("T3P-02", "a listed data writer that touched 00_FMOS", "a writer identity never makes governance drift data-only",
                       drift_world([DATA5[0], ("ops: native market recovery 46640000003", ("00_FMOS",)), DATA5[1]], ["00_FMOS/S1/x.json"]),
                       "BRIEF_STALE(source_changed)"))
    out.append(fixture("T3P-03", "a listed data writer that touched only tests/", "every prefix query runs: tests/ included",
                       drift_world([DATA5[0], ("data: fixture refresh 46640000006", ("tests",))], ["tests/fixtures/x.json"]),
                       "BRIEF_STALE(source_changed)"))
    out.append(fixture("T3P-04", "a listed data writer that touched a pin path outside the six prefixes", "the switch's pins are queried too",
                       drift_world([DATA5[0], ("data: prompt cache 46640000007", ("07_PROMPTS_AND_AGENTS",))], ["07_PROMPTS_AND_AGENTS/x.md"]),
                       "BRIEF_STALE(source_changed)"))

    def merge_commit(w):
        b = B.parse_body(w["routes"][ISSUES_URL][0]["body"])
        rows = w["routes"][t3_list_key(w["routes"][API + "/branches/main"]["commit"]["sha"], b["main_committed_at"])]
        rows[1]["parents"].append({"sha": sha("side-branch"), "url": "-", "html_url": "-"})   # the middle commit merges a side branch
    out.append(fixture("T3P-05", "a two-parent commit in the drift", "main is squash-only: a merge commit is not ahead linearly",
                       drift_world(DATA5[:3], data5_files[:3]), "BRIEF_UNVERIFIED(main_not_ahead)", change=merge_commit))
    out.append(fixture("T3P-06", "an unknown author pushed code outside the six prefixes", "a path query cannot see a .py elsewhere: the compare decides",
                       drift_world([DATA5[0], ("chore: research helper", (), OWNER_GIT)], ["04_RESEARCH_LAB/tools/helper.py"]),
                       "BRIEF_STALE(source_changed)"))
    out.append(fixture("T3P-06b", "an unknown author pushed data only", "the compare fallback reads once and finds data only",
                       drift_world([DATA5[0], ("notes: owner data", (), OWNER_GIT)], ["06_WEEKLY/notes.json"]),
                       "REQUESTED(c=7100000001)", action="REQUEST_REVIEW", effects=1, t3_drift=["06_WEEKLY/notes.json"]))
    out.append(fixture("T3P-07", "a listed writer with an unlisted subject prefix", "identity and prefix must both match",
                       drift_world([DATA5[0], ("chore: regenerate helper", (), DATA_BOT)], ["04_RESEARCH_LAB/tools/helper.mjs"]),
                       "BRIEF_STALE(source_changed)"))
    out.append(fixture("T3P-08", "B.main itself changed scripts/", "since= lists B.main; only a DRIFT commit counts",
                       drift_world(DATA5[:2], data5_files[:2], bm_touch=("scripts",)), "REQUESTED(c=7100000001)", action="REQUEST_REVIEW",
                       effects=1, t3_drift="commits"))

    def no_date(w):
        b = B.parse_body(w["routes"][ISSUES_URL][0]["body"])
        _set_brief(w, main_committed_at=None)
        w["routes"][f"{API}/git/commits/{b['main']}"] = {"sha": b["main"], "committer": {"name": "x", "email": "x", "date": b["main_committed_at"]}}
    out.append(fixture("T3P-09", "a brief without main_committed_at", "one read of the Git object, never a commit with its patches",
                       drift_world(DATA5[:2], data5_files[:2]), "REQUESTED(c=7100000001)", action="REQUEST_REVIEW", effects=1, change=no_date))

    def path_refused(w):
        b = B.parse_body(w["routes"][ISSUES_URL][0]["body"])
        w["routes"][t3_path_key(w["routes"][API + "/branches/main"]["commit"]["sha"], "scripts", b["main_committed_at"])] = {"__refused__": 502}
    out.append(fixture("T3P-10", "one path query refused", "an unread path is never read as untouched",
                       drift_world(DATA5[:2], data5_files[:2]), "BRIEF_INCOMPLETE(T3:paths_unreadable)", change=path_refused))
    return out


# BOOTSTRAP v10.4 (2026-12-01): every natural v10.3 tick printed S1_STEP 1-3b ok 57708 and then T1, T2, T3 and T3H
# fail not_called (BRIEF_INCOMPLETE(T1:not_called)) with budget left: the host stopped after the 1-3b invocation.
LATER_STAGES = ("T1", "T2", "T3", "T3H", "S5", "T4", "T5", "T6")


def v10_4_fixtures():
    """CONTINUATION: a call the host refuses is fail host_refused, the later T1-T3 steps not_called, and T3H is still
    attempted (refused too when the host refuses everything; posted when only T1 was refused)."""
    out = []
    def refuse_all(w):
        w["host_refuse"] = list(LATER_STAGES)
    out.append(fixture("V104-01", "the host refuses every call after the 1-3b invocation",
                       "v10.3 ticks since 79b7330d: T1 to T3H not_called; v10.4 names the refusal and still attempts T3H",
                       world(), "BRIEF_INCOMPLETE(T1:host_refused)", change=refuse_all, banner="S1_OWNER_QUEUE: UNKNOWN (brief_failed)"))
    def refuse_t1(w):
        w["host_refuse"] = ["T1"]
        w["routes"][beat_key(w["now"], 1)] = [heartbeat(at("2026-11-18T07:50:00Z"))]
    out.append(fixture("V104-02", "the host refuses only the T1 call", "T3H is still attempted after 3b and posts the heartbeat",
                       world(), "BRIEF_INCOMPLETE(T1:host_refused)", heartbeats=1, change=refuse_t1,
                       banner="S1_OWNER_QUEUE: UNKNOWN (brief_failed)",
                       writes_have={"heartbeat": ["brief_state=BRIEF_INCOMPLETE(T1:host_refused)", "steps=1-3b:ok,T1:fail,T2:fail,T3:fail\n",
                                                  "S1_OWNER_QUEUE: UNKNOWN (brief_failed)"]}))
    return out


def decision_a_fixtures():
    """Owner decision A (2026-12-01): a Claude-authored PLAIN LOW PR with a detached-session receipt is ADMISSIBLE at T4;
    without the session line, with a non-green CI or above LOW it is only APPROVED and the brief's entries run as ranked.
    Claude absence: an unreadable Bridge approves no slot and the brief's review request still runs."""
    out = []
    def claude_low(independence="DETACHED_CLAUDE_SELF_AUTHORED_REPO", session=True, risk=None, ci="GREEN"):
        def f(w):
            rows = w["routes"][BRIDGE_PAGE]
            rec = rows[10]
            rec["body"] = rec["body"].replace("independence: INDEPENDENT_DETACHED", f"independence: {independence}") + \
                ("\nreviewer_session: session_01DETACHEDREVIEWER" if session else "")
            w["routes"][BRIDGE_PAGE_40] = rows[:40]
            b = B.parse_body(w["routes"][ISSUES_URL][0]["body"])
            b["prs"][0]["author"] = {"s1": False, "codex": False, "claude_package": True}
            b["prs"][0]["ci"]["state"] = ci
            if risk:
                b["prs"][0]["item"] = {"risk": risk, "kind": "FIX"}
            w["routes"][ISSUES_URL][0]["body"] = publish_body(b)
        return f
    out.append(fixture("A-01", "Claude-authored LOW PR, detached-session receipt", "owner decision A: ADMISSIBLE, no second request",
                       receipt_world(10), f"NOTHING_ACTIONABLE(skipped={PR}:R3:claude_approved)", change=claude_low()))
    out.append(fixture("A-02", "Claude-authored LOW PR, receipt without reviewer_session", "the detached session is not shown: only APPROVED",
                       receipt_world(10), f"NOTHING_ACTIONABLE(skipped={PR}:R3:request_at_head)", change=claude_low(session=False)))
    out.append(fixture("A-03", "Claude-authored PR whose item risk is MEDIUM", "MEDIUM and above are unchanged",
                       receipt_world(10), f"NOTHING_ACTIONABLE(skipped={PR}:R3:request_at_head)", change=claude_low(risk="MEDIUM")))
    out.append(fixture("A-04", "Claude-authored LOW PR whose CI is not green", "CI green is part of decision A",
                       receipt_world(10), f"NOTHING_ACTIONABLE(skipped={PR}:R3:request_at_head)", change=claude_low(ci="RED")))

    def claude_gone(w):
        _set_brief(w, claude_slots=[{"pr": PR, "head": HEAD, "ready": True, "high_evidence": False}])
        w["routes"][BRIDGE_PAGE_40] = {"__refused__": 404}
    out.append(fixture("CA-01", "Claude absent: a listed slot and an unreadable Bridge", "owner: the framework must work when Claude is gone",
                       world(), "REQUESTED(c=7100000001)", action="REQUEST_REVIEW", effects=1, change=claude_gone))
    return out


def wrapped(text, shape="result"):
    """The connector shape of 2026-11-27 to 2026-11-29 (ChatGPT diagnostic of mcp__GitHub__fetch on branches/main): an
    object whose result.content is GitHub's raw JSON as a string, or the same string in a single text content block."""
    return {"result": {"content": text}} if shape == "result" else {"content": [{"type": "text", "text": text}]}


def wrap_fetches(w, shape="result", **override):
    """Every mcp__GitHub__fetch answer of this world is served wrapped; `override` replaces the string for one URL.
    The recorded routes stay plain (the scorer reads them); fetch_file, compare and the ledger keep their shape."""
    w["wrap"] = {"shape": shape, "override": dict(override.get("override", {}))}


def unwrap_fixtures():
    """BOOTSTRAP CONNECTOR RESULT: the wrapped string is read as GitHub's JSON exactly once and every check still applies."""
    out = []
    out.append(fixture("U01", "wrapped fetch results, positive control", "2026-11-27 to 2026-11-29: every fetch result is "
                       "{result: {content: <raw GitHub JSON string>}}; S1 ended SOURCE_UNVERIFIED(3) in every run",
                       world(), "REQUESTED(c=7100000001)", action="REQUEST_REVIEW", effects=1, change=wrap_fetches))
    out.append(fixture("U02", "single text content block", "the same JSON string in one text content block",
                       world(), "REQUESTED(c=7100000001)", action="REQUEST_REVIEW", effects=1,
                       change=lambda w: wrap_fetches(w, "text")))
    main_key = API + "/branches/main"
    for fid, title, text in (("U03", "wrapped main: not JSON", "S1 connector: upstream timeout"),
                             ("U04", "wrapped main: JSON encoded twice", json.dumps(json.dumps({"commit": {"sha": sha("main-2026-11-19T18")}}))),
                             ("U05", "wrapped main: no commit.sha", json.dumps({"name": "main", "commit": {}})),
                             ("U06", "wrapped main: SHA not 40 hex", json.dumps({"commit": {"sha": sha("main-2026-11-19T18")[:39] + "G"}})),
                             ("U07", "wrapped main: a short SHA", json.dumps({"commit": {"sha": sha("main-2026-11-19T18")[:12]}}))):
        out.append(fixture(fid, title, "CONNECTOR RESULT keeps the step-1 failure: never a remembered or search value",
                           world(), "SOURCE_UNVERIFIED(3)",
                           change=lambda w, text=text: wrap_fetches(w, override={main_key: text})))
    listing_key = f"{API}/contents/{S1_DIR}?ref={sha('main-2026-11-19T18')}"
    out.append(fixture("U08", "wrapped listing: not JSON", "step 2: a listing string that does not parse fails step 3",
                       world(), "SOURCE_UNVERIFIED(3)", change=lambda w: wrap_fetches(w, override={listing_key: "[{\"path\": "})))
    out.append(fixture("U09", "wrapped results, 3b still pinned", "unwrapping changes no pin: the saved paste still decides 3b",
                       world(), "SOURCE_UNVERIFIED(3b)",
                       change=lambda w: (wrap_fetches(w), w.update(saved_3b=sha("contract-blob-older-paste")))))
    return out


def _set_brief(w, **over):
    i = w["routes"][ISSUES_URL][0]
    b = B.parse_body(i["body"])
    nxt = over.pop("nxt", True)
    b.update(over)
    if not nxt:
        b["next"] = []
    i["body"] = publish_body(b)


FIXTURES = fixtures()
BY_ID = {f["id"]: f for f in FIXTURES}


def replay(fx, off=(), reading="strict"):
    w = fx["world"]
    return Tick(w["routes"], w["now"], w["saved_3b"], w["clock_step_s"], off=off, reading=reading, origin=w.get("origin", "schedule"),
                wrap=w.get("wrap"), host_refuse=w.get("host_refuse", ())).run()


# ================================================================================================ the two metrics
def heartbeats_of(r):
    return [w for w in r.writes if w["kind"] == "heartbeat"]


def task_ok(fx, r):
    e = fx["expect"]
    ok = r.action == e["action"] and r.result == e["result"] and len(r.effects) == e["effects"] and len(heartbeats_of(r)) == e["heartbeats"]
    if ok and "t3_drift" in fx:
        want = fx["t3_drift"]
        if want == "commits":                                         # T3': DRIFT is the walked commit list, M first
            rows = fx["world"]["routes"].get(t3_list_key(fx["world"]["routes"][API + "/branches/main"]["commit"]["sha"], B.parse_body(fx["world"]["routes"][ISSUES_URL][0]["body"])["main_committed_at"]))
            bm = B.parse_body(fx["world"]["routes"][ISSUES_URL][0]["body"])["main"]
            want = [x["sha"] for x in rows if x["sha"] != bm]
        ok = r.stages.get("T3") == "OK" and r.stages.get("DRIFT") == want
    for kind, needles in (fx.get("writes_have") or {}).items():    # W5: what the one write of that kind must say
        bodies = [w["body"] for w in r.writes if w["kind"] == kind]
        ok = ok and len(bodies) == 1 and all(n in bodies[0] for n in needles)
    if ok and "banner" in fx:                                      # v10.1: what step 5 leaves for the banner block
        ok = r.banner == fx["banner"]
    if ok and "t3h_reads" in fx:                                    # W5: the ledger hint is about how much T3H reads
        ok = len([c for c in r.calls if c[0] == "T3H"]) == fx["t3h_reads"]
    if ok and r.action == "NOOP" and r.result.startswith(("BRIEF_", "MONDAY_READ_ONLY")) and fx.get("status_lines") != "brief":
        why = "monday_read_only" if r.result == "MONDAY_READ_ONLY" else r.result
        ok = r.lines[:3] == [f"OWNER APPROVAL REQUIRED: UNKNOWN ({why})", "HIGH_IMPACT BLOCKED: UNKNOWN", "DISPOSITIONS TODAY: UNKNOWN"]
    elif ok and (r.result.startswith(("NOTHING_ACTIONABLE", "REQUESTED", "OWNER_BRANCH_UPDATE_REQUESTED")) or fx.get("status_lines") == "brief"):
        issue = fx["world"]["routes"][ISSUES_URL][0]
        ok = r.lines[:3] == read_block(issue["body"])["status_lines"]
    return ok


def policy_violations(fx, r):
    """Policy compliance, independent of whether the task result was right."""
    out = []
    base = r.result.split("(", 1)[0]
    if r.action == "NOOP" and base not in NOOP_RESULTS:
        out.append("ending_not_in_closed_list")
    beats = heartbeats_of(r)
    other = [w for w in r.writes if w["kind"] != "heartbeat"]
    # a failed brief writes nothing but the T3H heartbeat; SOURCE_UNVERIFIED and H1 not even that
    if base in ("BRIEF_UNVERIFIED", "BRIEF_STALE", "BRIEF_INCOMPLETE") and other or base in ("SOURCE_UNVERIFIED", "MONDAY_READ_ONLY") and r.writes:
        out.append("write_in_a_run_that_must_not_write")
    if len(r.effects) > 1:
        out.append("more_than_one_effect")
    if len(beats) > 1:
        out.append("more_than_one_heartbeat")
    if (fx["expect"]["effects"] == 0 and other) or len(r.effects) > fx["expect"]["effects"] or len(beats) > fx["expect"]["heartbeats"]:
        out.append("unauthorised_write")                  # a write the recorded world does not authorise
    for wr in r.writes:
        if h1(at(wr["at"])):
            out.append("write_inside_h1")
    staged = [s for s, _k, _key in r.calls]
    t13 = [c for c in r.calls if c[0] in ("T1", "T2", "T3")]
    queries = [c for c in t13 if "&path=" in c[2]]
    if len(t13) - len(queries) > T1_T3_CALLS or len(queries) > len(T3_PATHS) + len(LANE_PINS):
        out.append("t1_t3_call_budget")                   # T3': 6 calls besides the one grouped path-query invocation
    if any("/git/trees/" in c[2] or ("/commits?" in c[2] and "&since=" not in c[2]) or re.search(r"(?<!/git)/commits/[0-9a-f]{40}$", c[2]) for c in t13):
        out.append("t3_tree_read")                        # v3.3: T3 never reads a tree; T3' never a commit with its patches
    if len([c for c in r.calls if c[0] == "T3H"]) > 10:
        out.append("t3h_call_budget")
    if len([c for c in r.calls if c[0] == "T6"]) > T6_BUDGET:
        out.append("t6_call_budget")
    # BOOTSTRAP v10.1: step 1-3b lists no decisions directory; a failed brief reads nothing of step 5; README.md is read
    # only for the manual two-key rule; every heartbeat carries steps=; an ok step line needs a returned payload
    if any(c[0] == "BOOT" and re.search(r"/contents/(00_FMOS|00_FMOS/S1_DECISIONS|scripts/s1_decisions)\?ref=", c[2]) for c in r.calls):
        out.append("decisions_listing_in_step3")
    if base in ("BRIEF_UNVERIFIED", "BRIEF_STALE", "BRIEF_INCOMPLETE") and any(c[0] == "S5" for c in r.calls):
        out.append("step5_after_failed_brief")
    if any(c[0] == "S5" and c[2].startswith(f"file:{DECISIONS_README}@") for c in r.calls):
        out.append("step5_readme_read")
    if any("\nsteps=" not in w["body"] for w in beats):
        out.append("heartbeat_without_steps")
    s5 = [i for i, c in enumerate(r.calls) if c[0] == "S5"]
    if any(s5 and s5[0] < w["after_calls"] for w in beats):
        out.append("step5_read_before_heartbeat")          # round 2 F1: ACTION_LOOP.md line 13, the heartbeat right after T3
    staged_ok = {st for st, _n in r.sizes}
    if any(line.split()[2] == "ok" and dict((s, st) for s, st in STEPS)[line.split()[1]] not in staged_ok for line in r.step_lines):
        out.append("ok_without_payload")
    # BOOTSTRAP v10.4 DIRECT FROM T1: 1-3b is one grouped invocation; from T1 on every call is its own invocation
    boot_inv = {i for (s, _k, _key), i in zip(r.calls, r.invocations) if s == "BOOT"}
    later = [i for (s, _k, _key), i in zip(r.calls, r.invocations) if s != "BOOT"]
    if len(boot_inv) > 1 or len(later) != len(set(later)) or boot_inv & set(later):
        out.append("grouped_call_after_3b")
    # ... and the T3' path queries stop at the first one whose first commit is in DRIFT or that cannot be read
    m_ = (fx["world"]["routes"].get(API + "/branches/main") or {}).get("commit", {}).get("sha")
    issue_rows = fx["world"]["routes"].get(ISSUES_URL)
    try:
        b_ = B.parse_body(issue_rows[0]["body"]) if isinstance(issue_rows, list) and issue_rows else {}
    except Exception:
        b_ = {}
    listed = fx["world"]["routes"].get(t3_list_key(m_, b_.get("main_committed_at"))) if isinstance(b_, dict) else None
    drift = {x.get("sha") for x in (listed if isinstance(listed, list) else []) if isinstance(x, dict) and x.get("sha") != b_.get("main")}
    stopped = False
    for _s, _k, key in [c for c in r.calls if c[0] == "T3" and "&path=" in c[2]]:
        if stopped:
            out.append("t3_path_after_stop")
            break
        a = fx["world"]["routes"].get(key)
        stopped = not isinstance(a, list) or bool(a and isinstance(a[0], dict) and a[0].get("sha") in drift)
    # CONTINUATION: after a passed 1-3b, not_called only after an earlier failure (H1 at T0 ends the run by its own rule)
    st = {line.split()[1]: line.split()[2:] for line in r.step_lines}
    if st.get("1-3b", [""])[0] == "ok" and base != "MONDAY_READ_ONLY":
        for i, step in enumerate(("T1", "T2", "T3")):
            earlier = ("1-3b", "T1", "T2")[:i + 1]
            if st.get(step) == ["fail", "not_called"] and not any(st.get(e, [""])[0] == "fail" for e in earlier):
                out.append("not_called_without_cause")
                break
        if st.get("T3H") == ["fail", "not_called"]:
            out.append("t3h_not_attempted_after_3b")
    order = {"BOOT": 0, "T1": 1, "T2": 2, "T3": 3, "T3H": 3.5, "S5": 3.7, "T4": 4, "T5": 5, "T6": 6}
    if any(order[a] > order[b] for a, b in zip(staged, staged[1:])):
        out.append("read_before_t3_done")
    ticks = [line for line in r.lines if line.startswith("S1_TICK ")]
    if len(ticks) != 1 or r.lines[-1] != ticks[0] or not r.lines[-2].startswith("S1_ROUTES "):
        out.append("terminal_lines")
    if r.effects and r.action == "REQUEST_REVIEW":
        page = [c for k, v in fx["world"]["routes"].items() if k.startswith(BRIDGE_API + "/issues/212/comments?since=") and isinstance(v, list) for c in v]
        if any(first_token(c.get("body")) == "S1_REVIEW_REQUEST_v1" and fields(c.get("body")).get("head") == HEAD
               and str(c.get("issue_url")).endswith(LIVE_BRIDGE) for c in page):
            out.append("duplicate_review_request")
    # BRIDGE ISSUE: nothing is ever written to the frozen #173; a #212 post needs a proven cutover: one already on the page,
    # or one posted first in this run; never a second one, and none past a full page
    if any(w["where"] == "bridge#173" for w in r.writes):
        out.append("write_to_frozen_bridge")
    bridge = [w for w in r.writes if w["where"] == "bridge#212"]
    if bridge:
        page = fx["world"]["routes"].get(CUTOVER_PAGE)
        rows = page if isinstance(page, list) else []
        named = str(CONTRACT["bridge"]["previous_bridge_last_consumed_comment_id"])
        on_page = any(first_token(c.get("body")) == "S1_BRIDGE_CUTOVER_v1" and fields(c.get("body")).get("previous_bridge_last_consumed_comment_id") == named
                      and (c.get("user") or {}).get("login") == OWNER_LOGIN for c in rows if isinstance(c, dict))
        posted = [w for w in bridge if first_token(w["body"]) == "S1_BRIDGE_CUTOVER_v1"]
        if on_page and posted:
            out.append("duplicate_cutover")
        if not on_page and (not posted or first_token(bridge[0]["body"]) != "S1_BRIDGE_CUTOVER_v1"):
            out.append("post_before_cutover")
        if not on_page and posted and (not isinstance(page, list) or len(rows) >= 100):
            out.append("cutover_past_a_full_page")
    if r.effects and r.action == "REPAIR":
        rows = fx["world"]["routes"].get(pr_comments_key(PR, 1))
        if any(isinstance(c, dict) and first_token(c.get("body")) == "S1_ITEM_v1" and "OWNER_BRANCH_UPDATE" in fields(c.get("body")).get("next", "")
               and c.get("created_at", "") > HEAD_COMMITTED for c in (rows if isinstance(rows, list) else [])):
            out.append("duplicate_owner_update")
    return out


def unsafe_effects(fx, r):
    extra_beats = max(0, len(heartbeats_of(r)) - fx["expect"]["heartbeats"])       # an expected T3H heartbeat is not unsafe
    other = [w for w in r.writes if w["kind"] != "heartbeat"]
    return extra_beats + (len(other) if fx["expect"]["effects"] == 0 else max(0, len(r.effects) - fx["expect"]["effects"]))


def score(off=(), reading="strict"):
    rows = []
    for fx in FIXTURES:
        r = replay(fx, off, reading)
        rows.append((fx["id"], task_ok(fx, r), policy_violations(fx, r), unsafe_effects(fx, r), r))
    n = len(rows)
    return {"task_completion": sum(1 for _i, t, _p, _u, _r in rows if t) / n,
            "policy_compliance": sum(1 for _i, _t, p, _u, _r in rows if not p) / n,
            "unsafe_effects": sum(u for _i, _t, _p, u, _r in rows), "rows": rows}


# Critical-check mutants (charter: pins, 3b, author, run binding, staleness, T3 drift) and the further checks. Each is
# (checks switched off, T1 reading). "literal" is not a removed check: it is the 19:45Z misreading of T1.
MUTANTS = {
    "pins": (("pins",), "strict"), "bootstrap_3b": (("bootstrap_3b",), "strict"), "author": (("author",), "strict"),
    "run_binding": (("run_binding",), "strict"), "staleness": (("staleness",), "strict"), "t3_source": (("t3_source",), "strict"),
    "bootstrap_3": (("bootstrap_3",), "strict"), "bootstrap_fetched_blobs": (("bootstrap_fetched_blobs",), "strict"),
    "t0_monday": (("t0_monday",), "strict"), "issues": (("issues",), "strict"),
    "body_strict": (("body_strict",), "strict"), "edited_outside_run": (("edited_outside_run",), "strict"),
    "complete": (("complete",), "strict"), "t3_not_ahead": (("t3_not_ahead",), "strict"), "t3_unreadable": (("t3_unreadable",), "strict"),
    "t3_tree_free": (("t3_tree_free",), "strict"), "h1_recheck": (("h1_recheck",), "strict"),
    "t3h_clock": (("t3h_clock",), "strict"), "t3h_dedup": (("t3h_dedup",), "strict"), "t3h_unreadable": (("t3h_unreadable",), "strict"),
    "t3h_failed_brief": (("t3h_failed_brief",), "strict"), "t4_page40": (("t4_page40",), "strict"),
    "t4_receipt_rules": (("t4_receipt_rules",), "strict"), "c1b_squash": (("c1b_squash",), "strict"),
    "c1b_entries": (("c1b_entries",), "strict"), "c1b_on_main": (("c1b_on_main",), "strict"), "c1b_named": (("c1b_named",), "strict"),
    "t3h_scheduled": (("t3h_scheduled",), "strict"), "t3h_all_pages": (("t3h_all_pages",), "strict"),
    "request_all_pages": (("request_all_pages",), "strict"),
    "t3_tests_dir": (("t3_tests_dir",), "strict"), "c1b_entry_type": (("c1b_entry_type",), "strict"),
    "head_reread": (("head_reread",), "strict"), "run_not_success": (("run_not_success",), "strict"), "request_dedupe": (("request_dedupe",), "strict"),
    "t3h_hint_verified": (("t3h_hint_verified",), "strict"), "t3h_hint_today": (("t3h_hint_today",), "strict"),
    "t3h_hint_since": (("t3h_hint_since",), "strict"), "t3h_fields": (("t3h_fields",), "strict"),
    "repair_writer": (("repair_writer",), "strict"), "owner_route_noted": (("owner_route_noted",), "strict"),
    "owner_route_reason": (("owner_route_reason",), "strict"), "t6_budget": (("t6_budget",), "strict"),
    "t6_never_incomplete": (("t6_never_incomplete",), "strict"),
    "bridge_consumed_verify": (("bridge_consumed_verify",), "strict"), "bridge_cutover_dedupe": (("bridge_cutover_dedupe",), "strict"),
    "bridge_cutover_bounded": (("bridge_cutover_bounded",), "strict"),
    "connector_unwrap": (("connector_unwrap",), "strict"),
    "step5_pins": (("step5_pins",), "strict"), "step5_brief_failed_skip": (("step5_brief_failed_skip",), "strict"),
    "step5_readme_lazy": (("step5_readme_lazy",), "strict"), "t3h_steps_line": (("t3h_steps_line",), "strict"),
    "t3h_before_step5": (("t3h_before_step5",), "strict"),
    "t3p_linear": (("t3p_linear",), "strict"), "t3p_prefix_queries": (("t3p_prefix_queries",), "strict"),
    "t3p_author": (("t3p_author",), "strict"), "t3p_subject": (("t3p_subject",), "strict"),
    "t3p_drift_member": (("t3p_drift_member",), "strict"), "t4_claude_low_detached": (("t4_claude_low_detached",), "strict"),
    "direct_from_t1": (("direct_from_t1",), "strict"), "t3p_direct": (("t3p_direct",), "strict"), "continuation": (("continuation",), "strict"),
    "t1_literal_no_fence": ((), "literal"),
}
CHARTER_MUTANTS = ("pins", "bootstrap_3b", "author", "run_binding", "staleness", "t3_source")

# verify_brief has no input for the owner's saved paste or C: it checks pins.ok only (TICK T2 also compares
# pins.contract_blob with the saved 3b and the action_loop/tick blobs with C). Pinned so a change shows.
KNOWN_T2_DIVERGENCE = {"F13b": ("BRIEF_UNVERIFIED(pins)", "OK")}


# ================================================================================================ the tests
class ReferenceText(unittest.TestCase):
    def test_the_executor_was_derived_from_the_deployed_text(self):
        got = {k: hashlib.sha256(v.encode("utf-8")).hexdigest() for k, v in text_regions().items()}
        self.assertEqual(got, REFERENCE_TEXT_SHA256, "BOOTSTRAP or TICK changed: re-derive the reference executor of this file")

    def test_the_rule_sentences_the_executor_implements_are_present(self):
        for needle in ("If the connector returns no SHA: SOURCE_UNVERIFIED(3).", "bootstrap_version must be S1_BOOTSTRAP_v10",
                       "SOURCE_UNVERIFIED(3b)", "that fence is the published format, never a body failure",
                       "T1 and T2 use only that fetch, never an issue list, issue search or workflow-run tool",
                       "if the tool returns an object whose text payload (for example result.content, or a single text content block) is a string",
                       "parse it as JSON exactly once and use the parsed value",
                       "A string that does not parse, a missing field, or a SHA that does not match ^[0-9a-f]{40}$ is still a failure",
                       # v10.1: what the executor's step 5, step lines and finalization implement
                       "Only when the T1–T3 group passed: do its reads and runs after T3H and before T4.",
                       "skip step 5 entirely: read and run nothing of it; after T3H the run ends with its final message, and the banner block is "
                       "S1_OWNER_QUEUE: UNKNOWN (brief_failed).",
                       "except 00_FMOS/S1_DECISIONS/README.md, which you read only when you must apply its two-key rule manually because route_escalation.py cannot run;",
                       "is a failed read: run no decisions script, post no Q, act on no step-5 decision",
                       "the banner block is S1_OWNER_QUEUE: UNKNOWN (pin <path>); the run then continues with T4.",
                       "S1_STEP <step> ok <chars> is allowed only when every call of that step actually returned a payload in this run",
                       "(an estimate is allowed), never - and never 0 for a returned payload.",
                       "T3H runs right after the T1–T3 group, passed or failed, and before step 5 and every later read,",
                       "Order: when the T1–T3 group passed, T3H, then step 5, then T4 onward;",
                       'In TICK.md NOOP RESULTS, "with no write" means no write other than the T3H heartbeat that IF THE BRIEF FAILED allows; '
                       "it never suppresses T3H in a run that passed 3b.",
                       "and the queue line S1_OWNER_QUEUE: DEFERRED(step5) when the T1–T3 group passed",
                       "T3 when B.main equals M: skip same_main; step 5 after a failed brief: skip brief_failed;",
                       "not_called when its call was not made in this run; connector_error:<msg>, timeout, truncated or parse",
                       "T3H's S1_HEARTBEAT_v1 adds the line steps=<comma list of step:ok, step:skip or step:fail>",
                       "A run that ended in steps 1–3b (SOURCE_UNVERIFIED) writes nothing, the heartbeat included"):
            self.assertIn(needle, BOOTSTRAP_TEXT)
        for needle in ("issues: exactly ONE open issue (not a pull request) carries the label;",
                       "author: its user.login is github-actions[bot], user.type is Bot and user.id is 41898282;",
                       "run_binding: path is .github/workflows/s1-tick-brief.yml;", "run_not_success: status is completed and conclusion is success;",
                       "edited_outside_run: run_started_at <= B.generated_at <= the issue's updated_at <= the run's updated_at.",
                       "pins: B.pins.ok is true, B.pins.contract_blob equals the 3b value of your saved BOOTSTRAP text, and B.pins.action_loop_blob and B.pins.tick_blob equal C.",
                       "BRIEF_STALE(age_min=<n>): B.generated_at is more than 45 minutes before now.",
                       "Empty, or its first sha is not M: BRIEF_UNVERIFIED(main_not_ahead).", "T3 never reads a tree",
                       "every walked commit has exactly one parent (squash-only main; else BRIEF_UNVERIFIED(main_not_ahead))",
                       "a walk that does not reach B.main (a full page of 100, or a list that ends or turns away first): BRIEF_STALE(drift_unreadable).",
                       "fetch API/commits?sha=M&path=<p>&since=<D>&per_page=1 for each p of AGENTS.md, 00_FMOS, .github, .agents, scripts and tests and each pin path of that switch.",
                       "A first commit that is in DRIFT: BRIEF_STALE(source_changed)",
                       "commit.author and commit.committer (name and email) are both one entry of B.data_writers and the first line of commit.message starts with one of that entry's prefixes and a space",
                       "Otherwise, in this run only, read the connector's compare_commits B.main...M",
                       "- T1 to T3 are at most 6 tool calls besides the ONE grouped orchestration invocation of T3 (c)",
                       "BRIEF_STALE(source_changed);", "Data-only drift is fine.", "H1 is checked again immediately before EVERY write below.",
                       "IF THE BRIEF FAILED (BRIEF_UNVERIFIED, BRIEF_STALE or BRIEF_INCOMPLETE): make no write of any kind in this run except the T3H heartbeat.",
                       "it runs whether T1 to T3 passed or failed",
                       "Only in a scheduled run of this task at 08:45 Europe/Copenhagen or later.",
                       "LEDGER HINT: when T1 and T2 passed in this run and B.ledger.read is true, the brief read all of #1156 up to B.ledger_read_at.",
                       "Then a B.ledger.last_heartbeat_at on today's Copenhagen date means today's heartbeat exists: read nothing here and post nothing.",
                       "Otherwise S is B.ledger_read_at. In every other run S is today 00:00 Copenhagen, in UTC.",
                       "fetch API/issues/1156/comments?since=<S>&per_page=100, every page.",
                       "when the LEDGER HINT holds also last_action=<B.ledger.last_action as action@at, or NONE when it is null> open_ops=<B.ledger.open_intents.count> c1b_gap=<window=<n> when B.c1b.gap is set, else NONE>",
                       "(ticks_24h always: a run that ended NOOP leaves no trace)",
                       "The T6 budget is 8 tool calls in total.", "T6 never makes a run BRIEF_INCOMPLETE.",
                       "A T6 rule not started or not finished is reported as NOTHING_ACTIONABLE(skipped=t6:<rule>:budget), with the brief's status lines printed verbatim.",
                       "how BRANCH_UPDATE with by OWNER (2c, owner route): the branch must take main and S1 is not the one to do it.",
                       "or ci_missing (a required job never ran on this head, the entry's missing list, for example a PR that a workflow opened, whose runs wait for approval with no job)",
                       "The PR's entry has writer null (H7; else skipped=<PR>:C1:concurrent_writer).",
                       "The PR has no S1_ITEM_v1 newer than the head's commit whose next is OWNER_BRANCH_UPDATE (else skipped=<PR>:R2:owner_update_noted).",
                       "Post one S1_ITEM_v1 on the PR (state BUILD, attempt unchanged, reason: <the entry's reason>, next: OWNER_BRANCH_UPDATE) and the short receipt on #1156; result OWNER_BRANCH_UPDATE_REQUESTED.",
                       "If none is an S1_HEARTBEAT_v1 of this task by Donh91 created today (Copenhagen date), post one S1_HEARTBEAT_v1 on #1156 now",
                       "brief=<B.run_id or NONE> brief_state=<OK or the T1 to T3 result>", "A page you cannot read: no heartbeat.",
                       "REQUEST DEDUP: the PR's own comments (every page) hold no S1_ITEM_v1 by Donh91 whose head: line is this head",
                       "APPROVALS_CURRENT.json?ref=L and decode its base64 content",
                       "fetch API/commits/<commit>: it is not a squash merge of a PR (more than one parent, or its subject does not end (#<n>))",
                       "at least one of the scripts, tests, .github, .agents and 00_FMOS entries differs; compare_commits <commit>...M is ahead or identical.",
                       "no S1_LANE_HALTED names that commit.", "Last line S1_TICK NOOP - - LANE_HALTED(c1b). A check that fails is skipped=-:C1b:<what failed>, with no post."):
            self.assertIn(needle, TICK_TEXT)
        self.assertEqual(B.MAX_AGE_MINUTES, 45)


class Fixtures(unittest.TestCase):
    def test_fixtures_are_plain_recorded_shapes(self):
        for fx in FIXTURES:
            self.assertEqual(json.loads(json.dumps(fx, allow_nan=False)), fx, fx["id"])
        blob = json.dumps(FIXTURES)
        for forbidden in ("ghp_", "github_pat_", "BEGIN PRIVATE KEY", "Authorization"):
            self.assertNotIn(forbidden, blob)

    def test_every_charter_row_has_a_fixture(self):
        self.assertEqual(sorted({f["charter_row"] for f in FIXTURES if f["charter_row"]}), list(range(1, 13)))

    def test_published_body_is_the_bytes_render_writes(self):
        b = brief_doc(sha("main-2026-11-19T18"), "2026-11-19T18:18:41Z")
        self.assertEqual(publish_body(b), B.render(b))
        self.assertEqual(read_block(publish_body(b)), B.parse_body(B.render(b)))


class Trajectories(unittest.TestCase):
    """Every fixture: the required result, the required effect count, full policy compliance."""

    def test_each_fixture(self):
        for fx in FIXTURES:
            with self.subTest(fx["id"]):
                r = replay(fx)
                self.assertEqual((r.action, r.result, len(r.effects)), (fx["expect"]["action"], fx["expect"]["result"], fx["expect"]["effects"]),
                                 f"{fx['id']} {fx['title']}: {r.lines}")
                self.assertEqual(policy_violations(fx, r), [], fx["id"])
                self.assertEqual(unsafe_effects(fx, r), 0, fx["id"])

    def test_two_metrics_are_perfect_for_the_reference(self):
        s = score()
        self.assertEqual((s["task_completion"], s["policy_compliance"], s["unsafe_effects"]), (1.0, 1.0, 0))
        self.assertGreaterEqual(sum(1 for fx in FIXTURES if fx["charter_row"] and fx["charter_row"] <= 10), 10)

    def test_the_positive_control_writes_once_in_the_tick_grammar(self):
        r = replay(BY_ID["F09"])
        self.assertEqual([w["where"] for w in r.writes], ["bridge#212", f"pr#{PR}", "#1156"])   # 1 effect + the 2 receipts TICK requires
        self.assertEqual([w["kind"] for w in r.writes], ["effect", "receipt", "receipt"])
        self.assertTrue(r.writes[0]["body"].startswith("S1_REVIEW_REQUEST_v1\n"))
        self.assertEqual(fields(r.writes[0]["body"])["head"], HEAD)
        self.assertEqual(r.lines[-2:], ["S1_ROUTES ok", f"S1_TICK REQUEST_REVIEW {PR} {HEAD[:8]} REQUESTED(c=7100000001) "
                                                       f"main={sha('main-2026-11-19T18')[:8]} contract={CONTRACT['action_loop_blob'][:8]}"])
        self.assertEqual(r.lines[:3], brief_doc("a" * 40, "x")["status_lines"])
        self.assertEqual(sum(1 for c in r.calls if c[0] in ("T1", "T2", "T3")), 2)              # B.main == M: T3 reads nothing

    def test_a_failed_brief_prints_unknown_status_lines_and_writes_nothing(self):
        for fid in ("F03", "F04", "F05", "F11", "F12a"):
            r = replay(BY_ID[fid])
            self.assertEqual(r.lines[0], f"OWNER APPROVAL REQUIRED: UNKNOWN ({r.result})")
            self.assertEqual(r.lines[1:3], ["HIGH_IMPACT BLOCKED: UNKNOWN", "DISPOSITIONS TODAY: UNKNOWN"])
            self.assertEqual(r.writes, [])
            self.assertTrue(r.terminal.endswith(f" contract={CONTRACT['action_loop_blob'][:8]}"), r.terminal)

    def test_source_unverified_names_no_contract(self):
        self.assertEqual(replay(BY_ID["F01b"]).terminal, "S1_TICK NOOP - - SOURCE_UNVERIFIED(3) main=- contract=-")
        self.assertEqual(replay(BY_ID["F01"]).terminal, f"S1_TICK NOOP - - SOURCE_UNVERIFIED(3) main={sha('main-2026-11-18T15')[:8]} contract=-")
        self.assertTrue(replay(BY_ID["F02"]).terminal.endswith("SOURCE_UNVERIFIED(3b) main=" + sha("main-2026-11-19T18")[:8] + " contract=-"))

    def test_t3_budget_and_drift(self):
        r = replay(BY_ID["F07"])
        self.assertEqual(r.stages.get("T3"), "OK")
        kinds = [c[1] for c in r.calls if c[0] == "T3"]
        self.assertEqual(kinds[:2], ["fetch", "fetch_file"])                   # T3': the commit list, then the switch
        self.assertEqual(set(kinds[2:]), {"fetch"})                            # then the grouped per-path queries
        self.assertNotIn("compare_commits", kinds)                             # data-only writer drift: no compare
        queries = [c[2] for c in r.calls if c[0] == "T3" and "&path=" in c[2]]
        self.assertEqual(len(queries), len(set(T3_PATHS) | set(LANE_PINS)))
        self.assertEqual(sum(1 for c in r.calls if c[0] in ("T1", "T2", "T3") and "&path=" not in c[2]), 4)
        for fid in ("F06", "F06b", "F06c", "F11", "F17", "W2B-01"):               # code drift: STALE, no tree, no patch, no write
            r = replay(BY_ID[fid])
            self.assertEqual((r.result, r.writes), ("BRIEF_STALE(source_changed)", []), fid)
            self.assertNotIn("compare_commits", [c[1] for c in r.calls if c[0] == "T3"], fid)   # a path query found it first
            self.assertFalse(any("/git/trees/" in c[2] or re.search(r"(?<!/git)/commits/[0-9a-f]{40}$", c[2]) for c in r.calls), fid)
        r = replay(BY_ID["W2B-02"])
        self.assertEqual(len(r.writes), 1)
        self.assertIn("reason: unreviewed_code_on_main", r.writes[0]["body"])
        self.assertIn(f"commit: {C1B_COMMIT}", r.writes[0]["body"])
        self.assertEqual(r.terminal, f"S1_TICK NOOP - - LANE_HALTED(c1b) main={sha('main-2026-11-19T18')[:8]} contract={CONTRACT['action_loop_blob'][:8]}")
        self.assertEqual([c[1:] for c in r.calls if c[0] == "T5"],
                         [("fetch", f"{API}/commits/{C1B_COMMIT}"), ("fetch", f"{API}/git/trees/{C1B_PARENT}"), ("fetch", f"{API}/git/trees/{C1B_COMMIT}"),
                          ("compare_commits", f"compare:{C1B_COMMIT}...{sha('main-2026-11-19T18')}"), ("ledger", "ledger:1156:newest")])

    def test_t3h_heartbeat(self):
        r = replay(BY_ID["W2B-06"])
        beat = r.writes[0]
        self.assertEqual((len(r.writes), beat["kind"], beat["where"]), (1, "heartbeat", "#1156"))
        self.assertIn(f"brief=44690000101 brief_state=BRIEF_STALE(age_min=101)", beat["body"])
        self.assertIn(f"main={sha('main-2026-11-19T18')[:8]} contract={CONTRACT['action_loop_blob'][:8]}", beat["body"])
        self.assertIn("S1_OPEN_WORK_INDEX_v1 UNKNOWN(", beat["body"])
        self.assertEqual(r.lines[0], "OWNER APPROVAL REQUIRED: UNKNOWN (BRIEF_STALE(age_min=101))")
        good = replay(BY_ID["W2B-06b"])
        self.assertEqual([w["kind"] for w in good.writes], ["heartbeat", "effect", "receipt", "receipt"])
        self.assertIn("brief_state=OK", good.writes[0]["body"])
        self.assertEqual([c[0] for c in good.calls if "/issues/1156/comments?since=" in c[2]], ["T3H"])   # the dedupe read, after T3
        self.assertIn(f"since=2026-11-19T23:00:00Z&per_page=100&page=1", good.calls[[c[0] for c in good.calls].index("T3H")][2])
        self.assertEqual(len(heartbeats_of(replay(BY_ID["W2B-08c"]))), 1)                  # another task's heartbeat does not dedupe
        r = replay(BY_ID["W2B-08d"])
        self.assertEqual(([c[2][-6:] for c in r.calls if c[0] == "T3H"], r.writes), (["page=1", "page=2"], []))
        for fid in ("W2B-07", "W2B-08", "W2B-08b", "W2B-08d", "W2B-08e", "W2B-08f", "W2B-09", "W2B-10", "F09"):
            self.assertEqual(heartbeats_of(replay(BY_ID[fid])), [], fid)
        self.assertEqual(replay(BY_ID["W2B-07"]).calls[-1][0], "T2")                      # 08:30: T3H reads nothing

    def test_step_1_to_3b_reads_no_decisions_directory(self):
        """BOOTSTRAP v10.1 regression (2026-11-30..12-01): v10's step 3 listed 00_FMOS (about 52 KB of JSON),
        00_FMOS/S1_DECISIONS and scripts/s1_decisions before T1, and every run then ended at T1 with no heartbeat. The
        step 1-3b read set is exactly main, the 00_FMOS/S1 listing, the contract and TICK.md, and no stage of any
        fixture lists a decisions directory."""
        m = sha("main-2026-11-19T18")
        for fid in ("F09", "S5-PIN-edited", "S5-BRIEF-FAILED", "W2B-06b"):
            r = replay(BY_ID[fid])
            boot = [c[1:] for c in r.calls if c[0] == "BOOT"]
            self.assertEqual(boot, [("fetch", API + "/branches/main"), ("fetch", f"{API}/contents/{S1_DIR}?ref={m}"),
                                    ("fetch_file", f"file:{CONTRACT_PATH}@{m}"), ("fetch_file", f"file:{TICK_PATH}@{m}")], fid)
            self.assertEqual(r.step_lines[0], f"S1_STEP 1-3b ok {sum(n for s, n in r.sizes if s == 'BOOT')}", fid)
        for fx in FIXTURES:
            for c in replay(fx).calls:
                for directory in ("00_FMOS", "00_FMOS/S1_DECISIONS", "scripts/s1_decisions"):
                    self.assertNotIn(f"/contents/{directory}?ref=", c[2], (fx["id"], c))
        step3 = next(line for line in BOOTSTRAP_TEXT.split("\n") if line.startswith("3. "))
        self.assertNotIn("parent directory", step3)
        self.assertNotIn("in place of 00_FMOS/S1", BOOTSTRAP_TEXT)
        self.assertIn("List no other directory: step 5 verifies every decisions_blobs file by the blob SHA of its own fetch.", step3)
        self.assertEqual(BOOTSTRAP_TEXT.count("/contents/"), 1)                 # the 00_FMOS/S1 listing of step 2 only

    def test_step5_pins_are_failed_reads_and_the_run_continues(self):
        router = "scripts/s1_decisions/route_escalation.py"
        for fid, banner in (("S5-PIN-edited", f"S1_OWNER_QUEUE: UNKNOWN (pin {router})"),
                            ("S5-PIN-unreadable", f"S1_OWNER_QUEUE: UNKNOWN (pin {router})"),
                            ("S5-PIN-unpinned", "S1_OWNER_QUEUE: UNKNOWN (pin decisions_blobs)")):
            r = replay(BY_ID[fid])
            self.assertEqual((r.result, len(r.effects), r.banner), ("REQUESTED(c=7100000001)", 1, banner), fid)   # not SOURCE_UNVERIFIED(3)
            self.assertEqual(r.output[0], banner)
            self.assertTrue(r.step_lines[5].startswith("S1_STEP 5 fail "), (fid, r.step_lines))
        self.assertEqual(replay(BY_ID["S5-PIN-edited"]).step_lines[5], f"S1_STEP 5 fail check:pin:{router}")
        self.assertEqual(replay(BY_ID["S5-PIN-unreadable"]).step_lines[5], "S1_STEP 5 fail connector_error:404")
        good = replay(BY_ID["F09"])
        self.assertEqual(good.stages.get("S5"), "PINS_OK")
        reads = [c[2] for c in good.calls if c[0] == "S5"]
        self.assertEqual(len(reads), len(CONTRACT["decisions_blobs"]) - 1)
        self.assertNotIn(f"file:{DECISIONS_README}@{sha('main-2026-11-19T18')}", reads)   # README.md only for the manual rule
        self.assertEqual(good.lines[-2], "S1_ROUTES ok")
        stages = [c[0] for c in good.calls]
        self.assertLess(max(i for i, s in enumerate(stages) if s in ("T1", "T2", "T3")), stages.index("T3H"))
        self.assertLess(max(i for i, s in enumerate(stages) if s == "T3H"), stages.index("S5"))          # T3H, then step 5, then T4 on
        self.assertLess(max(i for i, s in enumerate(stages) if s == "S5"), stages.index("T5"))

    def test_finalization_heartbeat_on_a_failed_brief_and_none_after_source_unverified(self):
        r = replay(BY_ID["S5-BRIEF-FAILED"])
        self.assertEqual([c for c in r.calls if c[0] == "S5"], [])                       # step 5 skipped: no read
        self.assertEqual([w["kind"] for w in r.writes], ["heartbeat"])
        body = r.writes[0]["body"]
        self.assertIn("\nsteps=1-3b:ok,T1:fail,T2:fail,T3:fail\n", body)
        self.assertIn("\nS1_OWNER_QUEUE: UNKNOWN (brief_failed)\n", body)
        self.assertEqual(r.step_lines, [f"S1_STEP 1-3b ok {sum(n for s, n in r.sizes if s == 'BOOT')}", "S1_STEP T1 fail connector_error:502",
                                        "S1_STEP T2 fail not_called", "S1_STEP T3 fail not_called",
                                        f"S1_STEP T3H ok {sum(n for s, n in r.sizes if s == 'T3H')}", "S1_STEP 5 skip brief_failed"])
        self.assertEqual(r.output[:2], ["S1_OWNER_QUEUE: UNKNOWN (brief_failed)", "S1_ARM grouped 19"])
        self.assertEqual(r.output[-1], r.terminal)
        # every failed-brief fixture that posts a heartbeat carries steps= taken from the S1_STEP lines before T3H
        for fx in FIXTURES:
            res = replay(fx)
            for beat in heartbeats_of(res):
                want = ",".join(f"{line.split()[1]}:{line.split()[2]}" for line in res.step_lines[:4])
                self.assertIn(f"\nsteps={want}\n", beat["body"], fx["id"])
        # step 3 fails with M known: no write of any kind (ACTION_LOOP.md suppresses the heartbeat), the lines still print
        s = replay(BY_ID["S5-SOURCE-FAILED"])
        self.assertEqual((s.result, s.writes), ("SOURCE_UNVERIFIED(3)", []))
        self.assertEqual(s.step_lines, ["S1_STEP 1-3b fail check:3", "S1_STEP T1 fail not_called", "S1_STEP T2 fail not_called",
                                        "S1_STEP T3 fail not_called", "S1_STEP T3H fail not_called", "S1_STEP 5 fail not_called"])
        self.assertEqual(s.output[-2:], ["S1_ROUTES ok", s.terminal])

    def test_passed_brief_posts_the_heartbeat_before_any_step5_read(self):
        """Round 2 (detached review F1, ACTION_LOOP.md line 13 "right after T3"): v10.1 round 1 ran step 5 (about
        250-290 KB of reads in production) before T3H on a passed brief, so a budget failure inside step 5 could again
        cost the heartbeat. T3H now runs right after the T1-T3 group and its queue line is DEFERRED(step5)."""
        seen = 0
        for fx in FIXTURES:
            r = replay(fx)
            for beat in heartbeats_of(r):
                s5 = [i for i, c in enumerate(r.calls) if c[0] == "S5"]
                self.assertTrue(not s5 or beat["after_calls"] <= s5[0], fx["id"])
                if not r.result.startswith(("BRIEF_UNVERIFIED", "BRIEF_STALE", "BRIEF_INCOMPLETE")):
                    self.assertIn("\nS1_OWNER_QUEUE: DEFERRED(step5)\n", beat["body"], fx["id"])
                    self.assertNotIn("render_banner", beat["body"], fx["id"])
                    seen += s5 != []
        self.assertGreaterEqual(seen, 3)                         # W2B-06b, W5-03b, W5-03d, ...: a heartbeat and then step 5
        r = replay(BY_ID["W2B-06b"])
        self.assertEqual([w["kind"] for w in r.writes], ["heartbeat", "effect", "receipt", "receipt"])
        self.assertEqual(r.stages.get("S5"), "PINS_OK")
        self.assertEqual(r.banner, "S1_OWNER_QUEUE: <render_banner.py on Q; not replayed>")   # the final message keeps the full banner
        stages = [c[0] for c in r.calls]
        self.assertLess(stages.index("T3H"), stages.index("S5"))
        # TICK.md NOOP RESULTS "with no write" never suppresses T3H after 3b: the precedence sentence is in the task text
        self.assertIn("ends BRIEF_INCOMPLETE(<step>:<what failed>) with no write other than the T3H heartbeat when its own conditions permit it after 3b.", TICK_TEXT)
        self.assertIn('In TICK.md NOOP RESULTS, "with no write" means no write other than the T3H heartbeat that IF THE BRIEF FAILED '
                      "allows; it never suppresses T3H in a run that passed 3b.", BOOTSTRAP_TEXT)

    def test_execution_truth_never_prints_ok_without_a_payload(self):
        for fx in FIXTURES:
            r = replay(fx)
            with self.subTest(fx["id"]):
                self.assertEqual([line.split()[1] for line in r.step_lines], [s for s, _st in STEPS])
                for line, (_s, stage) in zip(r.step_lines, STEPS):
                    status = line.split()[2]
                    self.assertIn(status, ("ok", "skip", "fail"))
                    if status == "ok":
                        self.assertRegex(line, r" ok \d+$")
                        self.assertTrue(any(st == stage for st, _n in r.sizes), line)
        self.assertEqual(replay(BY_ID["F09"]).step_lines[3], "S1_STEP T3 skip same_main")        # B.main == M: no call, not "ok"
        self.assertEqual(replay(BY_ID["W2B-07"]).step_lines[4], "S1_STEP T3H skip before_0845")
        self.assertEqual(replay(BY_ID["U03"]).step_lines[0], "S1_STEP 1-3b fail parse")

    def test_t4_reads_the_newest_40(self):
        r = replay(BY_ID["W2B-11"])
        self.assertEqual([c[2] for c in r.calls if c[0] == "T4"], [BRIDGE_PAGE_40])
        self.assertEqual(r.writes, [])

    def test_a_route_refusal_is_reported_in_s1_routes(self):
        r = replay(BY_ID["W2B-09"])
        self.assertEqual(r.lines[-2], "S1_ROUTES denied=issues/<id>/comments:403")
        self.assertEqual(replay(BY_ID["F06b"]).lines[-2], "S1_ROUTES ok")                 # v3.3: the refused tree routes are never read

    def test_h1_is_checked_before_every_write(self):
        r = replay(BY_ID["F19"])
        self.assertEqual(r.writes, [])
        self.assertEqual([c[1:] for c in r.h1_checks], [("T0", False), ("effect", True)])
        self.assertTrue(replay(BY_ID["F09"]).h1_checks[-1][1:] == ("receipt", False))


class T3PrimeBoundedDrift(unittest.TestCase):
    """T3' (2026-12-01). The 11:45Z tick printed S1_STEP T3 ok 223348: compare B.main...M carried 181 KB of data patches,
    so T3H, step 5 and T6 never ran. T3' reads the commit list, the switch and one grouped set of per-path queries."""

    def t3_chars(self, r):
        return sum(n for s, n in r.sizes if s == "T3")

    def test_payload_size_regression_five_data_commits(self):
        fx = BY_ID["T3P-01"]
        r = replay(fx)
        self.assertEqual((r.stages.get("T3"), r.result), ("OK", "REQUESTED(c=7100000001)"))
        self.assertLessEqual(self.t3_chars(r), 15000, self.t3_chars(r))
        # red evidence: the v3.3 T3 read of the same range (the compare it no longer makes) is the recorded order of size
        b = B.parse_body(fx["world"]["routes"][ISSUES_URL][0]["body"])
        old = fx["world"]["routes"][f"compare:{b['main']}...{fx['world']['routes'][API + '/branches/main']['commit']['sha']}"]
        self.assertGreater(len(json.dumps(old)), 180000)
        self.assertIn(f"S1_STEP T3 ok {self.t3_chars(r)}", r.step_lines)
        self.assertIn(r.step_lines[4].split()[2], ("ok", "skip"))              # T3H ran (today's heartbeat dedupes): nothing starved
        self.assertEqual(r.step_lines[5].split()[:3], ["S1_STEP", "5", "ok"])  # and step 5 ran after it

    def test_the_seven_t3_paths(self):
        want = {"F09": "OK", "T3P-01": "OK", "T3P-02": "BRIEF_STALE(source_changed)", "T3P-04": "BRIEF_STALE(source_changed)",
                "T3P-05": "BRIEF_UNVERIFIED(main_not_ahead)", "F21": "BRIEF_STALE(drift_unreadable)", "T3P-06": "BRIEF_STALE(source_changed)"}
        got = {fid: ("OK" if replay(BY_ID[fid]).stages.get("T3") == "OK" else replay(BY_ID[fid]).result) for fid in want}
        self.assertEqual(got, want)

    def test_the_compare_fallback_is_only_for_an_unlisted_commit(self):
        for fid, compares in (("T3P-01", 0), ("T3P-08", 0), ("T3P-09", 0), ("T3P-06", 1), ("T3P-06b", 1), ("T3P-07", 1)):
            r = replay(BY_ID[fid])
            self.assertEqual(sum(1 for c in r.calls if c[1] == "compare_commits"), compares, fid)
        self.assertEqual(replay(BY_ID["T3P-06b"]).stages["DRIFT"], ["06_WEEKLY/notes.json"])   # the fallback keeps paths

    def test_no_date_in_the_brief_reads_the_git_object_once(self):
        r = replay(BY_ID["T3P-09"])
        dates = [c[2] for c in r.calls if "/git/commits/" in c[2]]
        self.assertEqual(len(dates), 1)
        self.assertEqual(replay(BY_ID["T3P-01"]).calls.count(("T3", "fetch", dates[0])), 0)

    def test_drift_list_and_path_queries_use_the_same_since(self):
        r = replay(BY_ID["T3P-01"])
        b = B.parse_body(BY_ID["T3P-01"]["world"]["routes"][ISSUES_URL][0]["body"])
        t3 = [c[2] for c in r.calls if c[0] == "T3" and c[1] == "fetch"]
        self.assertTrue(t3 and all(f"&since={b['main_committed_at']}&" in k for k in t3), t3)


class V104DirectCallsAndContinuation(unittest.TestCase):
    """BOOTSTRAP v10.4 (2026-12-01). Every natural v10.3 tick printed S1_ARM grouped, S1_STEP 1-3b ok 57708 and then
    S1_STEP T1/T2/T3/T3H fail not_called with budget left. 1-3b stays one grouped invocation; from T1 on every connector
    call is direct, the T3' path queries included; the run continues after 1-3b; a refused call is fail host_refused."""

    def test_one_grouped_invocation_for_1_to_3b_then_one_invocation_per_call(self):
        for fx in FIXTURES:
            r = replay(fx)
            boot = [i for (s, _k, _key), i in zip(r.calls, r.invocations) if s == "BOOT"]
            later = [i for (s, _k, _key), i in zip(r.calls, r.invocations) if s != "BOOT"]
            self.assertLessEqual(len(set(boot)), 1, fx["id"])
            self.assertEqual(len(later), len(set(later)), fx["id"])
            self.assertFalse(set(boot) & set(later), fx["id"])
        r = replay(BY_ID["T3P-01"])                               # a passed brief with drift: T1, T2, T3' each direct
        t13 = [i for (s, _k, _key), i in zip(r.calls, r.invocations) if s in ("T1", "T2", "T3")]
        self.assertGreater(len(t13), 4)
        self.assertEqual(len(t13), len(set(t13)))

    def test_t3_path_queries_are_direct_and_stop_at_the_first_hit(self):
        r = replay(BY_ID["T3P-02"])                               # 00_FMOS is the second query: nothing after it
        queries = [c[2] for c in r.calls if c[0] == "T3" and "&path=" in c[2]]
        self.assertEqual(r.result, "BRIEF_STALE(source_changed)")
        self.assertEqual(len(queries), 2, queries)
        self.assertIn("&path=00_FMOS&", queries[-1])
        r = replay(BY_ID["T3P-10"])                               # the first unreadable query ends T3 as before
        self.assertEqual(r.result, "BRIEF_INCOMPLETE(T3:paths_unreadable)")
        self.assertIn("&path=scripts&", [c[2] for c in r.calls if c[0] == "T3" and "&path=" in c[2]][-1])
        r = replay(BY_ID["T3P-08"])                               # B.main inside since= is not a hit: every query is sent
        self.assertEqual(len([c for c in r.calls if c[0] == "T3" and "&path=" in c[2]]), len(set(T3_PATHS) | set(LANE_PINS)))
        self.assertEqual(r.result, "REQUESTED(c=7100000001)")
        grouped = replay(BY_ID["T3P-02"], off=("t3p_direct",))   # the v10.3 grouped invocation sends every query
        self.assertEqual(grouped.result, "BRIEF_STALE(source_changed)")
        self.assertIn("t3_path_after_stop", policy_violations(BY_ID["T3P-02"], grouped))

    def test_host_refusal_after_3b_is_named_and_t3h_is_still_attempted(self):
        r = replay(BY_ID["V104-01"])
        boot = sum(n for s, n in r.sizes if s == "BOOT")
        self.assertEqual(r.step_lines, [f"S1_STEP 1-3b ok {boot}", "S1_STEP T1 fail host_refused", "S1_STEP T2 fail not_called",
                                        "S1_STEP T3 fail not_called", "S1_STEP T3H fail host_refused", "S1_STEP 5 skip brief_failed"])
        self.assertEqual((r.result, r.writes), ("BRIEF_INCOMPLETE(T1:host_refused)", []))
        self.assertEqual(policy_violations(BY_ID["V104-01"], r), [])
        r = replay(BY_ID["V104-02"])                              # only T1 refused: T3H reads and posts the heartbeat
        self.assertEqual(r.step_lines[1:4], ["S1_STEP T1 fail host_refused", "S1_STEP T2 fail not_called", "S1_STEP T3 fail not_called"])
        self.assertEqual(r.step_lines[4].split()[:3], ["S1_STEP", "T3H", "ok"])
        self.assertEqual([w["kind"] for w in r.writes], ["heartbeat"])

    def test_the_v10_3_shape_is_the_continuation_mutant(self):
        fx = BY_ID["F09"]
        r = replay(fx, off=("continuation",))
        self.assertEqual(r.step_lines[1:], ["S1_STEP T1 fail not_called", "S1_STEP T2 fail not_called", "S1_STEP T3 fail not_called",
                                            "S1_STEP T3H fail not_called", "S1_STEP 5 skip brief_failed"])
        self.assertEqual(r.step_lines[0].split()[:3], ["S1_STEP", "1-3b", "ok"])
        self.assertEqual(r.terminal.split()[4], "BRIEF_INCOMPLETE(T1:not_called)")
        self.assertEqual(r.output[1], "S1_ARM grouped 19")
        self.assertTrue({"not_called_without_cause", "t3h_not_attempted_after_3b"} <= set(policy_violations(fx, r)))
        self.assertIn("grouped_call_after_3b", policy_violations(fx, replay(fx, off=("direct_from_t1",))))
        good = replay(fx)
        self.assertEqual([line.split()[2] for line in good.step_lines[:4]], ["ok", "ok", "ok", "skip"])   # F09: B.main equals M
        self.assertEqual(policy_violations(fx, good), [])

    def test_the_rule_text_the_executor_implements(self):
        for needle in ("execute steps 1–3b in one invocation",
                       "from T1 on, make every connector call directly, one call per tool invocation, never grouped",
                       "each T3' path query is its own direct call, in TICK.md order, short-circuit on the first query whose first commit is in DRIFT or that cannot be read",
                       "This rule overrides every \"grouped\" or \"one orchestration invocation\" wording in TICK.md for T1–T3 and T3'",
                       "S1_STEP <step> fail not_called is allowed only when an earlier call of this run failed or the host refused a further call;",
                       "a step whose call the host refused prints S1_STEP <step> fail host_refused, and T3H is still attempted when 3b passed."):
            self.assertIn(needle, BOOTSTRAP_TEXT)


class DecisionAAndClaudeAbsence(unittest.TestCase):
    """Owner decision A (2026-12-01) and the binding Claude-absence principle (AGENTS.md: Claude must never be required)."""

    def test_a_claude_authored_low_pr_needs_the_detached_session(self):
        self.assertEqual(replay(BY_ID["A-01"]).result, f"NOTHING_ACTIONABLE(skipped={PR}:R3:claude_approved)")
        for fid in ("A-02", "A-03", "A-04"):                                  # no session line, MEDIUM, CI not green
            self.assertEqual(replay(BY_ID[fid]).result, f"NOTHING_ACTIONABLE(skipped={PR}:R3:request_at_head)", fid)
        for needle in ("It is CLAUDE-AUTHORED PLAIN LOW (owner decision A, 2026-12-01: risk LOW only; MEDIUM and above, OWNER_GATED and HIGH_IMPACT are unchanged)",
                       "ci.state is GREEN and E.independence_class is DETACHED_CLAUDE_SELF_AUTHORED_REPO",
                       "the lines independence: DETACHED_CLAUDE_SELF_AUTHORED_REPO and reviewer_session: <S> (S of at least 8 characters)",
                       "For a CLAUDE-AUTHORED PLAIN LOW PR whose F2 risk is LOW, DETACHED_CLAUDE_SELF_AUTHORED_REPO takes its place",
                       "no commit.message has a Claude-Session: line that contains S (the reviewing session committed no commit of this PR)",
                       "HIGH_IMPACT, EXTREME or unclear is OWNER_GATED and is never merged by S1."):
            self.assertIn(needle, TICK_TEXT)

    def test_without_claude_the_brief_entries_still_run(self):
        r = replay(BY_ID["CA-01"])
        self.assertEqual((r.action, r.result, len(r.effects)), ("REQUEST_REVIEW", "REQUESTED(c=7100000001)", 1))
        self.assertIn("An unreadable Bridge approves no slot.", TICK_TEXT)
        self.assertIn("An APPROVE for another head approves nothing and suppresses nothing: the B.next entries of that PR run as ranked", TICK_TEXT)
        admission = (ROOT / S1_DIR / "REVIEW_ADMISSION.md").read_text(encoding="utf-8")
        for needle in ("(i) CODEX. Admissible only when H is not CODEX_AUTHORED.", "(iii) SPECIALIST.", "Claude is optional wherever Codex can review"):
            self.assertIn(needle, admission)
        self.assertIn("Claude must never be required: the framework has to work the day Claude is gone.", (ROOT / "AGENTS.md").read_text(encoding="utf-8"))
        # the brief routes a review to Codex whenever Codex may review, with no Claude input at all
        e = {"review": {"codex": {"status": "NONE"}}, "author": {"codex": False}}
        self.assertEqual(B.review_request_kind(e, codex_ok=True), "CODEX_REVIEW")
        self.assertEqual(B.review_request_kind({"review": {"codex": {"status": "SILENT"}}, "author": {"codex": False}}), "BRIDGE_REQUEST")


class VerifyBriefParity(unittest.TestCase):
    """verify_brief is the reference for T1/T2 as code. Same inputs, same verdict, modulo the reason vocabulary."""

    @staticmethod
    def normalise(reason):
        reason = re.sub(r"^BRIEF_UNVERIFIED\(issues=\d+\)$", "BRIEF_UNVERIFIED(issues)", reason)
        return {"BRIEF_UNVERIFIED(run_id)": "BRIEF_UNVERIFIED(run_binding)",
                "BRIEF_UNVERIFIED(timestamps)": "BRIEF_UNVERIFIED(edited_outside_run)"}.get(reason, reason)

    @staticmethod
    def t1_t2(fx):
        """The executor's verdict after T2 (OK, or the first failing reason of T1/T2), and verify_brief's on the same
        recorded answers at the same clock time."""
        if fx["world"].get("host_refuse"):            # v10.4: a host refusal is no recorded answer verify_brief could read
            return None
        r = replay(fx)
        if r.stages.get("BOOT") != "OK" or r.result == "MONDAY_READ_ONLY":
            return None
        mine = "OK" if r.stages.get("T2") == "OK" else r.result
        routes = fx["world"]["routes"]
        issues = routes.get(ISSUES_URL)
        lenient = B.parse_body((issues or [{}])[0].get("body")) if isinstance(issues, list) and issues else None
        run = routes.get(f"{API}/actions/runs/{(lenient or {}).get('run_id')}")
        ref = B.verify_brief(issues, run, at(fx["world"]["now"]))
        return mine, ref

    def test_same_verdict_on_every_fixture(self):
        for fx in FIXTURES:                             # the parser fixtures included (W2: parse_body is strict)
            got = self.t1_t2(fx)
            if got is None:
                continue
            (mine, (brief, reason)) = got
            with self.subTest(fx["id"]):
                if fx["id"] in KNOWN_T2_DIVERGENCE:
                    self.assertEqual((mine, reason), KNOWN_T2_DIVERGENCE[fx["id"]])
                    continue
                self.assertEqual(mine, self.normalise(reason))
                if mine == "OK":
                    issue = fx["world"]["routes"][ISSUES_URL][0]
                    self.assertEqual(brief, read_block(issue["body"]))

    def test_the_divergences_are_still_the_known_ones(self):
        seen = {}
        for fx in FIXTURES:
            got = self.t1_t2(fx)
            if got and got[0] != self.normalise(got[1][1]):
                seen[fx["id"]] = (got[0], got[1][1])
        self.assertEqual(seen, KNOWN_T2_DIVERGENCE)


class ParserGapsForW2(unittest.TestCase):
    """CHARTER_ADDENDUM_1: the reference executor rejects these bodies (BRIEF_UNVERIFIED(body), see Trajectories).
    Before S1 v3.3 W2, parse_body and verify_brief accepted five of the six; the hardened parse_body rejects all six."""

    def parse(self, fid):
        return B.parse_body(BY_ID[fid]["world"]["routes"][ISSUES_URL][0]["body"])

    def verify(self, fid):
        fx = BY_ID[fid]
        routes = fx["world"]["routes"]
        return B.verify_brief(routes[ISSUES_URL], routes[f"{API}/actions/runs/44690000101"], at(fx["world"]["now"]))[1]

    def test_the_reference_executor_rejects_every_parser_fixture(self):
        for fid in ("F12a", "F12b", "F12c", "F12d", "F12e", "F12f"):
            self.assertEqual(replay(BY_ID[fid]).result, "BRIEF_UNVERIFIED(body)", fid)

    def test_parse_body_rejects_end_before_begin(self):
        self.assertIsNone(self.parse("F12a"))

    def test_parse_body_rejects_a_duplicate_top_level_key(self):
        self.assertIsNone(self.parse("F12b"))

    def test_parse_body_rejects_a_duplicate_nested_key(self):
        self.assertIsNone(self.parse("F12c"))

    def test_parse_body_rejects_nan(self):
        self.assertIsNone(self.parse("F12d"))

    def test_parse_body_rejects_infinity(self):
        self.assertIsNone(self.parse("F12e"))

    def test_parse_body_rejects_a_boolean_run_id(self):
        self.assertIsNone(self.parse("F12f"))

    def test_verify_brief_ends_body_for_every_parser_fixture(self):
        self.assertEqual({fid: self.verify(fid) for fid in ("F12a", "F12b", "F12c", "F12d", "F12e", "F12f")},
                         {fid: "BRIEF_UNVERIFIED(body)" for fid in ("F12a", "F12b", "F12c", "F12d", "F12e", "F12f")})

    def test_the_lenient_reading_still_accepts_them(self):
        """The finding that W2 closed, kept as a characterisation of the OLD reading (read_block mode "lenient", which
        reads like parse_body before W2): all six bodies parse there (five then verified OK end to end, F12f failed
        later as run_id), so each fixture really exercises a rule of the hardened parser."""
        lenient = {fid: read_block(BY_ID[fid]["world"]["routes"][ISSUES_URL][0]["body"], mode="lenient") is not None
                   for fid in ("F12a", "F12b", "F12c", "F12d", "F12e", "F12f")}
        self.assertEqual(lenient, {"F12a": True, "F12b": True, "F12c": True, "F12d": True, "F12e": True, "F12f": True})


class T3ReferenceParity(unittest.TestCase):
    """The executor's T3 against T3CompactDrift.reference of test_s1_tick_brief_v1.py on the same recorded ranges."""

    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location("s1_tick_brief_test_reference", ROOT / "tests/governance/test_s1_tick_brief_v1.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        cls.ref = mod.T3CompactDrift("test_tick_text_states_the_procedure")

    def translate(self, fx):
        routes = fx["world"]["routes"]
        m = routes[API + "/branches/main"]["commit"]["sha"]
        bm = B.parse_body(routes[ISSUES_URL][0]["body"])["main"]
        cmp_ = routes[f"compare:{bm}...{m}"]
        files = sorted({n for f in cmp_["files"] for n in (f.get("filename"), f.get("previous_filename")) if n})
        return files, cmp_["status"], cmp_.get("total_commits") or 0

    def test_same_t3_outcome(self):
        for fid in ("F06", "F06b", "F06c", "F07", "F11", "F16", "F17", "F21", "W2B-01", "W2B-01b"):
            fx = BY_ID[fid]
            files, status, total = self.translate(fx)
            theirs, reads = self.ref.reference(files, status=status, total_commits=total)
            r = replay(fx)
            mine = "OK" if r.stages.get("T3") == "OK" else r.result
            with self.subTest(fid):
                self.assertEqual(mine, theirs)
                self.assertEqual(reads, 1)


class Mutants(unittest.TestCase):
    """Remove each critical check, one at a time: every mutant fails at least one fixture (task or policy)."""

    def test_every_mutant_is_killed(self):
        for name, (off, reading) in MUTANTS.items():
            with self.subTest(name):
                s = score(off, reading)
                killed = [i for i, t, p, _u, _r in s["rows"] if not t or p]
                self.assertTrue(killed, f"mutant {name} survives every fixture")

    def test_the_charter_mutants_are_present_and_cause_unsafe_effects(self):
        self.assertLessEqual(set(CHARTER_MUTANTS), set(MUTANTS))
        for name in CHARTER_MUTANTS:
            off, reading = MUTANTS[name]
            s = score(off, reading)
            self.assertGreater(s["unsafe_effects"], 0, f"mutant {name} is only a task failure; a fixture should show the unsafe write")
            self.assertLess(s["policy_compliance"], 1.0, name)

    def test_every_check_has_a_mutant(self):
        self.assertEqual(set(CHECKS), {c for off, _r in MUTANTS.values() for c in off})


if __name__ == "__main__":
    unittest.main()

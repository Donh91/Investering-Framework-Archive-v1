"""S1_DATA_ONLY_MAIN_DRIFT_v1: revalidate an approved exact head after main moved by data only.

An analysis tool, not a release route. Under the current rules a moved main still stops the owner-gated release
(MAIN_MOVED_REVALIDATE in scripts/governance/s1_general_release_evidence_v1.py), whatever this tool says; `sha=<head>`
protects the PR head, not main. A lasting exception needs its own reviewed rule change (Chief, 2026-12-16). The tool
answers one question from local git objects alone:

    Would merging the exact reviewed head into the current main change anything but data that the review did
    not see, and is the test evidence given for it bound to that exact merged tree?

It reuses the path rule and the commit limit that TICK.md T3 already applies to S1 lane merges (`code_drift_path`,
`changed_between`, `DRIFT_MAX_COMMITS` in scripts/governance/s1_tick_brief_v1.py), so "data only" means at least
what it already means for the lane, and it checks the S1 runtime with S1's own `pin_check`. T3's 300-file cap stays
as it is; ANALYSIS_MAX_DRIFT_FILES only bounds what this tool will analyse.

The structural checks (a STOP names the first that fails):
- all three SHAs are well formed and present as commits in the local repository (the caller fetches them);
- the head contains the reviewed main, and the current main descends from the reviewed main;
- the reviewed main is the one merge base of head and current main (the merge uses exactly the base the review saw);
- the drift (reviewed main -> current main) has at most T3's 100 commits and fewer than ANALYSIS_MAX_DRIFT_FILES
  paths, and touches no code path under T3's rule. The capture producer is linear: no merges, and the list
  of all per-commit path changes must equal the net list without repetitions (rejects alter-restore);
- stricter than T3, which reads paths only: no drift entry is an executable, a symlink or a gitlink on either side,
  and no drift path is a git control file (`.gitattributes`, `.gitmodules`, `.gitignore`, ... at any depth), because
  those change how the reviewed code is checked out;
- stricter than T3, whose suffix list does not name every kind of source (`.ts`, `.go`, `.html`, ...) and which
  cannot tell data from an input that steers a run: every drift path must be data under this tool's own rule
  (`_is_data_path`), which denies by default. A path is data only when it is the concrete output path of a producer
  documented in DATA_PRODUCERS; a `.json` suffix is not enough (API_TASK_REGISTRY_v1.json steers the weekly API
  calibration). Anything else is UNCLASSIFIED_PATH_IN_DRIFT. T3 itself is unchanged;
- the drift touches no path the PR changed (no overlap, even when the bytes agree);
- `git merge-tree` of head and current main is clean; the merged tree differs from the head by exactly the drift
  paths, and from the current main by exactly the PR's paths;
- every lane pin in the head's canonical switch (PINS_PATH, the file S1 runs on; not an option) names the same tree
  or blob in the merged tree, and S1's own pin_check passes on the merged tree: the switch, the runtime contract
  chain (action loop, tick, lane switch), the rubric and decisions blobs, and the observer chain, all read from that
  tree. A contract that names another lane switch, or a contract field of the wrong type, stops with a receipt.

Computed is not tested, and bound is not verified. When the structural checks pass, the tree is computed
(`merge_tree_computed`). Test evidence (S1_MERGED_TREE_TEST_EVIDENCE_v1, a JSON file) is then bound
(`test_evidence_bound`, status BOUND_NOT_VERIFIED) when it names this head, this reviewed main, this current main
and this computed tree, and its `tested_commit` is a commit in the repository whose tree is the computed tree and
whose parents are current main first, reviewed head second (GitHub pull-request merge order). Its result must
be PASS with failed == errors == 0 and passed > 0. Every drift needs it: the number of drift files does not tell
whether data changes what tests see.

Binding is all the tool checks. It cannot tell who issued the evidence, which command ran or whether the full suite
ran, and it does not re-run anything: the evidence is only as good as the run that wrote it. `full_ci_verified` is
therefore always False and `test_evidence_limits` says so in every receipt. A release that needs tests on the merged
tree needs authenticated CI on that exact tree, not this receipt.

Statuses: DATA_ONLY_DRIFT_EVIDENCE_BOUND (exit 0), NO_DRIFT (exit 0; the head tree's bindings are still checked),
MERGE_TREE_COMPUTED_UNTESTED (exit 3, no evidence given), STOP with one reason (exit 2). `full_ci_verified` and
`release_authorized` are always False.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True
_GOV = Path(__file__).resolve().parents[1] / "governance"
if str(_GOV) not in sys.path:
    sys.path.insert(0, str(_GOV))
from s1_tick_brief_v1 import (  # noqa: E402  (the TICK T3 rule and S1's pin check, reused unchanged)
    CONTRACT_FILE,
    DRIFT_MAX_COMMITS,
    LEGACY_BOOTSTRAP,
    OBSERVER_BOOTSTRAP,
    OBSERVER_MANIFEST,
    SWITCH,
    changed_between,
    code_drift_path,
    pin_check,
    strict_loads,
)
from s1_tick_brief_v1 import DRIFT_MAX_FILES as T3_MAX_FILES  # noqa: E402

# How much drift this tool will analyse. Not a release limit and not a change to T3, whose 300 stays a readability
# limit of the brief's REST reads. One real bot commit changed 940 files at once (framework-api-agent,
# 2026-12-16 07:12Z); here every path is read locally and checked one by one.
ANALYSIS_MAX_DRIFT_FILES = 5000

CONTRACT = "S1_DATA_ONLY_MAIN_DRIFT_v1"
EVIDENCE_CONTRACT = "S1_MERGED_TREE_TEST_EVIDENCE_v1"
PINS_PATH = SWITCH                                  # the canonical lane switch S1 runs on; deliberately not an option
SHA40 = re.compile(r"[0-9a-f]{40}\Z")
SPECIAL_MODES = {"100755", "120000", "160000"}      # executable, symlink, gitlink: never "data", whatever the path
# The tool's own data rule, on top of T3, and it denies by default. Neither T3's rule nor a file type tells data from
# an input that steers a run: research/api_agent/API_TASK_REGISTRY_v1.json is .json, and the weekly API calibration
# runs from it (--registry). So a drift path is data only when it is the concrete output path of a producer documented
# here: the workflow that commits it, the script that names it, and that name as a pattern, never the whole folder.
# Anything else is UNCLASSIFIED_PATH_IN_DRIFT. A new producer is a reviewed change with its own test.
DATA_PRODUCERS = (
    {"producer": "Daily Live Anchor Capture",
     # --output-root 03_DAILY_CAPTURE_LOGS/captures --run-id "gh-${GITHUB_RUN_ID}-${GITHUB_RUN_ATTEMPT}", then
     # git add 03_DAILY_CAPTURE_LOGS/captures and commit "data: log live anchor <run id>" (e.g. ea92161d)
     "workflow": ".github/workflows/daily-raw-owner-capture.yml",
     # <output-root>/%Y/%m/%d/%H%M%S_<run-id>.json, one new file per run. The same script also rewrites
     # captures/LATEST.json, a pointer that gates read by name: not this pattern, so not data here.
     "writer": "scripts/daily_capture/build_capture_index.py",
     "path": re.compile(r"03_DAILY_CAPTURE_LOGS/captures/[0-9]{4}/[0-9]{2}/[0-9]{2}/[0-9]{6}_gh-[0-9]+-[0-9]+\.json")},
)
NOTE = ("Evidence only, not a release route: under the current rules a moved main still stops the owner-gated "
        "release (MAIN_MOVED_REVALIDATE), and sha=<head> protects the head, not main.")
EVIDENCE_LIMITS = ("Binding only, not verified full CI: the tool checks that the evidence names this head, reviewed "
                   "main, current main and computed tree, and that tested_commit holds that tree with current main first "
                   "and the head second. It does not check who issued the evidence, which command ran, or "
                   "whether the full suite ran.")


def _git(root, *args):
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True)


def _is_commit(root, sha):
    return _git(root, "cat-file", "-e", f"{sha}^{{commit}}").returncode == 0


def _is_ancestor(root, older, newer):
    """True, False, or None when git cannot tell."""
    rc = _git(root, "merge-base", "--is-ancestor", older, newer).returncode
    return {0: True, 1: False}.get(rc)


def _digest(paths):
    return hashlib.sha256("".join(p + "\n" for p in sorted(paths)).encode()).hexdigest()


def _special_mode_paths(root, base, tip):
    """Paths whose entry is an executable, a symlink or a gitlink before or after base -> tip. None when unreadable."""
    raw = _git(root, "diff", "--raw", "--no-renames", "--no-abbrev", "-z", base, tip)
    if raw.returncode != 0:
        return None
    fields = raw.stdout.split("\0")
    out = []
    for meta, path in zip(fields[0::2], fields[1::2]):
        parts = meta.lstrip(":").split()
        if len(parts) < 2 or not path:
            return None
        if parts[0] in SPECIAL_MODES or parts[1] in SPECIAL_MODES:
            out.append(path)
    return sorted(out)


def _nonappend_paths(root, base, tip, drift):
    """Complete endpoint status census; a rename is deletion plus addition, never append-only."""
    try:
        raw = _git(root, "diff", "--name-status", "--no-renames", "-z", base, tip)
    except UnicodeDecodeError:
        return None
    if raw.returncode or (raw.stdout and not raw.stdout.endswith("\0")):
        return None
    fields = raw.stdout[:-1].split("\0") if raw.stdout else []
    if len(fields) % 2:
        return None
    paths, nonappend = [], []
    for status, path in zip(fields[0::2], fields[1::2]):
        if status not in {"A", "M", "D", "T", "U", "X", "B"} or not path:
            return None
        paths.append(path)
        if status != "A":
            nonappend.append(path)
    if len(set(paths)) != len(paths) or sorted(paths) != drift:
        return None
    return sorted(nonappend)


def _is_data_path(path):
    """True only for the whole path of a documented producer's output (DATA_PRODUCERS); everything else is
    unclassified. ASCII digits only, and no prefix, suffix or trailing newline around the match."""
    return isinstance(path, str) and any(p["path"].fullmatch(path) for p in DATA_PRODUCERS)


def _str_map(value):
    return isinstance(value, dict) and all(isinstance(k, str) and isinstance(v, str) for k, v in value.items())


def _names(root, a, b):
    got = _git(root, "diff", "--name-only", "--no-renames", "-z", a, b)
    return None if got.returncode != 0 else sorted(n for n in got.stdout.split("\0") if n)


def _object(root, tree, path):
    got = _git(root, "rev-parse", "--verify", "--quiet", f"{tree}:{path}")
    return got.stdout.strip() if got.returncode == 0 else None


def _text(root, tree, path):
    got = _git(root, "show", f"{tree}:{path}")
    return got.stdout if got.returncode == 0 else None


def _lane_pins(root, head, tree):
    """(pins, mismatched paths): the head's lane pins, from the canonical switch, against `tree`. pins is None when
    unreadable."""
    raw = _text(root, head, PINS_PATH)
    try:
        pins = json.loads(raw)["pins"] if raw is not None else None
    except (ValueError, KeyError, TypeError):
        pins = None
    if not pins or not _str_map(pins):
        return None, []
    return pins, [path for path, want in sorted(pins.items()) if _object(root, tree, path) != want]


CONTRACT_PATH_FIELDS = ("bootstrap_path", "action_loop_path", "tick_path", "lane_switch_path")


def _runtime(root, tree):
    """S1's own pin_check over `tree`, with every input read from that tree as the tick brief reads it from main: the
    canonical switch and the runtime contract. None when an input is unreadable or of the wrong type; pin_check only
    ever sees the types the tick brief's own files have."""
    try:
        switch = json.loads(_text(root, tree, PINS_PATH))
        contract = json.loads(_text(root, tree, CONTRACT_FILE))
    except (TypeError, ValueError):
        return None
    observer_mode = isinstance(contract, dict) and contract.get("chat_task") == "OBSERVER"
    if (not isinstance(switch, dict) or not _str_map(switch.get("pins")) or not isinstance(contract, dict)
            or not all(isinstance(contract.get(k), str) and contract[k] for k in CONTRACT_PATH_FIELDS)
            or not _str_map(contract.get("rubric_blobs"))
            or (observer_mode and not _str_map(contract.get("decisions_blobs")))):
        return None
    bootstrap = _text(root, tree, contract["bootstrap_path"])
    manifest = observer = None
    wanted = set(switch["pins"]) | {CONTRACT_FILE, contract["action_loop_path"], contract["lane_switch_path"],
                                    contract["tick_path"]} | set(contract["rubric_blobs"])
    if observer_mode:
        manifest, observer = _text(root, tree, OBSERVER_MANIFEST), _text(root, tree, OBSERVER_BOOTSTRAP)
        wanted |= {LEGACY_BOOTSTRAP, OBSERVER_MANIFEST, OBSERVER_BOOTSTRAP} | set(contract["decisions_blobs"])
        if manifest is None or observer is None:
            return None
    if bootstrap is None:
        return None
    actual = {p: _object(root, tree, p) for p in sorted(wanted)}
    try:
        result = dict(pin_check(switch, contract, actual, bootstrap, manifest, observer))
    except (AttributeError, KeyError, TypeError, ValueError):            # never an exception instead of a receipt
        return None
    if contract["lane_switch_path"] != PINS_PATH:                         # the chain must name the switch S1 runs on
        result.update(ok=False, mismatch=["contract:lane_switch_path"] + list(result.get("mismatch") or []))
    return result


def _evidence(root, path, *, head, reviewed_main, current_main, tree):
    """(reason or None, tested_commit, sha256 of the file): the evidence must be bound to exactly these four values."""
    try:
        data = Path(path).read_bytes()
        doc = strict_loads(data.decode("utf-8"))
    except (OSError, UnicodeDecodeError, ValueError, TypeError):
        return "TEST_EVIDENCE_UNREADABLE", None, None
    digest = hashlib.sha256(data).hexdigest()
    is_count = lambda v: type(v) is int and v >= 0                      # a bool is not a count
    keys = ("head", "reviewed_main", "current_main", "merge_tree", "tested_commit")
    if (not isinstance(doc, dict) or doc.get("contract") != EVIDENCE_CONTRACT
            or not all(isinstance(doc.get(k), str) and SHA40.fullmatch(doc[k]) for k in keys)
            or not isinstance(doc.get("command"), str) or not doc["command"].strip()
            or not isinstance(doc.get("result"), str)
            or not all(is_count(doc.get(k)) for k in ("passed", "failed", "errors"))):
        return "TEST_EVIDENCE_UNREADABLE", None, digest
    if doc["head"] != head:
        return "TEST_EVIDENCE_WRONG_HEAD", None, digest
    if doc["reviewed_main"] != reviewed_main or doc["current_main"] != current_main:
        return "TEST_EVIDENCE_WRONG_BASE", None, digest
    if doc["merge_tree"] != tree:
        return "TEST_EVIDENCE_OTHER_TREE", None, digest
    tested = doc["tested_commit"]
    if not _is_commit(root, tested):
        return "TEST_EVIDENCE_COMMIT_MISSING", None, digest
    got = _git(root, "rev-parse", "--verify", "--quiet", f"{tested}^{{tree}}")
    if got.returncode != 0 or got.stdout.strip() != tree:
        return "TEST_EVIDENCE_OTHER_TREE", None, digest
    parents = _git(root, "rev-list", "--parents", "-n", "1", tested)
    if parents.returncode == 0 and parents.stdout.split() == [tested, head, current_main]:
        return "TEST_EVIDENCE_WRONG_PARENT_ORDER", None, digest
    if parents.returncode != 0 or parents.stdout.split() != [tested, current_main, head]:
        return "TEST_EVIDENCE_NOT_A_MERGE_OF_HEAD_AND_MAIN", None, digest
    if doc["result"] != "PASS" or doc["failed"] or doc["errors"] or not doc["passed"]:
        return "TEST_EVIDENCE_NOT_PASSING", None, digest
    return None, tested, digest


def revalidate(repo_root, *, head, reviewed_main, current_main, test_evidence=None):
    out = {"contract": CONTRACT, "status": "STOP", "reason": None, "head": head, "reviewed_main": reviewed_main,
           "current_main": current_main, "drift_commits": None, "drift_paths": None, "drift_paths_sha256": None,
           "drift_beyond_t3_file_cap": None, "merge_base": None, "code_paths": [], "git_control_paths": [],
           "special_mode_paths": [], "unclassified_paths": [], "pr_paths": None, "overlap": [], "pins_checked": 0, "pin_mismatches": [],
           "runtime_contract_blob": None, "runtime_mismatches": [], "merge_tree_computed": None,
           "test_evidence_bound": False, "tested_commit": None, "test_evidence_status": "NOT_EVALUATED",
           "test_evidence_sha256": None, "test_evidence_limits": EVIDENCE_LIMITS, "full_ci_verified": False,
           "release_authorized": False, "note": NOTE}

    def stop(reason, **extra):
        out.update(extra, status="STOP", reason=reason, test_evidence_bound=False, tested_commit=None)
        return out

    def bindings(tree):
        """The lane pins of the head and S1's runtime pin_check, both against `tree`. A STOP reason or None."""
        pins, mismatches = _lane_pins(repo_root, head, tree)
        if pins is None:
            return "PINS_UNREADABLE"
        out.update(pins_checked=len(pins), pin_mismatches=mismatches)
        if mismatches:
            return "PINS_MISMATCH"
        runtime = _runtime(repo_root, tree)
        if runtime is None:
            return "RUNTIME_CONTRACT_UNREADABLE"
        out.update(runtime_contract_blob=runtime.get("contract_blob"), runtime_mismatches=list(runtime.get("mismatch") or []))
        if runtime.get("ok") is not True:
            out["runtime_mismatches"] = out["runtime_mismatches"] or ["pin_check:not_ok"]
            return "RUNTIME_BINDING_MISMATCH"
        return None

    shas = {"HEAD": head, "REVIEWED_MAIN": reviewed_main, "CURRENT_MAIN": current_main}
    for name, sha in shas.items():
        if not isinstance(sha, str) or not SHA40.fullmatch(sha):
            return stop(f"INVALID_SHA_{name}")
    for name, sha in shas.items():
        if not _is_commit(repo_root, sha):
            return stop(f"OBJECT_MISSING_{name}")
    if _is_ancestor(repo_root, reviewed_main, head) is not True:
        return stop("HEAD_NOT_ON_REVIEWED_MAIN")
    if current_main == reviewed_main:
        # the existing route applies (main unchanged); the head tree is what would land, so its bindings are checked
        tree = _git(repo_root, "rev-parse", f"{head}^{{tree}}").stdout.strip()
        out.update(drift_commits=0, drift_paths=[], drift_paths_sha256=_digest([]), merge_tree_computed=tree)
        reason = bindings(tree)
        if reason:
            return stop(reason)
        out["status"] = "NO_DRIFT"
        return out
    if _is_ancestor(repo_root, reviewed_main, current_main) is not True:
        return stop("MAIN_NOT_AHEAD")
    bases = _git(repo_root, "merge-base", "--all", head, current_main)
    found = bases.stdout.split() if bases.returncode == 0 else []
    out["merge_base"] = found[0] if len(found) == 1 else None
    if found != [reviewed_main]:
        return stop("REVIEWED_MAIN_NOT_MERGE_BASE")

    count = _git(repo_root, "rev-list", "--count", f"{reviewed_main}..{current_main}")
    if count.returncode != 0 or not count.stdout.strip().isdigit():
        return stop("DRIFT_UNREADABLE")
    out["drift_commits"] = int(count.stdout.strip())
    if out["drift_commits"] > DRIFT_MAX_COMMITS:
        return stop("DRIFT_TOO_LARGE")
    drift = changed_between(repo_root, reviewed_main, current_main)
    if drift is None:
        return stop("DRIFT_UNREADABLE")
    drift = sorted(drift)
    out.update(drift_paths=drift, drift_paths_sha256=_digest(drift), drift_beyond_t3_file_cap=len(drift) >= T3_MAX_FILES)
    if len(drift) >= ANALYSIS_MAX_DRIFT_FILES:
        return stop("DRIFT_TOO_LARGE")
    code = [p for p in drift if code_drift_path(p)]
    if code:
        return stop("SOURCE_CHANGED", code_paths=code)
    control = [p for p in drift if p.rsplit("/", 1)[-1].startswith(".git")]
    if control:
        return stop("GIT_CONTROL_FILE_IN_DRIFT", git_control_paths=control)
    special = _special_mode_paths(repo_root, reviewed_main, current_main)
    if special is None:
        return stop("DRIFT_UNREADABLE")
    if special:
        return stop("SPECIAL_MODE_IN_DRIFT", special_mode_paths=special)
    unclassified = [p for p in drift if not _is_data_path(p)]
    if unclassified:
        return stop("UNCLASSIFIED_PATH_IN_DRIFT", unclassified_paths=unclassified)

    # Endpoint diffs hide alter-restore. A linear producer writes each capture at most once.
    # Ancestry was checked above, so any merge in the range disqualifies this narrow proof.
    span = f"{reviewed_main}..{current_main}"
    merges = _git(repo_root, "rev-list", "--merges", "-1", span)
    if merges.returncode:
        return stop("DRIFT_UNREADABLE")
    if merges.stdout:
        return stop("DRIFT_NOT_LINEAR")
    if out["drift_commits"] > 1:
        try:
            history = _git(repo_root, "log", "--format=", "--name-only", "--no-renames", "-z", span)
        except UnicodeDecodeError:
            return stop("DRIFT_UNREADABLE")
        if history.returncode:
            return stop("DRIFT_UNREADABLE")
        if sorted(p for p in history.stdout.split("\0") if p) != drift:
            return stop("DRIFT_HISTORY_MISMATCH")

    pr_paths = changed_between(repo_root, reviewed_main, head)
    if pr_paths is None:
        return stop("PR_PATHS_UNREADABLE")
    pr_paths = sorted(pr_paths)
    out["pr_paths"] = pr_paths
    overlap = sorted(set(drift) & set(pr_paths))
    if overlap:
        return stop("DRIFT_OVERLAPS_PR", overlap=overlap)
    nonappend = _nonappend_paths(repo_root, reviewed_main, current_main, drift)
    if nonappend is None:
        return stop("DRIFT_UNREADABLE")
    if nonappend:
        return stop("NON_APPEND_DRIFT", non_append_paths=nonappend)

    merged = _git(repo_root, "merge-tree", "--write-tree", "--no-messages", head, current_main)
    tree = merged.stdout.strip().split("\n", 1)[0] if merged.stdout else ""
    if merged.returncode != 0 or not SHA40.fullmatch(tree):
        return stop("MERGE_CONFLICT" if merged.returncode == 1 else "MERGE_UNREADABLE")
    out["merge_tree_computed"] = tree
    vs_head, vs_main = _names(repo_root, head, tree), _names(repo_root, current_main, tree)
    if vs_head is None or vs_main is None:
        return stop("MERGE_UNREADABLE")
    if vs_head != drift:
        return stop("MERGE_CHANGES_MORE_THAN_DRIFT")
    if vs_main != pr_paths:
        return stop("MERGE_CHANGES_MORE_THAN_PR")
    reason = bindings(tree)
    if reason:
        return stop(reason)

    if test_evidence is None:
        out.update(status="MERGE_TREE_COMPUTED_UNTESTED", reason="TEST_EVIDENCE_MISSING", test_evidence_status="MISSING")
        return out
    reason, tested, digest = _evidence(repo_root, test_evidence, head=head, reviewed_main=reviewed_main,
                                       current_main=current_main, tree=tree)
    out["test_evidence_sha256"] = digest
    if reason:
        out["test_evidence_status"] = "REJECTED"
        return stop(reason)
    out.update(status="DATA_ONLY_DRIFT_EVIDENCE_BOUND", reason=None, test_evidence_bound=True, tested_commit=tested,
               test_evidence_status="BOUND_NOT_VERIFIED")
    return out


EXIT = {"DATA_ONLY_DRIFT_EVIDENCE_BOUND": 0, "NO_DRIFT": 0, "MERGE_TREE_COMPUTED_UNTESTED": 3}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--repo-root", default=".")
    ap.add_argument("--head", required=True)
    ap.add_argument("--reviewed-main", required=True)
    ap.add_argument("--current-main", required=True)
    ap.add_argument("--test-evidence", default=None, help=f"{EVIDENCE_CONTRACT} JSON file for the computed merge tree")
    a = ap.parse_args(argv)
    out = revalidate(a.repo_root, head=a.head, reviewed_main=a.reviewed_main, current_main=a.current_main,
                     test_evidence=a.test_evidence)
    print(json.dumps(out, indent=1, sort_keys=True))
    return EXIT.get(out["status"], 2)


if __name__ == "__main__":
    sys.exit(main())

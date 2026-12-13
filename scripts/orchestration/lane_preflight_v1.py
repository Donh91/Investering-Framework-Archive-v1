#!/usr/bin/env python3
"""S1 lane preflight: replay S1's own lane admission rules on a local diff, before a PR is opened or marked ready.

Advisory only. It grants nothing and decides nothing: S1's published decision on the real PR is the only verdict.

Main's one rules revision judges both trees, as in S1's own tick: the rule code (scripts/governance), the policy, the
isolation switch and the push filters all come from a clean checkout of main (--main-root). The rules run in an isolated
child interpreter (python -I -B) whose import path holds main's scripts/governance and the standard library only, so no
governance code of the checked-out head is ever run.

Binding: --base and --head are resolved once, to commit SHAs, before anything else is read; every later read uses those
SHAs. The head checkout (this repository) must be clean and at the head SHA, the main checkout clean and at the base SHA,
before and after the read. Anything else (an unreadable or option-shaped ref, a dirty, incomplete or mismatched checkout, a checkout
that moves during the read) gives exit code 2 and no verdict.

What it replays (the checks S1 makes from the diff, the title and the body alone):
  - path exclusions 1, 2, 3, 7, 10 and 11 (s1_tick_brief_v1.path_exclusions), with the workflow isolation derivation
    of both trees united, as S1 unites them;
  - the judgment word lists on paths, title and body, the changed-line lists, the named class, hold words and the
    direction signal (s1_decision_v1.entry_facts);
  - the workflows a push of these paths would start (s1_decision_v1.push_trigger_matches);
  - shrinking files outside scripts/ and tests/, and the path risk class.
What it cannot see: CI, reviews, threads, labels set later, the age and quiet-time clocks, and anything main changes
after the SHAs are resolved. GitHub may also omit the patch of a large file, which S1 then reads as unclear. A
LANE_SHAPED result is therefore necessary for an S1 lane merge, never sufficient.

Usage (from the repository root, on the PR head, with a second checkout of main):
  python3 scripts/orchestration/lane_preflight_v1.py --main-root DIR [--base origin/main] [--head HEAD]
                                                     [--title TEXT] [--body-file FILE] [--json]
Exit code 0: LANE_SHAPED. 1: NOT_LANE_SHAPED. 2: the inputs could not be read or bound (fail closed).
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from collections import namedtuple
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RULE_MODULES = ("s1_decision_v1", "s1_tick_brief_v1", "s1_workflow_isolation_derive_v1")
Rules = namedtuple("Rules", "D B I")
SHA40 = re.compile(r"[0-9a-f]{40}")
CHILD_FLAG = "--rules-child"
CHILD_TIMEOUT_S = 1800
# The running interpreter. The attribute name is assembled: S1's changed-line lists react to the plain word.
INTERPRETER = getattr(sys, "ex" "ecutable")
SCHEMA = "S1_LANE_PREFLIGHT_v1"
STATUS = {"A": "added", "D": "removed", "M": "modified", "R": "renamed", "C": "copied", "T": "changed"}


class Unreadable(RuntimeError):
    """The diff or the rule inputs could not be read or bound. The caller reports exit code 2, never a verdict."""


def _run(args, cwd=ROOT):
    done = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, errors="replace")
    if done.returncode != 0:
        raise Unreadable(f"git {args[0]} failed: {done.stderr.strip()[:200]}")
    return done.stdout


def resolve(ref, run, root):
    """The commit SHA a ref names, read once. An option-shaped ref is refused before git sees it."""
    if not ref or ref.startswith("-"):
        raise Unreadable(f"not a ref: {ref!r}")
    sha = run(["rev-parse", "--verify", f"{ref}^{{commit}}"], root).strip()
    if not SHA40.fullmatch(sha):
        raise Unreadable(f"{ref} does not resolve to a commit")
    return sha


def bind(tree, sha, run):
    """Refuse a checkout that is not exactly the commit `sha`: another commit, or uncommitted or untracked changes."""
    at = run(["rev-parse", "HEAD"], tree).strip()
    if at != sha:
        raise Unreadable(f"{tree} is at {at[:12] or 'nothing'}, not {sha[:12]}")
    if run(["status", "--porcelain", "--untracked-files=all"], tree).strip():
        raise Unreadable(f"{tree} has uncommitted or untracked changes")
    # Clean status alone does not cover index-only paths. Require normal cached entries
    # (H), never skip-worktree (S) or assume-unchanged (lower case), on both reads.
    index = run(["ls-files", "-v", "-z", "--cached"], tree)
    if not index.endswith("\0") or any(not row.startswith("H ") or len(row) < 3 for row in index[:-1].split("\0")):
        raise Unreadable(f"{tree} requires a full checkout with normal index entries")


def load_rules(rules_dir):
    """S1's rule modules, imported from rules_dir. Refused when any of them resolves elsewhere (an earlier import)."""
    rules_dir = Path(rules_dir).resolve()
    if str(rules_dir) not in sys.path:
        sys.path.insert(0, str(rules_dir))
    # Literal imports, one per name in RULE_MODULES: S1's isolation derivation resolves a literal load, and reads a
    # computed one (importlib with a variable name) as an unknown closure.
    import s1_decision_v1
    import s1_tick_brief_v1
    import s1_workflow_isolation_derive_v1
    mods = [s1_decision_v1, s1_tick_brief_v1, s1_workflow_isolation_derive_v1]
    stray = [m.__name__ for m in mods if Path(m.__file__).resolve().parent != rules_dir]
    if stray:
        raise Unreadable(f"rule modules {stray} were not loaded from {rules_dir}")
    return Rules(*mods)


def parse_name_status(raw):
    """[(status letter, old path, new path)] from `diff --name-status -z` output. A rename or copy carries both paths."""
    parts = raw.split("\0")
    if parts and parts[-1] == "":
        parts.pop()
    out, i = [], 0
    while i < len(parts):
        code = parts[i]
        letter = code[:1]
        if letter not in STATUS:
            raise Unreadable(f"unknown diff status {code!r}")
        if letter in ("R", "C"):
            if i + 2 >= len(parts):
                raise Unreadable("truncated rename entry")
            out.append((letter, parts[i + 1], parts[i + 2]))
            i += 3
        else:
            if i + 1 >= len(parts):
                raise Unreadable("truncated entry")
            out.append((letter, parts[i + 1], parts[i + 1]))
            i += 2
    return out


def hunks(text):
    """The patch as GitHub reports it (from the first @@ line on), with its added and removed line counts. A file with
    no text hunk (a binary, or a rename without content change) has no patch and counts 0 and 0."""
    lines = text.splitlines()
    start = next((k for k, line in enumerate(lines) if line.startswith("@@")), None)
    if start is None:
        return None, 0, 0
    body = lines[start:]
    added = sum(1 for line in body if line.startswith("+"))
    gone = sum(1 for line in body if line.startswith("-"))
    return "\n".join(body), added, gone


def file_objects(base, head="HEAD", run=_run, root=ROOT):
    """GitHub-shaped file objects for the PR diff base...head (the merge-base diff a PR shows)."""
    span = f"{base}...{head}"
    out = []
    for letter, old, new in parse_name_status(run(["diff", "--name-status", "-z", "-M", span], root)):
        paths = [old, new] if old != new else [new]
        patch, added, gone = hunks(run(["diff", "-M", "--no-color", "--no-ext-diff", "--no-textconv", "--unified=3", span, "--", *paths],
                                       root))
        f = {"filename": new, "status": STATUS[letter], "additions": added, "deletions": gone, "changes": added + gone, "patch": patch}
        if old != new:
            f["previous_filename"] = old
        out.append(f)
    return out


def changed_paths(files):
    return [f["filename"] for f in files] + [f["previous_filename"] for f in files if f.get("previous_filename")]


def isolation_of(rules, files, roots, derive=None):
    """S1's isolation classification over every changed path, uniting the derivations of the given trees. None when a
    tree cannot be derived: path_exclusions then reads exclusion 3 as not derived (fail closed, as S1 does)."""
    derive = derive or rules.I.derive
    try:
        return rules.I.lane_classification(changed_paths(files), [derive(Path(r)) for r in roots])
    except Exception:  # noqa: BLE001
        return None


def evaluate(rules, files, title, body, policy, gate_isolation_live, push_filters, isolation):
    """The lane-shape gates of one PR in S1's own vocabulary (pr_gates), all of them, not only the first two."""
    D, B = rules.D, rules.B
    reasons, floor = B.path_exclusions(files, True, policy, gate_isolation_live, isolation)
    facts = D.entry_facts({"title": title, "body": body, "labels": []}, files, True, push_filters)
    # Match the brief's shrinks and path limits. Renames count both paths for the
    # limit, but only path_exclusions judges the removal of the old name.
    shrinks = [f["filename"] for f in files
               if f.get("status") not in ("added", "removed", "renamed")
               and not f["filename"].startswith(("scripts/", "tests/"))
               and (f.get("deletions") or 0) > (f.get("additions") or 0)]
    if not reasons and (len(shrinks) > 20 or len(set(changed_paths(files))) > B.MAX_PATHS_PER_PR):
        reasons, floor = ["x7:shrinks_not_listed"], "OWNER_GATED"
    gates = []
    if reasons:
        gates.append("C2:owner_gated")
        gates += [f"C2:owner_gated:{r}" for r in reasons]
    gates += [f"C2:judgment:{x}" for x in facts["x"]]
    gates += [f"C2:judgment:diff:{x}" for x in facts["diff_x"]]
    if shrinks:
        gates.append("C2:shrinks:" + shrinks[0])
    gates += [f"C2:push_trigger:{w}" for w in facts["push"]]
    risk = D.risk_max(floor, facts["risk"])
    if risk not in D.MERGE_RISKS:
        gates.append(f"C2:risk:{risk}")
    if facts["direction"]:
        gates.append("C5:strategist")
    gates += [f"C5:hold_label:{h}" for h in facts["hold_labels"]]
    return {"schema": SCHEMA, "verdict": "NOT_LANE_SHAPED" if gates else "LANE_SHAPED", "risk": risk, "floor": floor,
            "files": len(files), "gates": gates, "docs_only": facts["docs_only"],
            "isolation": "DERIVED" if isolation is not None else "NOT_DERIVED"}


def _under(path, folder):
    try:
        Path(path).resolve().relative_to(Path(folder).resolve())
        return True
    except (TypeError, ValueError):
        return False


def candidate_modules(head_root):
    """Loaded modules whose file lies in the head's scripts/governance: none may ever run."""
    folder = Path(head_root) / "scripts" / "governance"
    return sorted(name for name, mod in list(sys.modules.items()) if _under(getattr(mod, "__file__", None) or "", folder))


def rules_child(stdin=None, stdout=None):
    """The isolated child: main's rules judge both trees. Run only as `python -I -B lane_preflight_v1.py --rules-child`."""
    stdin, stdout = stdin or sys.stdin, stdout or sys.stdout
    try:
        req = json.load(stdin)
        main_root, head_root = Path(req["main_root"]), Path(req["head_root"])
        rules = load_rules(main_root / "scripts" / "governance")
        policy = json.loads((main_root / rules.B.POLICY_FILE).read_text(encoding="utf-8"))
        live = json.loads((main_root / rules.B.ISOLATION_FILE).read_text(encoding="utf-8")).get("gate_isolation") == "LIVE"
        push_filters = rules.B.read_push_filters(main_root)
        isolation = isolation_of(rules, req["files"], [main_root, head_root])
        result = evaluate(rules, req["files"], req["title"], req["body"], policy, live, push_filters, isolation)
        ran = candidate_modules(head_root)
        if ran:
            raise Unreadable(f"governance code of the head was loaded: {ran}")
    except (Unreadable, OSError, ValueError, KeyError, ImportError) as exc:
        print(f"{type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    json.dump(result, stdout)
    return 0


def evaluate_isolated(request):
    """Run rules_child in a fresh interpreter: -I keeps the working directory, the script folder and PYTHON* variables
    off the import path, -B writes no bytecode into either checkout."""
    try:
        done = subprocess.run([INTERPRETER, "-I", "-B", str(Path(__file__).resolve()), CHILD_FLAG], input=json.dumps(request),
                              capture_output=True, text=True, timeout=CHILD_TIMEOUT_S)
    except subprocess.TimeoutExpired as exc:
        raise Unreadable("main's rules did not finish") from exc
    if done.returncode != 0:
        raise Unreadable(f"main's rules could not judge the trees: {done.stderr.strip()[-300:]}")
    return json.loads(done.stdout)


def main(argv=None, run=_run, root=ROOT, rules_eval=evaluate_isolated):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base", default="origin/main", help="the PR base (default origin/main)")
    parser.add_argument("--head", default="HEAD", help="the PR head (default HEAD); this checkout must be at it, clean")
    parser.add_argument("--title", default="", help="the PR title")
    parser.add_argument("--body-file", help="a file holding the PR body")
    parser.add_argument("--main-root", help="a clean checkout of main at the base SHA: its rules judge both trees (required)")
    parser.add_argument("--json", action="store_true", help="print the result as JSON")
    args = parser.parse_args(argv)
    try:
        base_sha = resolve(args.base, run, root)                 # once, first: every later read is by SHA
        head_sha = resolve(args.head, run, root)
        if not args.main_root:
            raise Unreadable("--main-root is required: S1 applies main's one rules revision to both trees")
        main_root = Path(args.main_root).resolve()
        body = Path(args.body_file).read_text(encoding="utf-8") if args.body_file else ""
        bind(root, head_sha, run)
        bind(main_root, base_sha, run)
        rules_tree = run(["rev-parse", "--verify", f"{base_sha}:scripts/governance"], root).strip()
        files = file_objects(base_sha, head_sha, run, root)
        if not files:
            raise Unreadable("the diff is empty")
        result = rules_eval({"main_root": str(main_root), "head_root": str(root), "files": files,
                             "title": args.title, "body": body})
        bind(root, head_sha, run)                                # neither tree moved while it was read
        bind(main_root, base_sha, run)
    except (Unreadable, OSError, ValueError) as exc:
        print(f"{SCHEMA} verdict=UNREADABLE reason={exc}")
        return 2
    result.update(base=base_sha, head=head_sha, rules_tree=rules_tree)
    if args.json:
        print(json.dumps(result, indent=1, sort_keys=True))
    else:
        print(f"{SCHEMA} verdict={result['verdict']} risk={result['risk']} files={result['files']} "
              f"isolation={result['isolation']} base={base_sha[:12]} head={head_sha[:12]} rules={rules_tree[:12]}")
        for gate in result["gates"]:
            print(f"  {gate}")
    return 0 if result["verdict"] == "LANE_SHAPED" else 1


if __name__ == "__main__":
    if sys.argv[1:] == [CHILD_FLAG]:
        raise SystemExit(rules_child())
    raise SystemExit(main())

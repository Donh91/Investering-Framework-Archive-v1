#!/usr/bin/env python3
"""S1 lane preflight: replay S1's own lane admission rules on a local diff, before a PR is opened or marked ready.

Advisory only. It grants nothing and decides nothing: S1's published decision on the real PR is the only verdict.
It imports S1's rule functions from scripts/governance, so it follows them whenever they change.

What it replays (the checks S1 makes from the diff, the title and the body alone):
  - path exclusions 1, 2, 3, 7, 10 and 11 (s1_tick_brief_v1.path_exclusions), with the workflow isolation derivation
    of this tree (and of --main-root when given, as S1 unites both);
  - the judgment word lists on paths, title and body, the changed-line lists, the named class, hold words and the
    direction signal (s1_decision_v1.entry_facts);
  - the workflows a push of these paths would start (s1_decision_v1.push_trigger_matches);
  - the path risk class.
What it cannot see: CI, reviews, threads, labels set later, the age and quiet-time clocks, and anything main changes
after the diff is taken. GitHub may also omit the patch of a large file, which S1 then reads as unclear. A LANE_SHAPED
result is therefore necessary for an S1 lane merge, never sufficient.

Usage (from the repository root, on the PR head):
  python3 scripts/orchestration/lane_preflight_v1.py [--base origin/main] [--title TEXT] [--body-file FILE]
                                                     [--main-root DIR] [--json]
Exit code 0: LANE_SHAPED. 1: NOT_LANE_SHAPED. 2: the diff or the rules could not be read (fail closed).
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RULES = ROOT / "scripts" / "governance"
if str(RULES) not in sys.path:
    sys.path.insert(0, str(RULES))

import s1_decision_v1 as D  # noqa: E402
import s1_tick_brief_v1 as B  # noqa: E402
import s1_workflow_isolation_derive_v1 as I  # noqa: E402

SCHEMA = "S1_LANE_PREFLIGHT_v1"
STATUS = {"A": "added", "D": "removed", "M": "modified", "R": "renamed", "C": "copied", "T": "changed"}


class Unreadable(RuntimeError):
    """The diff or the rule inputs could not be read. The caller reports exit code 2, never a verdict."""


def _run(args, cwd=ROOT):
    done = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, errors="replace")
    if done.returncode != 0:
        raise Unreadable(f"git {args[0]} failed: {done.stderr.strip()[:200]}")
    return done.stdout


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


def file_objects(base, head="HEAD", run=_run):
    """GitHub-shaped file objects for the PR diff base...head (the merge-base diff a PR shows)."""
    span = f"{base}...{head}"
    out = []
    for letter, old, new in parse_name_status(run(["diff", "--name-status", "-z", "-M", span])):
        paths = [old, new] if old != new else [new]
        patch, added, gone = hunks(run(["diff", "-M", "--no-color", "--no-ext-diff", "--no-textconv", "--unified=3", span, "--", *paths]))
        f = {"filename": new, "status": STATUS[letter], "additions": added, "deletions": gone, "changes": added + gone, "patch": patch}
        if old != new:
            f["previous_filename"] = old
        out.append(f)
    return out


def changed_paths(files):
    return [f["filename"] for f in files] + [f["previous_filename"] for f in files if f.get("previous_filename")]


def isolation_of(files, roots, derive=I.derive):
    """S1's isolation classification over every changed path, uniting the derivations of the given trees. None when a
    tree cannot be derived: path_exclusions then reads exclusion 3 as not derived (fail closed, as S1 does)."""
    try:
        return I.lane_classification(changed_paths(files), [derive(Path(r)) for r in roots])
    except Exception:  # noqa: BLE001
        return None


def evaluate(files, title, body, policy, gate_isolation_live, push_filters, isolation):
    """The lane-shape gates of one PR in S1's own vocabulary (pr_gates), all of them, not only the first two."""
    reasons, floor = B.path_exclusions(files, True, policy, gate_isolation_live, isolation)
    facts = D.entry_facts({"title": title, "body": body, "labels": []}, files, True, push_filters)
    gates = []
    if reasons:
        gates.append("C2:owner_gated")
        gates += [f"C2:owner_gated:{r}" for r in reasons]
    gates += [f"C2:judgment:{x}" for x in facts["x"]]
    gates += [f"C2:judgment:diff:{x}" for x in facts["diff_x"]]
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


def main(argv=None, run=_run):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base", default="origin/main", help="the PR base (default origin/main)")
    parser.add_argument("--head", default="HEAD", help="the PR head (default HEAD; the working tree is not read)")
    parser.add_argument("--title", default="", help="the PR title")
    parser.add_argument("--body-file", help="a file holding the PR body")
    parser.add_argument("--main-root", help="a checkout of main: S1 reads the policy, the push filters and one isolation derivation there")
    parser.add_argument("--json", action="store_true", help="print the result as JSON")
    args = parser.parse_args(argv)
    try:
        body = Path(args.body_file).read_text(encoding="utf-8") if args.body_file else ""
        files = file_objects(args.base, args.head, run)
        if not files:
            raise Unreadable("the diff is empty")
        rules_root = Path(args.main_root) if args.main_root else ROOT
        policy = json.loads((rules_root / B.POLICY_FILE).read_text(encoding="utf-8"))
        gate_isolation_live = json.loads((rules_root / B.ISOLATION_FILE).read_text(encoding="utf-8")).get("gate_isolation") == "LIVE"
        push_filters = B.read_push_filters(rules_root)
        roots = [rules_root, ROOT] if args.main_root else [ROOT]
        result = evaluate(files, args.title, body, policy, gate_isolation_live, push_filters, isolation_of(files, roots))
    except (Unreadable, OSError, ValueError) as exc:
        print(f"{SCHEMA} verdict=UNREADABLE reason={exc}")
        return 2
    base_sha = run(["rev-parse", args.base]).strip()
    head_sha = run(["rev-parse", args.head]).strip()
    result.update(base=base_sha, head=head_sha)
    if args.json:
        print(json.dumps(result, indent=1, sort_keys=True))
    else:
        print(f"{SCHEMA} verdict={result['verdict']} risk={result['risk']} files={result['files']} "
              f"isolation={result['isolation']} base={base_sha[:12]} head={head_sha[:12]}")
        for gate in result["gates"]:
            print(f"  {gate}")
    return 0 if result["verdict"] == "LANE_SHAPED" else 1


if __name__ == "__main__":
    raise SystemExit(main())

"""S1 pin re-chain helper: recompute the lane content pins and lane_switch_blob offline and deterministically.

Two files tie S1's authority to exact bytes on main (AGENTS.md section 0.2e, lane state check 2):

  00_FMOS/S1/REVIEWED_MERGE_LANE.json  "pins": the Git tree or blob SHA of every pinned path
  00_FMOS/S1/RUNTIME_CONTRACT.json     "lane_switch_blob": the Git blob SHA of REVIEWED_MERGE_LANE.json itself

Every PR that changes a pinned path has to update both values by hand. Two such PRs therefore always conflict on the same
lines, and a stale value fails ContentPinsTest only after CI has run. This helper makes the re-chain one mechanical,
reviewable step. After a merge of main, take main's two pin files and run --write. A reviewer runs --check (and --base)
at the exact head.

What it may change: only the VALUES of keys that already exist, namely each "pins" entry and "lane_switch_blob". It never
adds, removes or renames a pin, and never changes the state, steward_state, executor, canary, review or halt fields. It
does not touch BOOTSTRAP.txt, OBSERVER_BOOTSTRAP.txt, TICK.md, ACTION_LOOP.md or any rubric or decisions file.

The runtime blobs (rubric_blobs, decisions_blobs, tick_blob, action_loop_blob, legacy_bootstrap_blob) are only checked.
A mismatch there is an S1 runtime release, which belongs to ChatGPT/S1, so --write refuses. The same holds when the contract
is not in OBSERVER mode, because BOOTSTRAP step 3b then pins the contract blob and a change needs an owner paste.

No network and no GitHub access. The only git calls are the read-only `ls-files`, `rev-parse` and `show`. Hashing is done in
Python from the bytes on disk. It covers tracked files plus untracked files that are not ignored, never `__pycache__` or
`*.pyc`, and each untracked file it includes is printed. The CI pin tests (ContentPinsTest, S1RuntimeContractTest) stay
the authority; this helper is an aid and grants nothing.

Procedure for a PR that touches a pinned path, or after a merge of main whose only conflicts are the two pin files:
  git checkout origin/main -- 00_FMOS/S1/REVIEWED_MERGE_LANE.json 00_FMOS/S1/RUNTIME_CONTRACT.json   (conflict case only)
  python3 -B scripts/governance/s1_pin_rechain_v1.py --write --base origin/main
  python3 -B scripts/governance/s1_pin_rechain_v1.py --ref HEAD --base origin/main     (after the commit; reviewers too)

Exit codes: 0 consistent (or re-chained by --write), 1 lane re-chain needed, 2 error (fail closed),
3 runtime release required (--write refused), 4 --base found a pin-file change that is not a re-chain.
"""
import argparse
import hashlib
import json
import os
import stat
import subprocess
import sys
from pathlib import Path

SCHEMA = "S1_PIN_RECHAIN_V1"
CONTRACT_PATH = "00_FMOS/S1/RUNTIME_CONTRACT.json"
SWITCH_PATH = "00_FMOS/S1/REVIEWED_MERGE_LANE.json"
SHA40 = frozenset("0123456789abcdef")
OK, RECHAIN_NEEDED, ERROR, RUNTIME_RELEASE_REQUIRED, NOT_RECHAIN_ONLY = 0, 1, 2, 3, 4


class RechainError(Exception):
    """A fact the helper could not read or prove. It never guesses a hash."""


def is_sha40(value):
    return isinstance(value, str) and len(value) == 40 and set(value) <= SHA40


def git_object(kind, data):
    return hashlib.sha1(kind + b" %d\0" % len(data) + data).hexdigest()


def blob_sha(data):
    return git_object(b"blob", data)


def _git(root, *args):
    """Read-only git calls only (ls-files, rev-parse, show). No GIT_ variable or config is set."""
    if args[0] not in ("ls-files", "rev-parse", "show"):
        raise RechainError(f"git_not_read_only:{args[0]}")
    done = subprocess.run(["git", "-C", str(root), *args], capture_output=True, check=False)
    if done.returncode != 0:
        raise RechainError(f"git_failed:{args[0]}:{done.stderr.decode('utf-8', 'replace').strip()[:160]}")
    return done.stdout


def _no_dupes(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise RechainError(f"duplicate_json_key:{key}")
        out[key] = value
    return out


def load_json(data, name):
    try:
        doc = json.loads(data.decode("utf-8"), object_pairs_hook=_no_dupes)
    except (UnicodeDecodeError, ValueError) as exc:
        raise RechainError(f"unparsable:{name}:{type(exc).__name__}") from exc
    if not isinstance(doc, dict):
        raise RechainError(f"not_an_object:{name}")
    return doc


# ----------------------------------------------------------------------------------------------- worktree hashing
def _entry(full):
    """(mode, blob sha) of one file on disk, as `git add` would record it with core.fileMode=true (the Linux default)."""
    st = os.lstat(full)
    if stat.S_ISLNK(st.st_mode):
        return b"120000", blob_sha(os.fsencode(os.readlink(full)))
    if not stat.S_ISREG(st.st_mode):
        raise RechainError(f"unsupported_entry:{os.fsdecode(full)}")   # a gitlink or special file: never guessed
    with open(full, "rb") as fh:
        data = fh.read()
    return (b"100755" if st.st_mode & stat.S_IXUSR else b"100644"), blob_sha(data)


def _tree_sha(node):
    """Git tree hash of a nested dict {name: (mode, sha) | dict}. Git orders entries by name bytes and compares a
    directory as name + "/"."""
    items = []
    for name, value in node.items():
        if isinstance(value, dict):
            items.append((name + b"/", b"40000", name, _tree_sha(value)))
        else:
            items.append((name, value[0], name, value[1]))
    body = b"".join(mode + b" " + name + b"\0" + bytes.fromhex(sha) for _key, mode, name, sha in sorted(items))
    return git_object(b"tree", body)


def bytecode(name):
    """Interpreter caches are never committed (diff hygiene), and the repository has no root .gitignore for them."""
    return b"/__pycache__/" in b"/" + name or name.endswith((b".pyc", b".pyo"))


def worktree_files(root, path):
    """The files the next commit records under path: tracked or untracked-not-ignored, present on disk, minus bytecode.
    Returns (names, untracked); the untracked names are printed so the author sees what the pin includes."""
    unmerged = _git(root, "ls-files", "-z", "--unmerged", "--", path)
    if unmerged.strip(b"\0"):
        raise RechainError(f"unmerged_paths:{path}")                # resolve the conflict first; markers are never hashed
    tracked = {n for n in _git(root, "ls-files", "-z", "--cached", "--", path).split(b"\0") if n}
    others = {n for n in _git(root, "ls-files", "-z", "--others", "--exclude-standard", "--", path).split(b"\0") if n}
    base = os.fsencode(str(root))
    names = sorted(n for n in tracked | others if not bytecode(n) and os.path.lexists(os.path.join(base, n)))
    return names, sorted(n for n in names if n not in tracked)


def worktree_sha(root, path, untracked=None):
    """Tree SHA (directory) or blob SHA (file) of path in the working tree."""
    full = Path(root) / path
    if full.is_symlink() or full.is_file():
        return _entry(os.fsencode(str(full)))[1]
    if not full.is_dir():
        raise RechainError(f"pin_path_missing:{path}")
    prefix = os.fsencode(path.rstrip("/")) + b"/"
    tree = {}
    names, new = worktree_files(root, path)
    if untracked is not None:
        untracked.extend(os.fsdecode(n) for n in new)
    for name in names:
        if not name.startswith(prefix):
            raise RechainError(f"path_outside_pin:{os.fsdecode(name)}")
        parts = name[len(prefix):].split(b"/")
        node = tree
        for part in parts[:-1]:
            node = node.setdefault(part, {})
            if not isinstance(node, dict):
                raise RechainError(f"file_dir_collision:{os.fsdecode(name)}")
        if parts[-1] in node:
            raise RechainError(f"file_dir_collision:{os.fsdecode(name)}")
        node[parts[-1]] = _entry(os.path.join(os.fsencode(str(root)), name))
    if not tree:
        raise RechainError(f"pin_path_empty:{path}")
    return _tree_sha(tree)


# ----------------------------------------------------------------------------------------------- sources
class Worktree:
    name = "worktree"

    def __init__(self, root):
        self.root, self.untracked = Path(root), []

    def read(self, path):
        full = self.root / path
        if not full.is_file():
            raise RechainError(f"missing:{path}")
        return full.read_bytes()

    def sha(self, path):
        return worktree_sha(self.root, path, self.untracked)


class Ref:
    """A committed tree (for example HEAD or a PR head): git's own hashes, read only. Check mode only."""

    def __init__(self, root, ref):
        self.root, self.ref, self.name = Path(root), ref, f"ref:{ref}"

    def read(self, path):
        return _git(self.root, "show", f"{self.ref}:{path}")

    def sha(self, path):
        sha = _git(self.root, "rev-parse", "--verify", "--quiet", f"{self.ref}:{path}").decode().strip()
        if not is_sha40(sha):
            raise RechainError(f"pin_path_missing:{path}")
        return sha


# ----------------------------------------------------------------------------------------------- the re-chain
def _replace_value(text, key, old, new, name):
    """Replace exactly one `"key": "old"` with `"key": "new"`. The rest of the file stays byte-identical."""
    needle = json.dumps(key) + ": " + json.dumps(old)
    if text.count(needle) != 1:
        raise RechainError(f"value_not_unique:{name}:{key}")
    return text.replace(needle, json.dumps(key) + ": " + json.dumps(new))


def plan(source):
    """Everything the re-chain would change, and every runtime blob that is out of date. Pure function of the source."""
    contract_bytes, switch_bytes = source.read(CONTRACT_PATH), source.read(SWITCH_PATH)
    contract, switch = load_json(contract_bytes, CONTRACT_PATH), load_json(switch_bytes, SWITCH_PATH)
    if contract.get("lane_switch_path") != SWITCH_PATH:
        raise RechainError("lane_switch_path_not_canonical")
    if contract.get("contract") != "S1_RUNTIME_CONTRACT_v1" or switch.get("contract") != "S1_REVIEWED_MERGE_LANE_v1":
        raise RechainError("unknown_contract")
    pins = switch.get("pins")
    if not isinstance(pins, dict) or not pins or not all(isinstance(k, str) and is_sha40(v) for k, v in pins.items()):
        raise RechainError("pins_malformed")
    if not is_sha40(contract.get("lane_switch_blob")):
        raise RechainError("lane_switch_blob_malformed")

    pin_changes = {}
    for path in sorted(pins):
        actual = source.sha(path)
        if actual != pins[path]:
            pin_changes[path] = (pins[path], actual)

    runtime = []
    expected = []
    for group in ("rubric_blobs", "decisions_blobs"):
        blobs = contract.get(group)
        if not isinstance(blobs, dict):
            raise RechainError(f"{group}_malformed")
        expected += [(f"{group}[{p}]", p, b) for p, b in blobs.items()]
    expected += [("action_loop_blob", contract.get("action_loop_path"), contract.get("action_loop_blob")),
                 ("tick_blob", contract.get("tick_path"), contract.get("tick_blob"))]
    if contract.get("chat_task") == "OBSERVER":
        expected.append(("legacy_bootstrap_blob", contract.get("bootstrap_path"), contract.get("legacy_bootstrap_blob")))
    for label, path, blob in expected:
        if not isinstance(path, str) or not is_sha40(blob):
            raise RechainError(f"runtime_pin_malformed:{label}")
        actual = blob_sha(source.read(path))
        if actual != blob:
            runtime.append((label, blob, actual))

    new_switch = switch_bytes.decode("utf-8")
    for path, (old, new) in pin_changes.items():
        new_switch = _replace_value(new_switch, path, old, new, SWITCH_PATH)
    new_switch_bytes = new_switch.encode("utf-8")
    want_switch = dict(switch, pins={k: pin_changes.get(k, (None, v))[1] for k, v in pins.items()})
    if load_json(new_switch_bytes, SWITCH_PATH) != want_switch:
        raise RechainError("switch_rewrite_not_values_only")

    new_lane_blob = blob_sha(new_switch_bytes)
    contract_changes = {}
    new_contract_bytes = contract_bytes
    if new_lane_blob != contract["lane_switch_blob"]:
        contract_changes["lane_switch_blob"] = (contract["lane_switch_blob"], new_lane_blob)
        new_contract_bytes = _replace_value(contract_bytes.decode("utf-8"), "lane_switch_blob", contract["lane_switch_blob"],
                                            new_lane_blob, CONTRACT_PATH).encode("utf-8")
        if load_json(new_contract_bytes, CONTRACT_PATH) != dict(contract, lane_switch_blob=new_lane_blob):
            raise RechainError("contract_rewrite_not_values_only")
    if contract.get("chat_task") != "OBSERVER" and contract_changes:
        runtime.append(("bootstrap_3b", "contract_blob_pinned_in_BOOTSTRAP", blob_sha(new_contract_bytes)))
    return {"pins": pin_changes, "contract": contract_changes, "runtime": runtime,
            "files": {SWITCH_PATH: new_switch_bytes, CONTRACT_PATH: new_contract_bytes}}


def rechain_only_delta(base_switch, base_contract, head_switch, head_contract):
    """Fields that differ between base and head pin files OTHER than the re-chain values (empty list: re-chain only)."""
    other = []
    bs, hs = load_json(base_switch, SWITCH_PATH), load_json(head_switch, SWITCH_PATH)
    bc, hc = load_json(base_contract, CONTRACT_PATH), load_json(head_contract, CONTRACT_PATH)
    for key in sorted(set(bs) | set(hs)):
        if key == "pins":
            bp, hp = bs.get("pins"), hs.get("pins")
            if not isinstance(bp, dict) or not isinstance(hp, dict) or sorted(bp) != sorted(hp):
                other.append(f"{SWITCH_PATH}:pins.keys")
            elif not all(is_sha40(v) for v in hp.values()):
                other.append(f"{SWITCH_PATH}:pins.values")
        elif bs.get(key, KeyError) != hs.get(key, KeyError):
            other.append(f"{SWITCH_PATH}:{key}")
    for key in sorted(set(bc) | set(hc)):
        if key == "lane_switch_blob":
            if not is_sha40(hc.get(key)):
                other.append(f"{CONTRACT_PATH}:{key}")
        elif bc.get(key, KeyError) != hc.get(key, KeyError):
            other.append(f"{CONTRACT_PATH}:{key}")
    return other


def report(source, result, mode, status, extra=()):
    lines = [f"untracked_included {name}" for name in sorted(set(getattr(source, "untracked", [])))]
    for path, (old, new) in result["pins"].items():
        lines.append(f"pin {path} {old} -> {new}")
    for key, (old, new) in result["contract"].items():
        lines.append(f"contract {key} {old} -> {new}")
    for label, old, new in result["runtime"]:
        lines.append(f"runtime_release_required {label} {old} -> {new}")
    lines.extend(extra)
    lines.append(f"{SCHEMA} source={source.name} mode={mode} result={status} pins_changed={len(result['pins'])} "
                 f"contract_changed={len(result['contract'])} runtime_mismatch={len(result['runtime'])}")
    return "\n".join(lines)


def main(argv=None, out=sys.stdout):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--root", default=str(Path(__file__).resolve().parents[2]))
    ap.add_argument("--write", action="store_true", help="apply the lane re-chain in the working tree")
    ap.add_argument("--ref", help="check a committed tree (for example HEAD) instead of the working tree; check only")
    ap.add_argument("--base", help="also require that the pin files differ from this ref only by re-chain values")
    args = ap.parse_args(argv)
    if args.write and args.ref:
        ap.error("--write works on the working tree only")
    source = Ref(args.root, args.ref) if args.ref else Worktree(args.root)
    mode = "write" if args.write else "check"
    try:
        result = plan(source)
        extra, delta_ok = [], True
        if args.base:
            base = Ref(args.root, args.base)
            files = result["files"] if args.write else {SWITCH_PATH: source.read(SWITCH_PATH), CONTRACT_PATH: source.read(CONTRACT_PATH)}
            other = rechain_only_delta(base.read(SWITCH_PATH), base.read(CONTRACT_PATH), files[SWITCH_PATH], files[CONTRACT_PATH])
            delta_ok = not other
            extra.append(f"pin_files_delta base={args.base} " + ("RECHAIN_ONLY" if delta_ok else "OTHER(" + ",".join(other) + ")"))
    except RechainError as exc:
        print(f"{SCHEMA} source={source.name} mode={mode} result=ERROR reason={exc}", file=out)
        return ERROR
    if result["runtime"]:
        print(report(source, result, mode, "RUNTIME_RELEASE_REQUIRED", extra), file=out)
        return RUNTIME_RELEASE_REQUIRED
    if not delta_ok:
        print(report(source, result, mode, "NOT_RECHAIN_ONLY", extra), file=out)
        return NOT_RECHAIN_ONLY
    changed = bool(result["pins"] or result["contract"])
    if not changed:
        print(report(source, result, mode, "OK", extra), file=out)
        return OK
    if not args.write:
        print(report(source, result, mode, "RECHAIN_NEEDED", extra), file=out)
        return RECHAIN_NEEDED
    for path, data in result["files"].items():
        (Path(args.root) / path).write_bytes(data)
    try:
        again = plan(Worktree(args.root))
    except RechainError as exc:
        print(f"{SCHEMA} source=worktree mode=write result=ERROR reason=readback:{exc}", file=out)
        return ERROR
    if again["pins"] or again["contract"] or again["runtime"]:
        print(f"{SCHEMA} source=worktree mode=write result=ERROR reason=readback_not_consistent", file=out)
        return ERROR
    print(report(source, result, mode, "RECHAINED", extra), file=out)
    return OK


if __name__ == "__main__":
    sys.exit(main())
